# Tasks

## 1. 测评后接回原申购 〔后端｜6h〕
- [ ] 1.1 `propose_subscribe` 因测评无效出问卷时，在会话状态写入待接回申购（产品、金额原话、触发原话、qid、时间）；用户主动发起的测评不写
- [ ] 1.2 `auth/actions.py` 的 confirm 在 `wealth.assess_save` 成功后，按会话取出待接回申购，校验 qid 和 30 分钟时效，重新调用 `propose_subscribe`，把卡片追加到 `extra_cards`，写审计 `wealth_subscribe_resumed`，用后删除
- [ ] 1.3 取消测评确认卡、问卷失效时清除待接回申购；新等级仍不够时只回说明，不出确认卡
- [ ] 1.4 后端测试覆盖规格「测评完成后接回原申购」的 6 个场景，`make test` 全部通过
- [ ] 1.5 在 `docs/02-产品技术文档.md` 的理财一节补充接回流程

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
- [ ] 4.1 `theme.css` 增加 `--cmp-1..4`；按设计规范 §5 改版 `WealthCompareCard.vue`：概览行、基本信息（标题行 + 表头行）、近 3 个月走势（图例可点、十字线浮框）、对比结论、按钮
- [ ] 4.2 测评过期时追加「是否适合你」行，按钮变为「做风险测评」+「查看完整对比」
- [ ] 4.3 `WealthRecommendCard.vue` 每款增加「加入对比」勾选，选够 2 款出「对比所选」；「查看完整对比」和「对比所选」按 design.md 契约改写网址 `?compare=` 打开对比页
- [ ] 4.4 `npm run build` 通过；在预览台 390 宽截图，与设计稿画板「对话 · 口头对比生成对比卡」「对话 · 追问与测评过期」逐项对照

## 5. 对比页 〔前端｜14h〕
- [ ] 5.1 新增 `WealthComparePage.vue`：渐变顶栏、概览卡（移除、结论、适合人群）、模块顺序按设计规范 §6
- [ ] 5.2 收益图表卡：页签与反向圆角，收益走势（4 个指标、图例突出、区间切换、十字线浮框、固定、键盘方向键）和阶段收益矩阵
- [ ] 5.3 风险图表卡：风险等级刻度（虚线轨道、圆环、承受范围、列表联动、说明框）和收益与回撤散点（浮框、ⓘ 说明）
- [ ] 5.4 基本信息表：固定列宽、4 款横向滚动、首列吸附、「只看不同项」、「查看详情」打开 `WealthProductSheet`
- [ ] 5.5 状态：加载占位、空、1 款、出错重试、测评过期；无障碍按设计规范 §10
- [ ] 5.6 `npm run build` 通过；预览台截图与画板「对比页 · 3 款」「对比页 · 空、1 款、加载、出错」逐项对照

## 6. 添加产品与入口路由 〔前端｜6h｜前置 5〕
- [ ] 6.1 新增 `WealthPickerSheet.vue`：搜索高亮、4 个筛选下拉、「只看我能买的」、超出承受能力标注、已选满置灰并提示
- [ ] 6.2 `App.vue` 读写 `?compare=`，刷新保持；快捷语增加「对比理财产品」，打开空对比页；返回对话时保留滚动位置
- [ ] 6.3 `npm run build` 通过；预览台截图与画板「添加产品 · 搜索与筛选」「添加产品 · 无结果与已选满」逐项对照

## 7. 端到端联调与验收 〔测试｜4h｜前置 1, 2, 3, 4, 5, 6, 8〕
- [ ] 7.1 合并各分支后，Playwright 新增用例：测评过期用户申购 → 问卷 → 保存 → 直接出申购确认卡；推荐 → 「第一个和第二个哪个好」→ 产品确认卡 → 对比卡 → 查看完整对比 → 刷新保持 → 添加第 4 款
- [ ] 7.2 全量检查：`npm run spec:check`、`make test`、`apps/web` 的 `npm run build` 和 Playwright 全部通过
- [ ] 7.3 Codex 审查后端和前端改动，处理有效意见
- [ ] 7.4 真实模型回归：用 DeepSeek 跑理财相关的对话回归集，记录通过数（未执行：等实现完成）
- [ ] 7.5 用户在预览台验收对比卡、对比页和测评接回（未执行：等实现完成）

## 8. 序号指代产品的确认卡 〔后端｜4h〕
- [ ] 8.1 对比和申购里出现序号时，按 `wealth_picks` 解析产品，暂存到会话 `wealth_pick_pending`，返回 `clarify` 产品确认卡（选项「是这几款」和「不是，我重新说」），说产品名时不出卡
- [ ] 8.2 处理 `wealth_pick_confirm` 回传：核对 codes 与暂存一致后调用 `compare` 或 `propose_subscribe`，申购金额只用暂存的用户原话；取消时清除暂存并请用户说产品名
- [ ] 8.3 后端测试覆盖规格「按序号指代产品时先确认」的 5 个场景；把现有「买第一个」类测试改成先点确认，`make test` 全部通过

## 跟进
- 适合人群的中括号占位文案，等产品确认后替换，替换后重新跑合规测试。
- 公网实例 saydo.leeyl.de 的部署随 REQ-0011 流程走，需要用户批准。
