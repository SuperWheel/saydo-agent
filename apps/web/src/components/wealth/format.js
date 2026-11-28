// 对比页共用的格式化与配色（设计规范 §2）。
// 产品对比色按加入对比的顺序取 --cmp-1..4；变量由 theme.css 提供（「前端·对话卡」分支加），这里带回退值。
export const CMP_COLORS = ['#3c78d8', '#e3964a', '#3aa58f', '#8a7ad6']
export const cmpVar = (i) => `var(--cmp-${i + 1}, ${CMP_COLORS[i]})`
// SVG 渐变的 stop-color 等需要真实色值的地方用这个
export const cmpHex = (i) => CMP_COLORS[i]

// 收益数值着色：涨 red、跌 green-ink、零 ink（只表达涨跌，不表达好坏）
export function toneOf(v) {
  if (v == null || Number.isNaN(v) || Math.abs(v) < 0.005) return 'var(--ink)'
  return v > 0 ? 'var(--red)' : 'var(--green-ink)'
}
// 「1.60%」「2.10%–2.50%」这类后端文字：取第一个数判断涨跌
export function toneOfText(text) {
  const m = String(text ?? '').match(/-?\d+(\.\d+)?/)
  return toneOf(m ? Number(m[0]) : null)
}

// 基点 → 带符号百分比：40 → '+0.40%'，-250 → '-2.50%'，0 → '0.00%'
export function signedPct(bp, digits = 2) {
  if (bp == null || Number.isNaN(bp)) return '—'
  const v = bp / 100
  const s = Math.abs(v).toFixed(digits)
  if (Number(s) === 0) return `${(0).toFixed(digits)}%`
  return `${v > 0 ? '+' : '−'}${s}%` // 负号用 U+2212，和设计稿一致
}
// 基点 → 不带符号百分比：761 → '7.61%'
export const pct = (bp, digits = 2) => (bp == null || Number.isNaN(bp) ? '—' : `${(bp / 100).toFixed(digits)}%`)

const WEEK = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
// '2026-10-12' → '2026-10-12 周一'
export function dayLabel(iso) {
  const [y, m, d] = iso.split('-').map(Number)
  return `${iso} ${WEEK[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]}`
}
// '2026-10-12' → '10-12'
export const shortDay = (iso) => iso.slice(5)
