<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { showToast } from 'vant'
import { api } from '../../api'
import { fen } from '../../sceneLabels'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome', 'modify', 'select'])

// 订单卡（订花、订蛋糕、买鞋……）的「修改」：换同类商品或送达日期（电子卡没有日期可选）。选好后回到对话重新报价，出一张新的确认卡，这张由后端作废。
// 其他确认卡的「修改」仍是作废后请用户重新说。
const editOpen = ref(false)
const editSku = ref(props.card.edit?.sku || '')
const editDate = ref(props.card.edit?.date || '')
const WEEK = '日一二三四五六'
const dayLabel = (d) => { const t = new Date(`${d}T00:00:00`); return `${d.slice(5)} 周${WEEK[t.getDay()]}` }
// 快递几天才到的商品，早于它最快时效的日期不能选；换商品时日期跟着顺延
const editItem = computed(() => props.card.edit?.items.find((i) => i.sku === editSku.value))
const editFirst = computed(() => editItem.value?.first || '')
// 时段说明按选中商品的店（「上午 10:00–12:00」「18:00 前」）；快递类只到日期（「11-03 前送达」），不另外写
const slotHint = computed(() => {
  const slot = (editItem.value?.slot ?? '上午 10:00–12:00 送达').replace(/\s*送达.*$/, '')
  return slot && !slot.startsWith('前') ? `（${slot}）` : ''
})
const editDates = computed(() => (props.card.edit?.dates || []).filter((d) => d >= editFirst.value))
watch(editSku, () => { if (editDate.value < editFirst.value) editDate.value = editDates.value[0] || editDate.value })
const editChanged = computed(() => editSku.value !== props.card.edit?.sku || editDate.value !== props.card.edit?.date)

function submitEdit() {
  const item = props.card.edit.items.find((i) => i.sku === editSku.value)
  editOpen.value = false
  const when = props.card.edit.dates.length ? ` · ${dayLabel(editDate.value)}送达` : ''
  emit('select', { label: '修改订单', detail: `${item.name}${when}`,
                   selection: { type: 'order_edit', action_id: props.card.action_id, sku: editSku.value, date: editDate.value } })
}

const busy = ref(false)
const done = ref(props.card.closed_label || '')
const left = ref(0)
const cool = ref(0) // 冷静期剩余秒数（反诈）：倒计时结束前确认按钮不可用，后端也会拒绝提前确认
const coolEnd = Date.now() + (props.card.cooling_off_s || 0) * 1000
// 有效期按服务端给的剩余秒数算：演示「时间快进」后服务端时钟和浏览器不一致
const deadline = props.card.deadline_at ?? (props.card.expires_in_s == null
  ? new Date(props.card.expires_at).getTime() : Date.now() + props.card.expires_in_s * 1000)
let timer

// 多笔合并确认（家庭水电缴所选 N 笔，设计稿 PayMerge ③）：后端带 items:[{ref,title,subtitle,amount_fen}] 和合计 amount_fen；
// 逐笔一行、合计一行，黄色说明只写核身方式
const items = computed(() => (Array.isArray(props.card.items) && props.card.items.length ? props.card.items : null))
const money = computed(() => (props.card.amount ? `¥${props.card.amount}` : items.value && props.card.amount_fen != null ? fen(props.card.amount_fen) : ''))
const isRed = computed(() => props.card.level === 'RED')
const authHint = computed(() => props.card.auth_hint || (!isRed.value ? '确认后默认进行人脸识别，也可改用支付密码。' : ''))
const expired = computed(() => !done.value && left.value <= 0)
const countdown = computed(() => `${Math.floor(left.value / 60)}:${String(left.value % 60).padStart(2, '0')}`)

function tick() {
  left.value = Math.max(0, Math.round((deadline - Date.now()) / 1000))
  cool.value = Math.max(0, Math.ceil((coolEnd - Date.now()) / 1000))
}
onMounted(() => {
  tick()
  if (!done.value && !expired.value) timer = setInterval(tick, 1000)
})
onUnmounted(() => clearInterval(timer))

async function act(kind) {
  if (busy.value || done.value || props.card.voided || expired.value) return
  if (kind === 'confirm' && cool.value > 0) return
  if (kind === 'modify' && props.card.edit?.kind === 'order') {
    editOpen.value = true
    return
  }
  busy.value = true
  try {
    const out = kind === 'confirm'
      ? await api.confirm(props.card.action_id, props.card.digest)
      : await api.cancel(props.card.action_id)
    done.value = { confirm: '已提交确认', cancel: '已取消', modify: '已作废，请重新说一遍' }[kind]
    clearInterval(timer)
    emit('outcome', { ...out, closed_label: done.value })
    if (kind === 'modify') emit('modify')
  } catch (e) {
    showToast(e.message)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="card confirm" :class="{ red: isRed, closed: done || card.voided || expired, voided: card.voided && !done }" data-testid="confirm-card">
    <div class="card-title">
      <span>{{ card.title }}</span>
      <van-tag :type="isRed ? 'danger' : 'warning'" size="medium">
        <IconText :text="`${isRed ? '🔴' : '🟡'} ${card.level_label}`" />
      </van-tag>
    </div>
    <div v-if="card.warning" class="warning"><van-icon name="warning" /> {{ card.warning }}</div>
    <div v-if="money" class="amount">
      <span class="money">{{ money }}</span>
      <div v-if="card.amount_capital" class="capital">{{ card.amount_capital }}</div>
    </div>
    <template v-if="items">
      <div v-for="it in items" :key="it.ref" class="bl" data-testid="confirm-line">
        <div class="h"><span>{{ it.title }}</span><span class="m">{{ fen(it.amount_fen) }}</span></div>
        <div v-if="it.subtitle" class="s">{{ it.subtitle }}</div>
      </div>
      <div class="sum"><span>合计 {{ items.length }} 笔</span><b>{{ money }}</b></div>
    </template>
    <div v-if="card.nopwd" class="nopwd" data-testid="confirm-nopwd">
      <van-tag type="success" plain size="medium">免密支付 · 今日已用 {{ card.nopwd.used_today }} / {{ card.nopwd.daily_max }} 元</van-tag>
      <span class="nopwd-note">{{ card.auth_mode === 'none' ? '额度内确认即付款' : '本笔仍需确认并核身' }}</span>
    </div>
    <div v-for="[k, v] in card.rows" :key="k" class="row"><span class="k">{{ k }}</span><span class="v">{{ v }}</span></div>
    <div v-if="card.today_after" class="row"><span class="k">今日累计转出</span><span class="v">¥{{ card.today_after }}</span></div>
    <div v-if="items" class="reasons plain">{{ authHint }}</div>
    <div v-else class="reasons">
      <div v-for="r in card.reasons" :key="r">· {{ r }}</div>
      <div v-if="authHint" class="hint">{{ authHint }}</div>
    </div>
    <div v-if="done" class="done-mask">{{ done }}</div>
    <div v-else-if="card.voided" class="done-mask">{{ typeof card.voided === 'string' ? card.voided : '已移出计划，这张确认卡作废，没有发生资金变动' }}</div>
    <div v-else-if="expired" class="done-mask">确认卡已过期，{{ card.amount ? '未发生资金变动' : '没有做任何变更' }}</div>
    <template v-else>
      <div class="btns">
        <van-button size="small" :disabled="busy" @click="act('cancel')">取消</van-button>
        <van-button size="small" :disabled="busy" @click="act('modify')">修改</van-button>
        <van-button size="small" type="danger" :loading="busy" :disabled="cool > 0" @click="act('confirm')">
          {{ cool > 0 ? `冷静期 ${cool}s` : '确认' }}
        </van-button>
      </div>
      <div class="meta">{{ countdown }} 内有效 · 确认内容与执行内容一致（digest {{ card.digest.slice(0, 8) }}）</div>
    </template>
    <van-popup v-if="card.edit" v-model:show="editOpen" position="bottom" round closeable class="sheet-pop" teleport="body"
               :style="{ maxHeight: '80%' }">
      <div class="sheet-frame" data-testid="order-edit">
        <div class="sheet-head" data-testid="sheet-head"><div class="sheet-title edit-title">修改订单</div></div>
        <div class="sheet-body">
          <div class="edit-sec">商品</div>
          <van-radio-group v-model="editSku">
            <van-cell v-for="i in card.edit.items" :key="i.sku" :title="i.name" :label="i.shop" :value="`¥${i.price}`"
                      clickable @click="editSku = i.sku">
              <template #icon><van-radio :name="i.sku" class="radio" /></template>
            </van-cell>
          </van-radio-group>
          <div v-if="card.edit.dates.length" class="edit-sec">送达日期{{ slotHint }}</div>
          <div v-if="card.edit.dates.length" class="dates">
            <span v-for="d in editDates" :key="d" class="date" :class="{ on: d === editDate }" @click="editDate = d">
              {{ dayLabel(d) }}
            </span>
          </div>
          <van-button type="danger" round block :disabled="!editChanged" @click="submitEdit">按新选择重新出确认卡</van-button>
          <div class="edit-note">价格以商户重新报价为准；原确认卡会作废，新卡同样要你确认后才付款。</div>
        </div>
      </div>
    </van-popup>
  </div>
</template>

<style scoped>
.amount { margin: 2px 0 var(--space-2); padding-bottom: 10px; border-bottom: 1px solid var(--line); }
.nopwd { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-bottom: 6px; }
.nopwd-note { font-size: var(--fs-xs); color: var(--muted); }
.voided .amount .money { text-decoration: line-through; text-decoration-thickness: 2px; }
.reasons { background: var(--yellow-soft); color: var(--yellow-ink); border-radius: var(--radius-sm); padding: var(--space-2) var(--space-3); font-size: var(--fs-sm); margin-top: var(--space-2); line-height: 1.6; }
.reasons.plain { margin-top: var(--space-3); line-height: 20px; }
.amount:has(+ .bl) { margin-bottom: 0; }
.bl { padding: var(--space-3) 0; }
.bl + .bl { border-top: 1px solid var(--line-soft); }
.bl .h { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-2); font-size: var(--fs-body); line-height: 21px; font-weight: 600; }
.bl .m { font-size: var(--fs-title); line-height: 22px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.bl .s { font-size: var(--fs-xs); line-height: 18px; color: var(--muted); margin-top: var(--space-1); }
.sum { display: flex; align-items: baseline; justify-content: space-between; padding: var(--space-3) 0 var(--space-1); border-top: 1px solid var(--line); font-size: var(--fs-body); line-height: 21px; }
.sum b { font-size: 17px; line-height: 24px; font-weight: 700; font-variant-numeric: tabular-nums; }
.red .reasons { background: var(--red-soft); color: var(--red-ink); }
.hint { color: var(--red-ink); font-weight: 600; margin-top: 2px; }
.warning { display: flex; gap: 6px; background: var(--red); color: var(--on-brand); border-radius: var(--radius-sm); padding: var(--space-2) var(--space-3); font-size: var(--fs-sm); line-height: 1.6; margin-bottom: 10px; }
.warning .van-icon { margin-top: 3px; }
.edit-title { text-align: center; padding-left: 32px; }
.edit-sec { font-size: var(--fs-sm); color: var(--muted); margin: var(--space-3) 0 6px; }
.radio { margin-right: var(--space-2); }
.dates { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--space-4); }
.date { font-size: var(--fs-xs); line-height: 18px; padding: 6px 12px; border-radius: var(--radius-pill); background: var(--surface-2); color: var(--ink); cursor: pointer; }
.date.on { background: var(--brand); color: var(--on-brand); }
.edit-note { font-size: var(--fs-xs); color: var(--muted); margin-top: var(--space-2); line-height: 1.6; }
</style>
