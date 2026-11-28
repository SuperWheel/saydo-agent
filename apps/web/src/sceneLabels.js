// 跨场景的文字和徽章色（REQ-0007 决定 5「状态文字」）。银行侧码值与后端 H11/H12 一致；机构侧各领域码由 6/7/8 补。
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

// 机构侧通用状态：按领域查不到时查这里，再查不到显示后端原码。pending:true 的状态在订单详情出「刷新」
export const PROVIDER_COMMON = {
  pending: { label: '结果未定', tone: 'yellow', pending: true },
  failed: { label: '未成功', tone: 'neutral' },
  cancelled: { label: '已取消', tone: 'neutral' },
}

export const PROVIDER_STATES = {
  // 6/7/8 号工作包在此补本领域码值（外卖：6 号）
  food: {},
  // 6/7/8 号工作包在此补本领域码值（网购：6 号）
  shop: {},
  // 6/7/8 号工作包在此补本领域码值（水电：7 号）
  utility: {},
  // 6/7/8 号工作包在此补本领域码值（出行：8 号）
  travel: {},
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
export const providerState = (domain, code) =>
  PROVIDER_STATES[domain]?.[code] || PROVIDER_COMMON[code] || { label: code || '—', tone: 'neutral' }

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
