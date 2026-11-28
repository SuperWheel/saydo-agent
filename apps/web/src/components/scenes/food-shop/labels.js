// 生活订单状态码 → 显示文字和色调（g 绿 / y 黄 / n 灰）。
// 合并 5 号包时搬进 sceneLabels.js：BANK_STATES 用 5 号包的，下面两组放到 PROVIDER_STATES.food / shop。
export const BANK_STATES = {
  unpaid: { label: '未扣款', tone: 'n' },
  paid: { label: '已扣款', tone: 'g' },
  refunding: { label: '退款中', tone: 'y' },
  refunded: { label: '已退款', tone: 'g' },
}

export const PROVIDER_STATES = {
  food: {
    accepted: { label: '已接单', tone: 'g' },
    cooking: { label: '制作中', tone: 'g' },
    delivering: { label: '配送中', tone: 'g' },
    delivered: { label: '已送达', tone: 'g' },
    cancelled: { label: '已取消', tone: 'n' },
  },
  shop: {
    accepted: { label: '已受理', tone: 'g' },
    pending_shipment: { label: '待发货', tone: 'g' },
    shipped: { label: '已发货', tone: 'g' },
    received: { label: '已签收', tone: 'g' },
    returning: { label: '退货中', tone: 'y' },
    returned: { label: '已退货', tone: 'g' },
  },
}

// 四节点进度（取消、退货这类售后状态不在进度条上）
export const TRACKS = {
  food: ['accepted', 'cooking', 'delivering', 'delivered'],
  shop: ['accepted', 'pending_shipment', 'shipped', 'received'],
}

// 未知码原样显示
export const bankState = (code) => BANK_STATES[code] || { label: code || '', tone: 'n' }
export const providerState = (domain, code) => PROVIDER_STATES[domain]?.[code] || { label: code || '', tone: 'n' }
