<script setup>
// 修改／新建规则表单（REQ-0007 7.3，设计规范 §6.6）。新建调 D11（request_id 点保存时生成一次，失败重试复用），
// 修改调 D12（expected_version + trigger）。D12 不收 scope_refs，所以修改时「查哪些户」「哪块表」只读。
// request_id 只在载荷完全不变的重试时复用；阈值按原始输入校验，修改时没动阈值就原样回传原来的 threshold_fen。
import { computed, ref, watch } from 'vue'
import { showToast } from 'vant'
import { isDisconnected, newRequestId, utilityApi } from '../../../scenes/utilityApi'
import { splitLabel } from '../../../scenes/utilityFormat'

const props = defineProps({
  open: { type: Boolean, default: false },
  kind: { type: String, required: true }, // monthly | low_balance
  rule: { type: Object, default: null }, // 有就是修改
  accounts: { type: Array, default: () => [] }, // D06
})
const emit = defineEmits(['saved', 'conflict', 'disconnected'])

const DAYS = Array.from({ length: 28 }, (_, i) => i + 1)
const postpaid = computed(() => props.accounts.filter((a) => a.billing_type === 'postpaid'))
const meters = computed(() => props.accounts.filter((a) => a.billing_type === 'prepaid' && a.meter_ref))
const editing = computed(() => !!props.rule)
const title = computed(() => `${editing.value ? '修改' : '设置'}${props.kind === 'monthly' ? '定时查账' : '低余额提醒'}`)

const day = ref(5)
const scope = ref([])
const threshold = ref('') // 原始输入，单位元
let thresholdInit = '' // 打开时填进去的值；没改就回传原来的分
const meterRef = ref('')
const time = ref(['08', '00'])
const saving = ref(false)
let requestId = null
let requestBody = '' // requestId 对应的载荷

watch(() => props.open, (v) => {
  if (!v) return
  const t = props.rule?.trigger || {}
  requestId = null
  requestBody = ''
  day.value = t.day || 5
  scope.value = props.rule ? [...(props.rule.scope_refs || [])] : postpaid.value.map((a) => a.household_ref)
  threshold.value = t.threshold_fen ? String(t.threshold_fen / 100) : ''
  thresholdInit = threshold.value
  const r = props.rule?.scope_refs?.[0]
  meterRef.value = (r && (meters.value.find((a) => a.meter_ref === r || a.household_ref === r)?.meter_ref || r)) || meters.value[0]?.meter_ref || ''
  time.value = t.scan_time ? t.scan_time.split(':') : ['08', '00']
}, { immediate: true })

const keptThreshold = computed(() => editing.value && threshold.value === thresholdInit && !!thresholdInit)
const thresholdOk = computed(() => keptThreshold.value || /^[1-9]\d*$/.test(threshold.value))
const thresholdBad = computed(() => threshold.value !== '' && !thresholdOk.value)
const valid = computed(() => (props.kind === 'monthly'
  ? day.value >= 1 && day.value <= 28 && scope.value.length > 0
  : thresholdOk.value && !!meterRef.value))

function trigger() {
  if (props.kind === 'monthly') return { type: 'monthly', day: day.value }
  const threshold_fen = keptThreshold.value ? props.rule.trigger.threshold_fen : Number(threshold.value) * 100
  return { type: 'low_balance', threshold_fen, scan_time: time.value.join(':') }
}

async function save() {
  if (!valid.value || saving.value) return
  saving.value = true
  const trig = trigger()
  try {
    if (editing.value) {
      const r = await utilityApi.updateRule(props.rule.rule_id, { expected_version: props.rule.version, trigger: trig })
      emit('saved', { ...props.rule, trigger: trig, ...r })
    } else {
      const scope_refs = props.kind === 'monthly' ? [...scope.value] : [meterRef.value]
      const body = JSON.stringify({ scope_refs, trigger: trig })
      if (!requestId || body !== requestBody) { requestId = newRequestId(); requestBody = body }
      const r = await utilityApi.createRule({ scope_refs, trigger: trig, request_id: requestId })
      requestId = null
      requestBody = ''
      emit('saved', { scope_refs, trigger: trig, state: 'active', ...r }, true)
    }
  } catch (e) {
    if (isDisconnected(e)) emit('disconnected')
    else if (e.status === 409 && e.code === 'RULE_VERSION_CHANGED') emit('conflict')
    else showToast(e.message)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="sheet-frame" data-testid="utility-rule-form">
    <div class="sheet-head"><div class="sheet-title">{{ title }}</div></div>
    <div class="sheet-body">
      <template v-if="kind === 'monthly'">
        <div class="sec">每月几号查账</div>
        <div class="days" role="radiogroup" aria-label="每月几号查账">
          <button v-for="d in DAYS" :key="d" type="button" class="pill" role="radio" :aria-checked="day === d"
                  :aria-label="`${d} 号`" :class="{ on: day === d }" @click="day = d">{{ d }}</button>
        </div>
        <div class="sec">查哪些户</div>
        <van-checkbox-group v-model="scope" :disabled="editing" class="opts">
          <van-checkbox v-for="a in postpaid" :key="a.household_ref" :name="a.household_ref" shape="square"
                        checked-color="var(--brand)">{{ a.masked_label }}</van-checkbox>
        </van-checkbox-group>
      </template>
      <template v-else>
        <div class="sec">余额低于</div>
        <div class="money-in">
          <input v-model.trim="threshold" type="text" inputmode="numeric" maxlength="8" placeholder="整数"
                 aria-label="余额低于多少元" :aria-invalid="thresholdBad" />
          <span>元</span>
        </div>
        <div v-if="thresholdBad" class="bad" role="alert">请输入整数金额</div>
        <div class="sec">哪块表</div>
        <van-radio-group v-model="meterRef" :disabled="editing" class="opts">
          <van-radio v-for="a in meters" :key="a.meter_ref" :name="a.meter_ref">
            电表 {{ a.meter_ref }} · {{ splitLabel(a.masked_label).no }}
          </van-radio>
        </van-radio-group>
        <div class="sec">每天几点检查</div>
        <van-time-picker v-model="time" :show-toolbar="false" :visible-option-num="3" :option-height="36" class="picker" />
      </template>
    </div>
    <div class="sheet-foot">
      <div class="cap">保存后只查账和提醒，不会自动扣款。</div>
      <van-button block type="danger" :loading="saving" :disabled="!valid" data-testid="rule-save" @click="save">保存</van-button>
    </div>
  </div>
</template>

<style scoped>
.sec { font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); margin: var(--space-4) 0 var(--space-2); }
.sec:first-child { margin-top: var(--space-2); }
.days { display: grid; grid-template-columns: repeat(7, 1fr); gap: var(--space-2); }
.pill { height: 36px; border: 0; border-radius: var(--radius-pill); background: var(--surface-2); color: var(--ink);
  font: inherit; font-size: var(--fs-body); font-variant-numeric: tabular-nums; cursor: pointer; padding: 0; }
.pill.on { background: var(--brand); color: var(--on-brand); font-weight: 600; }
.opts { display: flex; flex-direction: column; gap: var(--space-3); font-size: var(--fs-body); }
.money-in { display: flex; align-items: center; gap: var(--space-2); height: 44px; padding: 0 var(--space-3);
  border: 1px solid var(--line); border-radius: var(--radius-sm); font-size: var(--fs-body); }
.money-in input { flex: 1; min-width: 0; border: 0; outline: 0; font: inherit; font-variant-numeric: tabular-nums; background: transparent; color: var(--ink); }
.money-in span { color: var(--muted); }
.bad { font-size: var(--fs-xs); line-height: 18px; color: var(--red-ink); margin-top: var(--space-1); }
.picker { --van-picker-background: transparent; }
.cap { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-bottom: var(--space-2); text-align: center; }
</style>
