// 跨场景公共 H 接口（REQ-0007 决定 5）：付款来源、生成确认卡、订单、本人档案、资料分享。
// 6/7/8 号工作包的 D 接口放各自的 src/scenes/<场景>Api.js，不改这里。错误对象由 api.js 统一解析（err.status/code/ref…）。
import { http } from './api'

const enc = encodeURIComponent

// 200 但响应体读不出或缺关键字段（api.js 把读不出的 JSON 当成 {}）：抛一个没有 status 的错误，
// 调用方按网络中断处理，用同一个 request_id 重试
function incomplete() {
  return Object.assign(new Error('响应不完整，没有确认是否已处理'), { incomplete: true })
}
function check(ok) {
  return (r) => {
    if (!r || typeof r !== 'object' || !ok(r)) throw incomplete()
    return r
  }
}

// 只带有值的参数
function qs(params = {}) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, v)
  const s = p.toString()
  return s ? `?${s}` : ''
}

// 一次明确操作生成一次，网络重试复用；换来源、换报价必须重新生成
export function newRequestId() {
  try {
    if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  } catch { /* 非安全上下文没有 randomUUID */ }
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}${Math.random().toString(36).slice(2, 6)}`
}

// H05 本动作实际可选的本人卡、罐：{ default_ref:'debit', sources[{source_ref:'debit'|'pot:<心愿罐号>',type,masked_label,available_fen,eligible,reason}] }
export const fundingSources = (operation, ref) => http.get(`/api/scene/funding-sources${qs({ operation, ref })}`)
  .then(check((r) => Array.isArray(r.sources)))

// H06 生成待确认动作。body 只能有 operation/ref/ref_version/session_id/request_id/source_ref?/grant_ref?/trip_id?/pot_id?
// （后端 extra=forbid，多传一个字段就 422）；选心愿罐直接传 source_ref:'pot:<心愿罐号>'。
// 返回 { action_id, digest, card, trace_id }，card 就是现有确认卡（type:'confirm'）
export const propose = (body) => http.post('/api/scene/proposals', body)
  .then(check((r) => r.action_id && r.digest && r.card && typeof r.card === 'object'
    && r.card.action_id && r.card.digest && r.card.type))

// H06 结果 → 聊天里的确认卡。换款、换来源后后端作废的旧动作放在 card.void_action_ids / void_reason（兼容放在响应顶层），
// 推进聊天时由 App 的 voidStaleCards 把画面上的旧确认卡、核身卡作废
export const confirmCardOf = (out) => ({
  type: 'confirm',
  ...(out.void_action_ids ? { void_action_ids: out.void_action_ids, void_reason: out.void_reason } : {}),
  ...out.card,
})

// H11 本人订单列表：{ items[OrderView], next_cursor }；OrderView 见 H12
export const orders = ({ domain, trip_id: tripId, tripId: tripId2, cursor, limit } = {}) =>
  http.get(`/api/scene/orders${qs({ domain, trip_id: tripId ?? tripId2, cursor, limit })}`)
    .then(check((r) => Array.isArray(r.items)))

// H12 原单详情 OrderView：order_id, domain, operation, summary, trip_id, parent_order_id, source_ref, amount_fen,
// bank_state(unpaid|paid|refund_pending|refunded), refund_fen, receipt_ref, provider_state, created_at, as_of, stale 等
export const order = (orderId) => http.get(`/api/scene/orders/${enc(orderId)}`)
  .then(check((r) => !!r.order_id))

// H13 本人已有档案（脱敏）：{ items[{ref, masked_label, verified}] }
export const profileRefs = (kind) => http.get(`/api/scene/profile-refs${qs({ kind })}`)
  .then(check((r) => Array.isArray(r.items)))

// H14 资料分享：同意 { status:'allowed', grant_ref, expires_at, ... }，拒绝 { status:'withheld', ... }。
// body 后端校验严格：同意时需要本人档案与字段，拒绝可只提供接收方、用途和本单引用
export const disclose = (body) => http.post('/api/scene/disclosures', body)
  .then(check((r) => (body.allow ? r.status === 'allowed' && !!r.grant_ref : r.status === 'withheld')))
