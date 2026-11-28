// 临时替身：5 号包（req07-fe-5-common）的 HTTP 层和场景公共接口还没合进本分支。
// 合并 5 号包后删掉本文件，改用 api.js 的 http 和 sceneApi.js 的 order / profileRefs / disclose / newRequestId。
// 这里不处理 401 回登录页，合并后由 api.js 统一处理。
import { entryPass } from '../../../../api'

async function request(method, url, body) {
  const headers = { 'X-Entry-Token': entryPass.token() }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    // 新接口错误结构 {detail:{code,message,recoverable,ref?,current_version?}}，也兼容字符串 detail
    const d = data.detail
    const msg = typeof d === 'string' ? d : d?.message
    const err = new Error(msg || `请求失败（${res.status}）`)
    Object.assign(err, {
      status: res.status, code: d?.code, recoverable: d?.recoverable, ref: d?.ref,
      currentVersion: d?.current_version, fallback: !msg, // fallback：后端没给文案，调用方可换成自己的模板
    })
    throw err
  }
  return data
}

export const http = {
  get: (url) => request('GET', url),
  post: (url, body = {}) => request('POST', url, body),
}

const enc = encodeURIComponent
export const order = (orderId) => http.get(`/api/scene/orders/${enc(orderId)}`) // H12
export const profileRefs = (kind) => http.get(`/api/scene/profile-refs?kind=${enc(kind)}`) // H13
export const disclose = (body) => http.post('/api/scene/disclosures', body) // H14

export function newRequestId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID()
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}
