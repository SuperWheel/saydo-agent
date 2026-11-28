# Tasks

## 1. 日历补账检查不再拖住请求 〔后端｜3h〕
- [x] 1.1 `_calendar` 中间件按 `clock.now()` 的日期在进程内存记住已检查日期，同一天直接放行；需要检查时用线程池执行 `catch_up`，不在事件循环上同步等锁（设计决定 1）
  - 新增 `apps/api/app/calendar.py`：进程内记住已检查日期（`checked_day`），同一天直接放行；跨日时在线程池执行 `catch_up`，只有依赖账本的路由（`wait_for_calendar`）等补账，`/api/me`、`/api/health`、`/api/link` 不等（提交 7451886、f766b07、8c6bb5d）
  - 快进时钟在持有日历锁后按同一目标时间戳补账并发布，排队的较早目标不倒拨时钟，日期缓存随之更新（提交 cf8cd55、da271cd）
- [x] 1.2 测试：当天已检查后另一个事务持有写锁 3 秒，`/api/health` 1 秒内返回 200；跨日（快进时钟）后第一个请求补账一次，之后不再读库；现有 `test_calendar.py`、`test_clock.py` 全部通过
  - `tests/test_lock_responsiveness.py`：`test_boot_reads_during_three_second_write`、`test_cross_day_boot_reads_return_while_ledger_requests_wait`、`test_clock_routes_update_calendar_cache`、`test_calendar_retries_after_lock_timeout`、`test_fast_forward_publishes_the_date_it_booked` 通过
  - `test_calendar.py`、`test_clock.py` 在全量中通过（见 2.3）

## 2. 只读请求不排队、写锁等待超时返回 503 〔后端｜6h｜前置 1〕
- [x] 2.1 `db.py` 增加只读会话与依赖 `get_read_db`（普通 `BEGIN`，读事务里写库在 flush 前报错）；逐个核对 GET 路由，确认不写库的改用只读依赖，清单写进证据（设计决定 2）
  - `db.py` 读写分池：读连接 `query_only` 加普通 `BEGIN`，`get_read_db` 在 flush 前拒绝写入；写连接保持 `BEGIN IMMEDIATE`
  - 改用只读依赖的接口（11 个）：`GET /api/me`、`/api/accounts`、`/api/bill/txns`、`/api/wealth/products/{code}`、`/api/link/{token}`、`/admin/audit`、`POST /admin/audit/verify`、`GET /admin/ledger/check`、`/admin/actions`、`/admin/traces`、`/admin/risk-events`
  - 保留写会话的 GET（5 个，会写库）：`/api/pots/{id}/txns`、`/api/transfers/{id}`、`/api/cards/{id}`（越权访问记拒绝或卡片操作记审计）、`/api/handoff/{code}`（消费转交码）、`/api/breaker/trips/{id}/support`；`/api/health` 不访问数据库
- [x] 2.2 SQLite 锁等待改为 5 秒；`database is locked` 统一返回 503 和「服务繁忙，请稍后重试」；公众号工作线程和计划执行器遇到锁超时按现有重试处理（设计决定 4）
  - 写锁等待与写入准入共用 5 秒期限（从请求进入开始计），超时按 SQLite 错误码（BUSY/LOCKED）或连接池超时判为繁忙，返回 503 `{"detail":"服务繁忙，请稍后重试"}`
  - 工具网关遇繁忙原样抛出、不计熔断，计划步骤保留待下次扫描；公众号回填、企业微信等后台任务在 5 秒预算内重试借连接；停服时两个微信渠道共用 10 秒排空期限，超时则给未完成的公众号结果链接写入重启提示并保留引擎；`deploy/saydo-api.service` 设 `--timeout-graceful-shutdown 10`、`TimeoutStopSec=30`（提交 8c6bb5d、cf8cd55、da271cd、30efac2、d371ff9）
- [x] 2.3 测试：账号 A 持有写锁时账号 B 的 `/api/me`、`/api/accounts` 1 秒内返回；写请求等锁超过 5 秒返回 503 中文正文；两个请求并发预占同一账号额度不超额；只读依赖里写库会报错；`make test` 全部通过
  - `test_me_reads_when_all_write_connections_are_busy`、`test_boot_reads_stay_responsive_with_48_blocked_writers`、`test_lock_timeout_returns_503`、`test_write_queue_and_sqlite_lock_share_deadline`、`test_concurrent_transfer_reservations_stay_within_daily_limit`、`test_read_session_rejects_flush`、`test_read_session_rejects_direct_update`、`test_read_routes_use_one_deferred_transaction` 通过
  - 全量 `cd apps/api && uv run --with pytest-xdist pytest -q -n 8`：提交 30efac2 为 2471 通过、2 失败（80 秒）；提交 d371ff9（Codex 执行）为 2474 通过、2 失败；2 条失败为 `tests/redteam/test_action_api.py::test_args_tampered_after_card_rejected[memo|account]`，main 上同样失败，与本变更无关，另行跟进
  - 本机在其他会话同时跑测试（负载均值 60–100）时复跑 d371ff9，另有 2–11 条因 5 秒期限或公众号 5 秒回复窗口超时失败（503 或空正文），单独重跑全部通过；属于高负载下的计时失败，不是功能问题

## 3. 重置演示数据缩短占锁时间 〔后端｜4h〕
- [x] 3.1 `seed_user` 拆成锁外生成数据和事务内批量写入；`reset_user` 与首次登录建用户共用这套写入，单事务保持原子（设计决定 3）
  - `core_mock/seed.py`：`prepare_user_seed` 在锁外生成全部种子行，单事务删除旧数据并批量插入；首次登录建用户与重置共用；重置用的 3 个索引用 `checkfirst` 创建，不重建库（提交 a6b1d80）
- [x] 3.2 测试：重置后余额、流水笔数、卡片、理财持仓、联系人与改造前一致，登录状态与公众号绑定保留；记录本机重置的写锁持有时长（目标不超过 1 秒）；`make test` 全部通过
  - `tests/test_seed_users.py`：`test_seed_user_matches_demo_and_balances_ledger`、`test_reset_user_restores_only_own_data`、`test_seed_user_rolls_back_with_new_user`、`test_seed_adds_reset_indexes_to_existing_database` 通过；登录状态与公众号绑定保留由 `test_account_session.py` 覆盖
  - 本机基准 `uv run python -m tests.benchmark_reset`（临时 SQLite 文件库，9 次）：写锁持有中位数 82.69 ms（66.89–131.66 ms），请求总耗时中位数 154.74 ms；改造前同一基准写锁持有中位数 2348 ms（提交 a6b1d80 记录）

## 4. 首屏加载页与启动超时重试 〔前端｜5h〕
- [x] 4.1 `index.html` 的 `#app` 内置加载页：底色 `#f2f4f7`、内联言行图标、「正在连接…」，内联样式，不依赖 JS 和外部资源（设计决定 5）
  - `apps/web/index.html` 的 `#app` 内置加载页（`#f2f4f7` 底色、96px 内联图标、「正在连接…」），`vite.config.js` 插件把样式表移到 `#app` 之后，加载页不等 CSS；Vue 侧 `BootScreen.vue` 图标和文字位置与静态页一致（提交 3e32e4e）
- [x] 4.2 `App.vue` 启动只等 `loadMe()`，`api.health()` 在后台获取；`loadMe` 8 秒超时，超时、5xx、网络错误显示「网络较慢或服务繁忙」和「重试」；只有 404 退回本机演示模式；一次性链接在重试成功后继续打开；503 显示「服务繁忙，请稍后重试」
  - `App.vue` 启动只等 `/api/me`（8 秒超时），`/api/health` 后台获取；超时、5xx、网络错误、2xx 正文损坏显示「网络较慢或服务繁忙」和「重试」，503 显示后端提示；只有 404 退回本机演示模式；一次性链接在重试成功后继续打开，兑换响应带 `user_id`，原话只带给链接所属账号（提交 3e32e4e、f766b07、8c6bb5d、cf8cd55）
- [x] 4.3 Playwright 用例：拦截 `/api/me` 延迟 10 秒出现重试按钮、点重试后进入登录页；`/api/me` 返回 500 不退回演示模式；`/api/health` 延迟时照常进入；禁用 JS 时能看到加载页；`npm run build` 与 `npx playwright test` 全部通过
  - `apps/web/e2e/boot.spec.js` 用例 a–p 覆盖 10 秒超时出现重试、500 不退回演示模式、503 后继续打开原链接、`/api/health` 延迟照常进入、禁用 JS 显示加载页、正文截断等场景
  - `npm run build` 通过；`npx playwright test` 63 个用例全部通过（提交 cf8cd55、da271cd、30efac2、d371ff9 各跑一次）

## 5. 部署与线上验收 〔测试｜4h｜前置 1, 2, 3, 4〕
- [x] 5.1 经用户同意后部署网页与后端到 `saydo.leeyl.de`（安卓 App 不重新发布），`/api/health` 正常
  - 2026-11-28 用户同意部署；合并 main 后从 `ff61474` 导出，rsync 上传并执行 `SKIP_WEB_BUILD=1 bash /opt/saydo/deploy/install.sh`，部署前备份 `/opt/saydo/data/backup-2026-11-28-1352-before-ff61474.db`
  - `/api/health` 返回 `ok: true`；线上 `index-BlGNytro.js` 与本机构建一致，首页含「正在连接」；systemd `TimeoutStopSec=30`、uvicorn `--timeout-graceful-shutdown 10` 已生效
  - 合入 main 后（含 PR #6 理财目录 500 款）用户同意再次部署 main `8aa2305`，部署前备份 `/opt/saydo/data/backup-2026-11-28-1410-before-8aa2305.db`；`/api/health` 正常、线上 `index-DuWq6MNk.js` 与本机构建一致、线上库理财产品 500 款、部署后 5 分钟后端日志无错误；复测一轮重置 187 ms、`/api/me` 服务端 3 ms
- [x] 5.2 线上脚本复测：一个测试账号重置演示数据，另一个账号同时连续请求 `/api/me` 10 次，全部 1 秒内返回，Caddy 日志同时段无 5xx；记录重置接口耗时
  - 3 轮：Caddy 日志重置接口 151–183 ms（改造前 4.6–4.8 秒），另一账号 30 次 `/api/me` 全部 200、服务端耗时 3 ms，同时段无 5xx
  - 客户端单次约 1.3 秒，其中 TLS 握手约 1 秒，与无并发时相同，是本机到新加坡的网络耗时
- [x] 5.3 需求负责人用已安装的安卓 App 0.2.0 冷启动 10 次（其中 5 次同时有另一账号在重置），记录是否出现超过 1 秒的空白页；手机浏览器打开一次（人工验收）
  - 2026-11-28 需求负责人在线上 main `8aa2305` 上完成真机测试，反馈「测试通过」
- [x] 5.4 文档：`docs/02-产品技术文档.md` 补数据库锁与只读事务说明，`docs/06-测试报告.md` 补本次并发复测结果
  - `docs/02-产品技术文档.md` §3.4 数据库一行改为读写分池、5 秒期限与 503、日历按日缓存；`docs/06-测试报告.md` 新增 §12

## 跟进
- 上线后一周查看 Caddy 日志，统计接口超过 3 秒和 5xx 的次数，与基线（2026-11-28 06:26–09:38 UTC，318 个请求中 10 个超过 3 秒、3 个 5xx）对比
- 范围外事项（App 原生改动、多工作进程、PostgreSQL、境内服务器、首包拆分）按需另提需求
