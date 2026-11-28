// 返回键与弹层（REQ-0011 public-access「安卓返回键」）：弹层打开时按返回键先关弹层，回到聊天页后再按才退出。
// 安卓壳的返回键是 WebView.goBack()，这里用 page.goBack() 模拟：弹层打开时压了一条历史记录，后退只关弹层、不离开页面。
import { cards, expect, say, test } from './helpers'

const state = (page) => page.evaluate(() => ({ len: history.length, sheet: history.state?.saydoSheet ?? 0 }))
const chatPage = (page) => expect(page.getByText('你好，我是言行')).toBeVisible()

test('a 设置弹层：返回键关掉弹层，仍在聊天页', async ({ page }) => {
  await page.getByRole('button', { name: '设置' }).click()
  const sheet = page.getByTestId('account-settings')
  await expect(sheet).toBeVisible()
  await page.goBack()
  await expect(sheet).toBeHidden()
  await expect(page.getByTestId('entry-face')).toHaveCount(0)
  await chatPage(page)
  expect((await state(page)).sheet).toBe(0)
})

test('b 卡片详情弹层：返回键关掉交易明细弹层', async ({ page }) => {
  await say(page, '最近一个月的消费明细')
  await cards(page, 'txn-list-card').click()
  const sheet = page.getByTestId('txn-detail')
  await expect(sheet).toBeVisible()
  await page.goBack()
  await expect(sheet).toHaveCount(0)
  await expect(cards(page, 'txn-list-card')).toBeVisible()
})

test('c 点界面关掉弹层后不留历史记录：再打开只压一条，返回键一次就关掉', async ({ page }) => {
  const base = await state(page)
  await page.getByRole('button', { name: '设置' }).click()
  const sheet = page.getByTestId('account-settings')
  await expect(sheet).toBeVisible()
  await expect.poll(() => state(page)).toEqual({ len: base.len + 1, sheet: expect.any(Number) })

  await page.locator('.van-overlay').filter({ visible: true }).click({ position: { x: 20, y: 20 } }) // 点遮罩关掉
  await expect(sheet).toBeHidden()
  await expect.poll(async () => (await state(page)).sheet).toBe(0) // 那条记录已退掉

  // 详情弹层用右上角关闭按钮关掉，同样不留记录
  await say(page, '最近一个月的消费明细')
  await cards(page, 'txn-list-card').click()
  const detail = page.getByTestId('txn-detail')
  await expect(detail).toBeVisible()
  await page.locator('.van-popup__close-icon').filter({ visible: true }).click()
  await expect(detail).toHaveCount(0)
  await expect.poll(async () => (await state(page)).sheet).toBe(0)

  // 再打开设置：历史长度仍是 base + 1（前面关掉的记录被覆盖，没有叠在下面），返回键一次关掉
  await page.getByRole('button', { name: '设置' }).click()
  await expect(sheet).toBeVisible()
  await expect.poll(() => state(page)).toEqual({ len: base.len + 1, sheet: expect.any(Number) })
  await page.goBack()
  await expect(sheet).toBeHidden()
  await chatPage(page)
  expect(await state(page)).toEqual({ len: base.len + 1, sheet: 0 })
})

test('d 弹层叠弹层：口令框和设置各占一条记录，返回键先关口令框，再关设置', async ({ page }) => {
  await page.route('**/admin/llm-config', (route) => route.fulfill({
    status: 401, headers: { 'content-type': 'application/json' }, body: JSON.stringify({ detail: '需要运营后台口令' }),
  }))
  await page.getByRole('button', { name: '设置' }).click()
  const sheet = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
  await expect(sheet.getByTestId('account-settings')).toBeVisible()
  await sheet.getByRole('tab', { name: '模型' }).click()
  const pw = page.getByRole('dialog').filter({ hasText: '运营后台口令' })
  await expect(pw).toBeVisible()

  await page.goBack()
  await expect(pw).toBeHidden()
  await expect(sheet.getByRole('tab', { name: '账号', selected: true })).toBeVisible() // 按取消处理，留在「账号」

  await page.goBack()
  await expect(sheet).toBeHidden()
  await chatPage(page)
})
