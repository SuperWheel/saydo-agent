"""真实模型回归集：统计意图准确率（该调的工具调没调）和出卡正确率（该出的卡片出没出，只看出卡这一步，原名任务成功率）。

用法：`make eval-llm`，或 `uv run python scripts/llm_eval.py transfer-`（只跑 id 含 transfer- 的用例）。
用例在 evals/regression.yaml。使用临时数据库，每条用例前重置演示数据。意图准确率低于 90% 时退出码为 1。
用例可选字段 `reply_has`（字符串或列表）：回复必须包含的关键词，缺一个就算出卡不正确（如他人账户必须说明「本人」）。
用例可选字段 `holdings`：按 `[产品代码, 买入金额（分）, 几天前买入]` 列出为演示用户追加的理财持仓。
`valid_risk_profile` 和 `funded_wish_pot` 可为该用例准备有效测评和已有余额的心愿罐。
`setup_wealth_budget` 指定首轮理财推荐卡必须具有的预算字段，预算有缺项时还须返回预算追问。
"""

import os
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CASES = ROOT / "evals" / "regression.yaml"
TARGET = 0.9
MAX_REPLY = 60  # 提示词要求回复不超过 60 字
WEALTH_BUDGET_FIELDS = {"amount_fen", "retain_fen", "need_on"}


def _as_list(v) -> list[str]:
    return [str(x) for x in (v if isinstance(v, list) else [v])]


def _add_holdings(holdings: list[list]) -> None:
    from app.clock import now
    from app.core_mock import wealth as wm
    from app.db import new_session
    from app.models import WealthHolding, WealthProduct

    today = now()
    with new_session() as db:
        for code, amount, days_ago in holdings:
            product = db.get(WealthProduct, code)
            if product is None:
                raise ValueError(f"持仓夹具中的产品代码不存在：{code}")
            at = today - timedelta(days=days_ago)
            fee = wm.bp_of(amount, product.sub_fee_bp)
            units_c = wm.units_for(amount - fee, wm.nav_at(product.nav_model, product.inception_on, at.date()))
            db.add(WealthHolding(
                user_id=1, product_code=code, principal_fen=amount, purchased_at=at, units_c=units_c,
                matures_on=(at + timedelta(days=product.term_days)).date() if product.term_days else None,
            ))
        db.commit()


def _prepare_case(case: dict, user_id: int) -> None:
    from sqlalchemy import select

    from app.clock import now
    from app.core_mock.wealth import PROFILE_VALID_DAYS
    from app.db import new_session
    from app.models import Account, RiskProfile
    from app.tools.automation import pot_lock
    from app.tools.wealth import latest_profile

    with new_session() as db:
        if case.get("valid_risk_profile"):
            seed_profile = latest_profile(db, user_id)
            assessed_at = now()
            db.add(RiskProfile(user_id=user_id, level=seed_profile.level, score=seed_profile.score,
                               answers=seed_profile.answers, version=seed_profile.version, assessed_at=assessed_at,
                               expires_at=assessed_at + timedelta(days=PROFILE_VALID_DAYS)))
        if case.get("funded_wish_pot"):
            debit_id = db.scalars(select(Account.id).where(Account.user_id == user_id, Account.kind == "debit")).one()
            # 只为临时库准备一个有余额的罐，保持账本配平。
            pot_lock(db, {"from_account_id": debit_id, "amount_fen": 100_000, "purpose": "送礼"},
                     idempotency_key="eval-wish-pot", user_id=user_id)
        db.commit()


def _wealth_budget_matches(cards: list[dict], fields: set[str]) -> bool:
    return any(card["type"] == "wealth_recommend" and set(card["budget"]) == fields
               and bool(card.get("needs_budget")) == bool(WEALTH_BUDGET_FIELDS - fields) for card in cards)


def main() -> int:
    os.environ["PAYMENT_AGREEMENT_PRESIGNED"] = "true"
    tmp = tempfile.mkdtemp()
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/eval.db"
    # 同一个企业微信机器人只能有一个长连接：评测时不连，免得把正在演示的后端踢下线
    os.environ["WECOM_BOT_ID"] = os.environ["WECOM_BOT_SECRET"] = ""
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    s = get_settings()
    if not s.llm_ready:
        print(f"没有可用的模型配置：当前供应商是 {s.llm_provider}，请在仓库根目录 .env 里填写对应密钥")
        return 1
    cases = yaml.safe_load(CASES.read_text(encoding="utf-8"))["cases"]
    if len(sys.argv) > 1:
        cases = [c for c in cases if sys.argv[1] in c["id"]]
    print(f"模型：{s.llm_provider} / {s.llm_model}，{len(cases)} 条用例\n")

    rows, total, long_replies, n_workflow = [], 0.0, 0, 0
    with TestClient(create_app()) as c:
        if s.admin_password:  # 设了运营后台口令时，/dev 重置和 /admin 审计都要带口令
            c.headers["X-Admin-Password"] = s.admin_password
        for case in cases:
            seed_response = c.post("/dev/seed")
            if case.get("valid_risk_profile") or case.get("funded_wish_pot") or case.get("holdings"):
                seed_response.raise_for_status()
            if case.get("valid_risk_profile") or case.get("funded_wish_pot"):
                _prepare_case(case, s.demo_user_id)
            if case.get("holdings"):
                _add_holdings(case["holdings"])
            # 进入前人脸核身（模拟）：重置演示数据后旧的进入凭证失效，要重新拿
            c.headers["X-Entry-Token"] = c.post("/api/auth/entry-face", json={"value": "face-ok:entry"}).json()["token"]
            sid, t0 = None, time.perf_counter()
            setup_fields = case.get("setup_wealth_budget")
            setup_ok = True
            for turn, text in enumerate(case["say"]):
                r = c.post("/api/chat", json={"text": str(text), "session_id": sid}).json()
                sid = r["session_id"]
                if turn == 0 and setup_fields is not None:
                    setup_ok = _wealth_budget_matches(r["cards"], set(setup_fields))
                    setup_cards = [(x["type"], bool(x.get("needs_budget")), x.get("budget")) for x in r["cards"]]
                    print(f"{'✓' if setup_ok else '❌'} {case['id']} 铺垫轮（卡片、待补预算、预算值）{setup_cards}")
                    if not setup_ok:
                        print(f"     铺垫轮应返回 wealth_recommend，预算字段为 {setup_fields}")
                        break
            cost = time.perf_counter() - t0
            total += cost
            if not setup_ok:
                rows.append((case["id"], False, False))
                continue
            events = c.get(f"/admin/audit?trace_id={r['trace_id']}").json()
            tools = [e["payload"]["tool"] for e in events if e["event"] == "tool_call"]
            cards = ", ".join(f"{x['type']}/{x['level']}" if x["type"] == "confirm" else x["type"] for x in r["cards"]) or "无"
            want_tools, want_cards = _as_list(case["tool"]), _as_list(case["card"])
            missing = [k for k in _as_list(case["reply_has"]) if k not in r["reply"]["text"]] if case.get("reply_has") else []
            budget_incomplete = (setup_fields is not None and cards == "wealth_recommend"
                                 and cards in want_cards and not _wealth_budget_matches(r["cards"], WEALTH_BUDGET_FIELDS))
            task_ok = cards in want_cards and not missing and not budget_incomplete
            # 工作流（规则）轮次不调模型、不产生 tool_call 事件：卡片对了就说明走对了流程
            workflow = r["reply"]["source"] == "rule"
            intent_ok = any((t == "none" and not tools) or t in tools for t in want_tools) or (workflow and task_ok)
            n_workflow += workflow
            notes = [e["payload"]["problem"] for e in events if e["event"] == "grounding_failed"]
            notes += [f"模型报错 {e['payload']['error'][:80]}" for e in events if e["event"] == "llm_error"]
            rows.append((case["id"], intent_ok, task_ok))
            mark = "✅" if intent_ok and task_ok else "❌"
            print(f"{mark} {case['id']:<12} {cost:4.1f}s  工具 {tools or '无'}  卡片 {cards}  （{r['reply']['source']}）")
            if not intent_ok:
                print(f"     意图不对：应调用 {' / '.join(want_tools)}")
            if cards not in want_cards:
                print(f"     卡片不对：应为 {' / '.join(want_cards)}")
            if budget_incomplete:
                print("     卡片不对：末轮理财预算应已补齐并完成筛选")
            if missing:
                print(f"     回复缺少：{'、'.join(missing)}")
            if notes:
                print(f"     ⚠️ {'；'.join(notes)}")
            if not (intent_ok and task_ok):
                print(f"     回复：{r['reply']['text']}")
            elif r["reply"]["source"] == "llm" and len(r["reply"]["text"]) > MAX_REPLY:  # 模板回复不受提示词字数要求约束
                long_replies += 1
                print(f"     📏 回复 {len(r['reply']['text'])} 字：{r['reply']['text']}")

    n = len(rows)
    intent = sum(r[1] for r in rows) / n
    task = sum(r[2] for r in rows) / n
    print(f"\n意图准确率 {intent:.0%}（{sum(r[1] for r in rows)}/{n}，目标 ≥ {TARGET:.0%}）  "
          f"出卡正确率 {task:.0%}（{sum(r[2] for r in rows)}/{n}）  平均每条 {total / n:.1f} 秒  "
          f"模型回复超 {MAX_REPLY} 字 {long_replies} 条  走工作流（不调模型）{n_workflow} 条")
    return 0 if intent >= TARGET else 1


if __name__ == "__main__":
    raise SystemExit(main())
