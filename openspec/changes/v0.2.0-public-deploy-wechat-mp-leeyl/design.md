# Design

## Context

动机与范围见 proposal.md 和 PRD 快照 `docs/prd/2026-11-28-v0.2.0-REQ-0011.md`。和实现有关的现状：

- `/api` 的当前用户由 `routes/__init__.py` 的 `current_user_id()` 返回固定的 `DEMO_USER_ID`；进入人脸凭证（`auth/entry.py`）已经按 `user_id` 签发和校验。
- 种子数据 `core_mock/seed.py` 写死 `user_id=1`；其余业务代码基本经 `current_user_id` 取用户，数据表都带 `user_id`。
- `/dev` 路由只检查 `DEMO_MODE`；`DEMO_MODE` 同时控制模拟短信验证码回显到前端，不能为了关 `/dev` 而关掉。
- IM 公共逻辑在 `channels/__init__.py`：`bind()` 在首次来消息时自动绑定到演示用户；`im_turn()` 负责降权、调用 agent、取消 IM 内产生的待办；`app_guide()` 生成转交码链接 `/?r=<code>`，网页取回原话填进输入框（有效期 30 分钟，可重复打开）。
- 公众号按个人主体订阅号设计：只有被动回复（5 秒超时、重试 3 次）；没有客服消息、网页授权；JS 接口安全域名要求 ICP 备案，新加坡服务器不能备案。
- 服务器为新加坡华为云，域名 `saydo.leeyl.de`；当前没有部署。

## Goals / Non-Goals

**Goals**

- 三个入口（公众号、浏览器、App 壳）共用一套网页、一套账号与会话。
- 公众号入口复用 `im_turn()` 的降权链路，不新增任何可在 IM 内确认的路径。
- 单台服务器、单进程即可运行，决赛期间能在半天内完成部署。

**Non-Goals**

- 不做真实短信、真实实名与多实例水平扩展。
- 不改 agent、策略引擎、确认卡与执行令牌的逻辑；只改「当前用户是谁」。
- 不做公众号主动推送与自定义菜单（个人订阅号不具备或待核实）。

## Decisions

### 决定 1：公众号用服务器配置加被动回复接入
- 最终决定：在公众号后台开启服务器配置，回调地址 `https://saydo.leeyl.de/wx/callback`；GET 校验签名返回 echostr，POST 接收 XML 消息并在同一个 HTTP 响应里被动回复文字或图文卡片；支持明文与安全模式。
- 放弃的方案：微信 ClawBot（iLink）插件通道 —— 原因：限定在插件入口，用户需要单独开启插件。个人号外挂协议（iPad、Hook、wechaty 等）—— 原因：违反微信协议、有封号风险，与作品的安全合规定位冲突。网页授权加 JS-SDK —— 原因：个人订阅号没有网页授权，JS 安全域名要求 ICP 备案。
- 影响：每条用户消息只能回一条、约 15 秒内必须回完；不能事后推送，到期执行结果只在网页查看。

### 决定 2：绑定与办理用一次性签名链接，代替网页授权
- 最终决定：服务端为 openid 生成随机令牌，只在数据库保存令牌哈希、用途（绑定 / 办理）、目标 openid 或用户、过期时间（10 分钟）和使用时间；链接打开即作废。绑定链接打开后走手机号登录，登录成功写 `ImBinding`；办理链接打开后直接签发该绑定用户的会话，并沿用转交码把原话填进输入框。企业微信的引导链接一并改为同一机制（10 分钟、一次性、登录绑定用户）。
- 放弃的方案：沿用现有转交码（30 分钟、可重复打开、不登录）—— 原因：公网多账号后，链接必须决定登录哪个账号，可重复打开的链接被转发就等于把账号交给别人。在 IM 里预先生成确认卡、网页直接展示 —— 原因：`im_turn()` 的设计是 IM 内不留可确认的待办，改动会破坏渠道降权。
- 影响：链接被转发时只有第一次打开有效；需要确认的操作在网页里仍要确认和所需验证。PRD 写的「网页显示同一笔转账的确认卡」改为「原话带入、用户发送后出现确认卡」，安全边界不变。

### 决定 3：回复时限用 MsgId 去重加重试窗口内等待
- 最终决定：首次收到某个 MsgId 时启动后台处理，并在内存里登记该 MsgId 的结果占位；微信的重试请求等待同一结果。累计约 13 秒仍未完成时回复「查看结果」卡片，链接带一次性令牌，打开后显示这轮的完整回复。关注事件按 openid 加 CreateTime 去重。
- 放弃的方案：立即回 success 再用客服消息推送 —— 原因：个人订阅号没有客服消息接口。每次都只回「处理中，回复 1 查看」—— 原因：规则模式毫秒级就能完成，没必要牺牲体验。
- 影响：去重表在单进程内存中，部署 MUST 使用单个 worker；进程重启会丢失进行中的去重记录，最坏情况是同一消息被处理两次，写操作在 IM 内本就被降权，不会重复执行。

### 决定 4：登录用手机号加模拟验证码，会话放签名 cookie，进入人脸保留
- 最终决定：新增登录接口，手机号加模拟验证码（`DEMO_MODE` 下页面回显）通过后签发 HttpOnly、Secure、SameSite=Lax 的签名会话 cookie，载荷含用户 ID 与会话版本；`current_user_id()` 改为从会话取用户。登录后仍走现有进入人脸，人脸凭证继续按用户签发。新增配置 `AUTH_MODE=session|demo`，`demo` 回到固定演示用户，供本机开发、端到端测试与评测脚本使用。
- 放弃的方案：只用进入人脸当登录 —— 原因：人脸是模拟的，识别不了「是谁」，多人会落到同一账号。引入完整账号体系（密码、找回）—— 原因：超出演示需要，决赛时间不够。
- 影响：公网未登录请求返回 401；`make eval-llm`、Playwright 等现有脚本在 `AUTH_MODE=demo` 下不受影响。

### 决定 5：每个手机号按同一份种子函数生成独立数据
- 最终决定：`seed()` 与 `catch_up()` 参数化为 `user_id`，新手机号第一次登录时在同一事务里创建用户并生成整套种子数据（账户、流水、联系人、卡片、理财、订阅、支付授权）。用户表新增手机号哈希与尾号，不存完整手机号。重置只删除并重建本人数据，保留用户行、会话与 IM 绑定。设 `MAX_DEMO_USERS`（默认 200）上限。所有按 ID 取记录的接口统一校验归属，越权时拒绝并审计（与 REQ-0008 的越权修复合并实施）。
- 放弃的方案：所有绑定都指向演示用户「李明」—— 原因：多人互相干扰，并与 REQ-0008 的越权问题冲突。数据库层整库复制 —— 原因：SQLite 不支持按用户分库，复制逻辑比重跑种子函数更易出错。
- 影响：每个账号约复制两年流水，200 个账号在单机 SQLite 可接受；演示时间（时间快进）仍是全局的，公网关闭 `/dev` 后不会被单个用户改动。

### 决定 6：`/dev` 用独立开关关闭，反向代理再拦一层
- 最终决定：新增配置 `DEV_ROUTES=false` 时不挂载 `/dev` 路由（返回 404），与 `DEMO_MODE` 解耦；反向代理对 `/dev/*` 直接返回 404 作为第二层；公网必须设置 `ADMIN_PASSWORD`。
- 放弃的方案：`DEMO_MODE=false` —— 原因：同时关掉模拟验证码回显，验证流程无法完成。只靠反向代理 —— 原因：配置失误时没有兜底。
- 影响：本机默认 `DEV_ROUTES=true`，行为不变。

### 决定 7：单机部署，Caddy 加 systemd
- 最终决定：Caddy 监听 80/443 并自动签发证书，`/api`、`/admin`、`/wx` 反代到 `127.0.0.1:8000` 的 uvicorn（单 worker），其余路径直接提供前端构建产物；后端以 systemd 服务运行，`Restart=always`；凭据放在服务器上权限 0600 的环境文件；部署配置（Caddyfile、service 文件、环境变量样例）进仓库，真实环境文件不进仓库。
- 放弃的方案：Docker Compose —— 原因：服务器上还要装和调试 Docker，决赛时间紧。Nginx 加 certbot —— 原因：配置和续期步骤更多。
- 影响：重启服务器后由 systemd 拉起后端；SQLite 数据文件在服务器 `data/` 目录，需要时手动备份。

### 决定 8：App 用 PWA 加 Capacitor 安卓壳，云端打包
- 最终决定：网页补 manifest、图标和 standalone 显示；新增 Capacitor 安卓工程，`server.url` 指向 `https://saydo.leeyl.de`，处理返回键与站外链接；GitHub Actions 构建 debug 签名的 APK 作为下载产物。
- 放弃的方案：原生重写或 uni-app、Flutter —— 原因：需要重新适配全部页面，违背一套网页的目标。iOS 上架或 TestFlight —— 原因：需要开发者账号，且 App Store 不接受纯网页壳。本机装 Android Studio —— 原因：下载几 GB，云端打包不占本机环境。
- 影响：App 内容随网页实时更新；APK 为 debug 签名，安装时手机会提示未知来源。

## Risks / Trade-offs

- [模型轮次超过约 15 秒] → 公网默认快模型；超时回「查看结果」卡片；规则模式兜底。
- [境外未备案域名在微信内被提示或封链接] → 演示阶段接受；准备浏览器直接访问与 APK 两个备用入口；产品化换境内备案服务器。
- [单进程去重与单 worker] → 部署文档写明只用一个 worker；去重丢失只会导致只读回复重复。
- [新加坡到国内模型接口的延迟] → 部署后实测一轮对话耗时，写进部署说明；必要时换模型供应商或规则模式。
- [账号隔离改动面广，可能漏掉某个按 ID 取记录的接口] → 用两个账号的越权测试覆盖所有带 ID 的接口；与 REQ-0008 一起回归。
- [个人订阅号开启服务器配置后后台自动回复和菜单失效] → 欢迎语和绑定卡片由服务端回复；菜单不作为必需入口。

## Migration Plan

1. 本机完成安全开关、登录与隔离、公众号通道，`AUTH_MODE=demo` 下现有测试全部通过。
2. 在服务器部署，先只开 HTTPS 网页，用两个手机号验证隔离与越权拒绝。
3. 用微信公众平台测试号配置回调，联调签名、关注、绑定、只读回复、降权与超时卡片。
4. 回调切换到 saydo 公众号，复测关注与绑定。
5. 发布 PWA 配置与 APK，真机验证。
6. 回退：公众号后台关闭服务器配置即可停用公众号入口；服务器上把 `AUTH_MODE` 改回 `demo` 回到单用户；DNS 指回或停用 Caddy 即下线公网。公网是新库，不涉及本机数据迁移。

## 接口约定（并行实现的共同依据）

### 会话
- 会话模块 `apps/api/app/auth/session.py` 已就位：`issue(response, user_id, ver)`、`clear(response)`、`read(request)`、cookie 名 `saydo_session`。登录接口与一次性链接落地都只通过它签发会话。
- `routes/__init__.py` 的 `current_user_id` 依赖签名保持不变（其他模块照常 `Depends(current_user_id)`）；`AUTH_MODE=demo`（默认）返回 `DEMO_USER_ID`，`AUTH_MODE=session` 从会话读用户，未登录抛 401 并带响应头 `X-Login-Required: 1`。
- 进入人脸凭证继续按用户签发；重置本人数据 MUST NOT 改动全局的 `entry_epoch`（否则会把所有人踢回人脸页），本人凭证作废改用会话版本或按用户的批次。

### 账号接口（后端 core 实现，前端照此对接）
| 方法 路径 | 请求 | 成功响应 | 失败 |
| --- | --- | --- | --- |
| `POST /api/auth/sms` | `{phone}` | `{sent: true, ttl_s: 300, demo_code: "123456" 或 null}`（`DEMO_MODE` 下回显） | 400 手机号不合法；429 发送过于频繁 |
| `POST /api/auth/login` | `{phone, code}` | `{user: {id, display_name, phone_tail}, created: bool}`，写会话 cookie | 401 验证码错误或过期；403 `{detail: "体验名额已满"}` |
| `POST /api/auth/logout` | — | `{ok: true}`，清 cookie | — |
| `GET /api/me` | — | `{user: {id, display_name, phone_tail}, auth_mode: "session" 或 "demo"}` | 401 + `X-Login-Required: 1` |
| `POST /api/me/reset` | — | `{ok: true}`，本人数据恢复为种子数据 | 401 |

- `/api/auth/*` 与 `/api/me` 挂在不需要进入凭证的 `public` 路由上；`/api/me/reset` 需要登录，不需要运营口令。
- `display_name` 为「用户」加手机尾号 4 位，如「用户 1234」；`AUTH_MODE=demo` 时为种子用户的姓名。

### 一次性链接（后端 wechat 实现，前端照此对接）
- 前端路由 `/l/<token>`；令牌只在库里存哈希，10 分钟有效，**GET 只查看不消耗**，POST 才消耗（防止微信内置浏览器预取把链接用掉）。
| 方法 路径 | 用途 | 成功响应 | 失败 |
| --- | --- | --- | --- |
| `GET /api/link/{token}` | 查看 | `{purpose: "bind"/"handoff"/"result", status: "ok"/"expired"/"used"/"invalid", needs_login: bool}` | 不报错，用 status 表达 |
| `POST /api/link/{token}/bind` | 绑定（需已登录） | `{ok: true, display_name}`，openid 绑定到当前会话用户 | 401 未登录；410 链接已失效 |
| `POST /api/link/{token}/open` | 办理 / 查看结果 | handoff：写该绑定用户的会话 cookie，返回 `{purpose: "handoff", text}`；result：`{purpose: "result", reply: {text}}` | 410 链接已失效 |
- 链接地址由 `APP_H5_URL` 拼出：`<APP_H5_URL>/l/<token>`。企业微信的引导链接一并改用 handoff 链接；旧的 `/?r=<code>` 与 `GET /api/handoff/{code}` 保留兼容，前端两种都处理。

### 公众号与公网配置（环境变量）
- `WECHAT_MP_ENABLED`、`WECHAT_MP_TOKEN`、`WECHAT_MP_APPID`、`WECHAT_MP_AES_KEY`（为空表示明文模式）；回调路径 `/wx/callback`，反向代理需要转发 `/wx`。
- `DEV_ROUTES`（默认 true）、`AUTH_MODE`（默认 demo）、`MAX_DEMO_USERS`（默认 200）、`APP_H5_URL=https://saydo.leeyl.de`、`ADMIN_PASSWORD`、`APP_SECRET`（公网必须改掉默认值）。

## Open Questions

- 个人订阅号的「自定义菜单」接口权限待在公众号后台核实；没有权限不影响任何需求和任务。
