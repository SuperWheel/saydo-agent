<script setup>
// 启动时等登录信息（/api/me）期间的页面（REQ-0015）。
// 加载中：和 index.html 里不依赖 JS 的静态加载页是同一套标记，样式就是 index.html <style> 里的 .sd-boot*，
// Vue 挂载替换掉静态加载页时画面不跳；改这里的标记要同步改 index.html。
// 出错：登录信息超时、5xx 或网络断开时显示，版式沿用一次性链接落地页的「接口出错」状态（LinkLanding）。
import { iconUrl } from '../icons'
import AuthShell from './AuthShell.vue'

defineProps({
  error: { type: Object, default: null }, // { message }：有值时显示出错状态
})
const emit = defineEmits(['retry'])
</script>

<template>
  <AuthShell v-if="error" data-testid="boot-error">
    <section class="auth-card is-red boot-card">
      <div class="auth-hd">
        <span class="ti">
          <span class="ico"><img :src="iconUrl('warning')" alt="" /></span>
          <h1 class="hd-title">网络较慢或服务繁忙</h1>
        </span>
        <span class="lab">未连接</span>
      </div>
      <p class="auth-text" role="alert">{{ error.message }}</p>
      <div class="auth-btns">
        <button type="button" class="auth-btn is-primary is-block" @click="emit('retry')">重试</button>
      </div>
    </section>
  </AuthShell>

  <div v-else class="sd-boot" role="status" aria-live="polite" data-testid="boot-loading">
    <svg class="sd-boot-icon" viewBox="0 0 1024 1024" width="96" height="96" aria-hidden="true">
      <defs><clipPath id="sd-boot-bubble"><path d="M352 255H672A160 160 0 0 1 832 415V540A160 160 0 0 1 672 700H366L270 768Q252 780 246 760L268 662A160 160 0 0 1 192 540V415A160 160 0 0 1 352 255Z" /></clipPath></defs>
      <rect width="1024" height="1024" rx="230" fill="#c8102e" />
      <path d="M352 255H672A160 160 0 0 1 832 415V540A160 160 0 0 1 672 700H366L270 768Q252 780 246 760L268 662A160 160 0 0 1 192 540V415A160 160 0 0 1 352 255Z" fill="#ffffff" />
      <path clip-path="url(#sd-boot-bubble)" d="M150 640C420 650 700 580 860 400V820H150Z" fill="#e9ebef" />
      <path d="M384 470L482 572L676 368" fill="none" stroke="#c8102e" stroke-width="88" stroke-linecap="round" stroke-linejoin="round" />
    </svg>
    <p class="sd-boot-text">正在连接…</p>
  </div>
</template>

<style scoped>
.boot-card { margin-top: 32px; flex: none; }
.hd-title { margin: 0; font: inherit; color: inherit; }
</style>
