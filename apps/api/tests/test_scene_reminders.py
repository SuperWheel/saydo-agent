"""A20：通过 H02/H10/H15 核对可忽略的个人提醒和原有银行计划。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import clock
from app.db import new_session
from app.models import Account, MerchantOrder, PendingAction, TaskPlan, Transaction, User, WishPot
from app.scenes.common import SceneOrder
from .conftest import confirm_only, enter, say
from .helpers import pass_auth
from .test_account_session import B, browser, sign_in


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def sync(client, sid=None):
    return ok(client.post("/api/plans/sync", json={"session_id": sid}))


def advance(client, **body):
    return ok(client.post("/dev/fast-forward", json=body))


def assert_no_plan_or_purchase():
    with new_session() as db:
        for model in (PendingAction, TaskPlan, WishPot, MerchantOrder, SceneOrder):
            assert db.scalar(select(func.count()).select_from(model)) == 0, model
        assert db.scalar(select(func.count(Transaction.id)).where(Transaction.channel == "agent")) == 0


def test_calendar_permission_and_birthday_once_across_sync_and_clock(client):
    today = clock.now().date()
    initial = ok(client.get("/api/mcp/connections"))
    version = next(i["version"] for i in initial["items"] if i["module"] == "calendar")
    path = "/api/mcp/connections/calendar"
    off = ok(client.put(path, json={"expected_version": version, "connected": False}))
    assert sync(client)["reminders"] == [] and advance(client)["reminders"] == []
    ok(client.put(path, json={"expected_version": off["item"]["version"], "connected": True}))
    params = {"purpose": "occasion", "from": str(today), "to": str(today + timedelta(days=30))}
    event, = ok(client.get("/api/scene/calendar/events", params=params))["items"]
    meeting = Barrier(2, timeout=10)

    def call(fn):
        meeting.wait()
        return fn(client)

    with ThreadPoolExecutor(max_workers=2) as pool:
        h10, h15 = [pool.submit(call, fn) for fn in (sync, advance)]
        first, second = h10.result(timeout=30), h15.result(timeout=30)
    birthday, = first["reminders"] + second["reminders"]
    assert birthday["type"] == "birthday_reminder" and birthday["event_key"] == event["event_ref"]
    assert (birthday["kind"], birthday["id"], birthday["at"]) == ("birthday", event["event_ref"], event["start_at"])
    assert birthday["text"]
    assert first["cards"] == [] and second["events"] == []
    assert sync(client, say(client, "你好")["session_id"])["reminders"] == []
    assert advance(client, days=1)["reminders"] == []
    assert_no_plan_or_purchase()


def test_upcoming_occasion_enters_thirty_day_window_once(client):
    # 既有账号每年的同一月日过生日。下一次生日在 31 天后。
    target = clock.now() + timedelta(days=31)
    previous_birthday = target.replace(year=target.year - 1)
    uid = ok(client.get("/api/me"))["user"]["id"]
    with new_session() as db:
        db.get(User, uid).created_at = previous_birthday - timedelta(days=14)
        db.commit()
    assert sync(client)["reminders"] == []
    result = advance(client, days=1)
    birthday, = [r for r in result["reminders"] if r["type"] == "birthday_reminder"]
    assert birthday["event"]["start_at"][:10] == target.date().isoformat()
    assert sync(client)["reminders"] == []
    assert_no_plan_or_purchase()


@pytest.mark.parametrize("first_scan", ["plan_sync", "fast_forward"])
def test_crossed_paydays_remind_once_for_each_posted_salary(client, first_scan):
    assert [r["type"] for r in sync(client)["reminders"]] == ["birthday_reminder"]
    start = clock.now()
    # 固定的 10 月 30 日种子，一次跨过 11 月及 12 月发薪日。
    if first_scan == "plan_sync":
        ok(client.post("/dev/time-travel", json={"days": 45}))
        result = sync(client)
        assert result["cards"] == []
    else:
        result = advance(client, days=45)
        assert result["events"] == []
    with new_session() as db:
        credited = db.execute(select(Transaction.txn_no, Transaction.created_at).where(
            Transaction.created_at >= start, Transaction.direction == "in", Transaction.category == "工资",
            Transaction.status == "succeeded").order_by(Transaction.created_at, Transaction.id)).all()
    assert len(credited) == 2
    salaries = [r for r in result["reminders"] if r["type"] == "salary_reminder"]
    assert [(r["id"], r["at"]) for r in salaries] == [
        (number, at.replace(tzinfo=clock.TZ).isoformat()) for number, at in credited]
    assert all(r["kind"] == "salary" and r["event_key"] == r["id"] and r["text"] for r in salaries)
    assert sync(client)["reminders"] == advance(client)["reminders"] == []
    assert_no_plan_or_purchase()

    intent = say(client, "工资到账，存500元进心愿罐，用途生活费")
    card, = intent["cards"]
    assert card["type"] == "confirm" and card["level"] == "RED"
    assert sync(client, intent["session_id"])["reminders"] == []
    with new_session() as db:
        assert db.scalar(select(WishPot.id)) is None
    auth = ok(confirm_only(client, card))
    assert auth["status"] == "awaiting_auth"
    with new_session() as db:
        assert db.scalar(select(WishPot.id)) is None
    assert pass_auth(client, auth["card"])["status"] == "succeeded"
    with new_session() as db:
        pot = db.scalars(select(WishPot)).one()
        assert pot.purpose == "生活费" and db.get(Account, pot.account_id).balance_fen == 50000


def test_birthday_reminder_requires_explicit_gift_plan(client):
    birthday, = sync(client)["reminders"]
    assert birthday["type"] == "birthday_reminder"
    from_reminder = say(client, birthday["chat_text"])
    assert "预算" in from_reminder["reply"]["text"] and "日期" not in from_reminder["reply"]["text"]
    # 已明确商品、预算和对象时，旧规划入口只追问未知日期。
    turn = say(client, "妈妈生日给她买双鞋，预算300元")
    reply = turn["reply"]["text"]
    assert "具体日期" in reply and "预算" not in reply
    assert_no_plan_or_purchase()
    date_text = birthday["event"]["start_at"][:10]
    year, month, day = map(int, date_text.split("-"))
    requested = say(client, f"{year}年{month}月{day}日", turn["session_id"])
    plan, = [c for c in requested["cards"] if c["type"] == "plan"]
    assert plan["status"] == "draft"
    assert sync(client, turn["session_id"])["reminders"] == []
    with new_session() as db:
        assert db.scalar(select(MerchantOrder.id)) is None and db.scalar(select(WishPot.id)) is None


def test_vague_birthday_asks_only_missing_details_then_drafts_the_requested_gift(client):
    start = say(client, "下个月我老婆生日，帮我准备一下")
    sid = start["session_id"]
    assert "具体日期" in start["reply"]["text"] and "预算" in start["reply"]["text"]
    dated = say(client, "13号", sid)
    assert "预算" in dated["reply"]["text"] and "日期" not in dated["reply"]["text"]
    budgeted = say(client, "我老婆生日，预算300元", sid)
    assert "什么礼物" in budgeted["reply"]["text"] and "预算" not in budgeted["reply"]["text"]
    assert_no_plan_or_purchase()
    draft, = [c for c in say(client, "帮我买双鞋", sid)["cards"] if c["type"] == "plan"]
    assert draft["status"] == "draft"
    with new_session() as db:
        plan = db.get(TaskPlan, draft["plan_id"])
        assert plan.event_date.isoformat() == "2026-11-13" and "预算300元" in plan.source_text
        assert "爱人" in plan.goal and [s["tool"] for s in plan.steps] == ["merchant.quote", "order.propose"]
        assert db.scalar(select(MerchantOrder.id)) is None and db.scalar(select(WishPot.id)) is None


def test_birthday_ignore_and_topic_change_do_not_create_a_plan(client):
    start = say(client, "我妈生日快到了")
    assert start["cards"][0]["type"] == "clarify" and "预算" in start["reply"]["text"]
    sid = start["session_id"]
    assert "先不准备" in say(client, "不用了", sid)["reply"]["text"]
    assert say(client, "下周五", sid)["cards"] == []
    known = say(client, "下周五我妈生日，帮我准备一下", sid)
    assert "预算" in known["reply"]["text"] and "日期" not in known["reply"]["text"]
    assert say(client, "我的余额", sid)["cards"][0]["type"] == "balance"
    assert say(client, "300元", sid)["cards"] == []
    assert_no_plan_or_purchase()


@pytest.mark.parametrize("mode,gift", [("client", "哦订束花"), ("llm_client", "哦订束花"), ("client", "鲜花")])
def test_birthday_clarifications_keep_date_budget_and_gift(request, fake, mode, gift):
    client = request.getfixturevalue(mode)
    model = fake()
    turn = say(client, "下个月我老婆生日，帮我准备一下")
    sid = turn["session_id"]
    for fields, answer in [(["date", "budget"], "13号"), (["budget"], "300元"), (["gift"], gift)]:
        card, = turn["cards"]
        assert card["type"] == "clarify" and card["scene"] == "birthday" and card["scene_data"] == {}
        assert [s["field"] for s in card["missing"]] == fields
        assert all(s["label"] and s["presets"] for s in card["missing"])
        assert_no_plan_or_purchase()
        turn = say(client, answer, sid)
    card, = turn["cards"]
    assert (card["type"], card["status"], card["event_date"]) == ("plan", "draft", "2026-11-13")
    purchase = card["steps"][1]["purchase"]
    assert (purchase["category"], purchase["for_whom"], purchase["budget_fen"]) == ("flower", "爱人", 30000)
    assert purchase["auto_pay"] is False and not model.calls
    with new_session() as db:
        assert db.scalar(select(MerchantOrder.id)) is None
        assert db.scalar(select(Transaction.id).where(Transaction.channel == "agent")) is None


def test_birthday_accepts_date_gift_and_budget_in_one_followup(client):
    sid = say(client, "下个月我老婆生日，帮我准备一下")["session_id"]
    card, = say(client, "下个月13号，买束花，300元内", sid)["cards"]
    assert card["type"] == "plan" and card["event_date"] == "2026-11-13"
    purchase = card["steps"][1]["purchase"]
    assert (purchase["category"], purchase["for_whom"], purchase["budget_fen"]) == ("flower", "爱人", 30000)


def test_invalid_session_does_not_consume_anyones_reminder(browser):
    sign_in(browser)
    enter(browser)
    other = TestClient(browser.app)
    try:
        sign_in(other, B)
        enter(other)
        sid = say(other, "你好")["session_id"]
        assert browser.post("/api/plans/sync", json={"session_id": sid}).status_code == 404
        assert sync(browser, "stale-session") == {"text": None, "cards": [], "reminders": []}
        a, = sync(browser)["reminders"]
        b, = sync(other, sid)["reminders"]
        assert a["type"] == b["type"] == "birthday_reminder" and a["event_key"] != b["event_key"]
        assert sync(browser)["reminders"] == sync(other, sid)["reminders"] == []
        assert_no_plan_or_purchase()
    finally:
        other.close()
