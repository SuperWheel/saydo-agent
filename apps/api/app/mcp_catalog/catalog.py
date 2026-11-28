"""Read-only SQLite discovery and execution of explicitly registered local functions."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from functools import cache
from importlib import import_module
import json
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile

from .spec import Tool, invoke, object_schema

DATABASE = Path(__file__).with_name("catalog.sqlite3")
SERVICES = ("calendar", "map", "travel", "food", "shop", "utility")


class UnknownTool(LookupError):
    pass


@cache
def registry() -> dict[str, Tool]:
    tools = {}
    for service in SERVICES:
        entries = import_module(f".{service}_tools", __package__).TOOLS
        for tool in entries:
            if not re.fullmatch(rf"{service}\.[a-z][a-z0-9_]*", tool.name) or tool.name in tools:
                raise ValueError(f"工具名重复或格式错误: {tool.name}")
            tools[tool.name] = tool
    return tools


def _record(tool):
    return dict(name=tool.name, service=tool.service, title=tool.title, purpose=tool.purpose,
                trigger=tool.trigger, utterance=tool.utterance, input_schema=object_schema(tool.inputs),
                output_schema=object_schema(tool.outputs), example_input=tool.example,
                example_output=invoke(tool, tool.example), sources=tool.sources, handoff=tool.handoff,
                permission=tool.permission, fallback=tool.fallback)


JSON_FIELDS = {"input_schema", "output_schema", "example_input", "example_output", "sources"}


def _open(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def build(path=DATABASE):
    from .case_index import CASE_TITLES, case_ids

    path = Path(path)
    with NamedTemporaryFile(prefix=".mcp-", suffix=".sqlite3", dir=path.parent, delete=False) as stage:
        candidate = Path(stage.name)
    try:
        with closing(sqlite3.connect(candidate)) as db, db:
            db.executescript("""
                PRAGMA foreign_keys=ON;
                PRAGMA user_version=2;
                CREATE TABLE tools(
                    name TEXT PRIMARY KEY, service TEXT NOT NULL, title TEXT NOT NULL,
                    purpose TEXT NOT NULL, trigger TEXT NOT NULL, utterance TEXT NOT NULL,
                    input_schema TEXT NOT NULL, output_schema TEXT NOT NULL,
                    example_input TEXT NOT NULL, example_output TEXT NOT NULL,
                    sources TEXT NOT NULL, handoff TEXT NOT NULL, permission TEXT NOT NULL,
                    fallback TEXT NOT NULL, UNIQUE(service,title)
                );
                CREATE INDEX tools_service ON tools(service);
                CREATE TABLE cases(case_id TEXT PRIMARY KEY, title TEXT NOT NULL);
                CREATE TABLE tool_cases(
                    name TEXT NOT NULL REFERENCES tools(name),
                    case_id TEXT NOT NULL REFERENCES cases(case_id),
                    PRIMARY KEY(name,case_id)
                );
                CREATE INDEX tool_cases_by_case ON tool_cases(case_id,name);
                CREATE VIEW service_counts AS SELECT service,count(*) AS tool_count
                    FROM tools GROUP BY service;
            """)
            db.executemany("INSERT INTO cases VALUES (?,?)", sorted(CASE_TITLES.items()))
            for name, tool in sorted(registry().items()):
                try:
                    record = _record(tool)
                    values = {k: json.dumps(v, ensure_ascii=False, allow_nan=False, sort_keys=True)
                              if k in JSON_FIELDS else v for k, v in record.items()}
                    db.execute("INSERT INTO tools VALUES (" +
                               ",".join(":" + k for k in values) + ")", values)
                    db.executemany("INSERT INTO tool_cases VALUES (?,?)",
                                   [(name, cid) for cid in case_ids(name)])
                except Exception as exc:
                    raise ValueError(f"无法构建 {name}: {exc}") from exc
        verify(candidate)
        candidate.replace(path)
    finally:
        candidate.unlink(missing_ok=True)
    return path


def _decode(row):
    return {key: json.loads(row[key]) if key in JSON_FIELDS else row[key] for key in row.keys()}


def _filter(service, query, case_id):
    conditions, values = [], []
    if service:
        conditions.append("service=?")
        values.append(service)
    if query:
        conditions.append("""instr(lower(name || ' ' || title || ' ' || purpose || ' ' ||
                          trigger || ' ' || utterance),lower(?)) > 0""")
        values.append(query)
    if case_id is not None:
        conditions.append("name IN (SELECT name FROM tool_cases WHERE case_id=?)")
        values.append(case_id)
    return (" WHERE " + " AND ".join(conditions) if conditions else ""), values


def listing(service=None, query=None, offset=0, limit=100, path=DATABASE, *, case_id=None):
    if service is not None and service not in SERVICES:
        raise ValueError("未知服务")
    if not 1 <= limit <= 600 or not 0 <= offset <= 2**63 - 1:
        raise ValueError("limit 须为 1–600，offset 须为非负的 64 位整数")
    if case_id is not None and not re.fullmatch(r"A(?:0[1-9]|1[0-9]|20)", case_id):
        raise ValueError("case_id 须为 A01–A20")
    clause, args = _filter(service, query, case_id)
    with closing(_open(path)) as db:
        total = db.execute("SELECT count(*) FROM tools" + clause, args).fetchone()[0]
        page = db.execute("SELECT service,name,title,purpose FROM tools" + clause +
                          " ORDER BY service,name LIMIT ? OFFSET ?", [*args, limit, offset])
        return {"total": total, "offset": offset, "items": [dict(r) for r in page]}


def describe(name, path=DATABASE):
    with closing(_open(path)) as db:
        row = db.execute("SELECT * FROM tools WHERE name=?", (name,)).fetchone()
        if row is None:
            raise UnknownTool(name)
        cases = db.execute("SELECT case_id FROM tool_cases WHERE name=? ORDER BY case_id", (name,))
        return {**_decode(row), "case_ids": [r["case_id"] for r in cases]}


def call(name, arguments):
    tool = registry().get(name)
    if tool is None:
        raise UnknownTool(name)
    result = invoke(tool, arguments)
    return {"tool": name, "simulated": True, "result": result, "handoff": tool.handoff}


def verify(path=DATABASE):
    from .case_index import CASE_TITLES, case_ids

    with closing(_open(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite 完整性检查失败")
        rows = {r["name"]: _decode(r) for r in db.execute("SELECT * FROM tools")}
        cases = dict(db.execute("SELECT case_id,title FROM cases"))
        links = {}
        for name, cid in db.execute("SELECT name,case_id FROM tool_cases"):
            links.setdefault(name, set()).add(cid)
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("验收用例外键校验失败")
    tools = registry()
    counts = Counter(t.service for t in tools.values())
    if counts != {s: 100 for s in SERVICES} or rows.keys() != tools.keys():
        raise ValueError(f"SQLite 与源码的工具清单不一致，或每项服务未达到 100: {counts}")
    expected_cases = {f"A{number:02}" for number in range(1, 21)}
    if cases != CASE_TITLES or cases.keys() != expected_cases or links.keys() != rows.keys():
        raise ValueError("A01–A20 映射不完整")
    if set().union(*links.values()) != expected_cases:
        raise ValueError("有验收用例没有可发现的工具")
    for name, tool in tools.items():
        if links[name] != set(case_ids(name)):
            raise ValueError(f"工具的验收用例映射与源码不一致: {name}")
        if _record(tool) != rows[name]:
            raise ValueError(f"数据库与当前样例或契约不一致: {name}")
        if any(not rows[name][key] for key in (
            "title", "purpose", "utterance", "trigger", "sources", "handoff", "permission", "fallback"
        )):
            raise ValueError(f"工具业务说明缺失: {name}")
    return {"services": dict(counts), "unique_names": len(rows), "examples_passed": len(rows),
            "acceptance_cases": len(cases), "mapped_tools": len(links)}
