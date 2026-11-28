// 打开网页不出现空白页（REQ-0015 任务 4）：index.html 内置加载页、启动只等 /api/me、8 秒超时与重试。
// /api/me、/api/health 用 page.route 拦截制造延迟和错误，其余接口走真实测试后端（演示用户，AUTH_MODE=demo）。
import { expect, passEntryFace, test } from './helpers'

const json = (route, body, status = 200) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
// 页面已经因超时中断请求时，route.continue 会报错，忽略即可
const passOn = (route) => route.continue().catch(() => {})

test.describe('启动加载页', () => {
  test.use({ enter: false })

  test('a /api/me 10 秒不返回：显示加载页，8 秒后出现「重试」，重试成功后进入', async ({ page }) => {
    let calls = 0
    await page.route('**/api/me', async (route) => {
      calls += 1
      if (calls === 1) { await sleep(10_000); return passOn(route) }
      return passOn(route)
    })
    await page.goto('/')
    const loading = page.getByTestId('boot-loading')
    await expect(page.locator('#app[data-v-app]')).toHaveCount(1) // Vue 已挂载，显示的是 Vue 的加载页
    await expect(loading).toContainText('正在连接…')
    const error = page.getByTestId('boot-error')
    await expect(error).toContainText('网络较慢或服务繁忙', { timeout: 12_000 })
    await expect(error).toContainText('8 秒内没有连上服务。请检查网络后重试。')
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
    await error.getByRole('button', { name: '重试' }).click()
    await passEntryFace(page) // 演示后端不要求登录：进入人脸页，验证后到聊天页
    expect(calls).toBe(2)
  })

  test('b /api/me 返回 500：不退回演示模式，显示「重试」', async ({ page }) => {
    let fail = true
    await page.route('**/api/me', (route) => (fail ? json(route, { detail: 'Internal Server Error' }, 500) : passOn(route)))
    await page.goto('/')
    const error = page.getByTestId('boot-error')
    await expect(error).toContainText('网络较慢或服务繁忙')
    await expect(error).toContainText('暂时连不上服务。请稍后重试。')
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
    await expect(page.getByText('你好，我是言行')).toHaveCount(0)
    fail = false
    await error.getByRole('button', { name: '重试' }).click()
    await expect(page.getByTestId('entry-face')).toBeVisible()
  })

  test('c 从一次性链接打开时 /api/me 返回 503：显示后端提示，重试成功后继续打开原链接', async ({ page }) => {
    let fail = true
    let opens = 0
    await page.route('**/api/me', (route) => (fail
      ? json(route, { detail: '服务繁忙，请稍后重试' }, 503)
      : json(route, { user: { id: 1, display_name: '李明', phone_tail: '' }, auth_mode: 'demo' })))
    await page.route('**/api/link/xyz', (route) => json(route, { purpose: 'handoff', status: 'ok', needs_login: false }))
    await page.route('**/api/link/xyz/open', (route) => { opens += 1; return json(route, { purpose: 'handoff', text: '给我妈转500，备注生活费' }) })
    await page.goto('/l/xyz')
    const error = page.getByTestId('boot-error')
    await expect(error).toContainText('服务繁忙，请稍后重试。')
    await expect(page).toHaveURL(/\/l\/xyz$/) // 链接令牌还在地址栏，没有消耗
    expect(opens).toBe(0)
    fail = false
    await error.getByRole('button', { name: '重试' }).click()
    await expect(page.getByTestId('entry-face')).toContainText('来自公众号或企业微信的请求：验证后自动带入，核对后再发送')
    await expect(page).toHaveURL(/\/$/)
    await passEntryFace(page)
    await expect(page.getByPlaceholder(/说点什么/)).toHaveValue('给我妈转500，备注生活费')
    expect(opens).toBe(1)
  })

  test('d /api/health 10 秒才返回：/api/me 一返回就进入人脸页，模型状态返回后再显示', async ({ page }) => {
    let healthDone = false
    let meAt = 0
    await page.route('**/api/health', async (route) => {
      await sleep(10_000)
      await passOn(route)
      healthDone = true
    })
    await page.route('**/api/me', async (route) => { await passOn(route); meAt = Date.now() })
    await page.goto('/')
    await expect(page.getByTestId('entry-face')).toBeVisible({ timeout: 3_000 }) // 不再等 health
    expect(meAt).toBeGreaterThan(0)
    expect(Date.now() - meAt).toBeLessThan(1_500)
    expect(healthDone).toBe(false)
    await passEntryFace(page)
    expect(healthDone).toBe(false)
    await expect(page.locator('.top .model')).toHaveCount(0)
    await expect(page.locator('.top .model')).toBeVisible({ timeout: 15_000 })
  })

  test('e 禁用 JavaScript 时首页显示加载页', async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, javaScriptEnabled: false, viewport: { width: 390, height: 844 } })
    const page = await context.newPage()
    await page.goto('/')
    const loading = page.getByTestId('boot-loading')
    await expect(loading).toContainText('正在连接…')
    await expect(loading.locator('svg')).toBeVisible()
    expect(await loading.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe('rgb(242, 244, 247)') // #f2f4f7
    await context.close()
  })

  test('f 静态加载页与 Vue 加载页的图标和文字位置一致', async ({ browser, baseURL }) => {
    const viewport = { width: 390, height: 844 }
    const boxes = async (page) => ({
      icon: await page.getByTestId('boot-loading').locator('svg').boundingBox(),
      text: await page.getByTestId('boot-loading').getByText('正在连接…').boundingBox(),
    })
    const noJs = await browser.newContext({ baseURL, javaScriptEnabled: false, viewport })
    const staticPage = await noJs.newPage()
    await staticPage.goto('/')
    const before = await boxes(staticPage)
    await noJs.close()

    const ctx = await browser.newContext({ baseURL, viewport })
    const vuePage = await ctx.newPage()
    await vuePage.route('**/api/me', () => {}) // 一直不返回，停在 Vue 加载页
    await vuePage.goto('/')
    await expect(vuePage.locator('#app[data-v-app]')).toHaveCount(1)
    const after = await boxes(vuePage)
    await ctx.close()

    expect(before.icon).toEqual({ x: 147, y: 374, width: 96, height: 96 }) // 正中 96×96，与安卓启动页图标重合
    expect(after).toEqual(before)
  })

  test('g /api/me 返回 200 但正文不是合法 JSON：显示「重试」，不进入演示模式', async ({ page }) => {
    let broken = true
    await page.route('**/api/me', (route) => (broken
      ? route.fulfill({ status: 200, headers: { 'content-type': 'application/json' }, body: '{"user": {"id": 1, "disp' })
      : passOn(route)))
    await page.goto('/')
    const error = page.getByTestId('boot-error')
    await expect(error).toContainText('网络较慢或服务繁忙')
    await expect(error).toContainText('暂时连不上服务。请稍后重试。')
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
    await expect(page.getByText('你好，我是言行')).toHaveCount(0)
    broken = false
    await error.getByRole('button', { name: '重试' }).click()
    await expect(page.getByTestId('entry-face')).toBeVisible()
  })

  test('h /api/me 返回 200 但缺少 auth_mode：显示「重试」，不进入演示模式', async ({ page }) => {
    await page.route('**/api/me', (route) => json(route, { user: { id: 1, display_name: '李明', phone_tail: '' } }))
    await page.goto('/')
    await expect(page.getByTestId('boot-error')).toContainText('暂时连不上服务。请稍后重试。')
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
  })

  test('i 账号 A 打开账号 B 的办理链接、兑换后 /api/me 返回 503：只重试身份查询，确认是 B 后重新过人脸并带入原话', async ({ page }) => {
    const A = { id: 101, display_name: '甲用户', phone_tail: '1111' }
    const B = { id: 102, display_name: '乙用户', phone_tail: '2222' }
    let who = A
    let failNext = false
    let opens = 0
    let meCalls = 0
    await page.route('**/api/me', (route) => {
      meCalls += 1
      if (failNext) { failNext = false; return json(route, { detail: '服务繁忙，请稍后重试' }, 503) }
      return json(route, { user: who, auth_mode: 'session' })
    })
    await page.route('**/api/link/xyz', (route) => json(route, { purpose: 'handoff', status: 'ok', needs_login: false }))
    await page.route('**/api/link/xyz/open', (route) => {
      opens += 1
      who = B // 服务端消费令牌，把会话 cookie 换成链接所属的 B
      failNext = true // 紧接着的 /api/me 返回 503
      return json(route, { purpose: 'handoff', text: '给我妈转500，备注生活费' })
    })
    // 先以 A 登录并过人脸，进入聊天页
    await page.goto('/')
    await passEntryFace(page)
    await expect(page.getByTestId('account-name')).toHaveText('甲用户')

    // 从公众号点开 B 的办理链接（新开页面，进入凭证还在本标签页）
    await page.goto('/l/xyz')
    const error = page.getByTestId('boot-error')
    await expect(error).toContainText('服务繁忙，请稍后重试。')
    expect(opens).toBe(1)
    await expect(page.getByTestId('account-name')).toHaveCount(0) // 不显示 A 的聊天界面
    await expect(page.getByText('你好，我是言行')).toHaveCount(0)
    await expect(page.getByPlaceholder(/说点什么/)).toHaveCount(0)
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
    await expect(page).toHaveURL(/\/$/) // 链接已兑换，地址改回首页

    const callsBefore = meCalls
    await error.getByRole('button', { name: '重试' }).click()
    await expect(page.getByTestId('entry-face')).toContainText('来自公众号或企业微信的请求：验证后自动带入，核对后再发送')
    expect(meCalls).toBe(callsBefore + 1)
    await passEntryFace(page)
    await expect(page.getByTestId('account-name')).toHaveText('乙用户')
    await expect(page.getByPlaceholder(/说点什么/)).toHaveValue('给我妈转500，备注生活费')
    expect(opens).toBe(1)
  })
})
