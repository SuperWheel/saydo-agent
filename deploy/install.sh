#!/usr/bin/env bash
set -euo pipefail
set +x

UV_VERSION=0.12.3
SAYDO_ROOT=${SAYDO_ROOT:-/opt/saydo}
SKIP_WEB_BUILD=${SKIP_WEB_BUILD:-0}
ENV_DIR=/etc/saydo
ENV_FILE=$ENV_DIR/saydo.env
export DEBIAN_FRONTEND=noninteractive

log() {
    printf '[言行] %s\n' "$*"
}

die() {
    log "$*" >&2
    exit 1
}

check_requirements() {
    (( EUID == 0 )) || die '请以 root 身份运行本脚本。'
    [[ -r /etc/os-release ]] || die '无法读取 /etc/os-release。'
    # shellcheck source=/dev/null
    . /etc/os-release
    [[ "${ID:-}" == debian ]] || die '本脚本需要 Debian。'
    if [[ "${VERSION_ID:-}" != 13 ]]; then
        log '警告：目标系统是 Debian 13，当前系统的软件包版本可能不满足要求。' >&2
    fi

    [[ -f "$SAYDO_ROOT/apps/api/pyproject.toml" ]] || die "在 $SAYDO_ROOT 下未找到 apps/api/pyproject.toml，请先上传代码。"
    SAYDO_ROOT=$(realpath -- "$SAYDO_ROOT")
    # 此路径还要写入 Caddyfile 和 systemd unit。
    [[ "$SAYDO_ROOT" =~ ^/[a-zA-Z0-9._/-]+$ ]] || die 'SAYDO_ROOT 仅支持由字母、数字、点、下划线、连字符和斜杠组成的绝对路径。'
    case "$SAYDO_ROOT/" in
        /home/*|/root/*|/run/user/*) die '请选择 systemd 的 ProtectHome 可访问的部署目录，例如 /opt/saydo。' ;;
    esac
    API_DIR=$SAYDO_ROOT/apps/api
    WEB_DIR=$SAYDO_ROOT/apps/web
    DATA_DIR=$SAYDO_ROOT/data
    DEPLOY_DIR=$SAYDO_ROOT/deploy

    if [[ "$SKIP_WEB_BUILD" == 1 && ! -f "$WEB_DIR/dist/index.html" ]]; then
        die '设置了 SKIP_WEB_BUILD=1，请先上传 apps/web/dist/index.html 及其构建资源。'
    fi
}

install_dependencies() {
    log '安装 Debian 基础软件包。'
    apt-get update
    apt-get install -y ca-certificates curl gnupg debian-keyring debian-archive-keyring \
        apt-transport-https git python3 python3-venv sqlite3 rsync procps openssl

    if [[ ! -x /usr/local/bin/uv ]]; then
        log "安装 uv $UV_VERSION。"
        curl -fsSL "https://astral.sh/uv/$UV_VERSION/install.sh" |
            env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
    fi

    if [[ "$SKIP_WEB_BUILD" != 1 ]]; then
        apt-get install -y nodejs npm
    fi
}

# 权限划分：发布目录（代码、deploy/、前端产物）归 root，只有 root 能改；root 之后会执行的
# install.sh 和单元模板因此不受服务用户影响。saydo 是运行用户，只拥有数据目录；saydo-build
# 是构建用户，只拥有 /var/lib/saydo-build（虚拟环境、缓存、前端构建副本），运行用户改不了自己的依赖。
prepare_directories() {
    local user home
    for user in saydo saydo-build; do
        home=/var/lib/$user
        if ! id "$user" >/dev/null 2>&1; then
            useradd --system --user-group --home-dir "$home" --shell /usr/sbin/nologin "$user"
        fi
        install -d -m 0755 -o "$user" -g "$user" "$home"
    done

    # 旧版本把整个发布目录交给了 saydo，这里收回；数据目录跳过，不打断正在运行的服务。
    find "$SAYDO_ROOT" -path "$DATA_DIR" -prune -o -exec chown -h root:root {} +
    find "$SAYDO_ROOT" -path "$DATA_DIR" -prune -o ! -type l -exec chmod go-w,go+rX {} +
    install -d -m 0750 -o saydo -g saydo "$DATA_DIR"
    install -d -m 0700 -o root -g root "$ENV_DIR"
}

as_build_user() {
    runuser -u saydo-build -- env HOME=/var/lib/saydo-build "$@"
}

build_apps() {
    log '按锁文件安装后端依赖（构建用户 saydo-build，虚拟环境在 /var/lib/saydo-build/venv）。'
    as_build_user UV_CACHE_DIR=/var/lib/saydo-build/.cache/uv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
        UV_PROJECT_ENVIRONMENT=/var/lib/saydo-build/venv \
        /usr/local/bin/uv sync --frozen --no-dev --compile-bytecode --python /usr/bin/python3 --project "$API_DIR"

    if [[ "$SKIP_WEB_BUILD" == 1 ]]; then
        log '使用已上传的前端构建产物。'
    else
        local build_dir=/var/lib/saydo-build/web
        log '在构建用户的副本里安装前端依赖并构建。'
        as_build_user rsync -a --delete --exclude=/node_modules/ --exclude=/dist/ "$WEB_DIR/" "$build_dir/"
        # shellcheck disable=SC2016  # $1 由内层 sh 展开
        as_build_user npm_config_cache=/var/lib/saydo-build/.cache/npm \
            sh -c 'cd "$1" && npm ci && npm run build' sh "$build_dir"
        [[ -f "$build_dir/dist/index.html" ]] || die '前端构建没有产出 index.html。'

        # 先结束构建用户残留的进程，再由 root 复制；不复制符号链接，产物不会指向构建目录以外的文件。
        pkill -KILL -u saydo-build 2>/dev/null || true
        install -d -m 0755 -o root -g root "$WEB_DIR/dist"
        rsync -r --delete --no-links --no-owner --no-group --chmod=D0755,F0644 \
            "$build_dir/dist/" "$WEB_DIR/dist/"
    fi
    [[ -f "$WEB_DIR/dist/index.html" ]] || die '未找到前端构建产物 apps/web/dist/index.html。'
    chown -R -h root:root "$WEB_DIR/dist"
    chmod -R go-w,a+rX "$WEB_DIR/dist"
}

# 空参数只检查格式并报告变量名。指定变量时，输出由调用方捕获，重复定义以最后一条为准。
read_env_setting() {
    awk -v key="$1" '
        BEGIN { single_quote = sprintf("%c", 39) }

        function parse(raw,    quote, i, char, following) {
            sub(/^[ \t]+/, "", raw)
            sub(/[ \t\r]+$/, "", raw)
            quote = substr(raw, 1, 1)
            if (quote == single_quote) {
                if (index(substr(raw, 2), single_quote) != length(raw) - 1 || length(raw) < 2)
                    return 0
                parsed = substr(raw, 2, length(raw) - 2)
                return 1
            }
            if (quote == "\"") {
                if (raw !~ /^"([^"\\]|\\.)*"$/)
                    return 0
                raw = substr(raw, 2, length(raw) - 2)
            } else if (raw !~ /^([^\\]|\\.)*$/) {
                return 0
            }

            parsed = ""
            for (i = 1; i <= length(raw); i++) {
                char = substr(raw, i, 1)
                following = substr(raw, i + 1, 1)
                if (char == "\\" && (quote != "\"" || index("\"\\$`", following))) {
                    char = following
                    i++
                }
                parsed = parsed char
            }
            return 1
        }

        /^[ \t]*[a-zA-Z_][a-zA-Z0-9_]*[ \t]*=/ {
            eq = index($0, "=")
            name = substr($0, 1, eq - 1)
            gsub(/[ \t]/, "", name)
            if (!parse(substr($0, eq + 1))) {
                if (key == "") print name
                invalid = 1
            } else if (name == key) {
                value = parsed
                present = 1
            }
        }

        END {
            if (invalid) exit 2
            if (key == "") exit 0
            if (!present) exit 1
            print value
        }
    ' "$ENV_FILE"
}

valid_database_url() {
    local url=$1 db_path resolved_path
    [[ "$url" == sqlite:////* && "$url" != *[?#]* ]] || return 1
    db_path=${url#sqlite:///}
    resolved_path=$(realpath -m -- "$db_path" 2>/dev/null) || return 1
    [[ "$resolved_path" == "$DATA_DIR/"* && ! -d "$resolved_path" ]]
}

# 值为空、缺失或仍是 change-me 占位符时写入随机值；已有真实值一律不动，生成的值不显示。
# APP_SECRET 只在占位符阶段生成（服务从未用它启动过）；它是手机号哈希的密钥，之后不能更换。
# SESSION_SECRET 是会话签名密钥，从备份恢复数据库后由运维轮换。
generate_secret_if_placeholder() {
    local key=$1 current value
    current=$(read_env_setting "$key") || current=
    [[ -z "$current" || "$current" == change-me* ]] || return 0
    value=$(openssl rand -hex 32)
    if grep -q "^${key}=" "$ENV_FILE"; then
        sed -i "s|^${key}=.*|${key}=${value}|" "$ENV_FILE"
    else
        printf '%s=%s\n' "$key" "$value" >> "$ENV_FILE"
    fi
    log "已为 ${key} 生成随机值（不显示）。"
}

prepare_environment() {
    if [[ ! -e "$ENV_FILE" && ! -L "$ENV_FILE" ]]; then
        local example=$DEPLOY_DIR/saydo.env.example
        [[ -f "$example" ]] || die '未找到 deploy/saydo.env.example。'
        install -o root -g root -m 0600 "$example" "$ENV_FILE"
        generate_secret_if_placeholder APP_SECRET
        generate_secret_if_placeholder SESSION_SECRET
        log '请编辑 /etc/saydo/saydo.env 填写 ADMIN_PASSWORD 与各项凭据后重新运行本脚本'
        exit 0
    fi

    [[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die '/etc/saydo/saydo.env 必须是普通文件。'
    # systemd 以 root 读取 EnvironmentFile，服务用户 saydo 不需要读这个文件。
    [[ "$(stat -c '%U:%G:%a' -- "$ENV_FILE")" == root:root:600 ]] ||
        die '/etc/saydo/saydo.env 的所有者和权限必须是 root:root、0600（chown root:root 后 chmod 600）。'

    local invalid_format app_secret session_secret admin_password auth_mode dev_routes database_url status mp_enabled mp_token mp_appid mp_aes_key
    local -a invalid=()
    if ! invalid_format=$(read_env_setting ''); then
        [[ -z "$invalid_format" ]] || printf '%s\n' "$invalid_format" >&2
        die '环境变量必须用单行 KEY=VALUE 格式填写。'
    fi
    generate_secret_if_placeholder APP_SECRET
    generate_secret_if_placeholder SESSION_SECRET
    app_secret=$(read_env_setting APP_SECRET) || app_secret=
    session_secret=$(read_env_setting SESSION_SECRET) || session_secret=
    admin_password=$(read_env_setting ADMIN_PASSWORD) || admin_password=
    auth_mode=$(read_env_setting AUTH_MODE) || auth_mode=
    dev_routes=$(read_env_setting DEV_ROUTES) || dev_routes=

    if [[ "${#app_secret}" -lt 32 || "$app_secret" != *[![:space:]]* ||
        "$app_secret" == dev-only-secret-change-me || "$app_secret" == change-me* ]]; then
        invalid+=(APP_SECRET)
    fi
    if [[ "${#session_secret}" -lt 32 || "$session_secret" != *[![:space:]]* ||
        "$session_secret" == change-me* || "$session_secret" == "$app_secret" ]]; then
        invalid+=(SESSION_SECRET)
    fi
    if [[ "$admin_password" != *[![:space:]]* || "$admin_password" == change-me* ]]; then
        invalid+=(ADMIN_PASSWORD)
    fi
    [[ "$auth_mode" == session ]] || invalid+=(AUTH_MODE)
    [[ "$dev_routes" == false ]] || invalid+=(DEV_ROUTES)
    if database_url=$(read_env_setting DATABASE_URL); then
        valid_database_url "$database_url" || invalid+=(DATABASE_URL)
    else
        status=$?
        (( status == 1 )) || invalid+=(DATABASE_URL)
    fi
    # 公网的公众号必须用安全模式：启用时 Token、AppID、43 位 EncodingAESKey 都要有。
    mp_enabled=$(read_env_setting WECHAT_MP_ENABLED) || mp_enabled=
    mp_enabled=$(printf '%s' "$mp_enabled" | tr '[:upper:]' '[:lower:]')
    if [[ "$mp_enabled" =~ ^(true|1|yes|on)$ ]]; then
        mp_token=$(read_env_setting WECHAT_MP_TOKEN) || mp_token=
        mp_appid=$(read_env_setting WECHAT_MP_APPID) || mp_appid=
        mp_aes_key=$(read_env_setting WECHAT_MP_AES_KEY) || mp_aes_key=
        [[ -n "$mp_token" ]] || invalid+=(WECHAT_MP_TOKEN)
        [[ -n "$mp_appid" ]] || invalid+=(WECHAT_MP_APPID)
        [[ "$mp_aes_key" =~ ^[A-Za-z0-9]{43}$ ]] || invalid+=(WECHAT_MP_AES_KEY)
    fi
    (( ${#invalid[@]} == 0 )) || die "环境变量校验失败（${invalid[*]}）。"
}

install_caddy() {
    if [[ "$(dpkg-query -W -f='${Status}' caddy 2>/dev/null)" != 'install ok installed' ]]; then
        log '从 Caddy 官方 stable 源安装 Caddy。'
        curl -1fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key |
            gpg --batch --dearmor --output "$STAGING_DIR/caddy.gpg"
        curl -1fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
            -o "$STAGING_DIR/caddy-stable.list"
        install -m 0644 "$STAGING_DIR/caddy.gpg" /usr/share/keyrings/caddy-stable-archive-keyring.gpg
        install -m 0644 "$STAGING_DIR/caddy-stable.list" /etc/apt/sources.list.d/caddy-stable.list
        apt-get update
        apt-get install -y caddy
    fi
    install -d -m 0750 -o caddy -g caddy /var/log/caddy
}

install_configs() {
    local unit=$STAGING_DIR/saydo-api.service caddyfile=$STAGING_DIR/Caddyfile
    log '校验 Caddy 配置并安装服务文件。'
    if [[ "$SAYDO_ROOT" == /opt/saydo ]]; then
        install -m 0644 "$DEPLOY_DIR/saydo-api.service" "$unit"
        install -m 0644 "$DEPLOY_DIR/Caddyfile" "$caddyfile"
    else
        sed "s|/opt/saydo|$SAYDO_ROOT|g" "$DEPLOY_DIR/saydo-api.service" > "$unit"
        sed "s|/opt/saydo|$SAYDO_ROOT|g" "$DEPLOY_DIR/Caddyfile" > "$caddyfile"
    fi
    chmod 0755 "$STAGING_DIR"
    chmod 0644 "$caddyfile"

    runuser -u caddy -- test -r "$WEB_DIR/dist/index.html" || die 'caddy 用户无法读取 apps/web/dist/index.html，请检查上级目录权限。'
    runuser -u caddy -- caddy validate --config "$caddyfile" --adapter caddyfile
    install -m 0644 "$unit" /etc/systemd/system/saydo-api.service
    install -m 0644 "$caddyfile" /etc/caddy/Caddyfile
    systemctl daemon-reload
}

start_services() {
    log '启动后端与 Caddy，并启用开机自启。'
    local api_was_running=0
    if systemctl is-active --quiet saydo-api; then
        api_was_running=1
    fi
    systemctl enable --now saydo-api
    if (( api_was_running )); then
        systemctl restart saydo-api
    fi
    systemctl enable --now caddy
    systemctl reload caddy
}

wait_for_api() {
    log '等待后端健康检查通过。'
    local deadline=$((SECONDS + 30)) remaining
    while (( (remaining = deadline - SECONDS) > 0 )); do
        if curl -fsS --connect-timeout 1 --max-time "$remaining" \
            http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
            return 0
        fi
        if (( SECONDS < deadline )); then
            sleep 1
        fi
    done
    die '后端在 30 秒内未就绪，请运行 journalctl -u saydo-api -n 100 查看日志。'
}

print_checks() {
    log '本机后端健康检查通过。请在外网电脑上执行以下命令，预期结果见 deploy/README.md。'
    cat <<'CHECKS'
curl -sI https://saydo.leeyl.de/
curl -sI http://saydo.leeyl.de/
curl -s https://saydo.leeyl.de/api/health
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://saydo.leeyl.de/dev/seed
curl -s -o /dev/null -w '%{http_code}\n' https://saydo.leeyl.de/admin/audit
curl -s -o /dev/null -w '%{http_code}\n' https://saydo.leeyl.de/wx/callback
curl -sI https://saydo.leeyl.de/l/abc
curl -v https://saydo.leeyl.de/ -o /dev/null
CHECKS
}

main() {
    check_requirements
    install_dependencies
    prepare_directories
    build_apps
    prepare_environment

    [[ -f "$DEPLOY_DIR/Caddyfile" ]] || die '未找到 deploy/Caddyfile。'
    [[ -f "$DEPLOY_DIR/saydo-api.service" ]] || die '未找到 deploy/saydo-api.service。'
    STAGING_DIR=$(mktemp -d /tmp/saydo-install.XXXXXXXX)
    trap 'rm -r -- "$STAGING_DIR"' EXIT
    # 官方 Caddy 软件包安装时会启动服务，因此留到环境校验通过后安装。
    install_caddy
    install_configs
    start_services
    wait_for_api
    print_checks
}

main "$@"
