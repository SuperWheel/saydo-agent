<script setup>
// 临时替身：5 号包的公共付款卡 scene_checkout 还没合进本分支，这里只做「调 H06 生成确认卡」。
// 合并 5 号包后删掉本文件和 CardHost 里的注册行，改用 5 号包的 CheckoutCard（付款来源选择也在那里）。
import { ref } from 'vue'
import { showToast } from 'vant'
import { http, newRequestId } from './scene'
import { yuan } from '../format'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome'])
const busy = ref(false)
// 完成状态和 request_id 记在卡片对象上：聊天区重新挂载（进入凭证过期后恢复）时不会变回可再提交，重试也复用同一个 request_id
const done = ref(!!props.card.shim_done)
if (!props.card.shim_request_id) props.card.shim_request_id = newRequestId()
// 退款类操作原路退回，不传付款来源；购买类按 H05 的默认来源显式传（PRD：即时默认显式传 debit）
const REFUND_OPS = new Set(['food.cancel', 'shop.return'])

async function make() {
  if (busy.value || done.value) return
  busy.value = true
  try {
    const c = props.card
    let source_ref
    if (!REFUND_OPS.has(c.operation)) {
      const q = new URLSearchParams({ operation: c.operation, ref: c.ref })
      source_ref = (await http.get(`/api/scene/funding-sources?${q}`)).default_ref
    }
    // session_id：会话号只在 App.vue 内存里，替身拿不到；5 号包的 CheckoutCard 会带上（合并后删本文件）
    const res = await http.post('/api/scene/proposals', { operation: c.operation, ref: c.ref, ref_version: c.ref_version,
      session_id: null, request_id: c.shim_request_id, grant_ref: c.grant_ref, ...(source_ref ? { source_ref } : {}) })
    done.value = true
    c.shim_done = true
    emit('outcome', { card: res.card })
  } catch (e) {
    showToast(e.message)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="card confirm" :class="{ closed: done }" data-testid="scene-checkout-card">
    <div class="card-title"><span>{{ card.title }}</span></div>
    <div class="money">{{ yuan(card.amount_fen) }}</div>
    <div v-for="[k, v] in card.rows" :key="k" class="row"><span class="k">{{ k }}</span><span class="v">{{ v }}</span></div>
    <div v-if="done" class="done-mask">已生成确认卡</div>
    <van-button v-else type="danger" size="small" block :loading="busy" style="margin-top: 14px" @click="make">生成确认卡</van-button>
  </div>
</template>
