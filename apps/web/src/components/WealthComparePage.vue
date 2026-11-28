<script setup>
// 理财产品对比页（REQ-0004，设计规范 §4、§6、§8、§9、§10）。两个入口共用：对话卡「查看完整对比」和手动入口，
// 都由 App 按网址 ?compare= 传入 codes。页面自己取数：≥2 款调 /wealth/compare；1 款或出错时调 /wealth/products 拿名称。
// 结构：顶栏（高 52，透明，不随内容滚动）+ 内容区（自己滚动，页面渐变跟着内容区顶部走，和概览卡连成一体）。
// 产品颜色按加入对比的顺序固定分配槽位 0–3，移除一款后其余产品颜色不变（§2）。
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { showToast } from 'vant'
import { api } from '../api'
import OverviewCard from './wealth/OverviewCard.vue'
import InfoTable from './wealth/InfoTable.vue'
import ReturnChartCard from './wealth/ReturnChartCard.vue'
import RiskChartCard from './wealth/RiskChartCard.vue'
import WealthPickerSheet from './WealthPickerSheet.vue'

const MAX = 4
const props = defineProps({
  codes: { type: Array, default: () => [] },
  recommended: { type: Array, default: () => [] }, // [{ code, name }]：最近一张推荐卡的前 3 款
})
const emit = defineEmits(['update:codes', 'close', 'say'])

const data = ref(null) // /wealth/compare 响应体
// 与 data.products 同序的颜色槽位：数据到达时按当时的槽位拍快照，和数据一起切换。
// 换组合加载期间旧图表继续用旧快照，屏幕上任何时刻两款产品都不会同色
const colorIdx = ref([])
const loading = ref(false)
const failed = ref(false)
const catalog = ref(null) // /wealth/products 的 items；1 款和出错时用来显示名称
const pickerOpen = ref(false)
const detailOpen = ref(false) // 基本信息卡里的产品详情弹层
// 弹层（teleport 到 body）打开期间，页面本体 inert，焦点只在弹层里；关闭后焦点回到触发点，
// 触发点已经不在了（如空态的「添加产品」）就回到顶栏「添加」
const sheetOpen = computed(() => pickerOpen.value || detailOpen.value)
const addBtn = ref(null)
let pickerOpener = null
watch(pickerOpen, (v) => {
  if (v) return
  const el = pickerOpener
  pickerOpener = null
  nextTick(() => (el?.isConnected ? el : addBtn.value)?.focus({ preventScroll: true }))
})

// —— 颜色槽位：code → 0..3。保留已有产品的槽位，新加入的取最小空闲槽位 ——
const slots = reactive({})
function assignSlots(codes) {
  for (const c of Object.keys(slots)) if (!codes.includes(c)) delete slots[c]
  for (const c of codes) {
    if (slots[c] != null) continue
    const used = new Set(Object.values(slots))
    let s = 0
    while (used.has(s) && s < MAX - 1) s += 1
    slots[c] = s
  }
}
const slotOf = (code, i) => slots[code] ?? i

// —— 取数：快速切换时只认最后一次请求 ——
let seq = 0
async function loadCatalog(my) {
  if (catalog.value) return
  try {
    const res = await api.wealthProducts()
    if (my === seq) catalog.value = res.items || []
  } catch { /* 名称拿不到就显示代码 */ }
}
async function load() {
  const my = ++seq
  const codes = [...props.codes]
  failed.value = false
  if (codes.length < 2) {
    data.value = null
    loading.value = false
    if (codes.length === 1) loadCatalog(my)
    return
  }
  // 已有数据时先保留旧内容（半透明），新数据到了再换，不闪成占位
  loading.value = true
  try {
    const res = await api.wealthCompare(codes)
    if (my !== seq) return
    colorIdx.value = (res.products || []).map((p, i) => slotOf(p.code, i))
    data.value = res
  } catch {
    if (my !== seq) return
    data.value = null
    failed.value = true
    loadCatalog(my)
  } finally {
    if (my === seq) loading.value = false
  }
}

watch(() => props.codes.join(','), () => { assignSlots(props.codes); load() }, { immediate: true })

const count = computed(() => props.codes.length)
const full = computed(() => count.value >= MAX)
// 状态：empty 0 款；single 1 款；loading 首次加载（没有可显示的旧数据）；error；ready
const state = computed(() => {
  if (count.value === 0) return 'empty'
  if (count.value === 1) return 'single'
  if (failed.value) return 'error'
  if (!data.value) return 'loading'
  return 'ready'
})

// 1 款 / 出错：按 codes 顺序从产品列表里找名称、简称、收益参考、风险；查不到的代码（如网址里写错的）显示代码本身
const basics = computed(() => props.codes.map((code) => {
  const p = catalog.value?.find((x) => x.code === code)
  // missing：产品目录已成功取回但里面没有这个代码（网址里写错的），1 款态也给移除入口
  return p ? { code, name: p.name, short: p.short, yield: p.yield, yield_label: p.yield_label, risk: p.risk }
    : { code, name: code, short: code, missing: !!catalog.value }
}))
const basicsIdx = computed(() => props.codes.map((c, i) => slotOf(c, i)))

function openPicker() {
  if (full.value) { showToast({ message: '最多对比 4 款，先移除一款再添加', position: 'bottom' }); return }
  pickerOpener = document.activeElement
  pickerOpen.value = true
}
// 移除：正常态至少保留 2 款（按钮只在 3 款以上出现）；出错态不受限制，移除无效代码后剩 1 款就进 1 款态
const remove = (code) => emit('update:codes', props.codes.filter((c) => c !== code))
const addOne = (code) => { if (!props.codes.includes(code) && !full.value) emit('update:codes', [...props.codes, code]) }
const quickPicks = computed(() => props.recommended.filter((r) => r && r.code && !props.codes.includes(r.code)))
</script>

<template>
  <div class="cmp-page" :inert="sheetOpen">
    <header class="bar">
      <button type="button" class="back" aria-label="返回对话" @click="emit('close')">
        <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M12.5 4L6.5 10l6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
      </button>
      <h1>产品对比</h1>
      <button ref="addBtn" type="button" class="add" :class="{ full }" @click="openPicker">
        <span class="add-pill"><svg width="12" height="12" viewBox="0 0 14 14" aria-hidden="true"><path d="M7 2.5v9M2.5 7h9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>添加</span>
      </button>
    </header>

    <div class="scroll">
      <div class="body">
        <!-- 空：0 款 -->
        <template v-if="state === 'empty'">
          <section class="empty">
            <span class="empty-t">还没有选择产品</span>
            <span class="empty-d">添加 2–4 款产品，就能比较收益走势、风险和费用。</span>
            <button type="button" class="btn primary" @click="openPicker">添加产品</button>
          </section>
          <section v-if="quickPicks.length" class="quick">
            <div class="quick-t">你问过「有什么适合我的理财」，可以直接加入这几款</div>
            <div v-for="r in quickPicks" :key="r.code" class="quick-row">
              <span class="quick-name">{{ r.name }}</span>
              <button type="button" class="quick-add" :aria-label="`把${r.name}加入对比`" @click="addOne(r.code)">加入对比</button>
            </div>
          </section>
        </template>

        <!-- 只有 1 款 -->
        <OverviewCard v-else-if="state === 'single'" variant="single" :items="basics" :color-idx="basicsIdx" @add="openPicker" @remove="remove" />

        <!-- 加载：概览卡和两张页签卡保留外形，用圆角占位块，不闪烁 -->
        <div v-else-if="state === 'loading'" class="stack" aria-busy="true" aria-label="对比数据加载中">
          <section class="sk-ov">
            <div class="sk-grid" :style="{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }">
              <div v-for="c in codes" :key="c" class="sk-col">
                <span class="sk" style="width: 56px; height: 12px" />
                <span class="sk soft" style="width: 64px; height: 22px" />
                <span class="sk" style="width: 48px; height: 16px" />
              </div>
            </div>
            <span class="sk-rule" />
            <span class="sk" style="width: 90%; height: 12px" />
            <span class="sk" style="width: 70%; height: 12px" />
          </section>
          <section v-for="k in 2" :key="k" class="sk-tab">
            <div class="sk-tabs"><span class="sk-on" /><span /></div>
            <div class="sk-tab-body">
              <span class="sk soft" style="width: 60%; height: 28px; border-radius: 999px" />
              <span class="sk soft" style="height: 48px; border-radius: 12px" />
              <span class="sk" style="height: 186px; border-radius: 12px; background: #f7f8fa" />
              <span class="sk soft" style="height: 32px; border-radius: 999px" />
            </div>
          </section>
        </div>

        <!-- 出错：概览卡只保留产品名（每款都能移除，网址里的无效代码可以去掉）+ 重试 -->
        <template v-else-if="state === 'error'">
          <OverviewCard variant="names" :items="basics" :color-idx="basicsIdx" removable @remove="remove" />
          <section class="err" role="alert">
            <span class="err-t">对比数据没有加载出来</span>
            <span class="err-d">网络或服务暂时不可用，已选的产品没有变化。</span>
            <button type="button" class="btn" @click="load">重试</button>
          </section>
        </template>

        <!-- 正常 -->
        <div v-else class="stack" :class="{ busy: loading }" :aria-busy="loading">
          <OverviewCard variant="full" :items="data.products" :color-idx="colorIdx" :conclusion="data.conclusion"
                        :audience="data.audience || []" :removable="count > 2" @remove="remove" />
          <ReturnChartCard :data="data" :color-idx="colorIdx" />
          <RiskChartCard :data="data" :color-idx="colorIdx" @assess="emit('say', '我想做个风险测评')" />
          <InfoTable :data="data" :color-idx="colorIdx" @sheet="detailOpen = $event" />
          <p v-if="data.disclaimer" class="disc">{{ data.disclaimer }}</p>
          <div class="meta src">数据来源：{{ data.source }} · {{ data.as_of }}</div>
        </div>
      </div>
    </div>

    <WealthPickerSheet v-model:show="pickerOpen" :selected="codes" @done="(c) => emit('update:codes', c)" />
  </div>
</template>

<style scoped>
.cmp-page {
  position: absolute; inset: 0; display: flex; flex-direction: column; overflow: hidden; color: var(--ink);
  background: linear-gradient(180deg, #fbe9ec 0px, #f6eff3 170px, var(--bg) 380px);
}
/* 顶栏：高 52，透明，压在页面渐变上；上方让出状态栏（安卓沉浸式、iOS 刘海），与聊天页顶栏一致 */
.bar { flex: none; box-sizing: content-box; height: 52px; padding-top: env(safe-area-inset-top); display: grid; grid-template-columns: 88px minmax(0, 1fr) 88px; align-items: center; }
.back {
  width: 44px; height: 44px; margin-left: 4px; border: 0; padding: 0; background: transparent; color: var(--ink);
  display: grid; place-items: center; cursor: pointer; -webkit-tap-highlight-color: transparent;
}
h1 { margin: 0; text-align: center; font-size: var(--fs-sheet); line-height: 24px; font-weight: 600; }
.add {
  justify-self: end; margin-right: var(--space-3); height: 44px; border: 0; padding: 0; background: transparent; font: inherit;
  display: inline-flex; align-items: center; cursor: pointer; color: var(--brand); -webkit-tap-highlight-color: transparent;
}
.add.full { color: var(--faint); }
.add-pill {
  height: 30px; padding: 0 var(--space-3); border-radius: var(--radius-pill); background: rgba(255, 255, 255, .9);
  display: inline-flex; align-items: center; gap: 3px; font-size: var(--fs-sm); font-weight: 500;
}
.back:focus-visible, .add:focus-visible, .btn:focus-visible, .quick-add:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; border-radius: var(--radius-sm); }

/* 内容区：自己滚动；渐变接在顶栏下面（顶栏 52 已经吃掉渐变的前 52px），滚动时跟着内容走 */
.scroll { flex: 1 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; -webkit-overflow-scrolling: touch; background: var(--bg); }
.body {
  min-height: 100%; box-sizing: border-box; padding: var(--space-1) var(--space-4) 28px;
  background: linear-gradient(180deg, #fbe9ec -52px, #f6eff3 118px, var(--bg) 328px);
  display: flex; flex-direction: column; gap: var(--space-5);
}
.stack { display: flex; flex-direction: column; gap: var(--space-5); transition: opacity .2s; }
.stack.busy { opacity: .6; }

.disc { margin: var(--space-1) var(--space-1) 0; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.src { margin: 0; padding: 0 var(--space-1); font-variant-numeric: tabular-nums; }

/* 按钮：主按钮 brand 实心；默认按钮白底细描边 */
.btn {
  flex: none; height: 38px; border-radius: var(--radius-sm); border: 1px solid var(--line); background: var(--surface);
  font: inherit; font-size: var(--fs-title); color: var(--ink); cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.btn.primary { border-color: var(--brand); background: var(--brand); color: var(--on-brand); font-weight: 600; }

/* 空 */
.empty {
  border-radius: var(--radius-lg); background: linear-gradient(180deg, #fff7f8 0px, var(--surface) 120px); box-shadow: var(--shadow-card);
  padding: 40px var(--space-5) 28px; display: flex; flex-direction: column; align-items: center; gap: 10px; text-align: center;
}
.empty-t { font-size: var(--fs-sheet); line-height: 24px; font-weight: 600; }
.empty-d { font-size: var(--fs-body); line-height: 22px; color: var(--muted); }
.empty .btn { width: 160px; margin-top: var(--space-2); }
.quick { border-radius: var(--radius-lg); background: var(--surface); box-shadow: var(--shadow-card); padding: var(--space-4) var(--space-4) 6px; }
.quick-t { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); margin-bottom: var(--space-1); }
.quick-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3) 0; border-bottom: 1px solid #f3f4f7; }
.quick-row:last-child { border-bottom: 0; }
.quick-name { min-width: 0; font-size: var(--fs-body); line-height: 20px; font-weight: 600; }
.quick-add {
  flex: none; height: 44px; margin: -12px 0; border: 0; padding: 0; background: transparent; font: inherit;
  font-size: var(--fs-sm); font-weight: 500; color: var(--brand); cursor: pointer; -webkit-tap-highlight-color: transparent;
}

/* 加载占位 */
.sk { display: block; border-radius: 6px; background: var(--line-soft); }
.sk.soft { background: var(--surface-2); }
.sk-ov {
  border-radius: var(--radius-lg); background: var(--surface); box-shadow: var(--shadow-card);
  padding: 18px var(--space-4) var(--space-4); display: flex; flex-direction: column; gap: var(--space-4);
}
.sk-grid { display: grid; column-gap: 10px; }
.sk-col { display: flex; flex-direction: column; gap: var(--space-2); min-width: 0; }
.sk-col + .sk-col { padding-left: 10px; border-left: 1px solid var(--line-soft); }
.sk-rule { height: 1px; background: var(--line-soft); }
.sk-tab { border-radius: var(--radius-lg); background: #e9edf2; overflow: hidden; box-shadow: var(--shadow-card); }
.sk-tabs { display: grid; grid-template-columns: 1fr 1fr; height: 46px; }
.sk-on { background: var(--surface); border-radius: var(--radius-lg) var(--radius-lg) 0 0; }
.sk-tab-body { background: var(--surface); border-radius: 0 var(--radius-lg) 0 0; padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-5); }

/* 出错 */
.err {
  border-radius: var(--radius-lg); background: var(--surface); box-shadow: var(--shadow-card);
  padding: 40px var(--space-5); display: flex; flex-direction: column; align-items: center; gap: var(--space-2); text-align: center;
}
.err-t { font-size: var(--fs-title); line-height: 22px; font-weight: 600; }
.err-d { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); }
.err .btn { width: 96px; margin-top: var(--space-2); }
</style>
