# Tasks

## 1. 识别本人持仓的赎回简称 〔后端｜4h〕
- [ ] 1.1 在 `propose_redeem` 的精确匹配未命中分支增加持仓简称识别，按系列名、期限和完整期数号匹配。唯一命中时确认卡使用产品全名。已持有产品的全名、别名和 WM 代码沿用现有路径。（未执行：待实现）
- [ ] 1.2 在赎回金额提取和来源校验中排除产品期限与期数，覆盖整句和模型参数两种输入。金额来自原话，未给金额时复用追问，明确全赎时沿用全赎行为。（未执行：待实现）
- [ ] 1.3 在 `tests/test_wealth.py` 补截图原话「灵泉日开9号赎回100元」、省略期限的「赎回灵泉9号 100」、9 号与 19 号并存、无金额时追问再补答、数字期限与期数都不算金额，以及全名、别名、代码的回归。断言确认卡产品全名和「赎回金额」一栏。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`。（未执行：待实现）

## 2. 从澄清卡点选并接回赎回 〔后端｜4h｜前置 1〕
- [ ] 2.1 复用 `clarify_card`。多款命中时展示全部命中项，零命中时展示全部可赎回的本人持仓，均按产品显示全名和可赎回金额。无持仓时保留原提示。Web 和安卓 App 复用现有通用澄清卡，无前端改造任务。（未执行：待实现）
- [ ] 2.2 通过 `wealth_pick_confirm` 的赎回分支恢复暂存的原话和金额，校验会话、时限和候选代码，并一次性消费暂存。点选后重新检查持仓与可赎回金额，再接回原确认卡或金额追问。（未执行：待实现）
- [ ] 2.3 在 `tests/test_wealth.py` 补多款命中、仅持有 19 号时请求 9 号、零命中列满五款以上可赎回持仓、零命中且全在封闭期、空持仓和封闭期回归。用本人和另一用户分别持仓的样本验明候选归属。更新 `test_redeem_closed_product_refused` 中未持有产品的旧提示预期，保留封闭期拦截断言。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`。（未执行：待实现）
- [ ] 2.4 在 `tests/test_wealth_pick_confirm.py` 补多款及零命中后点选保留 100 元、无金额点选后追问、伪造代码或金额、跨会话、过期、重复点选和点选前持仓变化。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_pick_confirm.py`。（未执行：待实现）
- [ ] 2.5 在 `tests/test_wealth.py` 覆盖简称或点选出卡后取消、确认后只通过人脸时持仓不变、再通过短信后才执行。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth.py`。（未执行：待实现）

## 3. 验证模型工具路径和评测集 〔测试｜3h｜前置 2〕
- [ ] 3.1 在 `tests/test_wealth_pick_confirm.py` 用现有假模型夹具触发 `wealth.redeem_propose`，覆盖传入「灵泉9号」和原话 100 元、金额误传期数、多款命中时模型不能代选，以及申购和对比的既有点选。安排用例实际经过工具网关。运行 `cd apps/api && SAYDO_ENV_FILE=/nonexistent.env uv run pytest -q tests/test_wealth_pick_confirm.py`。（未执行：待实现）
- [ ] 3.2 在 `apps/api/evals/regression.yaml` 追加 `wealth-redeem-fuzzy-` 用例，覆盖截图原话、简称省略期限、多款命中、未命中、全名和别名。现有评测种子没有灵泉持仓，通过评测临时库的用例夹具按需准备灵泉 9 号（WM016）和 19 号（WM026），保留默认种子。使用现有评测脚本 `cd apps/api && uv run python scripts/llm_eval.py wealth-redeem-fuzzy-`，逐条核对工具和 `confirm/RED` 或 `clarify` 出卡结果。点选续接、金额和持仓归属由前述 pytest 用例验证。（未执行：待实现与评测环境）

## 4. 复测安卓 App 赎回场景 〔产品｜1h｜前置 3〕
- [ ] 4.1 在目标版本部署到 `saydo.leeyl.de` 后，用持有足额言行灵泉日开9号的演示账号在安卓 App 真机发送「灵泉日开9号赎回100元」，核对一轮返回显示产品全名和 100.00 元赎回金额的确认卡，截图记录版本、操作和结果。（未执行：待目标版本发布）

## 跟进

- 将增量回归结果和安卓 App 真机截图回填 REQ-0017 验收记录。
