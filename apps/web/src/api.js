// 运营后台口令只存在本标签页（关掉就要重新输），随 /admin 和 /dev 请求带上
const ADMIN_KEY = 'saydo-admin-password'
export const adminPassword = {
  get() { try { return sessionStorage.getItem(ADMIN_KEY) || '' } catch { return '' } },
  set(v) { try { sessionStorage.setItem(ADMIN_KEY, v) } catch { /* 隐私模式下存不了，就每次重新输 */ } },
}

// 进入前人脸核身的凭证（后端签发，30 分钟有效）也只存在本标签页：刷新页面不用重验，关掉标签页要重验。
// 到期时间按本机收到凭证的时刻 + ttl 算，不依赖手机和服务器的时钟一致
const ENTRY_KEY = 'saydo-entry'
let onEntryLost = () => {}
export const entryPass = {
  get() {
    try {
      const p = JSON.parse(sessionStorage.getItem(ENTRY_KEY) || 'null')
      return p && p.until > Date.now() ? p : null
    } catch { return null }
  },
  set(token, ttlS) {
    const p = { token, until: Date.now() + ttlS * 1000 }
    try { sessionStorage.setItem(ENTRY_KEY, JSON.stringify(p)) } catch { /* 存不了就只在内存里，刷新后重验 */ }
    memo = p
    return p
  },
  clear() { memo = null; try { sessionStorage.removeItem(ENTRY_KEY) } catch { /* 同上 */ } },
  token() { return (entryPass.get() || (memo && memo.until > Date.now() ? memo : null))?.token || '' },
  onLost(fn) { onEntryLost = fn }, // 后端说凭证无效（过期、重置演示数据）时回到人脸页
}
let memo = null

// 登录会话（签名 cookie，由后端写入）：任何接口返回 401 且带 X-Login-Required 时说明没登录或会话失效，App 回到登录页
let loginLost = () => {}
export function onLoginLost(fn) { loginLost = fn }

async function request(method, url, body) {
  const headers = body === undefined ? {} : { 'Content-Type': 'application/json' }
  if ((url.startsWith('/admin') || url.startsWith('/dev')) && adminPassword.get()) headers['X-Admin-Password'] = adminPassword.get()
  if (url.startsWith('/api') && entryPass.token()) headers['X-Entry-Token'] = entryPass.token()
  const res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  const data = await res.json().catch(() => ({}))
  const loginRequired = res.status === 401 && !!res.headers.get('X-Login-Required')
  if (loginRequired) {
    entryPass.clear() // 进入凭证按用户签发，会话没了它也跟着作废
    loginLost(data.detail)
  } else if (res.status === 401 && res.headers.get('X-Entry-Required')) {
    entryPass.clear()
    onEntryLost(data.detail)
  }
  if (!res.ok) {
    // 新接口的错误是 {detail:{code,message,recoverable,ref?,current_version?,module?}}；旧接口的字符串 detail 照旧
    const d = data.detail
    const obj = d && typeof d === 'object' && !Array.isArray(d) ? d : null
    const msg = typeof d === 'string' ? d : (obj && typeof obj.message === 'string' && obj.message) || `请求失败（${res.status}）`
    const err = new Error(msg)
    err.status = res.status
    err.data = data
    err.loginRequired = loginRequired
    err.fallback = !(typeof d === 'string' || (obj && typeof obj.message === 'string' && obj.message)) // 后端没给文案，调用方可换成自己的模板
    if (obj) {
      err.code = obj.code
      err.recoverable = obj.recoverable
      err.ref = obj.ref
      err.currentVersion = obj.current_version
      err.module = obj.module
    }
    throw err
  }
  return data
}

const get = (url) => request('GET', url)
const post = (url, body = {}) => request('POST', url, body)
const put = (url, body = {}) => request('PUT', url, body)
const patch = (url, body = {}) => request('PATCH', url, body)
// 跨场景（REQ-0007）的 sceneApi.js 和各场景接口文件用它，统一带进入凭证、统一解析错误
const del = (url) => request('DELETE', url)
export const http = { get, post, put, patch, del }

// 演示用 /dev 接口：设了运营后台口令时要带口令。收到 401 先让用户输口令（由 App.vue 注册已有的口令弹窗），
// 输完重试一次；用户取消或重试仍被拒，就抛错，调用方按失败处理，不会当成成功
let askAdminPassword = async () => false
export function onAdminPasswordNeeded(fn) { askAdminPassword = fn }
const needAdmin = (msg) => Object.assign(new Error(msg), { status: 401 })
async function devPost(url, body) {
  try {
    return await post(url, body)
  } catch (e) {
    if (e.status !== 401 || e.loginRequired) throw e // 未登录的 401 交给回登录页，不当成口令错误
  }
  if (!(await askAdminPassword())) throw needAdmin('需要运营后台口令，操作未执行')
  try {
    return await post(url, body)
  } catch (e) {
    if (e.status === 401 && !e.loginRequired) throw needAdmin('运营后台口令不对，操作未执行')
    throw e
  }
}

const enc = encodeURIComponent

export const api = {
  health: () => get('/api/health'),
  // 账号：手机号 + 模拟验证码登录（演示环境验证码回显在页面上），本人重置演示数据
  me: () => get('/api/me'),
  authSms: (phone) => post('/api/auth/sms', { phone }),
  login: (phone, code) => post('/api/auth/login', { phone, code }),
  logout: () => post('/api/auth/logout'),
  resetMine: () => post('/api/me/reset'),
  // 公众号 / 企业微信发来的一次性链接 /l/<token>：GET 只查看不消耗，POST 才消耗
  linkInfo: (token) => get(`/api/link/${enc(token)}`),
  linkBind: (token) => post(`/api/link/${enc(token)}/bind`),
  linkOpen: (token) => post(`/api/link/${enc(token)}/open`),
  entryFace: () => post('/api/auth/entry-face', { value: 'face-ok:entry' }), // 模拟活体检测通过
  billTxns: (params) => get(`/api/bill/txns?${new URLSearchParams(params)}`),
  wealthProduct: (code) => get(`/api/wealth/products/${encodeURIComponent(code)}`),
  // 对比页（REQ-0004）：2–4 款产品的对比数据与每日净值；产品列表给「添加对比产品」弹层用，筛选在前端做
  wealthCompare: (codes) => get(`/api/wealth/compare?codes=${codes.map(encodeURIComponent).join(',')}`),
  wealthProducts: () => get('/api/wealth/products'),
  cardDetail: (id) => get(`/api/cards/${encodeURIComponent(id)}`),
  cardReveal: (id) => post(`/api/cards/${encodeURIComponent(id)}/reveal`),
  cardRevealVerify: (challengeId, value) => post(`/api/cards/reveals/${encodeURIComponent(challengeId)}/verify`, { factor: 'face', value }),
  handoff: (code) => get(`/api/handoff/${encodeURIComponent(code)}`),
  chat: (body) => post('/api/chat', body),
  confirm: (actionId, digest) => post(`/api/actions/${actionId}/confirm`, { digest }),
  cancel: (actionId) => post(`/api/actions/${actionId}/cancel`),
  verify: (challengeId, factor, value) => post(`/api/auth/challenges/${challengeId}/verify`, { factor, value }),
  audit: (traceId) => get(`/admin/audit?trace_id=${encodeURIComponent(traceId)}`),
  verifyAudit: () => post('/admin/audit/verify'),
  traces: (limit = 30) => get(`/admin/traces?limit=${limit}`),
  riskEvents: () => get('/admin/risk-events'),
  releaseTrip: (tripId, note) => post(`/admin/breaker/trips/${tripId}/release`, { operator: '运营后台', note }),
  breakerSupport: (tripId) => get(`/api/breaker/trips/${encodeURIComponent(tripId)}/support`),
  breakerReview: (tripId, body) => post(`/api/breaker/trips/${encodeURIComponent(tripId)}/support`, body),
  resetCircuit: (tool) => post(`/admin/breaker/circuits/${encodeURIComponent(tool)}/reset`, { operator: '运营后台' }),
  killSwitch: (enabled, reason) => post('/admin/kill-switch', { enabled, reason }),
  reset: () => devPost('/dev/seed'),
  aaPay: (shareId) => devPost(`/dev/aa/shares/${shareId}/pay`),
  potTxns: (potId) => get(`/api/pots/${encodeURIComponent(potId)}/txns`),
  planSync: (sessionId) => post('/api/plans/sync', { session_id: sessionId }),
  fastForward: (to) => devPost('/dev/fast-forward', { to }),
  llmConfig: () => get('/admin/llm-config'),
  saveLlmConfig: (body) => post('/admin/llm-config', body),
  testLlm: () => post('/admin/llm-config/test'),
  wecomConfig: () => get('/admin/wecom-config'),
  saveWecomConfig: (body) => post('/admin/wecom-config', body),
  embeddingConfig: () => get('/admin/embedding-config'),
  saveEmbeddingConfig: (body) => post('/admin/embedding-config', body),
  testEmbedding: () => post('/admin/embedding-config/test'),
  rerankConfig: () => get('/admin/rerank-config'),
  saveRerankConfig: (body) => post('/admin/rerank-config', body),
  testRerank: () => post('/admin/rerank-config/test'),
  agenticConfig: () => get('/admin/agentic-config'),
  saveAgenticConfig: (enabled) => post('/admin/agentic-config', { enabled }),
}

