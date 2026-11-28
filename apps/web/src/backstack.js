// 弹层与返回键：网页没有路由，弹层本来不写浏览器历史，安卓壳里按返回键时 WebView.canGoBack() 为 false，直接退出 App。
// 这里让每个打开的弹层压一条历史记录（history.state.saydoSheet），返回键（popstate）关最上层的弹层；
// 弹层被界面关掉（点遮罩、关闭按钮、代码置 false）时再把自己那条记录退掉，下一次返回键不会「空转」。
//
// hist 和浏览器历史里我们压入的记录一一对应（从下到上）：live 是还开着的弹层，stale 是已被界面关掉、记录还没退掉的
// （它上面还有开着的弹层时退不掉，等上面的关掉再一起退）。我们自己发起的 history.go 期间不再压记录、不再发起 go，
// 等对应的 popstate 到了再继续，避免两次 go 叠在一起被浏览器合并。

const LOAD = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}` // 区分本次加载压入的记录和刷新前留下的
let seq = 0
const hist = [] // { id, live, close, pushed }
let expect = null // 正在等的那次 go 落到哪条记录（saydoSheet id，0 表示弹层以外的记录）
let keepUrl = '' // 发起那次 go 时的网址：弹层开着时页面可能改过网址（如对比页加产品），退记录后要保留，不能回到旧网址
let queued = [] // go 进行中时打开的弹层，等 popstate 到了再压记录

const curId = (state) => (state && state.saydoLoad === LOAD ? state.saydoSheet : 0)

function push(entry) {
  history.pushState({ ...(history.state || {}), saydoSheet: entry.id, saydoLoad: LOAD }, '')
  entry.pushed = true
  hist.push(entry)
}

// 退掉栈顶连续的 stale 记录（没有就不动）
function trim() {
  if (expect !== null) return
  let k = 0
  while (k < hist.length && !hist[hist.length - 1 - k].live) k += 1
  if (!k) return flush()
  hist.length -= k
  expect = hist.length ? hist[hist.length - 1].id : 0
  keepUrl = location.href
  history.go(-k)
}

function flush() {
  const q = queued
  queued = []
  for (const e of q) if (e.live) push(e)
}

function onPopState(ev) {
  const cur = curId(ev.state)
  if (expect !== null) {
    const mine = cur === expect
    expect = null
    if (mine) { // 我们自己退的那一次：网址保持发起时的样子。本监听先于 App 注册，App 随后读到的就是这个网址
      if (keepUrl && location.href !== keepUrl) history.replaceState(history.state, '', keepUrl)
      trim()
      return
    }
  }
  // 用户按了返回（或浏览器前进 / 后退）：关掉落点以上所有还开着的弹层
  const i = cur ? hist.findIndex((e) => e.id === cur) : -1
  const above = hist.splice(i + 1)
  for (let j = above.length - 1; j >= 0; j -= 1) {
    const e = above[j]
    if (e.live) { e.live = false; e.close() }
  }
  for (const e of queued) if (e.live) { e.live = false; e.close() }
  queued = []
  if (i >= 0 && !hist[i].live) trim() // 落在已被界面关掉的弹层记录上：接着往回退
}

if (typeof window !== 'undefined') {
  // 弹层开着时刷新：刷新前压的那条记录按普通记录对待（curId 为 0）。不在启动时自动退掉它：
  // 刷新后再退到刷新前的记录，浏览器会整页重新加载
  window.addEventListener('popstate', onPopState)
}

// 每个弹层组件一个句柄：show 变 true 调 open()，变 false 或卸载时调 close()；close 回调在用户按返回时被调用
export function sheetEntry(close) {
  let entry = null
  return {
    open() {
      if (entry?.live) return
      entry = { id: ++seq, live: true, close, pushed: false }
      if (expect !== null) queued.push(entry)
      else push(entry)
    },
    close() {
      if (!entry?.live) return
      entry.live = false
      if (!entry.pushed) { queued = queued.filter((e) => e !== entry); return }
      if (hist.includes(entry)) queueMicrotask(trim) // 同一轮里多个弹层一起关（closeSheets），合成一次 go
    },
  }
}
