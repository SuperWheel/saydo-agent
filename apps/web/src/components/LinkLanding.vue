<script setup>
// 一次性链接落地页（/l/<token>）：公众号、企业微信发来的绑定、办理、查看结果链接。
// 这里只负责展示，查询和消耗链接由 App 调接口：loading、bound、result、pending、invalid、error 几种状态。
import { computed } from 'vue'
import { iconUrl } from '../icons'
import AuthShell from './AuthShell.vue'

const props = defineProps({
  view: { type: Object, required: true }, // { state, reason?, text?, displayName?, message? }；reason 为 expired / used / invalid
})
const emit = defineEmits(['home', 'refresh'])

// 卡头：配色 class、图标、标题、标签
const HEAD = {
  bound: { tone: 'is-green', icon: 'shield-check', title: '公众号已绑定', tag: '已绑定' },
  result: { tone: 'is-neutral', icon: 'receipt-success', title: '这一轮的完整回复', tag: '已生成' },
  pending: { tone: 'is-brand', icon: 'receipt-pending', title: '结果还在生成', tag: '生成中' },
  invalid: { tone: 'is-void', icon: 'warning', title: '链接已失效', tag: '已失效' },
  error: { tone: 'is-red', icon: 'warning', title: '链接暂时打不开', tag: '出错' },
}
const EXAMPLES = ['我还有多少钱', '上个月的账单报告', '我每个月订阅花多少']

const state = computed(() => (HEAD[props.view.state] || props.view.state === 'loading' ? props.view.state : 'error'))
// 失效的三种原因只换标题（design.md 第 5 节）；App 没给原因时用统称
const INVALID_TITLE = { expired: '链接已过期', used: '链接已打开过', invalid: '链接无效' }
const head = computed(() => {
  const h = HEAD[state.value]
  return state.value === 'invalid' && INVALID_TITLE[props.view.reason] ? { ...h, title: INVALID_TITLE[props.view.reason] } : h
})
</script>

<template>
  <AuthShell data-testid="link-landing">
    <div v-if="state === 'loading'" class="checking" role="status">
      <svg class="spinner" width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
        <circle cx="14" cy="14" r="11" fill="none" stroke="var(--line)" stroke-width="3" />
        <path d="M14 3a11 11 0 0 1 11 11" fill="none" stroke="var(--brand)" stroke-width="3" stroke-linecap="round" />
      </svg>
      <span class="checking-text">正在核对链接…</span>
    </div>

    <section v-else class="auth-card card" :class="head.tone">
      <div class="auth-hd">
        <span class="ti">
          <span class="ico"><img :src="iconUrl(head.icon)" alt="" /></span>
          <h1 class="hd-title">{{ head.title }}</h1>
        </span>
        <span class="lab">{{ head.tag }}</span>
      </div>

      <template v-if="state === 'bound'">
        <div class="auth-row"><span class="k">绑定账号</span><span class="v">{{ view.displayName || '当前账号' }}</span></div>
        <div class="auth-callout is-green bound-tip" role="status">关闭本页回到公众号，直接发消息就能和言行对话。</div>
        <div class="auth-sep" />
        <div class="try">在公众号里可以试试</div>
        <div class="auth-chips">
          <span v-for="q in EXAMPLES" :key="q" class="auth-chip">{{ q }}</span>
        </div>
        <div class="auth-btns">
          <button type="button" class="auth-btn is-block" @click="emit('home')">进入言行网页</button>
        </div>
      </template>

      <template v-else-if="state === 'result'">
        <div class="auth-row"><span class="k">言行的回复</span></div>
        <div class="auth-bubble is-bot reply" data-testid="link-reply">{{ view.text }}</div>
        <div class="auth-callout is-yellow reply-tip">需要办理的操作请进入言行后重新发起，并在网页里确认。</div>
        <div class="auth-btns">
          <button type="button" class="auth-btn is-primary is-block" @click="emit('home')">进入言行继续</button>
        </div>
        <div class="auth-meta">结果链接 10 分钟内有效，只能打开一次。</div>
      </template>

      <template v-else-if="state === 'pending'">
        <p class="auth-text" role="status">言行还在处理你在公众号里发的这条消息，通常十几秒内完成。</p>
        <div class="auth-meta">结果出来之前刷新不会用掉这个链接。</div>
        <div class="auth-btns">
          <button type="button" class="auth-btn is-primary is-block" @click="emit('refresh')">刷新</button>
        </div>
      </template>

      <template v-else-if="state === 'invalid'">
        <p class="auth-text" role="status">链接 10 分钟内有效，并且只能打开一次。回到公众号重新发一次消息，就能拿到新的链接。</p>
        <div class="auth-btns">
          <button type="button" class="auth-btn is-block" @click="emit('home')">进入言行网页</button>
        </div>
      </template>

      <template v-else>
        <p class="auth-text" role="alert">{{ view.message || '链接信息读取失败，请稍后刷新重试。' }}</p>
        <div class="auth-btns">
          <button type="button" class="auth-btn is-primary is-block" @click="emit('refresh')">刷新</button>
          <button type="button" class="auth-btn is-block" @click="emit('home')">进入言行网页</button>
        </div>
      </template>
    </section>
  </AuthShell>
</template>

<style scoped>
.checking {
  flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: var(--space-3); padding-bottom: 120px;
}
.checking-text { font-size: var(--fs-body); color: var(--muted); }
.spinner { animation: spin 0.9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .spinner { animation: none; } }

.card { margin-top: 32px; flex: none; }
.hd-title { margin: 0; font: inherit; color: inherit; }

.bound-tip { margin-top: 10px; }
.try { font-size: var(--fs-sm); line-height: 20px; color: var(--ink-2); margin-bottom: var(--space-2); }

.auth-bubble.reply { margin-top: var(--space-1); background: var(--surface-2); box-shadow: none; white-space: pre-line; }
.reply-tip { margin-top: var(--space-3); }
</style>
