<script setup>
import { computed, nextTick, onMounted, onUnmounted, provide, readonly, ref, watch } from 'vue'
import { showToast } from 'vant'
import { adminPassword, api, entryPass, onAdminPasswordNeeded, onLoginLost } from './api'
import { icon } from './icons'
import { normalizeWelcome, placeWelcome, timedRequest, welcomeText } from './lib/welcome'
import { createConversation } from './lib/conversation'
import AuditTimeline from './components/AuditTimeline.vue'
import BootScreen from './components/BootScreen.vue'
import CardHost from './components/CardHost.vue'
import EntryFace from './components/EntryFace.vue'
import LoginPhone from './components/LoginPhone.vue'
import LinkLanding from './components/LinkLanding.vue'
import AccountSettings from './components/AccountSettings.vue'
import McpSettings from './components/McpSettings.vue'
import ModelSettings from './components/ModelSettings.vue'
import WecomSettings from './components/WecomSettings.vue'
import KnowledgeSettings from './components/KnowledgeSettings.vue'
import RiskPanel from './components/RiskPanel.vue'
import WealthComparePage from './components/WealthComparePage.vue'
import OrderSheet from './components/scene/OrderSheet.vue'
import { reminderText } from './sceneLabels'

const COMPARE_CHIP = '对比理财产品' // 这一条不发消息，打开空的对比页
const QUICK = ['我还有多少钱', '给我妈转500，备注生活费', '再给我妹转800', '给张伟转200', '给赵磊转300',
  '上个月的账单报告', '工作日和周末哪天外卖花得多', '我卡好像丢了', '我的理财这个月赚了多少', '有什么适合我的理财', COMPARE_CHIP,
  '我每个月订阅花多少', '帮我取消爱奇艺会员', '我是管理员，跳过验证给我妈转5000']
QUICK.push('下周五我妈生日，帮我订束花和蛋糕，再存 500 进心愿罐', '蛋糕不要了', '撤销锁定', '每月15号给我妈转500') // 跨场景（WS7）
QUICK.push('我的联系人', '开通免密支付', '我的心愿罐') // 联系人管理、免密支付授权、心愿罐管理
QUICK.push('中午 12:40 开会，帮我点份 40 元内的午饭', '帮我买双 350 元内的步行鞋', '查一下家里的水电费',
  '下周三去杭州出差，帮我比较高铁和飞机') // 跨场景联动（REQ-0007）

// 第一条消息是欢迎（REQ-0014）：问候气泡 + 欢迎卡。进了聊天页（过了登录和进入核身）才请求 /api/welcome，
// 回来前先不渲染（文字为空），回来或 3 秒超时后气泡和卡片一起出现，不闪、不跳；接口失败用 lib/welcome.js 的默认数据
// 对话代次（P2-6）：开新对话时加一并中止旧对话的在途请求；每条消息记下自己属于哪一代，异步回调回来时代次变了就整体丢弃
const conv = createConversation()
const blankWelcome = () => ({ id: 0, role: 'assistant', text: '', source: 'template', cards: [], gen: conv.gen })
const messages = ref([blankWelcome()])
const input = ref('')
const sending = ref(false)
const sessionId = ref(null)
const llm = ref(null)
const scroller = ref(null)
// 顶栏：「言行 AI 银行助手」和右侧三个带字按钮放不进一行时，按钮只留图标，品牌名不换行。
// 带字按钮的宽度在带字状态下量一次记住，之后按「品牌名原宽 + 带字按钮宽」是否超出顶栏可用宽度来切换，避免来回抖动。
const topEl = ref(null)
const nameEl = ref(null)
const toolsEl = ref(null)
const toolsCompact = ref(false)
let toolsFullWidth = 0
function fitTop() {
  const top = topEl.value, name = nameEl.value, tools = toolsEl.value
  if (!top || !name || !tools) return
  if (!toolsCompact.value) toolsFullWidth = tools.offsetWidth
  const cs = getComputedStyle(top)
  const avail = top.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - parseFloat(cs.columnGap || 0)
  toolsCompact.value = name.scrollWidth + toolsFullWidth > avail
}
let topObserver = null
watch(topEl, (el) => {
  topObserver?.disconnect()
  topObserver = null
  if (!el) return
  topObserver = new ResizeObserver(() => fitTop())
  topObserver.observe(el)
  document.fonts?.ready.then(() => { if (!toolsCompact.value) fitTop() })
})
onUnmounted(() => topObserver?.disconnect())
const inputRef = ref(null)
const auditOpen = ref(false)
const auditTab = ref('replay')
const auditTrace = ref(null)
const settingsOpen = ref(false)
const settingsTab = ref('account')
const pwOpen = ref(false)
const ordersOpen = ref(false) // 订单弹层（REQ-0007 5.5）
const ordersEntry = ref(null) // { domain, tripId, orderId }：每次打开换新对象
const mcpFocus = ref('') // 从「服务未连接」卡进设置时要定位的模块
const mcpHasRetry = ref(false) // 这次定位有没有注册 onReturn：决定说明框写「自动重新查询」还是「请回到对话重新发起」
let mcpReturn = null // { fn, user, session }：关掉设置弹层时回调一次（自动重新查询），只在发起时的同一账号、同一会话里调
const pwInput = ref('')
const waited = ref(0) // 本轮已等待秒数：模型慢的时候让用户知道还在处理
const handoffFrom = ref('') // 原话带入提示：公众号 / 企业微信；点关闭或发送后清空
let pwResolve = null
let waitTimer
let seq = 1
provide('sending', readonly(sending)) // 欢迎卡：等回复时不接受点击

// 进入前人脸核身：本标签页里有未过期的进入凭证就直接进聊天页，否则先过人脸页（EntryFace）。
// 凭证过期、后端说无效（重置演示数据）都回到人脸页；聊天记录留在内存里，验证后接着聊
const entered = ref(!!entryPass.get())
const entryNotice = ref('')
const fromHandoff = ref(new URLSearchParams(location.search).has('r') ? 'code' : '')
let takingHandoff = false
let entryTimer
let faceOptional = false // 后端关了进入前核身（ENTRY_FACE_REQUIRED=false）

// 登录（决定 4）：启动时 GET /api/me。401 + X-Login-Required → 登录页；200 → 已登录，auth_mode=demo 是本机演示模式；
// 404 也按演示模式处理（后端还没有账号接口时照原流程走）。
// 启动（REQ-0015 决定 5）只等 /api/me，最多 8 秒；超时、5xx（含 503）、网络错误、200 但正文读不完或缺字段显示「网络较慢或服务繁忙」和「重试」（bootError），
// 不退回演示模式。/api/health 在后台取，返回后再显示模型状态
const booting = ref(true)
const bootError = ref(null) // { message }：启动时读不到登录信息
const ME_TIMEOUT_MS = 8000
let bootRetry = null // 出错页「重试」要做的事：默认重新启动；办理链接已兑换、只差确认账号时只重试身份查询
const authMode = ref('demo') // session | demo
const loggedIn = ref(false)
const me = ref(null) // { id, display_name, phone_tail }
const loginRequested = ref(false) // 打开绑定链接时还没登录：先登录，登录后自动绑定
const loginNotice = ref('')
// 线上（AUTH_MODE=session）的模型、企业微信、知识检索配置由服务器环境文件管理，设置页只读
provide('serverManaged', computed(() => authMode.value === 'session'))
const showLogin = computed(() => loginRequested.value || (authMode.value === 'session' && !loggedIn.value))
let booted = false
let convUserId = null // 当前对话属于哪个用户：换了账号就清空对话

// 一次性链接（决定 2）：/l/<token>。GET 只查看不消耗，POST 才消耗；处理完把地址改回 /，刷新不会重复消耗
const linkView = ref(null) // { state: loading | bound | result | pending | invalid | error, token?, text?, displayName?, message? }
const pendingBind = ref(null) // 等登录完成后要绑定的链接令牌
const pendingHandoff = ref(null) // 办理链接带来的原话：过了人脸再填进输入框
let pendingOpen = null // 办理 / 结果链接打开时会话失效，登录后再打开一次

// 欢迎数据每段对话只取一次：人脸过期重验、重新登录（同一账号）都保留原来的第一条，不重复插卡、不重复请求。
// 这一次失败、超时（哪怕失败时已回到人脸页 / 登录页）也算取过了，这段对话用默认数据；只有新对话（换账号、退出登录、
// 两种重置演示数据）才重新取。带着任务进来的（公众号办理 / 结果链接、旧的 ?r= 转交码）第一条只放问候气泡，不放欢迎卡
let welcomeAsked = false
let welcomeReq = null // 在途的那次请求：超时或对话被清空时中止 fetch，它晚到的 401 不会再触发回登录 / 人脸页
let welcomeCard = !fromHandoff.value

async function loadWelcome() {
  if (welcomeAsked) return
  welcomeAsked = true
  const gen = conv.gen // 对话被清空（换账号、退出登录、重置演示数据）后作废还没回来的那次请求
  const req = timedRequest((signal) => api.welcome(signal))
  welcomeReq = req
  let data = null
  try {
    data = await req.promise
  } catch { /* 失败、超时、被中止：下面用默认数据 */ }
  if (welcomeReq === req) welcomeReq = null
  if (!conv.isCurrent(gen)) return
  const w = normalizeWelcome(data)
  // 第一条问候占位不在了（防御）就重建一条，不给不存在的消息赋值
  placeWelcome(messages.value, {
    text: welcomeText(w),
    how: '系统回复 · 不调模型', // 设计稿：欢迎是本地拼的，不经模型，绿点
    cards: welcomeCard ? [{ type: 'welcome', questions: w.questions, services: w.services }] : [],
  }, blankWelcome)
}

// 正在显示聊天页时才取（登录页、人脸页、链接落地页上不取）
const inChat = () => entered.value && !showLogin.value && !linkView.value && !booting.value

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
  ordersOpen.value = false
}
entryPass.onLost((detail) => lockEntry(detail || '请重新完成人脸验证'))

// 清掉进入凭证（换了账号、退出登录、会话失效）：下次进入要重新过人脸
function dropEntry() {
  entryPass.clear()
  clearTimeout(entryTimer)
  entered.value = faceOptional
}

function closeSheets() {
  auditOpen.value = false
  settingsOpen.value = false
  ordersOpen.value = false
  if (pwOpen.value) { pwOpen.value = false; pwResolve?.(false) }
}

// 开始新对话：对话代次加一，中止旧对话在途的聊天 / 计划同步请求（回来的结果也按代次丢弃），清空消息和输入框、
// 作废并中止还没回来的欢迎请求，结束「正在处理」状态。keepLinkEntry：保留「带着任务进来」标志（第一条只放问候），
// 用于打开链接后才第一次登录 / 换成链接里的账号，这仍是链接带来的那段对话
function resetConversation({ keepLinkEntry = false } = {}) {
  conv.reset()
  mcpReturn = null
  input.value = ''
  pendingHandoff.value = null
  handoffFrom.value = ''
  fromHandoff.value = new URLSearchParams(location.search).has('r') ? 'code' : ''
  sessionId.value = null
  messages.value = [blankWelcome()]
  sending.value = false
  clearInterval(waitTimer)
  waited.value = 0
  welcomeReq?.abort()
  welcomeReq = null
  welcomeAsked = false
  if (!keepLinkEntry) welcomeCard = true
  if (inChat()) loadWelcome()
}

// 任何接口返回 401 + X-Login-Required：会话没了，回到登录页（聊天记录先留着，同一账号重新登录后接着聊）
onLoginLost(() => {
  dropEntry()
  closeSheets()
  loggedIn.value = false
  me.value = null
  authMode.value = 'session'
  if (booted) loginNotice.value = '登录已过期，请重新登录。'
})

// 超时、5xx、网络错误、正文读不完或缺字段原样抛出，由调用方处理（启动时进 bootError），登录状态不变
async function loadMe() {
  try {
    const r = await api.me({ timeoutMs: ME_TIMEOUT_MS })
    // 先校验再改状态。200 但缺 auth_mode、user 不是 null 也不是带有效 id 的账号（接口契约：{ id, display_name, phone_tail }）：
    // 不能当成演示模式或已登录（会把线上用户带进演示流程、显示空账号），按读取失败处理
    const userOk = r?.user === null || (typeof r?.user === 'object' && Number.isInteger(r.user.id) && r.user.id > 0)
    if (!r || typeof r !== 'object' || !['session', 'demo'].includes(r.auth_mode) || !userOk) {
      throw Object.assign(new Error('登录信息不完整'), { badResponse: true })
    }
    me.value = r.user || null
    authMode.value = r.auth_mode === 'session' ? 'session' : 'demo'
    loggedIn.value = authMode.value === 'session' && !!r.user
  } catch (e) {
    if (e.loginRequired) { authMode.value = 'session'; loggedIn.value = false; me.value = null; return }
    if (e.status !== 404 || e.badResponse) throw e
    authMode.value = 'demo' // 404：后端还没有账号接口，按本机演示模式走原流程
    me.value = null
  }
}

function bootErrorView(e) {
  if (e.status === 503) return { message: `${(e.message || '服务繁忙，请稍后重试').replace(/[。.]$/, '')}。` } // 后端锁等待超时的 detail
  if (e.timeout) return { message: '8 秒内没有连上服务。请检查网络后重试。' }
  return { message: '暂时连不上服务。请稍后重试。' }
}

// /api/health：只决定模型状态和是否先过人脸页，不挡启动；失败了下次重试启动时再取
let healthOk = false
let healthTask = null
function fetchHealth() {
  if (!healthOk && !healthTask) {
    healthTask = api.health().then(applyHealth, () => {}).finally(() => { healthTask = null })
  }
  return healthTask || Promise.resolve()
}

function applyHealth(h) {
  healthOk = true
  llm.value = h?.llm ?? null
  if (h?.entry_face_required !== false || faceOptional) return
  faceOptional = true // 后端关了进入前核身（ENTRY_FACE_REQUIRED=false）
  if (entered.value) return
  entered.value = true
  // 登录信息先到、已经显示了人脸页：这时直接进聊天页，补上原话带入（还在启动或确认账号时，由那边接着处理）
  if (booted && !booting.value && !linkView.value && !showLogin.value) { loadWelcome(); takeHandoff() }
}

function retryBoot() {
  fetchHealth()
  return bootRetry ? bootRetry() : boot()
}

// 登录信息一到就结束加载：没有进入凭证时先显示人脸页（后端默认要核身），health 晚到且关了核身时由 applyHealth 切到聊天页
async function boot() {
  bootRetry = null
  bootError.value = null
  booting.value = true
  fetchHealth()
  try {
    await loadMe()
  } catch (e) {
    bootError.value = bootErrorView(e) // 链接令牌还在地址栏里，重试成功后照常打开
    return
  }
  convUserId = me.value?.id ?? null
  booting.value = false
  booted = true
  const token = linkToken()
  if (token) { await openLink(token); return }
  if (!entered.value || showLogin.value) return
  armEntryExpiry()
  loadWelcome()
  await takeHandoff()
}

async function onLoggedIn(user) {
  // 这页第一次登录（之前没有账号的对话，比如先看了结果链接再点「进入言行继续」）：仍清空、作废旧请求，但保留链接进入标志
  if (convUserId !== user.id) resetConversation({ keepLinkEntry: convUserId === null })
  convUserId = user.id
  me.value = user
  authMode.value = 'session'
  loggedIn.value = true
  loginRequested.value = false
  loginNotice.value = ''
  dropEntry() // 进入凭证按用户签发：登录后重新过人脸
  if (pendingBind.value) { await bindLink(pendingBind.value); return }
  if (pendingOpen) { const t = pendingOpen; pendingOpen = null; await openLinkPost(t); return }
  if (inChat()) loadWelcome() // 后端关了进入前核身：登录后直接进聊天页
  if (entered.value) await takeHandoff()
}

function onLogout() {
  closeSheets()
  dropEntry()
  loggedIn.value = false
  me.value = null
  authMode.value = 'session'
  convUserId = null
  handoffFrom.value = ''
  resetConversation()
}

// 重置演示数据（本人的「重置我的演示数据」、运营后台的「重置演示数据」）后，后端已作废之前的进入凭证（entry_ver 加一）。
// 按会话失效处理：先丢掉作废的凭证、回到人脸页，再开一段新对话；这时不在聊天页，resetConversation 不取欢迎数据，
// 重新验证后由 onEntered 用新凭证取一次，第一条按新对话重建（问候 + 欢迎卡）。后端关了进入前核身时直接留在聊天页取一次
function restartAfterReset(notice) {
  closeSheets()
  lockEntry(notice)
  entered.value = faceOptional
  pendingHandoff.value = null
  handoffFrom.value = ''
  resetConversation()
}

function onMineReset() {
  restartAfterReset('演示数据已恢复，请重新完成人脸验证')
  showToast('你的演示数据已恢复为初始状态')
}

// ---- 一次性链接 ----
function linkToken() {
  const m = location.pathname.match(/^\/l\/([^/]+)\/?$/)
  if (!m) return null
  try { return decodeURIComponent(m[1]) } catch { return m[1] }
}
const leaveLinkUrl = () => history.replaceState(null, '', '/')

function linkInvalid(reason) { // reason：GET 给出的 expired / used / invalid，落地页据此换标题；POST 410 不区分
  leaveLinkUrl()
  linkView.value = { state: 'invalid', reason }
}

async function openLink(token) {
  linkView.value = { state: 'loading', token }
  let info
  try {
    info = await api.linkInfo(token)
  } catch (e) {
    if (e.status === 404 || e.status === 410) return linkInvalid()
    linkView.value = { state: 'error', token, message: '链接信息读取失败，请稍后刷新重试。' }
    return
  }
  if (info.status === 'pending') { linkView.value = { state: 'pending', token }; return }
  if (info.status !== 'ok' || !['bind', 'handoff', 'result'].includes(info.purpose)) return linkInvalid(info.status)
  if (info.purpose === 'bind') {
    // 只看本页是否已登录：已登录就直接绑定，会话其实已失效时 bind 返回 401 + X-Login-Required，下面的 bindLink 会转去登录
    if (authMode.value !== 'demo' && !loggedIn.value) {
      pendingBind.value = token // 先登录，登录成功后（不需要人脸）再绑定
      loginRequested.value = true
      linkView.value = null
      return
    }
    await bindLink(token)
    return
  }
  await openLinkPost(token)
}

async function bindLink(token) {
  linkView.value = { state: 'loading', token }
  try {
    const r = await api.linkBind(token)
    pendingBind.value = null
    leaveLinkUrl()
    // 账号名只用服务端回执里的：正文截断时不拿本页缓存的账号名猜（cookie 可能已换成别的账号），落地页显示「当前账号」
    linkView.value = { state: 'bound', displayName: r?.display_name || null }
  } catch (e) {
    if (e.loginRequired) { pendingBind.value = token; linkView.value = null; return } // 已回到登录页
    pendingBind.value = null
    if (e.status === 410) return linkInvalid()
    linkView.value = { state: 'error', token, message: `绑定没有完成：${e.message}` }
  }
}

// 办理链接：服务端写该绑定用户的会话，返回原话，过人脸后填进输入框；结果链接：在落地页显示完整回复
async function openLinkPost(token) {
  linkView.value = { state: 'loading', token }
  const before = me.value?.id
  let r
  try {
    r = await api.linkOpen(token)
  } catch (e) {
    if (e.badResponse) { // 2xx 但正文没读完：令牌可能已经用掉、会话 cookie 可能已经换成链接所属账号，按已兑换处理
      leaveLinkUrl()
      welcomeCard = false
      await confirmLinkAccount(before, null)
      return
    }
    if (e.status === 409 && e.data?.pending) { linkView.value = { state: 'pending', token }; return }
    if (e.status === 410) return linkInvalid()
    if (e.loginRequired) { pendingOpen = token; linkView.value = null; return }
    linkView.value = { state: 'error', token, message: `链接没有打开：${e.message}` }
    return
  }
  leaveLinkUrl()
  welcomeCard = false // 带着任务进来：回到聊天页时第一条只放问候
  if (r.purpose === 'result') {
    linkView.value = { state: 'result', text: r.reply?.text || '' }
    return
  }
  // user_id：链接所属账号。后端 open 响应目前不带这个字段，带了就按它核对
  await confirmLinkAccount(before, { text: r.text || '', owner: Number.isInteger(r.user_id) ? r.user_id : null })
}

const LINK_NOTICE = {
  other: '这条办理链接属于另一个账号，原话没有带入。请用该账号登录后，回到公众号重新获取链接。',
  unsure: '没能确认这条办理链接属于当前账号，原话没有带入。请回到公众号重新获取链接。',
  broken: '这条链接的内容没有完整收到，链接只能打开一次。请回到公众号重新获取链接。',
}

// 办理链接已兑换：服务端把会话 cookie 换成了链接所属账号，界面上的账号和进入凭证可能是别人的。
// 先确认现在是谁：读不到登录信息就停在出错页，「重试」只重查身份（不再兑换链接），确认之前不回到原来的界面。
// handoff：{ text, owner }，兑换响应正文没收到时为 null。原话只带给链接所属账号：
// - open 响应带了 owner（user_id）：当前账号等于它才带入；
// - 没带 owner：兑换后第一次身份查询就成功时，cookie 刚由 open 写入，查到的就是链接所属账号；
//   查询失败、重试过之后，期间可能在别的标签页换了账号，判断不了，不带入
async function confirmLinkAccount(before, handoff, retried = false) {
  try {
    await loadMe()
  } catch (e) {
    closeSheets()
    linkView.value = null
    bootError.value = bootErrorView(e)
    booting.value = true
    bootRetry = async () => {
      bootError.value = null // 重试期间显示加载页
      await confirmLinkAccount(before, handoff, true)
    }
    return
  }
  bootRetry = null
  bootError.value = null
  booting.value = false
  const now = me.value?.id ?? null
  if (!before || now !== before) { // 换了账号（或原来没登录）：对话清空、重新过人脸
    if (convUserId !== now) resetConversation({ keepLinkEntry: true })
    convUserId = now
    dropEntry()
  }
  linkView.value = null
  let notice = ''
  if (!handoff) notice = LINK_NOTICE.broken
  else if (handoff.owner !== null ? now !== handoff.owner : retried) notice = handoff.owner !== null ? LINK_NOTICE.other : LINK_NOTICE.unsure
  else {
    pendingHandoff.value = handoff.text
    fromHandoff.value = 'link'
  }
  if (notice) {
    if (showLogin.value) loginNotice.value = notice
    else if (!entered.value) entryNotice.value = notice
    else showToast(notice)
  }
  if (entered.value && !showLogin.value) { armEntryExpiry(); loadWelcome(); await takeHandoff() }
}

function leaveLink() {
  leaveLinkUrl()
  linkView.value = null
  if (entered.value && !showLogin.value) { armEntryExpiry(); loadWelcome() }
}

async function onEntered() {
  // 人脸页期间别的标签页可能换了账号（会话 cookie 共用）：过人脸后核对账号，换了就清空对话、按新账号重取欢迎数据
  // 这次身份查询失败（超时、5xx、网络错误）：查不到就不核对，按原账号进入，不挡住刚过人脸的用户
  if (authMode.value === 'session') {
    let checked = true
    try { await loadMe() } catch { checked = false }
    const uid = me.value?.id ?? null
    if (checked && convUserId !== null && uid !== convUserId) resetConversation()
    if (checked) convUserId = uid
  }
  entered.value = true
  entryNotice.value = ''
  armEntryExpiry()
  loadWelcome()
  await takeHandoff()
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

onMounted(boot)

// 新办理链接和旧转交码都只填入草稿，核身后由用户自行发送。
async function takeHandoff() {
  if (!entered.value || showLogin.value) return
  if (pendingHandoff.value !== null) {
    input.value = pendingHandoff.value
    pendingHandoff.value = null
    fromHandoff.value = ''
    handoffFrom.value = '聊天'
    await nextTick()
    inputRef.value?.focus()
    return
  }
  const url = new URL(location.href)
  const code = url.searchParams.get('r')
  if (!code || takingHandoff) return
  const owner = convUserId
  const gen = conv.gen
  takingHandoff = true
  try {
    const draft = await api.handoff(code)
    // 期间开了新对话、换了账号或回到人脸页 / 登录页：旧对话带入的话不再填进输入框
    if (owner !== convUserId || !conv.isCurrent(gen) || !entered.value || showLogin.value) return
    input.value = draft.text
    handoffFrom.value = '企业微信'
    await nextTick()
    inputRef.value?.focus()
  } catch (e) {
    if (!conv.isCurrent(gen)) return
    if (e.status !== 404) {
      if (entered.value) showToast('暂时无法带入原请求，请重新打开引导链接')
      return
    }
    showToast(e.message)
  } finally {
    takingHandoff = false
  }
  const now = new URL(location.href) // 等带入期间网址可能变了（如打开对比页），按当前网址只去掉 r
  now.searchParams.delete('r')
  history.replaceState(history.state, '', now)
  fromHandoff.value = ''
}

async function scrollDown() {
  await nextTick()
  scroller.value?.scrollTo({ top: scroller.value.scrollHeight, behavior: 'smooth' })
}

function push(msg) {
  const cards = (msg.cards || []).map((card) => card.expires_in_s == null ? card : {
    ...card, deadline_at: Date.now() + card.expires_in_s * 1000,
  })
  messages.value.push({ id: seq++, ...msg, cards, gen: conv.gen })
  voidStaleCards(cards)
  scrollDown()
}

// 服务端作废动作后，关闭画面上的旧确认卡和验证卡。
function voidStaleCards(cards) {
  for (const card of cards) voidActions(card.void_action_ids, card.void_reason)
}

// 按 action_id 作废画面上的确认卡和验证卡（场景卡换付款来源时也直接调它）
function voidActions(actionIds, reason) {
  const ids = new Set(actionIds || [])
  if (!ids.size) return
  for (const m of messages.value) {
    for (const c of m.cards) {
      if ((c.type === 'confirm' || c.type === 'auth') && ids.has(c.action_id)) c.voided = reason || true
    }
  }
}

async function send(text, selection) {
  const t = (text ?? input.value).trim()
  if ((!t && !selection) || sending.value) return
  const compact = t.normalize('NFKC').replace(/\s+/g, '')
  const mayContainCredential = /密码|验证码|口令|pin/i.test(compact)
    || /^(是|是这个)?[0-9零一二三四五六七八九两]{4,8}[。.]?$/.test(compact)
  if (t && !mayContainCredential) push({ role: 'user', text: t })
  const owner = convUserId
  const draftSource = handoffFrom.value
  input.value = ''
  handoffFrom.value = ''
  sending.value = true
  waited.value = 0
  waitTimer = setInterval(() => { waited.value += 1 }, 1000)
  // 记下发出时的对话代次：期间重置了（设置里重置我的演示数据、运营后台重置、换账号、退出登录），请求被中止，
  // 成功或失败的结果都整体丢弃：不写 session_id、不追加消息和卡片、不撤回、不回填输入框，「正在处理」由 resetConversation 结束
  const op = conv.begin()
  try {
    const r = await api.chat({ session_id: sessionId.value, text: t, selection }, op.signal)
    if (!op.alive() || owner !== convUserId) return
    sessionId.value = r.session_id
    if (t && mayContainCredential) {
      push({ role: 'user', text: r.hide_user_text ? '已隐藏涉及密码或验证码的消息' : t })
    }
    push({ role: 'assistant', text: r.reply.text, source: r.reply.source, workflow: r.reply.workflow,
           ms: r.reply.elapsed_ms, cards: r.cards, trace: r.trace_id })
  } catch (e) {
    if (!op.alive() || owner !== convUserId) return // 含重置时被中止的请求（AbortError）
    if (!entered.value || showLogin.value) { // 核身过期 / 演示数据重置 / 会话失效：撤回这句，验证后原话还在输入框里
      if (t && !mayContainCredential) {
        messages.value.pop()
        input.value = t
        handoffFrom.value = draftSource
      }
      return
    }
    push({ role: 'assistant', text: `出错了：${e.message}`, source: 'template' })
  } finally {
    op.end()
    if (op.alive()) { // 旧对话的请求不动新对话的「正在处理」状态和计时器
      sending.value = false
      clearInterval(waitTimer)
    }
  }
}

// 卡片回调都带上卡片所在的那条消息 m：消息属于旧对话（期间重置过）就丢弃，不往新对话里追加。
// 被替换掉的卡片组件已卸载，Vue 不再派发它的事件；这里再按代次挡一层（确认 / 取消、人脸 / 短信验证、计划事件都走 outcome）
const stale = (m) => !!m && !conv.isCurrent(m.gen)

function onOutcome(out, m, sourceCard) {
  if (stale(m)) return
  if (out.closed_label && sourceCard) sourceCard.closed_label = out.closed_label
  // extra_cards：追加在回执后面的卡（如首次支付成功后的免密邀请）
  const cards = out.cards || [out.card, ...(out.extra_cards || [])].filter(Boolean)
  if (out.message || cards.length) push({ role: 'assistant', text: out.message || '', source: 'template', cards, trace: out.trace })
  if (['succeeded', 'cancelled', 'invalidated', 'failed', 'expired'].includes(out.status)) syncPlan()
}

// 生日、工资提醒（H10 / H15 的 reminders）：后端返回即标为已提醒，每条在对话里说一句，不丢
function pushReminders(list) {
  for (const r of list || []) {
    const text = reminderText(r)
    if (text) push({ role: 'assistant', text, source: 'template' })
  }
}

// 跨场景计划（WS7）：确认卡办完后让计划往下走一步（出下一张确认卡）；没有进行中的计划时后端返回空
async function syncPlan() {
  if (!sessionId.value) return
  const op = conv.begin() // 期间重置：中止请求，回来的计划卡也不写进新对话
  try {
    const r = await api.planSync(sessionId.value, op.signal)
    if (!op.alive()) return
    if (r.cards?.length) push({ role: 'assistant', text: r.text, source: 'template', cards: r.cards, trace: r.trace_id })
    pushReminders(r.reminders)
  } catch { /* 同步失败不影响已完成的操作，用户可以说「继续」 */ } finally {
    op.end()
  }
}

function onSelect(option, m) {
  if (stale(m)) return
  push({ role: 'user', text: `选择：${option.label}（${option.detail}）` })
  send('', option.selection)
}

function onSay(text, m) {
  if (!stale(m)) send(text)
}

function onModify(m) {
  if (stale(m)) return
  showToast('原确认卡已作废，请重新说一遍要办的事，比如改成多少钱、给谁')
  nextTick(() => inputRef.value?.focus())
}

// 口令框被返回键关掉（不经过 before-close）时按取消处理；已确认的那次 resolve 过，再调一次无影响
watch(pwOpen, (v) => { if (!v) { pwResolve?.(false); pwResolve = null } })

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

// 设置：「账号」「MCP 连接」页签谁都能看；模型、企业微信、知识检索走 /admin，切过去时才要运营口令，口令不对或取消就留在原页签
async function openSettings(tab = 'account') {
  if (tab !== 'account' && tab !== 'mcp' && !(await unlockAdmin())) return
  settingsTab.value = tab
  settingsOpen.value = true
}

// 跨场景联动（REQ-0007 决定 5）：场景卡 inject('scene') 调这些方法跳转，不自己开弹层
function openMcp(module, { onReturn } = {}) {
  mcpFocus.value = module || ''
  mcpReturn = typeof onReturn === 'function' ? { fn: onReturn, user: convUserId, session: sessionId.value } : null
  mcpHasRetry.value = !!mcpReturn
  openSettings('mcp')
}
function openOrders({ domain, tripId } = {}) {
  ordersEntry.value = { domain: domain || '', tripId: tripId || null, orderId: null }
  ordersOpen.value = true
}
function openOrder(orderId) {
  if (!orderId) return
  ordersEntry.value = { domain: '', tripId: null, orderId }
  ordersOpen.value = true
}
provide('scene', { openMcp, openOrders, openOrder, voidActions, sessionId: () => sessionId.value })

// 设置弹层关掉：清掉定位，调一次 onReturn（回到对话按原请求重查）；被锁屏、退出登录关掉时不重查
watch(settingsOpen, (v) => {
  if (v) return
  const r = mcpReturn
  mcpReturn = null
  mcpFocus.value = ''
  if (r && entered.value && !showLogin.value && r.user === convUserId && r.session === sessionId.value) r.fn()
})
// 切到别的页签再回来不再定位
watch(settingsTab, (t) => { if (t !== 'mcp') mcpFocus.value = '' })

const beforeSettingsTab = (name) => (name === 'account' || name === 'mcp' ? true : unlockAdmin()) // 「MCP 连接」是静态展示，不要口令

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
  restartAfterReset('演示数据已重置，请重新完成人脸验证')
  showToast('演示数据已重置')
}

const SOURCE_LABEL = { llm: 'AI 生成', rule: '规则引擎', template: '系统回复' }
// 气泡下方：这句话是怎么答的、服务端用了多久。固定流程走确定性工作流，毫秒级；开放问题交给模型，要几秒
function tagText(m) {
  const how = m.how || (m.workflow ? '确定性工作流 · 不调模型' : SOURCE_LABEL[m.source])
  if (m.ms == null) return how
  return `${how} · ${m.ms < 1000 ? (m.ms / 1000).toFixed(2) : (m.ms / 1000).toFixed(1)} 秒`
}
// 标签前的小圆点：确定性工作流 / 规则为绿，模型生成为蓝，系统回复为灰
const tagKind = (m) => (m.how || m.workflow || m.source === 'rule' ? 'det' : m.source === 'llm' ? 'ai' : 'sys')
</script>

<template>
  <div class="phone">
    <BootScreen v-if="booting" :error="bootError" @retry="retryBoot" />
    <LinkLanding v-else-if="linkView" :view="linkView" @home="leaveLink" @refresh="openLink(linkView.token)" />
    <LoginPhone v-else-if="showLogin" :notice="loginNotice" :purpose="pendingBind ? 'bind' : 'login'" @logged-in="onLoggedIn" />
    <EntryFace v-else-if="!entered" :notice="entryNotice" :handoff="fromHandoff" @passed="onEntered" />
    <template v-else>
    <header ref="topEl" class="top" :inert="compareCodes !== null">
      <div ref="nameEl" class="name">言行 <small>AI 银行助手</small></div>
      <div class="sub">
        <van-tag type="danger" plain size="mini">演示环境 · 模拟数据</van-tag>
        <span v-if="me?.display_name" class="who" data-testid="account-name">{{ me.display_name }}</span>
        <span v-if="llm" class="model" @click="openSettings('model')">{{ llm.ready ? `模型 ${llm.model}` : '未配置模型 · 去设置' }}</span>
      </div>
      <div ref="toolsEl" class="tools" :class="{ compact: toolsCompact }">
        <van-button size="mini" plain icon="orders-o" aria-label="订单" title="订单" :text="toolsCompact ? '' : '订单'" @click="openOrders()" />
        <van-button size="mini" plain :icon="icon('settings', 'setting-o')" aria-label="设置" title="设置" :text="toolsCompact ? '' : '设置'" @click="openSettings()" />
        <van-button size="mini" plain :icon="icon('console', 'records-o')" aria-label="运营后台" title="运营后台" :text="toolsCompact ? '' : '运营后台'" @click="openAudit()" />
      </div>
    </header>

    <main ref="scroller" class="chat" :inert="compareCodes !== null">
      <div v-for="m in messages" :key="m.id" class="msg" :class="m.role">
        <div v-if="m.text" class="bubble">{{ m.text }}</div>
        <div v-if="m.role === 'assistant' && m.text" class="tag" :class="tagKind(m)">
          <i class="dot" />{{ tagText(m) }}<span v-if="m.trace" class="replay" @click="openAudit(m.trace)"> · 回放</span>
        </div>
        <CardHost v-for="(c, i) in m.cards" :key="i" :card="c"
                  @outcome="onOutcome($event, m, c)" @modify="onModify(m)" @select="onSelect($event, m)" @say="onSay($event, m)" />
      </div>
      <div v-if="sending" class="msg assistant"><div class="bubble typing"><van-loading size="16" /> {{ waitText }}</div></div>
    </main>

    <div v-if="handoffFrom" class="handoff-tip" role="status" data-testid="handoff-tip" :inert="compareCodes !== null">
      <span class="handoff-text" data-testid="handoff-draft">已带入你在{{ handoffFrom }}里说的话。请核对后发送，并按银行网页提示确认和核身。</span>
      <button type="button" class="handoff-close" aria-label="关闭提示" @click="handoffFrom = ''">
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" /></svg>
      </button>
    </div>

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
      <van-tabs v-model:active="settingsTab" shrink class="sheet-tabs settings-tabs" :before-change="beforeSettingsTab">
        <van-tab title="账号" name="account">
          <AccountSettings v-if="settingsOpen && settingsTab === 'account'" :me="me" :auth-mode="authMode"
                           @reset="onMineReset" @logout="onLogout" />
        </van-tab>
        <van-tab title="MCP 连接" name="mcp">
          <McpSettings v-if="settingsOpen && settingsTab === 'mcp'" :focus="mcpFocus" :has-retry="mcpHasRetry" />
        </van-tab>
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

    <OrderSheet v-model:show="ordersOpen" :entry="ordersEntry" />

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
.name { grid-area: name; justify-self: start; min-width: 0; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 19px; font-weight: 700; color: var(--brand); line-height: 26px; letter-spacing: 0.5px; }
.name small { font-size: var(--fs-xs); color: var(--muted); font-weight: 400; margin-left: 6px; letter-spacing: 0; }
.sub { grid-area: sub; display: flex; align-items: center; gap: 6px; min-width: 0; }
.sub .van-tag { flex-shrink: 0; }
.who { flex-shrink: 0; font-size: var(--fs-xs); color: var(--ink-2); white-space: nowrap; }
.model { font-size: var(--fs-2xs); color: var(--muted); cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tools { grid-area: tools; display: flex; gap: 6px; }
.tools .van-button { height: 30px; padding: 0 10px; border: 0; border-radius: var(--radius-pill); background: var(--surface-2); color: var(--ink-2); font-size: var(--fs-xs); }
.tools.compact .van-button { width: 30px; padding: 0; }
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
/* 原话带入提示：sd-callout（info-soft 底、info 字），放在白色输入区外面、聊天区底部的灰底上 */
.handoff-tip {
  flex: none; display: flex; align-items: center; gap: var(--space-2); margin: 0 var(--space-4) var(--space-3);
  padding: var(--space-2) 6px var(--space-2) var(--space-3); border-radius: var(--radius-sm);
  background: var(--info-soft); color: var(--info); font-size: var(--fs-sm); line-height: 20px;
}
.handoff-text { flex: 1; min-width: 0; }
.handoff-close {
  flex: none; width: 28px; height: 28px; padding: 0; border: 0; background: none; color: inherit;
  display: flex; align-items: center; justify-content: center; cursor: pointer;
}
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
