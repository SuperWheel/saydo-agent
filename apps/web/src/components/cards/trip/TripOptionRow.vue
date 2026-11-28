<script>
// 地图不可用（map_available=false 或候选都没有 door_arrival）时只比较班次和票价，不出结论
export const noMapOf = (options, mapAvailable) => !mapAvailable || options.every((o) => !o.door_arrival)
// 先可选再不可选，同组按到会场时间；地图不可用时按到站时间
export function sortByArrival(options, noMap) {
  const list = [...options]
  if (noMap) return list.sort((a, b) => String(a.arrive_at).localeCompare(String(b.arrive_at)))
  return list.sort((a, b) => (Number(b.eligible) - Number(a.eligible))
    || String(a.door_arrival || a.arrive_at).localeCompare(String(b.door_arrival || b.arrive_at)))
}
</script>

<script setup>
// 一班高铁或航班（D15 options[] 的一项）：行程卡和全部行程页共用。金额、到会场时间、能否按时到都来自服务端，这里只排版。
import { MODE_LABEL } from '../../../scenes/travelLabels'
import { hm, mdhm, yuan } from '../../../scenes/travelCheckout'

const props = defineProps({
  option: { type: Object, required: true },
  noMap: { type: Boolean, default: false },
  arriveBy: { type: String, default: '' },
})
const emit = defineEmits(['pick'])

const from = (o) => o.from_label || ''
const to = (o) => o.to_label || ''
const door = (o) => !props.noMap && o.door_arrival
function saleText(o) {
  if (o.sale_state === 'not_on_sale') return `${mdhm(o.sale_at)} 开售`
  if (o.sale_state === 'sold_out') return `已售罄${o.wait_supported ? ' · 可候补' : ''}`
  if (o.sale_state === 'available') return '有票'
  if (o.sale_state === 'departed') return '已出发'
  return o.sale_state || ''
}
const transfer = (o) => (o.transfer_fen != null && o.transfer_minutes != null
  ? `${yuan(o.transfer_fen)} · ${o.transfer_minutes} 分钟`
  : o.transfer_fen != null ? yuan(o.transfer_fen) : '未知')
// 地图未连接时后端仍按票价判预算（eligible=false 且写明超预算），这种班次也不能选
const showPick = (o) => o.sale_state !== 'departed' && o.eligible !== false
const pickText = (o) => (o.sale_state === 'not_on_sale' && !o.presale ? '设开售提醒 ›' : '选这班 ›')
function aria(o) {
  const head = `${MODE_LABEL[o.mode] || ''} ${o.service_no}，${hm(o.depart_at)} ${from(o)}到 ${hm(o.arrive_at)} ${to(o)}`
  if (!door(o)) return `${head}，票价 ${o.base_fen / 100} 元，${saleText(o)}`
  const verdict = o.eligible ? `${props.arriveBy} 前到` : o.reason || ''
  return `${head}，预计 ${(o.estimated_total_fen ?? o.base_fen) / 100} 元，${verdict}，${saleText(o)}`
}
</script>

<template>
  <button type="button" class="opt" data-testid="trip-option" :aria-label="aria(option)" @click="emit('pick', option)">
    <span class="l1">
      <span class="mode">{{ MODE_LABEL[option.mode] || option.mode }}</span><span class="no">{{ option.service_no }}</span><span class="sp" />
      <span class="total">{{ door(option) && option.estimated_total_fen != null ? `预计 ${yuan(option.estimated_total_fen)}` : `票价 ${yuan(option.base_fen)}` }}</span>
    </span>
    <span class="l2">{{ hm(option.depart_at) }} {{ from(option) }} → {{ hm(option.arrive_at) }} {{ to(option) }}</span>
    <span class="metrics">
      <span class="m"><i>票价</i><b>{{ yuan(option.base_fen) }}</b></span>
      <span class="m" :class="{ unk: !door(option) }"><i>接驳</i><b>{{ door(option) ? transfer(option) : '未知' }}</b></span>
      <span v-if="door(option)" class="m"><i>到会场</i><b>{{ hm(option.door_arrival) }}</b></span>
      <span v-else class="m"><i>到站</i><b>{{ hm(option.arrive_at) }}</b></span>
    </span>
    <span class="l4">
      <template v-if="noMap || !door(option)">
        <span v-if="option.eligible === false" class="why">{{ option.reason }}</span>
        <span class="sale">{{ saleText(option) }}</span><span class="sp" /><span v-if="showPick(option)" class="pick">{{ pickText(option) }}</span>
      </template>
      <template v-else-if="option.eligible">
        <span class="bd green">{{ arriveBy }} 前到</span><span class="sale">{{ saleText(option) }}</span><span class="sp" />
        <span v-if="showPick(option)" class="pick">{{ pickText(option) }}</span>
      </template>
      <template v-else>
        <span class="why">{{ option.reason }}</span><span class="sp" /><span class="sale">{{ saleText(option) }}</span>
      </template>
    </span>
  </button>
</template>

<style scoped>
.opt { display: flex; flex-direction: column; gap: 6px; width: 100%; text-align: left; font: inherit; color: inherit; background: var(--surface);
  border: 1px solid var(--line); border-radius: var(--radius-md); padding: var(--space-3); cursor: pointer; transition: border-color .12s, background .12s; }
.opt + .opt { margin-top: var(--space-2); }
.opt:active { border-color: var(--brand); background: var(--brand-soft); }
.opt:active .m { background: var(--surface); }
.l1 { display: flex; align-items: center; gap: 6px; font-size: var(--fs-body); line-height: 21px; }
.mode { flex: none; font-size: var(--fs-2xs); line-height: 16px; padding: 1px 6px; border-radius: var(--radius-xs); background: var(--surface-2); color: var(--muted); }
.no { font-weight: 600; font-variant-numeric: tabular-nums; }
.total { font-weight: 600; font-variant-numeric: tabular-nums; }
.l2 { font-size: var(--fs-body); line-height: 21px; font-variant-numeric: tabular-nums; }
/* 接驳要放「¥12 · 25 分钟」，比票价、到会场长，三格按 0.85 : 1.3 : 0.85 分 */
.metrics { display: grid; grid-template-columns: minmax(0, .85fr) minmax(0, 1.3fr) minmax(0, .85fr); gap: var(--space-2); }
.m { background: var(--surface-2); border-radius: var(--radius-sm); padding: 6px var(--space-2); display: flex; flex-direction: column; }
.m i { font-style: normal; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.m b { font-weight: 400; font-size: var(--fs-body); line-height: 21px; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.m.unk b { color: var(--muted); }
.l4 { display: flex; align-items: center; gap: var(--space-2); min-height: 22px; }
.sale { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.why { font-size: var(--fs-xs); line-height: 18px; color: var(--yellow-ink); }
.pick { font-size: var(--fs-xs); line-height: 18px; color: var(--brand); font-weight: 500; }
</style>
