<script setup>
// 添加对比产品（设计规范 §6.4、§9「选择列表无结果」）：底部弹层，高 90%。
// 头部固定（标题、关闭、搜索、筛选条），列表单独滚动，底栏固定「已选 N 款 + 完成」。
// 打开时把 selected 复制成本地已选；点「完成」才把结果交回（原有顺序不变，新选的按点选先后追加），关闭按钮不提交。
// 产品列表取自 GET /wealth/products；「只看我能买的」按在售状态和风险匹配结果筛选。
import { computed, nextTick, ref, watch } from 'vue'
import { showToast } from 'vant'
import { api } from '../api'

const props = defineProps({
  show: { type: Boolean, default: false },
  selected: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:show', 'done'])

const MAX = 4
const items = ref([])
const loading = ref(false)
const error = ref('')
const sel = ref([])
const q = ref('')
const mine = ref(false)
const picked = ref({ risk: [], kind: [], term: [], min: [] })
const open = ref(null) // 正在展开的筛选下拉
const closeBtn = ref(null)

// 筛选项按设计稿；产品类型从数据里取（保持后端给的顺序）
const kinds = computed(() => [...new Set(items.value.map((p) => p.kind).filter(Boolean))])
const FILTERS = computed(() => ({
  risk: { title: '风险等级', options: [[1, 'R1 低风险'], [2, 'R2 中低风险'], [3, 'R3 中风险'], [4, 'R4 中高风险'], [5, 'R5 高风险']],
    test: (p, v) => p.risk_level === v },
  kind: { title: '产品类型', options: kinds.value.map((k) => [k, k]), test: (p, v) => p.kind === v },
  term: { title: '期限', options: [['open', '随时可赎回'], ['short', '封闭 3 个月以内'], ['long', '封闭 3 个月以上']],
    test: (p, v) => (v === 'open' ? !p.term_days : v === 'short' ? p.term_days > 0 && p.term_days <= 91 : p.term_days > 91) },
  min: { title: '起购金额', options: [[100, '1 元以内'], [100000, '1,000 元以内'], [1000000, '1 万元以内']],
    test: (p, v) => p.min_purchase_fen <= v },
}))
const KEYS = ['risk', 'kind', 'term', 'min']

// 每次打开都重新取（fit.ok 可能已经变了）。只认最近一次请求的结果；加载中旧列表半透明、不可点，
// 失败就显示出错态，不沿用旧列表
let seq = 0
async function load() {
  const my = ++seq
  loading.value = true
  error.value = ''
  try {
    const res = await api.wealthProducts()
    if (my === seq) items.value = res.items || []
  } catch (e) {
    if (my === seq) error.value = e.message || '产品列表没有加载出来'
  } finally {
    if (my === seq) loading.value = false
  }
}

watch(() => props.show, (v) => {
  if (!v) return
  sel.value = [...props.selected]
  q.value = ''
  mine.value = false
  picked.value = { risk: [], kind: [], term: [], min: [] }
  open.value = null
  load()
  // 打开后焦点移进弹层（关闭按钮；不聚焦搜索框，免得手机上一打开就弹键盘）。关闭后的焦点由对比页放回触发点
  nextTick(() => closeBtn.value?.focus({ preventScroll: true }))
}, { immediate: true })

const query = computed(() => q.value.trim())
const filtered = computed(() => KEYS.some((k) => picked.value[k].length) || mine.value)

function matches(p, t) {
  const s = t.toLowerCase()
  return [p.name, p.short, ...(p.aliases || [])].some((x) => x && x.toLowerCase().includes(s))
}

const list = computed(() => items.value.filter((p) => {
  if (query.value && !matches(p, query.value)) return false
  if (mine.value && (p.on_sale !== true || p.fit?.ok !== true)) return false
  return KEYS.every((k) => !picked.value[k].length || picked.value[k].some((v) => FILTERS.value[k].test(p, v)))
}))

const full = computed(() => sel.value.length >= MAX)

// 产品名里搜索命中的那一段单独拿出来加粗（只在名字本身包含搜索词时高亮）
function split(name) {
  const t = query.value
  const i = t ? name.toLowerCase().indexOf(t.toLowerCase()) : -1
  return i < 0 ? [name, '', ''] : [name.slice(0, i), name.slice(i, i + t.length), name.slice(i + t.length)]
}
const termText = (p) => (p.term_days ? `封闭 ${p.term_days} 天` : '随时可赎回')
const yieldLabel = (p) => {
  const l = p.yield_label || ''
  return !l || l.includes('示例') || l === '业绩比较基准' ? l : `${l}（示例）`
}

const rows = computed(() => list.value.map((p) => {
  const on = sel.value.includes(p.code)
  const [pre, hit, post] = split(p.name)
  return { p, on, off: !on && full.value, pre, hit, post, low: p.risk_level <= 2, over: p.fit?.ok === false }
}))

function toggle(r) {
  if (r.on) sel.value = sel.value.filter((c) => c !== r.p.code)
  else if (full.value) showToast({ message: '最多对比 4 款，先取消一款再选', position: 'bottom' })
  else sel.value = [...sel.value, r.p.code]
}

const chips = computed(() => KEYS.map((k) => {
  const f = FILTERS.value[k]
  const v = picked.value[k]
  const label = !v.length ? f.title : v.length === 1 ? (f.options.find((o) => o[0] === v[0])?.[1] ?? f.title) : `${f.title} · ${v.length}`
  return { k, label, open: open.value === k, active: v.length > 0 }
}))
const panel = computed(() => (open.value ? FILTERS.value[open.value] : null))

function toggleOption(v) {
  const k = open.value
  const cur = picked.value[k]
  picked.value = { ...picked.value, [k]: cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v] }
}
function resetPanel() { picked.value = { ...picked.value, [open.value]: [] } }
function clearAll() {
  q.value = ''
  mine.value = false
  picked.value = { risk: [], kind: [], term: [], min: [] }
  open.value = null
}

const countText = computed(() => `共 ${list.value.length} 款${query.value || filtered.value ? '（已筛选）' : ''}`)
const emptyText = computed(() => (query.value ? `没有找到和「${query.value}」有关的产品` : '没有符合筛选条件的产品'))

const close = () => emit('update:show', false)
function done() {
  emit('done', sel.value.slice(0, MAX))
  close()
}
</script>

<template>
  <van-popup :show="show" position="bottom" round class="sheet-pop picker-pop" :style="{ height: '90%' }" teleport="body"
             aria-label="添加对比产品" @update:show="emit('update:show', $event)">
    <div class="sheet-frame">
      <div class="head">
        <div class="title-row">
          <h2 class="title">添加对比产品</h2>
          <button ref="closeBtn" type="button" class="x" aria-label="关闭" @click="close">
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" /></svg>
          </button>
        </div>
        <label class="search">
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.8" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M10.6 10.6L14 14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
          <span class="sr-only">搜索产品</span>
          <input v-model="q" type="search" placeholder="搜索产品名，如活钱宝" enterkeyhint="search" />
          <button v-if="q" type="button" class="clear" aria-label="清空搜索" @click="q = ''">
            <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="6" fill="currentColor" /><path d="M4.8 4.8l4.4 4.4M9.2 4.8l-4.4 4.4" stroke="#ffffff" stroke-width="1.4" stroke-linecap="round" /></svg>
          </button>
        </label>
        <div class="chips">
          <button v-for="c in chips" :key="c.k" type="button" class="chip" :class="{ open: c.open, active: c.active && !c.open }"
                  :aria-expanded="c.open" @click="open = c.open ? null : c.k">
            {{ c.label }}<svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path :d="c.open ? 'M2 6.5l3-3 3 3' : 'M2 3.5l3 3 3-3'" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" /></svg>
          </button>
          <button type="button" class="chip" :class="{ active: mine }" :aria-pressed="mine" @click="mine = !mine">只看我能买的</button>
        </div>
        <div v-if="panel" class="panel">
          <span class="panel-title">{{ panel.title }}（可多选）</span>
          <div class="options">
            <button v-for="[v, label] in panel.options" :key="v" type="button" class="opt" :class="{ on: picked[open].includes(v) }"
                    :aria-pressed="picked[open].includes(v)" @click="toggleOption(v)">{{ label }}</button>
          </div>
          <div class="panel-btns">
            <button type="button" class="btn" @click="resetPanel">重置</button>
            <button type="button" class="btn primary" @click="open = null">确定</button>
          </div>
        </div>
      </div>

      <div class="body">
        <div v-if="error" class="state">
          <span class="state-title">产品列表没有加载出来</span>
          <span class="state-sub">{{ error }}</span>
          <button type="button" class="link" @click="load">重试</button>
        </div>
        <div v-else-if="loading && !items.length" class="state"><van-loading size="20" /><span>正在加载产品列表…</span></div>
        <div v-else class="list" :class="{ stale: loading }" :inert="loading" :aria-busy="loading">
          <div class="count">{{ countText }}</div>
          <button v-for="r in rows" :key="r.p.code" type="button" role="checkbox" class="item" :class="{ off: r.off }"
                  :aria-checked="r.on" :aria-disabled="r.off" @click="toggle(r)">
            <span class="box" :class="{ on: r.on, off: r.off }">
              <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 6.2l2.3 2.2L9.5 3.6" fill="none" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </span>
            <span class="mid">
              <span class="name">{{ r.pre }}<b v-if="r.hit" class="hit">{{ r.hit }}</b>{{ r.post }}</span>
              <span class="tags">
                <span class="tag" :class="r.low ? 'low' : 'high'">R{{ r.p.risk_level }}</span>
                <span class="tag">{{ r.p.kind }}</span>
                <span class="tag">{{ termText(r.p) }}</span>
                <span v-if="r.over" class="over">超出承受能力</span>
              </span>
            </span>
            <span class="yield">
              <b>{{ r.p.yield }}</b>
              <span>{{ yieldLabel(r.p) }}</span>
            </span>
          </button>
          <div v-if="!rows.length" class="state empty">
            <span class="state-title">{{ emptyText }}</span>
            <span class="state-sub">可以换个产品名，或者放宽筛选条件。</span>
            <button type="button" class="link" @click="clearAll">清空搜索和筛选</button>
          </div>
        </div>
      </div>

      <div class="foot">
        <span class="foot-text">已选 {{ sel.length }} 款，最多 4 款</span>
        <button type="button" class="btn primary done" @click="done">完成</button>
      </div>
    </div>
  </van-popup>
</template>

<style scoped>
button { font: inherit; cursor: pointer; }
.head {
  flex: none; position: relative; padding: var(--space-4) var(--space-4) 10px; box-shadow: 0 1px 0 var(--line-soft);
  display: flex; flex-direction: column; gap: var(--space-3); background: var(--surface);
}
.title-row { display: flex; align-items: center; justify-content: space-between; }
.title { margin: 0; font-size: var(--fs-sheet); line-height: 24px; font-weight: 600; color: var(--ink); }
.x {
  width: 32px; height: 32px; margin-right: -6px; border: 0; background: transparent; color: var(--muted);
  display: grid; place-items: center; padding: 0;
}
.search {
  height: 40px; border-radius: var(--radius-pill); background: var(--surface-2); display: flex; align-items: center; gap: var(--space-2);
  padding: 0 14px; color: var(--faint);
}
.search svg { flex: none; }
.search input {
  flex: 1; min-width: 0; border: 0; background: transparent; outline: none; font: inherit; font-size: var(--fs-title); color: var(--ink);
  padding: 0; -webkit-appearance: none; appearance: none;
}
.search input::placeholder { color: var(--faint); }
.search input::-webkit-search-cancel-button { display: none; }
.clear { width: 28px; height: 28px; margin-right: -8px; border: 0; background: transparent; color: var(--faint); display: grid; place-items: center; padding: 0; }
.chips { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; margin: 0 calc(-1 * var(--space-4)); padding: 0 var(--space-4); }
.chips::-webkit-scrollbar { display: none; }
.chip {
  flex: none; height: 30px; padding: 0 10px; border-radius: var(--radius-pill); font-size: var(--fs-xs); white-space: nowrap;
  display: inline-flex; align-items: center; gap: 4px;
  border: 1px solid var(--surface-2); background: var(--surface-2); color: var(--ink-2);
}
.chip.active { border-color: var(--brand-soft); background: var(--brand-soft); color: var(--brand); font-weight: 500; }
.chip.open { border-color: var(--ink); background: var(--surface); color: var(--ink); }
.panel {
  position: absolute; left: 0; right: 0; top: 100%; z-index: 3; background: var(--surface);
  padding: 14px var(--space-4) var(--space-4); box-shadow: 0 8px 20px rgba(20, 30, 50, 0.10);
  display: flex; flex-direction: column; gap: 14px;
}
.panel-title { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); }
.options { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.opt {
  height: 32px; padding: 0 14px; border-radius: var(--radius-pill); border: 0; font-size: var(--fs-sm);
  background: var(--surface-2); color: var(--ink-2);
}
.opt.on { background: var(--brand-soft); color: var(--brand); font-weight: 500; }
.panel-btns { display: flex; gap: var(--space-2); justify-content: flex-end; }
.btn {
  flex: none; width: 88px; height: 38px; border: 0; border-radius: var(--radius-sm); font-size: var(--fs-title); font-weight: 500;
  background: var(--surface-2); color: var(--ink);
}
.btn.primary { background: var(--brand); color: var(--on-brand); }
.btn.primary:active { background: var(--brand-strong); }

.body {
  flex: 1 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; -webkit-overflow-scrolling: touch;
  padding: 4px var(--space-4) var(--space-3);
}
.list.stale { opacity: 0.5; pointer-events: none; }
.count { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); padding: var(--space-2) 0 4px; }
.item {
  width: 100%; min-height: 72px; display: flex; align-items: center; gap: var(--space-3); padding: var(--space-3) 0;
  border: 0; border-bottom: 1px solid var(--line-soft); background: transparent; color: var(--ink); text-align: left;
}
.item.off { opacity: 0.45; }
.box {
  flex: none; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; border: 1.5px solid var(--faint);
}
.box svg { visibility: hidden; }
.box.on { border: 0; background: var(--brand); }
.box.on svg { visibility: visible; }
.box.off { background: var(--line-soft); border-color: var(--line); }
.mid { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.name { font-size: var(--fs-body); line-height: 20px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hit { color: var(--brand); font-weight: 700; }
.tags { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; font-size: var(--fs-2xs); line-height: 16px; }
.tag { padding: 1px 6px; border-radius: var(--radius-xs); background: var(--surface-2); color: var(--muted); white-space: nowrap; }
.tag.low { background: var(--info-soft); color: var(--info); }
.tag.high { background: var(--yellow-soft); color: var(--yellow-ink); }
.over { color: var(--red-ink); white-space: nowrap; }
.yield { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 2px; }
.yield b { font-size: var(--fs-title); line-height: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
.yield span { font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); }

.state {
  padding: 48px 12px; text-align: center; display: flex; flex-direction: column; gap: 10px; align-items: center;
  color: var(--muted); font-size: var(--fs-sm); line-height: 20px;
}
.state.empty { padding-top: 56px; }
.state-title { font-size: var(--fs-title); line-height: 22px; font-weight: 600; color: var(--ink); }
.state-sub { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); }
.link { height: 32px; border: 0; background: transparent; font-size: var(--fs-body); font-weight: 500; color: var(--brand); }

.foot {
  flex: none; padding: 10px var(--space-4) calc(var(--space-4) + env(safe-area-inset-bottom)); box-shadow: 0 -1px 0 var(--line-soft);
  display: flex; align-items: center; gap: var(--space-3); background: var(--surface);
}
.foot-text { flex: 1; font-size: var(--fs-sm); line-height: 20px; color: var(--muted); font-variant-numeric: tabular-nums; }
.done { width: 96px; font-weight: 600; }
</style>
