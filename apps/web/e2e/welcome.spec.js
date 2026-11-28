// 欢迎卡请求（REQ-0014）的异常时序：超时中止、旧凭证换来的 401、验证期间失败不重复请求。
// /api/welcome 和 /api/chat 用 page.route 模拟延迟或 401，人脸页走真实后端（每次签发新的进入凭证）
import { cards, expect, test } from './helpers'

const json = (route, body, status = 200, headers = {}) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) })
const entryLost = (route) => json(route, { detail: '请重新完成人脸验证' }, 401, { 'X-Entry-Required': '1' })
const loginLost = (route) => json(route, { detail: '请先登录' }, 401, { 'X-Login-Required': '1' })

async function clickFace(page) {
  const face = page.getByTestId('entry-face')
  await face.getByRole('button', { name: '开始验证' }).click()
  await expect(face).toHaveCount(0)
}

// 默认数据第一批里的问题（lib/welcome.js 的 DEFAULT_QUESTIONS）
const DEFAULT_Q = '我每个月订阅花多少'

test.describe('欢迎请求的异常时序', () => {
  test.use({ enter: false })

  test('超过 3 秒没回来：中止那次请求，用默认数据；它晚到的「请先登录」401 不把用户踢回登录页', async ({ page }) => {
    let calls = 0
    let failed = ''
    page.on('requestfailed', (req) => { if (req.url().includes('/api/welcome')) failed = req.failure()?.errorText || 'failed' })
    await page.route('**/api/welcome', async (route) => {
      calls += 1
      await new Promise((r) => setTimeout(r, 4500))
      await loginLost(route).catch(() => {}) // 请求已被页面中止时 fulfill 会失败
    })
    await page.goto('/')
    await clickFace(page)
    await expect(page.getByText('我是言行')).toBeVisible() // 3 秒超时后用默认数据出现
    await expect(cards(page, 'welcome-card')).toContainText(DEFAULT_Q)
    await page.waitForTimeout(2500) // 等过模拟接口的 4.5 秒
    await expect(page.getByTestId('login-phone')).toHaveCount(0)
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
    await expect(page.getByPlaceholder(/说点什么/)).toBeVisible()
    expect(failed).toMatch(/abort/i)
    expect(calls).toBe(1)
  })

  test('请求在途时进入凭证失效、用户重新过了人脸：旧凭证换来的 401 不再踢回人脸页，不重复请求，用默认数据', async ({ page }) => {
    let calls = 0
    let held
    let arrive
    const arrived = new Promise((r) => { arrive = r })
    await page.route('**/api/welcome', (route) => { calls += 1; held = route; arrive() })
    await page.route('**/api/chat', entryLost)
    await page.goto('/')
    await clickFace(page)
    await arrived // 欢迎请求带着第一张进入凭证发出，先不回
    const input = page.getByPlaceholder(/说点什么/)
    await input.fill('我还有多少钱')
    await input.press('Enter') // 这一句返回进入凭证失效：回到人脸页
    await expect(page.getByTestId('entry-face')).toBeVisible()
    await clickFace(page) // 重新验证，拿到第二张进入凭证
    await entryLost(held) // 第一张凭证的欢迎请求这时才回 401（在 3 秒超时之内）
    await expect(page.getByText('我是言行')).toBeVisible()
    await expect(cards(page, 'welcome-card')).toContainText(DEFAULT_Q)
    await page.waitForTimeout(500)
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
    await expect(input).toHaveValue('我还有多少钱') // 被打断的那句退回输入框
    expect(calls).toBe(1)
  })

  test('首次请求在人脸页显示期间失败：这段对话用默认数据，重新验证后不再请求第二次', async ({ page }) => {
    let calls = 0
    await page.route('**/api/welcome', (route) => {
      calls += 1
      return calls === 1 ? entryLost(route) : route.continue() // 第一次：进入凭证失效（如演示数据被重置）
    })
    await page.goto('/')
    const face = page.getByTestId('entry-face')
    await face.getByRole('button', { name: '开始验证' }).click()
    await expect(face).toContainText('请重新完成人脸验证') // 欢迎请求的 401 立刻把用户带回人脸页
    await clickFace(page)
    await expect(page.getByText('我是言行')).toBeVisible()
    await expect(cards(page, 'welcome-card')).toContainText(DEFAULT_Q)
    await page.waitForTimeout(500)
    expect(calls).toBe(1)
  })
})

// 两种重置演示数据都让后端作废之前的进入凭证（本人重置：entry_ver 加一；运营重置：重新播种）。
// 前端按会话失效处理：回到人脸页、开新对话，重新验证后用新凭证只取一次欢迎数据，拿到的是真实数据而不是兜底
test.describe('重置演示数据后的欢迎请求', () => {
  // 记录每次欢迎请求带的进入凭证和返回的状态码
  function watchWelcome(page) {
    const calls = []
    page.on('response', (res) => {
      if (!res.url().includes('/api/welcome')) return
      calls.push({ token: res.request().headers()['x-entry-token'] || '', status: res.status() })
    })
    return calls
  }

  async function expectFreshWelcome(page, calls, notice) {
    const face = page.getByTestId('entry-face')
    await expect(face).toContainText(notice)
    await page.waitForTimeout(300)
    expect(calls).toHaveLength(1) // 还在人脸页：不拿作废的凭证去取欢迎数据
    await face.getByRole('button', { name: '开始验证' }).click()
    await expect(face).toHaveCount(0)
    await expect(page.getByText('我是言行')).toBeVisible()
    await expect(cards(page, 'welcome-card')).toHaveCount(1)
    await expect(cards(page, 'balance-card')).toHaveCount(0) // 之前的对话已清空，第一条按新对话重建
    await page.waitForTimeout(300)
    expect(calls).toHaveLength(2)
    expect(calls[1].status).toBe(200) // 用新凭证取到了真实数据
    expect(calls[1].token).not.toBe(calls[0].token)
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
  }

  test('设置里「重置我的演示数据」：回到人脸页，重新验证后用新凭证取一次欢迎数据', async ({ page }) => {
    const calls = watchWelcome(page)
    await page.reload() // 夹具已过人脸；重新加载让第一次欢迎请求也被记下（进入凭证存在本标签页，不用重验）
    await expect(page.getByText('我是言行')).toBeVisible()
    await expect.poll(() => calls.length).toBe(1)
    await page.locator('.quick').getByText('我还有多少钱', { exact: true }).click()
    await expect(cards(page, 'balance-card')).toHaveCount(1)

    await page.getByRole('button', { name: '设置' }).click()
    const sheet = page.locator('.van-popup').filter({ hasText: '重置我的演示数据' })
    await sheet.getByRole('button', { name: '重置我的演示数据' }).click()
    await page.getByRole('dialog').filter({ hasText: '登录状态和公众号绑定会保留' }).getByRole('button', { name: '确认重置' }).click()
    await expect(page.getByText('你的演示数据已恢复为初始状态')).toBeVisible()
    await expectFreshWelcome(page, calls, '演示数据已恢复，请重新完成人脸验证')
  })

  test('运营后台「重置演示数据」：同样回到人脸页，问候和欢迎卡按新对话重新取', async ({ page }) => {
    const calls = watchWelcome(page)
    await page.reload()
    await expect(page.getByText('我是言行')).toBeVisible()
    await expect.poll(() => calls.length).toBe(1)
    await page.locator('.quick').getByText('我还有多少钱', { exact: true }).click()
    await expect(cards(page, 'balance-card')).toHaveCount(1)

    await page.getByRole('button', { name: '运营后台' }).click()
    const admin = page.locator('.van-popup').filter({ hasText: '运营后台（演示）' })
    await admin.getByRole('button', { name: '重置演示数据' }).click()
    await expect(page.getByText('演示数据已重置', { exact: true })).toBeVisible()
    await expectFreshWelcome(page, calls, '演示数据已重置，请重新完成人脸验证')
  })
})

// P2-6：聊天请求在途时从设置里重置演示数据。重置开一段新对话、中止那次请求；旧请求不管后来成功还是失败，
// 都不能把旧 session_id、旧回复和卡片写进新对话，也不能撤回新对话唯一的问候占位（否则重新验证时取欢迎数据会报错）
test.describe('聊天请求在途时重置演示数据', () => {
  const OLD_REPLY = '旧回复：你的余额是 99999 元'
  const oldSuccess = (route) => json(route, {
    session_id: 'old-session',
    reply: { text: OLD_REPLY, source: 'rule', elapsed_ms: 5 },
    cards: [{ type: 'notice', level: 'info', text: '旧对话的卡片' }],
    trace_id: null,
  })
  const oldFailure = (route) => json(route, { detail: '服务器内部错误' }, 500)

  for (const [name, reply] of [['旧请求随后成功', oldSuccess], ['旧请求随后返回 500', oldFailure]]) {
    test(`${name}：新对话只有欢迎卡，重新验证后欢迎请求只发一次，无控制台报错`, async ({ page }) => {
      const errors = []
      page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
      page.on('pageerror', (err) => errors.push(err.message))
      const welcome = []
      page.on('response', (res) => { if (res.url().includes('/api/welcome')) welcome.push(res.status()) })
      let chatFailed = ''
      page.on('requestfailed', (req) => { if (req.url().includes('/api/chat')) chatFailed = req.failure()?.errorText || 'failed' })
      let chatCalls = 0
      let resetDone
      const afterReset = new Promise((r) => { resetDone = r })
      let replied
      const repliedP = new Promise((r) => { replied = r })
      await page.route('**/api/chat', async (route) => {
        chatCalls += 1
        // 延迟 3 秒再回；机器慢、重置在 3 秒内没做完时等到重置之后再回，保证旧请求一定是在重置后「回来」
        await Promise.all([new Promise((r) => setTimeout(r, 3000)), afterReset])
        await reply(route).catch(() => {}) // 请求已被页面中止时 fulfill 会失败
        replied()
      })

      await page.reload()
      await expect(page.getByText('我是言行')).toBeVisible()
      await expect.poll(() => welcome.length).toBe(1)
      const input = page.getByPlaceholder(/说点什么/)
      await input.fill('我还有多少钱')
      await input.press('Enter')
      await expect(page.getByText('正在理解你的意思…')).toBeVisible()

      await page.getByRole('button', { name: '设置' }).click()
      const sheet = page.locator('.van-popup').filter({ hasText: '重置我的演示数据' })
      await sheet.getByRole('button', { name: '重置我的演示数据' }).click()
      await page.getByRole('dialog').filter({ hasText: '登录状态和公众号绑定会保留' }).getByRole('button', { name: '确认重置' }).click()
      const face = page.getByTestId('entry-face')
      await expect(face).toContainText('演示数据已恢复，请重新完成人脸验证')
      resetDone()
      await repliedP // 旧请求在人脸页显示期间「回来」
      await page.waitForTimeout(300)
      expect(chatCalls).toBe(1)
      expect(chatFailed).toMatch(/abort/i) // 重置时已中止在途的聊天请求
      expect(welcome).toHaveLength(1) // 还在人脸页：不取欢迎数据

      await face.getByRole('button', { name: '开始验证' }).click()
      await expect(face).toHaveCount(0)
      await expect(page.getByText('我是言行')).toBeVisible()
      await expect(cards(page, 'welcome-card')).toHaveCount(1)
      await expect(page.locator('.chat .msg')).toHaveCount(1) // 只有问候 + 欢迎卡
      await expect(page.locator('.chat .msg.user')).toHaveCount(0)
      await expect(page.getByText(OLD_REPLY)).toHaveCount(0)
      await expect(page.getByText(/出错了/)).toHaveCount(0)
      await expect(page.getByText(/正在理解你的意思|正在查询和核对数据|模型响应较慢/)).toHaveCount(0)
      await expect(input).toHaveValue('') // 被打断的那句属于旧对话，不回填
      await page.waitForTimeout(500)
      expect(welcome).toEqual([200, 200]) // 重新验证后只取一次，用新凭证取到真实数据

      // 新对话的第一句不带旧 session_id，走真实后端照常回复
      await page.unroute('**/api/chat')
      const sent = page.waitForRequest((req) => req.url().includes('/api/chat'))
      await page.locator('.quick').getByText('我还有多少钱', { exact: true }).click()
      expect((await sent).postDataJSON().session_id).toBeNull()
      await expect(cards(page, 'balance-card')).toHaveCount(1)
      await expect(page.locator('.chat .msg.user')).toHaveCount(1)
      expect(errors).toEqual([])
    })
  }
})
