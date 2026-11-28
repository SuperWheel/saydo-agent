# Tasks

## 1. 识别本人持仓的赎回简称 〔后端｜4h〕
- [x] 1.1 在 `propose_redeem` 的精确匹配未命中分支增加持仓简称识别，按系列名、期限和完整期数号匹配。唯一命中时确认卡使用产品全名。已持有产品的全名、别名和 WM 代码沿用现有路径。
  - `apps/api/app/tools/wealth.py` 新增 `_redeem_fuzzy_hits`：精确匹配返回 `product_not_found` 且持仓非空时，按「言行+系列+期限+期数号（虚构）」拆分本人持仓，原话中系列名后的期限、期数号各自完整一致才算命中；`propose_redeem` 的赎回主体抽成 `_redeem_product` 供直接命中和点选共用
  - 测试 `test_redeem_short_name_matches_whole_issue`、`test_redeem_exact_name_alias_and_code`（tests/test_wealth.py）；`cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py` 125 passed（2026-11-29）
- [x] 1.2 在赎回金额提取和来源校验中排除产品期限与期数，覆盖整句和模型参数两种输入。金额来自原话，未给金额时复用追问，明确全赎时沿用全赎行为。
  - 新增 `_redeem_amount_source`、`_redeem_amount_in`：在 `_clean` 之后再屏蔽 `\d+天`、`\d+号`；`rule_turn` 赎回分支和 `_redeem_product` 的金额来源校验改用它们，全赎沿用 `_ALL`
  - 测试 `test_redeem_term_and_issue_prompt_for_amount`（tests/test_wealth.py）、`test_model_redeem_rejects_issue_number_as_amount`（tests/test_wealth_pick_confirm.py）
- [x] 1.3 在 `tests/test_wealth.py` 补截图原话「灵泉日开9号赎回100元」、省略期限的「赎回灵泉9号 100」、9 号与 19 号并存、无金额时追问再补答、数字期限与期数都不算金额，以及全名、别名、代码的回归。断言确认卡产品全名和「赎回金额」一栏。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`。
  - tests/test_wealth.py 新增 `test_redeem_short_name_matches_whole_issue`（截图原话、省略期限、9 号与 19 号并存）、`test_redeem_term_and_issue_prompt_for_amount`（无金额追问再补答、稳享90天5号不算金额）、`test_redeem_exact_name_alias_and_code`，断言「产品」全名与「赎回金额」¥100.00
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py` 125 passed（2026-11-29）

## 2. 从澄清卡点选并接回赎回 〔后端｜4h｜前置 1〕
- [x] 2.1 复用 `clarify_card`。多款命中时展示全部命中项，零命中时展示全部可赎回的本人持仓，均按产品显示全名和可赎回金额。无持仓时保留原提示。Web 和安卓 App 复用现有通用澄清卡，无前端改造任务。
  - 新增 `_redeem_pick`：多款命中逐款列全名和「可赎回约 X 元」，全封闭的命中项写「可赎回 0.00 元（封闭中，到期日）」；零命中列全部有可赎回批次的本人持仓，无可选项回「你目前没有可以赎回的理财持仓。」；复用 `clarify_card`，前端未改
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py` 125 passed（2026-11-29）
- [x] 2.2 通过 `wealth_pick_confirm` 的赎回分支恢复暂存的原话和金额，校验会话、时限和候选代码，并一次性消费暂存。点选后重新检查持仓与可赎回金额，再接回原确认卡或金额追问。
  - `pick_confirm_turn` 开头新增 `op == "redeem"` 分支：锁会话、核对 pid、一次性消费 `wealth_redeem_pick_pending`、30 分钟时限、代码须在候选内，再按本人当前持仓调用 `_redeem_product`，金额取暂存原话；已不持有时返回提示不出卡
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_pick_confirm.py` 64 passed（2026-11-29）
- [x] 2.3 在 `tests/test_wealth.py` 补多款命中、仅持有 19 号时请求 9 号、零命中列满五款以上可赎回持仓、零命中且全在封闭期、空持仓和封闭期回归。用本人和另一用户分别持仓的样本验明候选归属。更新 `test_redeem_closed_product_refused` 中未持有产品的旧提示预期，保留封闭期拦截断言。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`。
  - tests/test_wealth.py 新增 `test_redeem_series_clarifies_each_product_with_available_value`、`test_redeem_term_clarification_counts_only_open_lots`、`test_redeem_missing_issue_offers_all_redeemable_holdings`、`test_redeem_no_match_lists_every_redeemable_product_of_current_user`（本人与另一用户分别持仓）、`test_redeem_no_match_without_available_holdings`；`test_redeem_closed_product_refused` 只改未持有提示的预期，保留封闭期断言
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py` 125 passed（2026-11-29）
- [x] 2.4 在 `tests/test_wealth_pick_confirm.py` 补多款及零命中后点选保留 100 元、无金额点选后追问、伪造代码或金额、跨会话、过期、重复点选和点选前持仓变化。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_pick_confirm.py`。
  - tests/test_wealth_pick_confirm.py 新增 9 条：`test_redeem_multi_hit_pick_uses_original_amount`、`test_redeem_zero_hit_pick_uses_original_amount`、`test_redeem_pick_without_amount_asks_then_resumes`、`test_redeem_pick_rejects_code_outside_candidates`、`test_redeem_pick_ignores_client_amount`、`test_redeem_pick_cannot_cross_sessions`、`test_redeem_pick_expires_after_thirty_minutes`、`test_redeem_pick_replay_creates_only_one_action`、`test_redeem_pick_rechecks_holding_before_proposing`
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_pick_confirm.py` 64 passed（2026-11-29）
- [x] 2.5 在 `tests/test_wealth.py` 覆盖简称或点选出卡后取消、确认后只通过人脸时持仓不变、再通过短信后才执行。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`。
  - tests/test_wealth.py 新增 `test_redeem_short_name_cancel_preserves_holding`、`test_redeem_picked_product_executes_after_face_and_sms`（只过人脸时余额与份额不变，短信通过后才执行）
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py` 125 passed（2026-11-29）

## 3. 验证模型工具路径和评测集 〔测试｜3h｜前置 2〕
- [x] 3.1 在 `tests/test_wealth_pick_confirm.py` 用现有假模型夹具触发 `wealth.redeem_propose`，覆盖传入「灵泉9号」和原话 100 元、金额误传期数、多款命中时模型不能代选，以及申购和对比的既有点选。安排用例实际经过工具网关。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_pick_confirm.py`。
  - tests/test_wealth_pick_confirm.py 新增 `test_model_redeem_accepts_short_name_and_user_amount`、`test_model_redeem_rejects_issue_number_as_amount`、`test_model_redeem_cannot_choose_for_ambiguous_user`、`test_model_redeem_same_batch_cannot_bypass_pick`，用假模型夹具并核对工具网关审计；既有申购、对比点选用例同文件通过
  - 审查修复后补 `test_model_redeem_cannot_swap_user_product`、`test_model_redeem_all_is_ignored_for_pick`、`test_redeem_amount_masks_series_name_and_unknown_code`、`test_redeem_issue_with_preceding_space_matches_whole_number`、`test_model_redeem_continue_reissues_pick_and_expires_old_pid`、`test_redeem_zero_hit_pick_retires_previous_amount_question`：用户原话说了产品时以原话为准，未点的赎回澄清卡在后续轮次重出，系列名与未知代码不读成金额，期数号前可有空格，出卡时作废旧金额追问
  - `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_pick_confirm.py` 64 passed（2026-11-29）
- [x] 3.2 在 `apps/api/evals/regression.yaml` 追加 `wealth-redeem-fuzzy-` 用例，覆盖截图原话、简称省略期限、多款命中、未命中、全名和别名。现有评测种子没有灵泉持仓，通过评测临时库的用例夹具按需准备灵泉 9 号（WM016）和 19 号（WM026），保留默认种子。使用现有评测脚本 `cd apps/api && uv run python scripts/llm_eval.py wealth-redeem-fuzzy-`，逐条核对工具和 `confirm/RED` 或 `clarify` 出卡结果。点选续接、金额和持仓归属由前述 pytest 用例验证。
  - `apps/api/evals/regression.yaml` 追加 `wealth-redeem-fuzzy-1`～`6`；`apps/api/scripts/llm_eval.py` 新增可选字段 `holdings`（`_add_holdings`，按种子算法为演示用户追加 WM016、WM026），默认种子不变
  - `cd apps/api && SAYDO_ENV_FILE=<仓库根>/.env uv run python scripts/llm_eval.py wealth-redeem-fuzzy-`（glm-5.3-flash）意图准确率 6/6、出卡正确率 6/6；6 条都走规则工作流，未经模型工具调用，模型工具路径由 3.1 的 pytest 覆盖

## 4. 复测安卓 App 赎回场景 〔产品｜1h｜前置 3〕
- [x] 4.1 在目标版本部署到 `saydo.leeyl.de` 后，用持有足额言行灵泉日开9号的演示账号在安卓 App 真机发送「灵泉日开9号赎回100元」，核对一轮返回显示产品全名和 100.00 元赎回金额的确认卡，截图记录版本、操作和结果。
  - 证据：需求负责人 Leeyl 于 2026-11-29 在 saydo.leeyl.de（main f502f56，前端 index-CVc70bd3.js）用安卓 App 真机验收，口头确认通过

## 跟进

- 将增量回归结果和安卓 App 真机截图回填 REQ-0017 验收记录。
