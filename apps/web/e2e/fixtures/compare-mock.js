// 对比页的接口拦截：后端 GET /wealth/compare、GET /wealth/products 完成前，用契约样例（*.contract.json）返回数据。
// responses 里有的 codes 原样返回；其他组合从 pool（全部 7 款）里按请求顺序取出，结构和契约一致。
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const load = (f) => JSON.parse(readFileSync(join(here, f), 'utf8'))
export const compareFx = load('compare-page.contract.json')
export const productsFx = load('products.contract.json')

const NEUTRAL = '没有绝对的好坏，取决于这笔钱多久要用、能承受多大波动。'

export function buildCompare(codes, { expired = false } = {}) {
  const key = codes.join(',')
  const hit = (expired ? compareFx.expired : compareFx.responses)[key]
  if (hit) return structuredClone(hit)
  const pool = compareFx.pool
  const idx = codes.map((c) => pool.codes.indexOf(c))
  if (idx.some((i) => i < 0)) return null
  const pick = (obj) => (obj ? Object.fromEntries(codes.map((c) => [c, obj[c]])) : obj)
  const profile = expired ? productsFx.expired.profile : pool.profile
  const products = idx.map((i) => structuredClone(pool.products[i]))
  if (expired) for (const p of products) p.fit = { ok: null, text: '完成风险测评后可知' }
  const rows = pool.rows.map((r) => ({
    label: r.label,
    values: r.label === '是否适合你' ? products.map((p) => p.fit.text) : idx.map((i) => r.values[i]),
  }))
  const s = pool.series
  return {
    codes, products, rows, audience: idx.map((i) => pool.audience[i]), conclusion: NEUTRAL, profile,
    series: { days: s.days, nav: pick(s.nav), cum_bp: pick(s.cum_bp), yield7d_bp: pick(s.yield7d_bp), per10k: pick(s.per10k) },
    periods: pool.periods.map((p) => ({ ...p, bp: pick(p.bp) })),
    return_1y_bp: pick(pool.return_1y_bp), drawdown_1y_bp: pick(pool.drawdown_1y_bp),
    disclaimer: pool.disclaimer, source: pool.source, as_of: pool.as_of,
  }
}

// 产品详情（WealthProductSheet）的最小假数据：只在没有后端时用（standalone: true）
function fakeDetail(code) {
  const p = productsFx.ok.items.find((x) => x.code === code)
  if (!p) return null
  return {
    code: p.code, name: p.name, kind: p.kind, risk: p.risk, risk_n: p.risk_level, term: p.term, yield_label: p.yield_label,
    yield: p.yield, intro: '[产品简介]', min_purchase: p.min_purchase, min_purchase_fen: p.min_purchase_fen,
    series: Array.from({ length: 13 }, (_, i) => ({ nav: 1 + i * 0.002 })), returns: [['近1月', '0.13%'], ['近3月', '0.40%'], ['近1年', '1.62%']],
    rows: [['产品类型', p.kind], ['风险等级', p.risk]], disclosure: '风险揭示：[示例]', can_buy: p.fit.ok === true,
    problem: p.fit.ok === false ? '超出你的风险承受能力，不能购买' : '', account: { name: '一类户', tail: '8888', balance: '50,000.00', balance_fen: 5_000_000 },
    disclaimer: compareFx.pool.disclaimer, source: compareFx.pool.source, as_of: compareFx.pool.as_of,
  }
}

const json = (route, status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })

/**
 * 在 page 上拦截理财接口。
 * opts.expired      测评过期
 * opts.failCompare  对比接口返回 500（出错态）
 * opts.delayMs      对比接口延迟（加载态）
 * opts.standalone   没有后端时同时拦截 /api/health（关掉进入前核身）和产品详情
 */
export async function mockWealth(page, opts = {}) {
  const { expired = false, failCompare = false, delayMs = 0, standalone = false } = opts
  const calls = { compare: [], products: 0 }
  await page.route('**/api/wealth/compare**', async (route) => {
    const url = new URL(route.request().url())
    const codes = (url.searchParams.get('codes') || '').split(',').filter(Boolean)
    calls.compare.push(codes)
    if (delayMs) await new Promise((r) => setTimeout(r, delayMs))
    if (failCompare) return json(route, 500, { detail: '服务暂时不可用' })
    if (codes.length < 2 || codes.length > 4) return json(route, 400, { detail: '请选择 2–4 款产品' })
    const body = buildCompare(codes, { expired })
    return body ? json(route, 200, body) : json(route, 400, { detail: `产品代码不存在：${codes.join(',')}` })
  })
  await page.route(/\/api\/wealth\/products(\?.*)?$/, (route) => {
    calls.products += 1
    return json(route, 200, expired ? productsFx.expired : productsFx.ok)
  })
  if (standalone) {
    await page.route('**/api/health', (route) => json(route, 200, { ok: true, llm: null, entry_face_required: false }))
    await page.route(/\/api\/wealth\/products\/[^/?]+$/, (route) => {
      const code = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop())
      const d = fakeDetail(code)
      return d ? json(route, 200, d) : json(route, 404, { detail: '产品不存在' })
    })
  }
  return calls
}
