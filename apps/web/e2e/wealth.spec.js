import { expect, say, test } from './helpers.js'

async function submitBudget(page, form) {
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/chat' && r.request().method() === 'POST')
  await form.getByRole('button', { name: '筛选产品' }).click()
  const { cards } = await (await response).json()
  return cards.find((card) => card.type === 'wealth_recommend')
}

test('本人填写理财预算、查看超档公开资料、调整到空集', async ({ page }) => {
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
  const excluded = recommendation.filtered.find((p) => p.reason.includes('高于你的风险承受能力'))
  const publicInfo = result.getByRole('button', { name: /公开资料/ })
  await publicInfo.and(result.getByRole('button', { name: excluded.name.replace('（虚构）', '') })).click()
  const detail = page.getByTestId('wealth-detail')
  await expect(detail).toContainText('不能申购')
  await expect(detail).toContainText('条款日期')
  await expect(detail.getByTestId('wealth-buy')).toHaveCount(0)
  await page.locator('.van-popup__close-icon:visible').click()
  await result.getByRole('button', { name: '调整预算或用款日' }).click()
  await result.getByLabel('必须保留金额（元）').fill('28650.32')
  const empty = await submitBudget(page, result)
  await expect(result).toContainText('当前条件下没有合格产品')
  await expect(result.getByTestId('wealth-item')).toHaveCount(0)
  expect(empty.filtered.length).toBeGreaterThan(0)
  expect(empty.filtered.length).toBeLessThanOrEqual(8)
  expect(empty.filtered_total).toBeGreaterThan(empty.filtered.length)
  await expect(result.getByRole('button', { name: /公开资料/ })).toHaveCount(empty.filtered.length)
  await expect(page.getByTestId('confirm-card')).toHaveCount(1) // 唯一确认卡用于保存测评
})
