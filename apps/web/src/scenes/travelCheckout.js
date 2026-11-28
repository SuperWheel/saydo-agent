// 出差场景要扣款（购票、订金、尾款、收费候补、改签补差）时推给聊天的 scene_checkout 卡；不扣款的操作见文末 chargesSource。
// 字段按 5 号包「决定 5」：{type, operation, ref, ref_version, title, amount_fen, fees_fen?, expires_at, rows, grant_ref?, trip_id}。
// 纯函数，不引 vue / vant，Playwright 可以在 Node 里直接 import 断言金额。
// 金额全部取服务端报价：购票只用票价报价 total_fen，接驳估价从不计入。

// 列表、标题里的金额：整元不带小数（¥338），有角分时带两位
export function yuan(fen) {
  const v = Number(fen || 0) / 100
  const whole = Number.isInteger(v)
  return `¥${v.toLocaleString('en-US', { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 })}`
}

// 确认类行里的金额：一律两位小数（¥338.00）
export function yuan2(fen) {
  return `¥${(Number(fen || 0) / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

// 时间：后端给 +08:00 的 ISO 8601，直接截取，不经过本机时区
export const hm = (iso) => (iso ? (iso.length > 5 ? iso.slice(11, 16) : iso) : '')
export const md = (iso) => (iso ? iso.slice(5, 10) : '')
export const mdhm = (iso) => (iso ? `${md(iso)} ${hm(iso)}` : '')
// 到会场截止发给后端时用含 +08:00 的完整时间（PRD 时间约定）：日期 + 时分；已是完整时间就照传
export const arriveIso = (date, v) => (!v || String(v).length > 5 ? v : `${String(date).slice(0, 10)}T${v}:00+08:00`)
const WEEK = '日一二三四五六'
export function weekday(date) {
  const d = String(date || '').slice(0, 10)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(d)) return ''
  return `周${WEEK[new Date(`${d}T00:00:00Z`).getUTCDay()]}`
}

// 班次一行：「G7311 12-01 08:12 上海虹桥 → 杭州东」
export function serviceLine(s) {
  if (!s) return ''
  const from = s.from_label ?? s.station_refs?.from_label ?? ''
  const to = s.to_label ?? s.station_refs?.to_label ?? ''
  return `${s.service_no} ${md(s.depart_at)} ${hm(s.depart_at)} ${from} → ${to}`.replace(/\s+/g, ' ').trim()
}

const TITLES = {
  'trip.buy': '实名购票',
  'trip.deposit': '预售订金',
  'trip.balance': '预售尾款',
  'trip.waitlist': '登记机构候补',
  'trip.hold': '免费预留',
  'trip.withdraw': '撤回意向',
  'trip.change': '改签',
  'trip.refund': '退票',
}
const WITHDRAW_TITLES = { waitlist: '撤回候补', hold: '撤回预留', presale: '撤回预订' }

/**
 * 金额字段按后端 D16 报价：total_fen 是本次应付（或撤回时退回）的金额，fare_fen 是票价，deposit_fen 是订金 / 押金（补尾款时是已付订金），
 * balance_due_fen 是尾款，cancellation_loss_fen 是取消损失，refund_fen 是撤回退回，hold_until 是保留或候补截止。
 * @param {string} op 提议操作，trip.buy / deposit / balance / waitlist / hold / withdraw / change / refund
 * @param {object} quote D16 或 D20 的报价（都带 quote_ref、version）
 * @param {object} ctx { tripId, service（班次：service_no/depart_at/from_label/to_label）, classLabel,
 *                      passengerLabel, grantRef, intent（撤回、补尾款时的原意向）, ticket（售后的原票）, newService（改签新班次） }
 */
export function buildCheckout(op, quote, ctx = {}) {
  const q = quote || {}
  const service = serviceLine(ctx.service)
  const cls = ctx.classLabel || q.class_label || ''
  const passenger = ctx.passengerLabel || ''
  let amount = 0
  let rows = []
  let title = TITLES[op] || op

  switch (op) {
    case 'trip.buy':
      amount = q.total_fen // 只取票价报价，不加接驳 transfer_fen
      rows = [['乘客', passenger], ['班次', service], ['席别', cls], ['已付', yuan2(0)], ['本次应付', yuan2(amount)]]
      break
    case 'trip.deposit':
      amount = q.total_fen // = 订金
      rows = [['乘客', passenger], ['班次', service], ['席别', cls], ['票价', yuan2(q.fare_fen)],
        ['尾款（出票前付）', yuan2(q.balance_due_fen)], ['取消损失', yuan2(q.cancellation_loss_fen)], ['本次应付', yuan2(amount)]]
      break
    case 'trip.balance':
      if (ctx.intent?.kind === 'waitlist') title = '候补补余款'
      amount = q.total_fen // 尾款 = 票价 − 已付订金（收费候补兑现后是票价 − 已付押金），后端已算好
      rows = [['原预订单', ctx.intent?.presale_order_ref || q.presale_order_ref || ''], ['乘客', passenger], ['班次', service],
        ['票价', yuan2(q.fare_fen)], [ctx.intent?.kind === 'waitlist' ? '已付押金' : '已付订金', yuan2(q.deposit_fen)], ['本次应付', yuan2(amount)]]
      break
    case 'trip.waitlist': {
      // 收费候补（押金 + 取消损失）按资金承诺处理，金额取服务端字段；为 0 才是无款候补
      amount = q.total_fen || 0
      rows = [['乘客', passenger], ['班次', service], ['席别', cls], ['候补截止', mdhm(q.hold_until)]]
      if (amount) rows.push(['押金', yuan2(amount)])
      if (q.cancellation_loss_fen) rows.push(['取消损失', yuan2(q.cancellation_loss_fen)])
      rows.push(['本次应付', yuan2(amount)])
      break
    }
    case 'trip.hold':
      rows = [['班次', service], ['席别', cls], ['保留到', mdhm(q.hold_until)], ['本次应付', yuan2(0)]]
      break
    case 'trip.withdraw': {
      const it = ctx.intent || {}
      title = WITHDRAW_TITLES[it.kind] || title
      rows = [['意向', it.label || service]]
      const paid = it.deposit_fen || 0
      if (paid || q.cancellation_loss_fen) {
        rows.push(['已付', yuan2(paid)], ['取消损失', yuan2(q.cancellation_loss_fen)], ['预计退回', yuan2(q.refund_fen ?? q.total_fen)])
      } else {
        rows.push(['费用', yuan2(0)])
      }
      break
    }
    case 'trip.change': {
      amount = q.additional_fen
      const t = ctx.ticket || {}
      rows = [['原票', `${serviceLine(t)} · ${yuan2(q.old_fen)}`], ['新票', `${serviceLine(ctx.newService)} · ${yuan2(q.new_fen)}`],
        ['改签手续费', yuan2(q.fee_fen)], q.refund_fen > 0 ? ['预计退回', yuan2(q.refund_fen)] : ['需补', yuan2(q.additional_fen)]]
      break
    }
    case 'trip.refund': {
      const t = ctx.ticket || {}
      rows = [['原票', `${serviceLine(t)} · ${yuan2(q.old_fen)}`], ['退票手续费', yuan2(q.fee_fen)], ['预计退回', yuan2(q.refund_fen)]]
      break
    }
    default:
      break
  }

  const card = {
    type: 'scene_checkout',
    operation: op,
    ref: q.quote_ref,
    ref_version: q.version,
    title,
    amount_fen: amount || 0,
    expires_at: q.expires_at || q.effective_until,
    ...(q.deadline_ms != null ? { deadline_ms: q.deadline_ms } : {}), // 本机截止时刻（ttl.stamp），确认卡按它判断过期
    rows,
    trip_id: ctx.tripId,
  }
  if ((op === 'trip.change' || op === 'trip.refund') && q.fee_fen) card.fees_fen = q.fee_fen
  if (ctx.grantRef) card.grant_ref = ctx.grantRef
  return card
}

/**
 * 这次操作要不要从用户账户扣款。只有扣款（后端报价 direction=out）才推 scene_checkout 选付款来源；
 * 退票、免费保留、无款候补、撤回意向、改签到不补差的班次（direction=in / none）由场景卡直接调 H06，不带 source_ref
 * （后端 scenes/banking.py 对非 out 的操作收到 source_ref 返回 422 SOURCE_FIXED）。
 * 报价没带 direction 时按操作和金额推断，和后端 travel.py 的算法一致。
 */
export function chargesSource(op, quote) {
  const q = quote || {}
  if (q.direction) return q.direction === 'out'
  if (op === 'trip.refund' || op === 'trip.withdraw' || op === 'trip.hold') return false
  if (op === 'trip.change') return (q.additional_fen || 0) > 0
  return (q.total_fen || 0) > 0
}

// 不扣款操作直接提交 H06 的请求体（不含 request_id，由调用处按幂等槽补上；ref_version 必须是整数）
export function directProposal(op, quote, ctx = {}) {
  const body = { operation: op, ref: quote.quote_ref, ref_version: quote.version, session_id: ctx.sessionId ?? null }
  if (ctx.grantRef) body.grant_ref = ctx.grantRef
  if (ctx.tripId) body.trip_id = ctx.tripId
  return body
}
