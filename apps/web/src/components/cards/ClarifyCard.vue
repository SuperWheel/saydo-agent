<script setup>
// 澄清卡（所有场景共用，设计稿 Clarify.dc.html）：卡头写问题；候选一行一个（主文字 + 可选说明 + 右箭头）。
// 后端带 missing:[{field,label,presets[]}] 时一次只问第一项：预设项一行一个，最下面一行输入框 + 发送，
// 选预设或发送自填内容都按原话发回对话（say，同一 session_id）。没有 missing 时沿用 options（select，带 selection）。
// 选好后卡片收起：选中行品牌红加勾、其他行变淡，底部写「你选了 X」「已发送」。选择记在卡片对象上，重新挂载后保持。
import { computed, ref } from 'vue'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['select', 'say'])

if (!props.card._clarify) props.card._clarify = { picked: '', key: '' }
const st = props.card._clarify

const slot = computed(() => (Array.isArray(props.card.missing) ? props.card.missing[0] : null) || null)
const TIME_FIELDS = ['deliver_before', 'arrive_before', 'time']
const isTime = computed(() => !!slot.value && (TIME_FIELDS.includes(slot.value.field) || /时间|几点/.test(slot.value.label || '')))

// 卡头：一次只问一项，写成这一项的问题；后端给了 question 就用后端的
const QUESTIONS = {
  gift: '想准备什么礼物？',
  category: '想买哪类商品？',
  from_place: '从哪里出发？',
  destination: '要去哪里？',
}
const heading = computed(() => {
  const s = slot.value
  if (!s) return props.card.question
  if (s.question) return s.question
  if (QUESTIONS[s.field]) return QUESTIONS[s.field]
  if (isTime.value) return `${s.label}是几点？`
  if (s.field === 'budget' || /预算|金额/.test(s.label || '')) return `${s.label}是多少？`
  if (s.field === 'date' || /日期/.test(s.label || '')) return `${s.label}是哪天？`
  return `${s.label}是什么？`
})

// 行：预设（字符串或 {label, detail, value}）或后端 options
const rows = computed(() => {
  if (slot.value) {
    return (slot.value.presets || []).map((p, i) => (typeof p === 'string'
      ? { key: `p${i}`, label: p, value: p }
      : { key: `p${i}`, label: p.label, detail: p.detail, value: p.value ?? p.label }))
  }
  return (props.card.options || []).map((o, i) => ({ key: `o${i}`, label: o.label, detail: o.detail, option: o }))
})

const text = ref('')
const err = ref('')
const filled = computed(() => !!text.value.trim())

function choose(r) {
  if (st.picked) return
  st.picked = r.label
  st.key = r.key
  if (r.option) emit('select', r.option)
  else emit('say', r.value)
}

function sendText() {
  const t = text.value.trim()
  if (!t || st.picked) return
  if (isTime.value && !/\d/.test(t)) {
    const eg = (slot.value.presets || []).find((p) => typeof p === 'string' && /\d{1,2}:\d{2}/.test(p)) || '15:30'
    err.value = `请输入具体时间，例如 ${eg}。`
    return
  }
  err.value = ''
  st.picked = t
  st.key = ''
  emit('say', t)
}
function onInput() { err.value = '' }
</script>

<template>
  <div class="card clarify" :class="{ picked: !!st.picked }" data-testid="clarify-card">
    <div class="card-title"><span>{{ heading }}</span></div>
    <button v-for="(r, i) in rows" :key="r.key" type="button" class="op"
            :class="{ on: st.picked && st.key === r.key, dim: st.picked && st.key !== r.key, last: !slot && i === rows.length - 1 }"
            :disabled="!!st.picked" :aria-pressed="st.picked ? st.key === r.key : undefined" data-testid="clarify-option"
            @click="choose(r)">
      <span class="tx"><b>{{ r.label }}</b><span v-if="r.detail">{{ r.detail }}</span></span>
      <svg v-if="st.picked && st.key === r.key" class="ar ok" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        <path d="M3.5 8.2l2.8 2.8 6-6.2" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <svg v-else-if="!st.picked" class="ar" width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
        <path d="M5 3l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </button>
    <template v-if="slot && !st.picked">
      <form class="oth" @submit.prevent="sendText">
        <input v-model="text" class="inp" :class="{ fill: filled && !err, err: !!err }" type="text" maxlength="60"
               :placeholder="`输入${slot.label}`" :aria-label="`输入${slot.label}`" :aria-invalid="!!err"
               data-testid="clarify-input" @input="onInput">
        <button type="submit" class="send" :disabled="!filled" data-testid="clarify-send">发送</button>
      </form>
      <div v-if="err" class="errt" role="alert" data-testid="clarify-error">{{ err }}</div>
    </template>
    <div v-if="st.picked" class="done" role="status" data-testid="clarify-done">
      <span>你选了 <b>{{ st.picked }}</b></span><span>已发送</span>
    </div>
  </div>
</template>

<style scoped>
.card.clarify > .card-title:first-child { margin-bottom: var(--space-1); }
.op {
  display: flex; align-items: center; gap: var(--space-2); width: 100%; padding: var(--space-3) 0;
  border: 0; border-bottom: 1px solid var(--line-soft); background: none; text-align: left;
  font: inherit; color: var(--ink); cursor: pointer;
}
.op.last { border-bottom: 0; }
.op:disabled { cursor: default; }
.op .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.op .tx b { font-size: var(--fs-body); line-height: 21px; font-weight: 400; }
.op .tx span { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.op .ar { flex: none; color: var(--faint); }
.op .ar.ok { color: var(--brand); }
.op.on .tx b { color: var(--brand); font-weight: 600; }
.op.dim { opacity: 0.45; }
.oth { display: flex; align-items: center; gap: var(--space-2); padding-top: var(--space-4); margin: 0; }
.inp {
  flex: 1; min-width: 0; height: 40px; padding: 0 var(--space-3); border-radius: var(--radius-sm);
  border: 1px solid transparent; background: var(--surface-2); font: inherit; font-size: var(--fs-body); color: var(--ink); outline: none;
}
.inp::placeholder { color: var(--faint); }
.inp.fill { border-color: var(--brand); background: var(--surface); }
.inp.err { border-color: var(--red); background: var(--surface); }
.send {
  flex: none; height: 40px; min-width: 64px; border: 0; border-radius: var(--radius-sm); background: var(--brand);
  color: var(--on-brand); font: inherit; font-size: var(--fs-body); font-weight: 600; cursor: pointer;
}
.send:disabled { opacity: 0.4; cursor: default; }
.errt { font-size: var(--fs-xs); line-height: 18px; color: var(--red-ink); margin-top: var(--space-2); }
.done {
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-2);
  margin-top: var(--space-4); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm);
  background: var(--surface-2); font-size: var(--fs-sm); line-height: 20px; color: var(--muted);
}
.done b { color: var(--ink); font-weight: 600; }
</style>
