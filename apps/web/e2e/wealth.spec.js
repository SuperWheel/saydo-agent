import { expect, say, test } from './helpers.js'

async function submitBudget(page, form) {
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/chat' && r.request().method() === 'POST')
  await form.getByRole('button', { name: '筛选产品' }).click()
  const { cards } = await (await response).json()
  return cards.find((card) => card.type === 'wealth_recommend')
}

test('本人填写理财预算、有推荐时只列推荐、调整到空集后查看超档公开资料', async ({ page }) => {
  await say(page, '风险测评')
  for (const label of ['31–45 岁', '买过银行理财或货币基金', '半年到 1 年', '收入稳定，每月有较多结余', '5%–15%']) {
    await page.getByRole('button', { name: label, exact: true }).click()
  }
  await page.getByRole('button', { name: '提交答案' }).click()
  await page.getByTestId('confirm-card').getByRole('button', { name: '确认', exact: true }).click()
  const face = page.getByTestId('auth-card').getByRole('button', { name: '模拟人脸识别' })
  const saved = page.getByTestId('receipt-card').filter({ hasText: '保存测评结果成功' })
  await expect(saved.or(face)).toBeVisible()
  if (await face.isVisible()) await face.click()
  await expect(saved).toBeVisible()

  await say(page, '推荐理财')
  const form = page.locator('.budget-form').last()
  await form.getByLabel('本笔拟投金额（元）').fill('2000')
  await form.getByLabel('必须保留金额（元）').fill('28150.32')
  const date = form.getByLabel('最早用款日')
  const today = new Date((await date.getAttribute('min')) + 'T12:00:00Z')
  today.setUTCDate(today.getUTCDate() + 7)
  await date.fill(today.toISOString().slice(0, 10))
  const recommendation = await submitBudget(page, form)
  const result = page.locator('.rec').last()
  await expect(result).toContainText('按 500.00 元筛选')
  expect(recommendation.items.length).toBeGreaterThan(0)
  await expect(result.getByTestId('wealth-item')).toHaveCount(recommendation.items.length)
  await expect(result).not.toContainText('没有推荐的产品')
  await expect(result).not.toContainText('打分权重')
  await expect(result.getByRole('button', { name: /公开资料/ })).toHaveCount(0)
  await result.getByRole('button', { name: '调整预算或用款日' }).click()
  await result.getByLabel('必须保留金额（元）').fill('28650.32')
  const empty = await submitBudget(page, result)
  await expect(result).toContainText('当前条件下没有合格产品')
  await expect(result.getByTestId('wealth-item')).toHaveCount(0)
  expect(empty.filtered.length).toBeGreaterThan(0)
  expect(empty.filtered.length).toBeLessThanOrEqual(8)
  expect(empty.filtered_total).toBeGreaterThan(empty.filtered.length)
  await expect(result.getByRole('button', { name: /公开资料/ })).toHaveCount(empty.filtered.length)
  const excluded = empty.filtered.find((p) => p.reason.includes('高于你的风险承受能力'))
  await result.getByRole('button', { name: /公开资料/ }).and(result.getByRole('button', { name: excluded.name.replace('（虚构）', '') })).click()
  const detail = page.getByTestId('wealth-detail')
  await expect(detail).toContainText('不能申购')
  await expect(detail).toContainText('条款日期')
  await expect(detail.getByTestId('wealth-buy')).toHaveCount(0)
  await page.locator('.van-popup__close-icon:visible').click()
  await expect(page.getByTestId('confirm-card')).toHaveCount(1) // 唯一确认卡用于保存测评
})

// REQ-0016：持仓卡「查看详情」和推荐卡打开同一个产品详情弹层，详情里申购走同一条申购流程
async function saveModerateAssessment(page) {
  await say(page, '风险测评')
  for (const label of ['31–45 岁', '买过银行理财或货币基金', '半年到 1 年', '收入稳定，每月有较多结余', '5%–15%']) {
    await page.getByRole('button', { name: label, exact: true }).click()
  }
  await page.getByRole('button', { name: '提交答案' }).click()
  await page.getByTestId('confirm-card').getByRole('button', { name: '确认', exact: true }).click()
  const face = page.getByTestId('auth-card').getByRole('button', { name: '模拟人脸识别' })
  const saved = page.getByTestId('receipt-card').filter({ hasText: '保存测评结果成功' })
  await expect(saved.or(face)).toBeVisible()
  if (await face.isVisible()) await face.click()
  await expect(saved).toBeVisible()
}

// 两张卡各有一个详情弹层，关掉后仍留在页面里（隐藏），只看当前打开的那个
const openDetail = (page) => page.getByTestId('wealth-detail').locator('visible=true')

async function detailText(page) {
  const detail = openDetail(page)
  await expect(detail).toContainText('数据来源：')
  // 数据来源行带精确到分钟的时间，两次打开可能跨分钟，只比较产品内容
  return (await detail.innerText()).replace(/^.*数据来源：.*$/m, '')
}

async function closeDetail(page) {
  await page.locator('.van-popup__close-icon:visible').click()
  await expect(openDetail(page)).toHaveCount(0)
}

test('REQ-0016 持仓卡与推荐卡打开同一产品详情内容一致，详情里填金额能发起申购', async ({ page }) => {
  await saveModerateAssessment(page)

  await say(page, '我的理财')
  const holdings = page.locator('.card.hold').last()
  const live = holdings.getByTestId('wealth-holding').filter({ hasText: '活钱宝' })
  await live.getByTestId('holding-detail').click()
  const fromHoldings = await detailText(page)
  expect(fromHoldings).toContain('活钱宝')
  await closeDetail(page)

  // 产品目录有几百款，种子持仓排不进推荐前三：只把这次推荐卡第一款换成持仓里的活钱宝（WM01）。
  // 详情弹层仍按代码向后端取数，比较的是两张卡打开同一代码时弹层内容是否一致。
  await page.route('**/api/chat', async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    for (const card of body.cards || []) {
      if (card.type === 'wealth_recommend' && card.items.length) Object.assign(card.items[0], { code: 'WM01', name: '言行活钱宝（虚构）' })
    }
    await route.fulfill({ response, json: body })
  })
  await say(page, '推荐理财')
  const form = page.locator('.budget-form').last()
  await form.getByLabel('本笔拟投金额（元）').fill('2000')
  await form.getByLabel('必须保留金额（元）').fill('28150.32')
  const date = form.getByLabel('最早用款日')
  const today = new Date((await date.getAttribute('min')) + 'T12:00:00Z')
  today.setUTCDate(today.getUTCDate() + 7)
  await date.fill(today.toISOString().slice(0, 10))
  const recommendation = await submitBudget(page, form)
  expect(recommendation.items.length).toBeGreaterThan(0)
  const rec = page.locator('.rec').last()
  await rec.getByTestId('wealth-item').filter({ hasText: '活钱宝' }).click()
  expect(await detailText(page)).toBe(fromHoldings)
  await closeDetail(page)

  await live.getByTestId('holding-detail').click()
  const detail = openDetail(page)
  await detail.getByTestId('wealth-amount').locator('input').fill('1000')
  await detail.getByTestId('wealth-buy').click()
  await expect(openDetail(page)).toHaveCount(0)
  const purchase = page.getByTestId('confirm-card').filter({ hasText: '理财申购确认' })
  await expect(purchase).toContainText('活钱宝')
  await expect(purchase).toContainText('¥1,000.00')
  await expect(page.locator('.chat .msg.user .bubble').last()).toContainText(/选择：申购.*活钱宝.*（¥1,000）/)
})
