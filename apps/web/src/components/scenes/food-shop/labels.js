// 生活订单状态码 → 显示文字和色调（g 绿 / y 黄 / n 灰）。码值和文字的单一来源是公共层 sceneLabels.js，
// 这里只把公共色调换成本包订单卡用的 g / y / n。
import { bankState as commonBank, providerState as commonProvider } from '../../../sceneLabels'

const TONE = { green: 'g', info: 'g', yellow: 'y', neutral: 'n' }
const short = (s) => ({ ...s, tone: TONE[s.tone] || 'n' })

// 四节点进度（取消、退货这类售后状态不在进度条上）
export const TRACKS = {
  food: ['accepted', 'preparing', 'delivering', 'delivered'],
  shop: ['accepted', 'pending_shipment', 'shipped', 'delivered'],
}

// 外卖规格码（后端 commerce.py MEALS 的 specs）→ 显示文字；未知码原样显示
const SPECS = { standard: '常规', less_rice: '少饭' }
export const specLabel = (code) => SPECS[code] || code || ''

export const bankState = (code) => short(commonBank(code))
export const providerState = (domain, code) => short(commonProvider(domain, code))
