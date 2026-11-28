<script setup>
// 午餐场景卡 food_scene（设计规范 §6.1–§6.4）：从送达约束到本单报价。组件自己调 D01、D02、D03；
// 付款不在这里办：「去确认」推一张公共付款卡 scene_checkout，由它生成确认卡。
import { computed, inject, onMounted, onUnmounted, reactive, ref } from 'vue'
import { deadlineOf, leftMs, stamp } from '../../../scenes/ttl'
import { showToast } from 'vant'
import { foodShopApi } from '../../../scenes/foodShopApi'
import AddressSheet from './AddressSheet.vue'
import ConstraintSheet from './ConstraintSheet.vue'
import { addMin, countdown, dateOf, hm, isoAt, todayCn, toMin, windowLabel, yuan } from './format'
import { specLabel as specName } from './labels'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome'])
const scene = inject('scene', null) // 5 号包提供 openMcp；没有时不显示「去设置查看」

const c = props.card
const budget = ref(c.budget_fen)
const lead = ref(c.lead_min ?? 10)
const meeting = ref(c.meeting_at || '')
const deadline = ref(c.deliver_before || (c.meeting_at ? addMin(c.meeting_at, -(c.lead_min ?? 10)) : ''))
const source = ref(c.deadline_source || (c.meeting_at && !c.deliver_before ? 'calendar' : 'manual'))

// init / need_deadline / loading / list / empty / error / disconnected / checkout
const phase = ref('init')
// 对话出卡时 scene_data 已带首屏候选（后端按同样条件查过 D02），直接用，不再请求一次
const initial = Array.isArray(c.eligible) && !!c.deliver_before
const options = ref({ eligible: c.eligible || [], excluded: c.excluded || [] })
const changeNote = ref('') // 回到候选时的黄色说明
const openRef = ref('')
const spec = ref('')
const qty = ref(1)
const busy = ref(false)
const quote = ref(null)
const withheld = ref(false)
const checkoutFen = ref(0)
const left = ref(0)
let timer
const grants = new Map() // 餐品 item_ref → {grant_ref, address_ref, expires_at}；后端许可按餐品（context_ref）核对，只在这张卡里复用
const quoteSel = ref(null) // 提交 D03 时的选择快照：报价行和付款卡只读它，不读当前控件
let alive = true // 卸载后迟到的结果不再写状态
let optSeq = 0 // D02 只应用最新一次请求
let quoteSeq = 0 // 收起、换项后迟到的 D03 结果丢弃

const sheet = reactive({ addr: false, cons: false })
let afterGrant = null

const deadlineHm = computed(() => hm(deadline.value))
const sourceNote = computed(() => {
  if (!deadline.value) return '日历服务暂不可用，请填写收餐截止时间。'
  if (meeting.value) return `${hm(meeting.value)} 的会议提前 ${lead.value} 分钟收餐，${source.value === 'calendar' ? '会议时间来自日历' : '是你填写的时间'}。`
  return source.value === 'calendar' ? '收餐截止来自日历。' : '收餐截止是你填写的时间。'
})
const totalOf = (it) => (it.food_fen || 0) + (it.delivery_fen || 0)
const latestOf = (it) => it.eta_window?.end_at

// 推荐标签：优先用后端 highlight；没有时最早送达的标「较早送达」，含费价最低的标「价格较低」，同一项只给一个
const tags = computed(() => {
  const list = options.value.eligible || []
  const out = {}
  if (list.some((i) => i.highlight)) {
    for (const i of list) if (i.highlight) out[i.item_ref] = i.highlight
    return out
  }
  if (!list.length) return out
  const early = [...list].sort((a, b) => (toMin(latestOf(a)) ?? 1e9) - (toMin(latestOf(b)) ?? 1e9))[0]
  out[early.item_ref] = '较早送达'
  const cheap = [...list].sort((a, b) => totalOf(a) - totalOf(b))[0]
  if (cheap.item_ref !== early.item_ref) out[cheap.item_ref] = '价格较低'
  return out
})
const opened = computed(() => options.value.eligible.find((i) => i.item_ref === openRef.value) || null)
const focus = computed(() => !!opened.value && (!!quote.value || withheld.value))
const specLabel = computed(() => (opened.value?.specs?.includes(spec.value) ? specName(spec.value) : ''))
const expired = computed(() => !!quote.value && left.value <= 0)
const badge = computed(() => {
  if (phase.value === 'need_deadline') return '待填截止'
  if (phase.value === 'checkout') return `已选${opened.value?.name || ''}`
  if (phase.value === 'list' || phase.value === 'empty') return `可选 ${options.value.eligible.length} 份`
  return ''
})

const say = (iso) => { const t = hm(iso); return t ? `${Number(t.slice(0, 2))} 点 ${Number(t.slice(3))} 分` : '' }
const ariaOk = (it) => [`${it.name}，含配送费 ${totalOf(it) / 100} 元`, latestOf(it) && `最晚 ${say(latestOf(it))}送达`, tags.value[it.item_ref]]
  .filter(Boolean).join('，')
const lateReason = (it) => (latestOf(it) && toMin(latestOf(it)) > toMin(deadline.value)
  ? `最晚 ${hm(latestOf(it))} 送达，晚于 ${deadlineHm.value} 截止` : (it.reason || '不符合当前条件'))
const ariaOff = (it) => `${it.name}，${lateReason(it).replace(/(\d{2}):(\d{2})/g, (_, h, m) => `${Number(h)} 点 ${Number(m)} 分`)}，不可选`

// ---- 截止时间：卡片已带就直接用；否则读 D01，取当天 11:00–14:00 第一个会议 ----
async function deriveDeadline() {
  const day = todayCn()
  try {
    const r = await foodShopApi.calendarEvents(isoAt(day, '11:00'), isoAt(day, '14:00'))
    const first = (r.items || [])
      .filter((e) => { const m = toMin(e.start_at); return m != null && m >= 660 && m <= 840 })
      .sort((a, b) => toMin(a.start_at) - toMin(b.start_at))[0]
    if (first) {
      meeting.value = first.start_at
      deadline.value = addMin(first.start_at, -lead.value)
      source.value = 'calendar'
    }
  } catch { /* 日历未连接（409 module_disconnected）或没有响应：改为手填 */ }
}

async function loadOptions() {
  if (!alive) return
  const seq = ++optSeq
  phase.value = 'loading'
  try {
    const r = await foodShopApi.foodOptions({ area_ref: c.area_ref, budget_fen: budget.value, deliver_before: deadline.value })
    if (!alive || seq !== optSeq) return
    options.value = { eligible: r.eligible || [], excluded: r.excluded || [] }
    phase.value = options.value.eligible.length ? 'list' : 'empty'
  } catch (e) {
    if (!alive || seq !== optSeq) return
    phase.value = e.code === 'MODULE_DISCONNECTED' ? 'disconnected' : 'error'
  }
}

onMounted(async () => {
  if (initial) { phase.value = options.value.eligible.length ? 'list' : 'empty'; return }
  if (!deadline.value) await deriveDeadline()
  if (!alive) return
  if (deadline.value) loadOptions()
  else phase.value = 'need_deadline'
})
onUnmounted(() => { alive = false; clearInterval(timer) })

function openMcp() {
  scene?.openMcp?.('food', { onReturn: () => (deadline.value ? loadOptions() : null) })
}

// ---- 修改截止和预算 ----
const consMode = computed(() => (meeting.value ? 'meeting' : 'deadline'))
function onConstraint(v) {
  budget.value = v.budget_fen
  if (v.meeting) {
    if (v.meeting !== hm(meeting.value) || v.lead !== lead.value) source.value = 'manual'
    meeting.value = isoAt(dateOf(meeting.value), v.meeting)
    lead.value = v.lead
    deadline.value = addMin(meeting.value, -v.lead)
  } else {
    deadline.value = isoAt(dateOf(deadline.value) || todayCn(), v.deadline)
    source.value = 'manual'
  }
  collapse()
  changeNote.value = ''
  loadOptions()
}

// ---- 选餐 ----
function collapse() {
  quoteSeq += 1
  openRef.value = ''
  quote.value = null
  quoteSel.value = null
  withheld.value = false
  clearInterval(timer)
}
function toggle(it) {
  if (busy.value) return
  if (openRef.value === it.item_ref) { collapse(); return }
  collapse()
  openRef.value = it.item_ref
  spec.value = it.specs?.[0] || ''
  qty.value = 1
}

// 缓存的许可过期就作废，重新弹层
function validGrant(recipient) {
  const g = grants.get(recipient)
  if (g && leftMs(g) <= 0) { grants.delete(recipient); return null }
  return g || null
}
function checkPrice() {
  const it = opened.value
  if (!it || busy.value) return
  const g = validGrant(it.item_ref)
  if (g) { doQuote(g); return }
  afterGrant = (res) => {
    if (!alive || openRef.value !== it.item_ref) return
    if (res.withheld) { withheld.value = true; return }
    const grant = { grant_ref: res.grant_ref, address_ref: res.subject_ref, deadline_ms: deadlineOf(res) }
    grants.set(it.item_ref, grant)
    doQuote(grant)
  }
  sheet.addr = true
}
// H14 只收 recipient=food、purpose=delivery、fields=[address]；context_ref 是餐品，D03 按它核对许可
const addrCard = computed(() => ({
  recipient: 'food', recipient_label: opened.value?.store_name || '门店', purpose: 'delivery',
  purpose_label: '只用于这一单的配送', kind: 'address', context_ref: opened.value?.item_ref, validity_label: '只用于本单配送',
  fields: [{ key: 'address', label: '精确地址', required: true, hint: '所选地址的门牌号' }],
}))
function onGrant(res) { const fn = afterGrant; afterGrant = null; fn?.(res) }

// 后端错误码（大写）：核价时库存不足、超时、超预算、下架都回到候选重新查询
const soldOut = (n) => `${n}刚刚售罄，旧报价已作废，没有扣款。已重新查询，请重新选择。`
const changed = (n) => `${n}的价格或送达时间有变化，旧报价已作废，没有扣款。已重新查询，请重新选择。`
const TEMPLATES = {
  STOCK_CHANGED: soldOut,
  OUT_OF_STOCK: soldOut,
  QUOTE_CHANGED: changed,
  DELIVERY_TOO_LATE: changed,
  OVER_BUDGET: changed,
  ITEM_UNAVAILABLE: changed,
  SPEC_UNAVAILABLE: changed,
  QUOTE_STALE: () => '报价已过期，没有扣款。请重新核对价格。',
}
async function doQuote(grant) {
  const it = opened.value
  const seq = ++quoteSeq
  const sel = { item_ref: it.item_ref, name: it.name, store_label: it.store_name, spec: spec.value, specLabel: specLabel.value,
    qty: qty.value, deadline: deadline.value, grant_ref: grant.grant_ref }
  busy.value = true
  try {
    const q = await foodShopApi.foodQuote({ item_ref: sel.item_ref, spec: sel.spec, quantity: sel.qty,
      address_ref: grant.address_ref, grant_ref: sel.grant_ref, deliver_before: sel.deadline })
    if (!alive || seq !== quoteSeq) return
    quoteSel.value = sel
    quote.value = stamp(q)
    tick()
    clearInterval(timer)
    timer = setInterval(tick, 1000)
  } catch (e) {
    if (!alive || seq !== quoteSeq) return
    if (TEMPLATES[e.code]) {
      changeNote.value = (!e.fallback && e.message) || TEMPLATES[e.code](sel.name)
      collapse()
      loadOptions()
    } else if (e.code === 'MODULE_DISCONNECTED') {
      collapse()
      phase.value = 'disconnected'
    } else {
      showToast(e.message)
    }
  } finally {
    if (alive) busy.value = false
  }
}
function tick() {
  left.value = quote.value ? Math.max(0, Math.round(leftMs(quote.value) / 1000)) : 0
  if (quote.value && left.value <= 0) clearInterval(timer)
}
function requote() { const g = validGrant(opened.value?.item_ref); if (g) doQuote(g); else checkPrice() }

const quoteRows = computed(() => {
  const q = quote.value
  const sel = quoteSel.value
  if (!q || !sel) return []
  const w = q.delivery_window
  const late = w?.end_at && toMin(w.end_at) > toMin(sel.deadline)
  return [
    ['餐品', `${sel.name}${sel.specLabel ? ` · ${sel.specLabel}` : ''} × ${sel.qty}`],
    ['门店', sel.store_label],
    ['送达', w ? `${windowLabel(w)}，${late ? '晚于' : '早于'} ${hm(sel.deadline)} 截止` : ''],
    ['餐费', yuan(q.base_fen)],
    ['配送费', yuan(q.fees_fen)],
  ].filter(([, v]) => v)
})

function goConfirm() {
  const q = quote.value
  const sel = quoteSel.value
  if (!q || !sel || expired.value) return
  const rows = [['收款方', sel.store_label], quoteRows.value[0], ['预计送达', windowLabel(q.delivery_window)]].filter((r) => r?.[1])
  clearInterval(timer)
  checkoutFen.value = q.total_fen
  phase.value = 'checkout'
  emit('outcome', { cards: [{ type: 'scene_checkout', operation: 'food.buy', ref: q.quote_ref, ref_version: q.version,
    title: '外卖下单', amount_fen: q.total_fen, fees_fen: q.fees_fen, expires_at: q.expires_at, deadline_ms: q.deadline_ms, rows,
    grant_ref: sel.grant_ref }] })
}

// 换一份 / 重新选择：回到候选并重新查询
function restart() {
  collapse()
  changeNote.value = ''
  loadOptions()
}
</script>

<template>
  <div class="card scene-food" data-testid="food-scene-card">
    <div class="card-title"><span>午餐候选</span><span v-if="badge" class="lab" data-testid="food-badge">{{ badge }}</span></div>

    <div v-if="phase === 'checkout'" class="note plain first" role="status" data-testid="checkout-note">
      <span>已生成 {{ yuan(checkoutFen) }} 的付款卡，请在下方确认并核身。</span>
      <button type="button" class="lnk" @click="restart">换一份</button>
    </div>

    <template v-else>
      <div v-if="!focus" class="box" data-testid="food-constraints">
        <div class="box-hd"><span>送达条件</span>
          <button v-if="deadline" type="button" class="lnk" @click="sheet.cons = true">修改</button></div>
        <div v-if="c.area_label" class="row"><span class="k">送达区域</span><span class="v">{{ c.area_label }}</span></div>
        <div class="row"><span class="k">预算</span><span class="v num">{{ yuan(budget) }} 以内（含配送费）</span></div>
        <div class="row"><span class="k">收餐截止</span>
          <span v-if="deadline" class="v num strong" data-testid="food-deadline">{{ deadlineHm }}</span>
          <span v-else class="v muted" data-testid="food-deadline">未填写</span></div>
        <div v-if="phase !== 'init'" class="src-note">{{ sourceNote }}</div>
      </div>

      <van-button v-if="phase === 'need_deadline'" type="danger" class="b38 block" @click="sheet.cons = true">填写截止时间</van-button>

      <div v-if="changeNote && !focus" class="note yellow" role="status" data-testid="change-note"><span>{{ changeNote }}</span></div>

      <div v-if="phase === 'init' || phase === 'loading'" class="state" role="status">
        <van-loading size="16" />{{ deadline ? `正在按 ${deadlineHm} 截止查询外卖` : '正在读取日历' }}</div>
      <template v-else-if="phase === 'error'">
        <div class="state">外卖服务暂时没有响应，没有产生扣款。</div>
        <van-button size="small" class="b38 block" @click="loadOptions">重试</van-button>
      </template>
      <div v-else-if="phase === 'disconnected'" class="note plain" data-testid="food-disconnected">
        <span>外卖服务未连接，暂时无法推荐餐品。</span>
        <button v-if="scene?.openMcp" type="button" class="lnk" @click="openMcp">去设置查看</button>
      </div>

      <template v-else-if="phase === 'list' || phase === 'empty'">
        <template v-if="phase === 'empty' && !focus">
          <div class="state" data-testid="food-empty">{{ budget / 100 }} 元以内没有能在 {{ deadlineHm }} 前送到的餐品。可以放宽预算或推迟截止。</div>
          <van-button size="small" class="b38 block" @click="sheet.cons = true">修改条件</van-button>
        </template>
        <div v-if="phase === 'list' && !focus" class="sec">可以在 {{ deadlineHm }} 前送到</div>
        <template v-for="(it, i) in options.eligible" :key="it.item_ref">
          <div v-if="!focus || it.item_ref === openRef" class="it" :class="{ on: it.item_ref === openRef }" data-testid="food-option">
            <button type="button" class="it-head" :aria-label="ariaOk(it)" :aria-expanded="it.item_ref === openRef" @click="toggle(it)">
              <div class="top"><span><i class="rank">{{ i + 1 }}</i>{{ it.name }}</span><span class="price">{{ yuan(totalOf(it)) }}</span></div>
              <div class="l2"><span v-if="tags[it.item_ref]" class="pill">{{ tags[it.item_ref] }}</span>
                <span v-if="latestOf(it)">最晚 {{ hm(latestOf(it)) }} 送达</span></div>
              <div v-if="!focus" class="l3">{{ it.store_name }} · 含配送费 {{ yuan(it.delivery_fen) }}</div>
            </button>
            <div v-if="it.item_ref === openRef && !focus" class="pick" data-testid="food-pick">
              <template v-if="it.specs?.length">
                <div class="pick-k">规格</div>
                <div class="chips" role="radiogroup" aria-label="规格">
                  <button v-for="s in it.specs" :key="s" type="button" class="chip" :class="{ on: spec === s }"
                          role="radio" :aria-checked="spec === s" :disabled="busy" @click="spec = s">{{ specName(s) }}</button>
                </div>
              </template>
              <div class="step">
                <span class="pick-k">份数</span>
                <span class="stepper">
                  <button type="button" :disabled="busy || qty <= 1" aria-label="减少一份" @click="qty -= 1">−</button>
                  <b data-testid="food-qty">{{ qty }}</b>
                  <button type="button" :disabled="busy || qty >= 5" aria-label="增加一份" @click="qty += 1">+</button>
                </span>
              </div>
              <van-button type="danger" class="b38 block" :loading="busy" :disabled="busy" @click="checkPrice">核对价格</van-button>
            </div>
          </div>
        </template>

        <template v-if="focus && withheld">
          <div class="note plain" role="status" data-testid="withheld-note">
            <span>你没有同意向 {{ opened.store_name }} 分享地址，这份餐不能下单。候选仍可查看。</span>
            <button type="button" class="lnk" @click="restart">重新选择</button>
          </div>
        </template>
        <template v-else-if="focus && quote">
          <div class="box quote" :class="{ faded: expired }" data-testid="food-quote">
            <div class="box-hd"><span>本单报价</span></div>
            <div v-for="[k, v] in quoteRows" :key="k" class="row"><span class="k">{{ k }}</span><span class="v num">{{ v }}</span></div>
            <div class="row total"><span class="k">合计</span><span class="v money-md">{{ yuan(quote.total_fen) }}</span></div>
          </div>
          <template v-if="expired">
            <van-button type="danger" class="b38 block" :loading="busy" :disabled="busy" @click="requote">报价已过期，重新核对价格</van-button>
          </template>
          <template v-else>
            <div class="meta num">报价在 {{ countdown(left) }} 内有效，确认时银行会再核对价格和库存。</div>
            <div class="btns">
              <van-button size="small" class="b38" @click="restart">重新选择</van-button>
              <van-button size="small" type="danger" class="b38" @click="goConfirm">去确认</van-button>
            </div>
          </template>
        </template>

        <template v-if="options.excluded.length && !focus">
          <div class="sec">超出截止的餐品</div>
          <button v-for="(it, j) in options.excluded" :key="it.item_ref" type="button" class="it off" aria-disabled="true"
                  :aria-label="ariaOff(it)" data-testid="food-excluded">
            <div class="top"><span><i class="rank">{{ options.eligible.length + j + 1 }}</i>{{ it.name }}</span>
              <span class="price">{{ yuan(totalOf(it)) }}</span></div>
            <div class="l2"><span class="why">{{ lateReason(it) }}</span></div>
            <div class="l3">{{ it.store_name }} · 含配送费 {{ yuan(it.delivery_fen) }}</div>
          </button>
        </template>

        <div v-if="!focus" class="meta">点一份餐选规格和份数。价格含配送费，下单前会再核对一次。数据来自外卖模拟服务。</div>
      </template>
    </template>

    <AddressSheet v-if="opened" v-model:show="sheet.addr" :card="addrCard" @done="onGrant" />
    <ConstraintSheet v-model:show="sheet.cons" :mode="consMode" :meeting="hm(meeting)" :lead="lead" :deadline="deadlineHm"
                     :budget-fen="budget" @submit="onConstraint" />
  </div>
</template>

<style scoped src="./scene.css"></style>
<style scoped>
.first { margin-top: 0; }
.quote { margin-top: 10px; }
.total { align-items: baseline; }
.money-md { font-size: var(--fs-money-md); line-height: 26px; font-weight: 700; color: var(--ink); }
</style>
