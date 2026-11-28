// REQ-0007 任务 5.6 浏览器验收（公共层）：A01、A02、A03、A04、A05、A19、A20。
// 不用 route mock，连 Playwright 自起的真实后端（规则模式不调模型，DEMO_DATE=2026-10-30 固定种子）。
// 每条验收在关键状态截图存到 docs/acceptance/req07/5-common/，并通过后端接口读回订单、账本、提醒存成 JSON 证据。
// 比赛版设置页不提供断开，A02、A03 的关闭与恢复经后端 H04（PUT /api/mcp/connections/{module}）复现。
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { cards, expect, passEntryFace, say, settled, test } from './helpers.js'
import { demoPayPassword } from './demo-pay-password.js'

const DIR = fileURLToPath(new URL('../../../docs/acceptance/req07/5-common/', import.meta.url))
mkdirSync(DIR, { recursive: true })

test.use({ enter: false }) // 由 open 统一完成进入核身

// ---------- 通用工具 ----------

async function open(page) {
  await page.reload()
  await passEntryFace(page)
}

// 刷新页面：本标签页的进入凭证还在时不用重新过人脸
async function refresh(page) {
  await page.reload()
  const face = page.getByTestId('entry-face')
  await expect(face.or(page.getByPlaceholder(/说点什么/))).toBeVisible()
  if (await face.isVisible()) await passEntryFace(page)
  await expect(page.getByPlaceholder(/说点什么/)).toBeVisible()
}

// 截图：先把要看的元素滚进视口再截当前屏
async function snap(page, name, focus) {
  if (focus) await focus.scrollIntoViewIfNeeded().catch(() => {})
  await page.waitForTimeout(250) // 等滚动、动画停下
  await page.screenshot({ path: join(DIR, `${name}.png`) })
}

function evidence(name, data) {
  writeFileSync(join(DIR, `${name}.json`), JSON.stringify(data, null, 2) + '\n')
}

// 在页面里带本标签页的进入凭证调后端（cookie 由浏览器带上），返回 { status, data }
async function api(page, method, url, body) {
  return page.evaluate(async ({ method, url, body }) => {
    let token = ''
    try { token = JSON.parse(sessionStorage.getItem('saydo-entry') || 'null')?.token || '' } catch { /* 无凭证 */ }
    const headers = body === undefined ? {} : { 'Content-Type': 'application/json' }
    if (token) headers['X-Entry-Token'] = token
    const r = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
    let data = null
    try { data = await r.json() } catch { /* 无正文 */ }
    return { status: r.status, data }
  }, { method, url, body })
}

async function ok(page, method, url, body) {
  const r = await api(page, method, url, body)
  expect(r.status, `${method} ${url} → ${JSON.stringify(r.data)}`).toBe(200)
  return r.data
}

const h03 = (page) => ok(page, 'GET', '/api/mcp/connections')

// H04：按当前版本关闭 / 开启一项
async function h04(page, module, connected) {
  const view = await h03(page)
  const item = view.items.find((i) => i.module === module)
  return ok(page, 'PUT', `/api/mcp/connections/${module}`, { connected, expected_version: item.version })
}

// 账本快照：借记卡余额、演示日当天的消费流水、跨场景订单（H11）
async function ledger(page) {
  const accounts = await ok(page, 'GET', '/api/accounts')
  const txns = await ok(page, 'GET', '/api/bill/txns?start=2026-10-29T00:00:00&end=2026-12-31T00:00:00&limit=200')
  const orders = await ok(page, 'GET', '/api/scene/orders')
  return {
    debit_balance: accounts[0]?.balance,
    spend_count: txns.count,
    spend_total: txns.total,
    spend_items: (txns.items || []).map((t) => ({ at: `${t.date} ${t.time}`, name: t.name, amount: t.amount, category: t.category })),
    orders: orders.items.map((o) => ({ order_id: o.order_id, domain: o.domain, operation: o.operation, summary: o.summary,
      amount_fen: o.amount_fen, source_ref: o.source_ref, bank_state: o.bank_state, provider_state: o.provider_state,
      receipt_ref: o.receipt_ref, stale: o.stale })),
  }
}

const yuanNum = (s) => Number(String(s).replace(/,/g, ''))

// 北京时间当前分钟数；外卖夹具 12:00 起配送，截止取 max(现在, 12:00) 后一小时
const nowMinCn = () => {
  const d = new Date(Date.now() + 8 * 3600_000)
  return d.getUTCHours() * 60 + d.getUTCMinutes()
}
const hhmm = (min) => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`
function lunchDeadline() {
  const deadline = Math.max(nowMinCn(), 12 * 60) + 60
  test.skip(deadline > 23 * 60 + 59, '北京时间太晚，当天已没有能送到的午餐')
  return deadline
}

// 网购主路径：一句话 → 选 S303 41 码 → 分享地址 → 本单报价 → 付款卡。返回 { card, checkout, quote }
async function shoesToCheckout(page) {
  await say(page, '帮我网购一双350元以内、适合平时走路的步行鞋')
  const card = cards(page, 'shop-scene-card').last()
  await expect(card.getByTestId('shop-option')).toHaveCount(2)
  await card.getByTestId('shop-option').nth(0).getByRole('button', { name: /^透气健步鞋/ }).click()
  const pick = card.getByTestId('shop-pick')
  await pick.getByRole('radio', { name: '41 码', exact: true }).click()
  await pick.getByRole('button', { name: '填写收货地址并核价' }).click()
  const sheet = page.getByTestId('address-sheet').filter({ visible: true })
  const quoted = page.waitForResponse((r) => r.url().includes('/api/scene/shop/quotes') && r.request().method() === 'POST')
  await sheet.getByRole('button', { name: '允许分享并核价' }).click()
  const quote = await (await quoted).json()
  await expect(card.getByTestId('shop-quote').locator('.row.total')).toContainText('¥269')
  await card.getByRole('button', { name: '去确认' }).click()
  const checkout = cards(page, 'checkout-card').last()
  await expect(checkout).toContainText('¥269')
  return { card, checkout, quote }
}

// 付款卡 → 生成确认卡（H06），返回新确认卡
async function generateConfirm(page, checkout) {
  const before = await cards(page, 'confirm-card').count()
  await expect(checkout.getByRole('radio', { checked: true })).toHaveCount(1)
  await checkout.getByRole('button', { name: /生成确认卡|按新来源重新生成/ }).click()
  await expect(checkout).toContainText(/已按 .+ 生成确认卡/)
  await expect(cards(page, 'confirm-card')).toHaveCount(before + 1)
  return cards(page, 'confirm-card').nth(before) // 固定到这张卡，后面再出新卡也不漂移
}

// 点确认卡「确认」，等新的验证卡出现
async function confirmToAuth(page, confirm) {
  const auths = cards(page, 'auth-card')
  const n = await auths.count()
  await confirm.getByRole('button', { name: '确认', exact: true }).click()
  await expect(auths).toHaveCount(n + 1)
  return auths.nth(n)
}

// 红级两步验证：模拟人脸 → 读演示短信里的 6 位码提交
async function passRed(page, auth) {
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  const sms = auth.locator('.sms')
  await expect(sms).toContainText(/\d{6}/)
  const code = (await sms.innerText()).match(/\d{6}/)[0]
  await auth.getByPlaceholder('输入 6 位验证码').fill(code)
  await auth.getByRole('button', { name: '提交' }).click()
  await settled(page)
}

// 当前会话最后一张出差卡的行程号（卡片底部「行程号 T-…」）
async function tripIdOf(page) {
  const text = await cards(page, 'trip-card').last().locator('.meta').innerText()
  return text.match(/行程号 (\S+)/)[1]
}

// 本标签页当前的对话会话号：发一句话，读 /api/chat 响应里的 session_id
async function chatSession(page) {
  const resp = page.waitForResponse((r) => r.url().endsWith('/api/chat') && r.request().method() === 'POST')
  await say(page, '我还有多少钱')
  return (await (await resp).json()).session_id
}

async function openSettings(page) {
  await page.getByRole('button', { name: '设置', exact: true }).click()
  const sheet = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
  await expect(sheet.getByTestId('account-settings')).toBeVisible()
  return sheet
}

// ---------- A01 ----------

test.describe('5.6 验收（真实后端）', () => {
  test('A01 新手路径：H03 六项两组 6/6 → 设置九项已连接、详情子页、断开只提示 → 不开设置逐一进四场景出首张业务卡 → 显式重置回 6/6', async ({ page }) => {
    test.setTimeout(150_000)
    await open(page)
    const before = await h03(page)
    expect(before.total).toBe(6)
    expect(before.connected_count).toBe(6)
    expect(before.groups).toEqual(['行程服务', '生活服务'])
    expect(before.items.map((i) => i.module)).toEqual(['calendar', 'map', 'travel', 'food', 'shop', 'utility'])
    const ledger0 = await ledger(page)

    // 四场景：不打开设置，直接从自然语言入口进入
    const deadline = lunchDeadline()
    await say(page, `帮我点午餐外卖，预算40元，最晚${hhmm(deadline)}送达`)
    const food = cards(page, 'food-scene-card').last()
    await expect(food.getByTestId('food-option').first()).toBeVisible()
    await expect(food.getByTestId('food-option').filter({ hasText: '鸡肉饭' })).toContainText('¥36')
    await snap(page, 'A01-入口1-外卖首张业务卡', food)

    await say(page, '帮我网购一双350元以内、适合平时走路的步行鞋')
    const shop = cards(page, 'shop-scene-card').last()
    await expect(shop.getByTestId('shop-option')).toHaveCount(2)
    await expect(shop).toContainText('¥269')
    await expect(shop).toContainText('¥329')
    await snap(page, 'A01-入口2-网购首张业务卡', shop)

    await say(page, '帮我处理家里的水电')
    const util = cards(page, 'utility-card').last()
    await expect(util.getByTestId('bill-row').first()).toBeVisible()
    await expect(util.getByTestId('meter-row')).toContainText('M06')
    await snap(page, 'A01-入口3-水电首张业务卡', util)

    await say(page, '三天后去杭州出差，14:00到会场，预算380元')
    const trip = cards(page, 'trip-card').last()
    await expect(trip.getByTestId('trip-option').first()).toBeVisible()
    await expect(trip.getByTestId('trip-options')).toContainText('高铁')
    await expect(trip.getByTestId('trip-options')).toContainText('航班')
    await snap(page, 'A01-入口4-出差首张业务卡', trip)

    // 设置 › MCP 连接：九项已连接、详情子页、断开只提示；整个过程不发 H04
    const h04Calls = []
    page.on('request', (r) => { if (r.method() === 'PUT' && /\/api\/mcp\/connections\//.test(r.url())) h04Calls.push(r.url()) })
    const sheet = await openSettings(page)
    await sheet.getByRole('tab', { name: 'MCP 连接' }).click()
    const list = sheet.getByTestId('mcp-list')
    await expect(list).toContainText('已连接 9/9')
    await expect(list.getByRole('button', { name: /，已连接，查看详情$/ })).toHaveCount(9)
    for (const g of ['行程服务', '生活服务', '通讯服务']) await expect(list.getByRole('heading', { name: g })).toBeVisible()
    await snap(page, 'A01-设置-MCP连接九项已连接')
    await list.getByRole('button', { name: '外卖，已连接，查看详情' }).click()
    const detail = sheet.getByTestId('mcp-detail')
    await expect(detail.getByRole('heading', { name: '外卖' })).toBeVisible()
    await expect(detail).toContainText('已连接')
    await snap(page, 'A01-设置-外卖详情子页')
    await detail.getByRole('button', { name: '断开连接' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '由于模拟需要，暂不支持断开' })).toBeVisible()
    await snap(page, 'A01-设置-断开连接只提示')
    await expect(detail.locator('.van-tag', { hasText: '已连接' })).toBeVisible()
    await detail.getByRole('button', { name: 'MCP 连接' }).click()
    await expect(sheet.getByTestId('mcp-list')).toContainText('已连接 9/9')
    expect(h04Calls).toEqual([])
    const h04FromSettings = [...h04Calls] // 下面测试自己调 H04，不算设置页发出的
    const afterClick = await h03(page)
    expect(afterClick.connected_count).toBe(6)
    expect(afterClick.items.map((i) => i.version)).toEqual(before.items.map((i) => i.version))

    // 只浏览四场景：账本不变、没有订单
    const ledger1 = await ledger(page)
    expect(ledger1.debit_balance).toBe(ledger0.debit_balance)
    expect(ledger1.spend_count).toBe(ledger0.spend_count)
    expect(ledger1.orders).toEqual([])

    // 显式演示重置：先经 H04 关一项，再点「重置我的演示数据」，H03 回到 6/6
    await page.keyboard.press('Escape')
    await page.goBack().catch(() => {})
    const off = await h04(page, 'shop', false)
    expect(off.connected_count).toBe(5)
    const s2 = await openSettings(page)
    await s2.getByRole('button', { name: '重置我的演示数据' }).click()
    await page.getByRole('dialog').getByRole('button', { name: '确认重置' }).click()
    await passEntryFace(page)
    const reset = await h03(page)
    expect(reset.connected_count).toBe(6)
    expect(reset.groups).toEqual(['行程服务', '生活服务'])
    await say(page, '帮我网购一双350元以内、适合平时走路的步行鞋')
    await expect(cards(page, 'shop-scene-card').last().getByTestId('shop-option')).toHaveCount(2)
    await snap(page, 'A01-重置后网购恢复', cards(page, 'shop-scene-card').last())
    evidence('A01-证据', { h03_before: before, h03_after_settings_clicks: afterClick, h04_requests_from_settings_page: h04FromSettings,
      ledger_before: ledger0, ledger_after_browse: ledger1, h04_off_shop: { connected_count: off.connected_count, item: off.item },
      h03_after_reset: reset })
  })

  test('A02 逐项保存与隔离：H04 关网购 → 旧报价核身不扣款 → 刷新后 5/6 持久 → 买鞋提示去设置、点外卖正常 → H04 重开 6/6 并重新核价', async ({ page }) => {
    test.setTimeout(150_000)
    await open(page)
    const ledger0 = await ledger(page)
    const before = await h03(page)
    const { checkout, quote: oldQuote } = await shoesToCheckout(page)
    const confirm = await generateConfirm(page, checkout)
    await expect(confirm).toContainText('269.00')
    const auth = await confirmToAuth(page, confirm)
    await expect(auth).toContainText('任选一种验证')
    await snap(page, 'A02-步骤1-关闭前旧报价已到核身', auth)

    const off = await h04(page, 'shop', false)
    expect(off.connected_count).toBe(5)
    expect(off.item.connected).toBe(false)
    expect(off.items.filter((i) => i.module !== 'shop').map((i) => [i.module, i.version, i.connected]))
      .toEqual(before.items.filter((i) => i.module !== 'shop').map((i) => [i.module, i.version, i.connected]))

    // 旧报价在关闭后继续核身：不应扣款
    await auth.getByRole('button', { name: '模拟人脸识别' }).click()
    await settled(page)
    await page.waitForTimeout(800)
    await snap(page, 'A02-步骤2-关闭网购后旧报价核身结果', cards(page, 'auth-card').last())
    const afterStale = await ledger(page)
    expect(afterStale.orders).toEqual([])
    expect(afterStale.debit_balance).toBe(ledger0.debit_balance)

    // 刷新：5/6 持久
    await refresh(page)
    const persisted = await h03(page)
    expect(persisted.connected_count).toBe(5)
    expect(persisted.items.find((i) => i.module === 'shop').connected).toBe(false)

    // 设置页始终展示九项已连接
    let sheet = await openSettings(page)
    await sheet.getByRole('tab', { name: 'MCP 连接' }).click()
    await expect(sheet.getByTestId('mcp-list')).toContainText('已连接 9/9')
    await snap(page, 'A02-步骤3-关闭网购后设置页仍九项已连接')
    await page.keyboard.press('Escape')
    await page.locator('.van-overlay').filter({ visible: true }).first().click({ position: { x: 20, y: 20 } }).catch(() => {})
    await expect(sheet.getByTestId('mcp-list')).toBeHidden()

    await say(page, '帮我网购一双350元以内、适合平时走路的步行鞋')
    const gap = cards(page, 'mcp-gap-card').last()
    await expect(gap).toContainText('网购服务未连接')
    await expect(gap).toContainText('设置 › MCP 连接')
    await expect(gap.getByRole('button', { name: '去设置查看' })).toBeVisible()
    await expect(cards(page, 'shop-scene-card')).toHaveCount(0)
    await snap(page, 'A02-步骤4-买鞋提示网购未连接', gap)
    await gap.getByRole('button', { name: '去设置查看' }).click()
    sheet = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
    await expect(sheet.getByRole('tab', { name: 'MCP 连接', selected: true })).toBeVisible()
    await expect(sheet.getByTestId('mcp-focus-note')).toBeVisible()
    await snap(page, 'A02-步骤5-去设置查看定位网购')
    await page.locator('.van-overlay').filter({ visible: true }).first().click({ position: { x: 20, y: 20 } })
    await expect(sheet.getByTestId('mcp-list')).toBeHidden()
    await settled(page)

    const deadline = lunchDeadline()
    await say(page, `帮我点午餐外卖，预算40元，最晚${hhmm(deadline)}送达`)
    const food = cards(page, 'food-scene-card').last()
    await expect(food.getByTestId('food-option').filter({ hasText: '鸡肉饭' })).toContainText('¥36')
    await snap(page, 'A02-步骤6-网购关闭时外卖照常', food)

    // H04 重开：6/6，旧报价不能再用，重新核价得到新报价
    const on = await h04(page, 'shop', true)
    expect(on.connected_count).toBe(6)
    const staleSources = await api(page, 'GET', `/api/scene/funding-sources?operation=shop.buy&ref=${encodeURIComponent(oldQuote.quote_ref)}`)
    expect(staleSources.status).toBe(409)
    const { checkout: c2, quote: newQuote } = await shoesToCheckout(page)
    expect(newQuote.quote_ref).not.toBe(oldQuote.quote_ref)
    const confirm2 = await generateConfirm(page, c2)
    await expect(confirm2).toContainText('269.00')
    await snap(page, 'A02-步骤7-重开后重新核价出确认卡', confirm2)
    const ledger1 = await ledger(page)
    expect(ledger1.orders).toEqual([])
    expect(ledger1.debit_balance).toBe(ledger0.debit_balance)
    evidence('A02-证据', { h03_before: before, h04_off: off, ledger_after_stale_auth: afterStale, h03_after_reload: persisted,
      old_quote_ref: oldQuote.quote_ref, old_quote_sources_after_reopen: staleSources, h04_on: on, new_quote_ref: newQuote.quote_ref,
      ledger_before: ledger0, ledger_end: ledger1, other_identity: '未覆盖：e2e 后端为 AUTH_MODE=demo 单一演示身份' })
  })

  test('A03 可选模块中断：H04 关日历后午餐与出差可手填 → 关地图只给票价班次 → 买票后关出行，原银行回执仍可见、新出票停止', async ({ page }) => {
    test.setTimeout(240_000)
    await open(page)
    const ledger0 = await ledger(page)

    // 日历关闭：午餐不带时间 → 手填截止时间
    const calOff = await h04(page, 'calendar', false)
    expect(calOff.connected_count).toBe(5)
    await say(page, '帮我点午餐外卖，预算40元')
    const gapFood = cards(page, 'mcp-gap-card').last()
    await expect(gapFood).toContainText('日历服务未连接，请填写收餐截止时间')
    await expect(gapFood).toContainText('可手动填写')
    await snap(page, 'A03-步骤1-日历关闭午餐提示手填', gapFood)
    const deadline = lunchDeadline()
    await gapFood.locator('input').fill(hhmm(deadline))
    await gapFood.getByRole('button', { name: '用这个时间继续' }).click()
    await settled(page)
    const food = cards(page, 'food-scene-card').last()
    await expect(food.getByTestId('food-deadline')).toHaveText(hhmm(deadline))
    await expect(food.getByTestId('food-option').filter({ hasText: '鸡肉饭' })).toContainText('¥36')
    await snap(page, 'A03-步骤2-手填时间后午餐候选', food)

    // 日历关闭：出差不带日期 → 手填出差日期
    await say(page, '去杭州出差，14:00到会场，预算380元')
    const gapTrip = cards(page, 'mcp-gap-card').last()
    await expect(gapTrip).toContainText('日历服务未连接，请填写出差日期')
    await gapTrip.locator('input').fill('2026-11-02')
    await snap(page, 'A03-步骤3-日历关闭出差提示手填日期', gapTrip)
    await gapTrip.getByRole('button', { name: '用这个时间继续' }).click()
    await settled(page)
    const trip1 = cards(page, 'trip-card').last()
    await expect(trip1.getByTestId('trip-option').first()).toBeVisible()
    await expect(trip1).toContainText('11-02')
    await snap(page, 'A03-步骤4-手填日期后出差比较', trip1)
    await h04(page, 'calendar', true)

    // 地图关闭：只给票价和班次，不给到会场结论
    await h04(page, 'map', false)
    await say(page, '三天后去杭州出差，14:00到会场，预算380元')
    const trip2 = cards(page, 'trip-card').last()
    await expect(trip2.getByTestId('trip-nomap')).toContainText('地图未连接，无法估算接驳耗时和费用')
    const opts = trip2.getByTestId('trip-option')
    await expect(opts.first()).toBeVisible()
    const n = await opts.count()
    for (let i = 0; i < n; i += 1) {
      await expect(opts.nth(i)).toContainText('票价')
      await expect(opts.nth(i)).not.toContainText('到会场')
      await expect(opts.nth(i)).not.toContainText(/\d{2}:\d{2} 前到/)
    }
    await snap(page, 'A03-步骤5-地图关闭只给票价班次', trip2.getByTestId('trip-nomap'))
    const tripView = await ok(page, 'GET', `/api/scene/trips/${await tripIdOf(page)}/options`)
    expect(tripView.options.every((o) => o.door_arrival == null)).toBe(true)
    await h04(page, 'map', true)
    evidence('A03-证据-日历地图', { h04_calendar_off: calOff.item, trip_options_without_map: tripView.options.map((o) => ({
      mode: o.mode, service_no: o.service_no, base_fen: o.base_fen, door_arrival: o.door_arrival ?? null, estimated_total_fen: o.estimated_total_fen ?? null })),
    ledger_before: ledger0 })

    // 出行：先买一张 G7301（¥338，红级），再 H04 关出行
    await say(page, '三天后去杭州出差，14:00到会场，预算380元')
    const trip3 = cards(page, 'trip-card').last()
    const tripId = await tripIdOf(page)
    await trip3.getByTestId('trip-option').filter({ hasText: 'G7301' }).first().click()
    const qs = page.getByTestId('trip-quote-sheet').filter({ visible: true })
    await expect(qs).toContainText('G7301')
    await qs.getByTestId('trip-disclosure').getByRole('button', { name: '同意', exact: true }).click()
    await expect(qs.getByTestId('trip-disclosure')).toContainText('已同意向')
    await qs.getByRole('button', { name: /^购票 ¥338/ }).click()
    const checkout = cards(page, 'checkout-card').last()
    await expect(checkout).toContainText('¥338')
    const confirm = await generateConfirm(page, checkout)
    await expect(confirm).toContainText('🔴')
    await expect(confirm).toContainText('338.00')
    await snap(page, 'A03-步骤6-购票确认卡红级', confirm)
    const auth = await confirmToAuth(page, confirm)
    await expect(auth).toContainText('两步验证')
    await passRed(page, auth)
    const receipt = cards(page, 'receipt-card').last()
    await expect(receipt).toContainText('338')
    await snap(page, 'A03-步骤7-购票银行回执', receipt)
    const paid = await ledger(page)
    const ticketOrders = paid.orders.filter((o) => o.domain === 'travel')
    expect(ticketOrders).toHaveLength(1)
    expect(ticketOrders[0].amount_fen).toBe(33800)
    expect(ticketOrders[0].bank_state).toBe('paid')
    expect(yuanNum(ledger0.debit_balance) - yuanNum(paid.debit_balance)).toBeCloseTo(338, 2)

    const travelOff = await h04(page, 'travel', false)
    expect(travelOff.connected_count).toBe(5)
    // 历史已付票：订单页仍能看到银行回执，机构状态标为待刷新
    await page.getByRole('button', { name: '订单', exact: true }).click()
    const orderSheet = page.getByTestId('order-sheet')
    const row = orderSheet.getByTestId('order-list').locator('.ord', { hasText: '¥338' }).first()
    await expect(row).toContainText('银行')
    await snap(page, 'A03-步骤8-关闭出行后订单列表仍有已付票')
    await row.click()
    const detail = orderSheet.getByTestId('order-detail')
    await expect(detail).toContainText(ticketOrders[0].order_id)
    await expect(detail.getByTestId('order-bank')).toContainText(/已扣款|已付/)
    await snap(page, 'A03-步骤9-关闭出行后原单详情与回执')
    expect(await detail.getByTestId('order-provider').innerText(), '机构状态应显示中文，不应是 issued 等原始码值').not.toMatch(/\b(issued|issuing|accepted|pending)\b/)
    const stale = await ok(page, 'GET', `/api/scene/orders/${ticketOrders[0].order_id}`)
    expect(stale.stale).toBe(true)
    expect(stale.receipt_ref).toBe(ticketOrders[0].receipt_ref)
    expect(stale.bank_state).toBe('paid')
    await page.locator('.van-overlay').filter({ visible: true }).first().click({ position: { x: 20, y: 20 } })
    await expect(orderSheet).toBeHidden()

    // 新出票停止：对话入口提示出行未连接，D16 报价返回 409
    await say(page, '三天后去杭州出差，14:00到会场，预算380元')
    const gapTravel = cards(page, 'mcp-gap-card').last()
    await expect(gapTravel).toContainText('出行服务未连接')
    await snap(page, 'A03-步骤10-关闭出行后新查询提示未连接', gapTravel)
    const stopped = await api(page, 'POST', `/api/scene/trips/${tripId}/quotes`, { offer_ref: 'x', class_ref: 'x', intent: 'buy' })
    expect(stopped.status).toBe(409)
    const end = await ledger(page)
    expect(end.orders.filter((o) => o.domain === 'travel')).toHaveLength(1)
    expect(end.debit_balance).toBe(paid.debit_balance)
    evidence('A03-证据-出行关闭后回执', { trip_id: tripId, ledger_before: ledger0, ledger_after_ticket: paid, h04_travel_off: travelOff.item,
      order_detail_after_off: stale, new_quote_after_off: stopped, ledger_end: end })
  })

  test('A04 资金与逐笔授权：唯一足额罐 → 默认借记卡 → 改选罐旧卡作废不可复用 → 取消验证、密码错到上限均零扣款 → 改用支付密码成功只扣罐', async ({ page }) => {
    test.setTimeout(240_000)
    await open(page)
    const ledger0 = await ledger(page)

    // 建唯一心愿罐 ¥300（红级：任选人脸或短信）
    await say(page, '存300到心愿罐')
    const potConfirm = cards(page, 'confirm-card').last()
    await expect(potConfirm).toContainText('存入心愿罐')
    await expect(potConfirm).toContainText('300.00')
    const potAuth = await confirmToAuth(page, potConfirm)
    await potAuth.getByRole('button', { name: '模拟人脸识别' }).click()
    await settled(page)
    await expect(cards(page, 'receipt-card').last()).toContainText('心愿罐余额')
    const ledgerPot = await ledger(page)
    expect(yuanNum(ledger0.debit_balance) - yuanNum(ledgerPot.debit_balance)).toBeCloseTo(300, 2)

    // 网购 ¥269：付款来源默认借记卡，罐可选
    const { checkout, quote } = await shoesToCheckout(page)
    const picker = checkout.getByTestId('funding-picker')
    await expect(picker.locator('.opt')).toHaveCount(2)
    await expect(picker.getByRole('radio', { checked: true })).toHaveCount(1)
    await expect(picker.locator('.opt.on')).toContainText('本人借记卡')
    await expect(picker.locator('.opt', { hasText: '心愿罐' })).toContainText('可用 ¥300.00')
    const h05 = await ok(page, 'GET', `/api/scene/funding-sources?operation=shop.buy&ref=${encodeURIComponent(quote.quote_ref)}`)
    expect(h05.default_ref).toBe('debit')
    const pot = h05.sources.find((x) => x.type === 'pot')
    expect(pot.eligible).toBe(true)
    await snap(page, 'A04-步骤1-付款来源默认借记卡罐可选', checkout)

    const proposals = []
    page.on('response', async (r) => {
      if (r.url().includes('/api/scene/proposals') && r.request().method() === 'POST') {
        try { proposals.push({ req: r.request().postDataJSON(), res: await r.json() }) } catch { /* 忽略 */ }
      }
    })
    const debitConfirm = await generateConfirm(page, checkout)
    await expect(debitConfirm).toContainText('🟡')
    await expect(debitConfirm).toContainText('本人借记卡')

    // 改选罐：旧卡作废，只按新来源重提
    await checkout.getByRole('button', { name: '换付款来源' }).click()
    await expect(checkout.getByRole('button', { name: '按新来源重新生成' })).toBeVisible()
    await picker.locator('.opt', { hasText: '心愿罐' }).click()
    const potCard = await generateConfirm(page, checkout)
    await expect(potCard).toContainText('心愿罐')
    await expect(debitConfirm.locator('.done-mask')).toBeVisible()
    await snap(page, 'A04-步骤2-改选罐后旧卡作废新卡按罐生成', potCard)
    expect(proposals.map((x) => x.req.source_ref)).toEqual(['debit', pot.source_ref])
    const oldAction = proposals[0].res
    const reuse = await api(page, 'POST', `/api/actions/${oldAction.action_id}/confirm`, { digest: oldAction.digest })
    expect(reuse.status).not.toBe(200)

    // 黄级：1 次确认 + 1 个因子；先取消验证
    const auth1 = await confirmToAuth(page, potCard)
    await expect(auth1).toContainText('🟡')
    await expect(auth1).toContainText('任选一种验证')
    await expect(auth1.getByRole('button', { name: '模拟人脸识别' })).toBeVisible()
    await expect(auth1.getByTestId('auth-use-pay_password')).toBeVisible()
    await snap(page, 'A04-步骤3-黄级一次确认一个因子', auth1)
    await auth1.getByTestId('auth-cancel').click()
    await settled(page)
    await expect(auth1.locator('.done-mask')).toBeVisible()
    await snap(page, 'A04-步骤4-取消验证', auth1)
    const afterCancel = await ledger(page)
    expect(afterCancel.orders).toEqual([])
    expect(afterCancel.debit_balance).toBe(ledgerPot.debit_balance)

    // 第二单：仍选罐，改用正确支付密码 → 成功，只从罐扣 ¥269
    const second = await shoesToCheckout(page)
    await second.checkout.getByTestId('funding-picker').locator('.opt', { hasText: '心愿罐' }).click()
    const potCard2 = await generateConfirm(page, second.checkout)
    const auth2 = await confirmToAuth(page, potCard2)
    await auth2.getByTestId('auth-use-pay_password').click()
    await auth2.getByLabel('支付密码').fill(demoPayPassword)
    await auth2.getByRole('button', { name: '验证支付密码' }).click()
    await settled(page)
    const receipt = cards(page, 'receipt-card').last()
    await expect(receipt).toContainText('269')
    await expect(receipt).toContainText('心愿罐')
    await expect(receipt).toContainText('支付密码')
    await snap(page, 'A04-步骤5-改用支付密码付款成功回执', receipt)
    const paid = await ledger(page)
    const shopOrders = paid.orders.filter((o) => o.domain === 'shop')
    expect(shopOrders).toHaveLength(1)
    expect(shopOrders[0].source_ref).toBe(pot.source_ref)
    expect(shopOrders[0].amount_fen).toBe(26900)
    expect(paid.debit_balance).toBe(ledgerPot.debit_balance)

    // 第三单：借记卡，支付密码连续输错到上限 → 零扣款（REQ-0009 触发安全保护）
    const third = await shoesToCheckout(page)
    const potEnd = (await ok(page, 'GET', `/api/scene/funding-sources?operation=shop.buy&ref=${encodeURIComponent(third.quote.quote_ref)}`))
      .sources.find((x) => x.type === 'pot')
    const debitCard3 = await generateConfirm(page, third.checkout)
    await expect(debitCard3).toContainText('本人借记卡')
    const auth3 = await confirmToAuth(page, debitCard3)
    await auth3.getByTestId('auth-use-pay_password').click()
    for (let i = 0; i < 3 && await auth3.getByLabel('支付密码').isVisible(); i += 1) {
      await auth3.getByLabel('支付密码').fill('111111')
      await auth3.getByRole('button', { name: '验证支付密码' }).click()
      await settled(page)
      await page.waitForTimeout(300)
    }
    await expect(auth3.locator('.done-mask')).toBeVisible()
    await snap(page, 'A04-步骤6-支付密码错到上限', auth3)
    const end = await ledger(page)
    expect(end.orders.filter((o) => o.domain === 'shop')).toHaveLength(1)
    expect(end.debit_balance).toBe(paid.debit_balance)
    expect(end.spend_count).toBe(paid.spend_count)

    // 资金验证值不进聊天、回执和订单数据（A05 同条）
    const chatText = await page.locator('body').innerText()
    const orderDetail = await ok(page, 'GET', `/api/scene/orders/${shopOrders[0].order_id}`)
    expect(chatText).not.toContain(demoPayPassword)
    expect(JSON.stringify(orderDetail)).not.toContain(demoPayPassword)
    evidence('A04-证据', { ledger_before: ledger0, ledger_after_pot_deposit: ledgerPot, h05_first_quote: h05,
      proposals: proposals.map((x) => ({ source_ref: x.req.source_ref, request_id: x.req.request_id, action_id: x.res.action_id, level: x.res.card?.level })),
      reuse_old_card_confirm: reuse, ledger_after_cancel: afterCancel, ledger_after_password_pay: paid, pot_after_pay: potEnd,
      ledger_after_password_fail_to_limit: end, order_detail: orderDetail,
      password_in_chat_text: chatText.includes(demoPayPassword), password_in_order: JSON.stringify(orderDetail).includes(demoPayPassword) })
  })

  test('A05 资料授权：拒绝向餐厅分享地址只留公开候选 → 拒绝向票方分享实名不能购票 → 其他接收方的许可不能复用 → 账本不变', async ({ page }) => {
    test.setTimeout(150_000)
    await open(page)
    const ledger0 = await ledger(page)
    const disclosures = []
    page.on('response', async (r) => {
      if (r.url().includes('/api/scene/disclosures') && r.request().method() === 'POST') {
        try { disclosures.push({ req: r.request().postDataJSON(), status: r.status(), res: await r.json() }) } catch { /* 忽略 */ }
      }
    })

    // 餐厅：拒绝分享精确地址
    const deadline = lunchDeadline()
    await say(page, `帮我点午餐外卖，预算40元，最晚${hhmm(deadline)}送达`)
    const food = cards(page, 'food-scene-card').last()
    await food.getByRole('button', { name: /^鸡肉饭，含配送费 36 元/ }).click()
    await food.getByTestId('food-pick').getByRole('button', { name: '核对价格' }).click()
    const sheet = page.getByTestId('address-sheet').filter({ visible: true })
    await expect(sheet).toContainText('午间厨房')
    await snap(page, 'A05-步骤1-向餐厅分享地址的许可弹层')
    await sheet.getByRole('button', { name: '不分享', exact: true }).click()
    await expect(sheet).toBeHidden()
    await expect(food.getByTestId('withheld-note')).toContainText('你没有同意向 午间厨房 分享地址，这份餐不能下单。候选仍可查看。')
    await expect(food.getByTestId('food-quote')).toHaveCount(0)
    await expect(food.getByRole('button', { name: '去确认' })).toHaveCount(0)
    await snap(page, 'A05-步骤2-拒绝分享地址后只留候选', food.getByTestId('withheld-note'))
    const foodDeny = disclosures.find((d) => d.req.recipient === 'food')
    expect(foodDeny.res.status).toBe('withheld')
    expect(foodDeny.res.grant_ref).toBeFalsy()
    expect(foodDeny.req.subject_ref ?? null).toBeNull()

    // 票方：拒绝分享实名
    await say(page, '三天后去杭州出差，14:00到会场，预算380元')
    const trip = cards(page, 'trip-card').last()
    const tripId = await tripIdOf(page)
    await trip.getByTestId('trip-option').filter({ hasText: 'G7301' }).first().click()
    const qs = page.getByTestId('trip-quote-sheet').filter({ visible: true })
    await qs.getByTestId('trip-disclosure').getByRole('button', { name: '不同意' }).click()
    await expect(qs.getByTestId('trip-disclosure')).toContainText('你没有同意分享实名信息，不能购票')
    await expect(qs.getByRole('button', { name: /^购票/ })).toBeDisabled()
    await snap(page, 'A05-步骤3-拒绝分享实名后不能购票')
    const travelDeny = disclosures.find((d) => d.req.recipient === 'travel')
    expect(travelDeny.res.status).toBe('withheld')
    await page.locator('.van-overlay').filter({ visible: true }).first().click({ position: { x: 20, y: 20 } })

    const uiDisclosures = [...disclosures] // 以下是测试直接调接口，不算界面发出的
    // 其他接收方的许可不能复用：拿网购的地址许可去给餐厅、给票方报价
    const addr = (await ok(page, 'GET', '/api/scene/profile-refs?kind=address')).items[0].ref
    const shopGrant = await ok(page, 'POST', '/api/scene/disclosures', { recipient: 'shop', purpose: 'delivery', fields: ['address'],
      subject_ref: addr, context_ref: 'S303', allow: true, request_id: `a05-${Date.now()}` })
    const option = (await ok(page, 'GET', `/api/scene/trips/${tripId}/options`)).options.find((o) => o.service_no === 'G7301')
    const foodItem = (await ok(page, 'POST', '/api/scene/food/options', { area_ref: 'office', budget_fen: 4000,
      deliver_before: `2026-10-30T${hhmm(deadline)}:00+08:00` })).eligible?.[0]
    const reuseFood = await api(page, 'POST', '/api/scene/food/quotes', { item_ref: foodItem?.item_ref || 'F11', spec: 'standard', quantity: 1,
      address_ref: addr, grant_ref: shopGrant.grant_ref, budget_fen: 4000, deliver_before: `2026-10-30T${hhmm(deadline)}:00+08:00` })
    const reuseTravel = await api(page, 'POST', `/api/scene/trips/${tripId}/quotes`, { offer_ref: option.offer_ref, class_ref: option.class_ref,
      intent: 'buy', passenger_ref: addr, grant_ref: shopGrant.grant_ref })
    expect(reuseFood.status).toBeGreaterThanOrEqual(400)
    expect(reuseTravel.status).toBeGreaterThanOrEqual(400)

    const end = await ledger(page)
    expect(end.orders).toEqual([])
    expect(end.debit_balance).toBe(ledger0.debit_balance)
    expect(end.spend_count).toBe(ledger0.spend_count)
    evidence('A05-证据', { ledger_before: ledger0, ledger_end: end,
      disclosures_from_ui: uiDisclosures.map((d) => ({ request: d.req, status: d.status, result: d.res })),
      shop_grant_for_reuse: shopGrant, reuse_shop_grant_for_food_quote: reuseFood, reuse_shop_grant_for_ticket_quote: reuseTravel })
  })

  test('A19 并发、恢复：重复点击只办一次 → 核身响应丢失后刷新按原单对账、重试不重复扣 → 两个标签页同时提交同一报价只生成一个动作', async ({ page, context }) => {
    test.setTimeout(240_000)
    await open(page)
    const ledger0 = await ledger(page)
    const hits = { proposals: 0, confirm: 0, verify: 0 }
    page.on('request', (r) => {
      if (r.method() !== 'POST') return
      if (r.url().includes('/api/scene/proposals')) hits.proposals += 1
      if (/\/api\/actions\/[^/]+\/confirm$/.test(r.url())) hits.confirm += 1
      if (/\/api\/auth\/challenges\/[^/]+\/verify$/.test(r.url())) hits.verify += 1
    })

    // 1. 重复点击：生成确认卡、确认、人脸各连点两次
    const { checkout } = await shoesToCheckout(page)
    const nConfirm = await cards(page, 'confirm-card').count()
    await checkout.getByRole('button', { name: '生成确认卡' }).dblclick()
    await expect(checkout).toContainText(/已按 .+ 生成确认卡/)
    await page.waitForTimeout(800)
    await expect(cards(page, 'confirm-card')).toHaveCount(nConfirm + 1)
    const confirm = cards(page, 'confirm-card').nth(nConfirm)
    const nAuth = await cards(page, 'auth-card').count()
    await confirm.getByRole('button', { name: '确认', exact: true }).dblclick()
    await expect(cards(page, 'auth-card')).toHaveCount(nAuth + 1)
    await page.waitForTimeout(800)
    await expect(cards(page, 'auth-card')).toHaveCount(nAuth + 1)
    const auth = cards(page, 'auth-card').nth(nAuth)
    const nReceipt = await cards(page, 'receipt-card').count()
    await auth.getByRole('button', { name: '模拟人脸识别' }).dblclick()
    await settled(page)
    await expect(cards(page, 'receipt-card')).toHaveCount(nReceipt + 1)
    await page.waitForTimeout(800)
    await expect(cards(page, 'receipt-card')).toHaveCount(nReceipt + 1)
    await snap(page, 'A19-步骤1-重复点击只出一张回执', cards(page, 'receipt-card').last())
    const afterDouble = await ledger(page)
    expect(afterDouble.orders).toHaveLength(1)
    expect(afterDouble.orders[0].amount_fen).toBe(26900)
    expect(yuanNum(ledger0.debit_balance) - yuanNum(afterDouble.debit_balance)).toBeCloseTo(269, 2)
    const clicks = { ...hits }

    // 2. 核身响应丢失（服务端已处理、浏览器没收到）→ 刷新 → 订单页按原单显示已扣款 → 重试不重复扣
    const deadline = lunchDeadline()
    await say(page, `帮我点午餐外卖，预算40元，最晚${hhmm(deadline)}送达`)
    const food = cards(page, 'food-scene-card').last()
    await food.getByRole('button', { name: /^鸡肉饭，含配送费 36 元/ }).click()
    await food.getByTestId('food-pick').getByRole('button', { name: '核对价格' }).click()
    await page.getByTestId('address-sheet').filter({ visible: true }).getByRole('button', { name: '允许分享并核价' }).click()
    await expect(food.getByTestId('food-quote').locator('.row.total')).toContainText('¥36')
    await food.getByRole('button', { name: '去确认' }).click()
    const foodConfirm = await generateConfirm(page, cards(page, 'checkout-card').last())
    const foodAuth = await confirmToAuth(page, foodConfirm)
    let lost = null
    await page.route(/\/api\/auth\/challenges\/[^/]+\/verify$/, async (route) => {
      const res = await route.fetch() // 请求真实到达后端并办完
      lost = { url: route.request().url(), status: res.status(), body: await res.json().catch(() => null) }
      await route.abort('connectionfailed') // 只是浏览器没收到响应
    })
    await foodAuth.getByRole('button', { name: '模拟人脸识别' }).click()
    await expect.poll(() => lost).not.toBeNull()
    await page.waitForTimeout(800)
    await snap(page, 'A19-步骤2-核身响应丢失时的界面', foodAuth)
    await page.unroute(/\/api\/auth\/challenges\/[^/]+\/verify$/)
    // 网络恢复后在原卡上再点一次：后端已办完，界面应按原单显示结果，不能说「已失效、请重新发起」
    const nReceipt2 = await cards(page, 'receipt-card').count()
    await foodAuth.getByRole('button', { name: '模拟人脸识别' }).click()
    await settled(page)
    await page.waitForTimeout(800)
    await snap(page, 'A19-步骤2b-恢复后原卡重试的界面', foodAuth)
    const retryUi = await foodAuth.innerText()
    const receiptsAfterRetry = await cards(page, 'receipt-card').count()
    expect(retryUi, '恢复后重试不应提示「验证已失效，请重新发起」（后端已扣款）').not.toContain('验证已失效，请重新发起')
    expect(receiptsAfterRetry > nReceipt2 || /原单|已扣款|付款成功/.test(retryUi), '恢复后应按原单给出已扣款结果').toBe(true)
    await refresh(page)
    await page.getByRole('button', { name: '订单', exact: true }).click()
    const orderSheet = page.getByTestId('order-sheet')
    const foodRow = orderSheet.getByTestId('order-list').locator('.ord', { hasText: '¥36' })
    await expect(foodRow).toHaveCount(1)
    await expect(foodRow).toContainText('银行')
    await snap(page, 'A19-步骤3-刷新后订单页按原单显示')
    expect(await foodRow.innerText(), '订单列表的机构状态应显示中文，不应是 accepted 等原始码值').not.toMatch(/\b(accepted|pending|delivering)\b/)
    await foodRow.click()
    await expect(orderSheet.getByTestId('order-bank')).toContainText(/已扣款|已付/)
    await snap(page, 'A19-步骤4-原单详情')
    await page.locator('.van-overlay').filter({ visible: true }).first().click({ position: { x: 20, y: 20 } })
    // 用同一个挑战再提交一次（模拟恢复后用户再点）：不能再办一次。后端对已通过的核身回放原结果（200 succeeded），
    // 或拒绝（非 200）；两种都不能产生新扣款，下面按账本核对只扣一次
    const retry = await api(page, 'POST', new URL(lost.url).pathname, { factor: 'face', value: 'face-ok:retry' })
    if (retry.status === 200) expect(retry.data?.status).toBe('succeeded')
    const afterLost = await ledger(page)
    const foodOrders = afterLost.orders.filter((o) => o.domain === 'food')
    expect(foodOrders).toHaveLength(1)
    expect(foodOrders[0].amount_fen).toBe(3600)
    expect(yuanNum(afterDouble.debit_balance) - yuanNum(afterLost.debit_balance)).toBeCloseTo(36, 2)

    // 3. 两个标签页（两个会话）同时提交同一报价：只生成一个动作，只扣一次
    const { quote } = await shoesToCheckout(page)
    const sessionA = await chatSession(page)
    const tab = await context.newPage()
    await tab.goto('/')
    await passEntryFace(tab)
    await say(tab, '你好')
    const sessionB = await chatSession(tab)
    expect(sessionB).not.toBe(sessionA)
    const body = (sid) => ({ operation: 'shop.buy', ref: quote.quote_ref, ref_version: quote.version, session_id: sid,
      request_id: `a19-${sid}`, source_ref: 'debit', grant_ref: quote.grant_ref })
    const [ra, rb] = await Promise.all([api(page, 'POST', '/api/scene/proposals', body(sessionA)),
      api(tab, 'POST', '/api/scene/proposals', body(sessionB))])
    const created = [ra, rb].filter((r) => r.status === 200).map((r) => r.data.action_id)
    expect(new Set(created).size).toBe(1)
    const winner = [ra, rb].find((r) => r.status === 200).data
    const ownerPage = ra.status === 200 && ra.data.action_id === winner.action_id ? page : tab
    const step = await ok(ownerPage, 'POST', `/api/actions/${winner.action_id}/confirm`, { digest: winner.digest })
    const ch = step.card
    const [va, vb] = await Promise.all([
      api(page, 'POST', `/api/auth/challenges/${ch.challenge_id}/verify`, { factor: 'face', value: `face-ok:${ch.digest}` }),
      api(tab, 'POST', `/api/auth/challenges/${ch.challenge_id}/verify`, { factor: 'face', value: `face-ok:${ch.digest}` })])
    const end = await ledger(page)
    const shopOrders = end.orders.filter((o) => o.domain === 'shop')
    expect(shopOrders).toHaveLength(2) // 第 1 步一单 + 本步一单
    expect(yuanNum(afterLost.debit_balance) - yuanNum(end.debit_balance)).toBeCloseTo(269, 2)
    await tab.close()
    evidence('A19-证据', { ledger_before: ledger0, request_counts_during_double_clicks: clicks, ledger_after_double_click: afterDouble,
      lost_verify_response_seen_by_server: lost, ui_after_in_place_retry: retryUi, receipt_cards_after_retry: { before: nReceipt2, after: receiptsAfterRetry },
      retry_verify_after_recovery: retry, ledger_after_lost_response: afterLost,
      two_tabs: { session_a: sessionA, session_b: sessionB, h06_a: ra, h06_b: rb, verify_a: va, verify_b: vb }, ledger_end: end,
      other_person: '未覆盖：e2e 后端为 AUTH_MODE=demo 单一演示身份；见后端用例 test_a19_two_sessions_one_purchase_and_owner_only_recovery' })
  })

  test('A20 保留既有计划：生日与工资提醒只提醒一次且界面可见 → 模糊生日只问缺项 → 草拟计划不点不购买、不存罐', async ({ page }) => {
    test.setTimeout(180_000)
    await open(page)
    const ledger0 = await ledger(page)

    // 1. 生日提醒：前端在确认卡办完（这里是取消）后调 H10，后端在 reminders 里给出 30 天内的家人生日
    const synced = page.waitForResponse((r) => r.url().endsWith('/api/plans/sync') && r.request().method() === 'POST')
    await say(page, '给我妈转500，备注生活费')
    const transfer = cards(page, 'confirm-card').last()
    await expect(transfer).toContainText('500.00')
    await transfer.getByRole('button', { name: '取消' }).click()
    const h10 = await (await synced).json()
    const birthday = (h10.reminders || []).filter((r) => r.type === 'birthday_reminder')
    expect(birthday).toHaveLength(1)
    await settled(page)
    await page.waitForTimeout(800)
    await snap(page, 'A20-步骤1-H10返回生日提醒后的界面')
    // 前端把每条提醒写成一句陈述句（sceneLabels.js reminderText）：「日历显示 X 月 X 日是家人生日，…」
    expect(await page.locator('.chat').getByText(/日历显示 .+是家人生日/).count(), '界面应展示 H10 返回的生日提醒').toBeGreaterThan(0)
    const h10Again = await ok(page, 'POST', '/api/plans/sync', { session_id: null })
    expect(h10Again.reminders).toEqual([])

    // 2. 工资提醒：快进跨过 11-10 发薪日（演示日历按日补账，到次日 11-11 时 11-10 的工资才入账），H15 返回一次；再快进、再同步都不重复
    const ff1 = await ok(page, 'POST', '/dev/fast-forward', { to: '2026-11-11T10:00:00' })
    const salary = (ff1.reminders || []).filter((r) => r.type === 'salary_reminder')
    expect(salary).toHaveLength(1)
    const ff2 = await ok(page, 'POST', '/dev/fast-forward', { hours: 1 })
    const h10Third = await ok(page, 'POST', '/api/plans/sync', { session_id: null })
    expect(ff2.reminders).toEqual([])
    expect(h10Third.reminders).toEqual([])
    await refresh(page)
    await snap(page, 'A20-步骤2-工资到账提醒在界面的呈现')
    // 注意：上面的快进由测试直接调 H15，提醒已被这次调用领走，界面拿不到；只有经界面快进（计划卡「快进」）时才会展示
    expect.soft(await page.locator('.chat').getByText(/工资已于 .+到账/).count(), '界面应展示工资到账提醒').toBeGreaterThan(0)

    // 3. 模糊生日：只问缺项
    await say(page, '下个月我老婆生日，帮我准备一下')
    let q = cards(page, 'clarify-card').last()
    // 一次只问一项：先问日期，预算下一张卡再问
    await expect(q).toContainText('日期')
    await snap(page, 'A20-步骤3-模糊生日先问日期', q)
    await say(page, '13号')
    q = cards(page, 'clarify-card').last()
    await expect(q).toContainText('礼物预算')
    await expect(q).not.toContainText('日期')
    await snap(page, 'A20-步骤4-补日期后只问预算', q)
    await say(page, '我老婆生日，预算300元')
    q = cards(page, 'clarify-card').last()
    await expect(q).toContainText('什么礼物')
    await expect(q).not.toContainText('预算')
    await say(page, '帮我买双鞋')
    const plan = cards(page, 'plan-card').last()
    await expect(plan).toBeVisible()
    await snap(page, 'A20-步骤5-生日备礼计划草稿未确认', plan)

    // 4. 不点击：不预购、不存罐
    await say(page, '我的心愿罐')
    const pots = cards(page, 'pots-card').last()
    await expect(pots).toContainText('还没有心愿罐')
    await snap(page, 'A20-步骤6-未同意不存罐', pots)
    const end = await ledger(page)
    expect(end.orders).toEqual([])
    const potTxns = (end.spend_items || []).filter((t) => /心愿罐/.test(t.name || '') || t.category === '心愿罐')
    expect(potTxns).toEqual([])
    const agentSpend = (end.spend_items || []).filter((t) => /鞋|花|礼/.test(t.name || ''))
    expect(agentSpend).toEqual([])
    evidence('A20-证据', { ledger_before: ledger0, h10_after_cancel: { reminders: h10.reminders, cards: (h10.cards || []).length },
      h10_second: h10Again, fast_forward_to_payday: { now: ff1.now, reminders: ff1.reminders, events: (ff1.events || []).length },
      fast_forward_again: { now: ff2.now, reminders: ff2.reminders }, h10_third: h10Third, ledger_end: end,
      pot_deposit_items: potTxns, note: '借记卡余额变化来自快进期间种子日历的工资、房租等固定流水，不含言行发起的支付', gift_spend_items: agentSpend })
  })
})
