// api.js 请求层的时序测试：起一个本机 HTTP 服务，用真实的 fetch 和 AbortController 复现
//   P2-5：401 + X-Login-Required 的响应头已到、响应体停住时请求被中止，不能触发回登录页
//   P2-6：/api/me 在途时打开结果链接（不写会话 cookie），/api/me 返回的真实「请先登录」401 照样回登录页；
//         打开办理链接（写了新会话 cookie）时，那个 401 说的是旧会话，忽略
// api.js 里的接口地址是相对路径，这里把全局 fetch 换成加上本机服务前缀的版本
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { after, before, beforeEach, describe, test } from 'node:test'
import { api, onLoginLost } from '../api.js'

const held = new Map() // 路径 → 停住的请求，测试里决定什么时候回
let handlers = {}
let server
let base

before(async () => {
  server = createServer((req, res) => {
    const h = handlers[`${req.method} ${req.url.split('?')[0]}`]
    if (h) return h(req, res)
    res.writeHead(404, { 'content-type': 'application/json' }).end('{"detail":"not found"}')
  })
  await new Promise((r) => server.listen(0, '127.0.0.1', r))
  base = `http://127.0.0.1:${server.address().port}`
  const realFetch = globalThis.fetch
  globalThis.fetch = (url, init) => realFetch(base + url, init)
})

after(async () => {
  server.closeAllConnections()
  await new Promise((r) => server.close(r))
})

let lost
beforeEach(() => {
  handlers = {}
  held.clear()
  lost = []
  onLoginLost((detail) => lost.push(detail))
})

const loginRequired = (res) => res.writeHead(401, { 'content-type': 'application/json', 'x-login-required': '1' })
const sendJson = (res, body, status = 200) => res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body))
const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms))

describe('P2-5 响应体中途被中止', () => {
  test('401 头已到、响应体停住时中止：抛 AbortError，不回登录页', async () => {
    let headersSent
    const sent = new Promise((r) => { headersSent = r })
    handlers['GET /api/welcome'] = (req, res) => {
      loginRequired(res)
      res.flushHeaders() // 只发响应头，响应体一直不发
      res.write('{"detail":') // 半截响应体也到了
      headersSent()
    }
    const ctrl = new AbortController()
    const p = api.welcome(ctrl.signal)
    await sent
    await tick() // 让客户端收到响应头、进入读响应体
    ctrl.abort(new Error('timeout'))
    await assert.rejects(p, (e) => e.name === 'AbortError' && !e.loginRequired)
    await tick()
    assert.deepEqual(lost, [])
  })

  test('对照：同样的 401 完整到达（没有中止）照常回登录页', async () => {
    handlers['GET /api/welcome'] = (req, res) => { loginRequired(res); res.end('{"detail":"请先登录"}') }
    await assert.rejects(api.welcome(new AbortController().signal), (e) => e.loginRequired === true)
    assert.deepEqual(lost, ['请先登录'])
  })

  test('401 的响应体不是 JSON（格式错）：仍按鉴权头回登录页', async () => {
    handlers['GET /api/welcome'] = (req, res) => { loginRequired(res); res.end('<html>gateway</html>') }
    await assert.rejects(api.welcome(new AbortController().signal), (e) => e.loginRequired === true)
    assert.equal(lost.length, 1)
  })
})

describe('P2-6 只有真正换了会话凭证才推进登录代次', () => {
  // /api/me 先停住，等链接打开后再回 401 + X-Login-Required
  function holdMe() {
    let arrived
    const p = new Promise((r) => { arrived = r })
    handlers['GET /api/me'] = (req, res) => { held.set('me', res); arrived() }
    return p
  }

  test('/api/me 在途时打开结果链接：它返回的真实「请先登录」401 照样回登录页', async () => {
    const meArrived = holdMe()
    handlers['POST /api/link/T1/open'] = (req, res) => sendJson(res, { purpose: 'result', reply: { text: '已办完' } })
    const me = api.me()
    await meArrived
    assert.equal((await api.linkOpen('T1')).purpose, 'result')
    loginRequired(held.get('me'))
    held.get('me').end('{"detail":"请先登录"}')
    await assert.rejects(me, (e) => e.loginRequired === true && !e.stale)
    assert.deepEqual(lost, ['请先登录'])
  })

  test('/api/me 在途时打开办理链接（写了新会话）：旧会话的 401 当旧凭证忽略，不回登录页', async () => {
    const meArrived = holdMe()
    handlers['POST /api/link/T2/open'] = (req, res) => sendJson(res, { purpose: 'handoff', text: '给我妈转500' })
    const me = api.me()
    await meArrived
    assert.equal((await api.linkOpen('T2')).purpose, 'handoff')
    loginRequired(held.get('me'))
    held.get('me').end('{"detail":"请先登录"}')
    await assert.rejects(me, (e) => e.stale === true && !e.loginRequired)
    assert.deepEqual(lost, [])
  })

  test('打开链接失败（410）不推进代次：之后的 401 照样回登录页', async () => {
    const meArrived = holdMe()
    handlers['POST /api/link/T3/open'] = (req, res) => sendJson(res, { detail: '链接已失效' }, 410)
    const me = api.me()
    await meArrived
    await assert.rejects(api.linkOpen('T3'), (e) => e.status === 410)
    loginRequired(held.get('me'))
    held.get('me').end('{"detail":"请先登录"}')
    await assert.rejects(me, (e) => e.loginRequired === true)
    assert.equal(lost.length, 1)
  })
})

describe('P2-6 开新对话时中止在途的聊天请求', () => {
  test('响应头还没到就中止：抛 AbortError，迟到的 401 不回登录页', async () => {
    let arrived
    const got = new Promise((r) => { arrived = r })
    handlers['POST /api/chat'] = (req, res) => { held.set('chat', res); arrived() }
    const ctrl = new AbortController()
    const p = api.chat({ session_id: 's1', text: '我还有多少钱' }, ctrl.signal)
    await got
    ctrl.abort(new Error('conversation reset'))
    await assert.rejects(p, (e) => e.name === 'AbortError' && !e.loginRequired)
    const res = held.get('chat')
    if (!res.destroyed) { loginRequired(res); res.end('{"detail":"请先登录"}') }
    await tick()
    assert.deepEqual(lost, [])
  })

  test('401 头已到、响应体停住时中止：同样不做鉴权处理', async () => {
    let arrived
    const got = new Promise((r) => { arrived = r })
    handlers['POST /api/chat'] = (req, res) => {
      res.writeHead(401, { 'content-type': 'application/json', 'x-entry-required': '1' })
      res.flushHeaders()
      res.write('{"detail":')
      arrived()
    }
    const ctrl = new AbortController()
    const p = api.chat({ text: '我还有多少钱' }, ctrl.signal)
    await got
    await tick()
    ctrl.abort(new Error('conversation reset'))
    await assert.rejects(p, (e) => e.name === 'AbortError' && !e.loginRequired)
    await tick()
    assert.deepEqual(lost, [])
  })

  test('对照：不中止时聊天请求照常返回', async () => {
    handlers['POST /api/chat'] = (req, res) => sendJson(res, { session_id: 's9', reply: { text: 'ok' }, cards: [] })
    const r = await api.chat({ text: '我还有多少钱' }, new AbortController().signal)
    assert.equal(r.session_id, 's9')
  })
})
