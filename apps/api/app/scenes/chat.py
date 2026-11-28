"""四个模拟场景的只读对话入口，业务卡和 HTTP 页面共用领域查询。"""
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException

from .. import clock
from ..cards import clarify_card, notice_card
from ..nlu import rule_intent
from ..nlu.when import parse_date
from . import calendar
from .common import require_module


def intent(text):
    if any(x in text for x in ("生日", "纪念日", "心愿罐", "订蛋糕", "定时转账")):
        return None
    if re.search(r"点外卖|订外卖|午饭|午餐|外卖推荐", text):
        return "food"
    if re.search(r"网购|挑.{0,4}步行鞋|走路.{0,6}运动鞋", text):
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
    m = re.search(r"(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)(?!\d)", text)
    return time(int(m[1]), int(m[2])) if m else None


_DATE_WORDS = r"[\d零〇一二两三四五六七八九十年月日号下个本这周末星期礼拜今天明后/-]+"
_MONEY_WORDS = r"[￥¥]?[\d零〇一二两三四五六七八九十百千万.]+(?:块钱|块|元)?"
_BIRTHDAY_BUDGET = re.compile(rf"(?:(?:礼物)?预算(?:是|为)?|不超过|最多)\s*({_MONEY_WORDS})|({_MONEY_WORDS})(?:以内|左右)"
                             r"|([￥¥]?[\d零〇一二两三四五六七八九十百千万.]+(?:块钱|块|元))")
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
    missing = [label for key, label in (("day", "具体日期"), ("budget", "礼物预算")) if not data.get(key)]
    if not missing and data.get("gift"):
        ctx.session.state = state
        request = f"{data['day']}{data.get('person', '')}生日，{data['gift']}，预算{data['budget']}"
        return planner.create_plan(ctx, request, None)[0]
    prompt = "请告诉我" + "和".join(missing) + "。" if missing else "想准备什么礼物？可以说“帮我订束花”。"
    ctx.session.state = {**state, "birthday_clarify": data}
    ctx.cards.append(clarify_card(prompt, []))
    return prompt


def _shop_preference(text):
    if match := re.search(r"(?:用途[是为：:]?|用于|用来|适合)\s*([^，、。；,]+?)(?:的(?:运动鞋|步行鞋|鞋)|[，、。；,]|$)", text):
        return match[1].strip()
    if "通勤" in text:
        return "通勤"
    if any(word in text for word in ("步行", "走路", "健步")):
        return "日常步行"
    return None


def _read(ctx, domain, text, manual_value=None):
    db, uid = ctx.db, ctx.user_id
    require_module(db, uid, domain)
    budget = _budget(text)
    cutoff = _time(text)
    if domain == "utility":
        from .utility_provider import accounts
        data = {"items": accounts(uid)}
        return "选择已绑定的后付户或预付电表。", data, [(i["household_ref"], i["masked_label"]) for i in data["items"]]
    if domain == "shop":
        from .commerce import shop_options
        from ..core_mock.shops import CATEGORY_LABELS
        kind = "shoes" if "鞋" in text else next((k for k, v in CATEGORY_LABELS.items() if v in text), None)
        if not kind:
            return "想网购哪类商品？例如步行鞋。", None, []
        data = shop_options(db, uid, kind, budget, text)
        data.update(category=kind, max_fen=budget, preference=_shop_preference(text))
        return "选择商品后可以核对尺码、库存和运费。", data, [(i["sku"], i["name"]) for i in data["items"]]
    if domain == "food":
        from .commerce import food_menu
        day = clock.now().date()
        advance = re.search(r"提前\s*(\d+)\s*分钟", text)
        if manual_value:
            cutoff = time.fromisoformat(manual_value)
            advance = None  # 手填的是最终收餐截止，无需再扣提前量。
        source = "manual" if cutoff else "calendar"
        if not cutoff:
            es = calendar.events(db, uid, "meal", datetime.combine(day, time.min), datetime.combine(day, time.max))
            cutoff = datetime.fromisoformat(es[0]["start_at"]).time() if es else None
        if budget is None and cutoff is not None:
            return "请补充午餐预算，例如 40 元。", None, []
        if cutoff is None:
            return "请补充午餐预算和最晚送达时间，例如 40 元、12:30。", None, []
        deadline = datetime.combine(day, cutoff) - timedelta(minutes=int(advance[1]) if advance else 0)
        data = food_menu(db, uid, "office", budget, deadline)
        data["deadline_source"] = source
        return "按含配送费总价和送达时间选餐。", data, [(i["item_ref"], i["name"]) for i in data["eligible"]]
    return _travel(ctx, text, manual_value, cutoff, budget)


def _travel(ctx, text, manual_value, cutoff, budget):
    from .travel import Create, Patch, _trip, create_trip, edit_trip, options

    db, uid = ctx.db, ctx.user_id
    day = date.fromisoformat(manual_value) if manual_value else parse_date(text, clock.now())
    if day is None:
        delta = re.search(r"(\d+|[一二两三四五六七八九])天后", text)
        if delta:
            val = delta[1]
            day = clock.now().date() + timedelta(days=int(val) if val.isdigit() else
                (2 if val == "两" else "一二三四五六七八九".index(val) + 1))
    place = re.search(r"(?:去|到)(?!会场)([\u4e00-\u9fff]{2,8}?)(?:出差|开会|，|。|\s)", text)
    origin = re.search(r"从([\u4e00-\u9fff]{2,6}?)(?:出发|去|到)", text)
    state = ctx.session.state or {}
    previous_id = state.get("scene_trip_id")
    changes = {key: value for key, value in (
        ("destination", place[1] if place else None), ("from_place", origin[1] if origin else None),
        ("date", day.isoformat() if day else None), ("arrive_by", cutoff.strftime("%H:%M") if cutoff else None),
        ("budget_fen", budget)) if value is not None}
    trip_id = None
    if previous_id and not re.search(r"另一次|另一个行程|新行程|再去|另外", text):
        current = _trip(db, uid, previous_id)
        same_route = all(changes[k] == current.constraints[k] for k in ("date", "destination", "from_place") if k in changes)
        if same_route or re.search(r"改[为成到期]|改一下|调整", text):
            trip_id = previous_id
            if any(value != current.constraints[k] for k, value in changes.items()):
                edit_trip(trip_id, Patch(expected_version=current.version, **changes), uid, db)
    if not trip_id:
        if not day:
            require_module(db, uid, "calendar")
        if not (place and day and cutoff and budget):
            return "请提供出差目的地、日期、到场时限及预算，例如三天后去杭州出差，14:00 到会场，预算 380 元。", None, []
        # 新请求以会话、上一行程和初始条件标识。创建后即使查询重试也能取回已建行程。
        start = changes.setdefault("from_place", "上海")
        request_key = f"{ctx.session.id}/{previous_id}/{start}/{place[1]}/{day}/{cutoff}/{budget}"
        trip = create_trip(Create(**changes, request_id=uuid5(NAMESPACE_URL, request_key).hex), uid, db)
        trip_id = trip["trip_id"]
    ctx.session.state = {**state, "scene_trip_id": trip_id}
    data = options(trip_id, uid, db)
    return "比较铁路和航空，票款与接驳估价分别列示。", data, [
        (i["offer_ref"], i["service_no"]) for i in data["options"] if i["variant"] == "standard"]


def turn(ctx, text):
    if "生日" in text or (ctx.session.state or {}).get("birthday_clarify"):
        if reply := _birthday_turn(ctx, text):
            return reply
    domain = intent(text)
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
    manual_value = None
    if pending and domain == pending["domain"] and pending.get("manual_value"):
        # 手填后仍缺预算等条件，用户带场景名补充时也沿用刚填写的时间。
        explicit_time = _time(text) if domain == "food" else parse_date(text, clock.now())
        if not explicit_time:
            manual_value = pending["manual_value"]
            text = pending["text"] + "，" + text
    elif not domain and pending and (re.search(r"\d|午餐|鞋|出差", text) and
                                   not re.search(r"转账|账单|余额|理财|挂失|密码", text)):
        domain = pending["domain"]
        text = pending["text"] + "，" + text
        manual_value = pending.get("manual_value")
    if not domain:
        return None
    return _query(ctx, domain, text, manual_value)


def _gap(ctx, domain, detail):
    module = detail["ref"]
    card = {"type": "mcp_gap", "module": module, "required": module != "calendar",
            "scene": domain, "text": detail["message"]}
    if module == "calendar":
        label, kind = ("收餐截止时间", "time") if domain == "food" else ("出差日期", "date")
        card.update(text=f"日历服务未连接，请填写{label}。", manual={"input": kind, "label": label})
    ctx.cards.append(card)
    return card["text"]


def _query(ctx, domain, text, manual_value=None):
    try:
        prompt, data, choices = _read(ctx, domain, text, manual_value)
    except HTTPException as ex:
        if isinstance(ex.detail, dict) and ex.detail.get("code") == "MODULE_DISCONNECTED":
            state = dict(ctx.session.state or {})
            state.pop("scene_clarify", None)
            if ex.detail["ref"] == "calendar":
                state["scene_clarify"] = {"domain": domain, "text": text[:500], "manual": True}
            ctx.session.state = {**state, "scene_domain": domain, "scene_choices": {}}
            return _gap(ctx, domain, ex.detail)
        message = ex.detail.get("message", "请重新查询") if isinstance(ex.detail, dict) else str(ex.detail)
        ctx.cards.append(notice_card(message, "warning") | {"scene": domain})
        return message
    state = dict(ctx.session.state or {})
    state.pop("scene_clarify", None)
    if data is None:
        state["scene_clarify"] = {"domain": domain, "text": text[:500], "manual_value": manual_value}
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
    return _query(ctx, pending["domain"], pending["text"], value)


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
