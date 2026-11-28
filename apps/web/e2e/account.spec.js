// 账号与一次性链接（REQ-0011 任务 3）：手机号登录、本人重置、公众号绑定链接、办理链接、失效链接。
// 本分支后端还没有 /api/me、/api/auth/*、/api/link/*，这些接口都用 page.route 模拟；人脸页走真实后端（演示用户）。
import { expect, passEntryFace, test } from './helpers'

const USER = { id: 7, display_name: '用户 1234', phone_tail: '1234' }
const json = (route, body, status = 200, headers = {}) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) })
const needLogin = (route) => json(route, { detail: '请先登录' }, 401, { 'X-Login-Required': '1' })

// 模拟账号接口：登录前 /api/me 返回 401 + X-Login-Required，登录成功后返回用户
async function mockAuth(page) {
  const state = { loggedIn: false, logins: [] }
  await page.route('**/api/me', (route) => (state.loggedIn ? json(route, { user: USER, auth_mode: 'session' }) : needLogin(route)))
  await page.route('**/api/auth/sms', (route) => json(route, { sent: true, ttl_s: 300, demo_code: '123456' }))
  await page.route('**/api/auth/login', (route) => {
    const body = route.request().postDataJSON()
    state.logins.push(body)
    if (body.code !== '123456') return json(route, { detail: '验证码错误或已过期' }, 401)
    state.loggedIn = true
    return json(route, { user: USER, created: true })
  })
  return state
}

async function loginWithDemoCode(page, submit = '登录') {
  const login = page.getByTestId('login-phone')
  await login.getByPlaceholder('请输入 11 位手机号').fill('13800001234')
  await login.getByRole('button', { name: '获取验证码' }).click()
  await expect(login.getByTestId('demo-sms')).toContainText('模拟短信 · 5 分钟内有效：验证码 123456')
  await login.getByRole('button', { name: '填入', exact: true }).click()
  await expect(login.getByPlaceholder('请输入验证码')).toHaveValue('123456')
  await expect(login.getByRole('button', { name: '已填入', exact: true })).toBeVisible()
  await login.getByRole('button', { name: submit, exact: true }).click()
}

test.describe('账号与链接', () => {
  test.use({ enter: false })

  test('a 手机号登录：未登录先到登录页，验证码回显，错码提示，正确码进入人脸页，进入后顶部显示用户名', async ({ page }) => {
    const state = await mockAuth(page)
    await page.goto('/')
    const login = page.getByTestId('login-phone')
    await expect(login.getByRole('heading', { name: '登录言行' })).toBeVisible()
    await expect(login).toContainText('手机号登录')
    await expect(login).toContainText('演示环境不发送真实短信')
    await expect(page.getByTestId('entry-face')).toHaveCount(0)

    await login.getByRole('button', { name: '获取验证码' }).click() // 没填手机号：前端先拦下
    await expect(login.getByRole('alert')).toHaveText('手机号应为 1 开头的 11 位数字，请检查后重新输入。')
    await expect(login.getByLabel('手机号')).toHaveAttribute('aria-invalid', 'true') // 错误说明关联到字段

    await login.getByPlaceholder('请输入 11 位手机号').fill('13800001234')
    await expect(login.getByPlaceholder('请输入 11 位手机号')).toHaveValue('138 0000 1234') // 显示按 3-4-4 分组
    await login.getByRole('button', { name: '获取验证码' }).click()
    await expect(login.getByTestId('demo-sms')).toContainText('模拟短信 · 5 分钟内有效：验证码 123456')
    await expect(login.getByRole('button', { name: /秒后重新获取/ })).toBeDisabled() // 倒计时内不能重复发送

    await login.getByPlaceholder('请输入验证码').fill('000000')
    await login.getByRole('button', { name: '登录', exact: true }).click()
    await expect(login.getByRole('alert')).toHaveText('验证码不正确或已过期，请重新获取。')
    await expect(login.getByLabel('验证码')).toHaveAttribute('aria-invalid', 'true')
    await expect(login.getByRole('button', { name: '重新获取', exact: true })).toBeEnabled() // 错码后可以立即重新获取
    await expect(page.getByTestId('entry-face')).toHaveCount(0)

    await login.getByPlaceholder('请输入验证码').fill('123456')
    await login.getByRole('button', { name: '登录', exact: true }).click()
    expect(state.logins.at(-1)).toEqual({ phone: '13800001234', code: '123456' })
    await passEntryFace(page)
    await expect(page.locator('.top .sub')).toContainText('用户 1234')
  })

  test('b 重置我的演示数据：设置 → 账号 → 确认后调用本人重置接口，提示已恢复；本机演示模式不显示退出登录', async ({ page }) => {
    let resets = 0
    await page.route('**/api/me/reset', (route) => { resets += 1; return json(route, { ok: true }) })
    await page.goto('/') // 后端没有 /api/me（404）：按本机演示模式走原流程
    await passEntryFace(page)

    await page.getByRole('button', { name: '设置' }).click()
    const sheet = page.locator('.van-popup').filter({ hasText: '重置我的演示数据' })
    await expect(sheet.getByRole('tab', { name: '账号', selected: true })).toBeVisible()
    await expect(sheet.getByTestId('account-settings')).toContainText('本机演示模式，无需登录')
    await expect(sheet.getByRole('button', { name: '退出登录' })).toHaveCount(0)

    await sheet.getByRole('button', { name: '重置我的演示数据' }).click()
    const dialog = page.getByRole('dialog').filter({ hasText: '登录状态和公众号绑定会保留' })
    await dialog.getByRole('button', { name: '确认重置' }).click()
    await expect(page.getByText('你的演示数据已恢复为初始状态')).toBeVisible()
    expect(resets).toBe(1)
    // 重置后之前的进入凭证作废：回到人脸页，重新验证后是一段新对话
    await expect(page.getByTestId('entry-face')).toContainText('演示数据已恢复，请重新完成人脸验证')
    await passEntryFace(page)
    await expect(page.getByTestId('welcome-card')).toHaveCount(1)
  })

  test('b2 设置里切到「模型」页签才要运营口令；未设口令时直接看到模型设置', async ({ page }) => {
    await page.goto('/')
    await passEntryFace(page)
    await page.getByRole('button', { name: '设置' }).click()
    const sheet = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
    await expect(sheet).toContainText('重置我的演示数据')
    await sheet.getByRole('tab', { name: '模型' }).click()
    await expect(sheet.getByRole('tab', { name: '模型', selected: true })).toBeVisible()
    await expect(sheet).toContainText('选择模型（二选一）')
  })

  test('b4 线上（session 模式）的模型和企业微信页签只读：提示去服务器改，没有密钥输入框和保存按钮', async ({ page }) => {
    await page.route('**/api/me', (route) => json(route, { user: USER, auth_mode: 'session' }))
    let saves = 0
    await page.route('**/admin/llm-config', (route) => {
      if (route.request().method() === 'POST') { saves += 1; return json(route, { detail: 'should not save' }, 500) }
      return route.continue()
    })
    await page.goto('/')
    await passEntryFace(page)
    await page.getByRole('button', { name: '设置' }).click()
    const sheet = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
    await sheet.getByRole('tab', { name: '模型' }).click()
    await expect(sheet).toContainText('线上环境请在服务器上修改')
    await expect(sheet).toContainText('/etc/saydo/saydo.env')
    await expect(sheet.getByRole('button', { name: '保存并生效' })).toHaveCount(0)
    await expect(sheet.getByPlaceholder(/API Key|沿用已填写的密钥/)).toHaveCount(0)
    await expect(sheet.getByText('运营后台口令')).toHaveCount(0)
    await expect(sheet.getByRole('button', { name: '测试连接' })).toBeVisible() // 测试连接不写配置，保留

    await sheet.getByRole('tab', { name: '企业微信' }).click()
    await expect(sheet).toContainText('WECOM_BOT_ID')
    await expect(sheet.getByRole('button', { name: '保存并连接' })).toHaveCount(0)
    expect(saves).toBe(0)
  })

  test('b3 设了运营口令时：打开设置不要口令，切到「模型」才弹口令框，取消后留在「账号」', async ({ page }) => {
    await page.route('**/admin/llm-config', (route) => json(route, { detail: '需要运营后台口令' }, 401))
    await page.goto('/')
    await passEntryFace(page)
    await page.getByRole('button', { name: '设置' }).click()
    const sheet = page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })
    await expect(sheet).toContainText('重置我的演示数据')
    await sheet.getByRole('tab', { name: '模型' }).click()
    const pw = page.getByRole('dialog').filter({ hasText: '运营后台口令' })
    await expect(pw).toBeVisible()
    await pw.getByRole('button', { name: '取消' }).click()
    await expect(pw).toBeHidden()
    await expect(sheet.getByRole('tab', { name: '账号', selected: true })).toBeVisible()
    await expect(sheet).toContainText('重置我的演示数据')
  })

  test('c 失效链接：显示失效说明和进入言行网页按钮，点按钮后地址是 /', async ({ page }) => {
    await page.route('**/api/link/abc', (route) => json(route, { purpose: 'handoff', status: 'expired', needs_login: false }))
    await page.goto('/l/abc')
    const landing = page.getByTestId('link-landing')
    await expect(landing).toContainText('链接已过期')
    await expect(landing).toContainText('链接 10 分钟内有效，并且只能打开一次。回到公众号重新发一次消息，就能拿到新的链接。')
    await expect(page).toHaveURL(/\/$/)
    await landing.getByRole('button', { name: '进入言行网页' }).click()
    await expect(landing).toHaveCount(0)
    await expect(page.getByTestId('entry-face')).toBeVisible()
  })

  test('d 绑定链接：未登录先登录，登录后不过人脸直接绑定，显示已绑定并可进入言行', async ({ page }) => {
    const state = await mockAuth(page)
    let binds = 0
    await page.route('**/api/link/b1', (route) => json(route, { purpose: 'bind', status: 'ok', needs_login: true }))
    await page.route('**/api/link/b1/bind', (route) => {
      binds += 1
      return state.loggedIn ? json(route, { ok: true, display_name: USER.display_name }) : needLogin(route)
    })
    await page.goto('/l/b1')
    const login = page.getByTestId('login-phone')
    await expect(login.getByRole('heading', { name: '绑定公众号' })).toBeVisible()
    await expect(login).toContainText('登录后，这个微信号会绑定到你的言行账号。')
    await loginWithDemoCode(page, '登录并绑定')

    const landing = page.getByTestId('link-landing')
    await expect(landing).toContainText('公众号已绑定')
    await expect(landing.locator('.auth-row').filter({ hasText: '绑定账号' }).locator('.v')).toHaveText('用户 1234')
    await expect(landing).toContainText('关闭本页回到公众号，直接发消息就能和言行对话。')
    expect(binds).toBe(1)
    await expect(page).toHaveURL(/\/$/)
    await landing.getByRole('button', { name: '进入言行网页' }).click()
    await passEntryFace(page)
    await expect(page.locator('.top .sub')).toContainText('用户 1234')
  })

  test('e 办理链接：打开后过人脸，输入框里是公众号里的原话', async ({ page }) => {
    let opens = 0
    await page.route('**/api/me', (route) => json(route, { user: { id: 1, display_name: '李明', phone_tail: '' }, auth_mode: 'demo' }))
    await page.route('**/api/link/xyz', (route) => json(route, { purpose: 'handoff', status: 'ok', needs_login: false }))
    await page.route('**/api/link/xyz/open', (route) => { opens += 1; return json(route, { purpose: 'handoff', text: '给我妈转500，备注生活费' }) })
    await page.goto('/l/xyz')
    const face = page.getByTestId('entry-face')
    await expect(face).toContainText('来自公众号或企业微信的请求：验证后自动带入，核对后再发送')
    await expect(page).toHaveURL(/\/$/) // 已消耗，地址改回首页
    await passEntryFace(page)
    await expect(page.getByPlaceholder(/说点什么/)).toHaveValue('给我妈转500，备注生活费')
    await expect(page.getByText('我是言行')).toBeVisible() // 带任务进来：第一条只放问候气泡（REQ-0014）
    await expect(page.getByTestId('welcome-card')).toHaveCount(0)
    await expect(page.locator('.top .sub')).toContainText('李明')
    expect(opens).toBe(1)
  })

  test('f 结果链接：还在生成时提示稍后刷新，刷新后显示完整回复', async ({ page }) => {
    let ready = false
    await page.route('**/api/link/r1', (route) => json(route, { purpose: 'result', status: 'ok', needs_login: false }))
    await page.route('**/api/link/r1/open', (route) => (ready
      ? json(route, { purpose: 'result', reply: { text: '你的活期余额为 28,650.32 元。' } })
      : json(route, { pending: true }, 409)))
    await page.goto('/l/r1')
    const landing = page.getByTestId('link-landing')
    await expect(landing).toContainText('结果还在生成')
    await expect(landing).toContainText('结果出来之前刷新不会用掉这个链接。')
    ready = true
    await landing.getByRole('button', { name: '刷新' }).click()
    await expect(landing.getByTestId('link-reply')).toHaveText('你的活期余额为 28,650.32 元。')
    await landing.getByRole('button', { name: '进入言行继续' }).click()
    await expect(page.getByTestId('entry-face')).toBeVisible()
  })

  test('g 结果链接：未登录先看结果，再点「进入言行继续」登录、过人脸，第一条只放问候气泡，不放欢迎卡', async ({ page }) => {
    await mockAuth(page)
    await page.route('**/api/link/r2', (route) => json(route, { purpose: 'result', status: 'ok', needs_login: false }))
    await page.route('**/api/link/r2/open', (route) => json(route, { purpose: 'result', reply: { text: '你的活期余额为 28,650.32 元。' } }))
    await page.goto('/l/r2')
    const landing = page.getByTestId('link-landing')
    await expect(landing.getByTestId('link-reply')).toHaveText('你的活期余额为 28,650.32 元。')
    await landing.getByRole('button', { name: '进入言行继续' }).click()
    await expect(page.getByTestId('login-phone').getByRole('heading', { name: '登录言行' })).toBeVisible()
    await loginWithDemoCode(page)
    await passEntryFace(page) // 等到问候气泡出现（欢迎数据已回来）
    await expect(page.getByTestId('welcome-card')).toHaveCount(0)
    await expect(page.locator('.top .sub')).toContainText('用户 1234')
  })
})
