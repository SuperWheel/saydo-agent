// 跨场景的文字和徽章色（REQ-0007 决定 5「状态文字」）。银行侧码值与后端 H11/H12 一致。
// tone 对应徽章：green 已完成类、info 进行中、yellow 未定 / 退款中、neutral 未扣款 / 已取消。

// 六项模块：名字和 5.1 设置页同一套图标（assets/icons/mcp-*.png）
export const MODULES = {
  calendar: { label: '日历', icon: 'mcp-calendar' },
  map: { label: '地图', icon: 'mcp-map' },
  travel: { label: '出行', icon: 'mcp-travel' },
  food: { label: '外卖', icon: 'mcp-food' },
  shop: { label: '网购', icon: 'mcp-shop' },
  utility: { label: '公共支付', icon: 'mcp-utility' },
}
export const moduleLabel = (m) => MODULES[m]?.label || m || ''

// 银行侧状态
export const BANK_STATES = {
  unpaid: { label: '未扣款', tone: 'neutral' },
  paid: { label: '已扣款', tone: 'green' },
  refund_pending: { label: '退款中', tone: 'yellow' },
  refunded: { label: '已退款', tone: 'green' },
}

// 机构侧通用状态：按领域查不到时查这里，再查不到显示「状态未知」。pending:true 的状态在订单详情出「刷新」
export const PROVIDER_COMMON = {
  pending: { label: '结果未定', tone: 'yellow', pending: true },
  failed: { label: '未成功', tone: 'neutral' },
  cancelled: { label: '已取消', tone: 'neutral' },
}

// 各领域机构码值（单一来源；外卖网购的订单卡、出行的行程卡也从这里取）。
// 码值和后端一致：外卖网购 scenes/commerce.py + mcp_catalog/*_tools.py，水电 scenes/utility_provider.py，
// 出行 scenes/travel.py（车票状态 + 意向状态）。off:true 表示这张票已结束（行程卡里整行变灰）
export const PROVIDER_STATES = {
  food: {
    accepted: { label: '已接单', tone: 'green' },
    preparing: { label: '制作中', tone: 'green' },
    delivering: { label: '配送中', tone: 'green' },
    delivered: { label: '已送达', tone: 'green' },
  },
  shop: {
    accepted: { label: '已受理', tone: 'green' },
    pending_shipment: { label: '待发货', tone: 'green' },
    shipped: { label: '已发货', tone: 'green' },
    delivered: { label: '已签收', tone: 'green' },
    return_accepted: { label: '退货中', tone: 'yellow' },
    returned: { label: '已退货', tone: 'green' },
  },
  utility: {
    pending: { label: '机构受理中', tone: 'yellow', pending: true },
    accepted: { label: '机构受理中', tone: 'yellow', pending: true },
    settled: { label: '已销账', tone: 'green' },
    credited: { label: '已到账', tone: 'green' },
    auto_debit_pending: { label: '代扣受理中', tone: 'yellow', pending: true },
    rejected: { label: '机构已退回', tone: 'neutral' },
  },
  travel: {
    issuing: { label: '出票中', tone: 'yellow', pending: true },
    issued: { label: '已出票', tone: 'green' },
    changed: { label: '已改签', tone: 'neutral', off: true },
    exchanged: { label: '已改签', tone: 'neutral', off: true },
    refund_accepted: { label: '退票受理', tone: 'neutral', off: true },
    refunded: { label: '已退票', tone: 'neutral', off: true },
    waiting: { label: '候补中', tone: 'info' },
    held: { label: '保留中', tone: 'info' },
    presale: { label: '已付订金', tone: 'info' },
    ready: { label: '已兑现', tone: 'green' },
    fulfilled: { label: '已出票', tone: 'green' },
    withdrawn: { label: '已撤回', tone: 'neutral' },
    expired: { label: '已过期', tone: 'neutral' },
    closed: { label: '已结束', tone: 'neutral' },
  },
}

// 机构主体名：徽章前缀、订单详情右栏标题
export const PROVIDER_NAME = { food: '餐厅', shop: '商家', utility: '水电公司', travel: '出行' }
export const providerName = (domain) => PROVIDER_NAME[domain] || '机构'

// 订单弹层的分类胶囊，顺序固定；key 为空表示全部
export const DOMAINS = [
  { key: '', label: '全部' },
  { key: 'food', label: '外卖' },
  { key: 'shop', label: '网购' },
  { key: 'utility', label: '水电' },
  { key: 'travel', label: '出行' },
]

export const bankState = (code) => BANK_STATES[code] || { label: code || '—', tone: 'neutral' }
// 未知码值不显示后端原码，统一兜底「状态未知」；没有码值时显示「—」
export const providerState = (domain, code) =>
  PROVIDER_STATES[domain]?.[code] || PROVIDER_COMMON[code] || { label: code ? '状态未知' : '—', tone: 'neutral' }

// 金额：整数分 → ¥8,620.00
export function fen(n) {
  const v = Number(n) || 0
  const [int, dec] = (Math.abs(v) / 100).toFixed(2).split('.')
  return `${v < 0 ? '-' : ''}¥${int.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${dec}`
}

// 时间：含 +08:00 的 ISO 8601 → 「12:21」/「11-28 12:21」（按字符串取，不受本机时区影响）
export const hm = (iso) => (typeof iso === 'string' && iso.length >= 16 ? iso.slice(11, 16) : iso || '')
// 本机截止时刻（毫秒）→ HH:MM；后端 expires_at 按演示时钟算，显示到期时间要用 scenes/ttl.js 换算后的本机时刻
export const clockHm = (ms) => {
  if (!Number.isFinite(ms)) return ''
  const d = new Date(ms)
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
export const mdhm = (iso) => (typeof iso === 'string' && iso.length >= 16 ? `${iso.slice(5, 10)} ${iso.slice(11, 16)}` : iso || '')

// 计划提醒（H10 /api/plans/sync、H15 /dev/fast-forward 返回的 reminders[]）→ 对话里的一句陈述句。
// 后端字段：type birthday_reminder | salary_reminder（kind birthday | salary）、at（含 +08:00）、event.label、text
const mdCn = (iso) => (typeof iso === 'string' && iso.length >= 10 ? `${Number(iso.slice(5, 7))} 月 ${Number(iso.slice(8, 10))} 日` : '')
export function reminderText(r) {
  const kind = r?.kind || { birthday_reminder: 'birthday', salary_reminder: 'salary' }[r?.type]
  const at = r?.at || r?.event?.start_at
  if (kind === 'birthday' && mdCn(at)) return `日历显示 ${mdCn(at)}是${r.event?.label || '家人生日'}，需要准备礼物时可以直接告诉我。`
  if (kind === 'salary' && mdCn(at)) return `工资已于 ${mdCn(at)} ${hm(at)} 到账，需要往生活费罐存预算时可以直接告诉我。`
  return r?.text || ''
}
