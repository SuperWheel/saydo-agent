"""Tool contracts and validation for the JSON Schema subset used by this catalog."""
from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
import re


def field(kind: str, description: str, **options) -> dict:
    return {"type": kind, "description": description, **options}


def object_schema(fields: dict) -> dict:
    properties = deepcopy(fields)
    required = [name for name, spec in properties.items() if not spec.pop("optional", False)]
    return {"type": "object", "properties": properties, "required": required,
            "additionalProperties": False}


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    purpose: str
    trigger: str
    utterance: str
    inputs: dict
    outputs: dict
    example: dict
    run: Callable[[dict], dict]
    sources: list[str]
    handoff: str
    permission: str
    fallback: str

    @property
    def service(self):
        return self.name.split(".", 1)[0]


class InvalidArguments(ValueError):
    """Recoverable input validation or fixture-domain error."""


def validate(value, schema, path):
    kind = schema.get("type")
    types = {"string": str, "boolean": bool, "integer": int, "number": (int, float),
             "object": dict, "array": list, "null": type(None)}
    kinds = kind if isinstance(kind, list) else [kind]
    if kind is not None and not any(isinstance(value, types[k]) and
            (k not in ("integer", "number") or not isinstance(value, bool)) for k in kinds):
        raise InvalidArguments(f"{path} 需要 {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise InvalidArguments(f"{path} 可选值为 {schema['enum']}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", ()):
            if key not in value:
                raise InvalidArguments(f"{path} 缺少 {key}")
        for key, child in value.items():
            if key in props:
                validate(child, props[key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                raise InvalidArguments(f"{path} 不接受 {key}")
            elif isinstance(schema.get("additionalProperties"), dict):
                validate(child, schema["additionalProperties"], f"{path}.{key}")
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", float("inf")):
            raise InvalidArguments(f"{path} 列表长度超出范围")
        for index, child in enumerate(value):
            validate(child, schema.get("items", {}), f"{path}[{index}]")
    elif isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", float("inf")):
            raise InvalidArguments(f"{path} 文本长度超出范围")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise InvalidArguments(f"{path} 格式错误")
        try:
            if schema.get("format") == "date-time" and datetime.fromisoformat(value).tzinfo is None:
                raise ValueError
            if schema.get("format") == "date":
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
        except (ValueError, OverflowError) as exc:
            raise InvalidArguments(f"{path} 需要有效的 {schema['format']}") from exc
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not isfinite(value):
            raise InvalidArguments(f"{path} 必须为有限数值")
        if not schema.get("minimum", float("-inf")) <= value <= schema.get("maximum", float("inf")):
            raise InvalidArguments(f"{path} 数值超出范围")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            raise InvalidArguments(f"{path} 小于允许范围")
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            raise InvalidArguments(f"{path} 大于允许范围")


def invoke(tool: Tool, arguments: dict) -> dict:
    validate(arguments, object_schema(tool.inputs), "arguments")
    try:
        output = tool.run(deepcopy(arguments))
    except (ValueError, OverflowError) as exc:
        raise InvalidArguments(str(exc) or tool.fallback) from exc
    try:
        validate(output, object_schema(tool.outputs), "result")
    except InvalidArguments as exc:
        raise RuntimeError(f"{tool.name} 返回值与 schema 不符: {exc}") from exc
    return output
