"""REQ-0016：持仓卡的数据、交易追问和模拟双因子验证。"""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.clock import now
from app.db import new_session
from app.models import Account, ChatSession, PendingAction, User, WealthHolding, WealthProduct
from app.tools.wealth import HIDDEN

from .conftest import confirm, say
from .helpers import factors, ledger_ok, sms_code, verify
from .test_wealth import holding_of, only, set_profile


def lot(db, code, *, user_id=1, matures_on=None):
    holding = WealthHolding(user_id=user_id, product_code=code, principal_fen=600_000,
                            units_c=600_000, purchased_at=now() - timedelta(days=10), matures_on=matures_on)
    db.add(holding)
    db.flush()
    return holding


def portfolio():
    with new_session() as db:
        debit = db.scalars(select(Account.balance_fen).where(Account.user_id == 1, Account.kind == "debit")).one()
        lots = db.execute(select(WealthHolding.id, WealthHolding.product_code, WealthHolding.principal_fen,
                                 WealthHolding.units_c, WealthHolding.status).where(WealthHolding.user_id == 1)
                          .order_by(WealthHolding.id)).all()
    return debit, lots


def test_holdings_card_totals_status_and_owner(client):
    with new_session() as db:
        lot(db, "WM016", matures_on=now().date())
        other = User(name="乙", phone_masked="139****0002")
        db.add(other)
        db.flush()
        lot(db, "WM02", user_id=other.id)
        db.get(WealthProduct, "WM06").status = "closed"
        due = db.scalars(select(WealthHolding.matures_on).where(WealthHolding.product_code == "WM04")).one()
        db.commit()
    card = only(say(client, "我的理财"))
    assert card["type"] == "wealth_holdings" and len(card["items"]) == 4
    items = {row["code"]: row for row in card["items"]}
    assert items.keys() == {"WM01", "WM04", "WM06", "WM016"}
    for total, field in [("total_value", "value"), ("total_principal", "principal"),
                         ("total_income", "income"), ("month_income", "month_income")]:
        assert Decimal(card[total].replace(",", "")) == sum(Decimal(row[field].replace(",", "")) for row in items.values())
    for code, row in items.items():
        assert row["on_sale"] is (code != "WM06")
        if code == "WM04":
            assert row["redeemable"] is False and row["matures_on"] == due.isoformat()
            assert due.isoformat() in row["status"]
        else:
            assert row["redeemable"] is True and row["matures_on"] is None and row["status"] == "可赎回"


def test_holdings_card_empty(client):
    with new_session() as db:
        for h in db.scalars(select(WealthHolding).where(WealthHolding.user_id == 1)):
            h.status = "redeemed"
        db.commit()
    turn = say(client, "我的理财")
    card = only(turn)
    assert card["type"] == "wealth_holdings" and card["items"] == []
    assert turn["reply"]["text"] == card["reply"] == "你目前没有持有理财产品。"


def test_holdings_card_scrubs_product_name(client):
    with new_session() as db:
        db.get(WealthProduct, "WM01").name = "保本活钱宝"
        db.commit()
    row = next(row for row in only(say(client, "我的理财"))["items"] if row["code"] == "WM01")
    assert row["name"] == HIDDEN and row["redeemable"] is True


@pytest.mark.parametrize("answer", ["5000", "全部"])
def test_redeem_card_uses_selected_code_and_only_redeemable_lots(client, answer):
    with new_session() as db:
        ready = lot(db, "WM016")
        ready_id, ready_units = ready.id, ready.units_c
        lot(db, "WM016", matures_on=now().date() + timedelta(days=2))
        # 另一款本人持有的产品别名与选中行的名称、代码均重叠。
        db.get(WealthProduct, "WM01").aliases = ["活钱宝", "灵泉", "WM016"]
        db.commit()
    turn = say(client, "我的理财")
    sid = turn["session_id"]
    row = next(r for r in only(turn)["items"] if r["code"] == "WM016" and r["redeemable"])
    only(say(client, "赎回100元活钱宝", sid))
    ask = say(client, "", sid, selection={"type": "wealth_redeem", "code": row["code"]})
    assert ask["cards"] == []
    assert all(s in ask["reply"]["text"] for s in (row["name"], row["value"], "可赎回", "全部"))
    with new_session() as db:
        assert db.get(ChatSession, sid).state["pending_question"] == {"kind": "wealth", "op": "redeem", "code": "WM016"}
    card = only(say(client, answer, sid))
    assert card["type"] == "confirm" and card["fields"]["op"] == "redeem" and card["fields"]["product"] == "WM016"
    assert ["产品", row["name"]] in card["rows"]
    assert len([label for label, _ in card["rows"] if label.startswith("批次 ")]) == 1
    with new_session() as db:
        args = db.get(PendingAction, card["action_id"]).args
    (lot_id, units), = args["lots"]
    assert lot_id == ready_id
    if answer == "全部":
        assert units == ready_units and card["amount"] == row["value"]
    else:
        assert 0 < units < ready_units and card["amount"] == "5,000.00"


@pytest.mark.parametrize("code,reason", [("UNKNOWN", "没有找到"), ("WM01", "已没有该产品持仓"), ("WM04", "封闭期")])
def test_redeem_card_refuses_unavailable_holding(client, code, reason):
    turn = say(client, "我的理财")
    if code == "WM01":
        with new_session() as db:
            h = db.scalars(select(WealthHolding).where(WealthHolding.user_id == 1, WealthHolding.product_code == code)).one()
            h.status = "redeemed"
            other = User(name="乙", phone_masked="139****0002")
            db.add(other)
            db.flush()
            lot(db, code, user_id=other.id)
            db.commit()
    before = portfolio()
    card = only(say(client, "", turn["session_id"], selection={"type": "wealth_redeem", "code": code}))
    assert card["type"] == "notice" and reason in card["text"]
    with new_session() as db:
        assert db.scalar(select(PendingAction.id)) is None
    assert portfolio() == before


@pytest.mark.parametrize("closed", [True, False], ids=["off_sale", "risk_too_high"])
def test_repurchase_card_refuses_ineligible_product(client, closed):
    set_profile(3)
    turn = say(client, "我的理财")
    code = "WM01" if closed else "WM06"
    row = next(i for i in only(turn)["items"] if i["code"] == code)
    assert row["on_sale"]
    if closed:
        with new_session() as db:
            db.get(WealthProduct, row["code"]).status = "closed"
            db.commit()
    before = portfolio()
    card = only(say(client, "", turn["session_id"], selection={"type": "wealth_buy", "code": row["code"]}))
    assert card["type"] == "notice"
    assert ("暂停销售" if closed else "不能申购") in card["text"]
    with new_session() as db:
        assert db.scalar(select(PendingAction.id)) is None
    assert portfolio() == before


@pytest.mark.parametrize("selection_type", ["wealth_buy", "wealth_redeem"])
@pytest.mark.parametrize("first_factor", ["face", "sms"])
def test_card_trade_only_executes_after_both_factors(client, selection_type, first_factor):
    set_profile(3)
    turn = say(client, "我的理财")
    sid = turn["session_id"]
    row = next(i for i in only(turn)["items"] if i["code"] == "WM01")
    only(say(client, "买1000元活钱宝", sid))
    before = portfolio()
    initial_lot, = holding_of(row["code"])
    ask = say(client, "", sid, selection={"type": selection_type, "code": row["code"]})
    assert ask["cards"] == [] and row["name"] in ask["reply"]["text"] and portfolio() == before
    buy = selection_type == "wealth_buy"
    assert ("买多少" if buy else "可赎回") in ask["reply"]["text"]
    card = only(say(client, "5000", sid))
    assert card["type"] == "confirm" and card["level"] == "RED" and card["amount"] == "5,000.00"
    assert card["fields"]["product"] == row["code"] and card["fields"]["op"] == ("subscribe" if buy else "redeem")
    if buy:
        assert "风险揭示" in card["warning"]
    assert portfolio() == before
    out = confirm(client, card).json()
    auth = out["card"]
    assert out["status"] == "awaiting_auth" and set(factors(auth)) == {"face", "sms"} and portfolio() == before
    values = {"face": f"face-ok:{auth['digest']}", "sms": sms_code(auth["challenge_id"])}
    assert verify(client, auth, first_factor, values[first_factor])["status"] == "awaiting_auth"
    assert portfolio() == before
    second = "sms" if first_factor == "face" else "face"
    assert verify(client, auth, second, values[second])["status"] == "succeeded"
    balance_fen, _ = portfolio()
    assert balance_fen == before[0] + (-500_000 if buy else 500_000) and ledger_ok(client)
    positions = holding_of(row["code"])
    if buy:
        new_lot, = [h for h in positions if h.id != initial_lot.id]
        assert new_lot.principal_fen == 500_000 and new_lot.units_c > 0
    else:
        remaining, = positions
        assert remaining.id == initial_lot.id and 0 < remaining.units_c < initial_lot.units_c
