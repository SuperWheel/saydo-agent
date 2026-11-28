<script setup>
// 已购车票（D17 tickets[]）：银行事实和出票状态分两行；退票后「退款申请」和「银行到账」也分两行，受理不等于到账。
// 银行已扣但票号没回时只给「查看原单」，不出现重新购买。
import { computed, inject, ref } from 'vue'
import { BANK_STATES, TICKET_STATES, pick } from '../../../scenes/travelLabels'
import { hm, md, yuan } from '../../../scenes/travelCheckout'
import TripOrderSheet from './TripOrderSheet.vue'

const props = defineProps({
  tickets: { type: Array, default: () => [] },
  asOf: { type: String, default: '' },
  stale: { type: Boolean, default: false },
  offline: { type: Boolean, default: false }, // 出行未连接：车票只读，只留查看原单
})
const emit = defineEmits(['aftersale', 'changed'])
const scene = inject('scene', null)
const orderId = ref('')

const stateOf = (t) => pick(TICKET_STATES, t.provider_state)
const waiting = (t) => t.bank_state === 'paid' && !t.ticket_ref && !stateOf(t).off
const anyWaiting = computed(() => props.tickets.some(waiting))
const refundedLike = (t) => ['refunded', 'refund_accepted'].includes(t.provider_state) || t.refund_state === 'accepted'
// 退款申请看机构：退票受理 / 已退票 / refund_state=accepted 都算已受理
const refundAccepted = (t) => t.refund_state === 'accepted' || ['refund_accepted', 'refunded'].includes(t.provider_state)
function bankText(t) {
  if (t.change_refund_fen) { // 改到更便宜的班次：差价扣手续费后退回，退差也分处理中和已到账
    return `原票 ${yuan(t.amount_fen)} · 退差 ${yuan(t.change_refund_fen)} ${t.bank_state === 'refunded' ? BANK_STATES.refunded.arrival : BANK_STATES.refund_pending.arrival}`
  }
  if (t.bank_state === 'paid') return t.additional_fen ? `原票 ${yuan(t.amount_fen)} + 补差 ${yuan(t.additional_fen)}` : `已扣 ${yuan(t.amount_fen)}`
  return pick(BANK_STATES, t.bank_state).label
}
// 银行到账只看 bank_state：已退 → 已到账 ¥320（green），其余都是处理中（yellow）
function arrival(t) {
  if (t.bank_state === 'refunded') return { text: `${BANK_STATES.refunded.arrival} ${yuan(t.refund_fen)}`, tone: 'green' }
  return { text: BANK_STATES.refund_pending.arrival, tone: 'yellow' }
}
function openOrder(id) {
  if (scene?.openOrder) scene.openOrder(id) // 5 号包合并后用公共订单详情
  else orderId.value = id
}
</script>

<template>
  <div class="sec" data-testid="trip-tickets">
    <div class="sec-t"><b>已购车票</b><span v-if="stale && asOf">数据截至 {{ hm(asOf) }}</span></div>
    <div v-for="t in tickets" :key="t.order_id + (t.ticket_ref || '')" class="tk" :class="{ off: stateOf(t).off }" data-testid="trip-ticket">
      <div class="r1"><span class="nm">{{ t.service_no }} {{ t.class_label }}</span><span class="bd" :class="stateOf(t).tone">{{ stateOf(t).label }}</span></div>
      <div class="r2">
        {{ md(t.depart_at) }} {{ hm(t.depart_at) }} {{ t.from_label }} → {{ hm(t.arrive_at) }} {{ t.to_label }} ·
        {{ t.provider_state === 'changed' && t.replaced_by ? `已换成 ${t.replaced_by}` : t.passenger_label }}
      </div>
      <template v-if="refundedLike(t)">
        <div v-if="t.fee_fen != null" class="row"><span class="k">退票手续费</span><span class="v">{{ yuan(t.fee_fen) }}</span></div>
        <div class="row"><span class="k">退款申请</span><span class="v">{{ refundAccepted(t) ? '已受理' : '处理中' }} {{ yuan(t.refund_fen) }}</span></div>
        <div class="row"><span class="k">银行到账</span><span class="v"><span class="bd" :class="arrival(t).tone">{{ arrival(t).text }}</span></span></div>
      </template>
      <template v-else-if="t.provider_state !== 'changed'">
        <div class="row"><span class="k">银行</span><span class="v">{{ bankText(t) }}</span></div>
        <div class="row"><span class="k">出票</span><span class="v">{{ t.ticket_no ? `票号 ${t.ticket_no}` : t.ticket_ref ? '已出票' : '处理中，票号还没有返回' }}</span></div>
        <div v-if="t.door_arrival" class="row">
          <span class="k">到会场</span>
          <span class="v">{{ hm(t.door_arrival) }}{{ t.additional_fen != null ? ' · 已按新到站时间重算' : t.transfer_fen ? ` · 接驳 ${yuan(t.transfer_fen)} 另付` : '' }}</span>
        </div>
        <div v-if="waiting(t)" class="acts">
          <button type="button" class="lk sm" @click="openOrder(t.order_id)">查看原单 {{ t.order_id }} ›</button>
        </div>
        <div v-else-if="t.provider_state === 'issued' && t.ticket_ref && !offline" class="acts">
          <button type="button" class="lk sm" @click="emit('aftersale', t)">退票或改签</button>
        </div>
      </template>
    </div>
    <div v-if="anyWaiting" class="cap tip">不要重新购买。言行会按原单向出行服务查询结果，票号返回后这里自动更新。</div>
    <div v-if="tickets.some((t) => refundedLike(t))" class="cap tip">退款原路退回原付款账户。受理后，银行到账可能还需要一段时间。</div>
    <TripOrderSheet :order-id="orderId" @close="orderId = ''" @read="emit('changed')" />
  </div>
</template>

<style scoped>
.tk { background: var(--surface-2); border-radius: var(--radius-sm); padding: 10px var(--space-3); display: flex; flex-direction: column; gap: 2px; }
.tk + .tk { margin-top: 6px; }
.r1 { display: flex; align-items: center; gap: 6px; font-size: var(--fs-body); line-height: 21px; font-weight: 600; }
.nm { flex: 1; min-width: 0; font-variant-numeric: tabular-nums; }
.r2 { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); font-variant-numeric: tabular-nums; }
.tk .row { padding: 2px 0; font-size: var(--fs-sm); line-height: 20px; }
.acts { display: flex; justify-content: flex-end; margin-top: var(--space-1); }
.tk.off .r1, .tk.off .r2 { color: var(--muted); }
.tip { margin-top: 6px; }
</style>
