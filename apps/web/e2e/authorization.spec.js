import { cards, expect, passEntryFace, say, settled, test } from './helpers.js'

const transfer = '给我妈转500，备注生活费'
const verifyPath = '**/api/auth/challenges/DEMO-AUTH/verify'

const receipt = (status, status_label, rows) => ({
  type: 'receipt', status, status_label, rows, source: '核心系统（模拟）',
})

// 聊天、确认卡与入场核身使用测试后端。拦截核身接口，定点构造浏览器需要处理的失败和边界状态。
async function openYellowAuth(page, overrides = {}) {
  await say(page, transfer)
  const confirm = cards(page, 'confirm-card')
  await expect(confirm).toContainText('¥500.00')
  await expect(confirm).toContainText('王*英')

  let challenge
  const confirmations = []
  await page.route(/\/api\/actions\/([^/]+)\/confirm$/, async (route) => {
    const actionId = new URL(route.request().url()).pathname.split('/').at(-2)
    const { digest } = route.request().postDataJSON()
    confirmations.push(actionId)
    challenge = {
      type: 'auth', action_id: actionId, challenge_id: 'DEMO-AUTH', digest, level: 'YELLOW', mode: 'any',
      summary: '向王*英（尾号1234）转账500.00元', attempts_left: 3, expires_in_s: 300,
      factors: [
        { factor: 'face', label: '人脸识别（模拟）', passed: false },
        { factor: 'pay_password', label: '支付密码', passed: false },
      ],
      ...overrides,
    }
    await route.fulfill({ json: { status: 'awaiting_auth', card: challenge } })
  })
  await confirm.getByRole('button', { name: '确认', exact: true }).click()
  const auth = cards(page, 'auth-card')
  await expect(auth).toContainText('🟡 任选一种验证')
  return { auth, challenge, confirmations, confirm }
}

test('黄色核身默认扫脸，密码失败后切换保留次数，成功后仅显示该因子的回执', async ({ page }) => {
  const { auth, challenge, confirmations, confirm } = await openYellowAuth(page)
  const requests = []
  let releaseVerify
  const allowFinish = new Promise((resolve) => { releaseVerify = resolve })
  await page.route(verifyPath, async (route) => {
    requests.push(route.request().postDataJSON())
    if (requests.length === 1) {
      await route.fulfill({ json: {
        status: 'awaiting_auth', card: { ...challenge, attempts_left: 2 }, message: '验证未通过，请重试',
      } })
      return
    }
    await allowFinish
    await route.fulfill({ json: {
      status: 'succeeded',
      card: {
        ...receipt('succeeded', '转账成功', []),
        authorization: { source: 'bank_app', factors: ['pay_password'], result: 'passed',
          confirmed_at: '2026-10-30T09:30:00', verified_at: '2026-10-30T09:30:03' },
      },
    } })
  })

  await expect(auth.getByRole('button', { name: '模拟人脸识别' })).toBeVisible()
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
  await auth.getByRole('button', { name: '改用支付密码' }).click()
  const password = auth.getByLabel('支付密码', { exact: true })
  await expect(password).toHaveAttribute('type', 'password')
  await password.fill('000017')
  await password.press('Enter')
  await expect(auth).toContainText('验证未通过')
  await expect(password).toHaveValue('')

  await auth.getByRole('button', { name: '改用人脸识别' }).click()
  await expect(auth).toContainText('还可尝试 2 次')
  await auth.getByRole('button', { name: '改用支付密码' }).click()
  await expect(password).toHaveValue('')
  const verify = auth.getByRole('button', { name: /验证支付密码/ })
  await password.fill('900013')
  await verify.click()
  try {
    await expect(verify).toBeDisabled()
    await expect(auth.getByTestId('auth-cancel')).toBeDisabled()
    await expect(auth.getByRole('button', { name: '改用人脸识别' })).toBeDisabled()
  } finally {
    releaseVerify()
  }

  const result = cards(page, 'receipt-card')
  await expect(result).toContainText('转账成功')
  await expect(result).toContainText('银行网页')
  await expect(result).toContainText('支付密码')
  await expect(result).toContainText('已通过')
  await expect(result).toContainText('2026-10-30 09:30:03')
  await expect(result).not.toContainText('人脸识别')
  await expect(page.locator('.chat')).not.toContainText(/000017|900013/)
  await expect(confirm.getByRole('button', { name: '确认', exact: true })).toHaveCount(0)
  expect(confirmations).toEqual([challenge.action_id])
  expect(requests).toEqual([
    { factor: 'pay_password', value: '000017' }, { factor: 'pay_password', value: '900013' },
  ])
})

test('支付密码未配置时可改走人脸，待查回执提示查询原单', async ({ page }) => {
  const { auth, challenge } = await openYellowAuth(page, { factors: [
    { factor: 'face', label: '人脸识别（模拟）', passed: false, available: true },
    { factor: 'pay_password', label: '支付密码', passed: false, available: false,
      unavailable_reason: '本人尚未配置演示支付密码，请改用模拟人脸识别' },
  ] })
  await page.route(verifyPath, async (route) => {
    expect(route.request().postDataJSON()).toEqual({ factor: 'face', value: `face-ok:${challenge.digest}` })
    await route.fulfill({ json: {
      status: 'unknown', card: { ...receipt('unknown', '结果待确认', []), action_id: 'DEMO-ORDER' },
    } })
  })
  await expect(auth).toContainText('尚未配置演示支付密码，请改用模拟人脸识别')
  await expect(auth.getByRole('button', { name: '改用支付密码' })).toHaveCount(0)
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  const result = cards(page, 'receipt-card')
  await expect(result).toContainText('原单查询编号 DEMO-ORDER')
  await expect(result).toContainText('请按回执中的原单信息向银行查询处理结果')
  await expect(auth.getByRole('button', { name: '模拟人脸识别' })).toHaveCount(0)
})

test('取消核身清掉输入，账本余额保持不变', async ({ page }) => {
  await say(page, transfer)
  await cards(page, 'confirm-card').getByRole('button', { name: '确认', exact: true }).click()
  const auth = cards(page, 'auth-card')
  await auth.getByRole('button', { name: '改用支付密码' }).click()
  const password = auth.getByLabel('支付密码', { exact: true })
  await password.fill('888017')
  await auth.getByTestId('auth-cancel').click()
  await expect(auth).toContainText('已取消验证')
  await expect(password).toHaveCount(0)
  await expect(page.getByText(/已取消.*未发生资金变动/)).toBeVisible()
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
  await say(page, '我还有多少钱')
  await expect(cards(page, 'balance-card')).toContainText('¥28,650.32')
})

test('核身超时后关闭提交入口', async ({ page }) => {
  const { auth } = await openYellowAuth(page, { expires_in_s: 0 })
  await expect(auth).toContainText('验证已超时，请重新发起')
  await expect(auth.getByRole('button')).toHaveCount(0)
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
})

test('后端挑战超时后拒绝执行，浏览器关闭旧核身卡', async ({ page, request }) => {
  await say(page, transfer)
  await cards(page, 'confirm-card').getByRole('button', { name: '确认', exact: true }).click()
  const auth = cards(page, 'auth-card')
  await expect(auth.getByRole('button', { name: '模拟人脸识别' })).toBeVisible()
  expect((await request.post('/dev/time-travel', { data: { hours: 1 } })).ok()).toBeTruthy()
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  await expect(auth).toContainText('验证已超时，请重新发起')
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
})

test('连续三次支付密码失败后暂停同一业务并提供恢复入口', async ({ page }) => {
  await say(page, transfer)
  await cards(page, 'confirm-card').getByRole('button', { name: '确认', exact: true }).click()
  const auth = cards(page, 'auth-card')
  await auth.getByRole('button', { name: '改用支付密码' }).click()
  for (const remaining of [2, 1, 0]) {
    await auth.getByLabel('支付密码', { exact: true }).fill('000017')
    await auth.getByRole('button', { name: '验证支付密码', exact: true }).click()
    if (remaining) await expect(auth).toContainText(`还可尝试 ${remaining} 次`)
  }
  const breaker = cards(page, 'breaker-card')
  await expect(breaker).toContainText('同一业务连续 3 次验证失败')
  await expect(breaker).toContainText('暂停办理')
  await expect(breaker.getByTestId('breaker-support')).toBeVisible()
  await expect(auth.getByRole('button')).toHaveCount(0)
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
  await expect(page.locator('.chat')).not.toContainText('000017')
})

test('服务端作废挑战后停止提交，提示重新发起', async ({ page }) => {
  const { auth } = await openYellowAuth(page)
  await page.route(verifyPath, (route) => route.fulfill({ status: 409, json: { detail: '当前不在等待验证的状态' } }))
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  await expect(auth).toContainText('验证已失效，请重新发起')
  await expect(auth.getByRole('button')).toHaveCount(0)
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
})

test('首次支付拒签后不出现交易确认，重新发起仍需签署', async ({ page, request }) => {
  expect((await request.post('/dev/payment-agreement/reset')).ok()).toBeTruthy()
  await say(page, transfer)
  const agreement = cards(page, 'payment-agreement-card').first()
  await agreement.getByTestId('agreement-full-toggle').click()
  await expect(agreement).toContainText('签署协议后请核对并单独确认本笔支付，再按交易等级核身')
  await agreement.getByTestId('agreement-decline').click()
  await expect(agreement).toContainText('未同意，付款类业务暂不办理')
  await settled(page)
  await expect(cards(page, 'confirm-card')).toHaveCount(0)
  await expect(cards(page, 'auth-card')).toHaveCount(0)
  await expect(cards(page, 'receipt-card')).toHaveCount(0)
  await say(page, transfer)
  await expect(cards(page, 'payment-agreement-card').last().getByTestId('agreement-sign')).toBeVisible()
  await expect(cards(page, 'payment-agreement-card')).toHaveCount(2)
})

test.describe('IM 引导链接', () => {
  test.use({ enter: false })

  test('网页入场核身后才带入原请求，用户核对后手动发送', async ({ page }) => {
    const handoffs = []
    await page.route('**/api/handoff/DEMO-H5', (route) => {
      handoffs.push(route.request().headers())
      return route.fulfill({ json: { text: transfer } })
    })
    await page.goto('/?r=DEMO-H5&from=im')
    await expect(page.getByTestId('entry-face')).toContainText('网页入场核身后带入')
    expect(handoffs).toHaveLength(0)
    await passEntryFace(page)
    await expect(page.getByTestId('handoff-draft')).toContainText('请核对后发送')
    await expect(page.getByPlaceholder(/说点什么/)).toHaveValue(transfer)
    await expect(page).toHaveURL(/\?from=im$/)
    expect(handoffs).toHaveLength(1)
    expect(handoffs[0]['x-entry-token']).toBeTruthy()
    await expect(cards(page, 'confirm-card')).toHaveCount(0)

    await page.getByRole('button', { name: '发送', exact: true }).click()
    await expect(cards(page, 'confirm-card')).toContainText('¥500.00')
    await expect(page.getByTestId('handoff-draft')).toHaveCount(0)
  })
})
