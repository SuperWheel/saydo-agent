"""企业微信配置页：Bot ID / Secret 写入 .env、保存后当场重连；连接状态；Secret 不回传、不进审计。"""

import asyncio
import time

import httpx
import pytest

from app import config, routes
from app.channels import wecom
from app.config import get_settings

from .test_wecom import FakeServer, FakeWS, msg, until

BOT = "aibTestBot0123456789"
SECRET = "S3cretForLongConnection_abcdef"


@pytest.fixture
def env_file(client, tmp_path, monkeypatch):
    """临时 .env（绝不碰开发者本机的那份），去掉会盖住 .env 的环境变量，长连接换成假服务端。"""
    path = tmp_path / ".env"
    path.write_text("# 说明注释\nAPP_SECRET=keep-me\n", encoding="utf-8")
    monkeypatch.setattr(config, "ENV_FILE", path)
    for k in ("WECOM_BOT_ID", "WECOM_BOT_SECRET", "APP_H5_URL"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    yield path
    get_settings.cache_clear()


def use_server(monkeypatch, *conns) -> FakeServer:
    server = FakeServer(*conns)
    monkeypatch.setattr(wecom, "ws_connect", server)
    return server


def wait_state(client, *states, timeout=3.0) -> dict:
    end = time.monotonic() + timeout
    while True:
        st = client.get("/admin/wecom-config").json()
        if st["state"] in states or time.monotonic() > end:
            return st
        time.sleep(0.02)


def test_status_when_not_configured(client, env_file):
    st = client.get("/admin/wecom-config").json()
    assert st["state"] == "off" and not st["configured"] and st["bot_id"] == "" and not st["has_secret"]


def test_save_connects_without_restart(client, env_file, monkeypatch):
    ws = FakeWS()
    use_server(monkeypatch, ws)
    r = client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": SECRET})
    assert r.status_code == 200 and SECRET not in r.text and BOT not in r.text  # 只回传打码的 Bot ID
    st = wait_state(client, "connected")
    assert st["state"] == "connected" and st["state_text"] == "已连接" and st["configured"] and st["has_secret"]
    assert ws.of("aibot_subscribe")[0]["body"] == {"bot_id": BOT, "secret": SECRET}
    text = env_file.read_text(encoding="utf-8")
    assert f"WECOM_BOT_ID={BOT}" in text and f"WECOM_BOT_SECRET={SECRET}" in text and "APP_SECRET=keep-me" in text
    audit = client.get("/admin/audit?limit=5").json()
    assert any(e["event"] == "wecom_config" for e in audit) and SECRET not in str(audit)


def test_restarted_bot_and_each_message_get_independent_db_budget(client, env_file, monkeypatch):
    from app import db as database

    ws = FakeWS()
    use_server(monkeypatch, ws)
    offset = 0
    started, budgets = [], []
    run = wecom.WecomBot.run
    real_time = database.monotonic
    monkeypatch.setattr(database, "monotonic", lambda: real_time() + offset)

    async def record_start(bot):
        started.append((database._http_write.get(), database._write_deadline.get()))
        await run(bot)

    def answer(bot, user, text):
        with database.new_session() as db:
            ms = db.connection().exec_driver_sql("PRAGMA busy_timeout").scalar_one()
            budgets.append((database._http_write.get(), database._write_deadline.get(), ms))
        return "完成"

    monkeypatch.setattr(wecom.WecomBot, "run", record_start)
    monkeypatch.setattr(wecom.WecomBot, "answer", answer)
    assert client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": SECRET}).status_code == 200
    wait_state(client, "connected")
    assert started == [(False, None)]
    for i in (1, 2):
        offset = 10 * i
        client.portal.call(ws.push, msg(msgid=str(i)))
        end = time.monotonic() + 2
        while len(ws.of("aibot_respond_msg")) < i:
            assert time.monotonic() < end
            time.sleep(0.01)
    assert all(not http and 4000 < ms <= 5000 for http, deadline, ms in budgets)
    assert budgets[1][1] - budgets[0][1] >= 10


def test_wrong_secret_shows_auth_failed(client, env_file, monkeypatch):
    use_server(monkeypatch, FakeWS(errcode=40001), FakeWS(errcode=40001))
    client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": SECRET})
    st = wait_state(client, "auth_failed")
    assert st["state"] == "auth_failed" and "40001" in st["last_error"] and "不对" in st["state_text"]


def test_cancelled_config_request_keeps_new_subscription_and_closes_old(client, env_file, monkeypatch):
    closing, finish_close, auditing = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class ClosingWS(FakeWS):
        async def close(self):
            closing.set()
            await finish_close.wait()
            await super().close()

    old, new = ClosingWS(), FakeWS()
    use_server(monkeypatch, old, new)
    assert client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": SECRET}).is_success
    assert wait_state(client, "connected")["state"] == "connected"

    async def delayed_audit(fn, *args):
        assert fn is routes._audit_wecom_config
        auditing.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(routes, "run_in_threadpool", delayed_audit)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app), base_url="http://testserver") as ac:
            request = asyncio.create_task(ac.post("/admin/wecom-config", json={"app_h5_url": "http://testserver"}))
            try:
                await asyncio.wait_for(asyncio.gather(auditing.wait(), closing.wait()), timeout=2)
                request.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await request
            finally:
                finish_close.set()
            await until(lambda: old.closed and wecom.runtime_status()["state"] == "connected")
            new.push(msg(chattype="group", req_id="after-cancel"))
            await until(lambda: new.of("aibot_respond_msg"))
            assert new.of("aibot_respond_msg")[0]["headers"]["req_id"] == "after-cancel"

    client.portal.call(run)


def test_resave_reconnects_and_keeps_secret(client, env_file, monkeypatch):
    first, second = FakeWS(), FakeWS()
    use_server(monkeypatch, first, second)
    client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": SECRET})
    wait_state(client, "connected")
    r = client.post("/admin/wecom-config", json={"app_h5_url": "http://192.168.1.8:5173/"})  # 只改 App 地址
    assert r.json()["app_h5_url"] == "http://192.168.1.8:5173"
    wait_state(client, "connected")
    assert second.of("aibot_subscribe")[0]["body"]["secret"] == SECRET  # 留空沿用已填写的 Secret


@pytest.mark.parametrize("body, word", [
    ({"bot_id": "abc\nADMIN_PASSWORD=x", "secret": SECRET}, "Bot ID"),
    ({"bot_id": BOT, "secret": "has space inside"}, "Secret"),
    ({"bot_id": BOT, "secret": "abcdefgh#X=1"}, "Secret"),
    ({"bot_id": BOT, "secret": 'abcdefgh"\nADMIN_PASSWORD=x'}, "Secret"),
    ({"bot_id": BOT, "secret": SECRET, "app_h5_url": "javascript:alert(1)"}, "App 地址"),
    ({"bot_id": BOT}, "Secret"),
    ({"secret": SECRET}, "Bot ID"),
])
def test_bad_input_rejected_and_env_untouched(client, env_file, monkeypatch, body, word):
    use_server(monkeypatch)
    before = env_file.read_text(encoding="utf-8")
    r = client.post("/admin/wecom-config", json=body)
    assert r.status_code == 400 and word in r.json()["detail"]
    assert env_file.read_text(encoding="utf-8") == before


def test_disable_stops_channel_and_clears_env(client, env_file, monkeypatch):
    use_server(monkeypatch, FakeWS())
    client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": SECRET})
    wait_state(client, "connected")
    st = client.post("/admin/wecom-config", json={"disable": True}).json()
    assert st["state"] == "off" and not st["configured"]
    text = env_file.read_text(encoding="utf-8")
    assert "WECOM_BOT_ID=\n" in text and "WECOM_BOT_SECRET=\n" in text and SECRET not in text


def test_base64_secret_accepted(client, env_file, monkeypatch):
    use_server(monkeypatch, FakeWS())
    r = client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": "Ab+cd/ef0123456789=="})
    assert r.status_code == 200 and "WECOM_BOT_SECRET=Ab+cd/ef0123456789==" in env_file.read_text(encoding="utf-8")


def test_link_uses_lan_ip_when_h5_is_loopback(client, env_file, monkeypatch):
    from app import netinfo
    assert netinfo._private_v4("192.168.1.8") and netinfo._private_v4("172.20.10.2")
    assert not netinfo._private_v4("127.0.0.1") and not netinfo._private_v4("198.18.0.1")  # TUN 虚拟网卡
    assert not netinfo._private_v4("8.8.8.8") and not netinfo._private_v4("")
    assert client.get("/admin/wecom-config").json()["link_url"] == "http://127.0.0.1:5173"  # 没连局域网就原样
    monkeypatch.setattr(netinfo, "lan_ips", lambda: ["172.20.10.2"])
    assert client.get("/admin/wecom-config").json()["link_url"] == "http://172.20.10.2:5173"
    client.post("/admin/wecom-config", json={"bot_id": BOT, "secret": SECRET, "app_h5_url": "https://saydo.example.com"})
    assert client.get("/admin/wecom-config").json()["link_url"] == "https://saydo.example.com"  # 填了别的地址就原样用
