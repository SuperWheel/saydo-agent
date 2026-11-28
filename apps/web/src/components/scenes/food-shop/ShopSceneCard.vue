<script setup>
// 网购场景卡 shop_scene（设计规范 §6.5）：从商城候选到本单报价。组件自己调 D04、D05；
// 浏览候选、选尺码都不请求地址许可，核价前才弹「分享收货地址」，接收方是该商品的商户。
import { computed, inject, onMounted, onUnmounted, reactive, ref } from 'vue'
import { deadlineOf, leftMs, stamp } from '../../../scenes/ttl'
import { showToast } from 'vant'
import { foodShopApi } from '../../../scenes/foodShopApi'
import AddressSheet from './AddressSheet.vue'
import { validFor, windowLabel, yuan } from './format'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome'])
const scene = inject('scene', null)
const c = props.card

const phase = ref('loading') // loading / list / empty / error / disconnected / checkout
// 对话出卡时 scene_data 已带候选（后端已按品类、预算、用途查过 D04），直接用
const initial = Array.isArray(c.items)
const items = ref(c.items || [])
const changeNote = ref('')
const openSku = ref('')
const size = ref('')
const qty = ref(1)
const busy = ref(false)
const quote = ref(null)
const withheld = ref(false)
const checkout = ref(null) // {fen, name}
const soldOut = reactive(new Set()) // 核价时才发现售罄的「sku:尺码」
const left = ref(0)
let timer
const grants = new Map() // 商品 sku → {grant_ref, address_ref, expires_at}；后端许可按商品（context_ref）核对
const quoteSel = ref(null) // 提交 D05 时的选择快照：报价行和付款卡只读它，不读当前控件
let alive = true // 卸载后迟到的 D05 结果不再写状态
let quoteSeq = 0 // 收起、换款后迟到的 D05 结果丢弃
const sheetShow = ref(false)
let afterGrant = null

const opened = computed(() => items.value.find((i) => i.sku === openSku.value) || null)
const focus = computed(() => !!opened.value && (!!quote.value || withheld.value))
const expired = computed(() => !!quote.value && left.value <= 0)
const merchantOf = (it) => it?.merchant_name || quote.value?.merchant_name || it?.merchant_ref || '商户'
const isSoldOut = (it, s) => !s.available || soldOut.has(`${it.sku}:${s.size}`)
const badge = computed(() => (phase.value === 'checkout' ? `已选 ${checkout.value?.name || ''}` : (c.max_fen != null ? `${yuan(c.max_fen)} 以内` : '')))
const title = computed(() => `${c.category_label}候选${phase.value === 'list' || phase.value === 'checkout' ? ` · ${items.value.length} 款` : ''}`)

async function loadItems() {
  phase.value = 'loading'
  try {
    const r = await foodShopApi.shopItems({ category: c.category, max_fen: c.max_fen, preference: c.preference })
    items.value = r.items || []
    phase.value = items.value.length ? 'list' : 'empty'
  } catch (e) {
    phase.value = e.code === 'MODULE_DISCONNECTED' ? 'disconnected' : 'error'
  }
}
onMounted(() => {
  if (initial) phase.value = items.value.length ? 'list' : 'empty'
  else loadItems()
})
onUnmounted(() => { alive = false; clearInterval(timer) })
function openMcp() { scene?.openMcp?.('shop', { onReturn: loadItems }) }

function collapse() {
  quoteSeq += 1
  quoteSel.value = null
  openSku.value = ''
  size.value = ''
  quote.value = null
  withheld.value = false
  clearInterval(timer)
}
function toggle(it) {
  if (busy.value) return
  if (openSku.value === it.sku) { collapse(); return }
  collapse()
  openSku.value = it.sku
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
  if (!it || !size.value || busy.value) return
  const g = validGrant(it.sku)
  if (g) { doQuote(g); return }
  afterGrant = (res) => {
    if (!alive || openSku.value !== it.sku) return
    if (res.withheld) { withheld.value = true; return }
    const grant = { grant_ref: res.grant_ref, address_ref: res.subject_ref, deadline_ms: deadlineOf(res) }
    grants.set(it.sku, grant)
    doQuote(grant)
  }
  sheetShow.value = true
}
// H14 只收 recipient=shop、purpose=delivery、fields=[address]；context_ref 是 sku，D05 按它核对许可
const addrCard = computed(() => ({
  recipient: 'shop', recipient_label: merchantOf(opened.value), purpose: 'delivery',
  purpose_label: '只用于这一单的配送', kind: 'address', context_ref: opened.value?.sku, validity_label: '只用于本单配送',
  fields: [{ key: 'address', label: '精确地址', required: true, hint: '所选地址的门牌号' }],
}))
function onGrant(res) { const fn = afterGrant; afterGrant = null; fn?.(res) }

async function doQuote(grant) {
  const it = opened.value
  const seq = ++quoteSeq
  const sel = { sku: it.sku, name: it.name, merchant: merchantOf(it), size: size.value, qty: qty.value, grant_ref: grant.grant_ref }
  const sz = sel.size
  busy.value = true
  try {
    const q = await foodShopApi.shopQuote({ sku: sel.sku, size: sz, quantity: sel.qty, address_ref: grant.address_ref, grant_ref: sel.grant_ref })
    if (!alive || seq !== quoteSeq) return
    quoteSel.value = sel
    quote.value = stamp(q)
    tick()
    clearInterval(timer)
    timer = setInterval(tick, 1000)
  } catch (e) {
    if (!alive || seq !== quoteSeq) return
    // 后端错误码（大写）：核价时尺码库存不足是 OUT_OF_STOCK，尺码下架是 SIZE_UNAVAILABLE
    if (['STOCK_CHANGED', 'OUT_OF_STOCK', 'SIZE_UNAVAILABLE'].includes(e.code)) {
      soldOut.add(`${sel.sku}:${sz}`)
      changeNote.value = (!e.fallback && e.message) || `${sz} 码刚刚售罄，旧报价已作废，没有扣款。请换个尺码或换一款。`
      collapse()
    } else if (['QUOTE_CHANGED', 'QUOTE_STALE', 'ITEM_UNAVAILABLE'].includes(e.code)) {
      changeNote.value = (!e.fallback && e.message) || '报价已变化，旧报价已作废，没有扣款。请重新核价或换一款。'
      collapse()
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
function requote() { const g = validGrant(opened.value?.sku); if (g) doQuote(g); else checkPrice() }

const goodsLabel = computed(() => (quote.value && quoteSel.value
  ? `${quoteSel.value.name} · ${quoteSel.value.size} 码 × ${quoteSel.value.qty}` : ''))
const deliveryLabel = computed(() => windowLabel(quote.value?.delivery_window, { days: true }))

function goConfirm() {
  const q = quote.value
  const sel = quoteSel.value
  if (!q || !sel || expired.value) return
  clearInterval(timer)
  checkout.value = { fen: q.total_fen, name: sel.name }
  phase.value = 'checkout'
  const rows = [['商品', goodsLabel.value], ['收款方', sel.merchant], ['预计送达', deliveryLabel.value]].filter(([, v]) => v)
  emit('outcome', { cards: [{ type: 'scene_checkout', operation: 'shop.buy', ref: q.quote_ref, ref_version: q.version,
    title: '网购下单', amount_fen: q.total_fen, fees_fen: q.fees_fen ?? q.shipping_fen, expires_at: q.expires_at, deadline_ms: q.deadline_ms, rows,
    grant_ref: sel.grant_ref }] })
}

// 换一款：回到候选，不重新调 D04，尺码清空
function swap() {
  collapse()
  changeNote.value = ''
  checkout.value = null
  phase.value = items.value.length ? 'list' : 'empty'
}
</script>

<template>
  <div class="card scene-shop" data-testid="shop-scene-card">
    <div class="card-title"><span>{{ title }}</span><span class="lab" data-testid="shop-badge">{{ badge }}</span></div>

    <div v-if="phase === 'checkout'" class="note plain first" role="status" data-testid="checkout-note">
      <span>已生成 {{ yuan(checkout.fen) }} 的付款卡，请在下方确认并核身。</span>
      <button type="button" class="lnk" @click="swap">换一款</button>
    </div>

    <template v-else>
      <div v-if="!focus" class="box">
        <div class="row"><span class="k">品类 <b class="v-in">{{ c.category_label }}</b></span>
          <span v-if="(c.preference || c.preference_label)" class="v"><span class="k">用途</span> {{ (c.preference || c.preference_label) }}</span></div>
      </div>
      <div v-if="changeNote && !focus" class="note yellow" role="status" data-testid="change-note"><span>{{ changeNote }}</span></div>

      <div v-if="phase === 'loading'" class="state" role="status"><van-loading size="16" />正在查询商城目录</div>
      <template v-else-if="phase === 'error'">
        <div class="state">商城服务暂时没有响应，没有产生扣款。</div>
        <van-button size="small" class="b38 block" @click="loadItems">重试</van-button>
      </template>
      <div v-else-if="phase === 'disconnected'" class="note plain" data-testid="shop-disconnected">
        <span>商城服务未连接，暂时无法推荐商品。</span>
        <button v-if="scene?.openMcp" type="button" class="lnk" @click="openMcp">去设置查看</button>
      </div>
      <div v-else-if="phase === 'empty'" class="state" data-testid="shop-empty">
        {{ c.max_fen != null ? `${c.max_fen / 100} 元以内` : '' }}没有找到适合{{ (c.preference || c.preference_label) }}的{{ c.category_label }}。</div>

      <template v-else>
        <div class="gap" />
        <template v-for="(it, i) in items" :key="it.sku">
          <div v-if="!focus || it.sku === openSku" class="it" :class="{ on: it.sku === openSku }" data-testid="shop-option">
            <button type="button" class="it-head" :aria-expanded="it.sku === openSku"
                    :aria-label="`${it.name}，${it.price_fen / 100} 元${i === 0 ? '，推荐' : ''}`" @click="toggle(it)">
              <div class="top"><span><i class="rank">{{ i + 1 }}</i>{{ it.name }}</span><span class="price">{{ yuan(it.price_fen) }}</span></div>
              <div v-if="focus" class="l2"><span>{{ quoteSel?.size }} 码 × {{ quoteSel?.qty }}</span></div>
              <template v-else>
                <div class="l2"><span v-if="i === 0" class="pill">推荐</span><span>{{ it.reason }}</span></div>
                <!-- 后端非健步款的推荐理由就是商品卖点（reason = description），相同时只显示一行 -->
                <div v-if="it.attributes?.description && it.attributes.description !== it.reason" class="l3">{{ it.attributes.description }}</div>
                <div class="l3">预计 {{ it.lead_days }} 天送达 · 运费以核价为准</div>
              </template>
            </button>
            <div v-if="it.sku === openSku && !focus" class="pick" data-testid="shop-pick">
              <div class="pick-k">尺码</div>
              <div class="chips" role="radiogroup" aria-label="尺码">
                <button v-for="s in it.sizes" :key="s.size" type="button" class="chip"
                        :class="{ on: size === s.size, so: isSoldOut(it, s) }" role="radio" :aria-checked="size === s.size"
                        :disabled="busy || isSoldOut(it, s)" :aria-label="isSoldOut(it, s) ? `${s.size} 码已售罄` : `${s.size} 码`"
                        @click="size = s.size">{{ s.size }}</button>
              </div>
              <div class="step">
                <span class="pick-k">数量</span>
                <span class="stepper">
                  <button type="button" :disabled="busy || qty <= 1" aria-label="减少一双" @click="qty -= 1">−</button>
                  <b data-testid="shop-qty">{{ qty }}</b>
                  <button type="button" :disabled="busy || qty >= 3" aria-label="增加一双" @click="qty += 1">+</button>
                </span>
              </div>
              <van-button type="danger" class="b38 block" :loading="busy" :disabled="busy || !size" @click="checkPrice">填写收货地址并核价</van-button>
              <div v-if="!size" class="meta hint-c">请先选尺码</div>
            </div>
          </div>
        </template>

        <div v-if="focus && withheld" class="note plain" role="status" data-testid="withheld-note">
          <span>你没有同意向 {{ merchantOf(opened) }} 分享地址，这款商品不能下单。候选仍可查看。</span>
          <button type="button" class="lnk" @click="swap">重新选择</button>
        </div>
        <template v-else-if="focus && quote">
          <div class="box quote" :class="{ faded: expired }" data-testid="shop-quote">
            <div class="box-hd"><span>本单报价</span></div>
            <div class="row"><span class="k">商品</span><span class="v num">{{ goodsLabel }}</span></div>
            <div class="row"><span class="k">商户</span><span class="v">{{ quoteSel?.merchant }}</span></div>
            <div class="row"><span class="k">运费</span><span class="v num">{{ yuan(quote.shipping_fen ?? quote.fees_fen) }}</span></div>
            <div v-if="deliveryLabel" class="row"><span class="k">预计送达</span><span class="v num">{{ deliveryLabel }}</span></div>
            <div class="row total"><span class="k">合计</span><span class="v money-md">{{ yuan(quote.total_fen) }}</span></div>
            <div v-if="quote.return_terms" class="terms">退货条款：{{ quote.return_terms }}</div>
          </div>
          <van-button v-if="expired" type="danger" class="b38 block" :loading="busy" :disabled="busy" @click="requote">报价已过期，重新核对价格</van-button>
          <template v-else>
            <div class="meta num">报价在 {{ validFor(left) }}，确认时银行会再核对价格和库存。</div>
            <div class="btns">
              <van-button size="small" class="b38" @click="swap">换一款</van-button>
              <van-button size="small" type="danger" class="b38" @click="goConfirm">去确认</van-button>
            </div>
          </template>
        </template>

        <div v-if="!focus" class="meta">选款和尺码不需要分享地址，核价时才会请你选择收货地址。数据来自网购模拟服务。</div>
      </template>
    </template>

    <AddressSheet v-if="opened" v-model:show="sheetShow" :card="addrCard" title="分享收货地址" goods-label="这款商品" @done="onGrant" />
  </div>
</template>

<style scoped src="./scene.css"></style>
<style scoped>
.first { margin-top: 0; }
.gap { margin-top: var(--space-3); }
.v-in { font-weight: 400; color: var(--ink); }
.quote { margin-top: 10px; }
.total { align-items: baseline; }
.money-md { font-size: var(--fs-money-md); line-height: 26px; font-weight: 700; color: var(--ink); }
</style>
