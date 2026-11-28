# Proposal

背景与需求原文见 PRD 快照 `docs/prd/2026-11-29-v0.2.0-REQ-0017.md`（面板 REQ-0017）。

## Why

PRD 记录了 2026-11-28 23:58 的安卓 App 真机反馈。用户持有言行灵泉日开9号，发送「灵泉日开9号赎回100元」后收到「你没有持有这款产品。可以赎回的有：…」，需要再说一遍带「言行」的产品名才看到赎回确认卡。

`apps/api/app/tools/wealth.py` 的 `propose_redeem` 取出当前用户的持仓产品 `held`，再调用 `_pick_product(ctx, product_text, held, verb="赎回")`。`_pick_product` 通过 `find_products` 调用 `_named_mentions`，对产品名（去掉「（虚构）」）和别名做原话整段子串匹配，对 WM 代码做完整代码匹配。`apps/api/app/core_mock/wealth.py` 的目录有 500 款产品。7 款原始产品有「活钱宝」「安享90天」等别名，另外 493 款按「言行 + 系列名 + 期限（日开或 N 天）+ 期数号」命名，形如「言行灵泉日开9号（虚构）」「言行稳享90天12号（虚构）」，没有别名。「灵泉日开9号赎回100元」匹配为空，而持仓 `pool` 非空，因此 `_pick_product` 返回上述黄色 `notice_card`，最多列 4 款持仓。

PR #9 的改动限于申购和对比。规则认不出产品时，这两条路径交给模型理解，再用 `_pick_confirm`、`clarify_card` 和 `wealth_pick_confirm` 点选回传让用户核对。赎回可以复用这套澄清卡写法。

## What Changes

- 赎回先按现有规则匹配全名、别名和完整 WM 代码。精确匹配不到时，只在当前用户的持仓中识别省略「言行」「（虚构）」或期限的简称。用户说出期数号时，期数必须完整一致。
- 只命中一款时进入现有赎回流程。已有金额就按原话生成赎回确认卡，未给金额就追问并提示可赎回金额。确认卡显示产品全名，确认后仍须完成人脸和短信模拟验证。
- 命中多款时，澄清卡逐项展示命中的产品全名和可赎回金额。一款都没命中时，澄清卡列出全部可赎回持仓。点选后沿用原话金额继续，未说金额时接回金额追问。
- 用户没有持仓时，仍回复「你目前没有可以赎回的理财持仓。」规则入口和模型的 `wealth.redeem_propose` 工具调用共用赎回匹配和提议流程。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

- `wealth-advisory` 增加赎回简称识别、持仓澄清和接回赎回的要求。

## Impact

- 后端在 `apps/api/app/tools/wealth.py` 增加赎回专用的持仓匹配、金额处理和点选分支。`apps/api/app/agent/loop.py` 复用现有 `wealth_pick_confirm` 分发。
- Web 复用 `apps/web/src/components/cards/ClarifyCard.vue` 和现有按钮回传。安卓 App 加载同一网页，无需改前端组件或重打包。发布后在 `saydo.leeyl.de` 上用安卓 App 真机复测。
- 企业微信和微信公众号仍按现有渠道规则引导到网页办理需确认的操作。
- 回归覆盖 `apps/api/tests/test_wealth.py`、`apps/api/tests/test_wealth_pick_confirm.py` 和 `apps/api/evals/regression.yaml`。本次方案无需新增依赖或数据迁移。

## 成功指标（基线、目标）

| 指标 | 基线 | 目标 | 验证方式 |
| --- | --- | --- | --- |
| 已持有言行灵泉日开9号时发送「灵泉日开9号赎回100元」 | PRD 记录真机收到「你没有持有这款产品」 | 一轮出 100.00 元赎回确认卡，显示产品全名 | 后端回归和安卓 App 真机 |
| 匹配不唯一或无法匹配 | 简称精确匹配不到时返回黄色提示卡 | 澄清卡展示候选持仓，点选后沿用原话金额 | 后端回归 |

## 范围外

- 申购和对比的产品名模糊匹配。
- 为 493 款系列产品逐一维护别名。
