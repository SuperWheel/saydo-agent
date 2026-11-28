<script setup>
// 关注与意向（适配后的 D17 alerts[] + intents[]）：开售提醒、余位提醒（只读，D18/D19）；机构候补、免费预留、预售订金（撤回、补尾款经选票弹层报价后推 scene_checkout）。
// 提醒行只有「撤回提醒」，机构意向行只有「撤回候补／撤回预留／撤回预订」，两类撤回不混在一个按钮里。
import { reactive, ref } from 'vue'
import { showConfirmDialog, showToast } from 'vant'
import { INTENT_KINDS, INTENT_STATES, PROVIDER_LABEL, pick } from '../../../scenes/travelLabels'
import { mdhm, yuan } from '../../../scenes/travelCheckout'
import { withdrawAlert } from '../../../scenes/travelApi'
import TripOrderSheet from './TripOrderSheet.vue'

const props = defineProps({
  tripId: { type: String, required: true },
  intents: { type: Array, default: () => [] },
  options: { type: Array, default: () => [] }, // 当前条件、当前版本下的 D15 候选：去购票只能用这些
  known: { type: Array, default: () => [] }, // 读到过的全部候选：显示班次、撤回和补尾款（后端按原意向的条件核对）
  ticketedPassengers: { type: Array, default: () => [] }, // 已有有效车票的乘客
  ticketed: { type: Boolean, default: false }, // 已出票：仍有资金承诺的预售单独提示，操作收进「去处理」
  offline: { type: Boolean, default: false }, // 出行未连接：只看不办，不出任何操作
})
const emit = defineEmits(['outcome', 'changed', 'buy', 'act'])

const busy = reactive({}) // intent_id → 正在办的操作
const opened = ref({}) // 出票后点「去处理」展开的预售意向
const orderId = ref('') // 查看原单（H12）

const optionOf = (it) => props.known.find((o) => o.offer_ref === it.offer_ref) || props.options.find((o) => o.offer_ref === it.offer_ref)
const provider = (it) => `${PROVIDER_LABEL[optionOf(it)?.mode] || '供应方'}（模拟）`
const kindOf = (it) => pick(INTENT_KINDS, it.kind)
const stateOf = (it) => pick(INTENT_STATES, it.state)
const isAlert = (it) => !!INTENT_KINDS[it.kind]?.alert
// 去购票按当前条件下单，班次必须在当前 D15 里；撤回、补尾款按原意向的条件办，读到过这一班（席别、供应方）就行
// 现在不符合条件（如预算调低）、这位乘客已有车票或正在出票时都不能去购票
const canBuy = (it) => {
  const o = props.options.find((x) => x.offer_ref === it.offer_ref)
  return !!o?.provider_ref && o.eligible !== false && !props.ticketedPassengers.includes(it.passenger_ref)
}
const canAct = (it) => !!optionOf(it)?.provider_ref
// 已兑现且付过钱（预售订金、收费候补押金）：后端只接受按原单补余款（balance），不能另买一张全价票
const paidReady = (it) => it.state === 'ready' && (it.deposit_fen || 0) > 0
// 这位乘客已有有效车票时不能再补余款出票（后端 ALREADY_TICKETED），只留撤回
const canBalance = (it) => paidReady(it) && it.balance_due_fen != null && !props.ticketedPassengers.includes(it.passenger_ref)
// 尾款要靠原班次票价算；找不到原班次时不写金额，免得写成不用再付
const due = (it) => (it.balance_due_fen != null ? ` ${yuan(it.balance_due_fen)}` : '')
const balanceText = (it) => `${it.kind === 'presale' ? '补尾款' : '补余款'} ${yuan(it.balance_due_fen)}`

function desc(it) {
  const st = it.state
  if (st === 'expired') return isAlert(it) ? '已过期，不再提醒你。' : it.deposit_fen ? '已过期，请按原单条款撤回取回订金。' : '已过期，席位已释放，没有扣款。'
  if (st === 'withdrawn') return isAlert(it) ? '已撤回，不再提醒你。' : '已撤回。'
  if (st === 'closed') return '同一行程已出票，这条提醒自动结束。'
  if (st === 'fulfilled') return '已按这条意向出票。'
  if (st === 'notified') return it.kind === 'on_sale_alert' ? '已开售，可以重新查票价购票。' : '已有余位，可以重新查票价购票。'
  switch (it.kind) {
    case 'on_sale_alert': {
      const at = optionOf(it)?.sale_at
      return `${at ? `${mdhm(at)} ` : ''}开售后提醒你重新查票价，不锁座、不扣款。`
    }
    case 'availability_alert':
      return '出现余位时提醒你，不锁座、不扣款。'
    case 'waitlist':
      if (st === 'ready' && paidReady(it)) return `${provider(it)}已为你候到席位，补余款${due(it)} 出票（票价减已付押金 ${yuan(it.deposit_fen)}）；你取消候补将损失 ${yuan(it.cancellation_loss_fen || 0)}。`
      if (st === 'ready') return `${provider(it)}已为你候到席位，可以按最新报价购票。`
      if (it.deposit_fen || it.cancellation_loss_fen) { // 收费候补：写清押金和取消损失，不写成无款
        return `已向${provider(it).replace('（模拟）', '')}登记候补，已付押金 ${yuan(it.deposit_fen || 0)}；取消候补将损失 ${yuan(it.cancellation_loss_fen || 0)}。${it.expires_at ? `候补截止 ${mdhm(it.expires_at)}。` : ''}`
      }
      return `已向${provider(it).replace('（模拟）', '')}登记无款候补，兑现前不扣款。${it.expires_at ? `候补截止 ${mdhm(it.expires_at)}。` : ''}`
    case 'hold':
      return `席位保留到 ${mdhm(it.expires_at)}，到期未购票自动释放，不收费。`
    case 'presale':
      if (props.ticketed) {
        return `这笔订金 ${yuan(it.deposit_fen)} 不随本次出票取消。不需要时请按原条款撤回，撤回将损失 ${yuan(it.cancellation_loss_fen)}。`
      }
      if (st === 'ready') return `已开售，可以补尾款${due(it)} 出票；你取消预订将损失 ${yuan(it.cancellation_loss_fen)}。`
      return `已付订金 ${yuan(it.deposit_fen)}，开售后补尾款${due(it)} 出票；你取消预订将损失 ${yuan(it.cancellation_loss_fen)}。`
    default:
      return ''
  }
}

// 出票后预售单收进「去处理」，点开才显示原条款操作
const folded = (it) => props.ticketed && it.kind === 'presale' && !opened.value[it.intent_id]

async function run(it, key, fn) {
  if (busy[it.intent_id] || props.offline) return
  busy[it.intent_id] = key
  try {
    await fn()
  } catch (e) {
    showToast(e.message)
    if (e.status === 409) emit('changed') // 状态已变：按服务端重读
  } finally {
    busy[it.intent_id] = ''
  }
}

// 撤回提醒：D19，先二次确认
async function withdrawReminder(it) {
  if (busy[it.intent_id] || props.offline) return
  try {
    await showConfirmDialog({ message: '撤回后不再提醒你，确定撤回？', confirmButtonText: '撤回', cancelButtonText: '不撤回' })
  } catch { return }
  await run(it, 'withdraw', async () => {
    await withdrawAlert(props.tripId, it.alert_ref)
    showToast('已撤回')
    emit('changed')
  })
}

// 撤回机构意向、补尾款：后端要求带乘客和实名许可重新报价（D16 withdraw / balance），交给选票弹层办
const act = (it, kind) => emit('act', { kind, intent: it })

const withdrawText = { waitlist: '撤回候补', hold: '撤回预留', presale: '撤回预订' }
</script>

<template>
  <div class="sec" data-testid="trip-intents">
    <div class="sec-t"><b>关注与意向</b><span>{{ intents.length }} 项</span></div>
    <div v-for="it in intents" :key="it.intent_id" class="it" :class="{ off: stateOf(it).off }" data-testid="trip-intent">
      <div class="r1">
        <span class="bd" :class="kindOf(it).tone">{{ kindOf(it).label }}</span>
        <span class="nm">{{ it.label }}</span>
        <span class="bd" :class="stateOf(it).tone">{{ stateOf(it).label }}</span>
      </div>
      <div class="desc">{{ desc(it) }}</div>
      <!-- 过期的有款意向（订金、押金）仍要按原单条款撤回取回余款 -->
      <template v-if="(!stateOf(it).off || (it.state === 'expired' && it.deposit_fen)) && !offline">
        <div v-if="folded(it)" class="acts">
          <button type="button" class="lk sm" @click="opened[it.intent_id] = true">去处理 ›</button>
        </div>
        <div v-else-if="isAlert(it)" class="acts">
          <button type="button" class="lk sm" :disabled="!!busy[it.intent_id]" @click="withdrawReminder(it)">撤回提醒</button>
        </div>
        <div v-else-if="withdrawText[it.kind]" class="acts">
          <button type="button" class="lk sm" :disabled="!canAct(it)" @click="act(it, 'withdraw')">{{ withdrawText[it.kind] }}</button>
          <button v-if="it.kind !== 'presale' && ['held', 'ready'].includes(it.state) && !paidReady(it)" type="button" class="lk sm" :disabled="!canBuy(it)"
                  @click="emit('buy', it)">去购票</button>
          <button v-if="canBalance(it)" type="button" class="lk sm" :disabled="!canAct(it)"
                  @click="act(it, 'balance')">{{ balanceText(it) }}</button>
        </div>
      </template>
      <!-- 有款意向找不到原班次（改过日期或起终点后重新打开，D17 不带席别）或出行未连接：留原单入口，订金、押金的银行回执仍可查 -->
      <div v-if="(offline || !canAct(it)) && it.deposit_fen && it.order_id && (!stateOf(it).off || it.state === 'expired')" class="acts">
        <button type="button" class="lk sm" @click="orderId = it.order_id">查看原单 {{ it.order_id }} ›</button>
      </div>
    </div>
    <TripOrderSheet :order-id="orderId" @close="orderId = ''" @read="emit('changed')" />
  </div>
</template>

<style scoped>
.it { background: var(--surface-2); border-radius: var(--radius-sm); padding: 10px var(--space-3); min-height: 56px; display: flex; flex-direction: column; gap: var(--space-1); }
.it + .it { margin-top: 6px; }
.r1 { display: flex; align-items: center; gap: 6px; font-size: var(--fs-body); line-height: 21px; }
.nm { flex: 1; min-width: 0; font-variant-numeric: tabular-nums; }
.desc { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.acts { display: flex; justify-content: flex-end; gap: var(--space-4); }
.it.off .nm, .it.off .desc { color: var(--muted); }
</style>
