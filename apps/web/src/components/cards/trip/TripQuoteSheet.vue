<script setup>
// 选票弹层：按售卖状态分有票 / 已售罄 / 未开售三种；不符合当前条件的班次只给提醒。从意向进来时是「撤回 / 补尾款」。
// 只读提醒走 D18；购票、免费预留、机构候补、预售订金、撤回意向、补尾款先 D16 报价。要扣款的推 scene_checkout 卡选付款来源；
// 不扣款的（免费保留、无款候补、撤回意向，报价 direction 不是 out）直接调 H06 出确认卡，不带 source_ref。
// 每次打开记一个序号：上一次打开时发出的请求回来后不能改动、关闭当前弹层；进行中的提交不因重开弹层解锁。
import { computed, inject, ref, watch } from 'vue'
import { showToast } from 'vant'
import { addAlert, disclose, passengers, requestSlot, tripQuote, withRequestId } from '../../../scenes/travelApi'
import { tripEntry } from '../../../scenes/travelStore'
import { PROVIDER_LABEL } from '../../../scenes/travelLabels'
import { buildCheckout, chargesSource, directProposal, hm, md, weekday, yuan } from '../../../scenes/travelCheckout'
import { confirmCardOf, propose } from '../../../sceneApi'
import { deadlineOf, leftMs, stamp } from '../../../scenes/ttl'
import './trip.css'

const props = defineProps({
  show: { type: Boolean, default: false },
  tripId: { type: String, required: true },
  option: { type: Object, default: null },
  classRef: { type: String, default: '' }, // 从意向进来时预选的席别
  forceBuy: { type: Boolean, default: false }, // 候补兑现、预留后购票：直接进有票的购票段
  act: { type: Object, default: null }, // 撤回意向 / 补尾款：{ kind: 'withdraw' | 'balance', intent }
  ticketedPassengers: { type: Array, default: () => [] }, // 已有有效车票或正在出票的乘客：不能再按新报价购票
  tripVersion: { type: Number, default: null }, // 当前行程版本：报价回来时版本变了（别处改了条件）就不出确认卡
  offline: { type: Boolean, default: false }, // 出行未连接：只看不办
})
const emit = defineEmits(['update:show', 'outcome', 'changed'])
const scene = inject('scene', null)

const o = computed(() => props.option || {})
const from = computed(() => o.value.from_label || '')
const to = computed(() => o.value.to_label || '')
const providerName = computed(() => `${PROVIDER_LABEL[o.value.mode] || '供应方'}（模拟）`)
const mode = computed(() => {
  if (props.act) return 'act'
  if (props.forceBuy && o.value.eligible !== false) return 'buy' // 从意向去购票也按实时结论：现在不符合条件就只给提醒
  if (o.value.sale_state === 'not_on_sale') return 'not_on_sale'
  if (o.value.eligible === false) return 'watch' // 不符合条件（含售罄）：只给提醒
  if (o.value.sale_state === 'sold_out') return 'sold_out'
  return 'buy'
})
// 预售订金只给符合当前条件的班次：后端 D16 不再核对预算和到会场截止，前端不能放过 eligible=false 的预售
const presaleOk = computed(() => !!o.value.presale && o.value.eligible !== false)
// 余位提醒后端只接受已售罄的班次（D18 kind=availability 要求 sold_out）
const canWatchSeat = computed(() => o.value.sale_state === 'sold_out')
const paidWait = computed(() => (o.value.wait_deposit_fen || 0) > 0 || (o.value.wait_cancellation_loss_fen || 0) > 0)
// 有票弹层同时提供购票和免费保留，实名栏仅用于购票。
const needsId = computed(() => mode.value === 'buy' || props.act?.kind === 'balance'
  || (mode.value === 'sold_out' && !!o.value.wait_supported) || (mode.value === 'not_on_sale' && presaleOk.value))
const actText = computed(() => {
  const a = props.act
  if (!a) return ''
  if (a.kind === 'balance') return `${a.intent.kind === 'presale' ? '补尾款' : '补余款'} ${yuan(a.intent.balance_due_fen)}`
  return { waitlist: '撤回候补', hold: '撤回预留', presale: '撤回预订' }[a.intent.kind] || '撤回'
})

// 席别：后端一个 offer 一种席别；有 classes 时按 classes 列
const classes = computed(() => o.value.classes?.length
  ? o.value.classes
  : [{ class_ref: o.value.class_ref, label: o.value.class_label || '', base_fen: o.value.base_fen }])
const cls = ref('')
const clsObj = computed(() => classes.value.find((c) => c.class_ref === cls.value) || classes.value[0] || {})

// 乘客（H13）与实名许可（H14）。许可绑定乘客和班次，补尾款沿用原意向乘客。
const people = ref([])
const peopleLoaded = ref(false)
const passenger = ref('')
const verified = computed(() => people.value.filter((p) => p.verified
  && (props.act ? p.ref === props.act.intent.passenger_ref : true)
  && !props.ticketedPassengers.includes(p.ref)))
const consent = ref(null) // { state: 'granted' | 'withheld', grant_ref?, subject, offer }
const consentNow = computed(() => {
  const c = consent.value
  return c && c.subject === passenger.value && c.offer === o.value.offer_ref ? c : null
})
const granted = computed(() => (consentNow.value?.state === 'granted' ? consentNow.value : null))
const withheld = computed(() => consentNow.value?.state === 'withheld')

const busy = ref('')
const slot = requestSlot()
let seq = 0

let peopleFor = 0 // 已为哪一次打开读过乘客
async function loadPeople(mySeq) {
  peopleFor = mySeq
  peopleLoaded.value = false
  try {
    const r = await passengers()
    if (mySeq !== seq) return
    people.value = r.items || []
    passenger.value = verified.value[0]?.ref || ''
  } catch (e) {
    if (mySeq !== seq) return
    people.value = []
    showToast(e.message)
  } finally {
    if (mySeq === seq) peopleLoaded.value = true
  }
}

watch(() => props.show, (v) => {
  if (!v) return
  seq += 1
  consent.value = null
  const first = classes.value.find((c) => !c.sold_out)
  cls.value = classes.value.some((c) => c.class_ref === props.classRef) ? props.classRef : first?.class_ref || ''
  if (needsId.value) loadPeople(seq)
}, { immediate: true })

const passengerLabel = computed(() => (people.value.find((p) => p.ref === passenger.value)?.masked_label || '').split(' · ')[0])
const blocked = computed(() => withheld.value || (peopleLoaded.value && !verified.value.length))
const canQuote = computed(() => !!granted.value && verified.value.some((p) => p.ref === passenger.value))
// 弹层开着时候选刷新成要实名的状态（如开售了）：补读乘客
watch(needsId, (v) => { if (v && props.show && peopleFor !== seq) loadPeople(seq) })
const locked = computed(() => !!busy.value || props.offline)

// 统一发请求；onOk(结果, 是否仍是本次打开)
async function run(key, send, onOk) {
  if (busy.value || props.offline) return
  busy.value = key
  const mySeq = seq
  try {
    const r = await send()
    await onOk(r, mySeq === seq)
  } catch (e) {
    if (mySeq !== seq) return
    showToast(e.message)
    if (e.status === 409) { emit('update:show', false); emit('changed') } // 报价过期、状态变化：重读后回到候选
  } finally {
    busy.value = ''
  }
}

// 实名分享：只给这一次行程、这个乘客；回来时乘客、班次都没变才生效
function answer(allow) {
  const snap = { subject: passenger.value, offer: o.value.offer_ref }
  const payload = { tripId: props.tripId, subjectRef: snap.subject, allow }
  run(allow ? 'agree' : 'decline', () => withRequestId(slot, 'H14', payload, disclose), (r, current) => {
    // 请求进行中换了乘客或班次：这次答复作废，需要对当前乘客重新同意
    const same = passenger.value === snap.subject && o.value.offer_ref === snap.offer
    if (!current || !same) return
    // 许可的截止按后端给的剩余秒数换成本机时刻（后端 expires_at 按演示时钟算，不能直接和本机时间比）
    consent.value = allow && r.grant_ref ? { state: 'granted', grant_ref: r.grant_ref, deadline_ms: deadlineOf(r), ...snap } : { state: 'withheld', ...snap }
  })
}

// 这一班在最新 D15 里不符合条件，或候选已读到但里面没有这一班（条件改了）
function liveIneligible(offerRef) {
  const list = tripEntry(props.tripId).options
  const live = list?.find((x) => x.offer_ref === offerRef)
  return live ? live.eligible === false : !!list
}

// 不扣款操作网络中断、5xx 后未决的 H06 提交 { key, op, quote, snap }：再点同一操作时复用这份报价，
// 请求体不变，幂等槽给出同一个 request_id（后端同一 request_id 返回原结果），不重新报价
let direct = null
const directKey = (op, body) => JSON.stringify([props.tripId, op, body.offer_ref, body.class_ref, body.intent_id || '', body.passenger_ref || ''])
async function sendDirect(d, current) {
  try {
    const body = directProposal(d.op, d.quote, { ...d.snap, sessionId: scene?.sessionId?.() })
    const out = await withRequestId(slot, 'H06', body, propose)
    direct = null
    emit('outcome', { cards: [confirmCardOf(out)], trace: out.trace_id })
    if (current) emit('update:show', false)
  } catch (e) {
    if (!e.status || e.status >= 500) { // 结果未定：留着报价和 request_id，用户再点就是重试
      if (current) showToast('网络中断，没有确认是否已生成，请重试')
      return
    }
    direct = null
    throw e // 服务端明确拒绝：按 run 的 4xx 处理（409 关弹层重读）
  }
}

// D16 报价 → scene_checkout。提交时就把班次、席别、乘客、许可拍成快照，报价回来后不再读弹层当前状态。
// D16 不收 request_id：报价本身不动钱，幂等由 H06 提交时的 request_id 保证
function submitQuote(key, op, intent, extra = {}) {
  const needsGrant = intent !== 'hold' && intent !== 'withdraw'
  const g = needsGrant ? granted.value : null
  if (needsGrant && !canQuote.value) return
  if (!props.act && liveIneligible(o.value.offer_ref)) { // 提交前按 store 里最新的 D15 再核一次
    showToast('这班已不符合当前出差条件，请重新选择')
    emit('update:show', false)
    emit('changed')
    return
  }
  if (g && leftMs(g) <= 0) { consent.value = null; showToast('实名许可已过期，请重新确认'); return }
  const body = {
    offer_ref: o.value.offer_ref, class_ref: cls.value || o.value.class_ref, intent,
    ...(g ? { passenger_ref: passenger.value, grant_ref: g.grant_ref } : {}), ...extra,
  }
  const snap = {
    tripId: props.tripId, service: { ...o.value }, classLabel: clsObj.value.label,
    passengerLabel: g ? passengerLabel.value : '', grantRef: g?.grant_ref, intent: props.act?.intent,
  }
  const dk = directKey(op, body)
  if (direct && direct.key === dk && leftMs(direct.quote) > 0) { // 上次不扣款提交结果未定：原样重试
    run(key, async () => null, (_r, current) => sendDirect(direct, current))
    return
  }
  const ver = props.tripVersion
  run(key, () => tripQuote(props.tripId, body), (quote, current) => {
    // 新报价按当前条件下单：期间行程版本变了，这次选择按旧条件做出，不出确认卡（撤回、补尾款按原意向条件，不受影响）
    // 撤回、补尾款按原意向条件报价，但后端办理时同样核对行程版本，所以版本对不上也不出确认卡
    const cur = props.tripVersion
    const moved = (quote.trip_version != null && cur != null && quote.trip_version !== cur) || (!snap.intent && ver != null && cur !== ver)
    // 报价期间别的卡刷新了候选，这一班已不符合当前条件（如地图恢复后算出会迟到）：不按旧结论出确认卡
    const nowIneligible = !snap.intent && liveIneligible(body.offer_ref) // 按提交的班次查最新 D15，不看弹层现在开着哪一班
    const e = tripEntry(props.tripId)
    if (e.disconnected || e.optDisconnected || e.trip?.stale) { // 报价期间出行断开：行程只读，不出确认卡
      showToast('出行服务未连接，暂不能办理')
      if (current) emit('update:show', false)
      return
    }
    if (moved || nowIneligible) {
      showToast(moved ? '行程条件已更新，请按新条件重新选择' : '这班已不符合当前出差条件，请重新选择')
      if (current) emit('update:show', false)
      emit('changed')
      return
    }
    if (!quote.quote_ref) { // 未开售：后端只回开售时间
      if (current) {
        showToast(quote.sale_at ? `这班 ${md(quote.sale_at)} ${hm(quote.sale_at)} 开售，开售前不能办理` : '这班还没有开售')
        emit('update:show', false)
      }
      emit('changed')
      return
    }
    const q = stamp(quote)
    if (!chargesSource(op, q)) { // 不扣款：不选付款来源，直接生成确认卡
      direct = { key: dk, op, quote: q, snap }
      return sendDirect(direct, current)
    }
    emit('outcome', { cards: [buildCheckout(op, q, snap)] })
    if (current) emit('update:show', false)
  })
}
const buy = () => submitQuote('buy', 'trip.buy', 'buy')
const hold = () => submitQuote('hold', 'trip.hold', 'hold')
const waitlist = () => submitQuote('waitlist', 'trip.waitlist', 'waitlist')
const deposit = () => submitQuote('presale', 'trip.deposit', 'presale')
function doAct() {
  const { kind, intent } = props.act
  if (kind === 'balance') submitQuote('act', 'trip.balance', 'balance', { presale_order_ref: intent.presale_order_ref })
  else submitQuote('act', 'trip.withdraw', 'withdraw', { intent_id: intent.intent_id })
}

// 只读提醒（D18）：不锁座、不扣款
function alert(kind) {
  const payload = { offer_ref: o.value.offer_ref, kind, expires_at: o.value.depart_at }
  run(kind, () => withRequestId(slot, 'D18', payload, (b) => addAlert(props.tripId, b)), (_r, current) => {
      if (!current) { emit('changed'); return }
      showToast(kind === 'on_sale' ? '已设开售提醒' : '已设余位提醒')
      emit('update:show', false)
      emit('changed')
    })
}
</script>

<template>
  <van-popup :show="show" position="bottom" round closeable class="sheet-pop trip-ui" teleport="body" :style="{ maxHeight: '90%' }"
             @update:show="emit('update:show', $event)">
    <div v-if="option" class="sheet-frame" data-testid="trip-quote-sheet">
      <div class="sheet-head">
        <div class="sheet-title">{{ o.service_no }} · {{ md(o.depart_at) }} {{ weekday(o.depart_at) }}</div>
        <div class="sheet-sub">
          {{ hm(o.depart_at) }} {{ from }} → {{ hm(o.arrive_at) }} {{ to }}{{ o.door_arrival ? ` · ${hm(o.door_arrival)} 到会场` : '' }}
        </div>
      </div>

      <div class="sheet-body">
        <div v-if="offline" class="co yellow lead-co">出行服务未连接，不能查询班次、关注或购票。</div>

        <template v-if="mode === 'buy'">
          <div class="grp-t">席别</div>
          <van-radio-group v-model="cls" class="list" aria-label="席别">
            <div v-for="c in classes" :key="c.class_ref" class="ri" :class="{ dis: c.sold_out }" @click="!c.sold_out && (cls = c.class_ref)">
              <van-radio :name="c.class_ref" :disabled="!!c.sold_out" />
              <span class="tx">{{ c.label }}<span v-if="c.sold_out">已售罄</span><span v-else-if="c.remaining != null">余 {{ c.remaining }} 张</span></span>
              <span class="val">{{ yuan(c.base_fen) }}</span>
            </div>
          </van-radio-group>
        </template>

        <!-- 从意向进来：撤回或补尾款 -->
        <template v-if="mode === 'act'">
          <div class="lead" data-testid="trip-act">{{ act.kind === 'balance'
            ? (act.intent.kind === 'presale'
              ? `${act.intent.label} 已开售。补尾款 ${yuan(act.intent.balance_due_fen)} 后出票（票价 ${yuan(o.base_fen)} 减已付订金 ${yuan(act.intent.deposit_fen)}）。`
              : `${act.intent.label} 已候到席位。补余款 ${yuan(act.intent.balance_due_fen)} 后出票（票价 ${yuan(o.base_fen)} 减已付押金 ${yuan(act.intent.deposit_fen)}）。`)
            : `${actText}：${act.intent.label}。${act.intent.deposit_fen ? `已付 ${yuan(act.intent.deposit_fen)}，按原条款扣除取消损失后原路退回。` : '不收费。'}` }}</div>
          <div v-if="needsId" class="cap">补款前要按原意向的乘客重新确认实名信息，银行按最新报价出确认卡。</div>
        </template>

        <template v-if="needsId">
          <div class="grp-t">乘客</div>
          <van-skeleton v-if="!peopleLoaded" :row="1" />
          <div v-else-if="!verified.length" class="co yellow">{{ mode === 'act' ? '找不到原意向的乘客资料，暂不能办理。' : '没有已核验的乘客资料，暂不能购票。' }}</div>
          <van-radio-group v-else v-model="passenger" class="list" aria-label="乘客">
            <div v-for="p in verified" :key="p.ref" class="ri" @click="passenger = p.ref">
              <van-radio :name="p.ref" />
              <span class="tx">{{ p.masked_label }}<span>已核验</span></span>
            </div>
          </van-radio-group>

          <template v-if="verified.length">
            <div class="grp-t">实名信息</div>
            <!-- 合并 5 号包后换成 <DisclosurePanel>，接收方、字段、用途不变 -->
            <div v-if="withheld" class="co red" data-testid="trip-disclosure">你没有同意分享实名信息，不能{{ mode === 'buy' ? '购票' : '办理' }}{{ mode !== 'act' && canWatchSeat ? '；仍可设置余位提醒' : '' }}。</div>
            <div v-else-if="granted" class="co green" data-testid="trip-disclosure">已同意向{{ providerName }}提供乘客姓名和证件号，只用于本次实名{{ mode === 'buy' ? '购票' : '办理' }}。</div>
            <div v-else class="co plain disclose" data-testid="trip-disclosure">
              <span>{{ mode === 'buy' ? '购票' : '办理' }}需要向<b>{{ providerName }}</b>提供乘客姓名和证件号，只用于本次实名{{ mode === 'buy' ? '购票' : '办理' }}。</span>
              <span class="end">
                <van-button size="small" :disabled="locked" :loading="busy === 'decline'" @click="answer(false)">不同意</van-button>
                <van-button size="small" type="danger" plain :disabled="locked" :loading="busy === 'agree'" @click="answer(true)">同意</van-button>
              </span>
            </div>
          </template>
        </template>

        <template v-if="mode === 'buy' && o.terms">
          <div class="grp-t">退改规则</div>
          <div class="cap">{{ o.terms }}</div>
        </template>

        <!-- 已售罄 / 不符合条件 -->
        <template v-if="mode === 'sold_out' || mode === 'watch'">
          <div class="lead">{{ mode === 'watch' ? `${o.reason || '这班不符合当前出差条件'}，${canWatchSeat ? '只能关注' : '不能购票'}。` : '这班已售罄。你可以选择下面一种方式继续关注。' }}</div>
          <div v-if="canWatchSeat" class="opk">
            <div class="r1">余位提醒<span class="bd info">只提醒</span></div>
            <div class="d">出现余位时提醒你重新查票价，不锁座、不扣款。</div>
            <div class="end">
              <van-button size="small" type="danger" plain :disabled="locked" :loading="busy === 'availability'" @click="alert('availability')">设余位提醒</van-button>
            </div>
          </div>
          <div v-if="mode === 'sold_out' && o.wait_supported" class="opk" data-testid="trip-waitlist-option">
            <template v-if="paidWait">
              <div class="r1">登记机构候补<span class="bd red">含资金承诺</span></div>
              <div class="d">
                {{ providerName }}按顺序为你候补。登记时需付押金 {{ yuan(o.wait_deposit_fen || 0) }}，取消候补将损失 {{ yuan(o.wait_cancellation_loss_fen || 0) }}；兑现后由你决定是否按新报价购票。
              </div>
            </template>
            <template v-else>
              <div class="r1">登记机构候补<span class="bd neutral">无款</span></div>
              <div class="d">{{ providerName }}按顺序为你候补。兑现前不扣款，兑现后由你决定是否按新报价购票。</div>
            </template>
            <div class="end">
              <van-button size="small" type="danger" :plain="!paidWait" :disabled="locked || !canQuote" :loading="busy === 'waitlist'" @click="waitlist">登记候补</van-button>
            </div>
          </div>
          <div v-if="mode === 'sold_out'" class="cap">只有供应方接受候补或预售时，才会出现对应选项；不支持候补的班次只能设余位提醒。</div>
        </template>

        <!-- 未开售 -->
        <template v-if="mode === 'not_on_sale'">
          <div class="lead">这班 {{ md(o.sale_at) }} {{ hm(o.sale_at) }} 开售，{{ presaleOk ? '开售前可以付订金预订，开售后补尾款出票。' : o.presale ? `${o.reason || '这班不符合当前出差条件'}，不能付订金预订。` : '开售前不能购票或候补。' }}</div>
          <div class="opk">
            <div class="r1">开售提醒<span class="bd info">只提醒</span></div>
            <div class="d">开售后提醒你重新查票价，不锁座、不扣款。</div>
            <div class="end">
              <van-button size="small" type="danger" plain :disabled="locked" :loading="busy === 'on_sale'" @click="alert('on_sale')">设开售提醒</van-button>
            </div>
          </div>
          <div v-if="presaleOk" class="opk">
            <div class="r1">付订金预订<span class="bd red">含资金承诺</span></div>
            <div class="co red presale">
              <span class="pr"><span>订金（现在付）</span><b>{{ yuan(o.presale.deposit_fen) }}</b></span>
              <span class="pr"><span>尾款（出票前付）</span><b>{{ yuan(o.presale.balance_due_fen) }}</b></span>
              <span class="pr"><span>取消损失</span><b>{{ yuan(o.presale.cancellation_loss_fen) }}</b></span>
              <span class="pt">尾款 = 票价 {{ yuan(o.base_fen) }} 减已付订金。{{ o.terms }}</span>
            </div>
            <div class="end">
              <van-button size="small" type="danger" :disabled="locked || !canQuote" :loading="busy === 'presale'" @click="deposit">付订金 {{ yuan(o.presale.deposit_fen) }}</van-button>
            </div>
          </div>
        </template>
      </div>

      <div v-if="mode === 'buy'" class="sheet-foot">
        <div class="foot-btns">
          <van-button v-if="blocked && canWatchSeat" :disabled="locked" :loading="busy === 'availability'" @click="alert('availability')">设余位提醒</van-button>
          <van-button v-else :disabled="locked" :loading="busy === 'hold'" @click="hold">免费保留</van-button>
          <van-button type="danger" :disabled="!canQuote || locked" :loading="busy === 'buy'" @click="buy">购票 {{ yuan(clsObj.base_fen) }}</van-button>
        </div>
        <div class="cap center">购票会生成银行确认卡，确认并完成强验证后才扣款；免费保留 30 分钟内不扣款。</div>
      </div>
      <div v-else-if="mode === 'act'" class="sheet-foot">
        <van-button type="danger" block :disabled="(needsId && !canQuote) || locked" :loading="busy === 'act'" @click="doAct">{{ actText }}</van-button>
      </div>
    </div>
  </van-popup>
</template>

<style scoped>
.list { display: block; }
.ri.dis { color: var(--faint); cursor: default; }
.ri.dis .tx span { color: var(--faint); }
.disclose { display: flex; flex-direction: column; gap: 10px; }
.disclose .end { display: flex; justify-content: flex-end; gap: var(--space-2); }
.lead { font-size: var(--fs-body); line-height: 21px; margin: var(--space-2) 0 var(--space-3); }
.lead-co { margin: var(--space-2) 0 var(--space-1); }
.presale { display: flex; flex-direction: column; gap: 2px; }
.pr { display: flex; justify-content: space-between; gap: var(--space-3); }
.pr b { font-variant-numeric: tabular-nums; }
.pt { margin-top: var(--space-1); }
.cap { margin-top: var(--space-3); }
.foot-btns { display: flex; gap: var(--space-2); }
.foot-btns .van-button { flex: 1; }
.center { text-align: center; margin-top: var(--space-2); }
</style>
