// REQ-0007 验收 7.4：人工复演两期查账、低余额充值（A10、A11、A12、A13）。
// 不用 route mock，连 Playwright 自起的真实后端（规则模式，不调模型，DEMO_DATE=2026-10-30 种子）。
// 从聊天「帮我处理家里的水电」进入家庭水电卡，一直走到确认、模拟人脸核身、回执和机构到账。
// 演示时钟用 /dev/fast-forward 推进（每月 5 日查账、回执一分钟后到账、跨到下一期）。
// 机构侧的「账单更正」「原代扣受理」「储值上限调整」在产品里没有操作入口，用例直接改测试库模拟机构行为，
// 与后端 apps/api/tests/test_scene_utility_live.py 的做法一致。
// 截图和接口读回的证据写到 docs/acceptance/req07/7-utility/。
import { createHash } from 'node:crypto'
import { mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { DatabaseSync } from 'node:sqlite'
import { cards, confirmYellow, expect, say, test } from './helpers.js'

const EVIDENCE = fileURLToPath(new URL('../../../docs/acceptance/req07/7-utility/', import.meta.url))
mkdirSync(EVIDENCE, { recursive: true })

// 测试库路径：和 playwright.config.js 的算法一致
const API_PORT = Number(process.env.E2E_API_PORT || 8765)
const worktreeKey = createHash('sha1').update(fileURLToPath(new URL('..', import.meta.url))).digest('hex').slice(0, 8)
const TMP = process.env.E2E_TMP_DIR || join(tmpdir(), `saydo-e2e-${worktreeKey}-${API_PORT}`)
const DB_FILE = join(TMP, 'e2e.db')
const DEMO_UID = 1

function sql(text, ...params) {
  const db = new DatabaseSync(DB_FILE)
  try {
    db.exec('PRAGMA busy_timeout = 5000')
    const stmt = db.prepare(text)
    return /^\s*select/i.test(text) ? stmt.all(...params) : stmt.run(...params)
  } finally {
    db.close()
  }
}

// 证据
function save(name, data) {
  writeFileSync(join(EVIDENCE, `${name}.json`), `${JSON.stringify(data, null, 2)}\n`)
}
async function shot(target, name) {
  await target.screenshot({ path: join(EVIDENCE, `${name}.png`) })
}

// 带进入凭证调后端（与前端同一个标签页凭证）
async function api(page, path, { method = 'GET', body } = {}) {
  const token = await page.evaluate(() => JSON.parse(sessionStorage.getItem('saydo-entry') || 'null')?.token || '')
  const res = await page.request.fetch(path, {
    method, headers: { 'X-Entry-Token': token, 'content-type': 'application/json' },
    ...(body !== undefined ? { data: body } : {}),
  })
  let json = null
  try { json = await res.json() } catch { /* 空响应 */ }
  return { status: res.status(), body: json }
}
async function ok(page, path, opts) {
  const r = await api(page, path, opts)
  expect(r.status, `${path} → ${JSON.stringify(r.body)}`).toBeLessThan(300)
  return r.body
}

// 推进演示时钟并执行定时扫描，返回公共支付事件
async function forward(page, to) {
  const r = await page.request.post('/dev/fast-forward', { data: { to } })
  expect(r.ok()).toBeTruthy()
  const out = await r.json()
  return { now: out.now, events: out.events.filter((e) => e.domain === 'utility') }
}

const bill = (page, household, period) => ok(page, `/api/scene/utility/accounts/${household}/bills?period=${period}`)
  .then((r) => r.bills[0])
const meter = (page) => ok(page, '/api/scene/utility/meters/M06')
const orders = (page) => ok(page, '/api/scene/orders?domain=utility').then((r) => r.items)
const order = (page, id) => ok(page, `/api/scene/orders/${id}`)

// 银行账本：借记卡余额（账实一致）＋本人所有「生活缴费」交易
async function ledger(page) {
  const r = await page.request.get('/admin/ledger/check')
  expect(r.ok()).toBeTruthy()
  const { balanced, accounts } = await r.json()
  const debit = accounts.find((a) => a.id === 1)
  const utilityTxns = sql(`SELECT t.txn_no, t.direction, t.amount_fen, t.status, t.category, t.counterparty
    FROM transactions t JOIN accounts a ON a.id = t.account_id
    WHERE a.user_id = ? AND t.channel = 'agent' AND t.category = '生活缴费' ORDER BY t.id`, DEMO_UID)
  return { balanced, debit_balance_fen: debit.balance_fen, debit_ledger_fen: debit.ledger_fen, utility_txns: utilityTxns }
}

async function openUtility(page) {
  await say(page, '帮我处理家里的水电')
  const card = cards(page, 'utility-card').last()
  await expect(card).toBeVisible()
  await expect(card.getByTestId('utility-bills').locator('.skel')).toHaveCount(0)
  await expect(card.getByTestId('utility-meters').locator('.skel')).toHaveCount(0)
  return card
}

// 切到某一期（读 D07），用于重读账单
async function gotoPeriod(card, target) {
  const head = card.getByTestId('utility-bills').locator('.sec')
  for (let i = 0; i < 24; i += 1) {
    const text = (await head.textContent()) || ''
    const cur = text.split('· ')[1]?.trim()
    if (cur === target) break
    await card.getByRole('button', { name: cur < target ? '下一期' : '上一期' }).click()
    await expect(head).not.toHaveText(text)
  }
  await expect(head).toHaveText(`本期账单 · ${target}`)
  await expect(card.getByTestId('utility-bills').locator('.skel')).toHaveCount(0)
}
async function reread(card, target) {
  await card.getByRole('button', { name: '上一期' }).click()
  await expect(card.getByTestId('utility-bills').locator('.skel')).toHaveCount(0)
  await gotoPeriod(card, target)
}

// 付款卡 → 生成确认卡；返回新确认卡
async function generateConfirm(page, checkout, amount) {
  const before = await cards(page, 'confirm-card').count()
  await expect(checkout.getByRole('radio', { checked: true })).toHaveCount(1)
  await checkout.getByRole('button', { name: '生成确认卡' }).click()
  await expect(checkout).toContainText(/已按 .+ 生成确认卡/)
  const confirm = cards(page, 'confirm-card')
  await expect(confirm).toHaveCount(before + 1)
  const card = confirm.last()
  await expect(card).toContainText(amount)
  return card
}

// 确认 + 模拟人脸 → 回执
async function confirmAndFace(page, confirm) {
  const receipts = cards(page, 'receipt-card')
  const before = await receipts.count()
  await confirmYellow(page, confirm)
  await expect(receipts).toHaveCount(before + 1)
  return receipts.last()
}

const row = (card, ref) => card.locator(`[data-testid="bill-row"][data-ref="${ref}"]`)

test.describe('7.4 验收：两期查账与低余额充值（真实后端）', () => {
  test('A10 后付跨期：5 日两次扫描不重复 → 只缴 E11 ¥85 → 银行扣款与机构销账分别可查 → 下一期出新账单', async ({ page }) => {
    // 11-01 建「每月 5 日查账」规则（界面操作），然后到 11-05 连扫两次
    await forward(page, '2026-11-01T09:00')
    let card = await openUtility(page)
    const entry = await ok(page, '/api/scene/utility/accounts')
    await card.getByTestId('utility-rules').getByRole('button', { name: '去设置 ›' }).click()
    const rulesSheet = page.getByTestId('utility-rules-sheet').filter({ visible: true })
    await rulesSheet.getByRole('button', { name: '设置定时查账' }).click()
    const form = page.getByTestId('utility-rule-form').filter({ visible: true })
    await expect(form.getByRole('radio', { name: '5 号', exact: true })).toHaveAttribute('aria-checked', 'true')
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    await expect(rulesSheet.getByTestId('rule-row').first()).toContainText('每月 5 日查账')
    await expect(rulesSheet.getByTestId('rule-row').first()).toContainText('下次 11-05')
    await shot(rulesSheet, 'A10-01-建每月5日查账规则')
    await rulesSheet.evaluate((el) => el.closest('.van-popup')?.querySelector('.van-popup__close-icon')?.click())
    await expect(rulesSheet).toBeHidden()

    const scan1 = await forward(page, '2026-11-05T09:00')
    const scan2 = await forward(page, '2026-11-05T09:00')
    const before = await ledger(page)
    save('A10-01-11月5日两次扫描事件', { entry, scan1, scan2 })
    expect(scan1.events.map((e) => [e.bill_ref, e.period, e.due_fen]).sort()).toEqual([['E11', '2026-11', 8500], ['W11', '2026-11', 4200]])
    expect(scan2.events).toEqual([])
    const reminders = (await ok(page, '/api/scene/utility/rules')).reminders
    expect(reminders).toHaveLength(2)

    // 11-05 打开家庭水电卡：PRD「每月 5 日查 W11 ¥42、E11 ¥85」——本期应直接是 2026-11
    card = await openUtility(page)
    const accounts = await ok(page, '/api/scene/utility/accounts')
    save('A10-02-11月5日入口账期', accounts)
    await shot(card, 'A10-02-11月5日打开水电卡默认账期')
    await expect.soft(card.getByTestId('utility-bills').locator('.sec'), '5 日打开卡片，本期应为 5 日扫描提醒的 2026-11 账单').toHaveText('本期账单 · 2026-11')
    await gotoPeriod(card, '2026-11')
    const rows = card.getByTestId('bill-row')
    await expect(rows).toHaveCount(2)
    await expect(row(card, 'W11')).toContainText('¥42.00')
    await expect(row(card, 'W11')).toContainText('待缴')
    await expect(row(card, 'E11')).toContainText('¥85.00')
    await expect(row(card, 'E11')).toContainText('待缴')

    // 只选 E11
    await row(card, 'E11').click()
    await expect(card).toContainText('已选 1 笔，合计 ¥85.00')
    await shot(card, 'A10-03-只勾选E11')
    await card.getByTestId('bill-pay').click()
    await expect(row(card, 'E11')).toContainText('待确认')
    await expect(row(card, 'W11')).toContainText('待缴')
    const checkout = cards(page, 'checkout-card').last()
    await expect(checkout).toContainText('缴纳家庭电费')
    await expect(checkout).toContainText('¥85')
    await expect(cards(page, 'checkout-card')).toHaveCount(1) // 没选的 W11 不出付款卡
    const confirm = await generateConfirm(page, checkout, '85.00')
    await shot(confirm, 'A10-04-E11确认卡')
    expect(await orders(page)).toEqual([]) // 确认前零订单
    const receipt = await confirmAndFace(page, confirm)
    await expect(receipt).toContainText('85')
    await shot(receipt, 'A10-05-E11回执')

    // 受理后、机构回执前：银行已扣、机构处理中
    const [pendingOrder] = await orders(page)
    const pending = await order(page, pendingOrder.order_id)
    const afterPay = await ledger(page)
    const e11Processing = await bill(page, 'HH-E', '2026-11')
    const w11Untouched = await bill(page, 'HH-W', '2026-11')
    save('A10-03-E11受理后机构回执前', { order: pending, bill_E11: e11Processing, bill_W11: w11Untouched, ledger_before: before, ledger_after: afterPay })
    expect(pending.bank_state).toBe('paid')
    expect(pending.amount_fen).toBe(8500)
    expect(pending.provider_state).toBe('pending')
    expect(e11Processing.status).toBe('processing')
    expect(w11Untouched.status).toBe('unpaid')
    expect(afterPay.debit_balance_fen).toBe(before.debit_balance_fen - 8500)
    expect(afterPay.utility_txns).toHaveLength(1)
    expect(afterPay.utility_txns[0]).toMatchObject({ txn_no: pending.receipt_ref, direction: 'out', amount_fen: 8500, status: 'succeeded' })
    await reread(card, '2026-11')
    await expect(row(card, 'E11')).toContainText('机构处理中')
    await shot(card, 'A10-06-E11机构处理中')

    // 机构一分钟后回执；重放两次只记一次
    const settledReads = []
    for (let i = 0; i < 2; i += 1) {
      await forward(page, '2026-11-05T09:02')
      settledReads.push(await order(page, pendingOrder.order_id))
    }
    const afterSettle = await ledger(page)
    const e11Settled = await bill(page, 'HH-E', '2026-11')
    save('A10-04-E11机构销账后', { order_reads: settledReads, bill_E11: e11Settled, bill_W11: await bill(page, 'HH-W', '2026-11'), ledger: afterSettle, orders: await orders(page) })
    for (const s of settledReads) {
      expect(s.provider_state).toBe('settled')
      expect(s.receipt_ref).toBe(pending.receipt_ref)
    }
    expect(e11Settled).toMatchObject({ status: 'settled', order_id: pendingOrder.order_id })
    expect(afterSettle.utility_txns).toEqual(afterPay.utility_txns)
    expect(afterSettle.debit_balance_fen).toBe(afterPay.debit_balance_fen)
    await reread(card, '2026-11')
    await expect(row(card, 'E11')).toContainText('已销账')
    await expect(row(card, 'W11')).toContainText('待缴')
    await shot(card, 'A10-07-E11已销账W11仍待缴')

    // 已办记录：银行和机构分两栏
    await card.getByRole('button', { name: '已办记录 ›' }).click()
    const sheet = page.getByTestId('order-sheet').filter({ visible: true })
    await expect(sheet.locator('.ord')).toHaveCount(1)
    await expect(sheet.locator('.ord')).toContainText('银行 已扣款')
    await expect(sheet.locator('.ord')).toContainText('水电公司')
    await shot(sheet, 'A10-08-已办记录列表')
    await sheet.locator('.ord').click()
    await expect(sheet.getByTestId('order-list')).toHaveCount(0) // 等列表滑出、详情就位再截图
    await expect(sheet.getByTestId('order-bank')).toContainText('已扣款')
    await shot(sheet, 'A10-09-已办记录详情银行与机构分栏')
    await expect(sheet.getByTestId('order-provider'), '机构侧应显示中文「已销账」').toContainText('已销账')
    await sheet.evaluate((el) => el.closest('.van-popup')?.querySelector('.van-popup__close-icon')?.click())
    await expect(sheet).toBeHidden()

    // 跨期：12-05 扫描出 2026-12 新账单，再扫不重复
    const dec1 = await forward(page, '2026-12-05T09:00')
    const dec2 = await forward(page, '2026-12-05T09:00')
    const allReminders = (await ok(page, '/api/scene/utility/rules')).reminders
    const decBills = { W: await bill(page, 'HH-W', '2026-12'), E: await bill(page, 'HH-E', '2026-12') }
    const afterDec = await ledger(page)
    save('A10-05-12月5日跨期扫描', { scan1: dec1, scan2: dec2, reminders: allReminders, bills_2026_12: decBills,
      bill_E11: await bill(page, 'HH-E', '2026-11'), bill_W11: await bill(page, 'HH-W', '2026-11'), ledger: afterDec, orders: await orders(page) })
    expect(dec1.events.map((e) => [e.household_ref, e.period]).sort()).toEqual([['HH-E', '2026-12'], ['HH-W', '2026-12']])
    expect(dec1.events.every((e) => !['W11', 'E11'].includes(e.bill_ref))).toBe(true)
    expect(dec2.events).toEqual([])
    expect(new Set(allReminders.map((e) => e.event_key)).size).toBe(allReminders.length)
    expect(allReminders).toHaveLength(4)
    expect(afterDec.utility_txns).toEqual(afterPay.utility_txns)
    expect(await orders(page)).toHaveLength(1)

    card = await openUtility(page)
    await gotoPeriod(card, '2026-12')
    await expect(card.getByTestId('bill-row')).toHaveCount(2)
    await expect(card.getByTestId('bill-row').nth(0)).toContainText('¥44.00')
    await expect(card.getByTestId('bill-row').nth(1)).toContainText('¥88.00')
    await expect(card.getByTestId('bill-row').nth(0)).toContainText('待缴')
    await shot(card, 'A10-10-下一期2026-12新账单')
    await gotoPeriod(card, '2026-11')
    await expect(row(card, 'E11')).toContainText('已销账')
    await expect(row(card, 'W11')).toContainText('待缴')
  })

  test('A11 账单更正与原代扣：已销账/已代扣不可付；E11 v1 ¥85 在核身前更正为 v2 ¥92 → 旧卡作废、按 ¥92 重新确认；W11 核身前机构代扣受理 → 不再扣款', async ({ page }) => {
    await forward(page, '2026-11-05T09:00')
    const card = await openUtility(page)
    const session = await page.evaluate(() => document.querySelector('#app').__vue_app__._instance.setupState.sessionId)

    // 2026-09：水费已销账、电费机构原代扣已受理，均不可勾选；直接提交 H06 也被拒
    await gotoPeriod(card, '2026-09')
    const sepRows = card.getByTestId('bill-row')
    await expect(sepRows.nth(0)).toContainText('已销账')
    await expect(sepRows.nth(1)).toContainText('已有代扣 · 机构受理中')
    await expect(sepRows.nth(1)).toContainText('这笔由机构按原代扣协议扣款，言行不再发起付款。')
    await sepRows.nth(0).click()
    await sepRows.nth(1).click()
    await expect(card.getByTestId('bill-pay')).toBeDisabled()
    await shot(card, 'A11-01-2026-09已销账与原代扣不可勾选')
    const sepW = await bill(page, 'HH-W', '2026-09')
    const sepE = await bill(page, 'HH-E', '2026-09')
    const blocked = []
    for (const b of [sepW, sepE]) {
      blocked.push(await api(page, '/api/scene/proposals', { method: 'POST', body: {
        session_id: session, operation: 'utility.pay', ref: b.bill_ref, ref_version: b.version, source_ref: 'debit', request_id: `a11-${b.bill_ref}` } }))
    }
    save('A11-01-已销账与原代扣直接提交被拒', { bills: [sepW, sepE], responses: blocked })
    for (const r of blocked) {
      expect(r.status).toBe(409)
      expect(r.body.detail.code).toBe('BILL_NOT_PAYABLE')
    }

    // E11 v1 ¥85：勾选 → 付款卡 → 确认卡 → 点确认（待核身）
    await gotoPeriod(card, '2026-11')
    const v1 = await bill(page, 'HH-E', '2026-11')
    expect([v1.version, v1.due_fen]).toEqual([1, 8500])
    const before = await ledger(page)
    await row(card, 'E11').click()
    await card.getByTestId('bill-pay').click()
    const oldConfirm = await generateConfirm(page, cards(page, 'checkout-card').last(), '85.00')
    const challenges = cards(page, 'auth-card')
    const nChallenges = await challenges.count()
    await oldConfirm.getByRole('button', { name: '确认', exact: true }).click()
    await expect(challenges).toHaveCount(nChallenges + 1)
    const oldAuth = challenges.nth(nChallenges)
    await shot(oldConfirm, 'A11-02-E11-v1确认卡85元')

    // 机构在核身前把 E11 更正为 v2 ¥92
    sql('UPDATE scene_utility_bills SET version = 2, due_fen = 9200 WHERE user_id = ? AND bill_ref = ?', DEMO_UID, 'E11')
    await oldAuth.getByRole('button', { name: '模拟人脸识别' }).click()
    await expect(oldAuth).toContainText('验证已失效，请重新发起')
    await expect(cards(page, 'receipt-card')).toHaveCount(0)
    await shot(oldAuth, 'A11-03-v1核身作废')
    const afterInvalid = await ledger(page)
    expect(afterInvalid.debit_balance_fen).toBe(before.debit_balance_fen)
    expect(afterInvalid.utility_txns).toEqual([])
    expect(await orders(page)).toEqual([])

    // 卡片重读：显示 ~~¥85.00~~ ¥92.00 与更正说明，可重新勾选
    await reread(card, '2026-11')
    await expect(card.getByTestId('bill-corrected')).toHaveText('家庭电费账单已更正为 ¥92.00，原 ¥85.00 的确认卡已作废，请按新金额重新确认。')
    await expect(row(card, 'E11').locator('s.old')).toHaveText('¥85.00')
    await expect(row(card, 'E11')).toContainText('¥92.00')
    await shot(card, 'A11-04-E11更正为92元')
    const v2 = await bill(page, 'HH-E', '2026-11')
    save('A11-02-E11更正与v1作废', { v1, v2, ledger_before: before, ledger_after_invalid: afterInvalid })
    expect([v2.version, v2.due_fen, v2.status]).toEqual([2, 9200, 'unpaid'])

    // 按 v2 重新确认 → 核身 → 回执 ¥92
    await row(card, 'E11').click()
    await expect(card).toContainText('已选 1 笔，合计 ¥92.00')
    await card.getByTestId('bill-pay').click()
    const checkout2 = cards(page, 'checkout-card').last()
    await expect(checkout2).toContainText('¥92')
    await expect(checkout2).toContainText('v2')
    const newConfirm = await generateConfirm(page, checkout2, '92.00')
    await shot(newConfirm, 'A11-05-E11-v2确认卡92元')
    const receipt = await confirmAndFace(page, newConfirm)
    await expect(receipt).toContainText('92')
    await shot(receipt, 'A11-06-E11-v2回执92元')
    const [paid] = await orders(page)
    const afterV2 = await ledger(page)
    expect(paid.amount_fen).toBe(9200)
    expect(afterV2.debit_balance_fen).toBe(before.debit_balance_fen - 9200)
    expect(afterV2.utility_txns).toHaveLength(1)
    expect(afterV2.utility_txns[0].amount_fen).toBe(9200)
    await forward(page, '2026-11-05T09:02')
    const settled = await order(page, paid.order_id)
    expect(settled.provider_state).toBe('settled')
    await reread(card, '2026-11')
    await expect(row(card, 'E11')).toContainText('已销账')
    await expect(card.getByTestId('bill-corrected')).toHaveCount(0)

    // W11 ¥42：确认后、核身前机构原代扣受理 → 核身作废，不再跑银行支付
    const wBefore = await ledger(page)
    await row(card, 'W11').click()
    await card.getByTestId('bill-pay').click()
    const wConfirm = await generateConfirm(page, cards(page, 'checkout-card').last(), '42.00')
    const n2 = await challenges.count()
    await wConfirm.getByRole('button', { name: '确认', exact: true }).click()
    await expect(challenges).toHaveCount(n2 + 1)
    sql("UPDATE scene_utility_bills SET auto_debit_state = 'accepted' WHERE user_id = ? AND bill_ref = ?", DEMO_UID, 'W11')
    await challenges.nth(n2).getByRole('button', { name: '模拟人脸识别' }).click()
    await expect(challenges.nth(n2)).toContainText('验证已失效，请重新发起')
    const wRetry = await api(page, '/api/scene/proposals', { method: 'POST', body: {
      session_id: session, operation: 'utility.pay', ref: 'W11', ref_version: 1, source_ref: 'debit', request_id: 'a11-w11-retry' } })
    const wAfter = await ledger(page)
    await reread(card, '2026-11')
    await expect(row(card, 'W11')).toContainText('已有代扣 · 机构受理中')
    await shot(card, 'A11-07-W11原代扣受理后不可再付')
    save('A11-03-v2缴费与W11原代扣', { order_v2: settled, ledger_after_v2: afterV2, bill_E11: await bill(page, 'HH-E', '2026-11'),
      bill_W11: await bill(page, 'HH-W', '2026-11'), w11_retry: wRetry, ledger_after_w11: wAfter, orders: await orders(page) })
    expect(wRetry.status).toBe(409)
    expect(wRetry.body.detail.code).toBe('BILL_NOT_PAYABLE')
    expect(wAfter.debit_balance_fen).toBe(wBefore.debit_balance_fen)
    expect(wAfter.utility_txns).toEqual(wBefore.utility_txns)
    expect(await orders(page)).toHaveLength(1)
  })

  test('A12 表计充值：M06 ¥16、阈值 ¥20，选 ¥50 预计 ¥66 → 受理中查原单、重放两次 → 到账后实际读数 ¥66；错表和硬限停止，账本仅一笔', async ({ page }) => {
    await forward(page, '2026-11-05T09:00')
    let card = await openUtility(page)

    // 设低余额提醒 ¥20（界面）
    await card.getByTestId('utility-rules').getByRole('button', { name: '去设置 ›' }).click()
    const rulesSheet = page.getByTestId('utility-rules-sheet').filter({ visible: true })
    await rulesSheet.getByRole('button', { name: '设置低余额提醒' }).click()
    const form = page.getByTestId('utility-rule-form').filter({ visible: true })
    await form.getByLabel('余额低于多少元').fill('20')
    await expect(form.getByRole('radio', { name: /电表 M06/ })).toHaveAttribute('aria-checked', 'true')
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    await rulesSheet.evaluate((el) => el.closest('.van-popup')?.querySelector('.van-popup__close-icon')?.click())
    await expect(rulesSheet).toBeHidden()
    const meterRow = card.getByTestId('meter-row')
    await expect(meterRow).toContainText('电表 · 表号 M06')
    await expect(meterRow).toContainText('¥16.00')
    await expect(meterRow).toContainText('低于提醒值 ¥20')
    await shot(card, 'A12-01-M06余额16元低于提醒值20元')
    const initial = await meter(page)
    expect(initial).toMatchObject({ balance_fen: 1600, status: 'active' })

    // 错表：换成户号或不存在的表号，报价被拒
    const wrong = [
      await api(page, '/api/scene/utility/topup-quotes', { method: 'POST', body: { meter_ref: 'HH-E', version: initial.version, denom_fen: 5000 } }),
      await api(page, '/api/scene/utility/topup-quotes', { method: 'POST', body: { meter_ref: 'M99', version: initial.version, denom_fen: 5000 } }),
    ]
    expect(wrong.map((r) => r.status)).toEqual([404, 404])

    // 选 ¥50 → 预计 ¥66
    const before = await ledger(page)
    await meterRow.getByRole('button', { name: '充值' }).click()
    let sheet = page.getByTestId('utility-topup-sheet').filter({ visible: true })
    await expect(sheet.locator('.row', { hasText: '当前余额' })).toContainText('¥16.00')
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    const q = sheet.getByTestId('topup-quote')
    await expect(q).toContainText('充值金额¥50.00')
    await expect(q).toContainText('预计充值后余额¥66.00')
    await expect(sheet).toContainText('机构到账后会重新读表，以实际读数为准')
    await shot(sheet, 'A12-02-选50元预计66元')
    await sheet.getByTestId('topup-confirm').click()
    await expect(sheet).toBeHidden()
    const checkout = cards(page, 'checkout-card').last()
    await expect(checkout).toContainText('电表充值')
    await expect(checkout).toContainText('¥50')
    const confirm = await generateConfirm(page, checkout, '50.00')
    await expect(confirm).toContainText('16.00')
    await expect(confirm).toContainText('66.00')
    await shot(confirm, 'A12-03-充值确认卡')
    expect(await meter(page)).toEqual(initial) // 确认前表计不变
    const receipt = await confirmAndFace(page, confirm)
    await expect(receipt).toContainText('50')
    await shot(receipt, 'A12-04-充值回执')

    // 受理中：重放两次（时钟停在 09:00、再查原单），只读原单，余额仍是上次读数，再报价被拒
    const [o] = await orders(page)
    const pendingReads = []
    for (let i = 0; i < 2; i += 1) {
      await forward(page, '2026-11-05T09:00')
      const detail = await order(page, o.order_id)
      const m = await meter(page)
      const retry = await api(page, '/api/scene/utility/topup-quotes', { method: 'POST', body: { meter_ref: 'M06', version: initial.version, denom_fen: 5000 } })
      pendingReads.push({ order: detail, meter: m, retry_quote: retry })
      expect(detail).toMatchObject({ provider_state: 'pending', projected_balance_fen: 6600, bank_state: 'paid', amount_fen: 5000 })
      expect(detail.actual_balance_fen).toBeUndefined()
      expect(m).toMatchObject({ balance_fen: 1600, status: 'topup_pending', pending_topup: { amount_fen: 5000 } })
      expect(retry.status).toBe(409)
      expect(retry.body.detail).toMatchObject({ code: 'TOPUP_PENDING', ref: o.order_id })
    }
    const afterPay = await ledger(page)
    save('A12-01-充值受理中重放两次', { initial_meter: initial, wrong_meter_quotes: wrong, pending_reads: pendingReads, ledger_before: before, ledger_after_pay: afterPay })
    expect(afterPay.debit_balance_fen).toBe(before.debit_balance_fen - 5000)
    expect(afterPay.utility_txns).toHaveLength(1)

    // 原卡上再点充值：提示上一笔还在处理
    await meterRow.getByRole('button', { name: '充值' }).click()
    sheet = page.getByTestId('utility-topup-sheet').filter({ visible: true })
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(sheet.getByTestId('topup-stop')).toHaveText('上一笔充值还在处理，暂不能再充值。')
    await shot(sheet, 'A12-05-受理中再充值被拦')
    await sheet.evaluate((el) => el.closest('.van-popup')?.querySelector('.van-popup__close-icon')?.click())
    await expect(sheet).toBeHidden()

    // 新卡：电表行受理中、待到账，余额仍 ¥16.00
    card = await openUtility(page)
    const meterRow2 = card.getByTestId('meter-row')
    await expect(meterRow2).toContainText('¥16.00')
    await expect(meterRow2).toContainText('充值 · 银行已扣 · 机构受理中')
    await expect(meterRow2).toContainText('待到账')
    await expect(meterRow2).toContainText('余额仍是上次读数，到账后重新读表。')
    await expect(meterRow2.getByRole('button', { name: '充值' })).toHaveCount(0)
    await shot(card, 'A12-06-电表受理中待到账')
    await meterRow2.getByRole('button', { name: '查原单' }).click()
    const orderSheet = page.getByTestId('order-sheet').filter({ visible: true })
    await orderSheet.locator('.ord').first().click()
    await expect(orderSheet.getByTestId('order-list')).toHaveCount(0)
    await expect(orderSheet.getByTestId('order-bank')).toContainText('已扣款')
    await expect(orderSheet.getByTestId('order-pending')).toBeVisible()
    await shot(orderSheet, 'A12-07-受理中原单')

    // 到账：机构回执一分钟后，重放两次只入账一次
    const creditedReads = []
    for (let i = 0; i < 2; i += 1) {
      await forward(page, '2026-11-05T09:02')
      creditedReads.push({ order: await order(page, o.order_id), meter: await meter(page) })
    }
    await orderSheet.getByRole('button', { name: '刷新' }).click()
    await expect(orderSheet.getByTestId('order-pending')).toHaveCount(0)
    await shot(orderSheet, 'A12-08-到账后原单')
    await expect(orderSheet.getByTestId('order-provider'), '机构侧应显示中文「已到账」').toContainText('已到账')
    await orderSheet.evaluate((el) => el.closest('.van-popup')?.querySelector('.van-popup__close-icon')?.click())
    await expect(orderSheet).toBeHidden()
    await meterRow2.getByRole('button', { name: '刷新' }).click()
    await expect(meterRow2).toContainText('¥66.00')
    await expect(meterRow2).toContainText('实际读数 · 采集于 11-05 09:0')
    await expect(meterRow2).toContainText('已到账')
    await shot(card, 'A12-09-到账后实际读数66元')
    const afterCredit = await ledger(page)
    for (const r of creditedReads) {
      expect(r.order).toMatchObject({ provider_state: 'credited', projected_balance_fen: 6600, actual_balance_fen: 6600, receipt_ref: o.receipt_ref })
      expect(r.meter).toMatchObject({ balance_fen: 6600, status: 'active', version: initial.version + 1 })
      expect(r.meter.pending_topup).toBeUndefined()
      expect(r.meter.read_at).toBe(r.order.read_at)
    }
    expect(afterCredit.utility_txns).toEqual(afterPay.utility_txns)
    expect(afterCredit.debit_balance_fen).toBe(afterPay.debit_balance_fen)

    // 硬限：机构把储值上限调到 ¥100，¥66 + ¥50 超限，充值停止
    sql('UPDATE scene_utility_meters SET max_balance_fen = 10000 WHERE user_id = ? AND meter_ref = ?', DEMO_UID, 'M06')
    card = await openUtility(page)
    await card.getByTestId('meter-row').getByRole('button', { name: '充值' }).click()
    sheet = page.getByTestId('utility-topup-sheet').filter({ visible: true })
    await sheet.getByRole('radio', { name: '¥50.00' }).click()
    await expect(sheet.getByTestId('topup-stop')).toHaveText('充值 ¥50.00 后余额会超过储值上限 ¥100.00，充值已停止。可以选更小的面额。')
    await expect(sheet.getByTestId('topup-confirm')).toHaveCount(0) // 停止时主按钮隐藏（设计 §6.4）
    await shot(sheet, 'A12-10-超储值上限停止')
    const capped = await api(page, '/api/scene/utility/topup-quotes', { method: 'POST', body: { meter_ref: 'M06', version: initial.version + 1, denom_fen: 5000 } })
    const final = await ledger(page)
    save('A12-02-到账与硬限', { credited_reads: creditedReads, ledger_after_credit: afterCredit, cap_quote: capped, final_meter: await meter(page), ledger_final: final, orders: await orders(page) })
    expect(capped.status).toBe(422)
    expect(capped.body.detail.code).toBe('METER_BALANCE_LIMIT')
    expect(final.utility_txns).toEqual(afterPay.utility_txns)
    expect(await orders(page)).toHaveLength(1)
  })

  test('A13 周期规则：建规则、调阈值、暂停期间快进不出待办，恢复按当前读数去重；断开公共支付后旧回执保留，恢复立即查询；只设提醒不扣款', async ({ page }) => {
    await forward(page, '2026-11-05T09:00')
    let card = await openUtility(page)
    // 先缴一笔 W11，留下旧回执
    await gotoPeriod(card, '2026-11')
    await row(card, 'W11').click()
    await card.getByTestId('bill-pay').click()
    const receipt = await confirmAndFace(page, await generateConfirm(page, cards(page, 'checkout-card').last(), '42.00'))
    await expect(receipt).toContainText('42')
    await forward(page, '2026-11-05T09:02')
    const [paid] = await orders(page)
    expect((await order(page, paid.order_id)).provider_state).toBe('settled')
    const before = await ledger(page)

    // 建低余额提醒 ¥15（界面）→ 余额 ¥16 不触发；改阈值 ¥20；暂停
    await card.getByTestId('utility-rules').getByRole('button', { name: '去设置 ›' }).click()
    const rulesSheet = page.getByTestId('utility-rules-sheet').filter({ visible: true })
    await rulesSheet.getByRole('button', { name: '设置低余额提醒' }).click()
    const form = page.getByTestId('utility-rule-form').filter({ visible: true })
    await form.getByLabel('余额低于多少元').fill('15')
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    const ruleRow = rulesSheet.getByTestId('rule-row').filter({ hasText: '电表 M06' })
    await expect(ruleRow).toContainText('电表 M06 余额低于 ¥15 时提醒')
    // 扫描时刻设在 08:05：08:00 的扫描已过，之后改阈值不会落在同一秒的扫描点上
    const scanA = await forward(page, '2026-11-06T08:05')
    expect(scanA.events).toEqual([])
    await ruleRow.getByRole('button', { name: '修改' }).click()
    await form.getByLabel('余额低于多少元').fill('20')
    await form.getByTestId('rule-save').click()
    await expect(form).toBeHidden()
    await expect(ruleRow).toContainText('电表 M06 余额低于 ¥20 时提醒')
    const afterModify = await ok(page, '/api/scene/utility/rules')
    expect(afterModify.reminders).toEqual([]) // 阈值 ¥20 要等下一次 08:00 扫描
    await ruleRow.getByRole('button', { name: '暂停' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '已暂停，以后不会再检查电表余额' })).toBeVisible()
    await expect(ruleRow.locator('.van-tag')).toHaveText('已暂停')
    await shot(rulesSheet, 'A13-01-低余额规则已暂停')
    const pausedScan = await forward(page, '2026-11-08T09:00')
    const remindersPaused = (await ok(page, '/api/scene/utility/rules')).reminders
    expect(pausedScan.events).toEqual([])
    expect(remindersPaused).toEqual([])

    // 恢复：按当前读数出一条提醒；再快进不重复
    await ruleRow.getByRole('button', { name: '恢复' }).click()
    await expect(ruleRow.locator('.van-tag')).toHaveText('生效中')
    const remindersResumed = (await ok(page, '/api/scene/utility/rules')).reminders
    const resumedScan = await forward(page, '2026-11-09T09:00')
    await shot(rulesSheet, 'A13-02-恢复后生效中')
    await rulesSheet.evaluate((el) => el.closest('.van-popup')?.querySelector('.van-popup__close-icon')?.click())
    await expect(rulesSheet).toBeHidden()
    expect(remindersResumed).toHaveLength(1)
    expect(remindersResumed[0]).toMatchObject({ type: 'utility.low_balance', meter_ref: 'M06', balance_fen: 1600 })
    expect(resumedScan.events).toEqual([])
    expect((await ok(page, '/api/scene/utility/rules')).reminders).toEqual(remindersResumed)

    // 断开公共支付：卡片显示已断开，旧回执仍可查（stale），断开期间快进不出提醒
    const switchUrl = '/api/mcp/connections'
    const mod = (await ok(page, switchUrl)).items.find((i) => i.module === 'utility')
    const off = (await ok(page, `${switchUrl}/utility`, { method: 'PUT', body: { expected_version: mod.version, connected: false } })).item
    await card.getByRole('button', { name: '下一期' }).click()
    await expect(card.getByTestId('utility-disconnected')).toBeVisible()
    await shot(card, 'A13-03-公共支付已断开')
    const offScan = await forward(page, '2026-11-10T09:00')
    const stale = await order(page, paid.order_id)
    const offRules = await ok(page, '/api/scene/utility/rules')
    await card.getByRole('button', { name: '已办记录 ›' }).click()
    const orderSheet = page.getByTestId('order-sheet').filter({ visible: true })
    await orderSheet.locator('.ord').first().click()
    await expect(orderSheet.getByTestId('order-list')).toHaveCount(0)
    await expect(orderSheet.getByTestId('order-stale')).toBeVisible()
    await expect(orderSheet.getByTestId('order-bank')).toContainText('已扣款')
    await shot(orderSheet, 'A13-04-断开后旧回执保留')
    await orderSheet.evaluate((el) => el.closest('.van-popup')?.querySelector('.van-popup__close-icon')?.click())
    await expect(orderSheet).toBeHidden()
    expect(offScan.events).toEqual([])
    expect(stale).toMatchObject({ stale: true, receipt_ref: paid.receipt_ref, bank_state: 'paid' })
    expect(offRules.reminders).toEqual(remindersResumed)

    // 恢复连接并立即查询：卡片恢复，按当前读数去重，不补发断开期间的提醒
    await ok(page, `${switchUrl}/utility`, { method: 'PUT', body: { expected_version: off.version, connected: true } })
    await card.getByRole('button', { name: '重新查询' }).click()
    await expect(card.getByTestId('utility-disconnected')).toHaveCount(0)
    await expect(card.getByTestId('meter-row')).toContainText('¥16.00')
    const restored = (await ok(page, '/api/scene/utility/rules')).reminders
    const restoredScan = await forward(page, '2026-11-10T09:00')
    await shot(card, 'A13-05-恢复连接后重新查询')
    const after = await ledger(page)
    const fresh = await order(page, paid.order_id)
    save('A13-01-规则暂停恢复与断开', { scan_threshold_15: scanA, after_modify: afterModify, paused_scan: pausedScan, reminders_paused: remindersPaused, reminders_resumed: remindersResumed,
      resumed_scan: resumedScan, disconnected_scan: offScan, stale_order: stale, rules_when_off: offRules, reminders_restored: restored,
      restored_scan: restoredScan, order_after_restore: fresh, ledger_before_rules: before, ledger_after: after, orders: await orders(page) })
    expect(restored).toEqual(remindersResumed)
    expect(restoredScan.events).toEqual([])
    expect(fresh.stale).toBe(false)
    expect(fresh.receipt_ref).toBe(paid.receipt_ref)
    expect(after.utility_txns).toEqual(before.utility_txns) // 规则只提醒，不扣款
    expect(await orders(page)).toHaveLength(1)
  })
})
