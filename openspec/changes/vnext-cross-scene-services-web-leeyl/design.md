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
| 出差 | 日历或手填日期与截止；出行返回班次、站点、票价、余位；地图返回接驳成本 | D15 比较门到门时刻；D16 按用户选择办理意向或实名购票；D20 按原票核退改条款 | 同一 trip_id 可查看关注、预留、出票与退改；单买高铁仅扣 ¥338 |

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
