"""主对话模型回退与规则出行场景共用卡片和澄清状态。"""

import json

import pytest
from sqlalchemy import select

from app.agent.loop import _tool_domains
from app.db import new_session
from app.models import AuditLog, ChatSession
from app.scenes.chat import intent
from app.scenes.travel import Trip
from app.travel_schedule import CITIES

from .conftest import say, text, tool

TRAVEL_TOOL = "travel_plan_trip"
TRAVEL_TOOL_CHOICE = {"type": "function", "function": {"name": TRAVEL_TOOL}}
TRAVEL_REQUEST = "下礼拜三要去趟成都，帮我看看怎么过去"


def _card(result):
    card, = result["cards"]
    assert card["type"] == "clarify" and card["scene"] == "travel"
    assert result["reply"]["text"] == card["question"]
    return card


def _tool_names(call):
    return {entry["function"]["name"] for entry in call["tools"]}


def _tool_audit(result):
    with new_session() as db:
        event, = db.scalars(select(AuditLog).where(AuditLog.trace_id == result["trace_id"],
                                                  AuditLog.event_type == "tool_call")).all()
        return event.payload


def test_unrecognized_travel_request_falls_back_to_model(llm_client, fake):
    assert intent(TRAVEL_REQUEST) is None
    args = {"destination": "成都", "date": "下礼拜三"}
    model = fake(tool(TRAVEL_TOOL, **args))
    previous = say(llm_client, "给我买高铁票")
    sid = previous["session_id"]
    assert _card(previous)["missing"][0]["field"] == "destination"
    assert _card(say(llm_client, "明天去杭州，最晚14:00，预算800元", sid))["scene_data"]["trip_id"]
    assert _card(say(llm_client, "再帮我订明天去广州的机票，最晚18:00，预算1500元", sid))["scene_data"]["trip_id"]
    assert model.calls == []

    result = say(llm_client, TRAVEL_REQUEST, sid)
    assert len(model.calls) == 1 and TRAVEL_TOOL in _tool_names(model.calls[0])
    call = model.calls[0]
    assert call["tool_choice"] == TRAVEL_TOOL_CHOICE
    assert "系统默认上海" in call["messages"][0]["content"]
    spec = next(entry["function"] for entry in call["tools"] if entry["function"]["name"] == TRAVEL_TOOL)
    assert "系统默认上海" in spec["description"] and "缺项由系统出卡追问" in spec["description"]
    card = _card(result)
    assert [slot["field"] for slot in card["missing"]] == ["arrive_by", "budget"]
    assert card["question"] == "请补充最晚到达时间，例如14:00。"
    with new_session() as db:
        pending = db.get(ChatSession, result["session_id"]).state["scene_clarify"]
        assert pending["domain"] == "travel"
        assert pending["known"]["from_place"] == "上海"
        assert pending["known"]["destination"] == "成都" and pending["known"]["date"] == "2026-11-04"
    event = _tool_audit(result)
    assert event["tool"] == "travel.plan_trip" and json.loads(event["args"]) == args


@pytest.mark.parametrize("utterance, domains", [
    ("查下余额，顺便看看怎么去成都", {"account", "travel"}),
    ("下礼拜三要去趟成都，麻烦帮下忙", None),
])
def test_travel_tool_stays_auto_for_mixed_or_unclassified_clauses(llm_client, fake, utterance, domains):
    assert _tool_domains(utterance, []) == domains
    model = fake(text("可以帮你看看。"))
    say(llm_client, utterance)
    assert model.calls[0]["tool_choice"] == "auto"
    assert TRAVEL_TOOL in _tool_names(model.calls[0])


def test_only_first_model_step_forces_the_travel_tool(llm_client, fake, monkeypatch):
    from app.agent import loop

    monkeypatch.setattr(loop, "MAX_TOOL_STEPS", 2)
    invalid = tool(TRAVEL_TOOL, unsupported_field="成都")
    model = fake(invalid, invalid, text("请再说明行程。"))
    say(llm_client, TRAVEL_REQUEST)
    assert [call["tool_choice"] for call in model.calls] == [TRAVEL_TOOL_CHOICE, "auto", "none"]


def test_model_clarification_accepts_plain_city_reply_without_calendar(llm_client, fake):
    calendar = llm_client.get("/api/mcp/connections").json()["items"]
    version = next(item["version"] for item in calendar if item["module"] == "calendar")
    llm_client.put("/api/mcp/connections/calendar", json={"connected": False, "expected_version": version}).raise_for_status()
    model = fake(tool(TRAVEL_TOOL, mode="rail"))
    result = say(llm_client, "过几天要坐车回家，帮我安排行程")
    assert _card(result)["missing"][0]["field"] == "destination"
    followup = say(llm_client, "杭州", result["session_id"])
    assert _card(followup)["question"] == "请补充出行日期，例如下周三。"
    assert len(model.calls) == 1
    completed = say(llm_client, "明天，14:00，预算800元", result["session_id"])
    constraints = _card(completed)["scene_data"]["constraints"]
    assert (constraints["from_place"], constraints["destination"], constraints["mode"]) == ("上海", "杭州", "rail")


def test_model_with_complete_slots_creates_trip_with_selected_mode(llm_client, fake):
    model = fake(tool(TRAVEL_TOOL, from_place="北京", destination="成都", date="2026-11-04",
                      arrive_by="15:30", budget_yuan=1500, mode="air"))
    result = say(llm_client, "下礼拜三想从北京去趟成都，坐飞机，最晚15:30要到，预算1500元")
    data = _card(result)["scene_data"]
    assert data["constraints"] == {"from_place": "北京", "destination": "成都", "date": "2026-11-04",
                                   "arrive_by": "15:30", "budget_fen": 150000, "event_ref": None, "mode": "air"}
    assert {offer["mode"] for offer in data["options"]} == {"air"}
    assert len(model.calls) == 1
    with new_session() as db:
        assert db.get(Trip, data["trip_id"]).constraints == data["constraints"]


def test_model_unsupported_city_gives_supported_cities_without_a_trip(llm_client, fake):
    fake(tool(TRAVEL_TOOL, destination="拉萨", date="明天", arrive_by="15:00", budget_yuan=1200))
    result = say(llm_client, "明天要去趟拉萨，最迟15点到，预算1200元，帮我看看怎么过去")
    card = _card(result)
    assert card["question"].startswith(f"支持的城市为{'、'.join(CITIES)}。请补充目的地")
    assert [slot["field"] for slot in card["missing"]] == ["destination"]
    assert card["scene_data"] == {}
    with new_session() as db:
        assert db.scalars(select(Trip.id)).all() == []


@pytest.mark.parametrize("given, missing", [
    ({"arrive_by": "25:99", "budget_yuan": -50}, ["arrive_by", "budget"]),
    ({"date": "等通知", "arrive_by": "9:00", "budget_yuan": True}, ["date", "arrive_by", "budget"]),
    ({"budget_yuan": 800.5}, ["budget"]),
])
def test_model_treats_invalid_fields_as_missing(llm_client, fake, given, missing):
    args = {"destination": "成都", "date": "下周三", "arrive_by": "15:00", "budget_yuan": 1000} | given
    fake(tool(TRAVEL_TOOL, **args))
    result = say(llm_client, TRAVEL_REQUEST)
    card = _card(result)
    assert [slot["field"] for slot in card["missing"]] == missing and card["scene_data"] == {}
    slot = card["missing"][0]
    assert card["question"] == f"请补充{slot['label']}，例如{slot['presets'][0]}。"


def test_travel_tool_audit_masks_model_arguments(llm_client, fake):
    fake(tool(TRAVEL_TOOL, destination="测试号码13912345678", date="明天"))
    result = say(llm_client, TRAVEL_REQUEST)
    assert _card(result)["missing"][0]["field"] == "destination"
    assert json.loads(_tool_audit(result)["args"]) == {"destination": "测试号码139****5678", "date": "明天"}


def test_non_travel_turn_keeps_tool_hidden_even_with_travel_history(llm_client, fake):
    model = fake(tool(TRAVEL_TOOL, destination="成都", date="下周三", arrive_by="15:30",
                      budget_yuan=1500, mode=None), text("可以看看当地天气预报。"))
    travel = say(llm_client, TRAVEL_REQUEST)
    assert _card(travel)["scene_data"]["constraints"]["mode"] is None
    say(llm_client, "今天天气怎么样", travel["session_id"])
    assert TRAVEL_TOOL not in _tool_names(model.calls[1])
    assert TRAVEL_TOOL not in model.calls[1]["messages"][0]["content"]


@pytest.mark.parametrize("utterance", ["今天天气怎么样", "查一下买机票的那笔订单", "帮我买个飞机票夹"])
def test_unoffered_travel_tool_cannot_create_trip(llm_client, fake, utterance):
    model = fake(tool(TRAVEL_TOOL, destination="成都", date="明天", arrive_by="15:30", budget_yuan=1500),
                 text("请提供更多信息。"))
    result = say(llm_client, utterance)
    assert TRAVEL_TOOL not in _tool_names(model.calls[0])
    assert _tool_audit(result)["status"] == "error" and result["cards"] == []
    with new_session() as db:
        assert db.scalars(select(Trip.id)).all() == []
