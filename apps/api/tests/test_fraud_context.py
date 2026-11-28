import pytest

from app.nlu import fraud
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
