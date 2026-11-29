// 按消息块截图：把聊天区展开成不滚动，再按选中消息的外接框加上下留白裁切
import { chromium } from '/Users/leeyl/Project/Bank_AGI/apps/web/node_modules/@playwright/test/index.mjs'
import fs from 'node:fs'
const specs = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
const outDir = process.argv[3]
const b = await chromium.launch()
const p = await b.newPage({ viewport: { width: 1530, height: 900 }, deviceScaleFactor: 3 })
await p.goto('file:///Users/leeyl/Project/Bank_AGI/dist/demo/言行答辩演示.html')
await p.waitForFunction(() => window.__demo && window.__demo.beats, null, { timeout: 60000 })
await p.waitForTimeout(1500)

async function reach(t) {
  await p.setViewportSize({ width: 1530, height: 900 })
  await p.evaluate(() => document.getElementById('cap-style')?.remove())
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
}

async function visibleFrame() {
  for (const h of await p.$$('#snap .buf iframe')) {
    const op = await h.evaluate((e) => +getComputedStyle(e.parentElement).opacity)
    if ((await h.boundingBox()) && op > 0.5) return h
  }
  return await p.$('#frame-host iframe')
}

for (const s of specs) {
  await reach(s.beat)
  const h = await visibleFrame()
  const f = await h.contentFrame()
  // 展开外层，避免 iframe 裁掉超出手机屏的部分
  await p.setViewportSize({ width: 1530, height: 4200 })
  await p.evaluate(() => {
    const st = document.createElement('style')
    st.id = 'cap-style'
    st.textContent = '#screen{height:4000px!important;overflow:visible!important} #snap .buf,#frame-host{height:3900px!important;overflow:visible!important} #snap .buf iframe,#frame-host iframe{height:4600px!important} #taps,#seek{display:none!important}'
    document.head.appendChild(st)
  })
  await f.evaluate((hideOverlay) => {
    let st = document.getElementById('cap-style-in')
    if (!st) { st = document.createElement('style'); st.id = 'cap-style-in'; document.head.appendChild(st) }
    st.textContent = 'html,body,#app,.phone{height:auto!important;min-height:0!important;overflow:visible!important} main.chat{flex:none!important;height:auto!important;max-height:none!important;overflow:visible!important}' +
      (hideOverlay ? ' .van-overlay,.van-popup{display:none!important}' : '')
  }, s.kind !== 'admin')
  await p.waitForTimeout(600)
  let rect
  if (s.kind === 'admin') {
    rect = await f.evaluate((s) => {
      const pop = [...document.querySelectorAll('.van-popup')].find((e) => e.getBoundingClientRect().height > 50)
      pop.style.maxHeight = 'none'; pop.style.height = 'auto'; pop.style.overflow = 'visible'
      pop.querySelectorAll('*').forEach((e) => { const cs = getComputedStyle(e); if (cs.overflowY === 'auto' || cs.overflowY === 'scroll') { e.style.overflow = 'visible'; e.style.maxHeight = 'none'; e.style.height = 'auto' } })
      const pr = pop.getBoundingClientRect()
      const ends = [...pop.querySelectorAll('*')].filter((e) => e.children.length === 0 && e.innerText && e.innerText.includes(s.endText))
      const er = ends.length ? ends[s.endIndex ?? 0].closest(s.endClosest || '*').getBoundingClientRect() : pr
      return { x: pr.x, y: pr.y, w: pr.width, bottom: er.bottom, ph: pr.height, found: ends.length }
    }, s)
    console.log('admin', JSON.stringify(rect))
    rect = { x: rect.x, y: rect.y, w: rect.w, h: rect.bottom - rect.y + 16 }
  } else {
    rect = await f.evaluate((s) => {
      const c = document.querySelector('main.chat')
      const ms = [...c.children]
      const hits = ms.map((m, i) => (m.innerText.includes(s.start) ? i : -1)).filter((i) => i >= 0)
      const i0 = hits[hits.length - 1] - (s.before || 0)
      const sel = ms.slice(i0, i0 + s.n)
      ms.forEach((m) => { if (!sel.includes(m)) m.style.display = 'none' })
      document.querySelectorAll('body *').forEach((e) => { if (c.contains(e) || e.contains(c)) return; const cs = getComputedStyle(e); if (cs.position === 'fixed' || cs.position === 'sticky' || e.matches('header.top')) e.style.visibility = 'hidden' })
      c.scrollTop = 0
      const cr = c.getBoundingClientRect()
      const top = Math.min(...sel.map((m) => m.getBoundingClientRect().top))
      const bot = Math.max(...sel.map((m) => m.getBoundingClientRect().bottom))
      const dbg = sel.map((m) => [...m.querySelectorAll('*')].slice(0, 12).map((e) => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return e.className + '@' + Math.round(r.y) + '/' + Math.round(r.height) + ' ' + cs.position + ' ' + cs.transform + ' ' + cs.opacity }).join('\n'))
      return { dbg, x: cr.x, w: cr.width, y: top - 16, h: bot - top + 32, texts: sel.map((m) => m.innerText.replace(/\s+/g, ' ').slice(0, 24)) }
    }, s)
    console.log(s.name, JSON.stringify(rect.texts)); if (process.env.DBG) console.log(rect.dbg.join('\n'))
  }
  // 子框架坐标 → 页面坐标（iframe 有缩放）
  await p.evaluate(() => { document.querySelectorAll('*').forEach((e) => { if (e.scrollTop) e.scrollTop = 0 }); window.scrollTo(0, 0) })
  await p.waitForTimeout(200)
  const box = await h.boundingBox()
  const scale = box.width / (await f.evaluate(() => document.documentElement.clientWidth))
  const clip = { x: box.x + rect.x * scale, y: box.y + rect.y * scale, width: rect.w * scale, height: rect.h * scale }
  console.log('  clip', JSON.stringify(clip), JSON.stringify(box))
  if (s.kind === 'admin' || clip.y >= 0) await p.screenshot({ path: `${outDir}/${s.name}.png`, clip })
  else { await f.locator('main.chat').screenshot({ path: `${outDir}/${s.name}.png` }); console.log('  (element shot)') }
  console.log('  ->', s.name, Math.round(clip.width * 3), 'x', Math.round(clip.height * 3))
}
if (process.env.DBG) await p.screenshot({ path: 'dbg_full.png', clip: { x: 150, y: 1600, width: 520, height: 900 } })
await b.close()
