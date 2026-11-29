<!-- ppt-master-schema: design-spec/v1 -->
# 言行 SayDo 决赛答辩 PPT - Design Spec

## I. Project Information

| Item | Value |
| --- | --- |
| Project Name | saydo_final |
| Canvas Format | PPT 16:9 (1280×720) |
| Page Count | 14 |
| Primary Language | zh-CN |
| Target Audience | 银行 AI 智能体比赛决赛评委：熟悉手机银行业务与风控，刚看完 HTML 现场演示 |
| Communication Intent | 演示讲「能做什么」，PPT 讲「为什么这样设计、靠什么做到、凭什么可信」；按赛题三项核心技术要求（权限分级、安全机制、意图理解与任务规划）逐项对照 |
| Desired Audience Outcome | 评委能复述「大模型负责听懂，确定性系统负责办事」，并能把每项赛题要求对到一页证据 |
| Core Message / Ask / Action | 言行让大模型只负责听懂和规划，资金动作交给确定性系统和分级核身；言出必行，行必有据 |
| Delivery Context | 决赛现场答辩，讲者主导，PPT 部分 7 分钟，接在 HTML 现场演示之后；投屏为主 |
| Artifact Afterlife | 提交 PPTX 与 PDF 归档评审 |
| Reading Mode | presentation |
| Content Strategy | 页序与要点按用户在对话中确认的第四版思维导图（12 页正文 + 封面）；沿用初赛 PPT（saydo_defense_ppt169_20261101）的版式、配色和组件，竞品对比、RAG 知识库两页原样保留，代码模型分工、关键数字、双平面架构三页改版后保留；配图改用答辩演示 HTML 的最新画面（李明的故事线） |
| Design Style | 与初赛一致：明亮白底 + 品牌红的产品答辩风，真实截图为证据，原生矢量重绘链路 |
| AI Image Acquisition Path | not applicable |
| Generation Mode | continuous |
| Spec Refinement | disabled |
| Speaker Notes | enabled — explicit user instruction（写演讲稿） |
| Custom Animations | disabled — workflow default |
| Narration Audio | disabled — workflow default |
| Created Date | 2026-11-29 |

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
- **Mode Behavior**: 简报式证据陈述：标题即结论，要点在一侧，截图或矢量图做证据在另一侧；每页对应一项赛题要求或一组证据。
- **Visual style**: custom
- **Visual Style Behavior**: 白底与浅灰面板分层，品牌红只用于页眉短竖条、节标签、关键数字和主节点；圆角 12 的浅灰卡片承载要点，手机截图放在细边框白色圆角框里；链路用原生矩形 + 箭头重绘，风险等级用柔和绿 / 黄 / 红；无渐变、无装饰图案。
- **Theme**: 银行产品答辩，明亮、可信、克制
- **Tone**: 陈述、证据导向、不夸大

### Color Scheme

| Role | HEX | Purpose |
| --- | --- | --- |
| Background | #FFFFFF | 页面底色 |
| Secondary background | #F5F6F8 | 要点卡片、图示面板 |
| Primary | #C8102E | 品牌红：竖条、节标签、关键数字、主节点 |
| Accent | #A30D25 | 深红：强调文字 |
| Secondary accent | #FCEBEE | 浅红底：高亮行、重点卡 |
| Body text | #1F2329 | 正文与标题 |
| Secondary text | #646A73 | 说明、图注、口径 |
| Divider | #E5E6EB | 细线、边框 |
| Risk green | #2F9E6E | 绿灯（浅底 #E8F5EE） |
| Risk yellow | #D99A1E | 黄灯（浅底 #FFF5DC） |
| Risk red | #D9534F | 红灯（浅底 #FDECEC） |

## IV. Typography System

### Font Plan

| Role | Character (Reference) | Primary | English if non-English | Fallback tail |
| --- | --- | --- | --- | --- |
| Title | 中性黑体，粗 | PingFang SC | Arial | sans-serif |
| Body | 中性黑体，常规 | PingFang SC | Arial | sans-serif |

- **Title stack**: "PingFang SC", Arial, sans-serif
- **Body stack**: "PingFang SC", Arial, sans-serif
- **Role rationale**: 与初赛一致，苹方统一全篇，靠字重和字号区分层级。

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

- **Hierarchy direction**: 左上节标签 → 标题 → 要点 → 证据图；结论在标题，证据在图。
- **Composition tendency**: 内容页为「要点栏 + 证据区」两栏或对照表；数据页用大号数字卡。
- **Cross-page continuity**: 每页左上红色短竖条 + 节标签（Part N · 对应赛题要求），页脚左侧「言行 SayDo Agent · 比赛原型 · 模拟业务」，右侧页码。
- **Spacing posture**: anchor 页大留白，dense 页卡片紧凑。
- **Spacing anchors**: 页边距 56；块间距 24；栏间距 32；圆角 12；正文行距 1.45

## VI. Icon Usage Specification

- **Primary bundled library**: tabler-outline
- **Stroke Width**: 2

| Icon Path | Suitable Scenarios |
| --- | --- |
| icons/tabler-outline/brain.svg | 模型、认知平面 |
| icons/tabler-outline/code.svg | 确定性工作流 |
| icons/tabler-outline/shield-lock.svg | 执行平面、安全 |
| icons/tabler-outline/key.svg | 一次性令牌 |
| icons/tabler-outline/coin.svg | 节省调用 |
| icons/tabler-outline/scale.svg | 对照 |
| icons/tabler-outline/file-search.svg | 知识库 |
| icons/tabler-outline/message-circle.svg | 追问 |
| icons/tabler-outline/checklist.svg | 校验、证据 |
| icons/tabler-outline/alert-triangle.svg | 注入检测 |
| icons/tabler-outline/eye-check.svg | 隔离 |
| icons/tabler-outline/ban.svg | 越权拒绝 |
| icons/tabler-outline/box.svg | 沙箱 |
| icons/tabler-outline/hand-stop.svg | 熔断 |
| icons/tabler-outline/history.svg | 审计回放 |
| icons/tabler-outline/calendar-event.svg | 日历 |
| icons/tabler-outline/sitemap.svg | DAG 计划 |
| icons/tabler-outline/repeat.svg | 修改、回退 |
| icons/tabler-outline/pig-money.svg | 心愿罐 |
| icons/tabler-outline/wallet.svg | 资金保障 |
| icons/tabler-outline/lock.svg | 单次授权 |
| icons/tabler-outline/device-mobile.svg | App |
| icons/tabler-outline/world.svg | 网页 |
| icons/tabler-outline/message-chatbot.svg | 公众号 |
| icons/tabler-outline/users.svg | 用户 |
| icons/tabler-outline/building-bank.svg | 核心系统 |
| icons/tabler-outline/route.svg | 路线 |

## VII. Visualization Reference List

| Visualization | Page | Notes |
| --- | --- | --- |
| workflow-vs-llm 数据表 | P03 | 4 行 × 3 列，沿用初赛 |
| competitor-matrix 符号表 | P04 | 沿用初赛 |
| rag bar 对比 | P08 | 沿用初赛 |

## VIII. Image Resource List

| Filename | Dimensions | Ratio | Purpose | Type | Image pattern | Crop Policy | Acquire Via | Status | Reference | text_policy | page_role |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| logo.png | 512×512 | 1.00 | 封面 Logo | Photo | 标题左侧小图标 | no-crop | user | Existing | apps/web/public/icons/icon-512.png | keep | brand |
| plan_done_pot.png | 1080×1242 | 0.87 | 封面「爱人生日准备」计划全部办完 | Photo | 右侧白色圆角框里的整张卡 | no-crop | user | Existing | 答辩演示 HTML 第 7.5 步画面 | keep | hero |
| wechat_mp_qr.jpg | 430×430 | 1.00 | P14 微信公众号「言行SayDo」二维码 | Photo | 白底方框居中 | no-crop | user | Existing | 答辩演示 HTML 结尾页素材 | keep | brand |
| android_qr.png | 516×516 | 1.00 | P14 安卓 App 下载二维码 | Photo | 白底方框居中 | no-crop | user | Existing | 答辩演示 HTML 结尾页素材 | keep | brand |
| red_new_payee.png | 1080×1350 | 0.80 | P05 陌生大额转账红灯卡与原因 | Photo | 右侧竖向证据卡 | no-crop | user | Existing | 演示 2.6 | keep | evidence |
| red_loosen_limit.png | 1080×1330 | 0.81 | P06 放宽限额升红灯 | Photo | 右侧竖向证据卡 | no-crop | user | Existing | 演示 5.2 | keep | evidence |
| kb_card_stolen.png | 900×801 | 1.12 | P08 知识卡 | Photo | 沿用初赛 | no-crop | user | Existing | 初赛真实截图 | keep | evidence |
| refuse_other_account.png | 1080×810 | 1.33 | P09 越权与违规请求被拒 | Photo | 右侧证据卡 | no-crop | user | Existing | 演示 10.1 | keep | evidence |
| breaker_card.png | 1080×1170 | 0.92 | P10 熔断转人工 | Photo | 三格故事板第 1 格 | no-crop | user | Existing | 演示 10.3 | keep | evidence |
| lock_after_breaker.png | 1080×1278 | 0.85 | P10 熔断中锁卡照常 | Photo | 三格故事板第 2 格 | no-crop | user | Existing | 演示 10.4 | keep | evidence |
| admin_hashchain.png | 1080×1746 | 0.62 | P10 后台回放与哈希链 | Photo | 三格故事板第 3 格 | no-crop | user | Existing | 演示 10.6 | keep | evidence |
| plan_birthday.png | 1080×1480 | 0.73 | P11 生日计划 5 步 | Photo | 右侧双图第 1 张 | no-crop | user | Existing | 演示 7.2 | keep | evidence |
| pot_purpose_mismatch.png | 1080×1224 | 0.88 | P11 心愿罐用途不符不可选 | Photo | 右侧双图第 2 张 | no-crop | user | Existing | 演示 7.4 | keep | evidence |

## IX. Content Outline

### Part 0: 封面

#### Slide 01 - 封面

- **Audience move**: 刚看完演示 → 记住作品、团队和口号
- **Relationships**: 作品名 → 定位 → 方法 → 口号 → 团队
- **Composition**: 左侧 Logo、标题、口号与团队，右侧计划卡截图
- **Title**: 言行 SayDo Agent
- **Content**: 面向家庭财务管理者的手机银行 AI 助手 · 大模型负责听懂，确定性系统负责办事 · 言出必行，行必有据 · 团队 知行合一（队长 李依伦，队员 卫高钰）
- **Images**: logo.png, plan_done_pot.png

### Part 1: 方案总览

#### Slide 02 - 定位与架构

- **Audience move**: 看过功能 → 理解整体设计：模型只提议，系统执行
- **Relationships**: 认知平面与执行平面上下分层，权限边界隔开；提议跨越边界进入执行链路
- **Composition**: 左侧双平面架构图，右侧四条要点，底部三张事实卡
- **Title**: 定位与架构
- **Content**: 定位：家庭财务管理者要办的事分散在多类业务里，言行让他通过对话办完 · 认知平面：大模型只负责听懂和规划，只输出提议 · 执行平面：确定性系统负责定级、确认、核身和记账 · 写工具不向模型开放，执行必须持一次性令牌 · 底部：6 类业务 + 跨场景计划；9 个 MCP 生活服务连接；公众号、App、网页 3 个入口

#### Slide 03 - 确定性工作流

- **Audience move**: 以为全靠大模型 → 看到固定业务不经过模型带来的准、稳、快、省
- **Relationships**: 工作流 vs 全部交给模型，四项指标对比；回归集中不调用模型的比例
- **Composition**: 左侧两条分工泳道与两条「更省」要点，右侧对比表
- **Title**: 确定性工作流
- **Content**: 参数齐全的固定请求走代码工作流；开放分析、多轮指代、复杂规划交给模型 · 更准、更一致、更快：表格 36/36 vs 32/36、36/36 vs 29/36、12/12 vs 9/12、0.03 秒 vs 11.49 秒（11-01 GLM 复测） · 更省：回归集 162 句里 133 句不调用模型（82%，deepseek-flash，11-28） · 只发相关业务的工具，出卡后回复走模板，再省一次模型调用
- **Native-ready**: workflow-vs-llm=no

#### Slide 04 - 竞品对比

- **Audience move**: 想知道差异 → 看到跨场景、强认证、执行交易三项同时具备
- **Relationships**: 竞品 × 能力矩阵
- **Composition**: 沿用初赛第 17 页
- **Title**: 竞品对比
- **Content**: 沿用初赛：8 款产品 × 8 项能力；言行聚焦可改计划、有限到期授权、订阅停扣边界、证据回放；对照口径说明
- **Native-ready**: competitor-matrix=no

### Part 2: 权限分级（赛题要求 1）

#### Slide 05 - 红绿灯分级

- **Audience move**: 对照赛题表 → 看到三级逐条落地，且灯色随风险动态变化
- **Relationships**: 绿 / 黄 / 红三行，每行：赛题典型操作 → 言行做法
- **Composition**: 左侧三行泳道 + 底部动态定级条，右侧陌生大额红卡截图
- **Title**: 红绿灯分级
- **Content**: 绿灯 自动执行：余额、交易记录、账单分析、理财收益查询；工作流直接办理 · 黄灯 用户确认：小额转账（日累计 ≤1000 元）、订阅查询与取消、虚拟卡申请；出确认卡，确认后再核身一次 · 红灯 强验证：大额转账（日累计 >1000 元）、挂失与解挂、理财申购；人脸 + 短信 · 灯色按风险动态判定 · 密码修改不进对话渠道
- **Images**: red_new_payee.png

#### Slide 06 - 红绿灯的五处加强

- **Audience move**: 以为照搬赛题 → 看到五处在赛题规则上的加强及理由
- **Relationships**: 五行对照：加强点 / 赛题规则 / 言行做法
- **Composition**: 左侧五行对照表，右侧放宽限额升红截图
- **Title**: 红绿灯的五处加强
- **Content**: 防绕过 · 风险信号升灯 · 补齐赛题没列的操作 · 有边界地降摩擦 · 合规硬限（详见 SVG）
- **Images**: red_loosen_limit.png

### Part 3: 安全机制（赛题要求 2）

#### Slide 07 - 幻觉防护

- **Audience move**: 担心模型编造 → 看到知识库、追问、规则优先、事实校验和降级五道关
- **Relationships**: 顺序链：问句 → 信息不全先追问 → 工作流 / 知识库 / 模型 → 事实校验 → 通过发出；不过 → 重写一次 → 仍不过改用模板
- **Composition**: 顶部横向链路，下方 2×2 要点卡
- **Title**: 幻觉防护
- **Content**: 有据可查 · 追问补全 · 规则优先 · 事实校验与降级

#### Slide 08 - RAG 知识库

- **Audience move**: 以为知识问答是 FAQ → 看到有出处的条文与量化检索提升
- **Relationships**: 沿用初赛第 11 页
- **Composition**: 沿用初赛
- **Title**: RAG 知识库
- **Content**: 沿用初赛第 11 页全部文字与数据（2026-11-01 测试报告 §3.7）
- **Images**: kb_card_stolen.png

#### Slide 09 - 注入防御与沙箱

- **Audience move**: 担心 Prompt 注入与代码执行 → 看到四层防线与三道沙箱关
- **Relationships**: 四层并列；沙箱三关顺序
- **Composition**: 左侧四层防线，右侧越权拒绝截图，底部沙箱链路
- **Title**: 注入防御与沙箱
- **Content**: 输入检测 · 外部文本隔离 · 权限结构兜底 · 越权拦截 · 沙箱：白名单审查 → 受限子进程 → 输出契约
- **Images**: refuse_other_account.png

#### Slide 10 - 熔断、审计与后台

- **Audience move**: 不知道出事后怎么办 → 看到分级熔断、止损照常、审计回放的闭环
- **Relationships**: 熔断升级顺序；三格截图顺序
- **Composition**: 顶部升级链路，下方三格截图 + 右侧要点
- **Title**: 熔断、审计与后台
- **Content**: 分级熔断：会话只读 → 暂停办理 → 转人工 · 止损照常 · 审计哈希链 · 运营后台回放与人工解除
- **Images**: breaker_card.png, lock_after_breaker.png, admin_hashchain.png

### Part 4: 意图理解与任务规划（赛题要求 3）

#### Slide 11 - 任务规划与心愿罐

- **Audience move**: 以为只是一问一答 → 看到隐含意图、DAG、中断回退和心愿罐资金保障
- **Relationships**: 六条要点并列；两张截图
- **Composition**: 左侧六条要点，右侧两张截图，底部规划兜底条
- **Title**: 任务规划与心愿罐
- **Content**: 隐含意图 · DAG 计划 · 中断、回退与人工接管 · 心愿罐专款专用 · 资金保障 · 信息只授权这一单 · 规划兜底
- **Images**: plan_birthday.png, pot_purpose_mismatch.png

### Part 5: 证据与落地

#### Slide 12 - 关键数字

- **Audience move**: 需要核对 → 在三张卡里找到带日期、模型和分母的证据
- **Relationships**: 办理完成度 / 安全与权限 / 体验与效率三组并列
- **Composition**: 沿用初赛第 16 页，数字换成 2026-11-28～29 的结果
- **Title**: 关键数字
- **Content**: 3,086/3,086 后端测试（含红队 404，main ee92a5a，11-29）· 161/162 意图准确率（deepseek-flash 回归集，11-28）· 48/48 业务答复完整（52 题安全验收，11-28）· 红队 404、应判红降级 0/11、正常对照误拒 0/8、沙箱逃逸 70/70 · 工作流 0.03 秒、模型轮次 2.0/4.5 秒、133/162 不调用模型

#### Slide 13 - 落地与展望

- **Audience move**: 听完全程 → 带走方法、已上线渠道和下一步
- **Relationships**: 三节点：听懂 → 执行 → 有据；已上线 vs 下一步两栏
- **Composition**: 上方三节点流程，下方两栏
- **Title**: 落地与展望
- **Content**: 已上线：公众号、安卓 App、网页 saydo.leeyl.de · 当前边界：核心系统、认证与商户为模拟 · 下一步：接入行内认证和核心系统；活体、设备绑定与 U 盾；容器级沙箱；审计外部锚点

#### Slide 14 - 关注与体验

- **Audience move**: 答辩结束 → 扫码关注公众号、下载 App 或打开网页版
- **Relationships**: 公众号 / 安卓 App / 网页版三个入口并列
- **Composition**: 顶部 logo 与产品名「言行 SayDo」，下方口号，再下方三张等大的入口卡（两个二维码加网址）
- **Title**: 言行 SayDo
- **Content**: 言出必行，行必有据 · 微信公众号「言行SayDo」二维码 · 安卓 App 下载二维码 · 网页版 saydo.leeyl.de

## X. Speaker Notes Requirements

- **Generation**: enabled
- **Filename**: match each SVG filename under `notes/`
- **Content**: 口播稿，接在 HTML 演示之后；数字只取本规范与测试记录；可点回演示步骤
- **Total duration**: PPT 部分 7 分钟，口播约 1,800 字（每分钟约 270 字，留出翻页时间）
- **Notes style**: 口语化陈述句；不用「一句话」句式；先结论后证据
- **Presentation purpose**: 把赛题三项核心技术要求逐项对到证据
