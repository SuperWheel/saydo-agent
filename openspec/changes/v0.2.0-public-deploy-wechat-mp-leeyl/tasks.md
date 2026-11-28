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
- [ ] 3.1 新增手机号登录页（回显模拟验证码），登录后进入现有进入人脸；未登录 401 时回到登录页；页面显示「用户 + 手机尾号」
- [ ] 3.2 新增绑定落地页与办理落地页：处理一次性链接、失效提示，办理链接把原话填进输入框
- [ ] 3.3 设置里新增「重置我的演示数据」与退出登录
- [ ] 3.4 Playwright 覆盖登录、重置、链接失效三条路径，`npm run build` 通过

## 4. 公众号通道与签名链接 〔后端｜8h｜前置 2〕
- [ ] 4.1 新增 `/wx/callback`：GET 校验签名返回 echostr，POST 解析 XML，支持明文与安全模式；伪造签名与过期时间戳被拒绝；pytest 覆盖
- [ ] 4.2 关注事件回复欢迎语与绑定卡片；未绑定用户的任何消息只回绑定卡片；`bind()` 对公众号改为显式绑定，不自动绑定演示用户；pytest 覆盖
- [ ] 4.3 已绑定用户的文字消息走 `im_turn()`，只读直接回复、写操作回办理卡片，非文字消息提示只支持文字；pytest 覆盖查余额与「给我妈转500」
- [ ] 4.4 一次性签名链接：令牌哈希入库、10 分钟、单次使用，用于绑定、办理和查看结果；企业微信引导链接改用同一机制；pytest 覆盖过期、重复使用、改绑
- [ ] 4.5 MsgId 去重与重试窗口等待，约 13 秒未完成回「查看结果」卡片；pytest 模拟慢回复与三次重试，只处理一次
- [ ] 4.6 用微信公众平台测试号联调回调、关注、绑定、只读回复、降权与超时卡片（真实验收）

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
- [ ] 5.2 配置 `saydo.leeyl.de` 解析到新加坡华为云，Caddy 签发证书，HTTP 跳转 HTTPS；只开放 22、80、443（未执行：需要用户授权登录服务器部署）
- [ ] 5.3 部署后端与前端构建产物，外网 `curl` 验证首页 200、`/dev/seed` 404、`/admin` 未带口令 401（未执行：需要用户授权登录服务器部署）
- [ ] 5.4 杀进程与重启服务器各验证一次自动恢复，企业微信「查余额」仍能回复；记录一轮模型对话的实测耗时（未执行：需要用户授权登录服务器部署）

## 6. PWA 与安卓套壳 〔前端｜3h｜前置 5〕
- [ ] 6.1 网页补 manifest、图标、standalone 显示与安全区样式；iPhone 添加到主屏幕后全屏打开（真机验收）
- [ ] 6.2 新增 Capacitor 安卓工程加载 `https://saydo.leeyl.de`，处理返回键与站外链接
- [ ] 6.3 新增 GitHub Actions 工作流构建 debug APK；安卓真机安装后验证返回键、站外链接与网页更新免重装（真实验收）

## 7. 切换正式公众号、外网验收与文档 〔测试｜4h｜前置 3, 4, 5, 6〕
- [ ] 7.1 回调切换到 saydo 公众号，复测关注、绑定与只读回复；核实自定义菜单接口权限并记录
- [ ] 7.2 用两台外网设备、两个微信号逐条走 PRD 第五章验收场景，结果写进测试记录
- [ ] 7.3 README、`docs/04-部署说明.md` 补体验地址、公众号二维码、账号与重置说明；`docs/10-企业微信配置教程.md` 补登录与绑定变化

## 跟进
- 决赛后评估是否换境内备案服务器，以便使用正式服务号、网页授权与客服消息
- 归档到 `openspec/archives/v0.2.0-public-deploy-wechat-mp-leeyl/`，更新面板交付物链接
