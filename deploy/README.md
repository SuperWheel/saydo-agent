# 「言行 SayDo」公网部署说明

## 1. 概览

`saydo.leeyl.de` 部署在新加坡华为云的一台 Debian 13 服务器上。Caddy 在 80/443 端口提供自动 HTTPS 和 HTTP 跳转，将 `/api`、`/admin`、`/wx` 下的接口反向代理至 `127.0.0.1:8000` 的单 worker uvicorn，对 `/dev/*` 直接返回 404，其余路径从 `apps/web/dist` 提供静态资源，并为 `/l/<token>` 等前端路由回退到 `index.html`。比赛线上实例的 IM 入口统一使用微信公众号。

服务器以 `root` 登录，未安装 `sudo`。本文标为在服务器上运行的命令均从该登录会话执行。

| 仓库文件 | 用途 | 服务器位置 |
| --- | --- | --- |
| `deploy/install.sh` | 安装依赖、构建、校验配置和启用服务 | `/opt/saydo/deploy/install.sh` |
| `deploy/README.md` | 安装、验证和运维说明 | `/opt/saydo/deploy/README.md` |
| `deploy/Caddyfile` | HTTPS、反向代理、静态资源和访问日志配置 | `/etc/caddy/Caddyfile` |
| `deploy/saydo-api.service` | systemd 服务定义，直接执行 `/var/lib/saydo-build/venv/bin/uvicorn app.main:app` | `/etc/systemd/system/saydo-api.service` |
| `deploy/saydo.env.example` | 首次安装的环境变量样例 | 首次复制到 `/etc/saydo/saydo.env` |

## 2. 部署前准备

在 `leeyl.de` 的 DNS 配置中增加 A 记录 `saydo`，指向 `<服务器公网IP>`。从自己的电脑运行下列命令，预期解析结果为该公网 IP。

```bash
dig +short saydo.leeyl.de
```

华为云安全组入方向仅开放 TCP `22`、`80`、`443`。80 用于证书签发和 HTTP 跳转，8000 留在服务器本机。后端启动后，在服务器运行 `ss -ltnp`，确认 8000 仅监听 `127.0.0.1:8000`。

| 配置 | 变量与填写方式 |
| --- | --- |
| 模型密钥 | 按 `LLM_PROVIDER` 填写 `DEEPSEEK_API_KEY` 或 `ZHIPUAI_API_KEY`，也可用 `LLM_API_KEY`。 |
| 微信公众号 | `WECHAT_MP_TOKEN`、`WECHAT_MP_APPID`、`WECHAT_MP_AES_KEY` 分别对应 Token、AppID、43 位 EncodingAESKey，服务器端的值保存在 `/etc/saydo/saydo.env`。公网使用安全模式。`WECHAT_MP_ENABLED=true` 时，安装脚本会校验这三项。初次验收网页时可用 `WECHAT_MP_ENABLED=false`，联调时启用并将公众号服务器地址设为 `https://saydo.leeyl.de/wx/callback`。 [微信开发者平台配置步骤](../docs/04-部署说明.md#84-微信公众号回调) |
| 运营后台口令 | `ADMIN_PASSWORD` 使用独立口令。 |
| 应用签名密钥 | `APP_SECRET` 由安装脚本用 `openssl rand -hex 32` 生成并写入环境文件，不显示。它同时是手机号哈希的 HMAC 密钥，设定后不要更换，否则已有手机号会被当成新账号。 |
| 会话签名密钥 | `SESSION_SECRET` 同样由安装脚本生成，只放在服务器环境文件里，至少 32 位且不能与 `APP_SECRET` 相同。从备份恢复数据库后轮换它，见第 8 节。 |

## 3. 首次安装

服务器使用包含公网会话、`DEV_ROUTES` 开关、公众号回调和 `deploy/` 配置的同一版代码。直接克隆时，执行以下命令将仓库放到 `/opt/saydo`，然后切换到对应的发布分支。

```bash
git clone https://github.com/SuperWheel/saydo-agent.git /opt/saydo
```

从本机上传时，在本机仓库根目录执行 `rsync`。排除规则跳过 `.env*`、`node_modules`、`.venv` 及整个 `data/` 目录，涵盖 `data/*.db` 和 SQLite 的附属文件。

```bash
rsync -a --exclude='.git' --exclude='.env*' --exclude='/data/' \
  --exclude='node_modules' --exclude='.venv' --exclude='/apps/web/dist/' \
  ./ 'root@<服务器主机名>:~/saydo-upload/'
```

在服务器上把上传内容复制到部署目录。

```bash
install -d -m 0755 /opt/saydo
rsync -a --exclude='.env*' --exclude='/data/' --exclude='node_modules' --exclude='.venv' \
  "$HOME/saydo-upload/" /opt/saydo/
```

运行安装脚本。默认使用 Debian 13 的 Node.js 20.19 构建前端。首次运行复制环境文件样例，为 `APP_SECRET` 和 `SESSION_SECRET` 生成随机值后退出。填写 `ADMIN_PASSWORD` 与各项凭据后再次运行，配置校验通过时启动服务。 [Debian 13 的 Node.js 软件包](https://packages.debian.org/trixie/nodejs) · [Vite 8 的 Node.js 要求](https://vite.dev/blog/announcing-vite8#node-js-support)

```bash
bash /opt/saydo/deploy/install.sh
vi /etc/saydo/saydo.env
bash /opt/saydo/deploy/install.sh
```

脚本按下面的划分设置权限。发布目录 `/opt/saydo`（代码、`deploy/`、`apps/web/dist`）归 `root`，其他用户没有写权限，所以服务用户改不了 root 之后会执行的 `deploy/install.sh` 和单元模板。系统用户 `saydo` 运行后端，只拥有数据目录 `/opt/saydo/data`。系统用户 `saydo-build` 只在安装时使用，拥有 `/var/lib/saydo-build`：后端虚拟环境 `venv/`、uv 和 npm 缓存、前端构建副本 `web/`；后端运行用户只能读这个虚拟环境，不能改。前端在构建副本里执行 `npm ci && npm run build`，脚本先结束 `saydo-build` 的残留进程，再由 root 把 `dist/` 复制回发布目录，复制时跳过符号链接。

`/etc/saydo` 归 `root:root`，权限 `0700`。`/etc/saydo/saydo.env` 归 `root:root`，权限 `0600`，由 systemd 以 root 身份通过 `EnvironmentFile` 读取，服务用户 `saydo` 读不到这个文件。权限不符时安装脚本拒绝继续。安装脚本保留已有文件。每项使用单行 `KEY=VALUE`，值可以加单引号或双引号，注释另起一行。

公网配置使用 `AUTH_MODE=session`、`DEV_ROUTES=false`、`DEMO_MODE=true` 和 `APP_H5_URL=https://saydo.leeyl.de`。使用 `DATABASE_URL=sqlite:////opt/saydo/data/saydo.db` 与第 8 节的备份路径保持一致。设置 `DATABASE_URL` 时使用无查询参数的 SQLite 绝对路径，数据库文件位于部署目录的 `data/` 内。数据目录归 `saydo:saydo`，权限 `0750`。

在本机构建时，先在 `apps/web` 运行 `npm ci && npm run build`，再用 `rsync` 将整个 `dist/` 上传到 `~/saydo-upload/apps/web/dist/`，随后执行上面的服务器复制命令。两次安装均使用 `env SKIP_WEB_BUILD=1 bash /opt/saydo/deploy/install.sh`，脚本会检查 `apps/web/dist/index.html`。

自定义安装根目录时，使用 `env SAYDO_ROOT=<部署目录> bash <部署目录>/deploy/install.sh`。每次运行均传入同一绝对路径，路径由字母、数字、点、下划线、连字符和斜杠组成。部署目录应位于 `ProtectHome` 保护的家目录之外，上级目录可由 `caddy` 用户遍历。脚本会替换安装后的 Caddyfile 和 unit 中的 `/opt/saydo` 路径。环境文件中的数据库路径需对应调整，环境文件仍在 `/etc/saydo/saydo.env`。

## 4. 更新发布

发布目录归 root，更新也以 root 执行；服务用户 `saydo` 没有写权限，不参与更新。每次更新前先按第 8 节备份 SQLite，备份文件名带上版本，便于回退时对应。

比赛线上实例的 `/opt/saydo` 是用 rsync 上传的，不是 Git 仓库，按下面的「rsync 更新」执行。用 Git 克隆部署的实例按其后的「Git 更新」执行。

### rsync 更新

服务器内存约 1 GB，前端在本机构建，服务器跳过前端构建。本机工作区常有未跟踪的草稿，所以从已推送的提交导出干净的代码，再上传。以下命令在本机仓库根目录执行，`<导出目录>` 换成本机的一个空目录。

```bash
git archive HEAD | tar -x -C '<导出目录>'
```

```bash
(cd apps/web && npm ci && npm run build) && rsync -a apps/web/dist/ '<导出目录>/apps/web/dist/'
```

```bash
rsync -a --delete --exclude='.env*' --exclude='/data/' --exclude='node_modules' --exclude='.venv' \
  '<导出目录>/' 'root@<服务器主机名>:~/saydo-upload/'
```

`--delete` 只用于暂存目录 `~/saydo-upload/`，保证它和导出的提交一致。在服务器上备份数据库，再复制到发布目录并安装。

```bash
runuser -u saydo -- sqlite3 /opt/saydo/data/saydo.db ".backup '/opt/saydo/data/backup-$(date +%F-%H%M)-<版本>.db'"
```

```bash
rsync -a --exclude='.env*' --exclude='/data/' --exclude='node_modules' --exclude='.venv' \
  "$HOME/saydo-upload/" /opt/saydo/
```

```bash
env SKIP_WEB_BUILD=1 bash /opt/saydo/deploy/install.sh
```

复制到发布目录时不加 `--delete`，以免删掉数据目录之外由安装脚本生成的文件。安装完成后按第 5 节做外网验证，并对比线上首页引用的 `assets/index-*.js` 与本机 `apps/web/dist/assets/` 中的文件名是否一致。

### Git 更新

先看清要拉取的提交再更新。

```bash
git -C /opt/saydo fetch
```

```bash
git -C /opt/saydo log --oneline HEAD..@{u}
```

```bash
git -C /opt/saydo pull --ff-only
```

```bash
bash /opt/saydo/deploy/install.sh
```

从旧版本（发布目录归 `saydo`、虚拟环境在 `apps/api/.venv`）升级时，脚本会把发布目录收回给 root，服务改用 `/var/lib/saydo-build/venv`。旧的 `apps/api/.venv` 与 `apps/web/node_modules` 不再使用，确认新服务正常后可以删除。

脚本会同步锁定的依赖、更新前端产物，并重启 `saydo-api`、重载 Caddy。只修改了环境变量时，执行 `systemctl restart saydo-api` 即可。

## 5. 外网验证

服务启动后，在自己的电脑上执行以下命令。

| 命令 | 预期结果 |
| --- | --- |
| `curl -sI https://saydo.leeyl.de/` | HTTP 200，浏览器打开进入登录页。 |
| `curl -sI http://saydo.leeyl.de/` | HTTP 301 或 308，`Location` 为 `https://saydo.leeyl.de/`。 |
| `curl -s https://saydo.leeyl.de/api/health` | 返回 JSON，`ok` 和 `admin_protected` 为 `true`。 |
| `curl -s -o /dev/null -w '%{http_code}\n' -X POST https://saydo.leeyl.de/dev/seed` | 404，演示数据保持原状。 |
| `curl -s -o /dev/null -w '%{http_code}\n' https://saydo.leeyl.de/admin/audit` | 401。`/admin/audit` 是受口令保护的路由，裸路径 `/admin` 返回 404。 |
| `curl -s -o /dev/null -w '%{http_code}\n' https://saydo.leeyl.de/wx/callback` | `WECHAT_MP_ENABLED=false` 时返回 404。 |
| `curl -sI https://saydo.leeyl.de/l/abc` | 200，由 SPA 首页回退响应。 |
| `curl -v https://saydo.leeyl.de/ -o /dev/null` | TLS 校验通过，证书覆盖 `saydo.leeyl.de` 且在有效期内。 |

用两个手机号分别登录，确认模拟验证码可以回显且账号数据各自隔离。启用正式公众号后，检查回调校验、关注、绑定和只读回复。测试号只支持明文模式，公网会话模式只接受安全模式回调。

## 6. 自动恢复验证

在服务器上用 `systemctl show -p MainPID saydo-api` 记录正在运行的进程 PID，确认其大于 0。将命令中的 `<PID>` 替换为该值，执行 `kill -9 <PID>`。3 秒后执行 `systemctl status saydo-api`，服务就绪时状态为 `active (running)`，`Main PID` 已变更。在自己的电脑上再次请求 `/api/health`，预期 `ok` 为 `true`。

执行 `reboot`。服务器重启后，在不登录服务器的情况下从外网请求首页与 `/api/health`，预期首页返回 200 且健康检查正常。已绑定手机号的用户在公众号发送「查余额」，预期仍能收到回复。

## 7. 查看日志

```bash
journalctl -u saydo-api -f
journalctl -u caddy
tail -f /var/log/caddy/saydo.log
```

Caddy 的访问日志和运行时日志（后端不可用时的错误日志，进入 journald）使用同一套过滤：删除请求头和响应头，Cookie 与 `X-Admin-Password` 随请求头删除；`/l/` 和 `/api/link/` 路径中的一次性令牌记为 `REDACTED`；整段查询串记为 `?REDACTED`，公众号回调的 `signature`、`timestamp`、`nonce`、`msg_signature`、`openid` 和 `/?r=` 转交码都不落盘。uvicorn 访问日志已关闭，后端应用日志仍由 journald 收集。

## 8. SQLite 备份与恢复

SQLite 的 `.backup` 在后端运行时也可使用。备份文件保存在数据目录下。

```bash
runuser -u saydo -- sqlite3 /opt/saydo/data/saydo.db ".backup '/opt/saydo/data/backup-$(date +%F).db'"
```

从自己的电脑取回备份前，在服务器上将备份暂存到登录用户的家目录，文件权限设为 `0600`。`<备份日期>` 使用备份文件名里的日期。

```bash
install -m 0600 -o "$(id -un)" -g "$(id -gn)" \
  '/opt/saydo/data/backup-<备份日期>.db' "$HOME/saydo-backup.db"
```

在自己的电脑上执行以下命令。确认下载成功后可清理服务器家目录中的暂存文件。

```bash
scp 'root@<服务器主机名>:~/saydo-backup.db' ./saydo-backup.db
```

恢复时，先保留当前数据库的备份，再用 `sqlite3` 对待恢复文件执行 `PRAGMA quick_check;` 并确认返回 `ok`。替换 `<备份日期>` 后执行以下命令，依次停服务、准备替换文件、清理旧数据库的 WAL 和 SHM、替换数据文件并启动服务。

```bash
systemctl stop saydo-api &&
  install -m 0640 -o saydo -g saydo \
    '/opt/saydo/data/backup-<备份日期>.db' /opt/saydo/data/saydo.db.restore &&
  rm -f /opt/saydo/data/saydo.db-wal /opt/saydo/data/saydo.db-shm &&
  mv -f /opt/saydo/data/saydo.db.restore /opt/saydo/data/saydo.db &&
  systemctl start saydo-api
```

从备份恢复数据库后，在环境文件里把 SESSION_SECRET 换成新的随机值并重启服务，使所有旧登录会话失效；不要改 APP_SECRET，它也用于手机号哈希，改了以后已有手机号会被当成新账号。下面的命令写入新值，不在屏幕上显示。

```bash
sed -i "s|^SESSION_SECRET=.*|SESSION_SECRET=$(openssl rand -hex 32)|" /etc/saydo/saydo.env
```

```bash
systemctl restart saydo-api
```

恢复后重新检查 `/api/health` 和账号数据。若使用自定义数据库文件名，备份和恢复命令均使用实际文件名。

## 9. 回退

- **停用公众号入口。** 在「微信开发者平台」关闭消息推送。
- **切回单用户。** 编辑 `/etc/saydo/saydo.env`，将 `AUTH_MODE` 改为 `demo`，执行 `systemctl restart saydo-api`。再次运行安装脚本前需将 `AUTH_MODE` 恢复为 `session`。
- **下线公网。** 执行 `systemctl stop caddy`，或删除 `saydo` 的 DNS 记录。DNS 变更受缓存有效期影响，停止 Caddy 则立即停止对外服务。
- **回退代码。** 先备份 SQLite，再执行 `git -C /opt/saydo checkout '<旧提交>'`，选择含兼容部署文件的旧发布提交，随后重跑 `bash /opt/saydo/deploy/install.sh`。

## 10. 单 worker 与配置边界

公众号根据 `MsgId` 去重，微信重试时等待同一个处理结果，结果占位表保存在该进程内存中。多个 worker 会使微信的重试落到另一个进程，导致同一条消息被处理两次，或因找不到原进程的记录而等不到结果。uvicorn 固定使用 `--workers 1`，部署保持一个后端实例。

线上的模型、知识检索和企业微信等设置页是只读的。配置通过编辑 `/etc/saydo/saydo.env` 修改，保存后执行 `systemctl restart saydo-api`。

公网的 `DEMO_MODE=true` 用于模拟验证码回显。`DEV_ROUTES=false` 关闭后端开发路由，Caddy 在反向代理前对 `/dev/*` 返回 404。
