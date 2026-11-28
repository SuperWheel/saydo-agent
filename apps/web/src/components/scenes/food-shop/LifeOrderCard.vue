<script setup>
// 生活订单卡 life_order（设计规范 §6.6–§6.7）：按 H12 读原单，银行状态和商户状态分两行写；
// 「取消订单」「申请退货」先读 D21 估算，提交时直接调 H06 生成确认卡（不带 source_ref，后端按原单来源退回）。
// scene_checkout 只用于要扣款的 operation，退款类带 source_ref 会被后端 422 SOURCE_FIXED 拒绝（共享约定 design.md）。
import { computed, inject, onMounted, onUnmounted, ref } from 'vue'
import { leftMs, stamp as stampTtl } from '../../../scenes/ttl'
import { showToast } from 'vant'
import { foodShopApi } from '../../../scenes/foodShopApi'
import { order as fetchOrder, newRequestId, propose } from '../../../sceneApi'
import { bankState, providerState, TRACKS } from './labels'
import { stamp, windowLabel, yuan } from './format'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome'])
const scene = inject('scene', null)

const isFood = computed(() => props.card.domain !== 'shop')
const svc = computed(() => (isFood.value ? '外卖' : '商城'))
const phase = ref('loading') // loading / ok / missing / error
const o = ref(null)
const busy = ref('') // refresh / estimate / submit：刷新状态、售后估算和提交共用，不并发
const est = ref(null) // D21 估算
const now = ref(Date.now()) // 估算显示期间每秒更新，用来判断估算是否过期
let estTimer
const submitted = ref(false)
let pending = null // 网络中断、5xx 后未决的 H06 提议 { body, id }：重试原样复用 request_id
const lastSource = ref(null) // 估算给出的退回来源，刷新后售后结果线继续用（OrderView 没有这个字段时）

async function load() {
  if (busy.value) return
  busy.value = 'refresh'
  if (!o.value) phase.value = 'loading'
  try {
    o.value = await fetchOrder(props.card.order_id)
    phase.value = 'ok'
    clearEstimate()
    submitted.value = false
  } catch (e) {
    if (e.status === 404) { o.value = null; phase.value = 'missing' } else if (!o.value) phase.value = 'error'
    else showToast('暂时查不到最新状态，请稍后点刷新。')
  } finally {
    busy.value = ''
  }
}
onMounted(load)
onUnmounted(() => clearInterval(estTimer))

const prov = computed(() => providerState(props.card.domain, o.value?.provider_state))
const bank = computed(() => bankState(o.value?.bank_state))
// 退款中、已退款只显示 refund_fen；没有就不带金额，不拿购买金额顶替
const bankFen = computed(() => (['refund_pending', 'refunded'].includes(o.value?.bank_state) ? o.value.refund_fen : o.value?.amount_fen))
const bankText = computed(() => {
  const s = o.value?.bank_state
  const label = s === 'refund_pending' ? '退款处理中' : bank.value.label
  return s === 'unpaid' || bankFen.value == null ? label : `${label} ${yuan(bankFen.value)}`
})
const track = computed(() => TRACKS[props.card.domain] || TRACKS.food)
const curIdx = computed(() => track.value.indexOf(o.value?.provider_state))
// 后端 D21 的 original_source 是付款来源引用（如 debit、pot:…），不是展示文字；只有带 label 时才写出来
const refundTo = computed(() => {
  const s = o.value?.original_source ?? est.value?.original_source ?? lastSource.value
  return (typeof s === 'object' && (s?.label || s?.masked_label)) || '原付款账户'
})
// 售后按钮：已送达的外卖、已取消／已退货、已在退款或已退款的订单不显示
const canAfterSale = computed(() => {
  const x = o.value
  if (!x || x.bank_state !== 'paid') return false
  return isFood.value ? !['delivered', 'cancelled'].includes(x.provider_state)
    : !['cancelled', 'return_accepted', 'returned'].includes(x.provider_state)
})
const afterLabel = computed(() => (isFood.value ? '取消订单' : '申请退货'))

function clearEstimate() {
  est.value = null
  clearInterval(estTimer)
}
async function askEstimate() {
  if (busy.value) return
  busy.value = 'estimate'
  try {
    est.value = stampTtl(await foodShopApi.cancelQuote(props.card.order_id))
    lastSource.value = est.value.original_source ?? lastSource.value
    now.value = Date.now()
    clearInterval(estTimer)
    estTimer = setInterval(() => { now.value = Date.now() }, 1000)
  } catch (e) {
    showToast(e.message)
  } finally {
    busy.value = ''
  }
}
const estExpired = computed(() => !!est.value && leftMs(est.value, now.value) <= 0)
const estLead = computed(() => {
  if (!est.value) return ''
  if (isFood.value) return est.value.cancellable ? '餐厅还没开始制作，可以取消。' : '餐厅已开始制作，这一单不能取消。'
  if (!est.value.cancellable) return '这一单现在不能退货。'
  return o.value?.provider_state === 'shipped' ? '商品已发货，可以申请退货。' : '可以申请退货。'
})

async function submit() {
  const q = est.value
  if (!q?.cancellable || submitted.value || busy.value) return
  if (!canAfterSale.value) { clearEstimate(); return } // 订单状态已变，不能再提交
  now.value = Date.now()
  if (estExpired.value) return // 估算过期：框里换成「估算已过期」，不生成确认卡
  if (!pending || pending.body.ref !== q.quote_ref || pending.body.ref_version !== q.version) {
    pending = { id: newRequestId(), body: { operation: isFood.value ? 'food.cancel' : 'shop.return',
      ref: q.quote_ref, ref_version: q.version, session_id: scene?.sessionId?.() ?? null } }
  }
  busy.value = 'submit'
  try {
    const out = await propose({ ...pending.body, request_id: pending.id })
    pending = null
    submitted.value = true
    emit('outcome', { cards: [{ type: 'confirm', ...out.card }], trace: out.trace_id })
  } catch (e) {
    if (e.status && e.status < 500) pending = null
    showToast(e.status && e.status < 500 ? e.message : '网络中断，没有确认是否已生成，请重试')
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <div class="card life-order" data-testid="life-order-card">
    <div class="card-title"><span>{{ isFood ? '午餐订单' : '网购订单' }}</span>
      <span v-if="o && prov.label" class="lab" data-testid="order-badge">{{ prov.label }}</span></div>

    <div v-if="phase === 'loading'" class="state" role="status"><van-loading size="16" />正在读取订单</div>
    <div v-else-if="phase === 'missing'" class="state" data-testid="order-missing">没有找到这笔订单。</div>
    <template v-else-if="phase === 'error'">
      <div class="state">暂时查不到最新状态，请稍后点刷新。银行扣款结果以回执为准。</div>
      <van-button size="small" class="b38 block" :loading="busy === 'refresh'" :disabled="!!busy" @click="load">刷新状态</van-button>
    </template>

    <template v-else-if="o">
      <div class="lane" data-testid="bank-lane"><span class="who"><i class="dot" :class="bank.tone" />银行</span>
        <span class="st" :class="bank.tone">{{ bankText }}</span></div>
      <div class="lane" data-testid="provider-lane"><span class="who"><i class="dot" :class="o.stale ? 'y' : prov.tone" />{{ svc }}</span>
        <span class="st">{{ prov.label }}</span></div>
      <ol v-if="curIdx >= 0 && !est" class="track" :aria-label="`${svc}进度`" data-testid="order-track">
        <li v-for="(s, i) in track" :key="s" class="nd" :class="{ done: i < curIdx, cur: i === curIdx }"
            :aria-current="i === curIdx ? 'step' : undefined">
          <i class="dot" />{{ providerState(card.domain, s).label }}</li>
      </ol>
      <div v-if="o.stale" class="note yellow" role="status" data-testid="order-stale">
        <span>{{ svc }}服务暂时无法查询，显示的是 {{ stamp(o.as_of) }} 的状态。银行扣款结果不受影响。</span></div>
      <div v-if="o.bank_state === 'refund_pending'" class="note yellow" role="status" data-testid="after-sale">
        <span>{{ isFood ? '取消申请' : '退货申请' }}已受理，{{ bankFen != null ? `${yuan(bankFen)} ` : '' }}退款处理中，到账后这里会显示「已退款」。</span></div>
      <div v-else-if="o.bank_state === 'refunded'" class="note green" role="status" data-testid="after-sale">
        <span>{{ bankFen != null ? `${yuan(bankFen)} ` : '款项' }}已退回{{ refundTo }}。</span></div>

      <template v-if="!est && o.bank_state === 'paid'">
        <div class="divider" />
        <div v-if="o.provider_order_ref" class="row"><span class="k">{{ svc }}订单号</span><span class="v num">{{ o.provider_order_ref }}</span></div>
        <div v-if="o.summary" class="row"><span class="k">{{ isFood ? '餐品' : '商品' }}</span><span class="v">{{ o.summary }}</span></div>
        <div v-if="o.item?.delivery_window" class="row"><span class="k">预计送达</span>
          <span class="v num">{{ windowLabel(o.item.delivery_window, { days: !isFood }) }}</span></div>
        <div class="row"><span class="k">金额</span><span class="v num">{{ yuan(o.amount_fen) }}</span></div>
      </template>

      <template v-if="est">
        <div v-if="!est.cancellable" class="note plain" data-testid="order-estimate"><span>{{ estLead }}</span></div>
        <div v-else-if="estExpired && !submitted" class="note plain" data-testid="order-estimate"><span>估算已过期，请重新查询。</span></div>
        <div v-else class="box est" data-testid="order-estimate">
          <div class="box-hd"><span>{{ isFood ? '取消估算' : '退货估算' }}</span></div>
          <div class="box-text">{{ estLead }}</div>
          <div class="row"><span class="k">{{ isFood ? '手续费' : '退货运费' }}</span><span class="v num">{{ yuan(est.fee_fen) }}</span></div>
          <div class="row"><span class="k">预计退回</span><span class="v num strong">{{ yuan(est.refund_fen) }}</span></div>
          <div class="row"><span class="k">退回到</span><span class="v">{{ refundTo }}</span></div>
        </div>
        <div v-if="submitted" class="note plain" role="status" data-testid="estimate-submitted">
          <span>已生成{{ isFood ? '取消' : '退货' }}确认卡，请在下方确认。</span></div>
        <div class="btns">
          <template v-if="submitted">
            <van-button size="small" class="b38" :loading="busy === 'refresh'" :disabled="!!busy" @click="load">刷新状态</van-button>
          </template>
          <van-button v-else-if="!est.cancellable" size="small" class="b38" @click="clearEstimate">知道了</van-button>
          <template v-else-if="estExpired">
            <van-button size="small" class="b38" @click="clearEstimate">{{ isFood ? '不取消' : '不退货' }}</van-button>
            <van-button size="small" type="danger" class="b38" :loading="busy === 'estimate'" :disabled="!!busy" @click="askEstimate">重新查询</van-button>
          </template>
          <template v-else>
            <van-button size="small" class="b38" @click="clearEstimate">{{ isFood ? '不取消' : '不退货' }}</van-button>
            <van-button size="small" type="danger" class="b38" :loading="busy === 'submit'" :disabled="!!busy" @click="submit">{{ isFood ? '提交取消' : '提交退货申请' }}</van-button>
          </template>
        </div>
      </template>
      <div v-else class="btns">
        <van-button size="small" class="b38" :loading="busy === 'refresh'" :disabled="!!busy" @click="load">刷新状态</van-button>
        <van-button v-if="canAfterSale" size="small" class="b38" :loading="busy === 'estimate'" :disabled="!!busy" @click="askEstimate">{{ afterLabel }}</van-button>
      </div>
      <div v-if="o.as_of" class="meta num">状态更新于 {{ stamp(o.as_of) }} · 银行状态以回执为准，商户状态来自{{ isFood ? '外卖' : '网购' }}模拟服务</div>
    </template>
  </div>
</template>

<style scoped src="./scene.css"></style>
<style scoped>
.est { margin-top: 6px; }
</style>
