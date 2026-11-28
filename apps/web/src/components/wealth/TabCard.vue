<script setup>
// 对比页的页签卡（设计规范 §4）：卡片底 #e9edf2，页签高 46；选中页签白底、上圆角 16，和下方白色内容区连成一体；
// 选中页签底部外侧有一个 16×16 的反向圆角，内容区靠未选中页签的那个上角圆角 16。
// 用法：<TabCard v-model="tab" :tabs="[{ key: 'trend', label: '收益走势' }, { key: 'period', label: '阶段收益' }]" label="收益图表">
//         <template #trend>…</template><template #period>…</template></TabCard>
import { nextTick, useId } from 'vue'

const props = defineProps({
  tabs: { type: Array, required: true }, // 两个页签 [{ key, label }]
  label: { type: String, default: '' }, // tablist 的 aria-label
})
const model = defineModel({ type: String, required: true })

// 无障碍（§10）：选中页签 tabindex=0、其余 -1；左右方向键循环切换，Home / End 到首尾，切换后焦点跟到新页签
const uid = useId()
const tabId = (key) => `${uid}-tab-${key}`
const panelId = `${uid}-panel`
function onKey(e) {
  const n = props.tabs.length
  const cur = Math.max(0, props.tabs.findIndex((t) => t.key === model.value))
  const next = { ArrowLeft: (cur - 1 + n) % n, ArrowRight: (cur + 1) % n, Home: 0, End: n - 1 }[e.key]
  if (next === undefined) return
  e.preventDefault()
  const key = props.tabs[next].key
  model.value = key
  nextTick(() => document.getElementById(tabId(key))?.focus())
}
</script>

<template>
  <section class="tab-card">
    <div role="tablist" :aria-label="label" class="tabs" @keydown="onKey">
      <button v-for="(t, i) in tabs" :id="tabId(t.key)" :key="t.key" type="button" role="tab" class="tab"
              :class="{ on: model === t.key }" :aria-selected="model === t.key" :aria-controls="panelId"
              :tabindex="model === t.key ? 0 : -1" @click="model = t.key">
        {{ t.label }}<span v-if="model === t.key" aria-hidden="true" class="fillet" :class="i === 0 ? 'right' : 'left'" />
      </button>
    </div>
    <div :id="panelId" class="body" :class="model === tabs[0].key ? 'first' : 'second'" role="tabpanel" :aria-labelledby="tabId(model)">
      <slot :name="model" />
    </div>
  </section>
</template>

<style scoped>
.tab-card { border-radius: var(--radius-lg); background: #e9edf2; overflow: hidden; box-shadow: var(--shadow-card); }
.tabs { display: grid; grid-template-columns: 1fr 1fr; height: 46px; }
.tab {
  position: relative; border: 0; font: inherit; font-size: var(--fs-title); font-weight: 500; color: var(--muted);
  background: transparent; cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.tab.on { z-index: 1; font-weight: 600; color: var(--ink); background: var(--surface); border-radius: var(--radius-lg) var(--radius-lg) 0 0; }
.tab:focus-visible { outline: 2px solid var(--brand); outline-offset: -2px; }
.fillet { position: absolute; bottom: 0; width: 16px; height: 16px; pointer-events: none; }
.fillet.right { right: -16px; background: radial-gradient(circle at 100% 0, rgba(255, 255, 255, 0) 15.5px, #fff 16px); }
.fillet.left { left: -16px; background: radial-gradient(circle at 0 0, rgba(255, 255, 255, 0) 15.5px, #fff 16px); }
.body { background: var(--surface); padding: var(--space-4); }
.body.first { border-radius: 0 var(--radius-lg) 0 0; }
.body.second { border-radius: var(--radius-lg) 0 0 0; }
</style>
