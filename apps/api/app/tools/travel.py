"""把模型从原话理解的出行条件交给场景流程。"""

import re

from .. import clock
from ..nlu.when import parse_date
from ..policy import Risk
from ..scenes import chat as scene_chat
from ..scenes.travel import MAX_BUDGET_FEN
from . import ToolContext, ToolResult, bank_tool

_ARRIVAL_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")


@bank_tool(
    name="travel.plan_trip", domain="travel", base_risk=Risk.GREEN,
    capability="规划出行和查看车次或航班",
    description="仅在用户想出行、买高铁票或机票、或比较怎么去某地时调用。只提取用户明确说出的条件，"
                "用户没说的字段直接留空并调用工具。未说明出发地时系统默认上海。"
                "缺项由系统出卡追问，模型不要自行用文字追问出行条件。",
    parameters={"type": "object", "properties": {
        "from_place": {"type": "string", "description": "出发城市"},
        "destination": {"type": "string", "description": "目的城市"},
        "date": {"type": "string", "description": "出行日期，可填 YYYY-MM-DD 或原话如明天、下周三"},
        "arrive_by": {"type": "string", "description": "最晚到达时间，24 小时制 HH:MM"},
        "budget_yuan": {"type": "integer", "minimum": 1, "maximum": MAX_BUDGET_FEN // 100,
                        "description": "用户给出的总预算，单位为整数元"},
        "mode": {"type": ["string", "null"], "enum": ["rail", "air", None],
                 "description": "铁路填 rail，航空填 air，未指定则省略或填 null"},
    }},
)
def plan_trip(ctx: ToolContext, from_place: str | None = None, destination: str | None = None,
              date: str | None = None, arrive_by: str | None = None, budget_yuan: int | None = None,
              mode: str | None = None) -> ToolResult:
    slots = {key: value.strip() for key, value in (("from_place", from_place), ("destination", destination))
             if isinstance(value, str) and value.strip()}
    if isinstance(date, str) and (day := parse_date(date, clock.now())):
        slots["date"] = day.isoformat()
    if isinstance(arrive_by, str) and _ARRIVAL_TIME.fullmatch(arrive_by):
        slots["arrive_by"] = arrive_by
    if type(budget_yuan) is int and 0 < budget_yuan <= MAX_BUDGET_FEN // 100:
        slots["budget_fen"] = budget_yuan * 100
    if mode in ("rail", "air"):
        slots["mode"] = mode

    prompt = scene_chat.plan_trip_from_model(ctx, slots)
    # 场景入口直接追加卡片，工具循环通过 ToolResult 接收并统一追加。
    return ToolResult({"message": prompt}, ctx.cards.pop())
