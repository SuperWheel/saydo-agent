// 家庭水电卡（REQ-0007 7.1–7.3，验收 A10–A13）。聊天回复和 /api/scene/utility/** 全部用 route mock，
// 字段、状态码、错误码和户号文字按真实后端（apps/api/app/scenes/utility*.py、chat.py）写：对话回的是带 scene=utility 的 clarify 卡，
// 金额取 PRD 示例（水费 ¥42、电费 ¥85 → v2 ¥92、M06 余额 ¥16、阈值 ¥20、面额 ¥30/¥50、预计 ¥66）。
// 入口卡不带账期，卡片使用 D06 返回的 current_period（P）。连真实后端的主路径见 req07-live.spec.js。
// 公共付款卡 scene_checkout 由 5 号包的 CheckoutCard 显示（data-testid=checkout-card），核对标题和金额；
// 推出的卡片字段从开发模式下 App 的 messages 里直接读出来断言（不改共享文件）。
// 水电卡自己不调 H06；付款卡挂上后会读 H05 付款来源（这里 mock 成一张借记卡）。查原单、已办记录打开订单弹层（H11 mock 空列表）。
import { expect, say, test } from './helpers'
import { addMonth } from '../src/scenes/utilityFormat.js'

const P = '2026-11' // D06 返回的入口账期
const P1 = addMonth(P, 1)
const P2 = addMonth(P, 2)

const json = (route, body, status = 200) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }).catch(() => {})
const err = (code, message, extra = {}) => ({ detail: { code, message, recoverable: true, ...extra } })
const delay = (ms) => new Promise((r) => { setTimeout(r, ms) })

// 含 +08:00 的 ISO 时间，min 分钟后
const isoIn = (min) => `${new Date(Date.now() + min * 60_000 + 8 * 3600_000).toISOString().slice(0, 19)}+08:00`

const ACCOUNTS = [
  { household_ref: 'HH-W', institution_ref: 'water', masked_label: '家庭水费 · 尾号11', billing_type: 'postpaid' },
  { household_ref: 'HH-E', institution_ref: 'electric', masked_label: '家庭电费 · 尾号11', billing_type: 'postpaid' },
  { household_ref: 'HH-P', institution_ref: 'electric', masked_label: '家庭预付电表 · 尾号06', billing_type: 'prepaid', meter_ref: 'M06' },
]
const DUE = '2026-12-20T23:59:00+08:00'
const bill = (ref, version, fen, extra = {}) => ({
  bill_ref: ref, household_ref: ref === 'b-w11' ? 'HH-W' : 'HH-E', version, period: P, due_at: DUE, due_fen: fen,
  status: 'unpaid', auto_debit_state: 'none', order_id: null, ...extra,
})
const METER = {
  meter_ref: 'M06', household_ref: 'HH-P', balance_fen: 1600, read_at: '2026-11-28T08:00:00+08:00', denoms_fen: [3000, 5000],
  max_balance_fen: 50000, custom_min_fen: 1000, version: 3, status: 'active',
}
const PENDING_METER = { ...METER, status: 'topup_pending',
  pending_topup: { amount_fen: 5000, accepted_at: '2026-11-28T10:29:00+08:00' } }
const MONTHLY = { rule_id: 'r1', scope_refs: ['HH-W', 'HH-E'], trigger: { type: 'monthly', day: 5 }, state: 'active',
  next_due_at: '2026-12-05T09:00:00+08:00', version: 1 }
const LOW = { rule_id: 'r2', scope_refs: ['M06'], trigger: { type: 'low_balance', threshold_fen: 2000, scan_time: '08:00' },
  state: 'active', next_due_at: '2026-11-29T08:00:00+08:00', version: 1 }
const FUNDING = { default_ref: 'debit', sources: [{ source_ref: 'debit', type: 'debit', masked_label: '本人借记卡 · 6411',
  available_fen: 1000000, eligible: true, reason: '' }] }
const quote = (denom, extra = {}) => ({
  quote_ref: `q-${denom}`, version: 1, provider_ref: 'electric', item_ref: 'M06', quantity: 1,
  base_fen: denom, fees_fen: 0, total_fen: denom, expires_at: isoIn(10), terms: '固定面额充值，以机构确认到账后的表计读数为准',
  required_grants: [], meter_ref: 'M06', meter_version: 3, household_ref: 'HH-P', module: 'utility', module_version: 1,
  operation: 'utility.topup', projected_balance_fen: 1600 + denom, ...extra,
})

// 装上 mock：handle(call, calls) 返回（或异步返回）[status, body] 覆盖默认；每条记录带响应 res。
// 返回请求记录、对 H06 的请求记录（应为空）和卡片
async function setup(page, handle = () => undefined) {
  const calls = []
  const forbidden = []
  page.on('request', (r) => { if (/\/api\/scene\/proposals/.test(r.url())) forbidden.push(r.url()) })
  await page.route(/\/api\/scene\/funding-sources\?/, (route) => json(route, FUNDING))
  const h11 = []
  await page.route(/\/api\/scene\/orders(\?.*)?$/, (route) => {
    h11.push(route.request().url())
    return json(route, { items: [], next_cursor: null })
  })
  await page.route('**/api/chat', (route) => json(route, {
    session_id: 's1', trace_id: 't1', reply: { text: '选择已绑定的后付户或预付电表。', source: 'template' },
    cards: [{ type: 'clarify', question: '选择已绑定的后付户或预付电表。', scene: 'utility', scene_data: { items: ACCOUNTS },
      options: ACCOUNTS.map((a) => ({ label: a.masked_label, selection: { type: 'scene_pick', ref: a.household_ref } })) }],
  }))
  await page.route('**/api/scene/utility/**', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname.replace('/api/scene/utility', '')
    const body = req.postData() ? JSON.parse(req.postData()) : undefined
    const call = { method: req.method(), path, period: url.searchParams.get('period'), body }
    calls.push(call)
    let out = await handle(call, calls)
    if (!out) {
      if (path === '/accounts') out = [200, { accounts: ACCOUNTS, current_period: P }]
      else if (path === '/accounts/HH-W/bills') out = [200, { bills: call.period === P ? [bill('b-w11', 1, 4200)] : [] }]
      else if (path === '/accounts/HH-E/bills') out = [200, { bills: call.period === P ? [bill('b-e11', 1, 8500)] : [] }]
      else if (path === '/meters/M06') out = [200, METER]
      else if (path === '/rules' && req.method() === 'GET') out = [200, { rules: [MONTHLY, LOW], reminders: [] }]
      else if (path === '/topup-quotes') out = [200, quote(body.denom_fen)]
      else out = [404, { detail: 'Not Found' }]
    }
    call.res = out[1]
    return json(route, out[1], out[0])
  })
  await say(page, '帮我处理家里的水电')
  const card = page.getByTestId('utility-card').last()
  await expect(card).toBeVisible()
  return { calls, forbidden, card, h11 }
}

const row = (card, ref) => card.locator(`[data-testid="bill-row"][data-ref="${ref}"]`)
const toast = (page, text) => page.locator('.van-toast').filter({ hasText: text })
// 推进聊天的 scene_checkout 卡片对象（开发模式下读 App 的 messages）
const pushedCards = (page) => page.evaluate(() => {
  const ms = document.querySelector('#app').__vue_app__._instance.setupState.messages
  // CheckoutCard 挂上后会在卡片对象上记 _checkout（进度）和 deadline_ms（按 expires_at 换算的本机到期时刻），不属于推出的卡片内容
  return JSON.parse(JSON.stringify(ms.flatMap((m) => m.cards || []).filter((c) => c.type === 'scene_checkout')
    .map(({ _checkout, deadline_ms, ...c }) => c)))
})
// 付款卡（CheckoutCard）显示的标题和金额
async function expectCheckout(page, i, title, money) {
  const c = page.getByTestId('checkout-card').nth(i)
  await expect(c.locator('.card-title')).toContainText(title)
  await expect(c.locator('.money')).toHaveText(money)
}
// 「查原单」「已办记录」：打开订单弹层，H11 按 domain=utility 查；看完关掉
async function expectOrders(page, h11) {
  const sheet = page.getByTestId('order-sheet')
  await expect(sheet).toBeVisible()
  await expect(sheet.getByTestId('order-list')).toBeVisible()
  await expect.poll(() => h11.at(-1)).toContain('domain=utility')
  await page.locator('.van-overlay').filter({ visible: true }).click({ position: { x: 20, y: 20 } })
  await expect(sheet).toBeHidden()
}
const payCard = (ref, version, fen, label, name) => ({
  type: 'scene_checkout', operation: 'utility.pay', ref, ref_version: version, title: `缴纳${name}`,
  amount_fen: fen, expires_at: DUE, rows: [['户号', label], ['账期', P], ['账单版本', `v${version}`]],
})

// 两笔合并的付款卡（W11 在前，按账单行顺序）
const MERGED = {
  type: 'scene_checkout', operation: 'utility.pay', title: '缴纳家庭水电费 · 2 笔', amount_fen: 12700, expires_at: DUE,
  items: [{ ref: 'b-w11', ref_version: 1 }, { ref: 'b-e11', ref_version: 1 }],
  lines: [
    { ref: 'b-w11', title: '家庭水费 · 尾号11', amount_fen: 4200, subtitle: '水务机构 · 账期 2026-11 · 账单版本 v1' },
    { ref: 'b-e11', title: '家庭电费 · 尾号11', amount_fen: 8500, subtitle: '供电机构 · 账期 2026-11 · 账单版本 v1' },
  ],
}

test.describe('家庭水电卡', () => {
  test('a 两笔账单、电表、规则摘要；只勾 E11 缴费 → 推出付款卡，E11 待确认、W11 仍可勾；重查后以 D07 为准（A10）', async ({ page }) => {
    const { forbidden, card, h11 } = await setup(page)
    await expect(card.locator('.card-title')).toContainText('家庭水电')
    await expect(card.locator('.card-title')).toContainText('公共支付')
    await expect(card).toContainText(`本期账单 · ${P}`)
    await expect(card.getByTestId('bill-row')).toHaveCount(2)
    await expect(row(card, 'b-w11')).toContainText('家庭水费 · 尾号11')
    await expect(row(card, 'b-w11')).toContainText('¥42.00')
    await expect(row(card, 'b-e11')).toContainText('家庭电费 · 尾号11')
    await expect(row(card, 'b-e11')).toContainText('¥85.00')
    await expect(row(card, 'b-e11')).toContainText('截止 12-20 · 待缴')
    await expect(row(card, 'b-e11').getByRole('checkbox')).toHaveAttribute('aria-label', `家庭电费 尾号11 ${P} 85 元 待缴`)

    const meter = card.getByTestId('meter-row')
    await expect(meter).toContainText('电表 · 表号 M06')
    await expect(meter).toContainText('¥16.00')
    await expect(meter).toContainText('尾号06 · 采集于 11-28 08:00')
    await expect(meter.locator('.van-tag', { hasText: '低于提醒值 ¥20' })).toBeVisible()
    await expect(meter.getByRole('button', { name: '充值' })).toBeVisible()

    const rules = card.getByTestId('rule-summary')
    await expect(rules).toHaveCount(2)
    await expect(rules.nth(0)).toContainText('每月 5 日查账 · 家庭水费、家庭电费')
    await expect(rules.nth(0)).toContainText('生效中')
    await expect(rules.nth(1)).toContainText('电表 M06 余额低于 ¥20 时提醒')
    await expect(card).toContainText('规则只查账和提醒，不会自动扣款。')
    await expect(card).toContainText('数据来源：公共支付（比赛模拟）· 金额由机构返回，非 AI 生成')

    const pay = card.getByTestId('bill-pay')
    await expect(pay).toHaveText('缴所选账单')
    await expect(pay).toBeDisabled()
    await row(card, 'b-e11').click()
    await expect(row(card, 'b-e11').getByRole('checkbox')).toHaveAttribute('aria-checked', 'true')
    await expect(card).toContainText('已选 1 笔，合计 ¥85.00')
    await expect(pay).toHaveText('缴所选 1 笔')
    await pay.click()

    await expect(page.getByTestId('checkout-card')).toHaveCount(1)
    await expectCheckout(page, 0, '缴纳家庭电费', '¥85.00')
    expect(await pushedCards(page)).toEqual([payCard('b-e11', 1, 8500, '家庭电费 · 尾号11', '家庭电费')])
    await expect(row(card, 'b-e11')).toContainText('待确认')
    await expect(row(card, 'b-e11').getByRole('checkbox')).toHaveAttribute('aria-disabled', 'true')
    await row(card, 'b-e11').click() // 已推出付款卡的账单不能再勾
    await expect(card).toContainText('已选 0 笔，合计 ¥0.00')
    await expect(row(card, 'b-w11').getByRole('checkbox')).toHaveAttribute('aria-disabled', 'false')
    await row(card, 'b-w11').click()
    await expect(card).toContainText('已选 1 笔，合计 ¥42.00')

    // 用户没确认付款卡（取消），重查 D07 仍是同版本 unpaid：以 D07 为准，又能勾
    await card.getByRole('button', { name: '下一期' }).click()
    await card.getByRole('button', { name: '上一期' }).click()
    await expect(card).toContainText(`本期账单 · ${P}`)
    await expect(row(card, 'b-e11')).not.toContainText('待确认')
    await expect(row(card, 'b-e11').getByRole('checkbox')).toHaveAttribute('aria-disabled', 'false')

    await card.getByRole('button', { name: '已办记录 ›' }).click()
    await expectOrders(page, h11)
    expect(forbidden).toEqual([])
  })

  test('a2 同时勾 W11 和 E11 → 合并成一张付款卡：items 带两笔 ref/version，逐笔明细 + 合计 2 笔（A10）', async ({ page }) => {
    const { forbidden, card } = await setup(page)
    await row(card, 'b-w11').click()
    await row(card, 'b-e11').click()
    await expect(card).toContainText('已选 2 笔，合计 ¥127.00')
    await expect(card).not.toContainText('每笔账单单独确认')
    await card.getByRole('button', { name: '缴所选 2 笔' }).click()
    await expect(page.getByTestId('checkout-card')).toHaveCount(1)
    await expectCheckout(page, 0, '缴纳家庭水电费 · 2 笔', '¥127.00')
    expect(await pushedCards(page)).toEqual([MERGED])
    const pay = page.getByTestId('checkout-card')
    await expect(pay.getByTestId('checkout-line')).toHaveCount(2)
    await expect(pay.getByTestId('checkout-line').nth(0)).toContainText('家庭水费 · 尾号11¥42.00水务机构 · 账期 2026-11 · 账单版本 v1')
    await expect(pay.getByTestId('checkout-line').nth(1)).toContainText('家庭电费 · 尾号11¥85.00供电机构 · 账期 2026-11 · 账单版本 v1')
    await expect(pay.getByTestId('checkout-sum')).toHaveText(/合计 2 笔\s*¥127\.00/)
    await expect(row(card, 'b-w11')).toContainText('待确认')
    await expect(row(card, 'b-e11')).toContainText('待确认')
    expect(forbidden).toEqual([])
  })

  test('a3 两笔合并：H06 只带 items → 一张确认卡逐笔列出 → 核身一次 → 回执每笔写银行已扣款和机构状态、原单号', async ({ page }) => {
    const { card } = await setup(page)
    const h06 = []
    // 后端 resolve_bills 的明细：按 ref 排序，title 是户名，subtitle「机构 · 账期 · vN」
    const LINES = [
      { ref: 'b-e11', title: '家庭电费 · 尾号11', subtitle: '供电机构 · 账期 2026-11 · v1', amount_fen: 8500 },
      { ref: 'b-w11', title: '家庭水费 · 尾号11', subtitle: '水务机构 · 账期 2026-11 · v1', amount_fen: 4200 },
    ]
    await page.route('**/api/scene/proposals', (route) => {
      h06.push(route.request().postDataJSON())
      return json(route, { action_id: 'A-9', digest: 'dg-A-9-0123456789', trace_id: 'T-9', card: {
        type: 'confirm', action_id: 'A-9', digest: 'dg-A-9-0123456789', title: '缴纳家庭水电费 · 2 笔',
        level: 'YELLOW', level_label: '需要确认', reasons: ['向公共事业机构付款'], amount: '127.00', amount_capital: '壹佰贰拾柒元整',
        amount_fen: 12700, items: LINES, rows: [['付款账户', '本人借记卡 · 6411']], fields: { operation: 'utility.pay' },
        auth_hint: '确认后默认进行人脸识别，也可改用支付密码。', expires_in_s: 300, status: 'pending',
      } })
    })
    await page.route(/\/api\/actions\/A-9\/confirm$/, (route) => json(route, { status: 'awaiting_auth', card: {
      type: 'auth', action_id: 'A-9', challenge_id: 'CH-9', digest: 'dg-A-9-0123456789', level: 'YELLOW', mode: 'any',
      summary: '缴纳家庭水电费 2 笔，共 127.00 元', attempts_left: 3, expires_in_s: 300,
      factors: [{ factor: 'face', label: '人脸识别（模拟）', passed: false }, { factor: 'pay_password', label: '支付密码', passed: false }],
    } }))
    await page.route('**/api/auth/challenges/CH-9/verify', (route) => json(route, { status: 'succeeded', card: {
      type: 'receipt', status: 'succeeded', status_label: '缴费成功', title: '银行已扣款 2 笔', amount: '127.00',
      amount_fen: 12700, txn_no: 'TXN-9', action_id: 'A-9', source: '核心系统（模拟）', watermark: '模拟回执 · 非真实交易', rows: [],
      items: [{ ...LINES[0], order_id: 'O-0001', provider_state: 'pending' }, { ...LINES[1], order_id: 'O-0002', provider_state: 'settled' }],
    } }))

    await row(card, 'b-w11').click()
    await row(card, 'b-e11').click()
    await card.getByRole('button', { name: '缴所选 2 笔' }).click()
    const pay = page.getByTestId('checkout-card')
    await pay.getByRole('button', { name: '生成确认卡' }).click()
    await expect.poll(() => h06.length).toBe(1)
    expect(h06[0]).toEqual({ operation: 'utility.pay', items: MERGED.items, session_id: 's1', source_ref: 'debit',
      request_id: expect.any(String) })

    const confirm = page.getByTestId('confirm-card')
    await expect(confirm.locator('.money')).toHaveText('¥127.00')
    await expect(confirm).toContainText('壹佰贰拾柒元整')
    await expect(confirm.getByTestId('confirm-line')).toHaveCount(2)
    await expect(confirm.getByTestId('confirm-line').nth(0)).toContainText('家庭电费 · 尾号11¥85.00供电机构 · 账期 2026-11 · v1')
    await expect(confirm.locator('.sum')).toHaveText(/合计 2 笔\s*¥127\.00/)
    await expect(confirm).toContainText('付款账户本人借记卡 · 6411')
    await expect(confirm.locator('.reasons')).toHaveText('确认后默认进行人脸识别，也可改用支付密码。')
    await confirm.getByRole('button', { name: '确认', exact: true }).click()
    await page.getByTestId('auth-card').getByRole('button', { name: '模拟人脸识别' }).click()

    const receipt = page.getByTestId('receipt-card')
    await expect(receipt.locator('.status')).toHaveText('银行已扣款 2 笔')
    const lines = receipt.getByTestId('receipt-line')
    await expect(lines).toHaveCount(2)
    await expect(lines.nth(0)).toContainText('供电机构 · 账期 2026-11 · v1 · 原单号 O-0001')
    await expect(lines.nth(0).locator('.van-tag')).toHaveText(['银行已扣款', '机构受理中'])
    await expect(lines.nth(1).locator('.van-tag')).toHaveText(['银行已扣款', '已销账'])
    await expect(receipt).not.toContainText('settled')
    await expect(receipt.getByRole('button', { name: '查看原单 ›' })).toHaveCount(0)
  })

  test('a4 两笔合并时一笔账单变了：H06 409 中文句子直接显示在付款卡上', async ({ page }) => {
    const { card } = await setup(page)
    await page.route('**/api/scene/proposals', (route) => json(route,
      { detail: '有账单在确认前发生变化，这次没有扣款，请重新勾选。' }, 409))
    await row(card, 'b-w11').click()
    await row(card, 'b-e11').click()
    await card.getByRole('button', { name: '缴所选 2 笔' }).click()
    const pay = page.getByTestId('checkout-card')
    await pay.getByRole('button', { name: '生成确认卡' }).click()
    await expect(pay.locator('.done-mask')).toHaveText('有账单在确认前发生变化，这次没有扣款，请重新勾选。')
    await expect(page.getByTestId('confirm-card')).toHaveCount(0)
  })

  test('b 已销账、代扣受理中不可勾；切到下一期未出账（A10、A11）', async ({ page }) => {
    const { forbidden, card, calls, h11 } = await setup(page, ({ path, period }) => {
      if (period !== P) return undefined
      if (path === '/accounts/HH-W/bills') return [200, { bills: [bill('b-w11', 1, 4200, { status: 'settled' })] }]
      if (path === '/accounts/HH-E/bills') return [200, { bills: [bill('b-e11', 1, 8500, { auto_debit_state: 'accepted' })] }]
      return undefined
    })
    await expect(row(card, 'b-w11')).toContainText('已销账')
    await expect(row(card, 'b-w11').getByRole('checkbox')).toHaveAttribute('aria-disabled', 'true')
    await expect(row(card, 'b-e11')).toContainText('已有代扣 · 机构受理中')
    await expect(row(card, 'b-e11')).toContainText('这笔由机构按原代扣协议扣款，言行不再发起付款。')
    await expect(row(card, 'b-e11').getByRole('checkbox')).toHaveAttribute('aria-disabled', 'true')
    await row(card, 'b-w11').click()
    await row(card, 'b-e11').click()
    await expect(card.getByTestId('bill-pay')).toBeDisabled()
    await row(card, 'b-e11').getByRole('button', { name: '查原单' }).click()
    await expectOrders(page, h11)

    await card.getByRole('button', { name: '下一期' }).click()
    await expect(card).toContainText(`本期账单 · ${P1}`)
    await expect(card).toContainText(`${P1} 的账单还没出。机构出账后，每月 5 日查账时会提醒你。`)
    await expect(card.getByTestId('bill-row')).toHaveCount(0)
    await card.getByRole('button', { name: '下一期' }).click() // 不设账期上限
    await expect(card).toContainText(`本期账单 · ${P2}`)
    expect(calls.filter((c) => c.period === P1)).toHaveLength(2)
    expect(forbidden).toEqual([])
  })

  test('c 账单更正：E11 v2 ¥92 可重新勾选，机构处理中不可勾，销账后不再提示（A11）', async ({ page }) => {
    let e11 = 0
    const { forbidden, card } = await setup(page, ({ path, period }) => {
      if (path === '/accounts/HH-E/bills' && period === P) {
        e11 += 1
        if (e11 === 1) return [200, { bills: [bill('b-e11', 1, 8500)] }]
        const status = ['unpaid', 'processing', 'settled'][Math.min(e11 - 2, 2)]
        return [200, { bills: [bill('b-e11', 2, 9200, { status })] }]
      }
      return undefined
    })
    await row(card, 'b-e11').click()
    await card.getByTestId('bill-pay').click()
    await expect(page.getByTestId('checkout-card')).toHaveCount(1)
    await expect(row(card, 'b-e11')).toContainText('待确认')

    await card.getByRole('button', { name: '下一期' }).click()
    await expect(card).toContainText(`本期账单 · ${P1}`)
    await card.getByRole('button', { name: '上一期' }).click()
    await expect(card).toContainText(`本期账单 · ${P}`)
    const note = card.getByTestId('bill-corrected')
    await expect(note).toHaveText('家庭电费账单已更正为 ¥92.00，原 ¥85.00 的确认卡已作废，请按新金额重新确认。')
    await expect(note).toHaveAttribute('role', 'status')
    await expect(row(card, 'b-e11').locator('s.old')).toHaveText('¥85.00')
    await expect(row(card, 'b-e11')).toContainText('¥92.00')
    await expect(row(card, 'b-e11')).not.toContainText('待确认')
    await expect(row(card, 'b-e11').getByRole('checkbox')).toHaveAttribute('aria-disabled', 'false')
    await row(card, 'b-e11').click()
    await expect(card).toContainText('已选 1 笔，合计 ¥92.00')
    await card.getByTestId('bill-pay').click()
    await expect(page.getByTestId('checkout-card')).toHaveCount(2)
    await expectCheckout(page, 1, '缴纳家庭电费', '¥92.00')
    expect((await pushedCards(page))[1]).toEqual(payCard('b-e11', 2, 9200, '家庭电费 · 尾号11', '家庭电费'))

    await card.getByRole('button', { name: '下一期' }).click()
    await card.getByRole('button', { name: '上一期' }).click()
    const electricity = row(card, 'b-e11')
    await expect(electricity).toContainText('截止 12-20 · 机构处理中')
    await expect(electricity).not.toContainText('待缴')
    await expect(electricity.getByRole('checkbox')).toHaveAttribute('aria-label', `家庭电费 尾号11 ${P} 92 元 机构处理中`)
    await expect(electricity.getByRole('checkbox')).toHaveAttribute('aria-disabled', 'true')
    await electricity.click()
    await expect(card.getByTestId('bill-pay')).toBeDisabled()

    // 机构已销账：更正说明和删除线不再出现
    await card.getByRole('button', { name: '下一期' }).click()
    await card.getByRole('button', { name: '上一期' }).click()
    await expect(row(card, 'b-e11')).toContainText('已销账')
    await expect(card.getByTestId('bill-corrected')).toHaveCount(0)
    await expect(row(card, 'b-e11').locator('s.old')).toHaveCount(0)
    expect(e11).toBe(4)
    expect(forbidden).toEqual([])
  })

  test('c2 同一账期两次读倒序返回：首读迟到的 v1 不会把已显示的 v2 回滚（A11）', async ({ page }) => {
    let e11 = 0
    let lateDone = false
    const { forbidden, card } = await setup(page, async ({ path, period }) => {
      if (path === '/accounts/HH-E/bills' && period === P) {
        e11 += 1
        if (e11 === 1) {
          await delay(2000)
          lateDone = true
          return [200, { bills: [bill('b-e11', 1, 8500)] }]
        }
        return [200, { bills: [bill('b-e11', 2, 9200)] }]
      }
      return undefined
    })
    await card.getByRole('button', { name: '下一期' }).click()
    await expect(card).toContainText(`${P1} 的账单还没出`)
    await card.getByRole('button', { name: '上一期' }).click()
    await expect(row(card, 'b-e11')).toContainText('¥92.00')
    expect(lateDone).toBe(false)
    await expect.poll(() => lateDone).toBe(true)
    await page.waitForTimeout(300)
    await expect(row(card, 'b-e11')).toContainText('¥92.00')
    await expect(row(card, 'b-e11')).not.toContainText('¥85.00')
    await expect(card.getByTestId('bill-corrected')).toHaveCount(0)
    expect(forbidden).toEqual([])
  })

  test('d 充值：选 ¥50 → 预计 ¥66 → 推付款卡，同一报价只推一次；报价过期重报；停止原因与重读分流（A12）', async ({ page }) => {
    let mode = 'ok'
    let meterOverride = null
    const { forbidden, card, calls } = await setup(page, ({ path }) => {
      if (path === '/meters/M06' && meterOverride) return [200, meterOverride]
      if (path !== '/topup-quotes') return undefined
      if (mode === 'changed') { mode = 'ok'; return [409, err('METER_UPDATED', '表计读数已更新，请重新报价', { current_version: 4 })] }
      if (mode === 'mismatch') return [422, err('METER_BINDING_MISMATCH', '机构表号与已核户号不匹配', { recoverable: false })]
      if (mode === 'cap') return [422, err('METER_BALANCE_LIMIT', '充值后超过机构储值上限', { recoverable: false })]
      if (mode === 'lost') return [422, err('TOPUP_UNAVAILABLE', '表计状态或所选面额不支持充值', { recoverable: false })]
      if (mode === 'pending') return [409, err('TOPUP_PENDING', '本表已有待到账充值，请查询原单', { ref: 'O-1' })]
      if (mode === 'other') return [422, err('METER_DAILY_LIMIT', '已达机构当日充值次数上限', { recoverable: false })]
      return undefined
    })
    const sheet = page.getByTestId('utility-topup-sheet')
    await card.getByTestId('meter-row').getByRole('button', { name: '充值' }).click()
    await expect(sheet).toBeVisible()
    await expect(sheet).toContainText('电表充值')
    await expect(sheet.locator('.row', { hasText: '表号' })).toContainText('M06')
    await expect(sheet.locator('.row', { hasText: '户号' })).toContainText('尾号06')
    await expect(sheet.locator('.row', { hasText: '当前余额' })).toContainText('¥16.00')
    await expect(sheet.locator('.row', { hasText: '采集时间' })).toContainText('11-28 08:00')
    await expect(sheet.getByRole('radio')).toHaveCount(2)
    await expect(sheet.getByTestId('topup-confirm')).toBeDisabled()

    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(sheet.getByRole('radio', { name: '¥50.00' })).toHaveAttribute('aria-checked', 'true')
    const q = sheet.getByTestId('topup-quote')
    await expect(q).toContainText('预计充值后余额¥66.00')
    await expect(q).toContainText('储值上限¥500.00')
    await expect(sheet).toContainText('预计值。机构到账后会重新读表，以实际读数为准。')
    const d09 = calls.filter((c) => c.path === '/topup-quotes').at(-1)
    expect(d09.body).toEqual({ meter_ref: 'M06', version: 3, denom_fen: 5000 })
    const go = sheet.getByTestId('topup-confirm')
    await expect(go).toHaveText('去确认 ¥50.00')
    await go.click()
    await expect(sheet).toBeHidden()
    await expect(page.getByTestId('checkout-card')).toHaveCount(1)
    await expectCheckout(page, 0, '电表充值', '¥50.00')
    expect(await pushedCards(page)).toEqual([{
      type: 'scene_checkout', operation: 'utility.topup', ref: 'q-5000', ref_version: 1, title: '电表充值',
      amount_fen: 5000, fees_fen: 0, expires_at: d09.res.expires_at,
      rows: [['表号', 'M06'], ['充值面额', '¥50.00'], ['预计充值后余额', '¥66.00']],
    }])

    // 再开一次选同一面额，后端给的还是同一报价：按钮禁用，不会再推
    await card.getByTestId('meter-row').getByRole('button', { name: '充值' }).click()
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(sheet.getByTestId('topup-quote')).toBeVisible()
    await expect(sheet.getByTestId('topup-confirm')).toBeDisabled()

    // 读数已更新（409 METER_UPDATED）：提示并重读 D08 + D09
    const meterReads = calls.filter((c) => c.path === '/meters/M06').length
    mode = 'changed'
    await sheet.getByRole('radio', { name: '¥30.00' }).click()
    await expect(sheet.getByTestId('topup-expired')).toHaveText('报价已过期，已按当前余额重新报价。')
    await expect(sheet.getByTestId('topup-quote')).toContainText('预计充值后余额¥46.00')
    expect(calls.filter((c) => c.path === '/meters/M06').length).toBe(meterReads + 1)
    await expect(sheet.getByTestId('topup-confirm')).toBeEnabled()

    mode = 'mismatch'
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    const stop = sheet.getByTestId('topup-stop')
    await expect(stop).toHaveText('表号 M06 和户号 尾号06 对不上，充值已停止。请核对户号后重新查询。')
    await expect(stop).toHaveAttribute('role', 'alert')
    await expect(sheet.getByTestId('topup-quote')).toHaveCount(0)
    await expect(sheet.getByTestId('topup-confirm')).toHaveCount(0)
    await expect(sheet.getByRole('button', { name: '关闭', exact: true })).toBeVisible()

    mode = 'cap'
    await sheet.getByRole('radio', { name: '¥30.00' }).click()
    await expect(stop).toHaveText('充值 ¥30.00 后余额会超过储值上限 ¥500.00，充值已停止。可以选更小的面额。')
    await expect(sheet.getByTestId('topup-confirm')).toHaveCount(0)
    mode = 'lost'
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(stop).toHaveText('表计状态或所选面额不支持充值')
    mode = 'pending'
    await sheet.getByRole('radio', { name: '¥30.00' }).click()
    await expect(stop).toHaveText('上一笔充值还在处理，暂不能再充值。')
    await expect(stop).toHaveAttribute('role', 'status')
    mode = 'other'
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(stop).toHaveText('已达机构当日充值次数上限')

    // 报价失效后重读 D08：原面额已不在 → 清空选择让用户重选，不调 D09
    meterOverride = { ...METER, denoms_fen: [3000], version: 4 }
    mode = 'changed'
    let quotes = calls.filter((c) => c.path === '/topup-quotes').length
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(sheet.getByTestId('topup-expired')).toHaveText('报价已过期，请重新选择面额。')
    await expect(sheet.getByRole('radio')).toHaveCount(1)
    await expect(sheet.getByRole('radio', { name: '¥30.00' })).toHaveAttribute('aria-checked', 'false')
    await expect(sheet.getByTestId('topup-confirm')).toBeDisabled()
    expect(calls.filter((c) => c.path === '/topup-quotes').length).toBe(quotes + 1)

    // 重读 D08 发现上一笔充值还在处理：停止，不调 D09，面额不能再选
    meterOverride = { ...PENDING_METER, version: 4 }
    mode = 'changed'
    quotes = calls.filter((c) => c.path === '/topup-quotes').length
    await sheet.getByRole('radio', { name: '¥30.00' }).click()
    await expect(stop).toHaveText('上一笔充值还在处理，暂不能再充值。')
    await expect(sheet.getByTestId('topup-confirm')).toHaveCount(0)
    await expect(sheet.getByRole('radio', { name: '¥30.00' })).toBeDisabled()
    expect(calls.filter((c) => c.path === '/topup-quotes').length).toBe(quotes + 1)
    await sheet.getByRole('button', { name: '关闭', exact: true }).click()
    await expect(sheet).toBeHidden()
    await expect(card.getByTestId('meter-row')).toContainText('充值 · 银行已扣 · 机构受理中')
    await expect(page.getByTestId('checkout-card')).toHaveCount(1)
    expect(forbidden).toEqual([])
  })

  test('d3 自定义金额：输入 80 → 面额取消选中、按 8000 分报价；不是整元、低于下限、超过上限不请求；后端 422 原文显示', async ({ page }) => {
    let reject = false
    const { card, calls } = await setup(page, ({ path }) => (path === '/topup-quotes' && reject
      ? [422, err('INVALID_DENOM', '自定义金额需为 10 元以上的整元金额', { recoverable: false })] : undefined))
    const sheet = page.getByTestId('utility-topup-sheet')
    await card.getByTestId('meter-row').getByRole('button', { name: '充值' }).click()
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(sheet.getByTestId('topup-quote')).toContainText('预计充值后余额¥66.00')
    const quotes = () => calls.filter((c) => c.path === '/topup-quotes')
    const custom = sheet.getByTestId('topup-custom')
    await expect(custom).toHaveAttribute('placeholder', '自定义金额')

    await custom.fill('80')
    await expect(sheet.getByRole('radio', { name: '¥50.00' })).toHaveAttribute('aria-checked', 'false')
    await expect(sheet.getByTestId('topup-quote')).toContainText('充值金额¥80.00')
    await expect(sheet.getByTestId('topup-quote')).toContainText('预计充值后余额¥96.00')
    expect(quotes().at(-1).body).toEqual({ meter_ref: 'M06', version: 3, denom_fen: 8000 })

    const n = quotes().length
    const errText = sheet.getByTestId('topup-custom-error')
    await custom.fill('12.5')
    await custom.press('Enter')
    await expect(errText).toHaveText('请输入整元金额，例如 80。')
    await custom.fill('5')
    await custom.press('Enter')
    await expect(errText).toHaveText('充值金额不能低于 ¥10.00。')
    await custom.fill('500')
    await custom.press('Enter')
    await expect(errText).toHaveText('充值后余额不能超过储值上限 ¥500.00，最多还能充 ¥484.00。')
    await expect(sheet.getByTestId('topup-confirm')).toBeDisabled()
    await page.waitForTimeout(700)
    expect(quotes().length).toBe(n)

    reject = true
    await custom.fill('100')
    await custom.press('Enter')
    await expect(sheet.getByTestId('topup-stop')).toHaveText('自定义金额需为 10 元以上的整元金额')
    reject = false
    await sheet.getByRole('button', { name: '关闭', exact: true }).click()
    await card.getByTestId('meter-row').getByRole('button', { name: '充值' }).click()
    await custom.fill('100')
    await custom.press('Enter')
    await expect(sheet.getByTestId('topup-quote')).toContainText('充值金额¥100.00')
    await sheet.getByTestId('topup-confirm').click()
    await expect(sheet).toBeHidden()
    const pushed = (await pushedCards(page)).at(-1)
    expect(pushed).toMatchObject({ operation: 'utility.topup', ref: 'q-10000', amount_fen: 10000,
      rows: [['表号', 'M06'], ['充值金额', '¥100.00'], ['预计充值后余额', '¥116.00']] })
  })

  test('d2 报价在屏幕上到期：每秒计时自动提示并重报，按钮按新报价可用（A12）', async ({ page }) => {
    let n = 0
    const { forbidden, card, calls } = await setup(page, ({ path, body }) => {
      if (path !== '/topup-quotes') return undefined
      n += 1
      return [200, quote(body.denom_fen, { quote_ref: `q-${n}`, version: n, expires_at: n === 1 ? isoIn(0.03) : isoIn(10) })]
    })
    const sheet = page.getByTestId('utility-topup-sheet')
    await card.getByTestId('meter-row').getByRole('button', { name: '充值' }).click()
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(sheet.getByTestId('topup-quote')).toBeVisible()
    await expect(sheet.getByTestId('topup-expired')).toHaveCount(0)
    const reads = calls.filter((c) => c.path === '/meters/M06').length
    await expect(sheet.getByTestId('topup-expired')).toHaveText('报价已过期，已按当前余额重新报价。', { timeout: 8000 })
    await expect.poll(() => n).toBe(2)
    expect(calls.filter((c) => c.path === '/meters/M06').length).toBe(reads + 1)
    await expect(sheet.getByTestId('topup-confirm')).toBeEnabled()
    await sheet.getByTestId('topup-confirm').click()
    await expect(sheet).toBeHidden()
    const [c] = await pushedCards(page)
    expect(c).toMatchObject({ operation: 'utility.topup', ref: 'q-2', ref_version: 2, amount_fen: 5000, fees_fen: 0 })
    expect(forbidden).toEqual([])
  })

  test('e 电表受理中：机构受理中、待到账、无充值；刷新到账 → ¥66.00 已到账、实际读数（A12）', async ({ page }) => {
    let meter = PENDING_METER
    const { forbidden, card, h11 } = await setup(page, ({ path }) => (path === '/meters/M06' ? [200, meter] : undefined))
    const m = card.getByTestId('meter-row')
    await expect(m).toContainText('¥16.00')
    await expect(m).toContainText('充值 · 银行已扣 · 机构受理中')
    await expect(m.locator('.van-tag', { hasText: '待到账' })).toBeVisible()
    await expect(m).toContainText('余额仍是上次读数，到账后重新读表。')
    await expect(m.getByRole('button', { name: '充值', exact: true })).toHaveCount(0)
    await m.getByRole('button', { name: '查原单' }).click()
    await expectOrders(page, h11)

    meter = { ...METER, status: 'topup_unknown' }
    await m.getByRole('button', { name: '刷新' }).click()
    await expect(m).toContainText('充值 · 银行已扣 · 机构结果待确认')
    await expect(m).toContainText('请按原单查询，查询期间不要重复充值。')
    await expect(m.getByRole('button', { name: '充值', exact: true })).toHaveCount(0)

    meter = { ...METER, balance_fen: 6600, read_at: '2026-11-28T10:30:00+08:00', version: 4 }
    await m.getByRole('button', { name: '刷新' }).click()
    await expect(m).toContainText('¥66.00')
    await expect(m).toContainText('实际读数 · 采集于 11-28 10:30')
    await expect(m.locator('.van-tag', { hasText: '已到账' })).toBeVisible()
    await expect(m.locator('.van-tag', { hasText: '低于提醒值' })).toHaveCount(0)
    await expect(m.getByRole('button', { name: '充值', exact: true })).toBeVisible()
    expect(forbidden).toEqual([])
  })

  test('f 规则：暂停、恢复、修改查账日、阈值原样回传，版本冲突重读（失败可重试）；只设提醒不扣款（A13）', async ({ page }) => {
    let rule = { ...MONTHLY }
    let low = { ...LOW, trigger: { ...LOW.trigger, threshold_fen: 2050 } }
    let conflict = false
    let failRead = false
    const { forbidden, card, calls } = await setup(page, ({ method, path, body }) => {
      if (path === '/rules' && method === 'GET') {
        if (failRead) { failRead = false; return [500, { detail: '规则服务暂时不可用' }] }
        return [200, { rules: [rule, low] }]
      }
      if (path === '/rules/r1' && method === 'PATCH') {
        if (conflict) {
          rule = { ...rule, trigger: { type: 'monthly', day: 8 }, version: rule.version + 1 }
          return [409, err('RULE_VERSION_CHANGED', '规则版本已变化，请刷新后修改', { current_version: rule.version })]
        }
        rule = { ...rule, ...(body.state ? { state: body.state } : {}), ...(body.trigger ? { trigger: body.trigger } : {}), version: rule.version + 1 }
        return [200, rule]
      }
      if (path === '/rules/r2' && method === 'PATCH') {
        low = { ...low, ...(body.trigger ? { trigger: body.trigger } : {}), version: low.version + 1 }
        return [200, low]
      }
      return undefined
    })
    await card.getByRole('button', { name: '管理 ›' }).click()
    const sheet = page.getByTestId('utility-rules-sheet')
    await expect(sheet).toContainText('规则只负责查账和提醒，不会自动扣款。每笔缴费和充值仍要你确认。')
    const rows = sheet.getByTestId('rule-row')
    await expect(rows).toHaveCount(2)
    await expect(rows.nth(0)).toContainText('每月 5 日查账')
    await expect(rows.nth(0)).toContainText('家庭水费 尾号11、家庭电费 尾号11 · 下次 12-05 09:00')
    await expect(rows.nth(1)).toContainText('电表 M06 余额低于 ¥20.50 时提醒')
    await expect(rows.nth(1)).toContainText('每天 08:00 检查 · 下次 11-29 08:00')
    await expect(sheet.getByRole('button', { name: '设置定时查账' })).toHaveCount(0)

    await rows.nth(0).getByRole('button', { name: '暂停' }).click()
    await expect(toast(page, '已暂停，以后不会再查账')).toBeVisible()
    expect(calls.at(-1)).toMatchObject({ method: 'PATCH', path: '/rules/r1', body: { expected_version: 1, state: 'paused' } })
    await expect(rows.nth(0).locator('.van-tag')).toHaveText('已暂停')
    await expect(rows.nth(0)).toContainText('已暂停 · 恢复后按当期账单重新查询')
    await expect(card.getByTestId('rule-summary').nth(0)).toContainText('已暂停')

    await rows.nth(0).getByRole('button', { name: '恢复' }).click()
    await expect(toast(page, '已恢复，下次 12-05 09:00')).toBeVisible()
    expect(calls.at(-1).body).toEqual({ expected_version: 2, state: 'active' })
    await expect(rows.nth(0).locator('.van-tag')).toHaveText('生效中')

    const form = page.getByTestId('utility-rule-form')
    await rows.nth(0).getByRole('button', { name: '修改' }).click()
    await expect(form).toContainText('修改定时查账')
    await expect(form.getByRole('radio', { name: '5 号', exact: true })).toHaveAttribute('aria-checked', 'true')
    await form.getByRole('radio', { name: '6 号', exact: true }).click()
    await expect(form).toContainText('保存后只查账和提醒，不会自动扣款。')
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    expect(calls.at(-1)).toMatchObject({ method: 'PATCH', path: '/rules/r1', body: { expected_version: 3, trigger: { type: 'monthly', day: 6 } } })
    await expect(rows.nth(0)).toContainText('每月 6 日查账')
    await expect(card.getByTestId('rule-summary').nth(0)).toContainText('每月 6 日查账 · 家庭水费、家庭电费')

    // 修改低余额提醒但没动阈值：原样回传 2050 分，不经过元的取整
    await rows.nth(1).getByRole('button', { name: '修改' }).click()
    await expect(form).toContainText('修改低余额提醒')
    await expect(form.getByLabel('余额低于多少元')).toHaveValue('20.5')
    await expect(form.getByText('请输入整数金额')).toHaveCount(0)
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    expect(calls.at(-1)).toMatchObject({ method: 'PATCH', path: '/rules/r2',
      body: { expected_version: 1, trigger: { type: 'low_balance', threshold_fen: 2050, scan_time: '08:00' } } })

    // 别处改过：PATCH 409 → 关表单、重读 D10；重读失败先显示「规则读取失败」并禁用修改和暂停，重试成功后显示说明
    conflict = true
    failRead = true
    const reads = calls.filter((c) => c.path === '/rules' && c.method === 'GET').length
    await rows.nth(0).getByRole('button', { name: '修改' }).click()
    await form.getByRole('radio', { name: '7 号', exact: true }).click()
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    const fail = sheet.getByTestId('rules-error')
    await expect(fail).toContainText('规则读取失败')
    await expect(rows.nth(0).getByRole('button', { name: '修改' })).toBeDisabled()
    await expect(rows.nth(0).getByRole('button', { name: '暂停' })).toBeDisabled()
    await fail.getByRole('button', { name: '重试' }).click()
    await expect(sheet.getByTestId('rules-notice')).toHaveText('这条规则已在别处修改，已显示最新设置。')
    await expect(fail).toHaveCount(0)
    expect(calls.filter((c) => c.path === '/rules' && c.method === 'GET').length).toBe(reads + 2)
    await expect(rows.nth(0)).toContainText('每月 8 日查账')
    await expect(rows.nth(0).getByRole('button', { name: '修改' })).toBeEnabled()
    expect(calls.some((c) => c.path === '/topup-quotes')).toBe(false) // 规则不碰付款
    expect(forbidden).toEqual([])
  })

  test('f2 新建低余额提醒：载荷不变的重试复用 request_id，载荷变了换新；阈值只收正整数（A13）', async ({ page }) => {
    let posts = 0
    const { forbidden, card, calls } = await setup(page, ({ method, path }) => {
      if (path === '/rules' && method === 'GET') return [200, { rules: [MONTHLY] }]
      if (path === '/rules' && method === 'POST') {
        posts += 1
        if (posts <= 2) return [500, { detail: '服务暂时不可用' }]
        return [200, { rule_id: 'r9', scope_refs: ['M06'], trigger: { type: 'low_balance', threshold_fen: 3000, scan_time: '08:00' },
          state: 'active', version: 1, next_due_at: '2026-11-29T08:00:00+08:00' }]
      }
      return undefined
    })
    const postBodies = () => calls.filter((c) => c.method === 'POST' && c.path === '/rules').map((c) => c.body)
    await expect(card.getByTestId('meter-row').locator('.van-tag', { hasText: '低于提醒值' })).toHaveCount(0)
    await card.getByRole('button', { name: '管理 ›' }).click()
    const sheet = page.getByTestId('utility-rules-sheet')
    await expect(sheet.getByRole('button', { name: '设置定时查账' })).toHaveCount(0)
    await sheet.getByRole('button', { name: '设置低余额提醒' }).click()
    const form = page.getByTestId('utility-rule-form')
    await expect(form).toContainText('设置低余额提醒')
    await expect(form.getByTestId('rule-save')).toBeDisabled()
    const input = form.getByLabel('余额低于多少元')
    await input.fill('20')
    await expect(form.getByRole('radio', { name: /电表 M06/ })).toHaveAttribute('aria-checked', 'true')
    await form.getByTestId('rule-save').click()
    await expect(toast(page, '服务暂时不可用')).toBeVisible()
    await expect.poll(() => postBodies().length).toBe(1)
    await expect(form.getByTestId('rule-save')).toBeEnabled()
    await form.getByTestId('rule-save').click()
    await expect.poll(() => postBodies().length).toBe(2)
    const [first, second] = postBodies()
    expect(first).toMatchObject({ scope_refs: ['M06'], trigger: { type: 'low_balance', threshold_fen: 2000, scan_time: '08:00' } })
    expect(typeof first.request_id).toBe('string')
    expect(first.request_id.length).toBeGreaterThan(0)
    expect(second.request_id).toBe(first.request_id)

    await input.fill('20.5')
    await expect(form.getByText('请输入整数金额')).toBeVisible()
    await expect(form.getByTestId('rule-save')).toBeDisabled()
    await input.fill('0')
    await expect(form.getByText('请输入整数金额')).toBeVisible()
    await input.fill('30')
    await expect(form.getByText('请输入整数金额')).toHaveCount(0)
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    const third = postBodies()[2]
    expect(third.trigger.threshold_fen).toBe(3000)
    expect(third.request_id).not.toBe(first.request_id)
    await expect(sheet.getByTestId('rule-row')).toHaveCount(2)
    await expect(sheet.getByRole('button', { name: '设置低余额提醒' })).toHaveCount(0)
    await expect(card.getByTestId('rule-summary').nth(1)).toContainText('电表 M06 余额低于 ¥30 时提醒')
    await expect(card.getByTestId('meter-row').locator('.van-tag', { hasText: '低于提醒值 ¥30' })).toBeVisible()
    expect(forbidden).toEqual([])
  })

  test('h 低余额规则已暂停：不显示「低于提醒值」', async ({ page }) => {
    const { card } = await setup(page, ({ method, path }) => (path === '/rules' && method === 'GET'
      ? [200, { rules: [MONTHLY, { ...LOW, state: 'paused' }] }] : undefined))
    await expect(card.getByTestId('rule-summary').nth(1)).toContainText('已暂停')
    await expect(card.getByTestId('meter-row')).toContainText('¥16.00')
    await expect(card.getByTestId('meter-row').locator('.van-tag', { hasText: '低于提醒值' })).toHaveCount(0)
  })

  test('g 公共支付已断开：说明 + 去设置提示；重新查询后恢复并回到入口账期（A13）', async ({ page }) => {
    let off = true
    let offBills = false
    const { forbidden, card, calls } = await setup(page, ({ path }) => {
      if (off && path === '/accounts') return [409, err('MODULE_DISCONNECTED', '需关联公共支付', { ref: 'utility', current_version: 2 })]
      if (offBills && path.endsWith('/bills')) return [409, err('MODULE_DISCONNECTED', '需关联公共支付', { ref: 'utility', current_version: 2 })]
      return undefined
    })
    const note = card.getByTestId('utility-disconnected')
    await expect(note).toHaveText('公共支付已断开，暂不能查账、缴费和充值。已设的规则会保留，恢复连接后按当期账单和当前读数重新查询。')
    await expect(card.getByTestId('utility-bills')).toHaveCount(0)
    await expect(card.getByTestId('utility-meters')).toHaveCount(0)
    await expect(card.getByTestId('utility-rules')).toHaveCount(0)
    const accounts = () => calls.filter((c) => c.path === '/accounts').length
    const before = accounts()
    await card.getByRole('button', { name: '去设置查看 MCP 连接' }).click()
    const settings = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
    await expect(settings.getByRole('tab', { name: 'MCP 连接', selected: true })).toBeVisible()
    await page.locator('.van-overlay').filter({ visible: true }).click({ position: { x: 20, y: 20 } })
    await expect(settings).toBeHidden()
    await expect.poll(accounts).toBe(before + 1) // 关掉设置自动重查一次，仍断开
    await expect(note).toBeVisible()
    await expect(card.getByRole('button', { name: '已办记录 ›' })).toBeVisible()

    off = false
    await card.getByRole('button', { name: '重新查询' }).click()
    await expect(note).toHaveCount(0)
    await expect(card.getByTestId('bill-row')).toHaveCount(2)
    await expect(card.getByTestId('meter-row')).toContainText('¥16.00')
    await expect(card.getByTestId('rule-summary')).toHaveCount(2)

    // 在别的账期断开：重新查询后账期回到入口账期
    offBills = true
    await card.getByRole('button', { name: '下一期' }).click()
    await expect(note).toBeVisible()
    offBills = false
    await card.getByRole('button', { name: '重新查询' }).click()
    await expect(card).toContainText(`本期账单 · ${P}`)
    await expect(card.getByTestId('bill-row')).toHaveCount(2)
    expect(forbidden).toEqual([])
  })
})
