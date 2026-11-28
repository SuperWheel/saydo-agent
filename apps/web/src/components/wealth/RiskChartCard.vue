<script setup>
// 对比页「风险图表」页签卡（设计规范 §7.3 风险等级、§7.4 收益与回撤、§9 测评过期、§10 无障碍）。
// 画法照设计稿 CompareDetail.dc.html 的 riskSegs / riskDots / riskRows / sc 移植；设计稿按内容宽 326 写死，这里按实际宽度换算。
// 适当性只看后端 products[i].fit.ok，前端不按等级自己判断。
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import TabCard from './TabCard.vue'
import { cmpVar, pct, signedPct, toneOf } from './format.js'

const props = defineProps({
  data: { type: Object, required: true }, // GET /api/wealth/compare 响应体
  colorIdx: { type: Array, default: () => [] }, // 与 products 同序的对比色槽位 0–3
})
const emit = defineEmits(['assess'])

const tab = ref('risk')
const riskSel = ref(null) // 风险等级：选中的产品代码（圆环和列表行联动）
const dotSel = ref(null) // 散点：选中的产品代码
const info = ref(false) // ⓘ 说明是否展开

const products = computed(() => props.data?.products ?? [])
const colorOf = (i) => cmpVar(props.colorIdx[i] ?? i)

// ---------- 风险等级 ----------
const profile = computed(() => props.data?.profile ?? null)
const valid = computed(() => profile.value?.valid === true)
const levelNum = computed(() => Math.min(5, Math.max(0, Number(profile.value?.level_num) || 0)))
const rangeText = (n) => (n <= 1 ? 'R1' : `R1–R${n}`)

const segs = computed(() => [1, 2, 3, 4, 5].map((r) => ({ label: `R${r}`, inRange: valid.value && r <= levelNum.value })))

// 刻度下方一行：范围内居中写「你的承受范围 R1–Rn」，其余段写「超出范围」；测评过期时不显示
const scaleNote = computed(() => {
  const n = levelNum.value
  if (!valid.value || n < 1) return null
  return { inSpan: `1 / ${n + 1}`, inText: `你的承受范围 ${rangeText(n)}`, outSpan: n < 5 ? `${n + 1} / 6` : null }
})

const noteText = computed(() => {
  const p = profile.value
  const n = levelNum.value
  let s = `你的风险承受能力为 ${p.level}，可购买 ${rangeText(n)} 产品`
  s += p.expires_on ? `，测评有效至 ${p.expires_on}。` : '。'
  if (n < 5) s += `${n === 4 ? 'R5' : `R${n + 1}–R5`} 产品可以对比，不能申购。`
  return s
})

const fitColor = (fit) => (fit?.ok === true ? 'var(--green-ink)' : fit?.ok === false ? 'var(--red-ink)' : 'var(--muted)')

// 同一等级多款时横向错开 18；圆心 = 段中心（CSS calc，随宽度自适应）
const riskDots = computed(() => {
  const byLevel = {}
  products.value.forEach((p) => { (byLevel[p.risk_level] = byLevel[p.risk_level] || []).push(p.code) })
  return products.value.map((p, i) => {
    const r = Math.min(5, Math.max(1, Number(p.risk_level) || 1))
    const same = byLevel[p.risk_level]
    const off = (same.indexOf(p.code) - (same.length - 1) / 2) * 18
    const cx = `calc((100% - 16px) / 5 * ${r - 0.5} + ${(r - 1) * 4 + off}px)`
    return {
      code: p.code, color: colorOf(i), cx, on: riskSel.value === p.code,
      aria: `${p.name}，${p.risk}，${p.fit?.text ?? ''}`,
    }
  })
})
const toggleRisk = (code) => { riskSel.value = riskSel.value === code ? null : code }

// ---------- 收益与回撤（散点） ----------
const H = 216
const plotEl = ref(null)
const W = ref(326)
let ro = null
watch(plotEl, (el) => {
  ro?.disconnect()
  if (!el) return
  W.value = el.clientWidth || 326
  if (typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(() => { W.value = el.clientWidth || 326 })
    ro.observe(el)
  }
})
onBeforeUnmount(() => ro?.disconnect())

function nice(span) {
  const raw = span / 3
  const p = Math.pow(10, Math.floor(Math.log10(raw)))
  const f = raw / p
  const m = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10
  return Number((m * p).toPrecision(2))
}
function decimals(step) {
  const s = String(step)
  return s.indexOf('.') < 0 ? 0 : Math.min(4, s.length - s.indexOf('.') - 1)
}

let ctx2d = null
function textWidth(s) {
  try {
    if (!ctx2d) {
      ctx2d = document.createElement('canvas').getContext('2d')
      ctx2d.font = `12px ${getComputedStyle(document.body).fontFamily}`
    }
    return Math.ceil(ctx2d.measureText(s).width)
  } catch {
    return [...s].reduce((a, c) => a + (c.charCodeAt(0) > 255 ? 12 : 7), 0)
  }
}
const overlap = (a, b) => Math.max(0, Math.min(a.r, b.r) - Math.max(a.l, b.l)) * Math.max(0, Math.min(a.b, b.b) - Math.max(a.t, b.t))

const sc = computed(() => {
  const ret = props.data?.return_1y_bp ?? {}
  const dd = props.data?.drawdown_1y_bp ?? {}
  const pts = products.value
    .map((p, i) => ({ p, i, r: ret[p.code], d: dd[p.code] }))
    .filter((o) => o.r != null && o.d != null)
    .map((o) => ({ ...o, rv: o.r / 100, dv: o.d / 100 }))
  const w = W.value
  if (!pts.length) return { yTicks: [], xTicks: [], points: [], tip: null }

  const xmaxRaw = Math.max(1, ...pts.map((o) => o.dv)) * 1.15
  const xs = nice(xmaxRaw * 3 / 2)
  const xmax = Math.ceil(xmaxRaw / xs) * xs
  const ymaxRaw = Math.max(1, ...pts.map((o) => o.rv)) * 1.15
  const yminRaw = Math.min(0, ...pts.map((o) => o.rv)) * 1.15
  // 设计稿只按最大值取步长；有负收益时按整个跨度取，免得刻度过密
  const ys = nice((ymaxRaw - yminRaw) * 3 / 2)
  const ymin = Math.min(0, Math.floor(Math.min(...pts.map((o) => o.rv)) / ys) * ys)
  const ymax = Math.ceil(ymaxRaw / ys) * ys
  const SX = (v) => 40 + v / xmax * (w - 56)
  const SY = (v) => 26 + (ymax - v) / (ymax - ymin) * 150

  const yTicks = []
  for (let v = ymin; v <= ymax + ys / 2; v += ys) {
    const zero = Math.abs(v) < 1e-9
    yTicks.push({
      y: SY(v),
      text: (v < -1e-9 ? '−' : '') + Math.abs(v).toFixed(decimals(ys)) + '%',
      // 零线在底部时是实线基线（设计稿）；有负值时按 §7 画 #c9ced8 虚线
      line: zero ? (ymin < 0 ? '1px dashed #c9ced8' : '1px solid #e6e9ef') : '1px dashed #e6e9ef',
    })
  }
  const xTicks = []
  for (let v = 0; v <= xmax + xs / 2; v += xs) xTicks.push({ x: SX(v), text: v.toFixed(decimals(xs)) + '%' })

  // 直接标注避让：依次尝试右、左、上、下及上下错开的位置，取第一个不和其他圆点、已放标注、坐标轴文字重叠的
  const fixed = [
    { l: 0, t: 0, r: 76, b: 16 }, // 纵轴标题
    { l: w - 24, t: 0, r: w + 8, b: 24 }, // ⓘ 按钮
  ]
  const dots = pts.map((o) => ({ x: SX(o.dv), y: SY(o.rv) }))
  const placed = []
  const points = pts.map((o, k) => {
    const { x, y } = dots[k]
    const lw = textWidth(o.p.short)
    const rightBox = { l: x + 12, t: y - 9 }
    const leftBox = { l: x - 12 - lw, t: y - 9 }
    const first = x + 12 + lw <= w ? [rightBox, leftBox] : [leftBox, rightBox]
    const cands = [
      ...first,
      { l: x - lw / 2, t: y - 28 }, { l: x - lw / 2, t: y + 10 },
      { ...first[0], t: y - 23 }, { ...first[0], t: y + 5 },
      { ...first[1], t: y - 23 }, { ...first[1], t: y + 5 },
    ]
    const obstacles = [
      ...fixed, ...placed,
      ...dots.filter((_, j) => j !== k).map((d) => ({ l: d.x - 8, t: d.y - 8, r: d.x + 8, b: d.y + 8 })),
    ]
    let best = null
    for (const c of cands) {
      const box = { l: c.l, t: c.t, r: c.l + lw, b: c.t + 18 }
      const out = Math.max(0, 36 - box.l) + Math.max(0, box.r - w) + Math.max(0, -box.t) + Math.max(0, box.b - 180)
      const score = obstacles.reduce((a, ob) => a + overlap(box, ob), 0) + out * 100
      if (!best || score < best.score) best = { box, score }
      if (score === 0) break
    }
    placed.push(best.box)
    return {
      code: o.p.code, short: o.p.short, x, y, color: colorOf(o.i), on: dotSel.value === o.p.code,
      label: { left: best.box.l, top: best.box.t },
      aria: `${o.p.name}，近一年收益率 ${signedPct(o.r)}，近一年最大回撤 ${pct(o.d)}`,
      tipData: { name: o.p.short, risk: o.p.risk, ret: signedPct(o.r), retColor: toneOf(o.rv), dd: pct(o.d) },
    }
  })

  let tip = null
  const sel = points.find((pt) => pt.on)
  if (sel) {
    const TW = 164, TH = 100 // 设计稿宽 150 时「近一年收益率」会折行，放宽到 164
    let left = sel.x + 14 + TW <= w ? sel.x + 14 : sel.x - 14 - TW
    left = Math.max(0, Math.min(w - TW, left))
    const top = Math.max(0, Math.min(H - TH, sel.y - 44))
    tip = { ...sel.tipData, left, top }
  }
  return { yTicks, xTicks, points, tip }
})
const toggleDot = (code) => { dotSel.value = dotSel.value === code ? null : code }
// 相邻散点的 32px 点击区会重叠：指针点击按离指针最近的圆心命中，超过 16px 不选中；
// 键盘（回车 / 空格触发的 click，detail 为 0）仍按聚焦的那个点按钮
function onDotClick(code, e) {
  if (e.detail === 0 || !plotEl.value) { toggleDot(code); return }
  const r = plotEl.value.getBoundingClientRect()
  const x = e.clientX - r.left
  const y = e.clientY - r.top
  let best = null
  for (const pt of sc.value.points) {
    const d = Math.hypot(pt.x - x, pt.y - y)
    if (d <= 16 && (!best || d < best.d)) best = { code: pt.code, d }
  }
  if (best) toggleDot(best.code)
}
const liveText = computed(() => {
  const t = sc.value.tip
  return t ? `${t.name}，${t.risk}，近一年收益率 ${t.ret}，最大回撤 ${t.dd}` : ''
})
</script>

<template>
  <TabCard v-model="tab" label="风险图表" :tabs="[{ key: 'risk', label: '风险等级' }, { key: 'scatter', label: '收益与回撤' }]">
    <template #risk>
      <div class="rk" role="group" aria-label="风险等级图">
        <div class="rk-dots">
          <div class="rk-axis" aria-hidden="true" />
          <template v-for="d in riskDots" :key="d.code">
            <span class="rk-stem" aria-hidden="true" :style="{ left: `calc(${d.cx} - 0.5px)`, background: d.color }" />
            <button type="button" class="rk-btn" :style="{ left: `calc(${d.cx} - 14px)` }"
                    :aria-label="d.aria" :aria-pressed="d.on" @click="toggleRisk(d.code)">
              <i class="ring" :style="{ borderColor: d.color, background: d.on ? d.color : '#fff' }" />
            </button>
          </template>
        </div>
        <div class="rk-segs">
          <span v-for="s in segs" :key="s.label" class="seg" :class="{ in: s.inRange }">{{ s.label }}</span>
        </div>
        <div v-if="scaleNote" class="rk-scale">
          <span class="in" :class="{ narrow: levelNum === 1 }" :style="{ gridColumn: scaleNote.inSpan }">{{ scaleNote.inText }}</span>
          <span v-if="scaleNote.outSpan" class="out" :style="{ gridColumn: scaleNote.outSpan }">超出范围</span>
        </div>
        <div class="rk-rows">
          <button v-for="(p, i) in products" :key="p.code" type="button" class="rk-row" :class="{ on: riskSel === p.code }"
                  :aria-pressed="riskSel === p.code" @click="toggleRisk(p.code)">
            <i class="dot" :style="{ background: colorOf(i) }" />
            <span class="nm">{{ p.short }} <span class="lv">{{ p.risk }}</span></span>
            <span class="fit" :style="{ color: fitColor(p.fit) }">{{ p.fit?.text }}</span>
          </button>
        </div>
        <div v-if="valid" class="rk-note">{{ noteText }}</div>
        <div v-else class="rk-note expired">
          <span>完成风险测评后显示你的承受范围</span>
          <button type="button" class="assess" @click="emit('assess')">去测评</button>
        </div>
      </div>
    </template>

    <template #scatter>
      <div ref="plotEl" class="sc" role="group" aria-label="近一年收益率与最大回撤散点图">
        <span class="sc-ytitle">近一年收益率</span>
        <button type="button" class="sc-info" aria-label="这张图怎么看" :aria-expanded="info" @click="info = !info">
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
            <circle cx="8" cy="8" r="6.3" fill="none" stroke="currentColor" stroke-width="1.3" />
            <path d="M8 7.2v3.6" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
            <circle cx="8" cy="5" r=".9" fill="currentColor" />
          </svg>
        </button>
        <template v-for="t in sc.yTicks" :key="'y' + t.text">
          <div class="sc-grid" aria-hidden="true" :style="{ top: `${t.y}px`, borderTop: t.line }" />
          <span class="sc-ylab" aria-hidden="true" :style="{ top: `${t.y - 8}px` }">{{ t.text }}</span>
        </template>
        <span v-for="t in sc.xTicks" :key="'x' + t.text" class="sc-xlab" aria-hidden="true" :style="{ left: `${t.x - 20}px` }">{{ t.text }}</span>
        <span class="sc-xtitle">近一年最大回撤 →</span>
        <template v-for="pt in sc.points" :key="pt.code">
          <button type="button" class="sc-btn" data-testid="scatter-dot" :class="{ on: pt.on }"
                  :style="{ left: `${pt.x - 16}px`, top: `${pt.y - 16}px` }"
                  :aria-label="pt.aria" :aria-pressed="pt.on" @click="onDotClick(pt.code, $event)">
            <i class="ring" :style="{ borderColor: pt.color, background: pt.on ? pt.color : '#fff' }" />
          </button>
          <span class="sc-label" aria-hidden="true" :style="{ left: `${pt.label.left}px`, top: `${pt.label.top}px` }">{{ pt.short }}</span>
        </template>
        <span v-if="sc.tip" class="sc-tip" aria-hidden="true" :style="{ left: `${sc.tip.left}px`, top: `${sc.tip.top}px` }">
          <b class="t-name">{{ sc.tip.name }}</b>
          <span class="t-risk">{{ sc.tip.risk }}</span>
          <span class="t-row">近一年收益率<b :style="{ color: sc.tip.retColor }">{{ sc.tip.ret }}</b></span>
          <span class="t-row">最大回撤<b>{{ sc.tip.dd }}</b></span>
        </span>
        <span v-if="info" class="sc-help">越靠左，过去一年净值回落越小；越靠上，过去一年收益越高。历史表现不代表未来。</span>
        <span class="sr-only" aria-live="polite">{{ liveText }}</span>
      </div>
    </template>
  </TabCard>
</template>

<style scoped>
.rk, .sc { font-variant-numeric: tabular-nums; }
.ring { display: block; width: 13px; height: 13px; box-sizing: border-box; border-radius: 50%; border: 2.5px solid; }
button { -webkit-tap-highlight-color: transparent; }
button:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; }

/* §7.3 风险等级 */
.rk-dots { position: relative; height: 28px; }
.rk-axis { position: absolute; left: 0; right: 0; top: 13.5px; height: 0; border-top: 1.5px dashed var(--faint); }
.rk-stem { position: absolute; top: 20px; width: 1.5px; height: 8px; }
.rk-btn {
  position: absolute; top: 0; width: 28px; height: 28px; border: 0; padding: 0; background: transparent;
  display: grid; place-items: center; cursor: pointer;
}
.rk-segs { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 4px; }
.seg {
  height: 28px; display: grid; place-items: center; border-radius: var(--radius-sm);
  font-size: var(--fs-xs); font-weight: 500; background: #f3f4f7; color: var(--muted);
}
.seg.in { background: #eef6e9; color: #2f6b14; }
.rk-scale {
  display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 4px; margin-top: 6px;
  font-size: var(--fs-2xs); line-height: 16px;
}
.rk-scale span { text-align: center; white-space: nowrap; }
.rk-scale .in.narrow { text-align: left; } /* 只有 R1 一段时文字比段宽，靠左写，不折行 */
.rk-scale .in { color: var(--green-ink); }
.rk-scale .out { color: var(--muted); }
.rk-rows { margin-top: var(--space-3); display: flex; flex-direction: column; }
.rk-row {
  display: grid; grid-template-columns: 8px minmax(0, 1fr) auto; column-gap: 10px; align-items: center;
  width: calc(100% + 20px); margin: 0 -10px; padding: 11px 10px; border: 0; border-radius: var(--radius-md);
  font: inherit; color: var(--ink); text-align: left; cursor: pointer; background: transparent;
}
.rk-row.on { background: var(--surface-2); }
.dot { width: 8px; height: 8px; border-radius: 50%; }
.nm { min-width: 0; font-size: var(--fs-body); line-height: 20px; font-weight: 600; }
.lv { display: inline-block; white-space: nowrap; font-size: var(--fs-xs); font-weight: 400; color: var(--muted); }
.fit { font-size: var(--fs-xs); line-height: 20px; white-space: nowrap; }
.rk-note {
  margin-top: var(--space-3); padding: 10px 12px; border-radius: var(--radius-md);
  background: #f3f8ee; color: #2f6b14; font-size: var(--fs-sm); line-height: 20px;
}
.rk-note.expired {
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-3);
  padding-top: 4px; padding-bottom: 4px; background: var(--surface-2); color: var(--ink-2);
}
.assess {
  flex: none; min-height: 36px; padding: 0 2px; border: 0; background: transparent; font: inherit;
  font-size: var(--fs-sm); font-weight: 600; color: var(--brand); cursor: pointer;
}

/* §7.4 收益与回撤 */
.sc { position: relative; height: 216px; }
.sc-ytitle { position: absolute; left: 0; top: 0; font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); }
.sc-info {
  position: absolute; right: -8px; top: -8px; width: 32px; height: 32px; border: 0; padding: 0;
  background: transparent; color: var(--muted); display: grid; place-items: center; cursor: pointer;
}
.sc-grid { position: absolute; left: 40px; right: 4px; height: 0; }
.sc-ylab, .sc-xlab, .sc-xtitle { position: absolute; font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); }
.sc-ylab { left: 0; width: 34px; text-align: right; }
.sc-xlab { top: 182px; width: 40px; text-align: center; }
.sc-xtitle { right: 0; top: 200px; }
.sc-btn {
  position: absolute; width: 32px; height: 32px; border: 0; padding: 0; background: transparent;
  display: grid; place-items: center; cursor: pointer; z-index: 1;
}
.sc-btn.on { z-index: 2; }
.sc-label { position: absolute; font-size: var(--fs-xs); line-height: 18px; color: var(--ink-2); white-space: nowrap; pointer-events: none; }
.sc-tip, .sc-help {
  position: absolute; box-sizing: border-box; padding: 10px 12px; border-radius: var(--radius-md);
  background: var(--surface); border: 1px solid #eef0f4; box-shadow: var(--shadow-float);
  font-size: var(--fs-xs); line-height: 18px;
}
.sc-tip { width: 164px; display: flex; flex-direction: column; gap: 2px; z-index: 3; pointer-events: none; }
.t-name { color: var(--ink); }
.t-risk { color: var(--muted); }
.t-row { display: flex; justify-content: space-between; gap: 8px; color: var(--ink-2); white-space: nowrap; }
.t-row b { color: var(--ink); }
.sc-help { right: 0; top: 26px; width: 210px; color: var(--ink-2); z-index: 4; }
.sr-only {
  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden;
  clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
}
</style>
