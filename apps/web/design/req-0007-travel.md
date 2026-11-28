# REQ-0007 差旅行程 · 候补预售 · 出票 · 退改签 设计规范

> 状态：2026-11-28 用户确认设计稿（「确认，开始实现」），按本规范实现。§13.3 三项按推荐执行。
> 对应变更：`openspec/changes/vnext-cross-scene-services-web-leeyl` 主任务 8.1–8.4（8.5 为真实后端上的人工复演，不在本稿）。
> 设计稿画布：https://claude.ai/artifact/HwicxdQVv9Zcm2pXxgPWVz
> 视觉基准：言行 SayDo 设计系统（https://claude.ai/artifact/X9znpt11udu5wXZErxDpbN），token 全部取自 `apps/web/src/theme.css`，卡片骨架取自 `apps/web/src/style.css`（`.card`、卡头方案 C、`.row`、`.meta`、`.done-mask`、`.sheet-*`）。
> 契约来源：PRD 快照 `docs/prd/2026-11-28-vnext-REQ-0007.md`「04 几天后出差」、D13–D20、H05–H14、提议操作字典；验收 A03、A05、A14–A18。

## 1. 原则

- **一份行程一张卡。** 聊天里只放一张「行程卡」，承载条件、铁航比较、关注与意向、已购车票四段；每次操作后按 D17 重新读取整张卡，不在前端拼状态。
- **只读和动钱分开。** 提醒、比较、报价在行程卡和弹层里完成；凡是扣款、占资、实名出票、退改签，都经 H06 生成银行提议，在聊天里另出现有的确认卡（ConfirmCard）、核身卡（AuthCard）、回执卡（ReceiptCard）。行程卡里不放「确认支付」按钮。
- **金额以服务端为准。** 票价、接驳、预计总价、订金、尾款、手续费、净退款全部来自 D15/D16/D20 返回值，前端只排版；接驳估价单列，不计入购票实扣。
- **四种关注方式一眼分清。** 开售提醒、余位提醒（都是只读提醒）、机构候补、免费预留、含风险的预售，各自一句话写清「锁不锁座、扣不扣款、能不能撤」。
- **银行事实和机构状态分两行。** 车票、退款都把「银行已扣／已退」和「出票／退票受理／到账」分开写。

## 2. 色卡

只用已有 token，不新增：

| token | 色值 | 本稿用途 |
| --- | --- | --- |
| `brand-soft` / `brand-strong` | #fcebee / #a30d25 | 行程卡卡头（计划类卡，与 PlanCard、ShopOptionsCard 同档） |
| `brand` | #c8102e | 主按钮、链接（「改条件」「选这班 ›」「查看原单 ›」）、选中项描边 |
| `ink` / `muted` / `faint` | #1d2330 / #697080 / #a3a9b5 | 正文金额 / 标签说明 / 禁用 |
| `surface` / `surface-2` | #ffffff / #f5f6f9 | 卡片 / 条件框、指标格、意向行底 |
| `line` / `line-soft` | #e6e9ef / #f0f2f5 | 候选项描边 / 段内分隔 |
| `green-soft` / `green-ink` | #f0f9e8 / #237804 | 「14:00 前到」「已出票」「已到账」徽标 |
| `yellow-soft` / `yellow-ink` | #fff7e6 / #874d00 | 「晚于截止」原因、免费预留截止、退款处理中、出票处理中 |
| `red-soft` / `red-ink` | #fff1f0 / #a8071a | 预售订金与取消损失说明框、不可退改原因 |
| `info-soft` / `info` | #edf3fe / #2a62c9 | 只读提醒徽标（开售提醒、余位提醒） |
| `void-tint` | #eef0f4 | 已撤回、已过期意向的徽标底 |

风险色只上徽标和说明框，不画在卡片或候选项边框上。

## 3. 文字

只用七档：

| 用途 | 档位 | 字重 |
| --- | --- | --- |
| 卡头「出差 · 上海 → 杭州」 | title-card 15/22 | 600 |
| 段标题「高铁和航班」「关注与意向」「已购车票」 | body-sm 13/20 | 600，muted |
| 班次号、预计总价 | body 14/21 | 600，tabular-nums |
| 发到时刻、站点、指标值 | body 14/21 | 400，tabular-nums |
| 指标标签「票价」「接驳」「到会场」、原因说明、意向说明 | caption 12/18 | 400，muted |
| 弹层标题 | title-sheet 17/24 | 600 |
| 售后净额（需补 ¥30 / 预计退回 ¥320） | money-md 20/26 | 700 |
| 徽标、交通方式标签 | caption 12/18 | 500 |
| `.meta` 行程号与来源 | caption 12/18 | 400，muted |

## 4. 间距

卡片内边距 16（`space-4`）。段与段之间 14，段标题与内容间 8。候选项内边距 12，候选项之间 8。指标三格之间 8。意向行高至少 56，行内边距 10 12。弹层左右 16。

## 5. 圆角、阴影、边框

卡片 `radius-lg` 16 + `shadow-card`，无描边。候选项 `radius-md` 12 + 1px `line` 描边（与 ShopOptionsCard `.item` 同款），按下态描边 `brand`、底 `brand-soft`。条件框、指标格、意向行 `radius-sm` 8，`surface-2` 底，无描边。弹层顶部圆角 16。徽标 `radius-pill`。

## 6. 组件规格

### 6.1 行程卡（TripCard，卡片类型 `trip` / `trip_draft`）

根节点 `.card.trip`，卡头取计划类品牌浅红（style.css 第 48–50 行那组加上 `.trip`）。

1. **卡头**：左「出差 · 上海 → 杭州」，右徽标表示行程阶段：`比较中`（neutral 白底 brand-strong 字）、`已出票`、`已改签`、`已退票`（规则同 PlanCard 状态徽标）。
2. **条件框**：标题行「出行条件」+ 右侧「改条件」，下面日期 / 到会场 / 预算三格，规格见 6.10。点「改条件」开 6.4 改条件弹层。
3. **高铁和航班**（D15）：段标题右侧 caption「按到会场时间排序」。候选项见 6.2。排序：先可选（按时），再不可选；同组按到会场时间。卡里最多 4 班，见 6.10。
4. **关注与意向**（D17 `intents`）：有内容才显示，见 6.3。
5. **已购车票**（D17 `tickets`/`orders`）：有内容才显示，见 6.6。
6. `.meta`：「行程号 [T-0001] · 第 [2] 版 · 票价来自出行模拟服务，接驳来自地图模拟服务」。地图未连接时去掉后半句。

`trip_draft`（H02 返回，尚无 trip_id）：同一张卡只显示卡头 + 条件框 + 主按钮「开始比较」（整宽 38，brand 实心）。缺字段时条件框改成可填表单（日期、到会场截止、预算三项；日历未连接时日期一项显示「日历未连接，请手填出发日期」）。点「开始比较」调 D13（带 request_id），拿到 trip_id 后卡片原地变成完整行程卡并调 D15。

### 6.2 铁航候选项（D15 `options[]`）

```
[高铁] [G7311]                          预计 ¥350
08:12 上海虹桥 → 12:58 杭州东
┌ 票价 ┐ ┌ 接驳 ┐       ┌ 到会场 ┐
  ¥338    ¥12 · 27 分钟    13:25
[14:00 前到]  有票                      选这班 ›
```

- 第一行：交通方式标签（`高铁`／`航班`，surface-2 底 muted 字，radius 4，11px 内边距 1 6）+ 班次号 14/600；右侧「预计 ¥350」= `estimated_total_fen`，14/600 ink。
- 第二行：`depart_at 站点 → arrive_at 站点`，14 ink，tabular-nums。
- 指标三格（grid 3 列按 .85 : 1.3 : .85 分，见 6.10；gap 8，每格 surface-2 radius 8 内边距 6 8）：标签 12 muted / 值 14 ink。票价 = `base_fen`；接驳 = `transfer_fen` + 地图给的耗时；到会场 = `door_arrival`。
- 底行：左侧结论徽标 + 售卖状态 caption，右侧「选这班 ›」（12/500 brand）。
  - `eligible=true`：徽标 `green`「14:00 前到」（截止取自当前条件）。
  - `eligible=false`：不显示「选这班」；整行改成 yellow-ink caption 写 `reason`，例如「14:10 到会场，晚于 14:00」「预计 ¥365，超出预算 ¥380」（以服务端 reason 为准）。候选项仍可点开查看，但弹层里只给关注类操作。
  - `sale_state`：`on_sale`「有票」；`not_on_sale`「[11-29 10:00] 开售」，右侧链接改为「设开售提醒 ›」；`sold_out`「已售罄」+（`wait_supported` 时）「· 可候补」。
- **地图不可用**（`door_arrival` 缺失）：第三格改「到站 12:58」，第二格「接驳 未知」，不显示预计总价（只显示「票价 ¥338」于右上），不出结论徽标；列表下方一条 `surface-2` 说明框：「地图未连接，无法估算接驳耗时和费用，下面只比较班次和票价，不判断能否按时到会场。」排序改按到站时间。

### 6.3 关注与意向（D17 `intents[]`，含 D18 提醒）

每条一行（surface-2，radius 8，内边距 10 12，行间 6）：

- 第一行：类型徽标 + 班次与席别 14 + 右侧状态徽标。
- 第二行 caption：一句完整说明（见下表）+ 截止时间。
- 右侧或第三行：可做的操作（文字按钮，brand 13）。

| 类型（徽标） | 来源 | 说明文案 | 撤回方式 |
| --- | --- | --- | --- |
| 开售提醒（info） | D18 `kind=on_sale` | 开售后提醒你重新查票价，不锁座、不扣款。 | 「撤回提醒」→ D19 |
| 余位提醒（info） | D18 `kind=availability` | 出现余位时提醒你，不锁座、不扣款。 | 「撤回提醒」→ D19 |
| 机构候补（neutral） | H06 `trip.waitlist` | 已向铁路票务登记无款候补，兑现前不扣款。 | 「撤回候补」→ H06 `trip.withdraw` |
| 免费预留（yellow） | H06 `trip.hold` | 席位保留到 [11-28 20:30]，到期未购票自动释放，不收费。 | 「撤回预留」→ H06 `trip.withdraw` |
| 预售订金（red 浅底） | H06 `trip.deposit` | 已付订金 ¥[50]，尾款 ¥[270] 待付（航班票价 ¥320 减订金）；取消将损失 ¥[20]。 | 「补尾款」→ D16 `intent=balance`；「撤回」→ D16 `intent=withdraw` 重报条款后 H06 `trip.withdraw`（红级） |

状态徽标：`关注中`/`候补中`/`保留中`（neutral）、`已兑现`（green）、`已过期`/`已撤回`/`已释放`（void-tint，整行文字 muted，班次不划线）。

- **兑现**（`state=fulfilled`）：行内加一块白底小框：「候补已兑现，新报价 ¥338，[15:20] 前有效」+ 按钮「按新报价购票」（36 高 brand 实心）。点了走 6.5 选票弹层的购票段（重新 D16 报价）。
- **过期**：caption 改「已过期，席位已释放，没有扣款」。
- 撤回 D19 / H06 前用 Vant `showConfirmDialog` 二次确认（「撤回后不再提醒你，确定撤回？」）；撤回成功 toast「已撤回」，重读 D17。
- 两类撤回分开：提醒行只有「撤回提醒」，机构意向行只有「撤回候补／撤回预留」，不在同一按钮里混。

### 6.4 改条件弹层（D14）

底部弹层，`sheet-pop`，高度自适应（最高 80%）。标题「修改出差条件」。表单五项，用 Vant `van-field`：出发地、目的地、出发日期（日期选择）、到会场截止（时间选择）、预算（数字，元）。底部说明 caption：「已出票的车票不受影响；没有付款的报价会按新条件重新查询。」按钮「按新条件重新比较」（整宽 44 brand）。提交 D14 带 `expected_version`；409 版本冲突时 toast「行程已在别处更新，已为你刷新」并重读 D17。成功后关弹层、重读 D15。

### 6.5 选票弹层（D16，含 D18）

点候选项打开。头部：「[G7311] · 12-01 周二」+ sheet-sub「08:12 上海虹桥 → 12:58 杭州东」。内容按 `sale_state` 分三种：

**有票（on_sale）**
1. 席别（单选，van-radio）：每行「二等座 ¥338 · 余 [12]」；售罄席别灰显写「已售罄」。
2. 乘客（H13 `kind=passenger`）：「李*伦 · 身份证 3101**********1234 · 已核验」单选；无已核验乘客时写「没有已核验的乘客资料，暂不能购票」并只保留关注类操作。
3. 实名信息分享（H14，5.3 公共组件，见 §13 对接点）：说明框「购票需要向铁路票务（模拟）提供乘客姓名和证件号，只用于本次实名购票。」+ 两个按钮「不同意」「同意」。拒绝后写「你没有同意分享实名信息，不能购票；仍可设置余位提醒。」（A05）
4. 退改规则：`terms` 摘要 2–3 行 caption。
5. 底部按钮组（右对齐，次要在前）：`供应方支持免费预留` 时「免费保留到 [20:30]」（次要）+「购票 ¥338」（主）。点主按钮：D16 `intent=buy` → H06 `trip.buy` → 关闭弹层，聊天里出现红级确认卡。

**已售罄（sold_out）**
- 一句：「这班已售罄。」
- 操作两到三项，每项一块 surface-2 radius 8 的说明 + 右侧按钮：
  - 「余位提醒」：不锁座、不扣款。→ D18 `kind=availability`
  - `wait_supported` 时「登记机构候补」：供应方按顺序为你候补，兑现前不扣款。→ D16 `intent=waitlist` → H06 `trip.waitlist`
  - 有预售报价时「付订金预订」：用 red-soft 说明框列四行——订金 ¥[50]、尾款 ¥[270]（票价 ¥320 减订金）、取消损失 ¥[20]、退款条款一句；按钮「付订金 ¥50」→ D16 `intent=presale` → H06 `trip.deposit`（红级）。
- `wait_supported=false` 时不显示候补项，只留余位提醒（A15）。

**未开售（not_on_sale）**
- 一句：「这班 [12-02 10:00] 开售，开售前不能购票或候补。」
- 唯一操作「开售提醒」→ D18 `kind=on_sale`。

### 6.6 已购车票（D17 `tickets` + H12 原单）

每张票一块 surface-2 radius 8：
- 第一行「[G7311] 二等座」14/600 + 右侧徽标（`已出票` green / `出票中` yellow / `已改签` green / `已退票` void）。
- 第二行「12-01 08:12 上海虹桥 → 12:58 杭州东 · 李*伦」。
- 两行 `.row`：「银行」已扣 ¥338｜「出票」票号 [E1234567890]。
- 操作「退票或改签」（文字按钮 brand 13，右对齐）→ 6.7。
- **票号未回**（`bank_state=已扣` 且 `ticket_ref` 空）：出票行写「处理中，票号还没有返回」，操作换成「查看原单 [O-0001] ›」→ H12（5.5 订单详情；5.5 未完成前先在弹层内展示 OrderView 的 `bank_state`、`provider_state`、`as_of`）。不出现「重新购买」。
- **另一笔有款意向**：出票后，同一行程里仍有资金承诺的意向（如航班预售订金）单独成行，写「航班预售订金单 · 已付 ¥[50] · 不随本次出票取消，需按原条款处理」+「去处理 ›」，打开该意向（6.3 同款操作）。互斥的无款提醒／候补在 D17 返回后自然显示为「已撤回」。

### 6.7 原票售后弹层（D20）

头部「退票或改签」+ sheet-sub「[G7311] 12-01 08:12 → 12:58 · 原票 ¥338」。

三个选项（单选卡，radius 12，1px line，选中描边 brand + brand-soft 底）：
1. **保留原票**：「不做变更，不产生费用。」
打开弹层时先调 D20 `op=refund`，把退票的手续费和预计退回写在「退票」选项的说明里（「退票手续费 ¥18，预计原路退回 ¥320 到借记卡 [尾号 6411]。」）。

2. **改签**：选择后展开同方式可改班次列表（D15 `mode` 同原票），选中一班后调 D20 `op=change`，展示：
   - `.row` 原票 ¥338 / 新票 ¥358 / 改签手续费 ¥10
   - 合计行「需补」money-md ¥30（= `additional_fen`）
3. **退票**：选择后调 D20 `op=refund`，展示：
   - `.row` 原票 ¥338 / 退票手续费 ¥18
   - 合计行「预计退回」money-md ¥320，下面 caption「原路退回 借记卡 [尾号 6411]，受理后到账以银行为准。」

底部 caption「报价 [10:42] 前有效」（`effective_until`）+ 按钮（整宽 44 brand）：「按改签报价办理」/「按退票报价办理」/ 选保留时「保留原票」（只关闭弹层）。办理 → H06 `trip.change`/`trip.refund` → 聊天里出红级确认卡（改签补差）或确认卡（退票，级别由服务端定）。
- **不可办**（422 已使用 / 超窗）：改签与退票两项灰显，下面 red-soft 说明框写服务端 message，例如「车票已使用，不能退改。」「已超过退改截止时间 [12-01 07:42]。」只留「保留原票」。

### 6.8 办理后的行程更新

- **改签成功**：原票行变 `已改签`（void，文字 muted），新增新票行（`已出票`），新票行下多一行 caption「按新到站时间重新估算：[14:12] 到会场」（地图可用时）；行程卡卡头徽标变「已改签」。
- **退票**：票行徽标 `已退票`，下面两行 `.row`：「退款申请」已受理 ¥320｜「银行到账」处理中（yellow 徽标）→ 到账后变「已到账」（green）。两行始终分开，受理不等于到账。卡头徽标「已退票」，比较段折叠为一行「这段行程已取消」。

### 6.9 状态

- **加载**：卡片内三行骨架（Vant `van-skeleton`，3 行），卡头照常显示。
- **出行未连接**（409 `code` 指向 travel 关闭）：比较段替换为 yellow-soft 说明框「出行服务未连接，不能查询和购票。已付款的车票和回执仍可查看。」；已购车票段照常显示（stale 时行尾加 caption「数据截至 [10:30]」）。比赛版设置页不提供断开，此状态由后端 H04 复现（A03）。
- **接口失败**：段内 red-soft 说明框「没能取到[班次]，请稍后重试。」+ 文字按钮「重试」。
- **报价过期 / 版本变化**（409）：toast 写服务端 message，自动重读 D17 并回到候选。

### 6.10 条件框、行程卡最多 4 班、全部行程页

**条件框**（`.cond`，`surface-2`，radius 8，内边距 12，两行间距 8）

- 标题行：左「出行条件」12/18 muted，有来源时写「出行条件 · 日期和会场来自日历」（来源文字超长时单行省略）；右「改条件」13/20，500，brand。`trip_draft` 的条件框没有「改条件」。
- 三格行：日期 / 到会场 / 预算。flex `justify-content: space-between`，gap 8；上面 1px `line` 细线，`padding-top` 8。标签 12/18 muted，值 15/22，600，tabular-nums，不折行。值写「12-01 周二」「14:00 前」「¥380」。
- 第三格标签统一写「到会场」：行程上没有区分出差和买票的字段（买票意图只在后端澄清阶段用，不随行程保存）。

**指标三格**（6.2）：`grid-template-columns: minmax(0, .85fr) minmax(0, 1.3fr) minmax(0, .85fr)`，gap 8。接驳格放得下「¥12 · 25 分钟」。

**行程卡最多 4 班**

- 卡里只放排序后的前 4 班（排序同 6.1 第 3 条）。
- 段标题：超过 4 班时写「高铁和航班 · 前 4 班」；只有一种方式时写「高铁 · 前 4 班」「航班 · 前 4 班」；4 班及以下不写「· 前 4 班」。
- 超过 4 班时，候选项下面放整宽按钮「查看全部 [26] 个行程 ›」：高 44，radius 12，1px `line` 描边，`surface` 底，brand 14/500，数字 600 tabular-nums，与上方间距 8，箭头 14×14。4 班及以下不放。

**全部行程页**（`TripAllSheet`，`van-popup position="right"` 全屏，`bg` 底）

- 顶部白块（`surface`，下边 1px `line`）：
  - 顶栏高 48，左右内边距 8：返回按钮 40×40（箭头 20×20，ink）+ 标题「全部行程 · 上海 → 杭州」17/24，600。
  - 条件摘要「12-01 周二 · 14:00 前到会场 · 预算 ¥380」13/20 muted，内边距 0 16 12。
  - 筛选区内边距 12 16，上边 1px `line-soft`，分段与标签间距 12。
- 方式分段：3 列等宽，`surface-2` 底，radius 8，内边距 2；每段高 32，radius 6，14 ink-2；选中段 `surface` 底，ink 600，阴影 `0 1px 2px rgba(20,30,50,.08)`。文字「全部 [26]」「高铁 [14]」「航班 [12]」。默认选中按 D17 `constraints.mode`：`rail` 选高铁，`air` 选航班，`null` 选全部；D17 里没有 `mode` 字段时才看消息里 `scene_data.constraints.mode`。数量为 0 的一段禁用（faint 字）——用户只要一种方式时后端只返回这一种。
- 筛选标签（多选）：「按时到会场」（D15 `on_time` 为 true，不管预算；没有到会场估计的不算）、「有票」（`sale_state` 为 `available`，未开售、售罄、已出发都不算）、「上午出发」（出发早于 12:00）、「下午出发」（12:00 及以后）；上午、下午同时选等于都要。每个高 32，内边距 0 12，radius pill，1px `line` 描边，`surface` 底，13 ink，间距 8；选中描边 brand、`brand-soft` 底、brand 字 500。
- 列表头：内边距 12 16 8，13/20 muted；左「符合条件 [9] 班」（数字 ink 600），右排序按钮（13 ink + 12×12 下箭头）。排序用 Vant ActionSheet，顺序「到会场最早」（默认）/「总价最低」/「出发最早」。到会场最早只按 `door_arrival` 排，不先排可选的（卡里的前 4 班仍先排可选的）；地图不可用时按到站时间。总价最低按每班的预计总价（`estimated_total_fen`，票价加接驳）排，地图不可用时按票价。
- 列表：内边距 0 16 24，候选项与卡里同一个组件（`TripOptionRow`，6.2）。点一班关掉本页，再打开 6.5 选票弹层。
- 筛选后为空：上边距 48，居中，间距 12。「没有符合这些条件的行程」15/22，600；下面一句 13/20 muted，例如「下午出发的航班都赶不上 14:30 到会场。」（选了「按时到会场」且其余班次的 `on_time` 都为 false 时这样写，其他情况写「换个条件试试。」）；按钮「清除筛选」高 38，内边距 0 14，radius 8，1px `line` 描边，`surface` 底，14/500。清除只清标签，不改方式分段。
- 筛选和排序都在前端，基于已读到的 D15 候选，不再请求后端。

## 7. 布局

聊天流内的卡片宽度 = 聊天区宽度（390 设计宽减左右 16）。弹层沿用 `.sheet-pop > .sheet-frame > .sheet-head + .sheet-body + .sheet-foot`，底部按钮放 `.sheet-foot` 固定。

## 8. 入口

- 自然语言：「三天后我要去杭州出差，14:00 前到会场，预算 380 元。帮我比较高铁和飞机。」→ H02 返回 `trip_draft`（或已建行程时 `trip`）卡。
- 恢复：H02 / 订单页返回 `{type:'trip', trip_id}` 时，卡片直接 D17 读取。

## 9. 交互与动效

- 候选项按下 120ms 描边变色（同 ShopOptionsCard）。弹层用 Vant 默认上滑。
- 所有写操作按钮点击后进入 loading，直到接口返回；同一操作重试复用同一个 `request_id`（按钮 loading 期间不可再点）。
- 每次写操作成功（D14、D18、D19、H06 结果）后重读 D17，再按需重读 D15。

## 10. 无障碍

- 候选项是 `<button>`，`aria-label`「高铁 G7311，08:12 上海虹桥到 12:58 杭州东，预计 350 元，14:00 前到」。
- 结论不只靠颜色：徽标里写「14:00 前到」，不可选原因写成文字。
- 弹层单选用 `van-radio`，可键盘聚焦。按钮最小高度 36，弹层底部主按钮 44。

## 11. 图标

不新增图标。交通方式用文字标签「高铁」「航班」，不画火车飞机图。徽标与说明框沿用现有样式。

## 12. 画板清单与不能改坏的行为

| # | 画板 | 内容 | 对应 |
| --- | --- | --- | --- |
| 1 | 比较铁航 | 用户一句话 → 行程卡：高铁可选、航班晚于截止 | 8.1 / A14 |
| 2 | 修改出差条件 | 改条件弹层，截止改 14:30 | 8.1 / A14 |
| 3 | 放宽后重比 | 两班都可选 | 8.1 / A14 |
| 4 | 地图未连接 | 只比较班次和票价 | 8.1 / A03 |
| 5 | 选票 · 有票 | 席别、乘客、实名分享、免费保留／购票 | 8.2 8.3 / A05 A16 A17 |
| 6 | 选票 · 售罄 | 余位提醒、机构候补、预售订金（含损失） | 8.2 / A15 A16 |
| 7 | 关注与意向 | 五种意向 + 兑现新报价 + 过期释放 + 已撤回 | 8.2 / A15 A16 |
| 8 | 购票确认 | 红级确认卡：乘客、班次、席别、已付、本次应付；尾款卡 | 8.3 / A16 A17 |
| 9 | 已购车票 | 出票中链接原单、已出票、另一笔有款意向入口 | 8.3 / A17 |
| 10 | 退票或改签 | 售后弹层三选一，改签补 ¥30 / 退票退 ¥320 | 8.4 / A18 |
| 11 | 办理后的行程 | 改签更新到会场时间；退款受理与到账分行 | 8.4 / A18 |
| 12 | 状态 | 加载、出行未连接、接口失败、已使用不可退改 | 8.1–8.4 / A03 A18 |

不能改坏：现有 ConfirmCard / AuthCard / ReceiptCard 的行为和样式；CardHost 已注册类型；PlanCard 快进；聊天 `onOutcome` 追加卡片的方式。

## 13. 对接点与待你决定

### 13.1 与公共层（会话 req07-fe-5-common，任务 5.3–5.5）的对接点

> 2026-11-28 更新：5 号包已定「决定 5：前端公共层契约」。本包据此调整：凡是要 H06 的操作（购票、订金、尾款、机构候补、免费预留、撤回机构意向、改签、退票），行程卡都推一张 `scene_checkout` 卡（`emit('outcome', {cards:[…]})`），由 5 号包的 CheckoutCard 选资金来源、调 H06、出确认卡；本包代码不直接调 H05/H06。D 接口放 `src/scenes/travelApi.js`，用 `api.js` 导出的 `http`（本包需要 patch、delete）。H12/H13/H14 在 5 号包合并前由 travelApi.js 里的最小实现顶上；地图缺失说明合并后换成 `<McpGapNote module="map">`，实名分享换成 `<DisclosurePanel>`，查看原单优先用 `inject('scene').openOrder`。下表是最初的写法，以本段为准。

本包先按 PRD 契约直接调用以下接口，5 号包合并时改为调用其封装：

| 接口 | 本包用途 | 先写在哪里 |
| --- | --- | --- |
| H06 `POST /api/scene/proposals` | trip.buy / hold / waitlist / withdraw / deposit / balance / change / refund | `apps/web/src/components/scenes/travel/travelApi.js` 的 `propose()`，返回的 `card` 交给聊天显示（ConfirmCard） |
| H13 `GET /api/scene/profile-refs?kind=passenger` | 选票弹层的乘客单选 | 同上 `passengers()` |
| H14 `POST /api/scene/disclosures` | 实名分享同意／拒绝 | 选票弹层内联；5.3 的资料分享卡完成后替换 |
| H05 `GET /api/scene/funding-sources` | 资金源由确认卡展示（5.3/5.4），本包不单独画 | 不调用 |
| H12 `GET /api/scene/orders/{id}` | 票号未回时「查看原单」 | `order()`；5.5 订单详情完成后改为打开其页面 |

### 13.2 与后端（卫高钰，后端 4 号包）的对接点

- H02 需要返回两种卡片：`{type:'trip_draft', fields:{from_place,destination,date,arrive_by,budget_fen,event_ref?}, field_sources:{date:'calendar'|'manual'}}` 和 `{type:'trip', trip_id}`。PRD 没定义卡片 schema，这是本包提出的约定，需要后端认可。
- D15 `eligible=false` 时 `reason` 需要是可直接展示的中文句子。
- D17 `intents[]` 需要带 `kind`（on_sale_alert / availability_alert / waitlist / hold / presale）和 `quote`（兑现后的新报价），PRD 只写了 `intent_id,state,expires_at,offer_ref`。

**实现采用的前端约定字段（2026-11-28 实现时补，待卫高钰确认）**

- D15 `options[]` 另带：`class_label`；`classes[{class_ref,label,base_fen,remaining?,sold_out?}]`（选票弹层的席别，没有就只显示 option 自己的席别）；`transfer_minutes`（接驳耗时）；`hold_until`（供应方支持免费预留时给，作为「免费保留到 HH:mm」）；`wait_supported`；`presale{deposit_fen,balance_due_fen,cancellation_loss_fen,terms}`（有预售才给）。响应带 `map_available`；`door_arrival` 缺失也按地图不可用处理。
- D17：`stage` = comparing / issuing / ticketed / changed / refunded；`constraints.date_source` = calendar / manual。
- D17 `intents[]`：`intent_id, kind, state, label`（「G7311 二等座」直接展示）`, offer_ref, class_ref?, expires_at?, alert_ref?`（提醒才有，D19 用）`, version, deposit_fen?, balance_due_fen?, cancellation_loss_fen?, presale_order_ref?, quote?{quote_ref,version,total_fen,expires_at}, note?`（服务端说明句，如「同一班次已出票，这条提醒自动撤回。」，有就替换前端默认说明）。`state` = watching / waitlisted / held / deposit_paid / fulfilled / expired / withdrawn / released。
- D17 `tickets[]`：`order_id, ticket_ref?, mode, service_no, class_label, depart_at, arrive_at, from_label, to_label, passenger_label, bank_state`（unpaid / paid / refunding / refunded）`, provider_state`（issuing / issued / changed / refund_accepted / refunded）`, amount_fen`（原票实付）`, additional_fen?`（改签补差，有它时显示「原票 ¥338 + 补差 ¥30」和「已按新到站时间重算」）`, fee_fen?, refund_fen?, refund_state?`（accepted）`, door_arrival?, transfer_fen?, replaced_by?`（原票改签后的新班次号）；顶层 `stale?, as_of`。
- 错误码：409 `module_disconnected`（带 `module:'travel'`，D15 或 D17 返回）、409 `version_conflict`（D14）；D20 已使用 / 超窗返回 422，`message` 直接展示。
- D18 `expires_at` 取班次 `depart_at`。H14 请求：`recipient` = option.`provider_ref`，`purpose` = `ticketing`，`fields` = `['name','id_number']`，`subject_ref` = 乘客 ref，`context_ref` = `offer_ref`。
- 撤回免费的机构候补 / 预留不调 D16，`scene_checkout` 的 `ref` / `ref_version` 直接用原意向的 `intent_id` / `version`；预售撤回先 D16 `intent=withdraw` 拿重报条款。
- `scene_checkout` 卡 `rows`：购票 = 乘客、班次、席别、已付、本次应付；订金 = 乘客、班次、席别、票价、尾款、取消损失、本次应付；尾款 = 原预订单、乘客、班次、票价、已付订金、本次应付；改签 = 原票、新票、改签手续费、需补；退票 = 原票、退票手续费、预计退回（`amount_fen` 0）；候补 / 预留 / 撤回 `amount_fen` 0。
- 收费候补：D15 option 带 `wait_deposit_fen?`、`wait_cancellation_loss_fen?`（有值时售罄弹层写「含资金承诺」，不写「无款」）；D16 `intent=waitlist` 报价里 `deposit_fen` / `total_fen` / `cancellation_loss_fen` 大于 0 时 checkout 按资金承诺列款项，金额取 `deposit_fen`，没有就取 `total_fen`；D17 收费候补的意向也带 `deposit_fen`、`cancellation_loss_fen`。
- D16 报价 `required_grants` 非空而当前没有匹配的实名许可时，不推 checkout，停在弹层里先选乘客、同意分享，再带 `passenger_ref` + `grant_ref` 重新报价。许可绑定乘客、接收方（`provider_ref`）和班次（`offer_ref`），任一变化即作废。
- `request_id`：按「操作类型 + 规范化载荷」生成；网络不通或 5xx 视为结果未定，重试复用原 id；载荷变化或服务端 4xx 明确答复后换新 id。

### 13.3 待你决定

1. **入口卡片约定**（§13.2 第一条）：推荐按上面两种卡片类型写，同步告诉卫高钰。
2. **实名分享放在选票弹层里**，还是等 5.3 的独立资料分享卡？推荐先放弹层内联（不阻塞本包），5.3 完成后替换。
3. **「查看原单」**：5.5 订单详情未完成前，推荐在本包里用一个只读小弹层展示 H12 的银行状态、机构状态和时间，5.5 完成后改跳转。
4. 班次号、时刻、站点、票号、行程号等 PRD 没给的演示数据，画板里一律加方括号，以后端夹具为准。
