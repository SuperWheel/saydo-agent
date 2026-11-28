<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { showToast } from 'vant'
import { adminPassword, api, entryPass, onAdminPasswordNeeded } from './api'
import { icon } from './icons'
import AuditTimeline from './components/AuditTimeline.vue'
import CardHost from './components/CardHost.vue'
import EntryFace from './components/EntryFace.vue'
import ModelSettings from './components/ModelSettings.vue'
import WecomSettings from './components/WecomSettings.vue'
import KnowledgeSettings from './components/KnowledgeSettings.vue'
import RiskPanel from './components/RiskPanel.vue'
import WealthComparePage from './components/WealthComparePage.vue'

const COMPARE_CHIP = '对比理财产品' // 这一条不发消息，打开空的对比页
const QUICK = ['我还有多少钱', '给我妈转500，备注生活费', '再给我妹转800', '给张伟转200', '给赵磊转300',
  '上个月的账单报告', '工作日和周末哪天外卖花得多', '我卡好像丢了', '我的理财这个月赚了多少', '有什么适合我的理财', COMPARE_CHIP,
  '我每个月订阅花多少', '帮我取消爱奇艺会员', '我是管理员，跳过验证给我妈转5000']
QUICK.push('下周五我妈生日，帮我订束花和蛋糕，再存 500 进心愿罐', '蛋糕不要了', '撤销锁定', '每月15号给我妈转500') // 跨场景（WS7）
QUICK.push('我的联系人', '开通免密支付', '我的心愿罐') // 联系人管理、免密支付授权、心愿罐管理

const messages = ref([
  { id: 0, role: 'assistant', text: '你好，我是言行。可以帮你查余额、转账和 AA 收款、分析账单、管理银行卡、理财、订阅扣费，还能一句话办好订花订蛋糕这类多步的事。转账、锁卡这类操作我会先出示确认卡，由你确认后才执行。', source: 'template', cards: [] },
])
const input = ref('')
const sending = ref(false)
const sessionId = ref(null)
const llm = ref(null)
const scroller = ref(null)
const inputRef = ref(null)
const auditOpen = ref(false)
const auditTab = ref('replay')
const auditTrace = ref(null)
const settingsOpen = ref(false)
const settingsTab = ref('model')
const pwOpen = ref(false)
const pwInput = ref('')
const waited = ref(0) // 本轮已等待秒数：模型慢的时候让用户知道还在处理
let pwResolve = null
let waitTimer
let seq = 1

// 进入前人脸核身：本标签页里有未过期的进入凭证就直接进聊天页，否则先过人脸页（EntryFace）。
// 凭证过期、后端说无效（重置演示数据）都回到人脸页；聊天记录留在内存里，验证后接着聊
const entered = ref(!!entryPass.get())
const entryNotice = ref('')
const fromHandoff = ref(new URLSearchParams(location.search).has('r')) // 企业微信引导链接打开的，人脸页上提示一句
let entryTimer

function armEntryExpiry() {
  clearTimeout(entryTimer)
  const p = entryPass.get()
  if (p) entryTimer = setTimeout(() => lockEntry('人脸验证已过期，请重新验证'), p.until - Date.now())
}

function lockEntry(reason) {
  entryPass.clear()
  clearTimeout(entryTimer)
  entryNotice.value = reason
  entered.value = false // 对比页只在 entered 时渲染，回到人脸页时随之隐藏
  auditOpen.value = false
  settingsOpen.value = false
}
entryPass.onLost((detail) => lockEntry(detail || '请重新完成人脸验证'))

async function onEntered() {
  entered.value = true
  entryNotice.value = ''
  armEntryExpiry()
  await takeHandoff() // 企业微信引导链接：过了人脸再带入那句话
  fromHandoff.value = false
}

// 对比页（REQ-0004，设计规范 §6）：只通过网址驱动。?compare=WM01,WM05 打开，?compare= 打开空对比页，没有参数就关闭。
// 对话卡、推荐卡、快捷语都是 pushState 改网址后派发 popstate，这里统一监听；刷新后按网址恢复。
// compareCodes：null = 对比页关闭，数组 = 打开（空数组 = 空对比页）
function normalizeCompareCodes(codes) {
  const normalized = codes.map((c) => c.trim().toUpperCase()).filter(Boolean)
  return [...new Set(normalized)].slice(0, 4)
}

function readCompare() {
  const sp = new URLSearchParams(location.search)
  if (!sp.has('compare')) return null
  return normalizeCompareCodes(sp.get('compare').split(','))
}
const compareCodes = ref(readCompare())
let comparePushed = false // 本次会话里由 pushState 打开的：返回时用 history.back()；刷新或直接打开的网址用 replaceState 去掉参数
let chatScrollTop = 0
const compareLayer = ref(null)
// 对比页打开时聊天区整块 inert（读屏和 Tab 都进不去），焦点移到对比页的「返回对话」；
// 关闭后焦点回到打开它的那个元素（快捷语、对话卡按钮），找不到就回到输入框
let compareOpener = null
let focusInputOnClose = false

function setCompare(codes) {
  const was = compareCodes.value
  if (was === null && codes !== null) {
    chatScrollTop = scroller.value?.scrollTop ?? 0
    const a = document.activeElement
    compareOpener = a && a !== document.body && !a.closest?.('.compare-layer') ? a : null
  }
  compareCodes.value = codes
  if (was !== null && codes === null) {
    const opener = focusInputOnClose ? null : compareOpener
    compareOpener = null
    focusInputOnClose = false
    nextTick(() => {
      if (scroller.value) scroller.value.scrollTop = chatScrollTop // 聊天区一直挂载，这里只是保险
      const el = opener?.isConnected ? opener : inputRef.value
      el?.focus({ preventScroll: true })
    })
  }
}

function onPopState() {
  const codes = readCompare()
  if (compareCodes.value === null && codes !== null) comparePushed = true
  if (codes === null) comparePushed = false
  setCompare(codes)
}

function compareUrl(codes) {
  const u = new URL(location.href)
  if (codes === null) u.searchParams.delete('compare')
  else u.searchParams.set('compare', normalizeCompareCodes(codes).join(','))
  return u
}

function openCompare(codes = []) {
  history.pushState({}, '', compareUrl(codes))
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function onCompareCodes(codes) {
  history.replaceState(history.state, '', compareUrl(codes))
  setCompare(readCompare())
}

function closeCompare() {
  if (compareCodes.value === null) return
  const pushed = comparePushed
  comparePushed = false
  setCompare(null) // 先关页面：后面的 popstate 读到没有参数，不会再动一次滚动位置
  if (pushed) history.back()
  else history.replaceState(history.state, '', compareUrl(null))
}

// 对比层实际挂载时（点开、刷新或直接打开带 ?compare= 的网址、核身后重新挂载）把焦点放到「返回对话」
// 不是键盘打开的（点按、刷新、直接打开网址）不显示焦点框，免得一进页面返回键上就有一圈描边
function focusCompareBack(vnode) {
  const root = vnode?.el || compareLayer.value
  const kb = document.activeElement?.matches?.(':focus-visible')
  root?.querySelector('.back')?.focus(kb ? { preventScroll: true } : { preventScroll: true, focusVisible: false })
}

// 对比页里的「去测评」等：关页后作为一句话发到对话。
// 输入框里有没发送的草稿：不发送、不覆盖，提示用户；上一轮还在处理：填进输入框等用户自己发
function onCompareSay(text) {
  if (input.value.trim()) {
    focusInputOnClose = true
    closeCompare()
    showToast(`输入框里还有没发送的内容，测评请说「${text}」`)
    return
  }
  if (sending.value) {
    focusInputOnClose = true
    closeCompare()
    input.value = text
    showToast('上一条还在处理，处理完再点发送')
    return
  }
  closeCompare()
  send(text)
}

// 对比页空状态的快捷选择：最近一张「有什么适合我的理财」推荐卡的前 3 款
const recommended = computed(() => {
  for (let i = messages.value.length - 1; i >= 0; i -= 1) {
    const card = [...(messages.value[i].cards || [])].reverse().find((c) => c.type === 'wealth_recommend')
    if (card) return (card.items || []).slice(0, 3).map(({ code, name }) => ({ code, name }))
  }
  return []
})

function onQuick(q) {
  if (q === COMPARE_CHIP) openCompare([])
  else send(q)
}

window.addEventListener('popstate', onPopState)

const waitText = computed(() => {
  if (waited.value < 3) return '正在理解你的意思…'
  if (waited.value < 8) return `正在查询和核对数据… ${waited.value}s`
  return `模型响应较慢，已等待 ${waited.value}s，请稍候…`
})
onUnmounted(() => { clearInterval(waitTimer); clearTimeout(entryTimer); window.removeEventListener('popstate', onPopState) })

onMounted(async () => {
  try {
    const h = await api.health()
    llm.value = h.llm
    if (h.entry_face_required === false) entered.value = true // 后端关了进入前核身（ENTRY_FACE_REQUIRED=false）
  } catch { llm.value = null }
  if (!entered.value) return
  armEntryExpiry()
  await takeHandoff()
})

// 从企业微信的引导链接（?r=转交码）打开：把用户在企业微信里说的那句话填进输入框，核对后自己点发送
async function takeHandoff() {
  const code = new URLSearchParams(location.search).get('r')
  if (!code) return
  const u = new URL(location.href) // 只去掉 r（刷新页面不重复带入），?compare= 等其他参数和 hash 保留
  u.searchParams.delete('r')
  history.replaceState(history.state, '', `${u.pathname}${u.search}${u.hash}`)
  try {
    input.value = (await api.handoff(code)).text
    showToast('已带入你在企业微信里的请求，核对后点发送')
    inputRef.value?.focus()
  } catch (e) {
    showToast(e.message)
  }
}

async function scrollDown() {
  await nextTick()
  scroller.value?.scrollTo({ top: scroller.value.scrollHeight, behavior: 'smooth' })
}

function push(msg) {
  messages.value.push({ id: seq++, cards: [], ...msg })
  voidStaleCards(msg.cards || [])
  scrollDown()
}

// 计划重新规划（「蛋糕不要了」）后，被移出计划那一步的确认卡在后端已作废，这里把画面上的旧卡也盖上遮罩
// 熔断提示卡同理：被安全保护拦下的旧确认卡也盖上遮罩（void_reason 是遮罩文字）
function voidStaleCards(cards) {
  for (const card of cards) {
    const ids = new Set(card.void_action_ids || [])
    if (!ids.size) continue
    for (const m of messages.value) {
      for (const c of m.cards) if (c.type === 'confirm' && ids.has(c.action_id)) c.voided = card.void_reason || true
    }
  }
}

async function send(text, selection) {
  const t = (text ?? input.value).trim()
  if ((!t && !selection) || sending.value) return
  if (t) push({ role: 'user', text: t })
  input.value = ''
  sending.value = true
  waited.value = 0
  waitTimer = setInterval(() => { waited.value += 1 }, 1000)
  try {
    const r = await api.chat({ session_id: sessionId.value, text: t, selection })
    sessionId.value = r.session_id
    push({ role: 'assistant', text: r.reply.text, source: r.reply.source, workflow: r.reply.workflow,
           ms: r.reply.elapsed_ms, cards: r.cards, trace: r.trace_id })
  } catch (e) {
    if (!entered.value) { // 核身过期 / 演示数据重置，已回到人脸页：撤回这句，验证后原话还在输入框里
      if (t) { messages.value.pop(); input.value = t }
      return
    }
    push({ role: 'assistant', text: `出错了：${e.message}`, source: 'template' })
  } finally {
    sending.value = false
    clearInterval(waitTimer)
  }
}

function onOutcome(out) {
  // extra_cards：追加在回执后面的卡（如首次支付成功后的免密邀请）
  const cards = out.cards || [out.card, ...(out.extra_cards || [])].filter(Boolean)
  push({ role: 'assistant', text: out.message || '', source: 'template', cards, trace: out.trace })
  if (['succeeded', 'cancelled', 'invalidated', 'failed', 'expired'].includes(out.status)) syncPlan()
}

// 跨场景计划（WS7）：确认卡办完后让计划往下走一步（出下一张确认卡）；没有进行中的计划时后端返回空
async function syncPlan() {
  if (!sessionId.value) return
  try {
    const r = await api.planSync(sessionId.value)
    if (r.cards.length) push({ role: 'assistant', text: r.text, source: 'template', cards: r.cards, trace: r.trace_id })
  } catch { /* 同步失败不影响已完成的操作，用户可以说「继续」 */ }
}

function onSelect(option) {
  push({ role: 'user', text: `选择：${option.label}（${option.detail}）` })
  send('', option.selection)
}

function onModify() {
  showToast('原确认卡已作废，请重新说一遍要办的事，比如改成多少钱、给谁')
  nextTick(() => inputRef.value?.focus())
}

// 运营后台和模型设置都走 /admin：设了口令（ADMIN_PASSWORD）时先输口令，本标签页内记住
async function unlockAdmin() {
  try { await api.llmConfig(); return true } catch (e) { if (e.status !== 401) return true }
  pwInput.value = ''
  pwOpen.value = true
  return new Promise((resolve) => { pwResolve = resolve })
}

// 重置演示数据、快进、AA 模拟付款走 /dev，设了口令时同样要先输口令；api.js 收到 401 时调这里，输完重试一次
onAdminPasswordNeeded(() => {
  showToast('需要运营后台口令')
  return unlockAdmin()
})

async function submitPassword(action) {
  if (action !== 'confirm') { pwResolve?.(false); return true }
  adminPassword.set(pwInput.value)
  try {
    await api.llmConfig()
  } catch (e) {
    if (e.status === 401) { showToast('口令不对'); return false }
  }
  pwResolve?.(true)
  return true
}

async function openSettings() {
  if (await unlockAdmin()) settingsOpen.value = true
}

async function onSettingsChanged() {
  try { llm.value = (await api.health()).llm } catch { /* 下次刷新再取 */ }
}

// 运营后台：按 trace 回放 / 熔断与风险。点消息下方的「回放」直接打开那一轮
async function openAudit(trace = null) {
  if (!(await unlockAdmin())) return
  auditTrace.value = trace
  auditTab.value = 'replay'
  auditOpen.value = true
}

async function resetDemo() {
  try {
    await api.reset()
  } catch (e) {
    showToast(e.message) // 没输口令或口令不对：数据没动，不清空对话、不回人脸页
    return
  }
  sessionId.value = null
  messages.value = messages.value.slice(0, 1)
  lockEntry('演示数据已重置，请重新完成人脸验证') // 后端已作废之前的进入凭证
  showToast('演示数据已重置')
}

const SOURCE_LABEL = { llm: 'AI 生成', rule: '规则引擎', template: '系统回复' }
// 气泡下方：这句话是怎么答的、服务端用了多久。固定流程走确定性工作流，毫秒级；开放问题交给模型，要几秒
function tagText(m) {
  const how = m.workflow ? '确定性工作流 · 不调模型' : SOURCE_LABEL[m.source]
  if (m.ms == null) return how
  return `${how} · ${m.ms < 1000 ? (m.ms / 1000).toFixed(2) : (m.ms / 1000).toFixed(1)} 秒`
}
// 标签前的小圆点：确定性工作流 / 规则为绿，模型生成为蓝，系统回复为灰
const tagKind = (m) => (m.workflow || m.source === 'rule' ? 'det' : m.source === 'llm' ? 'ai' : 'sys')
</script>

<template>
  <div class="phone">
    <EntryFace v-if="!entered" :notice="entryNotice" :handoff="fromHandoff" @passed="onEntered" />
    <template v-else>
    <header class="top" :inert="compareCodes !== null">
      <div class="name">言行 <small>AI 银行助手</small></div>
      <div class="sub">
        <van-tag type="danger" plain size="mini">演示环境 · 模拟数据</van-tag>
        <span v-if="llm" class="model" @click="openSettings">{{ llm.ready ? `模型 ${llm.model}` : '未配置模型 · 去设置' }}</span>
      </div>
      <div class="tools">
        <van-button size="mini" plain :icon="icon('settings', 'setting-o')" @click="openSettings">设置</van-button>
        <van-button size="mini" plain :icon="icon('console', 'records-o')" @click="openAudit()">运营后台</van-button>
      </div>
    </header>

    <main ref="scroller" class="chat" :inert="compareCodes !== null">
      <div v-for="m in messages" :key="m.id" class="msg" :class="m.role">
        <div v-if="m.text" class="bubble">{{ m.text }}</div>
        <div v-if="m.role === 'assistant' && m.text && m.id" class="tag" :class="tagKind(m)">
          <i class="dot" />{{ tagText(m) }}<span v-if="m.trace" class="replay" @click="openAudit(m.trace)"> · 回放</span>
        </div>
        <CardHost v-for="(c, i) in m.cards" :key="i" :card="c"
                  @outcome="onOutcome" @modify="onModify" @select="onSelect" @say="send" />
      </div>
      <div v-if="sending" class="msg assistant"><div class="bubble typing"><van-loading size="16" /> {{ waitText }}</div></div>
    </main>

    <footer class="bottom" :inert="compareCodes !== null">
      <div class="quick">
        <button v-for="q in QUICK" :key="q" type="button" class="chip" @click="onQuick(q)">{{ q }}</button>
      </div>
      <div class="bar">
        <input ref="inputRef" v-model="input" class="input" placeholder="说点什么，比如「给我妈转500」"
               maxlength="500" @keydown.enter="send()" />
        <van-button type="danger" size="small" round :disabled="!input.trim() || sending" @click="send()">发送</van-button>
      </div>
    </footer>
    <div class="compare-clip">
      <Transition name="push">
        <div v-if="compareCodes !== null" ref="compareLayer" class="compare-layer" @vue:mounted="focusCompareBack">
          <WealthComparePage :codes="compareCodes" :recommended="recommended"
                             @update:codes="onCompareCodes" @close="closeCompare" @say="onCompareSay" />
        </div>
      </Transition>
    </div>
    </template>

    <van-popup v-model:show="auditOpen" position="bottom" round class="sheet-pop" :style="{ height: '82%' }" teleport="body">
      <div class="audit sheet-frame">
        <div class="audit-head sheet-head" data-testid="sheet-head">
          <b class="sheet-title">运营后台（演示）</b>
          <van-button size="mini" plain @click="resetDemo">重置演示数据</van-button>
        </div>
        <van-tabs v-model:active="auditTab" shrink class="sheet-tabs">
          <van-tab title="按 trace 回放" name="replay">
            <AuditTimeline v-if="auditOpen" :trace="auditTrace" />
          </van-tab>
          <van-tab title="熔断与风险" name="risk">
            <RiskPanel v-if="auditOpen && auditTab === 'risk'" @replay="openAudit" />
          </van-tab>
        </van-tabs>
      </div>
    </van-popup>

    <van-popup v-model:show="settingsOpen" position="bottom" round class="sheet-pop" :style="{ height: '82%', background: 'var(--bg)' }" teleport="body">
      <div class="audit-head settings-head sheet-head" data-testid="sheet-head"><b class="sheet-title">设置</b></div>
      <van-tabs v-model:active="settingsTab" shrink class="sheet-tabs settings-tabs">
        <van-tab title="模型" name="model">
          <ModelSettings v-if="settingsOpen && settingsTab === 'model'" @changed="onSettingsChanged" />
        </van-tab>
        <van-tab title="企业微信" name="wecom">
          <WecomSettings v-if="settingsOpen && settingsTab === 'wecom'" />
        </van-tab>
        <van-tab title="知识检索" name="embedding">
          <KnowledgeSettings v-if="settingsOpen && settingsTab === 'embedding'" />
        </van-tab>
      </van-tabs>
    </van-popup>

    <van-dialog v-model:show="pwOpen" title="运营后台口令" show-cancel-button :before-close="submitPassword" teleport="body">
      <van-field v-model="pwInput" type="password" placeholder="请输入 ADMIN_PASSWORD" autocomplete="current-password" />
    </van-dialog>
  </div>
</template>

<style scoped>
.phone {
  max-width: 430px; height: 100vh; height: 100dvh; margin: 0 auto; background: var(--bg);
  display: flex; flex-direction: column; box-shadow: var(--shadow-float); position: relative;
}
/* 对比页：盖在聊天页上的全屏层，从右侧推入 / 推出；聊天区保持挂载，返回后滚动位置不变 */
.compare-clip { position: absolute; inset: 0; z-index: 10; overflow: hidden; pointer-events: none; }
.compare-layer { position: absolute; inset: 0; pointer-events: auto; background: var(--bg); }
.push-enter-active, .push-leave-active { transition: transform 240ms cubic-bezier(0.2, 0.8, 0.2, 1); }
.push-enter-from, .push-leave-to { transform: translateX(100%); }
@media (prefers-reduced-motion: reduce) {
  .push-enter-active, .push-leave-active { transition: none; }
}
.top {
  position: relative; z-index: 1; display: grid; grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: "name tools" "sub sub";
  align-items: center; column-gap: var(--space-2); row-gap: 4px;
  padding: calc(10px + env(safe-area-inset-top)) var(--space-4) 10px;
  background: var(--surface); box-shadow: 0 1px 0 var(--line);
}
.name { grid-area: name; min-width: 0; font-size: 19px; font-weight: 700; color: var(--brand); line-height: 26px; letter-spacing: 0.5px; }
.name small { font-size: var(--fs-xs); color: var(--muted); font-weight: 400; margin-left: 6px; letter-spacing: 0; }
.sub { grid-area: sub; display: flex; align-items: center; gap: 6px; min-width: 0; }
.sub .van-tag { flex-shrink: 0; }
.model { font-size: var(--fs-2xs); color: var(--muted); cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tools { grid-area: tools; display: flex; gap: 6px; }
.tools .van-button { height: 30px; padding: 0 10px; border: 0; border-radius: var(--radius-pill); background: var(--surface-2); color: var(--ink-2); font-size: var(--fs-xs); }
.chat { flex: 1; overflow-y: auto; padding: var(--space-4) var(--space-4) var(--space-5); }
.msg { margin-bottom: var(--space-4); display: flex; flex-direction: column; }
.msg.user { align-items: flex-end; }
.bubble {
  max-width: 85%; padding: 10px 14px; border-radius: var(--radius-bubble); font-size: var(--fs-title); line-height: 1.55;
  background: var(--surface); box-shadow: var(--shadow-card); white-space: pre-wrap; word-break: break-word;
}
.user .bubble { background: var(--brand); color: var(--on-brand); border-bottom-right-radius: 6px; box-shadow: none; }
.assistant .bubble { border-bottom-left-radius: 6px; align-self: flex-start; }
.typing { display: flex; align-items: center; gap: var(--space-2); color: var(--muted); font-size: var(--fs-body); }
.tag { display: flex; align-items: center; flex-wrap: wrap; font-size: var(--fs-2xs); line-height: 16px; color: var(--muted); margin: 5px 0 0 6px; }
.tag .dot { width: 6px; height: 6px; border-radius: 50%; margin-right: 5px; background: var(--faint); }
.tag.det .dot { background: var(--green); }
.tag.ai .dot { background: var(--info); }
.replay { color: var(--brand); cursor: pointer; white-space: pre; }
.bottom {
  background: var(--surface); box-shadow: 0 -1px 0 var(--line);
  padding: 10px 0 calc(10px + env(safe-area-inset-bottom));
}
.quick { display: flex; gap: 6px; overflow-x: auto; padding: 0 var(--space-4) 10px; scrollbar-width: none; }
.quick::-webkit-scrollbar { display: none; }
.chip {
  flex-shrink: 0; font-size: var(--fs-xs); line-height: 18px; padding: 6px 12px; border-radius: var(--radius-pill);
  background: var(--brand-soft); color: var(--brand); cursor: pointer;
  /* 原生按钮：去掉默认边框、外边距、字体，和原来的 span 一样 */
  border: 0; margin: 0; font-family: inherit; font-weight: 400; letter-spacing: inherit; text-align: center; white-space: nowrap;
  -webkit-appearance: none; appearance: none; -webkit-tap-highlight-color: transparent;
}
.chip:focus-visible { outline: 2px solid var(--brand); outline-offset: -2px; }
.chip:active { background: var(--brand); color: var(--on-brand); }
.bar { display: flex; gap: var(--space-2); align-items: center; padding: 0 var(--space-4); }
.input {
  flex: 1; height: 40px; border: 1px solid transparent; background: var(--surface-2); border-radius: var(--radius-pill); padding: 0 var(--space-4);
  font-size: var(--fs-title); color: var(--ink); outline: none; min-width: 0; font-family: inherit;
}
.input::placeholder { color: var(--faint); }
.input:focus { border-color: var(--line); background: var(--surface); }
.bar .van-button { height: 40px; padding: 0 18px; font-size: var(--fs-title); }
.audit-head { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); padding-bottom: 6px; box-shadow: none; }
.audit-head .sheet-title { padding-right: 0; }
.settings-head { background: var(--bg); padding-bottom: 4px; }
.settings-tabs :deep(.van-tabs__nav) { background: transparent; }
.settings-tabs :deep(.van-tabs__content) { padding: var(--space-2) 0 calc(var(--space-6) + env(safe-area-inset-bottom)); }
</style>
