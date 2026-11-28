<script setup>
// 高铁和航班（D15 options[]）。金额、到会场时间、能否按时到都来自服务端，这里只排版和排序。
// 卡里只放排序后的前 4 班，更多的到「全部行程」页看。
import { computed } from 'vue'
import TripOptionRow, { noMapOf, sortByArrival } from './TripOptionRow.vue'

const LIMIT = 4
const props = defineProps({
  options: { type: Array, default: () => [] },
  mapAvailable: { type: Boolean, default: true },
  arriveBy: { type: String, default: '' },
})
const emit = defineEmits(['pick', 'more'])

const noMap = computed(() => noMapOf(props.options, props.mapAvailable))
const sorted = computed(() => sortByArrival(props.options, noMap.value))
const shown = computed(() => sorted.value.slice(0, LIMIT))
const more = computed(() => sorted.value.length > LIMIT)
const title = computed(() => {
  const modes = new Set(props.options.map((o) => o.mode))
  const name = modes.size === 1 && modes.has('rail') ? '高铁' : modes.size === 1 && modes.has('air') ? '航班' : '高铁和航班'
  return more.value ? `${name} · 前 ${LIMIT} 班` : name
})
</script>

<template>
  <div class="sec" data-testid="trip-options">
    <div class="sec-t"><b>{{ title }}</b><span>{{ noMap ? '按到站时间排序' : '按到会场时间排序' }}</span></div>
    <div v-if="noMap" class="co plain nomap" data-testid="trip-nomap">
      <!-- 合并 5 号包后换成 <McpGapNote module="map" />，文案不变 -->
      地图未连接，无法估算接驳耗时和费用。下面只比较班次和票价，不判断能否按时到会场。
    </div>
    <TripOptionRow v-for="o in shown" :key="o.offer_ref" :option="o" :no-map="noMap" :arrive-by="arriveBy" @pick="emit('pick', o)" />
    <button v-if="more" type="button" class="more" data-testid="trip-options-more" @click="emit('more')">
      查看全部 <b>{{ sorted.length }}</b> 个行程<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M5 3l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>
  </div>
</template>

<style scoped>
.nomap { margin-bottom: var(--space-2); }
.more { display: flex; align-items: center; justify-content: center; gap: var(--space-1); width: 100%; height: 44px; margin-top: var(--space-2);
  border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--brand);
  font: inherit; font-size: var(--fs-body); font-weight: 500; cursor: pointer; }
.more b { font-weight: 600; font-variant-numeric: tabular-nums; }
</style>
