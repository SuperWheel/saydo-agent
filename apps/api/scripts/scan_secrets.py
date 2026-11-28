"""从 apps/api 运行以下命令，检查构建产物、日志文件或接口响应。

    uv run python scripts/scan_secrets.py [--url BASE_URL] [PATH ...]

路径可以是文件或目录。目录会递归扫描，跳过 .env 文件和符号链接。
从当前进程环境读取凭据，只匹配至少八个字符的原文。
提供网址时，通过 GET 检查公开接口和后台配置接口，并向后台接口发送环境中的运营后台口令。
扫描报告只显示位置和变量名，发现泄漏或扫描出错时退出码为 1。
"""

import argparse
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SECRET_ENV_NAMES = (
    "LLM_API_KEY",
    "DEEPSEEK_API_KEY",
    "ZHIPUAI_API_KEY",
    "GLM_API_KEY",
    "SILICONFLOW_API_KEY",
    "DASHSCOPE_API_KEY",
    "EMBEDDING_API_KEY",
    "RERANK_API_KEY",
    "WECOM_BOT_SECRET",
    "WECHAT_MP_TOKEN",
    "WECHAT_MP_APPSECRET",
    "WECHAT_MP_AES_KEY",
    "ADMIN_PASSWORD",
    "APP_SECRET",
)
PUBLIC_ENDPOINTS = ("/api/health", "/openapi.json")
ADMIN_ENDPOINTS = (
    "/admin/llm-config",
    "/admin/wecom-config",
    "/admin/embedding-config",
    "/admin/rerank-config",
    "/admin/agentic-config",
)


@dataclass
class ScanResult:
    scanned: int = 0
    matches: list[tuple[str, str]] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)

    def check(self, location: str, content: bytes, secrets: Mapping[str, bytes]) -> None:
        self.scanned += 1
        self.matches.extend((location, name) for name in find_secret_names(content, secrets))


def load_secrets() -> dict[str, bytes]:
    return {
        name: os.fsencode(value)
        for name in SECRET_ENV_NAMES
        if len(value := os.environ.get(name, "")) >= 8
    }


def find_secret_names(content: bytes, secrets: Mapping[str, bytes]) -> list[str]:
    return [name for name, value in secrets.items() if value in content]


def _files(paths: Iterable[Path], result: ScanResult) -> Iterable[Path]:
    def report_walk_error(error: OSError) -> None:
        result.errors.append((str(error.filename or "目录"), "无法读取目录"))

    for path in paths:
        if path.is_symlink() or path.name.lower().startswith(".env"):
            continue
        if path.is_file():
            yield path
        elif path.is_dir():
            for directory, subdirs, files in path.walk(on_error=report_walk_error):
                subdirs[:] = [name for name in subdirs if not name.lower().startswith(".env")]
                for name in files:
                    child = directory / name
                    if not name.lower().startswith(".env") and not child.is_symlink() and child.is_file():
                        yield child
        else:
            result.errors.append((str(path), "路径不存在或无法读取"))


def scan_paths(paths: Iterable[Path], secrets: Mapping[str, bytes]) -> ScanResult:
    result = ScanResult()
    for path in _files(paths, result):
        try:
            content = path.read_bytes()
        except OSError:
            result.errors.append((str(path), "无法读取文件"))
        else:
            result.check(str(path), content, secrets)
    return result


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 直接扫描每个接口，避免把后台口令随重定向发给其他地址。
        return None


def scan_url(base_url: str, secrets: Mapping[str, bytes], *, admin_password: str = "") -> ScanResult:
    result = ScanResult()
    try:
        url = urlsplit(base_url)
        if (url.scheme not in {"http", "https"} or not url.hostname
                or url.username is not None or url.query or url.fragment):
            raise ValueError
    except ValueError:
        result.errors.append(("扫描网址", "请输入不含凭据、查询参数或片段的 HTTP 或 HTTPS 基址"))
        return result

    opener = build_opener(_NoRedirect())
    for endpoint in (*PUBLIC_ENDPOINTS, *ADMIN_ENDPOINTS):
        headers = {"X-Admin-Password": admin_password} if admin_password and endpoint in ADMIN_ENDPOINTS else {}
        try:
            request = Request(base_url.rstrip("/") + endpoint, headers=headers)
            try:
                response = opener.open(request, timeout=10)
            except HTTPError as error:
                response = error
            with response:
                result.check(endpoint, response.read(), secrets)
                if not 200 <= response.status < 300:
                    result.errors.append((endpoint, f"接口返回 HTTP {response.status}"))
        except (HTTPException, OSError, ValueError):
            result.errors.append((endpoint, "无法读取接口响应"))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="检查文件和接口响应是否含有环境变量中的凭据原文。")
    parser.add_argument("--url", metavar="BASE_URL", help="扫描该基址下的公开接口与后台配置接口。")
    parser.add_argument("paths", metavar="PATH", type=Path, nargs="*", help="递归扫描指定文件或目录。")
    args = parser.parse_args()
    if not args.paths and args.url is None:
        parser.error("请提供至少一个扫描路径或使用 --url 指定基址。")

    secrets = load_secrets()
    files = scan_paths(args.paths, secrets)
    endpoints = (
        scan_url(args.url, secrets, admin_password=os.environ.get("ADMIN_PASSWORD", ""))
        if args.url is not None else ScanResult()
    )

    def safe_location(location: str) -> str:
        for value in sorted(secrets.values(), key=len, reverse=True):
            location = location.replace(os.fsdecode(value), "[已隐藏]")
        return location

    matches = files.matches + endpoints.matches
    errors = files.errors + endpoints.errors
    for location, name in matches:
        print(f"发现凭据原文。位置为 {safe_location(location)!r}，变量名为 {name}。")
    for location, message in errors:
        print(f"扫描失败。位置为 {safe_location(location)!r}，{message}。")
    summary = f"扫描了 {files.scanned} 个文件、{endpoints.scanned} 个接口"
    if matches or errors:
        print(f"{summary}，发现 {len(matches)} 处凭据原文和 {len(errors)} 个扫描错误。")
        return 1
    print(f"{summary}，未发现凭据原文。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
