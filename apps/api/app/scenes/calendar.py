"""本人演示日历及可重复扫描的生日、入账事件。"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from .. import clock
from ..core_mock.seed import calendar_flag
from ..flags import get_flag
from ..models import Account, Transaction, User
from .common import RequestRecord, connection, fail, iso, lock_user, remember, require_module


def _events(db, uid, purpose, day):
    # 每日午间会议；出差会议只种一场；家庭生日在开户时确定的月、日每年重现。
    user = db.get(User, uid)
    seeded = None if user.created_at else get_flag(db, calendar_flag(uid)).get("seeded")
    created = date.fromisoformat(seeded) if seeded else (user.created_at or clock.now()).date()
    if purpose == "trip" and day != created + timedelta(days=3):
        return []
    occasion = created + timedelta(days=14)
    if purpose == "occasion" and (day.month, day.day) != (occasion.month, occasion.day):
        return []
    label, hour, minute = {"meal": ("午间会议", 12, 40), "trip": ("杭州出差会议", 14, 0),
                           "occasion": ("家人生日", 9, 0)}[purpose]
    start = datetime.combine(day, time(hour, minute))
    return [{"event_ref": f"event-{uid}-{purpose}-{day.isoformat()}", "start_at": iso(start),
             "end_at": iso(start + timedelta(hours=1)), "version": 1, "label": label,
             **({"destination_ref": "杭州会场"} if purpose == "trip" else {})}]


def events(db, uid, purpose, start, end):
    require_module(db, uid, "calendar")
    if start > end or (end - start).days > 93:
        fail(422, "INVALID_WINDOW", "请选择不超过 93 天的时间窗")
    return [e for days in range((end.date() - start.date()).days + 1)
            for e in _events(db, uid, purpose, start.date() + timedelta(days=days))
            if iso(start) <= e["start_at"] <= iso(end)]


def check_event(db, uid, event_ref, purpose="trip"):
    require_module(db, uid, "calendar")
    try:
        day = date.fromisoformat(event_ref[-10:])
    except (ValueError, TypeError):
        fail(404, "EVENT_NOT_FOUND", "日历事件不存在")
    for e in _events(db, uid, purpose, day):
        if e["event_ref"] == event_ref:
            return e
    fail(404, "EVENT_NOT_FOUND", "日历事件不存在")


def plan_reminders(db, uid):
    # 两个设备可能分别打开计划页和快进；查重标记与要返回的提醒在同一事务写入。
    user = lock_user(db, uid)
    reminders = []
    at = clock.now()
    if connection(db, uid, "calendar").connected:
        for event in events(db, uid, "occasion", at, at + timedelta(days=30)):
            if db.get(RequestRecord, (uid, "plan.reminder", event["event_ref"])) is None:
                reminders.append({"type": "birthday_reminder", "event_key": event["event_ref"],
                                  "kind": "birthday", "id": event["event_ref"], "at": event["start_at"],
                                  "text": "未来 30 天有家人生日，是否需要准备礼物？", "event": event,
                                  "chat_text": f"{event['start_at'][:10]}{event['label']}，帮我准备一下"})
    # 初始化之前的流水属于历史样本。开户后补入的工资即使跨过发薪日也应被发现。
    seeded = get_flag(db, calendar_flag(uid)).get("seeded")
    start = date.fromisoformat(seeded) if seeded else (user.created_at or at).date()
    seen = select(RequestRecord.request_id).where(RequestRecord.user_id == uid,
        RequestRecord.operation == "plan.reminder", RequestRecord.request_id == Transaction.txn_no).exists()
    wages = db.scalars(select(Transaction).join(Account).where(
        Account.user_id == uid, Transaction.category == "工资", Transaction.direction == "in",
        Transaction.status == "succeeded", Transaction.created_at >= datetime.combine(start, time.min),
        Transaction.created_at <= at, ~seen).order_by(Transaction.created_at, Transaction.id))
    for txn in wages:
        reminders.append({"type": "salary_reminder", "event_key": txn.txn_no,
                          "kind": "salary", "id": txn.txn_no, "at": iso(txn.created_at),
                          "text": "工资已到账，是否需要向生活费罐存入预算？"})
    for reminder in reminders:
        remember(db, uid, "plan.reminder", reminder["event_key"], {}, reminder)
    return reminders
