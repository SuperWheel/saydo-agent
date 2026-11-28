// 设置 → MCP 连接（REQ-0007 任务 5.1）：九项模拟服务都已连接；点一项进入详情子页；「断开连接」只弹提示、不改状态。
// 纯前端静态数据，不调后端接口。
import { expect, test } from './helpers'

const json = (route, body, status = 200) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })

async function openMcp(page, beforeTab = null) {
  await page.getByRole('button', { name: '设置' }).click()
  const sheet = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
  await expect(sheet.getByTestId('account-settings')).toBeVisible()
  beforeTab?.()
  await sheet.getByRole('tab', { name: 'MCP 连接' }).click()
  await expect(sheet.getByRole('tab', { name: 'MCP 连接', selected: true })).toBeVisible()
  return sheet
}

test.describe('设置 · MCP 连接', () => {
  test('a 列表九项都已连接 → 日历详情 → 断开只弹提示 → 返回列表；全程不请求接口，焦点跟着走', async ({ page }) => {
    let calls = 0
    const sheet = await openMcp(page, () => { // 点「MCP 连接」页签之前就开始记
      page.on('request', (r) => { if (/^\/(api|admin|dev)\//.test(new URL(r.url()).pathname)) calls += 1 })
    })
    const list = sheet.getByTestId('mcp-list')
    await expect(list).toContainText('已连接 9/9')
    await expect(list).toContainText('比赛模拟')
    await expect(list).toContainText('九项服务都已连接，可以直接开始办理业务。')
    await expect(list.getByRole('button', { name: /，已连接，查看详情$/ })).toHaveCount(9)
    for (const g of ['行程服务', '生活服务', '通讯服务']) await expect(list.getByRole('heading', { name: g })).toBeVisible()
    await expect(list).toContainText('比赛版只提供这九项模拟服务，没有其他可连接的服务。')

    // 分组收起 / 展开只影响这一组；可读名称带组名，可见文字不变
    const fold = list.getByRole('button', { name: '收起行程服务，3 项已连接' })
    await expect(fold).toHaveText('3 项已连接 · 收起')
    await expect(list.getByRole('button', { name: '收起生活服务，3 项已连接' })).toBeVisible()
    await expect(list.getByRole('button', { name: '收起通讯服务，3 项已连接' })).toBeVisible()
    await fold.click()
    const unfold = list.getByRole('button', { name: '展开行程服务，3 项已连接' })
    await expect(unfold).toHaveAttribute('aria-expanded', 'false')
    await expect(unfold).toHaveText('3 项已连接 · 展开')
    await expect(list.getByRole('button', { name: '日历，已连接，查看详情' })).toBeHidden()
    await expect(list.getByRole('button', { name: /，已连接，查看详情$/ }).filter({ visible: true })).toHaveCount(6)
    await unfold.click()
    await expect(list.getByRole('button', { name: '日历，已连接，查看详情' })).toBeVisible()

    await list.getByRole('button', { name: '日历，已连接，查看详情' }).click()
    const detail = sheet.getByTestId('mcp-detail')
    await expect(detail.getByRole('heading', { name: '日历' })).toBeVisible()
    await expect(detail.getByRole('button', { name: 'MCP 连接' })).toBeFocused() // 焦点放到返回按钮
    await expect(detail).toContainText('已连接')
    await expect(detail).toContainText('行程服务 · 比赛模拟')
    await expect(detail).toContainText('你授权的日程时间段、目的地和版本号。')
    await expect(detail).toContainText('在 30 天内发现家人生日')
    for (const t of ['午休点外卖', '出差订票', '生日备礼']) await expect(detail.locator('.chip', { hasText: t })).toBeVisible()
    await expect(detail).toContainText('数据来自项目内的模拟服务，不接入第三方账号。')
    await expect(sheet.getByTestId('mcp-list')).toHaveCount(0)

    await detail.getByRole('button', { name: '断开连接' }).click()
    await expect(page.locator('.van-toast').filter({ hasText: '由于模拟需要，暂不支持断开' })).toBeVisible()
    await expect(detail.locator('.van-tag', { hasText: '已连接' })).toBeVisible() // 状态不变
    await expect(page.locator('.van-toast').filter({ hasText: '由于模拟需要，暂不支持断开' })).toBeHidden({ timeout: 4000 })

    await detail.getByRole('button', { name: 'MCP 连接' }).click()
    await expect(sheet.getByTestId('mcp-detail')).toHaveCount(0)
    await expect(sheet.getByTestId('mcp-list')).toContainText('已连接 9/9')
    await expect(sheet.getByRole('button', { name: '日历，已连接，查看详情' })).toBeFocused() // 焦点还给进入时那一行
    expect(calls).toBe(0) // 整个流程不请求接口（含 /dev/）
  })

  test('b 没有业务的服务写「暂未用于业务」；返回键先回到列表（滚动位置和焦点都还原），再按才关设置', async ({ page }) => {
    const sheet = await openMcp(page)
    const scroller = sheet.locator('.van-tabs__content')
    await scroller.evaluate((el) => { el.scrollTop = el.scrollHeight })
    const listTop = await scroller.evaluate((el) => el.scrollTop)
    expect(listTop).toBeGreaterThan(0)
    await sheet.getByRole('button', { name: '短信，已连接，查看详情' }).click()
    const detail = sheet.getByTestId('mcp-detail')
    await expect(detail).toContainText('通讯服务 · 比赛模拟')
    await expect(detail).toContainText('暂未用于业务')
    await expect(detail.locator('.chip')).toHaveCount(0)

    await page.goBack()
    await expect(sheet.getByTestId('mcp-detail')).toHaveCount(0)
    await expect(sheet.getByTestId('mcp-list')).toBeVisible()
    await expect(sheet.getByRole('button', { name: '短信，已连接，查看详情' })).toBeFocused()
    expect(await scroller.evaluate((el) => el.scrollTop)).toBe(listTop)
    await page.goBack()
    await expect(sheet.getByTestId('mcp-list')).toBeHidden()
    await expect(page.getByText('你好，我是言行')).toBeVisible()
  })

  test('c 切到别的页签再回来、关掉设置再打开，都回到列表', async ({ page }) => {
    let sheet = await openMcp(page)
    await sheet.getByRole('button', { name: '地图，已连接，查看详情' }).click()
    await expect(sheet.getByTestId('mcp-detail')).toBeVisible()
    await sheet.getByRole('tab', { name: '账号' }).click()
    await expect(sheet).toContainText('重置我的演示数据')
    await sheet.getByRole('tab', { name: 'MCP 连接' }).click()
    await expect(sheet.getByTestId('mcp-list')).toBeVisible()
    await expect(sheet.getByTestId('mcp-detail')).toHaveCount(0)

    // 滚动容器各页签共用：在「模型」页滚下去再切回来，列表从顶部开始
    const scroller = sheet.locator('.van-tabs__content')
    await sheet.getByRole('tab', { name: '模型' }).click()
    await expect(sheet).toContainText('选择模型（二选一）')
    await scroller.evaluate((el) => { el.scrollTop = el.scrollHeight })
    await sheet.getByRole('tab', { name: 'MCP 连接' }).click()
    await expect(sheet.getByTestId('mcp-list')).toBeVisible()
    expect(await scroller.evaluate((el) => el.scrollTop)).toBe(0)

    await sheet.getByRole('button', { name: '外卖，已连接，查看详情' }).click()
    await expect(sheet.getByTestId('mcp-detail')).toBeVisible()
    await page.locator('.van-overlay').filter({ visible: true }).click({ position: { x: 20, y: 20 } }) // 点遮罩关掉
    await expect(sheet.getByTestId('mcp-detail')).toBeHidden()
    await expect.poll(() => page.evaluate(() => history.state?.saydoSheet ?? 0)).toBe(0) // 设置和详情的返回记录都已退掉
    sheet = await openMcp(page)
    await expect(sheet.getByTestId('mcp-list')).toBeVisible()
  })

  test('d 设了运营口令时，切到「MCP 连接」不弹口令框；切到「模型」仍要口令', async ({ page }) => {
    await page.route('**/admin/llm-config', (route) => json(route, { detail: '需要运营后台口令' }, 401))
    const sheet = await openMcp(page)
    await expect(sheet.getByTestId('mcp-list')).toBeVisible()
    await expect(page.getByRole('dialog').filter({ hasText: '运营后台口令' })).toHaveCount(0)

    await sheet.getByRole('tab', { name: '模型' }).click()
    const pw = page.getByRole('dialog').filter({ hasText: '运营后台口令' })
    await expect(pw).toBeVisible()
    await pw.getByRole('button', { name: '取消' }).click()
    await expect(pw).toBeHidden()
    await expect(sheet.getByRole('tab', { name: 'MCP 连接', selected: true })).toBeVisible()
    await expect(sheet.getByTestId('mcp-list')).toBeVisible()
  })
})
