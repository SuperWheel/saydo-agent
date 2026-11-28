<script setup>
// 理财对比（F-WM-03，REQ-0004 改版）：概览行、基本信息、近 3 个月小走势图、对比结论、查看完整对比。
// 所有数字和文案来自后端，这里只负责排版；结论、风险揭示原样显示，不改写。
// 新增字段 codes / short / audience / trend 都可能缺（后端旧版）。
import { computed } from 'vue'
import CompareTrendMini from './CompareTrendMini.vue'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['say'])

const products = computed(() => props.card.products || [])
const n = computed(() => products.value.length)
const color = (i) => `var(--cmp-${(i % 4) + 1})`
const shortName = (i) => props.card.short?.[i]
  || String(products.value[i] ?? '').replace(/（虚构）/g, '').replace(/^言行/, '')
const names = computed(() => products.value.map((_, i) => shortName(i)))

const rowOf = (label) => (props.card.rows || []).find((r) => r.label === label)
const valuesOf = (label) => {
  const r = rowOf(label)
  return Array.isArray(r?.values) ? r.values : null
}
const hasText = (value) => typeof value === 'string' && value.trim().length > 0

// 涨跌色：按第一个数字判断，区间「2.10%–2.50%」看 2.10
function tone(text) {
  const m = String(text ?? '').replace('−', '-').match(/[-+]?\d+(?:\.\d+)?/)
  if (!m) return 'var(--ink)'
  const v = Number(m[0])
  return v > 0 ? 'var(--red)' : v < 0 ? 'var(--green-ink)' : 'var(--ink)'
}

const overview = computed(() => {
  const yields = valuesOf('收益参考')
  const risks = valuesOf('风险等级')
  return products.value.map((_, i) => {
    const raw = yields?.[i] != null ? String(yields[i]).trim() : ''
    const sp = raw.indexOf(' ')
    const basis = sp > 0 ? raw.slice(0, sp) : ''
    const value = sp > 0 ? raw.slice(sp + 1).trim() : raw
    return { name: names.value[i], color: color(i), basis, value, tone: tone(value), risk: risks?.[i] || '' }
  })
})

const profileInvalid = computed(() => !props.card.profile || props.card.profile.valid === false)

function fitTone(v) {
  const s = String(v ?? '')
  if (s.includes('不能购买')) return 'var(--red-ink)'
  if (s.includes('在你的承受范围内')) return 'var(--green-ink)'
  return 'var(--muted)'
}

const infoRows = computed(() => {
  const terms = valuesOf('期限')
  const liquidity = valuesOf('流动性')
  const redemption = products.value.map((_, i) => {
    const term = terms?.[i]
    const redeem = liquidity?.[i]
    if (!hasText(redeem)) return hasText(term) ? term : ''
    return typeof term === 'string' && term.startsWith('封闭') ? `${term}，${redeem}` : redeem
  })
  const audiences = Array.isArray(props.card.audience) ? props.card.audience : null
  const audienceRow = valuesOf('适合人群')
  const audience = products.value.map((_, i) => {
    const value = audiences?.[i]
    return hasText(value) ? value : audienceRow?.[i] ?? ''
  })
  const rows = [
    { label: '期限与赎回', values: redemption.some(hasText) ? redemption : null },
    { label: '费率', values: valuesOf('费率') },
    { label: '适合人群', values: audience.some(hasText) ? audience : null },
  ].filter((r) => r.values)
  const fit = valuesOf('是否适合你')
  if (fit && (profileInvalid.value || fit.some((v) => String(v).includes('不能购买')))) {
    rows.push({ label: '是否适合你', values: fit, fit: true })
  }
  return rows.map((r) => ({
    ...r,
    cells: products.value.map((_, i) => ({ text: r.values[i] ?? '', color: r.fit ? fitTone(r.values[i]) : null })),
  }))
})

const codes = computed(() => {
  const values = props.card.codes
  if (!Array.isArray(values) || !values.length || values.length !== n.value) return null
  for (const code of values) {
    if (!hasText(code)) return null
  }
  return values
})

// 小走势图至少要有 2 天，每款的 cum_bp 都要与 days 等长，并且只包含有限数字。
const trend = computed(() => {
  const t = props.card.trend
  const days = t?.days
  if (!Array.isArray(days) || days.length < 2 || !codes.value) return null
  const series = []
  for (let i = 0; i < n.value; i++) {
    const vals = t.cum_bp?.[codes.value[i]]
    if (!Array.isArray(vals) || vals.length !== days.length) return null
    for (const v of vals) {
      if (!Number.isFinite(v)) return null
    }
    series.push({ name: names.value[i], color: color(i), values: vals })
  }
  return { days, series, range: `${days[0]} 至 ${days[days.length - 1]}` }
})

function openCompare() {
  const u = new URL(location.href)
  u.searchParams.set('compare', codes.value.join(','))
  history.pushState({}, '', u)
  window.dispatchEvent(new PopStateEvent('popstate'))
}
</script>

<template>
  <div class="card cmp">
    <div class="card-title"><span>产品对比 · {{ n }} 款</span><van-tag plain type="success"><IconText text="🟢 自动查询" /></van-tag></div>

    <div class="overview" :class="{ dense: n >= 4 }" :style="{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }">
      <div v-for="(o, i) in overview" :key="i" class="ov">
        <span class="ov-name"><i :style="{ background: o.color }"></i><b>{{ o.name }}</b></span>
        <b v-if="o.value" class="ov-yield" :style="{ color: o.tone }">{{ o.value }}</b>
        <span v-if="o.basis" class="ov-basis">{{ o.basis }}</span>
        <span v-if="o.risk" class="ov-risk">{{ o.risk }}</span>
      </div>
    </div>

    <div v-if="infoRows.length" class="sec info">
      <div class="sec-title">基本信息</div>
      <div class="tbl" :style="{ gridTemplateColumns: `64px repeat(${n}, minmax(0, 1fr))` }">
        <span class="th k">项目</span>
        <span v-for="(nm, i) in names" :key="`h${i}`" class="th"><i :style="{ background: color(i) }"></i><b>{{ nm }}</b></span>
        <template v-for="(r, ri) in infoRows" :key="r.label">
          <span class="td k" :class="{ last: ri === infoRows.length - 1 }">{{ r.label }}</span>
          <span v-for="(c, i) in r.cells" :key="i" class="td" :class="{ last: ri === infoRows.length - 1 }"
                :style="c.color ? { color: c.color } : null">{{ c.text }}</span>
        </template>
      </div>
    </div>

    <div v-if="trend" class="sec trend">
      <div class="trend-head">
        <span class="sec-title">近 3 个月累计收益率</span>
        <span class="range">{{ trend.range }}</span>
      </div>
      <CompareTrendMini :days="trend.days" :series="trend.series" />
    </div>

    <div class="sec concl">
      <span class="pill">对比结论</span>
      <p>{{ card.conclusion }}</p>
    </div>

    <div v-if="profileInvalid" class="btns2">
      <button type="button" class="btn" @click="emit('say', '做风险测评')">做风险测评</button>
      <button v-if="codes" type="button" class="btn soft" @click="openCompare">查看完整对比</button>
    </div>
    <button v-else-if="codes" type="button" class="btn soft block" @click="openCompare">
      查看完整对比<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 2.5L8 6l-3.5 3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>

    <div v-if="card.disclaimer" class="meta">{{ card.disclaimer }}</div>
    <div class="meta">数据来源：{{ card.source }} · {{ card.as_of }}</div>
  </div>
</template>

<style scoped>
/* 概览行：每款一列，列间 1px 竖线 */
.overview { display: grid; column-gap: 10px; padding-bottom: var(--space-3); }
.ov { min-width: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.ov + .ov { padding-left: 10px; border-left: 1px solid var(--line-soft); }
.ov-name { display: flex; align-items: center; gap: 6px; min-width: 0; height: 20px; }
.ov-name i { flex: none; width: 8px; height: 8px; border-radius: 50%; }
.ov-name b { font-size: var(--fs-sm); line-height: 20px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ov-yield { margin-top: var(--space-1); font-size: var(--fs-money-md); line-height: 26px; font-weight: 700; font-variant-numeric: tabular-nums; }
/* 4 款时每列只有约 67px：列距收到 8，收益大数字降一档到 17，区间只在「–」后换行 */
.overview.dense { column-gap: var(--space-2); }
.overview.dense .ov + .ov { padding-left: var(--space-2); }
.overview.dense .ov-yield { font-size: var(--fs-sheet); line-height: 24px; }
.ov-basis { font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); }
.ov-risk {
  align-self: flex-start; max-width: 100%; margin-top: var(--space-1); height: 20px; padding: 0 6px;
  border-radius: var(--radius-xs); background: #f3f4f7; color: var(--ink-2);
  font-size: var(--fs-2xs); line-height: 20px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

.sec { border-top: 1px solid var(--line-soft); padding-top: var(--space-3); }
.sec-title { font-size: var(--fs-sm); line-height: 20px; font-weight: 600; }

/* 基本信息：首列 64，产品列等分 */
.tbl { display: grid; column-gap: var(--space-2); margin-top: var(--space-1); font-size: var(--fs-sm); line-height: 18px; font-variant-numeric: tabular-nums; }
.th { display: flex; align-items: center; gap: 6px; min-width: 0; padding: var(--space-2) 0; border-bottom: 1px solid #eceef2; }
.th i { flex: none; width: 6px; height: 6px; border-radius: 50%; }
.th b { font-size: var(--fs-xs); line-height: 18px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.th.k { font-size: var(--fs-xs); color: var(--muted); }
.td { min-width: 0; padding: 10px 0; border-bottom: 1px solid #f3f4f7; overflow-wrap: anywhere; }
.td.k { color: var(--muted); }
.td.last { border-bottom: 0; }

.trend { margin-top: var(--space-1); }
.trend-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-2); }
.range { font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); font-variant-numeric: tabular-nums; }

/* 对比结论：浅红小胶囊 + 后端原文 */
.concl { margin-top: var(--space-3); display: flex; flex-direction: column; gap: var(--space-2); }
.pill {
  align-self: flex-start; height: 22px; padding: 0 9px; border-radius: var(--radius-pill);
  background: var(--brand-soft); color: var(--brand-strong); font-size: var(--fs-xs); line-height: 22px; font-weight: 600;
}
.concl p { margin: 0; font-size: var(--fs-sm); line-height: 20px; color: var(--ink-2); }

/* 按钮：设计稿 .sd-btn（高 38、圆角 8），soft 为品牌柔和底 */
.btn {
  flex: 1; height: 38px; display: flex; align-items: center; justify-content: center; gap: var(--space-1);
  border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface); color: var(--ink);
  font: inherit; font-size: var(--fs-body); cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.btn.soft { border: 0; background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.btn:active { background: var(--surface-2); }
.btn.soft:active { background: var(--brand-soft); color: var(--brand-strong); }
.btn.block { width: 100%; margin-top: var(--space-3); }
.btns2 { display: flex; gap: var(--space-2); margin-top: var(--space-3); }
</style>
