// REQ-0007 联调：不用 route mock，连 Playwright 自起的真实后端（规则模式，不调模型）。
// 从聊天自然语言入口出发，外卖、网购、水电各走一条主路径，到看见真实候选和报价、推出付款卡为止。
// 付款卡现在是 _pending5 的临时垫片（5 号包没合进来），这里不点「生成确认卡」。
//
// 时钟：playwright.config 给后端设了 DEMO_DATE=2026-10-30（日期挪到这天，时分秒照真实时间走）。场景报价只给绝对的
// expires_at（按后端演示时钟），前端拿本机时间倒计时，两边日期不同时报价一出来就是「已过期」，走不到付款卡。
// 主路径用例先把浏览器时钟对齐到后端演示日期（相当于不设 DEMO_DATE 的部署）；不对齐时的问题由最后一条 test.fail 记录，
// 后端在报价里补上剩余秒数（同确认卡的 expires_in_s）、前端改按它倒计时后，那条会变成意外通过，届时删掉。
import { cards, expect, passEntryFace, say, test } from './helpers.js'

const DEMO_DATE = '2026-10-30' // 和 playwright.config 的 webServer DEMO_DATE 一致

// 北京时间当前的「时:分」（分钟数）
const nowMinCn = () => {
  const d = new Date(Date.now() + 8 * 3600_000)
  return d.getUTCHours() * 60 + d.getUTCMinutes()
}
const hhmm = (min) => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`
// 后端演示时钟的「现在」：日期换成 DEMO_DATE，北京时间的时分秒不变
const demoNow = () => new Date(`${DEMO_DATE}T${new Date(Date.now() + 8 * 3600_000).toISOString().slice(11, 23)}+08:00`)

test.use({ enter: false }) // 先对齐时钟再过人脸页

async function open(page, { alignClock = true } = {}) {
  if (alignClock) await page.clock.install({ time: demoNow() })
  await page.reload()
  await passEntryFace(page)
}

// 外卖夹具从 12:00 起配送，鸡肉饭约 20–26 分钟送达；截止取 max(现在, 12:00) 后一小时，保证当天能送到
function lunchDeadline() {
  const deadline = Math.max(nowMinCn(), 12 * 60) + 60
  test.skip(deadline > 23 * 60 + 59, '北京时间太晚，当天已没有能送到的午餐')
  return deadline
}

test.describe('REQ-0007 联调（真实后端）', () => {
  test('外卖：一句话出午餐候选 → 选鸡肉饭 → 分享地址 → 本单报价 → 推出付款卡', async ({ page }) => {
    const deadline = lunchDeadline()
    await open(page)
    await say(page, `帮我点午餐外卖，预算40元，最晚${hhmm(deadline)}送达`)

    const card = cards(page, 'food-scene-card').last()
    await expect(card).toBeVisible()
    await expect(card.getByTestId('food-deadline')).toHaveText(hhmm(deadline))
    await expect(card.getByTestId('food-constraints')).toContainText('¥40 以内（含配送费）')
    const options = card.getByTestId('food-option')
    await expect(options.filter({ hasText: '鸡肉饭' })).toContainText('¥36')
    await expect(options.filter({ hasText: '鸡肉饭' })).toContainText('午间厨房 · 含配送费 ¥4')
    await expect(options.filter({ hasText: '蔬菜饭' })).toContainText('¥32')

    await card.getByRole('button', { name: /^鸡肉饭，含配送费 36 元/ }).click()
    const pick = card.getByTestId('food-pick')
    await expect(pick.getByRole('radio')).toHaveText(['常规', '少饭'])
    await pick.getByRole('radio', { name: '少饭' }).click()
    await pick.getByRole('button', { name: '核对价格' }).click()

    const sheet = page.getByTestId('address-sheet').filter({ visible: true })
    await expect(sheet).toContainText('言行会把你选的地址分享给 午间厨房')
    await expect(sheet.getByTestId('address-option')).toContainText(['已核验的演示收货地址'])
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()

    const quote = card.getByTestId('food-quote')
    await expect(quote).toContainText('鸡肉饭 · 少饭 × 1')
    await expect(quote).toContainText('午间厨房')
    await expect(quote).toContainText(`早于 ${hhmm(deadline)} 截止`)
    await expect(quote.locator('.row', { hasText: '餐费' })).toContainText('¥32')
    await expect(quote.locator('.row', { hasText: '配送费' })).toContainText('¥4')
    await expect(quote.locator('.row.total')).toContainText('¥36')
    await expect(card).toContainText(/报价在 [45]:\d\d 内有效/)

    await card.getByRole('button', { name: '去确认' }).click()
    await expect(card.getByTestId('checkout-note')).toContainText('已生成 ¥36 的付款卡')
    const checkout = cards(page, 'scene-checkout-card').last()
    await expect(checkout).toContainText('外卖下单')
    await expect(checkout).toContainText('¥36')
  })

  test('网购：一句话出步行鞋候选 → 选 41 码 → 分享地址 → 本单报价 → 推出付款卡', async ({ page }) => {
    await open(page)
    await say(page, '帮我网购一双350元以内、适合平时走路的步行鞋')

    const card = cards(page, 'shop-scene-card').last()
    await expect(card).toBeVisible()
    await expect(card).toContainText('鞋服候选 · 2 款')
    const options = card.getByTestId('shop-option')
    await expect(options.nth(0)).toContainText('透气健步鞋（中老年款）')
    await expect(options.nth(0)).toContainText('¥269')
    await expect(options.nth(0)).toContainText('软底防滑，适合日常步行')
    await expect(options.nth(1)).toContainText('轻跑运动鞋（男女同款）')
    await expect(options.nth(1)).toContainText('¥329')

    await options.nth(0).getByRole('button', { name: /^透气健步鞋/ }).click()
    const pick = card.getByTestId('shop-pick')
    await expect(pick.getByRole('radio', { name: '42 码已售罄' })).toBeDisabled() // 夹具里 S303 的 42 码没货
    await pick.getByRole('radio', { name: '41 码', exact: true }).click()
    await pick.getByRole('button', { name: '填写收货地址并核价' }).click()

    const sheet = page.getByTestId('address-sheet').filter({ visible: true })
    await expect(sheet).toContainText('分享收货地址')
    await expect(sheet).toContainText('分享给 京东自营')
    await sheet.getByRole('button', { name: '允许分享并核价' }).click()

    const quote = card.getByTestId('shop-quote')
    await expect(quote).toContainText('透气健步鞋（中老年款） · 41 码 × 1')
    await expect(quote).toContainText('京东自营')
    await expect(quote.locator('.row', { hasText: '运费' })).toContainText('¥0')
    await expect(quote.locator('.row', { hasText: '预计送达' })).toContainText(/\d{2}-\d{2}/)
    await expect(quote.locator('.row.total')).toContainText('¥269')
    await expect(quote).toContainText('退货条款：')

    await card.getByRole('button', { name: '去确认' }).click()
    await expect(card.getByTestId('checkout-note')).toContainText('已生成 ¥269 的付款卡')
    const checkout = cards(page, 'scene-checkout-card').last()
    await expect(checkout).toContainText('网购下单')
    await expect(checkout).toContainText('¥269')
  })

  test('水电：一句话出家庭水电卡 → 真实账单、电表和规则 → 缴一笔推付款卡 → 电表 ¥30 报价推付款卡', async ({ page }) => {
    await open(page)
    await say(page, '帮我处理家里的水电')

    const card = cards(page, 'utility-card').last()
    await expect(card).toBeVisible()
    await expect(card.getByTestId('utility-rules')).toContainText('规则只查账和提醒，不会自动扣款。')
    // 入口账期是上个月（2026-09）：夹具里水费已销账、电费由机构代扣受理中，都不能勾
    const rows = card.getByTestId('bill-row')
    await expect(card).toContainText('本期账单 · 2026-09')
    await expect(rows).toHaveCount(2)
    await expect(rows.nth(0)).toContainText('家庭水费 · 尾号11')
    await expect(rows.nth(0)).toContainText('已销账')
    await expect(rows.nth(1)).toContainText('已有代扣 · 机构受理中')
    await expect(card.getByTestId('bill-pay')).toBeDisabled()

    // 本月（2026-10）两笔待缴
    await card.getByRole('button', { name: '下一期' }).click()
    await expect(card).toContainText('本期账单 · 2026-10')
    await expect(rows).toHaveCount(2)
    await expect(rows.nth(0)).toContainText('家庭水费 · 尾号11')
    await expect(rows.nth(1)).toContainText('家庭电费 · 尾号11')
    await expect(rows.nth(1)).toContainText('待缴')

    await rows.nth(1).click()
    await expect(card).toContainText('已选 1 笔')
    await card.getByTestId('bill-pay').click()
    await expect(rows.nth(1)).toContainText('待确认')
    await expect(cards(page, 'scene-checkout-card').last()).toContainText('缴纳家庭电费')

    const meter = card.getByTestId('meter-row')
    await expect(meter).toContainText('电表 · 表号 M06')
    await expect(meter).toContainText('¥16.00')
    await meter.getByRole('button', { name: '充值' }).click()
    const sheet = page.getByTestId('utility-topup-sheet')
    await expect(sheet.locator('.row', { hasText: '当前余额' })).toContainText('¥16.00')
    await expect(sheet.getByRole('radio')).toHaveText(['¥30.00', '¥50.00'])
    await sheet.getByRole('radio', { name: '¥30.00' }).click()
    const q = sheet.getByTestId('topup-quote')
    await expect(q).toContainText('预计充值后余额¥46.00')
    await expect(q).toContainText('储值上限¥200.00')
    await sheet.getByTestId('topup-confirm').click()
    await expect(sheet).toBeHidden()
    const checkout = cards(page, 'scene-checkout-card').last()
    await expect(checkout).toContainText('电表充值')
    await expect(checkout).toContainText('¥30')
  })

  // 已知问题（后端）：报价只有按演示时钟算的 expires_at。浏览器日期和 DEMO_DATE 不同时，前端倒计时一开始就是 0，
  // 报价显示「已过期」，没有「去确认」。修好后这条会意外通过，届时删掉。
  test('已知问题：浏览器日期与后端演示日期不同，外卖报价一出来就显示已过期', async ({ page }) => {
    test.fail()
    const deadline = lunchDeadline()
    await open(page, { alignClock: false })
    await say(page, `帮我点午餐外卖，预算40元，最晚${hhmm(deadline)}送达`)
    const card = cards(page, 'food-scene-card').last()
    await card.getByRole('button', { name: /^鸡肉饭，含配送费 36 元/ }).click()
    await card.getByTestId('food-pick').getByRole('button', { name: '核对价格' }).click()
    await page.getByTestId('address-sheet').filter({ visible: true }).getByRole('button', { name: '允许分享并核价' }).click()
    await expect(card.getByTestId('food-quote')).toContainText('¥36')
    await expect(card.getByRole('button', { name: '去确认' })).toBeVisible({ timeout: 5000 })
  })
})
