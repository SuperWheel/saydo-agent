// REQ-0007 验收 8.5：铁路、航空从同一初始种子分别复演（真实后端，规则模式，不用 route mock）。
// 每条路径开头由 helpers 的 page 夹具调 /dev/seed 重置演示数据，再过进入人脸核身。
// 时钟：DEMO_DATE=2026-10-30，「三天后」= 2026-11-02；未出票、超窗、开售、候补兑现和过期用 /dev/fast-forward 推进演示时钟。
// 证据：关键状态截图和接口读回（行程、原单、账户余额）写到 docs/acceptance/req07/8-travel/。
// 夹具（apps/api/app/scenes/travel.py _SERVICES/_VARIANTS）：高铁 G7301 ¥338 10:00 发车、接驳 ¥12；航班 MU5101 ¥320 11:00 起飞、接驳 ¥45；
// 晚 20 分钟的 later 班次票价 +¥20（G7302 ¥358、MU5102 ¥340）；pending_issue（G7309、MU5109）扣款后票号延迟 2 分钟返回。
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { cards, confirmYellow, expect, passEntryFace, say, test } from './helpers.js'

const OUT = new URL('../../../docs/acceptance/req07/8-travel/', import.meta.url)
mkdirSync(OUT, { recursive: true })
const ASK = '三天后我要去杭州出差，14:00 前到会场，预算 380 元。帮我比较高铁和飞机。'
const AGAIN = '三天后我要去杭州出差，帮我看看这个行程。' // 不带时间和预算：沿用会话里的同一行程，只重读，不改条件
const DAY = '2026-11-02'

const MODES = [
  { key: 'rail', label: '铁路', no: 'G7301', fare: 338, transfer: 12, later: 'G7302', laterFare: 358, pending: 'G7309',
    depart: '10:00', cutoff: '09:35', used: '10:05', refund: 320, relax: false, other: 'MU5101' },
  { key: 'air', label: '航空', no: 'MU5101', fare: 320, transfer: 45, later: 'MU5102', laterFare: 340, pending: 'MU5109',
    depart: '11:00', cutoff: '10:35', used: '11:05', refund: 302, relax: true, other: 'G7301' },
]

// ---------- 证据 ----------
const shot = (loc, name) => loc.screenshot({ path: fileURLToPath(new URL(`${name}.png`, OUT)) })
const save = (name, data) => writeFileSync(new URL(`${name}.json`, OUT), JSON.stringify(data, null, 2))

// ---------- 接口读回（带进入凭证，和页面同一身份） ----------
const entryToken = (page) => page.evaluate(() => JSON.parse(sessionStorage.getItem('saydo-entry') || '{}').token || '')
async function call(page, method, url, data, token) {
  const headers = { 'X-Entry-Token': token ?? await entryToken(page) }
  return page.request.fetch(url, { method, headers, ...(data === undefined ? {} : { data }) })
}
async function getJson(page, url) {
  const r = await call(page, 'GET', url)
  expect(r.ok(), `${url} → ${r.status()}`).toBeTruthy()
  return r.json()
}
const fen = (s) => Math.round(Number(String(s).replace(/,/g, '')) * 100)
const balance = async (page) => fen((await getJson(page, '/api/accounts'))[0].balance)
const tripView = (page, id) => getJson(page, `/api/scene/trips/${id}`)
const tripOrders = (page, id) => getJson(page, `/api/scene/orders?trip_id=${id}`)
const orderDetail = (page, id) => getJson(page, `/api/scene/orders/${id}`)
const tripOptions = (page, id) => getJson(page, `/api/scene/trips/${id}/options`)

// 推进演示时钟：to 为北京时间（无时区）；minutes 为相对当前演示时间
async function fastForward(page, { to, minutes }) {
  let target = to
  if (minutes != null) {
    const now = (await (await page.request.post('/dev/fast-forward', { data: {} })).json()).now
    const d = new Date(`${now.slice(0, 19)}Z`)
    target = new Date(d.getTime() + minutes * 60_000).toISOString().slice(0, 19)
  }
  const r = await page.request.post('/dev/fast-forward', { data: { to: target } })
  expect(r.ok()).toBeTruthy()
  return r.json()
}
async function setConnection(page, module, connected) {
  const list = await getJson(page, '/api/mcp/connections')
  const item = list.items.find((i) => i.module === module)
  const r = await call(page, 'PUT', `/api/mcp/connections/${module}`, { connected, expected_version: item.version })
  expect(r.ok()).toBeTruthy()
}
// 接口直接取一份实名许可（只用于验证服务端互斥／未出票时的拒绝，不经过页面）
async function apiGrant(page, tripId) {
  const people = await getJson(page, '/api/scene/profile-refs?kind=passenger')
  const subject = people.items[0].ref
  const r = await call(page, 'POST', '/api/scene/disclosures', {
    recipient: 'travel', purpose: 'ticketing', fields: ['identity'], subject_ref: subject, context_ref: tripId,
    allow: true, request_id: `acc-${Date.now()}-${Math.random()}`,
  })
  expect(r.ok()).toBeTruthy()
  return { passenger_ref: subject, grant_ref: (await r.json()).grant_ref }
}
async function apiBuyQuote(page, tripId, serviceNo) {
  const opt = (await tripOptions(page, tripId)).options.find((o) => o.service_no === serviceNo)
  const grant = await apiGrant(page, tripId)
  const r = await call(page, 'POST', `/api/scene/trips/${tripId}/quotes`,
    { offer_ref: opt.offer_ref, class_ref: opt.class_ref, intent: 'buy', ...grant })
  return { status: r.status(), body: await r.json() }
}

// ---------- 页面操作 ----------
async function openTrip(page, text = ASK) {
  await say(page, text)
  const card = cards(page, 'trip-card').last()
  await expect(card.locator('.meta')).toContainText('行程号 trip_')
  const tripId = (await card.locator('.meta').textContent()).match(/行程号 (trip_\w+)/)[1]
  return { card, tripId }
}
// 重读：同一会话再说一句不带条件的话，出一张新的行程卡（同一 trip_id，D17/D15 重新读）
async function reread(page, tripId) {
  const { card, tripId: same } = await openTrip(page, AGAIN)
  expect(same).toBe(tripId)
  return card
}
// 改条件弹层：到会场截止改为 14:30
async function relaxDeadline(page, card) {
  await card.getByRole('button', { name: '改条件' }).click()
  const sheet = page.getByTestId('trip-edit-sheet').filter({ visible: true })
  await sheet.locator('input[type="time"]').fill('14:30')
  await sheet.getByRole('button', { name: '按新条件重新比较' }).click()
  await expect(sheet).toBeHidden()
  await expect(card.locator('.meta')).toContainText('第 2 版')
  await expect(card.getByTestId('trip-option').first()).toBeVisible()
}
const option = (card, no) => card.getByTestId('trip-option').filter({ hasText: no })
async function agree(sheet) {
  await sheet.getByRole('button', { name: '同意', exact: true }).click()
  await expect(sheet.getByTestId('trip-disclosure')).toContainText('已同意')
}

// 从刚推出的办理准备卡走到回执：生成确认卡 → 确认 → 核身。dbl=true 时每一步都双击（重复点击路径）。
// 不扣款的办理（退票、免费预留、无款候补、撤回）不走办理准备卡，由场景卡直接调 H06 推出确认卡：
// 调用方在点办理按钮前记下确认卡数，传 direct: { nConfirm }，这里从确认卡开始走。
async function pay(page, { amount, red = true, dbl = false, name, direct = null }) {
  const confirms = cards(page, 'confirm-card')
  const auths = cards(page, 'auth-card')
  const nAuth = await auths.count()
  const receipts = cards(page, 'receipt-card')
  const nReceipt = await receipts.count()
  let checkout = null
  let nConfirm
  if (direct) {
    nConfirm = direct.nConfirm
  } else {
    checkout = cards(page, 'checkout-card').last()
    await expect(checkout).toContainText(amount)
    nConfirm = await confirms.count()
    const go = checkout.getByRole('button', { name: '生成确认卡' })
    await expect(go).toBeEnabled()
    if (dbl) await go.dblclick(); else await go.click()
    await expect.poll(async () => (await confirms.count()) > nConfirm
      || /没有提交|不能用|请重试|请重新|失败|无需选择付款来源/.test(await checkout.innerText()), { timeout: 10_000 }).toBeTruthy()
    if ((await confirms.count()) === nConfirm) {
      const text = (await checkout.innerText()).replace(/\s+/g, ' ')
      if (name) await shot(checkout, `${name}-未生成确认卡`)
      throw new Error(`办理准备卡没有生成确认卡：${text}`)
    }
  }
  await expect(confirms).toHaveCount(nConfirm + 1)
  const confirm = confirms.nth(nConfirm)
  await expect(confirm).toContainText(amount)
  await expect(confirm).toContainText(red ? '🔴' : '🟡')
  if (name) await shot(confirm, `${name}-确认卡`)
  const ok = confirm.getByRole('button', { name: '确认', exact: true })
  if (dbl) await ok.dblclick(); else await ok.click()
  await expect(auths).toHaveCount(nAuth + 1)
  const auth = auths.nth(nAuth)
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  if (red) {
    const sms = await auth.getByText(/验证码\d{6}/).textContent()
    await auth.getByPlaceholder('输入 6 位验证码').fill(sms.match(/验证码(\d{6})/)[1])
    await auth.getByRole('button', { name: '提交' }).click()
  }
  await expect(receipts).toHaveCount(nReceipt + 1)
  const receipt = receipts.nth(nReceipt)
  if (name) await shot(receipt, `${name}-回执`)
  // 重复点击后也只能有一张确认卡、一张核身卡
  await expect(confirms).toHaveCount(nConfirm + 1)
  await expect(auths).toHaveCount(nAuth + 1)
  return { checkout, confirm, receipt }
}

// 选一班 → 同意实名 → 购票 → 办理到回执
async function buy(page, card, m, { no = m.no, fare = m.fare, dbl = false, name } = {}) {
  await option(card, no).click()
  const sheet = page.getByTestId('trip-quote-sheet').filter({ visible: true })
  await expect(sheet).toBeVisible()
  await agree(sheet)
  const nCheckout = await cards(page, 'checkout-card').count()
  const btn = sheet.getByRole('button', { name: `购票 ¥${fare}` })
  if (dbl) await btn.dblclick(); else await btn.click()
  await expect(cards(page, 'checkout-card')).toHaveCount(nCheckout + 1)
  if (name) await shot(cards(page, 'checkout-card').last(), `${name}-办理准备卡`)
  const out = await pay(page, { amount: `${fare}.00`, dbl, name })
  await expect(cards(page, 'checkout-card')).toHaveCount(nCheckout + 1) // 双击购票也只推一张办理准备卡
  return out
}

// 打开某一模式的行程：航空班次在 14:00 截止下赶不上（14:10 到会场），先按 A14 把截止放宽到 14:30
async function openFor(page, m) {
  const { card, tripId } = await openTrip(page)
  await expect(option(card, m.no)).toBeVisible()
  if (m.relax) await relaxDeadline(page, card)
  return { card, tripId }
}

test.describe('REQ-0007 验收 8.5 · 铁航复演（真实后端）', () => {
  test.describe.configure({ timeout: 180_000 })
  test('A14 铁航比较：地图连接时高铁 ¥350 13:25、航班 ¥365 14:10；关地图不出抵达结论；截止放宽到 14:30 两者都可选', async ({ page }) => {
    const { card, tripId } = await openTrip(page)
    const rail = option(card, 'G7301')
    const air = option(card, 'MU5101')
    await expect(rail).toContainText('预计 ¥350')
    await expect(rail).toContainText('¥12 · 25 分钟')
    await expect(rail).toContainText('13:25')
    await expect(rail).toContainText('14:00 前到')
    await expect(air).toContainText('预计 ¥365')
    await expect(air).toContainText('¥45 · 60 分钟')
    await expect(air).toContainText('14:10')
    await expect(air).toContainText('预计到会场时间超过截止')
    await expect(card.getByTestId('trip-options')).toContainText('按到会场时间排序')
    await shot(card, 'A14-1-地图已连接-高铁可选航班超截止')
    const mapped = await tripOptions(page, tripId)
    const pickStd = (o) => o.options.filter((x) => x.variant === 'standard')
    save('A14-1-D15候选-地图已连接', pickStd(mapped))

    await setConnection(page, 'map', false)
    const noMap = await reread(page, tripId)
    await expect(noMap.getByTestId('trip-nomap')).toContainText('地图未连接，无法估算接驳耗时和费用')
    await expect(noMap.getByTestId('trip-options')).toContainText('按到站时间排序')
    await expect(option(noMap, 'G7301')).toContainText('票价 ¥338')
    await expect(option(noMap, 'MU5101')).toContainText('票价 ¥320')
    await expect(noMap.getByTestId('trip-options')).not.toContainText('前到')
    for (const no of ['G7301', 'MU5101']) { // 每班只显示到站时间，没有到会场时间和按时结论
      await expect(option(noMap, no)).toContainText('接驳未知')
      await expect(option(noMap, no)).toContainText('到站')
      await expect(option(noMap, no)).not.toContainText('到会场')
    }
    await shot(noMap, 'A14-2-地图关闭-只比较票价不出抵达结论')
    const unmapped = await tripOptions(page, tripId)
    expect(unmapped.map_available).toBe(false)
    expect(pickStd(unmapped).every((o) => o.door_arrival === undefined && o.estimated_total_fen === undefined)).toBe(true)
    save('A14-2-D15候选-地图关闭', pickStd(unmapped))

    await setConnection(page, 'map', true)
    const back = await reread(page, tripId)
    await expect(option(back, 'MU5101')).toContainText('预计到会场时间超过截止')
    await relaxDeadline(page, back)
    await expect(option(back, 'G7301')).toContainText('14:30 前到')
    await expect(option(back, 'MU5101')).toContainText('14:30 前到')
    await expect(option(back, 'MU5101')).toContainText('预计 ¥365')
    await shot(back, 'A14-3-截止改为1430-高铁航班都可选')
    const relaxed = await tripOptions(page, tripId)
    expect(pickStd(relaxed).every((o) => o.eligible)).toBe(true)
    save('A14-3-D15候选-截止1430', { version: relaxed.version, constraints: relaxed.constraints, options: pickStd(relaxed) })
  })

  for (const m of MODES) {
    test(`A17/A19 ${m.label}：重复点击只出一张票扣一笔 ¥${m.fare}（不含接驳 ¥${m.transfer}）、另一方式互斥；A18 改签只补 ¥30`, async ({ page }) => {
      const tag = `A17-${m.key}`
      const { card, tripId } = await openFor(page, m)
      const before = await balance(page)
      await buy(page, card, m, { dbl: true, name: `${tag}-1-双击购票` })

      const afterBuy = await balance(page)
      const view = await tripView(page, tripId)
      const orders = await tripOrders(page, tripId)
      save(`${tag}-1-购票后读回`, { balance_before_fen: before, balance_after_fen: afterBuy, trip: view, orders })
      expect(before - afterBuy).toBe(m.fare * 100)
      expect(view.tickets.filter((t) => t.state === 'issued')).toHaveLength(1)
      expect(orders.items).toHaveLength(1)
      expect(orders.items[0].amount_fen ?? orders.items[0].total_fen).toBe(m.fare * 100)

      const fresh = await reread(page, tripId)
      const ticket = fresh.getByTestId('trip-ticket')
      await expect(ticket).toHaveCount(1)
      await expect(ticket).toContainText(`已扣 ¥${m.fare}`)
      await expect(ticket).toContainText('票号 ')
      await expect(ticket).toContainText(`接驳 ¥${m.transfer} 另付`)
      await expect(fresh.getByTestId('trip-options')).toHaveCount(0) // 已出票：不再给另一种交通方式的购票入口
      await shot(fresh, `${tag}-2-已出票一张票一笔款`)

      // 互斥：同一乘客再按另一种交通方式报价，服务端拒绝
      const other = await apiBuyQuote(page, tripId, m.other)
      save(`${tag}-3-另一方式购票报价被拒`, other)
      expect(other.status).toBe(409)
      expect(other.body.detail.code).toBe('ALREADY_TICKETED')

      // A18 改签：原票 → later 班次，补差 = 票价差 ¥20 + 手续费 ¥10 = ¥30
      await ticket.getByRole('button', { name: '退票或改签' }).click()
      const sheet = page.getByTestId('trip-aftersale-sheet').filter({ visible: true })
      await sheet.getByTestId('as-change').click()
      await sheet.getByTestId('as-candidate').filter({ hasText: m.later }).click()
      await expect(sheet).toContainText(`需补（差价 ¥20 + 手续费 ¥10）`)
      await expect(sheet.locator('.sum .mny')).toHaveText('¥30')
      await shot(page, `${tag}-4-改签报价补30`)
      const nCheckout = await cards(page, 'checkout-card').count()
      await sheet.getByRole('button', { name: '按改签报价办理' }).click()
      await expect(cards(page, 'checkout-card')).toHaveCount(nCheckout + 1)
      await pay(page, { amount: '30.00', name: `${tag}-5-改签补差` })

      const afterChange = await balance(page)
      const view2 = await tripView(page, tripId)
      save(`${tag}-5-改签后读回`, { balance_after_buy_fen: afterBuy, balance_after_change_fen: afterChange, trip: view2,
        orders: await tripOrders(page, tripId) })
      expect(afterBuy - afterChange).toBe(3000)
      const issued = view2.tickets.filter((t) => t.state === 'issued')
      expect(issued).toHaveLength(1)
      expect(issued[0].service_no).toBe(m.later)
      expect(issued[0].fare_fen).toBe(m.laterFare * 100)
      expect(view2.tickets.filter((t) => t.state === 'exchanged')).toHaveLength(1)
      const changed = await reread(page, tripId)
      const row = (no) => changed.getByTestId('trip-ticket').filter({ has: page.locator('.r1', { hasText: no }) })
      await expect(row(m.later)).toContainText('已出票')
      await expect(row(m.later)).toContainText(`原票 ¥${m.fare} + 补差 ¥30`)
      await expect(row(m.no)).toContainText('已改签')
      await expect(row(m.no)).toContainText(`已换成 ${m.later}`)
      await shot(changed, `${tag}-6-改签后行程已更新`)
    })

    test(`A18 ${m.label}：退票预计 ¥${m.refund} 原路退，受理和到账分开，重复读原单只入账一次`, async ({ page }) => {
      const tag = `A18-${m.key}-退票`
      const { card, tripId } = await openFor(page, m)
      const before = await balance(page)
      await buy(page, card, m)
      const afterBuy = await balance(page)
      expect(before - afterBuy).toBe(m.fare * 100)

      const fresh = await reread(page, tripId)
      await fresh.getByTestId('trip-ticket').getByRole('button', { name: '退票或改签' }).click()
      const sheet = page.getByTestId('trip-aftersale-sheet').filter({ visible: true })
      await expect(sheet.getByTestId('as-refund')).toContainText(`退票手续费 ¥18，预计原路退回 ¥${m.refund}`)
      await sheet.getByTestId('as-refund').click()
      await expect(sheet.locator('.sum .mny')).toHaveText(`¥${m.refund}`)
      await shot(page, `${tag}-1-退票报价`)
      const nCheckout = await cards(page, 'checkout-card').count()
      const nConfirm = await cards(page, 'confirm-card').count()
      await sheet.getByRole('button', { name: '按退票报价办理' }).click()
      await expect(cards(page, 'confirm-card')).toHaveCount(nConfirm + 1) // 退票不扣款：不出办理准备卡，直接出确认卡
      await expect(cards(page, 'checkout-card')).toHaveCount(nCheckout)
      await pay(page, { amount: `${m.refund}.00`, name: `${tag}-2`, direct: { nConfirm } })

      // 回执后、任何原单读取之前：机构已受理，银行退款状态单独读
      const accepted = await tripView(page, tripId)
      const balAccepted = await balance(page)
      const refundOrder = accepted.orders.find((o) => o.operation === 'trip.refund')
      save(`${tag}-3-受理时读回`, { balance_fen: balAccepted, trip: accepted })
      expect(refundOrder.amount_fen).toBe(m.refund * 100) // 预计退款
      expect(refundOrder.provider_state).toBe('refund_accepted') // 机构已受理
      expect(refundOrder.bank_state).toBe('refund_pending') // 银行尚未到账
      expect(balAccepted).toBe(afterBuy)
      expect(accepted.tickets[0].state).toBe('refunded')

      // 重复读原单（模拟机构重复通知 / 对账重放）：退款只入账一次
      const reads = []
      for (let i = 0; i < 3; i++) reads.push(await orderDetail(page, refundOrder.order_id))
      const parent = await orderDetail(page, refundOrder.parent_order_id ?? accepted.orders[0].order_id)
      const balDone = await balance(page)
      save(`${tag}-4-重复读原单后`, { balance_after_buy_fen: afterBuy, balance_when_accepted_fen: balAccepted,
        balance_after_reads_fen: balDone, refund_reads: reads, parent })
      expect(balDone - afterBuy).toBe(m.refund * 100)
      expect(reads.every((r) => r.bank_state === 'refunded')).toBe(true)

      const done = await reread(page, tripId)
      const t = done.getByTestId('trip-ticket')
      await expect(t).toContainText(`退款申请已受理 ¥${m.refund}`)
      await expect(t).toContainText(`已到账 ¥${m.refund}`)
      await shot(done, `${tag}-5-退款已受理已到账`)
    })

    test(`未出票 ${m.label}：已扣未出票只给查看原单、服务端拒绝重买，票号回来后一张票一笔款`, async ({ page }) => {
      const tag = `未出票-${m.key}`
      const { card, tripId } = await openFor(page, m)
      const before = await balance(page)
      await buy(page, card, m, { no: m.pending, name: `${tag}-1` })
      const paid = await balance(page)
      expect(before - paid).toBe(m.fare * 100)

      const pending = await tripView(page, tripId)
      const order = pending.orders[0]
      save(`${tag}-2-已扣未出票读回`, { balance_before_fen: before, balance_after_fen: paid, trip: pending })
      expect(order.provider_state).toBe('issuing')
      expect(order.bank_state).toBe('paid')
      expect(pending.tickets).toHaveLength(0)

      const fresh = await reread(page, tripId)
      const t = fresh.getByTestId('trip-ticket')
      await expect(t).toContainText('出票中')
      await expect(t).toContainText('处理中，票号还没有返回')
      await expect(t.getByRole('button', { name: /查看原单/ })).toBeVisible()
      await expect(fresh).toContainText('不要重新购买')
      await expect(fresh.getByRole('button', { name: /重新购买|购票/ })).toHaveCount(0)
      await shot(fresh, `${tag}-3-出票中只给查看原单`)

      const again = await apiBuyQuote(page, tripId, m.no)
      save(`${tag}-4-出票中再报价被拒`, again)
      expect(again.status).toBe(409)
      expect(again.body.detail.code).toBe('ISSUANCE_PENDING')

      await fastForward(page, { minutes: 3 })
      await t.getByRole('button', { name: /查看原单/ }).click()
      const sheet = page.getByTestId('trip-order-sheet').filter({ visible: true })
      await expect(sheet).toBeVisible()
      await shot(page, `${tag}-5-推进3分钟后查原单`)
      const issuedOrder = await orderDetail(page, order.order_id)
      const issued = await tripView(page, tripId)
      const after = await balance(page)
      save(`${tag}-6-票号返回后读回`, { order: issuedOrder, trip: issued, balance_fen: after })
      expect(issued.tickets.filter((x) => x.state === 'issued')).toHaveLength(1)
      expect(issued.orders).toHaveLength(1)
      expect(after).toBe(paid)
      const done = await reread(page, tripId)
      await expect(done.getByTestId('trip-ticket')).toContainText('票号 ')
      await shot(done, `${tag}-7-票号已返回`)
    })

    test(`超窗与已用 ${m.label}：发车前 30 分钟内只能保留原票，发车后提示已使用`, async ({ page }) => {
      const tag = `超窗-${m.key}`
      const { card, tripId } = await openFor(page, m)
      await buy(page, card, m)
      const fresh = await reread(page, tripId)
      const btn = fresh.getByTestId('trip-ticket').getByRole('button', { name: '退票或改签' })
      const sheet = page.getByTestId('trip-aftersale-sheet').filter({ visible: true })

      await fastForward(page, { to: `${DAY}T${m.cutoff}:00` })
      const view = await tripView(page, tripId)
      const ticket = view.tickets[0]
      await btn.click()
      await expect(sheet.getByTestId('trip-aftersale-blocked')).toHaveText('已过退改办理截止时间')
      await expect(sheet.getByTestId('as-change')).toHaveAttribute('aria-disabled', 'true')
      await expect(sheet.getByTestId('as-refund')).toHaveAttribute('aria-disabled', 'true')
      await expect(sheet.locator('.sheet-foot').getByRole('button')).toHaveText('保留原票')
      await shot(page, `${tag}-1-发车前25分钟只能保留原票`)
      const late = await call(page, 'POST', `/api/scene/trips/${tripId}/aftersale-quotes`,
        { ticket_ref: ticket.ticket_ref, ticket_version: ticket.version, op: 'refund' })
      const lateBody = await late.json()
      expect(late.status()).toBe(409)
      expect(lateBody.detail.code).toBe('AFTERSALE_WINDOW_CLOSED')
      await sheet.locator('.sheet-foot').getByRole('button', { name: '保留原票' }).click()
      await expect(sheet).toBeHidden()

      await fastForward(page, { to: `${DAY}T${m.used}:00` })
      await btn.click()
      await expect(sheet.getByTestId('trip-aftersale-blocked')).toHaveText('班次已出发，票证已使用')
      await shot(page, `${tag}-2-发车后票证已使用`)
      const used = await call(page, 'POST', `/api/scene/trips/${tripId}/aftersale-quotes`,
        { ticket_ref: ticket.ticket_ref, ticket_version: ticket.version, op: 'change' })
      const usedBody = await used.json()
      expect(used.status()).toBe(409)
      expect(usedBody.detail.code).toBe('TICKET_USED')
      save(`${tag}-3-读回`, { ticket, window_closed: lateBody, used: usedBody, trip_after: await tripView(page, tripId) })
    })
  }

  test('A15 未开售→开售、铁路和航空售罄时登记无款候补：兑现前零扣款无票号，过期释放；不支持候补只给余位提醒', async ({ page }) => {
    const tag = 'A15'
    const { card, tripId } = await openTrip(page)
    await relaxDeadline(page, card) // 航班在 14:00 截止下不符合条件，先放宽，铁路和航空都能登记
    const before = await balance(page)
    const sheet = page.getByTestId('trip-quote-sheet').filter({ visible: true })

    // 未开售（G7303）：只有开售提醒，不能购票或候补
    await option(card, 'G7303').click()
    await expect(sheet).toContainText('开售前不能购票或候补')
    await expect(sheet.getByRole('button')).toHaveText(['设开售提醒'])
    await shot(page, `${tag}-1-未开售只给开售提醒`)
    await sheet.getByRole('button', { name: '设开售提醒' }).click()
    await expect(sheet).toBeHidden()

    // 不支持候补（G7305 已售罄）：只给余位提醒
    await option(card, 'G7305').click()
    await expect(sheet.getByTestId('trip-waitlist-option')).toHaveCount(0)
    await expect(sheet.getByRole('button', { name: '设余位提醒' })).toBeVisible()
    await shot(page, `${tag}-2-不支持候补只给余位提醒`)
    await page.locator('.van-popup').filter({ has: sheet }).locator('.van-popup__close-icon').click()
    await expect(sheet).toBeHidden()

    // 无款候补：铁路 G7304、航空 MU5104（夹具 2 小时后有票），铁路 G7308（一直售罄，4 小时后过期）
    for (const no of ['G7304', 'MU5104', 'G7308']) {
      await option(card, no).click()
      const wait = sheet.getByTestId('trip-waitlist-option')
      await expect(wait).toContainText('无款')
      await expect(wait).toContainText('兑现前不扣款')
      await agree(sheet)
      const n = await cards(page, 'checkout-card').count()
      const nConfirm = await cards(page, 'confirm-card').count()
      await wait.getByRole('button', { name: '登记候补' }).click()
      await expect(cards(page, 'confirm-card')).toHaveCount(nConfirm + 1) // 无款候补不扣款：直接出确认卡
      await expect(cards(page, 'checkout-card')).toHaveCount(n)
      await pay(page, { amount: '0.00', red: false, name: `${tag}-3-${no}-无款候补`, direct: { nConfirm } })
    }
    const waiting = await tripView(page, tripId)
    save(`${tag}-4-登记后读回`, { balance_fen: await balance(page), trip: waiting })
    expect(waiting.intents.map((i) => i.state)).toEqual(['waiting', 'waiting', 'waiting'])
    expect(await balance(page)).toBe(before)
    await shot(await reread(page, tripId), `${tag}-4-三条候补中`)

    // 快进 2 小时：G7303 开售、G7304／MU5104 兑现；只提醒重新报价，没有票号、没有扣款
    const ff = await fastForward(page, { minutes: 125 })
    const ready = await tripView(page, tripId)
    save(`${tag}-5-快进2小时后读回`, { fast_forward: ff, balance_fen: await balance(page), trip: ready })
    expect(ready.alerts[0].state).toBe('notified')
    expect(ready.intents.filter((i) => i.state === 'ready').map((i) => i.offer.service_no).sort()).toEqual(['G7304', 'MU5104'])
    expect(ready.tickets).toHaveLength(0)
    expect(await balance(page)).toBe(before)
    const unreleased = (await tripOptions(page, tripId)).options.find((o) => o.service_no === 'G7303')
    expect(unreleased.sale_state).toBe('available')
    const readyCard = await reread(page, tripId)
    await expect(readyCard.getByTestId('trip-intent').filter({ hasText: 'G7304' })).toContainText('已兑现')
    await expect(readyCard.getByTestId('trip-tickets')).toHaveCount(0)
    await shot(readyCard, `${tag}-5-开售已提醒-候补已兑现-无票号零扣款`)

    // 再快进到 4 小时之后：仍售罄的 G7308 候补过期释放
    await fastForward(page, { minutes: 120 })
    const expired = await tripView(page, tripId)
    save(`${tag}-6-候补过期后读回`, { balance_fen: await balance(page), trip: expired })
    expect(expired.intents.find((i) => i.offer.service_no === 'G7308').state).toBe('expired')
    expect(await balance(page)).toBe(before)
    const expCard = await reread(page, tripId)
    await expect(expCard.getByTestId('trip-intent').filter({ hasText: 'G7308' })).toContainText('已过期')
    await shot(expCard, `${tag}-6-候补过期释放`)
  })

  test('A16 免费预留到期释放；预售订金红签、尾款单独授权，只扣票价减已付订金', async ({ page }) => {
    const tag = 'A16'
    const { card, tripId } = await openTrip(page)
    const before = await balance(page)
    const sheet = page.getByTestId('trip-quote-sheet').filter({ visible: true })

    // 免费预留 G7301：黄色确认，不扣款
    await option(card, 'G7301').click()
    let n = await cards(page, 'checkout-card').count()
    const nConfirm = await cards(page, 'confirm-card').count()
    await sheet.getByRole('button', { name: '免费保留' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(nConfirm + 1) // 免费预留不扣款：直接出确认卡
    await expect(cards(page, 'checkout-card')).toHaveCount(n)
    await pay(page, { amount: '0.00', red: false, name: `${tag}-1-免费预留`, direct: { nConfirm } })

    // 预售 G7306：订金 ¥50、尾款 ¥288、取消损失 ¥10
    await option(card, 'G7306').click()
    await expect(sheet).toContainText('开售前可以付订金预订')
    await expect(sheet.locator('.presale')).toContainText('¥50')
    await expect(sheet.locator('.presale')).toContainText('¥288')
    await expect(sheet.locator('.presale')).toContainText('¥10')
    await agree(sheet)
    await shot(page, `${tag}-2-预售列出订金尾款取消损失`)
    n = await cards(page, 'checkout-card').count()
    await sheet.getByRole('button', { name: '付订金 ¥50' }).click()
    await expect(cards(page, 'checkout-card')).toHaveCount(n + 1)
    await pay(page, { amount: '50.00', name: `${tag}-3-预售订金` })
    const afterDeposit = await balance(page)
    expect(before - afterDeposit).toBe(5000)
    save(`${tag}-3-订金后读回`, { balance_fen: afterDeposit, trip: await tripView(page, tripId) })

    // 快进 31 分钟：免费预留到期释放
    await fastForward(page, { minutes: 31 })
    const v1 = await tripView(page, tripId)
    save(`${tag}-4-预留到期读回`, { balance_fen: await balance(page), trip: v1 })
    expect(v1.intents.find((i) => i.kind === 'hold').state).toBe('expired')
    expect(v1.intents.find((i) => i.kind === 'presale').state).toBe('presale')
    await shot(await reread(page, tripId), `${tag}-4-免费预留已过期`)

    // 再快进 30 分钟：预售开售，补尾款 ¥288 单独授权
    await fastForward(page, { minutes: 30 })
    const c2 = await reread(page, tripId)
    const row = c2.getByTestId('trip-intent').filter({ hasText: 'G7306' })
    await expect(row).toContainText('已兑现')
    await row.getByRole('button', { name: '补尾款 ¥288' }).click()
    await expect(sheet.getByTestId('trip-act')).toContainText('补尾款 ¥288 后出票（票价 ¥338 减已付订金 ¥50）')
    await agree(sheet)
    n = await cards(page, 'checkout-card').count()
    await sheet.locator('.sheet-foot').getByRole('button', { name: '补尾款 ¥288' }).click()
    await expect(cards(page, 'checkout-card')).toHaveCount(n + 1)
    await pay(page, { amount: '288.00', name: `${tag}-5-尾款单独授权` })
    const afterBalance = await balance(page)
    const v2 = await tripView(page, tripId)
    save(`${tag}-6-尾款出票后读回`, { balance_before_fen: before, balance_after_fen: afterBalance, trip: v2,
      orders: await tripOrders(page, tripId) })
    expect(before - afterBalance).toBe(33800)
    expect(v2.tickets.filter((t) => t.state === 'issued')).toHaveLength(1)
    await shot(await reread(page, tripId), `${tag}-6-尾款出票合计338`)
  })

  test('A19 换报价后旧确认失效；出行断联只读、恢复后原单不变；另一本人会话可查原单，无凭证不可读', async ({ page }) => {
    const tag = 'A19'
    const { card, tripId } = await openTrip(page)
    const before = await balance(page)
    const sheet = page.getByTestId('trip-quote-sheet').filter({ visible: true })

    // 换报价：生成确认卡后改预算（行程版本 +1），再确认旧卡
    await option(card, 'G7301').click()
    await agree(sheet)
    await sheet.getByRole('button', { name: '购票 ¥338' }).click()
    const checkout = cards(page, 'checkout-card').last()
    await checkout.getByRole('button', { name: '生成确认卡' }).click()
    const confirm = cards(page, 'confirm-card').last()
    await expect(confirm).toContainText('338.00')
    await card.getByRole('button', { name: '改条件' }).click()
    const edit = page.getByTestId('trip-edit-sheet').filter({ visible: true })
    await edit.locator('.van-field', { hasText: '预算' }).locator('input').fill('390')
    await edit.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect(card.locator('.meta')).toContainText('第 2 版')
    await confirm.getByRole('button', { name: '确认', exact: true }).click()
    const auth = cards(page, 'auth-card').last()
    if (await auth.getByRole('button', { name: '模拟人脸识别' }).isVisible().catch(() => false)) {
      await auth.getByRole('button', { name: '模拟人脸识别' }).click()
      const sms = await auth.getByText(/验证码\d{6}/).textContent()
      await auth.getByPlaceholder('输入 6 位验证码').fill(sms.match(/验证码(\d{6})/)[1])
      await auth.getByRole('button', { name: '提交' }).click()
    }
    await expect(page.getByText(/重新核价|重新取得报价|行程约束已变更|已失效|已作废/).last()).toBeVisible()
    await shot(page, `${tag}-1-改条件后旧确认失效`)
    const v1 = await tripView(page, tripId)
    save(`${tag}-1-旧确认失效读回`, { balance_before_fen: before, balance_fen: await balance(page), trip: v1 })
    expect(v1.tickets).toHaveLength(0)
    expect(await balance(page)).toBe(before)

    // 按新版本重新购票成功，作为后面断联和另一会话查询的原单
    const c2 = await reread(page, tripId)
    await buy(page, c2, MODES[0])
    const paid = await balance(page)
    expect(before - paid).toBe(33800)
    const orderId = (await tripView(page, tripId)).orders[0].order_id

    // 出行断联：D17 只读、标 stale；D16 报价被拒；恢复后票和原单不变
    await setConnection(page, 'travel', false)
    const stale = await tripView(page, tripId)
    const quoteOff = await call(page, 'POST', `/api/scene/trips/${tripId}/quotes`, { offer_ref: 'x', class_ref: 'x', intent: 'hold' })
    await say(page, AGAIN)
    await shot(page, `${tag}-2-出行断联`)
    await setConnection(page, 'travel', true)
    const restored = await reread(page, tripId)
    await expect(restored.getByTestId('trip-ticket')).toContainText('已出票')
    await shot(restored, `${tag}-3-恢复后票据不变`)
    const after = await tripView(page, tripId)
    save(`${tag}-2-断联与恢复读回`, { stale_view: stale, quote_when_disconnected: { status: quoteOff.status(), body: await quoteOff.json() },
      restored: after, balance_fen: await balance(page) })
    expect(stale.stale).toBe(true)
    expect(quoteOff.status()).toBe(409)
    expect(after.tickets).toEqual(stale.tickets.map((t) => ({ ...t, as_of: t.as_of }))) // 断联期间票据不被改动
    expect(await balance(page)).toBe(paid)

    // 另一本人会话（新标签页，重新过进入核身）查原单；不带进入凭证不可读
    const other = await page.context().newPage()
    await other.goto('/')
    await passEntryFace(other)
    const mine = await orderDetail(page, orderId)
    const theirs = await orderDetail(other, orderId)
    const anon = await call(page, 'GET', `/api/scene/orders/${orderId}`, undefined, '')
    save(`${tag}-4-另一会话查原单`, { this_session: mine, other_session: theirs, without_entry_token: { status: anon.status() } })
    expect(theirs.order_id).toBe(mine.order_id)
    expect(theirs.amount_fen).toBe(mine.amount_fen)
    expect(anon.status()).toBe(401)
    await other.close()
  })
})
