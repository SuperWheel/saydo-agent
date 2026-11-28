<script setup>
// 对比页基本信息卡（设计规范 §8）：浅红渐变卡头「基本信息」+「只看不同项」开关；
// 对比表 table-layout: fixed，首列 76；≤3 款等分不滚动，4 款时每列 104、外层横向滚动、首列吸附左侧。
// 行取后端 rows（顺序不变）；「收益参考」按产品的 yield + yield_label 两行显示，「是否适合你」按 fit.ok 着色。
// 最后一行「查看详情 ›」打开现有 WealthProductSheet：对比页不能申购，不接它的 buy，并隐藏它的申购区。
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { cmpVar, toneOfText } from './format'
import WealthProductSheet from '../cards/WealthProductSheet.vue'

const props = defineProps({
  data: { type: Object, required: true },
  colorIdx: { type: Array, required: true },
})
const emit = defineEmits(['sheet']) // 详情弹层开 / 关：对比页据此给页面本体加 inert

const diffOnly = ref(false)
// 产品详情弹层：每个代码一个 WealthProductSheet 实例（:key），快速 A→关→B 时 A 的响应落在已卸载的实例上，不会盖住 B。
// detailOpen 控制显示，detail 在关闭动画结束后清空（关闭途中内容不塌）。关闭按钮自己放：原生按钮、Escape 关闭、焦点回到「查看详情」
const detail = ref('')
const detailOpen = ref(false)
const closeBtn = ref(null)
let opener = null

function openDetail(code, e) {
  opener = e?.currentTarget || null
  detail.value = code
  detailOpen.value = true
}
function closeDetail() {
  if (!detailOpen.value) return
  detailOpen.value = false
  const el = opener
  opener = null
  nextTick(() => { if (el?.isConnected) el.focus({ preventScroll: true }) })
}
function onClosed() { if (!detailOpen.value) detail.value = '' }
function onEsc(e) { if (e.key === 'Escape' && detailOpen.value) { e.preventDefault(); closeDetail() } }
watch(detailOpen, (v) => emit('sheet', v), { flush: 'sync' })
watch(detailOpen, (v) => {
  if (v) {
    document.addEventListener('keydown', onEsc)
    nextTick(() => closeBtn.value?.focus({ preventScroll: true }))
  } else document.removeEventListener('keydown', onEsc)
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onEsc)
  if (detailOpen.value) emit('sheet', false)
})

const products = computed(() => props.data.products || [])
const n = computed(() => products.value.length)
const wide = computed(() => n.value >= 4)

const sample = (label) => (/示例/.test(label || '') ? label : `${label}（示例）`)
const fitColor = (ok) => (ok === true ? 'var(--green-ink)' : ok === false ? 'var(--red-ink)' : 'var(--muted)')

const rows = computed(() => (props.data.rows || [])
  .map((r) => {
    const values = r.values || []
    const same = values.length > 0 && values.every((v) => v === values[0])
    const cells = products.value.map((p, i) => {
      if (r.label === '收益参考') return { text: p.yield ?? values[i], sub: p.yield_label ? sample(p.yield_label) : '', style: { fontWeight: 600, color: toneOfText(p.yield ?? values[i]) } }
      if (r.label === '是否适合你') return { text: values[i], style: { color: fitColor(p.fit?.ok) } }
      return { text: values[i] ?? '—' }
    })
    return { label: r.label, same, cells }
  })
  .filter((r) => !(diffOnly.value && r.same)))
</script>

<template>
  <section class="info" aria-label="基本信息">
    <div class="hd">
      <h2>基本信息</h2>
      <button type="button" role="switch" class="sw" :aria-checked="diffOnly" @click="diffOnly = !diffOnly">
        只看不同项<span class="track" :class="{ on: diffOnly }" aria-hidden="true"><span class="knob" /></span>
      </button>
    </div>
    <div class="scroller" :class="{ wide }">
      <table :style="wide ? { width: `${76 + n * 104}px` } : null">
        <colgroup>
          <col style="width: 76px">
          <col v-for="p in products" :key="p.code" :style="wide ? { width: '104px' } : null">
        </colgroup>
        <thead>
          <tr>
            <td class="lab head" />
            <th v-for="(p, i) in products" :key="p.code" scope="col" class="head">
              <span class="hname"><i class="dot" :style="{ background: cmpVar(colorIdx[i] ?? i) }" /><b>{{ p.short || p.name }}</b></span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.label">
            <th scope="row" class="lab">{{ r.label }}</th>
            <td v-for="(c, i) in r.cells" :key="i" :style="c.style">
              {{ c.text }}<span v-if="c.sub" class="sub">{{ c.sub }}</span>
            </td>
          </tr>
          <tr class="foot">
            <td class="lab" />
            <td v-for="p in products" :key="p.code">
              <button type="button" class="more" :aria-label="`查看${p.name || p.short}详情`" @click="openDetail(p.code, $event)">查看详情 ›</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <van-popup :show="detailOpen" position="bottom" round class="sheet-pop" :style="{ maxHeight: '86%' }" teleport="body"
               aria-label="产品详情" @update:show="(v) => { if (!v) closeDetail() }" @closed="onClosed">
      <div class="detail-wrap">
        <WealthProductSheet v-if="detail" :key="detail" :code="detail" />
      </div>
      <button ref="closeBtn" type="button" class="detail-x" aria-label="关闭产品详情" @click="closeDetail">
        <van-icon name="cross" />
      </button>
    </van-popup>
  </section>
</template>

<style scoped>
.info { border-radius: var(--radius-lg); background: var(--surface); overflow: hidden; box-shadow: var(--shadow-card); }
.hd {
  display: flex; align-items: center; justify-content: space-between; padding: var(--space-3) var(--space-4) var(--space-1);
  background: linear-gradient(180deg, #fff5f6 0px, var(--surface) 100%);
}
h2 { margin: 0; font-size: var(--fs-title); line-height: 22px; font-weight: 600; color: var(--ink); }
.sw {
  height: 36px; border: 0; background: transparent; padding: 0; display: inline-flex; align-items: center; gap: var(--space-2);
  font: inherit; font-size: var(--fs-sm); color: var(--ink-2); cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.sw:focus-visible, .more:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; border-radius: var(--radius-xs); }
.track { width: 36px; height: 20px; border-radius: var(--radius-pill); position: relative; display: inline-block; background: #e6e9ef; transition: background .15s; }
.track.on { background: var(--brand); }
.knob {
  position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; border-radius: 50%; background: var(--surface);
  box-shadow: 0 1px 2px rgba(20, 30, 50, .2); transition: left .15s;
}
.track.on .knob { left: 18px; }

.scroller { overflow-x: auto; padding: 0 var(--space-4) var(--space-2); overscroll-behavior-x: contain; }
table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; }
th, td {
  padding: var(--space-3) var(--space-2) var(--space-3) 0; font-size: var(--fs-sm); line-height: 20px; color: var(--ink);
  text-align: left; vertical-align: top; font-weight: 400; border-bottom: 1px solid #f3f4f7;
  min-width: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums;
}
.lab { color: var(--muted); }
.head { padding: 10px var(--space-2) 10px 0; border-bottom-color: #eceef2; }
.hname { display: flex; align-items: center; gap: 6px; min-width: 0; }
.hname b { min-width: 0; font-size: var(--fs-sm); line-height: 20px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dot { flex: none; width: 6px; height: 6px; border-radius: 50%; }
.sub { display: block; font-size: var(--fs-xs); line-height: 16px; margin-top: 2px; color: var(--muted); font-weight: 400; }
.foot td { padding: var(--space-1) var(--space-2) 0 0; border-bottom: 0; }
.more {
  height: 36px; padding: 0; border: 0; background: transparent; font: inherit; font-size: var(--fs-sm); font-weight: 500;
  color: var(--brand); cursor: pointer; white-space: nowrap; -webkit-tap-highlight-color: transparent;
}
/* 4 款：首列吸附左侧；左侧阴影把滚动容器的 16 内边距一起盖住，滚过去的内容不会从首列左边露出来 */
.wide .lab { position: sticky; left: 0; z-index: 1; background: var(--surface); box-shadow: -16px 0 0 var(--surface); }

/* 产品详情弹层：保持 .sheet-pop > .sheet-frame 的弹性布局；对比页不能申购，隐藏风险揭示之后、页脚 .meta 之前的申购区 */
.detail-wrap { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; }
.detail-wrap :deep(.disclosure ~ :not(.meta)) { display: none; }
/* 关闭按钮：图标位置、大小、颜色和 Vant closeable 的一致（右上 16、22px、gray-5），点按区域扩到 44×44 */
.detail-x {
  position: absolute; top: 5px; right: 5px; z-index: 1; width: 44px; height: 44px; padding: 0; border: 0; background: transparent;
  display: grid; place-items: center; font-size: var(--van-popup-close-icon-size, 22px); color: var(--van-popup-close-icon-color, #c8c9cc);
  cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.detail-x:focus-visible { outline: 2px solid var(--brand); outline-offset: -4px; border-radius: var(--radius-sm); }
</style>
