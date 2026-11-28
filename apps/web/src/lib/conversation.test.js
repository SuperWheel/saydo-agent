// 对话代次（P2-6）的单测：重置后旧对话的异步结果整体丢弃，在途请求被中止。node --test src/lib/*.test.js
import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import { createConversation } from './conversation.js'

describe('createConversation', () => {
  test('新建时代次为 0，begin 记下当前代次、signal 未中止、alive 为真', () => {
    const conv = createConversation()
    assert.equal(conv.gen, 0)
    const op = conv.begin()
    assert.equal(op.gen, 0)
    assert.equal(op.signal.aborted, false)
    assert.equal(op.alive(), true)
    assert.equal(conv.pending, 1)
  })

  test('reset：代次加一，中止所有在途操作，alive 变为假', () => {
    const conv = createConversation()
    const a = conv.begin()
    const b = conv.begin()
    assert.equal(conv.reset(), 1)
    assert.equal(conv.gen, 1)
    for (const op of [a, b]) {
      assert.equal(op.signal.aborted, true)
      assert.equal(op.alive(), false)
    }
    assert.equal(conv.pending, 0)
    assert.equal(conv.isCurrent(0), false)
    assert.equal(conv.isCurrent(1), true)
  })

  test('end 之后重置不再中止它（已结束的操作不受影响），但 alive 仍按代次判断', () => {
    const conv = createConversation()
    const op = conv.begin()
    op.end()
    assert.equal(conv.pending, 0)
    conv.reset()
    assert.equal(op.signal.aborted, false)
    assert.equal(op.alive(), false)
  })

  test('重置后新开的操作属于新对话，不受之前那次重置影响', () => {
    const conv = createConversation()
    conv.begin()
    conv.reset()
    const op = conv.begin()
    assert.equal(op.gen, 1)
    assert.equal(op.signal.aborted, false)
    assert.equal(op.alive(), true)
  })

  // 按 App.vue send() 的写法模拟一轮聊天：请求在途时开了新对话
  function fakeSend(conv, state, request) {
    const op = conv.begin()
    state.sending = true
    return (async () => {
      try {
        const r = await request(op.signal)
        if (!op.alive()) return
        state.sessionId = r.session_id
        state.messages.push(r.text)
      } catch (e) {
        if (!op.alive()) return
        state.messages.pop() // 对应「已回到人脸页：撤回这句」
        state.input = 'restored'
        state.errors.push(e.message)
      } finally {
        op.end()
        if (op.alive()) state.sending = false
      }
    })()
  }

  // 一个尊重 signal 的假请求：ms 毫秒后按 outcome 成功或失败，被中止时以 AbortError 失败
  const delayed = (ms, outcome) => (signal) => new Promise((resolve, reject) => {
    const t = setTimeout(() => (outcome.ok ? resolve(outcome.body) : reject(new Error(outcome.error))), ms)
    signal.addEventListener('abort', () => { clearTimeout(t); reject(Object.assign(new Error('aborted'), { name: 'AbortError' })) })
  })
  const resetState = (state) => { state.messages = ['welcome']; state.sessionId = null; state.sending = false }

  for (const [name, outcome] of [
    ['成功', { ok: true, body: { session_id: 'old', text: '旧回复' } }],
    ['失败', { ok: false, error: '500' }],
  ]) {
    test(`请求在途时重置、旧请求随后${name}：不写 session_id、不追加 / 撤回消息、不回填输入框`, async () => {
      const conv = createConversation()
      const state = { messages: ['welcome', '我还有多少钱'], sessionId: 's1', input: '', errors: [], sending: false }
      const p = fakeSend(conv, state, delayed(20, outcome))
      conv.reset()
      resetState(state)
      await p
      assert.deepEqual(state.messages, ['welcome'])
      assert.equal(state.sessionId, null)
      assert.equal(state.input, '')
      assert.deepEqual(state.errors, [])
      assert.equal(state.sending, false)
    })

    test(`请求不理 signal、重置后才${name}：结果照样丢弃`, async () => {
      const conv = createConversation()
      const state = { messages: ['welcome', '我还有多少钱'], sessionId: 's1', input: '', errors: [], sending: false }
      const ignoring = (signal) => delayed(20, outcome)(new AbortController().signal) // 不把 signal 交给请求
      const p = fakeSend(conv, state, ignoring)
      conv.reset()
      resetState(state)
      await p
      assert.deepEqual(state.messages, ['welcome'])
      assert.equal(state.sessionId, null)
      assert.equal(state.input, '')
      assert.deepEqual(state.errors, [])
    })
  }

  test('旧请求晚回来不动新对话里正在进行的那一轮的「正在处理」状态', async () => {
    const conv = createConversation()
    const state = { messages: ['welcome', 'q1'], sessionId: null, input: '', errors: [], sending: false }
    const ignoring = () => delayed(30, { ok: true, body: { session_id: 'old', text: '旧回复' } })(new AbortController().signal)
    const old = fakeSend(conv, state, ignoring)
    conv.reset()
    resetState(state)
    state.messages.push('q2')
    const fresh = fakeSend(conv, state, delayed(60, { ok: true, body: { session_id: 'new', text: '新回复' } }))
    await old
    assert.equal(state.sending, true) // 新的一轮还在等
    await fresh
    assert.deepEqual(state.messages, ['welcome', 'q2', '新回复'])
    assert.equal(state.sessionId, 'new')
    assert.equal(state.sending, false)
  })

  test('没有重置时照常处理：成功追加回复，失败撤回并回填', async () => {
    const conv = createConversation()
    const ok = { messages: ['welcome', 'q'], sessionId: null, input: '', errors: [], sending: false }
    await fakeSend(conv, ok, delayed(5, { ok: true, body: { session_id: 's', text: '回复' } }))
    assert.deepEqual(ok.messages, ['welcome', 'q', '回复'])
    assert.equal(ok.sessionId, 's')
    const bad = { messages: ['welcome', 'q'], sessionId: null, input: '', errors: [], sending: false }
    await fakeSend(conv, bad, delayed(5, { ok: false, error: '500' }))
    assert.deepEqual(bad.messages, ['welcome'])
    assert.equal(bad.input, 'restored')
    assert.deepEqual(bad.errors, ['500'])
    assert.equal(conv.pending, 0)
  })
})
