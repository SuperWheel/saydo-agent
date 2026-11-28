# REQ-0007 家庭水电 设计规范

> 状态：2026-11-28 用户确认设计稿（「确认，开始实现」），§14 三条按推荐执行。实现时按 5 号公共层已确认的契约（变更 design.md「决定 5」）对接付款、订单和设置跳转，相应改动见 §6.1、§6.7、§6.8、§13。
> 对应变更：`openspec/changes/vnext-cross-scene-services-web-leeyl` 主任务 7.1–7.3（验收 A10–A13）。
> 设计稿画布：https://claude.ai/artifact/EgzCPSoGRkLaZBqBPVNtSL
> 视觉基准：言行 SayDo 设计系统（https://claude.ai/artifact/X9znpt11udu5wXZErxDpbN），token 全部取自 `apps/web/src/theme.css`，卡头用方案 C，弹层沿用 `.sheet-frame`。
> 接口依据：PRD 快照 `docs/prd/2026-11-28-vnext-REQ-0007.md` 的 D06–D12、H06、H11、H12 与共用错误结构。后端 D 接口未实现，本稿字段全部按契约，示例数值取自 PRD（W11 ¥42、E11 ¥85→¥92、M06 ¥16、阈值 ¥20、面额 ¥30/¥50、预计 ¥66）；PRD 没给的值加方括号，如 `[供电公司]`、`[12-20]`。

## 1. 原则

- 一张卡办完家里的水电：后付账单、预付电表、定时规则三块放在同一张「家庭水电」卡里，从上到下就是办理顺序。
- 每笔账单单独勾选、单独确认。没勾的账单原样留在本期待缴，卡上写明这一点。
- 银行侧和机构侧分开写：「银行已扣」和「机构已销账／已到账」是两行，任何时候都不合成一个「已完成」。
- 预计值和实际值分开写：充值报价只写「预计充值后余额」，机构到账后重新读表才写「实际读数」。
- 规则只查账和提醒，不扣款。规则区和规则弹层顶部都写这一句。

## 2. 色卡

只用设计系统已有 token，不新增：

| 用途 | token |
| --- | --- |
| 卡头（场景卡，同购物、计划） | `brand-soft` #fcebee 底、`brand-strong` #a30d25 字 |
| 卡片 | `surface` #ffffff，`shadow-card` |
| 账单行、规则行（卡内可点项） | `surface` 底 + 1px `line` #e6e9ef 描边，选中时 1px `brand` 描边 + `brand-soft` 底 |
| 报价框、原单信息框 | `surface-2` #f5f6f9 |
| 待缴、低于提醒值、受理中、已有代扣 | `sd-badge yellow`（`yellow-tint` 底、`yellow-ink` 字） |
| 已销账、已到账、生效中 | `sd-badge green`（`green-soft` 底、`green-ink` 字） |
| 已暂停、未出账 | `sd-badge neutral`（`surface-2` 底、`muted` 字） |
| 账单更正、断开连接提示 | `sd-callout yellow` |
| 充值被机构拒绝（错表、超上限、挂失） | `sd-callout red` |
| 金额 | `ink`，tabular-nums；被更正的旧金额 `faint` 加删除线 |

## 3. 文字

| 用途 | 档位 | 字重 | 颜色 |
| --- | --- | --- | --- |
| 卡头「家庭水电」 | title-card 15/22 | 600 | brand-strong |
| 区块标题「本期账单 · 2026-11」 | body-sm 13/20 | 600 | muted |
| 账单行主行「电费 · 户号 E11」 | body 14/21 | 600 | ink |
| 账单行金额 | body 14/21 → 15/22 | 600 | ink，tabular-nums |
| 账单行副行（机构 · 截止 · 状态） | caption 12/18 | 400 | muted |
| 电表余额 | money-md 20/26 | 700 | ink |
| 合计「已选 1 笔，合计 ¥85.00」 | body 14/21 | 400 / 金额 600 | ink |
| 弹层标题 | title-sheet 17/24 | 600 | ink |
| 说明、出处 `.meta` | caption 12/18 | 400 | muted |

## 4. 间距

卡片内边距 16（沿用 `.card`）。区块之间 16，区块标题与内容间 8。账单行内边距 12，行与行间 8。行内左侧勾选框 20，与文字间 10。按钮行上 12。

## 5. 圆角、阴影、边框

卡片 `radius-lg` 16 + `shadow-card`、无描边（设计系统规定）。卡内可点项（账单行、规则行、电表行）`radius-md` 12 + 1px `line` 描边，和 `sd-item`（购物候选）同一外形。报价框、说明框、按钮 `radius-sm` 8。面额胶囊 `radius-pill`。弹层顶部圆角 16。

## 6. 组件规格

### 6.1 家庭水电卡（`utility_home`，7.1 + 7.2 + 7.3 入口）

由聊天回复带出（H02 返回 `cards: [{type: 'utility_home', ...}]`，见 §13 对接点）。卡片挂载后自己调 D06 → 每个后付户调 D07、每块表调 D08 → D10，结果在卡内渲染。

1. 卡头：`.card.utility`（加进 §5 品牌浅红那组），标题「家庭水电」，右侧徽章「公共支付」。
2. 区块一「本期账单 · 2026-11」，标题行右侧 `‹ ›` 切换账期（caption muted，点击区 32×32）。账期默认取卡片 `card.period`，没有时取 D07 返回里最新的期。
   - 每笔账单一行（`radius-md` 12、1px `line` 描边、内边距 12）：左 20 勾选框；主行「电费 · 户号 E11」，右侧金额「¥85.00」；副行「[供电公司] · 截止 [12-20] · 待缴」。
   - 只有 `status = unpaid` 且 `auto_debit_state` 不在受理中的账单可勾选。
   - 勾选后行变 1px `brand` 描边 + `brand-soft` 底。
   - 列表下方合计行：左「已选 1 笔，合计 ¥85.00」，右主按钮「缴所选 1 笔」（`sd-btn primary`，高 38，宽随文字，最小 120）。一笔都没选时按钮禁用。
   - 合计行下 caption：每笔账单单独确认；没选的账单留在本期待缴。
   - 点「缴所选 N 笔」：每笔推一张公共层的 `scene_checkout` 卡进聊天（`emit('outcome', { cards: [...] })`，字段 `{operation:'utility.pay', ref:bill_ref, ref_version:version, title:'缴纳电费', amount_fen:due_fen, expires_at:due_at, rows}`）。付款来源（H05）、生成确认卡（H06）、确认 → 核身 → 回执都由公共卡和现有 ConfirmCard / AuthCard / ReceiptCard 完成，本卡不调 H05/H06。已推出付款卡的账单取消勾选、不可再勾，副行末尾 `sd-badge neutral`「待确认」；重新查询后以 D07 状态为准。
3. 区块二「预付电表」：一行电表（同账单行外形，不带勾选框）。
   - 主行「电表 · 表号 M06」，右侧余额 `money-md`「¥16.00」。
   - 副行「户号 [E11] · 采集于 [11-28 08:00]」，余额低于规则阈值时副行后接 `sd-badge yellow`「低于提醒值 ¥20」。
   - 行右下角次要按钮「充值」（`sd-btn soft`，高 32），点开充值弹层（§6.3）。
4. 区块三「定时查账与提醒」：每条规则一行纯文字摘要（不加描边）：「每月 5 日查账 · 水费、电费」+ 状态徽章；「电表 M06 余额低于 ¥20 时提醒」+ 状态徽章。右上「管理 ›」（brand 文字链）打开规则弹层（§6.5）。没有规则时一行「还没有设置」+「去设置 ›」。
5. 底部：左「已办记录 ›」（brand 文字链，调公共层 `inject('scene').openOrders({domain:'utility'})`，见 §6.7）；`.meta`「数据来源：公共支付（比赛模拟）· 金额由机构返回，非 AI 生成」。

### 6.2 账单行的状态（A10、A11）

| D07 返回 | 行的样子 | 可勾选 |
| --- | --- | --- |
| `status=unpaid` | 副行末尾「待缴」 | 是 |
| `status=paid`（已销账） | 金额 `muted`；副行末尾 `sd-badge green`「已销账」；整行 `surface-2` 底 | 否 |
| `auto_debit_state=pending`（机构原代扣受理中） | 副行末尾 `sd-badge yellow`「已有代扣 · 机构受理中」；行下 caption「这笔由 [供电公司] 按原代扣协议扣款，言行不再发起付款。」+ 文字链「查原单」（`openOrders({domain:'utility'})`） | 否 |
| `auto_debit_state=settled` | 同已销账，徽章写「代扣已销账」 | 否 |
| 版本更正（重读 D07 时同一 `bill_ref` 的 version 比卡片上次看到的大；公共付款卡遇到 409 `version_conflict` 由公共层处理） | 金额改为新值，旧值 `faint` 删除线放在左侧：「~~¥85.00~~ ¥92.00」；行上方 `sd-callout yellow`「电费账单已更正为 ¥92.00，原 ¥85.00 的确认卡已作废，请按新金额重新确认。」；行自动取消勾选、去掉「待确认」 | 是 |
| 当期没有账单 | 区块内一行 caption「2026-12 的账单还没出。机构出账后，每月 5 日查账时会提醒你。」 | — |

整块加载中：两行骨架（行高 64，`surface-2` 底块）。读失败：`sd-callout red`「账单读取失败」+ 右侧文字链「重试」。

### 6.3 电表充值弹层（7.2，A12）

底部弹层，高随内容（最高 80%），结构 `.sheet-frame > .sheet-head + .sheet-body`。

1. 标题「电表充值」，右上关闭。
2. 信息行（`.row`）：表号 M06、户号 [E11]、当前余额 ¥16.00、采集时间 [11-28 08:00]。数据来自 D08。
3. 「选择面额」：D08 `denoms_fen` 生成胶囊，高 36、左右 16、`radius-pill`，未选 `surface-2` 底 `ink` 字，选中 `brand` 底白字。只列机构允许的面额，不提供自定义金额。
4. 选中后调 D09，报价框（`surface-2`、`radius-sm`、内边距 12）：
   - 充值金额 ¥50.00
   - 预计充值后余额 ¥66.00
   - 储值上限 [¥500.00]
   - 报价有效至 [14:32]
   - 框下 caption：预计值。机构到账后会重新读表，以实际读数为准。
5. 底部主按钮整宽 44「去确认 ¥50.00」：推一张 `scene_checkout` 卡进聊天（`{operation:'utility.topup', ref:quote_ref, ref_version:version, title:'电表充值', amount_fen:total_fen, fees_fen, expires_at, rows}`），弹层关闭。按钮点击后立即禁用，同一报价只推一次。
6. 报价过期（本地按 `expires_at` 判断，或 D09 返回 409 `quote_changed`）：报价框上方 `sd-callout yellow`「报价已过期，已按当前余额重新报价。」，自动重调 D09。

### 6.4 充值的停止原因和后续状态（A12）

D09 返回 422 时，报价框换成 `sd-callout red`，主按钮隐藏，只留「关闭」：

| `detail.code`（按契约，待后端确认） | 文案 |
| --- | --- |
| 表户映射不符 | 表号 M06 和户号 [E11] 对不上，充值已停止。请核对户号后重新查询。 |
| 超储值上限 | 充值 ¥50.00 后余额会超过储值上限 [¥500.00]，充值已停止。可以选更小的面额。 |
| 表计挂失／停用 | 这块电表已挂失或停用，暂不能充值。 |
| 其他 422 | 显示后端 `message` 原文 |

已付款后的电表行（卡片区块二）按 D08 `status` 变化（D08 不带原单号，原单统一到公共订单弹层查）：

| D08 `status` | 电表行 |
| --- | --- |
| `topup_pending`（银行已扣、机构受理中） | 余额仍显示上次读数，副行改为「充值 · 银行已扣 · 机构受理中」+ `sd-badge yellow`「待到账」，下面 caption「余额仍是上次读数，到账后重新读表。」；「充值」按钮换成「查原单」（`openOrders({domain:'utility'})`）和「刷新」（重调 D08） |
| `topup_unknown`（机构未回执） | 副行「充值 · 银行已扣 · 机构结果待确认」，caption「请按原单查询，查询期间不要重复充值。」，不推断成功；「查原单」「刷新」 |
| 从 `topup_pending` / `topup_unknown` 刷新成 `normal` | 余额更新为新读数；副行「实际读数 · 采集于 [read_at]」+ `sd-badge green`「已到账」 |
| `lost`（挂失／停用） | 副行末尾 `sd-badge neutral`「已停用」，不出「充值」按钮 |

受理中和待确认时不允许再次充值，「充值」按钮不出现。

### 6.5 定时查账与提醒弹层（7.3，A13）

1. 标题「定时查账与提醒」。
2. 顶部 `sd-callout plain`：规则只负责查账和提醒，不会自动扣款。每笔缴费和充值仍要你确认。
3. 规则行（`radius-md`、1px `line`、内边距 12）：
   - 主行「每月 5 日查账」+ 右侧徽章（`active` 绿「生效中」/ `paused` 灰「已暂停」）。
   - 副行「水费 W11、电费 E11 · 下次 [12-05 09:00]」；暂停时副行「已暂停 · 恢复后按当期账单重新查询」。
   - 低余额规则主行「电表 M06 余额低于 ¥20 时提醒」，副行「每天 [08:00] 检查 · 下次 [11-29 08:00]」。
   - 行底部右对齐两个小按钮（高 32）：「修改」（默认按钮）、「暂停」或「恢复」（默认按钮）。
4. 两种规则各缺哪种，底部就出哪个按钮：「设置定时查账」「设置低余额提醒」（`sd-btn` 默认，整宽 44）。
5. 暂停／恢复：调 D12（`expected_version`、`state`），成功后行内更新，Toast「已暂停，以后不会再查账」/「已恢复，下次 [12-05 09:00]」。
6. 409 版本冲突：重读 D10，弹层顶部 `sd-callout yellow`「这条规则已在别处修改，已显示最新设置。」

### 6.6 修改／新建规则弹层

同一个表单，标题按情况写「修改定时查账」「设置低余额提醒」等。

- 定时查账：「每月几号查账」选择器（1–28 号胶囊，6 列网格，胶囊高 36）；「查哪些户」勾选列表（来自 D06 的后付户，默认全选）。
- 低余额提醒：「余额低于」金额输入（单位元，整数，存为分）；「哪块表」单选（来自 D06 的预付表）；「每天几点检查」时间选择（Vant `van-picker` 时、分）。
- 底部主按钮整宽 44「保存」；新建调 D11（带 `request_id`，重试复用），修改调 D12（`expected_version` + `trigger`）。
- 表单下 caption：保存后只查账和提醒，不会自动扣款。

### 6.7 已办记录（A10「机构销账和银行扣款分别可查」，A13「旧回执保留」）

改用 5 号公共层的订单弹层（`OrderSheet`，5.5），不再单独做「水电已办记录」弹层，避免两套订单界面：卡片「已办记录 ›」和各处「查原单」都调 `inject('scene').openOrders({domain:'utility'})`。画板「水电已办记录」只作内容参考：每条原单分两行写银行状态和机构状态，`stale=true` 时说明显示的是断开前的最后结果。

本包需要在公共层的 `sceneLabels.js` 里补 `PROVIDER_STATES.utility`（前端约定，待后端确认码值）：

| code | 文字 | 徽章 |
| --- | --- | --- |
| `accepted` | 机构受理中 | yellow，pending |
| `settled` | 已销账 | green |
| `credited` | 已到账 | green |
| `auto_debit_pending` | 代扣受理中 | yellow，pending |
| `rejected` | 机构已退回 | neutral |

在 5 号包合并前，本包把这张表放在 `src/scenes/utilityApi.js` 导出的 `UTILITY_PROVIDER_STATES`，合并时搬进 `sceneLabels.js`。

### 6.8 公共支付已断开（A13）

任一 D 接口返回 409 且 `code = module_disconnected`（公共层约定，另带 `module`）时：

- 卡片三个区块替换为 `sd-callout yellow`：公共支付已断开，暂不能查账、缴费和充值。已设的规则会保留，恢复连接后按当期账单和当前读数重新查询。
- 下方 `sd-btn ghost`「去设置查看 MCP 连接」：调 `inject('scene').openMcp('utility', { onReturn: 重新查询 })`，由公共层打开设置并定位到「公共支付」；关闭设置后自动重查 D06–D10。
- 「已办记录 ›」照常可点（订单由银行查询，不受断开影响）。
- 恢复后用户再点卡片上的「重新查询」（断开态下 callout 右侧文字链）重读 D06–D10。

## 7. 布局

聊天区宽 390 设计，卡片左右 16。弹层沿用 `van-popup position="bottom" round`，`.sheet-frame` 头部固定、内容滚动。

## 8. 入口

1. 聊天：用户说「帮我处理家里的水电」「每月 5 日帮我处理家里的水电，预付电表余额低于 20 元时提醒我」，后端回一张 `utility_home` 卡。
2. 演示时钟巡检（H15 快进）：到期事件同样带回 `utility_home` 卡，卡片 `card.reason` 显示在卡头下方一行 caption（例：「每月 5 日查账：2026-11 有 2 笔待缴」）。
3. 本次不在快捷问题栏加入口（App.vue 共用，范围从严）。

## 9. 交互与动效

- 勾选、面额选择即时切换，无动效。
- 弹层用 Vant 默认上滑。
- 按钮提交中显示 Vant loading，期间禁用。
- 写操作 D11 的 `request_id` 在点击时生成一次，失败重试复用；D12 用 `expected_version` 防重。

## 10. 无障碍

- 账单勾选用真实 `<input type="checkbox">` + `<label>`，`aria-label`「电费 户号 E11 2026-11 85 元 待缴」。
- 面额胶囊是 `role="radio"` 组（Vant `van-radio-group` 自定义外观）。
- 金额读屏写「85 元」，不读「¥」。
- 状态变化（已更正、已到账）用 `role="status"` 区域播报。

## 11. 图标

不新增图标。卡头不放图标（和购物卡一致）。勾选框用 Vant `van-checkbox` 默认样式、选中色 `brand`。

## 12. 页面清单与不能改坏的行为

| 画板 | 内容 |
| --- | --- |
| 对话 · 家庭水电卡（Main） | 用户原话 + 回复 + 家庭水电卡：W11 ¥42、E11 ¥85（已勾选）、M06 ¥16 低于提醒值、两条规则 |
| 账单状态 | 已销账、已有代扣受理中、账单更正 ¥85→¥92、未出账、加载中、读取失败 |
| 缴费确认与回执 | 点「缴所选 1 笔」后推出公共付款卡，之后是 ConfirmCard 和回执（都复用） |
| 电表充值 | 弹层：选 ¥50，预计 ¥66 |
| 充值停止与到账 | 错表、超上限两种停止；电表行受理中、已到账两种状态 |
| 定时查账与提醒 | 规则弹层：一条生效中、一条已暂停 |
| 修改规则 | 修改定时查账表单 |
| 公共支付已断开 | 断开态卡片 + 去设置 |
| 已办记录 | 内容参考；实现用公共订单弹层 |

不能改坏：现有 ConfirmCard / AuthCard / ReceiptCard 的行为和外观；CardHost 其他卡片；App.vue 的设置弹层和口令门禁；5.1「MCP 连接」页签。

## 13. 对接点（待后端和公共层确认）

1. **入口卡**：H02 / H15 回复里带 `{type: 'utility_home', period?: 'YYYY-MM', reason?: string}`。卡片只靠这三个字段，其余数据自己调 D 接口。需卫高钰在后端 3 号包确认卡片类型名。
2. **文件**：卡片 `src/components/cards/UtilityHomeCard.vue`，弹层放 `src/components/scenes/utility/`，D 接口 `src/scenes/utilityApi.js`（按公共层约定的位置）。公共文件只动 `CardHost.vue`（加一行注册）和 `style.css`（`.card.utility` 加进品牌浅红卡头那组）。
3. **付款**：推 `scene_checkout` 卡（公共层 `CheckoutCard`），本包不调 H05/H06。5 号包合并前，本分支聊天里会显示「这张卡片（scene_checkout）当前版本还不能显示」，属预期。
4. **请求封装**：公共层会在 `api.js` 导出 `http`（get/post/put）并解析结构化错误。合并前本包在 `utilityApi.js` 里自带一个同样行为的小封装（带 `X-Entry-Token`，把 `{detail:{code,message,...}}` 解析成 `Error` 的 `status/code/currentVersion`），合并后改用 `http`。**D12 是 PATCH，需要公共层的 `http` 增加 `patch`**（已写进共享笔记）。
5. **跳转**：`inject('scene', null)` 取 `openMcp`、`openOrders`。合并前 App.vue 还没 `provide('scene')`，取不到时只弹 Toast「请到 设置 › MCP 连接 查看公共支付」或「原单查询暂不可用」，不改 App.vue。
6. **错误码**：模块关闭用公共层约定的 `module_disconnected`；规则版本冲突 `version_conflict`；报价过期 `quote_changed`。D09 停止原因按前端约定 `meter_mismatch`（表户不符）、`balance_cap`（超储值上限）、`meter_lost`（挂失／停用），未识别的显示 `message`。
7. **枚举**：D07 `status` 按 `unpaid | paid | not_issued`，`auto_debit_state` 按 `none | pending | settled`；D08 `status` 按 `normal | topup_pending | topup_unknown | lost`；D10 `state` 按 `active | paused`，`trigger.type` 按 `monthly | low_balance`。PRD 没列枚举，需后端确认。
8. **账期**：D07 必须传 `period`。卡片优先用 `card.period`，未指定时取 D06 返回的 `current_period`（当前演示日期所在月，格式为 `YYYY-MM`）。本期账单在该月 25 日截止，月度扫描也查询该月账单。

## 14. 待你决定

1. **入口形态（推荐：聊天卡片）**：水电放在聊天里的一张卡上，和购物、理财等场景一致；不另做独立页面。
2. **一次缴多笔的方式（推荐：逐笔出确认卡）**：勾两笔时依次出两张付款卡、各自确认核身，符合 PRD「每张未缴账单独立核对」。不做合并成一张的批量确认。
3. **规则管理放弹层（推荐）**：卡片上只放摘要，修改、暂停、恢复都在弹层里，卡片不至于太长。
