// 同一 trip_id 的多张行程卡共享一份数据：任何一张卡重读 D17 / D15，其他同 id 的卡跟着更新。
// 后端在 trip.* 回执后会追加新的 {type:'trip', trip_id} 卡，新卡挂载时重读 D17，旧卡也就刷新了。
import { reactive } from 'vue'
import { getTrip, order, passengers, tripOptions } from './travelApi'
import { adaptOption } from './travelAdapt'

const trips = reactive({})
const holders = {} // trip_id → 挂着的行程卡数；最后一张卡卸载（如换账号清空对话）时丢掉缓存，避免串数据和无限增长

const isDisconnected = (e) => e?.status === 409 && e.code === 'module_disconnected'

export function tripEntry(id) {
  if (!trips[id]) {
    trips[id] = {
      trip: null, loading: false, error: '', disconnected: false,
      options: null, mapAvailable: true, optLoading: false, optError: '', optDisconnected: false, people: null,
      optVersion: null, // 这批候选对应的行程版本（D15 响应里的 version）；和 D17 版本不一致时候选不能选
      seen: {}, // 这份行程读到过的全部候选（offer_ref → 候选）：改了日期或起终点后，旧意向、旧票仍要靠它显示班次和办理撤回、补尾款
      recompare: false, // 已退票的行程改过条件：重新进入比较
    }
  }
  return trips[id]
}

export function retainTrip(id) { holders[id] = (holders[id] || 0) + 1 }
export function releaseTrip(id) {
  holders[id] = (holders[id] || 1) - 1
  if (holders[id] <= 0) { delete holders[id]; delete trips[id] }
}

// D17：读整份行程。已有数据时刷新失败只记 error，保留最后一次成功的数据和 as_of，由卡片提示「数据截至」和重试

export async function refreshTrip(id) {
  const e = tripEntry(id)
  const my = (e.tripSeq = (e.tripSeq || 0) + 1) // 只认最新一次请求：先发后到的旧响应不回滚新数据
  e.loading = true
  try {
    const t = await getTrip(id)
    if (trips[id] !== e || my !== e.tripSeq) return e
    e.trip = t
    e.error = ''
    e.disconnected = false
  } catch (err) {
    if (trips[id] !== e || my !== e.tripSeq) return e
    if (isDisconnected(err)) e.disconnected = true
    else if (err?.status === 404) { e.trip = null; e.options = null; e.seen = {}; e.error = err.message || '行程不存在' } // 行程不在本人名下或已删除：不再显示旧数据
    else e.error = err.message || '请求失败'
  } finally {
    if (trips[id] === e && my === e.tripSeq) e.loading = false
  }
  return e
}

// D15：读铁航候选
export async function refreshOptions(id) {
  const e = tripEntry(id)
  const my = (e.optSeq = (e.optSeq || 0) + 1)
  e.optLoading = true
  try {
    const r = await tripOptions(id)
    if (trips[id] !== e || my !== e.optSeq) return e
    e.options = (r.options || []).map(adaptOption)
    e.optVersion = r.version ?? null
    e.seen = { ...e.seen, ...Object.fromEntries(e.options.map((o) => [o.offer_ref, o])) }
    e.mapAvailable = r.map_available !== false
    e.optError = ''
    e.optDisconnected = false
  } catch (err) {
    if (trips[id] !== e || my !== e.optSeq) return e
    if (isDisconnected(err)) e.optDisconnected = true
    else e.optError = err.message || '请求失败'
  } finally {
    if (trips[id] === e && my === e.optSeq) e.optLoading = false
  }
  return e
}

// H13 乘客档案：只用来在车票上显示脱敏姓名，每份行程读一次；读不到就不显示姓名
export async function loadPeople(id) {
  const e = tripEntry(id)
  if (e.people) return
  e.people = []
  try {
    const r = await passengers()
    if (trips[id] === e) e.people = r.items || []
  } catch { /* 不影响行程卡 */ }
}

// 退款到账：D17 只读存下来的银行状态，不会自己去对账；H12 读原单时才按银行流水更新。
// 所以车票段有「退款处理中」的退票单时，逐单读一次 H12，有变化就重读 D17
export async function reconcileRefunds(id, orderIds) {
  const e = tripEntry(id)
  let moved = false
  for (const oid of orderIds) {
    try {
      const r = await order(oid)
      if (r?.bank_state && r.bank_state !== 'refund_pending') moved = true
    } catch { /* 读不到就保持处理中 */ }
  }
  if (moved && trips[id] === e) await refreshTrip(id)
}
