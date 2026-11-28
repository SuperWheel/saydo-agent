<script setup>
// 设置 → MCP 连接（REQ-0007 任务 5.1）：比赛版九项模拟服务都已连接。点一行进入页签内的详情子页；
// 「断开连接」只弹提示，不改状态、不调接口。设计规范 apps/web/design/req-0007-mcp-settings.md。
// 详情子页压一条返回记录（backstack.sheetEntry），手机返回键 / 浏览器后退先回到列表，再按才关设置弹层。
// 列表和详情的状态只在组件内：切到别的页签或关掉设置时组件卸载，下次进来回到列表。
// focus（REQ-0007 5.2，规范 §6.2）：从对话里的「服务未连接」卡进来时传模块 key，滚到那一行、高亮 2 秒，
// 汇总行下方加一条说明；行徽章仍写已连接（5.1 定九项始终已连接）。不传时和原来一样。
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { showToast } from 'vant'
import { iconUrl } from '../icons'
import { sheetEntry } from '../backstack'
import { MCP_GROUPS, MCP_TOTAL } from '../mcpServices'

const props = defineProps({ focus: { type: String, default: '' }, hasRetry: { type: Boolean, default: false } })
const focusSvc = computed(() => MCP_GROUPS.flatMap((g) => g.services).find((s) => s.key === props.focus) || null)
const lit = ref('') // 正在高亮的那一行
let litTimer = 0

const current = ref(null) // { svc, group }，null 时显示列表
const dir = ref('mcp-fwd') // 切换方向：进入详情向左滑，返回向右滑
const collapsed = reactive({}) // 分组收起状态，只在内存里
const root = ref(null)
const minH = ref(0) // 详情子页最小高度 = 页签内容区可用高度，「断开连接」不满一屏时贴底

let scroller = null // 页签内容区（.van-tabs__content），它负责滚动
let listScroll = 0
let lastSvc = '' // 进入详情时点的那一行，返回后把焦点还给它
let ro = null
const backBtn = ref(null)

const back = sheetEntry(() => leaveDetail())

function measure() {
  if (!scroller) return
  const cs = getComputedStyle(scroller)
  minH.value = Math.max(0, scroller.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom))
}

onMounted(() => {
  scroller = root.value?.closest('.van-tabs__content') || null
  if (scroller) scroller.scrollTop = 0 // 滚动容器是各页签共用的，全新挂载时不继承别的页签滚到的位置
  measure()
  if (scroller && typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(measure)
    ro.observe(scroller)
  }
  if (focusSvc.value) locate(focusSvc.value.key)
})

// 滚到目标行（只滚页签内容区，不带动弹层），下一帧加高亮类让背景 200ms 淡入，2 秒后去掉、200ms 淡出
function locate(key) {
  const row = root.value?.querySelector(`.list .svc[data-svc="${key}"]`)
  if (!row) return
  if (scroller) {
    const r = row.getBoundingClientRect()
    const c = scroller.getBoundingClientRect()
    scroller.scrollTop += r.top - c.top - Math.max(0, (scroller.clientHeight - r.height) / 2)
  }
  requestAnimationFrame(() => { lit.value = key })
  litTimer = setTimeout(() => { lit.value = '' }, 2200)
}

onBeforeUnmount(() => {
  clearTimeout(litTimer)
  ro?.disconnect()
  back.close()
})

function openDetail(svc, group) {
  listScroll = scroller?.scrollTop || 0
  lastSvc = svc.key
  dir.value = 'mcp-fwd'
  current.value = { svc, group }
  back.open()
  nextTick(() => {
    if (scroller) scroller.scrollTop = 0
    backBtn.value?.focus({ preventScroll: true }) // 原来那一行已卸载，焦点放到返回按钮
  })
}

// 返回列表：点「‹ MCP 连接」或按返回键（backstack 回调）都走这里
function leaveDetail() {
  if (!current.value) return
  dir.value = 'mcp-back'
  current.value = null
  back.close()
  nextTick(() => {
    if (scroller) scroller.scrollTop = listScroll
    root.value?.querySelector(`.list .svc[data-svc="${lastSvc}"]`)?.focus({ preventScroll: true })
  })
}

function disconnect() {
  showToast('由于模拟需要，暂不支持断开')
}
</script>

<template>
  <div ref="root" class="mcp" data-testid="mcp-settings">
    <Transition :name="dir">
      <section v-if="!current" key="list" class="pane list" data-testid="mcp-list">
        <div class="summary">
          <div class="sum-row">
            <span class="sum">已连接 <span class="num">{{ MCP_TOTAL }}/{{ MCP_TOTAL }}</span></span>
            <van-tag plain size="medium">比赛模拟</van-tag>
          </div>
          <span class="caption">九项服务都已连接，可以直接开始办理业务。</span>
          <p v-if="focusSvc" class="callout" role="status" data-testid="mcp-focus-note">
            {{ focusSvc.name }}服务已在演示后台暂停。比赛版设置页不提供重新连接，{{ hasRetry ? '恢复后回到对话会自动重新查询。' : '恢复后请回到对话重新发起。' }}
          </p>
        </div>

        <div v-for="g in MCP_GROUPS" :key="g.key" class="group">
          <div class="grp">
            <h3 class="grp-name">{{ g.name }}</h3>
            <button type="button" class="fold" :aria-expanded="!collapsed[g.key]" :aria-controls="`mcp-grp-${g.key}`"
                    :aria-label="`${collapsed[g.key] ? '展开' : '收起'}${g.name}，${g.services.length} 项已连接`"
                    @click="collapsed[g.key] = !collapsed[g.key]">
              {{ g.services.length }} 项已连接 · {{ collapsed[g.key] ? '展开' : '收起' }}
              <svg :class="{ down: collapsed[g.key] }" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                <path d="M2 6.5L5 3.5l3 3" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </div>
          <div v-show="!collapsed[g.key]" :id="`mcp-grp-${g.key}`" class="rows">
            <button v-for="s in g.services" :key="s.key" type="button" class="svc" :class="{ focus: lit === s.key }" :data-svc="s.key"
                    :aria-label="`${s.name}，已连接，查看详情`" @click="openDetail(s, g)">
              <img :src="iconUrl(s.icon)" alt="">
              <span class="tx"><b>{{ s.name }}</b><span>{{ s.brief }}</span></span>
              <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                <path d="M5 3l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
          </div>
        </div>

        <div class="group">
          <div class="grp"><h3 class="grp-name">可连接</h3></div>
          <p class="empty">比赛版只提供这九项模拟服务，没有其他可连接的服务。</p>
        </div>
      </section>

      <section v-else :key="current.svc.key" class="pane detail" data-testid="mcp-detail"
               :style="minH ? { minHeight: `${minH}px` } : null">
        <button ref="backBtn" type="button" class="back" @click="leaveDetail">
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path d="M9 3L5 7l4 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
          </svg>MCP 连接
        </button>

        <div class="head">
          <img :src="iconUrl(current.svc.icon)" alt="">
          <div class="head-tx">
            <div class="title-row">
              <h2 class="name">{{ current.svc.name }}</h2>
              <van-tag plain type="success" size="medium">已连接</van-tag>
            </div>
            <span class="caption">{{ current.group.name }} · 比赛模拟</span>
          </div>
        </div>

        <div class="secs">
          <div class="sec">
            <h3>提供的数据</h3>
            <p>{{ current.svc.data }}</p>
          </div>
          <div class="sec">
            <h3>言行怎样使用</h3>
            <p>{{ current.svc.usage }}</p>
          </div>
          <div class="sec">
            <h3>用在这些业务</h3>
            <div v-if="current.svc.scenes.length" class="chips">
              <span v-for="t in current.svc.scenes" :key="t" class="chip">{{ t }}</span>
            </div>
            <p v-else class="none">暂未用于业务</p>
          </div>
        </div>

        <p class="meta">数据来自项目内的模拟服务，不接入第三方账号。</p>

        <button type="button" class="off" @click="disconnect">断开连接</button>
      </section>
    </Transition>
  </div>
</template>

<style scoped>
/* 页签内容区上 8、左右 0（App.vue .settings-tabs）。每个子页自己留左右 16；列表再补上 4，与页签间距 12（同账号页） */
.mcp { position: relative; overflow-x: hidden; overflow-x: clip; }
.pane { box-sizing: border-box; display: flex; flex-direction: column; padding: 0 var(--space-4); }
.list { gap: var(--space-5); padding-top: var(--space-1); }
.detail { gap: var(--space-3); }

/* 汇总行 */
.summary { display: flex; flex-direction: column; gap: var(--space-1); margin: 0 var(--space-1); }
.sum-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); }
.sum { font-size: var(--fs-body); line-height: 21px; font-weight: 600; color: var(--ink); }
.num { font-variant-numeric: tabular-nums; }
.caption { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.callout {
  margin: var(--space-2) 0 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm);
  background: var(--yellow-tint); color: var(--yellow-ink); font-size: var(--fs-sm); line-height: 20px;
}

/* 分组 */
.grp { display: flex; align-items: baseline; justify-content: space-between; margin: 0 var(--space-1) var(--space-2); }
.grp-name { margin: 0; font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); }
.fold {
  display: inline-flex; align-items: center; gap: 2px; padding: 0; border: 0; background: none;
  font: inherit; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); cursor: pointer;
}
.fold svg { transition: transform 0.2s ease-out; }
.fold svg.down { transform: rotate(180deg); }
.rows { background: var(--surface); border-radius: var(--radius-md); overflow: hidden; }
.empty {
  margin: 0; padding: 14px var(--space-4); background: var(--surface); border-radius: var(--radius-md);
  font-size: var(--fs-sm); line-height: 20px; color: var(--muted);
}

/* 服务行：整行是按钮 */
.svc {
  width: 100%; height: 68px; box-sizing: border-box; display: flex; align-items: center; gap: var(--space-3);
  padding: 0 var(--space-3) 0 var(--space-4); border: 0; margin: 0; background: var(--surface);
  font: inherit; color: var(--ink); text-align: left; cursor: pointer; box-shadow: inset 0 -1px 0 var(--line-soft);
  -webkit-tap-highlight-color: transparent; transition: background-color 0.2s ease-out;
}
.svc.focus { background: var(--brand-soft); }
.svc:last-child { box-shadow: none; }
.svc:active { background: var(--surface-2); }
.svc:focus-visible, .fold:focus-visible, .back:focus-visible, .off:focus-visible { outline: 2px solid var(--info); outline-offset: -2px; }
.svc img { flex: none; width: 44px; height: 44px; border-radius: 10px; box-shadow: 0 0 0 1px rgba(20, 30, 50, 0.06); }
.svc .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.svc b { font-size: var(--fs-title); line-height: 22px; font-weight: 600; }
.svc .tx span { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.svc svg { flex: none; color: var(--faint); }

/* 详情子页 */
.back {
  align-self: flex-start; display: inline-flex; align-items: center; gap: 2px; height: 32px; padding: 0; border: 0;
  background: none; font: inherit; font-size: var(--fs-body); color: var(--brand); cursor: pointer;
}
.back:active { color: var(--brand-strong); }
.head { display: flex; align-items: center; gap: 14px; margin: 0 var(--space-1) var(--space-1); }
.head img { flex: none; width: 64px; height: 64px; border-radius: 14px; }
.head-tx { min-width: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.title-row { display: flex; align-items: center; gap: var(--space-2); }
.name { margin: 0; font-size: var(--fs-sheet); line-height: 24px; font-weight: 600; color: var(--ink); }
.secs { background: var(--surface); border-radius: var(--radius-md); overflow: hidden; }
.sec { padding: var(--space-3) var(--space-4); box-shadow: inset 0 -1px 0 var(--line-soft); }
.sec:last-child { box-shadow: none; }
.sec h3 { margin: 0 0 var(--space-1); font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); }
.sec p { margin: 0; font-size: var(--fs-body); line-height: 21px; color: var(--ink); }
.sec p.none { font-size: var(--fs-sm); line-height: 20px; color: var(--muted); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: var(--space-1); }
.chip { font-size: var(--fs-xs); line-height: 18px; padding: 6px var(--space-3); border-radius: var(--radius-pill); background: var(--brand-soft); color: var(--brand); }
.meta { margin: 0 var(--space-1); font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.off {
  flex: none; margin-top: auto; width: 100%; height: 44px; border: 0; border-radius: var(--radius-sm); background: var(--surface);
  font: inherit; font-size: var(--fs-body); color: var(--red-ink); cursor: pointer; -webkit-tap-highlight-color: transparent;
}
.off:active { background: var(--red-soft); }

/* 列表 ↔ 详情：左右滑 200ms ease-out，离开的子页叠在上面滑走 */
.mcp-fwd-enter-active, .mcp-fwd-leave-active, .mcp-back-enter-active, .mcp-back-leave-active { transition: transform 0.2s ease-out; }
.mcp-fwd-leave-active, .mcp-back-leave-active { position: absolute; top: 0; left: 0; right: 0; }
.mcp-fwd-enter-from, .mcp-back-leave-to { transform: translateX(100%); }
.mcp-fwd-leave-to, .mcp-back-enter-from { transform: translateX(-100%); }
@media (prefers-reduced-motion: reduce) {
  .mcp-fwd-enter-active, .mcp-fwd-leave-active, .mcp-back-enter-active, .mcp-back-leave-active, .fold svg, .svc { transition: none; }
}
</style>
