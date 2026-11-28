<script setup>
// 对比页概览卡（设计规范 §6.2、§9）：每款一列，等分宽度，列间 1px line-soft 竖线；
// 下半部分是「对比结论」胶囊 + 后端 conclusion + 每款一行「简称 适合……」。
// variant：full 正常对比；single 只有 1 款（右侧虚线「添加产品」列，结论区换成提示）；names 出错时只保留产品名。
import { computed } from 'vue'
import { cmpVar, toneOfText } from './format'

const props = defineProps({
  // [{ code, name, short, yield, yield_label, risk, missing }]，与 colorIdx 同序；missing = 目录里找不到的代码（1 款态也可移除）
  items: { type: Array, required: true },
  colorIdx: { type: Array, required: true },
  variant: { type: String, default: 'full' }, // full | single | names
  conclusion: { type: String, default: '' },
  audience: { type: Array, default: () => [] },
  removable: { type: Boolean, default: false }, // full / names 时每款名称旁显示移除按钮
})
const emit = defineEmits(['remove', 'add'])

const cols = computed(() => (props.variant === 'single' ? 2 : props.items.length))
const dot = (i) => ({ background: cmpVar(props.colorIdx[i] ?? i) })
</script>

<template>
  <section class="ov" :class="variant" aria-label="对比概览">
    <div class="grid" :style="{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }">
      <div v-for="(p, i) in items" :key="p.code" class="col">
        <div class="head">
          <i class="dot" :style="dot(i)" />
          <span class="short">{{ p.short || p.name || p.code }}</span>
          <button v-if="(variant !== 'single' && removable) || (variant === 'single' && p.missing)" type="button" class="rm" :aria-label="`移除${p.name || p.short || p.code}`"
                  @click="emit('remove', p.code)">
            <svg width="12" height="12" viewBox="0 0 14 14" aria-hidden="true"><path d="M3.5 3.5l7 7M10.5 3.5l-7 7" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" /></svg>
          </button>
        </div>
        <template v-if="variant !== 'names'">
          <b v-if="p.yield" class="val" :style="{ color: toneOfText(p.yield) }">{{ p.yield }}</b>
          <span v-if="p.yield_label" class="cap">{{ p.yield_label }}</span>
          <span v-if="p.risk" class="risk">{{ p.risk }}</span>
        </template>
      </div>
      <button v-if="variant === 'single'" type="button" class="add" @click="emit('add')">
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3v10M3 8h10" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>添加产品
      </button>
    </div>

    <div v-if="variant === 'single'" class="lower hint">再添加 1 款就能开始对比。收益走势、风险和费用会在添加后一起出现。</div>
    <div v-else-if="variant === 'full'" class="lower">
      <span class="pill">对比结论</span>
      <p class="conc">{{ conclusion }}</p>
      <div v-if="audience.length" class="aud">
        <div v-for="(p, i) in items" :key="p.code" class="aud-row">
          <i class="dot row-dot" :style="dot(i)" />
          <span><b>{{ p.short || p.name }}</b> 适合{{ audience[i] }}</span>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.ov {
  border-radius: var(--radius-lg); padding: var(--space-4); box-shadow: var(--shadow-card);
  background: linear-gradient(180deg, #fff7f8 0px, var(--surface) 120px);
}
.ov.single { padding: 18px var(--space-4) var(--space-4); }
.ov.names { padding: 18px var(--space-4); }
.grid { display: grid; column-gap: 10px; }
.col { position: relative; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.col + .col { padding-left: 10px; border-left: 1px solid var(--line-soft); }
.head { display: flex; align-items: center; gap: 6px; min-width: 0; height: 20px; }
.dot { flex: none; width: 8px; height: 8px; border-radius: 50%; }
.short { flex: 1; min-width: 0; font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--ink); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rm {
  flex: none; width: 28px; height: 28px; margin: -4px -8px -4px -4px; border: 0; padding: 0; background: transparent;
  color: #b4b9c3; display: grid; place-items: center; cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.rm:focus-visible, .add:focus-visible { outline: 2px solid var(--brand); outline-offset: 0; border-radius: var(--radius-sm); }
.val { margin-top: 6px; font-size: var(--fs-money-md); line-height: 26px; font-weight: 700; font-variant-numeric: tabular-nums; }
.cap { font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); margin-bottom: 6px; }
.risk {
  align-self: flex-start; max-width: 100%; box-sizing: border-box; margin-top: auto; height: 20px; padding: 0 6px; /* 口径换行时各列风险标签仍底部对齐 */
  border-radius: var(--radius-xs); background: #f3f4f7; color: var(--ink-2); font-size: var(--fs-2xs); line-height: 20px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.add {
  border: 1.5px dashed #e3e6ec; border-radius: 14px; background: transparent; padding: 0; font: inherit;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px;
  color: var(--brand); font-size: var(--fs-sm); font-weight: 500; cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.lower { margin-top: var(--space-4); padding-top: var(--space-4); border-top: 1px solid var(--line-soft); display: flex; flex-direction: column; gap: 10px; }
.lower.hint { display: block; font-size: var(--fs-body); line-height: 22px; color: var(--ink-2); }
.pill {
  align-self: flex-start; height: 22px; padding: 0 9px; border-radius: var(--radius-pill);
  background: var(--brand-soft); color: var(--brand-strong); font-size: var(--fs-xs); line-height: 22px; font-weight: 600;
}
.conc { margin: 0; font-size: var(--fs-body); line-height: 22px; color: var(--ink-2); }
.aud { display: flex; flex-direction: column; gap: 6px; }
.aud-row { display: grid; grid-template-columns: 8px minmax(0, 1fr); column-gap: 8px; font-size: var(--fs-sm); line-height: 20px; color: var(--ink-2); }
.aud-row b { font-weight: 600; color: var(--ink); }
.row-dot { margin-top: 6px; }
</style>
