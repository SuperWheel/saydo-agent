// 欢迎卡数据整理的单测。项目没有装 vitest，用 Node 自带的测试框架：node --test src/lib/*.test.js
import assert from 'node:assert/strict'
import { describe, test } from 'node:test'
import {
  DEFAULT_QUESTIONS, DEFAULT_SERVICES, greetingFor, nextBatch, normalizeWelcome, pageCount, pageFromScroll,
  placeWelcome, questionBatch, timedRequest, welcomeText,
} from './welcome.js'

const at = (h, m = 0) => new Date(2026, 10, 28, h, m)

describe('greetingFor', () => {
  test('按时段切换，边界归后一档', () => {
    assert.equal(greetingFor(at(4, 59)), '晚上好')
    assert.equal(greetingFor(at(5)), '上午好')
    assert.equal(greetingFor(at(10, 59)), '上午好')
    assert.equal(greetingFor(at(11)), '中午好')
    assert.equal(greetingFor(at(12, 59)), '中午好')
    assert.equal(greetingFor(at(13)), '下午好')
    assert.equal(greetingFor(at(17, 59)), '下午好')
    assert.equal(greetingFor(at(18)), '晚上好')
    assert.equal(greetingFor(at(0)), '晚上好')
  })
})

describe('normalizeWelcome', () => {
  test('接口失败（null）时全部用默认数据，问候按本地时间算', () => {
    const w = normalizeWelcome(null, at(14))
    assert.equal(w.greeting, '下午好')
    assert.equal(w.name, '')
    assert.deepEqual(w.questions, DEFAULT_QUESTIONS)
    assert.deepEqual(w.services, DEFAULT_SERVICES)
  })

  test('正常返回：取接口的问候、姓名、问题文字和业务', () => {
    const w = normalizeWelcome({
      greeting: '上午好', name: ' 李明 ',
      questions: [{ text: '我还有多少钱' }, { text: '上个月的账单报告' }],
      services: [{ key: 'transfer', label: '转账', text: '我要转账' }],
    }, at(20))
    assert.equal(w.greeting, '上午好')
    assert.equal(w.name, '李明')
    assert.deepEqual(w.questions, ['我还有多少钱', '上个月的账单报告'])
    assert.deepEqual(w.services, [{ key: 'transfer', label: '转账', text: '我要转账' }])
  })

  test('未知业务 key、缺字段的入口不渲染；空问题去掉', () => {
    const w = normalizeWelcome({
      greeting: '', questions: [{ text: '' }, { text: '有什么适合我的理财' }, null, '我的心愿罐'],
      services: [{ key: 'loan', label: '贷款', text: '我要贷款' }, { key: 'pot', label: '', text: 'x' },
        { key: 'card', label: '银行卡', text: '我的银行卡' }],
    }, at(9))
    assert.equal(w.greeting, '上午好')
    assert.deepEqual(w.questions, ['有什么适合我的理财', '我的心愿罐'])
    assert.deepEqual(w.services.map((s) => s.key), ['card'])
  })

  test('questions 为空数组时就是没有问题，不用默认数据；字段缺失才兜底', () => {
    assert.deepEqual(normalizeWelcome({ questions: [] }).questions, [])
    assert.deepEqual(normalizeWelcome({ name: '李明' }).questions, DEFAULT_QUESTIONS)
    assert.deepEqual(normalizeWelcome({ name: '李明' }).services, DEFAULT_SERVICES)
  })

  test('默认数据每次是新数组，改了不影响下一次', () => {
    normalizeWelcome(null).questions.push('x')
    normalizeWelcome(null).services[0].label = 'x'
    assert.equal(normalizeWelcome(null).questions.length, 8)
    assert.equal(normalizeWelcome(null).services[0].label, '查余额')
  })
})

describe('welcomeText', () => {
  test('有姓名带姓名，没有就只留问候', () => {
    assert.equal(welcomeText({ greeting: '下午好', name: '李明' }), '下午好，李明。我是言行，想查什么、办什么，直接跟我说。')
    assert.equal(welcomeText({ greeting: '晚上好', name: '' }), '晚上好。我是言行，想查什么、办什么，直接跟我说。')
  })
})

describe('换一批与页码', () => {
  test('8 条分两批，循环', () => {
    const q = DEFAULT_QUESTIONS
    assert.equal(pageCount(q.length), 2)
    assert.deepEqual(questionBatch(q, 0), q.slice(0, 4))
    assert.deepEqual(questionBatch(q, 1), q.slice(4, 8))
    assert.deepEqual(questionBatch(q, 2), q.slice(0, 4))
    assert.equal(nextBatch(0, 8), 1)
    assert.equal(nextBatch(1, 8), 0)
  })

  test('不足 4 条全部显示；6 条第二批从头补齐到 4 条', () => {
    assert.deepEqual(questionBatch(['a', 'b'], 1), ['a', 'b'])
    assert.equal(pageCount(0), 1)
    assert.deepEqual(questionBatch(['a', 'b', 'c', 'd', 'e', 'f'], 1), ['e', 'f', 'a', 'b'])
  })

  test('滚动位置换算成页码，越界夹到首末页', () => {
    assert.equal(pageFromScroll(0, 300, 2), 0)
    assert.equal(pageFromScroll(140, 300, 2), 0)
    assert.equal(pageFromScroll(160, 300, 2), 1)
    assert.equal(pageFromScroll(900, 300, 2), 1)
    assert.equal(pageFromScroll(-20, 300, 2), 0)
    assert.equal(pageFromScroll(100, 0, 2), 0)
  })
})

describe('timedRequest', () => {
  test('按时返回就用结果，start 拿到的是未中止的 signal', async () => {
    let got
    const r = timedRequest((signal) => { got = signal; return Promise.resolve(1) }, 50)
    assert.equal(await r.promise, 1)
    assert.equal(got.aborted, false)
  })

  test('超时 reject，并中止发出去的请求', async () => {
    let got
    const r = timedRequest((signal) => { got = signal; return new Promise(() => {}) }, 10)
    await assert.rejects(r.promise, /timeout/)
    assert.equal(got.aborted, true)
  })

  test('调 abort() 立即 reject 并中止；请求不理 signal、后来又返回了也不采用', async () => {
    let resolveLate
    const r = timedRequest(() => new Promise((res) => { resolveLate = res }), 1000)
    r.abort()
    resolveLate('late')
    await assert.rejects(r.promise, /aborted/)
    assert.equal(r.signal.aborted, true)
  })

  test('请求自己失败就按失败处理；返回后再 abort 不影响结果', async () => {
    await assert.rejects(timedRequest(() => Promise.reject(new Error('401')), 50).promise, /401/)
    const r = timedRequest(() => Promise.resolve('ok'), 50)
    assert.equal(await r.promise, 'ok')
    r.abort()
  })
})

describe('placeWelcome', () => {
  const blank = () => ({ id: 0, role: 'assistant', text: '', cards: [] })
  const fields = { text: '上午好。我是言行', how: '系统回复 · 不调模型', cards: [{ type: 'welcome' }] }

  test('第一条是问候占位：就地写入，不新增消息', () => {
    const list = [blank(), { id: 3, role: 'user', text: '我还有多少钱' }]
    const first = list[0]
    placeWelcome(list, fields, blank)
    assert.equal(list.length, 2)
    assert.equal(list[0], first)
    assert.equal(first.text, fields.text)
    assert.deepEqual(first.cards, fields.cards)
  })

  test('消息为空（问候占位被撤回）：重建第一条，不报错', () => {
    const list = []
    const first = placeWelcome(list, fields, blank)
    assert.equal(list.length, 1)
    assert.equal(first.id, 0)
    assert.equal(first.role, 'assistant')
    assert.equal(first.text, fields.text)
  })

  test('第一条已不是问候占位：在最前面补一条，原消息不被覆盖', () => {
    const list = [{ id: 5, role: 'user', text: '我还有多少钱' }]
    placeWelcome(list, fields, blank)
    assert.equal(list.length, 2)
    assert.equal(list[0].id, 0)
    assert.equal(list[1].text, '我还有多少钱')
  })
})
