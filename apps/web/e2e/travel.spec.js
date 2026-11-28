// 出差场景（REQ-0007 前端 8 号包：差旅行程、候补预售与退改签）。/api/scene/trips*、H12–H14 用 page.route 模拟，
// 字段按真实后端 apps/api/app/scenes/travel.py；人脸页和演示数据重置走真实后端。
// scene_checkout 卡的内容从 App 的消息列表里读出来断言，不依赖它在页面上怎么渲染。
import { expect, say, test } from './helpers'
import {
  BUY_ORDER, CLARIFY_CARD, G7311, G7315, MU5461, MU5461_SOLD, MU5463, MU5465, TICKET, TRANSFER,
  baseTrip, err, intentOffer, mockTravel, quote, ticketedTrip,
} from './fixtures/travel.js'
import { buildCheckout, chargesSource, yuan, yuan2 } from '../src/scenes/travelCheckout.js'
import { adaptOption, adaptTrip } from '../src/scenes/travelAdapt.js'

const ASK = '三天后我要去杭州出差，14:00 前到会场，预算 380 元。帮我比较高铁和飞机。'
const T = (hm, d = '2026-12-01') => `${d}T${hm}:00+08:00`
const AS_OF = T('10:30', '2026-11-28')
const G7309 = { ...G7311, offer_ref: 'of-g7309', service_no: 'G7309', depart_at: T('07:40'), arrive_at: T('12:31'), door_arrival: T('12:58') }

// App 消息列表里推出来的 scene_checkout 卡（开发服务器下可读 setupState）
const checkouts = (page) => page.evaluate(() => {
  const msgs = document.querySelector('#app').__vue_app__._instance.setupState.messages
  return JSON.parse(JSON.stringify(msgs.flatMap((m) => m.cards || []).filter((c) => c.type === 'scene_checkout')))
})
const waitCheckouts = (page, n) => expect.poll(async () => (await checkouts(page)).length).toBe(n)
// App 消息列表里的确认卡（不扣款操作由场景卡直接调 H06 推出来）
const confirms = (page) => page.evaluate(() => {
  const msgs = document.querySelector('#app').__vue_app__._instance.setupState.messages
  return JSON.parse(JSON.stringify(msgs.flatMap((m) => m.cards || []).filter((c) => c.type === 'confirm')))
})
const waitConfirms = (page, n) => expect.poll(async () => (await confirms(page)).length).toBe(n)
const named = (calls, name) => calls.filter((c) => c.name === name)
const rowsOf = (card) => Object.fromEntries(card.rows)

// 后端出差对话出的 clarify 卡（scene=travel）→ 行程卡
async function openTrip(page, setup) {
  const mock = await mockTravel(page, { cards: [CLARIFY_CARD()] })
  setup?.(mock.state)
  await say(page, ASK)
  const card = page.getByTestId('trip-card').last()
  await expect(card.locator('.meta')).toContainText('行程号 T-0001')
  return { ...mock, card }
}
// 选票弹层里同意实名分享
async function agree(sheet) {
  await sheet.getByRole('button', { name: '同意', exact: true }).click()
  await expect(sheet.getByTestId('trip-disclosure')).toContainText('已同意')
}

// 关注与意向：提醒两条（alerts）+ 机构意向四条（intents）
function intentsTrip() {
  return baseTrip({
    version: 3, constraints: { ...baseTrip().constraints, arrive_by: '14:30' },
    alerts: [
      { alert_ref: 'al-7315', offer_ref: 'of-g7315', kind: 'on_sale', state: 'watching', expires_at: T('09:00'), trip_version: 3 },
      { alert_ref: 'al-av', offer_ref: 'of-mu5461', kind: 'availability', state: 'withdrawn', expires_at: T('11:50'), trip_version: 2 },
    ],
    intents: [
      { intent_id: 'i-ful', order_id: 'O-0005', offer: intentOffer(G7309), offer_ref: 'of-g7309', kind: 'waitlist', state: 'ready', passenger_ref: 'psg-1',
        expires_at: T('07:00'), paid_fen: 0, cancellation_loss_fen: 0, trip_version: 3, version: 2 },
      { intent_id: 'i-hold', order_id: 'O-0006', offer: intentOffer(G7311), offer_ref: 'of-g7311', kind: 'hold', state: 'held', passenger_ref: null,
        expires_at: T('20:30', '2026-11-28'), paid_fen: 0, cancellation_loss_fen: 0, trip_version: 3, version: 1 },
      { intent_id: 'i-ps', order_id: 'O-0007', offer: intentOffer(MU5465), offer_ref: 'of-mu5465', kind: 'presale', state: 'presale', passenger_ref: 'psg-1',
        expires_at: T('09:00', '2026-11-29'), paid_fen: 5000, cancellation_loss_fen: 2000, trip_version: 3, version: 1 },
      { intent_id: 'i-exp', order_id: 'O-0008', offer: intentOffer(MU5463), offer_ref: 'of-mu5463', kind: 'waitlist', state: 'expired', passenger_ref: 'psg-1',
        expires_at: T('09:00', '2026-11-28'), paid_fen: 0, cancellation_loss_fen: 0, trip_version: 2, version: 2 },
    ],
  })
}
const INTENT_OPTIONS = [G7311, MU5461_SOLD, G7315, G7309, MU5465, MU5463]

test.describe('出差 · 比较铁航（A14 / A03）', () => {
  test('后端出差对话的 clarify 卡显示为行程卡：读 D17、D15，按到会场排序，航班写原因', async ({ page }) => {
    const { card, calls } = await openTrip(page)
    await expect(card.locator('.card-title')).toContainText('出差 · 上海 → 杭州')
    await expect(card.locator('.card-title')).toContainText('比较中')
    await expect(card.locator('.cond .ch')).toContainText('出行条件')
    await expect(card.locator('.cond .ch')).toContainText('改条件')
    await expect(card.locator('.cond .kv > span')).toHaveText(['日期12-01 周二', '到会场14:00 前', '预算¥380'])
    expect(named(calls, 'D13')).toHaveLength(0) // 行程由后端对话建好
    expect(named(calls, 'D17')[0].path).toBe('/api/scene/trips/T-0001')
    const opts = card.getByTestId('trip-option')
    await expect(opts).toHaveCount(2)
    await expect(card.getByTestId('trip-options').locator('.sec-t b')).toHaveText('高铁和航班')
    await expect(card.getByTestId('trip-options-more')).toHaveCount(0)
    await expect(card.getByTestId('trip-options')).toContainText('按到会场时间排序')
    await expect(opts.nth(0)).toContainText('G7311')
    await expect(opts.nth(0)).toContainText('预计 ¥350')
    await expect(opts.nth(0)).toContainText('¥12 · 27 分钟')
    await expect(opts.nth(0)).toContainText('到会场13:25')
    await expect(opts.nth(0)).toContainText('14:00 前到')
    await expect(opts.nth(0)).toContainText('选这班 ›')
    await expect(opts.nth(0)).toHaveAttribute('aria-label', /高铁 G7311，08:12 上海虹桥到 12:58 杭州东，预计 350 元，14:00 前到/)
    await expect(opts.nth(1)).toContainText('MU5461')
    await expect(opts.nth(1)).toContainText('预计到会场时间超过截止')
    await expect(opts.nth(1)).not.toContainText('选这班')
    await expect(card.locator('.meta')).toHaveText('行程号 T-0001 · 第 1 版 · 票价来自出行模拟服务，接驳来自地图模拟服务')
  })

  test('草稿 → 开始比较：D13 带全部字段、ISO 截止和 request_id（连点只发一次），trip_id 写回卡片', async ({ page }) => {
    const { calls } = await mockTravel(page)
    await say(page, ASK)
    const card = page.getByTestId('trip-card').last()
    await expect(card.locator('.cond')).toContainText('日期和会场来自日历')
    await card.getByRole('button', { name: '开始比较' }).dblclick()
    await expect(card.getByTestId('trip-option')).toHaveCount(2)
    expect(named(calls, 'D13')).toHaveLength(1)
    const d13 = named(calls, 'D13')[0].body
    expect(d13).toMatchObject({ from_place: '上海', destination: '杭州', date: '2026-12-01', arrive_by: '2026-12-01T14:00:00+08:00', budget_fen: 38000 })
    expect(d13.request_id).toBeTruthy()
    const draftIds = await page.evaluate(() => document.querySelector('#app').__vue_app__._instance.setupState.messages
      .flatMap((m) => m.cards || []).filter((c) => c.type === 'trip_draft').map((c) => c.trip_id))
    expect(draftIds).toEqual(['T-0001'])
  })

  test('缺日期和预算的草稿：条件框变成可填表单，提示日历未连接，填完才能开始比较', async ({ page }) => {
    const { calls } = await mockTravel(page, {
      cards: [{ type: 'trip_draft', fields: { from_place: '上海', destination: '杭州', arrive_by: '14:00' }, field_sources: { date: 'manual' } }],
    })
    await say(page, ASK)
    const card = page.getByTestId('trip-card').last()
    await expect(card).toContainText('日历未连接，请手填出发日期')
    const go = card.getByRole('button', { name: '开始比较' })
    await expect(go).toBeDisabled()
    await card.locator('input[type="date"]').fill('2026-12-01')
    await card.getByTestId('trip-draft-form').locator('input').last().fill('380')
    await go.click()
    await expect(card.getByTestId('trip-option')).toHaveCount(2)
    expect(named(calls, 'D13')[0].body).toMatchObject({ date: '2026-12-01', arrive_by: '2026-12-01T14:00:00+08:00', budget_fen: 38000 })
  })

  test('改截止为 14:30：D14 带 expected_version 和 ISO 截止，重比后三班可选', async ({ page }) => {
    const { card, calls, state } = await openTrip(page)
    await card.getByRole('button', { name: '改条件' }).click()
    const sheet = page.getByTestId('trip-edit-sheet')
    await expect(sheet).toContainText('修改出差条件')
    await sheet.locator('input[type="time"]').fill('14:30')
    state.options = [G7311, MU5461_SOLD, G7315]
    const d15 = named(calls, 'D15').length
    await sheet.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect(sheet).toBeHidden()
    expect(named(calls, 'D14')[0].body).toEqual({ expected_version: 1, arrive_by: '2026-12-01T14:30:00+08:00' })
    const opts = card.getByTestId('trip-option')
    await expect(opts).toHaveCount(3)
    expect(named(calls, 'D15').length).toBeGreaterThan(d15)
    await expect(card.locator('.bd.green', { hasText: '14:30 前到' })).toHaveCount(3)
    await expect(card.locator('.cond .kv')).toContainText('到会场14:30 前')
    await expect(card.locator('.cond')).toContainText('到会场截止由你改为 14:30')
    await expect(opts.filter({ hasText: 'MU5461' })).toContainText('已售罄 · 可候补')
    await expect(opts.filter({ hasText: 'G7315' })).toContainText('11-29 10:00 开售')
    await expect(opts.filter({ hasText: 'G7315' })).toContainText('设开售提醒 ›')
    await expect(card.locator('.meta')).toContainText('第 2 版')
  })

  test('改条件版本冲突（TRIP_VERSION_CHANGED）：提示服务端文案并重读行程', async ({ page }) => {
    const { card, calls, state } = await openTrip(page)
    state.handlers.D14 = () => err('TRIP_VERSION_CHANGED', '请刷新行程后修改')
    await card.getByRole('button', { name: '改条件' }).click()
    const sheet = page.getByTestId('trip-edit-sheet')
    await sheet.locator('input[type="time"]').fill('14:30')
    const before = named(calls, 'D17').length
    state.trip = { ...state.trip, version: 2 }
    await sheet.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '请刷新行程后修改' })).toBeVisible()
    await expect.poll(() => named(calls, 'D17').length).toBeGreaterThan(before)
    await expect(card.locator('.meta')).toContainText('第 2 版')
  })

  test('地图不可用：只比较班次和票价，按到站时间排序，不出按时结论', async ({ page }) => {
    const strip = ({ transfer_fen: _a, transfer_minutes: _b, door_arrival: _c, estimated_total_fen: _d, on_time: _e, ...o }) =>
      ({ ...o, eligible: true, reason: '地图未关联，到会场时间与接驳费未知' })
    const { card } = await openTrip(page, (s) => { s.mapAvailable = false; s.options = [strip(G7311), strip(MU5461)] })
    await expect(card.getByTestId('trip-nomap')).toHaveText('地图未连接，无法估算接驳耗时和费用。下面只比较班次和票价，不判断能否按时到会场。')
    await expect(card.getByTestId('trip-options')).toContainText('按到站时间排序')
    const opts = card.getByTestId('trip-option')
    await expect(opts.nth(0)).toContainText('MU5461') // 12:55 到站早于 12:58
    await expect(opts.nth(0)).toContainText('票价 ¥320')
    await expect(opts.nth(0)).toContainText('接驳未知')
    await expect(opts.nth(0)).toContainText('到站12:55')
    await expect(opts.nth(1)).toContainText('到站12:58')
    for (const o of await opts.all()) {
      await expect(o).not.toContainText('前到')
      await expect(o).not.toContainText('预计')
    }
    await expect(card.locator('.meta')).toHaveText('行程号 T-0001 · 第 1 版 · 票价来自出行模拟服务')
  })

  test('出行未连接（A03）：比较段换成说明框，已购车票照常显示并标数据截至', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      s.trip = ticketedTrip({ stale: true, transfers: [] })
      s.handlers.D15 = () => err('MODULE_DISCONNECTED', '需关联出行服务', 409, { ref: 'travel', current_version: 2 })
    })
    await expect(card.getByTestId('trip-disconnected')).toHaveText('出行服务未连接，不能查询班次、关注或购票。已付款的车票和回执仍可查看。')
    await expect(card.getByTestId('trip-tickets')).toContainText('数据截至 10:30')
    await expect(card.getByTestId('trip-ticket')).toContainText('票号 G7311-5D0CE719AB24')
    await expect(card.getByRole('button', { name: '改条件' })).toHaveCount(0)
    await expect(card.getByTestId('trip-options')).toHaveCount(0)
  })

  test('出行未连接且行程也读不到：只显示说明框', async ({ page }) => {
    const mock = await mockTravel(page, { cards: [CLARIFY_CARD()] })
    mock.state.handlers.D17 = () => err('MODULE_DISCONNECTED', '需关联出行服务')
    mock.state.handlers.D15 = () => err('MODULE_DISCONNECTED', '需关联出行服务')
    await say(page, ASK)
    const card = page.getByTestId('trip-card').last()
    await expect(card.getByTestId('trip-disconnected')).toBeVisible()
    await expect(card.getByTestId('trip-tickets')).toHaveCount(0)
    await expect(card.locator('.meta')).toHaveCount(0)
  })
})

test.describe('出差 · 开售提醒、候补与预售（A15 / A16）', () => {
  test('未开售只能设开售提醒：D18 kind=on_sale，行程卡出现开售提醒', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311, G7315] })
    await card.getByTestId('trip-option').filter({ hasText: 'G7315' }).click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet).toContainText('这班 11-29 10:00 开售，开售前不能购票或候补。')
    await expect(sheet.getByRole('button')).toHaveText(['设开售提醒'])
    state.trip = baseTrip({ version: 1, alerts: [
      { alert_ref: 'al-1', offer_ref: 'of-g7315', kind: 'on_sale', state: 'watching', expires_at: G7315.depart_at, trip_version: 1 },
    ] })
    await sheet.getByRole('button', { name: '设开售提醒' }).click()
    await expect(sheet).toBeHidden()
    expect(named(calls, 'D16')).toHaveLength(0)
    const d18 = named(calls, 'D18')[0].body
    expect(d18).toMatchObject({ offer_ref: 'of-g7315', kind: 'on_sale', expires_at: G7315.depart_at })
    expect(d18.request_id).toBeTruthy()
    const row = card.getByTestId('trip-intent')
    await expect(row).toContainText('开售提醒')
    await expect(row).toContainText('G7315 二等座')
    await expect(row).toContainText('关注中')
    await expect(row).toContainText('11-29 10:00 开售后提醒你重新查票价，不锁座、不扣款。')
    await expect(row.getByRole('button')).toHaveText(['撤回提醒'])
  })

  test('售罄：不支持候补只有余位提醒；支持候补时先同意实名再登记候补，无款候补直接 H06 出确认卡（不选付款来源）', async ({ page }) => {
    const { card, calls } = await openTrip(page, (s) => { s.options = [MU5463, MU5461_SOLD] })
    await card.getByTestId('trip-option').filter({ hasText: 'MU5463' }).click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet).toContainText('这班已售罄。')
    await expect(sheet.getByRole('button')).toHaveText(['设余位提醒'])
    await expect(sheet).not.toContainText('登记机构候补')
    await page.locator('.van-popup:visible .van-popup__close-icon').click()
    await expect(sheet).toBeHidden()

    await card.getByTestId('trip-option').filter({ hasText: 'MU5461' }).click()
    await expect(sheet).toContainText('登记机构候补')
    await expect(sheet).toContainText('航空公司（模拟）按顺序为你候补。兑现前不扣款，兑现后由你决定是否按新报价购票。')
    const join = sheet.getByRole('button', { name: '登记候补' })
    await expect(join).toBeDisabled() // 后端每种报价都要乘客和实名许可
    await agree(sheet)
    await join.click()
    await expect(sheet).toBeHidden()
    expect(named(calls, 'D16')[0].body).toEqual({ offer_ref: 'of-mu5461', class_ref: 'air.standard', intent: 'waitlist', passenger_ref: 'psg-1', grant_ref: 'G-1' })
    await waitConfirms(page, 1)
    expect(await checkouts(page)).toHaveLength(0)
    const h06 = named(calls, 'H06')
    expect(h06).toHaveLength(1)
    expect(h06[0].body).toMatchObject({ operation: 'trip.waitlist', ref: 'q-waitlist', ref_version: 1, grant_ref: 'G-1', trip_id: 'T-0001' })
    expect(h06[0].body).not.toHaveProperty('source_ref')
    expect(h06[0].body.request_id).toBeTruthy()
  })

  test('预售订金（未开售时收订金）：列出订金、尾款、取消损失，付订金推 trip.deposit（金额 = 订金）', async ({ page }) => {
    const { card, calls } = await openTrip(page, (s) => { s.options = [MU5465] })
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet).toContainText('这班 11-29 09:00 开售，开售前可以付订金预订，开售后补尾款出票。')
    await expect(sheet).toContainText('订金（现在付）¥50')
    await expect(sheet).toContainText('尾款（出票前付）¥270')
    await expect(sheet).toContainText('取消损失¥20')
    await expect(sheet).toContainText('尾款 = 票价 ¥320 减已付订金。')
    await agree(sheet)
    await sheet.getByRole('button', { name: '付订金 ¥50' }).click()
    await waitCheckouts(page, 1)
    expect(named(calls, 'D16')[0].body).toMatchObject({ intent: 'presale', offer_ref: 'of-mu5465', passenger_ref: 'psg-1', grant_ref: 'G-1' })
    const [co] = await checkouts(page)
    expect(co).toMatchObject({ operation: 'trip.deposit', amount_fen: 5000, ref: 'q-presale' })
    expect(rowsOf(co)).toMatchObject({ '票价': '¥320.00', '尾款（出票前付）': '¥270.00', '取消损失': '¥20.00', '本次应付': '¥50.00' })
  })

  test('提醒和意向各写一句说明；兑现可购票，过期写已释放，已撤回不再有操作', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.trip = intentsTrip(); s.options = INTENT_OPTIONS })
    const rows = card.getByTestId('trip-intent')
    await expect(rows).toHaveCount(6)
    await expect(card.getByRole('button', { name: '6 班 · 展开' })).toBeVisible() // 已有关注项时比较段先收起

    await expect(rows.nth(0)).toContainText('开售提醒')
    await expect(rows.nth(0)).toContainText('11-29 10:00 开售后提醒你重新查票价，不锁座、不扣款。')
    await expect(rows.nth(0).getByRole('button')).toHaveText(['撤回提醒'])

    await expect(rows.nth(1)).toContainText('余位提醒')
    await expect(rows.nth(1)).toContainText('已撤回')
    await expect(rows.nth(1).getByRole('button')).toHaveCount(0)

    await expect(rows.nth(2)).toContainText('机构候补')
    await expect(rows.nth(2)).toContainText('G7309 二等座')
    await expect(rows.nth(2)).toContainText('已兑现')
    await expect(rows.nth(2)).toContainText('铁路票务（模拟）已为你候到席位，可以按最新报价购票。')
    await expect(rows.nth(2).getByRole('button')).toHaveText(['撤回候补', '去购票'])

    await expect(rows.nth(3)).toContainText('免费预留')
    await expect(rows.nth(3)).toContainText('保留中')
    await expect(rows.nth(3)).toContainText('席位保留到 11-28 20:30，到期未购票自动释放，不收费。')
    await expect(rows.nth(3).getByRole('button')).toHaveText(['撤回预留', '去购票'])

    await expect(rows.nth(4)).toContainText('预售订金')
    await expect(rows.nth(4)).toContainText('已付订金')
    await expect(rows.nth(4)).toContainText('已付订金 ¥50，开售后补尾款 ¥270 出票；你取消预订将损失 ¥20。')
    await expect(rows.nth(4).getByRole('button')).toHaveText(['撤回预订'])

    await expect(rows.nth(5)).toContainText('已过期')
    await expect(rows.nth(5)).toContainText('已过期，席位已释放，没有扣款。')
    await expect(rows.nth(5).getByRole('button')).toHaveCount(0)

    await card.getByRole('button', { name: '6 班 · 展开' }).click()
    await expect(card.getByTestId('trip-option')).toHaveCount(4) // 卡里最多 4 班，其余在全部行程页
    await expect(card.getByTestId('trip-options-more')).toHaveText('查看全部 6 个行程')
  })

  test('撤回提醒：二次确认后走 D19，提示已撤回并刷新为已撤回', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.trip = intentsTrip(); s.options = INTENT_OPTIONS })
    const row = card.getByTestId('trip-intent').nth(0)
    await row.getByRole('button', { name: '撤回提醒' }).click()
    const dialog = page.locator('.van-dialog')
    await expect(dialog).toContainText('撤回后不再提醒你，确定撤回？')
    state.trip = intentsTrip()
    state.trip.alerts[0] = { ...state.trip.alerts[0], state: 'withdrawn' }
    await dialog.getByRole('button', { name: '撤回', exact: true }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '已撤回' })).toBeVisible()
    const d19 = named(calls, 'D19')
    expect(d19).toHaveLength(1)
    expect(d19[0]).toMatchObject({ method: 'DELETE', path: '/api/scene/trips/T-0001/alerts/al-7315' })
    await expect(row).toContainText('已撤回')
    await expect(row.getByRole('button')).toHaveCount(0)
    expect(named(calls, 'D16')).toHaveLength(0)
  })

  test('撤回预留：免实名 D16 withdraw，不扣款直接 H06 出确认卡；兑现的候补去购票进购票段', async ({ page }) => {
    const { card, calls } = await openTrip(page, (s) => { s.trip = intentsTrip(); s.options = INTENT_OPTIONS })
    await card.getByTestId('trip-intent').nth(3).getByRole('button', { name: '撤回预留' }).click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet.getByTestId('trip-act')).toHaveText('撤回预留：G7311 二等座。不收费。')
    const go = sheet.locator('.sheet-foot').getByRole('button', { name: '撤回预留' })
    await expect(sheet.getByTestId('trip-disclosure')).toHaveCount(0)
    await go.click()
    await waitConfirms(page, 1)
    expect(named(calls, 'D16')[0].body).toEqual({ offer_ref: 'of-g7311', class_ref: 'rail.standard', intent: 'withdraw', intent_id: 'i-hold' })
    expect(named(calls, 'H14')).toHaveLength(0)
    expect(await checkouts(page)).toHaveLength(0)
    const [h06] = named(calls, 'H06')
    expect(h06.body).toMatchObject({ operation: 'trip.withdraw', ref: 'q-withdraw', ref_version: 1, trip_id: 'T-0001' })
    expect(h06.body).not.toHaveProperty('source_ref')
    expect(h06.body).not.toHaveProperty('grant_ref')

    await card.getByTestId('trip-intent').nth(2).getByRole('button', { name: '去购票' }).click()
    await expect(sheet.locator('.sheet-title')).toHaveText('G7309 · 12-01 周二')
    await expect(sheet).toContainText('席别')
    await expect(sheet).toContainText('李*')
    await expect(sheet.getByRole('button', { name: '购票 ¥338' })).toBeDisabled() // 先同意实名分享
  })

  test('补尾款：开售后 D16 balance 带原预订单，金额 = 票价 − 已付订金；撤回预订按条款扣损失后退回', async ({ page }) => {
    const opened = { ...MU5465, sale_state: 'available', sale_at: undefined }
    const { card, calls, state } = await openTrip(page, (s) => {
      s.trip = intentsTrip()
      s.trip.intents[2] = { ...s.trip.intents[2], state: 'ready', version: 2 }
      s.options = [opened, G7311]
    })
    state.handlers.D16 = (c) => (c.body.intent === 'balance'
      ? quote('balance', opened, { version: 3, trip_version: 3, base_fen: 27000, total_fen: 27000, deposit_fen: 5000, balance_due_fen: 27000, presale_order_ref: 'O-0007' })
      : quote('withdraw', opened, { version: 4, trip_version: 3, base_fen: 3000, total_fen: 3000, refund_fen: 3000, deposit_fen: 5000, cancellation_loss_fen: 2000, direction: 'in' }))
    const row = card.getByTestId('trip-intent').nth(4)
    await expect(row).toContainText('已开售，可以补尾款 ¥270 出票；你取消预订将损失 ¥20。')
    await row.getByRole('button', { name: '补尾款 ¥270' }).click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet.getByTestId('trip-act')).toContainText('补尾款 ¥270 后出票（票价 ¥320 减已付订金 ¥50）')
    await agree(sheet)
    await sheet.locator('.sheet-foot').getByRole('button', { name: '补尾款 ¥270' }).click()
    await waitCheckouts(page, 1)
    expect(named(calls, 'D16')[0].body).toEqual({ offer_ref: 'of-mu5465', class_ref: 'air.standard', intent: 'balance', presale_order_ref: 'O-0007',
      passenger_ref: 'psg-1', grant_ref: 'G-1' })
    const [co] = await checkouts(page)
    expect(co).toMatchObject({ operation: 'trip.balance', ref: 'q-balance', ref_version: 3, amount_fen: 27000 })
    expect(rowsOf(co)).toMatchObject({ '原预订单': 'O-0007', '票价': '¥320.00', '已付订金': '¥50.00', '本次应付': '¥270.00' })

    await row.getByRole('button', { name: '撤回预订' }).click()
    await expect(sheet.getByTestId('trip-disclosure')).toHaveCount(0)
    await sheet.locator('.sheet-foot').getByRole('button', { name: '撤回预订' }).click()
    await waitConfirms(page, 1) // 撤回退款（direction=in）不选付款来源，直接 H06
    expect(await checkouts(page)).toHaveLength(1)
    expect(named(calls, 'D16')[1].body).toMatchObject({ intent: 'withdraw', intent_id: 'i-ps', offer_ref: 'of-mu5465' })
    const [h06] = named(calls, 'H06')
    expect(h06.body).toMatchObject({ operation: 'trip.withdraw', ref: 'q-withdraw', ref_version: 4, trip_id: 'T-0001' })
    expect(h06.body).not.toHaveProperty('source_ref')
  })
})

test.describe('出差 · 实名购票与出票（A17 / A05）', () => {
  test('拒绝分享实名：不能购票；有票的班次不出余位提醒（后端只接受售罄班次）；H14 按后端字段', async ({ page }) => {
    const { card, calls } = await openTrip(page, (s) => { s.options = [G7311] })
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet.locator('.sheet-title')).toHaveText('G7311 · 12-01 周二')
    await expect(sheet.locator('.sheet-sub')).toHaveText('08:12 上海虹桥 → 12:58 杭州东 · 13:25 到会场')
    await expect(sheet.locator('.ri')).toHaveCount(2) // 一个席别 + 一位乘客
    await expect(sheet.locator('.ri').nth(0)).toContainText('二等座¥338')
    await expect(sheet).toContainText('李* · 演示乘客已核验')
    await expect(sheet).toContainText('购票需要向铁路票务（模拟）提供乘客姓名和证件号，只用于本次实名购票。')
    await expect(sheet.getByRole('button', { name: '免费保留' })).toBeEnabled()
    await expect(sheet.getByRole('button', { name: '购票 ¥338' })).toBeDisabled()

    await sheet.getByRole('button', { name: '不同意' }).click()
    await expect(sheet.getByTestId('trip-disclosure')).toHaveText('你没有同意分享实名信息，不能购票。')
    const h14 = named(calls, 'H14')[0].body
    expect(h14).toMatchObject({ recipient: 'travel', purpose: 'ticketing', fields: ['identity'], subject_ref: 'psg-1', context_ref: 'T-0001', allow: false })
    expect(h14.request_id).toBeTruthy()
    await expect(sheet.getByRole('button', { name: '购票 ¥338' })).toBeDisabled()
    await expect(sheet.getByRole('button', { name: '设余位提醒' })).toHaveCount(0)
    expect(named(calls, 'D16')).toHaveLength(0)
  })

  test('同意后购票：D16 buy 带乘客和许可、不带 request_id，checkout 只扣票价 ¥338 不含接驳；连点只发一次', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311] })
    state.handlers.D16 = async () => { await new Promise((r) => setTimeout(r, 400)); return quote('buy', G7311) }
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await agree(sheet)
    expect(named(calls, 'H14')[0].body.allow).toBe(true)
    await sheet.getByRole('button', { name: '购票 ¥338' }).dblclick()
    await expect(sheet).toBeHidden()
    expect(named(calls, 'D16')).toHaveLength(1)
    expect(named(calls, 'D16')[0].body).toEqual({ offer_ref: 'of-g7311', class_ref: 'rail.standard', intent: 'buy', passenger_ref: 'psg-1', grant_ref: 'G-1' })
    await waitCheckouts(page, 1)
    const [co] = await checkouts(page)
    expect(co).toMatchObject({ operation: 'trip.buy', title: '实名购票', ref: 'q-buy', ref_version: 1, amount_fen: 33800, grant_ref: 'G-1',
      expires_at: T('10:40', '2026-11-28'), trip_id: 'T-0001' })
    expect(co.rows).toEqual([
      ['乘客', '李*'], ['班次', 'G7311 12-01 08:12 上海虹桥 → 杭州东'], ['席别', '二等座'], ['已付', '¥0.00'], ['本次应付', '¥338.00'],
    ])
    expect(JSON.stringify(co)).not.toContain('350')
  })

  test('免费保留：没有乘客资料也可报价，不扣款直接 H06 出确认卡（不带付款来源、不带实名许可）', async ({ page }) => {
    const { card, calls } = await openTrip(page, (s) => { s.options = [G7311]; s.passengers.items = [] })
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await sheet.getByRole('button', { name: '免费保留' }).click()
    await waitConfirms(page, 1)
    await expect(sheet).toBeHidden()
    expect(named(calls, 'D16')[0].body).toEqual({ intent: 'hold', offer_ref: G7311.offer_ref, class_ref: G7311.class_ref })
    expect(named(calls, 'H14')).toHaveLength(0)
    expect(await checkouts(page)).toHaveLength(0)
    const [h06] = named(calls, 'H06')
    expect(h06.body).toMatchObject({ operation: 'trip.hold', ref: 'q-hold', ref_version: 1, trip_id: 'T-0001' })
    expect(h06.body).not.toHaveProperty('source_ref')
    expect(h06.body).not.toHaveProperty('grant_ref')
  })

  test('免费保留 H06 网络中断：弹层留着，再点不重新报价，重试复用同一 request_id', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311]; s.passengers.items = [] })
    let fail = true // 第一次 H06 网络不通，第二次成功
    state.handlers.H06 = (c) => {
      if (fail) { fail = false; return { __abort: true } }
      return { action_id: 'A-9', digest: 'd-9', trace_id: 't-9', card: { type: 'confirm', action_id: 'A-9', digest: 'd-9', title: '业务办理', rows: [],
        fields: {}, level: 'YELLOW', level_label: '需要确认', reasons: [], expires_in_s: 300, status: 'pending', amount: '0.00', title_ref: c.body.ref } }
    }
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await sheet.getByRole('button', { name: '免费保留' }).click()
    await expect(page.locator('.van-toast')).toContainText('网络中断，没有确认是否已生成，请重试')
    await expect(sheet).toBeVisible()
    await sheet.getByRole('button', { name: '免费保留' }).click()
    await waitConfirms(page, 1)
    expect(named(calls, 'D16')).toHaveLength(1) // 重试不重新报价
    const h06 = named(calls, 'H06')
    expect(h06).toHaveLength(2)
    expect(h06[1].body.request_id).toBe(h06[0].body.request_id)
    expect(h06[1].body).toEqual(h06[0].body)
  })

  test('票号未回：出票中、查看原单打开 H12 小弹层，没有重新购买', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => {
      s.trip = baseTrip({ version: 1,
        intents: [{ intent_id: 'i-buy', order_id: 'O-0003', kind: 'buy', state: 'issuing', offer: intentOffer(G7311), offer_ref: 'of-g7311', passenger_ref: 'psg-1',
          paid_fen: 33800, trip_version: 1, expires_at: null, result_at: T('10:32', '2026-11-28'), version: 1 }],
        orders: [{ ...BUY_ORDER, provider_state: 'issuing', ticket_ref: undefined }] })
    })
    state.handlers.H12 = () => ({ order_id: 'O-0003', domain: 'travel', operation: 'trip.buy', bank_state: 'paid', provider_state: 'issuing',
      amount_fen: 33800, as_of: T('10:32', '2026-11-28'), stale: false })
    await expect(card.locator('.card-title')).toContainText('出票中')
    const tk = card.getByTestId('trip-ticket')
    await expect(tk).toContainText('G7311 二等座')
    await expect(tk.locator('.bd')).toHaveText('出票中')
    await expect(tk).toContainText('12-01 08:12 上海虹桥 → 12:58 杭州东 · 李*')
    await expect(tk).toContainText('银行已扣 ¥338')
    await expect(tk).toContainText('出票处理中，票号还没有返回')
    await expect(card).toContainText('不要重新购买。')
    await expect(card.getByRole('button', { name: /重新购买|购票/ })).toHaveCount(0)
    await expect(card.getByTestId('trip-options')).toHaveCount(0)
    await tk.getByRole('button', { name: '查看原单 O-0003 ›' }).click()
    const sheet = page.getByTestId('trip-order-sheet')
    await expect(sheet).toContainText('原单 O-0003')
    await expect(sheet).toContainText('银行已扣 ¥338')
    await expect(sheet).toContainText('数据时间11-28 10:32')
    expect(named(calls, 'H12')[0].path).toBe('/api/scene/orders/O-0003')
    await expect.poll(() => named(calls, 'D17').length).toBeGreaterThan(1) // H12 会补查出票结果：读到后重读行程
  })

  test('已出票：互斥提醒自动结束，另一笔预售订金单独入口', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      s.options = [G7311, MU5465]
      s.trip = ticketedTrip({
        alerts: [{ alert_ref: 'al-2', offer_ref: 'of-g7311', kind: 'availability', state: 'closed', expires_at: T('08:12'), trip_version: 1 }],
        intents: [{ intent_id: 'i-ps', order_id: 'O-0007', offer: intentOffer(MU5465), offer_ref: 'of-mu5465', kind: 'presale', state: 'presale', passenger_ref: 'psg-1',
          expires_at: T('09:00', '2026-11-29'), paid_fen: 5000, cancellation_loss_fen: 2000, trip_version: 1, version: 1 }],
      })
    })
    await expect(card.locator('.card-title')).toContainText('已出票')
    const tk = card.getByTestId('trip-ticket')
    await expect(tk.locator('.bd')).toHaveText('已出票')
    await expect(tk).toContainText('已扣 ¥338')
    await expect(tk).toContainText('13:25 · 接驳 ¥12 另付')
    await expect(tk.getByRole('button')).toHaveText(['退票或改签'])
    const rows = card.getByTestId('trip-intent')
    await expect(rows.nth(0)).toContainText('已结束')
    await expect(rows.nth(0)).toContainText('同一行程已出票，这条提醒自动结束。')
    await expect(rows.nth(1)).toContainText('这笔订金 ¥50 不随本次出票取消。不需要时请按原条款撤回，撤回将损失 ¥20。')
    await expect(rows.nth(1).getByRole('button')).toHaveText(['去处理 ›'])
    await rows.nth(1).getByRole('button', { name: '去处理 ›' }).click()
    await expect(rows.nth(1).getByRole('button')).toHaveText(['撤回预订'])
  })
})

test.describe('出差 · 原票售后（A18）', () => {
  const REFUND_Q = { quote_ref: 'q-rf', version: 1, ticket_version: 1, ticket_ref: 'tk-1', op: 'refund', trip_id: 'T-0001', operation: 'trip.refund',
    old_fen: 33800, new_fen: 0, fee_fen: 1800, base_fen: 32000, fees_fen: 0, total_fen: 32000, additional_fen: 0, refund_fen: 32000,
    effective_until: T('10:42', '2026-11-28'), expires_at: T('10:42', '2026-11-28'), deadline: T('07:42'), required_grants: [], direction: 'in', expires_in_s: 600 }
  const CHANGE_Q = { ...REFUND_Q, quote_ref: 'q-ch', op: 'change', operation: 'trip.change', new_offer_ref: 'of-g7315', class_ref: 'rail.standard',
    new_fen: 35800, fee_fen: 1000, base_fen: 3000, total_fen: 3000, additional_fen: 3000, refund_fen: 0, direction: 'out' }
  const setup = (s) => {
    s.trip = ticketedTrip({ constraints: { ...baseTrip().constraints, date: '2026-12-02', destination: '南京' } })
    s.options = [{ ...G7311, offer_ref: 'new-route', depart_at: T('08:12', '2026-12-02') }]
    s.changeOptions['tk-1'] = [{ ...G7315, sale_state: 'available', sale_at: undefined }]
    s.handlers.D20 = (c) => (c.body.op === 'refund' ? REFUND_Q : CHANGE_Q)
  }

  test('退票报价 ¥18 / ¥320；改签选新班 → D20 change → 需补 ¥30 推 trip.change；退票不扣款直接 H06', async ({ page }) => {
    const { card, calls } = await openTrip(page, setup)
    await card.getByRole('button', { name: '退票或改签' }).click()
    const sheet = page.getByTestId('trip-aftersale-sheet')
    await expect(sheet.locator('.sheet-sub')).toHaveText('G7311 12-01 08:12 → 12:58 · 二等座 · 原票 ¥338')
    await expect(sheet.getByTestId('as-refund')).toContainText('退票手续费 ¥18，预计原路退回 ¥320。')
    expect(named(calls, 'D20')[0].body).toEqual({ ticket_ref: 'tk-1', ticket_version: 1, op: 'refund' })

    await sheet.getByTestId('as-change').click()
    await expect(sheet.getByTestId('as-candidate')).toHaveCount(1) // 同为高铁、有票、不是原票这一班、和原票同日同起终点
    expect(named(calls, 'D15').at(-1).path).toContain('ticket_ref=tk-1')
    await sheet.getByTestId('as-candidate').click()
    await expect(sheet.getByTestId('as-change')).toContainText('需补（差价 ¥20 + 手续费 ¥10）¥30')
    expect(named(calls, 'D20')[1].body).toEqual({ ticket_ref: 'tk-1', ticket_version: 1, op: 'change', new_offer_ref: 'of-g7315', class_ref: 'rail.standard' })
    await expect(sheet).toContainText('报价 10:42 前有效，过期后重新查询。改签补差需要你确认并完成强验证。')
    await sheet.getByRole('button', { name: '按改签报价办理' }).click()
    await expect(sheet).toBeHidden()
    const co = (await checkouts(page))[0]
    expect(co).toMatchObject({ operation: 'trip.change', title: '改签', ref: 'q-ch', amount_fen: 3000, fees_fen: 1000, trip_id: 'T-0001' })
    expect(rowsOf(co)).toMatchObject({ '改签手续费': '¥10.00', '需补': '¥30.00' })
    expect(rowsOf(co)['新票']).toContain('G7315')

    await card.getByRole('button', { name: '退票或改签' }).click()
    await sheet.getByTestId('as-refund').click()
    await expect(sheet.getByTestId('as-refund')).toContainText('预计退回¥320')
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await waitConfirms(page, 1)
    await expect(sheet).toBeHidden()
    expect(await checkouts(page)).toHaveLength(1) // 退票不推办理准备卡
    const [h06] = named(calls, 'H06')
    expect(h06.body).toMatchObject({ operation: 'trip.refund', ref: 'q-rf', ref_version: 1, trip_id: 'T-0001' })
    expect(h06.body).not.toHaveProperty('source_ref')
  })

  test('已过退改截止（AFTERSALE_WINDOW_CLOSED）：改签和退票灰显，只留保留原票', async ({ page }) => {
    const { card, calls } = await openTrip(page, (s) => {
      setup(s)
      s.handlers.D20 = () => err('AFTERSALE_WINDOW_CLOSED', '已过退改办理截止时间')
    })
    await card.getByRole('button', { name: '退票或改签' }).click()
    const sheet = page.getByTestId('trip-aftersale-sheet')
    await expect(sheet.getByTestId('trip-aftersale-blocked')).toHaveText('已过退改办理截止时间')
    await expect(sheet.getByTestId('as-change')).toHaveAttribute('aria-disabled', 'true')
    await expect(sheet.getByTestId('as-refund')).toHaveAttribute('aria-disabled', 'true')
    const d15 = named(calls, 'D15').length
    await expect(sheet.getByTestId('as-refund')).toBeInViewport() // 等弹层上滑动画结束，force 点击才落在元素上
    await sheet.getByTestId('as-change').click({ force: true }) // aria-disabled：点了也不展开、不查班次
    await sheet.getByTestId('as-refund').click({ force: true })
    await expect(sheet.getByTestId('as-keep')).toHaveAttribute('aria-checked', 'true')
    expect(named(calls, 'D15')).toHaveLength(d15)
    await expect(sheet.locator('.sheet-foot').getByRole('button')).toHaveText(['保留原票'])
    await sheet.getByRole('button', { name: '保留原票' }).click()
    await expect(sheet).toBeHidden()
    expect(await checkouts(page)).toHaveLength(0)
  })

  test('改签后：原票已改签、新票补差与重算到会场，卡头已改签', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      s.options = [G7311, G7315]
      s.trip = baseTrip({ version: 1,
        tickets: [
          { ...TICKET, state: 'exchanged', aftersale_order_id: 'O-0009' },
          { ...TICKET, ticket_ref: 'tk-2', order_id: 'O-0009', service_no: 'G7315', offer_ref: 'of-g7315', depart_at: T('09:00'),
            arrive_at: T('13:46'), fare_fen: 35800, version: 2 },
        ],
        orders: [BUY_ORDER, { order_id: 'O-0009', operation: 'trip.change', provider_state: 'changed', bank_state: 'paid', amount_fen: 3000,
          refund_fen: 0, ticket_ref: 'tk-2', as_of: AS_OF }],
        transfers: [{ ticket_ref: 'tk-2', arrival_station: '杭州东', door_arrival: T('14:13'), transfer_fen: 1200 }] })
    })
    await expect(card.locator('.card-title')).toContainText('已改签')
    const [nw, old] = [card.getByTestId('trip-ticket').nth(0), card.getByTestId('trip-ticket').nth(1)]
    await expect(nw.locator('.bd')).toHaveText('已出票')
    await expect(nw).toContainText('G7315 二等座')
    await expect(nw).toContainText('原票 ¥338 + 补差 ¥30')
    await expect(nw).toContainText('14:13 · 已按新到站时间重算')
    await expect(old.locator('.bd')).toHaveText('已改签')
    await expect(old).toContainText('已换成 G7315')
    await expect(old.getByRole('button')).toHaveCount(0)
  })

  test('退票后：退款申请与银行到账分两行；处理中时读退款单 H12 对账，到账后同一行程的卡一起刷新', async ({ page }) => {
    const refunded = (bank) => baseTrip({ version: 1,
      tickets: [{ ...TICKET, state: 'refunded', aftersale_order_id: 'O-0010' }],
      orders: [BUY_ORDER, { order_id: 'O-0010', operation: 'trip.refund', provider_state: 'refund_accepted', bank_state: bank, amount_fen: 32000,
        refund_fen: bank === 'refunded' ? 32000 : 0, ticket_ref: 'tk-1', as_of: AS_OF }] })
    const h12 = (bank) => ({ order_id: 'O-0010', domain: 'travel', operation: 'trip.refund', bank_state: bank, provider_state: 'refund_accepted',
      amount_fen: 32000, as_of: AS_OF, stale: false })
    const { card, state, calls } = await openTrip(page, (s) => { s.trip = refunded('refund_pending'); s.handlers.H12 = () => h12('refund_pending') })
    await expect(card.locator('.card-title')).toContainText('已退票')
    await expect(card).toContainText('这段行程已取消。')
    const tk = card.getByTestId('trip-ticket')
    await expect(tk.locator('.r1 .bd')).toHaveText('退票受理')
    await expect(tk).toContainText('退票手续费¥18')
    await expect(tk).toContainText('退款申请已受理 ¥320')
    await expect(tk.locator('.row', { hasText: '银行到账' }).locator('.bd')).toHaveText('处理中')
    await expect(tk.locator('.row', { hasText: '银行到账' }).locator('.bd')).toHaveClass(/yellow/)
    await expect.poll(() => named(calls, 'H12').map((c) => c.path)).toContain('/api/scene/orders/O-0010') // D17 不会自己对账

    state.handlers.H12 = () => { state.trip = refunded('refunded'); return h12('refunded') } // 银行流水已到：H12 对账后 D17 才变
    await say(page, '我的车票退款到账了吗')
    await expect(page.getByTestId('trip-card')).toHaveCount(2)
    for (const c of await page.getByTestId('trip-card').all()) {
      const arrival = c.getByTestId('trip-ticket').locator('.row', { hasText: '银行到账' }).locator('.bd')
      await expect(arrival).toHaveText('已到账 ¥320')
      await expect(arrival).toHaveClass(/green/)
    }
  })

  test('已退票仍可改条件后重新比较', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      s.trip = baseTrip({ tickets: [{ ...TICKET, state: 'refunded', aftersale_order_id: 'O-0010' }],
        orders: [BUY_ORDER, { order_id: 'O-0010', operation: 'trip.refund', provider_state: 'refund_accepted', bank_state: 'refund_pending',
          amount_fen: 32000, as_of: AS_OF }] })
    })
    await expect(card).toContainText('这段行程已取消。需要重新出行时，可以改条件后重新比较。')
    await card.getByRole('button', { name: '改条件' }).click()
    const sheet = page.getByTestId('trip-edit-sheet')
    await expect(sheet).toContainText('修改出差条件')
    await sheet.locator('input[type="time"]').fill('14:30')
    await sheet.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect(sheet).toBeHidden()
    await expect(card.locator('.card-title')).toContainText('比较中')
    await expect(card.getByTestId('trip-option')).toHaveCount(2) // 重新进入比较
    await expect(card.getByTestId('trip-ticket')).toContainText('退款申请已受理') // 退票记录照常显示
  })
})

test.describe('出差 · 纯函数（Node 侧）', () => {
  test('checkout：购票只取票价报价；订金、尾款、候补押金、撤回退回、改签补差都取后端字段', () => {
    const svc = adaptOption(G7311)
    const buy = buildCheckout('trip.buy', quote('buy', G7311), { tripId: 'T-0001', service: svc, classLabel: '二等座', passengerLabel: '李*' })
    expect(buy.amount_fen).toBe(33800)
    expect(buy.amount_fen).not.toBe(G7311.base_fen + G7311.transfer_fen)
    expect(rowsOf(buy)['本次应付']).toBe('¥338.00')
    expect(buy.fees_fen).toBeUndefined()

    expect(buildCheckout('trip.deposit', quote('presale', MU5465), {}).amount_fen).toBe(5000)
    const bal = buildCheckout('trip.balance', quote('balance', MU5465, { total_fen: 27000, deposit_fen: 5000 }), { intent: { presale_order_ref: 'O-0007' } })
    expect(bal.amount_fen).toBe(27000)
    expect(rowsOf(bal)).toMatchObject({ '票价': '¥320.00', '已付订金': '¥50.00' })
    expect(buildCheckout('trip.waitlist', quote('waitlist', MU5461_SOLD), {}).amount_fen).toBe(0)
    expect(buildCheckout('trip.waitlist', quote('waitlist', { ...MU5461_SOLD, deposit_fen: 3000, cancellation_loss_fen: 1000 }), {}).amount_fen).toBe(3000)
    expect(buildCheckout('trip.hold', quote('hold', G7311), {}).amount_fen).toBe(0)
    const wd = buildCheckout('trip.withdraw', quote('withdraw', G7311), { intent: { intent_id: 'i-1', kind: 'waitlist', label: 'G7309 二等座' } })
    expect(wd).toMatchObject({ ref: 'q-withdraw', ref_version: 1, amount_fen: 0, title: '撤回候补' })

    const ch = buildCheckout('trip.change', { quote_ref: 'q', version: 1, old_fen: 33800, new_fen: 35800, fee_fen: 1000, additional_fen: 3000 },
      { ticket: { ...TICKET, from_label: '上海虹桥', to_label: '杭州东' }, newService: adaptOption(G7315) })
    expect(ch).toMatchObject({ amount_fen: 3000, fees_fen: 1000 })
    const rf = buildCheckout('trip.refund', { quote_ref: 'q', version: 1, old_fen: 33800, fee_fen: 1800, refund_fen: 32000 }, { ticket: TICKET })
    expect(rf.amount_fen).toBe(0)
    expect(rowsOf(rf)['预计退回']).toBe('¥320.00')

    // 只有扣款（direction=out）走办理准备卡；退票、保留、无款候补、撤回、改签不补差直接 H06
    expect(chargesSource('trip.buy', quote('buy', G7311))).toBe(true)
    expect(chargesSource('trip.hold', quote('hold', G7311))).toBe(false)
    expect(chargesSource('trip.waitlist', quote('waitlist', MU5461_SOLD))).toBe(false)
    expect(chargesSource('trip.withdraw', { direction: 'in', total_fen: 3000 })).toBe(false)
    expect(chargesSource('trip.refund', { direction: 'in', total_fen: 32000 })).toBe(false)
    expect(chargesSource('trip.change', { direction: 'out', additional_fen: 3000 })).toBe(true)
    expect(chargesSource('trip.change', { additional_fen: 0, refund_fen: 1000 })).toBe(false)
    expect(chargesSource('trip.refund', { total_fen: 32000 })).toBe(false) // 报价没带 direction 时按操作推断

    expect(yuan(33800)).toBe('¥338')
    expect(yuan(103800)).toBe('¥1,038')
    expect(yuan(33850)).toBe('¥338.50')
    expect(yuan2(33800)).toBe('¥338.00')
  })

  test('adaptTrip：阶段、车票行、提醒与意向按后端字段推出来', () => {
    const options = [G7311, G7315, MU5465].map(adaptOption)
    const people = [{ ref: 'psg-1', masked_label: '李* · 演示乘客', verified: true }]
    expect(adaptTrip(baseTrip(), { options }).stage).toBe('comparing')
    const t = adaptTrip(ticketedTrip({ alerts: [{ alert_ref: 'al-1', offer_ref: 'of-g7315', kind: 'on_sale', state: 'watching', expires_at: T('09:00') }] }),
      { options, people })
    expect(t.stage).toBe('ticketed')
    expect(t.as_of).toBe(AS_OF)
    expect(adaptTrip(ticketedTrip({ as_of: T('11:42') })).as_of).toBe(T('11:42'))
    expect(t.tickets[0]).toMatchObject({ provider_state: 'issued', class_label: '二等座', from_label: '上海虹桥', to_label: '杭州东',
      passenger_label: '李*', bank_state: 'paid', amount_fen: 33800, door_arrival: TRANSFER.door_arrival, transfer_fen: 1200 })
    expect(t.intents[0]).toMatchObject({ intent_id: 'al-1', alert_ref: 'al-1', kind: 'on_sale_alert', label: 'G7315 二等座' })
    expect(adaptOption(MU5465).presale).toEqual({ deposit_fen: 5000, balance_due_fen: 27000, cancellation_loss_fen: 2000 })
    expect(adaptOption({ ...MU5461_SOLD, deposit_fen: 3000, cancellation_loss_fen: 1000 })).toMatchObject({ wait_deposit_fen: 3000, wait_cancellation_loss_fen: 1000 })
  })
})

// ---------- 审查修复（Codex）的复现用例 ----------
// 手动放行的响应：比固定延时可靠（机器忙时延时会先到期）
function gate() {
  let open
  const p = new Promise((r) => { open = r })
  return { wait: () => p, open: () => open() }
}
const TWO_PEOPLE = { items: [
  { ref: 'psg-1', masked_label: '李* · 演示乘客', verified: true },
  { ref: 'psg-2', masked_label: '王* · 演示乘客', verified: true },
] }
async function closeSheet(page) {
  const x = page.locator('.van-popup:visible .van-popup__close-icon')
  await expect(x).toBeInViewport()
  await x.click()
}
// 不经过聊天，直接在消息列表里追加一张同 trip_id 的行程卡（弹层开着时模拟后端追加新卡）
const pushTripCard = (page, id) => page.evaluate((mid) => {
  document.querySelector('#app').__vue_app__._instance.setupState.messages
    .push({ id: mid, role: 'assistant', text: '', cards: [{ type: 'trip', trip_id: 'T-0001' }] })
}, id)

test.describe('出差 · 审查修复 P1', () => {
  test('P1-1 实名许可绑定乘客：进行中换乘客作废；给 A 同意后换 B 要重新同意，D16 带 B 的乘客和许可', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311]; s.passengers = TWO_PEOPLE })
    const g = gate()
    state.handlers.H14 = async (c) => {
      if (named(calls, 'H14').length === 1) await g.wait() // 只拦第一次：等测试换完乘客再放行
      return { status: 'allowed', grant_ref: c.body.subject_ref === 'psg-1' ? 'G-1' : `G-${c.body.subject_ref}`, expires_at: T('11:00', '2026-11-28'), expires_in_s: 600 }
    }
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    const disclosure = sheet.getByTestId('trip-disclosure')
    const buyBtn = sheet.getByRole('button', { name: '购票 ¥338' })
    await sheet.getByRole('button', { name: '同意', exact: true }).click()
    await sheet.locator('.ri', { hasText: '王*' }).click()
    await expect.poll(() => named(calls, 'H14').length).toBe(1)
    g.open()
    await expect(sheet.getByRole('button', { name: '同意', exact: true })).toBeEnabled()
    await expect(disclosure).toContainText('购票需要向')
    await sheet.locator('.ri', { hasText: '李*' }).click()
    await expect(disclosure).toContainText('购票需要向')
    await expect(buyBtn).toBeDisabled()
    await agree(sheet)
    await sheet.locator('.ri', { hasText: '王*' }).click()
    await expect(disclosure).toContainText('购票需要向')
    await expect(buyBtn).toBeDisabled()
    await agree(sheet)
    expect(named(calls, 'H14').at(-1).body.subject_ref).toBe('psg-2')
    await buyBtn.click()
    await waitCheckouts(page, 1)
    expect(named(calls, 'D16')[0].body).toMatchObject({ passenger_ref: 'psg-2', grant_ref: 'G-psg-2' })
    const [co] = await checkouts(page)
    expect(co.grant_ref).toBe('G-psg-2')
    expect(rowsOf(co)['乘客']).toBe('王*')
  })

  test('P1-2 关掉重开弹层：进行中的报价仍锁着，旧响应不关掉这次打开的弹层', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311] })
    const g = gate()
    state.handlers.D16 = async () => { await g.wait(); return quote('buy', G7311) }
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await agree(sheet)
    await sheet.getByRole('button', { name: '购票 ¥338' }).click()
    await closeSheet(page)
    await expect(sheet).toBeHidden()
    await card.getByTestId('trip-option').click()
    await expect(sheet.locator('.sheet-foot .van-button--loading')).toHaveCount(1)
    g.open()
    await waitCheckouts(page, 1)
    await expect(sheet).toBeVisible()
    expect(named(calls, 'D16')).toHaveLength(1)
    expect(rowsOf((await checkouts(page))[0])['席别']).toBe('二等座')
  })

  test('P1-3 售后报价按本次打开和票作用域：A 票的慢响应不覆盖 B 票，办理带 B 的报价', async ({ page }) => {
    const B = { ...TICKET, ticket_ref: 'tk-b', order_id: 'O-0004', service_no: 'G7319', depart_at: T('07:40'), arrive_at: T('12:31') }
    const RQ = { quote_ref: 'q-rf-a', version: 1, ticket_version: 1, old_fen: 33800, new_fen: 0, fee_fen: 1800, additional_fen: 0, refund_fen: 32000,
      effective_until: T('10:42', '2026-11-28'), expires_at: T('10:42', '2026-11-28'), expires_in_s: 600 }
    const { card, calls, state } = await openTrip(page, (s) => {
      s.trip = ticketedTrip({ tickets: [TICKET, B], orders: [BUY_ORDER, { ...BUY_ORDER, order_id: 'O-0004', ticket_ref: 'tk-b' }] })
    })
    const g = gate()
    let aDone = false
    state.handlers.D20 = async (c) => {
      if (c.body.ticket_ref === 'tk-1') { await g.wait(); aDone = true; return RQ }
      return { ...RQ, quote_ref: 'q-rf-b', fee_fen: 2800, refund_fen: 31000 }
    }
    const tks = card.getByTestId('trip-ticket')
    await tks.nth(0).getByRole('button', { name: '退票或改签' }).click()
    await closeSheet(page)
    const sheet = page.getByTestId('trip-aftersale-sheet')
    await expect(sheet).toBeHidden()
    await tks.nth(1).getByRole('button', { name: '退票或改签' }).click()
    await expect(sheet.getByTestId('as-refund')).toContainText('退票手续费 ¥28，预计原路退回 ¥310。')
    g.open()
    await expect.poll(() => aDone).toBe(true)
    await page.waitForTimeout(300)
    await expect(sheet.getByTestId('as-refund')).toContainText('预计原路退回 ¥310')
    await sheet.getByTestId('as-refund').click()
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await waitConfirms(page, 1) // 退票不扣款：直接 H06，不推办理准备卡
    expect(await checkouts(page)).toHaveLength(0)
    expect(named(calls, 'H06').map((c) => c.body.ref)).toEqual(['q-rf-b'])
  })

  test('P1-4 收费候补：弹层写含资金承诺而不是无款，checkout 金额取服务端押金并列取消损失', async ({ page }) => {
    const PAID = { ...MU5461_SOLD, variant: 'paid_standby', deposit_fen: 3000, cancellation_loss_fen: 1000 }
    const { card } = await openTrip(page, (s) => { s.options = [PAID] })
    await card.getByTestId('trip-option').click()
    const wl = page.getByTestId('trip-waitlist-option')
    await expect(wl).toContainText('含资金承诺')
    await expect(wl).not.toContainText('无款')
    await expect(wl).toContainText('登记时需付押金 ¥30，取消候补将损失 ¥10')
    await agree(page.getByTestId('trip-quote-sheet'))
    await wl.getByRole('button', { name: '登记候补' }).click()
    await waitCheckouts(page, 1)
    const [co] = await checkouts(page)
    expect(co).toMatchObject({ operation: 'trip.waitlist', amount_fen: 3000 })
    expect(rowsOf(co)).toMatchObject({ '押金': '¥30.00', '取消损失': '¥10.00', '本次应付': '¥30.00' })
  })

  test('P1-5 改条件按打开时的快照提交：别处改了预算不被覆盖；预算 380.50 元换成 38050 分', async ({ page }) => {
    const { card, calls, state } = await openTrip(page)
    await card.getByRole('button', { name: '改条件' }).click()
    const sheet = page.getByTestId('trip-edit-sheet')
    await expect(sheet).toContainText('修改出差条件')
    state.trip = { ...state.trip, version: 2, constraints: { ...state.trip.constraints, budget_fen: 40000 } }
    await pushTripCard(page, 'p15-1')
    await expect(page.getByTestId('trip-card').first().locator('.meta')).toContainText('第 2 版')
    await sheet.locator('input[type="time"]').fill('14:30')
    await sheet.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect.poll(() => named(calls, 'D14').length).toBe(1)
    expect(named(calls, 'D14')[0].body).toEqual({ expected_version: 1, arrive_by: '2026-12-01T14:30:00+08:00' }) // 没有带回旧预算
    await expect(page.locator('.van-toast').filter({ hasText: '请刷新行程后修改' })).toBeVisible()
    expect(state.trip.constraints.budget_fen).toBe(40000)

    await page.getByTestId('trip-card').first().getByRole('button', { name: '改条件' }).click()
    const budget = sheet.locator('.van-field', { hasText: '预算' }).locator('input')
    await expect(budget).toHaveValue('400')
    await budget.fill('380.50')
    await sheet.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect.poll(() => named(calls, 'D14').length).toBe(2)
    expect(named(calls, 'D14')[1].body).toEqual({ expected_version: 2, budget_fen: 38050 })
  })

  test('P1-6 request_id（H14）：网络失败、503、429 后重试复用同一个；载荷变了换新的', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311] })
    let n = 0
    state.handlers.H14 = (c) => {
      n += 1
      if (n === 1) return { __abort: true }
      if (n === 2) return err('UPSTREAM_UNAVAILABLE', '服务暂时不可用', 503)
      if (n === 3) return err('RATE_LIMITED', '操作太频繁，请稍后再试', 429)
      return c.body.allow ? { status: 'allowed', grant_ref: 'G-1' } : { status: 'withheld' }
    }
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    const yes = sheet.getByRole('button', { name: '同意', exact: true })
    await yes.click()
    await expect.poll(() => named(calls, 'H14').length).toBe(1)
    await expect(yes).not.toHaveClass(/van-button--loading/)
    await yes.click()
    await expect(page.locator('.van-toast').filter({ hasText: '服务暂时不可用' })).toBeVisible()
    await expect(yes).not.toHaveClass(/van-button--loading/)
    await yes.click()
    await expect(page.locator('.van-toast').filter({ hasText: '操作太频繁' })).toBeVisible()
    await expect(yes).not.toHaveClass(/van-button--loading/)
    const [r1, r2, r3] = named(calls, 'H14').map((c) => c.body.request_id)
    expect(r1).toBeTruthy()
    expect(r2).toBe(r1)
    expect(r3).toBe(r1)
    await sheet.getByRole('button', { name: '不同意' }).click() // 载荷变了：新操作
    await expect(sheet.getByTestId('trip-disclosure')).toContainText('你没有同意')
    expect(named(calls, 'H14')[3].body.request_id).not.toBe(r1)
  })
})

test.describe('出差 · 审查修复 P2', () => {
  test('P2-7 刷新失败：保留最后一次数据并提示数据截至和重试', async ({ page }) => {
    const { card, state } = await openTrip(page, (s) => {
      s.trip = ticketedTrip({ alerts: [{ alert_ref: 'al-2', offer_ref: 'of-g7311', kind: 'availability', state: 'watching', expires_at: T('08:12') }] })
    })
    await expect(card.getByTestId('trip-tickets')).not.toContainText('数据截至')
    await card.getByRole('button', { name: '撤回提醒' }).click()
    state.handlers.D17 = () => err('UPSTREAM_ERROR', '服务暂时不可用', 500)
    await page.locator('.van-dialog').getByRole('button', { name: '撤回', exact: true }).click()
    await expect(card).toContainText('没能刷新行程，下面是 10:30 的数据。')
    await expect(card.getByTestId('trip-tickets')).toContainText('数据截至 10:30')
    delete state.handlers.D17
    await card.getByRole('button', { name: '重试' }).click()
    await expect(card).not.toContainText('没能刷新行程')
    await expect(card.getByTestId('trip-tickets')).not.toContainText('数据截至')
  })

  test('P2-8 出行未连接时意向和售后都只读，只留查看原单；断线也标数据截至', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      const it = intentsTrip()
      s.trip = ticketedTrip({ alerts: it.alerts, intents: [...it.intents.slice(1, 3),
        { intent_id: 'i-buy', order_id: 'O-0004', kind: 'buy', state: 'issuing', offer: intentOffer(G7311), offer_ref: 'of-g7311', passenger_ref: 'psg-1', paid_fen: 33800 }],
      orders: [BUY_ORDER, { ...BUY_ORDER, order_id: 'O-0004', provider_state: 'issuing', ticket_ref: undefined }] })
      s.handlers.D15 = () => err('MODULE_DISCONNECTED', '需关联出行服务')
    })
    await expect(card.getByTestId('trip-disconnected')).toBeVisible()
    await expect(card.getByTestId('trip-intents')).toBeVisible()
    await expect(card.getByTestId('trip-intents').getByRole('button')).toHaveText(['查看原单 O-0007 ›']) // 只读：订金的银行回执仍可查
    await expect(card.getByRole('button', { name: '退票或改签' })).toHaveCount(0)
    await expect(card.getByRole('button', { name: '查看原单 O-0004 ›' })).toBeVisible()
    await expect(card.getByTestId('trip-tickets')).toContainText('数据截至 10:30')
  })

  test('P2-9 意向的班次不在 D15 里时可撤回，去购票仍按当前条件', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.trip = intentsTrip(); s.options = [G7311, MU5461_SOLD, G7315] })
    const rows = card.getByTestId('trip-intent')
    await expect(rows.nth(2).getByRole('button', { name: '去购票' })).toBeDisabled()
    await expect(rows.nth(2).getByRole('button', { name: '撤回候补' })).toBeEnabled()
    await expect(rows.nth(3).getByRole('button', { name: '去购票' })).toBeEnabled()
  })

  test('P2-10 售后报价 QUOTE_STALE（409）：提示服务端文案、关弹层并重读行程', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.trip = ticketedTrip() })
    state.handlers.D20 = () => err('QUOTE_STALE', '库存、原单或条款已变化，请重新取得报价')
    const before = named(calls, 'D17').length
    await card.getByRole('button', { name: '退票或改签' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '库存、原单或条款已变化，请重新取得报价' })).toBeVisible()
    await expect(page.getByTestId('trip-aftersale-sheet')).toBeHidden()
    await expect.poll(() => named(calls, 'D17').length).toBeGreaterThan(before)
  })

  test('P2-11 不符合条件的售罄航班只给余位提醒，不出候补和订金', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.options = [{ ...MU5461_SOLD, eligible: false, reason: '预计到会场时间超过截止' }] })
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet).toContainText('预计到会场时间超过截止，只能关注。')
    await expect(sheet.getByRole('button')).toHaveText(['设余位提醒'])
  })

  test('P2-12 原单弹层只显示当前这一单：A 单慢响应不落到 B 单下', async ({ page }) => {
    const issuing = (id) => ({ intent_id: `i-${id}`, order_id: id, kind: 'buy', state: 'issuing', offer: intentOffer(G7311), offer_ref: 'of-g7311', passenger_ref: 'psg-1', paid_fen: 33800 })
    const { card, state } = await openTrip(page, (s) => {
      s.trip = baseTrip({ intents: [issuing('O-0003'), issuing('O-0004')],
        orders: [{ ...BUY_ORDER, provider_state: 'issuing' }, { ...BUY_ORDER, order_id: 'O-0004', provider_state: 'issuing', amount_fen: 35800 }] })
    })
    const g = gate()
    let aDone = false
    state.handlers.H12 = async (c) => {
      const id = c.path.split('/').at(-1)
      if (id === 'O-0003') { await g.wait(); aDone = true }
      return { order_id: id, domain: 'travel', operation: 'trip.buy', bank_state: 'paid', provider_state: 'issuing',
        amount_fen: id === 'O-0003' ? 33800 : 35800, as_of: T('10:32', '2026-11-28'), stale: false }
    }
    await card.getByRole('button', { name: '查看原单 O-0003 ›' }).click()
    await closeSheet(page)
    const sheet = page.getByTestId('trip-order-sheet')
    await expect(sheet).toBeHidden()
    await card.getByRole('button', { name: '查看原单 O-0004 ›' }).click()
    await expect(sheet).toContainText('原单 O-0004')
    await expect(sheet).toContainText('已扣 ¥358')
    g.open()
    await expect.poll(() => aDone).toBe(true)
    await page.waitForTimeout(300)
    await expect(sheet).toContainText('已扣 ¥358')
    await expect(sheet).not.toContainText('¥338')
  })
})

test.describe('出差 · 复审修复（第二轮）', () => {
  test('R2-P1-1 收费候补兑现：不出去购票，补余款走 D16 balance 带原单号，金额 = 票价 − 已付押金', async ({ page }) => {
    const PAID = { ...MU5461_SOLD, sale_state: 'available', variant: 'paid_standby', deposit_fen: 5000, cancellation_loss_fen: 1000 }
    const { card, calls, state } = await openTrip(page, (s) => {
      s.options = [PAID]
      s.trip = baseTrip({ version: 1, intents: [{ intent_id: 'i-pw', order_id: 'O-0011', offer: intentOffer(MU5461_SOLD), offer_ref: 'of-mu5461', kind: 'waitlist', state: 'ready',
        passenger_ref: 'psg-1', expires_at: T('09:00'), paid_fen: 5000, cancellation_loss_fen: 1000, version: 2 }] })
    })
    state.handlers.D16 = () => quote('balance', PAID, { total_fen: 27000, base_fen: 27000, deposit_fen: 5000, balance_due_fen: 0 })
    const row = card.getByTestId('trip-intent')
    await expect(row).toContainText('补余款 ¥270 出票（票价减已付押金 ¥50）；你取消候补将损失 ¥10。')
    await expect(row.getByRole('button')).toHaveText(['撤回候补', '补余款 ¥270'])
    await row.getByRole('button', { name: '补余款 ¥270' }).click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet.getByTestId('trip-act')).toContainText('已候到席位。补余款 ¥270 后出票（票价 ¥320 减已付押金 ¥50）')
    await agree(sheet)
    await sheet.locator('.sheet-foot').getByRole('button', { name: '补余款 ¥270' }).click()
    await waitCheckouts(page, 1)
    expect(named(calls, 'D16')[0].body).toEqual({ offer_ref: 'of-mu5461', class_ref: 'air.standard', intent: 'balance', presale_order_ref: 'O-0011',
      passenger_ref: 'psg-1', grant_ref: 'G-1' })
    const [co] = await checkouts(page)
    expect(co).toMatchObject({ operation: 'trip.balance', title: '候补补余款', amount_fen: 27000 })
    expect(rowsOf(co)).toMatchObject({ '原预订单': 'O-0011', '已付押金': '¥50.00', '本次应付': '¥270.00' })
  })

  test('R2-P1-2 不符合条件的预售：只给开售提醒，不出付订金', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.options = [{ ...MU5465, eligible: false, reason: '预计到会场时间超过截止' }] })
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet).toContainText('这班 11-29 09:00 开售，预计到会场时间超过截止，不能付订金预订。')
    await expect(sheet.getByRole('button')).toHaveText(['设开售提醒'])
    await expect(sheet).not.toContainText('付订金预订含资金承诺')
  })

  test('R2-P1-3 改了出发日期后：旧意向仍可撤回（按原班次报价），去购票不可用', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.trip = intentsTrip(); s.options = INTENT_OPTIONS })
    await card.getByRole('button', { name: '6 班 · 展开' }).click()
    await card.getByRole('button', { name: '改条件' }).click()
    const edit = page.getByTestId('trip-edit-sheet')
    await edit.locator('input[type="date"]').fill('2026-12-02')
    state.options = [{ ...G7311, offer_ref: 'of-g7311-d2', depart_at: T('08:12', '2026-12-02'), arrive_at: T('12:58', '2026-12-02') }]
    await edit.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect(edit).toBeHidden()
    await expect(card.locator('.meta')).toContainText('第 4 版')
    const hold = card.getByTestId('trip-intent').nth(3)
    await expect(hold).toContainText('G7311 二等座') // 班次名仍能显示
    await expect(hold.getByRole('button', { name: '去购票' })).toBeDisabled()
    await expect(hold.getByRole('button', { name: '撤回预留' })).toBeEnabled()
    await hold.getByRole('button', { name: '撤回预留' }).click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet.getByTestId('trip-disclosure')).toHaveCount(0)
    await sheet.locator('.sheet-foot').getByRole('button', { name: '撤回预留' }).click()
    await waitConfirms(page, 1) // 撤回免费预留不扣款：直接 H06
    expect(named(calls, 'D16')[0].body).toMatchObject({ intent: 'withdraw', intent_id: 'i-hold', offer_ref: 'of-g7311', class_ref: 'rail.standard' })
    expect(named(calls, 'H06')[0].body).toMatchObject({ operation: 'trip.withdraw', ref: 'q-withdraw' })
  })

  test('R2-P1-4 选票弹层开着时别处改了条件：弹层关掉并提示；报价回来时版本已变也不出确认卡', async ({ page }) => {
    const { card, state } = await openTrip(page, (s) => { s.options = [G7311] })
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet).toBeVisible()
    state.trip = { ...state.trip, version: 2, constraints: { ...state.trip.constraints, budget_fen: 30000 } }
    state.options = [{ ...G7311, eligible: false, reason: '预计费用超出预算' }]
    await pushTripCard(page, 'r2-p14')
    await expect(page.locator('.van-toast').filter({ hasText: '行程条件已更新，请按新条件重新选择' })).toBeVisible()
    await expect(sheet).toBeHidden()
    const opt = card.getByTestId('trip-option')
    await expect(opt).toContainText('预计费用超出预算')
    await expect(opt).not.toContainText('选这班')

    state.options = [G7311]
    state.handlers.D16 = () => quote('buy', G7311, { trip_version: 4 }) // 报价时行程已被别处改到第 4 版
    await card.getByRole('button', { name: '改条件' }).click()
    const edit = page.getByTestId('trip-edit-sheet')
    await edit.locator('.van-field', { hasText: '预算' }).locator('input').fill('400')
    await edit.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect(card.getByTestId('trip-option')).toContainText('选这班')
    await card.getByTestId('trip-option').click()
    const open = page.locator('[data-testid="trip-quote-sheet"]:visible') // 现在有两张同一行程的卡，各有一个弹层
    await agree(open)
    await open.getByRole('button', { name: '购票 ¥338' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '行程条件已更新' })).toBeVisible()
    expect(await checkouts(page)).toHaveLength(0)
  })

  test('R2-P2 D17 stale=true 即只读；已出票乘客的预售兑现后只能撤回、不能补尾款', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      s.options = [G7311, { ...MU5465, sale_state: 'available', sale_at: undefined }]
      s.trip = ticketedTrip({ intents: [{ intent_id: 'i-ps', order_id: 'O-0007', offer: intentOffer(MU5465), offer_ref: 'of-mu5465', kind: 'presale', state: 'ready',
        passenger_ref: 'psg-1', expires_at: T('09:00', '2026-11-29'), paid_fen: 5000, cancellation_loss_fen: 2000, version: 2 }] })
    })
    const row = card.getByTestId('trip-intent')
    await row.getByRole('button', { name: '去处理 ›' }).click()
    await expect(row.getByRole('button')).toHaveText(['撤回预订'])

    const other = await mockTravel(page, { cards: [CLARIFY_CARD()] })
    other.state.trip = ticketedTrip({ stale: true })
    await say(page, '再看看我的行程')
    const last = page.getByTestId('trip-card').last()
    await expect(last.getByTestId('trip-disconnected')).toBeVisible()
    await expect(last.getByRole('button', { name: '退票或改签' })).toHaveCount(0)
    await expect(last.getByRole('button', { name: '改条件' })).toHaveCount(0)
  })

  test('R2-P2 改条件提交后关掉重开再改：旧提交的结果不关新表单', async ({ page }) => {
    const { card, calls, state } = await openTrip(page)
    const g = gate()
    state.handlers.D14 = async (c) => {
      await g.wait()
      state.trip = { ...state.trip, version: 2, constraints: { ...state.trip.constraints, arrive_by: c.body.arrive_by } }
      return { trip_id: 'T-0001', version: 2, trip_version: 2, constraints: state.trip.constraints }
    }
    await card.getByRole('button', { name: '改条件' }).click()
    const sheet = page.getByTestId('trip-edit-sheet')
    await sheet.locator('input[type="time"]').fill('14:30')
    await sheet.getByRole('button', { name: '按新条件重新比较' }).click()
    await expect.poll(() => named(calls, 'D14').length).toBe(1)
    await closeSheet(page)
    await expect(sheet).toBeHidden()
    await card.getByRole('button', { name: '改条件' }).click()
    await sheet.locator('input[type="time"]').fill('15:00')
    g.open()
    await expect(card.locator('.meta')).toContainText('第 2 版')
    await expect(sheet).toBeVisible()
    await expect(sheet.locator('input[type="time"]')).toHaveValue('15:00')
    expect(named(calls, 'D14')[0].body.arrive_by).toBe('2026-12-01T14:30:00+08:00')
    await expect(card.locator('.cond')).toContainText('到会场截止由你改为 14:30')
  })

  test('R2-P2 重开同一张原单：先发的慢响应不覆盖后读到的出票结果', async ({ page }) => {
    const { card, state } = await openTrip(page, (s) => {
      s.trip = baseTrip({ intents: [{ intent_id: 'i-buy', order_id: 'O-0003', kind: 'buy', state: 'issuing', offer: intentOffer(G7311), offer_ref: 'of-g7311', passenger_ref: 'psg-1', paid_fen: 33800 }],
        orders: [{ ...BUY_ORDER, provider_state: 'issuing' }] })
    })
    const g = gate()
    let n = 0
    let firstDone = false
    state.handlers.H12 = async () => {
      n += 1
      const base = { order_id: 'O-0003', domain: 'travel', operation: 'trip.buy', bank_state: 'paid', amount_fen: 33800, as_of: T('10:32', '2026-11-28'), stale: false }
      if (n === 1) { await g.wait(); firstDone = true; return { ...base, provider_state: 'issuing' } }
      return { ...base, provider_state: 'issued', ticket_ref: 'tk-1' }
    }
    await card.getByRole('button', { name: '查看原单 O-0003 ›' }).click()
    await closeSheet(page)
    const sheet = page.getByTestId('trip-order-sheet')
    await expect(sheet).toBeHidden()
    await card.getByRole('button', { name: '查看原单 O-0003 ›' }).click()
    await expect(sheet).toContainText('出票已出票')
    g.open()
    await expect.poll(() => firstDone).toBe(true)
    await page.waitForTimeout(300)
    await expect(sheet).toContainText('出票已出票')
    await expect(sheet).not.toContainText('tk-1') // 内部票据号不当票号显示
  })

  test('R2-P2 地图未连接时票价超预算的班次写原因、不能选', async ({ page }) => {
    const strip = ({ transfer_fen: _a, transfer_minutes: _b, door_arrival: _c, estimated_total_fen: _d, on_time: _e, ...o }) => o
    const { card } = await openTrip(page, (s) => {
      s.mapAvailable = false
      s.options = [{ ...strip(G7311), eligible: true, reason: '地图未关联，到会场时间与接驳费未知' },
        { ...strip(MU5461), base_fen: 42000, eligible: false, reason: '预计费用超出预算' }]
    })
    const over = card.getByTestId('trip-option').filter({ hasText: 'MU5461' })
    await expect(over).toContainText('预计费用超出预算')
    await expect(over).not.toContainText('选这班')
    await expect(card.getByTestId('trip-option').filter({ hasText: 'G7311' })).toContainText('选这班')
  })

  test('R2-P2 纯函数：改到更便宜的班次写退回；连续改签按上一张票面；改签后退掉新票算行程已取消', () => {
    const cheaper = buildCheckout('trip.change', { quote_ref: 'q', version: 1, old_fen: 35800, new_fen: 33800, fee_fen: 1000, additional_fen: 0, refund_fen: 1000 },
      { ticket: TICKET, newService: adaptOption(G7311) })
    expect(cheaper.amount_fen).toBe(0)
    expect(rowsOf(cheaper)).toMatchObject({ '预计退回': '¥10.00' })
    expect(rowsOf(cheaper)['需补']).toBeUndefined()

    const options = [G7311, G7315].map(adaptOption)
    const tk2 = { ...TICKET, ticket_ref: 'tk-2', order_id: 'O-0009', service_no: 'G7315', offer_ref: 'of-g7315', fare_fen: 35800, state: 'exchanged', aftersale_order_id: 'O-0012' }
    const tk3 = { ...TICKET, ticket_ref: 'tk-3', order_id: 'O-0012', fare_fen: 33800, version: 3 }
    const chain = baseTrip({
      tickets: [{ ...TICKET, state: 'exchanged', aftersale_order_id: 'O-0009' }, tk2, tk3],
      orders: [BUY_ORDER, { order_id: 'O-0009', operation: 'trip.change', bank_state: 'paid', amount_fen: 3000, as_of: AS_OF },
        { order_id: 'O-0012', operation: 'trip.change', bank_state: 'refund_pending', amount_fen: 1000, as_of: AS_OF }],
    })
    const row = adaptTrip(chain, { options }).tickets.find((t) => t.ticket_ref === 'tk-3')
    expect(row).toMatchObject({ amount_fen: 35800, additional_fen: 0, change_refund_fen: 1000 })

    const refundedChain = baseTrip({
      tickets: [{ ...TICKET, state: 'exchanged', aftersale_order_id: 'O-0009' }, { ...tk2, state: 'refunded', aftersale_order_id: 'O-0010' }],
      orders: [BUY_ORDER, { order_id: 'O-0009', operation: 'trip.change', bank_state: 'paid', amount_fen: 3000, as_of: AS_OF },
        { order_id: 'O-0010', operation: 'trip.refund', provider_state: 'refund_accepted', bank_state: 'refund_pending', amount_fen: 34000, as_of: AS_OF }],
    })
    expect(adaptTrip(refundedChain, { options }).stage).toBe('refunded')
  })
})

test.describe('出差 · 到期按剩余秒数（ttl）', () => {
  test('许可和报价按 expires_in_s 判过期：许可到期不报价；售后报价到期重新查询；确认卡带本机截止时刻', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311] })
    state.handlers.H14 = () => ({ status: 'allowed', grant_ref: 'G-1', expires_at: T('23:59', '2030-01-01'), expires_in_s: 0 }) // 演示时钟上还没到，剩余秒数已是 0
    await card.getByTestId('trip-option').click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await agree(sheet)
    await sheet.getByRole('button', { name: '购票 ¥338' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '实名许可已过期，请重新确认' })).toBeVisible()
    expect(named(calls, 'D16')).toHaveLength(0)
    delete state.handlers.H14
    await agree(sheet)
    await sheet.getByRole('button', { name: '购票 ¥338' }).click()
    await waitCheckouts(page, 1)
    const [co] = await checkouts(page)
    expect(co.deadline_ms - Date.now()).toBeGreaterThan(500 * 1000)
  })

  test('售后报价剩余 0 秒：办理时提示已过期并重新查询，不推确认卡', async ({ page }) => {
    const Q = { quote_ref: 'q-rf', version: 1, ticket_version: 1, old_fen: 33800, new_fen: 0, fee_fen: 1800, additional_fen: 0, refund_fen: 32000,
      effective_until: T('23:59', '2030-01-01'), expires_at: T('23:59', '2030-01-01') }
    const { card, calls, state } = await openTrip(page, (s) => { s.trip = ticketedTrip() })
    state.handlers.D20 = () => (named(calls, 'D20').length === 1 ? { ...Q, expires_in_s: 0 } : { ...Q, quote_ref: 'q-rf-2', expires_in_s: 600 })
    await card.getByRole('button', { name: '退票或改签' }).click()
    const sheet = page.getByTestId('trip-aftersale-sheet')
    await sheet.getByTestId('as-refund').click()
    await expect(sheet.getByTestId('as-refund')).toContainText('预计退回¥320')
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '报价已过期，已为你重新查询' })).toBeVisible()
    await expect.poll(() => named(calls, 'D20').length).toBe(2)
    expect(await confirms(page)).toHaveLength(0)
    expect(named(calls, 'H06')).toHaveLength(0)
    await expect(sheet.getByRole('button', { name: '按退票报价办理' })).toBeEnabled()
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await waitConfirms(page, 1)
    expect(named(calls, 'H06').map((c) => c.body.ref)).toEqual(['q-rf-2'])
  })
})

test.describe('出差 · 复审修复（第三轮）', () => {
  test('R3-P1 调低预算后预留的班次不再符合条件：去购票不可用，撤回仍可用', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      s.trip = intentsTrip()
      s.options = INTENT_OPTIONS.map((o) => (o.offer_ref === 'of-g7311' ? { ...o, eligible: false, reason: '预计费用超出预算' } : o))
    })
    const hold = card.getByTestId('trip-intent').nth(3)
    await expect(hold.getByRole('button', { name: '去购票' })).toBeDisabled()
    await expect(hold.getByRole('button', { name: '撤回预留' })).toBeEnabled()
  })

  test('R3-P1 弹层开着时别的卡刷新了候选（版本不变）：弹层按新结论显示，进行中的报价回来也不出确认卡', async ({ page }) => {
    const { card, calls, state } = await openTrip(page, (s) => { s.options = [G7311] })
    const g = gate()
    state.handlers.D16 = async () => { await g.wait(); return quote('buy', G7311) }
    await card.getByTestId('trip-option').click()
    const open = page.locator('[data-testid="trip-quote-sheet"]:visible')
    await agree(open)
    await open.getByRole('button', { name: '购票 ¥338' }).click()
    await expect.poll(() => named(calls, 'D16').length).toBe(1)
    state.options = [{ ...G7311, eligible: false, on_time: false, reason: '预计到会场时间超过截止' }] // 地图恢复后重算：会迟到
    await pushTripCard(page, 'r3-p1c')
    await expect(page.getByTestId('trip-card').first().getByTestId('trip-option')).toContainText('预计到会场时间超过截止')
    g.open()
    await expect(page.locator('.van-toast').filter({ hasText: '这班已不符合当前出差条件，请重新选择' })).toBeVisible()
    expect(await checkouts(page)).toHaveLength(0)
  })

  test('R3-P1 改过日期后重新打开：有款意向按原班次补尾款和撤回；撤回的退款单也读 H12 对账', async ({ page }) => {
    const { card, calls } = await openTrip(page, (s) => {
      s.trip = intentsTrip()
      s.trip.constraints.date = '2026-12-02'
      s.trip.intents[2].state = 'ready'
      s.trip.orders = [{ order_id: 'O-0013', operation: 'trip.withdraw', bank_state: 'refund_pending', amount_fen: 3000, as_of: AS_OF }]
      s.options = [{ ...G7311, offer_ref: 'of-g7311-d2' }] // 新日期下的候选，原班次都不在了
    })
    const ps = card.getByTestId('trip-intent').nth(4)
    await expect(ps).toContainText('已开售，可以补尾款 ¥270 出票')
    await expect(ps.getByRole('button', { name: '撤回预订' })).toBeEnabled()
    await ps.getByRole('button', { name: '补尾款 ¥270' }).click()
    const sheet = page.getByTestId('trip-quote-sheet')
    await expect(sheet.locator('.sheet-title')).toContainText('MU5465 · 12-01')
    await agree(sheet)
    await sheet.locator('.sheet-foot button').click()
    await waitCheckouts(page, 1)
    expect(named(calls, 'D16')[0].body).toMatchObject({ intent: 'balance', presale_order_ref: 'O-0007',
      offer_ref: MU5465.offer_ref, class_ref: MU5465.class_ref })
    expect((await checkouts(page))[0].amount_fen).toBe(27000)
    await expect.poll(() => named(calls, 'H12').map((c) => c.path)).toContain('/api/scene/orders/O-0013')
  })

  test('R3-P2 售后报价后行程被改：办理时按新版本重新查询报价', async ({ page }) => {
    const Q = { quote_ref: 'q-rf', version: 1, ticket_version: 1, old_fen: 33800, new_fen: 0, fee_fen: 1800, additional_fen: 0, refund_fen: 32000, expires_in_s: 600,
      effective_until: T('10:42', '2026-11-28'), expires_at: T('10:42', '2026-11-28') }
    const { card, calls, state } = await openTrip(page, (s) => { s.trip = ticketedTrip() })
    state.handlers.D20 = () => ({ ...Q, quote_ref: `q-rf-v${state.trip.version}`, trip_version: state.trip.version })
    await card.getByRole('button', { name: '退票或改签' }).click()
    const sheet = page.locator('[data-testid="trip-aftersale-sheet"]:visible')
    await sheet.getByTestId('as-refund').click()
    await expect(sheet.getByTestId('as-refund')).toContainText('预计退回¥320')
    state.trip = { ...state.trip, version: 2 }
    await pushTripCard(page, 'r3-p2a')
    await expect(page.getByTestId('trip-card').first().locator('.meta')).toContainText('第 2 版')
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '行程已更新，已为你重新查询报价' })).toBeVisible()
    await expect.poll(() => named(calls, 'D20').length).toBe(2)
    expect(named(calls, 'H06')).toHaveLength(0)
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await waitConfirms(page, 1)
    expect(named(calls, 'H06').map((c) => c.body.ref)).toEqual(['q-rf-v2'])
  })
})

test.describe('出差 · 复审修复（第四轮）', () => {
  test('R4-P2 售后报价比卡上的行程新：先重读行程，再按原报价办理', async ({ page }) => {
    const Q = { quote_ref: 'q-rf', version: 1, ticket_version: 1, old_fen: 33800, new_fen: 0, fee_fen: 1800, additional_fen: 0, refund_fen: 32000, expires_in_s: 600,
      effective_until: T('10:42', '2026-11-28'), expires_at: T('10:42', '2026-11-28') }
    const { card, calls, state } = await openTrip(page, (s) => { s.trip = ticketedTrip() })
    state.trip = { ...state.trip, version: 2 } // 别处已改到第 2 版，这张卡还没重读
    state.handlers.D20 = () => ({ ...Q, trip_version: 2 })
    await card.getByRole('button', { name: '退票或改签' }).click()
    const sheet = page.getByTestId('trip-aftersale-sheet')
    await sheet.getByTestId('as-refund').click()
    await expect(sheet.getByTestId('as-refund')).toContainText('预计退回¥320')
    const d17 = named(calls, 'D17').length
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '行程已更新，已为你刷新，请再确认一次' })).toBeVisible()
    await expect.poll(() => named(calls, 'D17').length).toBeGreaterThan(d17)
    await expect(card.locator('.meta')).toContainText('第 2 版')
    expect(named(calls, 'D20')).toHaveLength(1)
    expect(named(calls, 'H06')).toHaveLength(0)
    await sheet.getByRole('button', { name: '按退票报价办理' }).click()
    await waitConfirms(page, 1)
    expect(named(calls, 'H06').map((c) => c.body.ref)).toEqual(['q-rf'])
  })
})

test.describe('出差 · 复审修复（第五轮）', () => {
  for (const stateAfter of ['refunded', 'exchanged']) {
    test(`售后弹层打开后原票变为 ${stateAfter}：提交时重读原票，行程版本相同也停止办理`, async ({ page }) => {
      const { card, state } = await openTrip(page, (s) => { s.trip = ticketedTrip() })
      state.handlers.D20 = () => ({ quote_ref: 'q-original', version: 1, ticket_version: 1, trip_version: 1,
        old_fen: 33800, fee_fen: 1800, refund_fen: 32000, expires_in_s: 600, expires_at: T('10:42') })
      await card.getByRole('button', { name: '退票或改签' }).click()
      const sheet = page.getByTestId('trip-aftersale-sheet')
      await sheet.getByTestId('as-refund').click()
      await expect(sheet.getByTestId('as-refund')).toContainText('预计退回¥320')
      state.trip = ticketedTrip({ tickets: [{ ...TICKET, version: 2, state: stateAfter }] })
      await sheet.getByRole('button', { name: '按退票报价办理' }).click()
      await expect(sheet).toBeHidden()
      expect(await checkouts(page)).toHaveLength(0)
    })
  }

  test('R5-P2 补尾款出的票：银行实扣 = 尾款 + 原预订单订金', () => {
    const options = [MU5465].map(adaptOption)
    const t = adaptTrip(baseTrip({
      tickets: [{ ...TICKET, offer_ref: 'of-mu5465', service_no: 'MU5465', order_id: 'O-0014', fare_fen: 32000 }],
      orders: [{ order_id: 'O-0007', operation: 'trip.deposit', bank_state: 'paid', amount_fen: 5000, as_of: AS_OF },
        { order_id: 'O-0014', operation: 'trip.balance', parent_order_id: 'O-0007', bank_state: 'paid', amount_fen: 27000, as_of: AS_OF }],
    }), { options })
    expect(t.tickets[0]).toMatchObject({ amount_fen: 32000, fare_fen: 32000 })
  })
})

// 行程卡最多 4 班 + 全部行程页：5 班高铁、3 班航班，截止 14:00
const many = (base, no, dep, door, over = {}) => ({
  ...base, offer_ref: `of-${no.toLowerCase()}`, service_no: no, depart_at: T(dep), arrive_at: T(door), door_arrival: T(door),
  eligible: true, on_time: true, reason: '', sale_state: 'available', ...over,
})
const LATE = { eligible: false, on_time: false, reason: '预计到会场时间超过截止' }
const MANY_RAIL = [
  many(G7311, 'G7301', '07:00', '09:30'),
  many(G7311, 'G7303', '08:00', '10:30'),
  many(G7311, 'G7305', '09:00', '11:30', { sale_state: 'sold_out', wait_supported: true }),
  many(G7311, 'G7307', '10:00', '12:30'),
  many(G7311, 'G7309', '11:00', '15:30', LATE),
]
const MANY_AIR = [
  many(MU5461, 'MU5101', '08:30', '11:00'),
  many(MU5461, 'MU5103', '12:30', '15:10', { ...LATE, estimated_total_fen: 30000 }),
  many(MU5461, 'MU5105', '13:30', '16:00', LATE),
]
const rowsNo = (loc) => loc.getByTestId('trip-option').locator('.no')

test.describe('出差 · 行程卡最多 4 班与全部行程页', () => {
  test('卡里只放排序后的前 4 班，查看全部打开全部行程页；三种排序（总价按预计总价）；点一班关掉本页走选票弹层', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.options = [...MANY_RAIL, ...MANY_AIR] })
    await expect(rowsNo(card)).toHaveText(['G7301', 'G7303', 'MU5101', 'G7305'])
    await expect(card.getByTestId('trip-options').locator('.sec-t b')).toHaveText('高铁和航班 · 前 4 班')
    const more = card.getByTestId('trip-options-more')
    await expect(more).toHaveText('查看全部 8 个行程')
    await more.click()
    const sheet = page.getByTestId('trip-all-sheet')
    await expect(sheet).toBeVisible()
    await expect(sheet.locator('.tt')).toHaveText('全部行程 · 上海 → 杭州')
    await expect(sheet.locator('.cd')).toHaveText('12-01 周二 · 14:00 前到会场 · 预算 ¥380')
    await expect(sheet.getByRole('radio')).toHaveText(['全部 8', '高铁 5', '航班 3'])
    await expect(sheet.getByRole('radio', { name: '全部 8' })).toHaveAttribute('aria-checked', 'true')
    await expect(sheet.getByTestId('trip-all-count')).toHaveText('符合条件 8 班')
    await expect(rowsNo(sheet)).toHaveText(['G7301', 'G7303', 'MU5101', 'G7305', 'G7307', 'MU5103', 'G7309', 'MU5105'])
    await sheet.getByRole('button', { name: '到会场最早' }).click()
    await expect(page.locator('.van-action-sheet__item')).toHaveText(['到会场最早', '总价最低', '出发最早'])
    await page.getByRole('button', { name: '总价最低' }).click()
    // 按预计总价（票价加接驳）：MU5103 预计 ¥300 最低；高铁预计 ¥350 在航班预计 ¥365 前面
    await expect(rowsNo(sheet)).toHaveText(['MU5103', 'G7301', 'G7303', 'G7305', 'G7307', 'G7309', 'MU5101', 'MU5105'])
    await sheet.getByRole('button', { name: '总价最低' }).click()
    await page.getByRole('button', { name: '出发最早' }).click()
    await expect(rowsNo(sheet)).toHaveText(['G7301', 'G7303', 'MU5101', 'G7305', 'G7307', 'G7309', 'MU5103', 'MU5105'])
    await sheet.getByTestId('trip-option').filter({ hasText: 'G7307' }).click()
    await expect(sheet).toBeHidden()
    await expect(page.getByTestId('trip-quote-sheet')).toContainText('G7307')
  })

  test('行程只要高铁（constraints.mode=rail）：初始选高铁，航班 0 班不能选', async ({ page }) => {
    const { card } = await openTrip(page, (s) => {
      s.trip = baseTrip({ constraints: { ...baseTrip().constraints, mode: 'rail' } })
      s.options = MANY_RAIL
    })
    await expect(card.getByTestId('trip-options').locator('.sec-t b')).toHaveText('高铁 · 前 4 班')
    await card.getByTestId('trip-options-more').click()
    const sheet = page.getByTestId('trip-all-sheet')
    await expect(sheet.getByRole('radio', { name: '高铁 5' })).toHaveAttribute('aria-checked', 'true')
    await expect(sheet.getByRole('radio', { name: '航班 0' })).toBeDisabled()
    await expect(sheet.getByTestId('trip-all-count')).toHaveText('符合条件 5 班')
    await sheet.getByRole('button', { name: '返回对话' }).click()
    await expect(sheet).toBeHidden()
  })

  test('筛选：按时到会场、有票、上午出发可叠加；上午和下午都选等于都要', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.options = [...MANY_RAIL, ...MANY_AIR] })
    await card.getByTestId('trip-options-more').click()
    const sheet = page.getByTestId('trip-all-sheet')
    const count = sheet.getByTestId('trip-all-count')
    await sheet.getByRole('button', { name: '按时到会场', exact: true }).click()
    await expect(sheet.getByRole('button', { name: '按时到会场', exact: true })).toHaveAttribute('aria-pressed', 'true')
    await expect(count).toHaveText('符合条件 5 班')
    await sheet.getByRole('button', { name: '有票', exact: true }).click()
    await expect(rowsNo(sheet)).toHaveText(['G7301', 'G7303', 'MU5101', 'G7307'])
    await sheet.getByRole('button', { name: '按时到会场', exact: true }).click()
    await sheet.getByRole('button', { name: '下午出发', exact: true }).click()
    await expect(rowsNo(sheet)).toHaveText(['MU5103', 'MU5105'])
    await sheet.getByRole('button', { name: '上午出发', exact: true }).click()
    await expect(count).toHaveText('符合条件 7 班')
    await sheet.getByRole('radio', { name: '高铁 5' }).click()
    await expect(count).toHaveText('符合条件 4 班')
  })

  test('筛选后为空：说明原因，清除筛选后回到当前方式的全部班次', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.options = [...MANY_RAIL, ...MANY_AIR] })
    await card.getByTestId('trip-options-more').click()
    const sheet = page.getByTestId('trip-all-sheet')
    await sheet.getByRole('radio', { name: '航班 3' }).click()
    await sheet.getByRole('button', { name: '按时到会场', exact: true }).click()
    await sheet.getByRole('button', { name: '下午出发', exact: true }).click()
    const empty = sheet.getByTestId('trip-all-empty')
    await expect(empty).toContainText('没有符合这些条件的行程')
    await expect(empty).toContainText('下午出发的航班都赶不上 14:00 到会场。')
    await expect(sheet.getByTestId('trip-option')).toHaveCount(0)
    await empty.getByRole('button', { name: '清除筛选' }).click()
    await expect(sheet.getByTestId('trip-all-count')).toHaveText('符合条件 3 班')
    await expect(sheet.getByRole('button', { name: '下午出发', exact: true })).toHaveAttribute('aria-pressed', 'false')
  })

  // 审查修复：按时到会场看 on_time（不管预算），有票只认 available，到会场最早不先排可选的
  const REVIEW = [
    many(G7311, 'G7301', '07:00', '09:30'),
    many(MU5461, 'MU5107', '07:30', '09:00', { eligible: false, reason: '预计费用超出预算', estimated_total_fen: 45000 }),
    many(G7311, 'G7305', '09:00', '11:30', { sale_state: 'not_on_sale', sale_at: T('10:00', '2026-11-29') }),
    many(G7311, 'G7307', '10:00', '12:30', { sale_state: 'departed', eligible: false, reason: '已出发' }),
    many(G7311, 'G7309', '11:00', '12:00'),
    many(MU5461, 'MU5103', '12:30', '15:10', LATE),
  ]

  test('到会场最早只按到会场时间排；按时到会场保留超预算但能按时到的；有票排除未开售和已出发；取消上午出发后回到全部', async ({ page }) => {
    const { card } = await openTrip(page, (s) => { s.options = REVIEW })
    await expect(rowsNo(card)).toHaveText(['G7301', 'G7305', 'G7309', 'MU5107']) // 卡片预览仍先排可选的
    await card.getByTestId('trip-options-more').click()
    const sheet = page.getByTestId('trip-all-sheet')
    await expect(rowsNo(sheet)).toHaveText(['MU5107', 'G7301', 'G7305', 'G7309', 'G7307', 'MU5103'])
    await sheet.getByRole('button', { name: '按时到会场', exact: true }).click()
    await expect(rowsNo(sheet)).toHaveText(['MU5107', 'G7301', 'G7305', 'G7309', 'G7307'])
    await sheet.getByRole('button', { name: '有票', exact: true }).click()
    await expect(rowsNo(sheet)).toHaveText(['MU5107', 'G7301', 'G7309'])
    await sheet.getByRole('button', { name: '按时到会场', exact: true }).click()
    await sheet.getByRole('button', { name: '有票', exact: true }).click()
    const am = sheet.getByRole('button', { name: '上午出发', exact: true })
    await am.click()
    await expect(sheet.getByTestId('trip-all-count')).toHaveText('符合条件 5 班')
    await am.click()
    await expect(am).toHaveAttribute('aria-pressed', 'false')
    await expect(sheet.getByRole('button', { name: '下午出发', exact: true })).toHaveAttribute('aria-pressed', 'false')
    await expect(sheet.getByTestId('trip-all-count')).toHaveText('符合条件 6 班')
  })

  test('地图未连接：到会场最早按到站时间排，按时到会场排除没有到会场估计的班次', async ({ page }) => {
    const bare = ({ door_arrival, on_time, transfer_fen, transfer_minutes, estimated_total_fen, ...o }) => o
    const opts = [['G7301', '07:00', '11:00'], ['G7303', '08:00', '09:30'], ['G7305', '09:00', '12:00'], ['G7307', '10:00', '12:30'], ['G7309', '11:00', '13:00']]
      .map(([no, dep, arr]) => bare(many(G7311, no, dep, arr)))
    const { card } = await openTrip(page, (s) => { s.options = opts; s.mapAvailable = false })
    await card.getByTestId('trip-options-more').click()
    const sheet = page.getByTestId('trip-all-sheet')
    await expect(rowsNo(sheet)).toHaveText(['G7303', 'G7301', 'G7305', 'G7307', 'G7309'])
    await sheet.getByRole('button', { name: '按时到会场', exact: true }).click()
    await expect(sheet.getByTestId('trip-all-empty')).toContainText('换个条件试试。')
  })

  // 消息快照里 mode=rail；行程数据（D17）里的 mode 才是现在的条件
  const RAIL_SNAP = () => {
    const c = CLARIFY_CARD()
    return { ...c, scene_data: { ...c.scene_data, constraints: { ...c.scene_data.constraints, mode: 'rail' } } }
  }
  async function openAllWith(page, trip) {
    const mock = await mockTravel(page, { cards: [RAIL_SNAP()] })
    mock.state.trip = trip
    mock.state.options = [...MANY_RAIL, ...MANY_AIR]
    await say(page, ASK)
    const card = page.getByTestId('trip-card').last()
    await card.getByTestId('trip-options-more').click()
    return page.getByTestId('trip-all-sheet')
  }

  test('方式分段：行程上 mode 明确为 null 时选全部，不退回消息快照里的 rail', async ({ page }) => {
    const sheet = await openAllWith(page, baseTrip({ constraints: { ...baseTrip().constraints, mode: null } }))
    await expect(sheet.getByRole('radio', { name: '全部 8' })).toHaveAttribute('aria-checked', 'true')
  })

  test('方式分段：行程数据里没有 mode 字段时才用消息快照里的 mode', async ({ page }) => {
    const sheet = await openAllWith(page, baseTrip()) // 旧后端：constraints 里没有 mode
    await expect(sheet.getByRole('radio', { name: '高铁 5' })).toHaveAttribute('aria-checked', 'true')
  })
})
