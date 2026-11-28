<script setup>
// 线上环境（AUTH_MODE=session）的配置由服务器 /etc/saydo/saydo.env 管理，后端写不了 .env，
// 设置页只显示当前状态，并告诉运营在哪里改。
defineProps({ names: { type: String, default: '' } })
</script>

<template>
  <div class="server-note" role="note">
    <b>线上环境请在服务器上修改</b>
    <span>在服务器的 <code>/etc/saydo/saydo.env</code> 里填写<template v-if="names"> <code>{{ names }}</code></template>，
      改完运行 <code>systemctl restart saydo-api</code> 生效。这里只显示当前状态，密钥不会显示。</span>
  </div>
</template>

<style scoped>
.server-note { margin: 0 16px 6px; padding: 10px 12px; border-radius: var(--radius-md); background: var(--info-soft);
  color: var(--info); display: flex; flex-direction: column; gap: 2px; }
.server-note span { font-size: var(--fs-xs); line-height: 1.5; overflow-wrap: anywhere; }
.server-note code { font-size: var(--fs-2xs); }
</style>
