import { cards, expect, say, test } from './helpers.js'

const transfer = '给我妈转500，备注生活费'
function wrongPin() {
  const pin = process.env.SAYDO_E2E_PIN
  return pin.slice(0, 5) + ((Number(pin[5]) + 1) % 10)
}

async function ledger(request) {
  const response = await request.get('/admin/ledger/check')
  expect(response.ok()).toBeTruthy()
  const { balanced, accounts } = await response.json()
  expect(balanced).toBe(true)
  const debit = accounts.find((account) => account.id === 1)
  expect(debit.balance_fen).toBe(debit.ledger_fen)
  return debit.balance_fen
}

async function actions(request) {
  const response = await request.get('/admin/actions')
  expect(response.ok()).toBeTruthy()
  return response.json()
}

async function openYellow(page, request) {
  await say(page, transfer)
  const confirm = cards(page, 'confirm-card')
  await expect(confirm).toContainText('500.00')
  await expect(confirm).toContainText('王*英')
  const [action] = await actions(request)
  expect(action.level).toBe('YELLOW')
  expect(action.status).toBe('pending')
  await confirm.getByRole('button', { name: '确认', exact: true }).click()
  const auth = cards(page, 'auth-card')
  await expect(auth.getByRole('button', { name: '模拟人脸识别' })).toBeVisible()
  expect((await actions(request))[0].status).toBe('awaiting_auth')
  return { action, auth }
}

for (const factor of ['face', 'pay_password']) {
  test('真实银行网页逐笔黄色转账，使用' + (factor === 'face' ? '扫脸' : '支付密码'), async ({ page, request }) => {
    const before = await ledger(request)
    const { action, auth } = await openYellow(page, request)
    expect(await ledger(request)).toBe(before)
    if (factor === 'face') {
      await auth.getByRole('button', { name: '模拟人脸识别' }).click()
    } else {
      await auth.getByTestId('auth-use-pay_password').click()
      const input = auth.getByLabel('支付密码', { exact: true })
      await expect(input).toHaveAttribute('type', 'password')
      const pin = process.env.SAYDO_E2E_PIN
      await input.fill(wrongPin())
      await auth.getByRole('button', { name: '验证支付密码' }).click()
      await expect(auth).toContainText('验证未通过')
      expect(await ledger(request)).toBe(before)
      await expect(cards(page, 'receipt-card')).toHaveCount(0)
      await input.fill(pin)
      await auth.getByRole('button', { name: '验证支付密码' }).click()
    }
    const receipt = cards(page, 'receipt-card')
    await expect(receipt).toContainText('转账成功')
    const proof = receipt.getByTestId('receipt-authorization')
    await expect(proof).toContainText('银行网页')
    await expect(proof).toContainText(factor === 'face' ? '人脸识别（模拟）' : '支付密码（演示）')
    await expect(proof).toContainText('已通过')
    expect(await ledger(request)).toBe(before - 50000)
    const final = await actions(request)
    expect(final.map(({ id, status }) => [id, status])).toEqual([[action.id, 'succeeded']])
    const events = await (await request.get('/admin/audit', { params: { trace_id: action.trace_id } })).json()
    expect(events.filter(e => e.event === 'action_confirmed')).toHaveLength(1)
    expect(events.filter(e => e.event === 'execution')).toHaveLength(1)
    expect(events.filter(e => e.event === 'auth_passed').map(e => e.payload.factor)).toEqual([factor])
    // 准确匹配完整敏感值，失败时只报告布尔值，避免把凭据写入测试输出。
    const pinValue = JSON.stringify(process.env.SAYDO_E2E_PIN)
    expect(JSON.stringify(events).includes(pinValue)).toBe(false)
    expect(JSON.stringify(final).includes(pinValue)).toBe(false)
  })
}

test('拒签付款协议后原单取消，账本余额不变', async ({ page, request }) => {
  const before = await ledger(request)
  expect((await request.post('/dev/payment-agreement/reset')).ok()).toBe(true)
  await say(page, transfer)
  const agreement = cards(page, 'payment-agreement-card')
  await expect(agreement).toContainText('500.00')
  const [action] = await actions(request)
  await agreement.getByTestId('agreement-decline').click()
  await expect(agreement).toContainText('未同意')
  await expect.poll(async () => (await actions(request))[0].status).toBe('cancelled')
  expect((await actions(request))[0].id).toBe(action.id)
  expect(await ledger(request)).toBe(before)
  await expect(cards(page, 'auth-card')).toHaveCount(0)
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
})

test('后端时钟超过挑战期限后旧验证失效，原单没有付款', async ({ page, request }) => {
  const { action, auth } = await openYellow(page, request)
  expect((await request.post('/dev/time-travel', { data: { hours: 1 } })).ok()).toBe(true)
  const before = await ledger(request)
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  await expect(auth).toContainText('验证已超时')
  expect((await actions(request)).map(({ id, status }) => [id, status])).toEqual([[action.id, 'expired']])
  expect(await ledger(request)).toBe(before)
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
})

test('连续三次核身失败触发暂停，恢复后仍须新建付款并核身', async ({ page, request }) => {
  const { action, auth } = await openYellow(page, request)
  const before = await ledger(request)
  await auth.getByTestId('auth-use-pay_password').click()
  for (let attempt = 1; attempt <= 3; attempt++) {
    const outcome = page.waitForResponse(r => r.url().endsWith('/verify') && r.request().method() === 'POST')
    await auth.getByLabel('支付密码', { exact: true }).fill(wrongPin())
    await auth.getByRole('button', { name: '验证支付密码' }).click()
    const result = await (await outcome).json()
    expect(result.status).toBe(attempt < 3 ? 'awaiting_auth' : 'cancelled')
  }
  await expect(cards(page, 'breaker-card')).toContainText('自动恢复')
  expect(await ledger(request)).toBe(before)
  expect((await actions(request))[0].status).toBe('cancelled')

  expect((await request.post('/dev/time-travel', { data: { hours: 1 } })).ok()).toBe(true)
  const recoveredBalance = await ledger(request)
  const records = await actions(request)
  expect(records.map(({ id, status }) => [id, status])).toEqual([[action.id, 'cancelled']])
  const { challenge_id, digest } = records[0].display.confirmation
  const staleStatus = await page.evaluate(async ({ challenge_id, digest }) => {
    // 使用当前已入场网页的 API 客户端，才能检验原交易状态。
    const { api } = await import('/src/api.js')
    try {
      await api.verify(challenge_id, 'face', 'face-ok:' + digest)
      return 200
    } catch (error) {
      return error.status
    }
  }, { challenge_id, digest })
  expect(staleStatus).toBe(409)
  expect(await ledger(request)).toBe(recoveredBalance)
  await expect(cards(page, 'receipt-card')).toHaveCount(0)

  await say(page, transfer)
  const freshConfirm = cards(page, 'confirm-card').last()
  const authCards = cards(page, 'auth-card')
  const previousAuth = await authCards.count()
  await freshConfirm.getByRole('button', { name: '确认', exact: true }).click()
  // 等新核身卡出现，确认请求的写事务已提交，再查账本，避免两个 SQLite 写事务抢锁
  await expect(authCards).toHaveCount(previousAuth + 1)
  const freshAuth = authCards.last()
  await expect(freshAuth.getByRole('button', { name: '模拟人脸识别' })).toBeVisible()
  expect(await ledger(request)).toBe(recoveredBalance)
  await freshAuth.getByRole('button', { name: '模拟人脸识别' }).click()
  await expect(cards(page, 'receipt-card')).toContainText('转账成功')
  expect(await ledger(request)).toBe(recoveredBalance - 50000)
  const final = await actions(request)
  expect(final).toHaveLength(2)
  expect(final.find((a) => a.id === action.id).status).toBe('cancelled')
  expect(final.find((a) => a.id !== action.id).status).toBe('succeeded')
})
