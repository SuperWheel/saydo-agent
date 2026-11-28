<script setup>
// 电表充值弹层（REQ-0007 7.2，设计规范 §6.3、§6.4）：D08 的面额 → D09 报价 → 推一张公共付款卡 scene_checkout。
// 报价只写「预计充值后余额」；同一报价只推一次；报价过期（每秒本地计时，或 D09 返回 METER_UPDATED / QUOTE_STALE）时
// 先重读 D08 分流，电表正常且面额还在才按当前余额重新报价。
// 每次请求带一个令牌：切表、切面额、关弹层都会让旧请求作废，迟到的响应不改界面。
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { leftMs, stamp } from '../../../scenes/ttl'
import { isDisconnected, utilityApi } from '../../../scenes/utilityApi'
import { hm, mmddhm, yuan } from '../../../scenes/utilityFormat'

const props = defineProps({
  open: { type: Boolean, default: false },
  meterRef: { type: String, required: true },
  meter: { type: Object, required: true }, // D08
  meterNo: { type: String, required: true }, // 表号展示，如 M06
  hhCode: { type: String, default: '' }, // 户号展示，如 E11
})
const emit = defineEmits(['checkout', 'meter', 'disconnected', 'close'])

const LOST = '这块电表已挂失或停用，暂不能充值。'
const denom = ref(null)
const quote = ref(null)
const quoting = ref(false)
const stop = ref('') // 停止原因（错表、超上限、挂失、上一笔还在处理）
const stopTone = ref('red')
const note = ref('') // 报价过期的黄色说明
const pushed = new Set() // 已推过付款卡的 quote_ref
const pushedNow = ref(false)
let token = 0
let timer = null

function reset() {
  token += 1
  denom.value = null
  quote.value = null
  quoting.value = false
  stop.value = ''
  note.value = ''
  pushedNow.value = false
}

watch(() => props.open, (v) => {
  reset()
  clearInterval(timer)
  if (v) timer = setInterval(tick, 1000)
}, { immediate: true })
watch(() => props.meterRef, reset)
onBeforeUnmount(() => clearInterval(timer))

// 报价在屏幕上过期：自动重读重报
function tick() {
  const q = quote.value
  if (q && !quoting.value && !pushedNow.value && leftMs(q) <= 0) refresh()
}

const canTopup = computed(() => props.meter.status === 'active')
const PENDING = '上一笔充值还在处理，暂不能再充值。'

// 后端错误码（utility_provider.py _check_topup）。TOPUP_UNAVAILABLE 同时表示表计停用和面额不可选，照后端文案写
function stopText(e, d) {
  if (e.code === 'METER_BINDING_MISMATCH') return `表号 ${props.meterNo} 和户号 ${props.hhCode} 对不上，充值已停止。请核对户号后重新查询。`
  if (e.code === 'METER_BALANCE_LIMIT') return `充值 ${yuan(d)} 后余额会超过储值上限 ${yuan(props.meter.max_balance_fen)}，充值已停止。可以选更小的面额。`
  return e.message
}
function setStop(text, tone = 'red') {
  stop.value = text
  stopTone.value = tone
}

async function requote(meter = props.meter, retried = false) {
  const t = ++token
  const d = denom.value
  const ref0 = props.meterRef
  const live = () => t === token && denom.value === d && props.meterRef === ref0
  quoting.value = true
  quote.value = null
  stop.value = ''
  pushedNow.value = false
  try {
    const q = await utilityApi.topupQuote({ meter_ref: ref0, version: meter.version, denom_fen: d })
    if (live()) quote.value = stamp(q)
  } catch (e) {
    if (!live()) return
    if (isDisconnected(e)) return emit('disconnected')
    if (e.status === 409 && ['METER_UPDATED', 'QUOTE_STALE'].includes(e.code) && !retried) return await refresh()
    if (e.code === 'TOPUP_PENDING') return setStop(PENDING, 'yellow')
    setStop(stopText(e, d))
  } finally {
    if (t === token) quoting.value = false
  }
}

// 报价失效：先重读 D08，按新状态分流，再决定要不要按同一面额重新报价
async function refresh() {
  const t = ++token
  const d = denom.value
  const ref0 = props.meterRef
  note.value = '报价已过期，已按当前余额重新报价。'
  quote.value = null
  stop.value = ''
  quoting.value = true
  try {
    const m = await utilityApi.meter(ref0)
    if (t !== token || props.meterRef !== ref0) return
    emit('meter', m)
    if (m.status === 'topup_pending' || m.status === 'topup_unknown') {
      note.value = ''
      return setStop(PENDING, 'yellow')
    }
    if (m.status === 'lost') {
      note.value = ''
      return setStop(LOST)
    }
    if (!(m.denoms_fen || []).includes(d)) {
      note.value = '报价已过期，请重新选择面额。'
      denom.value = null
      return
    }
    await requote(m, true)
  } catch (e) {
    if (t !== token) return
    if (isDisconnected(e)) return emit('disconnected')
    setStop(e.message)
  } finally {
    if (t === token) quoting.value = false
  }
}

function pick(d) {
  if (!canTopup.value || (denom.value === d && (quote.value || quoting.value))) return
  denom.value = d
  note.value = ''
  requote()
}

const used = computed(() => pushedNow.value || (quote.value && pushed.has(quote.value.quote_ref)))

function confirm() {
  const q = quote.value
  if (!q || used.value || quoting.value) return
  if (leftMs(q) <= 0) return refresh()
  pushed.add(q.quote_ref)
  pushedNow.value = true
  emit('checkout', {
    type: 'scene_checkout', operation: 'utility.topup', ref: q.quote_ref, ref_version: q.version,
    title: '电表充值', amount_fen: q.total_fen, fees_fen: q.fees_fen, expires_at: q.expires_at, deadline_ms: q.deadline_ms,
    rows: [['表号', props.meterNo], ['充值面额', yuan(denom.value)], ['预计充值后余额', yuan(q.projected_balance_fen)]],
  })
  emit('close')
}
</script>

<template>
  <div class="sheet-frame" data-testid="utility-topup-sheet">
    <div class="sheet-head"><div class="sheet-title">电表充值</div></div>
    <div class="sheet-body">
      <div class="row"><span class="k">表号</span><span class="v">{{ meterNo }}</span></div>
      <div class="row"><span class="k">户号</span><span class="v">{{ hhCode }}</span></div>
      <div class="row"><span class="k">当前余额</span><span class="v num">{{ yuan(meter.balance_fen) }}</span></div>
      <div class="row"><span class="k">采集时间</span><span class="v">{{ mmddhm(meter.read_at) }}</span></div>

      <div class="sec">选择面额</div>
      <div class="pills" role="radiogroup" aria-label="选择面额">
        <button v-for="d in meter.denoms_fen" :key="d" type="button" class="pill" role="radio" :disabled="!canTopup"
                :aria-checked="denom === d" :class="{ on: denom === d }" @click="pick(d)">{{ yuan(d) }}</button>
      </div>

      <div v-if="note" class="callout yellow" role="status" data-testid="topup-expired">{{ note }}</div>
      <div v-if="stop" class="callout" :class="stopTone" :role="stopTone === 'red' ? 'alert' : 'status'" data-testid="topup-stop">{{ stop }}</div>
      <div v-else-if="quoting" class="quote skeleton" aria-busy="true" />
      <template v-else-if="quote">
        <div class="quote" data-testid="topup-quote">
          <div class="qrow"><span class="k">充值金额</span><span class="num">{{ yuan(denom) }}</span></div>
          <div v-if="quote.fees_fen" class="qrow"><span class="k">手续费</span><span class="num">{{ yuan(quote.fees_fen) }}</span></div>
          <div class="qrow"><span class="k">预计充值后余额</span><b class="num">{{ yuan(quote.projected_balance_fen) }}</b></div>
          <div class="qrow"><span class="k">储值上限</span><span class="num">{{ yuan(meter.max_balance_fen) }}</span></div>
          <div class="qrow"><span class="k">报价有效至</span><span class="num">{{ hm(quote.expires_at) }}</span></div>
        </div>
        <div class="cap">预计值。机构到账后会重新读表，以实际读数为准。</div>
      </template>
    </div>
    <div class="sheet-foot">
      <template v-if="stop">
        <van-button block @click="emit('close')">关闭</van-button>
      </template>
      <template v-else>
        <van-button block type="danger" :disabled="!quote || used || quoting" data-testid="topup-confirm" @click="confirm">
          去确认{{ quote ? ` ${yuan(quote.total_fen)}` : '' }}
        </van-button>
        <div class="cap center">确认卡同样要核身；同一报价只提交一次。</div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.num { font-variant-numeric: tabular-nums; }
.sec { font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); margin: var(--space-4) 0 var(--space-2); }
.pills { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.pill { height: 36px; padding: 0 var(--space-4); border: 0; border-radius: var(--radius-pill); background: var(--surface-2);
  color: var(--ink); font: inherit; font-size: var(--fs-body); font-variant-numeric: tabular-nums; cursor: pointer; }
.pill.on { background: var(--brand); color: var(--on-brand); font-weight: 600; }
.pill:disabled { color: var(--faint); cursor: default; }
.quote { background: var(--surface-2); border-radius: var(--radius-sm); padding: var(--space-2) var(--space-3); margin-top: var(--space-3); }
.quote.skeleton { height: 112px; }
.qrow { display: flex; justify-content: space-between; gap: var(--space-3); font-size: var(--fs-body); line-height: 21px; padding: 3px 0; }
.qrow .k { color: var(--muted); }
.qrow b { font-weight: 600; }
.cap { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: var(--space-2); }
.cap.center { text-align: center; }
.callout { border-radius: var(--radius-sm); padding: var(--space-2) var(--space-3); font-size: var(--fs-sm); line-height: 20px; margin-top: var(--space-3); }
.callout.yellow { background: var(--yellow-soft); color: var(--yellow-ink); }
.callout.red { background: var(--red-soft); color: var(--red-ink); }
</style>
