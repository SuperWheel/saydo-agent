// 家庭水电（REQ-0007 7.1–7.3）的数据接口 D06–D12，契约见 docs/prd/2026-11-28-vnext-REQ-0007.md。
// 5 号公共层合并前，这里自带一个小请求封装（带 X-Entry-Token，解析结构化错误）；
// 合并后改用 `import { http } from '../api'`（D12 是 PATCH，需要公共层的 http 增加 patch）。
// 401 带 X-Login-Required / X-Entry-Required 时清凭证并整页刷新，让 App 走现有的登录／人脸入口
// （api.js 的 loginLost / onEntryLost 没导出）；合并公共层 http 后去掉这段刷新。
import { entryPass } from '../api'

async function request(method, url, body) {
  const headers = body === undefined ? {} : { 'Content-Type': 'application/json' }
  const token = entryPass.token()
  if (token) headers['X-Entry-Token'] = token
  const res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  const data = await res.json().catch(() => ({}))
  // 登录或进入凭证失效：凭证作废，整页刷新回入口（见文件头）
  if (res.status === 401 && (res.headers.get('X-Login-Required') || res.headers.get('X-Entry-Required'))) {
    entryPass.clear()
    window.location.reload()
  }
  if (!res.ok) {
    const d = data.detail
    const err = new Error(typeof d === 'string' ? d : (d && d.message) || `请求失败（${res.status}）`)
    err.status = res.status
    err.data = data
    if (d && typeof d === 'object') {
      Object.assign(err, { code: d.code, recoverable: d.recoverable, ref: d.ref, currentVersion: d.current_version, module: d.module })
    }
    throw err
  }
  return data
}

const enc = encodeURIComponent
const BASE = '/api/scene/utility'

export const utilityApi = {
  accounts: () => request('GET', `${BASE}/accounts`), // D06 {accounts:[...], current_period:'YYYY-MM'}
  bills: (householdRef, period) => request('GET', `${BASE}/accounts/${enc(householdRef)}/bills?period=${enc(period)}`), // D07 {bills:[...]}
  meter: (meterRef) => request('GET', `${BASE}/meters/${enc(meterRef)}`), // D08
  topupQuote: ({ meter_ref, version, denom_fen }) => request('POST', `${BASE}/topup-quotes`, { meter_ref, version, denom_fen }), // D09
  rules: () => request('GET', `${BASE}/rules`), // D10 {rules:[...]}
  createRule: ({ scope_refs, trigger, request_id }) => request('POST', `${BASE}/rules`, { scope_refs, trigger, request_id }), // D11
  updateRule: (ruleId, body) => request('PATCH', `${BASE}/rules/${enc(ruleId)}`, body), // D12 {expected_version, trigger?, state?}
}

// 后端错误码是大写（scenes/common.py require_module）
export const isDisconnected = (e) => e?.status === 409 && e?.code === 'MODULE_DISCONNECTED'

// 一次明确操作的幂等键：点击时生成一次，失败重试复用
export function newRequestId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

// 机构侧状态（订单弹层用）。5 号公共层合并时搬进 sceneLabels.js 的 PROVIDER_STATES.utility；
// 码值和后端 scenes/utility_provider.py 的 _receipt 一致：pending → settled（缴费）/ credited（充值）
export const UTILITY_PROVIDER_STATES = {
  pending: { label: '机构受理中', tone: 'yellow', pending: true },
  settled: { label: '已销账', tone: 'green' },
  credited: { label: '已到账', tone: 'green' },
}
