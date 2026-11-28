// REQ-0004 对比页：网址驱动的打开 / 刷新 / 返回、出错态移除无效代码、打开时聊天区 inert，以及「添加对比产品」弹层的搜索无结果和选满 4 款。
// 理财的两个接口（/wealth/compare、/wealth/products）用契约样例拦截，其余走真实后端。
import { expect, test } from './helpers'
import { mockWealth, productsFx } from './fixtures/compare-mock.js'

const comparePage = (page) => page.locator('.compare-layer')
const compareParam = (page) => new URL(page.url()).searchParams.get('compare')
const hasCompare = (page) => new URL(page.url()).searchParams.has('compare')

async function openPicker(page) {
  await comparePage(page).getByRole('button', { name: /添加/ }).first().click()
  const sheet = page.getByRole('dialog', { name: '添加对比产品' })
  await expect(sheet).toBeVisible()
  await expect(sheet.getByRole('checkbox').first()).toBeVisible()
  return sheet
}

test.describe('REQ-0004 对比页', () => {
  test('快捷语「对比理财产品」打开空对比页，返回对话后网址不带 compare', async ({ page }) => {
    await mockWealth(page)
    const before = await page.locator('.msg').count()
    await page.locator('.quick').getByText('对比理财产品', { exact: true }).click()
    await expect(comparePage(page)).toBeVisible()
    await expect(comparePage(page)).toContainText('还没有选择产品')
    expect(hasCompare(page)).toBe(true)
    expect(compareParam(page)).toBe('')
    expect(await page.locator('.msg').count()).toBe(before) // 不发消息

    await comparePage(page).getByRole('button', { name: '返回对话' }).click()
    await expect(comparePage(page)).toHaveCount(0)
    expect(hasCompare(page)).toBe(false)
    await expect(page.getByText('你好，我是言行')).toBeVisible()
  })

  test('网址带 3 款产品打开，刷新后仍是同样 3 款；返回对话去掉 compare', async ({ page }) => {
    const calls = await mockWealth(page)
    await page.goto('/?compare=WM01,WM05,WM06')
    await expect(comparePage(page)).toBeVisible()
    await expect.poll(() => calls.compare.at(-1)?.join(',')).toBe('WM01,WM05,WM06')

    calls.compare.length = 0
    await page.reload()
    await expect(comparePage(page)).toBeVisible()
    expect(compareParam(page)).toBe('WM01,WM05,WM06')
    await expect.poll(() => calls.compare.at(-1)?.join(',')).toBe('WM01,WM05,WM06')
    for (const name of ['活钱宝', '稳健增利', '均衡配置混合']) await expect(comparePage(page).getByText(name).first()).toBeVisible()

    await comparePage(page).getByRole('button', { name: '返回对话' }).click()
    await expect(comparePage(page)).toHaveCount(0)
    expect(hasCompare(page)).toBe(false)
    await expect(page.getByText('你好，我是言行')).toBeVisible()
  })

  test('网址含小写 wm01：弹层标为已选，移除后更新网址', async ({ page }) => {
    const calls = await mockWealth(page)
    await page.goto('/?compare=wm01,WM05,WM06')
    const sheet = await openPicker(page)
    await expect(sheet.getByRole('checkbox', { name: /活钱宝/ })).toBeChecked()
    await sheet.getByRole('button', { name: '关闭' }).click()

    const overview = comparePage(page).getByRole('region', { name: '对比概览' })
    await overview.getByRole('button', { name: /移除.*活钱宝/ }).click()
    await expect.poll(() => compareParam(page)).toBe('WM05,WM06')
    await expect.poll(() => calls.compare.at(-1)?.join(',')).toBe('WM05,WM06')
    await expect(overview.getByText('活钱宝', { exact: true })).toHaveCount(0)
  })

  test('添加产品：「只看我能买的」排除停售，关闭筛选后仍可加入对比', async ({ page }) => {
    await mockWealth(page)
    const products = structuredClone(productsFx.ok)
    products.items.find((p) => p.code === 'WM02').on_sale = false
    await page.route(/\/api\/wealth\/products(\?.*)?$/, (route) => route.fulfill({ json: products }))
    await page.goto('/?compare=WM01,WM05')
    const sheet = await openPicker(page)
    const offSale = sheet.getByRole('checkbox', { name: /稳盈30天/ })
    const mine = sheet.getByRole('button', { name: '只看我能买的' })
    await expect(offSale).toBeVisible()

    await mine.click()
    await expect(offSale).toHaveCount(0)
    await expect(sheet.getByRole('checkbox', { name: /科技成长股票/ })).toHaveCount(0)
    await expect(sheet.getByRole('checkbox', { name: /活钱宝/ })).toBeVisible()

    await mine.click()
    await offSale.click()
    await expect(offSale).toBeChecked()
    await sheet.getByRole('button', { name: '完成' }).click()
    await expect.poll(() => compareParam(page)).toBe('WM01,WM05,WM02')
  })

  test('添加产品：搜索「黄金」无结果，清空后恢复列表', async ({ page }) => {
    await mockWealth(page)
    await page.goto('/?compare=WM01,WM05,WM06')
    const sheet = await openPicker(page)
    await sheet.getByPlaceholder(/搜索产品名/).fill('黄金')
    await expect(sheet).toContainText('没有找到和「黄金」有关的产品')
    await expect(sheet.getByRole('checkbox')).toHaveCount(0)
    await sheet.getByRole('button', { name: '清空搜索和筛选' }).click()
    await expect(sheet.getByRole('checkbox')).toHaveCount(productsFx.ok.items.length)
  })

  test('添加产品：选满 4 款后再点一款不选中并提示；完成后新选的追加在后面', async ({ page }) => {
    await mockWealth(page)
    await page.goto('/?compare=WM01,WM05,WM06')
    const sheet = await openPicker(page)
    await expect(sheet).toContainText('已选 3 款，最多 4 款')

    await sheet.getByRole('checkbox', { name: /稳盈30天/ }).click()
    await expect(sheet).toContainText('已选 4 款，最多 4 款')
    const extra = sheet.getByRole('checkbox', { name: /年年盈365天/ })
    await expect(extra).toHaveAttribute('aria-disabled', 'true')
    await extra.click({ force: true }) // 置灰行仍可点按（aria-disabled 会让 Playwright 认为不可点）
    await expect(page.locator('.van-toast')).toContainText('最多对比 4 款，先取消一款再选')
    await expect(extra).toHaveAttribute('aria-checked', 'false')
    await expect(sheet).toContainText('已选 4 款，最多 4 款')

    await sheet.getByRole('button', { name: '完成' }).click()
    await expect(sheet).toBeHidden()
    await expect.poll(() => compareParam(page)).toBe('WM01,WM05,WM06,WM02')
  })

  test('网址里有无效代码：出错态可以移除它，剩 1 款进入 1 款态', async ({ page }) => {
    const calls = await mockWealth(page)
    await page.goto('/?compare=WM01,BAD') // 拦截器对不存在的代码返回 400
    await expect(comparePage(page)).toContainText('对比数据没有加载出来')
    await expect.poll(() => calls.compare.at(-1)?.join(',')).toBe('WM01,BAD')
    await expect(comparePage(page).getByText('BAD', { exact: true })).toBeVisible() // 名称查不到时显示代码本身

    await comparePage(page).getByRole('button', { name: '移除BAD' }).click()
    await expect.poll(() => compareParam(page)).toBe('WM01')
    await expect(comparePage(page)).toContainText('再添加 1 款就能开始对比')
    await expect(comparePage(page)).not.toContainText('对比数据没有加载出来')
    await expect(comparePage(page).getByText('活钱宝').first()).toBeVisible()
  })

  test('网址只有一个无效代码：1 款态可以移除它，进入空态；直接打开时焦点在返回按钮', async ({ page }) => {
    await mockWealth(page)
    await page.goto('/?compare=BAD')
    await expect(comparePage(page)).toContainText('再添加 1 款就能开始对比')
    await expect(comparePage(page).getByRole('button', { name: '返回对话' })).toBeFocused()
    await comparePage(page).getByRole('button', { name: '移除BAD' }).click()
    await expect.poll(() => compareParam(page)).toBe('')
    await expect(comparePage(page)).toContainText('还没有选择产品')
  })

  test('对比页打开时聊天区不可聚焦（inert），焦点在返回按钮；返回后焦点回到快捷语、输入框可聚焦', async ({ page }) => {
    await mockWealth(page)
    const input = page.getByPlaceholder(/说点什么/)
    const quick = page.locator('.quick').getByText('对比理财产品', { exact: true })
    await quick.click()
    await expect(comparePage(page)).toBeVisible()
    await expect(comparePage(page).getByRole('button', { name: '返回对话' })).toBeFocused()
    await expect(page.locator('footer.bottom')).toHaveAttribute('inert', '')
    await input.evaluate((el) => el.focus())
    await expect(input).not.toBeFocused()

    await comparePage(page).getByRole('button', { name: '返回对话' }).click()
    await expect(comparePage(page)).toHaveCount(0)
    await expect(page.locator('footer.bottom')).not.toHaveAttribute('inert', /.*/)
    await expect(quick).toBeFocused()
    await input.focus()
    await expect(input).toBeFocused()
  })
})
