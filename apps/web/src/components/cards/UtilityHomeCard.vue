<script setup>
// 家庭水电卡（REQ-0007 7.1–7.3，设计规范 apps/web/design/req-0007-utility.md §6.1–6.8）。
// 入口卡只带 period?、reason?；挂载后自己调 D06 → 每个后付户 D07、每块预付表 D08 → D10，三个区块各自加载和出错。
// 缴费和充值都只推公共付款卡 scene_checkout（不调 H05/H06）；规则只查账和提醒，不扣款。
import { computed, inject, onMounted, reactive, ref } from 'vue'
import { showToast } from 'vant'
import { isDisconnected, utilityApi } from '../../scenes/utilityApi'
import { addMonth, mmdd, mmddhm, ruleSummary, splitLabel, spoken, yuan, yuanShort } from '../../scenes/utilityFormat'
import UtilityTopupSheet from '../scenes/utility/UtilityTopupSheet.vue'
import UtilityRulesSheet from '../scenes/utility/UtilityRulesSheet.vue'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome'])
const scene = inject('scene', null)

const period = ref('')

const disconnected = ref(false)
const accounts = ref(null)
const postpaid = computed(() => (accounts.value || []).filter((a) => a.billing_type === 'postpaid'))
const prepaid = computed(() => (accounts.value || []).filter((a) => a.billing_type === 'prepaid' && a.meter_ref))

// ---- 账单 ----
const bills = reactive({ loading: true, error: false, rows: [] }) // rows: [{acc, bill}]
const seen = new Map() // bill_ref → 本卡最后看到的 {version, due_fen}
const corrected = reactive({}) // bill_ref → 更正前金额
const pending = reactive({}) // bill_ref → 已推出付款卡、待确认；每次 D07 重读成功后以 D07 状态为准，清掉
const selected = ref([])

const issued = computed(() => bills.rows.filter((r) => r.bill.status !== 'not_issued'))
// 码值和后端 utility_provider.py 一致：status unpaid / processing / settled；auto_debit_state none / accepted / failed / cancelled
const autoDebit = (b) => b.auto_debit_state === 'accepted'
const settledLook = (b) => b.status === 'settled' || autoDebit(b)
const selectable = (b) => b.status === 'unpaid' && !autoDebit(b) && !pending[b.bill_ref]
const isSel = (b) => selected.value.includes(b.bill_ref)
const chosen = computed(() => bills.rows.filter((r) => isSel(r.bill) && selectable(r.bill)))
const total = computed(() => chosen.value.reduce((s, r) => s + r.bill.due_fen, 0))
const nameOf = (acc) => splitLabel(acc.masked_label).name
// 更正说明和旧金额只在这笔仍是可缴的 unpaid 时显示；已销账、代扣后不再提示
const showFix = (b) => corrected[b.bill_ref] != null && b.status === 'unpaid' && !autoDebit(b)

function toggle(b) {
  if (!selectable(b)) return
  selected.value = isSel(b) ? selected.value.filter((x) => x !== b.bill_ref) : [...selected.value, b.bill_ref]
}

function track(bill) {
  const s = seen.get(bill.bill_ref)
  if (s && bill.version > s.version) { // 机构更正了账单：旧确认卡作废，按新金额重新勾选
    corrected[bill.bill_ref] = s.due_fen
    delete pending[bill.bill_ref]
    selected.value = selected.value.filter((x) => x !== bill.bill_ref)
  }
  seen.set(bill.bill_ref, { version: bill.version, due_fen: bill.due_fen })
}

function billSub(b) {
  const due = b.due_at ? `截止 ${mmdd(b.due_at)}` : ''
  if (b.status === 'processing') return [due, b2state(b)].filter(Boolean).join(' · ')
  return b.status === 'unpaid' && !autoDebit(b) ? `${due} · 待缴` : due
}
function billAria(r) {
  const l = splitLabel(r.acc.masked_label)
  const state = b2state(r.bill)
  return `${l.name} ${l.no} ${r.bill.period || period.value} ${spoken(r.bill.due_fen)} ${state}`
}
function b2state(b) {
  if (b.status === 'settled') return '已销账'
  if (b.status === 'processing') return '机构处理中'
  if (b.auto_debit_state === 'accepted') return '已有代扣，机构受理中'
  if (pending[b.bill_ref]) return '待确认'
  return '待缴'
}

// 请求序号：同一账期先后两次读，只认最新一次，迟到的旧响应不能把新版本回滚
let billsSeq = 0
async function loadBills() {
  const seq = ++billsSeq
  const p = period.value
  bills.loading = true
  bills.error = false
  try {
    const parts = await Promise.all(postpaid.value.map((acc) => utilityApi.bills(acc.household_ref, p)
      .then((r) => (r.bills || []).map((bill) => ({ acc, bill })))))
    if (seq !== billsSeq) return
    const rows = parts.flat()
    rows.forEach((r) => { track(r.bill); delete pending[r.bill.bill_ref] })
    bills.rows = rows
  } catch (e) {
    if (seq === billsSeq && !handle(e)) bills.error = true
  } finally {
    if (seq === billsSeq) bills.loading = false
  }
}

function switchPeriod(n) {
  period.value = addMonth(period.value, n)
  selected.value = []
  bills.rows = []
  loadBills()
}

// 机构名（和后端 utility_provider.INSTITUTIONS 一致），用于合并付款卡的明细副标题
const INSTITUTIONS = { water: '水务机构', electric: '供电机构' }

// 勾几笔就推一张付款卡：1 笔沿用单笔写法（ref/ref_version）；多笔带 items（原样交给 H06）和 lines（付款卡逐笔展示）
function pay() {
  const list = chosen.value
  if (!list.length) return
  let card
  if (list.length === 1) {
    const { acc, bill } = list[0]
    card = {
      type: 'scene_checkout', operation: 'utility.pay', ref: bill.bill_ref, ref_version: bill.version,
      title: `缴纳${nameOf(acc)}`, amount_fen: bill.due_fen, expires_at: bill.due_at,
      rows: [['户号', acc.masked_label], ['账期', bill.period || period.value], ['账单版本', `v${bill.version}`]],
    }
  } else {
    const dues = list.map(({ bill }) => bill.due_at).filter(Boolean).sort()
    card = {
      type: 'scene_checkout', operation: 'utility.pay',
      items: list.map(({ bill }) => ({ ref: bill.bill_ref, ref_version: bill.version })),
      title: `缴纳家庭水电费 · ${list.length} 笔`, amount_fen: total.value, expires_at: dues[0],
      lines: list.map(({ acc, bill }) => ({
        ref: bill.bill_ref, title: acc.masked_label, amount_fen: bill.due_fen,
        subtitle: [INSTITUTIONS[acc.institution_ref], `账期 ${bill.period || period.value}`, `账单版本 v${bill.version}`].filter(Boolean).join(' · '),
      })),
    }
  }
  for (const { bill } of list) pending[bill.bill_ref] = true
  selected.value = []
  emit('outcome', { cards: [card] })
}

// ---- 电表 ----
const meters = reactive({ loading: true, error: false, list: [] }) // list: [{acc, data, arrived, busy}]
async function loadMeters() {
  meters.loading = true
  meters.error = false
  try {
    const list = await Promise.all(prepaid.value.map((acc) => utilityApi.meter(acc.meter_ref).then((data) => ({ acc, data, arrived: false, busy: false }))))
    meters.list = list
  } catch (e) {
    if (!handle(e)) meters.error = true
  } finally {
    meters.loading = false
  }
}
function setMeter(m, data) {
  const was = m.data?.status
  m.arrived = data.status === 'active' && (was === 'topup_pending' || was === 'topup_unknown' || m.arrived)
  m.data = data
}
async function refreshMeter(m) {
  m.busy = true
  try {
    setMeter(m, await utilityApi.meter(m.acc.meter_ref))
  } catch (e) {
    if (!handle(e)) meters.error = true
  } finally {
    m.busy = false
  }
}
const hhOf = (m) => {
  const a = (accounts.value || []).find((x) => x.household_ref === m.data.household_ref && x.billing_type === 'prepaid')
    || (accounts.value || []).find((x) => x.household_ref === m.data.household_ref) || m.acc
  return a ? splitLabel(a.masked_label) : { no: m.data.household_ref, code: m.data.household_ref }
}
const lowRuleOf = (m) => rules.list.find((r) => r.trigger?.type === 'low_balance' && r.state === 'active'
  && (r.scope_refs || []).some((x) => x === m.acc.meter_ref || x === m.acc.household_ref))
const lowBadge = (m) => {
  const r = lowRuleOf(m)
  const th = r?.trigger?.threshold_fen
  return th != null && m.data.status === 'active' && m.data.balance_fen < th ? `低于提醒值 ${yuanShort(th)}` : ''
}

const topupOpen = ref(false)
const topupMeter = ref(null)
function openTopup(m) {
  topupMeter.value = m
  topupOpen.value = true
}
function onTopupCheckout(c) { emit('outcome', { cards: [c] }) }

// ---- 规则 ----
const rules = reactive({ loading: true, error: false, list: [] })
const rulesOpen = ref(false)
const rulesNotice = ref('')
const rulesStale = ref(false) // 版本冲突后还没重读成功：规则弹层里禁用修改和暂停
let rulesSeq = 0
async function loadRules() {
  const seq = ++rulesSeq
  rules.loading = true
  rules.error = false
  try {
    const list = (await utilityApi.rules()).rules || []
    if (seq !== rulesSeq) return false
    rules.list = list
    rulesStale.value = false
    return true
  } catch (e) {
    if (seq === rulesSeq && !handle(e)) rules.error = true
    return false
  } finally {
    if (seq === rulesSeq) rules.loading = false
  }
}
function openRules() {
  rulesNotice.value = ''
  rulesOpen.value = true
}
function onRuleChanged(rule) {
  const i = rules.list.findIndex((r) => r.rule_id === rule.rule_id)
  if (i >= 0) rules.list.splice(i, 1, rule)
  else rules.list.push(rule)
}
async function onRuleConflict() {
  rulesStale.value = true
  rulesNotice.value = ''
  if (await loadRules()) rulesNotice.value = '这条规则已在别处修改，已显示最新设置。'
}

// ---- 整卡 ----
function handle(e) {
  if (!isDisconnected(e)) return false
  disconnected.value = true
  topupOpen.value = false
  rulesOpen.value = false
  return true
}
function onDisconnected() { handle({ status: 409, code: 'MODULE_DISCONNECTED' }) }

async function loadAll() {
  billsSeq += 1 // 之前在途的账单请求作废
  period.value = ''
  disconnected.value = false
  bills.loading = meters.loading = true
  bills.error = meters.error = false
  loadRules()
  try {
    const data = await utilityApi.accounts()
    accounts.value = data.accounts || []
    period.value = props.card.period || data.current_period
  } catch (e) {
    accounts.value = null
    if (!handle(e)) { bills.error = meters.error = true }
    bills.loading = meters.loading = false
    return
  }
  loadBills()
  loadMeters()
}
// 断开后「重新查询」、从设置返回：账期回到入口账期再重读 D06–D10
function requery() {
  selected.value = []
  bills.rows = []
  loadAll()
}
const retryBills = () => (accounts.value ? loadBills() : loadAll())
const retryMeters = () => (accounts.value ? loadMeters() : loadAll())

function goMcp() {
  if (scene?.openMcp) scene.openMcp('utility', { onReturn: requery })
  else showToast('请到 设置 › MCP 连接 查看公共支付')
}
function openOrders() {
  if (scene?.openOrders) scene.openOrders({ domain: 'utility' })
  else showToast('原单查询暂不可用')
}

onMounted(loadAll)
</script>

<template>
  <div class="card utility" data-testid="utility-card">
    <div class="card-title"><span>家庭水电</span><van-tag class="src">公共支付</van-tag></div>
    <div v-if="card.reason" class="reason">{{ card.reason }}</div>

    <template v-if="disconnected">
      <div class="callout yellow" role="status" data-testid="utility-disconnected">
        公共支付已断开，暂不能查账、缴费和充值。已设的规则会保留，恢复连接后按当期账单和当前读数重新查询。
      </div>
      <div class="dis-ops">
        <van-button size="small" class="ghost grow" @click="goMcp">去设置查看 MCP 连接</van-button>
        <van-button size="small" @click="requery">重新查询</van-button>
      </div>
    </template>

    <template v-else>
      <!-- 区块一：本期账单 -->
      <section class="block" data-testid="utility-bills">
        <div class="sec-head">
          <span class="sec">{{ period ? `本期账单 · ${period}` : '本期账单' }}</span>
          <span v-if="period" class="nav">
            <button type="button" class="nav-btn" aria-label="上一期" @click="switchPeriod(-1)">‹</button>
            <button type="button" class="nav-btn" aria-label="下一期" @click="switchPeriod(1)">›</button>
          </span>
        </div>
        <template v-if="bills.loading"><div class="skel" /><div class="skel" /></template>
        <div v-else-if="bills.error" class="callout red err" role="alert">
          <span>账单读取失败</span><button type="button" class="link" @click="retryBills">重试</button>
        </div>
        <div v-else-if="!issued.length" class="cap">{{ period }} 的账单还没出。机构出账后，每月 5 日查账时会提醒你。</div>
        <template v-else>
          <template v-for="r in bills.rows" :key="r.bill.bill_ref">
            <div v-if="showFix(r.bill)" class="callout yellow fix" role="status" data-testid="bill-corrected">
              {{ nameOf(r.acc) }}账单已更正为 {{ yuan(r.bill.due_fen) }}，原 {{ yuan(corrected[r.bill.bill_ref]) }} 的确认卡已作废，请按新金额重新确认。
            </div>
            <div class="item bill" :class="{ on: isSel(r.bill) && selectable(r.bill), dim: settledLook(r.bill), off: !selectable(r.bill) }"
                 :data-ref="r.bill.bill_ref" data-testid="bill-row" @click="toggle(r.bill)">
              <van-checkbox :model-value="isSel(r.bill) && selectable(r.bill)" :disabled="!selectable(r.bill)"
                            checked-color="var(--brand)" class="chk" :aria-label="billAria(r)"
                            :aria-disabled="!selectable(r.bill)" @keydown.space.prevent="toggle(r.bill)" />
              <div class="body">
                <div class="main">
                  <span class="name">{{ r.acc.masked_label }}</span>
                  <span class="amt">
                    <s v-if="showFix(r.bill)" class="old">{{ yuan(corrected[r.bill.bill_ref]) }}</s>
                    <span>{{ r.bill.status === 'not_issued' ? '—' : yuan(r.bill.due_fen) }}</span>
                  </span>
                </div>
                <div class="sub">
                  <span>{{ billSub(r.bill) }}</span>
                  <van-tag v-if="r.bill.status === 'not_issued'" type="default">未出账</van-tag>
                  <van-tag v-else-if="r.bill.status === 'settled'" type="success" plain>已销账</van-tag>
                  <van-tag v-else-if="r.bill.auto_debit_state === 'accepted'" type="warning">已有代扣 · 机构受理中</van-tag>
                  <van-tag v-else-if="pending[r.bill.bill_ref]" type="default">待确认</van-tag>
                </div>
                <div v-if="r.bill.auto_debit_state === 'accepted' && r.bill.status !== 'settled'" class="cap note">
                  这笔由机构按原代扣协议扣款，言行不再发起付款。<button type="button" class="link" @click.stop="openOrders">查原单</button>
                </div>
              </div>
            </div>
          </template>
          <div class="sum">
            <span>已选 {{ chosen.length }} 笔，合计 <b class="num">{{ yuan(total) }}</b></span>
            <van-button type="danger" size="small" class="pay" :disabled="!chosen.length" data-testid="bill-pay" @click="pay">
              {{ chosen.length ? `缴所选 ${chosen.length} 笔` : '缴所选账单' }}
            </van-button>
          </div>
        </template>
      </section>

      <!-- 区块二：预付电表 -->
      <section v-if="meters.loading || meters.error || meters.list.length" class="block" data-testid="utility-meters">
        <div class="sec-head"><span class="sec">预付电表</span></div>
        <div v-if="meters.loading" class="skel" />
        <div v-else-if="meters.error" class="callout red err" role="alert">
          <span>电表读取失败</span><button type="button" class="link" @click="retryMeters">重试</button>
        </div>
        <template v-else>
        <div v-for="m in meters.list" :key="m.acc.meter_ref" class="item meter" data-testid="meter-row">
          <div class="body">
            <div class="main"><span class="name">电表 · 表号 {{ m.acc.meter_ref }}</span></div>
            <div class="sub" role="status">
              <template v-if="m.data.status === 'topup_pending'">
                <span>充值 · 银行已扣 · 机构受理中</span><van-tag type="warning">待到账</van-tag>
              </template>
              <template v-else-if="m.data.status === 'topup_unknown'">
                <span>充值 · 银行已扣 · 机构结果待确认</span>
              </template>
              <template v-else-if="m.data.status === 'active' && m.arrived">
                <span>实际读数 · 采集于 {{ mmddhm(m.data.read_at) }}</span><van-tag type="success" plain>已到账</van-tag>
              </template>
              <span v-else>{{ hhOf(m).no }} · 采集于 {{ mmddhm(m.data.read_at) }}</span>
            </div>
            <div v-if="m.data.status === 'lost' || (m.data.status === 'active' && !m.arrived && lowBadge(m))" class="sub tg">
              <van-tag v-if="m.data.status === 'lost'" type="default">已停用</van-tag>
              <van-tag v-else type="warning">{{ lowBadge(m) }}</van-tag>
            </div>
            <div v-if="m.data.status === 'topup_pending'" class="cap ex">余额仍是上次读数，到账后重新读表。</div>
            <div v-else-if="m.data.status === 'topup_unknown'" class="cap ex">请按原单查询，查询期间不要重复充值。</div>
          </div>
          <div class="rt">
            <span class="amt num">{{ yuan(m.data.balance_fen) }}</span>
            <template v-if="m.data.status === 'topup_pending' || m.data.status === 'topup_unknown'">
              <van-button size="small" class="b32" @click="openOrders">查原单</van-button>
              <van-button size="small" class="b32" :loading="m.busy" @click="refreshMeter(m)">刷新</van-button>
            </template>
            <van-button v-else-if="m.data.status === 'active'" size="small" class="b32 soft" @click="openTopup(m)">充值</van-button>
          </div>
        </div>
        </template>
      </section>

      <!-- 区块三：定时查账与提醒 -->
      <section class="block" data-testid="utility-rules">
        <div class="sec-head">
          <span class="sec">定时查账与提醒</span>
          <button v-if="!rules.loading && !rules.error && rules.list.length" type="button" class="link" @click="openRules">管理 ›</button>
        </div>
        <div v-if="rules.loading" class="skel" />
        <div v-else-if="rules.error" class="callout red err" role="alert">
          <span>规则读取失败</span><button type="button" class="link" @click="loadRules">重试</button>
        </div>
        <template v-else>
          <div v-for="r in rules.list" :key="r.rule_id" class="rule" data-testid="rule-summary">
            <span>{{ ruleSummary(r, accounts || []) }}</span>
            <van-tag v-if="r.state === 'paused'" type="default">已暂停</van-tag>
            <van-tag v-else type="success" plain>生效中</van-tag>
          </div>
          <div v-if="!rules.list.length" class="rule">
            <span class="muted">还没有设置</span><button type="button" class="link" @click="openRules">去设置 ›</button>
          </div>
          <div class="cap">规则只查账和提醒，不会自动扣款。</div>
        </template>
      </section>
    </template>

    <div class="foot">
      <button type="button" class="link" @click="openOrders">已办记录 ›</button>
      <div class="meta">数据来源：公共支付（比赛模拟）· 金额由机构返回，非 AI 生成</div>
    </div>

    <van-popup v-model:show="topupOpen" position="bottom" round closeable class="sheet-pop" teleport="body"
               :style="{ maxHeight: '80%' }">
      <UtilityTopupSheet v-if="topupMeter" :open="topupOpen" :meter-ref="topupMeter.acc.meter_ref" :meter="topupMeter.data"
                         :meter-no="topupMeter.acc.meter_ref" :hh-code="hhOf(topupMeter).code"
                         @checkout="onTopupCheckout" @meter="setMeter(topupMeter, $event)"
                         @disconnected="onDisconnected" @close="topupOpen = false" />
    </van-popup>
    <van-popup v-model:show="rulesOpen" position="bottom" round closeable class="sheet-pop" teleport="body"
               :style="{ maxHeight: '80%' }">
      <UtilityRulesSheet :rules="rules.list" :accounts="accounts || []" :notice="rulesNotice"
                         :error="rules.error" :locked="rulesStale || rules.loading"
                         @changed="onRuleChanged" @conflict="onRuleConflict" @retry="onRuleConflict" @disconnected="onDisconnected" />
    </van-popup>
  </div>
</template>

<style scoped>
.card-title .van-tag.src { background: var(--surface); color: var(--brand-strong); }
.reason { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin: calc(-1 * var(--space-1)) 0 var(--space-3); }
.block + .block { margin-top: var(--space-4); padding-top: var(--space-4); border-top: 1px solid var(--line); }
.sec-head { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); margin-bottom: var(--space-2); min-height: 20px; }
.sec { font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); }
.nav { display: inline-flex; margin: -6px -6px -6px 0; }
.nav-btn { width: 32px; height: 32px; border: 0; background: none; color: var(--muted); font-size: 18px; line-height: 32px; cursor: pointer; padding: 0; }
.link { border: 0; background: none; padding: 0; color: var(--brand); font: inherit; font-size: var(--fs-sm); line-height: 20px; cursor: pointer; flex-shrink: 0; }
.num { font-variant-numeric: tabular-nums; }
.muted { color: var(--muted); }

.skel { height: 64px; border-radius: var(--radius-md); background: var(--surface-2); }
.skel + .skel { margin-top: var(--space-2); }
.callout { border-radius: var(--radius-sm); padding: var(--space-2) var(--space-3); font-size: var(--fs-sm); line-height: 20px; }
.callout.yellow { background: var(--yellow-soft); color: var(--yellow-ink); }
.callout.red { background: var(--red-soft); color: var(--red-ink); }
.callout.err { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); }
.callout.fix { margin-bottom: var(--space-2); }
.item + .callout.fix { margin-top: var(--space-2); }

.item { border: 1px solid var(--line); border-radius: var(--radius-md); padding: var(--space-3); background: var(--surface); }
.item + .item { margin-top: var(--space-2); }
.bill { display: flex; gap: 10px; align-items: center; cursor: pointer; }
.bill.off { cursor: default; }
.bill.on { border-color: var(--brand); background: var(--brand-soft); }
.bill.dim { background: var(--surface-2); }
.bill.dim .amt { color: var(--muted); }
.chk { flex-shrink: 0; --van-checkbox-size: 20px; }
.body { flex: 1; min-width: 0; }
.main { display: flex; justify-content: space-between; align-items: baseline; gap: var(--space-2); font-size: var(--fs-body); line-height: 21px; font-weight: 600; }
.name { min-width: 0; }
.amt { flex-shrink: 0; font-size: var(--fs-title); line-height: 22px; font-variant-numeric: tabular-nums; }
.old { color: var(--faint); font-weight: 400; font-size: var(--fs-body); margin-right: 6px; }
.sub { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: 2px; }
.note { margin-top: 6px; }
.note .link { font-size: var(--fs-xs); line-height: 18px; margin-left: 4px; }
/* 电表行两栏：左边表号、户号·采集时间、状态标签；右边余额叠在按钮上，右对齐 */
.meter { display: flex; gap: 10px; align-items: center; }
.sub.tg { margin-top: 6px; } /* 标签单独一行：和上一行隔 8px（含行间 2px） */
.ex { margin-top: var(--space-1); }
.rt { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: var(--space-2); }
.rt .amt { font-weight: 600; }
.rt .van-button + .van-button { margin-left: 0; }
.soft { border: 0; background: var(--brand-soft); color: var(--brand); font-weight: 600; }
.b32 { height: 32px; min-width: 64px; }

.sum { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); margin-top: var(--space-3); font-size: var(--fs-body); line-height: 21px; }
.sum b { font-weight: 600; }
.pay { min-width: 120px; flex-shrink: 0; }
.cap { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: var(--space-2); }

.rule { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); font-size: var(--fs-body); line-height: 21px; padding: 3px 0; }
.rule .van-tag { flex-shrink: 0; }

.dis-ops { display: flex; gap: var(--space-2); margin-top: var(--space-3); }
.grow { flex: 1; }
.ghost { background: var(--surface); border-color: var(--brand); color: var(--brand); }

.foot { border-top: 1px solid var(--line); margin-top: var(--space-4); padding-top: var(--space-3); }
.foot .meta { margin-top: var(--space-1); }
</style>
