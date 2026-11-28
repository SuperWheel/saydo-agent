# Tasks

## 1. 重说同一收款人时作废旧卡 〔后端｜4h〕
- [x] 1.1 `transfer._propose_to` 出新卡前查同一用户（不限会话，见 design 决定 2）、同收款账号、不属于计划且不是定时转账到期卡的待确认转账，逐个 `actions.cancel` 释放预占，新卡带 `void_action_ids` 与 `void_reason`，用 savepoint 包住，新卡没出来时回滚
  - 证据：`tests/test_pending_transfer.py::test_resay_replaces_all_legacy_cards`、`test_resay_across_sessions`、`test_concurrent_resay_in_new_sessions`、`test_due_schedule_card_survives_transfer_controls` 通过（2026-11-28，worktree `claude/req02-verbal-cancel`）
- [x] 1.2 写审计事件 `action_voided`，记录被作废的动作编号和原因 `resay`
  - 证据：`test_resay_same_account`、`test_resay_across_sessions` 断言 `action_voided` 与 reason=resay
- [x] 1.3 测试：「给我妈转800」后「给我妈转500」只剩新卡有效、级别黄色、原因不含「含待确认金额」、旧卡确认返回 409；「给赵磊转100」不影响 800 元的卡；新金额超限时旧卡仍有效
  - 证据：`test_resay_same_account`、`test_cancel_one_of_two_payees`、`test_replacement_over_limit_keeps_reservation`；未签协议时重说见 `tests/test_payment_agreement.py::test_unsigned_replacement_resumes_new_amount`

## 2. 口头取消待确认转账 〔后端｜5h｜前置 1〕
- [x] 2.1 在 `apps/api/app/agent/` 新增待确认转账控制语识别：取消类整句短句（算了、不转了、不要转了、取消、先不办了、不用了），含订阅、计划、定时、订单、锁定等对象词时不命中；支持点名收款人
  - 证据：新增 `apps/api/app/agent/pending_transfer.py`；`test_verbal_cancel`、`test_cancel_one_of_two_payees`、`test_named_amount_followup_uses_named_transfer` 通过
- [x] 2.2 `loop.handle_turn` 在违规拒绝之后、心愿罐和规划器之前加这一步：本会话最近一张确认卡是不属于计划的待确认转账时才识别（design 决定 5），调用 `actions.cancel`，回复「已取消给 X 转 N 元，没有扣款」，回复卡片带 `void_action_ids`；写审计原因 `verbal_cancel`
  - 证据：`test_cancel_one_of_two_payees`（审计、`void_action_ids`、回复文字）、`test_latest_card_is_card_limit`、`test_latest_card_is_plan_step`、`test_wealth_followup_preserves_transfer`
- [x] 2.3 测试：「算了不转了」「取消」「先不办了」各一条；取消后「给我妈转300」为黄色；等待验证状态下口头取消后验证接口拒绝；两笔并存时取消最近一笔并写明是哪一笔
  - 证据：`test_verbal_cancel`、`test_cancel_awaiting_auth`、`test_cancelled_conflict_on_confirm_and_verify`
- [x] 2.4 反例测试：没有待确认卡时「取消视频会员订阅」走原取消订阅流程；转账已执行成功后说「算了」不作废任何动作；计划内的待确认步骤仍由计划控制语处理
  - 证据：`test_subscription_stays_in_subscription_flow`、`test_completed_transfer_is_untouched`、`test_plan_step_belongs_to_planner`

## 3. 口头修改金额 〔后端｜4h｜前置 1,2〕
- [x] 3.1 识别改金额类短句：修改词（改成、应该是、金额错了、不对）加可解析金额；「不对」「金额错了」不带金额时交回原流程；只有「改一下 / 改金额」无金额时追问「要改成多少」，不作废原卡
  - 证据：`test_verbal_modify`、`test_missing_amount_asks_then_accepts_amount`、`test_bare_correction_does_not_arm_amount_followup`
- [x] 3.2 用旧卡的收款人和新金额调用转账提议，作废旧卡由任务 1 的路径完成，审计原因 `verbal_modify`；新卡出不来时旧卡保留并说明原因
  - 证据：`test_modify_phone_payee`、`test_failed_modify_preserves_challenge`、`test_verbal_modify_preserves_legacy_card_in_other_session`
- [x] 3.3 测试：「不对，改成500」「金额错了，应该是500」各一条，新卡金额 500、级别黄色、带旧卡编号，旧卡确认返回 409；「改成500000」超限时旧卡仍有效；「改一下」只追问
  - 证据：`test_verbal_modify`、`test_replacement_over_limit_keeps_reservation`、`test_missing_amount_asks_then_accepts_amount`

## 4. 模型模式、评测集与回归 〔测试｜3h｜前置 2,3〕
- [x] 4.1 `llm_client` 测试：模型模式下「算了不转了」「改成500」不调用假模型即完成，结果与规则模式一致
  - 证据：`test_no_model_call`（取消、改金额、重说三组，假模型调用 0 次）
- [x] 4.2 `apps/api/evals/regression.yaml` 补「算了不转」「改成 / 应该是」「重说同一收款人」用例
  - 证据：新增 4 条 `transfer-recovery-*`；`scripts/llm_eval.py` 假模型跑 4/4
- [x] 4.3 后端全量测试通过，用例数不减少（基线 ccc2898：2412 通过、2 失败、1 跳过）
  - 证据：`uv run pytest -q` 2471 通过、2 失败、1 跳过（38 分 15 秒）；2 条失败为 `tests/redteam/test_action_api.py::test_args_tampered_after_card_rejected[memo/account]`，在 ccc2898 原样复跑同样失败，main d87353a 已修正其预期
  - 证据：独立审查找到的 6 个问题已修复并补回归测试；定向复跑 241 条全部通过
  - 没验证的边界：PostgreSQL 并发只做了 SQL 编译检查，没连真实库

## 5. 演示验收 〔产品｜1h｜前置 4〕
- [ ] 5.1 App 里按演示脚本走「800 → 改成500 → 确认」和「800 → 算了不转了」，旧卡显示遮罩，截图存证（未执行：等后端分支与验收分支合入后由用户实测，话术见分支 `claude/req02-acceptance-36e8b3` 的 `docs/REQ-0002-验收话术.md`）
- [ ] 5.2 微信公众号里由用户手工发同样的话（不自动化操作微信），确认回复文字可读，旧结果链接里确认会被拒绝（未执行：同上）

## 跟进
- 转账以外的确认卡（订单、锁卡、理财申购）的口头取消，另提需求
- 改收款人（「不是给我妈，是给我爸」）另提需求
- 公众号里口头取消是否作废经它交到 App 的那张卡，等 5.2 实测后决定
