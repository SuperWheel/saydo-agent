"""公网部署下的开发路由、后台口令与凭据回显回归测试。"""

import re
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app import clock, config
from app.config import get_settings
from scripts import scan_secrets

from .conftest import enter
from .helpers import pass_face, red_auth_card, verify

ADMIN_PATHS = ("/admin/audit", "/admin/llm-config", "/admin/actions", "/admin/traces")
ADMIN_PASSWORD = "fixture-admin-pass-0123"


@pytest.fixture
def public_client(tmp_path, monkeypatch):
    @contextmanager
    def make_client(*, dev_routes=None, auth_mode=None, demo_mode=None, credentials=None):
        monkeypatch.setattr(config, "ENV_FILE", tmp_path / "settings")
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
        monkeypatch.setenv("PAYMENT_AGREEMENT_PRESIGNED", "true")
        monkeypatch.setenv("ENTRY_FACE_REQUIRED", "true")
        monkeypatch.setenv("LLM_ENABLED", "false")
        monkeypatch.setenv("WORKFLOW_ENABLED", "true")
        monkeypatch.setenv("WECOM_BOT_ID", "")
        for name in scan_secrets.SECRET_ENV_NAMES:
            monkeypatch.delenv(name, raising=False)
        for name, value in (
            ("DEV_ROUTES", dev_routes),
            ("AUTH_MODE", auth_mode),
            ("DEMO_MODE", demo_mode),
            *((credentials or {}).items()),
        ):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        get_settings.cache_clear()
        from app.main import create_app

        try:
            with TestClient(create_app()) as client:
                yield client
        finally:
            get_settings.cache_clear()

    return make_client


@pytest.fixture
def secret_env(monkeypatch):
    values = {
        "LLM_API_KEY": "sk-fixture-llm-0123456789abcdef",
        "DEEPSEEK_API_KEY": "fixture-deepseek-key-0123456789",
        "ZHIPUAI_API_KEY": "fixture-zhipuai-key-0123456789",
        "GLM_API_KEY": "fixture-glm-key-0123456789",
        "SILICONFLOW_API_KEY": "fixture-siliconflow-key-0123456789",
        "DASHSCOPE_API_KEY": "fixture-dashscope-key-0123456789",
        "EMBEDDING_API_KEY": "fixture-embedding-key-0123456789",
        "RERANK_API_KEY": "fixture-rerank-key-0123456789",
        "WECOM_BOT_SECRET": "fixture-wecom-secret-0123456789",
        "WECHAT_MP_TOKEN": "fixture-wechat-token-0123456789",
        "WECHAT_MP_APPSECRET": "fixture-wechat-appsecret-0123456789",
        "WECHAT_MP_AES_KEY": "fixture-wechat-aes-key-0123456789",
        "ADMIN_PASSWORD": ADMIN_PASSWORD,
        "APP_SECRET": "fixture-app-secret-0123456789",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return values


def test_disabled_dev_routes_do_not_change_accounts_or_clock(public_client):
    with public_client(dev_routes="false", demo_mode="true") as client:
        enter(client)
        before = client.get("/api/accounts")
        assert before.status_code == 200
        assert before.json()[0]["balance"] == "28,650.32"
        routes = client.get("/openapi.json").json()["paths"]
        assert not any(path.startswith("/dev/") for path in routes)
        now = clock.now()
        for path, body in (
            ("/dev/time-travel", {"days": 31}),
            ("/dev/fast-forward", {"days": 31}),
            ("/dev/payment-agreement/reset", {}),
            ("/dev/aa/shares/1/pay", {}),
            ("/dev/seed", {}),
        ):
            assert client.post(path, json=body).status_code == 404, path
            assert clock.now() == now
        after = client.get("/api/accounts")
        assert after.status_code == 200
        assert after.json() == before.json()


def test_disabled_dev_routes_keep_demo_sms_verification(public_client):
    with public_client(dev_routes="false", demo_mode="true") as client:
        enter(client)
        auth = red_auth_card(client)
        assert auth["mode"] == "all"
        assert client.post("/dev/seed").status_code == 404
        face = pass_face(client, auth)
        assert face["status"] == "awaiting_auth"
        preview = face["card"]["sms_preview"]
        code = re.search(r"验证码([0-9]{6})", preview)
        assert code is not None
        done = verify(client, face["card"], "sms", code.group(1))
        assert done["status"] == "succeeded"
        assert done["card"]["type"] == "receipt"
        assert client.get("/api/accounts").json()[0]["balance"] == "28,550.32"


def test_dev_seed_is_available_by_default(public_client):
    with public_client() as client:
        assert client.post("/dev/seed").status_code == 200


@pytest.mark.parametrize("auth_mode", ["demo", "session"])
def test_admin_requires_configured_password(public_client, auth_mode):
    with public_client(dev_routes="false", auth_mode=auth_mode, credentials={"ADMIN_PASSWORD": ADMIN_PASSWORD}) as client:
        for path in ADMIN_PATHS:
            assert client.get(path).status_code == 401, path
            assert client.get(path, headers={"X-Admin-Password": "fixture-wrong-password"}).status_code == 401, path
            assert client.get(path, headers={"X-Admin-Password": ADMIN_PASSWORD}).status_code == 200, path


@pytest.mark.parametrize(
    ("auth_mode", "demo_mode", "status"),
    [
        pytest.param("session", "true", 403, id="session"),
        pytest.param("demo", "false", 403, id="non-demo"),
        pytest.param(None, None, 200, id="local-default"),
    ],
)
def test_admin_without_password(public_client, auth_mode, demo_mode, status):
    with public_client(auth_mode=auth_mode, demo_mode=demo_mode) as client:
        for path in ADMIN_PATHS:
            assert client.get(path).status_code == status, path


def test_responses_do_not_expose_fixture_secrets(public_client, secret_env):
    with public_client(dev_routes="false", credentials=secret_env) as client:
        secrets = scan_secrets.load_secrets()
        assert secrets == {name: value.encode() for name, value in secret_env.items()}
        paths = (*scan_secrets.PUBLIC_ENDPOINTS, *scan_secrets.ADMIN_ENDPOINTS)
        headers = {"X-Admin-Password": secret_env["ADMIN_PASSWORD"]}
        for path in paths:
            response = client.get(path, headers=headers if path in scan_secrets.ADMIN_ENDPOINTS else {})
            assert response.status_code == 200, path
            assert scan_secrets.find_secret_names(response.content, secrets) == [], path

        face = client.post("/api/auth/entry-face", json={"value": "face-ok:entry"})
        assert face.status_code == 200
        assert scan_secrets.find_secret_names(face.content, secrets) == []
        client.headers["X-Entry-Token"] = face.json()["token"]
        response = client.post("/api/chat", json={"text": "查余额"})
        assert response.status_code == 200
        assert scan_secrets.find_secret_names(response.content, secrets) == []
        assert response.json()["cards"][0]["total"] == "28,650.32"


def test_scanner_finds_fixture_secrets_in_files(tmp_path, monkeypatch, capsys, secret_env):
    monkeypatch.setenv("LLM_API_KEY", "short")
    secrets = scan_secrets.load_secrets()
    assert "LLM_API_KEY" not in secrets
    (tmp_path / "clean.txt").write_text("short", encoding="utf-8")
    clean = scan_secrets.scan_paths([tmp_path], secrets)
    assert clean.scanned == 1
    assert not clean.matches and not clean.errors

    nested = tmp_path / "nested"
    nested.mkdir()
    path = nested / "leak.bin"
    path.write_bytes(b"\xff" + secrets["WECOM_BOT_SECRET"])
    leaked = scan_secrets.scan_paths([tmp_path], secrets)
    assert leaked.scanned == 2 and not leaked.errors
    assert leaked.matches == [(str(path), "WECOM_BOT_SECRET")]

    monkeypatch.setattr("sys.argv", ["scan_secrets.py", str(tmp_path)])
    assert scan_secrets.main() == 1
    output = capsys.readouterr().out
    assert repr(str(path)) in output and "WECOM_BOT_SECRET" in output
    assert all(value not in output for value in secret_env.values())


def test_scanner_checks_url_responses_and_limits_admin_header(monkeypatch, secret_env):
    secrets = scan_secrets.load_secrets()
    requests = {}

    class Opener:
        def open(self, request, timeout):
            path = request.selector
            requests[path] = request.get_header("X-admin-password")
            if path == "/admin/wecom-config":
                raise HTTPError(request.full_url, 401, "", {}, BytesIO(secrets["WECOM_BOT_SECRET"]))
            body = BytesIO(b"{}")
            body.status = 200
            return body

    monkeypatch.setattr(scan_secrets, "build_opener", lambda _: Opener())
    result = scan_secrets.scan_url("https://example.test", secrets, admin_password=secret_env["ADMIN_PASSWORD"])
    assert requests == {
        **dict.fromkeys(scan_secrets.PUBLIC_ENDPOINTS),
        **dict.fromkeys(scan_secrets.ADMIN_ENDPOINTS, secret_env["ADMIN_PASSWORD"]),
    }
    assert result.scanned == len(requests)
    assert result.matches == [("/admin/wecom-config", "WECOM_BOT_SECRET")]
    assert result.errors == [("/admin/wecom-config", "接口返回 HTTP 401")]


def test_web_dist_does_not_expose_fixture_secrets(secret_env):
    dist = Path(__file__).resolve().parents[2] / "web" / "dist"
    if not dist.is_dir():
        pytest.skip("前端构建产物 apps/web/dist 不存在。")
    result = scan_secrets.scan_paths([dist], scan_secrets.load_secrets())
    assert result.scanned > 0
    assert result.errors == []
    assert result.matches == []
