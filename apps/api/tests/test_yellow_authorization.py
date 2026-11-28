from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import secrets

import pytest

from app import clock
from app.auth import pay_password
from app.config import get_settings
from app.db import new_session
from app.models import AuthChallenge, LimitCounter, PendingAction

from .conftest import confirm, confirm_only, say
from .helpers import BALANCE, balance, events, install_demo_tools, ledger_ok, pass_face, propose_via_llm, sms_code, verify


def challenge(client, sentence="给我妈转100"):
    card = say(client, sentence)["cards"][0]
    assert card["level"] == "YELLOW"
    out = confirm_only(client, card).json()
    assert out["status"] == "awaiting_auth" and out["card"]["mode"] == "any"
    assert [f["factor"] for f in out["card"]["factors"]] == ["face", "pay_password"]
    return out["card"]


@pytest.fixture
def password(client, monkeypatch):
    value = f"{secrets.randbelow(10**6):06d}"
    monkeypatch.setenv("DEMO_PAY_PASSWORD_HASH", pay_password.make_verifier(1, value))
    get_settings.cache_clear()
    return value


def test_password_scoped_and_redacted(client, password):
    auth = challenge(client)
    assert balance(client) == BALANCE and "execution" not in events(client)
    assert not pay_password.available(2)
    assert verify(client, auth, "face", "未匹配")["status"] == "awaiting_auth"
    result = verify(client, auth, "pay_password", password)
    assert result["status"] == "succeeded" and balance(client) == "28,550.32"
    proof = result["card"]["authorization"]
    assert proof["source"] == "bank_app" and proof["version"] == 2
    assert proof["factors"] == ["pay_password"] and proof["result"] == "passed"
    assert proof["confirmed_at"] == clock.now().isoformat() == proof["verified_at"]
    assert events(client).count("action_confirmed") == 1 and events(client).count("auth_passed") == 1
    assert f'"{password}"' not in client.get("/admin/audit").text and f'"{password}"' not in json.dumps(result)
    with new_session() as db:
        action = db.get(PendingAction, auth["action_id"])
        assert action.display["authorization"].items() >= {"user_id": 1, "action_id": action.id,
                                                          "digest": action.digest}.items()
        assert db.get(AuthChallenge, auth["challenge_id"]).status == "passed"
    red = confirm_only(client, say(client, "给赵磊转100")["cards"][0]).json()["card"]
    url = f"/api/auth/challenges/{red['challenge_id']}/verify"
    assert client.post(url, json={"factor": "pay_password", "value": password}).status_code == 400
    invalid = client.post(url, json={"factor": "pay_password", "value": [password]})
    assert invalid.status_code == 422 and password not in invalid.text


def test_unconfigured_password_can_switch_to_face(client):
    auth = challenge(client)
    assert not auth["factors"][1]["available"] and "人脸" in auth["factors"][1]["unavailable_reason"]
    out = verify(client, auth, "pay_password", "未配置")
    assert out["status"] == "awaiting_auth" and "尚未配置" in out["message"]
    assert out["card"]["attempts_left"] == auth["attempts_left"]
    assert pass_face(client, auth)["card"]["authorization"]["factors"] == ["face"]


@pytest.mark.parametrize("stop", ["cancel", "expire", "scope_change"])
def test_inactive_challenge_does_not_settle(client, stop):
    auth = challenge(client)
    url = f"/api/auth/challenges/{auth['challenge_id']}/verify"
    if stop == "cancel":
        client.post(f"/api/actions/{auth['action_id']}/cancel").raise_for_status()
    elif stop == "expire":
        clock.travel(timedelta(seconds=get_settings().otp_window_s))
    else:
        with new_session() as db:
            action = db.get(PendingAction, auth["action_id"])
            action.args = {**action.args, "amount_fen": 10_001}
            db.commit()
    response = client.post(url, json={"factor": "face", "value": f"face-ok:{auth['digest']}"})
    if stop == "cancel":
        assert response.status_code == 409
    else:
        assert response.json()["status"] == {"expire": "expired", "scope_change": "invalidated"}[stop]
    assert balance(client) == BALANCE and not {"token_issued", "execution"} & set(events(client))


def test_lockout_across_methods_and_old_card_after_recovery(client, password):
    older = challenge(client)
    auth = challenge(client)
    assert verify(client, auth, "pay_password", "wrong")["status"] == "awaiting_auth"
    assert verify(client, auth, "face", "wrong")["status"] == "awaiting_auth"
    out = verify(client, auth, "pay_password", "wrong")
    assert out["status"] == "cancelled" and out["card"]["breaker"]["level"] == "freeze"
    trip_id = out["card"]["breaker"]["trip_id"]
    trip = client.post(f"/admin/breaker/trips/{trip_id}/release", json={"operator": "test"})
    assert trip.status_code == 200
    url = f"/api/auth/challenges/{older['challenge_id']}/verify"
    assert client.post(url, json={"factor": "pay_password", "value": password}).status_code == 409
    assert balance(client) == BALANCE
    with new_session() as db:
        assert db.get(PendingAction, older["action_id"]).reserved_fen == 0


def test_concurrent_alternative_factors_settle_once(client, password):
    auth = challenge(client)
    url = f"/api/auth/challenges/{auth['challenge_id']}/verify"
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(client.post, url, json={"factor": factor, "value": value})
                    for factor, value in (("face", f"face-ok:{auth['digest']}"), ("pay_password", password))]
    assert sorted(req.result().status_code for req in requests) == [200, 409]
    assert balance(client) == "28,550.32" and events(client).count("execution") == 1 and ledger_ok(client)


def test_account_failure_count_spans_yellow_tools(llm_client, monkeypatch, fake):
    monkeypatch.setenv("DEMO_PAY_PASSWORD_HASH", pay_password.make_verifier(1, "376105"))
    get_settings.cache_clear()
    install_demo_tools(monkeypatch)
    for name, attempts in (("demo.nickname", 3), ("demo.flaky_set", 2)):
        card = propose_via_llm(llm_client, fake, name)["cards"][0]
        auth = confirm_only(llm_client, card).json()["card"]
        for factor in ("face", "pay_password", "face")[:attempts]:
            out = verify(llm_client, auth, factor, "incorrect")
        assert out["card"]["breaker"]["level"] == ("freeze" if attempts == 3 else "handoff")
    assert "execution" not in events(llm_client)


def test_red_factor_count_revalidated_before_settlement(client):
    assert confirm(client, say(client, "给我妈转600")["cards"][0]).json()["status"] == "succeeded"
    card = say(client, "给我妹转500")["cards"][0]
    auth = confirm_only(client, card).json()["card"]
    assert card["level"] == "RED" and auth["mode"] == "any"
    with new_session() as db:
        db.get(LimitCounter, (1, clock.now().date())).used_fen += 400_000
        db.commit()
    after_face = pass_face(client, auth)
    assert after_face["status"] == "awaiting_auth" and after_face["card"]["mode"] == "all"
    assert verify(client, auth, "sms", sms_code(auth["challenge_id"]))["status"] == "succeeded"


def test_stop_loss_face_remains_available_while_password_locked(llm_client, monkeypatch, fake):
    value = f"{secrets.randbelow(10**6):06d}"
    monkeypatch.setenv("DEMO_PAY_PASSWORD_HASH", pay_password.make_verifier(1, value))
    get_settings.cache_clear()
    install_demo_tools(monkeypatch)
    def request_lock():
        card = propose_via_llm(llm_client, fake, "demo.card_lock")["cards"][0]
        return confirm_only(llm_client, card).json()["card"]

    auth = request_lock()
    for _ in range(3):
        out = verify(llm_client, auth, "pay_password", "wrong")
    assert out["card"]["breaker"]["level"] == "freeze"
    new = request_lock()
    blocked = verify(llm_client, new, "pay_password", value)
    assert blocked["status"] == "awaiting_auth" and "可改用人脸" in blocked["message"]
    assert pass_face(llm_client, new)["status"] == "succeeded"


def test_reservation_across_midnight(client):
    clock.travel(timedelta(hours=11, minutes=59))
    prior = clock.now().date()
    auth = challenge(client, "给我妈转600")
    clock.travel(timedelta(minutes=1))
    second = say(client, "给我妹转500")["cards"][0]
    assert second["today_after"] == "1,100.00" and second["level"] == "RED"
    client.post(f"/api/actions/{second['action_id']}/cancel").raise_for_status()
    assert pass_face(client, auth)["status"] == "succeeded"
    with new_session() as db:
        old, new = (db.get(LimitCounter, (1, day)) for day in (prior, clock.now().date()))
        assert (old.reserved_fen, old.used_fen, new.reserved_fen, new.used_fen) == (0, 0, 0, 60_000)
