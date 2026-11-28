<script setup>
// 订单弹层（REQ-0007 5.5，规范 §6.6）：列表 H11（分类胶囊、加载更多），点一行进详情 H12（银行 / 机构两栏）。
// 顶栏「订单」打开列表；回执「查看原单」、App 的 openOrder(id) 直接进详情。
// 详情子页压一条返回记录（backstack.sheetEntry，同 McpSettings），手机返回键先回列表，再按才关弹层。
// 只读：详情页「刷新」只重调 H12，不新建订单、不调写接口。
import { computed, nextTick, ref, watch } from 'vue'
import { sheetEntry } from '../../backstack'
import { order as fetchOrder, orders as fetchOrders } from '../../sceneApi'
import { bankState, DOMAINS, fen, mdhm, moduleLabel, providerName, providerState } from '../../sceneLabels'

const props = defineProps({
  show: { type: Boolean, default: false },
  entry: { type: Object, default: null }, // { domain, tripId, orderId }：每次打开换一个新对象
})
const emit = defineEmits(['update:show'])

const PAGE = 20
const domain = ref('')
const tripId = ref(null)
const list = ref({ state: 'idle', items: [], next: null, more: false, moreError: false })
const detailId = ref('')
const detail = ref({ state: 'idle', view: null, refreshing: false })
const dir = ref('ord-fwd')
const body = ref(null)
const backBtn = ref(null)
let listSeq = 0
let detailSeq = 0
let listScroll = 0
let lastRow = ''
const summaries = {} // 列表里的 summary：OrderView 没有 summary 时详情页头部用它

const back = sheetEntry(() => leaveDetail())

// 打开弹层：等弹层自己的返回记录压进去后（flush post）再决定进列表还是详情，保证详情记录在弹层记录上面
watch(() => [props.show, props.entry], ([show], [wasShow, oldEntry] = []) => {
  if (!show) {
    if (wasShow) { back.close(); detailId.value = '' }
    return
  }
  if (wasShow && props.entry === oldEntry) return
  const e = props.entry || {}
  dir.value = 'ord-fwd'
  domain.value = e.domain || ''
  tripId.value = e.tripId || null
  loadList()
  if (e.orderId) openDetail(e.orderId, false)
  else { detailId.value = ''; back.close() }
}, { flush: 'post' })

async function loadList(more = false) {
  const my = ++listSeq
  if (more) { list.value.more = true; list.value.moreError = false } else list.value = { state: 'loading', items: [], next: null, more: false, moreError: false }
  try {
    const r = await fetchOrders({ domain: domain.value || undefined, trip_id: tripId.value || undefined,
      cursor: more ? list.value.next : undefined, limit: PAGE })
    if (my !== listSeq) return
    const items = r.items || []
    for (const it of items) summaries[it.order_id] = it.summary
    list.value = { state: 'ready', items: more ? [...list.value.items, ...items] : items, next: r.next_cursor || null, more: false, moreError: false }
    // 直接进详情时列表晚到：同样用这次已读到的详情覆盖（只认当前打开的这一笔，不用上次留下的旧详情）
    if (detailId.value && detail.value.view?.order_id === detailId.value) syncRow(detail.value.view)
  } catch {
    if (my !== listSeq) return
    // 加载更多失败：保留已加载的行和 cursor，重试用同一个 cursor
    if (more) Object.assign(list.value, { more: false, moreError: true })
    else list.value = { state: 'error', items: [], next: null, more: false, moreError: false }
  }
}

function pickDomain(key) {
  if (domain.value === key) return
  domain.value = key
  loadList()
}

async function loadDetail(refresh = false) {
  const my = ++detailSeq
  if (refresh) detail.value.refreshing = true
  else detail.value = { state: 'loading', view: null, refreshing: false }
  try {
    const v = await fetchOrder(detailId.value)
    if (my !== detailSeq) return
    detail.value = { state: 'ready', view: v, refreshing: false }
    syncRow(v)
  } catch (e) {
    if (my !== detailSeq) return
    detail.value = { state: e.status === 404 ? 'missing' : 'error', view: refresh ? detail.value.view : null, refreshing: false }
  }
}

// H12 会对账（如待退款变已退）：用详情结果覆盖列表里同一笔的状态字段，返回列表不再显示 H11 的旧状态
function syncRow(v) {
  const row = v && list.value.items.find((it) => it.order_id === v.order_id)
  if (!row) return
  for (const k of ['bank_state', 'provider_state', 'stale', 'as_of', 'amount_fen']) {
    if (k in v) row[k] = v[k]
  }
}

function openDetail(id, fromList = true) {
  if (fromList) {
    listScroll = body.value?.scrollTop || 0
    lastRow = id
  }
  dir.value = 'ord-fwd'
  detailId.value = id
  back.open()
  loadDetail()
  nextTick(() => {
    if (body.value) body.value.scrollTop = 0
    backBtn.value?.focus({ preventScroll: true })
  })
}

// 原单跳原单：留在详情页，换一笔
function openParent(id) {
  detailId.value = id
  loadDetail()
  nextTick(() => { if (body.value) body.value.scrollTop = 0 })
}

function leaveDetail() {
  if (!detailId.value) return
  dir.value = 'ord-back'
  detailId.value = ''
  back.close()
  if (list.value.state === 'idle') loadList()
  nextTick(() => {
    if (body.value) body.value.scrollTop = listScroll
    body.value?.querySelector(`.ord[data-order="${lastRow}"]`)?.focus({ preventScroll: true })
  })
}

const rowLabel = (it) => {
  const b = bankState(it.bank_state)
  const p = providerState(it.domain, it.provider_state)
  return `${it.summary}，银行${b.label}，${providerName(it.domain)}${p.label}`
}

const view = computed(() => detail.value.view)
const bank = computed(() => view.value && bankState(view.value.bank_state))
const prov = computed(() => view.value && providerState(view.value.domain, view.value.provider_state))
const kv = computed(() => {
  const v = view.value
  if (!v) return []
  return [
    ['金额', v.amount_fen != null ? fen(v.amount_fen) : ''],
    ['退款', v.refund_fen ? fen(v.refund_fen) : '', 'refund'],
    ['回执号', v.receipt_ref],
    ['机构单号', v.provider_order_ref],
    ['票号', v.ticket_ref],
    ['行程号', v.trip_id],
    ['原单', v.parent_order_id, 'parent'],
    ['更新时间', mdhm(v.as_of)],
  ].filter(([, val]) => val)
})
</script>

<template>
  <van-popup :show="show" position="bottom" round closeable class="sheet-pop" teleport="body"
             :style="{ height: '82%', background: 'var(--bg)' }" @update:show="emit('update:show', $event)">
    <div class="sheet-frame orders" data-testid="order-sheet">
      <div class="sheet-head head"><b class="sheet-title">订单</b></div>
      <div v-if="!detailId" class="chips" role="group" aria-label="订单分类">
        <button v-for="d in DOMAINS" :key="d.key" type="button" class="chip" :class="{ on: domain === d.key }"
                :aria-pressed="domain === d.key" @click="pickDomain(d.key)">{{ d.label }}</button>
      </div>
      <div ref="body" class="body">
        <Transition :name="dir">
          <section v-if="!detailId" key="list" class="pane" data-testid="order-list">
            <div v-if="list.state === 'loading' || list.state === 'idle'" class="rows" aria-busy="true" aria-label="正在读取订单">
              <div v-for="n in 3" :key="n" class="ord skel"><i /><i /></div>
            </div>
            <div v-else-if="list.state === 'error'" class="callout red" role="alert">
              订单读取失败
              <button type="button" class="link" @click="loadList()">重试</button>
            </div>
            <p v-else-if="!list.items.length" class="empty">还没有跨场景订单。点外卖、网购、缴水电费或买票之后会出现在这里。</p>
            <template v-else>
              <div class="rows">
                <button v-for="it in list.items" :key="it.order_id" type="button" class="ord" :data-order="it.order_id"
                        :aria-label="rowLabel(it)" @click="openDetail(it.order_id)">
                  <span class="l1">
                    <b class="sum">{{ it.summary }}</b>
                    <b v-if="it.amount_fen != null" class="amt">{{ fen(it.amount_fen) }}</b>
                  </span>
                  <span class="l2">
                    <span class="badges">
                      <span class="badge" :class="bankState(it.bank_state).tone">银行 {{ bankState(it.bank_state).label }}</span>
                      <span class="badge" :class="providerState(it.domain, it.provider_state).tone">
                        {{ providerName(it.domain) }} {{ providerState(it.domain, it.provider_state).label }}
                      </span>
                    </span>
                    <span v-if="it.as_of" class="time">{{ mdhm(it.as_of) }}</span>
                  </span>
                </button>
              </div>
              <button v-if="list.next" type="button" class="more" :disabled="list.more" @click="loadList(true)">
                {{ list.more ? '正在加载…' : list.moreError ? '加载失败，重试' : '加载更多' }}
              </button>
              <p v-else class="foot">只显示你本人的订单</p>
            </template>
          </section>

          <section v-else :key="`d-${detailId}`" class="pane detail" data-testid="order-detail">
            <button ref="backBtn" type="button" class="back" @click="leaveDetail">
              <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
                <path d="M9 3L5 7l4 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
              </svg>订单
            </button>
            <div v-if="detail.state === 'loading'" class="rows" aria-busy="true" aria-label="正在读取订单详情">
              <div v-for="n in 3" :key="n" class="ord skel"><i /><i /></div>
            </div>
            <p v-else-if="detail.state === 'missing'" class="empty">这笔订单不存在，或不属于当前账号</p>
            <div v-else-if="detail.state === 'error' && !view" class="callout red" role="alert">
              订单详情读取失败
              <button type="button" class="link" @click="loadDetail()">重试</button>
            </div>
            <template v-else-if="view">
              <div class="d-head">
                <h3 class="d-title">{{ view.summary || summaries[view.order_id] || `${moduleLabel(view.domain)}订单` }}</h3>
                <span class="caption">订单号 {{ view.order_id }}</span>
                <span v-if="view.amount_fen != null" class="d-money">{{ fen(view.amount_fen) }}</span>
              </div>
              <div class="cols">
                <div class="col" data-testid="order-bank">
                  <span class="col-name">银行</span>
                  <span class="badge" :class="bank.tone">{{ bank.label }}</span>
                  <span v-if="view.bank_note" class="col-note">{{ view.bank_note }}</span>
                </div>
                <div class="col" data-testid="order-provider">
                  <span class="col-name">{{ providerName(view.domain) }}</span>
                  <span class="badge" :class="prov.tone">{{ prov.label }}</span>
                  <span v-if="view.provider_note" class="col-note">{{ view.provider_note }}</span>
                </div>
              </div>
              <div v-if="view.stale" class="callout yellow" role="status" data-testid="order-stale">
                {{ moduleLabel(view.domain) }}服务当前未连接，机构状态停在 {{ mdhm(view.as_of) }}。银行回执仍然有效。
              </div>
              <template v-if="prov.pending">
                <div class="callout yellow" role="status" data-testid="order-pending">
                  机构结果还没回来，言行会按原单继续查询。请勿重复付款。
                </div>
                <van-button class="refresh" size="small" block :loading="detail.refreshing" @click="loadDetail(true)">刷新</van-button>
              </template>
              <p v-if="detail.state === 'error'" class="err" role="alert">刷新失败，请稍后再试</p>
              <div class="kv">
                <div v-for="[k, v, kind] in kv" :key="k" class="kv-row">
                  <span class="k">{{ k }}</span>
                  <button v-if="kind === 'parent'" type="button" class="link v" @click="openParent(v)">{{ v }} ›</button>
                  <span v-else class="v" :class="{ refund: kind === 'refund' }">{{ v }}</span>
                </div>
              </div>
            </template>
          </section>
        </Transition>
      </div>
    </div>
  </van-popup>
</template>

<style scoped>
.head { background: var(--bg); box-shadow: none; padding-bottom: 6px; }
.chips { flex: none; display: flex; gap: 6px; overflow-x: auto; padding: 2px var(--space-4) 10px; scrollbar-width: none; }
.chips::-webkit-scrollbar { display: none; }
.chip {
  flex: none; height: 30px; padding: 0 var(--space-3); border: 0; border-radius: var(--radius-pill);
  background: var(--surface); color: var(--ink-2); font: inherit; font-size: var(--fs-xs); cursor: pointer;
}
.chip.on { background: var(--brand); color: var(--on-brand); font-weight: 500; }
.body {
  position: relative; flex: 1 1 auto; min-height: 0; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch; padding-bottom: calc(var(--space-6) + env(safe-area-inset-bottom));
}
.pane { box-sizing: border-box; display: flex; flex-direction: column; gap: var(--space-3); padding: 0 var(--space-4); }
.rows { background: var(--surface); border-radius: var(--radius-md); overflow: hidden; }

/* 列表行：72 高，整行是按钮 */
.ord {
  width: 100%; min-height: 72px; box-sizing: border-box; display: flex; flex-direction: column; justify-content: center; gap: 6px;
  padding: 0 var(--space-4); border: 0; margin: 0; background: var(--surface); font: inherit; color: var(--ink);
  text-align: left; cursor: pointer; box-shadow: inset 0 -1px 0 var(--line-soft); -webkit-tap-highlight-color: transparent;
}
.ord:last-child { box-shadow: none; }
.ord:active:not(.skel) { background: var(--surface-2); }
.ord:focus-visible, .chip:focus-visible, .back:focus-visible, .more:focus-visible, .link:focus-visible { outline: 2px solid var(--info); outline-offset: -2px; }
.l1, .l2 { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); }
.sum { min-width: 0; font-size: var(--fs-body); line-height: 21px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.amt { flex: none; font-size: var(--fs-body); line-height: 21px; font-weight: 600; font-variant-numeric: tabular-nums; }
.badges { display: flex; gap: 6px; min-width: 0; flex-wrap: wrap; }
.time { flex: none; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.skel { cursor: default; }
.skel i { display: block; height: 14px; width: 70%; border-radius: var(--radius-xs); background: var(--surface-2); }
.skel i + i { width: 45%; }

.badge {
  flex: none; display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: var(--radius-pill);
  font-size: var(--fs-xs); font-weight: 500; white-space: nowrap;
}
.badge.green { background: var(--green-soft); color: var(--green-ink); }
.badge.info { background: var(--info-soft); color: var(--info); }
.badge.yellow { background: var(--yellow-tint); color: var(--yellow-ink); }
.badge.neutral { background: var(--surface-2); color: var(--muted); }

.empty {
  margin: 0; padding: 14px var(--space-4); background: var(--surface); border-radius: var(--radius-md);
  font-size: var(--fs-sm); line-height: 20px; color: var(--muted);
}
.more { align-self: center; padding: var(--space-2); border: 0; background: none; font: inherit; font-size: var(--fs-sm); color: var(--brand); cursor: pointer; }
.more:disabled { color: var(--muted); cursor: default; }
.foot { margin: 0; text-align: center; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.callout { padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); font-size: var(--fs-sm); line-height: 20px; }
.callout.red { background: var(--red-soft); color: var(--red-ink); display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); }
.callout.yellow { background: var(--yellow-tint); color: var(--yellow-ink); }
.link { padding: 0; border: 0; background: none; font: inherit; color: var(--brand); cursor: pointer; }
.err { margin: 0; font-size: var(--fs-xs); line-height: 18px; color: var(--red-ink); }

/* 详情 */
.back {
  align-self: flex-start; display: inline-flex; align-items: center; gap: 2px; height: 32px; padding: 0; border: 0;
  background: none; font: inherit; font-size: var(--fs-body); color: var(--brand); cursor: pointer;
}
.d-head { display: flex; flex-direction: column; gap: 2px; margin: 0 var(--space-1); }
.d-title { margin: 0; font-size: var(--fs-title); line-height: 22px; font-weight: 600; color: var(--ink); }
.caption { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.d-money { margin-top: var(--space-1); font-size: var(--fs-money-md); line-height: 26px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--ink); }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-2); }
.col { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; padding: var(--space-3); border-radius: var(--radius-md); background: var(--surface); min-width: 0; }
.col-name { font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); }
.col-note { font-size: var(--fs-sm); line-height: 20px; color: var(--ink); }
.refresh { height: 38px; background: var(--surface); }
.kv { background: var(--surface); border-radius: var(--radius-md); overflow: hidden; }
.kv-row {
  display: flex; justify-content: space-between; gap: var(--space-3); padding: 10px var(--space-4);
  font-size: var(--fs-body); line-height: 21px; box-shadow: inset 0 -1px 0 var(--line-soft);
}
.kv-row:last-child { box-shadow: none; }
.kv-row .k { flex: none; color: var(--muted); }
.kv-row .v { text-align: right; word-break: break-all; color: var(--ink); }
.kv-row .link.v { color: var(--brand); }
.kv-row .v.refund { color: var(--green-ink); }

/* 列表 ↔ 详情：左右滑 200ms，同 McpSettings */
.ord-fwd-enter-active, .ord-fwd-leave-active, .ord-back-enter-active, .ord-back-leave-active { transition: transform 0.2s ease-out; }
.ord-fwd-leave-active, .ord-back-leave-active { position: absolute; top: 0; left: 0; right: 0; }
.ord-fwd-enter-from, .ord-back-leave-to { transform: translateX(100%); }
.ord-fwd-leave-to, .ord-back-enter-from { transform: translateX(-100%); }
@media (prefers-reduced-motion: reduce) {
  .ord-fwd-enter-active, .ord-fwd-leave-active, .ord-back-enter-active, .ord-back-leave-active { transition: none; }
}
</style>
