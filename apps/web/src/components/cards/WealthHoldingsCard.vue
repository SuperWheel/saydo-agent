<script setup>
// 理财持仓与收益（F-WM-04）：市值、收益都由后端按净值算好，这里只负责排版。
// 每笔持仓底部的「赎回」「复购」只发起流程（select 回到对话，后端先追问金额），确认卡和验证由后端和确认卡负责；
// 「查看详情」打开和推荐卡同一个产品详情弹层，详情里申购走同一条申购流程。
// 没有 code 的旧卡只展示数据，不出操作条。空仓时本人点「去看推荐产品」才替用户说「推荐理财产品」。
import { ref } from 'vue'
import WealthProductSheet from './WealthProductSheet.vue'
import { icon } from '../../icons'

defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['select', 'say'])
const open = ref('')

const tone = (s) => (String(s || '').startsWith('-') ? 'down' : String(s || '').startsWith('+') ? 'up' : '')
// 新卡看 redeemable，旧卡没有这个字段时按状态文字判断
const canRedeem = (h) => (typeof h.redeemable === 'boolean' ? h.redeemable : h.status === '可赎回')

// App.vue 把选择显示成「选择：label（detail）」，detail 要有值，否则用户气泡里会出现 undefined
function redeem(h) {
  emit('select', { label: `赎回${h.name}`, detail: `市值 ¥${h.value}`, selection: { type: 'wealth_redeem', code: h.code } })
}

function rebuy(h) {
  emit('select', { label: `复购${h.name}`, detail: h.risk, selection: { type: 'wealth_buy', code: h.code } })
}

function buy(b) {
  open.value = ''
  emit('select', { label: `申购${b.name}`, detail: `¥${b.amount}`,
                   selection: { type: 'wealth_buy', code: b.code, amount_text: b.amount_text } })
}
</script>

<template>
  <div class="card hold">
    <div class="card-title">
      <span class="ttl"><van-icon :name="icon('risk-green', 'success')" :size="18" />我的理财</span>
      <span class="badge">自动查询</span>
    </div>
    <template v-if="card.items.length">
      <div class="kpis">
        <div class="kpi"><div class="label">市值合计</div><div class="value">¥{{ card.total_value }}</div></div>
        <div class="kpi"><div class="label">本月收益（{{ card.month }}）</div><div class="value" :class="tone(card.month_income)">{{ card.month_income }}</div></div>
        <div class="kpi"><div class="label">累计收益</div><div class="value" :class="tone(card.total_income)">{{ card.total_income }}</div></div>
        <div class="kpi"><div class="label">投入本金</div><div class="value">¥{{ card.total_principal }}</div></div>
      </div>
      <div class="sec">持仓明细（{{ card.items.length }} 笔）</div>
      <div v-for="(h, i) in card.items" :key="i" class="item" data-testid="wealth-holding">
        <div class="top">
          <span class="name">{{ h.name }}</span>
          <span v-if="canRedeem(h)" class="state ok">可赎回</span>
          <!-- 旧卡没有 matures_on，到期日只在 status 文字里，原样显示 -->
          <span v-else class="state lock">{{ h.matures_on || !h.status ? '封闭中' : h.status }}</span>
        </div>
        <div class="sub">{{ h.risk }} · {{ h.purchased_on }} 买入 · 本金 ¥{{ h.principal }}</div>
        <div class="nums">
          <span>市值 ¥{{ h.value }}</span>
          <span :class="tone(h.month_income)">本月 {{ h.month_income }}</span>
          <span :class="tone(h.income)">累计 {{ h.income }}</span>
        </div>
        <div v-if="!canRedeem(h) && h.matures_on" class="due">封闭期至 {{ h.matures_on }}，到期前不能赎回</div>
        <div v-if="h.code" class="acts">
          <button type="button" class="act" data-testid="holding-redeem" :aria-label="`${h.name} 赎回`" :disabled="h.redeemable === false" @click="redeem(h)">赎回</button>
          <button type="button" class="act" data-testid="holding-rebuy" :aria-label="`${h.name} ${h.on_sale === false ? '已停售' : '复购'}`" :disabled="h.on_sale === false" @click="rebuy(h)">{{ h.on_sale === false ? '已停售' : '复购' }}</button>
          <button type="button" class="act detail" data-testid="holding-detail" :aria-label="`${h.name} 查看详情`" @click="open = h.code">查看详情</button>
        </div>
      </div>
    </template>
    <template v-else>
      <div class="none">目前没有持有理财产品</div>
      <button type="button" class="go" data-testid="holdings-go-recommend" @click="emit('say', '推荐理财产品')">去看推荐产品</button>
    </template>
    <div class="meta src">数据来源：{{ card.source }} · {{ card.as_of }}</div>
    <van-popup :show="!!open" position="bottom" round closeable class="sheet-pop" :style="{ maxHeight: '86%' }" teleport="body"
               @update:show="(v) => { if (!v) open = '' }">
      <!-- 按 code 重建弹层，避免先开的产品详情晚到后覆盖后开的产品 -->
      <WealthProductSheet :key="open" :code="open" @buy="buy" />
    </van-popup>
  </div>
</template>

<style scoped>
.ttl { display: inline-flex; align-items: center; gap: 6px; }
.badge { flex-shrink: 0; display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: var(--radius-pill);
  background: var(--surface); color: var(--brand-strong); font-size: var(--fs-xs); font-weight: 400; line-height: 1; }
.kpis { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.kpi { background: var(--surface-2); border-radius: var(--radius-sm); padding: 8px 10px; }
.kpi .label { color: var(--muted); font-size: var(--fs-xs); }
.kpi .value { font-size: var(--fs-money-md); font-weight: 700; font-variant-numeric: tabular-nums; margin-top: 2px; }
.sec { font-size: var(--fs-sm); font-weight: 600; margin: 16px 0 8px; }
.item { background: var(--surface-2); border-radius: var(--radius-md); padding: 12px; }
.item + .item { margin-top: 8px; }
.top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.name { min-width: 0; font-size: var(--fs-body); font-weight: 600; }
.state { flex-shrink: 0; display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: var(--radius-pill);
  font-size: var(--fs-xs); line-height: 1; }
.state.ok { background: var(--green-soft); color: var(--green-ink); }
.state.lock { background: var(--surface); color: var(--muted); }
.sub { color: var(--muted); font-size: var(--fs-xs); margin-top: 4px; }
.nums { display: flex; flex-wrap: wrap; gap: 4px 12px; font-size: var(--fs-sm); margin-top: 4px; font-variant-numeric: tabular-nums; }
.due { color: var(--muted); font-size: var(--fs-xs); margin-top: 4px; }
/* 操作条：三等分，贴住持仓块的左右下边，上边和格间各一条细线 */
.acts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 10px -12px -12px; border-top: 1px solid var(--line); }
.act { height: 40px; padding: 0; border: 0; background: transparent; font: inherit; font-size: var(--fs-body); color: var(--ink);
  cursor: pointer; -webkit-tap-highlight-color: transparent; }
.act + .act { border-left: 1px solid var(--line); }
.act.detail { color: var(--brand); }
.act:active:not(:disabled) { background: var(--brand-soft); }
.act:first-child { border-bottom-left-radius: var(--radius-md); }
.act:last-child { border-bottom-right-radius: var(--radius-md); }
.act:focus-visible { outline: 2px solid var(--brand); outline-offset: -2px; }
.act:disabled { color: var(--faint); cursor: default; }
.up { color: var(--red); }
.down { color: var(--green-ink); }
.none { background: var(--surface-2); border-radius: var(--radius-sm); padding: 20px 12px 16px; text-align: center;
  color: var(--muted); font-size: var(--fs-body); }
.go { display: block; width: 100%; height: 38px; margin-top: 12px; border: 0; border-radius: var(--radius-sm);
  background: var(--brand); color: var(--on-brand); font: inherit; font-size: var(--fs-body); font-weight: 600;
  cursor: pointer; -webkit-tap-highlight-color: transparent; }
.go:active { background: var(--brand-strong); }
.go:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; }
.meta.src { margin-top: 12px; }
</style>
