<script setup>
// 定时查账与提醒弹层（REQ-0007 7.3，设计规范 §6.5）：列 D10 规则，暂停／恢复调 D12，修改／新建打开规则表单。
// 规则只查账和提醒，不扣款。版本冲突交给卡片重读 D10，并在顶部写明。
import { computed, ref } from 'vue'
import { showToast } from 'vant'
import { isDisconnected, utilityApi } from '../../../scenes/utilityApi'
import { mmddhm, ruleSub, ruleTitle } from '../../../scenes/utilityFormat'
import UtilityRuleForm from './UtilityRuleForm.vue'

const props = defineProps({
  rules: { type: Array, default: () => [] },
  accounts: { type: Array, default: () => [] },
  notice: { type: String, default: '' },
  error: { type: Boolean, default: false }, // D10 重读失败
  locked: { type: Boolean, default: false }, // 版本冲突后还没重读成功：修改、暂停先不能点
})
const emit = defineEmits(['changed', 'conflict', 'disconnected', 'retry'])

const busy = ref('')
const formOpen = ref(false)
const formKind = ref('monthly')
const formRule = ref(null)
const has = (type) => props.rules.some((r) => r.trigger?.type === type)
const missing = computed(() => ['monthly', 'low_balance'].filter((t) => !has(t)))

function openForm(kind, rule = null) {
  formKind.value = kind
  formRule.value = rule
  formOpen.value = true
}

async function toggle(rule) {
  if (busy.value || props.locked) return
  const state = rule.state === 'paused' ? 'active' : 'paused'
  busy.value = rule.rule_id
  try {
    const r = await utilityApi.updateRule(rule.rule_id, { expected_version: rule.version, state })
    const next = { ...rule, state, ...r }
    emit('changed', next)
    if (state === 'active') showToast(`已恢复${next.next_due_at ? `，下次 ${mmddhm(next.next_due_at)}` : ''}`)
    else showToast(rule.trigger?.type === 'monthly' ? '已暂停，以后不会再查账' : '已暂停，以后不会再检查电表余额')
  } catch (e) {
    if (isDisconnected(e)) emit('disconnected')
    else if (e.status === 409 && e.code === 'RULE_VERSION_CHANGED') emit('conflict')
    else showToast(e.message)
  } finally {
    busy.value = ''
  }
}

function onSaved(rule) {
  formOpen.value = false
  emit('changed', rule)
}
function onConflict() {
  formOpen.value = false
  emit('conflict')
}
function onDisconnected() {
  formOpen.value = false
  emit('disconnected')
}
</script>

<template>
  <div class="sheet-frame" data-testid="utility-rules-sheet">
    <div class="sheet-head"><div class="sheet-title">定时查账与提醒</div></div>
    <div class="sheet-body">
      <div v-if="error" class="callout red err" role="alert" data-testid="rules-error">
        <span>规则读取失败</span><button type="button" class="link" @click="emit('retry')">重试</button>
      </div>
      <div v-if="notice" class="callout yellow" role="status" data-testid="rules-notice">{{ notice }}</div>
      <div class="callout plain">规则只负责查账和提醒，不会自动扣款。每笔缴费和充值仍要你确认。</div>
      <div v-for="r in rules" :key="r.rule_id" class="rule" data-testid="rule-row">
        <div class="main">
          <span>{{ ruleTitle(r, accounts) }}</span>
          <van-tag v-if="r.state === 'paused'" type="default">已暂停</van-tag>
          <van-tag v-else type="success" plain>生效中</van-tag>
        </div>
        <div class="sub">{{ ruleSub(r, accounts) }}</div>
        <div class="ops">
          <van-button size="small" class="b32" :disabled="locked" @click="openForm(r.trigger?.type, r)">修改</van-button>
          <van-button size="small" class="b32" :disabled="locked" :loading="busy === r.rule_id" @click="toggle(r)">
            {{ r.state === 'paused' ? '恢复' : '暂停' }}
          </van-button>
        </div>
      </div>
      <van-button v-for="t in missing" :key="t" block class="add" @click="openForm(t)">
        {{ t === 'monthly' ? '设置定时查账' : '设置低余额提醒' }}
      </van-button>
    </div>

    <van-popup v-model:show="formOpen" position="bottom" round closeable class="sheet-pop" teleport="body"
               :style="{ maxHeight: '80%' }">
      <UtilityRuleForm :open="formOpen" :kind="formKind" :rule="formRule" :accounts="accounts"
                       @saved="onSaved" @conflict="onConflict" @disconnected="onDisconnected" />
    </van-popup>
  </div>
</template>

<style scoped>
.callout { border-radius: var(--radius-sm); padding: var(--space-2) var(--space-3); font-size: var(--fs-sm); line-height: 20px; margin-bottom: var(--space-3); }
.callout.yellow { background: var(--yellow-soft); color: var(--yellow-ink); }
.callout.red { background: var(--red-soft); color: var(--red-ink); }
.callout.err { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); }
.link { border: 0; background: none; padding: 0; color: var(--brand); font: inherit; font-size: var(--fs-sm); line-height: 20px; cursor: pointer; flex-shrink: 0; }
.callout.plain { background: var(--surface-2); color: var(--ink-2); }
.rule { border: 1px solid var(--line); border-radius: var(--radius-md); padding: var(--space-3); }
.rule + .rule { margin-top: var(--space-2); }
.main { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); font-size: var(--fs-body); line-height: 21px; font-weight: 600; }
.main .van-tag { flex-shrink: 0; }
.sub { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: 2px; }
.ops { display: flex; justify-content: flex-end; gap: var(--space-2); margin-top: var(--space-2); }
.b32 { height: 32px; min-width: 64px; }
.add { margin-top: var(--space-3); }
</style>
