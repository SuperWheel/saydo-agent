<script setup>
// 全部行程（行程卡「查看全部 N 个行程」打开）：按方式分段、按条件筛选、换排序，都在前端基于已读到的 D15 候选做，不再请求后端。
// 点一班和卡里点班次一样：关掉本页，回到卡片走选票弹层。
import { computed, ref, watch } from 'vue'
import { hm } from '../../../scenes/travelCheckout'
import TripOptionRow, { noMapOf } from './TripOptionRow.vue'
import './trip.css'

const props = defineProps({
  show: { type: Boolean, default: false },
  title: { type: String, default: '' },
  summary: { type: String, default: '' },
  options: { type: Array, default: () => [] },
  mapAvailable: { type: Boolean, default: true },
  arriveBy: { type: String, default: '' },
  mode: { type: String, default: null }, // constraints.mode：rail / air / null
})
const emit = defineEmits(['update:show', 'pick'])

const SEGMENTS = [{ key: 'all', label: '全部' }, { key: 'rail', label: '高铁' }, { key: 'air', label: '航班' }]
const CHIPS = [{ key: 'onTime', label: '按时到会场' }, { key: 'avail', label: '有票' }, { key: 'am', label: '上午出发' }, { key: 'pm', label: '下午出发' }]
const SORTS = [{ key: 'door', name: '到会场最早' }, { key: 'total', name: '总价最低' }, { key: 'depart', name: '出发最早' }]

const seg = ref('all')
const chips = ref({})
const sort = ref('door')
const sortOpen = ref(false)

const count = (key) => (key === 'all' ? props.options.length : props.options.filter((o) => o.mode === key).length)
// 每次打开都按行程的交通方式重新选段，筛选和排序回到默认
watch(() => props.show, (v) => {
  if (!v) return
  const want = props.mode === 'rail' || props.mode === 'air' ? props.mode : 'all'
  seg.value = count(want) ? want : 'all'
  chips.value = {}
  sort.value = 'door'
})

const noMap = computed(() => noMapOf(props.options, props.mapAvailable))
const morning = (o) => hm(o.depart_at) < '12:00'
// 总价：卡上「预计 ¥xxx」那个值（票价加接驳）；地图不可用、没有预计总价时只有票价
const total = (o) => (!noMap.value && o.door_arrival && o.estimated_total_fen != null ? o.estimated_total_fen : o.base_fen)
function match(o, f) {
  if (seg.value !== 'all' && o.mode !== seg.value) return false
  if (f.onTime && o.on_time !== true) return false // 只看能否按时到会场（D15 on_time），不管预算；没有到会场估计的不算
  if (f.avail && o.sale_state !== 'available') return false // 未开售、售罄、已出发都不算有票
  if (!!f.am !== !!f.pm && (f.am ? !morning(o) : morning(o))) return false // 上午、下午都选或都不选等于都要
  return true
}
const list = computed(() => {
  const rows = props.options.filter((o) => match(o, chips.value))
  if (sort.value === 'depart') return rows.sort((a, b) => String(a.depart_at).localeCompare(String(b.depart_at)))
  if (sort.value === 'total') return rows.sort((a, b) => total(a) - total(b))
  // 到会场最早：只按到会场时间排（卡片里才先排可选的）；地图不可用时按到站时间
  const at = (o) => String((!noMap.value && o.door_arrival) || o.arrive_at)
  return rows.sort((a, b) => at(a).localeCompare(at(b)))
})
const sortName = computed(() => SORTS.find((s) => s.key === sort.value).name)
const toggle = (key) => { chips.value = { ...chips.value, [key]: !chips.value[key] } } // 值始终是布尔
const onSort = (a) => { sort.value = a.key; sortOpen.value = false }

// 空态的解释：去掉「按时到会场」后有班次、而且这些班次都到不了会场，就照实说；其他情况只提示换条件
const emptyWhy = computed(() => {
  const f = chips.value
  if (noMap.value || !f.onTime) return '换个条件试试。'
  const rest = props.options.filter((o) => match(o, { ...f, onTime: false }))
  if (!rest.length || !rest.every((o) => o.on_time === false)) return '换个条件试试。'
  const when = !!f.am === !!f.pm ? '' : f.am ? '上午出发的' : '下午出发的'
  const what = seg.value === 'rail' ? '高铁' : seg.value === 'air' ? '航班' : '班次'
  return `${when}${what}都赶不上 ${props.arriveBy} 到会场。`
})

const close = () => emit('update:show', false)
</script>

<template>
  <van-popup :show="show" position="right" class="sheet-pop trip-ui trip-all" teleport="body" :style="{ width: '100%', height: '100%' }"
             @update:show="(v) => emit('update:show', v)">
    <div class="sheet-frame" data-testid="trip-all-sheet">
      <div class="pg">
        <div class="bar">
          <button type="button" class="bk" aria-label="返回对话" @click="close">
            <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M12.5 4l-6 6 6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </button>
          <span class="tt">{{ title }}</span>
        </div>
        <div class="cd">{{ summary }}</div>
        <div class="fl">
          <div class="seg" role="radiogroup" aria-label="交通方式">
            <button v-for="s in SEGMENTS" :key="s.key" type="button" role="radio" :aria-checked="seg === s.key" :class="{ on: seg === s.key }"
                    :disabled="s.key !== 'all' && !count(s.key)" @click="seg = s.key">{{ s.label }} {{ count(s.key) }}</button>
          </div>
          <div class="chips" aria-label="筛选">
            <button v-for="c in CHIPS" :key="c.key" type="button" class="chip" :class="{ on: chips[c.key] }" :aria-pressed="!!chips[c.key]"
                    @click="toggle(c.key)">{{ c.label }}</button>
          </div>
        </div>
      </div>
      <div class="body">
        <template v-if="list.length">
          <div class="lh">
            <span data-testid="trip-all-count">符合条件 <b>{{ list.length }}</b> 班</span>
            <button type="button" class="srt" @click="sortOpen = true">{{ sortName }}<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 4.5l3 3 3-3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" /></svg></button>
          </div>
          <div class="lst">
            <TripOptionRow v-for="o in list" :key="o.offer_ref" :option="o" :no-map="noMap" :arrive-by="arriveBy" @pick="emit('pick', o)" />
          </div>
        </template>
        <div v-else class="empty" data-testid="trip-all-empty">
          <b>没有符合这些条件的行程</b>
          <span>{{ emptyWhy }}</span>
          <button type="button" class="clear" @click="chips = {}">清除筛选</button>
        </div>
      </div>
    </div>
    <van-action-sheet v-model:show="sortOpen" :actions="SORTS" cancel-text="取消" teleport="body" @select="onSort" />
  </van-popup>
</template>

<style scoped>
.trip-all { background: var(--bg); }
/* 全屏页要让出手机状态栏，和 App 顶栏、理财对比页同样用 safe-area-inset-top */
.pg { flex: none; padding-top: env(safe-area-inset-top); background: var(--surface); box-shadow: 0 1px 0 var(--line); position: relative; z-index: 1; }
.bar { height: 48px; display: flex; align-items: center; gap: var(--space-1); padding: 0 var(--space-2); }
.bk { flex: none; width: 40px; height: 40px; display: grid; place-items: center; border: 0; background: none; padding: 0; color: var(--ink); cursor: pointer; }
.tt { min-width: 0; font-size: var(--fs-sheet); line-height: 24px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cd { padding: 0 var(--space-4) var(--space-3); font-size: var(--fs-sm); line-height: 20px; color: var(--muted); font-variant-numeric: tabular-nums; }
.fl { padding: var(--space-3) var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); box-shadow: 0 1px 0 var(--line-soft) inset; }
.seg { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); padding: 2px; border-radius: var(--radius-sm); background: var(--surface-2); }
.seg button { height: 32px; border: 0; border-radius: 6px; background: none; font: inherit; font-size: var(--fs-body); color: var(--ink-2);
  font-variant-numeric: tabular-nums; cursor: pointer; }
.seg button.on { background: var(--surface); color: var(--ink); font-weight: 600; box-shadow: 0 1px 2px rgba(20, 30, 50, .08); }
.seg button:disabled { color: var(--faint); cursor: default; }
.chips { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.chip { flex: none; height: 32px; padding: 0 var(--space-3); border-radius: var(--radius-pill); border: 1px solid var(--line); background: var(--surface);
  font: inherit; font-size: var(--fs-sm); color: var(--ink); display: inline-flex; align-items: center; cursor: pointer; }
.chip.on { border-color: var(--brand); background: var(--brand-soft); color: var(--brand); font-weight: 500; }
.body { flex: 1 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; -webkit-overflow-scrolling: touch; }
.lh { display: flex; align-items: center; justify-content: space-between; padding: var(--space-3) var(--space-4) var(--space-2);
  font-size: var(--fs-sm); line-height: 20px; color: var(--muted); }
.lh b { color: var(--ink); font-weight: 600; font-variant-numeric: tabular-nums; }
.srt { display: inline-flex; align-items: center; gap: var(--space-1); border: 0; background: none; padding: 0; font: inherit; font-size: var(--fs-sm); color: var(--ink); cursor: pointer; }
.lst { padding: 0 var(--space-4) calc(var(--space-6) + env(safe-area-inset-bottom)); }
.empty { margin: 48px var(--space-4) 0; display: flex; flex-direction: column; align-items: center; gap: var(--space-3); text-align: center; }
.empty b { font-size: var(--fs-title); line-height: 22px; font-weight: 600; }
.empty span { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); }
.clear { display: inline-flex; align-items: center; justify-content: center; height: 38px; padding: 0 14px; border-radius: var(--radius-sm);
  border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--fs-body); font-weight: 500; cursor: pointer; }
</style>
