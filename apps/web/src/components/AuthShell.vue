<script setup>
// 登录页和一次性链接落地页共用的外壳：灰底、品牌行（App 图标 + 「言行」 + 演示环境徽标），内容放 slot。
// 下面的非 scoped 样式是这两页共用的卡片、卡头、提示框、按钮等，对应设计系统的 sd-* 组件，一律带 auth- 前缀，不影响其他页面。
const appIcon = `${import.meta.env.BASE_URL}icons/icon-192.png`
</script>

<template>
  <div class="auth-page">
    <header class="auth-brand">
      <img class="auth-logo" :src="appIcon" alt="" />
      <span class="auth-name">言行</span>
      <span class="auth-badge">演示环境 · 模拟数据</span>
    </header>
    <slot />
  </div>
</template>

<style>
/* 页面外壳：外层 .phone 是 flex 列，这里占满剩余高度并自己滚动 */
.auth-page {
  flex: 1; min-height: 0; overflow-y: auto; -webkit-overflow-scrolling: touch;
  display: flex; flex-direction: column;
  background: var(--bg); color: var(--ink); font-family: var(--font-sans);
  padding: calc(env(safe-area-inset-top) + 16px) var(--space-4) calc(var(--space-6) + env(safe-area-inset-bottom));
}
.auth-brand { display: flex; align-items: center; gap: var(--space-2); padding: 0 var(--space-1); flex: none; }
.auth-logo { width: 28px; height: 28px; border-radius: 7px; flex: none; }
.auth-name { font-size: var(--fs-sheet); line-height: 24px; font-weight: 700; color: var(--ink); }

/* sd-badge neutral */
.auth-badge {
  margin-left: auto; display: inline-flex; align-items: center; height: 22px; padding: 0 var(--space-2);
  border-radius: var(--radius-pill); background: var(--surface-2); color: var(--muted);
  font-size: var(--fs-xs); font-weight: 500; white-space: nowrap;
}

/* sd-card */
.auth-card {
  background: var(--surface); border-radius: var(--radius-lg); padding: var(--space-4) var(--space-4) 14px;
  box-shadow: var(--shadow-card); position: relative; overflow: hidden;
}

/* sd-hd 卡头方案 C：贴着卡片顶部圆角、和卡片同宽的色块 */
.auth-hd {
  margin: calc(-1 * var(--space-4)) calc(-1 * var(--space-4)) var(--space-3); padding: 11px var(--space-4);
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-2);
  font-size: var(--fs-title); line-height: 22px; font-weight: 600;
  background: var(--hd-bg); color: var(--hd-ink);
}
.auth-hd .ti { display: inline-flex; align-items: center; gap: var(--space-2); min-width: 0; }
.auth-hd .ico { flex-shrink: 0; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; }
.auth-hd .ico img { width: 18px; height: 18px; }
.auth-hd .lab {
  flex-shrink: 0; display: inline-flex; align-items: center; height: 22px; padding: 0 9px; border-radius: var(--radius-pill);
  font-size: var(--fs-xs); font-weight: 500; background: var(--hd-tag-bg); color: var(--hd-tag-ink); white-space: nowrap;
}
.auth-hd + .auth-row { margin-top: -2px; }
/* 卡头配色：t-neutral / t-brand / soft t-green / soft t-void / soft t-red */
.auth-card.is-neutral { --hd-bg: var(--surface-2); --hd-ink: var(--ink); --hd-tag-bg: var(--green-soft); --hd-tag-ink: var(--green-ink); }
.auth-card.is-brand { --hd-bg: var(--brand-soft); --hd-ink: var(--brand-strong); --hd-tag-bg: var(--surface); --hd-tag-ink: var(--brand-strong); }
.auth-card.is-green { --hd-bg: var(--green-tint); --hd-ink: var(--green-ink); --hd-tag-bg: var(--surface); --hd-tag-ink: var(--green-ink); }
.auth-card.is-void { --hd-bg: var(--void-tint); --hd-ink: var(--ink-2); --hd-tag-bg: var(--surface); --hd-tag-ink: var(--muted); }
/* #ffe1de 取自设计系统 bundle.css 的 .soft.t-red，theme.css 没有对应变量 */
.auth-card.is-red { --hd-bg: #ffe1de; --hd-ink: var(--red-ink); --hd-tag-bg: var(--red); --hd-tag-ink: var(--on-brand); }

/* sd-row / sd-meta / sd-sep / 卡内正文 */
.auth-row { display: flex; justify-content: space-between; gap: var(--space-3); font-size: var(--fs-body); line-height: 21px; padding: 5px 0; }
.auth-row .k { color: var(--muted); flex-shrink: 0; }
.auth-row .v { text-align: right; word-break: break-all; }
.auth-meta { color: var(--muted); font-size: var(--fs-xs); line-height: 18px; margin-top: var(--space-2); }
.auth-sep { border-top: 1px dashed var(--line); margin: 6px 0; }
.auth-text { margin: 0; font-size: var(--fs-body); line-height: 22px; color: var(--ink-2); }

/* sd-callout */
.auth-callout { border-radius: var(--radius-sm); padding: var(--space-2) var(--space-3); font-size: var(--fs-sm); line-height: 20px; }
.auth-callout.is-yellow { background: var(--yellow-soft); color: var(--yellow-ink); }
.auth-callout.is-red { background: var(--red-soft); color: var(--red-ink); }
.auth-callout.is-green { background: var(--green-soft); color: var(--green-ink); }
.auth-callout.is-plain { background: var(--surface-2); color: var(--ink); }

/* sd-btn / sd-btns */
.auth-btns { display: flex; flex-direction: column; gap: var(--space-2); margin-top: 14px; }
.auth-btn {
  flex: 1; height: 38px; padding: 0 var(--space-3); border-radius: var(--radius-sm); border: 1px solid var(--line);
  background: var(--surface); color: var(--ink); font: inherit; font-size: var(--fs-body); line-height: 1; cursor: pointer;
  white-space: nowrap; -webkit-tap-highlight-color: transparent;
}
.auth-btn.is-primary { background: var(--brand); border-color: var(--brand); color: var(--on-brand); font-weight: 600; }
.auth-btn.is-primary:active:not(:disabled) { background: var(--brand-strong); border-color: var(--brand-strong); }
.auth-btn.is-ghost { border-color: var(--brand); color: var(--brand); background: var(--surface); border-radius: var(--radius-pill); }
.auth-btn.is-block { flex: none; width: 100%; }
.auth-btn:disabled { cursor: default; }
.auth-btn:focus-visible { outline: 2px solid var(--info); outline-offset: 2px; }

/* sd-chips / sd-chip：示例问题，仅展示 */
.auth-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.auth-chip { flex-shrink: 0; font-size: var(--fs-xs); line-height: 18px; padding: 6px var(--space-3); border-radius: var(--radius-pill); background: var(--brand-soft); color: var(--brand); }

/* sd-bubble */
.auth-bubble {
  max-width: 85%; padding: 10px 14px; border-radius: var(--radius-bubble); font-size: var(--fs-title); line-height: 23px;
  background: var(--surface); box-shadow: var(--shadow-card); word-break: break-word;
}
.auth-bubble.is-bot { border-bottom-left-radius: 6px; }
.auth-bubble.is-user { background: var(--brand); color: var(--on-brand); border-bottom-right-radius: 6px; box-shadow: none; }
</style>
