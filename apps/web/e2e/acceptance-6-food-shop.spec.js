// REQ-0007 验收 6.4：浏览器从自然语言入口点餐、买鞋，走到确认、核身、回执，再退款。〔A06、A07、A08、A09〕
// 连 Playwright 自起的真实后端（规则模式，不调模型，DEMO_DATE 固定种子），不用 route mock。
// 例外只有一处：真实后端回执后不推 life_order 订单卡、对话里也没有查单入口（见验收记录「原路退款」），
// 退款用例为了让 LifeOrderCard 连真实 H12 / D21 / H06 走完，把「查一下刚才的订单」这一轮的真实对话响应里的卡片换成
// life_order（session_id、order_id 都是真实值），其余接口全部是真实后端。
//
// 夹具变化（售罄、库存版本变化）直接写测试数据库 scene_commerce_stock 表，等同「模拟缺货」：
// 后端 _read_stock 没有行时用夹具默认库存、版本 1；写入一行就改变库存或版本，删掉这一行就回到夹具。
//
// 证据：关键状态截图和账本、订单读回的 JSON 存到 docs/acceptance/req07/6-food-shop/。
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { cards, confirmYellow, expect, passEntryFace, say, test } from './helpers.js'
import { demoPayPassword } from './demo-pay-password.js'

const WEB_DIR = fileURLToPath(new URL('..', import.meta.url)) // apps/web/，和 playwright.config 算 worktreeKey 的路径一致
const EVIDENCE = fileURLToPath(new URL('../../../docs/acceptance/req07/6-food-shop/', import.meta.url))
mkdirSync(EVIDENCE, { recursive: true })

// 测试数据库：和 playwright.config 同一算法
const API_PORT = Number(process.env.E2E_API_PORT || 8765)
const worktreeKey = createHash('sha1').update(WEB_DIR).digest('hex').slice(0, 8)
const TMP = process.env.E2E_TMP_DIR || join(tmpdir(), `saydo-e2e-${worktreeKey}-${API_PORT}`)
const DB = join(TMP, 'e2e.db')
const venvPy = fileURLToPath(new URL('../../api/.venv/bin/python', import.meta.url))
const PY = existsSync(venvPy) ? venvPy : 'python3'

// 改夹具库存：available=null 表示删掉这一行（回到夹具默认库存、版本 1）
function setStock(key, available, version = 2) {
  const script = `
import sqlite3, sys
db, key, available, version = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
con = sqlite3.connect(db, timeout=10)
if available == 'null':
    con.execute('DELETE FROM scene_commerce_stock WHERE stock_key = ?', (key,))
else:
    con.execute('INSERT OR REPLACE INTO scene_commerce_stock (stock_key, available, version) VALUES (?, ?, ?)', (key, int(available), version))
con.commit()
`
  execFileSync(PY, ['-I', '-c', script, DB, key, available == null ? 'null' : String(available), String(version)])
}

test.use({ enter: false })
test.describe.configure({ timeout: 240_000 })

async function open(page) {
  await page.reload()
  await passEntryFace(page)
}

// 带登录 cookie 和进入凭证调真实后端
async function api(page, method, path, body) {
  const token = await page.evaluate(() => {
    try { return JSON.parse(sessionStorage.getItem('saydo-entry') || 'null')?.token || '' } catch { return '' }
  })
  const res = await page.request.fetch(path, {
    method, headers: { 'X-Entry-Token': token, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    data: body ? JSON.stringify(body) : undefined,
  })
  let data = null
  try { data = await res.json() } catch { data = await res.text() }
  return { status: res.status(), data }
}
const fenOf = (yuanStr) => Math.round(Number(String(yuanStr).replace(/,/g, '')) * 100)
async function balances(page) {
  const r = await api(page, 'GET', '/api/accounts')
  expect(r.status).toBe(200)
  return Object.fromEntries(r.data.map((a) => [`${a.name}·${a.tail}`, fenOf(a.balance)]))
}
const total = (b) => Object.values(b).reduce((s, v) => s + v, 0)
async function sceneOrders(page, domain) {
  const r = await api(page, 'GET', `/api/scene/orders?domain=${domain}`)
  expect(r.status).toBe(200)
  return r.data.items
}

// 截图：卡片截卡片，页面截可视区
async function shot(target, name) {
  if (typeof target.screenshot === 'function' && target.scrollIntoViewIfNeeded) {
    await target.scrollIntoViewIfNeeded()
    await target.screenshot({ path: join(EVIDENCE, `${name}.png`) })
  } else {
    await target.screenshot({ path: join(EVIDENCE, `${name}.png`) })
  }
}
function saveJson(name, obj) {
  writeFileSync(join(EVIDENCE, `${name}.json`), `${JSON.stringify(obj, null, 2)}\n`)
}

// 记下 H06 返回的确认卡编号和 digest，用来直接对旧确认卡调确认接口
function proposalRecorder(page) {
  const list = []
  page.on('response', async (r) => {
    if (!r.url().endsWith('/api/scene/proposals') || r.request().method() !== 'POST') return
    try {
      const body = await r.json()
      list.push({ status: r.status(), request: r.request().postDataJSON(), action_id: body.action_id, digest: body.digest,
        void_action_ids: body.card?.void_action_ids, amount: body.card?.amount })
    } catch { /* 非 JSON */ }
  })
  return list
}

// 取当前最后一张，并固定下来
async function latest(locator) {
  await expect(locator.first()).toBeVisible()
  return locator.nth((await locator.count()) - 1)
}

async function generateConfirm(page, checkout, amount) {
  const before = await cards(page, 'confirm-card').count()
  await expect(checkout.getByRole('radio', { checked: true })).toHaveCount(1)
  await checkout.getByRole('button', { name: '生成确认卡' }).click()
  await expect(checkout).toContainText(/已按 .+ 生成确认卡/)
  const confirm = cards(page, 'confirm-card')
  await expect(confirm).toHaveCount(before + 1)
  const mine = confirm.nth(before) // 固定到这一张：之后再出新确认卡也不漂移
  await expect(mine).toContainText(amount)
  return mine
}

// 用支付密码完成黄级核身
async function confirmWithPassword(page, card) {
  const challenges = cards(page, 'auth-card')
  const previous = await challenges.count()
  await card.getByRole('button', { name: '确认', exact: true }).click()
  await expect(challenges).toHaveCount(previous + 1)
  const auth = challenges.nth(previous)
  await auth.getByTestId('auth-use-pay_password').click()
  await auth.getByLabel('支付密码').fill(demoPayPassword)
  await auth.getByRole('button', { name: '验证支付密码' }).click()
}

// 把这一轮真实对话响应里的卡片换成 life_order（真实后端没有这个入口），其余字段原样
async function injectLifeOrder(page, text, orderId, domain) {
  await page.route('**/api/chat', async (route) => {
    const body = route.request().postDataJSON()
    if (body?.text !== text) return route.continue()
    const res = await route.fetch()
    const json = await res.json()
    json.cards = [{ type: 'life_order', order_id: orderId, domain }]
    await route.fulfill({ response: res, json })
  })
}

// ------------------------------------------------------------------------------------------------
// 外卖
// ------------------------------------------------------------------------------------------------
const FOOD_ASK = '帮我点午餐外卖，预算40元，最晚12:30送达'

async function foodCard(page) {
  await say(page, FOOD_ASK)
  const card = cards(page, 'food-scene-card').last()
  await expect(card).toBeVisible()
  return card
}

// 选一份餐 → 规格 → 核对价格（第一次弹分享地址）→ 本单报价
async function quoteMeal(page, card, name, specLabel) {
  await card.getByRole('button', { name: new RegExp(`^${name}，含配送费`) }).click()
  const pick = card.getByTestId('food-pick')
  await pick.getByRole('radio', { name: specLabel }).click()
  await pick.getByRole('button', { name: '核对价格' }).click()
  const sheet = page.getByTestId('address-sheet').filter({ visible: true })
  // 本卡已对这份餐分享过地址时不再弹层
  if (await sheet.isVisible({ timeout: 1500 }).catch(() => false)) {
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()
  }
}

test.describe('6.4 外卖（真实后端）', () => {
  test('A06 + A07：超时餐不可选、只浏览零扣款；核价前缺货回到候选，确认前库存变化旧报价不可付；正常夹具付 ¥36 一次，重复回调不重复扣款，已付与接单／配送分开可见', async ({ page }) => {
    const ev = { case: 'A06+A07', steps: [] }
    const proposals = proposalRecorder(page)
    await open(page)
    const b0 = await balances(page)
    ev.steps.push({ step: '初始余额', balances: b0 })

    // ---- A06 午餐比较 ----
    const card = await foodCard(page)
    await expect(card.getByTestId('food-deadline')).toHaveText('12:30')
    await expect(card.getByTestId('food-constraints')).toContainText('¥40 以内（含配送费）')
    await expect(card.getByTestId('food-badge')).toHaveText('可选 2 份')
    const ok = card.getByTestId('food-option')
    await expect(ok).toHaveCount(2)
    await expect(ok.filter({ hasText: '鸡肉饭' })).toContainText('¥36')
    await expect(ok.filter({ hasText: '鸡肉饭' })).toContainText('最晚 12:26 送达')
    await expect(ok.filter({ hasText: '蔬菜饭' })).toContainText('¥32')
    await expect(ok.filter({ hasText: '蔬菜饭' })).toContainText('最晚 12:29 送达')
    const late = card.getByTestId('food-excluded')
    await expect(late).toHaveCount(1)
    await expect(late).toContainText('面套餐')
    await expect(late).toContainText('¥32')
    await expect(late).toContainText('最晚 12:35 送达，晚于 12:30 截止')
    await expect(late).toHaveAttribute('aria-disabled', 'true')
    await shot(card, 'A06-1-午餐候选-两份可选一份超时')
    await late.click({ force: true }) // 强点超时项：不展开、不出规格
    await expect(card.getByTestId('food-pick')).toHaveCount(0)

    // 只浏览：展开鸡肉饭看规格，不核价
    await card.getByRole('button', { name: /^鸡肉饭，含配送费/ }).click()
    await expect(card.getByTestId('food-pick').getByRole('radio')).toHaveText(['常规', '少饭'])
    await shot(card, 'A06-2-只浏览-展开规格未核价')
    const b1 = await balances(page)
    const o1 = await sceneOrders(page, 'food')
    expect(b1).toEqual(b0)
    expect(o1).toHaveLength(0)
    expect(proposals).toHaveLength(0)
    ev.steps.push({ step: 'A06 只浏览后', balances: b1, food_orders: o1.length, proposals: proposals.length })
    await card.getByRole('button', { name: /^鸡肉饭，含配送费/ }).click() // 收起

    // ---- A07 核价前缺货：少饭售罄 ----
    setStock('food:F11:less_rice', 0)
    await quoteMeal(page, card, '鸡肉饭', '少饭')
    const note = card.getByTestId('change-note')
    await expect(note).toBeVisible()
    await expect(card.getByTestId('food-pick')).toHaveCount(0)
    await expect(card.getByTestId('food-quote')).toHaveCount(0)
    await expect(card.getByTestId('food-option')).toHaveCount(2) // 常规还有货，鸡肉饭仍可选
    await shot(card, 'A07-1-核价前少饭售罄-回到候选')
    ev.steps.push({ step: 'A07 核价前少饭售罄', change_note: await note.innerText(), balances: await balances(page),
      proposals: proposals.length })
    expect(await balances(page)).toEqual(b0)
    expect(proposals).toHaveLength(0)
    setStock('food:F11:less_rice', null)

    // ---- A07 核价后、确认前库存变化：旧报价不可付 ----
    await quoteMeal(page, card, '鸡肉饭', '常规')
    const quote = card.getByTestId('food-quote')
    await expect(quote).toContainText('鸡肉饭 · 常规 × 1')
    await expect(quote.locator('.row.total')).toContainText('¥36')
    await card.getByRole('button', { name: '去确认' }).click()
    const checkout1 = cards(page, 'checkout-card').last()
    await expect(checkout1).toContainText('¥36')
    const confirm1 = await generateConfirm(page, checkout1, '36.00')
    setStock('food:F11:standard', 10, 2) // 库存版本变化（等同别人刚买走一份后补货），旧报价的库存快照失效
    const authBefore = await cards(page, 'auth-card').count()
    await confirm1.getByRole('button', { name: '确认', exact: true }).click()
    // 确认后可能先出核身卡，核身后执行时才发现报价失效；也可能确认时就被拒
    await page.waitForTimeout(1500)
    if ((await cards(page, 'auth-card').count()) > authBefore) {
      await cards(page, 'auth-card').nth(authBefore).getByRole('button', { name: '模拟人脸识别' }).click()
      await page.waitForTimeout(1500)
    }
    await expect(cards(page, 'receipt-card').filter({ hasText: '36' })).toHaveCount(0)
    await shot(page, 'A07-2-确认前库存变化-旧报价不可付-页面')
    const b2 = await balances(page)
    const o2 = await sceneOrders(page, 'food')
    ev.steps.push({ step: 'A07 确认前库存变化后点确认', balances: b2, food_orders: o2.length,
      page_tail: (await page.locator('.msgs, main, body').first().innerText()).slice(-400) })
    expect(b2).toEqual(b0)
    expect(o2).toHaveLength(0)
    setStock('food:F11:standard', null)

    // ---- 正常夹具支付 ¥36 ----
    await card.getByRole('button', { name: '换一份' }).click()
    await expect(card.getByTestId('food-option')).toHaveCount(2)
    await quoteMeal(page, card, '鸡肉饭', '常规')
    await expect(card.getByTestId('food-quote').locator('.row.total')).toContainText('¥36')
    await card.getByRole('button', { name: '去确认' }).click()
    const checkout2 = cards(page, 'checkout-card').last()
    const confirm2 = await generateConfirm(page, checkout2, '36.00')
    await shot(confirm2, 'A07-3-正常夹具确认卡-36元')
    await confirmYellow(page, confirm2)
    const receipt = await latest(cards(page, 'receipt-card'))
    await expect(receipt).toContainText('36')
    await expect(receipt).toContainText('已扣款')
    await expect(receipt).toContainText('已接单')
    await shot(receipt, 'A07-4-回执-已扣款-已接单')
    const b3 = await balances(page)
    const o3 = await sceneOrders(page, 'food')
    expect(total(b0) - total(b3)).toBe(3600)
    expect(o3).toHaveLength(1)
    expect(o3[0]).toMatchObject({ amount_fen: 3600, bank_state: 'paid', source_ref: 'debit' })
    ev.steps.push({ step: '付款后', balances: b3, deducted_fen: total(b0) - total(b3), order: o3[0] })

    // ---- 重复回调：同一原单反复读 H12、反复快进扫描 ----
    const orderId = o3[0].order_id
    const reads = []
    for (let i = 0; i < 3; i += 1) reads.push((await api(page, 'GET', `/api/scene/orders/${orderId}`)).data.provider_state)
    const now = (await api(page, 'POST', '/dev/fast-forward', {})).data.now
    const day = now.slice(0, 10)
    const ff = []
    for (let i = 0; i < 2; i += 1) ff.push((await api(page, 'POST', '/dev/fast-forward', { to: `${day}T12:20:00` })).data.now)
    for (let i = 0; i < 2; i += 1) reads.push((await api(page, 'GET', `/api/scene/orders/${orderId}`)).data.provider_state)
    const b4 = await balances(page)
    const o4 = await sceneOrders(page, 'food')
    expect(b4).toEqual(b3)
    expect(o4).toHaveLength(1)
    expect(o4[0].provider_state).toBe('delivering')
    ev.steps.push({ step: '重复回调（H12 读 5 次、快进到 12:20 扫描 2 次）', provider_states: reads, fast_forward: ff,
      balances: b4, food_orders: o4.length, order: o4[0] })

    // 回执「查看原单」：银行和外卖两条状态分开写
    await receipt.getByRole('button', { name: /查看原单/ }).click()
    const sheet = page.getByTestId('order-sheet')
    await expect(sheet.getByTestId('order-detail')).toBeVisible()
    await expect(sheet.getByTestId('order-bank')).toContainText('已扣款')
    await shot(sheet, 'A07-5-原单详情-银行已扣款-外卖配送中')
    ev.steps.push({ step: '原单详情两条状态', bank: await sheet.getByTestId('order-bank').innerText(),
      provider: await sheet.getByTestId('order-provider').innerText() })
    // 产品缺陷：sceneLabels.js 的 PROVIDER_STATES.food 是空的，机构状态显示后端原码 delivering
    await expect(sheet.getByTestId('order-provider')).toContainText('配送中')
    saveJson('A06-A07-外卖-账本与订单', { ...ev, proposals })
  })

  test('原路退款（外卖）：付 ¥36 后取消，确认、核身，退款退回原借记卡', async ({ page }) => {
    const ev = { case: '外卖原路退款', steps: [] }
    const proposals = proposalRecorder(page)
    await open(page)
    const b0 = await balances(page)
    ev.steps.push({ step: '初始余额', balances: b0 })
    const card = await foodCard(page)
    await quoteMeal(page, card, '鸡肉饭', '常规')
    await card.getByRole('button', { name: '去确认' }).click()
    const confirm = await generateConfirm(page, cards(page, 'checkout-card').last(), '36.00')
    await confirmYellow(page, confirm)
    const receipt = await latest(cards(page, 'receipt-card'))
    await expect(receipt).toContainText('已扣款')
    const b1 = await balances(page)
    const [paid] = await sceneOrders(page, 'food')
    expect(total(b0) - total(b1)).toBe(3600)
    ev.steps.push({ step: '付款后', balances: b1, order: paid })

    // 浏览器入口核对：回执和原单详情里没有取消入口，对话问订单也只回午餐候选
    await receipt.getByRole('button', { name: /查看原单/ }).click()
    const sheet = page.getByTestId('order-sheet')
    await expect(sheet.getByTestId('order-detail')).toBeVisible()
    const cancelInSheet = await sheet.getByRole('button', { name: /取消|退款|退货/ }).count()
    await shot(sheet, '退款-1-原单详情没有取消入口')
    await page.locator('.van-popup__close-icon').filter({ visible: true }).click()
    await say(page, '取消刚才的午餐外卖订单')
    const lifeCardsNatural = await cards(page, 'life-order-card').count()
    await shot(page, '退款-2-对话说取消午餐订单-没有订单卡')
    ev.steps.push({ step: '浏览器入口核对', order_sheet_cancel_buttons: cancelInSheet, life_order_cards_from_chat: lifeCardsNatural })
    // 产品缺陷：回执后没有 life_order 订单卡，原单详情也没有取消按钮，浏览器里找不到取消入口
    expect.soft(cancelInSheet + lifeCardsNatural, '付款后浏览器里应有取消外卖的入口').toBeGreaterThan(0)

    // 补入口：把这一轮真实对话响应的卡片换成 life_order，之后 H12 / D21 / H06 / 确认 / 核身全部是真实后端
    await injectLifeOrder(page, '查一下刚才的午餐订单', paid.order_id, 'food')
    await say(page, '查一下刚才的午餐订单')
    const order = await latest(cards(page, 'life-order-card'))
    await expect(order.getByTestId('bank-lane')).toContainText('已扣款 ¥36')
    await expect(order.getByTestId('order-badge')).toHaveText('已接单')
    await order.getByRole('button', { name: '取消订单' }).click()
    const est = order.getByTestId('order-estimate')
    await expect(est).toContainText('餐厅还没开始制作，可以取消。')
    await expect(est.locator('.row', { hasText: '预计退回' })).toContainText('¥36')
    await expect(est.locator('.row', { hasText: '退回到' })).toContainText('借记卡')
    await shot(order, '退款-3-取消估算-退回36元到借记卡')
    await order.getByRole('button', { name: '提交取消' }).click()
    await expect(order.getByTestId('estimate-submitted')).toContainText('已生成取消确认卡')
    const refundConfirm = await latest(cards(page, 'confirm-card'))
    await expect(refundConfirm).toContainText('36')
    await expect(refundConfirm).toContainText('原支付账户')
    await shot(refundConfirm, '退款-4-取消确认卡-退款去向原支付账户')
    const receiptsBefore = await cards(page, 'receipt-card').count()
    await confirmYellow(page, refundConfirm)
    await expect(cards(page, 'receipt-card')).toHaveCount(receiptsBefore + 1)
    const refundReceipt = cards(page, 'receipt-card').nth(receiptsBefore)
    await expect(refundReceipt).toContainText('退款处理中')
    await shot(refundReceipt, '退款-5-退款回执-退款处理中')
    const b2 = await balances(page)
    ev.steps.push({ step: '退款确认后、刷新前', balances: b2 })

    await order.getByRole('button', { name: '刷新状态' }).click()
    await expect(order.getByTestId('bank-lane')).toContainText('已退款 ¥36')
    await expect(order.getByTestId('after-sale')).toContainText('¥36 已退回')
    await shot(order, '退款-6-订单卡-已退款36元')
    const b3 = await balances(page)
    const orders = await sceneOrders(page, 'food')
    expect(b3).toEqual(b0) // 退回原账户，余额回到付款前
    const parent = orders.find((o) => o.order_id === paid.order_id)
    const child = orders.find((o) => o.parent_order_id === paid.order_id)
    expect(parent).toMatchObject({ bank_state: 'refunded', refund_fen: 3600, source_ref: 'debit' })
    expect(child).toMatchObject({ operation: 'food.cancel', bank_state: 'refunded', refund_fen: 3600, source_ref: 'debit' })
    ev.steps.push({ step: '刷新后（H12 对账入账）', balances: b3, parent, refund_order: child })
    saveJson('退款-外卖-账本与订单', { ...ev, proposals })
  })
})

// ------------------------------------------------------------------------------------------------
// 网购
// ------------------------------------------------------------------------------------------------
async function quoteShoe(page, card, namePrefix, size) {
  await card.getByRole('button', { name: new RegExp(`^${namePrefix}`) }).click()
  const pick = card.getByTestId('shop-pick')
  await pick.getByRole('radio', { name: `${size} 码`, exact: true }).click()
  await pick.getByRole('button', { name: '填写收货地址并核价' }).click()
  const sheet = page.getByTestId('address-sheet').filter({ visible: true })
  if (await sheet.isVisible({ timeout: 1500 }).catch(() => false)) {
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()
  }
  return card.getByTestId('shop-quote')
}

test.describe('6.4 网购（真实后端）', () => {
  test('A08 + A09：S303 ¥269 → 换 S301 ¥329，旧确认卡作废且不可付；所选尺码售罄旧单不扣；新报价再确认实扣 ¥329；申请退货原路退款', async ({ page }) => {
    const ev = { case: 'A08+A09', steps: [] }
    const proposals = proposalRecorder(page)
    await open(page)
    const b0 = await balances(page)
    ev.steps.push({ step: '初始余额', balances: b0 })

    await say(page, '帮我网购一双350元以内、适合平时走路的步行鞋')
    const card = cards(page, 'shop-scene-card').last()
    await expect(card).toBeVisible()
    const opts = card.getByTestId('shop-option')
    await expect(opts).toHaveCount(2)
    await expect(opts.nth(0)).toContainText('透气健步鞋')
    await expect(opts.nth(0)).toContainText('¥269')
    await expect(opts.nth(1)).toContainText('轻跑运动鞋')
    await expect(opts.nth(1)).toContainText('¥329')
    await shot(card, 'A08-1-网购候选-269与329')
    const b1 = await balances(page)
    expect(b1).toEqual(b0)
    expect(await sceneOrders(page, 'shop')).toHaveLength(0)
    ev.steps.push({ step: 'A08 只浏览候选后', balances: b1, proposals: proposals.length })

    // ---- 先选 S303 40 码 → 确认卡 A ¥269 ----
    const q1 = await quoteShoe(page, card, '透气健步鞋', '40')
    await expect(q1).toContainText('40 码 × 1')
    await expect(q1.locator('.row.total')).toContainText('¥269')
    await card.getByRole('button', { name: '去确认' }).click()
    const confirmA = await generateConfirm(page, cards(page, 'checkout-card').last(), '269.00')
    await shot(confirmA, 'A08-2-S303-40码确认卡-269元')
    const propA = proposals.at(-1)

    // ---- 返回换 S301 41 码：重新分享地址 → 确认卡 B ¥329，确认卡 A 作废 ----
    await card.getByRole('button', { name: '换一款' }).click()
    await expect(card.getByTestId('shop-option')).toHaveCount(2)
    await card.getByRole('button', { name: /^轻跑运动鞋/ }).click()
    await card.getByTestId('shop-pick').getByRole('radio', { name: '41 码', exact: true }).click()
    await card.getByRole('button', { name: '填写收货地址并核价' }).click()
    const sheet = page.getByTestId('address-sheet').filter({ visible: true })
    await expect(sheet).toContainText('分享收货地址') // 换款要重新许可
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()
    const q2 = card.getByTestId('shop-quote')
    await expect(q2).toContainText('轻跑运动鞋')
    await expect(q2).toContainText('41 码 × 1')
    await expect(q2.locator('.row.total')).toContainText('¥329')
    await card.getByRole('button', { name: '去确认' }).click()
    const checkoutB = cards(page, 'checkout-card').last()
    await expect(checkoutB).toContainText('¥329')
    const confirmB = await generateConfirm(page, checkoutB, '329.00')
    const propB = proposals.at(-1)
    await shot(confirmB, 'A08-4-S301-41码确认卡B-329元')
    await page.waitForTimeout(1000)
    await shot(confirmA, 'A08-3-换款后旧确认卡A')
    const aText = await confirmA.innerText()
    const aHasConfirm = await confirmA.getByRole('button', { name: '确认', exact: true }).count()
    // 产品缺陷：H06 作废旧动作后，新确认卡不带 void_action_ids，旧卡在界面上仍可点
    await expect(confirmA).toContainText('作废')

    // 旧报价不可付：界面上点旧卡 A 的确认，再直接对 A 调确认接口
    const authCount = await cards(page, 'auth-card').count()
    let uiToast = ''
    if (aHasConfirm) {
      await confirmA.getByRole('button', { name: '确认', exact: true }).click()
      const toast = page.locator('.van-toast').filter({ visible: true })
      uiToast = await toast.innerText({ timeout: 5000 }).catch(() => '')
      await shot(page, 'A08-3b-点旧确认卡A的确认-被拒提示')
      await expect(toast).toHaveCount(0, { timeout: 8000 }) // 等提示消失，免得盖到下一张截图
    }
    expect(await cards(page, 'auth-card').count()).toBe(authCount) // 不出核身卡
    const oldPay = await api(page, 'POST', `/api/actions/${propA.action_id}/confirm`, { digest: propA.digest })
    expect(oldPay.status).toBeGreaterThanOrEqual(400)
    const b2 = await balances(page)
    expect(b2).toEqual(b0)
    ev.steps.push({ step: '换款后旧确认卡 A：界面状态与点确认、直接调确认接口', action_A: propA, action_B: propB,
      card_A_text: aText, card_A_confirm_buttons: aHasConfirm, ui_toast: uiToast, api_response: oldPay,
      balances: b2, shop_orders: (await sceneOrders(page, 'shop')).length })

    // ---- A09 所选尺码售罄：确认卡 B 不扣款 ----
    setStock('shop:S301:41', 0)
    const authBefore = await cards(page, 'auth-card').count()
    await confirmB.getByRole('button', { name: '确认', exact: true }).click()
    await page.waitForTimeout(1500)
    if ((await cards(page, 'auth-card').count()) > authBefore) {
      await cards(page, 'auth-card').nth(authBefore).getByRole('button', { name: '模拟人脸识别' }).click()
      await page.waitForTimeout(1500)
    }
    await expect(cards(page, 'receipt-card')).toHaveCount(0)
    await shot(page, 'A09-1-41码售罄后确认-旧单不扣-页面')
    const b3 = await balances(page)
    const o3 = await sceneOrders(page, 'shop')
    ev.steps.push({ step: 'A09 S301 41 码售罄后确认卡 B 点确认', balances: b3, shop_orders: o3.length,
      page_tail: (await page.locator('body').innerText()).slice(-400) })
    expect(b3).toEqual(b0)
    expect(o3).toHaveLength(0)
    setStock('shop:S301:41', null)

    // ---- 新报价再确认：S301 41 码 ¥329，支付密码核身 ----
    await card.getByRole('button', { name: '换一款' }).click()
    const q3 = await quoteShoe(page, card, '轻跑运动鞋', '41')
    await expect(q3.locator('.row.total')).toContainText('¥329')
    await card.getByRole('button', { name: '去确认' }).click()
    const confirmC = await generateConfirm(page, cards(page, 'checkout-card').last(), '329.00')
    await expect(confirmC).toContainText('S301')
    await expect(confirmC).toContainText('41')
    await confirmWithPassword(page, confirmC)
    const receipt = await latest(cards(page, 'receipt-card'))
    await expect(receipt).toContainText('329')
    await expect(receipt).toContainText('已扣款')
    await shot(receipt, 'A08-5-回执-S301-41码-实扣329元')
    const b4 = await balances(page)
    const [paid] = await sceneOrders(page, 'shop')
    expect(total(b0) - total(b4)).toBe(32900)
    expect(paid).toMatchObject({ amount_fen: 32900, bank_state: 'paid', source_ref: 'debit' })
    expect(paid.item).toMatchObject({ sku: 'S301', size: '41', quantity: 1 })
    ev.steps.push({ step: '新报价付款后', balances: b4, deducted_fen: total(b0) - total(b4), order: paid })

    // 浏览器入口核对：回执「查看原单」里有没有申请退货
    await receipt.getByRole('button', { name: /查看原单/ }).click()
    const sheetShop = page.getByTestId('order-sheet')
    await expect(sheetShop.getByTestId('order-detail')).toBeVisible()
    const returnInSheet = await sheetShop.getByRole('button', { name: /退货|取消|退款/ }).count()
    await shot(sheetShop, 'A09-1b-原单详情没有申请退货入口')
    await page.locator('.van-popup__close-icon').filter({ visible: true }).click()
    ev.steps.push({ step: '浏览器入口核对', order_sheet_return_buttons: returnInSheet,
      provider_text: await sheetShop.getByTestId('order-provider').innerText().catch(() => '') })
    expect.soft(returnInSheet, '付款后浏览器里应有申请退货的入口').toBeGreaterThan(0)

    // ---- A09 售后：查询取消条件并申请退货（补 life_order 入口，见文件头） ----
    await injectLifeOrder(page, '查一下刚才的网购订单', paid.order_id, 'shop')
    await say(page, '查一下刚才的网购订单')
    const order = await latest(cards(page, 'life-order-card'))
    await expect(order.getByTestId('bank-lane')).toContainText('已扣款 ¥329')
    await order.getByRole('button', { name: '申请退货' }).click()
    const est = order.getByTestId('order-estimate')
    await expect(est.locator('.row', { hasText: '预计退回' })).toContainText('¥329')
    await expect(est.locator('.row', { hasText: '退回到' })).toContainText('借记卡')
    await shot(order, 'A09-2-退货估算-退回329元到借记卡')
    await order.getByRole('button', { name: '提交退货申请' }).click()
    await expect(order.getByTestId('estimate-submitted')).toContainText('已生成退货确认卡')
    const refundConfirm = await latest(cards(page, 'confirm-card'))
    await expect(refundConfirm).toContainText('329')
    const receiptsBefore = await cards(page, 'receipt-card').count()
    await confirmYellow(page, refundConfirm)
    await expect(cards(page, 'receipt-card')).toHaveCount(receiptsBefore + 1)
    const refundReceipt = cards(page, 'receipt-card').nth(receiptsBefore)
    await expect(refundReceipt).toContainText('退款处理中')
    await shot(refundReceipt, 'A09-3-退货回执-退款处理中')
    await order.getByRole('button', { name: '刷新状态' }).click()
    await expect(order.getByTestId('bank-lane')).toContainText('已退款 ¥329')
    await expect(order.getByTestId('after-sale')).toContainText('¥329 已退回')
    await shot(order, 'A09-4-订单卡-已退款329元')
    const b5 = await balances(page)
    const orders = await sceneOrders(page, 'shop')
    expect(b5).toEqual(b0)
    const parent = orders.find((o) => o.order_id === paid.order_id)
    const child = orders.find((o) => o.parent_order_id === paid.order_id)
    expect(parent).toMatchObject({ bank_state: 'refunded', refund_fen: 32900, source_ref: 'debit' })
    expect(child).toMatchObject({ operation: 'shop.return', bank_state: 'refunded', refund_fen: 32900, source_ref: 'debit' })
    ev.steps.push({ step: '退货刷新后', balances: b5, parent, refund_order: child })
    saveJson('A08-A09-网购-账本与订单', { ...ev, proposals })
  })
})
