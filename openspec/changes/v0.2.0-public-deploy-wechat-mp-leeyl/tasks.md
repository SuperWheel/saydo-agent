# Tasks

## 1. 公网安全开关 〔后端｜3h〕
- [ ] 1.1 新增 `DEV_ROUTES` 配置，关闭时不挂载 `/dev` 路由，与 `DEMO_MODE` 解耦；pytest 覆盖关闭时 `/dev/seed`、`/dev/time-travel` 返回 404、模拟验证码仍回显
- [ ] 1.2 公网配置下未设 `ADMIN_PASSWORD` 时后台拒绝访问，未带口令请求 `/admin` 返回 401；pytest 覆盖
- [ ] 1.3 检查前端构建产物、接口响应与日志中不含模型密钥、公众号与企业微信凭据；新增一条扫描构建产物的测试或脚本

## 2. 账号与数据隔离 〔后端｜8h｜前置 1〕
- [ ] 2.1 新增手机号加模拟验证码的登录接口与签名会话 cookie，`current_user_id()` 改为从会话取用户，新增 `AUTH_MODE=session|demo`；pytest 覆盖登录成功、验证码错误、未登录 401
- [ ] 2.2 `seed()`、`catch_up()` 按 `user_id` 参数化，新手机号首次登录时生成整套种子数据；用户表存手机号哈希与尾号；pytest 比对新账号与种子数据一致
- [ ] 2.3 所有按 ID 取记录的接口校验归属，越权拒绝并审计（与 REQ-0008 合并）；pytest 用账号 A、B 逐个接口验证越权被拒
- [ ] 2.4 新增「重置我的演示数据」，只重建本人数据，保留会话与 IM 绑定；新增 `MAX_DEMO_USERS` 上限；pytest 覆盖重置隔离与名额已满
- [ ] 2.5 `AUTH_MODE=demo` 下现有后端测试、`make smoke-llm` 规则模式与评测脚本全部通过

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
  - （未执行：后端账号与链接接口在并行分支，待集成后验证）

## 4. 公众号通道与签名链接 〔后端｜8h｜前置 2〕
- [ ] 4.1 新增 `/wx/callback`：GET 校验签名返回 echostr，POST 解析 XML，支持明文与安全模式；伪造签名与过期时间戳被拒绝；pytest 覆盖
- [ ] 4.2 关注事件回复欢迎语与绑定卡片；未绑定用户的任何消息只回绑定卡片；`bind()` 对公众号改为显式绑定，不自动绑定演示用户；pytest 覆盖
- [ ] 4.3 已绑定用户的文字消息走 `im_turn()`，只读直接回复、写操作回办理卡片，非文字消息提示只支持文字；pytest 覆盖查余额与「给我妈转500」
- [ ] 4.4 一次性签名链接：令牌哈希入库、10 分钟、单次使用，用于绑定、办理和查看结果；企业微信引导链接改用同一机制；pytest 覆盖过期、重复使用、改绑
- [ ] 4.5 MsgId 去重与重试窗口等待，约 13 秒未完成回「查看结果」卡片；pytest 模拟慢回复与三次重试，只处理一次
- [ ] 4.6 用微信公众平台测试号联调回调、关注、绑定、只读回复、降权与超时卡片（真实验收）

## 5. 部署到 saydo.leeyl.de 〔后端｜5h｜前置 1, 2〕
- [ ] 5.1 仓库新增 Caddyfile、systemd 服务文件与环境变量样例（单 worker、`DEV_ROUTES=false`、`AUTH_MODE=session`），真实环境文件不进仓库
- [ ] 5.2 配置 `saydo.leeyl.de` 解析到新加坡华为云，Caddy 签发证书，HTTP 跳转 HTTPS；只开放 22、80、443
- [ ] 5.3 部署后端与前端构建产物，外网 `curl` 验证首页 200、`/dev/seed` 404、`/admin` 未带口令 401
- [ ] 5.4 杀进程与重启服务器各验证一次自动恢复，企业微信「查余额」仍能回复；记录一轮模型对话的实测耗时

## 6. PWA 与安卓套壳 〔前端｜3h｜前置 5〕
- [x] 6.1 网页补 manifest、图标、standalone 显示与安全区样式
  - 证据：`apps/web/public/manifest.webmanifest`、`apps/web/public/icons/`（192、512、maskable 512、apple-touch-icon 180）、`index.html` 的 manifest 与 apple meta、`style.css` 末尾 standalone 安全区样式；`npm run build` → `dist/manifest.webmanifest` 与 `dist/icons/` 四个图标存在；`vite preview` 下 manifest 返回 200 `application/manifest+json`
- [ ] 6.2 iPhone 添加到主屏幕后全屏打开（真机验收）
  - （未执行：需真机与公网部署）
- [x] 6.3 新增 Capacitor 安卓工程加载 `https://saydo.leeyl.de`，处理返回键与站外链接
  - 证据：`apps/android-shell/`（Capacitor 8.6.3，`capacitor.config.json` 的 `server.url` 与 `allowNavigation` 只含 saydo.leeyl.de）；`npx cap add android`、`npx cap sync android` 成功；`MainActivity.java` 用 `OnBackPressedDispatcher` 处理返回键；站外链接由 Capacitor `BridgeWebViewClient` 交给系统浏览器
  - 证据：网页弹层打开时写一条浏览器历史，返回键先关弹层（`apps/web/src/backstack.js`、`backAware.js` 全局包装 Vant Popup / ActionSheet / Dialog）；`npx playwright test e2e/back.spec.js` → 4 passed
  - 本机没有 JDK 与 Android SDK，`./gradlew assembleDebug` 未在本机执行，首次编译在 6.4 的 CI
- [x] 6.4 新增 GitHub Actions 工作流构建 debug APK
  - 证据：`.github/workflows/android-apk.yml`（手动触发与 `apps/android-shell/**` 变更触发，JDK 21、Android SDK、上传 `app-debug.apk`）；PyYAML 解析通过，各 Action 主版本经 `gh api` 核对为最新发行版
  - （未执行：工作流尚未在 GitHub 上运行，需推送后触发）
- [ ] 6.5 安卓真机安装后验证返回键、站外链接与网页更新免重装（真实验收）
  - （未执行：需真机与 CI 构建）

## 7. 切换正式公众号、外网验收与文档 〔测试｜4h｜前置 3, 4, 5, 6〕
- [ ] 7.1 回调切换到 saydo 公众号，复测关注、绑定与只读回复；核实自定义菜单接口权限并记录
- [ ] 7.2 用两台外网设备、两个微信号逐条走 PRD 第五章验收场景，结果写进测试记录
- [ ] 7.3 README、`docs/04-部署说明.md` 补体验地址、公众号二维码、账号与重置说明；`docs/10-企业微信配置教程.md` 补登录与绑定变化

## 跟进
- 决赛后评估是否换境内备案服务器，以便使用正式服务号、网页授权与客服消息
- 归档到 `openspec/archives/v0.2.0-public-deploy-wechat-mp-leeyl/`，更新面板交付物链接
