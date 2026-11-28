"""使用两个真实数据库用户检验业务接口的归属、拒绝审计和副作用。"""

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import audit, clock
from app.core_mock.seed import seed_user
from app.db import new_session
from app.models import (AABill, AAShare, Account, AuditLog, AuthChallenge, BreakerTrip, Card,
                        CardReveal, ChatMessage, ChatSession, Contact, DebitAgreement, ImHandoff,
                        MerchantOrder, PaymentMandate, PendingAction, ScheduledTransfer, TaskPlan,
                        Transaction, User, WealthHolding, WishPot)
from app.security import ownership
from app.tools import automation, transfer

PRIVATE = "乙方专属"
DIGEST = "b" * 64
KEYS = {
    "account": Account, "contact": Contact, "card": Card, "agreement": DebitAgreement,
    "holding": WealthHolding, "action": PendingAction, "challenge": AuthChallenge,
    "reveal": CardReveal, "trip": BreakerTrip, "session": ChatSession, "plan": TaskPlan,
    "pot": WishPot, "bill": AABill, "share": AAShare, "handoff": ImHandoff,
    "mandate": PaymentMandate, "order": MerchantOrder, "schedule": ScheduledTransfer, "txn": Transaction,
}


@pytest.fixture
def other(client):
    with new_session() as db:
        db.add(User(id=2, name=PRIVATE, phone_masked="乙方手机"))
        db.flush()
        seed_user(db, 2)

        def first(model):
            return db.scalar(select(model).where(model.user_id == 2).order_by(model.id))

        account, contact, card = first(Account), first(Contact), first(Card)
        account.name, account.balance_fen = PRIVATE, 987654321
        card.name, card.card_no = PRIVATE, "6230000000009437"
        contact.name = PRIVATE
        at = clock.now()
        tomorrow = at + timedelta(days=1)
        pot_account = Account(user_id=2, kind="pot", name=PRIVATE, card_tail="", balance_fen=562345)
        db.add(pot_account)
        db.flush()
        session = ChatSession(id="S-ownership", user_id=2)
        action = PendingAction(id="A-ownership", user_id=2, session_id=session.id, trace_id="other-trace",
                               tool="transfer.create", args={}, display={"summary": PRIVATE}, nonce="nonce",
                               digest=DIGEST, level="RED", expires_at=tomorrow)
        bill = AABill(id="AA-ownership", user_id=2, title=PRIVATE, total_fen=562345, remainder_rule="front")
        db.add_all([session, action, bill])
        db.flush()
        share = AAShare(bill_id=bill.id, seq=1, name=PRIVATE, amount_fen=bill.total_fen)
        challenge = AuthChallenge(id="C-ownership", action_id=action.id, factors_required=["face"], otp_issued_at=at)
        reveal = CardReveal(id="R-ownership", user_id=2, card_id=card.id, digest=DIGEST, expires_at=tomorrow)
        trip = BreakerTrip(id="B-ownership", user_id=2, trigger="auth_failed", tools=["*"],
                           level="freeze", reason=PRIVATE)
        plan = TaskPlan(id="TP-ownership", user_id=2, session_id=session.id, goal=PRIVATE,
                        source_text=PRIVATE, source="rule")
        pot = WishPot(id="P-ownership", user_id=2, account_id=pot_account.id, purpose=PRIVATE)
        handoff = ImHandoff(code="handoff-乙", user_id=2, text=PRIVATE)
        mandate = PaymentMandate(user_id=2, card_id=card.id, single_max_fen=562345, daily_max_fen=562345)
        order = MerchantOrder(id="O-ownership", user_id=2, item=PRIVATE, amount_fen=562345,
                              delivery="当天", shop_id="shop", sku="sku", idempotency_key="other-order-key")
        schedule = ScheduledTransfer(id="ST-ownership", user_id=2, contact_id=contact.id, session_id=session.id,
                                     account_no=contact.account_no, amount_fen=562345, recurrence="once",
                                     level="RED", next_run_at=tomorrow)
        txn = Transaction(txn_no="T-ownership", account_id=account.id, amount_fen=562345, direction="out",
                          counterparty=PRIVATE, merchant=PRIVATE, category="购物", created_at=at)
        db.add_all([share, challenge, reveal, trip, plan, pot, handoff, mandate, order, schedule, txn])
        db.flush()
        ids = dict(account=account.id, contact=contact.id, card=card.id, agreement=first(DebitAgreement).id,
                   holding=first(WealthHolding).id, product=first(WealthHolding).product_code,
                   action=action.id, challenge=challenge.id, reveal=reveal.id, trip=trip.id,
                   session=session.id, plan=plan.id, pot=pot.id, bill=bill.id, share=share.id, handoff=handoff.code,
                   mandate=mandate.id, order=order.id, schedule=schedule.id, txn=txn.id)
        db.commit()
    return ids


def snapshot(ids):
    """独立连接回读对方记录、流水数量和对话消息。"""
    with new_session() as db:
        rows = {}
        for key, model in KEYS.items():
            row = db.get(model, ids[key])
            rows[key] = tuple(getattr(row, col.key) for col in model.__table__.columns) if row else None
        rows["balances"] = db.execute(select(Account.id, Account.balance_fen).where(Account.user_id == 2)
                                      .order_by(Account.id)).all()
        rows["txns"] = db.scalar(select(func.count(Transaction.id)).join(Account).where(Account.user_id == 2))
        rows["messages"] = db.scalar(select(func.count(ChatMessage.id)).where(ChatMessage.session_id == ids["session"]))
        return rows


def denied_count():
    with new_session() as db:
        return db.scalar(select(func.count(AuditLog.id)).where(AuditLog.event_type == "access_denied"))


def assert_private_absent(response):
    for marker in (PRIVATE, "乙方手机", "9437", "987654321", "5,623.45", DIGEST):
        assert marker not in response.text


def assert_denied(response, ids, key, before, count, *, status=(403, 404), exact=True):
    """exact=False：对话入口把别人的编号换成不存在的编号后，下游可能再为这个不存在的编号记一条拒绝。"""
    assert response.status_code in status
    assert_private_absent(response)
    assert snapshot(ids) == before
    assert denied_count() == count + 1 if exact else denied_count() >= count + 1
    expected = {"user_id": 1, "resource_type": KEYS[key].__tablename__, "resource_id": ids[key]}
    with new_session() as db:
        events = db.scalars(select(AuditLog).where(AuditLog.event_type == "access_denied")
                            .order_by(AuditLog.id.desc()).limit(denied_count() - count)).all()
        event = next(e for e in events if e.payload == expected)
        assert event.session_id is None and event.trace_id != "other-trace"
        assert audit.verify(db)["ok"]


@pytest.mark.parametrize("method,path,key,body", [
    ("POST", "/api/actions/{action}/confirm", "action", {"digest": DIGEST}),
    ("POST", "/api/actions/{action}/cancel", "action", None),
    ("POST", "/api/auth/challenges/{challenge}/verify", "challenge", {"factor": "face", "value": "face-ok:" + DIGEST}),
    ("GET", "/api/cards/{card}", "card", None),
    ("POST", "/api/cards/{card}/reveal", "card", None),
    ("POST", "/api/cards/reveals/{reveal}/verify", "reveal", {"factor": "face", "value": "face-ok:" + DIGEST}),
    ("GET", "/api/pots/{pot}/txns", "pot", None),
    ("GET", "/api/handoff/{handoff}", "handoff", None),
    ("GET", "/api/breaker/trips/{trip}/support", "trip", None),
    ("POST", "/api/breaker/trips/{trip}/support", "trip", {"self_operated": True}),
    ("POST", "/dev/aa/shares/{share}/pay", "share", None),
    ("POST", "/api/plans/sync", "session", {"session_id": "{session}"}),
])
def test_foreign_request(client, other, method, path, key, body):
    before, count = snapshot(other), denied_count()
    if body and "session_id" in body:
        body = {**body, "session_id": other["session"]}
    response = client.request(method, path.format(**other), json=body)
    assert_denied(response, other, key, before, count)


SELECTIONS = [
    ("card_unbind", "card_id", "card"), ("contact_delete", "contact_id", "contact"),
    ("pot_detail", "pot_id", "pot"), ("mandate_change", "mandate_id", "mandate"),
    ("subscription", "agreement_id", "agreement"), ("wealth_redeem", "holding_id", "holding"),
    ("plan", "plan_id", "plan"), ("aa", "bill_id", "bill"), ("aa", "share_id", "share"),
    ("pot_manage", "to_account_id", "account"), ("order_edit", "action_id", "action"),
    ("schedule", "schedule_id", "schedule"), ("order_edit", "order_id", "order"),
    ("bill", "txn_id", "txn"),
]


# 对话入口不报 HTTP 错误：别人的会话改用新会话，选择里有别人的记录回失效提示卡；两种情况都记拒绝审计
def test_foreign_chat_session_starts_new_session(client, other):
    before, count = snapshot(other), denied_count()
    response = client.post("/api/chat", json={"session_id": other["session"], "text": "查询余额"})
    assert_denied(response, other, "session", before, count, status=(200,))
    assert response.json()["session_id"] != other["session"]


def _shape(response):
    """去掉每次都不同的字段（trace_id、会话编号、耗时），剩下的就是用户能看到的内容。"""
    body = response.json()
    assert body["trace_id"]
    return {**body, "trace_id": None, "session_id": None, "reply": {**body["reply"], "elapsed_ms": None}}


@pytest.mark.parametrize("kind,field,key", SELECTIONS)
def test_foreign_chat_selection(client, other, kind, field, key):
    before, count = snapshot(other), denied_count()
    response = client.post("/api/chat", json={"selection": {"type": kind, field: other[key], "op": "cancel"}})
    assert_denied(response, other, key, before, count, status=(200,), exact=False)
    # 和猜一个不存在的编号得到的响应完全一样，看不出别人的记录是否存在
    missing = 987_654_320 if isinstance(other[key], int) else "X-not-exist"
    guess = client.post("/api/chat", json={"selection": {"type": kind, field: missing, "op": "cancel"}})
    assert guess.status_code == 200 and _shape(response) == _shape(guess)


def test_stale_selection_after_reset_is_not_denied(client):
    """不存在的编号（重置演示数据后旧卡片上的编号）不算越权，不记拒绝审计，照常回失效提示。"""
    count = denied_count()
    response = client.post("/api/chat", json={"session_id": "S-gone", "selection": {"type": "card_unbind", "card_id": 99999}})
    assert response.status_code == 200 and response.json()["session_id"] != "S-gone"
    assert denied_count() == count


@pytest.mark.parametrize("field,key", [(field, key) for _, field, key in SELECTIONS]
                         + [("session_id", "session"), ("from_card_id", "card")])
def test_chat_preflight_commits_only_denial(other, field, key):
    count = denied_count()
    with new_session() as db:
        if field == "session_id":
            result = ownership.foreign_chat_refs(db, 1, other[key], None)
        else:
            result = ownership.foreign_chat_refs(db, 1, None, {field: other[key]})
    if field == "session_id":
        assert result == (True, None)
    else:
        assert result[0] is False and result[1][field] in (0, "-")
    assert denied_count() == count + 1


@pytest.mark.parametrize("path", ["/api/accounts", "/api/wealth/products/{product}",
                                 "/api/bill/txns?start=2026-10-30T12:00:00&end=2026-10-30T12:00:01"])
def test_reads_only_current_user(client, other, path):
    before = snapshot(other)
    if path.startswith("/api/bill"):
        with new_session() as db:
            owner_account = db.scalar(select(Account.id).where(Account.user_id == 1, Account.kind == "debit"))
            db.add(Transaction(txn_no="T-own", account_id=owner_account, amount_fen=111, direction="out",
                               counterparty="本人商户", merchant="本人商户", mcc="5411", created_at=clock.now()))
            db.commit()
    response = client.get(path.format(**other))
    assert response.status_code == 200
    assert_private_absent(response)
    if path.startswith("/api/bill"):
        assert response.json()["count"] == 1
        assert response.json()["items"][0]["amount"] == "-1.11"
    assert snapshot(other) == before


def test_fast_forward_runs_only_current_users_due_tasks(client, other):
    due = clock.now() + timedelta(days=1)
    step = {"id": "s1", "tool": "account.balance", "args": {}, "depends_on": [], "at": "due",
            "title": "查询账户余额", "kind": "read", "status": "pending"}
    with new_session() as db:
        contact = db.scalar(select(Contact).where(Contact.user_id == 1, Contact.relation == "母亲"))
        db.add(ChatSession(id="S-scheduler", user_id=1))
        pot_account = Account(user_id=1, kind="pot", name="甲方心愿罐", card_tail="", balance_fen=1200)
        db.add(pot_account)
        db.flush()
        db.add_all([
            ScheduledTransfer(id="ST-scheduler", user_id=1, session_id="S-scheduler", contact_id=contact.id,
                              account_no=contact.account_no, amount_fen=100, recurrence="once", level="YELLOW",
                              next_run_at=due),
            WishPot(id="P-scheduler", user_id=1, account_id=pot_account.id, purpose="甲方心愿罐", until=due.date()),
            TaskPlan(id="TP-scheduler", user_id=1, session_id="S-scheduler", goal="甲方查余额", source_text="查余额",
                     source="rule", due_at=due, steps=[step], status="waiting"),
        ])
        other_plan = db.get(TaskPlan, other["plan"])
        other_plan.due_at, other_plan.steps, other_plan.status = due, [step], "waiting"
        db.get(WishPot, other["pot"]).until = due.date()
        db.get(BreakerTrip, other["trip"]).released_at = clock.now()
        db.commit()

    response = client.post("/dev/fast-forward", json={"days": 3})
    assert response.status_code == 200
    events = response.json()["events"]
    assert len(events) == 3
    assert all(event["session_id"] in ("S-scheduler", None) for event in events)
    assert any(card.get("plan_id") == "TP-scheduler" for event in events for card in event["cards"])
    assert any("甲方心愿罐" in event["text"] for event in events)
    assert any("定时转账已按授权执行" in event["text"] for event in events)
    for marker in (PRIVATE, other["schedule"], other["pot"], other["plan"], other["session"]):
        assert marker not in response.text
    with new_session() as db:
        st = db.get(ScheduledTransfer, "ST-scheduler")
        assert st.status == "completed" and st.runs[0]["status"] == "succeeded"
        assert db.get(WishPot, "P-scheduler").status == "released"
        assert db.get(TaskPlan, "TP-scheduler").status == "done"
        st = db.get(ScheduledTransfer, other["schedule"])
        assert st.status == "active" and st.next_run_at == due and st.runs == []
        pot = db.get(WishPot, other["pot"])
        assert pot.status == "active" and pot.released_at is None
        other_plan = db.get(TaskPlan, other["plan"])
        assert other_plan.status == "waiting" and other_plan.steps == [step]
        assert db.scalar(select(func.count(ChatMessage.id)).where(ChatMessage.session_id == other["session"])) == 0


@pytest.mark.parametrize("resource", ["order", "txn"])
def test_foreign_replay_cannot_return_a_receipt(other, resource):
    before = snapshot(other)
    with new_session() as db:
        if resource == "txn":
            row = db.get(Transaction, other["txn"])
            row.idempotency_key = "other-txn-key"
            db.commit()
            before = snapshot(other)
        with pytest.raises(ownership.OwnershipError):
            if resource == "order":
                automation.order_pay(db, {}, user_id=1, idempotency_key="other-order-key")
            else:
                account = db.scalar(select(Account).where(Account.user_id == 1, Account.kind == "debit"))
                transfer.transfer_create(db, {"from_account_id": account.id}, user_id=1,
                                         idempotency_key="other-txn-key")
    assert snapshot(other) == before


def test_refund_checks_destination_before_posting(other):
    before = snapshot(other)
    with new_session() as db:
        db.add(MerchantOrder(id="O-own", user_id=1, shop_id="shop", sku="item", item="商品",
                             amount_fen=12345, delivery="当天"))
        db.commit()
        with pytest.raises(ownership.OwnershipError):
            automation.order_cancel(db, {"order_id": "O-own", "to_account_id": other["account"]},
                                    user_id=1, idempotency_key="refund-own")
        assert db.get(MerchantOrder, "O-own").status == "paid"
    assert snapshot(other) == before


def test_plan_sync_cannot_read_foreign_step_result(client, other):
    with new_session() as db:
        session = ChatSession(id="S-own", user_id=1)
        db.add(session)
        action = db.get(PendingAction, other["action"])
        action.status, action.result = "succeeded", {"item": PRIVATE}
        db.add(TaskPlan(id="TP-own", user_id=1, session_id=session.id, goal="购物", source_text="购物", source="rule",
                        steps=[{"id": "s1", "status": "awaiting", "tool": "order.propose", "action_id": action.id}]))
        db.commit()
    before = snapshot(other)
    count = denied_count()
    response = client.post("/api/plans/sync", json={"session_id": "S-own"})
    assert response.status_code == 200 and response.json()["cards"] == []
    assert denied_count() == count + 1
    assert_private_absent(response)
    assert snapshot(other) == before
    with new_session() as db:
        assert db.get(TaskPlan, "TP-own").steps[0]["status"] == "awaiting"


@pytest.mark.parametrize("field", ["user_id", "session_id", "tool", "plan_id"])
def test_plan_signing_only_displays_and_reuses_its_own_action(client, other, monkeypatch, field):
    from app.agent import plan_signing
    from app.tools import ToolContext
    from .test_plan_signing import draft

    sid, card = draft(client, monkeypatch)
    with new_session() as db:
        plan = db.get(TaskPlan, card["plan_id"])
        old = db.get(PendingAction, card["sign_action"]["action_id"])
        if field == "plan_id":
            old.args = {**old.args, "plan_id": other["plan"]}
        else:
            setattr(old, field, {"user_id": 2, "session_id": other["session"], "tool": "transfer.create"}[field])
        db.flush()
        assert plan_signing.pending_card(plan) is None
        ctx = ToolContext(db, plan.user_id, db.get(ChatSession, sid), "plan-sign-scope", [])
        replacement = plan_signing.ensure(ctx, plan)
        assert replacement["action_id"] != old.id
        assert old.status == "pending"


@pytest.mark.parametrize("method", ["confirm", "verify"])
def test_saved_action_cannot_use_foreign_account(client, other, method):
    with new_session() as db:
        own = PendingAction(id="A-own", user_id=1, trace_id="own-trace", tool="transfer.create",
                            args={"from_account_id": other["account"]}, display={"summary": PRIVATE},
                            nonce="own", digest=DIGEST, level="RED",
                            status="pending" if method == "confirm" else "awaiting_auth",
                            expires_at=clock.now() + timedelta(minutes=10))
        db.add(own)
        db.flush()
        db.add(AuthChallenge(id="C-own", action_id=own.id, factors_required=["face"],
                             otp_issued_at=clock.now()))
        db.commit()
    before, count = snapshot(other), denied_count()
    if method == "confirm":
        response = client.post("/api/actions/A-own/confirm", json={"digest": DIGEST})
    else:
        response = client.post("/api/auth/challenges/C-own/verify", json={"factor": "face", "value": "face-ok:" + DIGEST})
    assert_denied(response, other, "account", before, count)
    with new_session() as db:
        assert db.get(AuthChallenge, "C-own").attempts == 0
        assert db.get(PendingAction, "A-own").token_jti is None


@pytest.mark.parametrize("body", [{"text": "我的支付授权"}, {"selection": {"type": "mandate_offer", "action": "open"}}])
def test_mandate_view_rejects_foreign_linked_card(client, other, body):
    with new_session() as db:
        row = PaymentMandate(user_id=1, card_id=other["card"], single_max_fen=1000, daily_max_fen=2000)
        db.add(row)
        db.commit()
        mandate_id = row.id
    before, count = snapshot(other), denied_count()
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200
    assert response.json()["cards"][0]["type"] == "notice"
    assert_private_absent(response)
    assert denied_count() == count + 1
    assert snapshot(other) == before
    with new_session() as db:
        last = db.scalar(select(AuditLog).where(AuditLog.event_type == "access_denied").order_by(AuditLog.id.desc()))
        assert last.payload == {"resource_type": "payment_mandates", "resource_id": mandate_id, "user_id": 1}


def test_plan_sync_with_stale_session_returns_empty(client):
    """重置演示数据后前端还拿着旧会话编号：按没有计划处理，不算越权。"""
    count = denied_count()
    response = client.post("/api/plans/sync", json={"session_id": "S-gone"})
    assert response.status_code == 200 and response.json() == {"text": None, "cards": [], "reminders": []}
    assert denied_count() == count
