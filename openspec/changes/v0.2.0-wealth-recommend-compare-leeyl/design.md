# Design

## Context

动机见 proposal.md 的 Why，需求原文见 `docs/prd/2026-11-28-v0.2.0-REQ-0004.md`。前端视觉和交互以已确认的设计稿为准：

- 设计稿画布：https://claude.ai/artifact/NGDsBSbwfzJtvDT5saTj2w ，2026-11-28 确认。
- 设计规范：`apps/web/design/req-0004-wealth-compare.md`。
- 飞书截图：https://lcnk1jsaxw70.feishu.cn/docx/YVgodpkReoMAN8xTRXBcVlnMnXg

现有实现的约束（2026-11-28 读源码确认）：

- 申购入口 `propose_subscribe` 在测评无效时直接返回问卷卡 `_quiz(ctx, reason)`，原产品和金额都没有记录。
- 问卷提交走 `submit_quiz`，然后 `propose_action(tool="wealth.assess_save")` 出确认卡。保存发生在 `auth/actions.py` 的 `confirm()`。这一步在对话循环之外，由前端调 `POST /actions/{id}/confirm` 触发。
- `confirm()` 已经有一个执行成功后追加卡片的挂点 `Outcome.extra_cards`，支付协议的 `invite_after` 就挂在这里。`PendingAction` 记录了 `session_id`。
- 推荐 `recommend` 已经按 `horizon_days` 筛选期限，并写出 `_why` 理由，但没有识别风险偏好。
- 对比 `compare` 用 `find_products(...)[:3]`，只认产品名，不认「第一个」。
- 产品详情接口 `GET /wealth/products/{code}` 的 `series` 只有 13 个月度点，画不出近 1 月的日线。

## Goals / Non-Goals

- 目标：申购接回复用现有的提议、确认、强验证链路，不新增执行路径；对比页的所有数字都来自后端，前端只负责画。
- 不做：对比页内下单；新数据表；模型生成的适合人群文案；IM 渠道的对比页。

## Decisions

### 决定 1：待接回申购存在会话状态里，测评保存成功后在 confirm 挂点追加申购确认卡
- 最终决定：
  - `propose_subscribe` 因测评无效出问卷时，在 `session.state["wealth_resume"]` 写入 `{code, amount_text, user_text, qid, at}`。`user_text` 是触发申购的那句原话，用于金额来源校验。
  - `confirm()` 在 `wealth.assess_save` 成功后，按 `a.session_id` 读出这条记录。记录存在、未过期（30 分钟内）且 qid 与这次测评一致时，构造该会话的 `ToolContext`，把 `user_text` 放进 `user_texts`，调用 `propose_subscribe(ctx, 产品名, amount_text)`，把返回的卡片追加到 `extra_cards`，并删除这条记录。
  - 用户取消测评确认卡、问卷失效，或主动发起的测评，都不会触发接回，记录随之清除。
- 放弃的方案：
  - 让前端在测评成功后自动再发一句「买 xx 1万」。原因：金额会变成前端编的原话，绕过「金额必须来自用户原话」的校验。
  - 新建一张待接回表。原因：只跨一两轮对话，会话状态已经够用。
- 影响：`auth/actions.py` 新增一个按工具名分派的追加卡片函数，和 `invite_after` 并列。审计记录一条 `wealth_subscribe_resumed`。

### 决定 2：风险偏好只收窄上限，用固定词表识别
- 最终决定：在 `tools/wealth.py` 增加偏好词表。
  - 「稳一点、保守、不想亏、低风险」把上限收到 R2。
  - 「能接受波动、高一点收益」不放宽，上限仍是客户等级。
  - 用途词（应急、买房、学费等）只写进条件和理由，不改变筛选。
  - 偏好上限取 `min(客户等级, 偏好上限)`，被它筛掉的产品原因写「你希望偏稳，已排除 R3 及以上」。
- 放弃的方案：让模型判断偏好。原因：推荐属于适当性范畴，必须是确定性的、可测试的。
- 影响：`recommend` 卡片的 `condition` 多一个「偏稳」，nlu 不用改。

### 决定 3：适合人群用后端模板，经 scrub 过滤
- 最终决定：在 `core_mock/wealth.py` 按产品类型和期限给出模板，例如现金管理类是「随时要用、不想承担亏损的钱」。`compare` 输出 `audience` 列表，对比表新增「适合人群」一行，整卡经过 `scrub`。演示数据里这些文案用中括号占位，等产品确认后替换，和设计稿一致。
- 放弃的方案：模型现场生成。原因：不可审核，容易出现推荐、承诺类说法。
- 影响：设计规范 §13 第 4 条按此决定落地。

### 决定 4：对比上限放宽到 4 款，对比认序号
- 最终决定：`compare` 改为最多取 4 款，超过时回复说明只对比了前 4 款。序号指代按决定 7 先出产品确认卡。
- 放弃的方案：保持 3 款。原因：设计稿已经按 4 款确认，表格在 4 款时横向滚动。
- 影响：现有测试里断言 3 款上限的用例要同步修改。

### 决定 5：新增只读对比接口，返回每日净值
- 最终决定：
  - `GET /wealth/compare?codes=WM01,WM05,WM06` 需要登录，2–4 个代码。
  - 返回内容与对话对比卡同源，复用同一个构建函数，另加 `series`：每款近 365 天每日净值，由 `nav(p, day)` 计算。
  - 累计收益率、阶段收益、最大回撤由后端算好一并返回；7 日年化和万份收益只对现金管理类返回。
  - 接口不写库、不建待确认动作。
- 放弃的方案：前端按详情接口的月度点插值。原因：插出来的日线是编造的数据。
- 影响：响应体约 4 × 365 个点，体积可以接受。对话卡的小走势图取近 91 天，也用这份数据。

### 决定 6：对比页是独立全屏组件，路由状态写进网址
- 最终决定：
  - 新增 `WealthComparePage.vue` 和 `WealthPickerSheet.vue`。`App.vue` 读写 `?compare=` 参数：有参数就打开对比页，关闭时去掉。
  - 入口有三处：对话卡的「查看完整对比」、推荐卡每款的「加入对比」、快捷语「对比理财产品」（打开空对比页）。
  - 产品颜色按加入顺序取 `--cmp-1..4`。
- 放弃的方案：做成 92% 高的底部弹层。原因：页面内容长，有 4 张图，设计稿已经按全屏页确认。
- 影响：返回对话时保留滚动位置；对比页的「查看详情」打开现有 `WealthProductSheet`，申购仍走对话。

### 决定 7：序号指代产品时，先出产品确认卡（复用澄清卡）
- 最终决定：
  - 对比和申购里出现序号（`ordinal_index` 能识别）时，先按 `wealth_picks` 解析出产品，返回 `clarify` 卡。
    - 问题：「你说的是这几款吗？」或「你要买的是这款吗？」，后面写明每个序号对应的产品，例如「第一个是X，第二个是Y。」；直接点名的产品不加序号前缀。对比最多列 4 款。
    - 选项一的 label：对比写「是这几款，开始对比」，申购写「是这款，买X 10,000.00 元」（没说金额时只写「是这款，买X」）；detail 写每款的风险等级与收益参考；selection 为 `{type: "wealth_pick_confirm", op: "compare"|"subscribe", codes: [...], pid: "…"}`。
    - 选项二「不是，我重新说」，selection 为 `{type: "wealth_pick_confirm", op: "cancel", pid: "…"}`。
    - selection 用 `type` 字段，和其他卡片回传一致（`agent/loop.py` 的 `_selection_turn` 按 `type` 分派）；selection 不带金额。`pid` 是每张确认卡的一次性标识，前端原样回传即可。
  - 确认时，由服务端核对 pid、op、codes（含顺序）与会话里暂存的待确认解析结果一致、且在 30 分钟内，再调用 `compare` 或申购提议（`subscribe_flow(..., pick_confirmed=True)`）。暂存只用一次；同一会话出了新卡后，点旧卡只提示失效，不影响新卡。申购金额只用暂存的用户原话，不信前端回传的任何金额。
  - 模型路径上，本轮用户原话里有序号时，`_run_tool_call` 用原话覆盖模型填的产品参数；模型给的申购金额不在原话里时，改用原话里的金额。模型把「第一个」改写成产品名，也会先出产品确认卡。确认卡还没点、用户只说「继续」这类没点名产品的话时，模型发起的对比或申购会重新出一张产品确认卡。
  - 推荐之后只说一个序号（如「第五个」）：超出范围时说明只推荐了几款；在范围内时说明这是哪款产品，并提示怎么买、怎么对比，不出确认卡。
  - 序号后面跟着账户、件、笔、张等非产品量词时（「第一个账户」「第六件衣服」）不算产品序号。
  - 说出产品名的请求照旧直接处理；申购原话里同时有产品名和序号时，按产品名处理。
- 放弃的方案：
  - 只在申购确认卡上写产品名。原因：用户要求在对比和申购之前就确认，防止指错产品。
  - 新做一种卡片。原因：现有 `ClarifyCard.vue`（同名收款人选择用的卡）已经满足需要，前端不用新设计。
- 影响：
  - 「买第一个」从一步变成两步，现有测试和端到端用例里的序号申购要同步改成先点确认。
  - 申购的待确认解析结果和决定 1 的待接回申购是两个独立的会话键：`wealth_pick_pending` 和 `wealth_resume`。

## 接口与卡片契约

前后端并行开发以本节为准。字段改名或增删，要先改本节，再同步给对方。

### `GET /wealth/compare?codes=WM01,WM05,WM06`

- 需要登录；代码按传入顺序返回，这个顺序决定颜色 `--cmp-1..4`。
- 错误：代码不存在、少于 2 个或多于 4 个时返回 400，`{"detail": "中文说明"}`；未登录返回 401。

```json
{
  "codes": ["WM01", "WM05", "WM06"],
  "products": [
    {"code": "WM01", "name": "言行活钱宝（虚构）", "short": "活钱宝", "kind": "现金管理类",
     "risk_level": 1, "risk": "R1 低风险", "yield_label": "7日年化", "yield": "1.60%", "yield_bp": 160,
     "term": "随时赎回", "liquidity": "随时赎回，实时到账", "min_purchase": "1.00",
     "fit": {"ok": true, "text": "在你的承受范围内"}}
  ],
  "rows": [{"label": "产品类型", "values": ["现金管理类", "固收增强类", "混合类"]}],
  "audience": ["[随时要用、不想承担亏损的钱]", "…", "…"],
  "conclusion": "…",
  "profile": {"level": "C4 成长型", "level_num": 4, "valid": true, "expires_on": "2027-11-20"},
  "series": {
    "days": ["2025-11-28", "…", "2026-11-28"],
    "nav": {"WM01": [1.0000, "…"]},
    "cum_bp": {"WM01": [0, "…"]},
    "yield7d_bp": {"WM01": [160, "…"], "WM05": null},
    "per10k": {"WM01": [0.44, "…"], "WM05": null}
  },
  "periods": [{"label": "近1月", "days": 30, "bp": {"WM01": 13, "WM05": 20, "WM06": 41}}],
  "return_1y_bp": {"WM01": 165},
  "drawdown_1y_bp": {"WM01": 0},
  "disclaimer": "…", "source": "理财系统（模拟）", "as_of": "2026-11-28 10:32"
}
```

- `series` 共 366 个日期，以当日结尾。`cum_bp` 是相对区间首日的累计收益率，单位为基点。前端切换区间时，要以新区间的首日为基准重新计算，不能直接截取。
- 精度（2026-11-28 后端实现时补充，字段不变）：`nav` 保留 4 位小数；`cum_bp` 保留 2 位小数，用未取整的净值算；`yield7d_bp`、`periods[].bp`、`return_1y_bp`、`drawdown_1y_bp`、`yield_bp` 为整数基点；`per10k` 是每日万份收益，单位元，保留 4 位小数。阶段收益的天数为近1月 30、近3月 91、近6月 182、近1年 365。
- `fit.ok` 为 `null` 表示测评无效，此时 `text` 为「完成风险测评后可知」；为 `false` 时 `text` 为「超出你的风险承受能力，不能购买」。
- `rows` 与对话卡的 `rows` 同源，末行追加「适合人群」。

### `GET /wealth/products`

给「添加产品」弹层用，需要登录，返回全部产品，筛选在前端做：

```json
{"profile": {"level": "C4 成长型", "level_num": 4, "valid": true, "expires_on": "2027-11-20"},
 "items": [{"code": "WM01", "name": "言行活钱宝（虚构）", "short": "活钱宝", "aliases": ["活钱宝"], "kind": "现金管理类",
            "risk_level": 1, "risk": "R1 低风险", "term_days": 0, "term": "随时赎回",
            "min_purchase_fen": 100, "min_purchase": "1.00", "yield_label": "7日年化", "yield": "1.60%",
            "on_sale": true, "fit": {"ok": true, "text": "在你的承受范围内"}}]}
```

### 对话对比卡 `wealth_compare` 新增字段

在原有 `products / rows / conclusion / profile / reply / disclaimer / source / as_of` 之外，新增：

- `codes`：产品代码，顺序与 `products` 一致；「查看完整对比」用它拼出 `?compare=`。
- `audience`：适合人群，顺序同上。
- `short`：简称列表。
- `trend`：近 91 天累计收益率，结构为 `{"days": [...], "cum_bp": {"WM01": [...]}}`，供卡内小走势图使用。共 92 个点（当日往前 91 天到当日），`cum_bp` 以第一个点为基准，末值与 `periods` 里「近3月」一致。
- `profile` 在原有字段之外新增 `level_num`（与 `level_n` 相同，和接口一致）。

### 打开对比页

对话卡的「查看完整对比」和推荐卡的「对比所选」都只改网址，不直接操作对比页组件：

```js
const u = new URL(location.href)
u.searchParams.set('compare', codes.join(','))
history.pushState({}, '', u)
window.dispatchEvent(new PopStateEvent('popstate'))
```

`App.vue` 监听 `popstate`，读取 `?compare=`。有这个参数就打开对比页（值为空串时打开空对比页），没有就关闭对比页。

### 产品确认卡

复用 `clarify` 卡，结构见决定 7，前端不改 `ClarifyCard.vue`。

## Risks / Trade-offs

- [接回时会话已经变了，比如用户中途换了话题] → 只在测评确认成功的同一次 confirm 里接回，超过 30 分钟作废，而且只用一次。
- [新文案触发合规拦截，被显示为「已隐藏」] → 模板写完后跑一遍现有合规测试；被拦截的模板在测试里直接失败。
- [4 款时移动端表格过宽] → 按设计规范 §8 横向滚动，首列吸附；端到端测试截图检查 390 宽。
- [图表组件体积] → 用手写 SVG，不引入图表库，和设计稿的画法一致。
- [橙色、青绿色对比度低于 3:1] → 设计规范已经要求图例、直接标注和表格兜底，验收时逐条核对。

## Migration Plan

- 没有数据迁移。会话状态多了 `wealth_resume` 键，旧会话里没有这个键，不影响。
- 回退：把对比上限改回 3，去掉 confirm 挂点里的分派，前端隐藏对比页入口，就恢复到原有行为。
- 公网实例（REQ-0011）部署按现有流程，需要用户批准。
