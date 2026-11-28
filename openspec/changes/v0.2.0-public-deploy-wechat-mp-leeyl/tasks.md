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
  - （未执行：等待公网部署）

## 5. 部署到 saydo.leeyl.de 〔后端｜5h｜前置 1, 2〕
- [ ] 5.1 仓库新增 Caddyfile、systemd 服务文件与环境变量样例（单 worker、`DEV_ROUTES=false`、`AUTH_MODE=session`），真实环境文件不进仓库
- [ ] 5.2 配置 `saydo.leeyl.de` 解析到新加坡华为云，Caddy 签发证书，HTTP 跳转 HTTPS；只开放 22、80、443
- [ ] 5.3 部署后端与前端构建产物，外网 `curl` 验证首页 200、`/dev/seed` 404、`/admin` 未带口令 401
- [ ] 5.4 杀进程与重启服务器各验证一次自动恢复，企业微信「查余额」仍能回复；记录一轮模型对话的实测耗时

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
