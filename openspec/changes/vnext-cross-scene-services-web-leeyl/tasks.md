# REQ-0007 前端开发任务

[PRD 快照](../../../docs/prd/2026-11-28-vnext-REQ-0007.md) · [接口分工与联调顺序](design.md) · [20 条验收用例](specs/cross-scene-services/spec.md)

本变更只含前端 4 个工作包、19 个子任务，由卫高钰生成的 `vnext-cross-scene-services-weigaoyu` 拆出。主任务编号沿用原变更的 5～8，与面板上的前端任务一一对应。后端 1～4 号工作包（MCP 关联底座、外卖网购、水电、铁航）留在卫高钰的变更里，面板外部键为 `openspec:vnext-cross-scene-services-weigaoyu#1`～`#4`。

第 5 项可按接口契约先做，真实后端联调需等后端第 1 项。第 6、7、8 项分别与后端第 2、3、4 项联调，面板上已把对应后端任务登记为前置。工时为规划估算，子任务括号中的 A 编号对应验收规格。

## 5. 前端 · 设置子页与银行办理卡片 〔前端｜16h〕

- [x] 5.1 在 App.vue 设置面板「账号」后新增「MCP 连接」页签，按设计规范 `apps/web/design/req-0007-mcp-settings.md` 展示三组九项服务（行程、生活、通讯）均为已连接、汇总「已连接 9/9」和「比赛模拟」；点任一行进入页签内详情子页，展示提供的数据、言行怎样使用和用在哪些业务；「断开连接」只弹「由于模拟需要，暂不支持断开」，不请求接口、不改状态，界面不调用 H04。〔A01〕
  - 已完成 2026-11-28（提交 b0a59b6，分支 `design/req07-mcp-settings`）：`npx vite build` 通过；Playwright `mcp-settings`、`account`、`back` 共 17 例通过（含断开只弹提示、零接口请求、口令门禁不变）；Codex 审查无 P1。
- [x] 5.2 为四场景接入会话 H01、H02 与计划同步 H10；必需模块关闭定位到相应设置行，返回后重取；日历可手填，地图缺失收起接驳结论。〔A02、A03〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-5-common-2cddb0`，设计稿 `apps/web/design/req-0007-scene-common.md` 已确认）：`npx vite build` 通过；Playwright `scene-common` 39 例 + `payment` 5 例通过（含到期时间按 `expires_in_s` 换算本机时刻的 2 例）（全部 route mock，假数据已按 `origin/codex/req0007-backend` 真实格式对齐）；Codex 三轮审查，P1 均已修复。本包交付公共层：`mcp_gap` 卡（必需模块关闭→打开设置并定位到该行，关闭设置后带 retry 的自动重查）、日历关闭手填框、`<McpGapNote module="map">` 收起接驳结论、`inject('scene')` 跳转；各场景内 H01/H02/H10 接线由 6/7/8 号包完成。真实后端缺口：对话里模块关闭出 `notice` 卡不出 `mcp_gap`、没有 `manual_time` 处理（已报主会话）。
- [x] 5.3 用 H13、H14 单列资料用途、接收方与可拒绝的字段；用 H05 展示可选卡／罐及不可用原因，换来源废弃旧提议。〔A04、A05〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-5-common-2cddb0`，设计稿 `apps/web/design/req-0007-scene-common.md` 已确认）：`npx vite build` 通过；Playwright `scene-common` 39 例 + `payment` 5 例通过（含到期时间按 `expires_in_s` 换算本机时刻的 2 例）（全部 route mock，假数据已按 `origin/codex/req0007-backend` 真实格式对齐）；Codex 三轮审查，P1 均已修复。`disclosure` 卡和 `<DisclosurePanel>`（用途、接收方、本人档案选择；同意/不分享都调 H14，H13 失败时不可提交，无已核验档案时本地按不分享结束）；`scene_checkout` 卡内 `<FundingPicker>` 展示卡／罐及不可用原因，换来源先作废旧卡并调 H09，有未决提议时不改选。真实后端 H14 只接受单一必需字段。
- [x] 5.4 连接 H06、H07、H08、H09 与现有 ConfirmCard、AuthCard、ReceiptCard；黄级一次确认、一个因子，扫脸前可切换手输支付密码，红级呈现服务端要求。〔A04〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-5-common-2cddb0`，设计稿 `apps/web/design/req-0007-scene-common.md` 已确认）：`npx vite build` 通过；Playwright `scene-common` 39 例 + `payment` 5 例通过（含到期时间按 `expires_in_s` 换算本机时刻的 2 例）（全部 route mock，假数据已按 `origin/codex/req0007-backend` 真实格式对齐）；Codex 三轮审查，P1 均已修复。H06 生成确认卡（request_id 网络重试复用、换来源换新）接现有 ConfirmCard/AuthCard/ReceiptCard；黄级一次确认加人脸（可切支付密码）、红级按服务端两个因子显示；H09 失败按状态分为可重试与锁定；锁屏中断后结果只投递一次。
- [x] 5.5 用 H11、H12 提供订单列表及详情，区分银行和机构状态，断线后按原单恢复；设置断开后的已付回执可读。〔A03、A19〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-5-common-2cddb0`，设计稿 `apps/web/design/req-0007-scene-common.md` 已确认）：`npx vite build` 通过；Playwright `scene-common` 39 例 + `payment` 5 例通过（含到期时间按 `expires_in_s` 换算本机时刻的 2 例）（全部 route mock，假数据已按 `origin/codex/req0007-backend` 真实格式对齐）；Codex 三轮审查，P1 均已修复。顶栏「订单」弹层：五枚分类胶囊、H11 分页与加载更多重试、H12 详情区分银行与机构状态、stale 时写「状态停在…」、刷新只调 H12 并回写列表；回执「查看原单」「查询原单」按原单查（真实后端回执暂无 `order_id`，场景回执从 rows「订单号」兜底）。
- [ ] 5.6 在演示账号按完整新手路径和恢复路径做浏览器验收，记录设置页九项已连接、详情子页和「断开连接」只提示不改状态；A02、A03 先经后端 H04 关闭单项，再在浏览器核对受影响步骤的提示与回执；另记录拒绝共享、取消核身、重复点击、生日备礼与工资提醒的卡片与账本结果。〔A01、A02、A03、A04、A05、A19、A20〕
  - （未执行：待实现后在固定种子上验收并记录结果）

## 6. 前端 · 午餐选购与普通网购 〔前端｜10h｜前置 5〕

- [x] 6.1 接 D01、D02、D03；展示推导或手填的截止时间、预算、各餐品含费价和最晚到达。允许换餐／规格／份数；超时、售罄、涨价回到候选。〔A03、A06、A07〕
  - 已完成 2026-11-28（未提交，worktree `req07-fe-6-food-shop`）：设计规范 `apps/web/design/req-0007-food-shop.md`（用户已确认），画布 https://claude.ai/artifact/CHW9KArAe3XFiJuftvhoNx 。`FoodSceneCard` 接 D01–D03：日历推导或手填截止、¥40 预算、三组报价 ¥36/12:26、¥32/12:29 可选，¥32/12:35 列为超时；规格、份数可改；D03 返回 409 售罄时回到候选并重新查询，零提议。付款推 5 号包约定的 `scene_checkout`，本分支用临时替身。`npx vite build` 通过；Playwright `food-shop.spec.js` 13/13 通过（route mock，含 A05、A06、A07）。Codex 审查的 P1、P2 已修。
- [x] 6.2 接 D04、D05；展示 S303/S301 候选、尺码和配送，返回换款后确认卡与收据读取最新 SKU。只在提交配送资料时请求地址许可。〔A05、A08、A09〕
  - 已完成 2026-11-28（未提交）：`ShopSceneCard` 接 D04、D05：S303 ¥269、S301 ¥329，尺码售罄不可选；浏览和选尺码不请求地址许可，核价时才弹分享收货地址；换一款后商户不同要重新许可，新付款卡和确认卡 ¥329、ref 为新报价，旧确认卡按 `void_action_ids` 作废；D05 返回 409 售罄时该尺码变售罄，零提议。Playwright 用例覆盖 A08、A09 和网购拒绝分享。
- [x] 6.3 接 D21 与原单查单，分别展示外卖制作配送、商城发货与取消／退货估算；提交后区分已受理与已退款。〔A07、A09〕
  - 已完成 2026-11-28（未提交）：`LifeOrderCard`（卡型 `life_order`）接 H12 原单和 D21：外卖进度为已接单、制作中、配送中、已送达，商城进度为已受理、待发货、已发货、已签收；取消或退货先估算，不可取消只显示说明，估算过期不推付款卡；提交推 `food.cancel` / `shop.return`，不传付款来源；「退款处理中」和「已退款」分开写，没有 refund_fen 时不显示金额；状态过时和 404 有说明。Playwright 用例覆盖以上状态。
- [ ] 6.4 用浏览器从自然语言入口分别完成点餐和买鞋；录下超时餐不可选、只浏览零扣款、换款后金额正确、旧报价不可付及原路退款。〔A06、A07、A08、A09〕
  - （未执行：待实现后在固定种子上验收并记录结果）

## 7. 前端 · 家庭水电与提醒管理 〔前端｜10h｜前置 5〕

- [x] 7.1 接 D06、D07，列本人水电户、账期与逐笔金额；选 E11 只办理电费，改版提示新金额，已有代扣显示机构状态。〔A10、A11〕
  - 已完成 2026-11-28（未提交，分支 `claude/req07-fe-7-utility-a2eb91`）：设计规范 `apps/web/design/req-0007-utility.md`，画布 https://claude.ai/artifact/EgzCPSoGRkLaZBqBPVNtSL；`npx vite build` 通过；Playwright `utility`、`mcp-settings`、`account`、`back` 共 29 例通过（`account` a 在机器高负载下超时一次，单独重跑通过）；Codex 审查 15 条，修 14 条，1 条（两张水电卡对同一报价各推一张付款卡）交后端按报价去重。付款推 5 号公共层 `scene_checkout`，查原单和去设置用 `inject('scene')`，5 号包合并前这三处为占位。本项用例 a、a2、b、c、c2（D06/D07、只办所选、更正 ¥85→¥92、已销账与原代扣不可付）。
- [x] 7.2 接 D08、D09，展示表号、采集时间、面额、预计余额与实际读数；受理中保留原单，错表或硬限说明原因。〔A12〕
  - 已完成 2026-11-28（未提交，分支 `claude/req07-fe-7-utility-a2eb91`）：设计规范 `apps/web/design/req-0007-utility.md`，画布 https://claude.ai/artifact/EgzCPSoGRkLaZBqBPVNtSL；`npx vite build` 通过；Playwright `utility`、`mcp-settings`、`account`、`back` 共 29 例通过（`account` a 在机器高负载下超时一次，单独重跑通过）；Codex 审查 15 条，修 14 条，1 条（两张水电卡对同一报价各推一张付款卡）交后端按报价去重。付款推 5 号公共层 `scene_checkout`，查原单和去设置用 `inject('scene')`，5 号包合并前这三处为占位。本项用例 d、d2、e（D08/D09、预计 ¥66、受理中保留原单、错表与超上限停止、到账后实际读数）。
- [x] 7.3 接 D10、D11、D12，提供定时查账、低余额提醒及修改／暂停／恢复；关联关闭时引导去设置，并保留历史回执。〔A13〕
  - 已完成 2026-11-28（未提交，分支 `claude/req07-fe-7-utility-a2eb91`）：设计规范 `apps/web/design/req-0007-utility.md`，画布 https://claude.ai/artifact/EgzCPSoGRkLaZBqBPVNtSL；`npx vite build` 通过；Playwright `utility`、`mcp-settings`、`account`、`back` 共 29 例通过（`account` a 在机器高负载下超时一次，单独重跑通过）；Codex 审查 15 条，修 14 条，1 条（两张水电卡对同一报价各推一张付款卡）交后端按报价去重。付款推 5 号公共层 `scene_checkout`，查原单和去设置用 `inject('scene')`，5 号包合并前这三处为占位。本项用例 f、f2、h、g（D10–D12 暂停／恢复／修改、版本冲突、只设提醒不扣款、公共支付断开引导去设置）。
- [ ] 7.4 人工复演两期查账以及低余额充值，核对 ¥85→¥92 重新确认、¥16＋¥50 的预计值与到账后实际值，保留用例和订单证据。〔A10、A11、A12、A13〕
  - （未执行：待实现后在固定种子上验收并记录结果）

## 8. 前端 · 差旅行程、候补预售与退改签 〔前端｜16h｜前置 5〕

- [x] 8.1 接 D13、D14、D15、D17，展示铁航票价、接驳、门到门时间及预算约束；用户改截止后重比，地图关闭时展示可得指标。〔A03、A14〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-8-travel-e838eb`）：Playwright `travel` 中「比较铁航」8 例（clarify 卡转行程卡、草稿 D13、改截止 D14 带 ISO 与 expected_version、版本冲突、地图未连接、出行未连接）；字段按真实后端 `origin/codex/req0007-backend`（D13–D20、H12–H14）对齐，route mock 用真实格式；`npx vite build` 通过；增量 `travel` 56 例 + `mcp-settings` 4 例 + `payment` 5 例共 65 例通过；Codex 审查五轮，第五轮无 P1（余 P2 记入共享笔记待跟进）；后端缺口（D17 意向不带席别、D15 不能按原票列改签候选等）已汇报。
- [x] 8.2 接 D16、D18、D19，区分开售／余位提醒、机构候补、免费预留、含风险的预售。支持分别撤回提醒或机构意向；兑现后展示新报价，过期释放。〔A15、A16〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-8-travel-e838eb`）：「开售提醒、候补与预售」7 例（D18 on_sale／availability、D19 撤回提醒、机构候补、免费预留、预售订金、撤回意向与补尾款走 D16 withdraw／balance）；字段按真实后端 `origin/codex/req0007-backend`（D13–D20、H12–H14）对齐，route mock 用真实格式；`npx vite build` 通过；增量 `travel` 56 例 + `mcp-settings` 4 例 + `payment` 5 例共 65 例通过；Codex 审查五轮，第五轮无 P1（余 P2 记入共享笔记待跟进）；后端缺口（D17 意向不带席别、D15 不能按原票列改签候选等）已汇报。
- [x] 8.3 接实名、出票、订金与尾款确认；显示乘客、班次／席舱、已付与本次应付，票号未回时链接原单，另一笔有款意向保留独立入口。〔A05、A16、A17〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-8-travel-e838eb`）：「实名购票与出票」5 例（H14 拒绝与同意、D16 buy 不带 request_id、checkout 只扣票价 ¥338、票号未回查看原单 H12、另一笔订金单独入口）；字段按真实后端 `origin/codex/req0007-backend`（D13–D20、H12–H14）对齐，route mock 用真实格式；`npx vite build` 通过；增量 `travel` 56 例 + `mcp-settings` 4 例 + `payment` 5 例共 65 例通过；Codex 审查五轮，第五轮无 P1（余 P2 记入共享笔记待跟进）；后端缺口（D17 意向不带席别、D15 不能按原票列改签候选等）已汇报。
- [x] 8.4 接 D20 从原票展示保留、退票、改签的净额与费用；实际成功后更新行程，分别显示退款申请及到账。〔A18〕
  - 已完成 2026-11-28（分支 `claude/req07-fe-8-travel-e838eb`）：「原票售后」5 例（D20 退票 ¥18／¥320、改签需补 ¥30、超窗只留保留原票、改签与退票后两行显示、退款经 H12 对账到账）；字段按真实后端 `origin/codex/req0007-backend`（D13–D20、H12–H14）对齐，route mock 用真实格式；`npx vite build` 通过；增量 `travel` 56 例 + `mcp-settings` 4 例 + `payment` 5 例共 65 例通过；Codex 审查五轮，第五轮无 P1（余 P2 记入共享笔记待跟进）；后端缺口（D17 意向不带席别、D15 不能按原票列改签候选等）已汇报。
- [ ] 8.5 人工从同一初始种子分别复演铁路和航空；对照 ¥338 票款、¥30 改签补差和 ¥320 预计退款，并留存未出票、超窗及重复点击路径的状态证据。〔A14、A15、A16、A17、A18、A19〕
  - （未执行：待实现后在固定种子上验收并记录结果）
