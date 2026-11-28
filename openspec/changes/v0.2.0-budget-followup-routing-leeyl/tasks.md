# Tasks

## 1. 心愿罐和购物请求分流 〔后端｜3h〕

- [ ] 1.1 在 `loop.handle_turn` 的预算分支和 `wealth.rule_turn` 的推荐追问兜底复用同一排除判定。用「心愿罐」及规划器已有的 `shopping_items`、`is_multi_step` 判断新业务，保留分支顺序。以 1.2、1.3 的卡片和状态断言验证（未执行：待实施）。
- [ ] 1.2 在 `tests/test_planner.py` 用有效测评和可用心愿罐准备同会话推荐卡，再分别发送两句截图原话和「明天要用心愿罐里的钱给我爸订个蛋糕」。断言本轮返回对应计划卡、日期和心愿罐付款来源，生日买鞋仍为 3 步，本轮无理财推荐卡且原预算不变。新会话分别验证两条截图原话仍出买鞋计划卡。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_planner.py`（未执行：待补用例）。
- [ ] 1.3 在 `tests/test_planner.py` 覆盖待补拟投额时改说「后天要用钱给我妈买双鞋，预算 500」，验证购物计划用 500 元预算，旧理财预算不变。覆盖开启模型的路径，以假模型或规则回退验证直接进入规划器。在同会话看过推荐后发送「后天要用钱，给我妈转 500」，断言走原转账流程，且无理财推荐卡。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_planner.py`（未执行：待补用例）。

## 2. 理财用款日和预算补充 〔后端｜3h｜前置 1〕

- [ ] 2.1 收紧 `budget_followup` 对明确预算话术和待答预算缺项的判定，沿用 `_chat_budget` 合并预算。用款日沿用现有 `_use_date` 解析，不新增日期口径。以 2.2、2.3 的卡片字段和状态断言验证（未执行：待实施）。
- [ ] 2.2 在 `tests/test_wealth.py` 覆盖推荐卡后的「用款日改到下个月15号」「后天要用钱」「保留 8000，拟投 3000」。断言卡片用更新后的条件重筛，其他预算字段保持原值。复跑同文件的明确日期、到账期和费用筛选用例。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`（未执行：待补用例）。
- [ ] 2.3 在 `tests/test_wealth_budget_suggest.py` 构造只缺拟投额的预算卡，同会话答「5000」后断言拟投 5000 元且已完成筛选。覆盖一条待补日期时的日期短答、一条无追问时的泛指改期「改到后天」和一条已有其他业务追问时的预算状态保护，复跑现有「须留0元」和预算卡提交用例。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_budget_suggest.py`（未执行：待补用例）。

## 3. 多轮对话回归评测 〔测试｜2h｜前置 1,2〕

- [ ] 3.1 在 `apps/api/evals/regression.yaml` 增加两条截图原话的同会话和新会话用例、先看推荐后订蛋糕的用例，以及四条理财预算补充用例。新增用例 ID 统一使用 `mt-budget-routing-` 前缀。购物断言 `plan.create` 和 `plan`，理财断言 `wealth.recommend` 和 `wealth_recommend`。在等待拟投额的用例中只预填保留额和日期。在评测临时库为涉及理财预算的用例准备有效测评，并验证铺垫轮已返回预期推荐卡或预算追问卡，避免过期测评绕开预算分流。用 `cd apps/api && uv run python scripts/llm_eval.py mt-budget-routing-` 逐条核对结果（未执行：待补评测用例与评测数据设置）。
- [ ] 3.2 跑预算、规划和单步购物的合并增量回归，核对跨场景请求、理财追问与现有购物能力正常。命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_wealth_budget_suggest.py tests/test_planner.py tests/test_shopping.py`（未执行：待实现和补用例）。

## 4. 安卓 App 演示验收 〔产品｜1h｜前置 3〕

- [ ] 4.1 在修复版部署到 `saydo.leeyl.de` 后，用安卓 App 真机在同一会话先完成理财推荐筛选，再发送「后天要用心愿罐的钱给我妈妈买一双鞋」。核对本轮出买鞋计划卡、日期为后天、付款来源为心愿罐，且没有新增理财推荐卡。接着发送生日买鞋原句，核对仍出 3 步计划卡。记录版本、时间和前后两轮截图（未执行：待修复版部署）。

## 跟进

- 真机复测后在 REQ-0018 留存验收记录。按实测话术记录漏接的预算表达或仍被误收的其他业务表达。
