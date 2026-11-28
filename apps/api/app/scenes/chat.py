"""四个模拟场景的只读对话入口，业务卡和 HTTP 页面共用领域查询。"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from .. import clock
from ..cards import clarify_card, life_order_card, notice_card
from ..models import Transaction
from ..nlu import rule_intent
from ..nlu.when import parse_date
from ..travel_schedule import CITIES, city_name
from . import calendar
from .common import SceneOrder, require_module


_FOOD_ORDER = r"外卖|午饭|午餐|餐品|餐单"
_SHOP_ORDER = r"网购|商城|商品|步行鞋"


def _order_query(text):
    if re.search(r"账单|出差|车票|机票|水电|缴费|定时|计划|再(?:帮我)?(?:点|订|买|下单)", text):
        return False
    order = re.search(r"订单|原单|(?:外卖|午饭|午餐|网购|商城|这[一笔张]?|那[一笔张]?|上一|最近一)的?单", text)
    if not order:
        return bool(re.fullmatch(r"(?:请|帮我)?查(?:一下)?(?:我.{0,6}的)?单[？?。]?", text))
    return bool(re.search(r"查|看|找|刚才|刚刚|最近|上一[笔张单]|到哪|送到|进度|状态", text)
                or re.fullmatch(rf"(?:我的)?(?:{_FOOD_ORDER}|{_SHOP_ORDER})?(?:订单|原单)[？?。]?", text))


def _recent_order(ctx, text):
    ops = ["food.buy", "shop.buy"]
    if re.search(_FOOD_ORDER, text):
        ops = ["food.buy"]
    elif re.search(_SHOP_ORDER, text):
        ops = ["shop.buy"]
    # 演示时钟精确到秒。同秒成交的原单按银行入账顺序取最近一笔。
    order = ctx.db.scalar(select(SceneOrder).outerjoin(
        Transaction, Transaction.txn_no == SceneOrder.data["receipt_ref"].as_string()
    ).where(SceneOrder.user_id == ctx.user_id, SceneOrder.data["operation"].as_string().in_(ops))
        .order_by(SceneOrder.created_at.desc(), Transaction.id.desc(), SceneOrder.id.desc()).limit(1))
    ctx.session.state = {k: v for k, v in (ctx.session.state or {}).items()
                         if k not in {"scene_clarify", "scene_choices", "scene_domain"}}
    if not order:
        return "没有找到最近的外卖或网购订单"
    ctx.cards.append(life_order_card(order.id, order.data["domain"]))
    return "这是最近的订单，可查看办理和配送状态。"


def intent(text):
    if any(x in text for x in ("生日", "纪念日", "心愿罐", "订蛋糕", "定时转账")):
        return None
    if _order_query(text):
        return "life_order"
    if re.search(r"点外卖|订外卖|午饭|午餐|外卖推荐", text):
        return "food"
    if re.search(r"网购|(?:买|挑|选)[^，。；！？,;!?]{0,30}步行鞋|走路.{0,6}运动鞋", text):
        return "shop"
    if re.search(r"水电|水费|电费|预付电表|电表充值", text):
        return "utility"
    if re.search(r"出差|比较.{0,6}(高铁|飞机)|高铁.{0,6}(飞机|机票)", text):
        return "travel"
    return None


def _budget(text):
    m = re.search(r"(?:预算\s*[￥¥]?\s*(\d+(?:\.\d{1,2})?)|[¥￥]\s*(\d+(?:\.\d{1,2})?)|(\d+(?:\.\d{1,2})?)\s*(?:元|块))", text)
    return int(Decimal(next(g for g in m.groups() if g)) * 100) if m else None


def _time(text):
    m = re.search(r"(?<!\d)(?:(上午|中午|下午|晚上)\s*)?([01]?\d|2[0-3])"
                  r"(?:[:：]([0-5]\d)|点(?:([0-5]?\d)分?|半)?)(?!\d)", text)
    if not m:
        return None
    hour = int(m[2])
    if (m[1] in {"下午", "晚上"} and hour < 12) or (m[1] == "中午" and 1 <= hour <= 3):
        hour += 12
    return time(hour, int(m[3] or m[4] or (30 if m[0].endswith("半") else 0)))


def _slot(name, label, *presets):
    return {"field": name, "label": label, "presets": list(presets)}


@dataclass
class Clarification:
    missing: list[dict]
    known: dict = field(default_factory=dict)
    note: str = ""

    @property
    def question(self):
        labels = "和".join(s["label"] for s in self.missing)
        examples = "、".join(s["presets"][0] for s in self.missing)
        return f"{self.note}请补充{labels}，例如{examples}。"


_DATE_WORDS = r"[\d零〇一二两三四五六七八九十年月日号下个本这周末星期礼拜今天明后/-]+"
_MONEY_WORDS = r"[￥¥]?[\d零〇一二两三四五六七八九十百千万.]+(?:\s*(?:块钱|块|元))?"
_BIRTHDAY_BUDGET = re.compile(rf"(?:(?:礼物)?预算(?:是|为)?|不超过|最多)\s*({_MONEY_WORDS})(?:以内|左右|内)?"
                             rf"|({_MONEY_WORDS})(?:以内|左右|(?<=[元块])内)"
                             r"|([￥¥]?[\d零〇一二两三四五六七八九十百千万.]+\s*(?:块钱|块|元))")
_BIRTHDAY_PERSON = r"(?:我(?:的)?(?:妈(?:妈)?|爸(?:爸)?|老婆|老公|爱人|家人|孩子)|妈妈|爸爸|爱人|家人|孩子|我)"
_BIRTHDAY_WORDS = re.compile(rf"帮我准备(?:一下)?(?:礼物)?|快到了?|就要到了?|要到了?|快了|"
                             rf"{_BIRTHDAY_PERSON}|{_DATE_WORDS}|[的过是在，,。\s]")
_GIFT_REQUEST = re.compile(r"(?:请)?(?:帮我)?(?:给[她他])?(?:买|订|预订|购买|送)([^，,。；;？?]{1,30})[。！!]?")


def _birthday_turn(ctx, text):
    """只把生日陈述和随后明确补充的资料接成草稿，其余请求照原入口处理。"""
    from ..agent import planner
    from ..money import parse_amount

    state = dict(ctx.session.state or {})
    prior = state.pop("birthday_clarify", None)
    clean = text.strip()
    budget_match = _BIRTHDAY_BUDGET.search(clean)
    rest = _BIRTHDAY_BUDGET.sub("", clean).strip(" ，,。")
    if prior:
        rest = re.sub(r"^(?:(?:生日)?日期[是为在]?|生日[是在]|是在|是|在)\s*", "", rest)
    occasion, marker, tail = rest.partition("生日")
    gift_text = tail.strip(" ，,。") if marker else rest
    # “下周五，买双鞋，预算300元”可以一次补齐日期、商品和预算。
    if not marker:
        gift_text = re.sub(rf"^{_DATE_WORDS}[\s，,]*", "", gift_text)
    if prior:
        gift_text = re.sub(r"^(?:哦|嗯|好的|好啊)[，,\s]*", "", gift_text)
        if prior.get("day") and prior.get("budget") and not prior.get("gift"):
            from ..core_mock.shops import CATALOG, CATEGORY_LABELS
            if gift_text in {*CATEGORY_LABELS.values(), *(i.name for i in CATALOG), "花", "花束", "书"}:
                gift_text = "买" + gift_text
    gift = _GIFT_REQUEST.fullmatch(gift_text)
    concrete = gift is not None and set(planner.action_kinds(gift[0])) == {"order"}
    day = planner.shopping_date(rest, clock.now())
    initial = marker and not _BIRTHDAY_WORDS.sub("", occasion) and (
        not _BIRTHDAY_WORDS.sub("", tail) or concrete and day is None)
    if not initial and not prior:
        return None
    if marker and not initial:
        ctx.session.state = state
        return None
    if initial:
        state.pop("scene_clarify", None)
        person = re.search(_BIRTHDAY_PERSON, occasion)
        data = dict(prior or {})
        if person and person[0] != data.get("person"):
            data = {"person": person[0]}
        if "下个月" in rest or "下月" in rest:
            data["next_month"] = True
    else:
        data = dict(prior)
        ctx.session.state = state  # 换话题时丢弃旧澄清，避免后续的一条金额或日期被误接。
        if clean in {"不用", "不用了", "不需要", "算了", "忽略", "先不准备"}:
            return "好的，这次先不准备生日礼物。"
        if not concrete and rest and not re.fullmatch(rf"(?:{_DATE_WORDS}|{_MONEY_WORDS})", rest):
            return None
    if concrete:
        data["gift"] = gift[0]
    if data.get("next_month") and re.fullmatch(r"[一二三四五六七八九十\d]+[号日]", rest):
        day = planner.shopping_date("下个月" + rest, clock.now())
    if day:
        data["day"] = day.isoformat()
    raw_budget = next((v for v in budget_match.groups() if v), None) if budget_match else None
    if not raw_budget and not initial and not day and re.fullmatch(_MONEY_WORDS, rest):
        raw_budget = rest
    if raw_budget and (parse_amount(raw_budget) or 0) > 0:
        data["budget"] = raw_budget
    missing = []
    if not data.get("day"):
        missing.append(_slot("date", "具体日期", "13号", "15号", "20号"))
    if not data.get("budget"):
        missing.append(_slot("budget", "礼物预算", "200 元", "300 元", "500 元"))
    if not missing and data.get("gift"):
        ctx.session.state = state
        request = f"{data['day']}{data.get('person', '')}生日，{data['gift']}，预算{data['budget']}"
        return planner.create_plan(ctx, request, None)[0]
    if missing:
        prompt = "请告诉我" + "和".join(slot["label"] for slot in missing) + "。"
    else:
        missing.append(_slot("gift", "礼物", "订束花", "订个蛋糕", "买本书"))
        prompt = "想准备什么礼物？可以说“帮我订束花”。"
    ctx.session.state = {**state, "birthday_clarify": data}
    ctx.cards.append({**clarify_card(prompt, []), "scene": "birthday", "scene_data": {}, "missing": missing})
    return prompt


def _shop_preference(text):
    if match := re.search(r"(?:用途[是为：:]?|用于|用来|适合)\s*([^，、。；,]+?)(?:的(?:运动鞋|步行鞋|鞋)|[，、。；,]|$)", text):
        return match[1].strip()
    if "通勤" in text:
        return "通勤"
    if any(word in text for word in ("步行", "走路", "健步")):
        return "日常步行"
    return None


def _read(ctx, domain, text, manual_value=None, pending=None):
    db, uid = ctx.db, ctx.user_id
    require_module(db, uid, domain)
    budget = _budget(text)
    if budget is None and pending and "budget" in pending.get("missing", ["budget"]):
        bare = re.search(r"(?:^|[，,、])\s*(\d+(?:\.\d{1,2})?)\s*(?=[，,、。！!]|$)", text)
        if bare:
            budget = int(Decimal(bare[1]) * 100)
    cutoff = _time(text)
    if domain == "utility":
        from .utility_provider import accounts
        data = {"items": accounts(uid)}
        return "选择已绑定的后付户或预付电表。", data, [(i["household_ref"], i["masked_label"]) for i in data["items"]]
    if domain == "shop":
        from ..core_mock.shops import CATEGORY_LABELS
        from .commerce import shop_options
        from ..tools.automation import category_of
        kind = "shoes" if "鞋" in text else next((k for k, v in CATEGORY_LABELS.items() if v in text), None)
        if not kind and pending and "category" in pending.get("missing", ["category"]):
            kind = category_of(text.removeprefix(pending["text"] + "，"))
        if not kind:
            return Clarification([_slot("category", "商品品类", "步行鞋", "耳机", "图书")])
        data = shop_options(db, uid, kind, budget, text)
        data.update(category=kind, max_fen=budget, preference=_shop_preference(text))
        return "选择商品后可以核对尺码、库存和运费。", data, [(i["sku"], i["name"]) for i in data["items"]]
    if domain == "food":
        from .commerce import food_menu
        if budget is None and pending:
            budget = pending.get("known", {}).get("budget_fen")
        day = clock.now().date()
        advance = re.search(r"提前\s*(\d+)\s*分钟", text)
        if manual_value:
            cutoff = time.fromisoformat(manual_value)
            advance = None  # 手填的是最终收餐截止，无需再扣提前量。
        source = "manual" if cutoff else "calendar"
        if not cutoff:
            es = calendar.events(db, uid, "meal", datetime.combine(day, time.min), datetime.combine(day, time.max))
            cutoff = datetime.fromisoformat(es[0]["start_at"]).time() if es else None
        missing = []
        if budget is None:
            missing.append(_slot("budget", "午餐预算", "40 元", "50 元", "60 元"))
        if cutoff is None:
            missing.append(_slot("deliver_before", "最晚送达时间", "12:30", "12:40", "13:00"))
        if missing:
            return Clarification(missing, {"budget_fen": budget} if budget is not None else {})
        deadline = datetime.combine(day, cutoff) - timedelta(minutes=int(advance[1]) if advance else 0)
        data = food_menu(db, uid, "office", budget, deadline)
        data["deadline_source"] = source
        return "按含配送费总价和送达时间选餐。", data, [(i["item_ref"], i["name"]) for i in data["eligible"]]
    return _travel(ctx, text, manual_value, cutoff, budget, pending)


_NEW_TRIP = re.compile(r"另一次|另一个行程|新行程|再去|另外")
_TRIP_DESTINATION = re.compile(
    r"(?:去|到|→|->)\s*(?!会场|场)([\u4e00-\u9fff]{2,8}?)(?=去?出差|去?开会|比较|帮我|高铁|飞机|[，。；！？,;!?\s]|$)"
)
_TRIP_ORIGIN = re.compile(r"从\s*([\u4e00-\u9fff]{2,6}?)(?=出发|去|到|→|->|[，。；！？,;!?\s]|$)")
_BARE_TRIP_ORIGIN = re.compile(
    rf"((?:{'|'.join(CITIES)})(?:市)?)(?=\s*(?:到|去|→|->)\s*(?!会场|场)[\u4e00-\u9fff])"
)
_TRIP_SLOTS = [
    _slot("from_place", "出发地", "从上海出发"), _slot("destination", "目的地", "去杭州"),
    _slot("date", "出差日期", "下周三", "明天", "后天"),
    _slot("arrive_by", "到会场的最晚时间", "14:00", "14:30", "15:00"),
    _slot("budget", "预算", "380 元", "500 元", "800 元"),
]


def _travel(ctx, text, manual_value, cutoff, budget, pending):
    from .travel import Create, Patch, _trip, create_trip, edit_trip, options

    db, uid = ctx.db, ctx.user_id
    day = date.fromisoformat(manual_value) if manual_value else parse_date(text, clock.now())
    if day is None:
        delta = re.search(r"(\d+|[一二两三四五六七八九])天后", text)
        if delta:
            val = delta[1]
            day = clock.now().date() + timedelta(days=int(val) if val.isdigit() else
                (2 if val == "两" else "一二三四五六七八九".index(val) + 1))
    place = _TRIP_DESTINATION.search(text)
    origin = _TRIP_ORIGIN.search(text) or _BARE_TRIP_ORIGIN.search(text)
    state = ctx.session.state or {}
    previous_id = state.get("scene_trip_id")
    new_trip = bool(_NEW_TRIP.search(text))
    known = dict(pending.get("known", {})) if pending and not new_trip else {}
    new_trip = known.pop("new_trip", False) or new_trip
    destination = place[1] if place else None
    departure = origin[1] if origin else None
    city = re.fullmatch(r"(?:改成|改为)?([\u4e00-\u9fff]{2,5})", text)
    if pending and city and not (place or origin or day):
        if "from_place" in pending.get("missing", []):
            departure = city[1]
        elif "destination" in pending.get("missing", []):
            destination = city[1]
    changes = known | {key: value for key, value in (
        ("destination", destination), ("from_place", departure),
        ("date", day.isoformat() if day else None), ("arrive_by", cutoff.strftime("%H:%M") if cutoff else None),
        ("budget_fen", budget)) if value is not None}
    invalid_route = [key for key in ("from_place", "destination") if key in changes and city_name(changes[key]) not in CITIES]
    note = "支持的城市为" + "、".join(CITIES) + "。" if invalid_route else ""
    active = None
    if previous_id and not new_trip and not invalid_route:
        current = _trip(db, uid, previous_id)
        same_route = all(changes[k] == current.constraints[k] for k in ("date", "destination", "from_place") if k in changes)
        if same_route or re.search(r"改[为成到期]|改一下|调整", text):
            active = current
    route = (active.constraints if active else {"from_place": "上海"}) | changes
    if not invalid_route and city_name(route["from_place"]) == city_name(route.get("destination", "")):
        invalid_route.append("destination")
        note = "出发地和目的地须为不同城市。支持的城市为" + "、".join(CITIES) + "。"
        if active:
            changes = {**active.constraints, **changes}
    trip_id = None
    if active and not invalid_route:
        trip_id = active.id
        if any(value != active.constraints[k] for k, value in changes.items()):
            edit_trip(trip_id, Patch(expected_version=active.version, **changes), uid, db)
    if not trip_id:
        changes.setdefault("from_place", "上海")
        if not changes.get("date") and not invalid_route:
            require_module(db, uid, "calendar")
        missing = [s for s in _TRIP_SLOTS if s["field"] in invalid_route or
                   changes.get("budget_fen" if s["field"] == "budget" else s["field"]) is None]
        if missing:
            return Clarification(missing, {**changes, "new_trip": new_trip or bool(previous_id)}, note)
        # 新请求以会话、上一行程和初始条件标识。创建后即使查询重试也能取回已建行程。
        request_key = "/".join(str(v) for v in (ctx.session.id, previous_id, changes["from_place"],
                               changes["destination"], changes["date"], changes["arrive_by"], changes["budget_fen"]))
        trip = create_trip(Create(**changes, request_id=uuid5(NAMESPACE_URL, request_key).hex), uid, db)
        trip_id = trip["trip_id"]
    ctx.session.state = {**state, "scene_trip_id": trip_id}
    data = options(trip_id, uid, db)
    return "比较铁路和航空，票款与接驳估价分别列示。", data, [
        (i["offer_ref"], i["service_no"]) for i in data["options"]
        if i["variant"] == "standard" or i["variant"].startswith("scheduled.")]


def turn(ctx, text):
    if "生日" in text or (ctx.session.state or {}).get("birthday_clarify"):
        if reply := _birthday_turn(ctx, text):
            return reply
    domain = intent(text)
    if domain == "life_order":
        return _recent_order(ctx, text)
    pending = (ctx.session.state or {}).get("scene_clarify")
    if not domain and not pending and (ctx.session.state or {}).get("scene_domain") == "travel":
        if re.fullmatch(r"(?:把|将)?(?:到场|到会场|到达|截止|时限|预算|日期|时间|改为|改成|推迟到|提前到).{0,24}", text) and (
                _time(text) or _budget(text) is not None or parse_date(text, clock.now())):
            domain = "travel"
    if domain or pending:
        bank_intent = rule_intent(text).intent
        if bank_intent in {"card", "balance", "transfer", "credit_line_change"}:
            return None
        if re.search(r"流水|消费记录|交易明细|重复扣|(?:上月|上个月|去年|过去).{0,12}(?:花|支出|消费|付了)", text):
            return None
    if not domain and pending and _answers_scene(pending, text):
        domain = pending["domain"]
    if not domain:
        return None
    pending = pending if pending and pending["domain"] == domain else None
    manual_value = None
    if pending:
        explicit_time = _time(text) if domain == "food" else parse_date(text, clock.now())
        if not explicit_time:
            manual_value = pending.get("manual_value")
        # 旧会话和日历手填卡只存过原话，仍从原话补回行程条件。
        if domain != "travel" or pending.get("manual") or "known" not in pending:
            text = pending["text"] + "，" + text
    return _query(ctx, domain, text, manual_value, pending)


def _answers_scene(pending, text):
    from ..tools.automation import category_of

    if re.search(r"转账|账单|余额|理财|挂失|密码", text):
        return False
    if re.search(r"\d", text):
        return True
    if pending["domain"] == "shop":
        return bool(category_of(text))
    if pending["domain"] == "travel":
        return bool(parse_date(text, clock.now()) or re.search(r"去|从|改成|改为|天后", text)
                    or ({"destination", "from_place"}.intersection(pending.get("missing", []))
                        and re.fullmatch(r"[\u4e00-\u9fff]{2,5}", text)))
    return False


def _gap(ctx, domain, detail):
    module = detail["ref"]
    card = {"type": "mcp_gap", "module": module, "required": module != "calendar",
            "scene": domain, "text": detail["message"]}
    if module == "calendar":
        if domain == "food":
            slot = _slot("deliver_before", "收餐截止时间", "12:30", "12:40", "13:00")
            kind = "time"
        else:
            slot = _slot("date", "出差日期", *((clock.now().date() + timedelta(days=d)).isoformat() for d in (1, 3, 7)))
            kind = "date"
        label = slot["label"]
        card.update(text=f"日历服务未连接，请填写{label}。", manual={"input": kind, "label": label}, missing=[slot])
    ctx.cards.append(card)
    return card["text"]


def _query(ctx, domain, text, manual_value=None, pending=None):
    try:
        result = _read(ctx, domain, text, manual_value, pending)
    except HTTPException as ex:
        if isinstance(ex.detail, dict) and ex.detail.get("code") == "MODULE_DISCONNECTED":
            state = dict(ctx.session.state or {})
            state.pop("scene_clarify", None)
            if ex.detail["ref"] == "calendar":
                state["scene_clarify"] = {**(pending or {}), "domain": domain, "text": text[:500], "manual": True}
            ctx.session.state = {**state, "scene_domain": domain, "scene_choices": {}}
            return _gap(ctx, domain, ex.detail)
        message = ex.detail.get("message", "请重新查询") if isinstance(ex.detail, dict) else str(ex.detail)
        ctx.cards.append(notice_card(message, "warning") | {"scene": domain})
        return message
    state = dict(ctx.session.state or {})
    state.pop("scene_clarify", None)
    if isinstance(result, Clarification):
        state["scene_clarify"] = {"domain": domain, "text": text[:500], "manual_value": manual_value,
                                  "known": result.known, "missing": [s["field"] for s in result.missing]}
        ctx.session.state = {**state, "scene_choices": {}, "scene_domain": domain}
        ctx.cards.append({**clarify_card(result.question, []), "scene": domain, "scene_data": {},
                          "missing": result.missing})
        return result.question
    prompt, data, choices = result
    state["scene_choices"] = {k: label for k, label in choices}
    state["scene_domain"] = domain
    ctx.session.state = state
    options = [{"label": label, "selection": {"type": "scene_pick", "ref": k}} for k, label in choices]
    ctx.cards.append({**clarify_card(prompt, options), "scene": domain, "scene_data": data or {}})
    return prompt


def manual_time(ctx, selected):
    pending = (ctx.session.state or {}).get("scene_clarify") or {}
    if not pending.get("manual") or selected.get("module") != "calendar":
        return "这次手填请求已失效，请重新查询。"
    value = selected.get("value")
    pattern = r"(?:[01]\d|2[0-3]):[0-5]\d" if pending["domain"] == "food" else r"\d{4}-\d{2}-\d{2}"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        return "请填写有效的日期或时间。"
    if pending["domain"] == "travel" and not parse_date(value, clock.now()):
        return "请填写有效的出差日期。"
    return _query(ctx, pending["domain"], pending["text"], value, pending)


def selection(ctx, selected):
    state = ctx.session.state or {}
    item = selected.get("ref")
    label = state.get("scene_choices", {}).get(item) if isinstance(item, str) else None
    if not label:
        return "该候选已失效，请重新查询。"
    try:
        require_module(ctx.db, ctx.user_id, state["scene_domain"])
    except HTTPException as e:
        return _gap(ctx, state["scene_domain"], e.detail)
    ctx.cards.append(notice_card("已选中" + label + "，请在本场景中核实规格、资料及办理条件。") |
                     {"scene": state["scene_domain"], "selected_ref": selected["ref"]})
    return "已选中" + label + "。"
