// 设置 → MCP 连接（REQ-0007 任务 5.1）：比赛版的九项模拟服务，全部是静态数据，不调后端接口。
// 文案依据 apps/web/design/req-0007-mcp-settings.md §6.3、§6.5；「用在这些业务」为空的服务在详情页写「暂未用于业务」。

export const MCP_GROUPS = [
  {
    key: 'trip',
    name: '行程服务',
    services: [
      {
        key: 'calendar', icon: 'mcp-calendar', name: '日历', brief: '读取会议时间和近期纪念日',
        data: '你授权的日程时间段、目的地和版本号。',
        usage: '推算午休外卖的送达截止时间和出差日期，在 30 天内发现家人生日。日历不可用时，你也可以手动填写时间。',
        scenes: ['午休点外卖', '出差订票', '生日备礼'],
      },
      {
        key: 'map', icon: 'mcp-map', name: '地图', brief: '估算到会场的接驳耗时和费用',
        data: '车站和机场到目的地的耗时、费用估计及有效期。',
        usage: '把列车到站、航班落地的时间换算成到会场的时间和全程费用。',
        scenes: ['出差订票'],
      },
      {
        key: 'travel', icon: 'mcp-travel', name: '出行', brief: '查询铁路和航班，办理购票与退改',
        data: '铁路和航空的班次与报价、开售时间、余位和候补条件、限时预留、票号、退改规则和回执。',
        usage: '查询、关注、预留、出票和售后，各个状态都挂在同一份差旅行程上。',
        scenes: ['出差订票', '改签退票'],
      },
    ],
  },
  {
    key: 'life',
    name: '生活服务',
    services: [
      {
        key: 'food', icon: 'mcp-food', name: '外卖', brief: '按预算和送达时间推荐餐品',
        data: '菜单、规格、门店库存、出餐和送达时间、含配送费报价、商户订单状态。',
        usage: '先筛出符合预算和时间的餐品，你选中后按这一单的报价付款。',
        scenes: ['午休点外卖'],
      },
      {
        key: 'shop', icon: 'mcp-shop', name: '网购', brief: '比较商品，按尺码和库存核价',
        data: '商品 SKU、规格、商户、库存、价格、运费、预计配送和退货条款。',
        usage: '比较普通商品，你选定后重新查报价并生成购买确认卡。',
        scenes: ['网购商品', '生日备礼'],
      },
      {
        key: 'utility', icon: 'mcp-utility', name: '公共支付', brief: '查缴水电费，为预付电表充值',
        data: '后付户的账期、未缴金额、账单版本和销账状态；预付户的表号、余额、允许面额和充值状态。',
        usage: '按户号的计费类型进入缴费或充值，分别核实完成结果。',
        scenes: ['家庭水电'],
      },
    ],
  },
  {
    key: 'comm',
    name: '通讯服务',
    services: [
      {
        key: 'contacts', icon: 'mcp-contacts', name: '联系人', brief: '按称呼查找转账联系人',
        data: '你的联系人姓名、称呼和收款账户。',
        usage: '按「我妈」「我妹」这样的称呼找到转账对象。',
        scenes: ['转账'],
      },
      {
        key: 'phone', icon: 'mcp-phone', name: '通话记录', brief: '查看你的通话记录',
        data: '近期的通话时间和号码。',
        usage: '比赛版只展示连接状态，暂不用于业务。',
        scenes: [],
      },
      {
        key: 'sms', icon: 'mcp-sms', name: '短信', brief: '整理短信，提醒你关注重要通知',
        data: '短信的发送方、时间和内容摘要。',
        usage: '比赛版只展示连接状态，暂不用于业务。',
        scenes: [],
      },
    ],
  },
]

export const MCP_TOTAL = MCP_GROUPS.reduce((n, g) => n + g.services.length, 0)
