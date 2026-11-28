"""四个模拟场景的只读对话入口，业务卡和 HTTP 页面共用领域查询。"""
import re
from datetime import datetime, time, timedelta
from decimal import Decimal

from fastapi import HTTPException

from .. import clock
from ..cards import clarify_card, notice_card
from ..nlu import rule_intent
from ..nlu.when import parse_date
from . import calendar
from .common import connection, require_module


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


def _read(ctx, domain, text):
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
        return "选择商品后可以核对尺码、库存和运费。", data, [(i["sku"], i["name"]) for i in data["items"]]
    if domain == "food":
        from .commerce import food_menu
        day = clock.now().date()
        advance = re.search(r"提前\s*(\d+)\s*分钟", text)
        if not cutoff and connection(db, uid, "calendar").connected:
            es = calendar.events(db, uid, "meal", datetime.combine(day, time.min), datetime.combine(day, time.max))
            cutoff = datetime.fromisoformat(es[0]["start_at"]).time() if es else None
        if budget is None or cutoff is None:
            return "请补充午餐预算和最晚送达时间，例如 40 元、12:30。", None, []
        deadline = datetime.combine(day, cutoff) - timedelta(minutes=int(advance[1]) if advance else 0)
        data = food_menu(db, uid, "office", budget, deadline)
        return "按含配送费总价和送达时间选餐。", data, [(i["item_ref"], i["name"]) for i in data["eligible"]]
    from .travel import Create, create_trip, options
    day = parse_date(text, clock.now())
    if day is None:
        delta = re.search(r"(\d+|[一二两三四五六七八九])天后", text)
        if delta:
            val = delta[1]
            day = clock.now().date() + timedelta(days=int(val) if val.isdigit() else
                (2 if val == "两" else "一二三四五六七八九".index(val) + 1))
    place = re.search(r"(?:去|到)([\u4e00-\u9fff]{2,8}?)(?:出差|开会|，|。|\s)", text)
    if not (place and day and cutoff and budget):
        return "请提供出差目的地、日期、到场时限及预算，例如三天后去杭州出差，14:00 到会场，预算 380 元。", None, []
    origin = re.search(r"从([\u4e00-\u9fff]{2,6}?)(?:出发|去|到)", text)
    trip = create_trip(Create(from_place=origin[1] if origin else "上海", destination=place[1], date=day,
                        arrive_by=cutoff.strftime("%H:%M"), budget_fen=budget, request_id=ctx.trace_id), uid, db)
    data = options(trip["trip_id"], uid, db)
    return "比较铁路和航空，票款与接驳估价分别列示。", data, [
        (i["offer_ref"], i["service_no"]) for i in data["options"] if i["variant"] == "standard"]


def turn(ctx, text):
    if "生日" in text or (ctx.session.state or {}).get("birthday_clarify"):
        if reply := _birthday_turn(ctx, text):
            return reply
    domain = intent(text)
    pending = (ctx.session.state or {}).get("scene_clarify")
    if domain or pending:
        bank_intent = rule_intent(text).intent
        if bank_intent in {"card", "balance", "transfer", "credit_line_change"}:
            return None
        if re.search(r"流水|消费记录|交易明细|重复扣|(?:上月|上个月|去年|过去).{0,12}(?:花|支出|消费|付了)", text):
            return None
    if not domain and pending and (re.search(r"\d|午餐|鞋|出差", text) and
                                   not re.search(r"转账|账单|余额|理财|挂失|密码", text)):
        domain = pending["domain"]
        text = pending["text"] + "，" + text
    if not domain:
        return None
    try:
        prompt, data, choices = _read(ctx, domain, text)
    except HTTPException as ex:
        message = ex.detail.get("message", "请重新查询") if isinstance(ex.detail, dict) else str(ex.detail)
        ctx.cards.append(notice_card(message, "warning") | {"scene": domain})
        return message
    state = dict(ctx.session.state or {})
    state.pop("scene_clarify", None)
    if data is None:
        state["scene_clarify"] = {"domain": domain, "text": text[:500]}
    state["scene_choices"] = {k: label for k, label in choices}
    state["scene_domain"] = domain
    ctx.session.state = state
    options = [{"label": label, "selection": {"type": "scene_pick", "ref": k}} for k, label in choices]
    ctx.cards.append({**clarify_card(prompt, options), "scene": domain, "scene_data": data or {}})
    return prompt


def selection(ctx, selected):
    state = ctx.session.state or {}
    item = selected.get("ref")
    label = state.get("scene_choices", {}).get(item) if isinstance(item, str) else None
    if not label:
        return "该候选已失效，请重新查询。"
    try:
        require_module(ctx.db, ctx.user_id, state["scene_domain"])
    except HTTPException as e:
        return e.detail["message"]
    ctx.cards.append(notice_card("已选中" + label + "，请在本场景中核实规格、资料及办理条件。") |
                     {"scene": state["scene_domain"], "selected_ref": selected["ref"]})
    return "已选中" + label + "。"
