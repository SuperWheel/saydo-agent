<script setup>
// 可选模块缺失时嵌在场景卡里的一行提示（规范 §6.1 末条），例如出差比价卡里地图未连接：
// <McpGapNote module="map" text="地图服务未连接，只显示班次和票价，不估算到会场时间。" />
import { computed } from 'vue'
import { iconUrl } from '../../icons'
import { MODULES, moduleLabel } from '../../sceneLabels'

const props = defineProps({ module: { type: String, required: true }, text: { type: String, default: '' } })
const src = computed(() => iconUrl(MODULES[props.module]?.icon || `mcp-${props.module}`))
</script>

<template>
  <div class="gap-note" role="note" data-testid="mcp-gap-note">
    <img v-if="src" :src="src" alt="" width="22" height="22">
    <span>{{ text || `${moduleLabel(module)}服务未连接` }}</span>
  </div>
</template>

<style scoped>
.gap-note {
  display: flex; align-items: center; gap: var(--space-2); margin-top: var(--space-2);
  padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); background: var(--surface-2);
  font-size: var(--fs-sm); line-height: 20px; color: var(--muted);
}
.gap-note img { flex: none; width: 22px; height: 22px; border-radius: 5px; }
</style>
