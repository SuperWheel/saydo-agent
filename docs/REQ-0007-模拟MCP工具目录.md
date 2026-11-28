# 六项模拟 MCP 工具目录

比赛演示可从日历会议推算午餐截止，找出能准时送到的餐品，也可以把列车到站时间交给地图，再算到会场的时间。六个服务各提供 100 项本地工具，使用固定演示夹具，支持改参数重跑。铁航票务共用 `travel` 关联。`travel.search_board`、`travel.compare_modes` 传入起终点时，查北京、上海、广州、深圳、杭州、南京、成都、武汉、西安、重庆两两之间的七天滚动班次，与出行场景 D15 用同一份数据；省略起终点时重放上海至杭州的固定样例。班次规则见[前端变更 design.md「出行场景现状」](../openspec/changes/vnext-cross-scene-services-web-leeyl/design.md#出行场景现状)。

## 从哪里开始

数据库随代码提供，可直接用 SQLite 客户端打开 [catalog.sqlite3](../apps/api/app/mcp_catalog/catalog.sqlite3)。`tools` 表每行对应一个工具，`service_counts` 视图展示各服务数量。工具名、中文名、用途、触发条件、用户说法、字段 schema、输入输出样例、来源、字段交接、权限与回退均可查询。

在 `apps/api` 目录使用项目 Python 环境。Windows 下可将以下命令的 `python` 换成 `.\.venv\Scripts\python.exe`。

```powershell
python -m app.mcp_catalog list --service food --limit 5
python -m app.mcp_catalog search 候补 --service travel
python -m app.mcp_catalog list --case A14 --service travel
python -m app.mcp_catalog schema food.price_breakdown
python -m app.mcp_catalog call food.price_breakdown --example
'{"item_ref":"F11","quantity":2}' | python -m app.mcp_catalog call food.price_breakdown --args -
python -m app.mcp_catalog demo
python -m app.mcp_catalog verify
```

F11 鸡肉饭每份 32 元，配送费每单 4 元。两份传入 `quantity=2`，返回 `base_fen=6400`、`delivery_fen=400`、`total_fen=6800`。金额单位为分。每个工具的 `example_input` 都可以原样传给 `call`，`example_output` 是该例的预期业务结果。

## 接入现有后台

应用挂载 `app.mcp_catalog.api.router` 后可使用以下 HTTP 入口。沿用当前登录会话和 `X-Entry-Token`。独立 CLI 使用固定比赛身份和本地夹具。

| 操作 | 请求 | 结果 |
| --- | --- | --- |
| 分页列举或检索 | `GET /api/mcp/catalog?service=food&q=配送&offset=0&limit=20` | 匹配总数、当前页、各模块关联状态。limit 默认为 100，最大 600 |
| 看完整契约 | `GET /api/mcp/catalog/food.price_breakdown` | 输入输出字段、样例、用途和办理交接说明 |
| 按验收用例筛选 | `GET /api/mcp/catalog?case_id=A14&service=travel` | 仅列与 A14 铁航比较相关的出行工具。详情的 `case_ids` 列出该工具关联的全部用例 |
| 带参数执行 | `POST /api/mcp/catalog/food.price_breakdown/call`，JSON 为 `{"arguments":{"item_ref":"F11","quantity":2}}` | `simulated=true`、`result` 及 `handoff` |

关闭模块后仍能发现目录，调用返回 409 和 `MODULE_DISCONNECTED`。未知工具返回 404；参数或业务条件无效时返回 422。恢复关联仍用既有的 `/api/mcp/connections/{module}`。关闭地图时，铁航比较保留票务信息，省去接驳推算。

SQLite 中 `cases` 保存 A01–A20 的中文标题，`tool_cases` 保存工具和用例的多对多关系。可直接运行 `SELECT name FROM tool_cases WHERE case_id='A14' ORDER BY name` 查看完整清单。

## 四条演示路径

| 任务 | 字段如何传 |
| --- | --- |
| 午休点餐 | `calendar.lunch_deadline.deliver_before` → `food.lunch_options.deliver_before`。预算 4000 分、12:30 截止时，F11 与 F12 入选，F13 超时。用选中餐品的 `item_ref` 和份数查费用拆分。 |
| 出差到会场 | `calendar.trip_brief` 提供日期、目的地和会议截止。用 `travel.compare_modes` 取班次，将 `mode`、`arrive_at` 和会场交给 `map.venue_estimate`。将接驳分钟传给 `travel.door_arrival`。13:00 下高铁，接驳 25 分钟后 13:25 到场；338 元票款与 12 元接驳估价分列。 |
| 网购选款 | `shop.walking_shortlist` 按预算、尺码筛步行鞋，`items[].sku` → `shop.price_breakdown.sku`。用户选定后，把该 SKU、尺码与数量带到商城报价。 |
| 家庭水电 | 取 `calendar.month_bounds.start_date` 的年月作为 `utility.period_bills.period`，查询 HH-E 的 2026-11 电费。将返回的 E11 及版本 1 传给 `utility.prepare_bill_payment`，得到 8500 分的缴费草稿。预付表计另用 `utility.prepare_topup` 检查表号、读数版本和面额。 |

## 什么需要回银行确认

工具读取的是固定业务样例或调用方提供的值，调用本身不会创建真实报价、资料许可、订单、席位或银行流水。样例报价号、户号、票号和许可仅供复演。当前账户下的库存、有效报价、个人日历、户号版本和回执应由对应场景入口重新查询。

餐品和商城商品可以使用公开商品引用衔接现有场景。精确地址、实名乘客资料须先从 `GET /api/scene/profile-refs` 选取本人档案，在 `POST /api/scene/disclosures` 按接收方、用途和本单授权。用有效许可向商家或票方取正式报价，再将 `operation`、`quote_ref → ref`、`version → ref_version` 与当前 `session_id`、`request_id` 提交到 `POST /api/scene/proposals`。以原场景的实时契约为准，例如后付账单直接使用机构的账单引用和版本。

付款、充值、订金、尾款、收费候补、改签补差、原路退款及存罐均由既有银行流程处理。用户点确认卡并按风险等级完成核身后，原执行器才可记账。支付后的银行状态与商户受理、到账、配送、出票状态分别查询。状态未明时按原单查询。

## 重建与验证

```powershell
python -m app.mcp_catalog build
python -m app.mcp_catalog verify
python -m pytest -q tests/test_mcp_catalog.py tests/test_mcp_catalog_api.py
```

六个 `*_tools.py` 提供可重建声明和执行函数。`build` 在临时文件中创建 SQLite，完整回放并核对 600 项后替换目录库。`verify` 复核 SQLite 完整性、服务计数、名称、全部字段和样例，并执行跨服务演示。`tests/test_mcp_catalog_api.py` 经 HTTP 回放公开样例，比较银行余额、流水、待确认动作、许可、报价及订单，再用商城选款走一次银行正式确认链。

对应 [REQ-0007 PRD](prd/2026-11-28-vnext-REQ-0007.md) 的 A01–A05 涉及关联、资金与资料权限，A06–A09 涉及午餐和商城，A10–A13 涉及水电，A14–A18 涉及铁航，A19 涉及幂等与访问范围，A20 涉及生日与发薪计划。目录提供各环节的可解释模拟输入输出。涉及账户状态、并发执行、逐笔授权与核身的验收由现有 `tests/test_scene_*.py` 覆盖。
