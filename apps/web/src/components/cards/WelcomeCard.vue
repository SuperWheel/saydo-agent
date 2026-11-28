<script setup>
// 新对话欢迎卡（REQ-0014）：猜你想了解 + 常用业务。点任意一项都替用户说出那句话（say），和点底部快捷语一样。
// card = { type: 'welcome', questions: string[], services: [{ key, label, text }] }，由 App.vue 用 lib/welcome.js 整理好
import { computed, inject, ref } from 'vue'
import { BATCH_SIZE, nextBatch, pageCount, pageFromScroll, questionBatch } from '../../lib/welcome'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['say'])
const sending = inject('sending', ref(false)) // 正在等回复时不接受点击

// 单色线性图标（viewBox 24，描边 1.6，颜色跟文字走），和设计稿画板一致
const ICONS = {
  balance: '<path d="M4 8h15a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 20H5.5A1.5 1.5 0 0 1 4 18.5V8zm0 0l11-3.5V8"/><circle cx="16" cy="14" r="1.6"/>',
  transfer: '<path d="M4.5 9h14l-3-3"/><path d="M19.5 15h-14l3 3"/>',
  bill: '<path d="M6.5 3.5h11v17l-2.75-1.5L12 20.5l-2.75-1.5L6.5 20.5v-17z"/><path d="M9.5 8h5M9.5 11.5h5M9.5 15h2.5"/>',
  card: '<rect x="3" y="6" width="18" height="12.5" rx="2"/><path d="M3 10h18"/><path d="M6.5 14.5h4"/>',
  wealth: '<path d="M4.5 4.5v15h15"/><path d="M8 15l3.5-3.5 3 2.5 4.5-5M16 9h3v3"/>',
  subscription: '<rect x="4" y="5.5" width="16" height="15" rx="2"/><path d="M4 9.5h16M8.5 3.5v3.5M15.5 3.5v3.5"/><path d="M9 15l2 2 4-4.5"/>',
  pot: '<path d="M8.5 3.5h7M9 3.5V6c-2.2 1.1-3.5 3-3.5 5.2v6.3A2.5 2.5 0 0 0 8 20h8a2.5 2.5 0 0 0 2.5-2.5v-6.3C18.5 9 17.2 7.1 15 6V3.5"/><path d="M12 17s-3-1.8-3-3.9a1.5 1.5 0 0 1 3-.6 1.5 1.5 0 0 1 3 .6c0 2.1-3 3.9-3 3.9z"/>',
  contacts: '<circle cx="10.5" cy="8.5" r="3.5"/><path d="M4 19.5c.8-3.6 3.3-5 6.5-5s5.7 1.4 6.5 5"/><path d="M18.5 7v5M16 9.5h5"/>',
}

const questions = computed(() => props.card.questions || [])
const services = computed(() => (props.card.services || []).filter((s) => ICONS[s.key]))

const batch = ref(0)
const shown = computed(() => questionBatch(questions.value, batch.value))
const canRefresh = computed(() => questions.value.length > BATCH_SIZE)
const refresh = () => { batch.value = nextBatch(batch.value, questions.value.length) }

const pages = computed(() => pageCount(services.value.length))
const page = ref(0)
const onScroll = (e) => { page.value = pageFromScroll(e.target.scrollLeft, e.target.clientWidth, pages.value) }

function say(text) {
  if (!sending.value) emit('say', text)
}
</script>

<template>
  <div class="card welcome" data-testid="welcome-card">
    <div class="card-title"><span>言行能帮你做这些</span><span class="lab">按你的账户推荐</span></div>

    <section v-if="questions.length" class="sec-q">
      <div class="sec-head">
        <span class="sec-title">猜你想了解</span>
        <button v-if="canRefresh" type="button" class="more" @click="refresh">
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M10 6a4 4 0 1 1-1.2-2.85M10 1.5v2.5H7.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" /></svg>换一批
        </button>
      </div>
      <div class="qs">
        <button v-for="q in shown" :key="q" type="button" class="q" :disabled="sending" @click="say(q)">
          <span>{{ q }}</span>
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M5 3l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" /></svg>
        </button>
      </div>
    </section>

    <section v-if="services.length" class="sec-biz" :class="{ first: !questions.length }">
      <div class="sec-title">常用业务</div>
      <div class="bizrow" @scroll.passive="onScroll">
        <button v-for="s in services" :key="s.key" type="button" class="biz" :disabled="sending" @click="say(s.text)">
          <i class="base"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" v-html="ICONS[s.key]" /></i>{{ s.label }}
        </button>
      </div>
      <div v-if="pages > 1" class="pg" aria-hidden="true"><i v-for="n in pages" :key="n" :class="{ on: n - 1 === page }" /></div>
    </section>
  </div>
</template>

<style scoped>
/* 卡头方案 C 品牌浅红（和计划 / 理财卡同一档），右侧标签白底 */
.card.welcome { --hd-bg: var(--brand-soft); --hd-ink: var(--brand-strong); }
.lab {
  flex-shrink: 0; display: inline-flex; align-items: center; height: 22px; padding: 0 9px; border-radius: var(--radius-pill);
  background: var(--surface); color: var(--brand-strong); font-size: var(--fs-xs); font-weight: 500; white-space: nowrap;
}
button { font: inherit; border: 0; background: none; padding: 0; cursor: pointer; -webkit-tap-highlight-color: transparent; }
button:disabled { cursor: default; }

.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-2); }
.sec-title { font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--ink); }
.more { display: inline-flex; align-items: center; gap: 2px; font-size: var(--fs-xs); line-height: 18px; color: var(--brand); }

.qs { margin-top: 2px; }
.q {
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); width: 100%;
  padding: 11px 0; border-bottom: 1px solid var(--line-soft);
  font-size: var(--fs-body); line-height: 21px; color: var(--ink); text-align: left;
}
.q:last-child { border-bottom: 0; }
.q span { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.q svg { flex: none; color: var(--faint); }

.sec-biz { margin-top: var(--space-1); padding-top: var(--space-3); border-top: 1px solid var(--line-soft); }
.sec-biz.first { margin-top: 0; padding-top: 0; border-top: 0; }
.bizrow {
  display: flex; margin-top: 10px; overflow-x: auto; scroll-snap-type: x mandatory; scrollbar-width: none;
  overscroll-behavior-x: contain; -webkit-overflow-scrolling: touch;
}
.bizrow::-webkit-scrollbar { display: none; }
.biz {
  flex: 0 0 25%; display: flex; flex-direction: column; align-items: center; gap: var(--space-2); padding: 2px 0;
  font-size: var(--fs-sm); line-height: 20px; color: var(--ink);
}
.biz:nth-child(4n+1) { scroll-snap-align: start; }
.base { width: 52px; height: 52px; border-radius: var(--radius-md); background: var(--surface-2); display: grid; place-items: center; color: var(--ink-2); }
.base svg { width: 30px; height: 30px; }

.pg { display: flex; justify-content: center; gap: var(--space-1); margin-top: var(--space-2); }
.pg i { width: 4px; height: 4px; border-radius: 2px; background: var(--line); transition: width 0.2s; }
.pg i.on { width: 12px; background: var(--brand); }
</style>
