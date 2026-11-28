// 跨场景公共层（REQ-0007 前端 5.2–5.5）：服务未连接卡、资料分享、办理准备与换来源、确认核身回执、订单弹层。
// 聊天和 H05/H06/H11–H14 全部用 page.route 模拟，假数据字段按后端 codex/req0007-backend（scenes/api.py、banking.py、
// cards.py）对齐；进入页人脸、/dev/seed 走测试后端。
import { cards, expect, passEntryFace, say, test } from './helpers'

const json = (route, body, status = 200) =>
  route.fulfill({ status, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
const H11 = /\/api\/scene\/orders(\?.*)?$/
const H12 = /\/api\/scene\/orders\/([^/?]+)$/

// 模拟 /api/chat：respond(body, n) 返回这一轮的卡片；bodies 记下每次请求体
async function mockChat(page, respond) {
  const bodies = []
  await page.route('**/api/chat', async (route) => {
    const body = route.request().postDataJSON()
    bodies.push(body)
    const cardsOut = (await respond(body, bodies.length)) || []
    await json(route, { session_id: 'S-1', trace_id: `T-${bodies.length}`, reply: { text: '好的', source: 'template' }, cards: cardsOut })
  })
  await page.route('**/api/plans/sync', (route) => json(route, { text: '', cards: [] }))
  return bodies
}

const notice = (text) => ({ type: 'notice', level: 'info', text })

// 进入凭证失效：任一接口返回 401 + X-Entry-Required，App 回到人脸页（聊天区卸载）。这里借顶栏「订单」触发一次 H11
async function lockEntryByH11(page) {
  await page.route(H11, (route) => route.fulfill({ status: 401,
    headers: { 'content-type': 'application/json', 'X-Entry-Required': '1' }, body: JSON.stringify({ detail: '请重新完成人脸验证' }) }))
  await page.getByRole('button', { name: '订单', exact: true }).click()
  await expect(page.getByTestId('entry-face')).toBeVisible()
}

const SHOP_GAP = {
  type: 'mcp_gap', module: 'shop', required: true, scene_label: '网购商品',
  text: '网购服务当前未连接，买鞋暂时不能办理，没有生成订单，也没有扣款。',
  retry: { selection: { type: 'scene_retry', intent: 'shop_search', query: '步行鞋', budget_fen: 35000 } },
}

const settingsSheet = (page) => page.locator('.van-popup').filter({ has: page.getByRole('tab', { name: '账号' }) })

test.describe('服务未连接（5.2）', () => {
  test('必需模块：去设置查看 → MCP 页签定位网购并高亮 → 关掉设置自动重查一次；「重新查询」立即重发', async ({ page }) => {
    const bodies = await mockChat(page, (b) => (b.selection ? [notice('已重新查询网购')] : [SHOP_GAP]))
    await say(page, '帮我买双 350 元内的步行鞋')
    const gap = cards(page, 'mcp-gap-card')
    await expect(gap).toContainText('网购服务未连接')
    await expect(gap.locator('.van-tag')).toHaveText('未连接')
    await expect(gap).toContainText('网购服务当前未连接，买鞋暂时不能办理')
    await expect(gap).toContainText('受影响的业务')
    await expect(gap).toContainText('网购商品')
    await expect(gap).toContainText('历史订单和回执仍可查看')

    await gap.getByRole('button', { name: '去设置查看' }).click()
    const sheet = settingsSheet(page)
    await expect(sheet.getByRole('tab', { name: 'MCP 连接', selected: true })).toBeVisible()
    const row = sheet.locator('.svc[data-svc="shop"]')
    await expect(row).toHaveClass(/focus/)
    await expect(row).toHaveAccessibleName('网购，已连接，查看详情') // 行徽章仍是已连接
    await expect(sheet.getByTestId('mcp-focus-note')).toHaveText(
      '网购服务已在演示后台暂停。比赛版设置页不提供重新连接，恢复后回到对话会自动重新查询。')
    await expect(row).not.toHaveClass(/focus/, { timeout: 4000 }) // 2 秒后高亮退掉
    expect(bodies).toHaveLength(1)

    await page.locator('.van-overlay').filter({ visible: true }).click({ position: { x: 20, y: 20 } })
    await expect(sheet).toBeHidden()
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1].selection).toEqual(SHOP_GAP.retry.selection)
    await expect(page.getByText('已重新查询网购')).toHaveCount(1)
    await expect(gap).toContainText('网购服务未连接') // 本卡不变

    // 普通方式再开关一次设置：不会再重查
    await page.getByRole('button', { name: '设置', exact: true }).click()
    await expect(sheet.getByTestId('account-settings')).toBeVisible()
    await page.goBack()
    await expect(sheet).toBeHidden()

    await gap.getByRole('button', { name: '重新查询' }).click()
    await expect.poll(() => bodies.length).toBe(3)
    expect(bodies[2].selection).toEqual(SHOP_GAP.retry.selection)
    await expect(page.getByText('已重新查询网购')).toHaveCount(2)
  })

  test('日历未连接：手填时间提交 manual_time，卡片关闭并显示「已按 12:30 继续」', async ({ page }) => {
    const bodies = await mockChat(page, (b) => (b.selection ? [notice('按 12:30 筛选餐品')] : [{
      type: 'mcp_gap', module: 'calendar', required: false, text: '日历当前未连接，请手动填写送达截止时间',
      manual: { label: '送达截止时间', input: 'time', default: '12:20' },
    }]))
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const gap = cards(page, 'mcp-gap-card')
    await expect(gap).toContainText('日历服务未连接')
    await expect(gap.locator('.van-tag')).toHaveText('可手动填写')
    await expect(gap.getByRole('button', { name: '去设置查看' })).toHaveCount(0)
    const input = gap.getByLabel('送达截止时间')
    await expect(input).toHaveValue('12:20')
    await input.fill('12:30')
    await gap.getByRole('button', { name: '用这个时间继续' }).click()
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1].selection).toEqual({ type: 'manual_time', module: 'calendar', value: '12:30' })
    await expect(gap).toHaveClass(/closed/)
    await expect(gap.locator('.done-mask')).toHaveText('已按 12:30 继续')
  })

  test('卡片没有 retry：定位说明写「恢复后请回到对话重新发起」，关掉设置不重查', async ({ page }) => {
    const { retry, ...noRetry } = SHOP_GAP
    const bodies = await mockChat(page, () => [noRetry])
    await say(page, '帮我买双 350 元内的步行鞋')
    const gap = cards(page, 'mcp-gap-card')
    await expect(gap.getByRole('button', { name: '重新查询' })).toHaveCount(0)
    await gap.getByRole('button', { name: '去设置查看' }).click()
    const sheet = settingsSheet(page)
    await expect(sheet.getByTestId('mcp-focus-note')).toHaveText(
      '网购服务已在演示后台暂停。比赛版设置页不提供重新连接，恢复后请回到对话重新发起。')
    await page.goBack()
    await expect(sheet).toBeHidden()
    await page.waitForTimeout(300)
    expect(bodies).toHaveLength(1)
  })

  test('回归：不从卡片进入时，MCP 页签没有定位说明、没有高亮行', async ({ page }) => {
    await page.getByRole('button', { name: '设置' }).click()
    const sheet = settingsSheet(page)
    await sheet.getByRole('tab', { name: 'MCP 连接' }).click()
    await expect(sheet.getByTestId('mcp-list')).toContainText('已连接 9/9')
    await expect(sheet.getByTestId('mcp-focus-note')).toHaveCount(0)
    await expect(sheet.locator('.svc.focus')).toHaveCount(0)
  })
})

// 字段与后端 H13/H14 一致：外卖只能申请 purpose 'delivery'、fields 正好 ['address']；context_ref 是本单引用
const DISCLOSURE = {
  type: 'disclosure', recipient: 'food', recipient_label: '和府捞面', purpose: 'delivery',
  purpose_label: '配送这一单午餐', kind: 'address', context_ref: 'Q-lunch-1', validity_label: '本单完成前',
  fields: [{ key: 'address', label: '收货地址', required: true }],
}
// H13 真实返回：每个演示账号一条 address-<uid>。第二条只用于覆盖「多条档案要用户自己选」的组件分支
const ADDR = { ref: 'address-1', masked_label: '已核验的演示收货地址', verified: true }
const ADDRS = [ADDR, { ref: 'address-9', masked_label: '已核验的备用收货地址', verified: true }]
const GRANT_SCOPE = { recipient: 'food', purpose: 'delivery', context_ref: 'Q-lunch-1' }
const allowed = (b, grantRef = 'G-1') => ({
  status: 'allowed', grant_ref: grantRef, expires_at: '2026-11-28T12:40:00+08:00', ...GRANT_SCOPE,
  subject_ref: b.subject_ref, fields: b.fields, module_version: 1,
})

async function mockDisclosure(page, items) {
  const h13 = []
  const h14 = []
  await page.route(/\/api\/scene\/profile-refs/, (route) => {
    h13.push(new URL(route.request().url()).searchParams.get('kind'))
    return json(route, { items })
  })
  await page.route('**/api/scene/disclosures', (route) => {
    const b = route.request().postDataJSON()
    h14.push(b)
    return json(route, b.allow ? allowed(b) : { status: 'withheld', ...GRANT_SCOPE, subject_ref: b.subject_ref })
  })
  return { h13, h14 }
}


// 后端 expires_at 按演示时钟算（日期可能和浏览器不同），到期时间要按 expires_in_s 换算成本机时刻显示（scenes/ttl.js）
async function localHm(page, seconds) {
  return page.evaluate((sec) => [0, 60].map((slack) => {
    const d = new Date(Date.now() + sec * 1000 + slack * 1000)
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  }), seconds)
}

test.describe('资料分享（5.3）', () => {
  test('H14 带 expires_in_s：「有效至」按剩余秒数换算成本机时刻，不用演示时钟的 expires_at', async ({ page }) => {
    await mockChat(page, (b) => (b.selection ? [notice('已按授权继续')] : [DISCLOSURE]))
    await page.route(/\/api\/scene\/profile-refs/, (route) => json(route, { items: [ADDR] }))
    await page.route('**/api/scene/disclosures', (route) => {
      const b = route.request().postDataJSON()
      return json(route, { ...allowed(b), expires_at: '2026-05-01T03:07:00', expires_in_s: 1800 })
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await card.getByRole('button', { name: '同意分享' }).click()
    const want = await localHm(page, 1800)
    const text = await card.locator('.done-mask').textContent({ timeout: 10000 }).then(async () => {
      await expect(card.locator('.done-mask')).toContainText('有效至 ')
      return card.locator('.done-mask').textContent()
    })
    expect(text).not.toContain('03:07')
    expect(want.some((t) => text.endsWith(`有效至 ${t}`))).toBe(true)
  })

  test('一条已核验地址：默认选中，只申请必需的地址 → H14 载荷合法，对话收到 grant_ref', async ({ page }) => {
    const bodies = await mockChat(page, (b) => (b.selection ? [notice('已按授权继续')] : [DISCLOSURE]))
    const { h13, h14 } = await mockDisclosure(page, [ADDR])
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await expect(card).toContainText('资料分享')
    await expect(card).toContainText('单独授权')
    await expect(card).toContainText('和府捞面')
    await expect(card).toContainText('配送这一单午餐')
    await expect(card).toContainText('本单完成前')
    await expect(card).toContainText('收货地址')
    await expect(card).toContainText('只分享给这一家接收方，只用于这一单。付款还要你另外确认。')
    expect(h13).toEqual(['address'])
    await expect(card.getByRole('radio')).toHaveCount(1)
    await expect(card.getByLabel('已核验的演示收货地址')).toBeChecked()
    await expect(card.locator('.badge', { hasText: '已核验' })).toHaveCount(1)
    await expect(card.getByRole('switch')).toHaveCount(0) // 必需字段不出开关
    await card.getByRole('button', { name: '同意分享' }).click()

    await expect.poll(() => h14.length).toBe(1)
    const { request_id: requestId, ...rest } = h14[0]
    expect(rest).toEqual({ ...GRANT_SCOPE, fields: ['address'], subject_ref: 'address-1', allow: true })
    expect(typeof requestId).toBe('string')
    expect(requestId.length).toBeGreaterThan(8)
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1].selection).toEqual({ type: 'disclosure', context_ref: 'Q-lunch-1', grant_ref: 'G-1' })
    await expect(card.locator('.done-mask')).toHaveText('已同意向 和府捞面 分享地址，有效至 12:40')
    await expect(card).toHaveClass(/closed/)
  })

  test('拒绝分享 → H14 allow:false，省略字段和档案引用，状态框说明不会提交', async ({ page }) => {
    const bodies = await mockChat(page, (b) => (b.selection ? [notice('只保留可浏览的候选')] : [DISCLOSURE]))
    const { h14 } = await mockDisclosure(page, [ADDR])
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await expect(card.getByLabel('已核验的演示收货地址')).toBeChecked() // 只有一条时默认选中
    await card.getByRole('button', { name: '不分享', exact: true }).click()
    await expect.poll(() => h14.length).toBe(1)
    const { request_id: requestId, ...rest } = h14[0]
    expect(rest).toEqual({ ...GRANT_SCOPE, allow: false })
    expect(typeof requestId).toBe('string')
    await expect(card.locator('.done-mask')).toHaveText('已拒绝分享，只保留可浏览的候选，这一单不会提交')
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1].selection).toEqual({ type: 'disclosure', context_ref: 'Q-lunch-1', withheld: true })
  })

  test('多条地址未选时点「不分享」：只发送本单拒绝决定', async ({ page }) => {
    await mockChat(page, (b) => (b.selection ? [notice('只保留可浏览的候选')] : [DISCLOSURE]))
    const { h14 } = await mockDisclosure(page, ADDRS)
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await expect(card.getByRole('button', { name: '同意分享' })).toBeDisabled() // 两条时不默认选
    await card.getByRole('button', { name: '不分享', exact: true }).click()
    await expect.poll(() => h14.length).toBe(1)
    expect(h14[0]).toMatchObject({ ...GRANT_SCOPE, allow: false })
    expect(h14[0]).not.toHaveProperty('subject_ref')
    expect(h14[0]).not.toHaveProperty('fields')
    await expect(card.locator('.done-mask')).toHaveText('已拒绝分享，只保留可浏览的候选，这一单不会提交')
  })

  test('没有已核验地址：红色说明，只出「不分享，只浏览候选」，由 H14 记录拒绝', async ({ page }) => {
    const bodies = await mockChat(page, (b) => (b.selection ? [notice('只浏览候选')] : [DISCLOSURE]))
    const { h14 } = await mockDisclosure(page, [])
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await expect(card).toContainText('你还没有已核验的地址，这一单无法配送。可以只浏览候选。')
    await expect(card.getByRole('button', { name: '同意分享' })).toHaveCount(0)
    await card.getByRole('button', { name: '不分享，只浏览候选' }).click()
    await expect(card.locator('.done-mask')).toHaveText('已拒绝分享，只保留可浏览的候选，这一单不会提交')
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1].selection).toEqual({ type: 'disclosure', context_ref: 'Q-lunch-1', withheld: true })
    expect(h14).toHaveLength(1)
  })

  test('网络中断重试复用 request_id，换了地址换新的；响应挂起时连点「同意分享」只发一次', async ({ page }) => {
    await mockChat(page, (b) => (b.selection ? [notice('已按授权继续')] : [DISCLOSURE]))
    const h14 = []
    let release
    const hold = new Promise((r) => { release = r })
    await page.route(/\/api\/scene\/profile-refs/, (route) => json(route, { items: ADDRS }))
    await page.route('**/api/scene/disclosures', async (route) => {
      const b = route.request().postDataJSON()
      h14.push(b)
      if (h14.length <= 2) return route.abort('failed')
      await hold
      return json(route, allowed(b, 'G-9'))
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    const agree = card.getByRole('button', { name: '同意分享' })
    await card.getByLabel('已核验的演示收货地址').check()
    await agree.click()
    await expect(card).toContainText('网络中断，没有确认是否已记录，请重试')
    await agree.click()
    await expect.poll(() => h14.length).toBe(2)
    expect(h14[1].request_id).toBe(h14[0].request_id)
    await expect(card).toContainText('网络中断，没有确认是否已记录，请重试')
    await card.getByLabel('已核验的备用收货地址').check()
    await agree.dblclick()
    await expect.poll(() => h14.length).toBe(3)
    await page.waitForTimeout(300)
    expect(h14).toHaveLength(3)
    expect(h14[2].request_id).not.toBe(h14[0].request_id)
    expect(h14[2].subject_ref).toBe('address-9')
    expect(h14[2].fields).toEqual(['address'])
    release()
    await expect(card.locator('.done-mask')).toHaveText('已同意向 和府捞面 分享地址，有效至 12:40')
  })

  test('H14 返回与请求不符（同意却是 withheld）：按响应不完整处理，可重试', async ({ page }) => {
    await mockChat(page, (b) => (b.selection ? [notice('已按授权继续')] : [DISCLOSURE]))
    const h14 = []
    await page.route(/\/api\/scene\/profile-refs/, (route) => json(route, { items: [ADDR] }))
    await page.route('**/api/scene/disclosures', (route) => {
      const b = route.request().postDataJSON()
      h14.push(b)
      return json(route, h14.length === 1 ? { status: 'withheld', ...GRANT_SCOPE, subject_ref: b.subject_ref } : allowed(b))
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await card.getByRole('button', { name: '同意分享' }).click()
    await expect(card).toContainText('网络中断，没有确认是否已记录，请重试')
    await card.getByRole('button', { name: '同意分享' }).click()
    await expect(card.locator('.done-mask')).toHaveText('已同意向 和府捞面 分享地址，有效至 12:40')
    expect(h14[1].request_id).toBe(h14[0].request_id)
  })

  test('H14 响应挂起时锁屏：放行后重新过人脸，对话收到 grant_ref 一次', async ({ page }) => {
    const bodies = await mockChat(page, (b) => (b.selection ? [notice('已按授权继续')] : [DISCLOSURE]))
    const h14 = []
    let release
    const hold = new Promise((r) => { release = r })
    await page.route(/\/api\/scene\/profile-refs/, (route) => json(route, { items: [ADDR] }))
    await page.route('**/api/scene/disclosures', async (route) => {
      const b = route.request().postDataJSON()
      h14.push(b)
      await hold
      return json(route, allowed(b))
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    await cards(page, 'disclosure-card').getByRole('button', { name: '同意分享' }).click()
    await expect.poll(() => h14.length).toBe(1)
    await lockEntryByH11(page)
    await expect(cards(page, 'disclosure-card')).toHaveCount(0)
    const answered = page.waitForResponse('**/api/scene/disclosures')
    release()
    await answered
    await page.waitForTimeout(300) // 结果在聊天区卸载时到达
    await passEntryFace(page)
    const card = cards(page, 'disclosure-card')
    await expect(card.locator('.done-mask')).toHaveText('已同意向 和府捞面 分享地址，有效至 12:40')
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1].selection).toEqual({ type: 'disclosure', context_ref: 'Q-lunch-1', grant_ref: 'G-1' })
    await page.waitForTimeout(300)
    expect(bodies.filter((b) => b.selection?.grant_ref)).toHaveLength(1)
    expect(h14).toHaveLength(1)
  })

  test('选了第二条地址后 H14 中断，锁屏重进：所选地址保留，重试复用 request_id', async ({ page }) => {
    await mockChat(page, (b) => (b.selection ? [notice('已按授权继续')] : [DISCLOSURE]))
    const h14 = []
    await page.route(/\/api\/scene\/profile-refs/, (route) => json(route, { items: ADDRS }))
    await page.route('**/api/scene/disclosures', (route) => {
      const b = route.request().postDataJSON()
      h14.push(b)
      if (h14.length === 1) return route.abort('failed')
      return json(route, allowed(b, 'G-2'))
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    let card = cards(page, 'disclosure-card')
    await card.getByLabel('已核验的备用收货地址').check()
    await card.getByRole('button', { name: '同意分享' }).click()
    await expect(card).toContainText('网络中断，没有确认是否已记录，请重试')
    await lockEntryByH11(page)
    await passEntryFace(page)
    card = cards(page, 'disclosure-card')
    await expect(card.getByLabel('已核验的备用收货地址')).toBeChecked()
    await card.getByRole('button', { name: '同意分享' }).click()
    await expect.poll(() => h14.length).toBe(2)
    expect(h14[1].subject_ref).toBe('address-9')
    expect(h14[1].fields).toEqual(['address'])
    expect(h14[1].request_id).toBe(h14[0].request_id)
    await expect(card.locator('.done-mask')).toHaveText('已同意向 和府捞面 分享地址，有效至 12:40')
  })

  test('H13 响应没有 items：按读取失败处理，重试后出现地址', async ({ page }) => {
    await mockChat(page, (b) => (b.selection ? [notice('已按授权继续')] : [DISCLOSURE]))
    let n = 0
    await page.route(/\/api\/scene\/profile-refs/, (route) => { n += 1; return json(route, n === 1 ? { list: [ADDR] } : { items: [ADDR] }) })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await expect(card).toContainText('本人档案读取失败')
    await card.getByRole('button', { name: '重试' }).click()
    await expect(card.getByRole('radio')).toHaveCount(1)
  })

  test('H13 读取失败：「不分享」「同意分享」都不可点、不本地结束；重试成功后「不分享」照常调 H14 撤销', async ({ page }) => {
    const bodies = await mockChat(page, (b) => (b.selection ? [notice('只保留可浏览的候选')] : [DISCLOSURE]))
    const h14 = []
    let n = 0
    await page.route(/\/api\/scene\/profile-refs/, (route) => { n += 1; return n === 1 ? json(route, { detail: 'boom' }, 500) : json(route, { items: [ADDR] }) })
    await page.route('**/api/scene/disclosures', (route) => {
      const b = route.request().postDataJSON()
      h14.push(b)
      return json(route, { status: 'withheld', ...GRANT_SCOPE, subject_ref: b.subject_ref })
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'disclosure-card')
    await expect(card).toContainText('本人档案读取失败')
    await expect(card.getByRole('button', { name: '不分享，只浏览候选' })).toHaveCount(0)
    await expect(card.getByRole('button', { name: '不分享', exact: true })).toBeDisabled()
    await expect(card.getByRole('button', { name: '同意分享' })).toBeDisabled()
    await card.getByRole('button', { name: '不分享', exact: true }).click({ force: true })
    await page.waitForTimeout(300)
    expect(h14).toHaveLength(0)
    expect(bodies).toHaveLength(1)
    await expect(card).not.toHaveClass(/closed/)

    await card.getByRole('button', { name: '重试' }).click()
    await expect(card.getByLabel('已核验的演示收货地址')).toBeChecked()
    await card.getByRole('button', { name: '不分享', exact: true }).click()
    await expect.poll(() => h14.length).toBe(1)
    expect(h14[0]).toMatchObject({ ...GRANT_SCOPE, allow: false })
    expect(h14[0]).not.toHaveProperty('subject_ref')
    expect(h14[0]).not.toHaveProperty('fields')
    await expect(card.locator('.done-mask')).toHaveText('已拒绝分享，只保留可浏览的候选，这一单不会提交')
  })
})

// 字段与后端一致：ref 是报价号（Q-…），ref_version 从 1 开始；H05 借记卡 source_ref 'debit'，心愿罐 'pot:<心愿罐号>'
const CHECKOUT = {
  type: 'scene_checkout', operation: 'food.buy', ref: 'Q-lunch-1', ref_version: 1, title: '午餐 · 招牌牛肉饭',
  amount_fen: 3600, fees_fen: 400, fees_label: '配送费', expires_at: '2026-11-28T12:18:00+08:00',
  rows: [['商户', '和府捞面'], ['送达', '12:26 前']],
}
const SOURCES = {
  default_ref: 'debit',
  sources: [
    { source_ref: 'debit', type: 'debit', masked_label: '本人借记卡 · 1234', available_fen: 862000, eligible: true, reason: '' },
    { source_ref: 'pot:P1a2b3c4d5e6f', type: 'pot', masked_label: '心愿罐 · 日常餐费', available_fen: 60000, eligible: true, reason: '' },
    { source_ref: 'pot:P6f5e4d3c2b1a', type: 'pot', masked_label: '心愿罐 · 旅行基金', available_fen: 120000, eligible: false,
      reason: '本单与心愿罐用途不符' },
  ],
}
const SOURCE_LABEL = Object.fromEntries(SOURCES.sources.map((x) => [x.source_ref, x.masked_label]))
// 后端 cards.confirm_card 的形状；rows 末尾是 H06 追加的「业务 / 本单金额 / 资金来源」
const confirmCard = (actionId, level = 'YELLOW', sourceRef = 'debit') => ({
  type: 'confirm', action_id: actionId, digest: `dg-${actionId}-0123456789`, title: '午餐 · 招牌牛肉饭',
  rows: [['商户', '和府捞面'], ['业务', '午餐 · 招牌牛肉饭'], ['本单金额', '36.00 元'], ['资金来源', SOURCE_LABEL[sourceRef] || sourceRef]],
  fields: { operation: 'food.buy', ref: 'Q-lunch-1', source_ref: sourceRef },
  level, level_label: level === 'RED' ? '需要强验证' : '需要确认', reasons: ['向商户付款'],
  auth_hint: level === 'RED' ? '确认后需完成人脸识别 + 短信验证码（模拟）' : '确认后完成模拟人脸识别，也可在银行页面改用本人演示支付密码',
  expires_at: '2026-11-28T12:15:00', expires_in_s: 300, status: 'pending', amount: '36.00', amount_capital: '叁拾陆元整',
})

// H06：handler(body, n) 返回 { status, body } 或 'abort'；默认成功并按次数编号
async function mockPropose(page, handler) {
  const calls = []
  await page.route('**/api/scene/proposals', async (route) => {
    const b = route.request().postDataJSON()
    calls.push(b)
    const r = handler ? await handler(b, calls.length) : null
    if (r === 'abort') return route.abort('failed')
    if (r) return json(route, r.body, r.status)
    const id = `A-${calls.length}`
    return json(route, { action_id: id, digest: `dg-${id}`, card: confirmCard(id, 'YELLOW', b.source_ref), trace_id: `T-P${calls.length}` })
  })
  return calls
}

async function openCheckout(page, sources = SOURCES) {
  await page.route(/\/api\/scene\/funding-sources/, (route) => json(route, sources))
  await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
  const card = cards(page, 'checkout-card').last()
  await expect(card.getByRole('radio')).toHaveCount(sources.sources.length)
  return card
}

test.describe('办理准备（5.3/5.4）', () => {
  test('报价带 expires_in_s：「报价 … 前有效」按剩余秒数换算成本机时刻，不用演示时钟的 expires_at', async ({ page }) => {
    await mockChat(page, () => [{ ...CHECKOUT, expires_at: '2026-05-01T03:07:00', expires_in_s: 600 }])
    const card = await openCheckout(page)
    const want = await localHm(page, 600)
    await expect(card).toContainText('前有效')
    const text = await card.textContent()
    expect(text).not.toContain('03:07')
    expect(want.some((t) => text.includes(`报价 ${t} 前有效`))).toBe(true)
  })

  test('默认借记卡、罐可选、罐不可选带原因 → 生成确认卡 → 换付款来源：旧卡立即作废、调一次 H09 → 按新来源重新生成', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    const cancels = []
    let releaseCancel
    const cancelHold = new Promise((r) => { releaseCancel = r })
    await page.route(/\/api\/actions\/([^/]+)\/cancel$/, async (route) => {
      cancels.push(new URL(route.request().url()).pathname.split('/').at(-2))
      await cancelHold
      return json(route, { status: 'cancelled', message: '已取消' })
    })
    const h05 = []
    page.on('request', (r) => { if (r.url().includes('/api/scene/funding-sources')) h05.push(new URL(r.url()).searchParams) })
    const calls = await mockPropose(page)
    const card = await openCheckout(page)
    expect(h05[0].get('operation')).toBe('food.buy')
    expect(h05[0].get('ref')).toBe('Q-lunch-1')
    await expect(card).toContainText('午餐 · 招牌牛肉饭')
    await expect(card).toContainText('还未付款')
    await expect(card.locator('.money')).toHaveText('¥36.00')
    await expect(card).toContainText('含配送费 ¥4.00 · 报价 12:18 前有效')
    await expect(card).toContainText('可用 ¥8,620.00')
    await expect(card.getByLabel('本人借记卡 · 1234')).toBeChecked()
    await expect(card.getByLabel('心愿罐 · 日常餐费')).toBeEnabled()
    const blocked = card.getByLabel('心愿罐 · 旅行基金')
    await expect(blocked).toBeDisabled()
    await expect(blocked).toHaveAccessibleDescription('本单与心愿罐用途不符')
    await expect(card).toContainText('默认用借记卡付款。心愿罐只有你主动选择时才会用于这一单。')

    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    const { request_id: firstId, ...firstBody } = calls[0]
    expect(firstBody).toEqual({ operation: 'food.buy', ref: 'Q-lunch-1', ref_version: 1, session_id: 'S-1', source_ref: 'debit' })
    expect(firstId).toBeTruthy()
    await expect(card).toContainText('已按 本人借记卡 · 1234 生成确认卡')
    await expect(card.getByLabel('心愿罐 · 日常餐费')).toBeDisabled() // 生成后来源锁定

    await card.getByRole('button', { name: '换付款来源' }).click()
    const old = cards(page, 'confirm-card').first()
    await expect(old).toHaveClass(/closed/) // H09 还没返回，旧卡已经不能再点
    await expect(old.locator('.done-mask')).toHaveText('已换付款来源，这张确认卡作废')
    await expect(old.getByRole('button', { name: '确认', exact: true })).toHaveCount(0)
    await expect.poll(() => cancels).toEqual(['A-1'])
    releaseCancel()
    await expect(old.locator('.done-mask')).toHaveText('已换付款来源，这张确认卡作废，没有发生资金变动')
    const regen = card.getByRole('button', { name: '按新来源重新生成' })
    await expect(regen).toBeDisabled() // 来源没变不能重新生成
    await card.getByLabel('心愿罐 · 日常餐费').check()
    await regen.click()
    await expect(cards(page, 'confirm-card')).toHaveCount(2)
    expect(calls[1].source_ref).toBe('pot:P1a2b3c4d5e6f')
    expect(calls[1]).not.toHaveProperty('pot_id') // 心愿罐只用 source_ref 传，不另传 pot_id
    expect(calls[1].request_id).toBeTruthy()
    expect(calls[1].request_id).not.toBe(calls[0].request_id)
    await expect(old.locator('.done-mask')).toHaveText('已换付款来源，这张确认卡作废，没有发生资金变动')
    const fresh = cards(page, 'confirm-card').last()
    await expect(fresh).not.toHaveClass(/closed/)
    await expect(fresh).toContainText('心愿罐 · 日常餐费') // 新卡按新来源生成
    await expect(card).toContainText('已按 心愿罐 · 日常餐费 生成确认卡')
    expect(cancels).toEqual(['A-1'])
  })

  test('原确认卡已在办理（H09 失败）：提示不能再换来源，不出重新生成', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    const calls = await mockPropose(page)
    await page.route(/\/api\/actions\/([^/]+)\/cancel$/, (route) => json(route, { detail: '动作已在执行' }, 409))
    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    await card.getByRole('button', { name: '换付款来源' }).click()
    await expect(card).toContainText('原确认卡已在办理，不能再换付款来源')
    await expect(card.getByRole('button', { name: '按新来源重新生成' })).toHaveCount(0)
    await expect(card.getByRole('button', { name: '换付款来源' })).toHaveCount(0)
    await expect(card.getByLabel('心愿罐 · 日常餐费')).toBeDisabled()
    expect(calls).toHaveLength(1)
  })

  test('H09 暂时失败（响应读不出、不是 cancelled、500、网络、401）：旧卡保持作废，「重试」再调 H09，拿到 cancelled 才能重新生成', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    await mockPropose(page)
    const cancels = []
    await page.route(/\/api\/actions\/([^/]+)\/cancel$/, (route) => {
      cancels.push(new URL(route.request().url()).pathname.split('/').at(-2))
      const n = cancels.length
      if (n === 1) return route.fulfill({ status: 200, headers: { 'content-type': 'application/json' }, body: 'not json' })
      if (n === 2) return json(route, { status: 'executing' })
      if (n === 3) return json(route, { detail: 'boom' }, 500)
      if (n === 4) return route.abort('failed')
      if (n === 5) return json(route, { detail: '未授权' }, 401)
      return json(route, { status: 'cancelled', message: '已取消' })
    })
    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    await card.getByRole('button', { name: '换付款来源' }).click()
    const old = cards(page, 'confirm-card').first()
    const retry = card.getByRole('button', { name: '重试', exact: true })
    for (let i = 1; i <= 5; i += 1) {
      await expect.poll(() => cancels.length).toBe(i)
      await expect(retry).toBeEnabled()
      await expect(card).toContainText('取消原确认卡没有完成，请重试')
      await expect(card).not.toContainText('不能再换付款来源')
      await expect(card.getByRole('button', { name: '按新来源重新生成' })).toHaveCount(0)
      await expect(old).toHaveClass(/closed/)
      await expect(old.locator('.done-mask')).toHaveText('已换付款来源，这张确认卡作废')
      await retry.click()
    }
    await expect.poll(() => cancels.length).toBe(6)
    expect(new Set(cancels)).toEqual(new Set(['A-1']))
    await expect(old.locator('.done-mask')).toHaveText('已换付款来源，这张确认卡作废，没有发生资金变动')
    await expect(card.getByRole('button', { name: '按新来源重新生成' })).toBeVisible()
    await expect(card).not.toContainText('取消原确认卡没有完成')
    await expect(page.getByTestId('entry-face')).toHaveCount(0)
  })

  test('H09 返回 410 / 404：按已在办理锁定', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    await mockPropose(page)
    let status = 410
    await page.route(/\/api\/actions\/([^/]+)\/cancel$/, (route) => json(route, { detail: '动作已结束' }, status))
    for (const s of [410, 404]) {
      status = s
      const card = await openCheckout(page)
      await card.getByRole('button', { name: '生成确认卡' }).click()
      await card.getByRole('button', { name: '换付款来源' }).click()
      await expect(card).toContainText('原确认卡已在办理，不能再换付款来源')
      await expect(card.getByRole('button', { name: '重试', exact: true })).toHaveCount(0)
    }
  })

  test('借记卡不可用、只有罐可用：不自动选罐，「生成确认卡」禁用，用户主动选后才可生成', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    const calls = await mockPropose(page)
    const card = await openCheckout(page, {
      default_ref: 'debit',
      sources: [
        { source_ref: 'debit', type: 'debit', masked_label: '本人借记卡 · 1234', available_fen: 1000, eligible: false, reason: '可用余额不足' },
        { source_ref: 'pot:P1a2b3c4d5e6f', type: 'pot', masked_label: '心愿罐 · 日常餐费', available_fen: 60000, eligible: true, reason: '' },
      ],
    })
    await expect(card.getByRole('radio', { checked: true })).toHaveCount(0)
    const go = card.getByRole('button', { name: '生成确认卡' })
    await expect(go).toBeDisabled()
    await card.getByLabel('心愿罐 · 日常餐费').check()
    await expect(go).toBeEnabled()
    await go.click()
    await expect.poll(() => calls.length).toBe(1)
    expect(calls[0].source_ref).toBe('pot:P1a2b3c4d5e6f')
  })

  test('生成确认卡后锁屏、重新过人脸：办理准备卡仍显示「已按…生成确认卡」', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    await mockPropose(page)
    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card).toContainText('已按 本人借记卡 · 1234 生成确认卡')
    await lockEntryByH11(page)
    await expect(cards(page, 'checkout-card')).toHaveCount(0)
    await passEntryFace(page)
    const again = cards(page, 'checkout-card')
    await expect(again).toContainText('已按 本人借记卡 · 1234 生成确认卡')
    await expect(again.getByRole('button', { name: '换付款来源' })).toBeVisible()
    await expect(again.getByRole('button', { name: '生成确认卡' })).toHaveCount(0)
  })

  test('H06 响应挂起时锁屏：放行后重新过人脸，确认卡出现一次', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    let release
    const hold = new Promise((r) => { release = r })
    const calls = await mockPropose(page, async () => { await hold; return null })
    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect.poll(() => calls.length).toBe(1)
    await lockEntryByH11(page)
    await expect(cards(page, 'checkout-card')).toHaveCount(0)
    const answered = page.waitForResponse('**/api/scene/proposals')
    release()
    await answered
    await page.waitForTimeout(300) // 结果在聊天区卸载时到达
    await passEntryFace(page)
    const again = cards(page, 'checkout-card')
    await expect(again).toContainText('已按 本人借记卡 · 1234 生成确认卡')
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    await page.waitForTimeout(300)
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls).toHaveLength(1)
  })

  test('选心愿罐后 H06 响应丢失、锁屏重进：H05 把罐标为不可选也不改选借记卡，重试原样复用 request_id 和来源', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    const calls = await mockPropose(page, (b, n) => (n === 1 ? 'abort' : null))
    let h05 = 0
    const held = { ...SOURCES.sources[1], available_fen: 24000, eligible: false, reason: '可用余额不足' }
    await page.route(/\/api\/scene\/funding-sources/, (route) => {
      h05 += 1
      return json(route, h05 === 1 ? SOURCES : { ...SOURCES, sources: [SOURCES.sources[0], held, SOURCES.sources[2]] })
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    let card = cards(page, 'checkout-card')
    await card.getByLabel('心愿罐 · 日常餐费').check()
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card).toContainText('网络中断，没有确认是否已生成，请重试')

    await lockEntryByH11(page)
    await passEntryFace(page)
    card = cards(page, 'checkout-card')
    await expect.poll(() => h05).toBe(2)
    const pot = card.getByLabel('心愿罐 · 日常餐费')
    await expect(pot).toBeDisabled() // H05 此刻把罐标为不可选（余额被自己的待确认动作占用）
    await expect(pot).toBeChecked() // 不自动改选借记卡
    await expect(card.getByLabel('本人借记卡 · 1234')).not.toBeChecked()
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls).toHaveLength(2)
    expect(calls[1]).toEqual(calls[0])
    expect(calls[1].source_ref).toBe('pot:P1a2b3c4d5e6f')
    await expect(card).toContainText('已按 心愿罐 · 日常餐费 生成确认卡')
  })

  test('H09 409「当前状态为 cancelled/invalidated/expired/rejected/failed」按已取消、可按新来源重新生成；executing/succeeded 仍锁定', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    await mockPropose(page)
    let status = ''
    let tries = 0
    await page.route(/\/api\/actions\/([^/]+)\/cancel$/, (route) => {
      tries += 1
      // 第一轮模拟响应丢失：第一次中断，重试时后端已是 cancelled，返回 409
      if (status === 'cancelled' && tries === 1) return route.abort('failed')
      return json(route, { detail: `当前状态为 ${status}，不能取消` }, 409)
    })
    for (const s of ['cancelled', 'invalidated', 'expired', 'rejected', 'failed']) {
      status = s
      tries = 0
      const card = await openCheckout(page)
      await card.getByRole('button', { name: '生成确认卡' }).click()
      await card.getByRole('button', { name: '换付款来源' }).click()
      const old = cards(page, 'confirm-card').last()
      if (s === 'cancelled') {
        await card.getByRole('button', { name: '重试', exact: true }).click()
        await expect.poll(() => tries).toBe(2)
      }
      await expect(card.getByRole('button', { name: '按新来源重新生成' })).toBeVisible()
      await expect(card).not.toContainText('不能再换付款来源')
      await expect(old.locator('.done-mask')).toHaveText('已换付款来源，这张确认卡作废，没有发生资金变动')
    }
    for (const s of ['executing', 'succeeded']) {
      status = s
      const card = await openCheckout(page)
      await card.getByRole('button', { name: '生成确认卡' }).click()
      await card.getByRole('button', { name: '换付款来源' }).click()
      await expect(card).toContainText('原确认卡已在办理，不能再换付款来源')
      await expect(card.getByRole('button', { name: '按新来源重新生成' })).toHaveCount(0)
    }
  })

  test('H06 嵌套 card 缺字段（有 type 无 digest）：按网络中断处理，重试复用 request_id', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    const calls = await mockPropose(page, (b, n) => (n === 1
      ? { status: 200, body: { action_id: 'A-1', digest: 'dg-A-1', card: { type: 'confirm', action_id: 'A-1' }, trace_id: 'T-P1' } }
      : null))
    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card).toContainText('网络中断，没有确认是否已生成，请重试')
    await expect(cards(page, 'confirm-card')).toHaveCount(0)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls).toHaveLength(2)
    expect(calls[1].request_id).toBe(calls[0].request_id)
  })

  test('H06 错误按后端 code：报价失效关闭（文案用后端 message）、MODULE_DISCONNECTED 出服务未连接卡、带 ref 的 409 不当成重复下单', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    const calls = await mockPropose(page, (b, n) => {
      if (n === 1) return { status: 409, body: { detail: { code: 'QUOTE_STALE', message: '原报价已失效，请重新核价', recoverable: true,
        ref: 'Q-lunch-1', current_version: 1 } } }
      if (n === 2) return { status: 409, body: { detail: { code: 'MODULE_DISCONNECTED', message: '外卖服务未连接，请到 设置 › MCP 连接 查看。', recoverable: true,
        ref: 'food', current_version: 2 } } }
      if (n === 4) return { status: 409, body: { detail: { code: 'ALREADY_SUBMITTED', ref: 'O-1', message: '该笔业务已受理，请查看原单。' } } }
      return { status: 409, body: { detail: { code: 'STOCK_CHANGED', ref: 'I-beef-rice', recoverable: true } } }
    })

    let card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card.locator('.done-mask')).toHaveText('原报价已失效，请重新核价')
    await expect(card).toHaveClass(/closed/)
    await expect(card.getByRole('button', { name: '生成确认卡' })).toHaveCount(0)
    await expect(card.getByRole('button', { name: '查看原单' })).toHaveCount(0)

    card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    const gap = cards(page, 'mcp-gap-card')
    await expect(gap).toContainText('外卖服务未连接')
    await expect(gap).toContainText('外卖服务未连接，请到 设置 › MCP 连接 查看。')
    await expect(card.locator('.done-mask')).toHaveText('外卖服务未连接，这一单没有提交')
    await expect(card).toHaveClass(/closed/)

    // 没有 message 时用前端兜底文案
    card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card.locator('.done-mask')).toHaveText('报价已变化，这一单没有提交。请回到候选重新选择。')
    card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card.getByRole('button', { name: '查看原单' })).toBeVisible()
    expect(calls).toHaveLength(4)
    await expect(cards(page, 'confirm-card')).toHaveCount(0)
  })

  test('付款来源不可用（SOURCE_UNAVAILABLE / SOURCE_NOT_FOUND）：显示后端原因、重新读 H05，换来源后用新 request_id 生成', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    const calls = await mockPropose(page, (b, n) => {
      if (n === 1) return { status: 409, body: { detail: { code: 'SOURCE_UNAVAILABLE', message: '可用余额不足', recoverable: true } } }
      if (n === 2) return { status: 404, body: { detail: { code: 'SOURCE_NOT_FOUND', message: '资金来源不存在', recoverable: false } } }
      return null
    })
    let h05 = 0
    const drained = { ...SOURCES.sources[0], available_fen: 1000, eligible: false, reason: '可用余额不足' }
    await page.route(/\/api\/scene\/funding-sources/, (route) => {
      h05 += 1
      return json(route, h05 === 1 ? SOURCES : { ...SOURCES, sources: [drained, ...SOURCES.sources.slice(1)] })
    })
    await say(page, '中午 12:40 开会，帮我点份 40 元内的午饭')
    const card = cards(page, 'checkout-card')
    await expect(card.getByLabel('本人借记卡 · 1234')).toBeChecked()
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card.getByRole('alert')).toHaveText('可用余额不足')
    await expect.poll(() => h05).toBe(2)
    await expect(card.getByLabel('本人借记卡 · 1234')).toBeDisabled()
    await expect(card.getByRole('radio', { checked: true })).toHaveCount(0) // 原来源不可用后不替用户改选心愿罐
    await expect(card).not.toHaveClass(/closed/)

    await card.getByLabel('心愿罐 · 日常餐费').check()
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card.getByRole('alert')).toHaveText('资金来源不存在')
    await expect.poll(() => h05).toBe(3)

    await card.getByLabel('心愿罐 · 日常餐费').check()
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls).toHaveLength(3)
    expect(calls[1].request_id).not.toBe(calls[0].request_id)
    expect(calls[2].request_id).not.toBe(calls[1].request_id)
    expect(calls[2].source_ref).toBe('pot:P1a2b3c4d5e6f')
  })

  test('网络中断后重试复用同一 request_id；连点两次只发一次 H06', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    let release
    const hold = new Promise((r) => { release = r })
    const calls = await mockPropose(page, async (b, n) => {
      if (n === 1) return 'abort'
      if (n === 2) return { status: 200, body: {} } // 200 但响应体不完整：按网络中断处理
      if (n === 4) await hold
      return null
    })
    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(card).toContainText('网络中断，没有确认是否已生成，请重试')
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect.poll(() => calls.length).toBe(2)
    await expect(card).toContainText('网络中断，没有确认是否已生成，请重试')
    await expect(cards(page, 'confirm-card')).toHaveCount(0)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    await expect(cards(page, 'confirm-card')).toHaveCount(1)
    expect(calls).toHaveLength(3)
    expect(calls[1].request_id).toBe(calls[0].request_id)
    expect(calls[2].request_id).toBe(calls[0].request_id)

    const card2 = await openCheckout(page)
    await card2.getByRole('button', { name: '生成确认卡' }).dblclick()
    await expect.poll(() => calls.length).toBe(4)
    await page.waitForTimeout(300)
    expect(calls).toHaveLength(4)
    release()
    await expect(cards(page, 'confirm-card')).toHaveCount(2)
    expect(calls[3].request_id).not.toBe(calls[0].request_id)
  })
})

test.describe('确认、核身、回执（5.4）', () => {
  test('黄级：确认 → 任选一种（默认人脸、可改支付密码）→ 回执带「查看原单」→ 订单详情', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    await mockPropose(page)
    await page.route(/\/api\/actions\/([^/]+)\/confirm$/, (route) => {
      const { digest } = route.request().postDataJSON()
      return json(route, { status: 'awaiting_auth', card: {
        type: 'auth', action_id: 'A-1', challenge_id: 'CH-1', digest, level: 'YELLOW', mode: 'any',
        summary: '向和府捞面支付 36.00 元', attempts_left: 3, expires_in_s: 300,
        factors: [{ factor: 'face', label: '人脸识别（模拟）', passed: false }, { factor: 'pay_password', label: '支付密码', passed: false }],
      } })
    })
    const verifies = []
    await page.route('**/api/auth/challenges/CH-1/verify', (route) => {
      verifies.push(route.request().postDataJSON())
      return json(route, { status: 'succeeded', card: {
        type: 'receipt', status: 'succeeded', status_label: '付款成功', title: '午餐 · 招牌牛肉饭', amount: '36.00',
        txn_no: 'TXN-1', action_id: 'A-1', order_id: 'O-1',
        rows: [['商户', '和府捞面'], ['资金来源', '本人借记卡 · 1234'], ['订单号', 'O-1'], ['银行状态', '已扣款'], ['机构状态', '处理中']],
        source: '核心系统（模拟）', watermark: '模拟回执 · 非真实交易',
        authorization: { source: 'bank_app', factors: ['face'], result: 'passed', confirmed_at: '2026-11-28T12:10:00', verified_at: '2026-11-28T12:10:03' },
      } })
    })
    const h12 = []
    await page.route(H12, (route) => {
      h12.push(route.request().url())
      return json(route, { order_id: 'O-1', domain: 'food', operation: 'food.buy', summary: '午餐 · 招牌牛肉饭', trip_id: null,
        parent_order_id: null, source_ref: 'debit', amount_fen: 3600, bank_state: 'paid', refund_fen: 0, receipt_ref: 'TXN-1',
        provider_state: 'accepted', provider_order_ref: 'food:O-1', created_at: '2026-11-28T12:10:03+08:00',
        as_of: '2026-11-28T12:11:00+08:00', stale: false })
    })

    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    const confirm = cards(page, 'confirm-card')
    await expect(confirm).toContainText('确认后完成模拟人脸识别，也可在银行页面改用本人演示支付密码')
    await confirm.getByRole('button', { name: '确认', exact: true }).click()
    const auth = cards(page, 'auth-card')
    await expect(auth).toContainText('🟡 任选一种验证')
    await expect(auth.getByRole('button', { name: '模拟人脸识别' })).toBeVisible()
    await expect(auth.getByRole('button', { name: '改用支付密码' })).toBeVisible()
    await auth.getByRole('button', { name: '模拟人脸识别' }).click()
    expect(verifies[0]).toEqual({ factor: 'face', value: expect.stringMatching(/^face-ok:/) })

    const receipt = cards(page, 'receipt-card')
    await expect(receipt).toContainText('付款成功')
    await expect(receipt.getByTestId('receipt-authorization')).toBeVisible() // 原有授权凭据行保留
    await expect(receipt.getByRole('button', { name: '查询原单' })).toHaveCount(0)
    await receipt.getByRole('button', { name: '查看原单 ›' }).click()
    const sheet = page.getByTestId('order-sheet')
    const detail = sheet.getByTestId('order-detail')
    await expect(detail).toContainText('订单号 O-1')
    await expect(detail.getByTestId('order-bank')).toContainText('已扣款')
    await expect(detail).toContainText('机构单号')
    await expect(detail).toContainText('food:O-1')
    expect(h12[0]).toContain('/api/scene/orders/O-1')
  })

  test('红级：核身卡按服务端两个因子显示「两步验证」，没有支付密码入口', async ({ page }) => {
    await mockChat(page, () => [CHECKOUT])
    await mockPropose(page, (b, n) => ({ status: 200, body: { action_id: `A-${n}`, digest: 'dg', card: confirmCard(`A-${n}`, 'RED') } }))
    await page.route(/\/api\/actions\/([^/]+)\/confirm$/, (route) => json(route, { status: 'awaiting_auth', card: {
      type: 'auth', action_id: 'A-1', challenge_id: 'CH-2', digest: 'dg', level: 'RED', mode: 'all',
      summary: '向和府捞面支付 36.00 元', attempts_left: 3, expires_in_s: 300, sms_preview: '验证码 123456',
      factors: [{ factor: 'face', label: '人脸识别（模拟）', passed: false }, { factor: 'sms', label: '短信验证码（模拟）', passed: false }],
    } }))
    const card = await openCheckout(page)
    await card.getByRole('button', { name: '生成确认卡' }).click()
    const confirm = cards(page, 'confirm-card')
    await expect(confirm).toContainText('🔴')
    await confirm.getByRole('button', { name: '确认', exact: true }).click()
    const auth = cards(page, 'auth-card')
    await expect(auth).toContainText('🔴 两步验证')
    await expect(auth).toContainText('人脸识别（模拟）')
    await expect(auth).toContainText('短信验证码（模拟）')
    await expect(auth.getByTestId('auth-use-pay_password')).toHaveCount(0)
    await expect(auth.getByText('改用支付密码')).toHaveCount(0)
  })

  test('回执结果未定：「查询原单」只调 H12（订单号取自 rows），把银行与机构状态写进黄色说明', async ({ page }) => {
    await mockChat(page, () => [{
      type: 'receipt', status: 'unknown', status_label: '结果待确认', title: '午餐 · 招牌牛肉饭', amount: '36.00', action_id: 'A-77',
      rows: [['商户', '和府捞面'], ['订单号', 'O-2'], ['银行状态', '已扣款'], ['机构状态', '处理中']],
      source: '核心系统（模拟）', watermark: '模拟回执 · 非真实交易',
    }])
    let h12 = 0
    const writes = []
    page.on('request', (r) => { if (r.method() !== 'GET' && r.url().includes('/api/scene/')) writes.push(r.url()) })
    await page.route(H12, (route) => {
      h12 += 1
      return json(route, { order_id: 'O-2', domain: 'food', operation: 'food.buy', summary: '午餐 · 招牌牛肉饭', source_ref: 'debit',
        bank_state: 'paid', provider_state: 'pending', amount_fen: 3600, refund_fen: 0, receipt_ref: 'TXN-2',
        created_at: '2026-11-28T12:20:00+08:00', as_of: '2026-11-28T12:21:00+08:00', stale: h12 > 1 })
    })
    await say(page, '午饭付了吗')
    const receipt = cards(page, 'receipt-card')
    await expect(receipt).toContainText('原单查询编号 A-77') // 原有文字保留
    await receipt.getByRole('button', { name: '查询原单' }).click()
    const note = receipt.getByTestId('receipt-order-state')
    await expect(note).toHaveText('银行：已扣款 ¥36.00；餐厅：结果未定，12:21 更新')
    await expect(note).toContainText('已扣款')
    await expect(note).toContainText('结果未定')
    expect(h12).toBe(1)
    // 第二次查询时机构服务已断开：写状态停在什么时候，不写「更新」
    await receipt.getByRole('button', { name: '查询原单' }).click()
    await expect(note).toHaveText('银行：已扣款 ¥36.00；餐厅：服务未连接，状态停在 11-28 12:21')
    expect(h12).toBe(2)
    expect(writes).toEqual([])
  })

  test('旧的鲜花回执（automation._order_result）也有「订单号」行但没有「机构状态」：不出「查看原单」「查询原单」，不调 H12', async ({ page }) => {
    const legacy = (status) => ({
      type: 'receipt', status, status_label: status === 'unknown' ? '结果待确认' : '鲜花订购成功', title: '鲜花订购', amount: '199.00',
      txn_no: 'TXN-M1', action_id: 'A-M1', rows: [['订单号', 'M-1'], ['商户', '花点时间'], ['配送', '今天 18:00 前']],
      source: '核心系统（模拟）', watermark: '模拟回执 · 非真实交易',
    })
    await mockChat(page, () => [legacy('succeeded'), legacy('unknown')])
    let h12 = 0
    await page.route(H12, (route) => { h12 += 1; return json(route, { detail: { code: 'ORDER_NOT_FOUND', message: '订单不存在' } }, 404) })
    await say(page, '给妈妈订一束花')
    const receipts = cards(page, 'receipt-card')
    await expect(receipts).toHaveCount(2)
    await expect(receipts.first()).toContainText('M-1')
    await expect(receipts.last()).toContainText('原单查询编号 TXN-M1') // 原有文字保留
    await expect(page.getByRole('button', { name: '查看原单 ›' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: '查询原单' })).toHaveCount(0)
    expect(h12).toBe(0)
  })
})

// OrderView 字段与后端 H11/H12 一致；bank_state 用后端码，provider_state 用各领域真实码（查不到文案的显示「状态未知」）
const order = (o) => ({ trip_id: null, parent_order_id: null, source_ref: 'debit', refund_fen: 0, receipt_ref: null,
  created_at: '2026-11-28T12:20:00+08:00', as_of: '2026-11-28T12:21:00+08:00', stale: false, ...o })
const ORDERS = [
  order({ order_id: 'O-F1', domain: 'food', operation: 'food.buy', summary: '午餐 · 招牌牛肉饭', amount_fen: 3600,
    bank_state: 'paid', provider_state: 'pending', receipt_ref: 'TXN-F1' }),
  order({ order_id: 'O-S1', domain: 'shop', operation: 'shop.buy', summary: '步行鞋 · 42 码', amount_fen: 32900,
    bank_state: 'refunded', refund_fen: 32900, provider_state: 'cancelled', receipt_ref: 'TXN-S1' }),
  order({ order_id: 'O-U1', domain: 'utility', operation: 'utility.pay', summary: '电费 · 2026-10', amount_fen: 18650,
    bank_state: 'paid', provider_state: 'settled', receipt_ref: 'TXN-U1' }),
  order({ order_id: 'O-T1', domain: 'travel', operation: 'trip.refund', summary: '高铁 · 北京南→上海虹桥', amount_fen: 32000,
    bank_state: 'refund_pending', provider_state: 'pending', trip_id: 'T-7', parent_order_id: 'O-T0', source_ref: 'debit' }),
]

test.describe('订单弹层（5.5）', () => {
  test('顶栏「订单」→ 四个领域 → 切「出行」→ 详情 stale 与结果未定 → 刷新只调 H12 → 返回列表', async ({ page }) => {
    const h11 = []
    const h12 = []
    const writes = []
    page.on('request', (r) => { if (r.method() !== 'GET' && /\/api\/(scene|actions)\//.test(r.url())) writes.push(r.url()) })
    await page.route(H11, (route) => {
      const q = new URL(route.request().url()).searchParams
      h11.push(q)
      const d = q.get('domain')
      return json(route, { items: d ? ORDERS.filter((o) => o.domain === d) : ORDERS })
    })
    await page.route(H12, (route) => {
      h12.push(route.request().url())
      return json(route, order({ ...ORDERS[3], ticket_ref: 'E123456', stale: true }))
    })

    await page.getByRole('button', { name: '订单' }).click()
    const sheet = page.getByTestId('order-sheet')
    await expect(sheet.locator('.sheet-title')).toHaveText('订单')
    const list = sheet.getByTestId('order-list')
    await expect(list.locator('.ord')).toHaveCount(4)
    expect(h11[0].get('domain')).toBeNull()
    await expect(list.getByRole('button', { name: '午餐 · 招牌牛肉饭，银行已扣款，餐厅结果未定' })).toBeVisible()
    await expect(list.locator('.badge', { hasText: '银行 已扣款' })).toHaveCount(2)
    await expect(list.locator('.badge', { hasText: '商家 已取消' })).toBeVisible()
    await expect(list.locator('.badge', { hasText: '银行 退款中' })).toBeVisible() // refund_pending
    await expect(list.locator('.badge', { hasText: '水电公司 已销账' })).toBeVisible() // 机构码值查 PROVIDER_STATES.utility，不显示原码
    await expect(list.locator('.badge', { hasText: '银行 已退款' })).toBeVisible()
    await expect(list).toContainText('¥36.00')
    await expect(list).toContainText('只显示你本人的订单')

    await sheet.getByRole('button', { name: '出行', exact: true }).click()
    await expect(list.locator('.ord')).toHaveCount(1)
    expect(h11.at(-1).get('domain')).toBe('travel')
    await expect(sheet.getByRole('button', { name: '出行', exact: true })).toHaveAttribute('aria-pressed', 'true')

    await list.getByRole('button', { name: /^高铁 · 北京南→上海虹桥/ }).click()
    const detail = sheet.getByTestId('order-detail')
    await expect(detail).toContainText('高铁 · 北京南→上海虹桥')
    await expect(detail).toContainText('订单号 O-T1')
    await expect(detail.locator('.d-money')).toHaveText('¥320.00')
    await expect(detail.getByTestId('order-bank')).toContainText('退款中')
    await expect(detail.getByTestId('order-provider')).toContainText('出行')
    await expect(detail.getByTestId('order-provider')).toContainText('结果未定')
    await expect(detail.getByTestId('order-stale')).toHaveText('出行服务当前未连接，机构状态停在 11-28 12:21。银行回执仍然有效。')
    await expect(detail.getByTestId('order-pending')).toHaveText('机构结果还没回来，言行会按原单继续查询。请勿重复付款。')
    for (const t of ['E123456', 'T-7', 'O-T0']) await expect(detail).toContainText(t)
    expect(h12).toHaveLength(1)
    await detail.getByRole('button', { name: '刷新' }).click()
    await expect.poll(() => h12.length).toBe(2)
    expect(h12[1]).toContain('/api/scene/orders/O-T1')
    expect(writes).toEqual([])

    await detail.getByRole('button', { name: '订单', exact: true }).click()
    await expect(sheet.getByTestId('order-detail')).toHaveCount(0)
    await expect(list.locator('.ord')).toHaveCount(1)

    // 手机返回键：详情先回列表，再按才关弹层
    await list.locator('.ord').first().click()
    await expect(sheet.getByTestId('order-detail')).toBeVisible()
    await page.goBack()
    await expect(sheet.getByTestId('order-detail')).toHaveCount(0)
    await expect(sheet.getByTestId('order-list')).toBeVisible()
    await page.goBack()
    await expect(sheet).toBeHidden()
    await expect(page.getByText('我是言行')).toBeVisible()
  })

  test('详情 404 空态；列表 500 错误态 → 重试', async ({ page }) => {
    let fail = true
    await page.route(H11, (route) => (fail ? json(route, { detail: 'boom' }, 500) : json(route, { items: ORDERS.slice(0, 1), next_cursor: 'C2' })))
    await page.route(H12, (route) => json(route, { detail: { code: 'ORDER_NOT_FOUND', message: '订单不存在', recoverable: false } }, 404))

    await page.getByRole('button', { name: '订单' }).click()
    const sheet = page.getByTestId('order-sheet')
    await expect(sheet.getByTestId('order-list')).toContainText('订单读取失败')
    fail = false
    await sheet.getByRole('button', { name: '重试' }).click()
    await expect(sheet.locator('.ord')).toHaveCount(1)
    await expect(sheet.getByRole('button', { name: '加载更多' })).toBeVisible()

    await sheet.locator('.ord').first().click()
    await expect(sheet.getByTestId('order-detail')).toContainText('这笔订单不存在，或不属于当前账号')
  })

  test('加载更多失败：保留已加载的行，「加载失败，重试」用同一个 cursor', async ({ page }) => {
    const cursors = []
    await page.route(H11, (route) => {
      const c = new URL(route.request().url()).searchParams.get('cursor')
      cursors.push(c)
      if (!c) return json(route, { items: ORDERS.slice(0, 2), next_cursor: 'C2' })
      if (cursors.filter((x) => x === 'C2').length === 1) return json(route, { detail: 'boom' }, 500)
      return json(route, { items: ORDERS.slice(2) })
    })
    await page.getByRole('button', { name: '订单', exact: true }).click()
    const sheet = page.getByTestId('order-sheet')
    await expect(sheet.locator('.ord')).toHaveCount(2)
    await sheet.getByRole('button', { name: '加载更多' }).click()
    const retry = sheet.getByRole('button', { name: '加载失败，重试' })
    await expect(retry).toBeVisible()
    await expect(sheet.locator('.ord')).toHaveCount(2)
    await retry.click()
    await expect(sheet.locator('.ord')).toHaveCount(4)
    expect(cursors).toEqual([null, 'C2', 'C2'])
    await expect(sheet).toContainText('只显示你本人的订单')
  })

  test('响应缺字段：H11 没有 items 按读取失败、可重试；H12 没有 order_id 按详情读取失败', async ({ page }) => {
    let bad = true
    await page.route(H11, (route) => (bad ? json(route, { next_cursor: null }) : json(route, { items: ORDERS.slice(0, 1) })))
    await page.route(H12, (route) => json(route, { domain: 'food', bank_state: 'paid', provider_state: 'pending' }))
    await page.getByRole('button', { name: '订单', exact: true }).click()
    const sheet = page.getByTestId('order-sheet')
    await expect(sheet.getByTestId('order-list')).toContainText('订单读取失败')
    bad = false
    await sheet.getByRole('button', { name: '重试' }).click()
    await expect(sheet.locator('.ord')).toHaveCount(1)
    await sheet.locator('.ord').first().click()
    await expect(sheet.getByTestId('order-detail')).toContainText('订单详情读取失败')
  })

  test('详情 H12 对账后状态变了（待退款→已退）：返回列表，同一行用详情结果覆盖', async ({ page }) => {
    const stale = order({ ...ORDERS[1], bank_state: 'refund_pending', refund_fen: 0, provider_state: 'cancelled' })
    await page.route(H11, (route) => json(route, { items: [ORDERS[0], stale] }))
    await page.route(H12, (route) => json(route, order({ ...ORDERS[1], as_of: '2026-11-28T12:35:00+08:00' })))
    await page.getByRole('button', { name: '订单', exact: true }).click()
    const sheet = page.getByTestId('order-sheet')
    const row = sheet.locator('.ord[data-order="O-S1"]')
    await expect(row.locator('.badge', { hasText: '银行 退款中' })).toBeVisible()
    await expect(row).toContainText('12:21')
    await row.click()
    const detail = sheet.getByTestId('order-detail')
    await expect(detail.getByTestId('order-bank')).toContainText('已退款')
    await detail.getByRole('button', { name: '订单', exact: true }).click()
    await expect(sheet.getByTestId('order-detail')).toHaveCount(0)
    await expect(row.locator('.badge', { hasText: '银行 已退款' })).toBeVisible()
    await expect(row.locator('.badge', { hasText: '银行 退款中' })).toHaveCount(0)
    await expect(row).toHaveAccessibleName('步行鞋 · 42 码，银行已退款，商家已取消')
    await expect(row).toContainText('12:35')
    await expect(sheet.locator('.ord[data-order="O-F1"]').locator('.badge', { hasText: '银行 已扣款' })).toBeVisible()
  })

  test('列表为空时显示空态说明', async ({ page }) => {
    await page.route(H11, (route) => json(route, { items: [] }))
    await page.getByRole('button', { name: '订单' }).click()
    await expect(page.getByTestId('order-list')).toContainText('还没有跨场景订单。点外卖、网购、缴水电费或买票之后会出现在这里。')
  })
})

// 澄清卡（设计稿 Clarify.dc.html）：后端 clarify 卡带 missing:[{field,label,presets}]（生日备礼、午餐、出差、网购的追问）
const LUNCH_CLARIFY = {
  type: 'clarify', question: '请补充午餐预算和最晚送达时间，例如40 元、12:30。', options: [], scene: 'food', scene_data: {},
  missing: [
    { field: 'budget', label: '午餐预算', presets: ['40 元', '50 元', '60 元'] },
    { field: 'deliver_before', label: '最晚送达时间', presets: ['12:30', '12:40', '13:00'] },
  ],
}
const TIME_CLARIFY = { ...LUNCH_CLARIFY, question: '请补充最晚送达时间，例如12:30。', missing: [LUNCH_CLARIFY.missing[1]] }

test.describe('澄清卡（预设项 + 输入框）', () => {
  test('一次只问第一项：点预设按原话发回对话（同一 session_id），卡片收起成「你选了 50 元 · 已发送」', async ({ page }) => {
    const bodies = await mockChat(page, (b, n) => (n === 1 ? [LUNCH_CLARIFY] : [TIME_CLARIFY]))
    await say(page, '帮我点份午饭')
    const q = cards(page, 'clarify-card').first()
    await expect(q.locator('.card-title')).toHaveText('午餐预算是多少？')
    await expect(q.getByTestId('clarify-option')).toHaveText(['40 元', '50 元', '60 元'])
    await expect(q).not.toContainText('12:30')
    await expect(q.getByTestId('clarify-input')).toHaveAttribute('placeholder', '输入午餐预算')
    await expect(q.getByTestId('clarify-send')).toBeDisabled()

    await q.getByTestId('clarify-option').nth(1).click()
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1]).toMatchObject({ session_id: 'S-1', text: '50 元' })
    expect(bodies[1].selection ?? null).toBeNull()
    await expect(q.getByTestId('clarify-done')).toHaveText(/你选了\s*50 元\s*已发送/)
    await expect(q.getByTestId('clarify-option').nth(1)).toHaveClass(/on/)
    await expect(q.getByTestId('clarify-option').nth(0)).toHaveClass(/dim/)
    await expect(q.getByTestId('clarify-input')).toHaveCount(0)
    await expect(page.locator('.chat').getByText('50 元', { exact: true }).first()).toBeVisible() // 用户气泡

    const next = cards(page, 'clarify-card').nth(1)
    await expect(next.locator('.card-title')).toHaveText('最晚送达时间是几点？')
  })

  test('自填：输入后发送可点；时间看不懂时红边加一句说明、不发出；改成 12:50 后发出并收起', async ({ page }) => {
    const bodies = await mockChat(page, (b, n) => (n === 1 ? [TIME_CLARIFY] : [notice('按 12:50 筛选餐品')]))
    await say(page, '帮我点份午饭')
    const q = cards(page, 'clarify-card').last()
    const input = q.getByTestId('clarify-input')
    const send = q.getByTestId('clarify-send')
    await input.fill('   ')
    await expect(send).toBeDisabled()
    await input.fill('下午吧')
    await expect(input).toHaveClass(/fill/)
    await expect(send).toBeEnabled()
    await send.click()
    await expect(q.getByTestId('clarify-error')).toHaveText('请输入具体时间，例如 12:30。')
    await expect(input).toHaveClass(/err/)
    await page.waitForTimeout(200)
    expect(bodies).toHaveLength(1)

    await input.fill('12:50')
    await expect(q.getByTestId('clarify-error')).toHaveCount(0)
    await input.press('Enter')
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1]).toMatchObject({ session_id: 'S-1', text: '12:50' })
    await expect(q.getByTestId('clarify-done')).toHaveText(/你选了\s*12:50\s*已发送/)
    await expect(q.getByTestId('clarify-option')).toHaveCount(3)
    for (let i = 0; i < 3; i += 1) await expect(q.getByTestId('clarify-option').nth(i)).toHaveClass(/dim/)
  })

  test('没有 missing 时沿用 options：卡头是后端问题，点选带 selection，不出输入框', async ({ page }) => {
    const pick = { type: 'wealth_pick_confirm', op: 'compare', codes: ['WM01', 'WM02'], pid: 'p1' }
    const bodies = await mockChat(page, (b, n) => (n === 1 ? [{
      type: 'clarify', question: '你说的是这几款吗？第一个是稳盈 30 天，第二个是安享 90 天。',
      options: [{ label: '是这几款，开始对比', detail: '稳盈 30 天：R2；安享 90 天：R2', selection: pick },
        { label: '不是，我重新说', selection: { type: 'wealth_pick_confirm', op: 'cancel', pid: 'p1' } }],
    }] : [notice('开始对比')]))
    await say(page, '第一个和第二个哪个好')
    const q = cards(page, 'clarify-card').last()
    await expect(q.locator('.card-title')).toHaveText('你说的是这几款吗？第一个是稳盈 30 天，第二个是安享 90 天。')
    await expect(q.getByTestId('clarify-input')).toHaveCount(0)
    await expect(q).toContainText('稳盈 30 天：R2；安享 90 天：R2')
    await q.getByText('是这几款，开始对比', { exact: true }).click()
    await expect.poll(() => bodies.length).toBe(2)
    expect(bodies[1].selection).toEqual(pick)
    await expect(q.getByTestId('clarify-done')).toContainText('是这几款，开始对比')
  })
})
