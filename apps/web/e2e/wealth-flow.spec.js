// REQ-0004：由演示数据重置后进入聊天，问卷、确认、对比和产品目录均走真实后端。
import { cards, expect, say, settled, test } from './helpers'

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
  await say(page, '推荐理财，拟投20000元，保留0元，365天后用款') // REQ-0009 起推荐要先给预算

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
  await expect(page).toHaveURL(/\?compare=WM\d{2,3}%2CWM\d{2,3}$/)
  const url = page.url()
  const comparePage = page.locator('.compare-layer')
  const overview = comparePage.getByRole('region', { name: '对比概览' })
  const columns = overview.locator('.col')
  await expect(columns.locator('.short')).toHaveText(names)
  await page.reload()
  await expect(page).toHaveURL(url)
  await expect(columns.locator('.short')).toHaveText(names)

  await comparePage.getByRole('button', { name: '添加', exact: true }).click()
  const picker = page.getByRole('dialog', { name: '添加对比产品' })
  await expect(picker.getByRole('checkbox', { checked: true })).toHaveCount(2)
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
  await expect(page).toHaveURL(/\?compare=WM\d{2,3}(?:%2CWM\d{2,3}){3}$/)
  await expect(columns).toHaveCount(4)
  await expect(columns.nth(2).getByRole('button', { name: `移除${third}`, exact: true })).toBeVisible()
  await expect(columns.nth(3).getByRole('button', { name: `移除${fourth}`, exact: true })).toBeVisible()

  await comparePage.getByRole('button', { name: '添加', exact: true }).click()
  await expect(page.locator('.van-toast')).toContainText('最多对比 4 款，先移除一款再添加')
  await expect(picker).toBeHidden()
})

// ---------- REQ-0016：持仓卡上发起赎回、复购（种子持仓：活钱宝可赎回、安享90天封闭期、均衡配置混合） ----------

async function openHoldings(page) {
  await say(page, '我已买理财产品')
  const holdings = page.locator('.card.hold').last()
  await expect(holdings).toContainText('我的理财')
  await expect(holdings.getByTestId('wealth-holding')).toHaveCount(3)
  return holdings
}

const holding = (holdings, name) => holdings.getByTestId('wealth-holding').filter({ hasText: name })
const lastBotText = (page) => page.locator('.chat .msg.assistant .bubble').last()

// 红色确认卡：点确认后出本次新的两步验证，人脸通过后仍无回执，短信也通过才出回执
async function confirmRedWithFaceAndSms(page, card, receiptText) {
  await expect(card).toContainText('🔴')
  const challenges = cards(page, 'auth-card')
  const previous = await challenges.count()
  await card.getByRole('button', { name: '确认', exact: true }).click()
  await expect(challenges).toHaveCount(previous + 1)
  const auth = challenges.nth(previous)
  await expect(auth).toContainText('两步验证')
  await auth.getByRole('button', { name: '模拟人脸识别' }).click()
  const sms = await auth.getByText(/验证码\d{6}/).textContent()
  const receipt = cards(page, 'receipt-card').filter({ hasText: receiptText })
  await expect(receipt).toHaveCount(0)
  await auth.getByPlaceholder('输入 6 位验证码').fill(sms.match(/验证码(\d{6})/)[1])
  await auth.getByRole('button', { name: '提交', exact: true }).click()
  await expect(receipt).toBeVisible()
  return receipt
}

test('REQ-0016 持仓卡赎回：先追问金额，确认后人脸和短信都通过才成功', async ({ page }) => {
  const holdings = await openHoldings(page)
  const live = holding(holdings, '活钱宝')
  await expect(live).toContainText('可赎回')
  await live.getByTestId('holding-redeem').click()
  await settled(page)

  await expect(page.locator('.chat .msg.user .bubble').last()).toContainText(/选择：赎回.*活钱宝/)
  await expect(lastBotText(page)).toContainText('赎回多少？')
  await expect(lastBotText(page)).toContainText('活钱宝')
  await expect(cards(page, 'confirm-card')).toHaveCount(0)

  await say(page, '1000')
  const redeem = cards(page, 'confirm-card').filter({ hasText: '理财赎回确认' })
  await expect(redeem).toContainText('活钱宝')
  await expect(redeem).toContainText('¥1,000.00')
  await confirmRedWithFaceAndSms(page, redeem, '赎回成功')
})

test('REQ-0016 持仓卡复购：测评过期先做问卷，接回同一产品追问金额，确认含风险揭示并两项验证', async ({ page }) => {
  const holdings = await openHoldings(page)
  await holding(holdings, '活钱宝').getByTestId('holding-rebuy').click()
  await settled(page)
  await expect(page.locator('.card.quiz')).toContainText('过期')
  await expect(cards(page, 'confirm-card')).toHaveCount(0)

  const saved = await saveC5Assessment(page)
  const ask = page.locator('.card.notice').filter({ hasText: '买多少？' })
  await expect(ask.and(saved.locator('xpath=following-sibling::*[1]'))).toBeVisible()
  await expect(ask).toContainText('活钱宝')
  await expect(cards(page, 'confirm-card').filter({ hasText: purchaseTitle })).toHaveCount(0)

  await say(page, '5000')
  const purchase = cards(page, 'confirm-card').filter({ hasText: purchaseTitle })
  await expect(purchase).toContainText('活钱宝')
  await expect(purchase).toContainText('¥5,000.00')
  await expect(purchase).toContainText('风险揭示')
  await confirmRedWithFaceAndSms(page, purchase, '申购成功')
})

test('REQ-0016 持仓卡：封闭期不能赎回、停售不能复购，按钮不可点', async ({ page }) => {
  // 种子里没有停售的持仓：只把这一次持仓卡里均衡配置混合的 on_sale 改成 false
  await page.route('**/api/chat', async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    for (const card of body.cards || []) {
      if (card.type !== 'wealth_holdings') continue
      for (const item of card.items) if (item.name.includes('均衡配置')) item.on_sale = false
    }
    await route.fulfill({ response, json: body })
  })
  let chatPosts = 0
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/chat') chatPosts++
  })
  const holdings = await openHoldings(page)

  const closed = holding(holdings, '安享90天')
  await expect(closed).toContainText('封闭中')
  await expect(closed).toContainText(/封闭期至 \d{4}-\d{2}-\d{2}，到期前不能赎回/)
  await expect(closed.getByTestId('holding-redeem')).toBeDisabled()
  await expect(closed.getByTestId('holding-rebuy')).toBeEnabled()
  await expect(closed.getByTestId('holding-detail')).toBeEnabled()

  const offSale = holding(holdings, '均衡配置')
  await expect(offSale.getByTestId('holding-rebuy')).toHaveText('已停售')
  await expect(offSale.getByTestId('holding-rebuy')).toBeDisabled()
  await expect(offSale.getByTestId('holding-redeem')).toBeEnabled()

  await closed.getByTestId('holding-redeem').click({ force: true })
  await offSale.getByTestId('holding-rebuy').click({ force: true })
  await settled(page)
  expect(chatPosts).toBe(1) // 只有查询持仓那一次，点不可用按钮没有发起请求
})

test('REQ-0016 空仓：只出空卡，本人点「去看推荐产品」后才进入推荐', async ({ page }) => {
  await page.route('**/api/chat', async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    for (const card of body.cards || []) if (card.type === 'wealth_holdings') card.items = []
    await route.fulfill({ response, json: body })
  })
  await say(page, '我已买理财产品')
  const holdings = page.locator('.card.hold').last()
  await expect(holdings).toContainText('目前没有持有理财产品')
  await expect(holdings).not.toContainText('市值合计')
  await expect(holdings).not.toContainText('持仓明细')
  await expect(holdings.getByTestId('wealth-holding')).toHaveCount(0)
  await expect(holdings).toContainText('数据来源：')
  await expect(page.locator('.card.rec')).toHaveCount(0)
  await expect(page.locator('.card.quiz')).toHaveCount(0)
  await expect(page.locator('.chat .msg.user .bubble')).toHaveText(['我已买理财产品'])

  await holdings.getByTestId('holdings-go-recommend').click()
  await settled(page)
  await expect(page.locator('.chat .msg.user .bubble')).toHaveText(['我已买理财产品', '推荐理财产品'])
  // 种子测评已过期：推荐流程从测评问卷开始，此时还没有推荐卡
  await expect(page.locator('.card.quiz').last()).toContainText('风险测评问卷')
  await expect(page.locator('.card.rec')).toHaveCount(0)
})
