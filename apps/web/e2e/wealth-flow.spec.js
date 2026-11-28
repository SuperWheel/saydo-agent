// REQ-0004：由演示数据重置后进入聊天，问卷、确认、对比和产品目录均走真实后端。
import { cards, expect, say, test } from './helpers'

const assessmentSaved = '保存测评结果成功'
const purchaseTitle = '理财申购确认'
const overLimit = '最多对比 4 款，先取消一款再选'

async function saveC5Assessment(page) {
  const quiz = page.locator('.card.quiz')
  await expect(quiz).toContainText('风险测评问卷')
  await expect(quiz.getByRole('button', { name: '还差 5 题' })).toBeDisabled()
  for (const answer of [
    '31–45 岁',
    '有 3 年以上股票或股票基金投资经验',
    '3 年以上',
    '收入较高且来源多样',
    '30% 以上',
  ]) {
    await quiz.getByRole('button', { name: answer, exact: true }).click()
  }
  await quiz.getByRole('button', { name: '提交答案', exact: true }).click()

  // C5 高于种子的上次测评 C4，因此保存要走模拟人脸和短信。
  const assessment = cards(page, 'confirm-card').filter({ hasText: '风险测评结果确认' })
  await expect(assessment).toContainText(/风险承受能力\s*C5/)
  await assessment.getByRole('button', { name: '确认', exact: true }).click()
  const auth = cards(page, 'auth-card')
  await expect(auth).toContainText('两步验证')
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  const sms = await auth.getByText(/验证码\d{6}/).textContent()
  await expect(cards(page, 'confirm-card').filter({ hasText: purchaseTitle })).toHaveCount(0)
  await expect(cards(page, 'receipt-card').filter({ hasText: assessmentSaved })).toHaveCount(0)
  await auth.getByPlaceholder('输入 6 位验证码').fill(sms.match(/验证码(\d{6})/)[1])
  await auth.getByRole('button', { name: '提交', exact: true }).click()

  const receipt = cards(page, 'receipt-card').filter({ hasText: assessmentSaved })
  await expect(receipt).toBeVisible()
  return receipt
}

test('REQ-0004 A 测评过期申购：问卷保存后直接接回原申购', async ({ page }) => {
  let chatPosts = 0
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/chat') chatPosts++
  })

  await say(page, '买稳盈30天，1万')
  await expect(page.locator('.card.quiz')).toContainText('过期，申购理财前需要重新测评')
  await expect(cards(page, 'confirm-card')).toHaveCount(0)
  const receipt = await saveC5Assessment(page)

  const purchase = cards(page, 'confirm-card').filter({ hasText: purchaseTitle })
  const nextCard = receipt.locator('xpath=following-sibling::*[1]')
  await expect(purchase.and(nextCard)).toBeVisible()
  await expect(purchase).toContainText('稳盈30天')
  await expect(purchase).toContainText('¥10,000.00')
  await expect(page.locator('.chat .msg.user .bubble')).toHaveText([
    '买稳盈30天，1万',
    '选择：提交风险测评答案（5 题已全部作答）',
  ])
  expect(chatPosts).toBe(2) // 一次原话、一次问卷回传。保存测评没有再请求聊天接口。
})

test('REQ-0004 B 序号对比：确认产品、刷新保持、添加到四款', async ({ page }) => {
  await say(page, '我想做个风险测评')
  await saveC5Assessment(page)
  await say(page, '推荐理财')

  const recommendation = page.locator('.card.rec').filter({ hasText: '为你筛选的理财产品' })
  await expect(recommendation).toBeVisible()
  const picks = recommendation.getByTestId('wealth-compare-pick')
  await expect(picks.nth(1)).toBeVisible()
  const first = (await picks.nth(0).getAttribute('aria-label')).replace(/加入对比$/, '')
  const second = (await picks.nth(1).getAttribute('aria-label')).replace(/加入对比$/, '')

  await say(page, '第一个和第二个哪个好')
  const clarify = cards(page, 'clarify-card')
  await expect(clarify).toContainText(`第一个是${first}，第二个是${second}。`)
  const comparison = page.locator('.card.cmp')
  await expect(comparison).toHaveCount(0)
  await clarify.getByText('是这几款，开始对比', { exact: true }).click()
  await expect(comparison).toContainText('产品对比 · 2 款')
  const cardNames = comparison.locator('.overview .ov-name b')
  await expect(cardNames).toHaveText([/\S+/, /\S+/])
  const names = await cardNames.allTextContents()
  expect(first).toContain(names[0])
  expect(second).toContain(names[1])

  await comparison.getByRole('button', { name: '查看完整对比' }).click()
  await expect(page).toHaveURL(/\?compare=WM\d{2}%2CWM\d{2}$/)
  const url = page.url()
  const comparePage = page.locator('.compare-layer')
  const overview = comparePage.getByRole('region', { name: '对比概览' })
  const columns = overview.locator('.col')
  await expect(columns.locator('.short')).toHaveText(names)
  await page.reload()
  await expect(page).toHaveURL(url)
  // 刷新会并发请求对比和健康接口，等待真实后端的 SQLite 锁等待窗口（15 秒）。
  const loadTimeout = 25_000
  await expect(columns.locator('.short')).toHaveText(names, { timeout: loadTimeout })

  await comparePage.getByRole('button', { name: '添加', exact: true }).click()
  const picker = page.getByRole('dialog', { name: '添加对比产品' })
  await expect(picker.getByRole('checkbox', { checked: true })).toHaveCount(2, { timeout: loadTimeout })
  const available = picker.getByRole('checkbox', { checked: false })
  await expect(available.nth(2)).toBeVisible()
  const [third, fourth, fifth] = (await available.locator('.name').allTextContents()).slice(0, 3)
  const product = (name) => picker.getByRole('checkbox').filter({ has: page.getByText(name, { exact: true }) })
  await product(third).click()
  await product(fourth).click()
  await expect(picker).toContainText('已选 4 款，最多 4 款')
  await expect(product(fifth)).toHaveAttribute('aria-disabled', 'true')
  // 置灰行仍响应点击以显示上限提示，Playwright 默认会跳过 aria-disabled。
  await product(fifth).click({ force: true })
  await expect(page.locator('.van-toast')).toContainText(overLimit)
  await expect(product(fifth)).toHaveAttribute('aria-checked', 'false')

  await picker.getByRole('button', { name: '完成', exact: true }).click()
  await expect(picker).toBeHidden()
  await expect(page).toHaveURL(/\?compare=WM\d{2}(?:%2CWM\d{2}){3}$/)
  await expect(columns).toHaveCount(4)
  await expect(columns.nth(2).getByRole('button', { name: `移除${third}`, exact: true })).toBeVisible()
  await expect(columns.nth(3).getByRole('button', { name: `移除${fourth}`, exact: true })).toBeVisible()

  await comparePage.getByRole('button', { name: '添加', exact: true }).click()
  await expect(page.locator('.van-toast')).toContainText('最多对比 4 款，先移除一款再添加')
  await expect(picker).toBeHidden()
})
