// REQ-0007 午餐选购与普通网购：日历、外卖、商城、生活订单售后报价接口（D01–D05、D21）。
// http 暂用 5 号包替身，合并后改成 api.js 的 http。
import { http } from '../components/scenes/food-shop/_pending5/scene'

const enc = encodeURIComponent
const qs = (params) => new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== '')).toString()

export const foodShopApi = {
  // D01：读取获准的会议窗口，purpose=meal
  calendarEvents: (from, to) => http.get(`/api/scene/calendar/events?${qs({ from, to, purpose: 'meal' })}`),
  // D02：按含费预算、库存和最晚送达推荐 → {eligible[], excluded[]}
  foodOptions: (body) => http.post('/api/scene/food/options', body),
  // D03：对所选规格、份数和地址重算最终报价 → Quote + store_ref、delivery_window
  foodQuote: (body) => http.post('/api/scene/food/quotes', body),
  // D04：按品类、预算、用途返回商城目录 → {items[]}
  shopItems: (params) => http.get(`/api/scene/shop/items?${qs(params)}`),
  // D05：按 SKU、尺码和数量核价 → Quote + sku、size、shipping_fen、delivery_window、return_terms
  shopQuote: (body) => http.post('/api/scene/shop/quotes', body),
  // D21：原单能否取消／退货和退款金额 → Quote + cancellable、fee_fen、refund_fen、original_source
  cancelQuote: (orderId, reason) => http.post(`/api/scene/orders/${enc(orderId)}/cancel-quote`, reason ? { reason } : {}),
}
