<script setup>
// 「修改截止和预算」弹层（设计规范 §6.3）：日历可用时改会议时间、提前收餐、预算；日历不可用时只填收餐截止和预算。
import { computed, ref, watch } from 'vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  mode: { type: String, default: 'meeting' }, // meeting：有会议时间；deadline：只填收餐截止
  meeting: { type: String, default: '' }, // HH:mm
  lead: { type: Number, default: 10 },
  deadline: { type: String, default: '' }, // HH:mm
  budgetFen: { type: Number, default: 0 },
})
const emit = defineEmits(['update:show', 'submit'])

const meetingV = ref('')
const leadV = ref(10)
const deadlineV = ref('')
const budgetV = ref('')
watch(() => props.show, (v) => {
  if (!v) return
  meetingV.value = props.meeting
  leadV.value = props.lead
  deadlineV.value = props.deadline
  budgetV.value = props.budgetFen ? String(props.budgetFen / 100) : ''
}, { immediate: true })

// 预算按换算后的整数分校验：至少 1 元（100 分），最多两位小数
const budgetFen = computed(() => {
  const t = String(budgetV.value ?? '').trim()
  return /^\d+(\.\d{1,2})?$/.test(t) ? Math.round(Number(t) * 100) : null
})
const valid = computed(() => budgetFen.value != null && budgetFen.value >= 100
  && (props.mode === 'meeting' ? /^\d{2}:\d{2}$/.test(meetingV.value) : /^\d{2}:\d{2}$/.test(deadlineV.value)))

function submit() {
  if (!valid.value) return
  const budget_fen = budgetFen.value
  emit('update:show', false)
  emit('submit', props.mode === 'meeting'
    ? { meeting: meetingV.value, lead: leadV.value, budget_fen }
    : { deadline: deadlineV.value, budget_fen })
}
</script>

<template>
  <van-popup :show="show" position="bottom" round closeable class="sheet-pop" teleport="body" :style="{ maxHeight: '80%' }"
             @update:show="emit('update:show', $event)">
    <div class="sheet-frame" data-testid="constraint-sheet" role="dialog" aria-label="修改截止和预算">
      <div class="sheet-head"><div class="sheet-title center">修改截止和预算</div></div>
      <div class="sheet-body">
        <template v-if="mode === 'meeting'">
          <label class="fld"><span class="k">会议时间</span>
            <input v-model="meetingV" type="time" class="v" aria-label="会议时间" data-testid="meeting-input"></label>
          <div class="fld"><span class="k">提前收餐（分钟）</span>
            <span class="stepper">
              <button type="button" :disabled="leadV <= 0" aria-label="少提前 5 分钟" @click="leadV -= 5">−</button>
              <b data-testid="lead-value">{{ leadV }}</b>
              <button type="button" :disabled="leadV >= 60" aria-label="多提前 5 分钟" @click="leadV += 5">+</button>
            </span>
          </div>
        </template>
        <label v-else class="fld"><span class="k">收餐截止</span>
          <input v-model="deadlineV" type="time" class="v" aria-label="收餐截止" data-testid="deadline-input"></label>
        <label class="fld"><span class="k">预算（含配送费）</span>
          <span class="v">¥<input v-model="budgetV" type="number" inputmode="numeric" min="1" class="money-in" aria-label="预算（元）"
                                 data-testid="budget-input"></span></label>
        <van-button type="danger" block class="b38 go" :disabled="!valid" @click="submit">按新条件重新推荐</van-button>
      </div>
    </div>
  </van-popup>
</template>

<style scoped src="./scene.css"></style>
<style scoped>
.center { text-align: center; padding-left: 32px; }
.fld { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3) 0;
  border-bottom: 1px solid var(--line-soft); font-size: var(--fs-body); line-height: 21px; }
.fld .k { color: var(--muted); }
.fld .v { font: inherit; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--ink); border: 0; background: none;
  text-align: right; display: inline-flex; align-items: center; gap: 2px; }
.money-in { width: 64px; font: inherit; font-weight: 600; font-variant-numeric: tabular-nums; border: 0; background: none;
  text-align: right; color: var(--ink); }
.stepper { background: var(--surface-2); }
.stepper button { background: var(--surface-2); }
.go { margin-top: var(--space-4); }
</style>
