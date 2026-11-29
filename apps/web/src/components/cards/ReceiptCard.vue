<script setup>
import { computed, inject, ref } from 'vue'
import { icon } from '../../icons'
import { order as fetchOrder } from '../../sceneApi'
import { bankState, fen, hm, mdhm, providerName, providerState } from '../../sceneLabels'

const props = defineProps({ card: { type: Object, required: true } })
const sources = { bank_app: '银行网页', plan: '已核身的购物计划授权' }
const results = { passed: '已通过', nopwd: '免密授权，未再核身' }
const factors = { face: '人脸识别（模拟）', sms: '短信验证码（模拟）', pay_password: '支付密码（演示）' }
const verificationTime = (value) => value?.slice(0, 19).replace('T', ' ')
const authorizationRows = computed(() => {
  const proof = props.card.authorization
  if (!proof) return []
  return [
    ['确认来源', sources[proof.source]],
    ['确认时间', verificationTime(proof.confirmed_at)],
    ['验证方式', proof.factors?.map((factor) => factors[factor]).filter(Boolean).join('、')],
    ['验证结果', results[proof.result] || null],
    ['验证时间', verificationTime(proof.verified_at)],
  ].filter(([, value]) => value)
})

// 跨场景原单（REQ-0007 §6.5）：有 order_id 时可以打开订单详情；结果未定时可以按原单查一次 H12，不新建订单
const scene = inject('scene', null)
// 兼容旧回执缺少 order_id 的情况，订单号只在 rows 里的「订单号」一行。只认场景回执（banking.execute 的 receipt_rows
// 带「机构状态」行）；旧的鲜花、蛋糕回执也有「订单号」，但那是 MerchantOrder，H12 查不到，不出原单入口
// 多笔合并回执（设计稿 PayMerge ④）：items:[{ref,title,subtitle,amount_fen,order_id,provider_state}]，
// 每笔写银行已扣款和机构状态（码值按 PROVIDER_STATES.utility 转成中文），副标题带原单号；整张回执不出单个原单入口
const items = computed(() => (Array.isArray(props.card.items) && props.card.items.length ? props.card.items : null))
const money = computed(() => (props.card.amount ? `¥${props.card.amount}` : items.value && props.card.amount_fen != null ? fen(props.card.amount_fen) : ''))
const itemSub = (it) => [it.subtitle, it.order_id && !(it.subtitle || '').includes(it.order_id) ? `原单号 ${it.order_id}` : '']
  .filter(Boolean).join(' · ')
const itemState = (it) => providerState(it.domain || props.card.domain || 'utility', it.provider_state)
// 徽章写法和家庭水电卡一致：绿色 success plain、黄色 warning、灰色 default
const TONE_TAG = { green: ['success', true], yellow: ['warning', false], info: ['primary', true], neutral: ['default', false] }
const tagOf = (it) => TONE_TAG[itemState(it).tone] || TONE_TAG.neutral
const orderId = computed(() => {
  if (items.value) return ''
  if (props.card.order_id) return props.card.order_id
  const rows = props.card.rows || []
  if (!rows.some(([k]) => k === '机构状态')) return ''
  return rows.find(([k]) => k === '订单号')?.[1] || ''
})
const querying = ref(false)
const queried = ref('')
const queryError = ref('')
async function queryOrder() {
  if (querying.value || !orderId.value) return
  querying.value = true
  queryError.value = ''
  try {
    const o = await fetchOrder(orderId.value)
    const bank = `银行：${bankState(o.bank_state).label}${o.amount_fen != null ? ` ${fen(o.amount_fen)}` : ''}；${providerName(o.domain)}：`
    // 机构服务断开时状态是旧的：写停在什么时候，不写「更新」
    if (o.stale) queried.value = `${bank}服务未连接，状态停在 ${mdhm(o.as_of)}`
    else {
      const asOf = hm(o.as_of)
      queried.value = `${bank}${providerState(o.domain, o.provider_state).label}${asOf ? `，${asOf} 更新` : ''}`
    }
  } catch (e) {
    queryError.value = e.status ? `原单查询失败：${e.message}` : '网络中断，原单没有查到，请重试'
  } finally {
    querying.value = false
  }
}
</script>

<template>
  <div class="card receipt" data-testid="receipt-card">
    <div class="watermark">{{ card.watermark }}</div>
    <div class="status" :class="card.status">
      <van-icon :name="card.status === 'succeeded' ? icon('receipt-success', 'checked') : icon('receipt-pending', 'warning')" size="22" />
      <span>{{ items && card.status === 'succeeded' && card.title ? card.title : card.status_label }}</span>
    </div>
    <div v-if="money" class="money center">{{ money }}</div>
    <template v-if="items">
      <div v-for="it in items" :key="it.ref || it.order_id" class="bl" data-testid="receipt-line">
        <div class="h"><span>{{ it.title }}</span><span class="m">{{ fen(it.amount_fen) }}</span></div>
        <div v-if="itemSub(it)" class="s">{{ itemSub(it) }}</div>
        <div class="st">
          <van-tag type="success" plain>银行已扣款</van-tag>
          <van-tag v-if="it.provider_state" :type="tagOf(it)[0]" :plain="tagOf(it)[1]">{{ itemState(it).label }}</van-tag>
        </div>
      </div>
    </template>
    <div v-for="[k, v] in card.rows" :key="k" class="row"><span class="k">{{ k }}</span><span class="v">{{ v }}</span></div>
    <div v-if="authorizationRows.length" class="authorization" data-testid="receipt-authorization">
      <div v-for="[k, v] in authorizationRows" :key="k" class="row"><span class="k">{{ k }}</span><span class="v">{{ v }}</span></div>
    </div>
    <div v-if="card.status === 'unknown'" class="pending-note" role="status">
      <div v-if="card.txn_no || card.action_id">原单查询编号 {{ card.txn_no || card.action_id }}</div>
      请按回执中的原单信息向银行查询处理结果。查询期间请勿重复提交或付款。
      <div v-if="queried" class="queried" data-testid="receipt-order-state">{{ queried }}</div>
    </div>
    <template v-if="card.status === 'unknown' && orderId">
      <van-button class="query" size="small" block :loading="querying" @click="queryOrder">查询原单</van-button>
      <p v-if="queryError" class="query-err" role="alert">{{ queryError }}</p>
    </template>
    <div v-if="orderId" class="to-order">
      <button type="button" class="link" @click="scene?.openOrder(orderId)">查看原单 ›</button>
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
.center:has(+ .bl) { margin-bottom: 0; }
.bl { position: relative; padding: var(--space-3) 0; }
.bl + .bl { border-top: 1px solid var(--line-soft); }
.bl .h { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-2); font-size: var(--fs-body); line-height: 21px; font-weight: 600; }
.bl .m { font-size: var(--fs-title); line-height: 22px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.bl .s { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: var(--space-1); }
.bl .st { display: flex; flex-wrap: wrap; gap: var(--space-2); margin-top: var(--space-2); }
.authorization { margin-top: var(--space-2); padding-top: var(--space-2); border-top: 1px solid var(--line); }
.pending-note { margin-top: var(--space-2); font-size: var(--fs-sm); line-height: 1.55; color: var(--yellow-ink); }
.queried { margin-top: var(--space-1); font-weight: 600; }
.query { position: relative; margin-top: var(--space-2); height: 38px; }
.query-err { margin: var(--space-1) 0 0; font-size: var(--fs-xs); line-height: 18px; color: var(--red-ink); }
.to-order { position: relative; display: flex; justify-content: flex-end; margin-top: var(--space-2); }
.link { padding: 0; border: 0; background: none; font: inherit; font-size: var(--fs-sm); line-height: 20px; color: var(--brand); cursor: pointer; }
</style>
