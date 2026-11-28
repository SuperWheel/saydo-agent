"""Shared authoring helpers for self-contained calendar and ground-transfer demos."""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from inspect import signature

from .spec import Tool, field


TZ = timezone(timedelta(hours=8))


def instant(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError
        return dt.astimezone(TZ)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("时刻须为带时区的 ISO 日期时间，如 2026-12-01T13:00:00+08:00") from None


def day(value):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() != value:
            raise ValueError
        return result
    except (ValueError, TypeError):
        raise ValueError("请使用 YYYY-MM-DD 格式并填写有效日期") from None


def shift(value, minutes):
    return (instant(value) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def minutes(start, end):
    return int((instant(end) - instant(start)).total_seconds() // 60)


def data_field(kind, description, sample, **limits):
    return field(kind, description, **limits), sample


def register(collection, namespace, fields, sources, permission, fallback):
    """Rows describe a single operator. Parameter names bind its input contract."""

    def add(slug, title, purpose, utterance, result_fields, fn, handoff, *, sample=None, trigger=None):
        names = list(signature(fn).parameters)
        outputs = result_fields.split()
        examples = {name: fields[name][1] for name in names}
        examples.update(sample or {})
        prerequisites = "、".join(names)
        use_case = trigger or f"需要{title}，且已有 {prerequisites} 可供本地计算时。"
        result_schema = {key: deepcopy(fields[key][0]) for key in outputs}
        # Input bounds limit user requests. Derived gaps and durations may be larger.
        for schema in result_schema.values():
            if schema["type"] == "integer":
                schema.pop("maximum", None)
                if schema.get("minimum", 0) < 0:
                    schema.pop("minimum", None)

        def run(args):
            value = fn(**args)
            if len(outputs) == 1:
                return {outputs[0]: deepcopy(value)}
            return deepcopy(dict(zip(outputs, value, strict=True)))

        collection.append(
            Tool(
                name=f"{namespace}.{slug}",
                title=title,
                purpose=purpose,
                trigger=use_case,
                utterance=utterance,
                inputs={k: fields[k][0] for k in names},
                outputs=result_schema,
                example=examples,
                run=run,
                sources=list(sources),
                handoff=handoff,
                permission=permission,
                fallback=fallback,
            )
        )

    return add
