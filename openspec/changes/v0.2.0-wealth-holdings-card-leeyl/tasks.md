# Tasks

## 1. 已购理财卡设计稿 〔设计｜4h〕

- [ ] 1.1 按[言行 SayDo 设计系统](https://claude.ai/artifact/X9znpt11udu5wXZErxDpbN)出移动端设计稿，标注卡头方案 C、七档字号、品牌红的使用位置和三项操作的样式。
- [ ] 1.2 在设计稿中展示四笔持仓及顶部四项汇总、封闭期到期日及赎回置灰、停售及复购置灰、空态推荐入口和详情弹层入口。
- [ ] 1.3 由用户确认设计稿，记录确认的稿件版本和日期，确认后才进入前端开发。（未执行：等待出稿和用户确认）

## 2. 已购理财意图与推荐分流 〔后端｜3h〕

- [ ] 2.1 扩充 `_WM_HOLDINGS` 的已购查询表达，按现有顺序在 `_WM_RECOMMEND` 前命中，复用 `wealth:holdings` 的确定性工作流。
- [ ] 2.2 在 `test_wealth.py` 和 `test_workflow.py` 补规则及工作流用例，覆盖规格所列八句已购说法、三句推荐说法及明确申购和赎回的反例。断言已购只出持仓卡、明确已购工作流不调模型，推荐问法在测评和预算齐备时仍出推荐卡。
  - 命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_workflow.py`

## 3. 持仓数据与交易入口 〔后端｜6h〕

- [ ] 3.1 为 `wealth_holdings` 逐笔补产品代码、是否可赎回、到期日和在售状态。使用当前用户持仓及产品状态组成输出，保留现有估值、汇总和 `scrub`。
- [ ] 3.2 在 `_selection_turn` 接入按产品代码发起的赎回，沿用 `propose_redeem` 的金额或「全部」追问、同款批次计算和后端校验。复购复用不带金额的 `wealth_buy`，在发起时校验销售状态，沿用 `subscribe_flow` 和测评接回。
- [ ] 3.3 在 `test_wealth.py` 验证四笔持仓汇总、封闭期到期日、空仓、停售字段、本人持仓隔离和合规过滤。验证按指定产品追问赎回金额、输入金额或「全部」后才出确认卡，同款「全部」仅含可赎回批次，未知、已清仓或全封闭的产品不能办理，停售时复购被拒绝。
  - 命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`
- [ ] 3.4 在 `test_wealth.py` 和 `test_wealth_resume.py` 验证同款复购且不沿用旧金额、测评过期或缺失时先答问卷后接回同款、风险等级超限被拦截、申购确认卡含风险揭示。对赎回及复购断言点按钮、点确认、只通过一个验证因子时均无交易入账，两项验证都通过后才执行。
  - 命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_wealth_resume.py`

## 4. 已购理财卡交互 〔前端｜6h｜前置 1,2,3〕

- [ ] 4.1 按用户确认的设计稿改版 `WealthHoldingsCard.vue`，保留汇总、逐笔收益、状态及来源展示。支持封闭期赎回置灰并写到期日、停售复购置灰并标明原因、空仓时主动点击看推荐，以及旧卡的数据展示。
- [ ] 4.2 在可用行经 `select` 事件发起赎回或复购。用行上产品代码打开 `WealthProductSheet` 并连接现有申购事件。
- [ ] 4.3 在 `wealth-flow.spec.js` 验证赎回金额追问、确认及两项验证，复购金额追问、测评接回、风险揭示和两项验证；验证封闭期和停售按钮不可点击，空仓仅在点击入口后进入推荐。
  - 命令 `cd apps/web && npx playwright test e2e/wealth-flow.spec.js`
- [ ] 4.4 在 `wealth.spec.js` 验证从持仓和推荐打开同一产品时详情内容一致、详情仍能用本人填写的金额发起申购，以及推荐卡原有筛选行为正常。
  - 命令 `cd apps/web && npx playwright test e2e/wealth.spec.js`

## 5. 已购与推荐路径回归 〔测试｜3h｜前置 2,3,4〕

- [ ] 5.1 在 `apps/api/evals/regression.yaml` 加入规格中的已购问法和三句推荐问法。断言已购调用 `wealth.holdings` 并出 `wealth_holdings`；推荐调用 `wealth.recommend`，过期测评种子下应先出问卷，测评与预算齐备的推荐卡由后端集成测试验证。三项点击路径由 Playwright 覆盖。
- [ ] 5.2 汇总验收回归，复跑已购、推荐、空仓、封闭期、停售、测评接回及强验证用例，记录命令、结果和适用的数据条件。
  - 后端命令 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_workflow.py tests/test_wealth_resume.py`
  - 前端命令 `cd apps/web && npx playwright test e2e/wealth-flow.spec.js e2e/wealth.spec.js`

## 6. 安卓 App 已购理财办理验收 〔产品｜2h｜前置 5〕

- [ ] 6.1 由用户在该版本部署到 `saydo.leeyl.de` 后用安卓 App 真机发送「我已买理财产品」，核对持仓卡、汇总和状态，验证空仓入口与三句推荐问法，保存截图。（未执行：等待部署和真机验收）
- [ ] 6.2 由用户在安卓 App 依次点赎回、复购、查看详情，核对产品、金额追问、确认卡和人脸加短信模拟验证；复测封闭期、停售和测评过期接回，记录版本、设备、截图和结果。（未执行：等待部署和真机验收）

## 跟进

- 暂无。
