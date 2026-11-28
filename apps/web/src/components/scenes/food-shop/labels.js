// 生活订单状态码 → 显示文字和色调（g 绿 / y 黄 / n 灰）。
// 合并 5 号包时搬进 sceneLabels.js：BANK_STATES 用 5 号包的，下面两组放到 PROVIDER_STATES.food / shop。
// 码值和后端 scenes/banking.py（bank_state）、scenes/commerce.py（provider_state）一致
export const BANK_STATES = {
  unpaid: { label: '未扣款', tone: 'n' },
  paid: { label: '已扣款', tone: 'g' },
  refund_pending: { label: '退款中', tone: 'y' },
  refunded: { label: '已退款', tone: 'g' },
}

export const PROVIDER_STATES = {
  food: {
    accepted: { label: '已接单', tone: 'g' },
    preparing: { label: '制作中', tone: 'g' },
    delivering: { label: '配送中', tone: 'g' },
    delivered: { label: '已送达', tone: 'g' },
    cancelled: { label: '已取消', tone: 'n' },
  },
  shop: {
    accepted: { label: '已受理', tone: 'g' },
    pending_shipment: { label: '待发货', tone: 'g' },
    shipped: { label: '已发货', tone: 'g' },
    delivered: { label: '已签收', tone: 'g' },
    cancelled: { label: '已取消', tone: 'n' },
    return_accepted: { label: '退货中', tone: 'y' },
    returned: { label: '已退货', tone: 'g' },
  },
}

// 四节点进度（取消、退货这类售后状态不在进度条上）
export const TRACKS = {
  food: ['accepted', 'preparing', 'delivering', 'delivered'],
  shop: ['accepted', 'pending_shipment', 'shipped', 'delivered'],
}

// 外卖规格码（后端 commerce.py MEALS 的 specs）→ 显示文字；未知码原样显示
const SPECS = { standard: '常规', less_rice: '少饭' }
export const specLabel = (code) => SPECS[code] || code || ''

// 未知码原样显示
export const bankState = (code) => BANK_STATES[code] || { label: code || '', tone: 'n' }
export const providerState = (domain, code) => PROVIDER_STATES[domain]?.[code] || { label: code || '', tone: 'n' }
