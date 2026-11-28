<script setup>
// 资料分享卡（type disclosure，规范 §6.3，REQ-0007 5.3）：只问「把哪份资料分享给谁」，和付款确认、银行核身分开。
// 结束后关闭，把结果发回对话：selection { type:'disclosure', context_ref, grant_ref } 或 { …, withheld:true }。
import { computed, ref } from 'vue'
import DisclosurePanel from '../scene/DisclosurePanel.vue'
import { clockHm, hm } from '../../sceneLabels'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['select'])

// 结果和关闭文案存在卡片对象上（App 的 messages 里的卡是可变对象）：锁屏重进、组件重新挂载后恢复
const result = ref(props.card._disclosure_result || null)
const what = computed(() => (props.card.kind === 'passenger' ? '乘客信息' : '地址'))
const doneText = computed(() => {
  if (props.card.closed_label) return props.card.closed_label
  if (!result.value) return ''
  if (result.value.withheld) return '已拒绝分享，只保留可浏览的候选，这一单不会提交'
  const until = Number.isFinite(result.value.deadline_ms) ? clockHm(result.value.deadline_ms) : hm(result.value.expires_at)
  return `已同意向 ${props.card.recipient_label} 分享${what.value}${until ? `，有效至 ${until}` : ''}`
})

function onDone(r) {
  result.value = r
  props.card._disclosure_result = r
  props.card.closed_label = doneText.value
  const selection = r.withheld
    ? { type: 'disclosure', context_ref: props.card.context_ref, withheld: true }
    : { type: 'disclosure', context_ref: props.card.context_ref, grant_ref: r.grant_ref }
  emit('select', { label: '资料分享', detail: r.withheld ? '不分享' : `同意分享${what.value}`, selection })
}
</script>

<template>
  <div class="card disclosure" :class="{ closed: doneText }" data-testid="disclosure-card">
    <div class="card-title">
      <span>资料分享</span>
      <van-tag size="medium" class="hd-tag">单独授权</van-tag>
    </div>
    <div v-if="doneText" class="done-mask" role="status">{{ doneText }}</div>
    <DisclosurePanel v-else :card="card" @done="onDone" />
  </div>
</template>

<style scoped>
.card.disclosure { --hd-bg: var(--brand-soft); --hd-ink: var(--brand-strong); }
.card.disclosure.closed { --hd-bg: var(--void-tint); --hd-ink: var(--ink-2); }
.card.disclosure:not(.closed) .hd-tag { background: var(--surface); color: var(--brand-strong); }
</style>
