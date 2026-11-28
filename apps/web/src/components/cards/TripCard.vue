<script setup>
// 行程卡（REQ-0007 出差场景，卡片类型 trip / trip_draft；后端对话出的 clarify 卡带 scene=travel 时也由本卡显示，trip_id 在 scene_data 里）：一份行程一张卡，承载条件、铁航比较、关注与意向、已购车票四段。
// 每次操作后按 D17 重读整张卡，不在前端拼状态；同一 trip_id 的多张卡共享 travelStore 里的同一份数据。
// 要扣款、占资、实名出票、退改签、撤回机构意向时推一张 scene_checkout 卡（5 号包 CheckoutCard 办理），本卡不调 H05/H06。
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { showToast } from 'vant'
import { createTrip, requestSlot, withRequestId } from '../../scenes/travelApi'
import { loadPeople, reconcileRefunds, refreshOptions, refreshTrip, releaseTrip, retainTrip, tripEntry } from '../../scenes/travelStore'
import { adaptTrip } from '../../scenes/travelAdapt'
import { TRIP_STAGES } from '../../scenes/travelLabels'
import { arriveIso, hm, md, weekday, yuan } from '../../scenes/travelCheckout'
import TripOptions from './trip/TripOptions.vue'
import TripIntents from './trip/TripIntents.vue'
import TripTickets from './trip/TripTickets.vue'
import TripAllSheet from './trip/TripAllSheet.vue'
import TripEditSheet from './trip/TripEditSheet.vue'
import TripQuoteSheet from './trip/TripQuoteSheet.vue'
import TripAftersaleSheet from './trip/TripAftersaleSheet.vue'
import './trip/trip.css'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome'])

const tripId = ref(props.card.trip_id || props.card.scene_data?.trip_id || '')
const entry = computed(() => (tripId.value ? tripEntry(tripId.value) : null))
// D17 原样存在 store 里，这里结合 D15 候选和乘客档案整理成卡片要显示的样子（阶段、车票行、提醒与意向）
// 班次名、站名、席别按读到过的全部候选找（改了日期或起终点后，旧意向、旧票的班次已不在当前 D15 里）
const known = computed(() => Object.values(entry.value?.seen || {}))
const trip = computed(() => (entry.value?.trip ? adaptTrip(entry.value.trip, { options: known.value, people: entry.value.people || [] }) : null))
const c = computed(() => trip.value?.constraints || {})

// ---- 草稿（H02 trip_draft，还没有 trip_id）----
const draft = ref({
  date: String(props.card.fields?.date || '').slice(0, 10),
  arrive_by: hm(props.card.fields?.arrive_by || ''),
  budget: props.card.fields?.budget_fen != null ? String(props.card.fields.budget_fen / 100) : '',
})
const missing = computed(() => {
  const f = props.card.fields || {}
  return !f.date || !f.arrive_by || f.budget_fen == null
})
// 预算按元填，最多两位小数，换成整数分；不合法就不能开始比较，不静默截断
const BUDGET = /^\d+(\.\d{1,2})?$/
const draftBudgetOk = computed(() => props.card.fields?.budget_fen != null
  || (BUDGET.test(String(draft.value.budget).trim()) && Number(draft.value.budget) > 0))
const draftReady = computed(() => !!(draft.value.date && draft.value.arrive_by && draftBudgetOk.value))
const starting = ref(false)
const startSlot = requestSlot()
async function start() {
  if (starting.value || !draftReady.value) return
  starting.value = true
  const f = props.card.fields || {}
  try {
    const date = f.date || draft.value.date
    const body = {
      from_place: f.from_place, destination: f.destination,
      date,
      arrive_by: arriveIso(date, f.arrive_by || draft.value.arrive_by),
      budget_fen: f.budget_fen ?? Math.round(Number(draft.value.budget) * 100),
      ...(f.event_ref ? { event_ref: f.event_ref } : {}),
    }
    const r = await withRequestId(startSlot, 'D13', body, createTrip)
    tripId.value = r.trip_id
    props.card.trip_id = r.trip_id // 写回消息里的卡片：重新渲染时直接显示行程卡，不会再出草稿、重复建行程
    retainTrip(r.trip_id)
    load()
  } catch (e) {
    showToast(e.message)
  } finally {
    starting.value = false
  }
}

// ---- 完整行程卡 ----
const collapsed = ref(false)
async function load() {
  const id = tripId.value
  const first = !entry.value.trip
  loadPeople(id)
  await refreshTrip(id)
  if (first && trip.value?.intents?.length) collapsed.value = true // 已有关注项时比较段先收起
  await refreshOptions(id)
  // 退款处理中的单（退票、改到更便宜的班次、撤回有款意向）都按 D17 orders 找，逐单读 H12 对账
  const pending = (entry.value.trip?.orders || []).filter((o) => o.bank_state === 'refund_pending').map((o) => o.order_id)
  if (pending.length) reconcileRefunds(id, pending)
}
onMounted(() => { if (tripId.value) { retainTrip(tripId.value); load() } })
onUnmounted(() => { if (tripId.value) releaseTrip(tripId.value) })
const reload = () => refreshTrip(tripId.value)
const reloadAll = () => load()

// 出行未连接：D17 照常返回 200 但 stale=true，D15 回 409 MODULE_DISCONNECTED，任一出现就只读
const disconnected = computed(() => !!entry.value && (entry.value.disconnected || entry.value.optDisconnected || !!entry.value.trip?.stale))
// 车票段的「数据截至」：服务端说过期、出行断开、或最近一次刷新失败（显示的是最后一次成功的数据）
const staleTickets = computed(() => !!trip.value?.stale || disconnected.value || !!entry.value?.error)
// 已退票的行程改过条件后重新进入比较，退票记录照常显示
// 只认改条件那一刻已退的那些票；之后又出票再退，仍按行程已取消显示
const refundedRefs = () => (trip.value?.tickets || []).filter((t) => ['refund_accepted', 'refunded'].includes(t.provider_state)).map((t) => t.ticket_ref)
const stage = computed(() => {
  const s = trip.value?.stage || 'comparing'
  const r = entry.value?.recompare
  return s === 'refunded' && Array.isArray(r) && refundedRefs().every((ref) => r.includes(ref)) ? 'comparing' : s
})
const fromTo = computed(() => {
  const f = trip.value ? c.value : props.card.fields || {}
  return f.from_place && f.destination ? `出差 · ${f.from_place} → ${f.destination}` : '出差行程'
})
const badge = computed(() => {
  if (!tripId.value) return ''
  if (!trip.value && entry.value?.loading) return '读取中'
  return trip.value ? TRIP_STAGES[stage.value] || stage.value : ''
})
const arriveBy = computed(() => hm(c.value.arrive_by))
const lastEdit = ref('')
const condFrom = computed(() => {
  if (lastEdit.value) return lastEdit.value
  const src = c.value.date_source || props.card.field_sources?.date
  return src === 'calendar' ? '日期和会场来自日历' : src === 'manual' ? '日期由你填写' : ''
})
const comparing = computed(() => stage.value === 'comparing')
const options = computed(() => entry.value?.options || [])
// 候选必须是按当前行程版本读的：改了预算或截止后，旧候选的「符合条件」已不作数，新 D15 回来前不能选
const optFresh = computed(() => !trip.value || entry.value?.optVersion == null || entry.value.optVersion === trip.value.version)
// 版本对不上时重读较旧的一边：D17 旧就重读行程，D15 旧就重读候选；同一对版本只补读一次
let refetchedFor = ''
watch(() => [trip.value?.version, entry.value?.optVersion], ([tv, ov]) => {
  const key = `${tv}/${ov}`
  if (optFresh.value || entry.value.optLoading || entry.value.loading || refetchedFor === key) return
  refetchedFor = key
  if (ov > tv) refreshTrip(tripId.value)
  else refreshOptions(tripId.value)
})
// 已有某乘客的有效车票（含出票中）：这位乘客的预售不能再补尾款出票
const ticketedPassengers = computed(() => (trip.value?.tickets || [])
  .filter((t) => ['issued', 'issuing'].includes(t.provider_state)).map((t) => t.passenger_ref).filter(Boolean))
const ticketed = computed(() => ['issuing', 'ticketed', 'changed'].includes(stage.value))
const metaMap = computed(() => entry.value?.mapAvailable !== false && options.value.some((o) => o.door_arrival))

// 弹层
const editOpen = ref(false)
const quoteOpen = ref(false)
// 弹层里的班次按 offer_ref 实时取 store 里的最新候选：别的卡刷新了 D15（如地图恢复后变成不符合条件），弹层跟着变
const quoteRef = ref('')
const quoteOption = computed(() => quoteAct.value?.intent.offer || options.value.find((o) => o.offer_ref === quoteRef.value) || null)
const quoteClass = ref('')
const quoteForce = ref(false)
const quoteAct = ref(null) // 从意向撤回或补尾款：{ kind: 'withdraw' | 'balance', intent }
const afterOpen = ref(false)
const afterTicket = ref(null)

function onSaved(changes) {
  if (changes.arrive_by) lastEdit.value = `到会场截止由你改为 ${hm(changes.arrive_by)}`
  if (trip.value?.stage === 'refunded') entry.value.recompare = refundedRefs()
  reloadAll()
}
function pickOption(o) {
  if (!optFresh.value) return
  quoteRef.value = o.offer_ref
  quoteClass.value = ''
  quoteForce.value = false
  quoteAct.value = null
  quoteOpen.value = true
}
// 候补兑现、预留后去购票：重新走选票弹层的购票段（重新 D16 报价）
function buyFromIntent(it) {
  // 拿到原班次和供应方（实名分享的接收方）之前不提供购票；TripIntents 里按钮已禁用，这里再守一道
  const o = options.value.find((x) => x.offer_ref === it.offer_ref)
  if (!o?.provider_ref || o.eligible === false || disconnected.value || !optFresh.value) return // 现在不符合条件（如预算调低）就不能按它购票
  quoteRef.value = o.offer_ref
  quoteClass.value = it.class_ref || ''
  quoteForce.value = true
  quoteAct.value = null
  quoteOpen.value = true
}
// 原意向的撤回、补尾款始终使用 D17 原班次快照。
function actOnIntent({ kind, intent }) {
  const o = intent.offer
  if (!o || disconnected.value) return
  quoteRef.value = o.offer_ref
  quoteClass.value = o.class_ref || ''
  quoteForce.value = false
  quoteAct.value = { kind, intent }
  quoteOpen.value = true
}
// 全部行程页：点一班先关掉本页，再和卡里点班次一样走选票弹层
const allOpen = ref(false)
const allTitle = computed(() => `全部行程 · ${c.value.from_place || ''} → ${c.value.destination || ''}`)
const condSummary = computed(() => `${md(c.value.date)} ${weekday(c.value.date)} · ${arriveBy.value} 前到会场 · 预算 ${yuan(c.value.budget_fen)}`)
// 行程上 mode 为 null 表示两种方式都要；只有行程数据里没有 mode 字段（旧后端）时才看消息里的快照
const tripMode = computed(() => ('mode' in c.value ? c.value.mode : props.card.scene_data?.constraints?.mode) || null)
function pickFromAll(o) {
  allOpen.value = false
  pickOption(o)
}
function openAftersale(t) {
  afterTicket.value = t
  afterOpen.value = true
}
// 选票弹层开着时行程版本变了（别处改了条件）：按新条件重新选，撤回、补尾款不受影响
watch(() => trip.value?.version, (v, old) => {
  if (old != null && v !== old && quoteOpen.value && !quoteAct.value) {
    quoteOpen.value = false
    showToast('行程条件已更新，请按新条件重新选择')
  }
})
const push = (out) => emit('outcome', out)
</script>

<template>
  <div class="card trip trip-ui" data-testid="trip-card" :aria-busy="!!entry?.loading">
    <div class="card-title">
      <span>{{ fromTo }}</span>
      <span v-if="badge" class="hd-lab">{{ badge }}</span>
    </div>

    <!-- 草稿：条件框（缺字段时可填）+ 开始比较 -->
    <template v-if="!tripId">
      <div v-if="!missing" class="cond">
        <div class="ch"><span>{{ condFrom ? `出行条件 · ${condFrom}` : '出行条件' }}</span></div>
        <div class="kv">
          <span><i>日期</i><b>{{ md(card.fields.date) }} {{ weekday(card.fields.date) }}</b></span>
          <span><i>到会场</i><b>{{ hm(card.fields.arrive_by) }} 前</b></span>
          <span><i>预算</i><b>{{ yuan(card.fields.budget_fen) }}</b></span>
        </div>
      </div>
      <div v-else class="list draft" data-testid="trip-draft-form">
        <van-field v-if="!card.fields?.date" v-model="draft.date" type="date" label="出发日期" :label-width="84" />
        <van-field v-if="!card.fields?.arrive_by" v-model="draft.arrive_by" type="time" label="到会场截止" :label-width="84" />
        <van-field v-if="card.fields?.budget_fen == null" v-model="draft.budget" type="number" label="预算" :label-width="84"
                   :error-message="draft.budget && !draftBudgetOk ? '预算填金额（元），最多两位小数' : ''">
          <template #extra><span class="unit">元</span></template>
        </van-field>
      </div>
      <div v-if="missing && !card.fields?.date" class="cap hint">日历未连接，请手填出发日期</div>
      <van-button class="start" type="danger" block :loading="starting" :disabled="!draftReady" @click="start">开始比较</van-button>
    </template>

    <template v-else>
      <van-skeleton v-if="!trip && entry.loading" :row="3" class="skel" />

      <div v-if="disconnected" class="co yellow" data-testid="trip-disconnected">
        出行服务未连接，不能查询班次、关注或购票。已付款的车票和回执仍可查看。
      </div>
      <div v-else-if="!trip && entry.error" class="co red retry">
        <span>没能取到行程，请稍后重试。</span><button type="button" class="lk sm" @click="reloadAll">重试</button>
      </div>

      <template v-if="trip">
        <div v-if="entry.error" class="co red retry refresh-fail">
          <span>没能刷新行程，下面是{{ trip.as_of ? ` ${hm(trip.as_of)} ` : '上次读取' }}的数据。</span><button type="button" class="lk sm" @click="reloadAll">重试</button>
        </div>
        <div v-if="stage === 'refunded'" class="co plain retry">
          <span>这段行程已取消。需要重新出行时，可以改条件后重新比较。</span>
          <button v-if="!disconnected" type="button" class="lk sm" @click="editOpen = true">改条件</button>
        </div>
        <div v-else-if="!disconnected" class="cond">
          <div class="ch">
            <span>{{ condFrom && comparing ? `出行条件 · ${condFrom}` : '出行条件' }}</span>
            <button type="button" class="lk sm" @click="editOpen = true">改条件</button>
          </div>
          <div class="kv">
            <span><i>日期</i><b>{{ md(c.date) }} {{ weekday(c.date) }}</b></span>
            <span><i>到会场</i><b>{{ arriveBy }} 前</b></span>
            <span><i>预算</i><b>{{ yuan(c.budget_fen) }}</b></span>
          </div>
        </div>

        <template v-if="comparing && !disconnected">
          <div v-if="collapsed" class="sec">
            <div class="sec-t"><b>高铁和航班</b><button type="button" class="lk sm" @click="collapsed = false">{{ options.length }} 班 · 展开</button></div>
          </div>
          <div v-else-if="entry.optError" class="sec">
            <div class="sec-t"><b>高铁和航班</b></div>
            <div class="co red retry"><span>没能取到班次和票价，请稍后重试。</span><button type="button" class="lk sm" @click="refreshOptions(tripId)">重试</button></div>
          </div>
          <div v-else-if="(!entry.options && entry.optLoading) || (entry.options && !optFresh)" class="sec"><van-skeleton :row="3" class="skel" /></div>
          <TripOptions v-else-if="entry.options" :options="options" :map-available="entry.mapAvailable" :arrive-by="arriveBy" @pick="pickOption" @more="allOpen = true" />
        </template>

        <TripIntents v-if="trip.intents?.length" :trip-id="tripId" :intents="trip.intents" :options="optFresh ? options : []" :known="known"
                     :ticketed="ticketed" :ticketed-passengers="ticketedPassengers"
                     :offline="disconnected" @outcome="push" @changed="reload" @buy="buyFromIntent" @act="actOnIntent" />
        <TripTickets v-if="trip.tickets?.length" :tickets="trip.tickets" :as-of="trip.as_of" :stale="staleTickets" :offline="disconnected"
                     @aftersale="openAftersale" @changed="reload" />

        <div class="meta">
          行程号 {{ trip.trip_id }} · 第 {{ trip.version }} 版{{ comparing && !disconnected ? (metaMap ? ' · 票价来自出行模拟服务，接驳来自地图模拟服务' : ' · 票价来自出行模拟服务') : '' }}
        </div>
      </template>

      <TripAllSheet v-if="trip" v-model:show="allOpen" :title="allTitle" :summary="condSummary" :options="options" :map-available="entry.mapAvailable"
                    :arrive-by="arriveBy" :mode="tripMode" @pick="pickFromAll" />
      <TripEditSheet v-if="trip" v-model:show="editOpen" :trip-id="tripId" :trip="trip" :offline="disconnected" @saved="onSaved" @conflict="reloadAll" />
      <TripQuoteSheet v-model:show="quoteOpen" :trip-id="tripId" :option="quoteOption" :class-ref="quoteClass" :force-buy="quoteForce"
                      :act="quoteAct" :ticketed-passengers="ticketedPassengers" :trip-version="trip?.version ?? null" :offline="disconnected" @outcome="push" @changed="reloadAll" />
      <TripAftersaleSheet v-model:show="afterOpen" :trip-id="tripId" :ticket="afterTicket" :trip-version="trip?.version ?? null" :offline="disconnected" @outcome="push" @changed="reload" />
    </template>
  </div>
</template>

<style scoped>
.hd-lab { flex: none; display: inline-flex; align-items: center; height: 22px; padding: 0 9px; border-radius: var(--radius-pill);
  font-size: var(--fs-xs); font-weight: 500; background: var(--surface); color: var(--brand-strong); white-space: nowrap; }
.draft { margin-top: 2px; }
.draft :deep(.van-field__label) { color: var(--muted); }
.unit { color: var(--muted); font-size: var(--fs-body); }
.start { margin-top: 14px; height: 38px; }
.hint { margin-top: 6px; }
.refresh-fail { margin-bottom: var(--space-2); }
.skel { padding: 0; margin-top: var(--space-1); }
.co + .sec, .cond + .sec { margin-top: 14px; }
.co.yellow + .sec { margin-top: 14px; }
</style>
