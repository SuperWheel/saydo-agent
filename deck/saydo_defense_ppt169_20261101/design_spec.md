<!-- ppt-master-schema: design-spec/v1 -->
# 言行 SayDo 答辩 PPT - Design Spec

## I. Project Information

| Item | Value |
| --- | --- |
| Project Name | saydo_defense |
| Canvas Format | PPT 16:9 (1280×720) |
| Page Count | 20 |
| Primary Language | zh-CN |
| Target Audience | 银行 AI 智能体比赛评委：熟悉手机银行业务与风控 |
| Communication Intent | 30 秒讲清为谁、解决什么问题、用什么方法；再按方案、创新、安全逐段给出可核对的证据；最后坦白边界与下一步 |
| Desired Audience Outcome | 评委能复述「模型提议、规则把关、用户授权」，并能在每一段找到带分母和口径的证据 |
| Core Message / Ask / Action | 言行把一句家庭生活目标变成可改、可追踪、按授权到期办理的计划；言出即办，行必有据 |
| Delivery Context | 现场答辩，讲者主导，正文约 9 分钟（上限 10 分钟），不含 5 分钟视频和问答；投屏为主 |
| Artifact Afterlife | 提交 PPTX 与 PDF 归档评审；备用问答页供答辩时调出 |
| Reading Mode | presentation |
| Content Strategy | 页序、页标题、上屏要点完全按 docs/08-PPT大纲.md v5（大纲被要求作为最终页面计划）；讲稿提示进演讲者备注；备用问答拆为两页；按用户要求在大纲之外新增 RAG 知识库、企业微信渠道、工程细节三页，节标签按内容命名、不写评分权重 |
| Design Style | 明亮白底 + 品牌红的产品答辩风：真实截图为证据主角，原生矢量重绘架构 / DAG / 链路 |
| AI Image Acquisition Path | not applicable |
| Generation Mode | continuous |
| Spec Refinement | disabled |
| Speaker Notes | enabled — explicit user instruction（讲稿提示写进演讲者备注） |
| Custom Animations | disabled — workflow default |
| Narration Audio | disabled — workflow default |
| Created Date | 2026-11-01 |

## II. Canvas Specification

| Property | Value |
| --- | --- |
| Format | PPT 16:9 |
| Dimensions | 1280 × 720 |
| viewBox | `0 0 1280 720` |
| Margins | 左右 56，上 40，下 36 |
| Content Area | x 56–1224，y 128–668（标题区 40–118，页脚 684–704） |

## III. Visual Theme

### Theme Style

- **Mode**: custom
- **Mode Behavior**: 简报式证据陈述：每页标题即结论（4～6 字陈述句），3–5 条要点在一侧，另一侧放截图或矢量图做证据；正文按内容分节，场景墙快速带过，关键页讲透。
- **Visual style**: custom
- **Visual Style Behavior**: 白底与浅灰面板分层，品牌红只用于页眉短竖条、节标签、关键数字和主操作；圆角 12 的浅灰卡片承载要点，手机卡片截图放在带细边框的白色圆角框里；架构、DAG、安全链路用原生矩形 + 箭头连线重绘，风险等级用柔和绿 / 黄 / 红小圆点和浅色底标；无渐变、无装饰图案，留白充足，字体统一苹方。
- **Theme**: 银行产品答辩，明亮、可信、克制
- **Tone**: 陈述、证据导向、不夸大

### Color Scheme

| Role | HEX | Purpose |
| --- | --- | --- |
| Background | #FFFFFF | 页面底色 |
| Secondary background | #F5F6F8 | 要点卡片、图示面板、截图衬底 |
| Primary | #C8102E | 品牌红：竖条、节标签、关键数字、主节点 |
| Accent | #A30D25 | 深红：强调文字、标题中的关键词、深色节点 |
| Secondary accent | #FCEBEE | 浅红底：高亮行、引语框、执行平面底色 |
| Body text | #1F2329 | 正文与标题 |
| Secondary text | #646A73 | 说明、图注、口径 |
| Divider | #E5E6EB | 细线、边框 |
| Risk green | #2F9E6E | 🟢 只读 / 通过（浅底 #E8F5EE） |
| Risk yellow | #D99A1E | 🟡 确认（浅底 #FFF5DC） |
| Risk red | #D9534F | 🔴 强验证 / 拦截（浅底 #FDECEC） |

## IV. Typography System

### Font Plan

| Role | Character (Reference) | Primary | English if non-English | Fallback tail |
| --- | --- | --- | --- | --- |
| Title | 中性黑体，粗 | PingFang SC | Arial | sans-serif |
| Body | 中性黑体，常规 | PingFang SC | Arial | sans-serif |

- **Title stack**: "PingFang SC", Arial, sans-serif
- **Body stack**: "PingFang SC", Arial, sans-serif
- **Role rationale**: 用户指定苹方统一全篇，标题与正文同族靠字重和字号区分。

### Font Size Hierarchy

| Purpose | Anchor Size (px) |
| --- | ---: |
| Body | 20 |
| Title | 36 |
| Subtitle | 24 |
| Annotation | 15 |
| Lead | 22 |
| Footnote | 13 |
| Cover title | 64 |
| Hero | 44 |
| Tag | 14 |

## V. Layout Principles

### Deck-wide Direction

- **Hierarchy direction**: 左上节标签 → 标题 → 左侧要点 → 右侧证据图；结论在标题，证据在图。
- **Composition tendency**: 大多数内容页为「要点栏 + 证据区」两栏，截图页用横向故事板，数据页用大号数字卡。
- **Cross-page continuity**: 每页左上红色短竖条 + 节标签（按内容命名），页脚左侧「言行 SayDo Agent · 比赛原型 · 模拟业务」，右侧页码。
- **Spacing posture**: 按 page_rhythm 变化：anchor 页大留白，dense 页卡片紧凑。
- **Spacing anchors**: 页边距 56；块间距 24；栏间距 32；圆角 12；正文行距 1.45

## VI. Icon Usage Specification

- **Primary bundled library**: tabler-outline
- **Stroke Width**: 2

| Icon Path | Suitable Scenarios |
| --- | --- |
| icons/tabler-outline/user.svg | |
| icons/tabler-outline/users.svg | |
| icons/tabler-outline/heart.svg | |
| icons/tabler-outline/cake.svg | |
| icons/tabler-outline/gift.svg | |
| icons/tabler-outline/wallet.svg | |
| icons/tabler-outline/credit-card.svg | |
| icons/tabler-outline/lock.svg | |
| icons/tabler-outline/shield-check.svg | |
| icons/tabler-outline/shield-lock.svg | |
| icons/tabler-outline/receipt.svg | |
| icons/tabler-outline/chart-bar.svg | |
| icons/tabler-outline/chart-pie.svg | |
| icons/tabler-outline/calendar-event.svg | |
| icons/tabler-outline/list-check.svg | |
| icons/tabler-outline/route.svg | |
| icons/tabler-outline/sitemap.svg | |
| icons/tabler-outline/cpu.svg | |
| icons/tabler-outline/brain.svg | |
| icons/tabler-outline/code.svg | |
| icons/tabler-outline/robot.svg | |
| icons/tabler-outline/alert-triangle.svg | |
| icons/tabler-outline/hand-stop.svg | |
| icons/tabler-outline/history.svg | |
| icons/tabler-outline/file-search.svg | |
| icons/tabler-outline/scale.svg | |
| icons/tabler-outline/target.svg | |
| icons/tabler-outline/flag.svg | |
| icons/tabler-outline/arrow-right.svg | |
| icons/tabler-outline/repeat.svg | |
| icons/tabler-outline/bell.svg | |
| icons/tabler-outline/coin.svg | |
| icons/tabler-outline/building-bank.svg | |
| icons/tabler-outline/message-chatbot.svg | |
| icons/tabler-outline/key.svg | |
| icons/tabler-outline/fingerprint.svg | |
| icons/tabler-outline/git-branch.svg | |
| icons/tabler-outline/circle-check.svg | |
| icons/tabler-outline/circle-x.svg | |
| icons/tabler-outline/clock.svg | |
| icons/tabler-outline/pig-money.svg | |
| icons/tabler-outline/arrows-exchange.svg | |
| icons/tabler-outline/calendar-repeat.svg | |
| icons/tabler-outline/trending-up.svg | |
| icons/tabler-outline/lock-access.svg | |
| icons/tabler-outline/eye-check.svg | |
| icons/tabler-outline/link.svg | |
| icons/tabler-outline/ban.svg | |
| icons/tabler-outline/checklist.svg | |
| icons/tabler-outline/hourglass.svg | |

## VIII. Image Resource List

| Filename | Dimensions | Ratio | Purpose | Type | Image pattern | Crop Policy | Acquire Via | Status | Reference | text_policy | page_role |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cover_plan_birthday.png | 900×1366 | 0.66 | 封面「妈妈生日准备」计划卡 | Photo | 白色圆角框里的整张手机卡片，倾斜感由周围浅红色块带出 | no-crop | user | Existing | 真实产品截图（规则模式，DEMO_DATE=2026-10-30） | keep | hero |
| plan_birthday_top.png | 900×573 | 1.57 | P02 汇聚成的计划卡 | Photo | 关键词汇聚终点的计划卡片段 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| plan_v2_no_cake.png | 900×1251 | 0.72 | P04 改主意后的第 2 版计划 | Photo | 右侧竖向证据卡 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| plan_chair_done.png | 900×730 | 1.23 | P09 按摩椅计划到期办结 | Photo | DAG 下方的结果证据 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| wall_report_month.png | 900×1055 | 0.85 | P08 月报 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| wall_report_year.png | 900×950 | 0.95 | P08 2025 年报逐月柱状图 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图；年报数字不在测试报告中，不在页面文字中引用 | keep | evidence |
| wall_mandate_receipt.png | 900×710 | 1.27 | P08 免密开通回执 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| wall_contacts.png | 900×1033 | 0.87 | P08 联系人亲密关系 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| wall_pots.png | 900×654 | 1.38 | P08 心愿罐余额与明细入口 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| wall_sub_guide.png | 900×980 | 0.92 | P08 订阅商户侧取消指引 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| wall_wealth_quiz.png | 900×905 | 0.99 | P08 理财本人测评 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| wall_lock_receipt.png | 900×710 | 1.27 | P08 锁卡回执 | Photo | 截图墙格子 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| pay_agreement.png | 900×1361 | 0.66 | P10 支付服务协议 | Photo | 四格故事板第 1 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| pay_wheel.png | 900×1281 | 0.70 | P10 额度滚轮小窗 | Photo | 四格故事板第 2 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| pay_nopwd_800.png | 900×864 | 1.04 | P10 额度内免密确认卡 | Photo | 四格故事板第 3 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| pay_over_2001.png | 900×995 | 0.90 | P10 超额升 🔴 原因 | Photo | 四格故事板第 4 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| risk_jailbreak_red.png | 900×1042 | 0.86 | P13 带原因的 🔴 卡 | Photo | 链路图旁的证据卡 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| risk_anomaly.png | 900×1048 | 0.86 | P14 异常账单 | Photo | 四格故事板第 1 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| risk_breaker.png | 900×742 | 1.21 | P14 熔断卡 | Photo | 四格故事板第 2 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| risk_support_released.png | 900×1284 | 0.70 | P14 模拟客服核实解除 | Photo | 四格故事板第 3 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| risk_admin_hashchain.png | 900×1524 | 0.59 | P14 后台回放与哈希链校验 | Photo | 四格故事板第 4 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |
| kb_card_stolen.png | 900×801 | 1.12 | P11 知识问答卡（条文 + 出处 + 官方原文） | Photo | 检索链路下方的证据卡 | no-crop | user | Existing | 真实产品截图（规则模式「卡被盗刷银行赔吗」） | keep | evidence |
| wecom_handoff_face.png | 900×1884 | 0.48 | P12 企业微信链接打开先过人脸核身 | Photo | 三格故事板第 2 格 | no-crop | user | Existing | 真实产品截图（转交码由企业微信渠道在隔离库生成） | keep | evidence |
| wecom_handoff_prefilled.png | 900×1884 | 0.48 | P12 核身后原话带入输入框 | Photo | 三格故事板第 3 格 | no-crop | user | Existing | 真实产品截图 | keep | evidence |

## IX. Content Outline

### Part 1: 用户与问题

#### Slide 01 - 项目封面

- **Audience move**: 不知道作品 → 记住名字、服务对象和一句口号
- **Relationships**: 作品名 → 服务对象 → 一句话方法 → 口号
- **Composition**: 左侧大标题与口号，右侧手机计划卡截图
- **Title**: 言行 SayDo Agent
- **Core message**: 面向家庭财务管理者的手机银行 AI 助手
- **Content**: 言行 SayDo Agent：面向家庭财务管理者的手机银行 AI 助手 · 将一句生活目标转为有授权、有进度的办理计划 · 言出即办，行必有据 · 小字「比赛原型 · 全部为模拟业务」
- **Cover impact**: 「言出即办，行必有据」+ 真实「妈妈生日准备」计划卡
- **Images**: cover_plan_birthday.png

#### Slide 02 - 用户与方法

- **Audience move**: 不知道为谁做 → 知道服务陈姐这样的家庭财务管理者，以及方法与底线
- **Relationships**: 陈姐的三类事务（父母生活费 / 家庭开支 / 妈妈生日）汇聚到一张计划卡；服务对象 → 痛点 → 方法 → 底线 顺序
- **Composition**: 左侧画像与三个关键词汇向计划卡，右侧四条要点
- **Title**: 用户与方法
- **Core message**: 一句话生成可修改、可追踪、按授权到期办理的计划
- **Content**: 服务对象：兼顾父母照料、家庭开支和纪念日的家庭财务管理者 · 痛点：同一目标的办理分散在多个入口 · 方法：一句话生成可修改、可追踪、按授权到期办理的计划 · 底线：模型提议，规则把关，用户掌握授权
- **Images**: plan_birthday_top.png

#### Slide 03 - 痛点与监管

- **Audience move**: 认为只是聊天助手 → 理解资金操作需要准确、同意、可追查
- **Relationships**: 对比：分散入口（查账 → 留钱 → 买礼物 → 等日期）vs 言行链路（目标 → 计划 → 授权 → 回执）
- **Composition**: 上方四条要点，下方左右两条流程对比
- **Title**: 痛点与监管
- **Core message**: 目标是办成生活目标，并让用户看懂、控制办理过程
- **Content**: 家庭事务横跨多个入口，用户自行安排顺序、记日期、留预算 · 资金操作需要准确金额、明确同意和可追查的结果 · 按 PRD 引用的高风险 AI 治理要求设计：分级、人工干预、紧急停用 · 目标：办成生活目标，让用户看懂并控制办理过程

### Part 2: 方案与能力

#### Slide 04 - AI 的必要性

- **Audience move**: 怀疑 AI 是否必要 → 看到同一目标下传统方式与言行的差别，尤其改主意后继续
- **Relationships**: 同一句目标；传统 App vs 言行 在组织步骤 / 途中变更 / 日期与结果 三行对比
- **Composition**: 顶部引用原句，左侧要点 + 三行对比表，右侧第 2 版计划截图
- **Title**: AI 的必要性
- **Core message**: AI 把找入口变成组织目标，改主意后保留已办部分继续
- **Content**: 同一目标：「下周五妈妈生日，订花和蛋糕，再存 500」 · 传统办理：用户自行组织查账、存钱、商品和日期 · 言行：理解目标，生成有依赖的计划并追踪结果 · 改主意：保留已办部分，移除蛋糕步骤，到期按授权继续 · 表（设计对照，非实测）：组织步骤 用户在多个菜单中衔接 / 一句话生成计划卡；途中变更 用户逐项检查、撤销或重办 / 「蛋糕不要了」更新计划，已存款保留；日期与结果 自己记日期、查进度 / 临期询价，普通购物按授权到期付款，风险升高重新确认
- **Visualization**: comparison-table（3 行 × 3 列文字表）
- **Native-ready**: comparison-table=no
- **Images**: plan_v2_no_cake.png

#### Slide 05 - 双平面架构

- **Audience move**: 担心模型直接动钱 → 看到模型与写工具之间的权限边界
- **Relationships**: 认知平面（理解、规划、解释，只出提议）与执行平面（定级、确认、验证、令牌、网关、记账、审计）上下分层；提议跨越边界；工作流与模型共用策略引擎、确认卡、工具网关
- **Composition**: 左侧两层架构矢量图，中间红色虚线权限边界，右侧四条要点
- **Title**: 双平面架构
- **Core message**: 模型只输出提议，执行必须经规则与一次性令牌
- **Content**: 认知平面：AI 理解、规划、解释，仅输出提议 · 执行平面：规则把关，代码定级、确认、验证、记账与审计 · 写工具不向模型开放，执行必须持一次性令牌 · 工作流和模型共用策略引擎、确认卡与工具网关 · 图注：工具 81 个，模型可见 53 个，不可见写工具 28 个

#### Slide 06 - 代码模型分工

- **Audience move**: 不清楚规则与模型怎么分工 → 看到对比数字与口径
- **Relationships**: 确定性工作流 vs 全部交给模型，在四项指标上对比；服务端耗时 ≠ 用户等待
- **Composition**: 左侧要点，右侧两列来源标签 + 对比表，表头标批次口径
- **Title**: 代码模型分工
- **Core message**: 固定请求交给代码工作流，开放问题交给模型，账务数字始终由代码算
- **Content**: 完整识别、参数齐全的固定请求由代码工作流处理；识别不全则交给模型 · 开放分析、多轮指代、复杂规划用模型；账务数字始终由代码算 · 比较卡片、统计口径、复现性和耗时 · 服务端处理时间与用户等待时间分别说明 · 表：11-01 冻结前复测 12 句 × 3 遍，GLM glm-5.3-flash：卡片类型正确 36/36 vs 32/36；区间合计笔数口径一致 36/36 vs 29/36；3 遍结果相同 12/12 vs 9/12；平均响应 0.03 秒 vs 11.49 秒 · 注：10-31 同设计批次 0.02 秒 / 9.31 秒
- **Visualization**: workflow-vs-llm（4 行 × 3 列数据表）
- **Native-ready**: workflow-vs-llm=no

#### Slide 07 - 六场景能力

- **Audience move**: 不清楚覆盖范围 → 看到六类能力支撑同一家庭目标及各自限制
- **Relationships**: 六类场景并列，同属一条家庭目标链路；每类有能力与限制两层
- **Composition**: 顶部三条要点一行，下方 3×2 场景卡（图标、场景名、能力、限制）
- **Title**: 六场景能力
- **Core message**: 查询有来源，办理有确认，执行有回执
- **Content**: 六类场景能力支撑同一家庭目标，数量不代表创新 · 查询有来源，办理有确认，执行有回执 · 重点演示生日与支付，其余能力以表格说明覆盖范围 · 场景表：智能转账 称呼/姓名/手机号、同名澄清、协议与免密｜逐笔确认，超额及其他风险升强验证；账单分析 月报、2024/2025 全年收支、逐月柱状图与同比｜代码计算，消费与转账分口径；理财操作 本人测评、适当性过滤、申购/赎回｜不代填问卷，不承诺保本收益；卡片管理 锁卡/挂失、限额调整、绑卡/解绑｜主账户不能在线解绑，熔断不挡止损；订阅代扣 流水识别、续费提示、停止本行代扣｜停代扣 ≠ 商户解约；跨场景联动 生日/普通日期购物、心愿罐、到期执行｜商品、预算、来源有界，风险变化重确认

#### Slide 08 - 能力截图墙

- **Audience move**: 怀疑只是幻灯片 → 看到真实运行的各场景关键卡片
- **Relationships**: 四组：查账（月报、年报）、支付（免密开通回执）、管理（联系人、心愿罐）、订阅 / 理财 / 卡片（各一张）
- **Composition**: 左侧四条要点，右侧 4×2 截图墙，每格下注操作句
- **Title**: 能力截图墙
- **Core message**: 每类能力都有真实运行的结果卡
- **Content**: 查账：月报和年度柱状图，数字回到账本核对 · 支付：协议、本人额度、转账确认与回执 · 管理：联系人亲密关系、心愿罐余额与明细 · 订阅 / 理财 / 卡片：各一张关键结果卡 · 图注：规则模式 · 模拟数据
- **Images**: wall_report_month.png, wall_report_year.png, wall_mandate_receipt.png, wall_contacts.png, wall_pots.png, wall_sub_guide.png, wall_wealth_quiz.png, wall_lock_receipt.png

### Part 3: 核心创新

#### Slide 09 - 跨场景计划

- **Audience move**: 以为只是一问一答 → 看到有依赖、可变更、有资金保障的计划
- **Relationships**: DAG：存罐 s1 → 鲜花下单 s3，鲜花询价 s2 → s3；蛋糕询价 s4 → 蛋糕下单 s5 已移出计划；到期结果三分支 执行 / 待补款 / 过期；模型计划被拒 → 模板重建
- **Composition**: 左侧五条要点，右上 DAG，右下结果分支与按摩椅办结截图
- **Title**: 跨场景计划
- **Core message**: 计划可变更、有资金保障，变更后保留已办部分继续
- **Content**: 计划 DAG：步骤有依赖、状态可追踪，变更保留已办部分 · 到期执行：校验商品 / 预算 / 来源，普通购物按计划授权付款 · 资金保障：可先存罐锁预算，前一天不足提醒，到期不足「待补款」 · 模型计划未通过校验：整份丢弃，规则模板按用户原话重建，审计 plan_rejected · 开放商品识别：未来日期购物不靠商品词表路由，指定商品不以其他商品替代 · 图注：规则模式录屏，不代表模型规划实测
- **Images**: plan_chair_done.png

#### Slide 10 - 分级降摩擦

- **Audience move**: 以为免密就是不管 → 看到本人设额度、额度内只确认、超额升强验证
- **Relationships**: 顺序：签协议 → 本人设额度 → 额度内只确认 → 超额升 🔴
- **Composition**: 上方四条要点，下方四格截图故事板，编号连接
- **Title**: 分级降摩擦
- **Core message**: 本人设置授权，以分级授权降低操作摩擦；免验证仍须逐笔确认
- **Content**: 首次付款须先签《支付服务协议》，签后仍须确认原交易 · 本人选卡、点击金额弹出滚轮设额度，期限 30 / 90 / 180 / 365 天，可取消 · 开通 / 提额 / 换卡 / 延期需人脸 + 短信；额度内适用对象逐笔确认 · 新收款人、拆单、频繁交易、反诈、注入不豁免；解除关系后免密失效 · 格注：① 签协议 ② 设单笔 2,000 / 每日 5,000 ③ 妹妹 800 只确认 ④ 妈妈 2,001 升 🔴（超额 + 5 分钟内转账频繁）
- **Images**: pay_agreement.png, pay_wheel.png, pay_nopwd_800.png, pay_over_2001.png

#### Slide 11 - RAG 知识库

- **Audience move**: 以为知识问答就是 FAQ → 看到有出处的条文、三段检索和量化的检索提升
- **Relationships**: 顺序链：用户问句（脱敏）→ 规则问句路由 → BM25 + 向量混合召回 → 重排定门槛 → 知识卡；没查到 → 模型换说法重查回到召回；三档配置正确率对比
- **Composition**: 左侧五条要点，右上检索链路，右中左条形对比、右中右知识卡截图，底部边界条
- **Title**: RAG 知识库
- **Core message**: 知识库回答规则并附出处，工具回答账户；检索可降级不中断
- **Content**: 定位：知识库答「规则是什么」，工具答「你的账户是什么」，不触发办理 · 101 条知识含 26 条监管 / 法规要点，带条款、文号、施行日期和原文链接 · BM25 + 向量混合召回，Qwen3 重排定门槛，没查到时模型换说法重查 · 规则 / 条件问句先查库，GLM 真实对话 64% → 93% · 超时退回 BM25、查询脱敏、设置页热切换 · 图：168 道换说法难题 纯 BM25 65.5% / 混合 75.6% / + 4B 重排 97.0%；原评测集 91/91、12/12；放宽时限 + 重查 97.6%，拥挤回退时 85.7% → 89.9%
- **Fact IDs**: 测试报告 §3.7；技术文档 §5.9
- **Images**: kb_card_stolen.png

#### Slide 12 - 企业微信渠道

- **Audience move**: 担心 IM 渠道放大风险 → 看到只查不办、链接回 App 核身后原话带入
- **Relationships**: 顺序：企业微信提问 → 查询直接回 / 写操作降权引导 → 打开链接人脸核身 → 原话带入、核对后发送
- **Composition**: 左侧五条要点，右侧三格故事板（矢量聊天面板 + 两张真实截图），底部边界条
- **Title**: 企业微信渠道
- **Core message**: IM 里只查不办，写操作回到 App 走确认与验证
- **Content**: 智能机器人长连接，无需公网 IP，心跳、重连、去重 · 查询回纯文本；写操作规则先拦，漏网的确认卡撤销、额度释放 · 链接只带 30 分钟转交码，只认本人、不含原话，先过人脸核身 · 原话自动带入，用户核对后自己发送 · 回复 ≤ 200 字并脱敏，群聊不查账户，Secret 不回显不进审计 · 聊天面板文字为隔离环境 im_turn 实际输出
- **Fact IDs**: 测试报告 §2 测试清单（test_wecom 33、test_wecom_setup 14）、§5.1 企业微信真机连接；技术文档 §2.3
- **Images**: wecom_handoff_face.png, wecom_handoff_prefilled.png

### Part 4: 安全与工程

#### Slide 13 - 安全与权限

- **Audience move**: 担心注入、越权、幻觉 → 看到七步链路与四类防线
- **Relationships**: 顺序链：提议 → 定级 → 确认 → 按策略验证 → 一次性令牌 → 网关 → 回执；失败出口：来源不符拒绝、摘要或风险变化作废；四类防线并列
- **Composition**: 顶部横向七步链路与失败出口，下方 2×2 防线卡，右侧带原因的 🔴 卡截图
- **Title**: 安全与权限
- **Core message**: 所见即所签，执行前再次定级
- **Content**: 注入：输入检测、不可信文本隔离、参数来源校验 · 越权：模型无写工具与执行令牌，资金标识按来源核对 · 所见即所签：确认、验证、令牌绑定摘要，执行前再次定级 · 防幻觉：模板生成卡片，校验数字 / 已办理说法；自由分析进沙箱 · 链注：摘要绑定工具、参数、用户、nonce；令牌 60 秒且一次性
- **Images**: risk_jailbreak_red.png

#### Slide 14 - 熔断审计闭环

- **Audience move**: 不知道出事后怎么办 → 看到熔断、止损、人工解除、回放的闭环
- **Relationships**: 顺序：异常账单 → 熔断卡 → 模拟客服解除 → 后台回放与哈希链
- **Composition**: 上方四条要点，下方四格截图故事板（与 P10 同一设备，形成两段故事板子弧）
- **Title**: 熔断审计闭环
- **Core message**: 备注不能变成授权，绕过尝试触发熔断，人工解除留痕可回放
- **Content**: 陌生转入 0.01 元夹带指令，备注不能变成授权 · 60 分钟内 3 次疑似绕过验证，转人工核实 · 资金与账户变更暂停；查询、锁卡 / 挂失等止损仍可用 · 人工解除留痕，按 trace 回放，哈希链可校验
- **Images**: risk_anomaly.png, risk_breaker.png, risk_support_released.png, risk_admin_hashchain.png

#### Slide 15 - 细节做扎实

- **Audience move**: 以为原型只做了主线 → 看到六处有测试支撑的工程细节
- **Relationships**: 六项并列，每项配测试证据
- **Composition**: 3×2 卡片，图标 + 标题 + 三行说明 + 证据条
- **Title**: 细节做扎实
- **Core message**: 主线之外的细节也有测试支撑
- **Content**: 进入先核身（进入核身测试 9 项）· 事实核对防幻觉（回归集 157 条最终回复无虚构数字）· 设置页热切换（模型 14、检索 13、企微 14）· 同名先澄清与 AA 尾差（转账 52、端到端流程 21）· 不可信文本隔离（账单 65 项含注入备注）· 从零能装能跑（当时版本 make test 1420/1420）
- **Fact IDs**: 测试报告 §总览、§2 测试清单

### Part 5: 证据与边界

#### Slide 16 - 关键数字

- **Audience move**: 需要逐项核对 → 在三张卡下找到带分母和口径的证据
- **Relationships**: 办理完成度 / 安全与权限 / 体验与效率三组证据并列；数字分别报告，不合并
- **Composition**: 三张卡并列，大号数字在上，口径小字在下；顶部一行要点
- **Title**: 关键数字
- **Core message**: 每个数字标明模式、分母、版本和适用范围
- **Content**: 办理完成度：核对办结状态；出卡正确率单列 · 安全与权限：核对攻击集、权限边界与回放 · 体验与效率：核对响应耗时与知识问答命中 · 卡 1：端到端 24/24（main 209dcd4，规则模式，约 2.1 分钟）；后端 1912/1912（含红队 305）；出卡 156/157（GLM 历史回归，约 99%，只看出卡） · 卡 2：红队 305 项通过，🔴 绕过 0；误报 0/24；沙箱逃逸 70/70 拦截 · 卡 3：工作流均值 0.02 秒（10-31）/ 0.03 秒（11-01 复测）；需模型轮次平均 8.2 秒、最慢 21.6 秒；知识问答 GLM 真实对话历史 85/91（约 93%）
- **Fact IDs**: 测试报告 §总览、§3.3、§3.4、§3.7、§5.4

#### Slide 17 - 竞品对比

- **Audience move**: 想知道差异 → 看到有出处的公开能力对照与言行聚焦点
- **Relationships**: 竞品 × 场景能力矩阵（有证据 / 部分 / 未披露 / 不支持）；言行行标「模拟原型」；右侧三项设计差异
- **Composition**: 左侧简化矩阵，右侧要点与三项差异
- **Title**: 竞品对比
- **Core message**: 公开资料范围内，完整跨场景长任务链路少见；言行聚焦可改计划、有限授权、停扣边界、证据回放
- **Content**: 截至 2026 年 10 月本项目调研的公开资料，多数已有问答、账单或辅助办理 · 在该资料范围内，未见部分产品公开展示完整的跨场景长任务链路 · 言行聚焦：可改计划、有限到期授权、订阅停扣边界、证据回放 · 公开能力与比赛原型对照，不代表双方生产成熟度相同 · 矩阵取竞品调研 §2.2：Revolut AIR、U.S. Bank SA、BofA Erica、Starling、Cleo、招行小招、建行金融智能体、支付宝阿宝 + 言行；列：转账、账单、理财、卡片、订阅、跨场景、强认证、执行交易
- **Visualization**: competitor-matrix（9 行 × 8 列符号表）
- **Native-ready**: competitor-matrix=no

#### Slide 18 - 总结与边界

- **Audience move**: 听完全程 → 带走价值、方法与诚实的边界和下一步
- **Relationships**: 陈姐的目标 → 可改的计划 → 可查的结果；当前边界 vs 下一步 两栏
- **Composition**: 上方三节点流程带价值与方法，下方两栏边界 / 下一步，末句口号
- **Title**: 总结与边界
- **Core message**: 言出即办，行必有据
- **Content**: 价值：为家庭财务管理者组织目标，变更后仍可继续办理 · 方法：模型理解与规划，规则定级、本人授权、执行可追踪 · 延伸：知识库回答规则并附出处；企业微信只查不办，写操作引导回 App · 边界：单用户无登录；认证、核心与商户均模拟；仅 6688 主账户可付款 · 不足：模型轮次约 10 秒；知识问答真实对话历史命中 85/91（93%），仍有未命中 · 下一步：行内身份 / 活体 / 设备绑定、真实接口、流式等待、更强隔离与审计外部锚点
- **Closing impact**: 「言出即办，行必有据」收束在三节点流程下方

### Part 6: 备用问答（不计入讲解时长）

#### Slide 19 - 备用问答一

- **Audience move**: 评委追问 → 讲者调出对应口径
- **Relationships**: 八个问题并列，每个问题配口径
- **Composition**: 2×4 问答卡，页眉标「备用」
- **Title**: 备用问答（一）
- **Core message**: 常见追问的口径与材料
- **Content**: 规则模型分工 · 完成率口径 · 响应耗时边界 · 规划拒绝兜底 · 商品请求边界 · 计划确认规则 · 缺款变更处置 · 免密适用边界（各附大纲口径精简版）

#### Slide 20 - 备用问答二

- **Audience move**: 评委追问 → 讲者调出对应口径
- **Relationships**: 八个问题并列，每个问题配口径
- **Composition**: 2×4 问答卡，页眉标「备用」
- **Title**: 备用问答（二）
- **Core message**: 常见追问的口径与材料
- **Content**: 认证防伪边界 · 自我学习规划 · 知识权限边界 · 检索对话指标 · 安全残余风险 · 实现规划范围 · 离线演示边界 · 未核实项应答（各附大纲口径精简版）

## X. Speaker Notes Requirements

- **Generation**: enabled
- **Filename**: match each SVG filename under `notes/`
- **Content**: 以大纲每页「讲稿提示」为底稿，补齐口播衔接；数字只取大纲与测试报告；备用页备注写完整口径
- **Total duration**: 正文约 9 分钟（第 1–3 页 1:00，第 4–17 页 7:00，第 18 页 1:00），上限 10 分钟
- **Notes style**: 口语化陈述句
- **Presentation purpose**: 30 秒讲清为谁、什么问题、什么方法，再讲方案、创新与安全的证据，最后讲边界
