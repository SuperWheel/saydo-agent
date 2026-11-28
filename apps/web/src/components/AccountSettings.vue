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
    <div class="list">
      <div class="row"><span>当前账号</span><span class="v">{{ props.me?.display_name || '本机演示账号' }}</span></div>
      <div v-if="props.me?.phone_tail" class="row"><span>手机尾号</span><span class="v">{{ props.me.phone_tail }}</span></div>
      <div class="row"><span>登录方式</span><span class="v">{{ props.authMode === 'demo' ? '本机演示模式，无需登录' : '手机号 + 验证码' }}</span></div>
    </div>

    <p class="meta">重置只影响你本人的演示数据，登录状态和公众号绑定会保留。</p>
    <div class="actions">
      <van-button block class="act reset" :loading="resetting" @click="reset">重置我的演示数据</van-button>
      <van-button v-if="props.authMode !== 'demo'" block class="act leave" :loading="leaving" @click="logout">退出登录</van-button>
    </div>
  </div>
</template>

<style scoped>
/* 按设计稿 AccountSheet：白色分组列表 + sd-meta 说明 + 两个整宽按钮。页签内容区已有 8px 上边距，这里再补 4px，与页签间距 12 */
.account { display: flex; flex-direction: column; gap: var(--space-3); margin: var(--space-1) var(--space-4) 0; }
.list { background: var(--surface); border-radius: var(--radius-md); overflow: hidden; }
.row {
  height: 48px; padding: 0 var(--space-4); display: flex; align-items: center; justify-content: space-between; gap: var(--space-3);
  font-size: var(--fs-body); color: var(--ink); box-shadow: inset 0 -1px 0 var(--line-soft);
}
.row:last-child { box-shadow: none; }
.row .v { min-width: 0; color: var(--muted); text-align: right; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.meta { margin: 0 var(--space-1); font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.actions { display: flex; flex-direction: column; gap: 10px; }
.act { height: 44px; border-radius: var(--radius-sm); background: var(--surface); font-size: var(--fs-body); font-weight: 400; }
.act.reset { border-color: var(--brand); color: var(--brand); }
.act.leave { border-color: var(--line); color: var(--ink); }
</style>
