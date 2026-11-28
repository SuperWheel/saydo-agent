// 演示主线用例的公共操作：重置数据、点快捷语 / 输入一句话、等这一轮回复完。
import { expect, test as base } from '@playwright/test'

export const test = base.extend({
  enter: [true, { option: true }], // 打开首页后自动过人脸页；专门测人脸页的用例 test.use({ enter: false })
  // 每个用例开头重置演示数据（余额、当日额度、熔断记录都回到种子状态），再打开首页、过进入前人脸核身
  page: async ({ page, request, enter }, use) => {
    const r = await request.post('/dev/seed') // 走 Vite 代理到测试后端
    expect(r.ok()).toBeTruthy()
    await page.goto('/')
    if (enter) await passEntryFace(page)
    await use(page)
  },
})
export { expect }

// 进入前人脸核身（模拟）：人脸页 → 开始验证 → 进入聊天页
export async function passEntryFace(page) {
  const face = page.getByTestId('entry-face')
  await expect(face).toContainText('为保护你的账户安全，请先完成人脸验证（演示环境为模拟）')
  await face.getByRole('button', { name: '开始验证' }).click()
  await expect(face).toHaveCount(0)
  await expect(page.getByText('你好，我是言行')).toBeVisible()
}

// 等这一轮回复完：等待气泡消失
export async function settled(page) {
  await expect(page.getByText(/正在理解你的意思|正在查询和核对数据|模型响应较慢/)).toHaveCount(0)
}

// 点输入框上方的快捷语
export async function chip(page, text) {
  await page.locator('.quick').getByText(text, { exact: true }).click()
  await settled(page)
}

// 手动输入一句话，回车发送
export async function say(page, text) {
  const input = page.getByPlaceholder(/说点什么/)
  await input.fill(text)
  await input.press('Enter')
  await settled(page)
}

export const cards = (page, id) => page.getByTestId(id)

// 完成本笔黄色确认和模拟人脸验证。定位本次新签发的挑战，避免操作历史卡。
export async function confirmYellow(page, card) {
  await expect(card).toContainText('🟡')
  const challenges = cards(page, 'auth-card')
  const previous = await challenges.count()
  await card.getByRole('button', { name: '确认', exact: true }).click()
  await expect(challenges).toHaveCount(previous + 1)
  await challenges.nth(previous).getByRole('button', { name: '模拟人脸识别' }).click()
}
