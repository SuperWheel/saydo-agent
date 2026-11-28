<script setup>
// 卡片注册表：后端卡片的 type → 前端组件。新场景加卡片：在 cards/ 下新建组件，再在 CARDS 里加一行。
// 组件统一接收 card；需要回传结果的组件按需发出 outcome（确认 / 验证结果）、modify、select（澄清选项）、say（替用户说一句话）。
import { computed } from 'vue'
import AACard from './cards/AACard.vue'
import AnomalyCard from './cards/AnomalyCard.vue'
import AuthCard from './cards/AuthCard.vue'
import BalanceCard from './cards/BalanceCard.vue'
import CardBindCard from './cards/CardBindCard.vue'
import CardListCard from './cards/CardListCard.vue'
import CategoryCard from './cards/CategoryCard.vue'
import ClarifyCard from './cards/ClarifyCard.vue'
import ConfirmCard from './cards/ConfirmCard.vue'
import NoticeCard from './cards/NoticeCard.vue'
import AutomationCard from './cards/AutomationCard.vue'
import PlanCard from './cards/PlanCard.vue'
import ReceiptCard from './cards/ReceiptCard.vue'
import ReportCard from './cards/ReportCard.vue'
import ShopOptionsCard from './cards/ShopOptionsCard.vue'
import TxnListCard from './cards/TxnListCard.vue'
import WealthCompareCard from './cards/WealthCompareCard.vue'
import WealthHoldingsCard from './cards/WealthHoldingsCard.vue'
import WealthQuizCard from './cards/WealthQuizCard.vue'
import WealthRecommendCard from './cards/WealthRecommendCard.vue'
import SubGuideCard from './cards/SubGuideCard.vue'
import SubscriptionCard from './cards/SubscriptionCard.vue'
import AnalysisCard from './cards/AnalysisCard.vue'
import KnowledgeCard from './cards/KnowledgeCard.vue'
import PaymentAgreementCard from './cards/PaymentAgreementCard.vue'
import MandateCard from './cards/MandateCard.vue'
import PaymentOverviewCard from './cards/PaymentOverviewCard.vue'
import ContactsCard from './cards/ContactsCard.vue'
import PotDetailCard from './cards/PotDetailCard.vue'
import PotsCard from './cards/PotsCard.vue'
import FoodSceneCard from './scenes/food-shop/FoodSceneCard.vue'
import ShopSceneCard from './scenes/food-shop/ShopSceneCard.vue'
import LifeOrderCard from './scenes/food-shop/LifeOrderCard.vue'
import UtilityHomeCard from './cards/UtilityHomeCard.vue'
import McpGapCard from './cards/McpGapCard.vue'
import DisclosureCard from './cards/DisclosureCard.vue'
import CheckoutCard from './cards/CheckoutCard.vue'
import TripCard from './cards/TripCard.vue'
import WelcomeCard from './cards/WelcomeCard.vue'

const CARDS = {
  confirm: ConfirmCard,
  auth: AuthCard,
  balance: BalanceCard,
  receipt: ReceiptCard,
  clarify: ClarifyCard,
  notice: NoticeCard,
  aa: AACard,
  bill_txns: TxnListCard,
  bill_categories: CategoryCard,
  bill_anomalies: AnomalyCard,
  bill_report: ReportCard,
  card_list: CardListCard,
  card_bind: CardBindCard,
  plan: PlanCard,
  automation: AutomationCard,
  shop_options: ShopOptionsCard,
  wealth_quiz: WealthQuizCard,
  wealth_recommend: WealthRecommendCard,
  wealth_compare: WealthCompareCard,
  wealth_holdings: WealthHoldingsCard,
  sub_overview: SubscriptionCard,
  sub_upcoming: SubscriptionCard,
  sub_guide: SubGuideCard,
  bill_analysis: AnalysisCard,
  knowledge: KnowledgeCard,
  payment_agreement: PaymentAgreementCard,
  mandate: MandateCard,
  payment_overview: PaymentOverviewCard,
  contacts: ContactsCard,
  pot_detail: PotDetailCard,
  pots: PotsCard,
  food_scene: FoodSceneCard,
  shop_scene: ShopSceneCard,
  life_order: LifeOrderCard,
  utility_home: UtilityHomeCard,
  // 跨场景公共卡（REQ-0007 5 号工作包）；6/7/8 的场景卡加在下面
  mcp_gap: McpGapCard,
  disclosure: DisclosureCard,
  scene_checkout: CheckoutCard,
  trip: TripCard,
  trip_draft: TripCard,
  welcome: WelcomeCard, // 新对话第一条消息里的欢迎卡（前端生成，不来自后端）
}

// REQ-0007 场景卡：后端对话出的是通用 clarify 卡，带 scene（food / shop / utility）和 scene_data（真实候选），
// 这里按 scene 换成对应的场景卡，scene_data 摊平成场景卡的初始数据。scene_data 为空（还缺预算、截止或品类）时
// 仍按普通澄清卡显示后端的追问。旧商城卡从首个候选补品类。
const SCENES = {
  food: (d) => ({ type: 'food_scene', ...d }),
  shop: (d) => {
    const category = d.category ?? d.items?.[0]?.attributes?.category
    return { type: 'shop_scene', ...d, category, category_label: SHOP_CATEGORY_LABELS[category] || '商品' }
  },
  utility: (d) => ({ type: 'utility_home', ...d }),
}
// 和后端 core_mock/shops.py 的 CATEGORY_LABELS 一致
const SHOP_CATEGORY_LABELS = { flower: '鲜花', cake: '蛋糕', shoes: '鞋服', digital: '数码', daily: '日用超市',
  book: '图书', giftcard: '礼品卡', appliance: '家电' }

const props = defineProps({ card: { type: Object, required: true } })
// 出差对话的 clarify 卡（scene=travel，scene_data 带 trip_id 和 D15 结果）由行程卡直接显示原卡
const isTripClarify = (c) => c.type === 'clarify' && c.scene === 'travel' && !!c.scene_data?.trip_id
const emit = defineEmits(['outcome', 'modify', 'select', 'say'])
const shown = computed(() => {
  const c = props.card
  const toScene = c.type === 'clarify' && SCENES[c.scene]
  if (!toScene || !c.scene_data || !Object.keys(c.scene_data).length) return c
  return { ...toScene(c.scene_data), scene: c.scene }
})
const view = computed(() => (isTripClarify(props.card) ? TripCard : CARDS[shown.value.type]))
</script>

<template>
  <component :is="view" v-if="view" :card="shown"
             @outcome="emit('outcome', $event)" @modify="emit('modify')" @select="emit('select', $event)"
             @say="emit('say', $event)" />
  <NoticeCard v-else :card="{ level: 'warning', text: `这张卡片（${shown.type}）当前版本还不能显示` }" />
</template>
