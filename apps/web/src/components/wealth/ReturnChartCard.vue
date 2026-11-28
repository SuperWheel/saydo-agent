<script setup>
// 对比页「收益图表卡」（设计规范 §7 通用、§7.1 收益走势、§7.2 阶段收益、§10 无障碍）。
// 尺寸、画法照设计稿 CompareDetail.dc.html 的 renderVals() 移植：绘图区左留 38 给纵轴刻度，高 186（线区 140），
// 宽度随容器（ResizeObserver 量出内容宽，SVG viewBox 与像素一比一，文字不缩放）。
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import TabCard from './TabCard.vue'
import { cmpHex, cmpVar, dayLabel, shortDay, signedPct, toneOf } from './format.js'

const props = defineProps({
  data: { type: Object, required: true }, // GET /wealth/compare 响应体
  colorIdx: { type: Array, required: true }, // 与 data.products 同序的对比色槽位 0–3
})

const tab = ref('trend')
const TABS = [{ key: 'trend', label: '收益走势' }, { key: 'period', label: '阶段收益' }]

const METRICS = [['cum', '累计收益率'], ['nav', '单位净值'], ['y7', '7日年化'], ['w10k', '万份收益']]
const RANGES = [[30, '近1月'], [91, '近3月'], [182, '近6月'], [365, '近1年']]

const metric = ref('cum')
const range = ref(91)
const focus = ref(null) // 被突出的产品代码；null = 默认（最后加入的一款）
const idx = ref(null) // 十字线所在的点（0..N）
const pinned = ref(false)

// ---------- 尺寸 ----------
const H = 186
const PX = 38
const PT = 12
const PH = 140
const TIP_W = 168
const width = ref(326)
const chartEl = ref(null)
let ro = null
watch(chartEl, (el) => {
  ro?.disconnect()
  ro = null
  if (!el) return
  width.value = Math.round(el.clientWidth) || width.value
  if (typeof ResizeObserver === 'undefined') return
  ro = new ResizeObserver(([e]) => {
    const w = Math.round(e.contentRect.width)
    if (w > 0 && w !== width.value) width.value = w
  })
  ro.observe(el)
}, { flush: 'post' })
onBeforeUnmount(() => ro?.disconnect())
const PW = computed(() => Math.max(60, width.value - PX - 4))

const uid = `rc-${Math.random().toString(36).slice(2, 8)}`
const areaId = `${uid}-area`

// ---------- 数据 ----------
const products = computed(() => (props.data?.products || []).map((p, i) => ({
  code: p.code, short: p.short || p.name, name: p.name, slot: props.colorIdx[i] ?? i,
})))
const days = computed(() => props.data?.series?.days || [])
const enough = computed(() => days.value.length >= 2) // 少于 2 天画不出走势：不生成刻度、不响应交互
const N = computed(() => Math.max(1, Math.min(range.value, days.value.length - 1)))
const start = computed(() => Math.max(0, days.value.length - 1 - N.value))

// 每款在当前指标、区间下的数值数组（展示单位：累计收益率 / 7日年化 为 %，万份收益为元，净值原值）。
// 缺数（null / 非数字）不当成 0：该点记为 null，折线在这里断开，浮框显示「—」；
// 累计收益率的基准点（区间首日）无效时，这款在该区间整体按「不适用」处理
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const ser = computed(() => {
  const s = props.data?.series || {}
  const M = metric.value
  const a0 = start.value
  const a1 = a0 + N.value
  const take = (arr, f = (v) => v) => (Array.isArray(arr) && arr.length > a1
    ? arr.slice(a0, a1 + 1).map((v) => { const x = num(v); return x === null ? null : f(x) }) : null)
  return products.value.map((p) => {
    let a = null
    if (!enough.value) return { p, ok: false, a: [] }
    if (M === 'nav') {
      a = take(s.nav?.[p.code])
    } else if (M === 'cum') {
      // 以区间首日为基准重算：优先用 cum_bp（精度高于 4 位小数的净值，和阶段收益的口径一致），没有时退回净值
      const c = s.cum_bp?.[p.code]
      const nav = s.nav?.[p.code]
      if (Array.isArray(c) && c.length > a1) {
        const c0 = num(c[a0])
        const b = c0 === null ? 0 : 1 + c0 / 10000
        a = b > 0 ? take(c, (v) => ((1 + v / 10000) / b - 1) * 100) : null
      } else if (Array.isArray(nav) && nav.length > a1) {
        const n0 = num(nav[a0])
        a = n0 ? take(nav, (v) => (v / n0 - 1) * 100) : null
      }
    } else if (M === 'y7') {
      a = take(s.yield7d_bp?.[p.code], (v) => v / 100)
    } else {
      a = take(s.per10k?.[p.code])
    }
    if (a && a.every((v) => v === null)) a = null
    return { p, ok: !!a, a: a || [] }
  })
})
const okSer = computed(() => ser.value.filter((s) => s.ok))
const fs = computed(() => okSer.value.find((s) => s.p.code === focus.value) || okSer.value[okSer.value.length - 1] || null)

// 刻度：步长取 1/2/2.5/5/10 × 10^k，约三格
function nice(span) {
  const raw = span / 3
  const p = 10 ** Math.floor(Math.log10(raw))
  const f = raw / p
  const m = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10
  return Number((m * p).toPrecision(2))
}
function decimals(step) {
  const s = String(step)
  return s.indexOf('.') < 0 ? 0 : Math.min(4, s.length - s.indexOf('.') - 1)
}

const scale = computed(() => {
  let lo = Infinity
  let hi = -Infinity
  okSer.value.forEach((s) => s.a.forEach((v) => { if (v !== null) { lo = Math.min(lo, v); hi = Math.max(hi, v) } }))
  if (!Number.isFinite(lo)) { lo = 0; hi = 1 }
  if (metric.value !== 'nav') { lo = Math.min(lo, 0); hi = Math.max(hi, 0) }
  if (hi - lo < 1e-9) hi = lo + 1
  const step = nice(hi - lo)
  const tlo = Math.floor(lo / step + 1e-9) * step
  const thi = Math.ceil(hi / step - 1e-9) * step
  return { step, tlo, thi }
})
const X = (i) => PX + (i / N.value) * PW.value
const Y = (v) => PT + ((scale.value.thi - v) / (scale.value.thi - scale.value.tlo)) * PH

const unit = computed(() => (metric.value === 'cum' || metric.value === 'y7' ? '%' : ''))
const yTicks = computed(() => {
  if (!enough.value) return []
  const { step, tlo, thi } = scale.value
  const dec = decimals(step)
  const out = []
  for (let k = 0; tlo + k * step <= thi + step / 2; k += 1) {
    const v = Number((tlo + k * step).toFixed(8))
    out.push({ y: Y(v), text: (v < -1e-9 ? '−' : '') + Math.abs(v).toFixed(dec) + unit.value })
  }
  return out
})
const xTicks = computed(() => {
  const d = days.value
  if (!enough.value) return []
  const a0 = start.value
  return [shortDay(d[a0]), shortDay(d[a0 + N.value - Math.round(N.value / 2)]), shortDay(d[a0 + N.value])]
})
const zero = computed(() => ({ y: Y(0), show: metric.value !== 'nav' && scale.value.tlo < 0 }))

// 按缺数断开成若干段：每段 [{ j, pt }]，只有 1 个点的段画成小圆点
function segments(a) {
  const out = []
  let cur = null
  a.forEach((v, j) => {
    if (v === null) { cur = null; return }
    if (!cur) { cur = []; out.push(cur) }
    cur.push({ j, pt: `${X(j).toFixed(1)},${Y(v).toFixed(1)}` })
  })
  return out
}
const endOf = (a) => (a[N.value] === null || a[N.value] === undefined ? null : Y(a[N.value]))
const shape = (a) => {
  const segs = segments(a)
  return {
    polys: segs.filter((g) => g.length > 1).map((g) => g.map((q) => q.pt).join(' ')),
    singles: segs.filter((g) => g.length === 1).map((g) => ({ x: X(g[0].j), y: Y(a[g[0].j]) })),
    segs,
  }
}
const lines = computed(() => ser.value.filter((s) => s.ok && s !== fs.value).map((s) => ({
  code: s.p.code, color: cmpVar(s.p.slot), ...shape(s.a), endY: endOf(s.a),
})))
const focusLine = computed(() => {
  const s = fs.value
  if (!s) return null
  const sh = shape(s.a)
  const bottom = PT + PH
  const area = sh.segs.filter((g) => g.length > 1).map((g) => {
    const x0 = X(g[0].j).toFixed(1)
    const x1 = X(g[g.length - 1].j).toFixed(1)
    return `M${g.map((q) => q.pt).join(' L')} L${x1},${bottom} L${x0},${bottom} Z`
  }).join(' ')
  return { color: cmpVar(s.p.slot), hex: cmpHex(s.p.slot), ...sh, endY: endOf(s.a), area }
})

// ---------- 格式 ----------
function fmt(v) {
  const M = metric.value
  if (v == null || Number.isNaN(v)) return '—'
  if (M === 'cum') return signedPct(v * 100)
  if (M === 'nav') return v.toFixed(4)
  if (M === 'y7') return `${v.toFixed(2)}%`
  return `${v.toFixed(4)} 元`
}
const col = (v) => (v == null ? 'var(--muted)' : metric.value === 'nav' ? 'var(--ink)' : toneOf(v))
const rangeName = computed(() => RANGES.find((r) => r[0] === range.value)[1])
const metricName = computed(() => METRICS.find((m) => m[0] === metric.value)[1])

// 图例取区间末日；末日缺数显示「—」。数据不足 2 天时所有产品都显示「—」
const legend = computed(() => ser.value.map((s) => {
  const v = s.ok ? s.a[N.value] ?? null : null
  const value = s.ok || !enough.value ? fmt(v) : '不适用'
  return {
    code: s.p.code, name: s.p.short, ok: s.ok, on: s === fs.value, value,
    dot: s.ok ? cmpVar(s.p.slot) : '#d5d9e0', color: s.ok ? col(v) : 'var(--faint)',
    aria: `${s.p.short}，${rangeName.value}${metricName.value} ${value}${s.ok ? '，点按突出这条曲线' : ''}`,
  }
}))
const legendCols = computed(() => `repeat(${Math.max(1, products.value.length)}, minmax(0, 1fr))`)

// ---------- 十字线与浮框 ----------
const cur = computed(() => (idx.value === null || !enough.value || !okSer.value.length ? null : Math.min(idx.value, N.value)))
const cross = computed(() => {
  const i = cur.value
  if (i === null) return null
  return {
    x: X(i),
    dots: okSer.value.filter((s) => s.a[i] !== null).map((s) => ({ code: s.p.code, y: Y(s.a[i]), color: cmpVar(s.p.slot) })),
  }
})
const tip = computed(() => {
  const i = cur.value
  if (i === null) return null
  const x = X(i)
  const date = dayLabel(days.value[start.value + i])
  // 有数的按数值从高到低排，这一天缺数的显示「—」排在最后（不参与排序）
  const all = okSer.value.map((s) => ({ code: s.p.code, v: s.a[i], value: fmt(s.a[i]), name: s.p.short, dot: cmpVar(s.p.slot), color: col(s.a[i]) }))
  const rows = [...all.filter((r) => r.v !== null).sort((a, b) => b.v - a.v), ...all.filter((r) => r.v === null)]
  let left = x < PX + PW.value / 2 ? x + 12 : x - 12 - TIP_W
  left = Math.max(0, Math.min(width.value - TIP_W, left))
  return { left, date, pinned: pinned.value, rows }
})
const liveText = computed(() => {
  const t = tip.value
  if (!t) return ''
  return `${t.date}${t.pinned ? '，已固定' : ''}。${metricName.value}：${t.rows.map((r) => `${r.name} ${r.value}`).join('，')}`
})
const chartLabel = computed(() => `${metricName.value}，${rangeName.value}走势图。悬停或点按查看某一天的数值，左右方向键逐日移动`)

function resetCross() { idx.value = null; pinned.value = false }
watch([metric, range], resetCross)
watch(() => (props.data?.codes || []).join(','), () => {
  resetCross()
  if (focus.value && !products.value.some((p) => p.code === focus.value)) focus.value = null
})

function at(e) {
  const r = e.currentTarget.getBoundingClientRect()
  return Math.round(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * N.value)
}
// 鼠标悬停跟随；手指（或按住鼠标）拖动吸附；点一下固定，再点一下收起
let press = null
// 按下时捕获指针（鼠标也捕获）：在图内按下、拖到图外再松开，pointerup 仍回到这里，press 不会残留
function onDown(e) {
  if (e.button !== undefined && e.button !== 0) return
  press = { x: e.clientX, dragged: false, wasPinned: pinned.value }
  try { e.currentTarget.setPointerCapture(e.pointerId) } catch { /* 部分浏览器不支持 */ }
  if (e.pointerType !== 'mouse' && !pinned.value) idx.value = at(e)
}
function onMove(e) {
  if (press) {
    if (Math.abs(e.clientX - press.x) > 4) press.dragged = true
    if (press.dragged) idx.value = at(e)
    return
  }
  if (e.pointerType === 'mouse' && !pinned.value) idx.value = at(e)
}
function onUp(e) {
  if (!press) return
  const { dragged, wasPinned } = press
  press = null
  if (dragged) { pinned.value = true; idx.value = at(e); return }
  if (wasPinned) resetCross()
  else { pinned.value = true; idx.value = at(e) }
}
function onCancel() {
  press = null
  if (!pinned.value) idx.value = null
}
// 捕获意外丢失（没有先收到 pointerup）时按取消处理；正常松开时 onUp 已清掉 press
function onLostCapture() { if (press) onCancel() }
function onLeave(e) {
  if (e.pointerType === 'mouse' && !press && !pinned.value) idx.value = null
}
// 键盘回车 / 空格（click 的 detail 为 0）：固定或收起
function onClick(e) {
  if (e.detail !== 0) return
  if (pinned.value) resetCross()
  else { pinned.value = true; idx.value = idx.value ?? N.value }
}
function onKey(e) {
  if (e.key === 'Escape') { if (idx.value !== null) { e.preventDefault(); resetCross() } return }
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
  e.preventDefault()
  const c = idx.value === null ? N.value : Math.min(idx.value, N.value)
  pinned.value = true
  idx.value = Math.min(N.value, Math.max(0, c + (e.key === 'ArrowLeft' ? -1 : 1)))
}

// ---------- 阶段收益 ----------
const periodRows = computed(() => (props.data?.periods || []).map((r) => ({
  label: r.label,
  cells: products.value.map((p) => {
    const bp = num(r.bp?.[p.code])
    return { code: p.code, bp, value: signedPct(bp), color: toneOf(bp == null ? null : bp / 100), fill: cmpVar(p.slot) }
  }),
})))
const pmax = computed(() => {
  let m = 1
  periodRows.value.forEach((r) => r.cells.forEach((c) => { if (c.bp != null) m = Math.max(m, Math.abs(c.bp)) }))
  return m
})
const barW = (bp) => `${Math.max(3, (Math.abs(bp) / pmax.value) * 100).toFixed(1)}%`
// 4 款时 326 宽放不下「+10.69%」15px：行名列收到 40、列间距 6、数值降到 14（设计稿 4 款同样会挤出格子）
const pmWide = computed(() => products.value.length >= 4)
const pmCols = computed(() => `${pmWide.value ? 40 : 52}px repeat(${Math.max(1, products.value.length)}, minmax(0, 1fr))`)
</script>

<template>
  <TabCard v-model="tab" :tabs="TABS" label="收益图表">
    <template #trend>
      <div class="metrics" role="group" aria-label="指标">
        <button v-for="[id, label] in METRICS" :key="id" type="button" class="pill" :class="{ on: metric === id }"
                :aria-pressed="metric === id" @click="metric = id">{{ label }}</button>
      </div>

      <div class="legend" :style="{ gridTemplateColumns: legendCols }">
        <button v-for="l in legend" :key="l.code" type="button" class="lg" :class="{ on: l.on, na: !l.ok }"
                :aria-pressed="l.on" :aria-label="l.aria" @click="l.ok && (focus = l.code)">
          <span class="lg-name"><i class="dot" :style="{ background: l.dot }" /><span class="ell">{{ l.name }}</span></span>
          <b class="lg-val" :style="{ color: l.color }">{{ l.value }}</b>
        </button>
      </div>

      <p v-if="!enough" class="nodata">数据不足，暂时画不出走势</p>
      <div v-else ref="chartEl" class="chart">
        <template v-for="t in yTicks" :key="t.text">
          <div class="grid" :style="{ top: `${t.y.toFixed(1)}px`, width: `${PW}px` }" />
          <span class="ytick" :style="{ top: `${(t.y - 8).toFixed(1)}px` }">{{ t.text }}</span>
        </template>
        <template v-if="xTicks.length">
          <span class="xtick" :style="{ left: `${PX}px` }">{{ xTicks[0] }}</span>
          <span class="xtick mid" :style="{ left: `${PX + PW / 2 - 30}px` }">{{ xTicks[1] }}</span>
          <span class="xtick" style="right: 4px">{{ xTicks[2] }}</span>
        </template>

        <svg class="plot-svg" :width="width" :height="H" :viewBox="`0 0 ${width} ${H}`" aria-hidden="true">
          <defs>
            <linearGradient v-if="focusLine" :id="areaId" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" :style="{ stopColor: focusLine.hex, stopOpacity: 0.2 }" />
              <stop offset="1" :style="{ stopColor: focusLine.hex, stopOpacity: 0 }" />
            </linearGradient>
          </defs>
          <line v-if="zero.show" :x1="PX" :x2="PX + PW" :y1="zero.y" :y2="zero.y" stroke="#c9ced8" stroke-dasharray="3 3" />
          <path v-if="focusLine && focusLine.area" :d="focusLine.area" :fill="`url(#${areaId})`" />
          <template v-for="l in lines" :key="l.code">
            <polyline v-for="(pp, k) in l.polys" :key="k" :points="pp" fill="none" :style="{ stroke: l.color }"
                      stroke-opacity="0.55" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" />
            <circle v-for="(d, k) in l.singles" :key="`s${k}`" :cx="d.x" :cy="d.y" r="1.25" fill-opacity="0.55" :style="{ fill: l.color }" />
          </template>
          <template v-for="l in lines" :key="`e-${l.code}`">
            <circle v-if="l.endY !== null" :cx="PX + PW" :cy="l.endY" r="2.5" :style="{ fill: l.color }" />
          </template>
          <template v-if="focusLine">
            <polyline v-for="(pp, k) in focusLine.polys" :key="k" :points="pp" fill="none" :style="{ stroke: focusLine.color }"
                      stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />
            <circle v-for="(d, k) in focusLine.singles" :key="`s${k}`" :cx="d.x" :cy="d.y" r="1.75" :style="{ fill: focusLine.color }" />
            <circle v-if="focusLine.endY !== null" :cx="PX + PW" :cy="focusLine.endY" r="4.5" fill="#ffffff"
                    :style="{ stroke: focusLine.color }" stroke-width="2.5" />
          </template>
          <template v-if="cross">
            <line :x1="cross.x" :x2="cross.x" y1="8" y2="160" stroke="#c9ced8" stroke-width="1" />
            <circle v-for="d in cross.dots" :key="d.code" :cx="cross.x" :cy="d.y" r="4" fill="#ffffff"
                    :style="{ stroke: d.color }" stroke-width="2" />
          </template>
        </svg>

        <button type="button" class="plot" data-testid="trend-plot" :aria-label="chartLabel"
                :style="{ left: `${PX}px`, width: `${PW}px` }"
                @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onCancel" @lostpointercapture="onLostCapture"
                @pointerleave="onLeave" @click="onClick" @keydown="onKey" />

        <div v-if="tip" class="tip" :style="{ left: `${tip.left.toFixed(0)}px`, width: `${TIP_W}px` }" aria-hidden="true">
          <span class="tip-date">{{ tip.date }}{{ tip.pinned ? ' · 已固定' : '' }}</span>
          <span v-for="r in tip.rows" :key="r.code" class="tip-row">
            <i class="dot sm" :style="{ background: r.dot }" />
            <span class="ell tip-name">{{ r.name }}</span>
            <b :style="{ color: r.color }">{{ r.value }}</b>
          </span>
        </div>
        <p class="sr-only" aria-live="polite">{{ liveText }}</p>
      </div>

      <div class="ranges" role="group" aria-label="时间范围">
        <button v-for="[d, label] in RANGES" :key="d" type="button" class="rg" :class="{ on: range === d }"
                :aria-pressed="range === d" @click="range = d">{{ label }}</button>
      </div>
    </template>

    <template #period>
      <div class="pm pm-head" :class="{ wide: pmWide }" :style="{ gridTemplateColumns: pmCols }">
        <span class="pm-cap">区间</span>
        <span v-for="p in products" :key="p.code" class="pm-cap pm-name">
          <i class="dot sm" :style="{ background: cmpVar(p.slot) }" /><span class="ell">{{ p.short }}</span>
        </span>
      </div>
      <div v-for="r in periodRows" :key="r.label" class="pm pm-row" :class="{ wide: pmWide }" :style="{ gridTemplateColumns: pmCols }">
        <span class="pm-label">{{ r.label }}</span>
        <span v-for="c in r.cells" :key="c.code" class="pm-cell">
          <b class="pm-val" :style="{ color: c.color }">{{ c.value }}</b>
          <span class="track" aria-hidden="true">
            <span v-if="c.bp != null" class="fill" :style="{ width: barW(c.bp), background: c.fill }" />
          </span>
        </span>
      </div>
    </template>
  </TabCard>
</template>

<style scoped>
button { font: inherit; -webkit-tap-highlight-color: transparent; }
button:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; }
.ell { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dot { flex: none; width: 8px; height: 8px; border-radius: 50%; }
.dot.sm { width: 6px; height: 6px; }

/* 指标切换：高 30 文字胶囊 */
.metrics { display: flex; flex-wrap: wrap; gap: var(--space-1); }
.pill {
  height: 30px; padding: 0 11px; border: 0; border-radius: var(--radius-pill); font-size: var(--fs-sm);
  background: transparent; color: var(--muted); cursor: pointer;
}
.pill.on { background: var(--brand-soft); color: var(--brand-strong); font-weight: 600; }

/* 图例兼数值 */
.legend { display: grid; gap: 2px; margin: var(--space-3) -10px 0; }
.lg {
  min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 2px; padding: 8px 10px;
  border: 0; border-radius: var(--radius-md); text-align: left; background: transparent; cursor: pointer;
}
.lg.on { background: var(--surface-2); }
.lg.na { cursor: default; }
.lg-name { display: flex; align-items: center; gap: 6px; min-width: 0; max-width: 100%; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.lg-val { font-size: var(--fs-title); line-height: 22px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
.lg.na .lg-val { font-size: var(--fs-body); font-weight: 500; }

/* 绘图区：高 186，左 38 留给纵轴刻度 */
.chart { position: relative; height: 186px; margin-top: var(--space-2); }
.grid { position: absolute; left: 38px; height: 0; border-top: 1px dashed var(--line); }
.ytick, .xtick { position: absolute; font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.ytick { left: 0; width: 32px; text-align: right; }
.xtick { top: 166px; }
.xtick.mid { width: 60px; text-align: center; }
.nodata { margin: var(--space-2) 0 0; padding: var(--space-6) 0; text-align: center; font-size: var(--fs-sm); line-height: 20px; color: var(--muted); }
.plot-svg { position: absolute; left: 0; top: 0; overflow: visible; }
.plot {
  position: absolute; top: 8px; height: 152px; border: 0; padding: 0; background: transparent;
  cursor: crosshair; touch-action: pan-y; user-select: none; -webkit-user-select: none;
}

/* 浮框：白底、圆角 12、1px #eef0f4 描边、shadow-float、内边距 10×12 */
.tip {
  position: absolute; top: 0; z-index: 2; box-sizing: border-box; padding: 10px 12px; border-radius: var(--radius-md);
  background: var(--surface); border: 1px solid var(--void-tint); box-shadow: var(--shadow-float);
  font-size: var(--fs-xs); line-height: 18px; display: flex; flex-direction: column; gap: 4px; pointer-events: none;
}
.tip-date { font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); font-variant-numeric: tabular-nums; }
.tip-row { display: grid; grid-template-columns: 6px minmax(0, 1fr) auto; column-gap: 6px; align-items: center; white-space: nowrap; }
.tip-name { color: var(--ink-2); }
.tip-row b { font-weight: 600; font-variant-numeric: tabular-nums; }
.sr-only { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }

/* 区间：四等分，高 32，选中 bg 灰胶囊 */
.ranges { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--space-1); margin-top: var(--space-2); }
.rg { height: 32px; border: 0; border-radius: var(--radius-pill); font-size: var(--fs-sm); background: transparent; color: var(--muted); cursor: pointer; }
.rg.on { background: var(--bg); color: var(--ink); font-weight: 600; }

/* 阶段收益矩阵 */
.pm { display: grid; column-gap: 10px; align-items: center; }
.pm.wide { column-gap: 6px; }
.pm.wide .pm-val { font-size: var(--fs-body); }
.pm-head { padding-bottom: 10px; border-bottom: 1px solid var(--line-soft); }
.pm-cap { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.pm-name { display: flex; align-items: center; gap: 6px; min-width: 0; }
.pm-row { padding: 14px 0; border-bottom: 1px solid #f3f4f7; }
.pm-row:last-child { border-bottom: 0; }
.pm-label { font-size: var(--fs-sm); line-height: 22px; color: var(--muted); }
.pm-cell { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.pm-val { font-size: var(--fs-title); line-height: 22px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
.track { position: relative; display: block; height: 4px; border-radius: 2px; background: var(--bg); overflow: hidden; }
.fill { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 2px; }
</style>
