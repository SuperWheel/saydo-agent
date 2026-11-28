<script setup>
// 对比卡里的小走势图（REQ-0004 设计规范 §5、§7.1）：近 3 个月累计收益率，手写 SVG，不用图表库。
// series 的 values 是累计收益率基点（可以是小数），和 days 一一对应；颜色按加入对比的顺序由父组件给出。
// 交互：点图例突出一条线；悬停或手指按住拖动显示竖线和浮框；点一下固定，再点收起；聚焦后左右方向键移动一天。
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'

const props = defineProps({
  days: { type: Array, required: true },
  series: { type: Array, required: true }, // [{ name, color, values }]
})

const H = 128, PX = 38, PR = 4, PT = 8, PH = 96
const TIP_W = 156, TIP_W_PINNED = 172 // 固定后日期行多「· 已固定」，加宽一点，避免换行
const gid = `cmp-area-${useId()}`

const box = ref(null)
const plotWidth = ref(326)
const width = computed(() => Math.max(160, plotWidth.value || 326))
let ro = null
onMounted(() => {
  const measure = () => { if (box.value) plotWidth.value = box.value.clientWidth }
  measure()
  if (typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(measure)
    ro.observe(box.value)
  }
})
onBeforeUnmount(() => ro?.disconnect())

const focus = ref(props.series.length - 1) // 默认突出最后加入的一款
const idx = ref(null)
const pinned = ref(false)

const N = computed(() => props.days.length - 1)
const PW = computed(() => width.value - PX - PR)
const data = computed(() => props.series.map((s) => s.values.map((bp) => bp / 100)))

watch([() => props.series, () => props.days, () => props.series.length, () => props.days.length], () => {
  const lastSeries = props.series.length - 1
  if (focus.value < 0 || focus.value > lastSeries) focus.value = lastSeries
  if (idx.value !== null && (idx.value < 0 || idx.value > N.value)) {
    idx.value = null
    pinned.value = false
  }
})

function nice(span) {
  const raw = span / 4
  const p = Math.pow(10, Math.floor(Math.log10(raw)))
  const f = raw / p
  const m = f <= 1 ? 1 : f <= 2 ? 2 : f <= 3 ? 2.5 : f <= 5 ? 5 : 10
  return Number((m * p).toPrecision(2))
}

const scale = computed(() => {
  let lo = 0, hi = 0
  data.value.forEach((a) => a.forEach((v) => { if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v) } }))
  const step = nice(hi - lo || 1)
  const tlo = Math.floor(lo / step + 1e-9) * step
  const thi = Math.ceil(hi / step - 1e-9) * step
  return { step, tlo, thi: thi > tlo ? thi : tlo + step }
})

const X = (i) => PX + (N.value ? i / N.value : 0) * PW.value
const Y = (v) => PT + (scale.value.thi - v) / (scale.value.thi - scale.value.tlo) * PH

const yTicks = computed(() => {
  const { step, tlo, thi } = scale.value
  const s = String(step)
  const dec = s.indexOf('.') < 0 ? 0 : s.length - s.indexOf('.') - 1
  const out = []
  for (let k = 0, v = tlo; v <= thi + step / 2 && k < 20; k++, v = tlo + k * step) {
    out.push({ y: Y(v), zero: Math.abs(v) < 1e-9, text: (v < -1e-9 ? '−' : '') + String(Number(Math.abs(v).toFixed(dec))) + '%' })
  }
  return out
})

const md = (d) => String(d).slice(5, 10)
const xTicks = computed(() => {
  const mid = Math.round(N.value / 2)
  return {
    start: md(props.days[0]),
    mid: mid > 0 && mid < N.value ? { text: md(props.days[mid]), x: X(mid) } : null,
    end: md(props.days[N.value]),
  }
})

function pct(bp) {
  const rounded = Math.round(Math.abs(bp))
  const sign = rounded === 0 ? '' : bp < 0 ? '−' : '+'
  return `${sign}${(rounded / 100).toFixed(2)}%`
}
const tone = (bp) => (Math.abs(bp) < 0.5 ? 'var(--ink)' : bp > 0 ? 'var(--red)' : 'var(--green-ink)')

function dateText(d) {
  const [y, m, dd] = String(d).slice(0, 10).split('-').map(Number)
  const wd = ['日', '一', '二', '三', '四', '五', '六'][new Date(Date.UTC(y, m - 1, dd)).getUTCDay()]
  return Number.isNaN(y) ? String(d) : `${String(d).slice(0, 10)} 周${wd}`
}

const pts = (a) => a.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`)
const lines = computed(() => data.value.map((a, i) => ({
  i, color: props.series[i].color, points: pts(a).join(' '), endY: Y(a[N.value]),
})))
const others = computed(() => lines.value.filter((l) => l.i !== focus.value))
const hl = computed(() => lines.value[focus.value])
const area = computed(() => {
  const p = pts(data.value[focus.value])
  const base = (PT + PH).toFixed(1)
  return `M${p.join(' L')} L${X(N.value).toFixed(1)},${base} L${X(0).toFixed(1)},${base} Z`
})

const legend = computed(() => props.series.map((s, i) => {
  const bp = s.values[N.value]
  return { name: s.name, color: s.color, value: pct(bp), tone: tone(bp), on: i === focus.value }
}))

const tip = computed(() => {
  if (idx.value === null) return null
  const i = idx.value
  const x = X(i)
  const rows = props.series.map((s) => ({ name: s.name, color: s.color, bp: s.values[i] }))
    .sort((a, b) => b.bp - a.bp)
    .map((r) => ({ ...r, value: pct(r.bp), tone: tone(r.bp) }))
  const w = Math.min(pinned.value ? TIP_W_PINNED : TIP_W, plotWidth.value)
  const preferredLeft = x < PX + PW.value / 2 ? x + 12 : x - 12 - w
  const left = Math.max(0, Math.min(plotWidth.value - w, preferredLeft))
  return { x, left, w, date: dateText(props.days[i]), rows, dots: props.series.map((s, k) => ({ color: s.color, y: Y(data.value[k][i]) })) }
})

const live = computed(() => {
  const t = tip.value
  if (!t) return ''
  return `${t.date}${pinned.value ? '，已固定' : ''}。` + t.rows.map((r) => `${r.name} ${r.value}`).join('，')
})

function at(e) {
  const r = e.currentTarget.getBoundingClientRect()
  return Math.round(Math.min(1, Math.max(0, (e.clientX - r.left) / (r.width || 1))) * N.value)
}
let touching = false
function onDown(e) {
  if (e.pointerType === 'mouse') return
  touching = true
  if (!pinned.value) idx.value = at(e)
}
function onMove(e) {
  if (pinned.value) return
  if (e.pointerType === 'mouse' || touching) idx.value = at(e)
}
function onUp(e) {
  if (e.pointerType === 'mouse') return
  touching = false
  if (!pinned.value) idx.value = null
}
function onLeave(e) {
  if (e.pointerType === 'mouse' && !pinned.value) idx.value = null
}
function onClick(e) {
  if (pinned.value) { pinned.value = false; idx.value = null }
  else { pinned.value = true; idx.value = at(e) }
}
function onKey(e) {
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault()
    const d = e.key === 'ArrowLeft' ? -1 : 1
    idx.value = idx.value === null ? N.value : Math.max(0, Math.min(N.value, idx.value + d))
  } else if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    if (pinned.value) { pinned.value = false; idx.value = null }
    else { pinned.value = true; if (idx.value === null) idx.value = N.value }
  } else if (e.key === 'Escape') {
    pinned.value = false; idx.value = null
  }
}
function onBlur() { if (!pinned.value) idx.value = null }
</script>

<template>
  <div class="trend-mini">
    <div class="legend" :style="{ gridTemplateColumns: `repeat(${series.length}, minmax(0, 1fr))` }">
      <button v-for="(l, i) in legend" :key="i" type="button" class="lg" :class="{ on: l.on }" :aria-pressed="l.on"
              :aria-label="`${l.name}，近 3 个月累计收益率 ${l.value}，点按突出这条曲线`" @click="focus = i">
        <span class="lg-name"><i :style="{ background: l.color }"></i><span>{{ l.name }}</span></span>
        <b :style="{ color: l.tone }">{{ l.value }}</b>
      </button>
    </div>

    <div ref="box" class="plot" tabindex="0" role="group" aria-label="近 3 个月累计收益率走势"
         @keydown="onKey" @blur="onBlur">
      <template v-for="t in yTicks" :key="t.text">
        <div class="grid" :class="{ zero: t.zero }" :style="{ top: `${t.y.toFixed(1)}px`, width: `${PW}px` }"></div>
        <span class="ytick" :style="{ top: `${(t.y - 8).toFixed(1)}px` }">{{ t.text }}</span>
      </template>
      <span class="xtick" :style="{ left: `${PX}px` }">{{ xTicks.start }}</span>
      <span v-if="xTicks.mid" class="xtick mid" :style="{ left: `${(xTicks.mid.x - 30).toFixed(1)}px` }">{{ xTicks.mid.text }}</span>
      <span class="xtick" style="right: 0">{{ xTicks.end }}</span>

      <svg v-if="hl" :width="width" :height="H" :viewBox="`0 0 ${width} ${H}`" aria-hidden="true">
        <defs>
          <linearGradient :id="gid" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" :style="{ stopColor: hl.color, stopOpacity: 0.2 }" />
            <stop offset="1" :style="{ stopColor: hl.color, stopOpacity: 0 }" />
          </linearGradient>
        </defs>
        <path :d="area" :fill="`url(#${gid})`" />
        <template v-for="l in others" :key="l.i">
          <polyline :points="l.points" class="ln dim" :style="{ stroke: l.color }" />
          <circle :cx="X(N)" :cy="l.endY" r="2.5" :style="{ fill: l.color }" />
        </template>
        <polyline :points="hl.points" class="ln hl" :style="{ stroke: hl.color }" />
        <circle :cx="X(N)" :cy="hl.endY" r="4.5" class="ring-end" :style="{ stroke: hl.color }" />
        <template v-if="tip">
          <line :x1="tip.x" :x2="tip.x" y1="6" y2="104" class="cross" />
          <circle v-for="(d, k) in tip.dots" :key="k" :cx="tip.x" :cy="d.y" r="4" class="ring" :style="{ stroke: d.color }" />
        </template>
      </svg>

      <div class="hit" :style="{ left: `${PX}px`, width: `${PW}px` }"
           @pointerdown="onDown" @pointermove="onMove" @pointerup="onUp" @pointercancel="onUp"
           @pointerleave="onLeave" @click="onClick"></div>

      <div v-if="tip" class="tip" :style="{ left: `${tip.left.toFixed(0)}px`, width: `${tip.w}px` }">
        <span class="tip-date">{{ tip.date }}<template v-if="pinned"> · 已固定</template></span>
        <span v-for="r in tip.rows" :key="r.name" class="tip-row">
          <i :style="{ background: r.color }"></i><span class="tip-name">{{ r.name }}</span><b :style="{ color: r.tone }">{{ r.value }}</b>
        </span>
      </div>
    </div>
    <div class="sr-only" aria-live="polite">{{ live }}</div>
  </div>
</template>

<style scoped>
.trend-mini { font-variant-numeric: tabular-nums; }
.legend { display: grid; gap: 2px; margin: var(--space-2) calc(-1 * var(--space-2)) 0; }
.lg {
  min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 2px;
  padding: 6px var(--space-2); border: 0; border-radius: var(--radius-md); background: transparent;
  font: inherit; text-align: left; cursor: pointer; color: inherit;
}
.lg.on { background: var(--surface-2); }
.lg-name { display: flex; align-items: center; gap: 6px; min-width: 0; max-width: 100%; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.lg-name i { flex: none; width: 8px; height: 8px; border-radius: 50%; }
.lg-name span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lg b { font-size: var(--fs-title); line-height: 22px; font-weight: 600; font-variant-numeric: tabular-nums; }

.plot { position: relative; height: 128px; margin-top: 6px; outline: none; border-radius: var(--radius-xs); }
.plot:focus-visible { box-shadow: 0 0 0 2px var(--info-soft); }
.grid { position: absolute; left: 38px; height: 0; border-top: 1px dashed #e6e9ef; }
.grid.zero { border-top-color: #c9ced8; }
.ytick, .xtick { position: absolute; font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); font-variant-numeric: tabular-nums; }
.ytick { left: 0; width: 32px; text-align: right; }
.xtick { top: 112px; }
.xtick.mid { width: 60px; text-align: center; }
svg { position: absolute; left: 0; top: 0; overflow: visible; pointer-events: none; }
.ln { fill: none; stroke-linejoin: round; stroke-linecap: round; }
.ln.dim { stroke-width: 1.5; stroke-opacity: 0.55; }
.ln.hl { stroke-width: 2.5; }
.ring-end { fill: var(--surface); stroke-width: 2.5; }
.ring { fill: var(--surface); stroke-width: 2; }
.cross { stroke: #c9ced8; stroke-width: 1; }
.hit { position: absolute; top: 4px; height: 104px; cursor: crosshair; touch-action: pan-y; -webkit-tap-highlight-color: transparent; }

.tip {
  position: absolute; top: 0; z-index: 2; pointer-events: none; box-sizing: border-box;
  display: flex; flex-direction: column; gap: var(--space-1);
  padding: 10px var(--space-3); border-radius: var(--radius-md); background: var(--surface); color: var(--ink);
  border: 1px solid #eef0f4; box-shadow: var(--shadow-float);
  font-size: var(--fs-xs); line-height: 18px;
}

.tip-date { white-space: nowrap; font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); }
.tip-row { display: grid; grid-template-columns: 6px minmax(0, 1fr) auto; column-gap: 6px; align-items: center; white-space: nowrap; }
.tip-row i { width: 6px; height: 6px; border-radius: 50%; }
.tip-name { color: var(--ink-2); overflow: hidden; text-overflow: ellipsis; }
.tip-row b { font-weight: 600; font-variant-numeric: tabular-nums; }
</style>
