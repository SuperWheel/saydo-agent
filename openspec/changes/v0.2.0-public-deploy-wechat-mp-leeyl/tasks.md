# Tasks

## 1. 公网安全开关 〔后端｜3h〕
- [x] 1.1 新增 `DEV_ROUTES` 配置，关闭时不挂载 `/dev` 路由，与 `DEMO_MODE` 解耦；pytest 覆盖关闭时 `/dev/seed`、`/dev/time-travel` 返回 404、模拟验证码仍回显
  - 证据：`apps/api/app/main.py` 在 `create_app()` 内按 `DEV_ROUTES` 决定是否挂载 `/dev`；`apps/api/app/config.py` 新增 `dev_routes`（默认 true）
  - 证据：`cd apps/api && uv run pytest -q tests/test_public_access.py` → 12 passed（含 `/dev/seed`、`/dev/time-travel`、`/dev/fast-forward` 等关闭时 404 且余额与演示时间不变、`DEMO_MODE=true` 时模拟短信验证码仍回显并能完成验证、默认开启时 `/dev/seed` 200）
- [x] 1.2 公网配置下未设 `ADMIN_PASSWORD` 时后台拒绝访问，未带口令请求 `/admin` 返回 401；pytest 覆盖
  - 证据：`apps/api/app/routes/__init__.py` 的 `require_admin` 在 `AUTH_MODE=session` 或 `DEMO_MODE=false` 且未设口令时返回 403；设了口令时未带或带错 `X-Admin-Password` 返回 401
  - 证据：`uv run pytest -q tests/test_public_access.py -k admin` → 5 条通过（设口令时未带 / 带错 401、带对 200；session 与非演示模式未设口令 403；本机默认 200）
- [x] 1.3 检查前端构建产物、接口响应与日志中不含模型密钥、公众号与企业微信凭据；新增一条扫描构建产物的测试或脚本
  - 证据：新增 `apps/api/scripts/scan_secrets.py`，从进程环境变量取凭据值扫描文件与接口响应，只报位置和变量名，发现即非零退出
  - 证据：`cd apps/web && npm run build` 成功后，`cd apps/api && LLM_API_KEY=<夹具值> WECOM_BOT_SECRET=<夹具值> WECHAT_MP_TOKEN=<夹具值> WECHAT_MP_AES_KEY=<夹具值> uv run python scripts/scan_secrets.py ../web/dist` → 「扫描了 19 个文件、0 个接口，未发现凭据原文」，退出码 0
  - 证据：`tests/test_public_access.py` 用夹具凭据请求 `/api/health`、`/admin/*-config` 与一轮对话，响应中不含任何夹具值；扫描函数能在含夹具值的文件里报出变量名
  - 服务器日志的扫描放到部署后执行（未执行：本机没有公网服务日志，见 5.3）

## 2. 账号与数据隔离 〔后端｜8h｜前置 1〕
- [x] 2.1 新增手机号加模拟验证码的登录接口与签名会话 cookie，`current_user_id()` 改为从会话取用户，新增 `AUTH_MODE=session|demo`；pytest 覆盖登录成功、验证码错误、未登录 401
  - 证据：新增 `apps/api/app/auth/login.py` 与 `POST /api/auth/sms`、`POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/me`、`POST /api/me/reset`，请求与响应按 design「接口约定」；验证码 6 位、5 分钟、只存哈希，30 秒内重发 429，输错 5 次作废
  - 证据：`current_user_id` 在 `AUTH_MODE=session` 时从 `session.read` 取用户并核对 `User.session_ver`，未登录 401 带 `X-Login-Required: 1`；退出登录让 `session_ver` 加一
  - 证据：`uv run pytest -q tests/test_account_session.py` → 24 passed（登录成功、验证码错误与过期、未登录 401、登出后旧会话失效、篡改 cookie、名额已满、并发核销）
- [x] 2.2 `seed()`、`catch_up()` 按 `user_id` 参数化，新手机号首次登录时生成整套种子数据；用户表存手机号哈希与尾号；pytest 比对新账号与种子数据一致
  - 证据：`apps/api/app/core_mock/seed.py` 拆出 `seed_global`、`seed_user`、`reset_user`，`catch_up` 按用户进度补日历流水；流水编号从当前最大值往后排，卡号中段随用户变化，用户 1 的种子不变
  - 证据：`uv run pytest -q tests/test_seed_users.py` → 5 passed（新用户与用户 1 数据一致、txn_no 全库唯一、账本平衡、连续建 3 个用户、快进后各自补账）
  - 证据：子 agent 用临时库实测 200 个用户，651,200 个流水号全部唯一，单用户建账中位 0.745 秒
- [x] 2.3 所有按 ID 取记录的接口校验归属，越权拒绝并审计（与 REQ-0008 合并）；pytest 用账号 A、B 逐个接口验证越权被拒
  - 证据：新增 `apps/api/app/security/ownership.py`，确认、取消、验证、卡片、心愿罐、转交码、熔断客服、计划同步、AA、免密授权、定时转账、订单、交易等按 ID 取记录处校验归属，越权返回 404 并写 `access_denied` 审计；`/api/chat` 带别人的会话改用新会话、带别人的记录回失效提示卡，同样审计
  - 证据：`uv run pytest -q tests/test_ownership.py` → 56 passed（以用户 1 逐个请求用户 2 的记录：状态码、响应不含对方数据、审计新增、对方记录不变）
  - 证据：`tests/test_account_session.py::test_transfer_by_a_leaves_b_unchanged_and_b_cannot_touch_a_action` 两个手机号真实登录：A 转账 500 元后 B 余额与流水不变，B 确认 A 的确认卡返回 404 并审计
- [x] 2.4 新增「重置我的演示数据」，只重建本人数据，保留会话与 IM 绑定；新增 `MAX_DEMO_USERS` 上限；pytest 覆盖重置隔离与名额已满
  - 证据：`POST /api/me/reset` 调用 `reset_user`，保留用户行、会话、IM 绑定与审计日志，不改全局 `entry_epoch`，本人进入凭证改用 `User.entry_ver` 作废；`MAX_DEMO_USERS` 默认 200，满额时新手机号 403 `体验名额已满`
  - 证据：`tests/test_account_session.py::test_personal_reset_preserves_sessions_and_only_revokes_own_entry`、`test_capacity_rejects_new_phone_and_admits_existing_phone`、`tests/test_seed_users.py` 的重置用例通过
- [ ] 2.5 `AUTH_MODE=demo` 下现有后端测试、`make smoke-llm` 规则模式与评测脚本全部通过
  - 证据：`cd apps/api && uv run pytest -q` → 2009 passed（main 原有 1912 条加本次新增 97 条）
  - 证据：`SAYDO_ENV_FILE=/dev/null uv run python scripts/kb_eval.py --bm25` → 命中率 100%（91/91），超范围拒答率 100%（12/12）
  - `make smoke-llm`、`make eval-llm`（未执行：两个脚本都要求可用的模型密钥，本会话不读取 `.env`）

## 3. 登录、绑定与重置页面 〔前端｜5h｜前置 2〕
- [x] 3.1 新增手机号登录页（回显模拟验证码），登录后进入现有进入人脸；未登录 401 时回到登录页；页面显示「用户 + 手机尾号」
  - 证据：`apps/web/src/components/LoginPhone.vue`、`App.vue` 启动调 `GET /api/me`、`api.js` 统一处理 401 + `X-Login-Required`；`cd apps/web && npx playwright test e2e/account.spec.js` → 用例 a 通过（接口用 `page.route` 模拟，后端账号接口在任务 2 分支）
- [x] 3.2 新增绑定落地页与办理落地页：处理一次性链接、失效提示，办理链接把原话填进输入框
  - 证据：`apps/web/src/components/LinkLanding.vue`、`App.vue` 按 `/l/<token>` 路径处理绑定、办理、查看结果与失效；`npx playwright test e2e/account.spec.js` → 用例 c、d、e、f 通过（模拟接口）
- [x] 3.3 设置里新增「重置我的演示数据」与退出登录
  - 证据：`apps/web/src/components/AccountSettings.vue`，设置弹层新增「账号」页签，切到模型等后台页签才要运营口令；`npx playwright test e2e/account.spec.js` → 用例 b、b2、b3 通过（模拟接口）
- [x] 3.4 Playwright 覆盖登录、重置、链接失效三条路径，`npm run build` 通过
  - 证据：`cd apps/web && npx playwright test` → 36 passed（原有 24 个、账号与链接 8 个、返回键 4 个）；`npm run build` → built，`dist/` 含 manifest 与图标
  - 证据：按 `apps/web/design.md` 与 Claude Design 画布重做登录页、链接落地页、账号页与原话带入提示，390×844 截图逐页对照画板
- [ ] 3.5 接上任务 2、4 的真实后端，在 `AUTH_MODE=session` 下走一遍登录、重置与公众号链接（真实验收）
  - 证据（2026-11-28，线上 `AUTH_MODE=session`）：用户在手机微信里点公众号绑定卡片 → 打开 `https://saydo.leeyl.de/l/<token>` → 手机号登录 → 绑定完成；之后在公众号发转账类消息收到办理卡片（卡片打开后的原话带入未单独记录）
  - 证据：安卓模拟器加载线上网页，用测试号登录 → 人脸页 → 聊天页，顶栏显示「用户 1234」（见 6.2）
  - 未执行：线上「重置我的演示数据」与退出登录尚未在真实后端走一遍

## 4. 公众号通道与签名链接 〔后端｜8h｜前置 2〕
- [x] 4.1 新增 `/wx/callback`：GET 校验签名返回 echostr，POST 解析 XML，支持明文与安全模式；伪造签名与过期时间戳被拒绝；pytest 覆盖
  - 证据：`cd apps/api && uv run pytest -q tests/test_wxcrypto.py` → 45 passed（签名、±300 秒时间戳、DOCTYPE 与外部实体被拒、AES 往返与 32 字节补位、msg_signature、CDATA 注入）
  - 证据：`uv run pytest -q tests/test_wechat_mp.py -k "disabled or configuration or validates or doctype or security or session_mode"` → 9 passed，覆盖未启用 404、echostr、伪造签名与过期 403 且不写库、XXE 400、安全模式加密回复、公网会话模式不接受明文回调；实现见 `apps/api/app/channels/wxcrypto.py`、`channels/wechat_mp.py`
- [x] 4.2 关注事件回复欢迎语与绑定卡片；未绑定用户的任何消息只回绑定卡片；`bind()` 对公众号改为显式绑定，不自动绑定演示用户；pytest 覆盖
  - 证据：`uv run pytest -q tests/test_wechat_mp.py -k "subscribe or unbound"` → 3 passed，覆盖关注回绑定卡片、openid+CreateTime 去重只签发一个链接、未绑定提问只回绑定卡片且无账户信息；`tests/test_links.py` 覆盖 `im_turn(auto_bind=False)` 不新建绑定、企业微信仍自动绑定
- [x] 4.3 已绑定用户的文字消息走 `im_turn()`，只读直接回复、写操作回办理卡片，非文字消息提示只支持文字；pytest 覆盖查余额与「给我妈转500」
  - 证据：`uv run pytest -q tests/test_wechat_mp.py -k "balance or downgraded or non_text"` → 8 passed，覆盖绑定后查余额回文字（≤2048 字节）、「给我妈转500」回办理卡片且无可确认待办、审计有 `channel_downgraded`、图片 / 语音 / 视频等回只支持文字
- [x] 4.4 一次性签名链接：令牌哈希入库、10 分钟、单次使用，用于绑定、办理和查看结果；企业微信引导链接改用同一机制；pytest 覆盖过期、重复使用、改绑
  - 证据：`uv run pytest -q tests/test_links.py` → 19 passed（只存哈希、GET 不消耗、过期、重复使用 410、改绑清空 IM 会话并作废旧账号的办理与结果链接、兑换前核对当前绑定、跨站 POST 被拒且不消耗、handoff 写会话 cookie、result 未生成 409、并发消耗只成功一次）
  - 证据：`uv run pytest -q tests/test_wecom.py tests/test_entry_face.py` → 34 passed、9 passed（企业微信降权回复改为 `/l/<token>`，旧 `/api/handoff/{code}` 兼容）；实现见 `apps/api/app/auth/links.py`、`routes/link.py`、`models.py` 的 `OneTimeLink`
- [x] 4.5 MsgId 去重与重试窗口等待，约 13 秒未完成回「查看结果」卡片；pytest 模拟慢回复与三次重试，只处理一次
  - 证据：`uv run pytest -q tests/test_reply_window.py` → 9 passed；`tests/test_wechat_mp.py -k "slow or third_attempt or fast_reply or late_reply"` → 6 passed，覆盖第 1、2 次挂起不回复、第 3 次回「查看结果」卡片且不写库、对话只执行一次、结果生成后链接可打开、模型占用 SQLite 写锁时仍能回卡片；实现见 `apps/api/app/channels/reply_window.py`（进程内存去重，部署必须单 worker）
  - 证据：全量 `cd apps/api && uv run pytest -q` → 2013 passed in 250.65s（默认配置，含现有全部后端测试与审查修复的补测）
- [ ] 4.6 用微信公众平台测试号联调回调、关注、绑定、只读回复、降权与超时卡片（真实验收）
  - 说明：测试号只支持明文模式，而公网会话模式只接受安全模式回调（见 4.1），所以直接在正式公众号上联调，结果记在 7.1
  - 已在正式公众号上通过：回调校验、关注、绑定、只读回复（查余额）、降权（转账回办理卡片）
  - 未执行：约 13 秒超时后的「查看结果」卡片尚未在真机上触发

## 5. 部署到 saydo.leeyl.de 〔后端｜5h｜前置 1, 2〕
- [x] 5.1 仓库新增 Caddyfile、systemd 服务文件与环境变量样例（单 worker、`DEV_ROUTES=false`、`AUTH_MODE=session`），真实环境文件不进仓库
  - 证据：新增 `deploy/Caddyfile`、`deploy/saydo-api.service`、`deploy/saydo.env.example`、`deploy/install.sh`、`deploy/README.md`；`.gitignore` 已忽略 `.env`，环境文件只在服务器 `/etc/saydo/saydo.env`（root 0600）
  - 证据：`caddy validate --config <日志路径改为临时目录的副本> --adapter caddyfile`（Caddy 2.11.9）→ Valid configuration；原文件只因本机无权写 `/var/log/caddy` 无法直接校验
  - 证据：本机用改端口的副本加假后端实测 → `/dev`、`/dev/seed` 404；`/api/*`、`/admin/*`、`/wx/*` 转发到后端；`/l/<token>` 与缺失路径回退 `index.html` 且 `Cache-Control: no-cache`；`/assets/*` 为 immutable；HSTS、nosniff、Referrer-Policy 已加，`Server` 头已删；访问日志不含 Cookie、`X-Admin-Password`，`/l/` 与 `/api/link/` 令牌记为 REDACTED
  - 证据：`bash -n deploy/install.sh` → 通过；`shellcheck deploy/install.sh`（0.11.0）→ 零告警；环境文件校验函数用样例与合成文件测试 → 占位值被拒、填好后通过、越出数据目录的 `DATABASE_URL` 被拒
  - 证据（审查修复）：发布目录归 root，`saydo` 只拥有 `data/`，构建用户 `saydo-build` 拥有虚拟环境与前端构建副本；`bash -n`、`shellcheck` → 零告警；`prepare_environment` 实测 → 占位值被拒、公众号启用缺 43 位 AES 被拒、齐全时通过
  - 证据（审查修复）：Caddy 全局运行时日志与访问日志同一过滤；停掉假后端触发 502 实测 → 两路日志都无请求头，`/l/`、`/api/link/` 令牌与整段查询串（公众号签名参数、openid、`/?r=`）记为 REDACTED，敏感值命中 0 次；`caddy validate` → Valid configuration
  - 证据（审查修复）：样例新增 `SESSION_SECRET`，install.sh 对空值或占位符生成随机值且不显示；实测 → 首次复制生成两项、缺失时补写、已有真实值不变、与 `APP_SECRET` 相同被拒、输出不含密钥值；README 恢复步骤改为轮换 `SESSION_SECRET`
  - 证据：`systemd-analyze verify deploy/saydo-api.service` → 未执行（macOS 无 systemd，本机也没有 Docker），服务文件在 5.3 部署时由服务器验证
- [x] 5.2 配置 `saydo.leeyl.de` 解析到新加坡华为云，Caddy 签发证书，HTTP 跳转 HTTPS；只开放 22、80、443
  - 证据（2026-11-28）：Cloudflare 新增 A 记录 `saydo` → 111.91.21.250，仅 DNS（不走代理），DoH 查询返回该地址
  - 证据：华为云 Flexus L 实例安全组 `sg-default-smb` 入方向新增「允许 IPv4 TCP 80,443 源 0.0.0.0/0」；新增后公网入方向共两条：TCP 22 与 TCP 80,443，IPv6 全部拒绝，其余两条只允许同安全组内互通
  - 证据：放行前服务器 tcpdump 在 80 端口收不到任何包；放行后 `systemctl restart caddy`，日志 06:26:03 UTC `certificate obtained successfully`，签发方 Let's Encrypt
  - 证据：外网 `curl -v` → `CN=saydo.leeyl.de`，签发方 `Let's Encrypt YE1`，有效期 2026-11-28 至 2027-02-26，`SSL certificate verify ok`；`http://saydo.leeyl.de/` → 308，跳转到 `https://saydo.leeyl.de/`
- [x] 5.3 部署后端与前端构建产物，外网 `curl` 验证首页 200、`/dev/seed` 404、`/admin` 未带口令 401
  - 证据（2026-11-28）：以提交 0846cf6 同步到服务器 `/opt/saydo`，执行 `SKIP_WEB_BUILD=1 bash /opt/saydo/deploy/install.sh`；`saydo-api`、`caddy` 均为 active 且开机自启
  - 证据（部署中修复）：首次启动报 `No module named 'httpx'`（`knowledge/rerank.py` 运行时依赖未声明），在 `apps/api/pyproject.toml` 与 `uv.lock` 补 `httpx>=0.27`（提交 0846cf6）后重装，健康检查正常
  - 证据：外网 `https://saydo.leeyl.de/` → 200；`/api/health` → `ok: true`、`admin_protected: true`、`demo_mode: true`、`entry_face_required: true`，`llm.ready: false`（服务器尚未填 `DEEPSEEK_API_KEY`）
  - 证据：外网 `POST /dev/seed` → 404；`/admin/audit` 未带口令 → 401；裸路径 `/admin` → 404（与 deploy/README §5 一致，受保护的是 `/admin/*` 子路由）；`/wx/callback` → 404（公众号未启用）；`/l/abc` → 200 `text/html`（SPA 回退）
  - 说明：外网请求从本机发出，本机开着系统代理（TUN 假 IP 198.18.0.27），请求经代理出口到达服务器，仍属于外网访问
- [ ] 5.4 杀进程与重启服务器各验证一次自动恢复，企业微信「查余额」仍能回复；记录一轮模型对话的实测耗时
  - 证据（2026-11-28）：`kill -9` 主进程 226058 → 4 秒后 `ActiveState=active`、`SubState=running`、新 PID 226914、`NRestarts=1`；外网 `/api/health` 仍为 `ok: true`
  - 证据（2026-11-28，用户同意后）：06:28:34 UTC 执行 `systemctl reboot`，开机时间由 2026-11-23 09:14:34 变为 2026-11-28 06:28:43；`saydo-api` 06:28:52、`caddy` 06:28:53 进入 active，vpn-xray、vpn-cloudflared 同样 active
  - 证据：重启期间不登录服务器，从外网轮询，06:28:53 起首页返回 200；06:29:05 首页 200，`/api/health` 为 `ok: true`、`admin_protected: true`
  - 证据（2026-11-28）：用户在服务器环境文件填入 `DEEPSEEK_API_KEY` 并重启后，外网 `/api/health` 的 `llm.ready` 为 true（provider deepseek）；服务器上直接调用一次模型耗时 1.23 秒（不含工具调用与知识库检索）
  - 未执行：企业微信「查余额」（服务器未填企业微信凭据）；完整一轮对话的端到端耗时未测

## 6. PWA 与安卓套壳 〔前端｜3h｜前置 5〕
- [x] 6.1 网页补 manifest、图标、standalone 显示与安全区样式
  - 证据：`apps/web/public/manifest.webmanifest`、`apps/web/public/icons/`（192、512、maskable 512、apple-touch-icon 180）、`index.html` 的 manifest 与 apple meta、`style.css` 末尾 standalone 安全区样式；`npm run build` → `dist/manifest.webmanifest` 与 `dist/icons/` 四个图标存在；`vite preview` 下 manifest 返回 200 `application/manifest+json`
  - 说明（2026-11-28）：用户决定不做 iPhone，删除原 6.2「iPhone 添加到主屏幕后全屏打开」，规格里对应的场景一并删除
- [x] 6.2 新增 Capacitor 安卓工程加载 `https://saydo.leeyl.de`，处理返回键与站外链接
  - 证据：`apps/android-shell/`（Capacitor 8.6.3，`capacitor.config.json` 的 `server.url` 与 `allowNavigation` 只含 saydo.leeyl.de）；`npx cap add android`、`npx cap sync android` 成功；`MainActivity.java` 用 `OnBackPressedDispatcher` 处理返回键；站外链接由 Capacitor `BridgeWebViewClient` 交给系统浏览器
  - 证据：网页弹层打开时写一条浏览器历史，返回键先关弹层（`apps/web/src/backstack.js`、`backAware.js` 全局包装 Vant Popup / ActionSheet / Dialog）；`npx playwright test e2e/back.spec.js` → 4 passed
  - 证据（2026-11-28）：本机装 Temurin JDK 21.0.13.1（Adoptium 压缩包，校验和已核对）与 Android 命令行工具（platform-tools、platforms;android-36、build-tools;36.0.0），`npx cap sync android` 后 `./gradlew assembleDebug` → BUILD SUCCESSFUL；`aapt2 dump badging`：包名 de.leeyl.saydo、versionName 0.2.0、targetSdk 36、权限只有 INTERNET 与 ACCESS_NETWORK_STATE
  - 证据：套壳补全。启动页按 design.md 第 8 节（`bg` 底、96dp logo 红底版、Android 12+ 底部徽标）；图标换成选定 logo 红底版（矢量自适应图标）；`server.errorPath` 指向内置离线页 `www/offline.html`；`MainActivity` 让启动页保持到首页加载完（最多 8 秒），离线页上返回键直接退出，重试成功后清掉离线页历史
  - 证据（Android 16 模拟器，Pixel 7 配置，系统 WebView 134）：
    - 启动页：底色取样 (242,244,247) 即 #f2f4f7；红色图标实测 95.2×95.2dp，居中；底部徽标「演示环境 · 模拟数据」可见
    - 加载线上网页：打开后显示 saydo.leeyl.de 登录页；用 e2e 测试号 13800001234 获取模拟验证码、点「填入」、登录 → 人脸页 →「开始验证」→ 聊天页（顶栏「用户 1234」）；页面脚本 `/assets/index-Deqt_ihf.js` 与 `curl https://saydo.leeyl.de/` 一致
    - 返回键：打开「设置」弹层（history.length 1→2），按返回键弹层关闭、App 仍在前台；首页再按返回键回到桌面
    - 站外链接：在页面插入与知识卡片「官方原文」相同写法的链接（`target="_blank"`，https://example.com/），adb 真实点击 → 打开系统 Chrome；返回后 App 停在原页面，未重新加载
    - 没网：飞行模式下冷启动显示离线页「网络未连接」，不白屏；断网时点「重新加载」仍停在离线页；离线页按返回键回到桌面；关闭飞行模式约 1 秒后自动回到线上首页，history.length 为 1，再按返回键回到桌面
    - 安全区：WebView 134 低于 140，Capacitor 按原生方式给页面四周留出系统栏边距（WebView 起点 y=136px），状态栏白底深色图标，与网页白色顶栏一致
  - 未验证：WebView 140 以上的贴边模式（`env(safe-area-inset-*)` 生效的路径）；Android 11 及以下的启动页（无底部徽标，图标尺寸未实测）
- [x] 6.3 新增 GitHub Actions 工作流构建 debug APK
  - 证据：`.github/workflows/android-apk.yml`（手动触发与 `apps/android-shell/**` 变更触发，JDK 21、Android SDK、上传 `app-debug.apk`）；PyYAML 解析通过，各 Action 主版本经 `gh api` 核对为最新发行版
  - 证据（2026-11-28，用户同意推送后）：推送 `claude/req11-android-898db8`（d156389）自动触发 run 46123533231（https://github.com/SuperWheel/saydo-agent/actions/runs/46123533231），07:57:13–07:59:13 UTC 共 2 分钟，conclusion success，13 个步骤全部 success
  - 证据：产物 `saydo-android-debug-apk`（zip 3.5 MB，2026-12-28 过期），解压得 `app-debug.apk`（sha256 `58be321c…efa1`）；`aapt2 dump badging` 包名、版本、targetSdk 36、权限与本机构建相同；APK 文件清单、`offline.html`、`capacitor.config.json` 与本机构建一致
- [x] 6.4 安卓真机安装后验证返回键、站外链接与网页更新免重装（真实验收）
  - 模拟器上已通过的项见 6.2；APK 为本机构建的 debug 包（sha256 `991c6788…8a01`，4.1 MB），CI 产物见 6.3
  - 证据（2026-11-28）：用户在安卓真机上安装并验收，反馈「已经通过了」；机型、系统版本和逐项结果未记录

## 7. 切换正式公众号、外网验收与文档 〔测试｜4h｜前置 3, 4, 5, 6〕
- [ ] 7.1 回调切换到 saydo 公众号，复测关注、绑定与只读回复；核实自定义菜单接口权限并记录
  - 证据（2026-11-28）：公众号「言行SayDo」（个人主体、未认证，AppID wx2b82b47907d85630）在微信开发者平台启用消息推送，URL `https://saydo.leeyl.de/wx/callback`，安全模式；Token 与 EncodingAESKey 由服务器生成后只写入 `/etc/saydo/saydo.env`，用户自己粘贴到平台，未进仓库与日志
  - 证据：用户手机实测：关注回欢迎语与绑定卡片 → 绑定 → 查余额直接回文字 → 转账类消息回办理卡片，截图已发到会话
  - 证据：图文卡片带封面（提交 8d17561，`/covers/cover-{bind,handoff,result}.png`，900×383）；外网三张图均 200 `image/png`，与仓库文件逐字节一致；公众号头像已换成选定 logo，已提交微信审核
  - 说明：平台提示启用消息推送后，公众号后台的自动回复与自定义菜单停用
  - 未执行：自定义菜单接口权限未核实（个人未认证账号，且本项目只用被动回复，不配 AppSecret）
- [ ] 7.2 用两台外网设备、两个微信号逐条走 PRD 第五章验收场景，结果写进测试记录
- [ ] 7.3 README、`docs/04-部署说明.md` 补体验地址、公众号二维码、账号与重置说明；`docs/10-企业微信配置教程.md` 补登录与绑定变化

## 跟进
- 决赛后评估是否换境内备案服务器，以便使用正式服务号、网页授权与客服消息
- 归档到 `openspec/archives/v0.2.0-public-deploy-wechat-mp-leeyl/`，更新面板交付物链接
