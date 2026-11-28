// 午餐、网购、生活订单共用的纯格式化函数。金额字段一律是分，时间是 +08:00 的 ISO 字符串。

// 分 → 「¥36」；不是整数元时保留两位小数「¥36.50」
export function yuan(fen) {
  if (fen == null || Number.isNaN(Number(fen))) return ''
  const n = Number(fen)
  const sign = n < 0 ? '-' : ''
  const abs = Math.abs(n)
  return `${sign}¥${abs % 100 === 0 ? abs / 100 : (abs / 100).toFixed(2)}`
}

// 直接取 ISO 里的时、分和日期，不经过浏览器时区换算（后端给的已经是北京时间）
const parts = (iso) => (typeof iso === 'string' ? iso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/) : null)
export const hm = (iso) => { const p = parts(iso); return p ? `${p[4]}:${p[5]}` : '' }
export const md = (iso) => { const p = parts(iso); return p ? `${p[2]}-${p[3]}` : '' }
export const dateOf = (iso) => { const p = parts(iso); return p ? `${p[1]}-${p[2]}-${p[3]}` : '' }
export const toMin = (iso) => { const p = parts(iso); return p ? Number(p[4]) * 60 + Number(p[5]) : null }

// 今天（北京时间）的 YYYY-MM-DD
export function todayCn(now = Date.now()) {
  return new Date(now + 8 * 3600 * 1000).toISOString().slice(0, 10)
}

// 某天的 HH:mm → +08:00 ISO
export const isoAt = (date, hhmm) => `${date}T${hhmm}:00+08:00`

// ISO 加减分钟，结果仍写成 +08:00
export function addMin(iso, min) {
  const t = Date.parse(iso) + min * 60000
  return `${new Date(t + 8 * 3600 * 1000).toISOString().slice(0, 16)}:00+08:00`
}

// 「12:18–12:26」；跨天（快递）写「11-30 至 12-01」，同一天写「12-01」。窗口是后端的 {start_at, end_at}
export function windowLabel(w, { days = false } = {}) {
  if (!w) return ''
  if (typeof w === 'string') return w
  const a = w.start_at
  const b = w.end_at
  if (days) {
    if (a && md(a) !== md(b)) return `${md(a)} 至 ${md(b)}`
    return md(b || a)
  }
  return a ? `${hm(a)}–${hm(b)}` : `${hm(b)} 前`
}

// 状态时间：今天写 HH:mm，其他日子写 MM-DD HH:mm
export const stamp = (iso) => (dateOf(iso) === todayCn() ? hm(iso) : `${md(iso)} ${hm(iso)}`)

// 倒计时「4:59」
export const countdown = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
// 报价有效期：一小时内写「4:59 内有效」；超过一小时写「1 小时 59 分内有效」，不出现「119:58」
export const validFor = (s) => (s >= 3600 ? `${Math.floor(s / 3600)} 小时 ${Math.floor((s % 3600) / 60)} 分内有效` : `${countdown(s)} 内有效`)
