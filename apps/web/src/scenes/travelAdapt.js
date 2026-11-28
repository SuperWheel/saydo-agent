// 把真实后端（apps/api/app/scenes/travel.py）的 D15 / D17 响应整理成行程卡要显示的样子。纯函数，Playwright 可以在 Node 里直接 import。
// 行程阶段和票证展示行按 tickets / intents / alerts / orders / transfers 整理；
// 金额、状态一律取后端字段，不在前端另算。

// D15 option：station_refs 是 [出发站, 到达站]；有押金且支持候补是收费候补，有订金且不支持候补是预售
export function adaptOption(o) {
  const [fromLabel = '', toLabel = ''] = Array.isArray(o.station_refs) ? o.station_refs : []
  const out = { ...o, from_label: fromLabel, to_label: toLabel }
  if (o.wait_supported) { // 收费候补：押金和取消损失
    out.wait_deposit_fen = o.deposit_fen || 0
    out.wait_cancellation_loss_fen = o.cancellation_loss_fen || 0
  } else if ((o.deposit_fen || 0) > 0) {
    out.presale = {
      deposit_fen: o.deposit_fen,
      balance_due_fen: o.base_fen - o.deposit_fen,
      cancellation_loss_fen: o.cancellation_loss_fen || 0,
    }
  }
  return out
}

/**
 * @param {object} t D17 原样响应
 * @param {object} ctx { options: adaptOption 后的 D15 候选, people: H13 乘客 items }
 */
export function adaptTrip(t, { options = [], people = [] } = {}) {
  if (!t) return null
  const optionOf = (ref) => options.find((o) => o.offer_ref === ref)
  const label = (ref) => {
    const o = optionOf(ref)
    return o ? `${o.service_no} ${o.class_label || ''}`.trim() : ''
  }
  const orders = Object.fromEntries((t.orders || []).map((o) => [o.order_id, o]))
  const transfers = Object.fromEntries((t.transfers || []).map((x) => [x.ticket_ref, x]))
  const passengerLabel = (ref) => (people.find((p) => p.ref === ref)?.masked_label || '').split(' · ')[0]
  const rawTickets = t.tickets || []
  const rawIntents = t.intents || []

  // 关注与意向：只读提醒（alerts）在前，机构意向（intents）在后；出票中的购票意向放到车票段
  const alerts = (t.alerts || []).map((a) => ({
    ...a, intent_id: a.alert_ref, kind: a.kind === 'on_sale' ? 'on_sale_alert' : 'availability_alert', label: label(a.offer_ref),
  }))
  const intents = rawIntents.filter((i) => ['waitlist', 'hold', 'presale'].includes(i.kind)).map((i) => {
    const o = adaptOption(i.offer)
    return {
      ...i, offer: o, label: `${o.service_no} ${o.class_label}`, class_ref: o.class_ref, deposit_fen: i.paid_fen || 0,
      balance_due_fen: o.base_fen - (i.paid_fen || 0), presale_order_ref: i.order_id,
    }
  })

  // 车票：一张后端票一行；扣了款还在出票的意向也占一行（票号没回）
  const tickets = rawTickets.map((k) => {
    const o = optionOf(k.offer_ref)
    const order = orders[k.order_id] || {}
    const row = {
      ticket_ref: k.ticket_ref, order_id: k.order_id, offer_ref: k.offer_ref, mode: k.mode, service_no: k.service_no,
      ticket_no: k.ticket_no, version: k.version, class_ref: k.class_ref, class_label: k.class_label || o?.class_label || '',
      depart_at: k.depart_at, arrive_at: k.arrive_at, from_label: k.station_refs?.[0] || o?.from_label || '',
      to_label: k.station_refs?.[1] || o?.to_label || '', passenger_ref: k.passenger_ref, passenger_label: passengerLabel(k.passenger_ref),
      fare_fen: k.fare_fen, bank_state: order.bank_state || 'paid', amount_fen: order.amount_fen ?? k.fare_fen,
    }
    // 补尾款出的票：出票单只是尾款，银行实扣要加上原预订单的订金（或候补押金）
    if (order.operation === 'trip.balance' && orders[order.parent_order_id]) {
      row.amount_fen = (order.amount_fen || 0) + (orders[order.parent_order_id].amount_fen || 0)
    }
    if (k.state === 'issued') {
      row.provider_state = 'issued'
      const before = rawTickets.find((x) => x.aftersale_order_id === k.order_id) // 改签换来的新票
      if (before) { // 原票按票面算（连续改签时上一张票的订单是改签差价，不是票面）；改签单是退款方向时是退差，不是补差
        row.amount_fen = before.fare_fen
        const refundSide = ['refund_pending', 'refunded'].includes(order.bank_state)
        row.additional_fen = refundSide ? 0 : order.amount_fen || 0
        if (refundSide) row.change_refund_fen = order.amount_fen || 0 // 银行状态保留改签单自己的（退差处理中 / 已到账），对账靠它
      }
      const tr = transfers[k.ticket_ref]
      if (tr) Object.assign(row, { door_arrival: tr.door_arrival, transfer_fen: tr.transfer_fen })
    } else if (k.state === 'exchanged') {
      row.provider_state = 'changed'
      row.replaced_by = rawTickets.find((x) => x.order_id === k.aftersale_order_id)?.service_no || ''
    } else if (k.state === 'refunded') {
      const r = orders[k.aftersale_order_id] || {}
      row.aftersale_order_id = k.aftersale_order_id
      row.provider_state = r.provider_state || 'refund_accepted'
      row.bank_state = r.bank_state || 'refund_pending'
      row.refund_fen = r.amount_fen ?? 0
      row.fee_fen = r.amount_fen != null ? k.fare_fen - r.amount_fen : null
    } else {
      row.provider_state = k.state
    }
    return row
  })
  rawIntents.filter((i) => i.state === 'issuing').forEach((i) => {
    const o = adaptOption(i.offer)
    const order = orders[i.order_id] || {}
    tickets.unshift({
      ticket_ref: null, order_id: i.order_id, offer_ref: i.offer_ref, mode: o?.mode, service_no: o?.service_no || '',
      class_label: o?.class_label || '', depart_at: o?.depart_at, arrive_at: o?.arrive_at, from_label: o?.from_label || '',
      to_label: o?.to_label || '', passenger_ref: i.passenger_ref, passenger_label: passengerLabel(i.passenger_ref), provider_state: 'issuing',
      bank_state: order.bank_state || 'paid', amount_fen: order.amount_fen ?? i.paid_fen,
    })
  })

  // 有效的票在前，已改签、已退的在后
  const ended = (k) => (['changed', 'refund_accepted', 'refunded'].includes(k.provider_state) ? 1 : 0)
  tickets.sort((a, b) => ended(a) - ended(b))

  const issued = rawTickets.some((k) => k.state === 'issued')
  let stage = 'comparing'
  if (issued) stage = rawTickets.some((k) => k.state === 'exchanged') ? 'changed' : 'ticketed'
  else if (rawIntents.some((i) => i.state === 'issuing')) stage = 'issuing'
  // 改签后又退了新票：链上只剩已改签和已退的票，也算行程已取消
  else if (rawTickets.some((k) => k.state === 'refunded') && rawTickets.every((k) => ['refunded', 'exchanged'].includes(k.state))) stage = 'refunded'

  return {
    trip_id: t.trip_id, version: t.version, constraints: t.constraints || {}, stale: !!t.stale,
    as_of: t.as_of, stage, intents: [...alerts, ...intents], tickets,
  }
}
