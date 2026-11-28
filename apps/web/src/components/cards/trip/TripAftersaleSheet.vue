<script setup>
// 原票售后（D20）：保留原票 / 改签 / 退票三选一。打开时先查一次退票报价；选改签后列出同交通方式的班次，选中一班再查改签报价。
// 办理不在这里扣款或退款：改签要补差时推 scene_checkout 选付款来源；退票、改签到不补差的班次（报价 direction 不是 out）
// 直接调 H06 出银行确认卡，不带 source_ref。已用或超窗时只留「保留原票」。
import { computed, inject, ref, watch } from 'vue'
import { showToast } from 'vant'
import { aftersaleQuote, getTrip, requestSlot, tripOptions, withRequestId } from '../../../scenes/travelApi'
import { buildCheckout, chargesSource, directProposal, hm, md, yuan } from '../../../scenes/travelCheckout'
import { confirmCardOf, propose } from '../../../sceneApi'
import { adaptOption } from '../../../scenes/travelAdapt'
import { leftMs, stamp } from '../../../scenes/ttl'
import './trip.css'

const props = defineProps({
  show: { type: Boolean, default: false },
  tripId: { type: String, required: true },
  ticket: { type: Object, default: null },
  offline: { type: Boolean, default: false }, // 出行未连接：只能保留原票
  tripVersion: { type: Number, default: null }, // 当前行程版本：报价后行程被改过，后端办理时会拒绝旧报价
})
const emit = defineEmits(['update:show', 'outcome', 'changed'])
const scene = inject('scene', null)
// 不扣款的 H06 提交：网络中断、5xx 后报价留在弹层里，再点就是同一请求体，幂等槽给同一个 request_id
const slot = requestSlot()

const t = computed(() => props.ticket || {})
const choice = ref('keep')
const refundQ = ref(null)
const changeQ = ref(null)
const blockedMsg = ref('') // 已使用或超过退改时限
const loading = ref('')
const candidates = ref(null)
const newOffer = ref('')
const busy = ref(false)
// 每次打开记一个序号；D20 和改签候选的响应只在「同一次打开 + 同一张票（+ 同一个新班次）」时生效，过期响应丢弃
let seq = 0
const live = (mySeq, ticketRef) => mySeq === seq && props.show && t.value.ticket_ref === ticketRef

// 后端：已出发 TICKET_USED、过了退改截止 AFTERSALE_WINDOW_CLOSED、原票已退已改 TICKET_CLOSED（都是 409）→ 只留保留原票
const BLOCKED = ['ticket_used', 'aftersale_window_closed', 'ticket_closed']
function handle(e) {
  if (BLOCKED.includes(e.code)) {
    blockedMsg.value = e.message
    choice.value = 'keep'
  } else if (e.status === 409) { // 报价或车票状态变了：作废报价、关弹层、按服务端重读
    refundQ.value = null
    changeQ.value = null
    showToast(e.message)
    emit('update:show', false)
    emit('changed')
  } else {
    showToast(e.message)
  }
}

watch(() => props.show, async (v) => {
  if (!v) return
  seq += 1
  choice.value = 'keep'
  refundQ.value = null
  changeQ.value = null
  blockedMsg.value = ''
  candidates.value = null
  newOffer.value = ''
  if (props.offline) return
  quoteRefund()
})

async function quoteRefund() {
  const mySeq = seq
  const ticketRef = t.value.ticket_ref
  loading.value = 'refund'
  try {
    const q = await aftersaleQuote(props.tripId, { ticket_ref: ticketRef, ticket_version: t.value.version, op: 'refund' })
    if (live(mySeq, ticketRef)) refundQ.value = stamp(q) // 记下本机截止时刻（按后端剩余秒数）
  } catch (e) {
    if (live(mySeq, ticketRef)) handle(e)
  } finally {
    if (mySeq === seq) loading.value = ''
  }
}

async function chooseChange() {
  if (blockedMsg.value || props.offline) return
  choice.value = 'change'
  if (candidates.value) return
  const mySeq = seq
  const ticketRef = t.value.ticket_ref
  loading.value = 'list'
  try {
    const r = await tripOptions(props.tripId, t.value.mode, ticketRef)
    if (live(mySeq, ticketRef)) candidates.value = r.options.map(adaptOption)
  } catch (e) {
    if (live(mySeq, ticketRef)) showToast(e.message)
  } finally {
    if (mySeq === seq) loading.value = ''
  }
}
function chooseRefund() {
  if (!blockedMsg.value && !props.offline) choice.value = 'refund'
}

async function pickNew(o) {
  if (loading.value === 'change' || props.offline) return
  const mySeq = seq
  const ticketRef = t.value.ticket_ref
  newOffer.value = o.offer_ref
  changeQ.value = null
  loading.value = 'change'
  try {
    const q = await aftersaleQuote(props.tripId, { ticket_ref: ticketRef, ticket_version: t.value.version,
      op: 'change', new_offer_ref: o.offer_ref, class_ref: o.class_ref })
    if (live(mySeq, ticketRef) && newOffer.value === o.offer_ref) changeQ.value = stamp(q)
  } catch (e) {
    if (live(mySeq, ticketRef) && newOffer.value === o.offer_ref) handle(e)
  } finally {
    if (mySeq === seq) loading.value = ''
  }
}
const newService = computed(() => candidates.value?.find((o) => o.offer_ref === newOffer.value))

const quote = computed(() => (choice.value === 'change' ? changeQ.value : choice.value === 'refund' ? refundQ.value : null))
const btnText = computed(() => ({ keep: '保留原票', change: '按改签报价办理', refund: '按退票报价办理' }[choice.value]))
const btnDisabled = computed(() => choice.value !== 'keep' && (!quote.value || props.offline))

async function submit() {
  if (busy.value) return
  if (choice.value === 'keep') { emit('update:show', false); return }
  if (props.offline || !quote.value) return
  const qv = quote.value.trip_version
  if (qv != null && props.tripVersion != null && qv > props.tripVersion) { // 报价比卡上的行程新：先重读行程，报价留着
    showToast('行程已更新，已为你刷新，请再确认一次')
    emit('changed')
    return
  }
  const stale = qv != null && props.tripVersion != null && qv !== props.tripVersion
  if (leftMs(quote.value) <= 0 || stale) { // 报价已过期或行程已改：重新查询，不推后端会拒绝的确认卡
    showToast(stale ? '行程已更新，已为你重新查询报价' : '报价已过期，已为你重新查询')
    if (choice.value === 'change' && newService.value) pickNew(newService.value)
    else { refundQ.value = null; quoteRefund() }
    return
  }
  busy.value = true
  const mySeq = seq
  const ticketRef = t.value.ticket_ref
  const selected = quote.value
  try {
    const trip = await getTrip(props.tripId)
    if (!live(mySeq, ticketRef) || quote.value !== selected) return
    const ticket = trip.tickets.find((row) => row.ticket_ref === ticketRef)
    if (trip.stale || props.offline || ticket?.state !== 'issued' || ticket.version !== selected.ticket_version
        || (qv != null && trip.version !== qv) || leftMs(selected) <= 0) {
      showToast('原票或报价已更新，请重新查询')
      emit('update:show', false)
      emit('changed')
      return
    }
    const op = choice.value === 'change' ? 'trip.change' : 'trip.refund'
    if (chargesSource(op, selected)) {
      emit('outcome', { cards: [buildCheckout(op, selected, { tripId: props.tripId, ticket: t.value, newService: newService.value })] })
    } else {
      const body = directProposal(op, selected, { tripId: props.tripId, sessionId: scene?.sessionId?.() })
      const out = await withRequestId(slot, 'H06', body, propose)
      emit('outcome', { cards: [confirmCardOf(out)], trace: out.trace_id })
    }
    emit('update:show', false)
  } catch (e) {
    if (!live(mySeq, ticketRef)) return
    if (!e.status || e.status >= 500) showToast('网络中断，没有确认是否已生成，请重试') // 报价留着，再点即重试
    else handle(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <van-popup :show="show" position="bottom" round closeable class="sheet-pop trip-ui" teleport="body" :style="{ maxHeight: '90%' }"
             @update:show="emit('update:show', $event)">
    <div v-if="ticket" class="sheet-frame" data-testid="trip-aftersale-sheet">
      <div class="sheet-head">
        <div class="sheet-title">退票或改签</div>
        <div class="sheet-sub">{{ t.service_no }} {{ md(t.depart_at) }} {{ hm(t.depart_at) }} → {{ hm(t.arrive_at) }} · {{ t.class_label }} · 原票 {{ yuan(t.fare_fen ?? t.amount_fen) }}</div>
      </div>
      <div class="sheet-body">
        <div v-if="offline" class="co yellow blocked">出行服务未连接，不能退票或改签。已付款的车票和回执仍可查看。</div>
        <div v-if="blockedMsg" class="co red blocked" data-testid="trip-aftersale-blocked">{{ blockedMsg }}</div>

        <div class="opk" :class="{ on: choice === 'keep' }" role="radio" :aria-checked="choice === 'keep'" tabindex="0" data-testid="as-keep"
             @click="choice = 'keep'" @keydown.enter="choice = 'keep'">
          <div class="r1"><van-radio :model-value="choice" name="keep" />保留原票<span class="bd void">¥0</span></div>
          <div class="d">不做变更，不产生费用。</div>
        </div>

        <div class="opk" :class="{ on: choice === 'change', dis: !!blockedMsg || offline }" role="radio" :aria-checked="choice === 'change'"
             :aria-disabled="!!blockedMsg || offline" tabindex="0" data-testid="as-change" @click="chooseChange" @keydown.enter="chooseChange">
          <div class="r1"><van-radio :model-value="choice" name="change" :disabled="!!blockedMsg || offline" />改签</div>
          <template v-if="choice === 'change'">
            <van-skeleton v-if="loading === 'list'" :row="2" />
            <div v-else-if="candidates && !candidates.length" class="d">没有可改签的同方式班次。</div>
            <van-radio-group v-else-if="candidates" :model-value="newOffer" class="list" aria-label="改签到" @click.stop>
              <div v-for="o in candidates" :key="o.offer_ref" class="ri" data-testid="as-candidate" @click="pickNew(o)">
                <van-radio :name="o.offer_ref" />
                <span class="tx">{{ o.service_no }} {{ hm(o.depart_at) }} → {{ hm(o.arrive_at) }} {{ o.to_label }}
                  <span>{{ o.class_label }}{{ o.door_arrival ? ` · ${hm(o.door_arrival)} 到会场` : '' }}</span></span>
                <span class="val">{{ yuan(o.base_fen) }}</span>
              </div>
            </van-radio-group>
            <van-skeleton v-if="loading === 'change'" :row="2" />
            <template v-else-if="changeQ">
              <div>
                <div class="row"><span class="k">原票</span><span class="v">{{ yuan(changeQ.old_fen) }}</span></div>
                <div class="row"><span class="k">新票</span><span class="v">{{ yuan(changeQ.new_fen) }}</span></div>
                <div class="row"><span class="k">改签手续费</span><span class="v">{{ yuan(changeQ.fee_fen) }}</span></div>
              </div>
              <div v-if="changeQ.refund_fen > 0" class="sum">
                <span class="k">预计退回（差价 {{ yuan(changeQ.old_fen - changeQ.new_fen) }} 减手续费 {{ yuan(changeQ.fee_fen) }}）</span>
                <span class="mny">{{ yuan(changeQ.refund_fen) }}</span>
              </div>
              <div v-else class="sum">
                <span class="k">需补（差价 {{ yuan(Math.max(0, changeQ.new_fen - changeQ.old_fen)) }} + 手续费 {{ yuan(changeQ.fee_fen) }}）</span>
                <span class="mny">{{ yuan(changeQ.additional_fen) }}</span>
              </div>
            </template>
          </template>
        </div>

        <div class="opk" :class="{ on: choice === 'refund', dis: !!blockedMsg || offline }" role="radio" :aria-checked="choice === 'refund'"
             :aria-disabled="!!blockedMsg || offline" tabindex="0" data-testid="as-refund" @click="chooseRefund" @keydown.enter="chooseRefund">
          <div class="r1"><van-radio :model-value="choice" name="refund" :disabled="!!blockedMsg || offline" />退票</div>
          <van-skeleton v-if="loading === 'refund'" :row="1" />
          <template v-else-if="refundQ">
            <div v-if="choice !== 'refund'" class="d">退票手续费 {{ yuan(refundQ.fee_fen) }}，预计原路退回 {{ yuan(refundQ.refund_fen) }}。</div>
            <template v-else>
              <div>
                <div class="row"><span class="k">原票</span><span class="v">{{ yuan(refundQ.old_fen) }}</span></div>
                <div class="row"><span class="k">退票手续费</span><span class="v">{{ yuan(refundQ.fee_fen) }}</span></div>
              </div>
              <div class="sum"><span class="k">预计退回</span><span class="mny">{{ yuan(refundQ.refund_fen) }}</span></div>
              <div class="cap">原路退回原付款账户，受理后到账以银行为准。</div>
            </template>
          </template>
        </div>
      </div>
      <div class="sheet-foot">
        <div v-if="quote?.effective_until || quote?.expires_at" class="cap">
          报价 {{ hm(quote.effective_until || quote.expires_at) }} 前有效，过期后重新查询。{{ choice === 'change' ? '改签补差需要你确认并完成强验证。' : '' }}
        </div>
        <van-button type="danger" block :loading="busy" :disabled="btnDisabled" @click="submit">{{ btnText }}</van-button>
      </div>
    </div>
  </van-popup>
</template>

<style scoped>
.blocked { margin: var(--space-2) 0 var(--space-3); }
.opk:first-child { margin-top: var(--space-2); }
.opk { cursor: pointer; }
.opk.dis { cursor: default; }
.opk .r1 :deep(.van-radio) { pointer-events: none; }
.sheet-foot .cap { margin-bottom: var(--space-2); }
</style>
