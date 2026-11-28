# Tasks

## 1. 已购理财卡设计稿 〔设计｜4h〕

- [x] 1.1 按[言行 SayDo 设计系统](https://claude.ai/artifact/X9znpt11udu5wXZErxDpbN)出移动端设计稿，标注卡头方案 C、七档字号、品牌红的使用位置和三项操作的样式。
  - 证据：设计稿画布 https://claude.ai/artifact/YbZZNPDyV3eiatYRD1kWhM（Version 4，2026-11-29），画布右侧五条标注写明卡头方案 C、七档字号、品牌红位置和按钮规格。
- [x] 1.2 在设计稿中展示四笔持仓及顶部四项汇总、封闭期到期日及赎回置灰、停售及复购置灰、空态推荐入口和详情弹层入口。
  - 证据：同一画布三张画板「1 四笔持仓（含封闭期、停售）」「2 空仓」「3 点「查看详情」打开产品详情」。
- [x] 1.3 由用户确认设计稿，记录确认的稿件版本和日期，确认后才进入前端开发。
  - 证据：2026-11-29 用户确认第 8 版（经四轮批注：删卡底估算说明和风险提示、删停售说明句、三项操作改为底部操作条、持仓块改浅灰底加「持仓明细（N 笔）」小标题、保留数据来源行）；第 9 版只把「封闭中」标签改为白底，避免和灰底持仓块同色。画布 https://claude.ai/artifact/YbZZNPDyV3eiatYRD1kWhM

## 2. 已购理财意图与推荐分流 〔后端｜3h〕

- [x] 2.1 扩充 `_WM_HOLDINGS` 的已购查询表达，按现有顺序在 `_WM_RECOMMEND` 前命中，复用 `wealth:holdings` 的确定性工作流。
  - 证据：`_WM_HOLDINGS` 增加 `(?:已[买购]|已经买了|买过)(?:的|哪些)?理财|买了哪些理财`，判断顺序未改。
- [x] 2.2 在 `test_wealth.py` 和 `test_workflow.py` 补规则及工作流用例，覆盖规格所列八句已购说法、三句推荐说法及明确申购和赎回的反例。断言已购只出持仓卡、明确已购工作流不调模型，推荐问法在测评和预算齐备时仍出推荐卡。
  - 命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_workflow.py`
  - 说明：规则和工作流用例都写在 `test_workflow.py`（`test_wealth_holdings_is_workflow`、`test_wealth_recommendation_with_budget`、`test_named_wealth_transaction_is_workflow`、`test_wealth_query_and_transaction_rule_intents` 等），`test_wealth.py` 由并行的 REQ-0017 修改，本变更不改它。
  - 证据：2026-11-29 `uv run pytest -q tests/test_workflow.py` 115 passed；`tests/test_wealth.py tests/test_wealth_compare.py tests/test_wealth_demonstrative.py tests/test_wealth_budget_suggest.py` 201 passed。

## 3. 持仓数据与交易入口 〔后端｜6h〕

- [x] 3.1 为 `wealth_holdings` 逐笔补产品代码、是否可赎回、到期日和在售状态。使用当前用户持仓及产品状态组成输出，保留现有估值、汇总和 `scrub`。
  - 证据：`_lot` 与 `holdings()` 逐笔输出 `code`、`redeemable`、`matures_on`（封闭期内为到期日，否则 null）、`on_sale`。
- [x] 3.2 在 `_selection_turn` 接入按产品代码发起的赎回，沿用 `propose_redeem` 的金额或「全部」追问、同款批次计算和后端校验。复购复用不带金额的 `wealth_buy`，在发起时校验销售状态，沿用 `subscribe_flow` 和测评接回。
  - 证据：新增 `redeem_from_card`（校验产品存在和本人持仓，按产品代码调用 `propose_redeem`），`_selection_turn` 增加 `wealth_redeem` 分支；赎回追问与 `_pick_product` 改用确切产品代码，避免别名重叠；`subscribe_flow` 在问卷和金额追问前先拦停售，测评接回后再查一次。
- [x] 3.3 在 `test_wealth.py` 验证四笔持仓汇总、封闭期到期日、空仓、停售字段、本人持仓隔离和合规过滤。验证按指定产品追问赎回金额、输入金额或「全部」后才出确认卡，同款「全部」仅含可赎回批次，未知、已清仓或全封闭的产品不能办理，停售时复购被拒绝。
  - 命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_holdings_card.py tests/test_wealth.py`
  - 说明：持仓卡和卡片入口的用例放在新文件 `test_wealth_holdings_card.py`，避免与 REQ-0017 修改 `test_wealth.py` 冲突。
  - 证据：2026-11-29 `uv run pytest -q tests/test_wealth_holdings_card.py tests/test_wealth_resume.py tests/test_wealth.py` 148 passed。
- [x] 3.4 在 `test_wealth.py` 和 `test_wealth_resume.py` 验证同款复购且不沿用旧金额、测评过期或缺失时先答问卷后接回同款、风险等级超限被拦截、申购确认卡含风险揭示。对赎回及复购断言点按钮、点确认、只通过一个验证因子时均无交易入账，两项验证都通过后才执行。
  - 命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_holdings_card.py tests/test_wealth_resume.py`
  - 证据：`test_card_trade_only_executes_after_both_factors` 覆盖赎回和复购在点按钮、点确认、只过人脸或只过短信时持仓与余额不变；`test_wealth_resume.py` 追加 `test_repurchase_card_resumes_same_product_without_amount`、`test_repurchase_card_rechecks_sale_after_assessment`。2026-11-29 理财相关全部文件复跑 `uv run pytest -q tests/test_wealth*.py tests/test_workflow.py tests/test_redemption_guidance.py` 407 passed。

## 4. 已购理财卡交互 〔前端｜6h｜前置 1,2,3〕

- [x] 4.1 按用户确认的设计稿改版 `WealthHoldingsCard.vue`，保留汇总、逐笔收益、状态及来源展示。支持封闭期赎回置灰并写到期日、停售复购置灰并标明原因、空仓时主动点击看推荐，以及旧卡的数据展示。
  - 证据：`WealthHoldingsCard.vue` 按第 9 版设计稿改版：卡头 risk-green 图标加白底「自动查询」标签；2×2 汇总数值 20/700；「持仓明细（N 笔）」小标题；每笔浅灰底圆角 12 无描边、底部三等分操作条；封闭期赎回 disabled 并写「封闭期至 到期日，到期前不能赎回」；停售复购格显示「已停售」并 disabled；底部只保留数据来源行；空仓显示空框和「去看推荐产品」；无 code 的旧卡只展示数据、不出操作条。2026-11-29 Playwright 实际渲染截图与设计稿对照一致。
  - 证据：Codex 审查后修了 5 处：详情弹层按产品代码重建，避免先开产品的晚到响应覆盖后开产品；旧卡没有 matures_on 时状态标签原样显示「封闭中，… 到期」；三个操作按钮的读屏名称带产品名；详情一致性用例去掉带分钟的来源行再比较；空仓用例改为断言出问卷且没有推荐卡。修后 Playwright 8 passed、`npm test` 50 pass、构建成功。连点时第二次选择在 sending 期间未发出、详情弹层焦点管理两条与推荐卡共用 App.vue 和弹层组件，属于已有问题，列入跟进。
- [x] 4.2 在可用行经 `select` 事件发起赎回或复购。用行上产品代码打开 `WealthProductSheet` 并连接现有申购事件。
  - 证据：赎回 emit `select` `{type:'wealth_redeem', code}`，复购 `{type:'wealth_buy', code}` 不带金额，查看详情用 `van-popup` 打开 `WealthProductSheet`，其 `buy` 事件与推荐卡相同；select 另带 `detail`（赎回为市值、复购为风险等级），因为 `App.vue::onSelect` 会把 detail 显示在用户气泡里，缺省会显示 undefined。
- [x] 4.3 在 `wealth-flow.spec.js` 验证赎回金额追问、确认及两项验证，复购金额追问、测评接回、风险揭示和两项验证；验证封闭期和停售按钮不可点击，空仓仅在点击入口后进入推荐。
  - 命令 `cd apps/web && npx playwright test e2e/wealth-flow.spec.js`
  - 证据：新增「REQ-0016 持仓卡赎回…」「REQ-0016 持仓卡复购…」「REQ-0016 持仓卡：封闭期不能赎回、停售不能复购…」「REQ-0016 空仓…」四个用例；种子没有停售持仓和空仓用户，这两项用 `page.route` 改写持仓卡响应（on_sale=false、items=[]），并断言点不可用按钮不会发 /api/chat。
- [x] 4.4 在 `wealth.spec.js` 验证从持仓和推荐打开同一产品时详情内容一致、详情仍能用本人填写的金额发起申购，以及推荐卡原有筛选行为正常。
  - 命令 `cd apps/web && npx playwright test e2e/wealth.spec.js`
  - 证据：新增「REQ-0016 持仓卡与推荐卡打开同一产品详情内容一致，详情里填金额能发起申购」；种子持仓排不进推荐前三，用 `page.route` 把推荐卡第一款换成 WM01，两个弹层都向真实后端取详情并比较整段文字；原有推荐卡筛选用例继续通过。2026-11-29 `E2E_API_PORT=8792 E2E_WEB_PORT=5192 npx playwright test e2e/wealth-flow.spec.js e2e/wealth.spec.js` 8 passed；`npm test` 50 pass；`npm run build` 成功。

## 5. 已购与推荐路径回归 〔测试｜3h｜前置 2,3,4〕

- [x] 5.1 在 `apps/api/evals/regression.yaml` 加入规格中的已购问法和三句推荐问法。断言已购调用 `wealth.holdings` 并出 `wealth_holdings`；推荐调用 `wealth.recommend`，过期测评种子下应先出问卷，测评与预算齐备的推荐卡由后端集成测试验证。三项点击路径由 Playwright 覆盖。
  - 证据：`regression.yaml` 理财段新增 wealth-20～wealth-30（八句已购、三句推荐），id 不重复（183 个）。
- [x] 5.2 汇总验收回归，复跑已购、推荐、空仓、封闭期、停售、测评接回及强验证用例，记录命令、结果和适用的数据条件。
  - 后端命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_workflow.py tests/test_wealth_resume.py`
  - 前端命令 `cd apps/web && npx playwright test e2e/wealth-flow.spec.js e2e/wealth.spec.js`
  - 证据（2026-11-29，演示种子数据：三笔持仓含一笔封闭期、测评已过期；停售和空仓用 Playwright 改写响应）：后端 `uv run pytest -q tests/test_wealth*.py tests/test_workflow.py tests/test_redemption_guidance.py` 407 passed（前端改动后后端无变化）；前端 `npx playwright test e2e/wealth-flow.spec.js e2e/wealth.spec.js` 8 passed。全量回归留到合并到 main 前由主会话跑一次。

## 6. 安卓 App 已购理财办理验收 〔产品｜2h｜前置 5〕

- [x] 6.1 由用户在该版本部署到 `saydo.leeyl.de` 后用安卓 App 真机发送「我已买理财产品」，核对持仓卡、汇总和状态，验证空仓入口与三句推荐问法，保存截图。
  - 证据：需求负责人 Leeyl 于 2026-11-29 在 saydo.leeyl.de（main f502f56，前端 index-CVc70bd3.js）用安卓 App 真机验收，口头确认通过
- [x] 6.2 由用户在安卓 App 依次点赎回、复购、查看详情，核对产品、金额追问、确认卡和人脸加短信模拟验证；复测封闭期、停售和测评过期接回，记录版本、设备、截图和结果。
  - 证据：需求负责人 Leeyl 于 2026-11-29 在 saydo.leeyl.de（main f502f56，前端 index-CVc70bd3.js）用安卓 App 真机验收，口头确认通过

## 跟进

- `App.vue::onSelect` 在回复未到时仍把第二次卡片选择加进对话但不发送（推荐卡、持仓卡共有），需要统一按 sending 拦截。
- 产品详情弹层打开后焦点留在被遮住的按钮上、关闭图标不响应键盘（推荐卡、持仓卡共有），需要在弹层组件统一处理。
