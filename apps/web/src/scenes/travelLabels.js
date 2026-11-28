// 出差场景（REQ-0007 8 号包）的状态文字和徽标色。码值按 apps/api/app/scenes/travel.py；查不到码值时显示后端原文。
// 合并 5 号包后：车票状态搬进 sceneLabels.js 的 PROVIDER_STATES.travel，银行状态改用其 BANK_STATES，其余留在这里。
// tone 对应行程卡里的徽标样式：green / yellow / info / neutral / void / red。

// 关注与意向的类型：提醒来自 D17 alerts[]（on_sale / availability，适配后加 _alert 后缀），机构意向来自 intents[].kind
export const INTENT_KINDS = {
  on_sale_alert: { label: '开售提醒', tone: 'info', alert: true },
  availability_alert: { label: '余位提醒', tone: 'info', alert: true },
  waitlist: { label: '机构候补', tone: 'neutral' },
  hold: { label: '免费预留', tone: 'yellow' },
  presale: { label: '预售订金', tone: 'red' },
}

// 提醒和意向的状态（alerts[].state、intents[].state）；off 表示这条已经结束，整行文字变灰
export const INTENT_STATES = {
  watching: { label: '关注中', tone: 'neutral' },
  notified: { label: '已提醒', tone: 'green' },
  waiting: { label: '候补中', tone: 'neutral' },
  held: { label: '保留中', tone: 'neutral' },
  presale: { label: '已付订金', tone: 'neutral' },
  ready: { label: '已兑现', tone: 'green' },
  fulfilled: { label: '已出票', tone: 'green', off: true },
  expired: { label: '已过期', tone: 'void', off: true },
  withdrawn: { label: '已撤回', tone: 'void', off: true },
  closed: { label: '已结束', tone: 'void', off: true },
}

// 车票的机构状态（适配后的 provider_state：tickets[].state 的 issued / exchanged→changed / refunded→退票单的 provider_state，
// 出票中的意向 → issuing）→ 合并时搬进 PROVIDER_STATES.travel
export const TICKET_STATES = {
  issuing: { label: '出票中', tone: 'yellow', pending: true },
  issued: { label: '已出票', tone: 'green' },
  changed: { label: '已改签', tone: 'void', off: true },
  refund_accepted: { label: '退票受理', tone: 'void', off: true },
  refunded: { label: '已退票', tone: 'void', off: true },
}

// 银行状态（D17 orders[].bank_state、H12 bank_state）；arrival 是退票后「银行到账」一行的写法
export const BANK_STATES = {
  unpaid: { label: '未扣款', tone: 'neutral' },
  paid: { label: '已扣', tone: 'green' },
  refund_pending: { label: '退款处理中', arrival: '处理中', tone: 'yellow' },
  refunded: { label: '已退', arrival: '已到账', tone: 'green' },
}

// 售卖状态（D15 options[].sale_state）
export const SALE_STATES = {
  available: { label: '有票' },
  not_on_sale: { label: '开售' },
  sold_out: { label: '已售罄' },
  departed: { label: '已出发' },
}

// 行程阶段（travelAdapt 按车票和意向推出来）→ 卡头徽标
export const TRIP_STAGES = {
  comparing: '比较中',
  issuing: '出票中',
  ticketed: '已出票',
  changed: '已改签',
  refunded: '已退票',
}

export const MODE_LABEL = { rail: '高铁', air: '航班' }
export const PROVIDER_LABEL = { rail: '铁路票务', air: '航空公司' }

// 查表：查不到就原样显示后端给的码值
export function pick(map, code) {
  return map[code] || { label: code ?? '', tone: 'neutral' }
}
