<script setup>
// 查看原单（H12）的只读小弹层：银行状态、出票状态、数据时间。5 号包订单详情合并后，
// TripTickets 会优先调 inject('scene').openOrder，这个弹层只在没有公共订单详情时使用。
import { ref, watch } from 'vue'
import { order } from '../../../scenes/travelApi'
import { BANK_STATES, TICKET_STATES, pick } from '../../../scenes/travelLabels'
import { mdhm, yuan } from '../../../scenes/travelCheckout'
import './trip.css'

const props = defineProps({ orderId: { type: String, default: '' } })
const emit = defineEmits(['close', 'read'])
// 每次读原单记一个序号：关闭、换单或重开同一单后，先发的旧请求回来直接丢弃，不覆盖新结果
const view = ref(null)
const error = ref('')
const loading = ref(false)
let seq = 0

async function load(id) {
  const my = ++seq
  view.value = null
  error.value = ''
  loading.value = true
  try {
    const r = await order(id)
    emit('read', r) // H12 会按原单补查出票、退款结果：读到后行程卡重读 D17（弹层已关也要刷新卡片）
    if (my !== seq) return
    view.value = r
  } catch (e) {
    if (my === seq) error.value = e.message
  } finally {
    if (my === seq) loading.value = false
  }
}
watch(() => props.orderId, (id) => {
  seq += 1
  view.value = null
  error.value = ''
  loading.value = false
  if (id) load(id)
})
</script>

<template>
  <van-popup :show="!!orderId" position="bottom" round closeable class="sheet-pop trip-ui" teleport="body" :style="{ maxHeight: '60%' }"
             @update:show="(v) => { if (!v) emit('close') }">
    <div class="sheet-frame" data-testid="trip-order-sheet">
      <div class="sheet-head"><div class="sheet-title">原单 {{ orderId }}</div></div>
      <div class="sheet-body">
        <van-skeleton v-if="loading" :row="3" />
        <div v-else-if="error" class="co red retry"><span>没能取到原单，请稍后重试。</span><button type="button" class="lk sm" @click="load(orderId)">重试</button></div>
        <template v-else-if="view">
          <div class="row"><span class="k">银行</span><span class="v">{{ pick(BANK_STATES, view.bank_state).label }} {{ yuan(view.amount_fen) }}</span></div>
          <div class="row"><span class="k">出票</span><span class="v">{{ pick(TICKET_STATES, view.provider_state).label }}</span></div>
          <div class="row"><span class="k">数据时间</span><span class="v">{{ mdhm(view.as_of) }}</span></div>
          <div class="cap">{{ view.stale ? '出行服务暂时没有返回最新结果，以上是最后一次查询到的状态。' : '言行按原单查询结果，不会重复扣款。' }}</div>
        </template>
      </div>
    </div>
  </van-popup>
</template>
