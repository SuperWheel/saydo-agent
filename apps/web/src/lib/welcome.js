// 新对话欢迎卡（REQ-0014）的数据整理：接口 /api/welcome 的返回 → 气泡文案和卡片数据。
// 接口失败、超时或字段缺失时用这里的默认数据兜底。纯函数，不依赖 Vue 和浏览器，单测见 welcome.test.js

export const WELCOME_TIMEOUT_MS = 3000
export const BATCH_SIZE = 4 // 「猜你想了解」一批 4 条；「常用业务」一屏 4 个

export const DEFAULT_QUESTIONS = ['我还有多少钱', '上个月的账单报告', '我每个月订阅花多少', '我的理财这个月赚了多少',
  '工作日和周末哪天外卖花得多', '有什么适合我的理财', '我的心愿罐', '我的联系人']

export const DEFAULT_SERVICES = [
  { key: 'balance', label: '查余额', text: '我还有多少钱' },
  { key: 'transfer', label: '转账', text: '我要转账' },
  { key: 'bill', label: '账单', text: '看看这个月的账单' },
  { key: 'card', label: '银行卡', text: '我的银行卡' },
  { key: 'wealth', label: '理财', text: '我的理财' },
  { key: 'subscription', label: '订阅', text: '我的订阅' },
  { key: 'pot', label: '心愿罐', text: '我的心愿罐' },
  { key: 'contacts', label: '联系人', text: '我的联系人' },
]

// 前端有图标的业务；接口给了别的 key 就不渲染那个入口
export const SERVICE_KEYS = DEFAULT_SERVICES.map((s) => s.key)

// 按本地时间问候：5–11 上午好、11–13 中午好、13–18 下午好、其余晚上好
export function greetingFor(date = new Date()) {
  const h = date.getHours()
  if (h >= 5 && h < 11) return '上午好'
  if (h >= 11 && h < 13) return '中午好'
  if (h >= 13 && h < 18) return '下午好'
  return '晚上好'
}

const str = (v) => (typeof v === 'string' ? v.trim() : '')

// 接口返回 → { greeting, name, questions: string[], services: [{ key, label, text }] }。
// data 为空（失败 / 超时）时全部用默认数据；字段缺失或格式不对的那一项用默认数据；questions 给了空数组就是没有
export function normalizeWelcome(data, now = new Date()) {
  const d = data && typeof data === 'object' ? data : {}
  const questions = Array.isArray(d.questions)
    ? d.questions.map((q) => str(typeof q === 'string' ? q : q?.text)).filter(Boolean)
    : [...DEFAULT_QUESTIONS]
  const services = Array.isArray(d.services)
    ? d.services
      .filter((s) => s && SERVICE_KEYS.includes(s.key) && str(s.label) && str(s.text))
      .map((s) => ({ key: s.key, label: str(s.label), text: str(s.text) }))
    : DEFAULT_SERVICES.map((s) => ({ ...s }))
  return { greeting: str(d.greeting) || greetingFor(now), name: str(d.name), questions, services }
}

// 第一条助手消息的气泡文案；没有姓名时去掉「，姓名」
export function welcomeText({ greeting, name }) {
  return `${greeting}${name ? `，${name}` : ''}。我是言行，想查什么、办什么，直接跟我说。`
}

// 一共几批（几页）
export const pageCount = (total, size = BATCH_SIZE) => Math.max(1, Math.ceil(total / size))

// 「换一批」：第 batch 批的 size 条，末批不够时从头补齐，保证每批条数一样、卡片高度不跳
export function questionBatch(questions, batch, size = BATCH_SIZE) {
  const n = questions.length
  if (n <= size) return questions.slice()
  const start = (batch % pageCount(n, size)) * size
  return Array.from({ length: size }, (_, i) => questions[(start + i) % n])
}

export const nextBatch = (batch, total, size = BATCH_SIZE) => (batch + 1) % pageCount(total, size)

// 「常用业务」横向滚动位置 → 当前页（从 0 开始）
export function pageFromScroll(scrollLeft, width, pages) {
  if (!(width > 0)) return 0
  return Math.min(Math.max(Math.round(scrollLeft / width), 0), Math.max(pages - 1, 0))
}

// 发一次可中止、带超时的请求：start(signal) 发请求（把 signal 交给 fetch）。超时或调 abort() 时中止那次 fetch，
// promise 以 timeout / aborted 失败，调用方按失败处理（用默认数据）。中止后哪怕 start 不理 signal，结果也不再被采用
export function timedRequest(start, ms = WELCOME_TIMEOUT_MS) {
  const ctrl = new AbortController()
  const stopped = new Promise((_, reject) => {
    ctrl.signal.addEventListener('abort', () => reject(ctrl.signal.reason), { once: true })
  })
  const timer = setTimeout(() => ctrl.abort(new Error('timeout')), ms)
  let started // 同步发出请求；start 同步抛错也按失败处理
  try { started = Promise.resolve(start(ctrl.signal)) } catch (e) { started = Promise.reject(e) }
  const promise = Promise.race([started, stopped]).finally(() => clearTimeout(timer))
  return { promise, signal: ctrl.signal, abort: () => ctrl.abort(new Error('aborted')) }
}

// 把欢迎内容写进第一条消息（id 为 0 的问候占位）。防御：第一条不存在或已不是问候占位（比如被别的回调撤回了），
// 就新建一条放到最前面，而不是给不存在的消息赋值报错。list 是消息数组（可以是 Vue 的响应式数组），blank() 造一条空的问候占位
export function placeWelcome(list, fields, blank) {
  const first = list[0]
  if (first && first.id === 0) Object.assign(first, fields)
  else list.unshift({ ...blank(), ...fields })
  return list[0]
}
