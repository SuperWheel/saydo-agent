"""验证各用户的演示种子、重置事务和跨日补账。"""

from datetime import timedelta
from time import perf_counter

from sqlalchemy import delete, func, select

from app import clock, models
from app.audit import record
from app.core_mock.ledger import is_balanced, ledger_balance
from app.core_mock.seed import (CALENDAR_FLAG, TARGET_BALANCE_FEN, calendar_flag, catch_up, reset_user, seed,
                                seed_global, seed_user)
from app.core_mock.wealth import ORIGINAL_PRODUCTS, PRODUCTS
from app.db import new_session
from app.flags import get_flag, set_flag


def _add_user(db):
    user = models.User(name="用户 1234", phone_masked="138****1234")
    db.add(user)
    db.flush()
    seed_user(db, user.id)
    return user.id


def _account(db, user_id):
    return db.scalars(select(models.Account).where(models.Account.user_id == user_id)).one()


def _transactions(db, user_id):
    t = models.Transaction
    return db.execute(select(t.created_at, t.direction, t.amount_fen, t.category, t.counterparty, t.memo)
                      .where(t.account_id == _account(db, user_id).id).order_by(t.id)).all()


def _snapshot(db, user_id):
    def fields(model, *columns):
        return db.execute(select(*columns).where(model.user_id == user_id).order_by(columns[0])).all()

    c, h, a = models.Contact, models.WealthHolding, models.DebitAgreement
    r, p = models.RiskProfile, models.PaymentConsent
    cards = db.scalars(select(models.Card).where(models.Card.user_id == user_id).order_by(models.Card.kind))
    return {
        "余额": _account(db, user_id).balance_fen,
        "流水": _transactions(db, user_id),
        "联系人": fields(c, c.account_no, c.name, c.aliases, c.bank, c.relation, c.phone, c.first_transfer_at),
        "卡片": [(card.kind, card.tail, card.limits, card.credit_limit_fen, card.available_fen, card.status)
                 for card in cards],
        "持仓": fields(h, h.product_code, h.principal_fen, h.units_c, h.purchased_at, h.matures_on, h.status),
        "代扣协议": fields(a, a.agreement_no, a.kind, a.merchant, a.signed_at, a.status),
        "测评": fields(r, r.version, r.level, r.score, r.answers, r.assessed_at, r.expires_at),
        "支付协议": fields(p, p.agreement_version, p.agreement_signed_at),
    }


def _assert_ledger(db):
    assert is_balanced(db)
    for account in db.scalars(select(models.Account)):
        assert ledger_balance(db, account.id) == account.balance_fen


def test_seed_user_matches_demo_and_balances_ledger(client):
    with new_session() as db:
        start = perf_counter()
        user_id = _add_user(db)
        db.commit()
        assert perf_counter() - start < 5

    with new_session() as db:
        original = _snapshot(db, 1)
        assert original["余额"] == TARGET_BALANCE_FEN
        assert _snapshot(db, user_id) == original
        card_nos = db.scalars(select(models.Card.card_no).order_by(models.Card.id)).all()
        assert card_nos[:2] == ["6230581000006688", "6259651000003721"]
        assert len(set(card_nos)) == 4
        t = models.Transaction
        assert db.scalar(select(func.count(t.id))) == db.scalar(select(func.count(t.txn_no.distinct())))
        _assert_ledger(db)


def test_startup_backfills_legacy_catalog_without_resetting_existing_rows(client):
    old_codes = [p.code for p in ORIGINAL_PRODUCTS]
    with new_session() as db:
        db.execute(delete(models.WealthProduct).where(models.WealthProduct.code.not_in(old_codes)))
        original = db.get(models.WealthProduct, "WM03")
        original.status = "closed"
        inception = original.inception_on
        db.commit()
        clock.travel(timedelta(days=3))
        seed(db)
    with new_session() as db:
        original = db.get(models.WealthProduct, "WM03")
        assert (original.status, original.inception_on) == ("closed", inception)
        assert db.scalar(select(func.count(models.WealthProduct.code))) == len(PRODUCTS)
        assert _account(db, 1).balance_fen == TARGET_BALANCE_FEN


def test_three_more_users_share_only_global_products(client):
    with new_session() as db:
        products = db.execute(select(models.WealthProduct.code, models.WealthProduct.inception_on)
                              .order_by(models.WealthProduct.code)).all()
        for expected_id in (2, 3, 4):
            assert _add_user(db) == expected_id
            db.commit()
        clock.travel(timedelta(days=3))
        seed_global(db)
        assert {code for code, _ in products} == {p.code for p in PRODUCTS}
        assert db.execute(select(models.WealthProduct.code, models.WealthProduct.inception_on)
                          .order_by(models.WealthProduct.code)).all() == products
        assert db.scalar(select(func.count(models.Card.card_no.distinct()))) == 8
        _assert_ledger(db)


def test_reset_user_restores_only_own_data(client):
    with new_session() as db:
        uid = _add_user(db)
        expected = _snapshot(db, uid)
        db.add(models.ChatSession(id="test-session", user_id=uid))
        db.flush()
        db.add(models.ChatMessage(session_id="test-session", role="user", content="查余额"))
        binding = models.ImBinding(channel="wecom", external_id="test-binding", session_id="test-session", user_id=uid)
        db.add(binding)
        db.add(models.ImHandoff(code="test-handoff", user_id=uid, text="查余额"))
        card = db.scalar(select(models.Card).where(models.Card.user_id == uid))
        card.status = "locked"
        db.add(models.CardReveal(id="test-reveal", user_id=uid, card_id=card.id, digest="draft", expires_at=clock.now()))
        db.add(models.PaymentMandate(user_id=uid, card_id=card.id, single_max_fen=100, daily_max_fen=500))
        _account(db, uid).balance_fen = 17
        set_flag(db, "kill_switch", {"enabled": True})
        record(db, "test-reset", "test", {"user_id": uid}, "test-session")
        db.commit()
        binding_id = binding.id
        audit = db.execute(select(models.AuditLog.id, models.AuditLog.hash).order_by(models.AuditLog.id)).all()
        assert audit
        flags = db.execute(select(models.SystemFlag.key, models.SystemFlag.value)
                           .where(models.SystemFlag.key != calendar_flag(uid)).order_by(models.SystemFlag.key)).all()

        reset_user(db, uid)
        db.rollback()
        assert _account(db, uid).balance_fen == 17
        assert db.get(models.ImBinding, binding_id).session_id == "test-session"
        assert db.get(models.CardReveal, "test-reveal")
        reset_user(db, uid)
        db.commit()

    with new_session() as db:
        assert _snapshot(db, uid) == expected == _snapshot(db, 1)
        assert db.get(models.User, uid).phone_masked == "138****1234"
        binding = db.get(models.ImBinding, binding_id)
        assert (binding.channel, binding.external_id, binding.user_id, binding.session_id) == ("wecom", "test-binding", uid, None)
        assert db.get(models.ChatSession, "test-session") is None
        assert db.get(models.ImHandoff, "test-handoff") is None
        assert db.get(models.CardReveal, "test-reveal") is None
        assert db.scalar(select(func.count()).select_from(models.PaymentMandate)) == 0
        assert db.execute(select(models.AuditLog.id, models.AuditLog.hash).order_by(models.AuditLog.id)).all() == audit
        assert db.execute(select(models.SystemFlag.key, models.SystemFlag.value)
                          .where(models.SystemFlag.key != calendar_flag(uid)).order_by(models.SystemFlag.key)).all() == flags
        _assert_ledger(db)


def test_seed_user_rolls_back_with_new_user(client):
    with new_session() as db:
        uid = _add_user(db)
        db.rollback()
    with new_session() as db:
        assert db.get(models.User, uid) is None
        assert not get_flag(db, calendar_flag(uid))
        assert db.scalar(select(func.count(models.Account.id))) == 1
        _assert_ledger(db)


def test_calendar_catches_up_each_user_from_own_seed_day(client):
    with new_session() as db:
        uid = _add_user(db)
        initial = len(_transactions(db, uid))
        db.commit()
        clock.travel(timedelta(days=3))
        later = _add_user(db)
        late_seed = _transactions(db, later)
        db.commit()
        added = catch_up(db)
        delta = _transactions(db, uid)[initial:]
        assert delta and added == 2 * len(delta)
        assert delta == _transactions(db, 1)[initial:]
        assert _account(db, uid).balance_fen == _account(db, 1).balance_fen
        assert _transactions(db, later) == late_seed
        assert _account(db, later).balance_fen == TARGET_BALANCE_FEN
        day = clock.now().date().isoformat()
        assert get_flag(db, calendar_flag(later)) == {"seeded": day, "date": day}
        assert get_flag(db, CALENDAR_FLAG)["date"] == day
        assert catch_up(db) == 0
        _assert_ledger(db)


def test_stopping_subscription_only_changes_future_debits_for_its_owner(client):
    with new_session() as db:
        other = _add_user(db)
        stopped_at = clock.now()
        merchant = "爱奇艺VIP会员"
        agreement = db.scalars(select(models.DebitAgreement).where(
            models.DebitAgreement.user_id == 1, models.DebitAgreement.merchant == merchant)).one()
        agreement.status = "stopped"
        agreement.stopped_at = stopped_at
        db.commit()

        clock.travel(timedelta(days=32))
        catch_up(db)
        charges = select(models.Transaction.account_id).where(
            models.Transaction.merchant == merchant, models.Transaction.channel == "auto",
            models.Transaction.created_at >= stopped_at)
        assert set(db.scalars(charges)) == {_account(db, other).id}
        assert catch_up(db) == 0
        _assert_ledger(db)
