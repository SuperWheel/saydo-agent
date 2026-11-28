<script setup>
// 办理准备卡（type scene_checkout，规范 §6.4，REQ-0007 5.3/5.4）：选付款来源（H05），生成确认卡（H06）。
// 确认、核身、回执沿用现有 ConfirmCard / AuthCard / ReceiptCard。
// 换付款来源：点下去那一刻就把旧确认卡、核身卡在本地作废（scene.voidActions），同时调 H09 取消旧动作；
// H09 明确返回 cancelled 才能重新选来源；暂时失败（网络、401、5xx、响应不是 cancelled）旧卡保持作废，可重试 H09；
// H09 409「当前状态为 cancelled/invalidated/expired/rejected/failed，不能取消」（响应丢失后重试、或旧动作已自行结束）
// 等同已取消、没有资金变动，可以按新来源重新生成；其余 409/410/404（executing、succeeded 等，已在办理）就锁定。
// H06 错误（{detail:{code,message,ref?,...}}，code 全大写）：MODULE_DISCONNECTED 出服务未连接卡（模块在 ref）；
// SOURCE_UNAVAILABLE / SOURCE_NOT_FOUND 重新读付款来源并显示后端原因；其余 409（报价、库存、版本变化等）关闭本卡。
// request_id：一次明确操作一个；网络中断、5xx 或响应不完整后有未决提议（st.pending = { body, id }），重试原样复用它的
// body 和 request_id（后端同一 request_id 同一载荷返回原结果）；H05 这时可能因为余额被自己的待确认动作占用把原来源标成
// 不可选，不因此改选来源。只有用户主动换来源、成功或服务端明确拒绝后才用新的。
// 进度（phase、action_id、待重试的 request_id、所选来源、在途标记、待投递结果）存在卡片对象上：锁屏重进、组件重新挂载后恢复。
// H05 返回 requires_source:false（退款、零额操作）时不选付款来源：隐藏选择区，H06 不带 source_ref（带了后端 422 SOURCE_FIXED）。
// 请求在途时锁屏，组件已卸载、emit 会丢：结果先放进 st.undelivered，由挂载着的组件发出并清掉，只投递一次。
// 多笔合并（家庭水电缴所选 N 笔）：卡片带 items:[{ref,ref_version}]（H06 原样带上，不带 ref/ref_version）和
// lines:[{ref,title,subtitle,amount_fen}]（逐笔展示 + 合计行）；H05 没有批量查询，按第一笔账单读付款来源。
import { computed, inject, ref, watch } from 'vue'
import FundingPicker from '../scene/FundingPicker.vue'
import { api } from '../../api'
import { confirmCardOf, newRequestId, propose } from '../../sceneApi'
import { clockHm, fen, moduleLabel } from '../../sceneLabels'
import { deadlineOf } from '../../scenes/ttl'

const props = defineProps({ card: { type: Object, required: true } })
// 报价到期：场景卡推来时已 stamp 过就用它的 deadline_ms；没有就在首次挂载时按 expires_in_s（缺省才用 expires_at）换算一次，存在卡上
if (props.card.deadline_ms == null && (props.card.expires_in_s != null || props.card.expires_at)) props.card.deadline_ms = deadlineOf(props.card)
const emit = defineEmits(['outcome'])
const scene = inject('scene', null)

const MODULE_DISCONNECTED = 'MODULE_DISCONNECTED'
const SOURCE_CODES = ['SOURCE_UNAVAILABLE', 'SOURCE_NOT_FOUND']
const VOID_NOW = '已换付款来源，这张确认卡作废'
const VOID_CANCELLED = '已换付款来源，这张确认卡作废，没有发生资金变动'

if (!props.card._checkout) {
  props.card._checkout = {
    phase: 'select', // select | generated | cancelling | cancel_failed | changing | locked | closed
    sourceRef: '', usedSource: '', usedLabel: '', actionId: '', pending: null, noSource: false,
    closedText: '', closedRed: false, lockedText: '',
    busy: false, undelivered: null,
  }
}
const st = props.card._checkout
const busy = computed(() => !!st.busy)
const netError = ref('')
const sources = ref([])
const picker = ref(null)

const multi = computed(() => Array.isArray(props.card.items) && props.card.items.length > 0)
const fundRef = computed(() => props.card.ref || props.card.items?.[0]?.ref || '')
const lines = computed(() => props.card.lines || [])
const sourceName = (ref) => sources.value.find((s) => s.source_ref === ref)?.masked_label || ''
const feeLine = computed(() => {
  const parts = []
  if (props.card.fees_fen) parts.push(`含${props.card.fees_label || '费用'} ${fen(props.card.fees_fen)}`)
  const until = clockHm(props.card.deadline_ms)
  if (until) parts.push(`报价 ${until} 前有效`)
  return parts.join(' · ')
})
// 待投递的 outcome：挂载后（含重新挂载）发出一次并清掉
watch(() => st.undelivered, (out) => {
  if (!out) return
  st.undelivered = null
  emit('outcome', out)
}, { immediate: true, flush: 'post' })

const picking = computed(() => st.phase === 'select' || st.phase === 'changing')
const canSubmit = computed(() => (st.noSource || !!st.sourceRef) && !busy.value
  && (st.phase === 'select' || (st.phase === 'changing' && st.sourceRef !== st.usedSource)))
function onLoaded(list, r) {
  sources.value = list
  st.noSource = r?.requires_source === false
}

async function generate() {
  if (!canSubmit.value) return
  const want = st.noSource ? undefined : st.sourceRef
  if (!st.pending || st.pending.body.source_ref !== want) {
    const body = multi.value
      ? { operation: props.card.operation, items: props.card.items, session_id: scene?.sessionId?.() ?? null }
      : {
          operation: props.card.operation,
          ref: props.card.ref,
          ref_version: props.card.ref_version,
          session_id: scene?.sessionId?.() ?? null,
        }
    if (want) body.source_ref = want
    if (props.card.grant_ref) body.grant_ref = props.card.grant_ref
    if (props.card.trip_id) body.trip_id = props.card.trip_id
    st.pending = { body, id: newRequestId() }
  }
  const { body, id } = st.pending
  st.busy = true
  netError.value = ''
  try {
    const out = await propose({ ...body, request_id: id })
    st.pending = null
    st.actionId = out.action_id
    st.usedSource = body.source_ref
    st.usedLabel = sourceName(body.source_ref)
    st.phase = 'generated'
    st.undelivered = { cards: [confirmCardOf(out)], trace: out.trace_id }
  } catch (e) {
    if (!e.status || e.status >= 500) {
      netError.value = '网络中断，没有确认是否已生成，请重试'
      return
    }
    st.pending = null
    const detail = e.data?.detail
    // detail 可能是 {code,message} 或一句中文（如多笔合并时「有账单在确认前发生变化…」），都照原文显示
    const backendMsg = typeof detail?.message === 'string' ? detail.message : typeof detail === 'string' ? detail : ''
    if (e.status === 409 && e.code === MODULE_DISCONNECTED) {
      const module = e.module || e.ref
      const name = moduleLabel(module)
      st.closedText = `${name}服务未连接，这一单没有提交`
      st.phase = 'closed'
      st.undelivered = { cards: [{
        type: 'mcp_gap', module, required: true,
        text: backendMsg || `${name}服务当前未连接，这一单没有提交，也没有扣款。`,
      }] }
    } else if (SOURCE_CODES.includes(e.code)) {
      netError.value = backendMsg || '这个付款来源现在不能用，请重新选择'
      picker.value?.reload()
    } else if (e.status === 409) {
      if (e.code === 'ALREADY_SUBMITTED') st.orderId = e.ref
      st.closedRed = true
      st.closedText = backendMsg || '报价已变化，这一单没有提交。请回到候选重新选择。'
      st.phase = 'closed'
    } else {
      netError.value = e.message
    }
  } finally {
    st.busy = false
  }
}

function changeSource() {
  if (busy.value || st.phase !== 'generated') return
  scene?.voidActions?.([st.actionId], VOID_NOW) // 先在本地作废，旧卡立刻不能再点
  cancelOld()
}

// H09：只有明确返回 cancelled，或 409 说旧动作已是不会再扣款的终态（auth/actions.py::cancel 的
// 「当前状态为 {status}，不能取消」），才算取消成功。其余 409/410/404 = 已在办理，锁定；
// 其余（网络、401、5xx、响应不是 cancelled）是暂时失败，旧卡保持作废，显示「重试」再调 H09
const ENDED_NO_MOVE = /当前状态为 (cancelled|invalidated|expired|rejected|failed)(?![a-z_])/
async function cancelOld() {
  if (busy.value || (st.phase !== 'generated' && st.phase !== 'cancel_failed')) return
  const old = st.actionId
  st.busy = true
  st.phase = 'cancelling'
  try {
    const out = await api.cancel(old)
    if (out?.status === 'cancelled') {
      scene?.voidActions?.([old], VOID_CANCELLED)
      st.phase = 'changing'
    } else {
      st.phase = 'cancel_failed'
    }
  } catch (e) {
    if (e.status === 409 && ENDED_NO_MOVE.test(e.message || '')) {
      scene?.voidActions?.([old], VOID_CANCELLED)
      st.phase = 'changing'
    } else if ([404, 409, 410].includes(e.status)) {
      st.phase = 'locked'
      st.lockedText = '原确认卡已在办理，不能再换付款来源'
    } else {
      st.phase = 'cancel_failed'
    }
  } finally {
    st.busy = false
  }
}
</script>

<template>
  <div class="card checkout" :class="{ closed: st.phase === 'closed' }" data-testid="checkout-card">
    <div class="card-title">
      <span>{{ card.title }}</span>
      <van-tag size="medium" class="hd-tag">还未付款</van-tag>
    </div>
    <div class="amount">
      <div class="money">{{ fen(card.amount_fen) }}</div>
      <div v-if="feeLine" class="caption">{{ feeLine }}</div>
    </div>
    <template v-if="multi">
      <div v-for="l in lines" :key="l.ref" class="bl" data-testid="checkout-line">
        <div class="h"><span>{{ l.title }}</span><span class="m">{{ fen(l.amount_fen) }}</span></div>
        <div v-if="l.subtitle" class="s">{{ l.subtitle }}</div>
      </div>
      <div class="sum" data-testid="checkout-sum"><span>合计 {{ card.items.length }} 笔</span><b>{{ fen(card.amount_fen) }}</b></div>
    </template>
    <div v-for="[k, v] in card.rows || []" :key="k" class="row"><span class="k">{{ k }}</span><span class="v">{{ v }}</span></div>

    <div v-show="!st.noSource">
      <h4 class="sec">付款来源</h4>
      <FundingPicker ref="picker" v-model="st.sourceRef" :operation="card.operation" :ref-id="fundRef" :disabled="!picking || busy"
                     :keep="!!st.pending" @loaded="onLoaded" />
      <div class="callout plain">默认用借记卡付款。心愿罐只有你主动选择时才会用于这一单。</div>
    </div>

    <div v-if="st.phase === 'closed'" class="done-mask" :class="{ red: st.closedRed }" role="status">
      {{ st.closedText }}
      <button v-if="st.orderId" type="button" class="link" @click="scene?.openOrder(st.orderId)">查看原单 ›</button>
    </div>
    <template v-else-if="['generated', 'cancelling', 'cancel_failed', 'locked'].includes(st.phase)">
      <div class="state">
        <span v-if="st.noSource">已生成确认卡</span>
        <span v-else>已按 {{ st.usedLabel || sourceName(st.usedSource) || '所选来源' }} 生成确认卡</span>
        <button v-if="!st.noSource && (st.phase === 'generated' || st.phase === 'cancelling')" type="button" class="link" :disabled="busy"
                @click="changeSource">换付款来源</button>
      </div>
      <div v-if="st.phase === 'locked'" class="callout yellow" role="status">{{ st.lockedText }}</div>
      <div v-if="st.phase === 'cancel_failed'" class="state">
        <span class="err-inline" role="alert">取消原确认卡没有完成，请重试</span>
        <button type="button" class="link" :disabled="busy" @click="cancelOld">重试</button>
      </div>
    </template>
    <template v-else>
      <van-button class="go" type="danger" size="small" block :loading="busy" :disabled="!canSubmit && !busy" @click="generate">
        {{ st.phase === 'changing' ? '按新来源重新生成' : '生成确认卡' }}
      </van-button>
      <p v-if="netError" class="err" role="alert">{{ netError }}</p>
    </template>
  </div>
</template>

<style scoped>
.card.checkout { --hd-bg: var(--brand-soft); --hd-ink: var(--brand-strong); }
.card.checkout.closed { --hd-bg: var(--void-tint); --hd-ink: var(--ink-2); }
.card.checkout:not(.closed) .hd-tag { background: var(--surface); color: var(--brand-strong); }
.amount { margin: 2px 0 var(--space-2); padding-bottom: 10px; border-bottom: 1px solid var(--line); }
.amount:has(+ .bl) { margin-bottom: 0; }
.bl { padding: var(--space-3) 0; }
.bl + .bl { border-top: 1px solid var(--line-soft); }
.bl .h { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-2); font-size: var(--fs-body); line-height: 21px; font-weight: 600; }
.bl .m { font-size: var(--fs-title); line-height: 22px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.bl .s { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: var(--space-1); }
.sum { display: flex; align-items: baseline; justify-content: space-between; padding: var(--space-3) 0 var(--space-1); border-top: 1px solid var(--line); font-size: var(--fs-body); line-height: 21px; }
.sum b { font-size: 17px; line-height: 24px; font-weight: 700; font-variant-numeric: tabular-nums; }
.caption { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: 2px; }
.sec { margin: var(--space-3) 0 6px; font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); }
.callout { margin-top: var(--space-3); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); font-size: var(--fs-sm); line-height: 20px; }
.callout.plain { background: var(--surface-2); color: var(--muted); }
.callout.yellow { background: var(--yellow-tint); color: var(--yellow-ink); }
.done-mask.red { border-color: transparent; background: var(--red-soft); color: var(--red-ink); }
.go { margin-top: 14px; height: 38px; }
.state {
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); margin-top: 14px;
  font-size: var(--fs-sm); line-height: 20px; color: var(--ink);
}
.link { flex: none; padding: 0; border: 0; background: none; font: inherit; font-size: var(--fs-sm); color: var(--brand); cursor: pointer; }
.err-inline { color: var(--red-ink); }
.err { margin: var(--space-2) 0 0; font-size: var(--fs-xs); line-height: 18px; color: var(--red-ink); }
</style>
