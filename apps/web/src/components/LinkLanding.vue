<script setup>
// 一次性链接落地页（/l/<token>）：公众号、企业微信发来的绑定、办理、查看结果链接。
// 这里只负责展示，查询和消耗链接由 App 调接口：loading、bound、result、pending、invalid、error 几种状态。
import { computed } from 'vue'

const props = defineProps({
  view: { type: Object, required: true }, // { state, text?, displayName?, message? }
})
const emit = defineEmits(['home', 'refresh'])

const COPY = {
  loading: { title: '正在打开链接', desc: '正在核对链接，请稍候。' },
  bound: { title: '绑定成功' },
  result: { title: '这一轮的完整回复', desc: '以下是你在公众号里那条请求的完整回复，需要办理的操作请进入言行后重新发起并确认。' },
  pending: { title: '结果还在生成', desc: '结果还在生成，请稍后刷新。' },
  invalid: { title: '链接已失效', desc: '这个链接已失效。链接 10 分钟内有效且只能打开一次，请回到公众号重新发送请求。' },
  error: { title: '链接暂时打不开' },
}

const copy = computed(() => COPY[props.view.state] || COPY.error)
const desc = computed(() => {
  if (props.view.state === 'bound') return `已绑定到 ${props.view.displayName || '当前账号'}，请回到公众号继续对话。`
  if (props.view.state === 'error') return props.view.message || '链接信息读取失败，请稍后刷新重试。'
  return copy.value.desc
})
</script>

<template>
  <div class="landing" data-testid="link-landing">
    <header class="brand">
      <div class="name">言行 <small>AI 银行助手</small></div>
      <van-tag type="danger" plain size="mini">演示环境 · 模拟数据</van-tag>
    </header>

    <main class="body">
      <van-loading v-if="view.state === 'loading'" class="spin" size="28" />
      <h1 class="title">{{ copy.title }}</h1>
      <p class="desc" role="status">{{ desc }}</p>
      <div v-if="view.state === 'result'" class="reply" data-testid="link-reply">{{ view.text }}</div>
    </main>

    <footer v-if="view.state !== 'loading'" class="foot">
      <template v-if="view.state === 'pending' || view.state === 'error'">
        <van-button block round type="danger" @click="emit('refresh')">刷新</van-button>
        <van-button block round class="second" @click="emit('home')">回到首页</van-button>
      </template>
      <van-button v-else-if="view.state === 'invalid'" block round type="danger" @click="emit('home')">回到首页</van-button>
      <van-button v-else block round type="danger" @click="emit('home')">进入言行</van-button>
    </footer>
  </div>
</template>

<style scoped>
.landing {
  flex: 1; min-height: 0; display: flex; flex-direction: column; background: var(--surface); overflow-y: auto;
}
.brand {
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-2);
  padding: calc(14px + env(safe-area-inset-top)) var(--space-5) 0;
}
.name { font-size: 19px; font-weight: 700; color: var(--brand); line-height: 26px; letter-spacing: 0.5px; }
.name small { font-size: var(--fs-xs); color: var(--muted); font-weight: 400; margin-left: 6px; letter-spacing: 0; }
.body { flex: 1; display: flex; flex-direction: column; padding: 48px var(--space-5) 0; }
.spin { align-self: flex-start; margin-bottom: var(--space-4); }
.title { margin: 0; font-size: 22px; font-weight: 700; color: var(--ink); }
.desc { margin: 10px 0 0; font-size: var(--fs-body); line-height: 1.6; color: var(--muted); }
.reply {
  margin-top: var(--space-5); padding: var(--space-3) var(--space-4); border-radius: var(--radius-sm);
  background: var(--surface-2); font-size: var(--fs-title); line-height: 1.6; color: var(--ink);
  white-space: pre-wrap; word-break: break-word;
}
.foot {
  display: flex; flex-direction: column; gap: 10px;
  padding: var(--space-5) var(--space-5) calc(var(--space-5) + env(safe-area-inset-bottom));
}
.foot .van-button { height: 46px; font-size: var(--fs-title); font-weight: 600; }
.foot .second { background: var(--surface-2); border-color: var(--surface-2); color: var(--ink-2); }
</style>
