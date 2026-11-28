<script setup>
// 服务未连接卡（type mcp_gap，规范 §6.1，REQ-0007 5.2）。
// required:true：必需模块关闭，出「去设置查看」（打开设置 MCP 页签并定位，关掉设置后自动按 retry 重查一次）和「重新查询」。
// required:false 且带 manual：可选模块（日历）关闭，出手填框，提交 selection { type:'manual_time', module, value }。
import { computed, inject, ref } from 'vue'
import { iconUrl } from '../../icons'
import { MODULES, moduleLabel } from '../../sceneLabels'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['select', 'say'])
const scene = inject('scene', null)

const name = computed(() => moduleLabel(props.card.module))
const src = computed(() => iconUrl(MODULES[props.card.module]?.icon || `mcp-${props.card.module}`))
const manual = computed(() => (!props.card.required && props.card.manual) || null)
const inputType = computed(() => ({ date: 'date', datetime: 'datetime-local' }[manual.value?.input] || 'time'))
const canRetry = computed(() => !!(props.card.retry?.selection || props.card.retry?.text))

const value = ref(manual.value?.default || '')
const done = ref(props.card.closed_label || '')

function retry() {
  const r = props.card.retry || {}
  if (r.selection) emit('select', { label: '重新查询', detail: name.value, selection: r.selection })
  else if (r.text) emit('say', r.text)
}

function openSettings() {
  scene?.openMcp(props.card.module, { onReturn: canRetry.value ? retry : null })
}

function submitManual() {
  const v = value.value
  if (!v || done.value) return
  done.value = `已按 ${v} 继续`
  props.card.closed_label = done.value // 存在卡片对象上：锁屏重进、组件重新挂载后仍是关闭态
  emit('select', {
    label: manual.value.label || '送达截止时间', detail: v,
    selection: { type: 'manual_time', module: props.card.module, value: v },
  })
}
</script>

<template>
  <div class="card mcp-gap" :class="{ closed: done }" data-testid="mcp-gap-card">
    <div class="card-title">
      <span class="hd"><img v-if="src" :src="src" alt="" class="hd-icon">{{ name }}服务未连接</span>
      <van-tag type="warning" size="medium">{{ manual ? '可手动填写' : '未连接' }}</van-tag>
    </div>
    <p v-if="card.text" class="text">{{ card.text }}</p>
    <template v-if="card.required">
      <div class="kv">
        <div v-if="card.scene_label" class="row"><span class="k">受影响的业务</span><span class="v">{{ card.scene_label }}</span></div>
        <div class="row"><span class="k">不受影响</span><span class="v">历史订单和回执仍可查看</span></div>
      </div>
      <div class="btns">
        <van-button size="small" @click="openSettings">去设置查看</van-button>
        <van-button v-if="canRetry" size="small" type="danger" @click="retry">重新查询</van-button>
      </div>
    </template>
    <template v-else-if="manual">
      <div v-if="done" class="done-mask">{{ done }}</div>
      <form v-else class="manual" @submit.prevent="submitManual">
        <label class="field">
          <span class="sr-only">{{ manual.label || '送达截止时间' }}</span>
          <input v-model="value" :type="inputType" class="input" required>
        </label>
        <van-button native-type="submit" size="small" type="danger" block :disabled="!value">用这个时间继续</van-button>
      </form>
    </template>
  </div>
</template>

<style scoped>
.card.mcp-gap { --hd-bg: var(--surface-2); --hd-ink: var(--ink); }
.card.mcp-gap.closed { --hd-bg: var(--void-tint); --hd-ink: var(--ink-2); }
.hd { display: inline-flex; align-items: center; gap: var(--space-2); }
.hd-icon { flex: none; width: 22px; height: 22px; border-radius: 5px; }
.card.closed .hd-icon { filter: grayscale(1); opacity: 0.6; }
.text { margin: 0 0 var(--space-1); font-size: var(--fs-body); line-height: 21px; color: var(--ink); }
.kv { margin-top: var(--space-1); }
.btns .van-button { height: 38px; }
.manual { display: flex; flex-direction: column; gap: 14px; margin-top: var(--space-3); }
.field { display: block; }
.input {
  width: 100%; height: 44px; box-sizing: border-box; padding: 0 var(--space-3); border: 0; border-radius: var(--radius-md);
  background: var(--surface-2); color: var(--ink); font: inherit; font-size: var(--fs-title); font-variant-numeric: tabular-nums;
}
.input:focus-visible { outline: 2px solid var(--info); outline-offset: -2px; }
.manual .van-button { height: 38px; }
</style>
