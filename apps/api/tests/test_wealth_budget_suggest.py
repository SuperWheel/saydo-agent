from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.agent.grounding import promise_words
from app.clock import now
from app.core_mock import wealth as wm
from app.db import new_session
from app.models import Account, RiskProfile, WealthProduct
from app.tools import wealth

from .conftest import say
from .test_wealth import C2, SEED_C4, assess, only, set_profile


def set_balance(fen: int) -> None:
    with new_session() as db:
        account = db.scalars(select(Account).where(Account.user_id == 1, Account.kind == "debit")).one()
        account.balance_fen = fen
        db.commit()


@pytest.mark.parametrize("answers,level,amount,days", [(C2, 2, 500_000, 180), (SEED_C4, 4, 900_000, 730)])
def test_budget_suggestion_uses_confirmed_assessment(client, answers, level, amount, days):
    set_balance(2_845_032)
    sid = assess(client, answers)
    form = only(say(client, "推荐理财", sid))
    assert form["needs_budget"] and form["budget"] == {}
    assert form["items"] == form["filtered"] == []
    suggestion = form["suggested_budget"]
    assert suggestion["retain_fen"] == 850_000
    assert suggestion["amount_fen"] == amount
    assert date.fromisoformat(suggestion["need_on"]) == date.fromisoformat(form["today"]) + timedelta(days=days)
    basis = suggestion["basis"]
    assert f"C{level}" in basis and "28,450.32 元" in basis and "可按实际需要修改" in basis
    assert not promise_words(basis) and basis != wealth.HIDDEN
    assert wealth.scrub(suggestion) == suggestion

    followup = only(say(client, "须留0元", sid))
    assert followup["needs_budget"] and followup["budget"] == {"retain_fen": 0}
    selection = {"type": "wealth_budget", "amount": "2000", "retain": "0", "need_on": suggestion["need_on"]}
    result = only(say(client, "", sid, selection=selection))
    assert "suggested_budget" not in result and result["funds_fen"] == 200_000 and result["items"]


@pytest.mark.parametrize("answer,days", [("a", 30), ("b", 180), ("c", 365), ("d", 730), ("e", 1095), (None, 365)])
def test_suggestion_fills_only_missing_date(client, answer, days):
    answers = {**C2, "q3": answer} if answer else {}
    score, level, _ = wm.score_answers(answers) if answers else (40, 2, False)
    with new_session() as db:
        db.add(RiskProfile(user_id=1, level=level, score=score, answers=answers, version=wm.QUIZ_VERSION,
                           expires_at=now() + timedelta(days=wm.PROFILE_VALID_DAYS)))
        db.commit()
    form = only(say(client, "推荐理财，拟投4200元，须留0元"))
    assert form["budget"] == {"amount_fen": 420_000, "retain_fen": 0}
    suggestion = form["suggested_budget"]
    assert suggestion.keys() == {"need_on", "basis"}
    assert date.fromisoformat(suggestion["need_on"]) == date.fromisoformat(form["today"]) + timedelta(days=days)


def test_suggestion_respects_stated_date_and_eligible_purchase_minimum(client):
    set_profile(2)
    set_balance(160_050)
    with new_session() as db:
        for p in db.scalars(select(WealthProduct).where(WealthProduct.risk_level <= 2, WealthProduct.code != "WM02")):
            p.status = "closed"  # 只留 WM02 一款在售适当产品
        db.get(WealthProduct, "WM02").min_purchase_fen = 98_765
        db.get(WealthProduct, "WM04").min_purchase_fen = 200
        db.commit()

    form = only(say(client, "推荐理财，须留600元，90天后用款"))
    due = (now().date() + timedelta(days=90)).isoformat()
    assert form["budget"] == {"retain_fen": 60_000, "need_on": due}
    suggestion = form["suggested_budget"]
    assert suggestion.keys() == {"amount_fen", "basis"}
    assert 98_765 == suggestion["amount_fen"] <= form["available_fen"] - form["budget"]["retain_fen"]
    assert "最低起购额" in suggestion["basis"]


@pytest.mark.parametrize("available,retain", [(100, 0), (150_000, 50_000)])
def test_suggestion_rounds_reserve_and_keeps_tiny_affordable_amount(client, available, retain):
    set_profile(2)
    set_balance(available)
    form = only(say(client, "推荐理财"))
    assert form["suggested_budget"]["retain_fen"] == retain
    assert 100 == form["suggested_budget"]["amount_fen"] <= available - retain


def test_no_suggestion_if_spendable_funds_are_below_minimum(client):
    set_profile(2)
    set_balance(100_099)
    pending = only(say(client, "买1000元活钱宝"))
    assert pending["type"] == "confirm"
    form = only(say(client, "推荐理财"))
    assert form["needs_budget"] and form["available_fen"] == 99
    assert "suggested_budget" not in form


@pytest.mark.parametrize("level,days_ago", [(2, 366), (6, 0)])
def test_invalid_profile_opens_quiz_without_suggestion(client, level, days_ago):
    set_profile(level, days_ago=days_ago)
    quiz = only(say(client, "推荐理财"))
    assert quiz["type"] == "wealth_quiz" and "suggested_budget" not in quiz


def test_budget_suggestion_runs_through_card_scrub(client, monkeypatch):
    set_profile(2)
    monkeypatch.setattr(wealth, "fmt_yuan", lambda _: "稳赚")
    form = only(say(client, "推荐理财"))
    assert form["suggested_budget"]["basis"] == wealth.HIDDEN
