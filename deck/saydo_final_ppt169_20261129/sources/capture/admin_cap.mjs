// 运营后台：去掉手机圆角和遮罩，从弹层顶部截到「确认」这一步结束
import { chromium } from '/Users/leeyl/Project/Bank_AGI/apps/web/node_modules/@playwright/test/index.mjs'
const out = process.argv[2]
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1530, height: 900 }, deviceScaleFactor: 3 })
await p.goto('file:///Users/leeyl/Project/Bank_AGI/dist/demo/言行答辩演示.html')
await p.waitForFunction(() => window.__demo && window.__demo.beats, null, { timeout: 60000 })
await p.waitForTimeout(1500)
const t = '10.6#3'
const idx = await p.evaluate((t) => __demo.beats.indexOf(t), t)
const ch = await p.evaluate((i) => __demo.chapters[i], idx)
await p.evaluate((c) => __demo.jump(c), ch)
await p.waitForTimeout(800)
for (let k = 0; k < 60; k++) {
  const at = await p.evaluate(() => __demo.view().at)
  if (at >= idx) break
  await p.evaluate(() => __demo.next())
  await p.waitForTimeout(350)
}
await p.waitForTimeout(2500)
await p.evaluate(() => {
  const st = document.createElement('style')
  st.textContent = '#screen,#screen *{border-radius:0!important;clip-path:none!important} #taps,#seek,#statusbar{visibility:hidden!important}'
  document.head.appendChild(st)
})
let h = null
for (const x of await p.$$('iframe')) {
  if (!(await x.boundingBox())) continue
  const f = await x.contentFrame()
  if (await f.$('.sheet-pop')) h = x
}
const f = await h.contentFrame()
const r = await f.evaluate(() => {
  const st = document.createElement('style')
  st.textContent = '.sheet-pop{border-radius:0!important} .van-overlay{display:none!important}'
  document.head.appendChild(st)
  const pop = document.querySelector('.sheet-pop')
  // trace 卡片行：只保留选中卡片及其前面能完整放下的卡片
  const anyT = pop.querySelector('.t-text')
  let row = anyT.parentElement
  while (row && !['auto', 'scroll'].includes(getComputedStyle(row).overflowX)) row = row.parentElement
  const chips = [...row.children]
  const sel = chips.findIndex((c) => /active|selected|on|cur/.test(c.className))
  const si = sel >= 0 ? sel : chips.length - 1
  let k = si
  while (k > 0 && chips[si].getBoundingClientRect().right - chips[k - 1].getBoundingClientRect().left <= row.clientWidth - 2) k--
  chips.forEach((c, i) => { if (i < k || i > si) c.style.display = 'none' })
  row.scrollLeft = 0
  const pr = pop.getBoundingClientRect()
  const stages = [...pop.querySelectorAll('.stage')].filter((s) => s.getBoundingClientRect().bottom <= pr.bottom - 4)
  const last = stages[stages.length - 1].getBoundingClientRect()
  return { chipsInfo: chips.map((c) => c.className).join(','), si, k, x: pr.x, y: pr.y + 3, w: pr.width, bottom: last.bottom - 2, label: stages[stages.length - 1].innerText.slice(0, 20) }
})
await p.waitForTimeout(300)
const box = await h.boundingBox()
const scale = box.width / (await f.evaluate(() => document.documentElement.clientWidth))
const clip = { x: box.x + r.x * scale, y: box.y + r.y * scale, width: r.w * scale, height: (r.bottom - r.y) * scale }
console.log(JSON.stringify(r), JSON.stringify(clip))
await p.screenshot({ path: out, clip })
await b.close()
