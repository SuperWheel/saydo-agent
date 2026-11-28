"""开发接口的演示模式与运营后台口令校验。"""

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import clock
from app.config import get_settings
from app.db import new_session
from app.models import Account, Transaction

PASSWORD = "demo-test-password"
PASSWORD_HEADER = "X-Admin-Password"
ACCOUNT = select(Account).where(Account.user_id == 1, Account.kind == "debit")
DEV_REQUESTS = [
    pytest.param("/dev/seed", None, id="seed"),
    pytest.param("/dev/fast-forward", {"days": 3}, id="fast-forward"),
    pytest.param("/dev/time-travel", {"days": 3}, id="time-travel"),
    pytest.param("/dev/payment-agreement/reset", None, id="payment-agreement-reset"),
    pytest.param("/dev/aa/shares/1/pay", None, id="aa-share-pay"),
]


@pytest.fixture(autouse=True)
def demo_defaults(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.delenv("DEMO_DATE", raising=False)


def _demo_state():
    with new_session() as db:
        account = db.scalars(ACCOUNT).one()
        transaction_count = db.scalar(select(func.count()).select_from(Transaction))
        return account.name, transaction_count, clock.now()


@pytest.fixture
def changed_demo_state(client):
    seeded = _demo_state()
    with new_session() as db:
        db.scalars(ACCOUNT).one().name = "用例修改后的账户名"
        db.commit()
    # 在同一天推进时钟，方便发现意外重置，同时避免请求前补写跨日流水。
    clock.travel(timedelta(hours=1))
    return seeded


@pytest.mark.parametrize("path, body", DEV_REQUESTS)
@pytest.mark.parametrize("headers", [{}, {PASSWORD_HEADER: "wrong"}], ids=["missing", "wrong"])
def test_dev_requires_password(client, monkeypatch, changed_demo_state, path, body, headers):
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    get_settings.cache_clear()
    before = _demo_state()

    response = client.post(path, json=body, headers=headers)

    assert response.status_code == 401, response.text
    assert response.json() == {"detail": "需要运营后台口令"}
    assert _demo_state() == before


@pytest.mark.parametrize("with_password", [True, False], ids=["correct-password", "no-password-configured"])
def test_seed_restores_demo_state(client, monkeypatch, changed_demo_state, with_password):
    headers = {}
    if with_password:
        monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
        get_settings.cache_clear()
        headers[PASSWORD_HEADER] = PASSWORD

    response = client.post("/dev/seed", headers=headers)

    assert response.status_code == 200, response.text
    assert _demo_state() == changed_demo_state


@pytest.mark.parametrize("with_password", [True, False], ids=["correct-password", "no-password-configured"])
def test_fast_forward_advances_demo_state(client, monkeypatch, with_password):
    headers = {}
    if with_password:
        monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
        get_settings.cache_clear()
        headers[PASSWORD_HEADER] = PASSWORD
    _, transaction_count, before = _demo_state()

    response = client.post("/dev/fast-forward", json={"days": 3}, headers=headers)

    assert response.status_code == 200, response.text
    _, new_transaction_count, now = _demo_state()
    assert now == before + timedelta(days=3)
    assert new_transaction_count > transaction_count


@pytest.mark.parametrize("path, body", DEV_REQUESTS)
@pytest.mark.parametrize("headers", [{}, {PASSWORD_HEADER: PASSWORD}], ids=["missing", "correct"])
def test_dev_returns_404_outside_demo_mode(client, monkeypatch, changed_demo_state, path, body, headers):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    get_settings.cache_clear()
    before = _demo_state()

    response = client.post(path, json=body, headers=headers)

    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Not Found"}
    assert _demo_state() == before
