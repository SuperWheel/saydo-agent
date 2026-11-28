// 出差场景的 D13–D20 接口（REQ-0007 8 号包）。付款、机构意向、退改签不在这里调 H05/H06：
// 拿到 D16/D20 报价后由组件推 scene_checkout 卡（见 travelCheckout.js），由 5 号包的 CheckoutCard 办理。
import { http } from '../api'

const enc = encodeURIComponent
const base = (tripId) => `/api/scene/trips/${enc(tripId)}`

// 新接口错误是 {detail:{code,message,recoverable,ref?,current_version?}}；api.js 目前对对象型 detail 只给「请求失败（409）」，
// 这里把服务端的 message、code 等挂回 Error。后端码值是大写（MODULE_DISCONNECTED），这里统一转小写再比较。
// 5 号包的 api.js 会统一做这件事，合并后这层可以去掉。
async function call(fn) {
  try {
    return await fn()
  } catch (e) {
    const d = e?.data?.detail
    if (d && typeof d === 'object' && !Array.isArray(d)) {
      const err = new Error(d.message || e.message)
      Object.assign(err, {
        status: e.status, data: e.data, code: String(d.code || '').toLowerCase(), module: d.module, recoverable: d.recoverable,
        ref: d.ref, currentVersion: d.current_version,
      })
      throw err
    }
    throw e
  }
}

// D13 建行程（带 request_id；同一 request_id 换了内容后端回 409 REQUEST_CONFLICT）
export const createTrip = (body) => call(() => http.post('/api/scene/trips', body))
// D14 改条件：body 含 expected_version 和变化的字段
export const patchTrip = (tripId, body) => call(() => http.patch(base(tripId), body))
// D15 班次比较；ticket_ref 让服务端按原票条件查询改签候选
export function tripOptions(tripId, mode, ticketRef) {
  const query = new URLSearchParams()
  if (mode) query.set('mode', mode)
  if (ticketRef) query.set('ticket_ref', ticketRef)
  return call(() => http.get(`${base(tripId)}/options${query.size ? `?${query}` : ''}`))
}
// D16 报价：intent = buy | hold | waitlist | presale | withdraw | balance。后端不收 request_id（字段多了回 422），
// 购票、预售订金、尾款和机构候补带乘客许可；撤回带 intent_id，补尾款带 presale_order_ref。
// 未开售且不是预售订金时只回 {sale_state:'not_on_sale', sale_at}，没有 quote_ref
export const tripQuote = (tripId, body) => call(() => http.post(`${base(tripId)}/quotes`, body))
// D17 读整份行程
export const getTrip = (tripId) => call(() => http.get(base(tripId)))
// D18 开售提醒 / 余位提醒
export const addAlert = (tripId, body) => call(() => http.post(`${base(tripId)}/alerts`, body))
// D19 撤回提醒
export const withdrawAlert = (tripId, alertRef) => call(() => http.del(`${base(tripId)}/alerts/${enc(alertRef)}`))
// D20 原票售后报价：op = refund | change
export const aftersaleQuote = (tripId, body) => call(() => http.post(`${base(tripId)}/aftersale-quotes`, body))

// ---- 以下是 5 号包合并前的临时最小实现 ----

// H13 已核验的乘客档案。5 号包 sceneApi.js 合并后改用其 profileRefs('passenger')
export const passengers = () => call(() => http.get('/api/scene/profile-refs?kind=passenger'))
// H14 实名信息分享（同意 / 拒绝）：出行固定 recipient=travel、purpose=ticketing、fields=['identity']、context_ref=trip_id。
// 5 号包 sceneApi.js 合并后改用其 disclose()
export const disclose = ({ tripId, subjectRef, allow, request_id }) => call(() => http.post('/api/scene/disclosures', {
  recipient: 'travel', purpose: 'ticketing', fields: ['identity'], subject_ref: subjectRef, context_ref: tripId, allow, request_id,
}))
// H12 原单。5 号包 sceneApi.js 合并后改用其 order()
export const order = (orderId) => call(() => http.get(`/api/scene/orders/${enc(orderId)}`))
// 一次明确操作的幂等键。5 号包 sceneApi.js 合并后改用其 newRequestId()
export function newRequestId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

// 幂等键（PRD：一次明确操作生成一次，重试复用）。按「操作类型 + 规范化载荷」记：
// - 载荷变了（换席别、换乘客、换报价）就是新操作，换新 id；
// - 网络没通、5xx、408 超时、429 限流（结果未定）保留原 id，用户再点同一操作就是重试；
// - 成功或服务端给出 4xx 明确答复后作废。
const norm = (v) => (Array.isArray(v) ? v.map(norm)
  : v && typeof v === 'object'
    ? Object.fromEntries(Object.keys(v).sort().filter((k) => k !== 'request_id' && v[k] !== undefined).map((k) => [k, norm(v[k])]))
    : v)
export function requestSlot() {
  const pending = {} // op → { id, key }
  return {
    get(op, payload) {
      const key = JSON.stringify(norm(payload))
      if (!pending[op] || pending[op].key !== key) pending[op] = { id: newRequestId(), key }
      return pending[op].id
    },
    settle(op, err) {
      const undecided = err && (!err.status || err.status >= 500 || err.status === 408 || err.status === 429)
      if (!undecided) delete pending[op]
    },
  }
}
// 带幂等键发一次请求：send 收到含 request_id 的载荷
export async function withRequestId(slot, op, payload, send) {
  const request_id = slot.get(op, payload)
  try {
    const r = await send({ ...payload, request_id })
    slot.settle(op)
    return r
  } catch (e) {
    slot.settle(op, e)
    throw e
  }
}
