<script setup>
// 修改出差条件（D14）：带 expected_version 和变化的字段；版本冲突时提示并重读。
import { computed, ref, watch } from 'vue'
import { showToast } from 'vant'
import { patchTrip } from '../../../scenes/travelApi'
import { arriveIso, hm } from '../../../scenes/travelCheckout'
import './trip.css'

const props = defineProps({
  show: { type: Boolean, default: false },
  tripId: { type: String, required: true },
  trip: { type: Object, default: null },
  offline: { type: Boolean, default: false },
})
const emit = defineEmits(['update:show', 'saved', 'conflict'])

const form = ref({})
const busy = ref(false)
// 打开时拍快照：版本和原值都以打开那一刻为准。期间行程被别处改了，也只提交你在表单里改过的字段，
// 带打开时的 expected_version，由服务端判冲突，不会用旧值覆盖别人刚改的字段
const snap = ref({ version: 0, values: {} })
let opening = 0 // 每次打开记一个序号：提交后关掉重开再改，旧提交的结果不关新表单、不把新表单的值当成已保存
const valuesOf = (c = {}) => ({
  from_place: c.from_place || '', destination: c.destination || '', date: String(c.date || '').slice(0, 10),
  arrive_by: hm(c.arrive_by), budget: c.budget_fen != null ? String(c.budget_fen / 100) : '',
})
watch(() => props.show, (v) => {
  if (!v) return
  opening += 1
  const c = props.trip?.constraints || {}
  snap.value = { version: props.trip?.version, values: valuesOf(c) }
  form.value = { ...snap.value.values }
})

// 预算按元填，最多两位小数，换成整数分；不合法就不能提交，不静默截断
const BUDGET = /^\d+(\.\d{1,2})?$/
const budgetOk = computed(() => BUDGET.test(String(form.value.budget ?? '').trim()) && Number(form.value.budget) > 0)
const toFen = (yuanText) => Math.round(Number(yuanText) * 100)

// 只提交相对快照变化了的字段。截止时间是含日期的完整时间，改日期或改时分都重发 arrive_by
const changes = computed(() => {
  const out = {}
  const f = form.value
  const i = snap.value.values
  if (f.from_place !== i.from_place) out.from_place = f.from_place.trim()
  if (f.destination !== i.destination) out.destination = f.destination.trim()
  if (f.date !== i.date) out.date = f.date
  if (f.arrive_by !== i.arrive_by || f.date !== i.date) out.arrive_by = arriveIso(f.date || i.date, f.arrive_by)
  if (budgetOk.value && toFen(f.budget) !== toFen(i.budget)) out.budget_fen = toFen(f.budget)
  return out
})
const valid = computed(() => {
  const f = form.value
  return !!(f.from_place && f.destination && f.date && f.arrive_by && budgetOk.value)
})

async function submit() {
  if (busy.value || !valid.value || props.offline) return
  if (!Object.keys(changes.value).length) { emit('update:show', false); return }
  busy.value = true
  const mine = opening
  const sent = { ...changes.value } // 提交时拍下发出去的字段
  try {
    await patchTrip(props.tripId, { expected_version: snap.value.version, ...sent })
    if (mine === opening) emit('update:show', false)
    emit('saved', sent) // 行程已改：无论表单是否重开过，都按服务端重读
  } catch (e) {
    if (e.status === 409) {
      showToast(e.code === 'trip_version_changed' && e.message && !/^请求失败/.test(e.message) ? e.message : '行程已在别处更新，已为你刷新')
      if (mine === opening) emit('update:show', false)
      emit('conflict')
    } else {
      showToast(e.message)
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <van-popup :show="show" position="bottom" round closeable class="sheet-pop trip-ui" teleport="body" :style="{ maxHeight: '80%' }"
             @update:show="emit('update:show', $event)">
    <div class="sheet-frame" data-testid="trip-edit-sheet">
      <div class="sheet-head">
        <div class="sheet-title">修改出差条件</div>
        <div class="sheet-sub">改完会按新条件重新比较高铁和航班</div>
      </div>
      <div class="sheet-body">
        <div class="list fields">
          <van-field v-model="form.from_place" label="出发地" :label-width="84" />
          <van-field v-model="form.destination" label="目的地" :label-width="84" />
          <van-field v-model="form.date" type="date" label="出发日期" :label-width="84" />
          <van-field v-model="form.arrive_by" type="time" label="到会场截止" :label-width="84" />
          <van-field v-model="form.budget" type="number" label="预算" :label-width="84"
                     :error-message="form.budget && !budgetOk ? '预算填金额（元），最多两位小数' : ''">
            <template #extra><span class="unit">元</span></template>
          </van-field>
        </div>
        <div class="cap note">已出票的车票不受影响；没有付款的报价会按新条件重新查询。</div>
      </div>
      <div class="sheet-foot">
        <van-button type="danger" block :loading="busy" :disabled="!valid || offline" @click="submit">按新条件重新比较</van-button>
      </div>
    </div>
  </van-popup>
</template>

<style scoped>
.fields { margin-top: var(--space-2); }
.fields :deep(.van-field__label) { color: var(--muted); }
.unit { color: var(--muted); font-size: var(--fs-body); }
.note { margin-top: var(--space-3); }
</style>
