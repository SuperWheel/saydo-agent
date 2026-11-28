# Proposal

背景与需求原文见 PRD 快照 `docs/prd/2026-11-29-v0.2.0-REQ-0016.md`（面板 REQ-0016，目标版本 0.2.0）。

## Why

2026-11-28 安卓 App 真机复测中，「我已买理财产品」打开了「为你筛选的理财产品」推荐卡。`apps/api/app/nlu/__init__.py` 的 `_WM_HOLDINGS` 能匹配「我的理财」「买的理财」「持有的理财」「持仓」等说法，但「我已买理财产品」少了「的」，随后被 `_WM_RECOMMEND` 中的「理财产品」匹配为 `wealth:recommend`，由 `agent/loop.py` 的 `WORKFLOW_TOOLS` 走确定性推荐工作流，未调用模型。实测「我买的理财产品」判为 `holdings`，「我已买理财产品」判为 `recommend`。

`apps/api/app/tools/wealth.py` 的 `wealth.holdings` 返回 `wealth_holdings` 卡，逐笔提供产品名、风险等级、本金、市值、收益和状态等数据，卡片载荷缺少产品代码，`WealthHoldingsCard.vue` 也没有按钮。现有入口分布在对话和推荐卡里，推荐卡 `WealthRecommendCard.vue` 可打开含申购入口的 `WealthProductSheet.vue`，赎回走 `wealth.redeem_propose`，申购走 `wealth.subscribe_propose` / `subscribe_flow`。

## What Changes

- 将「已买」「已购」「已经买了」「买过」「买了哪些」等查询本人已购理财的说法归入持仓查询，兼容现有持仓问法和「推荐理财产品」「有什么理财产品」「我想买理财产品」的推荐路径。
- 按言行 SayDo 设计系统改版持仓卡，保留顶部四项汇总和逐笔持仓信息。无持仓时显示「目前没有持有理财产品」并提供「去看推荐产品」入口，由用户点击后发起推荐。
- 每笔提供「赎回」「复购」「查看详情」。封闭期赎回置灰并写明到期日，停售产品复购置灰并显示「已停售」。查看详情打开现有产品详情页，可按原入口申购。
- 赎回和复购按钮只发起办理，继续使用现有金额追问、适当性校验（含测评接回）、风险揭示、确认卡和人脸加短信验证。
- 设计稿由用户确认后才开始前端开发。补充后端、Playwright 和评测集回归，排入上线后的安卓 App 真机复测。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `wealth-advisory` 增加已购理财意图、持仓卡展示与空态、赎回和复购入口、产品详情入口的要求。

## Impact

- 后端涉及 `apps/api/app/nlu/__init__.py`、`apps/api/app/agent/loop.py`、`apps/api/app/tools/wealth.py`。持仓卡增加产品代码和操作状态，沿用 `scrub`；操作经现有聊天接口进入提议流程。
- 前端涉及 `apps/web/src/components/cards/WealthHoldingsCard.vue`，复用 `CardHost.vue` 的事件和 `WealthProductSheet.vue`。
- 测试覆盖 `apps/api/tests/`、`apps/web/e2e/` 及 `apps/api/evals/regression.yaml`。部署后以 `saydo.leeyl.de` 的安卓 App 为真机验收入口。
- 本次交互入口用于 Web 和安卓 App，IM 沿用现有只读查询与回 App 办理的渠道规则。使用现有依赖、接口和数据表。

## 成功指标（基线、目标）

PRD 的成功指标为「其他」，未设置量化基线或目标值。验收口径如下。

| 项目 | 基线 | 目标 | 验证方式 |
| --- | --- | --- | --- |
| 已购说法 | 「我已买理财产品」出推荐卡 | PRD 所列已购说法均出持仓卡，三句推荐说法继续走现有推荐 | 后端工作流、评测集、安卓 App |
| 从持仓继续办理 | 持仓卡没有操作入口 | 逐笔可发起赎回、复购或打开详情，禁用条件有说明；空仓可主动去看推荐 | Playwright、安卓 App |
| 交易确认 | 申购和赎回已有逐笔确认及强验证 | 卡片入口同样在确认及人脸、短信验证通过后才执行 | 后端状态断言、安卓 App |

## 范围外

- 赎回和申购的金额规则、费率、封闭期、适当性条件及验证强度的调整。
- 持仓收益分析、调仓建议、定投。
- 理财推荐卡和产品详情页本身的内容调整。
