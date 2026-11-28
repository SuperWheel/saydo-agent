// REQ-0007 午休点外卖、普通网购、生活订单卡（前端任务 6.1–6.3）。
// 后端 D01–D05、D21、H06、H12–H14 还没实现，聊天回卡和这些接口都用 page.route 模拟；人脸页、重置数据走真实测试后端。
import { cards, expect, say, test } from './helpers.js'

const json = (route, body, status = 200) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
const fail = (route, status, detail) => json(route, { detail }, status)
const T = (hhmm) => `2026-11-28T${hhmm}:00+08:00`
const soon = (s = 300) => new Date(Date.now() + s * 1000).toISOString()
// 手动放行的慢接口：open() 之前请求一直挂着
const deferred = () => { let open; const p = new Promise((r) => { open = r }); return { p, open } }

// 记下每个接口收到的请求体（GET 记查询串）
function recorder(page) {
  const calls = {}
  page.on('request', (r) => {
    const u = new URL(r.url())
    if (!u.pathname.startsWith('/api/scene/')) return
    const key = `${r.method()} ${u.pathname}`
    ;(calls[key] ||= []).push(r.method() === 'GET' ? Object.fromEntries(u.searchParams) : r.postDataJSON())
  })
  return (method, path) => calls[`${method} ${path}`] || []
}

async function mockChat(page, cardList, text = '好的') {
  await page.route('**/api/chat', (route) => json(route, {
    session_id: 's-food-shop', trace_id: 't-food-shop', reply: { text, source: 'rule', workflow: true, elapsed_ms: 5 }, cards: cardList,
  }))
}

const confirmCard = (n, extra = {}) => ({
  type: 'confirm', action_id: `act-${n}`, digest: `digest${n}abcdef1234`, level: 'YELLOW', level_label: '需要确认',
  reasons: ['后端给出的风险理由'], expires_in_s: 300, ...extra,
})

// ---------- 外卖 ----------
const FOOD_CARD = { type: 'food_scene', area_ref: 'area-1', area_label: '科技园 A 座 ***', budget_fen: 4000, lead_min: 10,
  deliver_before: T('12:30'), deadline_source: 'user' }
const CHICKEN = { item_ref: 'f1', store_ref: 's-a', name: '鸡肉饭', store_label: '门店 A', food_fen: 3100, delivery_fen: 500,
  eta_window: { earliest: T('12:18'), latest: T('12:26') },
  specs: [{ spec_ref: 'sp-reg', label: '常规', extra_fen: 0 }, { spec_ref: 'sp-big', label: '大份', extra_fen: 300 }, { spec_ref: 'sp-less', label: '少饭', extra_fen: 0 }] }
const VEG = { item_ref: 'f2', store_ref: 's-b', name: '蔬菜饭', store_label: '门店 B', food_fen: 2800, delivery_fen: 400,
  eta_window: { earliest: T('12:20'), latest: T('12:29') }, specs: [{ spec_ref: 'sp-reg', label: '常规', extra_fen: 0 }] }
const NOODLE = { item_ref: 'f3', store_ref: 's-c', name: '面套餐', store_label: '门店 C', food_fen: 2800, delivery_fen: 400,
  eta_window: { earliest: T('12:28'), latest: T('12:35') }, specs: [] }
const ADDRS = { items: [{ ref: 'addr-1', masked_label: '科技园 A 座 ***', verified: true }, { ref: 'addr-2', masked_label: '滨江花园 *** 栋', verified: true }] }

// 按 deliver_before 返回不同候选：12:30 → 两份可选、一份超时；更早 → 全部超时
async function mockFood(page, { d03, hold = {} } = {}) {
  let d02 = 0
  await page.route('**/api/scene/food/options', (route) => {
    d02 += 1
    const body = route.request().postDataJSON()
    if (body.deliver_before < T('12:30')) return json(route, { eligible: [], excluded: [CHICKEN, VEG, NOODLE] })
    if (d02 > 1 && d03 === 'stock') return json(route, { eligible: [VEG], excluded: [NOODLE] })
    return json(route, { eligible: [CHICKEN, VEG], excluded: [NOODLE] })
  })
  await page.route(/\/api\/scene\/profile-refs\?/, (route) => json(route, ADDRS))
  await page.route('**/api/scene/disclosures', async (route) => {
    await hold.h14
    const b = route.request().postDataJSON()
    return json(route, b.allow ? { grant_ref: `grant-${b.recipient}`, expires_at: soon(900) } : { withheld: true })
  })
  await page.route('**/api/scene/food/quotes', async (route) => (await hold.d03, d03 === 'stock'
    ? fail(route, 409, { code: 'stock_changed', recoverable: true })
    : json(route, { quote_ref: 'q-food-1', version: 1, base_fen: 3100, fees_fen: 500, total_fen: 3600, expires_at: soon(),
      terms: '', store_ref: 's-a', delivery_window: { earliest: T('12:18'), latest: T('12:26') } })))
  await page.route('**/api/scene/funding-sources?*', (route) => json(route, { sources: [{ source_ref: 'src-debit', type: 'debit', masked_label: '借记卡 尾号 6411', available_fen: 1000000, eligible: true }], default_ref: 'src-debit' }))
  await page.route('**/api/scene/proposals', (route) => json(route, {
    action_id: 'act-1', digest: 'digest1abcdef1234', trace_id: 't-1',
    card: confirmCard(1, { title: '外卖下单', amount: '36.00', amount_capital: '人民币叁拾陆元整', rows: [['收款方', '门店 A']] }),
  }))
}

test.describe('午休点外卖', () => {
  test('A06 ¥40、12:30 截止：两份可选带推荐标签，晚到的列在「超出截止的餐品」不可选；只浏览不生成提议', async ({ page }) => {
    const calls = recorder(page)
    await mockFood(page)
    await mockChat(page, [FOOD_CARD])
    await say(page, '我 12:40 开会，午饭 40 元以内，想提前 10 分钟收到')
    const card = cards(page, 'food-scene-card')
    await expect(card.getByTestId('food-badge')).toHaveText('可选 2 份')
    await expect(card.getByTestId('food-constraints')).toContainText('¥40 以内（含配送费）')
    await expect(card.getByTestId('food-deadline')).toHaveText('12:30')
    await expect(card).toContainText('可以在 12:30 前送到')
    expect(calls('GET', '/api/scene/calendar/events')).toHaveLength(0) // 卡片已带截止，不读日历
    expect(calls('POST', '/api/scene/food/options')[0]).toEqual({ area_ref: 'area-1', budget_fen: 4000, deliver_before: T('12:30') })

    const ok = card.getByTestId('food-option')
    await expect(ok).toHaveCount(2)
    await expect(ok.nth(0)).toContainText('鸡肉饭')
    await expect(ok.nth(0)).toContainText('¥36')
    await expect(ok.nth(0)).toContainText('较早送达')
    await expect(ok.nth(0)).toContainText('最晚 12:26 送达')
    await expect(ok.nth(0)).toContainText('门店 A · 含配送费 ¥5')
    await expect(ok.nth(1)).toContainText('蔬菜饭')
    await expect(ok.nth(1)).toContainText('¥32')
    await expect(ok.nth(1)).toContainText('价格较低')
    await expect(ok.nth(1)).toContainText('最晚 12:29 送达')

    await expect(card).toContainText('超出截止的餐品')
    const late = card.getByTestId('food-excluded')
    await expect(late).toHaveCount(1)
    await expect(late).toContainText('面套餐')
    await expect(late).toContainText('¥32')
    await expect(late).toContainText('最晚 12:35 送达，晚于 12:30 截止')
    await expect(late).toHaveAttribute('aria-disabled', 'true')
    await late.click({ force: true }) // aria-disabled 的按钮 Playwright 视为不可点，强点确认没有反应
    await expect(card.getByTestId('food-pick')).toHaveCount(0)

    // 展开再看规格，仍然不请求地址和提议
    await ok.nth(0).getByRole('button', { name: /^鸡肉饭/ }).click()
    await expect(card.getByTestId('food-pick')).toContainText('大份 +¥3')
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0)
    expect(calls('GET', '/api/scene/profile-refs')).toHaveLength(0)
  })

  test('截止来源：没有会议时间读日历推出 12:30；改成提前 20 分钟后重查，原可选项移到超出截止', async ({ page }) => {
    const calls = recorder(page)
    await mockFood(page)
    await page.route(/\/api\/scene\/calendar\/events\?/, (route) => json(route, {
      items: [{ event_ref: 'ev-1', start_at: T('12:40'), end_at: T('13:30'), version: 1 }] }))
    await mockChat(page, [{ ...FOOD_CARD, deliver_before: undefined, deadline_source: null }])
    await say(page, '我中午开会，帮我点个午饭，40 元以内')
    const card = cards(page, 'food-scene-card')
    await expect(card.getByTestId('food-deadline')).toHaveText('12:30')
    await expect(card).toContainText('12:40 的会议提前 10 分钟收餐，会议时间来自日历。')
    expect(calls('GET', '/api/scene/calendar/events')[0]).toMatchObject({ purpose: 'meal' })
    expect(calls('POST', '/api/scene/food/options')[0].deliver_before).toBe(T('12:30'))
    await expect(card.getByTestId('food-option')).toHaveCount(2)

    await card.getByRole('button', { name: '修改' }).click()
    const sheet = page.getByTestId('constraint-sheet')
    await expect(sheet.getByTestId('meeting-input')).toHaveValue('12:40')
    await sheet.getByRole('button', { name: '多提前 5 分钟' }).click()
    await sheet.getByRole('button', { name: '多提前 5 分钟' }).click()
    await expect(sheet.getByTestId('lead-value')).toHaveText('20')
    await sheet.getByRole('button', { name: '按新条件重新推荐' }).click()

    await expect(card.getByTestId('food-deadline')).toHaveText('12:20')
    await expect.poll(() => calls('POST', '/api/scene/food/options').length).toBe(2)
    expect(calls('POST', '/api/scene/food/options')[1].deliver_before).toBe(T('12:20'))
    await expect(card.getByTestId('food-option')).toHaveCount(0)
    await expect(card.getByTestId('food-empty')).toContainText('40 元以内没有能在 12:20 前送到的餐品')
    await expect(card.getByTestId('food-excluded').filter({ hasText: '鸡肉饭' })).toContainText('最晚 12:26 送达，晚于 12:20 截止')
    await expect(card.getByTestId('food-badge')).toHaveText('可选 0 份')
  })

  test('日历未连接：先显示「未填写」，填写 12:30 后才查外卖', async ({ page }) => {
    const calls = recorder(page)
    await mockFood(page)
    await page.route(/\/api\/scene\/calendar\/events\?/, (route) => fail(route, 409, { code: 'module_disconnected', message: '日历未连接', recoverable: true }))
    await mockChat(page, [{ ...FOOD_CARD, deliver_before: undefined, deadline_source: null }])
    await say(page, '帮我点个午饭，40 元以内')
    const card = cards(page, 'food-scene-card')
    await expect(card.getByTestId('food-deadline')).toHaveText('未填写')
    await expect(card).toContainText('日历服务暂不可用，请填写收餐截止时间。')
    await expect(card.getByTestId('food-badge')).toHaveText('待填截止')
    expect(calls('POST', '/api/scene/food/options')).toHaveLength(0)

    await card.getByRole('button', { name: '填写截止时间' }).click()
    const sheet = page.getByTestId('constraint-sheet')
    await expect(sheet.getByTestId('meeting-input')).toHaveCount(0) // 只有收餐截止和预算
    await expect(sheet.getByRole('button', { name: '按新条件重新推荐' })).toBeDisabled()
    await sheet.getByTestId('deadline-input').fill('12:30')
    await sheet.getByRole('button', { name: '按新条件重新推荐' }).click()
    await expect(card.getByTestId('food-deadline')).toHaveText('12:30')
    await expect(card).toContainText('收餐截止是你填写的时间。')
    await expect(card.getByTestId('food-option')).toHaveCount(2)
    const sent = calls('POST', '/api/scene/food/options')
    expect(sent).toHaveLength(1)
    expect(sent[0].deliver_before).toMatch(/T12:30:00\+08:00$/)
  })

  test('选鸡肉饭 → 规格份数 → 分享地址 → 本单报价 ¥36 → 去确认推付款卡 → 生成确认卡', async ({ page }) => {
    const calls = recorder(page)
    const h14 = deferred()
    const d03 = deferred()
    await mockFood(page, { hold: { h14: h14.p, d03: d03.p } })
    await mockChat(page, [FOOD_CARD])
    await say(page, '我 12:40 开会，午饭 40 元以内，想提前 10 分钟收到')
    const card = cards(page, 'food-scene-card')
    await card.getByRole('button', { name: /^鸡肉饭，含配送费 36 元/ }).click()
    const pick = card.getByTestId('food-pick')
    await expect(pick.getByRole('radio', { name: '常规' })).toHaveAttribute('aria-checked', 'true')
    await pick.getByRole('button', { name: '增加一份' }).click()
    await expect(pick.getByTestId('food-qty')).toHaveText('2')
    await pick.getByRole('button', { name: '减少一份' }).click()
    await pick.getByRole('button', { name: '核对价格' }).click()

    const sheet = page.getByTestId('address-sheet')
    await expect(sheet).toContainText('分享送餐地址')
    await expect(sheet).toContainText('言行会把你选的地址分享给 门店 A，只用于这一单的配送。')
    await expect(sheet.getByTestId('address-option')).toHaveCount(2)
    await expect(sheet.getByRole('radio', { name: /科技园 A 座/ })).toHaveAttribute('aria-checked', 'true')
    expect(calls('POST', '/api/scene/food/quotes')).toHaveLength(0)
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()
    // H14 还没返回：地址单选和关闭按钮都不可用
    await expect(sheet.getByTestId('address-option').first()).toBeDisabled()
    await expect(sheet.getByTestId('address-option').nth(1)).toBeDisabled()
    await expect(page.locator('.van-popup', { has: sheet }).locator('.van-popup__close-icon')).toHaveCount(0)
    h14.open()
    // D03 还没返回：规格、份数不可改
    await expect.poll(() => calls('POST', '/api/scene/food/quotes').length).toBe(1)
    await expect(pick.getByRole('radio', { name: '大份 +¥3' })).toBeDisabled()
    await expect(pick.getByRole('button', { name: '增加一份' })).toBeDisabled()
    d03.open()

    const quote = card.getByTestId('food-quote')
    await expect(quote).toContainText('鸡肉饭 · 常规 × 1')
    await expect(quote).toContainText('12:18–12:26，早于 12:30 截止')
    await expect(quote).toContainText('¥31')
    await expect(quote).toContainText('¥36')
    await expect(card).toContainText(/报价在 [45]:\d\d 内有效/)
    expect(calls('POST', '/api/scene/disclosures')[0]).toMatchObject({ recipient: 's-a', subject_ref: 'addr-1', allow: true })
    expect(calls('POST', '/api/scene/food/quotes')[0]).toEqual({ item_ref: 'f1', spec: 'sp-reg', quantity: 1, address_ref: 'addr-1',
      grant_ref: 'grant-s-a', deliver_before: T('12:30') })

    await card.getByRole('button', { name: '去确认' }).click()
    await expect(card.getByTestId('checkout-note')).toContainText('已生成 ¥36 的付款卡，请在下方确认并核身。')
    await expect(card.getByTestId('food-badge')).toHaveText('已选鸡肉饭')
    const checkout = cards(page, 'scene-checkout-card')
    await expect(checkout).toContainText('外卖下单')
    await expect(checkout).toContainText('¥36')
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0) // 场景卡自己不生成提议
    await checkout.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toContainText('¥36.00')
    const p = calls('POST', '/api/scene/proposals')
    expect(p).toHaveLength(1)
    expect(p[0]).toMatchObject({ operation: 'food.buy', ref: 'q-food-1', ref_version: 1, session_id: null, grant_ref: 'grant-s-a', source_ref: 'src-debit' })
    expect(p[0].request_id).toBeTruthy()
  })

  test('A07 核价时鸡肉饭售罄：回到候选、黄色说明、重新查询，零提议', async ({ page }) => {
    const calls = recorder(page)
    await mockFood(page, { d03: 'stock' })
    await mockChat(page, [FOOD_CARD])
    await say(page, '我 12:40 开会，午饭 40 元以内，想提前 10 分钟收到')
    const card = cards(page, 'food-scene-card')
    await card.getByRole('button', { name: /^鸡肉饭/ }).click()
    await card.getByRole('button', { name: '核对价格' }).click()
    await page.getByTestId('address-sheet').getByRole('button', { name: '允许分享并核价' }).click()

    await expect(card.getByTestId('change-note')).toHaveText('鸡肉饭刚刚售罄，旧报价已作废，没有扣款。已重新查询，请重新选择。')
    await expect(card.getByTestId('food-pick')).toHaveCount(0)
    await expect(card.getByTestId('food-option')).toHaveCount(1)
    await expect(card.getByTestId('food-option')).toContainText('蔬菜饭')
    await expect(card.getByTestId('food-badge')).toHaveText('可选 1 份')
    expect(calls('POST', '/api/scene/food/options')).toHaveLength(2)
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0)
    await expect(cards(page, 'scene-checkout-card')).toHaveCount(0)
  })

  test('A05 不分享地址：记一笔拒绝，这份餐不能下单，不核价', async ({ page }) => {
    const calls = recorder(page)
    await mockFood(page)
    await mockChat(page, [FOOD_CARD])
    await say(page, '我 12:40 开会，午饭 40 元以内，想提前 10 分钟收到')
    const card = cards(page, 'food-scene-card')
    await card.getByRole('button', { name: /^鸡肉饭/ }).click()
    await card.getByRole('button', { name: '核对价格' }).click()
    await page.getByTestId('address-sheet').getByRole('button', { name: '不分享' }).click()

    await expect(card.getByTestId('withheld-note')).toContainText('你没有同意向 门店 A 分享地址，这份餐不能下单。候选仍可查看。')
    const d = calls('POST', '/api/scene/disclosures')
    expect(d).toHaveLength(1)
    expect(d[0]).toMatchObject({ recipient: 's-a', allow: false })
    expect(d[0]).not.toHaveProperty('subject_ref')
    expect(JSON.stringify(d[0])).not.toContain('addr-')
    expect(calls('POST', '/api/scene/food/quotes')).toHaveLength(0)
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0)
    await card.getByRole('button', { name: '重新选择' }).click()
    await expect(card.getByTestId('food-option')).toHaveCount(2)
  })
})

// ---------- 网购 ----------
const SHOP_CARD = { type: 'shop_scene', category: 'sneakers', category_label: '运动鞋', max_fen: 35000, preference: 'walking', preference_label: '日常步行' }
const sizes = (out = []) => ['39', '40', '41', '42', '43', '44'].map((size) => ({ size, in_stock: !out.includes(size) }))
const S303 = { sku: 'S303', merchant_ref: 'm-a', merchant_label: '商户 A', name: 'S303 透气健步鞋', price_fen: 26900,
  attributes: ['透气网面', '软底', '轻量'], sizes: sizes(['41']), lead_days: 2, reason: '更适合日常步行' }
const S301 = { sku: 'S301', merchant_ref: 'm-b', merchant_label: '商户 B', name: 'S301 轻跑运动鞋', price_fen: 32900,
  attributes: ['网面', '缓震中底'], sizes: sizes(), lead_days: 2, reason: '适合轻量跑步，也能日常穿' }

async function mockShop(page, { d05 } = {}) {
  await page.route(/\/api\/scene\/shop\/items\?/, (route) => json(route, { items: [S303, S301] }))
  await page.route(/\/api\/scene\/profile-refs\?/, (route) => json(route, ADDRS))
  await page.route('**/api/scene/disclosures', (route) => {
    const b = route.request().postDataJSON()
    return json(route, b.allow ? { grant_ref: `grant-${b.recipient}`, expires_at: soon(900) } : { withheld: true })
  })
  await page.route('**/api/scene/shop/quotes', (route) => {
    const b = route.request().postDataJSON()
    if (d05 === 'stock') return fail(route, 409, { code: 'stock_changed', recoverable: true })
    const price = b.sku === 'S303' ? 26900 : 32900
    return json(route, { quote_ref: `q-shop-${b.sku}`, version: 1, base_fen: price, fees_fen: 0, total_fen: price, expires_at: soon(600),
      terms: '', sku: b.sku, size: b.size, quantity: b.quantity, shipping_fen: 0, stock_version: 3,
      delivery_window: { earliest: '2026-11-30T09:00:00+08:00', latest: '2026-12-01T21:00:00+08:00' },
      return_terms: '签收后 7 天内可申请退货，商品需未穿着。' })
  })
  await page.route('**/api/scene/funding-sources?*', (route) => json(route, { sources: [{ source_ref: 'src-debit', type: 'debit', masked_label: '借记卡 尾号 6411', available_fen: 1000000, eligible: true }], default_ref: 'src-debit' }))
  let n = 0
  await page.route('**/api/scene/proposals', (route) => {
    n += 1
    const b = route.request().postDataJSON()
    const amount = b.ref === 'q-shop-S303' ? '269.00' : '329.00'
    return json(route, { action_id: `act-${n}`, digest: `digest${n}abcdef1234`, trace_id: `t-${n}`,
      card: confirmCard(n, { title: '网购下单', amount, amount_capital: '', rows: [['商品', b.ref]],
        ...(n > 1 ? { void_action_ids: ['act-1'], void_reason: '你已换成另一款，这张确认卡作废，没有发生资金变动。' } : {}) }) })
  })
}

test.describe('普通网购', () => {
  test('A08 S303 ¥269 选 42 码核价 → 付款卡；换一款 S301 要重新分享地址 → 新付款卡 ¥329，旧确认卡作废', async ({ page }) => {
    const calls = recorder(page)
    await mockShop(page)
    await mockChat(page, [SHOP_CARD])
    await say(page, '帮我网购一双 350 元以内、适合平时走路的运动鞋')
    const card = cards(page, 'shop-scene-card')
    await expect(card).toContainText('运动鞋候选 · 2 款')
    await expect(card.getByTestId('shop-badge')).toHaveText('¥350 以内')
    expect(calls('GET', '/api/scene/shop/items')[0]).toEqual({ category: 'sneakers', max_fen: '35000', preference: 'walking' })
    const opts = card.getByTestId('shop-option')
    await expect(opts.nth(0)).toContainText('S303 透气健步鞋')
    await expect(opts.nth(0)).toContainText('¥269')
    await expect(opts.nth(0)).toContainText('推荐')
    await expect(opts.nth(0)).toContainText('透气网面 · 软底 · 轻量')
    await expect(opts.nth(0)).toContainText('预计 2 天送达 · 运费以核价为准')
    await expect(opts.nth(1)).toContainText('¥329')
    await expect(opts.nth(1)).not.toContainText('推荐')

    await opts.nth(0).getByRole('button', { name: /^S303/ }).click()
    const pick = card.getByTestId('shop-pick')
    await expect(pick.getByRole('radio', { name: '41 码已售罄' })).toBeDisabled()
    const go = pick.getByRole('button', { name: '填写收货地址并核价' })
    await expect(go).toBeDisabled()
    await expect(pick).toContainText('请先选尺码')
    await pick.getByRole('radio', { name: '42 码', exact: true }).click()
    await expect(go).toBeEnabled()
    await expect(pick).not.toContainText('请先选尺码')
    expect(calls('GET', '/api/scene/profile-refs')).toHaveLength(0) // 浏览、选尺码不请求地址
    expect(calls('POST', '/api/scene/disclosures')).toHaveLength(0)

    await go.click()
    const sheet = page.getByTestId('address-sheet').filter({ visible: true })
    await expect(sheet).toContainText('分享收货地址')
    await expect(sheet).toContainText('分享给 商户 A')
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()
    const quote = card.getByTestId('shop-quote')
    await expect(quote).toContainText('S303 透气健步鞋 · 42 码 × 1')
    await expect(quote).toContainText('商户 A')
    await expect(quote).toContainText('11-30 至 12-01')
    await expect(quote).toContainText('¥269')
    await expect(quote).toContainText('退货条款：签收后 7 天内可申请退货')
    expect(calls('POST', '/api/scene/shop/quotes')[0]).toEqual({ sku: 'S303', size: '42', quantity: 1, address_ref: 'addr-1', grant_ref: 'grant-m-a' })

    await card.getByRole('button', { name: '去确认' }).click()
    await expect(card.getByTestId('checkout-note')).toContainText('已生成 ¥269 的付款卡')
    await cards(page, 'scene-checkout-card').nth(0).getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls('POST', '/api/scene/proposals')[0]).toMatchObject({ operation: 'shop.buy', ref: 'q-shop-S303', grant_ref: 'grant-m-a', source_ref: 'src-debit' })

    // 换一款：不重新查目录，尺码清空；商户不同要重新分享地址
    await card.getByRole('button', { name: '换一款' }).click()
    await expect(card.getByTestId('shop-option')).toHaveCount(2)
    await card.getByRole('button', { name: /^S301/ }).click()
    await expect(card.getByTestId('shop-pick').getByRole('button', { name: '填写收货地址并核价' })).toBeDisabled()
    await card.getByTestId('shop-pick').getByRole('radio', { name: '42 码', exact: true }).click()
    await card.getByRole('button', { name: '填写收货地址并核价' }).click()
    await expect(sheet).toContainText('分享给 商户 B')
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()
    await expect(card.getByTestId('shop-quote')).toContainText('S301 轻跑运动鞋 · 42 码 × 1')
    await expect(card.getByTestId('shop-quote')).toContainText('¥329')
    expect(calls('GET', '/api/scene/shop/items')).toHaveLength(1)
    expect(calls('POST', '/api/scene/disclosures').map((d) => d.recipient)).toEqual(['m-a', 'm-b'])
    expect(calls('POST', '/api/scene/shop/quotes')[1]).toMatchObject({ sku: 'S301', size: '42', grant_ref: 'grant-m-b' })

    await card.getByRole('button', { name: '去确认' }).click()
    await expect(card.getByTestId('checkout-note')).toContainText('已生成 ¥329 的付款卡')
    const second = cards(page, 'scene-checkout-card').nth(1)
    await expect(second).toContainText('¥329')
    await second.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(2)
    const p = calls('POST', '/api/scene/proposals')
    expect(p).toHaveLength(2)
    expect(p[1]).toMatchObject({ operation: 'shop.buy', ref: 'q-shop-S301', grant_ref: 'grant-m-b', source_ref: 'src-debit' })
    await expect(cards(page, 'confirm-card').nth(0)).toContainText('你已换成另一款，这张确认卡作废，没有发生资金变动。')
    await expect(cards(page, 'confirm-card').nth(1)).toContainText('¥329.00')
  })

  test('网购不分享地址：记一笔拒绝，这款商品不能下单，零核价、零提议', async ({ page }) => {
    const calls = recorder(page)
    await mockShop(page)
    await mockChat(page, [SHOP_CARD])
    await say(page, '帮我网购一双 350 元以内、适合平时走路的运动鞋')
    const card = cards(page, 'shop-scene-card')
    await card.getByRole('button', { name: /^S303/ }).click()
    await card.getByTestId('shop-pick').getByRole('radio', { name: '42 码', exact: true }).click()
    await card.getByRole('button', { name: '填写收货地址并核价' }).click()
    await page.getByTestId('address-sheet').getByRole('button', { name: '不分享' }).click()

    await expect(card.getByTestId('withheld-note')).toContainText('你没有同意向 商户 A 分享地址，这款商品不能下单。候选仍可查看。')
    const d = calls('POST', '/api/scene/disclosures')
    expect(d).toHaveLength(1)
    expect(d[0]).toMatchObject({ recipient: 'm-a', allow: false })
    expect(d[0]).not.toHaveProperty('subject_ref')
    expect(calls('POST', '/api/scene/shop/quotes')).toHaveLength(0)
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0)
    await expect(cards(page, 'scene-checkout-card')).toHaveCount(0)
  })

  test('A09 核价时 42 码售罄：该尺码变售罄、黄色说明，零提议', async ({ page }) => {
    const calls = recorder(page)
    await mockShop(page, { d05: 'stock' })
    await mockChat(page, [SHOP_CARD])
    await say(page, '帮我网购一双 350 元以内、适合平时走路的运动鞋')
    const card = cards(page, 'shop-scene-card')
    await card.getByRole('button', { name: /^S303/ }).click()
    await card.getByTestId('shop-pick').getByRole('radio', { name: '42 码', exact: true }).click()
    await card.getByRole('button', { name: '填写收货地址并核价' }).click()
    await page.getByTestId('address-sheet').getByRole('button', { name: '允许分享并核价' }).click()

    await expect(card.getByTestId('change-note')).toHaveText('42 码刚刚售罄，旧报价已作废，没有扣款。请换个尺码或换一款。')
    await expect(card.getByTestId('shop-pick')).toHaveCount(0)
    await card.getByRole('button', { name: /^S303/ }).click()
    await expect(card.getByTestId('shop-pick').getByRole('radio', { name: '42 码已售罄' })).toBeDisabled()
    expect(calls('GET', '/api/scene/shop/items')).toHaveLength(1)
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0)
  })
})

// ---------- 生活订单 ----------
const FOOD_ORDER = { order_id: 'o-food-1', domain: 'food', operation: 'food.buy', bank_state: 'paid', provider_state: 'delivering',
  amount_fen: 3600, provider_order_ref: 'FD20261128-0001', summary: '鸡肉饭 · 常规 × 1',
  delivery_window: { earliest: T('12:18'), latest: T('12:26') }, as_of: T('12:16'), stale: false }
const SHOP_ORDER = { order_id: 'o-shop-1', domain: 'shop', operation: 'shop.buy', bank_state: 'paid', provider_state: 'shipped',
  amount_fen: 32900, provider_order_ref: 'SO20261128-0002', summary: 'S301 轻跑运动鞋 · 42 码 × 1',
  delivery_window: { latest: '2026-12-01T21:00:00+08:00' }, as_of: '2026-11-29T10:20:00+08:00', stale: false }

async function mockProposals(page) {
  await page.route('**/api/scene/proposals', (route) => json(route, { action_id: 'act-9', digest: 'digest9abcdef1234', trace_id: 't-9',
    card: confirmCard(9, { title: '取消订单', amount: '36.00', amount_capital: '', rows: [] }) }))
}

test.describe('生活订单', () => {
  test('外卖订单配送中：两条状态线；可取消 → 估算 → 推 food.cancel 付款卡；不可取消只有「知道了」', async ({ page }) => {
    const calls = recorder(page)
    let cancellable = true
    await page.route('**/api/scene/orders/o-food-1', (route) => json(route, FOOD_ORDER))
    await page.route('**/api/scene/orders/o-food-1/cancel-quote', (route) => json(route, {
      quote_ref: 'q-cancel-1', version: 2, base_fen: 3600, fees_fen: 0, total_fen: 3600, expires_at: soon(), terms: '',
      cancellable, fee_fen: 0, refund_fen: cancellable ? 3600 : 0, original_source: { label: '借记卡 尾号 6411' } }))
    await mockProposals(page)
    await mockChat(page, [{ type: 'life_order', order_id: 'o-food-1', domain: 'food' }])
    await say(page, '查一下午饭订单')
    const card = cards(page, 'life-order-card')
    await expect(card).toContainText('午餐订单')
    await expect(card.getByTestId('order-badge')).toHaveText('配送中')
    await expect(card.getByTestId('bank-lane')).toContainText('已扣款 ¥36')
    await expect(card.getByTestId('provider-lane')).toContainText('外卖')
    await expect(card.getByTestId('provider-lane')).toContainText('配送中')
    await expect(card.getByTestId('order-track').locator('[aria-current="step"]')).toHaveText('配送中')
    await expect(card.getByTestId('order-track').locator('.nd.done')).toHaveCount(2)
    await expect(card).toContainText('FD20261128-0001')
    await expect(card).toContainText('状态更新于')

    await card.getByRole('button', { name: '取消订单' }).click()
    const est = card.getByTestId('order-estimate')
    await expect(est).toContainText('餐厅还没开始制作，可以取消。')
    await expect(est).toContainText('¥36')
    await expect(est).toContainText('借记卡 尾号 6411')
    await card.getByRole('button', { name: '提交取消' }).click()
    await expect(card.getByTestId('estimate-submitted')).toContainText('已生成取消付款卡，请在下方确认。')
    const checkout = cards(page, 'scene-checkout-card')
    await expect(checkout).toContainText('取消午餐订单')
    await expect(checkout).toContainText('¥36')
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0) // 订单卡自己不生成提议
    await checkout.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(1)
    expect(calls('POST', '/api/scene/proposals')[0]).toMatchObject({ operation: 'food.cancel', ref: 'q-cancel-1', ref_version: 2 })
    expect(calls('POST', '/api/scene/proposals')[0]).not.toHaveProperty('source_ref') // 原路退款不选来源
    expect(calls('GET', '/api/scene/funding-sources')).toHaveLength(0)

    cancellable = false
    await card.getByRole('button', { name: '刷新状态' }).click()
    await expect(card.getByTestId('order-estimate')).toHaveCount(0)
    await card.getByRole('button', { name: '取消订单' }).click()
    await expect(card.getByTestId('order-estimate')).toHaveText('餐厅已开始制作，这一单不能取消。')
    await expect(card.locator('.btns .van-button')).toHaveCount(1)
    await expect(card.getByRole('button', { name: '知道了' })).toBeVisible()
    await expect(card.getByRole('button', { name: '提交取消' })).toHaveCount(0)
    expect(calls('POST', '/api/scene/orders/o-food-1/cancel-quote')).toHaveLength(2)
  })

  test('网购订单已发货：申请退货 → 推 shop.return；退款中和已退款分开写', async ({ page }) => {
    const calls = recorder(page)
    let view = SHOP_ORDER
    await page.route('**/api/scene/orders/o-shop-1', (route) => json(route, view))
    await page.route('**/api/scene/orders/o-shop-1/cancel-quote', (route) => json(route, {
      quote_ref: 'q-return-1', version: 1, base_fen: 32900, fees_fen: 1000, total_fen: 31900, expires_at: soon(), terms: '',
      cancellable: true, fee_fen: 1000, refund_fen: 31900, original_source: { label: '借记卡 尾号 6411' } }))
    await mockProposals(page)
    await mockChat(page, [{ type: 'life_order', order_id: 'o-shop-1', domain: 'shop' }])
    await say(page, '查一下网购订单')
    const card = cards(page, 'life-order-card')
    await expect(card).toContainText('网购订单')
    await expect(card.getByTestId('order-badge')).toHaveText('已发货')
    await expect(card.getByTestId('bank-lane')).toContainText('已扣款 ¥329')
    await expect(card.getByTestId('order-track').locator('[aria-current="step"]')).toHaveText('已发货')
    await expect(card).toContainText('12-01')

    await card.getByRole('button', { name: '申请退货' }).click()
    const est = card.getByTestId('order-estimate')
    await expect(est).toContainText('商品已发货，可以申请退货。')
    await expect(est).toContainText('退货运费')
    await expect(est).toContainText('¥10')
    await expect(est).toContainText('¥319')
    await card.getByRole('button', { name: '提交退货申请' }).click()
    const checkout = cards(page, 'scene-checkout-card')
    await expect(checkout).toContainText('申请退货')
    await expect(checkout).toContainText('¥319')
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0)
    await checkout.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(1)
    expect(calls('POST', '/api/scene/proposals')[0]).toMatchObject({ operation: 'shop.return', ref: 'q-return-1', ref_version: 1 })
    expect(calls('POST', '/api/scene/proposals')[0]).not.toHaveProperty('source_ref')
    expect(calls('GET', '/api/scene/funding-sources')).toHaveLength(0)

    view = { ...SHOP_ORDER, bank_state: 'refunding', provider_state: 'returning', refund_fen: 31900 }
    await card.getByRole('button', { name: '刷新状态' }).click()
    await expect(card.getByTestId('bank-lane')).toContainText('退款处理中 ¥319')
    await expect(card.getByTestId('after-sale')).toHaveText('退货申请已受理，¥319 退款处理中，到账后这里会显示「已退款」。')
    await expect(card.getByTestId('order-badge')).toHaveText('退货中')
    await expect(card.getByRole('button', { name: '申请退货' })).toHaveCount(0)

    view = { ...SHOP_ORDER, bank_state: 'refunded', provider_state: 'returned', refund_fen: 31900 }
    await card.getByRole('button', { name: '刷新状态' }).click()
    await expect(card.getByTestId('bank-lane')).toContainText('已退款 ¥319')
    await expect(card.getByTestId('bank-lane')).not.toContainText('处理中')
    await expect(card.getByTestId('after-sale')).toHaveText('¥319 已退回借记卡 尾号 6411。')
    await expect(card.getByRole('button', { name: '申请退货' })).toHaveCount(0)

    // 后端没给 refund_fen：只写「已退款」，不拿购买金额 ¥329 顶替
    view = { ...SHOP_ORDER, bank_state: 'refunded', provider_state: 'returned' }
    await card.getByRole('button', { name: '刷新状态' }).click()
    await expect(card.getByTestId('bank-lane').locator('.st')).toHaveText('已退款')
    await expect(card.getByTestId('after-sale')).toHaveText('款项已退回借记卡 尾号 6411。')
    await expect(card.getByTestId('bank-lane')).not.toContainText('¥')
  })

  test('取消估算已过期：不推付款卡，提示重新查询', async ({ page }) => {
    const calls = recorder(page)
    await page.route('**/api/scene/orders/o-food-1', (route) => json(route, { ...FOOD_ORDER, provider_state: 'accepted' }))
    await page.route('**/api/scene/orders/o-food-1/cancel-quote', (route) => json(route, {
      quote_ref: 'q-cancel-old', version: 1, base_fen: 3600, fees_fen: 0, total_fen: 3600, expires_at: new Date(Date.now() - 60000).toISOString(),
      terms: '', cancellable: true, fee_fen: 0, refund_fen: 3600, original_source: { label: '借记卡 尾号 6411' } }))
    await mockProposals(page)
    await mockChat(page, [{ type: 'life_order', order_id: 'o-food-1', domain: 'food' }])
    await say(page, '查一下午饭订单')
    const card = cards(page, 'life-order-card')
    await card.getByRole('button', { name: '取消订单' }).click()
    await expect(card.getByTestId('order-estimate')).toHaveText('估算已过期，请重新查询。')
    await expect(card.getByRole('button', { name: '提交取消' })).toHaveCount(0)
    await card.getByRole('button', { name: '重新查询' }).click()
    await expect.poll(() => calls('POST', '/api/scene/orders/o-food-1/cancel-quote').length).toBe(2)
    await expect(card.getByTestId('order-estimate')).toHaveText('估算已过期，请重新查询。')
    await expect(cards(page, 'scene-checkout-card')).toHaveCount(0)
    expect(calls('POST', '/api/scene/proposals')).toHaveLength(0)
  })

  test('状态过时显示说明、不推断成功；订单不存在显示没有找到', async ({ page }) => {
    await page.route('**/api/scene/orders/o-stale', (route) => json(route, { ...FOOD_ORDER, order_id: 'o-stale', stale: true }))
    await page.route('**/api/scene/orders/o-missing', (route) => fail(route, 404, { code: 'not_found', message: '订单不存在', recoverable: false }))
    await mockChat(page, [{ type: 'life_order', order_id: 'o-stale', domain: 'food' }, { type: 'life_order', order_id: 'o-missing', domain: 'food' }])
    await say(page, '查一下午饭订单')
    const [stale, missing] = [cards(page, 'life-order-card').nth(0), cards(page, 'life-order-card').nth(1)]
    await expect(stale.getByTestId('order-stale')).toContainText('外卖服务暂时无法查询，显示的是')
    await expect(stale.getByTestId('order-stale')).toContainText('12:16 的状态。银行扣款结果不受影响。')
    await expect(stale.getByTestId('bank-lane')).toContainText('已扣款 ¥36')
    await expect(missing.getByTestId('order-missing')).toHaveText('没有找到这笔订单。')
    await expect(missing.getByTestId('bank-lane')).toHaveCount(0)
  })
})
