<script setup>
// 付款来源单选（规范 §6.4 第 4 条，H05）：v-model 是 source_ref，默认 default_ref。
// 不可选（eligible:false）的来源整行变淡、单选禁用，原因写在下一行并挂到 aria-describedby。
// 只在 default_ref 指向可用的借记卡时自动选中；否则留空，等用户主动选（不替用户选心愿罐）。
// keep=true（外层有未决提议，重试要原样复用当时的来源）时，读到的结果不改所选来源，哪怕它此刻被标为不可选。
// 读到来源后 emit('loaded', sources, 原始响应)，外层用它拿来源名和 requires_source；外层可调 reload() 重新读。
import { onMounted, ref, watch } from 'vue'
import { fundingSources } from '../../sceneApi'
import { fen } from '../../sceneLabels'

const props = defineProps({
  operation: { type: String, required: true },
  refId: { type: String, required: true },
  modelValue: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  keep: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'loaded'])

const uid = `fund-${Math.random().toString(36).slice(2, 8)}`
const state = ref('loading') // loading | ready | error
const sources = ref([])
let seq = 0

async function load() {
  const my = ++seq
  state.value = 'loading'
  try {
    const r = await fundingSources(props.operation, props.refId)
    if (my !== seq) return
    sources.value = r.sources || []
    const ok = (ref) => sources.value.some((s) => s.source_ref === ref && s.eligible !== false)
    if (!props.keep && !ok(props.modelValue)) {
      const def = sources.value.find((s) => s.source_ref === r.default_ref)
      emit('update:modelValue', def && def.type === 'debit' && def.eligible !== false ? def.source_ref : '')
    }
    state.value = 'ready'
    emit('loaded', sources.value, r)
  } catch {
    if (my === seq) state.value = 'error'
  }
}
onMounted(load)
watch(() => [props.operation, props.refId], load)
defineExpose({ reload: load }) // H06 报付款来源不可用时，外层让它重新读一次

const pick = (s) => { if (!props.disabled && s.eligible !== false) emit('update:modelValue', s.source_ref) }
</script>

<template>
  <div class="funding" data-testid="funding-picker">
    <div v-if="state === 'loading'" class="box" aria-busy="true" aria-label="正在读取付款来源"><div class="skel" /><div class="skel" /></div>
    <p v-else-if="state === 'error'" class="err" role="alert">
      付款来源读取失败。<button type="button" class="link" @click="load">重试</button>
    </p>
    <p v-else-if="!sources.length" class="empty">没有可用的付款来源。</p>
    <fieldset v-else class="box" :disabled="disabled">
      <legend class="sr-only">付款来源</legend>
      <label v-for="s in sources" :key="s.source_ref" class="opt"
             :class="{ off: s.eligible === false, on: modelValue === s.source_ref }">
        <input type="radio" :name="uid" :value="s.source_ref" :checked="modelValue === s.source_ref"
               :disabled="s.eligible === false" :aria-describedby="`${uid}-${s.source_ref}`" @change="pick(s)">
        <span class="tx">
          <span class="lbl">{{ s.masked_label }}</span>
          <span :id="`${uid}-${s.source_ref}`" class="sub">
            {{ s.eligible === false ? (s.reason || '这一单不能使用') : `可用 ${fen(s.available_fen)}` }}
          </span>
        </span>
      </label>
    </fieldset>
  </div>
</template>

<style scoped>
.box { margin: 0; padding: 0; border: 0; min-width: 0; border-radius: var(--radius-md); background: var(--surface-2); overflow: hidden; }
.opt {
  display: flex; align-items: center; gap: 10px; min-height: 52px; padding: 6px var(--space-3); box-sizing: border-box;
  color: var(--ink); cursor: pointer; box-shadow: inset 0 -1px 0 var(--line);
}
.opt:last-child { box-shadow: none; }
.opt input { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--brand); }
.tx { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.lbl { font-size: var(--fs-body); line-height: 21px; }
.on .lbl { font-weight: 600; }
.sub { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); font-variant-numeric: tabular-nums; }
.opt.off { cursor: default; }
.opt.off .lbl { color: var(--faint); }
fieldset:disabled .opt { cursor: default; }
.skel { height: 52px; margin: 0 var(--space-3); box-shadow: inset 0 -1px 0 var(--line); }
.err, .empty { margin: 0; font-size: var(--fs-sm); line-height: 20px; }
.err { color: var(--red-ink); }
.empty { color: var(--muted); }
.link { padding: 0; border: 0; background: none; font: inherit; color: var(--brand); cursor: pointer; }
</style>
