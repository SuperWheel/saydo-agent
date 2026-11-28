// 出差场景（REQ-0007 8 号包）的 route-mock 夹具。字段格式按真实后端 apps/api/app/scenes/travel.py（分支 codex/req0007-backend）：
// D15 option、D17 trip（intents / alerts / tickets / orders / transfers）、D16 / D20 报价、H13 / H14、错误 {detail:{code,message,recoverable}}。
// 班次号、时刻、站点、金额是演示数据（与比赛口径 ¥338 / ¥30 / ¥320 一致），不照搬后端固定夹具的班次。
const T = (hm, d = '2026-12-01') => `${d}T${hm}:00+08:00`
const AS_OF = T('10:30', '2026-11-28')

const offer = (o) => ({
  variant: 'standard', wait_supported: false, deposit_fen: 0, cancellation_loss_fen: 0, eligible: true, reason: '',
  terms: '退票费18元，改签手续费10元。发车或起飞前30分钟截止退改。', ...o,
})
const rail = { provider_ref: 'travel.rail', class_ref: 'rail.standard', class_label: '二等座', mode: 'rail' }
const air = { provider_ref: 'travel.air', class_ref: 'air.standard', class_label: '经济舱', mode: 'air' }

export const G7311 = offer({
  ...rail, offer_ref: 'of-g7311', service_no: 'G7311', depart_at: T('08:12'), arrive_at: T('12:58'), station_refs: ['上海虹桥', '杭州东'],
  base_fen: 33800, sale_state: 'available', transfer_fen: 1200, transfer_minutes: 27, door_arrival: T('13:25'), estimated_total_fen: 35000, on_time: true,
})
export const MU5461 = offer({
  ...air, offer_ref: 'of-mu5461', service_no: 'MU5461', depart_at: T('11:50'), arrive_at: T('12:55'), station_refs: ['上海虹桥机场', '杭州萧山机场'],
  base_fen: 32000, sale_state: 'available', transfer_fen: 4500, transfer_minutes: 75, door_arrival: T('14:10'), estimated_total_fen: 36500,
  on_time: false, eligible: false, reason: '预计到会场时间超过截止',
})
// 截止放宽到 14:30 后：MU5461 售罄可候补（无款）；MU5465 预售（未开售、收订金）；G7315 未开售；MU5463 售罄不支持候补
export const MU5461_SOLD = { ...MU5461, sale_state: 'sold_out', eligible: true, reason: '', on_time: true, wait_supported: true }
export const MU5465 = offer({
  ...air, offer_ref: 'of-mu5465', service_no: 'MU5465', variant: 'presale', depart_at: T('11:30'), arrive_at: T('12:35'),
  station_refs: ['上海虹桥机场', '杭州萧山机场'], base_fen: 32000, sale_state: 'not_on_sale', sale_at: T('09:00', '2026-11-29'),
  deposit_fen: 5000, cancellation_loss_fen: 2000, transfer_fen: 4500, transfer_minutes: 75, door_arrival: T('13:50'), estimated_total_fen: 36500, on_time: true,
})
export const G7315 = offer({
  ...rail, offer_ref: 'of-g7315', service_no: 'G7315', variant: 'unreleased', depart_at: T('09:00'), arrive_at: T('13:46'),
  station_refs: ['上海虹桥', '杭州东'], base_fen: 35800, sale_state: 'not_on_sale', sale_at: T('10:00', '2026-11-29'),
  transfer_fen: 1200, transfer_minutes: 27, door_arrival: T('14:13'), estimated_total_fen: 37000, on_time: true,
})
export const MU5463 = offer({
  ...air, offer_ref: 'of-mu5463', service_no: 'MU5463', variant: 'no_waitlist', depart_at: T('11:20'), arrive_at: T('12:30'),
  station_refs: ['上海浦东机场', '杭州萧山机场'], base_fen: 30000, sale_state: 'sold_out', transfer_fen: 4500, transfer_minutes: 75,
  door_arrival: T('13:45'), estimated_total_fen: 34500, on_time: true,
})

export function intentOffer(o) {
  const { offer_ref, provider_ref, class_ref, class_label, mode, service_no, depart_at, arrive_at, station_refs, base_fen } = o
  return { offer_ref, provider_ref, class_ref, class_label, mode, service_no, depart_at, arrive_at, station_refs, base_fen }
}

export const CONSTRAINTS = { from_place: '上海', destination: '杭州', date: '2026-12-01', arrive_by: '14:00', budget_fen: 38000 }
export const baseTrip = (over = {}) => ({
  trip_id: 'T-0001', version: 1, trip_version: 1, constraints: { ...CONSTRAINTS },
  intents: [], alerts: [], orders: [], tickets: [], transfers: [], as_of: AS_OF, stale: false, ...over,
})

// 已出票：一张票 + 购票原单 + 接驳
export const TICKET = {
  ticket_ref: 'tk-1', ticket_no: 'G7311-5D0CE719AB24', station_refs: G7311.station_refs, order_id: 'O-0003', fare_fen: 33800, ...rail, service_no: 'G7311', passenger_ref: 'psg-1', offer_ref: 'of-g7311',
  depart_at: T('08:12'), arrive_at: T('12:58'), version: 1, state: 'issued',
}
export const BUY_ORDER = {
  order_id: 'O-0003', operation: 'trip.buy', provider_state: 'issued', bank_state: 'paid', receipt_ref: 'R-0003', amount_fen: 33800,
  refund_fen: 0, ticket_ref: 'tk-1', provider_order_ref: 'travel_order_1', source_ref: 'acct-1', as_of: AS_OF,
}
export const TRANSFER = { ticket_ref: 'tk-1', arrival_station: '杭州东', door_arrival: T('13:25'), transfer_fen: 1200 }
export const ticketedTrip = (over = {}) => baseTrip({ version: 1, tickets: [TICKET], orders: [BUY_ORDER], transfers: [TRANSFER], ...over })

// 后端出差对话出的卡：clarify + scene=travel + scene_data（D15 结果）
export const CLARIFY_CARD = (tripId = 'T-0001') => ({
  type: 'clarify', question: '比较铁路和航空，票款与接驳估价分别列示。', scene: 'travel',
  options: [{ label: 'G7311', selection: { type: 'scene_pick', ref: 'of-g7311' } }],
  scene_data: { trip_id: tripId, version: 1, trip_version: 1, constraints: { ...CONSTRAINTS }, map_available: true, options: [G7311] },
})

// 前端约定的草稿卡（后端对话目前不出这种卡，直接建行程）
export const DRAFT_CARD = {
  type: 'trip_draft',
  fields: { from_place: '上海', destination: '杭州', date: '2026-12-01', arrive_by: '14:00', budget_fen: 38000 },
  field_sources: { date: 'calendar' },
}

// D16 报价：按后端 _purchase_details + issue_quote 的字段
export const quote = (intent, o, over = {}) => {
  const deposit = ['presale', 'waitlist'].includes(intent) ? o.deposit_fen : 0
  const amount = { buy: o.base_fen, hold: 0, waitlist: deposit, presale: deposit, balance: o.base_fen, withdraw: 0 }[intent]
  return {
    quote_ref: `q-${intent}`, version: 1, module: 'travel', operation: `trip.${intent === 'presale' ? 'deposit' : intent}`,
    offer_ref: o.offer_ref, class_ref: o.class_ref, intent, trip_id: 'T-0001', trip_version: 1, title: `${o.service_no} ${o.class_label}`,
    provider_ref: o.provider_ref, item_ref: o.offer_ref, service_no: o.service_no, class_label: o.class_label, mode: o.mode, quantity: 1,
    base_fen: amount, fees_fen: 0, total_fen: amount, fare_fen: o.base_fen, deposit_fen: deposit, balance_due_fen: o.base_fen - deposit,
    hold_until: T('11:00', '2026-11-28'), cancellation_loss_fen: deposit ? o.cancellation_loss_fen : 0, wait_supported: o.wait_supported,
    terms: o.terms, required_grants: ['hold', 'withdraw'].includes(intent) ? [] : ['identity'], direction: amount ? 'out' : 'none', risk: (intent === 'buy' || amount) ? 'RED' : 'YELLOW', expires_at: T('10:40', '2026-11-28'), expires_in_s: 600,
    rows: [], ...over,
  }
}

const json = (route, body, status = 200) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
// 后端 fail()：{detail:{code(大写),message,recoverable: status===409, ...extra}}
export const err = (code, message, status = 409, extra = {}) => ({ __status: status, detail: { code, message, recoverable: status === 409, ...extra } })

/**
 * 装上全部 mock。返回 { state, calls }：
 * - state.trip / state.options / state.mapAvailable 可在用例里随时改，下次请求就按新值返回；
 * - state.handlers 里按名字覆盖单个接口（参数是本次请求记录；可返回 Promise；带 __status 时按该状态码返回 body 去掉 __status；
 *   返回 {__abort:true} 模拟网络不通）；D14 默认按 expected_version 判版本冲突；
 * - calls 记录每次请求 { name, method, path, body }。
 */
export async function mockTravel(page, { cards = [DRAFT_CARD], chatText = '比较铁路和航空，票款与接驳估价分别列示。' } = {}) {
  const state = {
    trip: baseTrip(), options: [MU5461, G7311], changeOptions: {}, mapAvailable: true, chatCards: cards, chatText,
    passengers: { items: [{ ref: 'psg-1', masked_label: '李* · 演示乘客', verified: true }] },
    handlers: {},
  }
  const calls = []
  const reply = async (route, name, fallback) => {
    const h = state.handlers[name]
    const body = h ? await h(calls.filter((c) => c.name === name).at(-1)) : fallback()
    if (body && body.__abort) return route.abort('failed') // 网络没通
    if (body && body.__status) {
      const { __status, ...rest } = body
      return json(route, rest, __status)
    }
    return json(route, body)
  }
  const record = (route, name) => {
    const req = route.request()
    const url = new URL(req.url())
    let body = null
    try { body = req.postDataJSON() } catch { body = null }
    const c = { name, method: req.method(), path: url.pathname + url.search, body }
    calls.push(c)
    return c
  }
  const basic = () => ({ trip_id: state.trip.trip_id, version: state.trip.version, trip_version: state.trip.version, constraints: state.trip.constraints })

  await page.route('**/api/chat', (route) => {
    record(route, 'chat')
    return json(route, {
      session_id: 's-travel', trace_id: null,
      reply: { text: state.chatText, source: 'template', workflow: null, elapsed_ms: 1 }, cards: state.chatCards,
    })
  })
  await page.route(/\/api\/scene\/trips(\/.*)?(\?.*)?$/, (route) => {
    const req = route.request()
    const { pathname } = new URL(req.url())
    const m = req.method()
    const rest = pathname.replace(/^\/api\/scene\/trips\/?/, '')
    const [, sub, alertRef] = rest.split('/')
    if (!rest && m === 'POST') { record(route, 'D13'); return reply(route, 'D13', basic) }
    if (!sub && m === 'PATCH') {
      const c = record(route, 'D14')
      return reply(route, 'D14', () => {
        const { expected_version: v, ...changes } = c.body
        if (v !== state.trip.version) return err('TRIP_VERSION_CHANGED', '请刷新行程后修改')
        state.trip = { ...state.trip, version: state.trip.version + 1, constraints: { ...state.trip.constraints, ...changes } }
        return basic()
      })
    }
    if (!sub && m === 'GET') { record(route, 'D17'); return reply(route, 'D17', () => state.trip) }
    if (sub === 'options') {
      record(route, 'D15')
      const params = new URL(req.url()).searchParams
      const ticket = params.get('ticket_ref')
      const mode = params.get('mode')
      const options = ticket ? state.changeOptions[ticket] || [] : state.options
      return reply(route, 'D15', () => ({ ...basic(), map_available: state.mapAvailable, options: options.filter((o) => !mode || o.mode === mode) }))
    }
    if (sub === 'quotes') {
      const c = record(route, 'D16')
      return reply(route, 'D16', () => {
        const { intent, intent_id, presale_order_ref, offer_ref } = c.body
        const parent = state.trip.intents.find((i) => i.intent_id === intent_id || i.order_id === presale_order_ref)
        const o = parent?.offer || state.options.find((item) => item.offer_ref === offer_ref)
        if (!o) return err('OFFER_NOT_FOUND', '该行程没有此班次或席舱，请重新比选', 404)
        const amounts = { trip_version: state.trip.version }
        if (parent) {
          const paid = parent.paid_fen
          const loss = parent.cancellation_loss_fen
          const total = intent === 'balance' ? o.base_fen - paid : paid - loss
          Object.assign(amounts, { deposit_fen: paid, balance_due_fen: o.base_fen - paid, base_fen: total, total_fen: total })
          if (intent === 'withdraw') Object.assign(amounts, {
            refund_fen: total, cancellation_loss_fen: loss, direction: total ? 'in' : 'none', risk: paid ? 'RED' : 'YELLOW',
          })
        }
        return quote(intent, o, amounts)
      })
    }
    if (sub === 'alerts' && m === 'POST') {
      const c = record(route, 'D18')
      return reply(route, 'D18', () => ({ alert_ref: 'al-1', offer_ref: c.body.offer_ref, kind: c.body.kind, state: 'watching', expires_at: c.body.expires_at, trip_version: 1 }))
    }
    if (sub === 'alerts' && m === 'DELETE' && alertRef) { record(route, 'D19'); return reply(route, 'D19', () => ({ alert_ref: alertRef, state: 'withdrawn' })) }
    if (sub === 'aftersale-quotes') { record(route, 'D20'); return reply(route, 'D20', () => ({})) }
    return json(route, { detail: 'not mocked' }, 404)
  })
  await page.route(/\/api\/scene\/orders\/[^/?]+$/, (route) => {
    record(route, 'H12')
    return reply(route, 'H12', () => ({}))
  })
  // H06：不扣款的出行操作（退票、免费保留、无款候补、撤回、改签不补差）由场景卡直接提交，不带 source_ref
  let actionSeq = 0
  await page.route('**/api/scene/proposals', (route) => {
    const c = record(route, 'H06')
    return reply(route, 'H06', () => {
      if (c.body.source_ref) return err('SOURCE_FIXED', '此操作无需选择付款来源', 422)
      actionSeq += 1
      const action_id = `A-${actionSeq}`
      return { action_id, digest: `d-${actionSeq}`, trace_id: `t-${actionSeq}`, card: {
        type: 'confirm', action_id, digest: `d-${actionSeq}`, title: `业务办理 ${c.body.operation}`, rows: [['业务', c.body.operation]],
        fields: { operation: c.body.operation, ref: c.body.ref, source_ref: null }, level: 'YELLOW', level_label: '需要确认', reasons: [],
        expires_at: T('10:45', '2026-11-28'), expires_in_s: 300, status: 'pending', amount: '0.00',
      } }
    })
  })
  await page.route(/\/api\/scene\/profile-refs(\?.*)?$/, (route) => {
    record(route, 'H13')
    return reply(route, 'H13', () => state.passengers)
  })
  await page.route('**/api/scene/disclosures', (route) => {
    const c = record(route, 'H14')
    const scope = { recipient: c.body.recipient, purpose: c.body.purpose, subject_ref: c.body.subject_ref, context_ref: c.body.context_ref }
    return reply(route, 'H14', () => (c.body.allow
      ? { status: 'allowed', grant_ref: c.body.subject_ref === 'psg-1' ? 'G-1' : `G-${c.body.subject_ref}`, expires_at: T('11:00', '2026-11-28'), expires_in_s: 600, ...scope, fields: c.body.fields, module_version: 1 }
      : { status: 'withheld', ...scope }))
  })
  return { state, calls }
}
