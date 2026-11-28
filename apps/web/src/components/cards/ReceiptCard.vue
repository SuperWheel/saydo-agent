<script setup>
import { computed } from 'vue'
import { icon } from '../../icons'

const props = defineProps({ card: { type: Object, required: true } })
const sources = { bank_app: '银行网页', plan: '已核身的购物计划授权' }
const factors = { face: '人脸识别（模拟）', sms: '短信验证码（模拟）', pay_password: '支付密码（演示）' }
const verificationTime = (value) => value?.slice(0, 19).replace('T', ' ')
const authorizationRows = computed(() => {
  const proof = props.card.authorization
  if (!proof) return []
  return [
    ['确认来源', sources[proof.source]],
    ['确认时间', verificationTime(proof.confirmed_at)],
    ['验证方式', proof.factors?.map((factor) => factors[factor]).filter(Boolean).join('、')],
    ['验证结果', proof.result === 'passed' ? '已通过' : null],
    ['验证时间', verificationTime(proof.verified_at)],
  ].filter(([, value]) => value)
})
</script>

<template>
  <div class="card receipt" data-testid="receipt-card">
    <div class="watermark">{{ card.watermark }}</div>
    <div class="status" :class="card.status">
      <van-icon :name="card.status === 'succeeded' ? icon('receipt-success', 'checked') : icon('receipt-pending', 'warning')" size="22" />
      <span>{{ card.status_label }}</span>
    </div>
    <div v-if="card.amount" class="money center">¥{{ card.amount }}</div>
    <div v-for="[k, v] in card.rows" :key="k" class="row"><span class="k">{{ k }}</span><span class="v">{{ v }}</span></div>
    <div v-if="authorizationRows.length" class="authorization" data-testid="receipt-authorization">
      <div v-for="[k, v] in authorizationRows" :key="k" class="row"><span class="k">{{ k }}</span><span class="v">{{ v }}</span></div>
    </div>
    <div v-if="card.status === 'unknown'" class="pending-note" role="status">
      <div v-if="card.txn_no || card.action_id">原单查询编号 {{ card.txn_no || card.action_id }}</div>
      请按回执中的原单信息向银行查询处理结果。查询期间请勿重复提交或付款。
    </div>
    <div class="meta">回执由交易系统签发，非 AI 生成 · {{ card.source }}</div>
  </div>
</template>

<style scoped>
.watermark {
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  color: var(--brand); opacity: 0.07; font-size: 26px; font-weight: 800; transform: rotate(-18deg); pointer-events: none;
}
.status {
  display: flex; align-items: center; gap: var(--space-2);
  margin: calc(-1 * var(--space-4)) calc(-1 * var(--space-4)) var(--space-3); padding: 11px var(--space-4);
  font-weight: 600; font-size: var(--fs-title); line-height: 22px;
  background: var(--green-tint); color: var(--green-ink);
}
.status .van-icon { color: var(--green-ink); }
.status:not(.succeeded) { background: var(--yellow-tint); color: var(--yellow-ink); }
.status:not(.succeeded) .van-icon { color: var(--yellow-ink); }
.center { text-align: center; margin: var(--space-1) 0 10px; padding-bottom: 10px; border-bottom: 1px solid var(--line); }
.authorization { margin-top: var(--space-2); padding-top: var(--space-2); border-top: 1px solid var(--line); }
.pending-note { margin-top: var(--space-2); font-size: var(--fs-sm); line-height: 1.55; color: var(--yellow-ink); }
</style>
