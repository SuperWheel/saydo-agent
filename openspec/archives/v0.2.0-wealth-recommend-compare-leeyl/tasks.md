# Tasks

## 1. 测评后接回原申购 〔后端｜6h〕
- [x] 1.1 `propose_subscribe` 因测评无效出问卷时，在会话状态写入待接回申购（产品、金额原话、触发原话、qid、时间）；用户主动发起的测评不写
  - 证据：`apps/api/app/tools/wealth.py` 的 `subscribe_flow` 写 `wealth_resume`（金额统一转成文本，模型没填时从触发原话里取）；`submit_quiz` 把记录绑定到测评确认卡的动作 id，问卷不符时清除。测试 `test_expired_profile_resumes_original_subscription_after_auth`、`test_voluntary_assessment_only_returns_receipt`、`test_resume_normalizes_or_recovers_model_amount`（apps/api/tests/test_wealth_resume.py）
- [x] 1.2 `auth/actions.py` 的 confirm 在 `wealth.assess_save` 成功后，按会话取出待接回申购，校验 qid 和 30 分钟时效，重新调用 `propose_subscribe`，把卡片追加到 `extra_cards`，写审计 `wealth_subscribe_resumed`，用后删除
  - 证据：挂在 `_execute` 末尾的 `_after_cards`（= `invite_after` + `wealth.resume_after_assess`），普通确认和等级上调的强验证两条路径都会接回；核对动作 id（由 qid 绑定）和 30 分钟，调用 `subscribe_flow(..., pick_confirmed=True)`，写审计，用后删除。测试 `test_expired_profile_resumes_original_subscription_after_auth`、`test_resume_expires_after_thirty_minutes`、`test_resume_consumed_once`（apps/api/tests/test_wealth_resume.py）
- [x] 1.3 取消测评确认卡、问卷失效时清除待接回申购；新等级仍不够时只回说明，不出确认卡
  - 证据：`auth/actions.py` 的 `_abandon` 在取消、过期、作废、执行失败时调用 `wealth.drop_resume`，只清除属于该动作的记录。测试 `test_cancelled_assessment_and_expired_questionnaire_drop_resume`、`test_new_profile_below_product_risk_blocks_subscription`、`test_saving_old_assessment_preserves_new_submitted_resume`、`test_abandoning_old_assessment_preserves_new_unsubmitted_resume`（apps/api/tests/test_wealth_resume.py）
- [x] 1.4 后端测试覆盖规格「测评完成后接回原申购」的 6 个场景，`make test` 全部通过
  - 证据：`apps/api/tests/test_wealth_resume.py` 13 passed（6 个场景各一条，另有 30 分钟超时、金额规范化、旧测评不误删等回归），另有交叉用例 `test_pick_confirmed_subscribe_resumes_after_assessment`（apps/api/tests/test_wealth_pick_confirm.py）；仓库根 `make test` 2081 passed（2026-11-28）
- [x] 1.5 在 `docs/02-产品技术文档.md` 的理财一节补充接回流程
  - 证据：`docs/02-产品技术文档.md` §7.5 新增「测评后接回原申购」「按序号指代产品时先确认」两条

## 2. 推荐偏好、对比上限与适合人群 〔后端｜5h〕
- [x] 2.1 推荐识别风险偏好词表（稳一点、保守、不想亏等收到 R2），上限取客户等级与偏好的较小值，卡片条件写「偏稳」，被筛掉的产品写原因
  - `tools/wealth.py` 新增 `_STEADY_PREFERENCE`、`_RECOMMEND_PURPOSE`；`recommend` 从 `horizon_text` 和最新一句用户原话识别偏好，上限 `min(客户等级, R2)`；被偏好筛掉写「你希望偏稳，已排除 R3 及以上」，超出客户等级改写为「高于你的风险承受能力 Cn」；用途词只进 `condition` 和理由。
  - 规则路径不认「有一笔钱半年内要用，推荐个稳一点的」（判为未知意图，nlu 按 design 未改），这句走模型路径，由 `test_spec_sentence_steady_six_months_via_model` 验证。
- [x] 2.2 `compare` 改为最多 4 款，超过时回复说明只对比了前 4 款
  - `compare` 取 `find_products(...)[:4]`，超过时回复以「你提到了 N 款，只对比了前 4 款。」开头；工具说明改为 2–4 款；签名和按产品名解析不变。
- [x] 2.3 `core_mock/wealth.py` 增加适合人群模板（中括号占位），`compare` 输出 `audience`、`codes`，对比表新增「适合人群」一行，整卡经过 `scrub`
  - `core_mock/wealth.audience(kind, term_days)` 按类型和期限给 7 款中括号占位文案，逐条过 `promise_words` 无命中；对话卡新增 `codes`、`short`、`audience`、`trend`（92 点），`rows` 末行「适合人群」，整卡 `scrub`。
- [x] 2.4 后端测试覆盖「按目标推荐」「对比卡内容与中立结论」「对比款数上限」的场景，并断言回复和卡片不含保本、稳赚、最好、首选；同步修改原来断言 3 款上限的用例
  - `apps/api/tests/test_wealth_compare.py`：`test_recommend_steady_within_six_months`、`test_recommend_higher_yield_respects_customer_risk_level`、`test_recommend_without_preference_preserves_ranking`、`test_recommend_purpose_only_adds_explanation`、`test_recommend_model_tool_gets_preference_from_latest_user_text`、`test_spec_sentence_steady_six_months_via_model`、`test_four_product_card_matches_api_and_rebases_trend`、`test_five_products_keep_first_four_mentions`、`test_compare_asks_for_distinct_products`、`test_compare_without_products_asks_via_model`、`test_audience_scrubbed_in_card_and_api`。
  - 原测试里没有断言 3 款上限的用例；`test_wealth.py` 只把一处被筛原因断言改成「高于你的风险承受能力 C3 平衡型」。现有话术合规测试 `test_all_wealth_cards_compliant` 通过。
  - 「第一个和第二个哪个好」场景依赖序号确认卡，归任务 8（未执行：属「后端·申购」会话）。「测评过期时提供做风险测评按钮」是前端任务 4.2。

## 3. 对比数据接口 〔后端｜4h｜前置 2〕
- [x] 3.1 抽出对比构建函数，对话卡和接口共用；新增 `GET /wealth/compare?codes=`：需要登录，2–4 款，返回概览、对比表行、结论、适合人群、风险揭示、来源与时间
  - `tools/wealth.compare_data(db, user_id, products, include_trend=)` 与 `_compare_conclusion`；`routes/__init__.py` 新增 `wealth_compare`，代码去空白转大写，少于 2、多于 4、重复、空项、不存在一律整单 400 中文说明。
- [x] 3.2 返回每款近 365 天每日净值，以及累计收益率、阶段收益（近1月、近3月、近6月、近1年）、近一年最大回撤；7 日年化和万份收益只对现金管理类返回
  - `series` 366 个日期以当日结尾，每款每日净值只算一次（现金管理类多取窗口前 7 天）；精度说明已补进 design.md 契约一节，字段未改。样例见 `apps/web/e2e/fixtures/wealth-compare.json`。
- [x] 3.3 新增 `GET /wealth/products` 产品列表（按 design.md 契约），给添加产品弹层搜索和筛选用
  - `tools/wealth.product_list` 与共用的 `fit_of`；路由放在 `/wealth/products/{code}` 之前。样例见 `apps/web/e2e/fixtures/wealth-products.json`。
- [x] 3.4 后端测试覆盖「对比数据接口」的 3 个场景和产品列表接口，并断言接口调用后没有新增 PendingAction
  - `apps/api/tests/test_wealth_compare.py`：`test_compare_api_series_periods_and_suitability`、`test_compare_api_rejects_whole_invalid_request`（6 种参数）、`test_compare_api_requires_entry`、`test_compare_evaluates_each_product_day_once`、`test_product_list_fit_catalog_and_read_only`，均断言 PendingAction 数量不变。

## 4. 对话对比卡改版与推荐卡入口 〔前端｜8h〕
- [x] 4.1 `theme.css` 增加 `--cmp-1..4`；按设计规范 §5 改版 `WealthCompareCard.vue`：概览行、基本信息（标题行 + 表头行）、近 3 个月走势（图例可点、十字线浮框）、对比结论、按钮
  - 改动：`theme.css` 只加 `--cmp-1..4`；`WealthCompareCard.vue` 改版；新建 `CompareTrendMini.vue`（手写 SVG，渐变面积、十字线浮框、点按固定、方向键移动一天、`aria-live`）。
  - 降级：没有 `trend` 或数据不完整（长度不符、含非数字）时不画走势图；`codes` 与产品数不一致时不出「查看完整对比」；`short`、`audience` 缺失时逐列回退到全称和 rows 的「适合人群」行。
  - 契约样例：`apps/web/e2e/fixtures/compare-card.contract.json`（three、expired_two、no_trend）。
- [x] 4.2 测评过期时追加「是否适合你」行，按钮变为「做风险测评」+「查看完整对比」
  - 截图 `card-expired_two.png`：「是否适合你」两列都是「完成风险测评后可知」；「做风险测评」用 `say` 事件发出这句话。
- [x] 4.3 `WealthRecommendCard.vue` 每款增加「加入对比」勾选，选够 2 款出「对比所选」；「查看完整对比」和「对比所选」按 design.md 契约改写网址 `?compare=` 打开对比页
  - 勾选按先后顺序记代码，最多 4 款，满了提示「最多对比 4 款，先取消一款再选」；点勾选不会打开详情。两个按钮都只执行 `pushState` 加派发 `popstate`，没有改 `App.vue`。
  - 截图用例断言：点击后网址变成 `?compare=WM01%2CWM05%2CWM06`、`?compare=WM06%2CWM04`（`searchParams` 会把逗号编码）。
- [x] 4.4 `npm run build` 通过；在预览台 390 宽截图，与设计稿画板「对话 · 口头对比生成对比卡」「对话 · 追问与测评过期」逐项对照
  - `cd apps/web && npm run build`：通过。`apps/web` 没有类型检查、lint、单元测试脚本，四项检查只能跑构建这一项。
  - 原有 Playwright 用例 `npx playwright test`：24 passed（2.1m），在 Codex 修复之后又跑了一次。
  - 截图：独立的 Playwright 配置，端口 8781/5191，390 宽。用契约样例拦截 `/api/chat`，推荐卡用真实后端。4 个用例全部通过，控制台无报错。截图存在共享笔记目录 `fe-card-shots/`：`card-three.png`、`card-three-hover.png`、`card-expired_two.png`、`card-no_trend.png`、`rec-selected.png`。
  - 对照结果：和画板有三处不同，都是有意保留的。
    - 收益口径照后端原文显示「（示例）」，3 款时会换成两行。
    - 卡片多了一行风险揭示，对应设计规范 §12。
    - 卡头沿用应用里现有的「🟢 自动查询」徽章；画板左侧的图标位是占位。
  - 修复的差异：「期限与赎回」原来只显示流动性，现在封闭产品写成「封闭 30 天，封闭期内不能赎回，到期后 T+1 到账」，与画板一致。
  - Codex 审查：P1 0 条，P2 5 条，P3 3 条，全部已修。

## 5. 对比页 〔前端｜14h〕
- [x] 5.1 新增 `WealthComparePage.vue`：渐变顶栏、概览卡（移除、结论、适合人群）、模块顺序按设计规范 §6
  - 新增 `apps/web/src/components/WealthComparePage.vue`、`wealth/OverviewCard.vue`、`wealth/TabCard.vue`、`wealth/format.js`；颜色按加入顺序取 `var(--cmp-n, 回退色)`，移除后其余产品颜色不变
  - 截图 `01-对比页-3款-首屏.png`、`02-对比页-3款-整页.png`、`03-对比页-4款-整页.png`；与画板对照差异已修（见 5.6）
- [x] 5.2 收益图表卡：页签与反向圆角，收益走势（4 个指标、图例突出、区间切换、十字线浮框、固定、键盘方向键）和阶段收益矩阵
  - 新增 `wealth/ReturnChartCard.vue`：累计收益率按区间首日重算，7日年化、万份收益对非现金类显示「不适用」；缺数断线；十字线悬停、点按固定、方向键逐日、`aria-live`
  - 截图 `04-收益走势-浮框固定.png`、`05-阶段收益.png`
- [x] 5.3 风险图表卡：风险等级刻度（虚线轨道、圆环、承受范围、列表联动、说明框）和收益与回撤散点（浮框、ⓘ 说明）
  - 新增 `wealth/RiskChartCard.vue`：适当性文字和颜色只取后端 `fit.text` / `fit.ok`；散点按最近圆心命中；测评过期显示「去测评」
  - 截图 `06-收益与回撤-浮框.png`、`12-测评过期.png`
- [x] 5.4 基本信息表：固定列宽、4 款横向滚动、首列吸附、「只看不同项」、「查看详情」打开 `WealthProductSheet`
  - 新增 `wealth/InfoTable.vue`：`table-layout: fixed` + `colgroup`（首列 76、4 款每列 104 横滚、首列吸附）；「查看详情」打开原有 `WealthProductSheet`，用 `:deep` 隐藏其申购区，对比页没有申购入口
  - 截图 `07-只看不同项.png`；e2e 未覆盖详情弹层，申购区隐藏由子 agent 浏览器脚本实测
- [x] 5.5 状态：加载占位、空、1 款、出错重试、测评过期；无障碍按设计规范 §10
  - 加载占位、空（带推荐卡快捷选择）、1 款、出错重试（可移除无效代码）、测评过期；聊天区 `inert`、弹层打开时对比页 `inert`、焦点进出、页签方向键
  - 截图 `08-空.png`、`09-只有1款.png`、`10-加载.png`、`11-出错.png`、`12-测评过期.png`
- [x] 5.6 `npm run build` 通过；预览台截图与画板「对比页 · 3 款」「对比页 · 空、1 款、加载、出错」逐项对照
  - `cd apps/web && npm run build` 通过（仅原有的 chunk > 500 kB 提示）
  - 截图脚本 18 个场景全部正常（无控制台报错、请求失败、横向溢出）；截图目录：共享笔记 `side-session-notes/local_7c0462b6-…/前端-对比页-截图/`（390 宽，2 倍图，接口用 `e2e/fixtures/compare-mock.js` 拦截返回契约样例）
  - 与画板 `04-对比页`、`07-对比页状态` 逐项对照后修正：近3月图例改用 `cum_bp` 重算（+6.60% → +6.61%）、负号统一为「−」、表格收益口径行高 16；Toast 改到底部
  - Codex 审查两轮：首轮 2 个 P1、11 个 P2、1 个 P3，复审 4 个 P2、1 个 P3，全部修复；`npx playwright test` 31 条全部通过（新增 `e2e/compare-page.spec.js` 7 条）

## 6. 添加产品与入口路由 〔前端｜6h｜前置 5〕
- [x] 6.1 新增 `WealthPickerSheet.vue`：搜索高亮、4 个筛选下拉、「只看我能买的」、超出承受能力标注、已选满置灰并提示
  - 新增 `apps/web/src/components/WealthPickerSheet.vue`：搜索 `name/short/aliases` 并高亮、风险等级 / 产品类型 / 期限 / 起购金额多选下拉、「只看我能买的」（只认 `fit.ok === true`）、「超出承受能力」、满 4 款置灰并提示；请求按序号丢弃过期响应
  - 截图 `13-添加产品.png`、`14-添加产品-搜索高亮.png`、`15-添加产品-筛选展开.png`
- [x] 6.2 `App.vue` 读写 `?compare=`，刷新保持；快捷语增加「对比理财产品」，打开空对比页；返回对话时保留滚动位置
  - `App.vue` 监听 `popstate` 读 `?compare=`；快捷语「对比理财产品」`pushState` 打开空对比页；添加 / 移除用 `replaceState`；返回时 pushState 打开的走 `history.back()`，刷新直达的去掉参数；聊天区保持挂载并恢复滚动位置；`takeHandoff` 只删 `r` 参数
  - e2e `compare-page.spec.js`：快捷语打开空页、刷新保持同 3 款、返回后网址不带 compare、对比页打开时聊天区不可聚焦，全部通过
- [x] 6.3 `npm run build` 通过；预览台截图与画板「添加产品 · 搜索与筛选」「添加产品 · 无结果与已选满」逐项对照
  - `npm run build` 通过；截图 `16-添加产品-无结果.png`、`17-添加产品-已选满.png`、`18-已满4款-点添加.png` 与画板 `05-添加产品`、`06-添加产品状态` 对照一致
  - 与设计稿不同：弹层高按规范 90%（画板约 92%）；已选满提示用 Vant Toast（画板为弹层内深色提示条），位置放在底部

## 7. 端到端联调与验收 〔测试｜4h｜前置 1, 2, 3, 4, 5, 6, 8〕
- [x] 7.1 合并各分支后，Playwright 新增用例：测评过期用户申购 → 问卷 → 保存 → 直接出申购确认卡；推荐 → 「第一个和第二个哪个好」→ 产品确认卡 → 对比卡 → 查看完整对比 → 刷新保持 → 添加第 4 款
  - 证据：四个分支合并进 `design/req04-wealth-compare`（d6498a1、b62b741、0a36257、691c09b），冲突只在 `tools/wealth.py` 的 `compare` 开头和 docs/02，已手工合并
  - 证据：`apps/web/e2e/wealth-flow.spec.js` 两条用例连真实后端：A「测评过期申购：问卷保存后直接接回原申购」4.1s，B「序号对比：确认产品、刷新保持、添加到四款」8.7s
  - 证据：联调中发现刷新对比页时 SQLite 锁等待 15 秒、健康检查 500（main 2884f3b 上同样可复现），已在 260ce92 修复，新增 `test_compare_and_health_complete_concurrently`
  - 证据：前端契约样例与后端真实样例逐字段比对，前端用到的字段接口都有、类型一致
- [x] 7.2 全量检查：`npm run spec:check`、`make test`、`apps/web` 的 `npm run build` 和 Playwright 全部通过
  - 证据：`pmspec validate --all --strict --no-interactive` 4 passed, 0 failed
  - 证据：`make test` 2134 passed（2026-11-28，提交 260ce92）
  - 证据：`apps/web` 下 `npm run build` 通过（仅有包体积提示）
  - 证据：`npx playwright test` 35 passed（默认端口被其他工作树占用，用临时配置换到 38765/35174 运行，配置已删除）
- [x] 7.3 Codex 审查后端和前端改动，处理有效意见
  - 证据：Codex 内置审查（base main）提出 P1 2 条、P2 7 条，全部修复并各配失败先行的测试，见提交 2934510
  - 证据：P1 为测评接回金额取错分句、旧序号待确认覆盖新申购；未发现绕过确认卡或强验证的路径
- [x] 7.4 真实模型回归：用 DeepSeek 跑理财相关的对话回归集，记录通过数
  - 证据：`LLM_PROVIDER=deepseek uv run python scripts/llm_eval.py`（SAYDO_ENV_FILE 指向主仓库 .env）全量 164 条：意图 99%（162/164）、出卡 98%（161/164）；新增 wealth-18（4 款对比）、wealth-19（半年内稳一点）通过
  - 证据：审查修复后复跑 wealth 19 条 18/19、多轮 22 条 21/22
  - 证据：失败项对照 main：wealth-10（要求代填问卷）在 main 和本分支都时过时不过，回复均拒绝代填；mt-clarify-3（转账追问金额）main 9/9、本分支 8/10，与理财代码无关，判为模型波动
- [x] 7.5 用户在预览台验收对比卡、对比页和测评接回
  - 证据：2026-11-28 预览台（本分支 7ba0543，规则模式，DEMO_DATE 2026-10-30）走查：按名称对比 3 款直接出新版对比卡，「查看完整对比」进入 `?compare=WM01,WM05,WM06` 对比页；无推荐卡时说序号只给引导；主动测评只出保存回执；「推荐理财」后「第一个和第二个哪个好」出产品确认卡，点「是这几款，开始对比」后出对比卡。测评接回由端到端用例 A 覆盖
  - 证据：用户当日回复「验收通过」

## 8. 序号指代产品的确认卡 〔后端｜4h〕
- [x] 8.1 对比和申购里出现序号时，按 `wealth_picks` 解析产品，暂存到会话 `wealth_pick_pending`，返回 `clarify` 产品确认卡（选项「是这几款」和「不是，我重新说」），说产品名时不出卡
  - 证据：`wealth.py` 的 `_pick_confirm` 挂在 `compare` 开头和 `subscribe_flow`；`nlu` 的 `ordinal_mentions` 支持多个序号、混合产品名，排除「第一个账户」「第六件」等非产品量词；FAQ 对序号对比让路；模型路径 `agent/loop.py` 的 `_run_tool_call` 以用户原话为准。测试 `test_compare_by_ordinal_waits_for_confirmation`、`test_named_comparison_is_immediate`、`test_model_resolved_name_still_requires_ordinal_confirmation`、`test_other_ordinals_keep_their_intent`（apps/api/tests/test_wealth_pick_confirm.py）
- [x] 8.2 处理 `wealth_pick_confirm` 回传：核对 codes 与暂存一致后调用 `compare` 或 `propose_subscribe`，申购金额只用暂存的用户原话；取消时清除暂存并请用户说产品名
  - 证据：`wealth.py` 的 `pick_confirm_turn`（`agent/loop.py` 的 `_selection_turn` 分派），核对 pid、op、codes 和 30 分钟，一次性消费。测试 `test_subscribe_uses_saved_amount_once`、`test_mismatched_selection_is_consumed`、`test_old_card_cannot_confirm_or_cancel_replacement`、`test_cancel_asks_for_name`、`test_model_continuation_reissues_pick_until_clicked`（apps/api/tests/test_wealth_pick_confirm.py）
- [x] 8.3 后端测试覆盖规格「按序号指代产品时先确认」的 5 个场景；把现有「买第一个」类测试改成先点确认，`make test` 全部通过
  - 证据：`apps/api/tests/test_wealth_pick_confirm.py` 32 passed；`apps/api/tests/test_wealth.py` 的 `test_buy_by_ordinal_after_recommend`、`test_buy_by_ordinal_with_amount` 改为先点产品确认卡，98 passed；仓库根 `make test` 2081 passed（2026-11-28）

## 跟进
- 适合人群的中括号占位文案，等产品确认后替换，替换后重新跑合规测试。
- 公网实例 saydo.leeyl.de 的部署随 REQ-0011 流程走，需要用户批准。
