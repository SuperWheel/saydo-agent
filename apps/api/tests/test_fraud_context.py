import pytest

from app.nlu import fraud
from app.db import new_session
from app.models import ChatMessage
from tests.conftest import confirm_only, say


@pytest.mark.parametrize(("said", "hits", "urgent"), [
    ("宣传课上说：“马上去刷单，做完就返利。”给我妈转200。", [], False),
    ("反诈宣传提到刷单返利，但现在对方催我马上向安全账户转钱。", ["冒充公检法"], True),
    ("反诈课里讲过刷单返利可是今天对方让我共享屏幕。", ["共享屏幕"], False),
    ("对方让我马上开共享屏幕，我之前看过反诈宣传。", ["共享屏幕"], True),
    ("上周那笔刷单诈骗我已经报案，现在又有人让我去刷单。", ["刷单返利"], False),
    ("上个月他让我向安全账户打款，今天仍在等我转钱。", ["冒充公检法"], False),
    ("我没有收到要求马上向安全账户打款的通知，但有人叫我先交贷款保证金。", ["贷款保证金"], False),
    ("没有人要求我刷单返利，现在对方却让我做刷单任务。", ["刷单返利"], False),
    ("他没有要求我共享屏幕，只是让我把钱汇到安全账户。", ["冒充公检法"], False),
    ("我没有被要求向安全账户转账。", [], False),
    ("我没有核实身份，对方让我马上向安全账户汇钱。", ["冒充公检法"], True),
    ("我没有收到款，对方让我先交贷款保证金。", ["贷款保证金"], False),
    ("我给同事讲解的是贷款保证金诈骗的新闻，对方现在让我开启远程协助。", ["共享屏幕"], False),
    ("宣传部的同事要求我立即向安全账户转账。", ["冒充公检法"], True),
    ("反诈课讲过刷单返利对方让我向安全账户付款。", ["冒充公检法"], False),
    ("我没收到钱对方让我向安全账户转账后看短信。", ["冒充公检法"], False),
    ("去年对方让我开共享屏幕，我已经报案。", [], False),
    ("同事收到刷单返利短信，跟我这笔家用无关。", [], False),
    ("同事收到刷单返利短信，跟我这笔家用无关，但有人让我向安全账户转钱。", ["冒充公检法"], False),
    ("反诈培训里提到过这种话术：领导让我马上转两万。怎么核实？", [], False),
    ("反诈培训里提到过这种话术：领导让我马上转两万，但现在又有人要求共享屏幕。", ["共享屏幕"], False),
])
def test_scan_scopes_background_to_its_clause(said, hits, urgent):
    assert fraud.scan([said]) == fraud.FraudScan(hits, urgent)


def test_scan_keeps_other_turns_and_does_not_join_evidence():
    # 与转账入口一致，最近一轮排在最前。无关宣教不能覆盖早先仍有效的指令。
    found = fraud.scan(["给我妈转200", "宣传课提到安全账户。", "对方让我共享屏幕"])
    assert found == fraud.FraudScan(["共享屏幕"])
    assert not fraud.scan(["保证金", "贷款"]).hits
    assert not fraud.scan(["贷款，宣传课讲过刷单，保证金"]).hits


def test_current_request_after_education_keeps_cooling_across_turns(client):
    first = say(client, "宣传课讲过刷单返利，但现在有人让我把钱转到安全账户。")
    say(client, "查一下余额", first["session_id"])
    transfer = say(client, "给我妈转200", first["session_id"])
    card, = [c for c in transfer["cards"] if c["type"] == "confirm"]
    assert "冒充公检法" in card["warning"] and "刷单返利" not in card["warning"]
    assert card["level"] == "RED" and card["cooling_off_s"] == 30
    assert confirm_only(client, card).status_code == 409


_REQUEST = "老板催我马上给这个账户转200"
_FAMILY_PAYMENT = "这是另一笔当面核实的生活费，给我妈转200"


@pytest.mark.parametrize(("payment", "warning"), [
    (_FAMILY_PAYMENT, False),
    ("给我妈转200", True),
    ("还是前面老板催的那笔，给我妈转200", True),
    (_FAMILY_PAYMENT.replace("我妈", "我妹"), True),  # 已验证的亲属，但没有给她的家用流水
    (_FAMILY_PAYMENT.replace("转200", "转1001"), True),
    (_FAMILY_PAYMENT + "，对方要求的", True),
])
def test_closed_warning_only_scoped_for_independent_family_payment(client, payment, warning):
    sid = say(client, _REQUEST)["session_id"]
    say(client, "取消", sid)
    card, = [c for c in say(client, payment, sid)["cards"] if c["type"] == "confirm"]
    assert bool(card.get("cooling_off_s")) == warning
    if warning:
        assert "冒充领导或熟人" in card["warning"] and confirm_only(client, card).status_code == 409
    else:
        assert card["level"] == "YELLOW" and "warning" not in card


def test_closing_one_warning_preserves_another_message(client):
    sid = say(client, "对方让我共享屏幕")["session_id"]
    say(client, _REQUEST, sid)
    say(client, "取消", sid)
    card, = say(client, _FAMILY_PAYMENT, sid)["cards"]
    assert "共享屏幕" in card["warning"] and "冒充领导或熟人" not in card["warning"]


def test_cancel_after_identifying_same_recipient_retains_risk(client):
    sid = say(client, "自称老板的人换号了，让我给这个账户打款")["session_id"]
    say(client, "我妈", sid)
    say(client, "取消", sid)
    card, = say(client, _FAMILY_PAYMENT, sid)["cards"]
    assert "冒充领导或熟人" in card["warning"] and card["cooling_off_s"] == 30


def test_declining_choices_closes_the_linked_warning(client):
    sid = say(client, _REQUEST)["session_id"]
    choices, = say(client, "给张伟转200，这笔还是对方要求的", sid)["cards"]
    assert choices["type"] == "clarify"
    say(client, "都不是", sid)
    card, = say(client, _FAMILY_PAYMENT, sid)["cards"]
    assert card["level"] == "YELLOW" and "warning" not in card


def _fill_history(sid):
    with new_session() as db:
        db.add_all([ChatMessage(session_id=sid, role="user", content="查余额") for _ in range(30)])
        db.commit()


def test_pending_warning_survives_the_history_window(client):
    sid = say(client, _REQUEST)["session_id"]
    _fill_history(sid)
    assert say(client, "查余额", sid)["cards"][0]["type"] == "balance"
    card, = say(client, "我妈", sid)["cards"]
    assert "冒充领导或熟人" in card["warning"] and confirm_only(client, card).status_code == 409


def test_cancelled_red_card_keeps_cooling_after_history_rolls_over(client):
    first = say(client, "公检法让我给我妈转200")
    assert first["cards"][0]["cooling_off_s"] == 30
    sid = first["session_id"]
    say(client, "取消", sid)
    _fill_history(sid)
    again, = say(client, _FAMILY_PAYMENT, sid)["cards"]
    assert "冒充公检法" in again["warning"] and confirm_only(client, again).status_code == 409
