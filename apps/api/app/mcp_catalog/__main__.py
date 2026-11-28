"""python -m app.mcp_catalog --help"""
import argparse
import json
import sys

from . import catalog


def main():
    parser = argparse.ArgumentParser(description="言行 SayDo · 六项模拟 MCP 工具目录")
    commands = parser.add_subparsers(dest="command", required=True)
    for cmd in ("list", "search"):
        sub = commands.add_parser(cmd)
        if cmd == "search":
            sub.add_argument("query")
        sub.add_argument("--service", choices=catalog.SERVICES)
        sub.add_argument("--case", dest="case_id", metavar="A01–A20")
        sub.add_argument("--offset", type=int, default=0)
        sub.add_argument("--limit", type=int, default=100)
    commands.add_parser("schema").add_argument("name")
    sub = commands.add_parser("call")
    sub.add_argument("name")
    args = sub.add_mutually_exclusive_group(required=True)
    args.add_argument("--args", help="JSON 对象；传 - 时从 stdin 读取 UTF-8 JSON")
    args.add_argument("--example", action="store_true", help="执行该工具入库的样例参数")
    commands.add_parser("demo")
    commands.add_parser("verify")
    commands.add_parser("build")
    opts = parser.parse_args()
    try:
        if opts.command in ("list", "search"):
            result = catalog.listing(opts.service, getattr(opts, "query", ""), opts.offset, opts.limit,
                                     case_id=opts.case_id)
        elif opts.command == "schema":
            result = catalog.describe(opts.name)
        elif opts.command == "call":
            if opts.example:
                params = catalog.describe(opts.name)["example_input"]
            else:
                params = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") if opts.args == "-" else opts.args)
            result = catalog.call(opts.name, params)
        elif opts.command == "build":
            result = {"database": str(catalog.build())}
        elif opts.command == "verify":
            from .demo import demonstrate
            result = {**catalog.verify(), "chains": list(demonstrate())}
        else:
            from .demo import demonstrate
            result = demonstrate()
    except (ValueError, catalog.UnknownTool) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
