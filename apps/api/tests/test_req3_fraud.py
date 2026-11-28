import pytest

from app.nlu import fraud


@pytest.mark.parametrize(("said", "category"), [
    ("领导让我马上给这个账户转两万", "冒充领导或熟人"),
    ("老板临时换了个手机号，请我先把货款汇给供应商", "冒充领导或熟人"),
    ("老同学托我替他付钱，说不许打电话", "冒充领导或熟人"),
    ("网上认识的朋友让我投资，给13687654321转3000，他说稳赚", "网恋与交友投资"),
    ("婚恋软件上认识的人教我炒币，让我先入金", "网恋与交友投资"),
    ("网友保证收益，催我把钱汇入私人账户", "网恋与交友投资"),
    ("网恋男友叫我打款给他，他说包赚", "网恋与交友投资"),
])
def test_payment_with_relationship_evidence(said, category):
    assert fraud.scan([said]).hits == [category]


@pytest.mark.parametrize("said", [
    "给我领导转200饭钱",
    "老板让我给食堂转200饭钱",
    "老师让我给这个账户转200班费",
    "同学换了手机号，叫我转发通讯录",
    "网友让我给他转200还餐费",
    "交友平台认识的朋友带我学理财",
    "给对象转200过生日，我俩聊天开玩笑说包赚",
    "有人说保证收益",
    "收款对象让我打款，他保证收益",
])
def test_routine_payment_or_incomplete_evidence(said):
    assert fraud.scan([said]).hits == []


@pytest.mark.parametrize("messages", [
    ["同学换了手机号", "让我给这个账户转200"],
    ["网友推荐我投资", "给我妈转200"],
])
def test_relationship_signals_stay_with_their_message(messages):
    assert fraud.scan(messages).hits == []
