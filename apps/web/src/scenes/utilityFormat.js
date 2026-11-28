// 家庭水电（REQ-0007 7.1–7.3）的展示格式：金额（整数分）、时间（含 +08:00 的 ISO）、账期（YYYY-MM）。
// 时间直接取 ISO 字符串里的本地字段（契约固定 +08:00），不经本机时区换算。

// 8500 → '¥85.00'
export const yuan = (fen) => `¥${(Number(fen || 0) / 100).toFixed(2)}`
// 2000 → '¥20'，有角分时同 yuan
export const yuanShort = (fen) => (Number(fen) % 100 === 0 ? `¥${Number(fen) / 100}` : yuan(fen))
// 读屏：8500 → '85 元'
export const spoken = (fen) => `${(Number(fen || 0) / 100).toFixed(2).replace(/\.00$/, '')} 元`

const parts = (iso) => /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso || '')
// '2026-12-20T23:59:00+08:00' → '12-20'
export const mmdd = (iso) => { const p = parts(iso); return p ? `${p[2]}-${p[3]}` : '' }
// → '12-20 23:59'
export const mmddhm = (iso) => { const p = parts(iso); return p ? `${p[2]}-${p[3]} ${p[4]}:${p[5]}` : '' }
// → '23:59'
export const hm = (iso) => { const p = parts(iso); return p ? `${p[4]}:${p[5]}` : '' }

// 账期加减：('2026-11', 1) → '2026-12'
export function addMonth(period, n) {
  const [y, m] = period.split('-').map(Number)
  const t = y * 12 + (m - 1) + n
  return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, '0')}`
}
// 没有入口账期时用本机当前月的上一个月（账单按月出、次月缴）
export function defaultPeriod(now = new Date()) {
  return addMonth(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`, -1)
}

// masked_label 形如「电费 · 户号 E11」：前半段是账单名，后半段是户号。契约没有单独的名称字段，只拆展示文字。
export function splitLabel(label = '') {
  const i = label.indexOf(' · ')
  if (i < 0) return { name: label, no: label, code: label }
  const no = label.slice(i + 3)
  return { name: label.slice(0, i), no, code: no.replace(/^户号\s*/, '') }
}

// 规则文字（卡片摘要、规则弹层共用）。monthly 的 scope_refs 是后付户 household_ref；
// low_balance 的 scope_refs 是 meter_ref（前端约定，也兼容传预付户的 household_ref）
const acct = (accounts, ref) => accounts.find((a) => a.household_ref === ref || a.meter_ref === ref)
export const meterNoOf = (accounts, ref) => acct(accounts, ref)?.meter_ref || ref
const scopeNames = (rule, accounts, withCode) => (rule.scope_refs || []).map((r) => {
  const a = acct(accounts, r)
  if (!a) return r
  const l = splitLabel(a.masked_label)
  return withCode ? `${l.name} ${l.code}` : l.name
})

export function ruleTitle(rule, accounts) {
  const t = rule.trigger || {}
  if (t.type === 'monthly') return `每月 ${t.day} 日查账`
  return `电表 ${meterNoOf(accounts, rule.scope_refs?.[0])} 余额低于 ${yuanShort(t.threshold_fen)} 时提醒`
}
export function ruleSummary(rule, accounts) {
  const t = rule.trigger || {}
  if (t.type === 'monthly') return `${ruleTitle(rule, accounts)} · ${scopeNames(rule, accounts, false).join('、')}`
  return ruleTitle(rule, accounts)
}
export function ruleSub(rule, accounts) {
  const monthly = rule.trigger?.type === 'monthly'
  if (rule.state === 'paused') return monthly ? '已暂停 · 恢复后按当期账单重新查询' : '已暂停 · 恢复后按当前读数重新检查'
  const next = rule.next_due_at ? ` · 下次 ${mmddhm(rule.next_due_at)}` : ''
  if (monthly) return `${scopeNames(rule, accounts, true).join('、')}${next}`
  return `每天 ${rule.trigger?.scan_time || ''} 检查${next}`
}
