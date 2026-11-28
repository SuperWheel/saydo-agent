# Tasks

## 1. 心愿罐和购物请求分流 〔后端｜3h〕

- [x] 1.1 在 `loop.handle_turn` 的预算分支和 `wealth.rule_turn` 的推荐追问兜底复用同一排除判定。用「心愿罐」及规划器已有的 `shopping_items`、`is_multi_step` 判断新业务，保留分支顺序。以 1.2、1.3 的卡片和状态断言验证。
  - `apps/api/app/agent/loop.py` 新增 `_other_business`（原话含「心愿罐」、`planner.shopping_items` 有宾语或 `planner.is_multi_step` 为真），传给 `wealth.budget_followup` 和 `wealth.rule_turn`；`handle_turn` 分支顺序与 `unknown` 门槛不变。
  - Codex 审查后补：逐分句看购物宾语（「…买双鞋，预算500，可以吗？」不再改理财预算）；含「用款日」的话不按下单判定（「用款日定在下个月15号」）。
  - 由 1.2、1.3 的卡片与状态断言验证，见下。
- [x] 1.2 在 `tests/test_planner.py` 用有效测评和可用心愿罐准备同会话推荐卡，再分别发送两句截图原话和「明天要用心愿罐里的钱给我爸订个蛋糕」。断言本轮返回对应计划卡、日期和心愿罐付款来源，生日买鞋仍为 3 步，本轮无理财推荐卡且原预算不变。新会话分别验证两条截图原话仍出买鞋计划卡。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_planner.py`
  - 新增 `test_wish_pot_shopping_after_wealth_recommendation`（买鞋、生日买鞋、订蛋糕三例）和 `test_wish_pot_shoes_in_new_session`（两条原话），断言计划卡、日期、心愿罐付款来源、生日买鞋 3 步、无理财推荐卡、`wealth_budget` 不变。
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_planner.py` → 57 passed。
- [x] 1.3 在 `tests/test_planner.py` 覆盖待补拟投额时改说「后天要用钱给我妈买双鞋，预算 500」，验证购物计划用 500 元预算，旧理财预算不变。覆盖开启模型的路径，以假模型或规则回退验证直接进入规划器。在同会话看过推荐后发送「后天要用钱，给我妈转 500」，断言走原转账流程，且无理财推荐卡。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_planner.py`
  - 新增 `test_shoe_budget_during_wealth_amount_followup`（待补拟投额时买鞋，购物预算 50000 分，理财预算不变）、`test_llm_plans_wish_pot_shoes_after_wealth_recommendation`（假模型超时后规则回退进规划器）、`test_transfer_after_wealth_recommendation`（转账确认卡 500 元，无理财推荐卡）。
  - 转账用例用「给我妈转500」。「转 500」带空格时现有解析只追问「要转多少钱？」，新旧会话一致，属原有行为，未在本变更处理。
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_planner.py` → 57 passed。

## 2. 理财用款日和预算补充 〔后端｜3h｜前置 1〕

- [x] 2.1 收紧 `budget_followup` 对明确预算话术和待答预算缺项的判定，沿用 `_chat_budget` 合并预算。用款日沿用现有 `_use_date` 解析，不新增日期口径。以 2.2、2.3 的卡片字段和状态断言验证。
  - `apps/api/app/tools/wealth.py` 的 `budget_followup` 收紧：只认 `kind=wealth, op=recommend` 的追问；排除其他业务；逐分句认有效保留额、拟投额（无追问时「预算」须有理财词）、含「用款日」或「要用钱／用钱／用款」的日期分句；追问时整句裸金额或日期短答。合并沿用 `_chat_budget`，日期沿用 `_use_date`。
  - Codex 审查后补：「后天要用这笔钱」「这笔钱半年内要用」算用款日；追问时裸日期只在缺用款日时接收；「产品」不再算理财词。
  - 由 2.2、2.3 的卡片字段和状态断言验证，见下。
- [x] 2.2 在 `tests/test_wealth.py` 覆盖推荐卡后的「用款日改到下个月15号」「后天要用钱」「保留 8000，拟投 3000」。断言卡片用更新后的条件重筛，其他预算字段保持原值。复跑同文件的明确日期、到账期和费用筛选用例。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`
  - 新增 `test_completed_recommendation_refilters_after_budget_changes`，三句依次重筛，断言 `need_on`、`retain_fen`、`amount_fen` 与未改字段。
  - 审查后补 `test_use_date_phrasings_refilter_completed_recommendation`（「用款日定在下个月15号」「后天要用这笔钱」「这笔钱半年内要用」）。
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py` → 114 passed（含原明确日期、到账期和费用筛选用例）。
- [x] 2.3 在 `tests/test_wealth_budget_suggest.py` 构造只缺拟投额的预算卡，同会话答「5000」后断言拟投 5000 元且已完成筛选。覆盖一条待补日期时的日期短答、一条无追问时的泛指改期「改到后天」和一条已有其他业务追问时的预算状态保护，复跑现有「须留0元」和预算卡提交用例。增量命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_budget_suggest.py`
  - 新增 `test_bare_amount_completes_pending_wealth_budget`（答「5000」）、`test_bare_date_completes_pending_wealth_budget`（答「后天」）、`test_unrelated_followup_preserves_wealth_budget`（无追问「改到后天」、转账金额追问时「后天要用钱」均不改预算、不出推荐卡）。
  - 审查后补购物问句、「这款电子产品预算500」两例，以及 `test_unrelated_date_keeps_filled_use_date_while_amount_pending`（缺拟投额时「把会议改到后天」不改用款日）。
  - 合并跑 `tests/test_wealth.py tests/test_wealth_budget_suggest.py` → 136 passed（含「须留0元」和预算卡提交用例）。

## 3. 多轮对话回归评测 〔测试｜2h｜前置 1,2〕

- [x] 3.1 在 `apps/api/evals/regression.yaml` 增加两条截图原话的同会话和新会话用例、先看推荐后订蛋糕的用例，以及四条理财预算补充用例。新增用例 ID 统一使用 `mt-budget-routing-` 前缀。购物断言 `plan.create` 和 `plan`，理财断言 `wealth.recommend` 和 `wealth_recommend`。在等待拟投额的用例中只预填保留额和日期。在评测临时库为涉及理财预算的用例准备有效测评，并验证铺垫轮已返回预期推荐卡或预算追问卡，避免过期测评绕开预算分流。用 `cd apps/api && uv run python scripts/llm_eval.py mt-budget-routing-` 逐条核对结果。
  - 新增 9 条 `mt-budget-routing-` 用例；`scripts/llm_eval.py` 加可选字段 `valid_risk_profile`、`funded_wish_pot`（评测临时库准备有效测评与有余额的心愿罐）和 `setup_wealth_budget`（核对铺垫轮推荐卡或预算追问卡），其他用例行为不变。
  - `cd apps/api && SAYDO_ENV_FILE=/Users/leeyl/Project/Bank_AGI/.env uv run python scripts/llm_eval.py mt-budget-routing-` → glm-5.3-flash，7 条铺垫轮全部通过，意图准确率 100%（9/9），出卡正确率 100%（9/9）；审查修复后复跑结果相同。
- [x] 3.2 跑预算、规划和单步购物的合并增量回归，核对跨场景请求、理财追问与现有购物能力正常。命令为 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_wealth_budget_suggest.py tests/test_planner.py tests/test_shopping.py`
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py tests/test_wealth_budget_suggest.py tests/test_planner.py tests/test_shopping.py` → 239 passed（审查修复后）。
  - 相邻用例 `tests/test_wealth_resume.py tests/test_wealth_demonstrative.py tests/test_wealth_pick_confirm.py tests/test_wealth_compare.py tests/test_llm_loop.py tests/test_plan.py tests/test_plan_generic.py tests/test_plan_open_goods.py tests/test_pot_ux.py` → 428 passed。

## 4. 安卓 App 演示验收 〔产品｜1h｜前置 3〕

- [x] 4.1 在修复版部署到 `saydo.leeyl.de` 后，用安卓 App 真机在同一会话先完成理财推荐筛选，再发送「后天要用心愿罐的钱给我妈妈买一双鞋」。核对本轮出买鞋计划卡、日期为后天、付款来源为心愿罐，且没有新增理财推荐卡。接着发送生日买鞋原句，核对仍出 3 步计划卡。记录版本、时间和前后两轮截图。
  - 证据：需求负责人 Leeyl 于 2026-11-29 在 saydo.leeyl.de（main f502f56，前端 index-CVc70bd3.js）用安卓 App 真机验收，口头确认通过

## 跟进

- `_chat_budget` 整句重解析：路由按分句放行后，合并仍读整句，「今天发工资，后天用款」会取今天；「保留0,拟投3,000」半角逗号紧跟 0 时保留额解析为空。属原有合并逻辑，未在本变更处理。
- 「给我妈转 500」金额前带空格时，转账只追问金额，属原有解析问题。
- 真机复测后在 REQ-0018 留存验收记录。按实测话术记录漏接的预算表达或仍被误收的其他业务表达。
