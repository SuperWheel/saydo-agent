<script setup>
// 设置 → 账号：当前账号、重置本人演示数据（POST /api/me/reset，不需要运营口令）、退出登录。
// 本机演示模式（AUTH_MODE=demo）没有登录，不显示退出登录。
import { ref } from 'vue'
import { showConfirmDialog, showToast } from 'vant'
import { api } from '../api'

const props = defineProps({
  me: { type: Object, default: null }, // { id, display_name, phone_tail }
  authMode: { type: String, default: 'demo' },
})
const emit = defineEmits(['reset', 'logout'])

const resetting = ref(false)
const leaving = ref(false)

async function reset() {
  try {
    await showConfirmDialog({
      title: '重置我的演示数据',
      message: '只重置你本人的演示数据：余额、流水、联系人、卡片和理财恢复为初始状态，当前对话会清空。登录状态和公众号绑定会保留，其他体验者的数据不受影响。',
      confirmButtonText: '确认重置',
      cancelButtonText: '取消',
      teleport: 'body',
    })
  } catch { return } // 点了取消
  resetting.value = true
  try {
    await api.resetMine()
    emit('reset')
  } catch (e) {
    if (e.status === 404) showToast('重置没有完成：当前服务还没有开放本人重置接口。')
    else showToast(`重置没有完成：${e.message}`)
  } finally {
    resetting.value = false
  }
}

async function logout() {
  leaving.value = true
  try {
    await api.logout()
    emit('logout')
  } catch (e) {
    showToast(`退出登录没有完成：${e.message}`)
  } finally {
    leaving.value = false
  }
}
</script>

<template>
  <div class="account" data-testid="account-settings">
    <van-cell-group inset>
      <van-cell title="当前账号" :value="props.me?.display_name || '本机演示账号'" />
      <van-cell v-if="props.me?.phone_tail" title="手机尾号" :value="props.me.phone_tail" />
      <van-cell title="登录方式" :value="props.authMode === 'demo' ? '本机演示模式，无需登录' : '手机号 + 验证码'" />
    </van-cell-group>

    <p class="tip">重置只影响你本人的演示数据，登录状态和公众号绑定会保留。</p>
    <div class="actions">
      <van-button block round plain type="danger" :loading="resetting" @click="reset">重置我的演示数据</van-button>
      <van-button v-if="props.authMode !== 'demo'" block round class="leave" :loading="leaving" @click="logout">退出登录</van-button>
    </div>
  </div>
</template>

<style scoped>
.account { padding: var(--space-1) 0 var(--space-2); }
.tip { margin: var(--space-4) var(--space-4) 0; font-size: var(--fs-xs); line-height: 1.6; color: var(--muted); }
.actions { display: flex; flex-direction: column; gap: 10px; margin: var(--space-3) var(--space-4) 0; }
.actions .van-button { height: 44px; }
.leave { background: var(--surface); border-color: var(--line); color: var(--ink-2); }
</style>
