# 跨场景联动技术设计

## Context

[修订版 28 的需求快照](../../../docs/prd/2026-11-28-vnext-REQ-0007.md) 是字段与业务规则的依据。H 编号为共享 HTTP 入口，D 为四个场景的 HTTP 接口，L 为后端进程内调用。项目中已有入口和拟开发入口在 PRD 逐项标出。前端可通过聊天或操作卡进入同一后端业务流程。

## Goals / Non-Goals

覆盖六个关联项、四条业务链和 20 条验收用例。比赛数据来自本地夹具；无需建设独立网关或接入商家账号。心愿罐保留其计划性用途，只有用户主动选用时才作为本次即时消费的来源。

## Decisions

### 决定 1：设置只管理模拟服务可用性

- 最终决定：设置展示日历、地图、出行，以及外卖、网购、公共支付。服务端按当前会话定位本人，用模块与本人作唯一键；H04 传 expected_version。新账号种子预置 6/6，读取已有账号时为缺失项补默认值，已有关闭项保持。开关变动立即反馈到业务入口，旧提议不能越过重新核验。
- 放弃的方案：在每次开启页面时覆盖所有默认值，会丢失演示者的选择。
- 影响：网购只检查 shop；午餐需要 food，日历可手填；水电需要 utility；铁航归入 travel，日历可手填，地图缺失只显示班次和票价。历史原单仍由本行查询。

### 决定 2：跨服务交接传业务引用并在服务端核价

| 业务 | 上一步返回 | 下一步如何使用 | 最终可观察结果 |
| --- | --- | --- | --- |
| 点外卖 | 日历给会议时间，用户指定提前量；外卖返回菜单、最晚送达和含费价 | 12:40 开会且需提前 10 分钟收餐，按 12:30 筛选。选中后使用规格、份数、地址许可取得 D03 报价 | ¥36 办理产生原单；银行已扣、餐厅接单、配送分别可见 |
| 买商品 | 商城按步行用途返回 S303、S301 与尺码库存 | 前端把用户最后一次选择送 D05，报价附地址许可、规格、运费及过期时间；售后从 D21 引用原订单 | 选择另一款后确认卡与回执随之变化；缺货需重选 |
| 家庭水电 | 已绑定户的计费类型分流到期账单或表计读数；演示时钟触发巡检 | W11/E11 按期、版本逐笔提议；M06 低余额时选择允许面额，提交后按原单查机构结果 | 销账和扣款分列；预计 ¥66 只在机构到账后才能显示为实测余额 |
| 出差／买票 | 出差用日历或手填日期与截止，买票逐项追问、不用日历；出行按交通方式 `mode` 返回班次、站点、票价、余位；地图返回接驳成本（见「出行场景现状」） | D15 比较门到门时刻；D16 按用户选择办理意向或实名购票；D20 按原票核退改条款 | 同一 trip_id 可查看关注、预留、出票与退改；单买高铁仅扣 ¥338 |

- 最终决定：浏览只用必要字段，地址和实名引用按接收方、目的及本次上下文核验。客户端传不透明引用和版本；价格、限制、有效期、可退金额与资金余额由服务端重读。
- 放弃的方案：用聊天文本或卡片显示金额作为实际应付依据，变化后难以复核。
- 影响：新增查询、报价、售后和周期规则接口共用 PRD 错误结构；旧接口的字符串 detail 或失效卡在前端兼容处理。

### 决定 3：付款与机构履约分别落账

- 最终决定：H06 只生成提议；每笔支付沿用 H07/H08 和受控执行器，取消使用 H09。资料共享单独走 H14。黄色现场一次确认加一个因子，默认扫脸，可在采集前换手输支付密码。红色因子数量由 REQ-0009 根据情形决定。只读提醒、免费预留和有资金损失的承诺按授权规则分别处理。
- 放弃的方案：把 MCP 关联、提醒或候补兑现当成代付授权，无法证明用户同意了具体款项。
- 影响：按 user＋operation＋request_id 保留同载荷的首次结果。对同单增加唯一业务键，确认、支付、机构回调和退款处理各记录关联引用。并发冲突返回当前结果；未知履约用 L10 按原单对账。严禁在订单、聊天与日志存放验证值。

### 决定 4：计划与事件复用演示时钟

- 最终决定：后付按户和账期、预付按表和低余额事件、出行按意向或票单追踪事件。规则暂停／解绑跳过未来办理，恢复时按当前事实查证。预售尾款绑定原预订单并扣除已付订金。
- 放弃的方案：每次页面轮询都新建业务任务，重复进入会造成多笔请求。
- 影响：用历史生日和工资夹具做回归；两端重放同一事件时验证待办、票据和资金流水的数量。

### 决定 5：前端公共层契约（5.2–5.5，6/7/8 复用）

> 状态：2026-11-28 设计稿已确认（[视觉规范](../../../apps/web/design/req-0007-scene-common.md)）。接口字段以 PRD「数据接口契约」为准；下面标「前端约定」的是 PRD 没写死、前端先定、待卫高钰确认的部分。

- 最终决定：H 接口的前端调用、资料分享、付款来源、生成确认卡、订单列表和详情由 5 号工作包统一提供；6、7、8 只写各自的候选、比价、账单、班次卡和 D 接口调用，需要付款时推一张 `scene_checkout` 卡，需要资料时推或内嵌 `disclosure`。
- 放弃的方案：每个场景自己调 H05/H06/H13/H14 并各画一套授权卡，四套界面口径会不一致，也会在公共文件上互相冲突。

**文件归属**

| 文件 | 归属 | 说明 |
| --- | --- | --- |
| `src/api.js` | 5 | 只加错误对象解析和导出 `http`（get/post/put/patch）；H01、H02、H07–H10 已在 `api` 里 |
| `src/sceneApi.js`（新） | 5 | H05、H06、H11、H12、H13、H14 与 `newRequestId()` |
| `src/sceneLabels.js`（新） | 5 建骨架，6/7/8 各填自己领域的 `PROVIDER_STATES.<domain>` | 模块名、银行状态、机构状态的文字和徽章色 |
| `src/components/cards/McpGapCard.vue`、`DisclosureCard.vue`、`CheckoutCard.vue`（新） | 5 | 三类公共卡 |
| `src/components/scene/McpGapNote.vue`、`DisclosurePanel.vue`、`FundingPicker.vue`、`OrderSheet.vue`（新） | 5 | 可嵌入组件和订单弹层 |
| `CardHost.vue`、`App.vue`、`McpSettings.vue`、`ReceiptCard.vue` | 5 | 卡片注册、顶栏「订单」、快捷语四条、设置定位、回执原单入口 |
| 场景卡与 D 接口文件 | 6/7/8 | 放 `src/components/cards/<场景>*.vue`、`src/scenes/<场景>Api.js`；在 `CardHost.vue` 的 CARDS 里各加自己的行（合并时只会是相邻行冲突） |

**API（`sceneApi.js`）**

| 函数 | 接口 | 说明 |
| --- | --- | --- |
| `fundingSources(operation, ref)` | H05 GET `/api/scene/funding-sources` | 返回 `{sources[], default_ref}` |
| `propose({operation, ref, ref_version, session_id, request_id, source_ref?, grant_ref?, trip_id?})` | H06 POST `/api/scene/proposals` | 返回 `{action_id, digest, card, trace_id}`，`card` 就是现有确认卡 |
| `orders({domain?, trip_id?, cursor?, limit?})` | H11 GET `/api/scene/orders` | `{items[], next_cursor?}` |
| `order(orderId)` | H12 GET `/api/scene/orders/{order_id}` | `OrderView` |
| `profileRefs(kind)` | H13 GET `/api/scene/profile-refs?kind=address\|passenger` | `{items[{ref, masked_label, verified}]}` |
| `disclose({recipient, purpose, fields, subject_ref, context_ref, allow, request_id})` | H14 POST `/api/scene/disclosures` | 同意 `{status:'allowed', grant_ref, expires_at, ...}`，拒绝 `{status:'withheld', ...}` |
| `newRequestId()` | — | 一次明确操作生成一次，网络重试复用；换来源、换报价必须新生成 |

错误：`api.js` 把 `{detail:{code,message,recoverable,ref?,current_version?}}` 解析成 `Error`，`message` 取 `detail.message`，另挂 `status`、`code`、`recoverable`、`ref`、`currentVersion`；字符串 detail 照旧。真实后端的 `code` 全大写：`MODULE_DISCONNECTED`（409，模块名在 `ref`）、`QUOTE_CHANGED`/`QUOTE_STALE`/`STOCK_CHANGED`/`OUT_OF_STOCK`/`VERSION_CONFLICT` 等报价类 409、`SOURCE_UNAVAILABLE`（409）/`SOURCE_NOT_FOUND`（404）、`BANK_APP_REQUIRED`、`SUBJECT_NOT_FOUND`、`INVALID_SCOPE`。`ref` 是通用引用（模块、报价、商品），不表示已有原单；后端没有「重复下单」错误，同一选择重复提议直接返回原确认卡。

**卡片（后端 H02/H06 或场景卡返回，type → 组件）**

- `mcp_gap`（前端约定）：`{module, required, text, scene_label, retry:{text?, selection?}, manual?:{label, input:'time'|'date'|'datetime', default}}`。`required:true` 出「去设置查看／重新查询」；`required:false` 且带 `manual` 出手填框，提交发 `selection:{type:'manual_time', module, value}`。
- `disclosure`（前端约定）：`{recipient, recipient_label, purpose, purpose_label, kind:'address'|'passenger', fields:[{key,label,required}], context_ref, subject_ref?, validity_label}`。真实后端只接受一个必需字段：外卖、网购 `purpose:'delivery'`、`fields:[{key:'address',required:true}]`；出行 `purpose:'ticketing'`、`fields:[{key:'identity',required:true}]`、`context_ref` 填 trip_id。结束后发 `selection:{type:'disclosure', context_ref, grant_ref}` 或 `{type:'disclosure', context_ref, withheld:true}` 回 H02。
- `scene_checkout`（前端约定）：`{operation, ref, ref_version, title, amount_fen, fees_fen?, fees_label?, expires_at, rows:[[k,v]], grant_ref?, trip_id?}`（`fees_label` 如「含配送费」「含运费」，缺省写「含费用」）。卡内调 H05 选来源、调 H06 生成确认卡；换来源时把旧确认卡按 `void_action_ids` 作废。
- `receipt` 新增可选 `order_id`（真实后端暂未带，前端兜底读 rows 里的「订单号」行）：有它就显示「查看原单」；`status:'unknown'` 且有 `order_id` 时显示「查询原单」走 H12。
- `mcp_gap` 不带 `retry` 时不出「重新查询」，关设置后也不重查；场景卡推这种卡时请带上 `retry`。
- 前端可选读取、PRD 未列的字段（待卫高钰确认，缺省时页面照常显示）：H11 items 的 `amount_fen`、`as_of`；OrderView 的 `summary`、`bank_note`、`provider_note`。H14 拒绝也发必需字段和已选档案；用户没有已核验档案时前端不调 H14，本地按不分享结束。`scene_checkout` 只用于要扣款的 operation：退款、取消、退改签等不扣款的 operation 后端收到 `source_ref` 会返回 422 `SOURCE_FIXED`，场景卡直接调 `sceneApi.propose`（不带 `source_ref`）。H06/H14 请求体是严格校验，`ref_version` 必须是整数，不能多带字段。报价和资料许可的到期时间一律用 `src/scenes/ttl.js`（以集成分支为准）：后端 `expires_at` 按演示时钟算，多返回的 `expires_in_s` 才可信；场景卡收到报价 `stamp(q)` 后再推 `scene_checkout`（卡上带 `deadline_ms`），公共卡只显示 `deadline_ms` 换算的本机时刻。

**场景卡怎样推卡、跳转**

- 推新卡：组件 `emit('outcome', { cards: [card] })`（App 的 `onOutcome` 已支持），例如报价回来后推 `scene_checkout`。
- 跳转：App 用 `provide('scene', …)` 提供 `openMcp(module, { onReturn })`（打开设置并定位，关闭后回调）、`openOrders({ domain, tripId })`、`openOrder(orderId)`、`sessionId()`（当前会话号，H06 要用）。场景卡 `inject('scene')` 调用，不自己开弹层。
- 内嵌组件：`<McpGapNote module="map" text="…" />`；`<DisclosurePanel :card @done="({grant_ref}|{withheld})" />`；`<FundingPicker :operation :refId v-model="sourceRef" />`。

**状态文字（`sceneLabels.js`，前端约定，待后端确认码值）**

- `bank_state`：`unpaid` 未扣款（neutral）、`paid` 已扣款（green）、`refund_pending` 退款中（yellow）、`refunded` 已退款（green）。
- `provider_state` 按领域：`PROVIDER_STATES.food / shop / utility / travel = { <code>: { label, tone: 'green'|'info'|'yellow'|'neutral', pending?: true } }`，5 先放通用三项 `pending` 结果未定、`failed` 未成功、`cancelled` 已取消，其余由 6/7/8 补；查不到码值时显示后端原文。`pending:true` 的状态在详情页出「刷新」。
- 机构主体名 `PROVIDER_NAME`：food 餐厅、shop 商家、utility 水电公司、travel 出行。

- 影响：后端返回的卡片字段若和上面不同，以后端 PRD 字段为准改前端；6/7/8 若需要新的公共能力，先在共享笔记里提，不直接改 5 的文件。

## 出行场景现状

本节集中写出行（铁航差旅）的对话行为、班次数据、接口字段和前端展示，其他文档引用这里。后端依据 `apps/api/app/scenes/chat.py`、`apps/api/app/scenes/travel.py`、`apps/api/app/travel_schedule.py`、`apps/api/app/tools/travel.py`，前端依据视觉规范 `apps/web/design/req-0007-travel.md`（6.10 为条件框、4 班和全部行程页）。

### 对话入口

先按规则识别；规则认不出、原话里有出行线索时，再由主对话模型调用 `travel.plan_trip` 兜底。

| 说法 | 进入 |
| --- | --- |
| 含「出差」，或「比较高铁和飞机」「高铁和机票」一类比较说法 | 出差场景 |
| 「买」「订」「再来一张」后 30 字内出现高铁票、火车票、动车票、车票、飞机票、机票、航班，或不带「票」字的高铁、火车、动车，如「给我买高铁票」「帮我订明天从北京到杭州的高铁」 | 买票场景 |
| 「坐／乘／乘坐／搭／搭乘」加高铁、火车、动车、飞机、航班，再加「去／到／往」和地名，如「明天从南京坐高铁去北京」；或「飞去／飞往／直飞」加地名 | 买票场景 |

以下说法不进买票：

- 「买了」「买过」「订了」「订过」「退订」「订单」「订阅」，例如「请帮我订阅航班动态」走原有的订阅路由。
- 票种后面紧跟「夹」「本」「套」「包」「保险」「便宜吗」，例如「帮我买个机票夹」「帮我买高铁票保险」「后天买机票便宜吗」。
- 被否定的方式：「别／不要／不」加（再）订、买、来一张、坐、乘、搭和票种或方式，例如「别订机票」「不要飞机」「不坐高铁」。识别前先把这类片段去掉，所以「买高铁票，别订机票」只按高铁处理。
- 查票务订单：同时有「查／看／找／刚才／最近／上一笔」等查询词、「订单／原单」和票种或交通方式，例如「查一下我的机票订单」「查一下买机票的那笔订单」。这类说法不建行程、不出订单卡，也不开放出行工具，交给原有的非场景流程。

买票说法里同时有「出差」或「会场」时按出差场景处理。出行追问进行中时，卡片、余额、转账、额度、账单类、心愿罐、理财和订阅说法仍走各自路由，例如「查一下上个月的出差机票账单」出账单筛选说明。

**出发地。**「从 X 出发／去／到／前往」「X 出发飞往／去／到 Y」「X 到／去／飞往 Y」（X 为十城之一）都把 X 当出发地；说了出发地就用它，没说才默认上海。出发地不在十城内（如「拉萨出发飞往杭州」）时，追问出发地并附支持的城市清单。

**新建行程。**说「另一次」「另一个行程」「新行程」「再去」「另外」，或买票时说「再买／再订／另买／再来一张」，新建行程；上一份行程已经出票时，新的买票说法也新建行程，不改已出票的行程。其他情况在条件相同或说「改为／改成／调整」时沿用会话里的当前行程。

**大模型兜底。**规则没有进入出行时，若原话在去掉被否定的方式和票种周边商品后含出行线索（`chat.py` 的 `_TRAVEL_HINT`：坐车、飞（不含「飞书」）、机场、出行、回家／回老家、去趟、过去、怎么去、行程、航班、车次、高铁、火车、动车，以及前面不是「发／股／彩／投／钞／门」的「票」），本轮才向主对话模型提供 `travel.plan_trip`（`apps/api/app/tools/travel.py`），系统提示里也才列出这项能力。识别出提示注入的轮次不提供；出行工具只看本轮原话，历史里调用过也不会带到下一轮。模型调用未提供的出行工具时网关报错「本轮没有开放出行工具。」，不建行程。

- 参数：`from_place`、`destination`、`date`（YYYY-MM-DD 或「明天」「下周三」等原话）、`arrive_by`（24 小时制 HH:MM）、`budget_yuan`（整数元）、`mode`（rail、air 或 null），都可省略。
- 校验：日期解析不出、时间不是 HH:MM、预算不是正整数或超过上限、`mode` 不是 rail/air 的字段直接丢弃，当作缺项追问。
- 校验后进入和规则相同的出行流程：一律用买票场景的标签，不检查日历；出发地默认上海，`mode` 默认 null；只有模型给齐目的地、日期、最晚时间和预算时才会沿用当前行程。后续回答澄清卡时走规则路径，不再调模型。
- 每次调用在 audit 里记一条 `tool_call`，`tool` 为 `travel.plan_trip`，参数按 PII 规则脱敏。

### 交通方式 `mode`

- 先去掉被否定的方式，再看说法：含高铁、火车、动车、车票时为 `rail`；含飞机、机票、航班、飞去、飞往、直飞时为 `air`；两类都有或都没有时为 `null`。
- `mode` 存在行程约束 `constraints.mode`，取值 `"rail" | "air" | null`。D13 建行程可带；D14 PATCH 可改，顶层字段和 `constraints` 对象两种写法都接受，其他取值返回 422。没有该字段的旧行程按 `null` 读出。同一 `request_id` 改了 `mode` 再建行程返回 409 `REQUEST_CONFLICT`。
- 已有行程时说「高铁」「改成飞机」「换成坐高铁」只改当前行程的 `mode`。
- 对话回复首句随 `mode` 变化：`rail` 为「查看铁路班次」，`air` 为「查看航班」，`null` 为「比较铁路和航空」，后接「，票款与接驳估价分别列示。」

### 缺项追问

后端在澄清卡 `missing[]` 里按顺序列出剩余缺项，每项为 `{field, label, presets}`。聊天回复和澄清卡都只问第一项：回复写「请补充<label>，例如<第一个预设>。」（城市不支持时前面加城市说明）；澄清卡（`apps/web/src/components/cards/ClarifyCard.vue`）列这一项的预设按钮，最下面一行是占位为「输入<label>」的输入框和「发送」，选预设或发送自填内容都按原话发回对话。用户一句话可同时补多项，例如「明天，18点前到，预算1500」。

| `field` | 出差场景 `label` | 买票场景 `label` | `presets` |
| --- | --- | --- | --- |
| `from_place` | 出发地 | 出发地 | 从上海出发 |
| `destination` | 目的地 | 目的地 | 去杭州 |
| `date` | 出差日期 | 出行日期 | 下周三、明天、后天 |
| `arrive_by` | 到会场的最晚时间 | 最晚到达时间 | 14:00、14:30、15:00 |
| `budget` | 预算 | 预算 | 380 元、500 元、800 元 |

- 出发地默认上海，只在出发地不在十城内时追问。出发地或目的地不在十城内时，回复附「支持的城市为北京、上海、广州、深圳、杭州、南京、成都、武汉、西安、重庆。」；出发地与目的地相同时附「出发地和目的地须为不同城市。」加同一城市清单。
- 最晚时间取原话里第一个不紧跟「出发／走／发车／起飞」（中间可夹「从 X」或城市名）的时刻，所以「明天上午8点从上海出发去杭州」的 8 点不算最晚到达时间，会继续追问；「上午8点从上海出发去杭州，最晚14:00到」取 14:00。
- 新建出差行程而没有日期时先检查日历关联，日历关闭时出 `mcp_gap` 卡（`required:false`，手填「出差日期」）。买票场景和模型兜底不检查日历。

### 班次数据

`apps/api/app/travel_schedule.py` 用固定种子 20261129 生成 7 套一天的时刻模板。锚点 `ANCHOR_DATE` 取环境变量 `DEMO_DATE`，未设时为 2026-11-29；行程日期用模板号 =（行程日期 − 锚点）的天数 mod 7，重启或演示时钟快进都不改锚点。D15 和 MCP 目录的 `travel.search_board`、`travel.compare_modes` 共用这份数据。

| 城市 | 高铁站（接驳分钟、接驳费） | 机场（接驳分钟、接驳费） |
| --- | --- | --- |
| 北京 | 北京西站（30、¥15） | 北京首都国际机场（65、¥45） |
| 上海 | 上海虹桥站（35、¥18） | 上海虹桥国际机场（50、¥35） |
| 广州 | 广州南站（40、¥18） | 广州白云国际机场（70、¥48） |
| 深圳 | 深圳北站（30、¥12） | 深圳宝安国际机场（55、¥35） |
| 杭州 | 杭州东站（25、¥12） | 杭州萧山国际机场（60、¥45） |
| 南京 | 南京南站（30、¥12） | 南京禄口国际机场（60、¥38） |
| 成都 | 成都东站（30、¥12） | 成都双流国际机场（55、¥35） |
| 武汉 | 武汉站（35、¥15） | 武汉天河国际机场（60、¥40） |
| 西安 | 西安北站（35、¥14） | 西安咸阳国际机场（65、¥42） |
| 重庆 | 重庆西站（40、¥18） | 重庆江北国际机场（60、¥38） |

- 十城两两组成 90 个方向。每个方向每天 2～4 班高铁（二等座，车次 `G` 加四位数）和 2～4 班航班（经济舱，航司代码取 CA、MU、CZ、ZH、HU、3U、MF、FM）。接驳按到达城市的枢纽计。
- 时长和票价按两城中心的直线距离估算：高铁时长 max(25, 12 + 0.28×公里) 分钟，票价 max(39, 18 + 0.42×公里) 元；航班时长 55 + 公里÷13 分钟，票价 240 + 0.40×公里 元；再加种子决定的随机量（时长 0～9 分钟，高铁票价 0～20 元，航班票价 0～100 元）。发车时刻从 06:00 起分四段分布，最晚一班保证当天 23:00 前能到会场。
- 除上海→杭州外，每个方向每种方式的第一班 `variant` 为 `standard`，其余为 `scheduled.<班次号>`；上海→杭州的模板班次全部是 `scheduled.<班次号>`，`standard` 留给固定夹具的 G7301、MU5101。模板班次在发车前都是有票，发车后为已出发。
- 上海→杭州另有原来的 18 班固定夹具，和当天模板班次一起返回。高铁 G7301～G7309、航班 MU5101～MU5109，各 9 种 `variant`：standard、later、unreleased、standby、no_waitlist、presale、paid_standby、standby_timeout、pending_issue，用于复演 A14～A18。G7301 10:00 发车、13:00 到，¥338，接驳 25 分钟 ¥12；MU5101 11:00 起飞、13:10 到，¥320，接驳 60 分钟 ¥45；later 晚 20 分钟、贵 ¥20（G7302 ¥358、MU5102 ¥340）。杭州→上海没有固定夹具。

### 接口字段

- 行程约束 `constraints`：`from_place, destination, date, arrive_by, budget_fen, event_ref, mode`。
- D15 `GET /api/scene/trips/{trip_id}/options` 返回 `trip_id, version, trip_version, constraints, map_available, options[]`。`constraints.mode` 不为 `null` 时只返回该方式；查询参数 `mode` 在此基础上再筛；带 `ticket_ref` 列改签候选时用原票的方式。排序依次为 `standard` 在前、可选在前、发车早在前。
- `options[]`：`offer_ref, provider_ref, class_ref, class_label, mode, service_no, variant, depart_at, arrive_at, station_refs, base_fen, sale_state`（available、not_on_sale、sold_out、departed）`, sale_at?, wait_supported, deposit_fen, cancellation_loss_fen, eligible, reason, terms`；地图已连接时另有 `transfer_fen, transfer_minutes, door_arrival, estimated_total_fen, on_time`。
- `eligible`：地图已连接时，到会场不晚于截止、票价加接驳不超预算、未出发才为 true，`reason` 写「预计到会场时间超过截止」或「预计费用超出预算」；地图未连接时只比票价和预算，`reason` 写「地图未关联，到会场时间与接驳费未知」。
- 对话卡的 `options`（供「选第几个」用）只含 `standard` 和 `scheduled.*` 班次，不含固定夹具里的其他变体。

### 前端展示

一份行程一张行程卡，含条件、高铁和航班、关注与意向、已购车票四段（视觉规范 `apps/web/design/req-0007-travel.md`）。

条件框、4 班和全部行程页：设计已确认（设计稿画布「验收修订 · 行程卡收起与全部行程」13～15 号画板），已实现，代码为 `TripOptions.vue`、`TripOptionRow.vue`、`TripAllSheet.vue`，规格以视觉规范 6.10 和 `TripAllSheet.vue` 为准：

- 条件框分两行：第一行左边「出行条件」（有来源时写「出行条件 · 日期和会场来自日历」），右边「改条件」，`trip_draft` 没有「改条件」；第二行是日期、到会场、预算三格。行程不保存出差还是买票，第三格统一写「到会场」。
- 每班的指标行分票价、接驳、到会场三格，宽度比 .85 : 1.3 : .85，接驳格写「¥12 · 25 分钟」。
- 行程卡最多显示 4 班：先可选、后不可选，同组按到会场时间，地图不可用时按到站时间，取前 4 班。超过 4 班时段标题写「高铁和航班 · 前 4 班」，只有一种方式时写「高铁 · 前 4 班」或「航班 · 前 4 班」，底部显示「查看全部 N 个行程 ›」，N 为 D15 返回的候选总数；4 班及以下不写「· 前 4 班」，也不显示按钮。
- 「全部行程」是全屏页。顶部返回按钮回到对话，标题「全部行程 · 出发地 → 目的地」，下一行写日期、到会场截止和预算。控制区：
  - 方式分段「全部 / 高铁 / 航班」，各带班次数。每次打开按 D17 的 `constraints.mode` 选段（D17 没有 `mode` 字段时才用对话卡 `scene_data.constraints.mode`）：`rail` 选高铁，`air` 选航班，`null` 选全部，所选段没有班次时选全部。数量为 0 的段禁用；用户只要一种方式时 D15 只返回这一种，另一段就是 0。
  - 筛选「按时到会场 / 有票 / 上午出发 / 下午出发」，可多选。按时到会场看 D15 的 `on_time` 是否为 true，不管预算，没有到会场估计的不算；有票只看 `sale_state === 'available'`，未开售、售罄、已出发都不算；上午出发指早于 12:00 出发，下午出发指 12:00 及以后，上午下午同时选等于都要。
  - 列表头写「符合条件 N 班」，右侧排序「到会场最早（默认）/ 总价最低 / 出发最早」。到会场最早严格按 `door_arrival` 排，不先排可选的，地图不可用时按到站时间；总价最低按 `estimated_total_fen`（票价加接驳）排，地图不可用时按票价。
- 筛选和排序只在前端对 D15 已返回的候选做，不重新请求后端；用「改条件」改了约束才重新比较。列表每班与卡片同一组件，点一班关掉全部行程页，打开选票弹层。每次打开页面，筛选和排序回到默认。
- 筛选后没有结果时显示空态：「没有符合这些条件的行程」、一句原因和「清除筛选」按钮。选了「按时到会场」且去掉这一项后剩下的班次都赶不上时，原因写「<上午出发的／下午出发的><高铁／航班／班次>都赶不上 <截止> 到会场。」，其他情况写「换个条件试试。」。「清除筛选」只清筛选标签，不改方式分段。

### 后端规格待补

`vnext-cross-scene-services-weigaoyu` 的 design.md 和 spec.md、PRD 快照的 D13、D14 都没有写以下内容，代码已实现，待卫高钰在其变更里补：`constraints.mode` 字段及 D14 修改、D15 按 `mode` 过滤、买票说法识别和买票场景的追问标签、模型兜底工具 `travel.plan_trip`、十城七天滚动班次。

## 前后端交付与接口索引

| 工作范围 | 接口编号 | 后端任务（卫高钰变更） | 前端子任务（本变更） | 主验收 |
| --- | --- | --- | --- | --- |
| 六项关联、会话与依赖 | H01、H02、H03、H04、H10、H15、H16、D01、L01、L02、L11 | 1.1、1.2、1.6 | 5.1、5.2、5.6 | A01、A02、A03、A20 |
| 资金、授权、披露与原单 | H05、H06、H07、H08、H09、H11、H12、H13、H14、L08、L09、L10 | 1.3–1.6 | 5.3–5.6 | A04、A05、A19 |
| 外卖、商城与原单售后 | D02、D03、D04、D05、D21、L03、L04 | 2.1–2.4 | 6.1–6.4 | A06、A07、A08、A09 |
| 户号、账期、表计与规则 | D06、D07、D08、D09、D10、D11、D12、L05 | 3.1–3.4 | 7.1–7.4 | A10、A11、A12、A13 |
| 铁航行程、预订与售后 | D13、D14、D15、D16、D17、D18、D19、D20、L06、L07 | 4.1–4.5 | 8.1–8.5 | A14、A15、A16、A17、A18 |

后端任务编号指 `vnext-cross-scene-services-weigaoyu` 的 tasks.md，前端子任务编号指本变更的 tasks.md。H06 各类 operation 的输入及用途见 PRD「提议操作字典」。L 接口只由后端调用；表中前端子任务对应其可观察结果。共用错误、验证和按原单查单也适用于四个业务包。前端第 5 包可按接口契约与后端第 1 包并行开发；前端第 6、7、8 包分别与后端第 2、3、4 包联调。

## Risks / Trade-offs

- 报价恰好过期或刚解除关联时，应以受控执行前的复核结果为准；界面回候选或设置。已扣款但机构未回执时仍保留银行侧已完成事实。
- 两个窗口同时点击或重复快进时，以唯一业务引用、版本与已处理金额判定是否有剩余可执行动作。访问另一账户的原单按不可见处理。
- 每条验收的操作与预期见 [spec.md](specs/cross-scene-services/spec.md)。后端测试需断言金额、单数和状态；浏览器联调需从正常入口选择并记录确认卡和原单。预计值、受理和终态分别取证。

## Migration Plan

1. 在现有演示库增量增加关联配置、资料许可、业务报价与订单引用、规则和行程意向记录；先补空缺并读取历史账号，保留原订单、旧计划和详情查询。
2. 用同一组固定种子联调服务与页面。后端按项目测试入口运行 `make test`；前端在 `apps/web` 构建并运行实际后端的 Playwright 场景。显式重置和快进限于现有演示环境。
3. 若新场景回退，停止新增办理和到期扫描，保留已扣、退款中和待履约原单的查询／对账；用生日备礼、发薪存罐与原商城办理验证既有入口。
