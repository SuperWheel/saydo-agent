// 鉴权丢失判断的单测：node --test src/lib/*.test.js
import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import { authLoss, changedAuth, readBody } from './auth.js'

const same = { epoch: 1, entry: 'T1' }

describe('authLoss', () => {
  test('不是 401，或 401 但没有鉴权头：不处理', () => {
    assert.equal(authLoss({ status: 500, loginRequired: true, sent: same, now: same }), null)
    assert.equal(authLoss({ status: 401, sent: same, now: same }), null)
  })

  test('凭证没变：按响应头回登录页或人脸页', () => {
    assert.equal(authLoss({ status: 401, loginRequired: true, sent: same, now: same }), 'login')
    assert.equal(authLoss({ status: 401, entryRequired: true, sent: same, now: same }), 'entry')
    assert.equal(authLoss({ status: 401, loginRequired: true, entryRequired: true, sent: same, now: same }), 'login')
  })

  test('发请求后重新登录过（代次变了）：两种 401 都是旧凭证的，忽略', () => {
    const now = { epoch: 2, entry: 'T1' }
    assert.equal(authLoss({ status: 401, loginRequired: true, sent: same, now }), 'stale')
    assert.equal(authLoss({ status: 401, entryRequired: true, sent: same, now }), 'stale')
  })

  test('发请求后重新过了人脸（进入凭证换了或已清掉）：进入凭证失效的 401 忽略', () => {
    assert.equal(authLoss({ status: 401, entryRequired: true, sent: same, now: { epoch: 1, entry: 'T2' } }), 'stale')
    // 凭证已清空（过期、sessionStorage 不可用只存内存后到期）：真实失效，照常回人脸页
    assert.equal(authLoss({ status: 401, entryRequired: true, sent: same, now: { epoch: 1, entry: '' } }), 'entry')
    assert.equal(authLoss({ status: 401, entryRequired: true, sent: { epoch: 1, entry: '' }, now: same }), 'stale')
  })

  test('只换了进入凭证、会话没换：登录失效照样处理（会话本身没了）', () => {
    assert.equal(authLoss({ status: 401, loginRequired: true, sent: same, now: { epoch: 1, entry: 'T2' } }), 'login')
  })
})

// 假响应：text() 等到 release 才给结果；signal 中止时像浏览器一样以 AbortError 失败
function stalledRes(signal) {
  let release
  const body = new Promise((resolve, reject) => {
    release = resolve
    signal?.addEventListener('abort', () => reject(Object.assign(new Error('The operation was aborted.'), { name: 'AbortError' })), { once: true })
  })
  return { res: { ok: true, text: () => body }, release }
}

describe('readBody', () => {
  const ok = (text) => ({ ok: true, text: async () => text })
  const fail = (text) => ({ ok: false, text: async () => text })

  test('正常 JSON 原样返回；空正文当空对象', async () => {
    assert.deepEqual(await readBody(ok('{"detail":"x"}')), { detail: 'x' })
    assert.deepEqual(await readBody(ok('')), {})
  })

  test('错误响应的正文不是 JSON（网关错误页）：当空对象，状态码和鉴权头照常处理', async () => {
    assert.deepEqual(await readBody(fail('<html>502</html>'), { signal: new AbortController().signal }), {})
  })

  test('成功响应的正文不是 JSON 或读不完：抛 badResponse；bodyOptional 时按成功返回空对象', async () => {
    await assert.rejects(readBody(ok('<html>')), (e) => e.badResponse === true && e.status === undefined)
    const broken = { ok: true, text: async () => { throw new TypeError('network') } }
    await assert.rejects(readBody(broken), { badResponse: true })
    assert.deepEqual(await readBody(ok('<html>'), { bodyOptional: true }), {})
    assert.deepEqual(await readBody(broken, { bodyOptional: true }), {})
  })

  test('响应头到了、响应体读到一半被中止：抛 AbortError，不当成格式错', async () => {
    const ctrl = new AbortController()
    const { res } = stalledRes(ctrl.signal)
    const p = readBody(res, { signal: ctrl.signal })
    ctrl.abort(new Error('timeout'))
    await assert.rejects(p, (e) => e.name === 'AbortError' && e.aborted === true && /timeout/.test(e.cause?.message))
  })

  test('读响应体前已中止：直接抛 AbortError，不读响应体', async () => {
    const ctrl = new AbortController()
    ctrl.abort()
    let read = false
    await assert.rejects(readBody({ ok: true, text: async () => { read = true; return '{}' } }, { signal: ctrl.signal }), { name: 'AbortError' })
    assert.equal(read, false)
  })

  test('text() 自己以 AbortError 失败（signal 没传进来）也按中止处理', async () => {
    const err = Object.assign(new Error('aborted'), { name: 'AbortError' })
    await assert.rejects(readBody({ ok: true, text: async () => { throw err } }), { name: 'AbortError' })
  })
})

describe('changedAuth', () => {
  test('失败的请求、不改会话的接口：不推进代次', () => {
    assert.equal(changedAuth({ ok: false, authChange: true, data: {} }), false)
    assert.equal(changedAuth({ ok: true, authChange: undefined, data: {} }), false)
  })

  test('登录 / 退出（authChange: true）成功就推进', () => {
    assert.equal(changedAuth({ ok: true, authChange: true, data: {} }), true)
  })

  test('打开链接：只有办理链接（写了会话 cookie）推进，结果链接不推进', () => {
    const handoffOnly = (d) => d?.purpose === 'handoff'
    assert.equal(changedAuth({ ok: true, authChange: handoffOnly, data: { purpose: 'handoff', text: 'x' } }), true)
    assert.equal(changedAuth({ ok: true, authChange: handoffOnly, data: { purpose: 'result', reply: { text: 'x' } } }), false)
    assert.equal(changedAuth({ ok: true, authChange: handoffOnly, data: {} }), false)
  })
})
