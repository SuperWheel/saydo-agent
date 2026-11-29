"""卡片模板。涉及资金的信息一律由服务端按真实参数渲染，不经过模型。"""

from .clock import now
from .money import fmt_yuan, to_capital

SOURCE_CORE = "核心系统（模拟）"


def balance_card(accounts: list[dict]) -> dict:
    total = sum(a["balance_fen"] for a in accounts)
    return {
        "type": "balance",
        "accounts": [{"name": a["name"], "tail": a["card_tail"], "balance": fmt_yuan(a["balance_fen"])} for a in accounts],
        "total": fmt_yuan(total),
        "as_of": now().strftime("%Y-%m-%d %H:%M"),
        "source": SOURCE_CORE,
    }


def clarify_card(question: str, options: list[dict]) -> dict:
    return {"type": "clarify", "question": question, "options": options}


def notice_card(text: str, level: str = "info") -> dict:
    return {"type": "notice", "level": level, "text": text}


def life_order_card(order_id: str, domain: str) -> dict:
    return {"type": "life_order", "order_id": order_id, "domain": domain}


def action_display(*, title: str, verb: str, summary: str, rows: list[list[str]], amount_fen: int | None = None,
                   fields: dict | None = None) -> dict:
    """待确认动作的展示内容，确认卡、验证卡、模拟短信和回执都按它渲染。

    title    卡片标题，如「转账确认」「锁卡确认」
    verb     动作名，用在「转账成功」「本次锁卡已取消」这类提示里
    summary  一句话摘要，如「向王*英（尾号1234）转账500.00元」，用于验证卡和短信
    rows     [[标签, 值], ...]，按顺序展示
    amount_fen  有金额时卡片顶部大字显示金额和大写
    fields   机器可读的字段（测试、前端特殊渲染用），不展示
    """
    d = {"title": title, "verb": verb, "summary": summary, "rows": rows, "fields": fields or {}}
    if amount_fen is not None:
        d["amount_fen"] = amount_fen
    return d


def confirm_card(action) -> dict:
    d = action.display
    card = {
        "type": "confirm",
        "action_id": action.id,
        "digest": action.digest,
        "title": d["title"],
        "rows": d["rows"],
        "fields": d.get("fields", {}),
        "level": action.level,
        "level_label": {"YELLOW": "需要确认", "RED": "需要强验证"}[action.level],
        "reasons": action.reasons,
        "auth_hint": auth_hint(action),
        "auth_mode": action.display.get("auth_mode") or "all",
        "expires_at": action.expires_at.isoformat(),
        "expires_in_s": max(0, int((action.expires_at - now()).total_seconds())),  # 演示时钟快进后，前端按剩余秒数倒计时
        "status": action.status,
    }
    if "amount_fen" in d:
        card |= {"amount": fmt_yuan(d["amount_fen"]), "amount_capital": to_capital(d["amount_fen"])}
    if "items" in d and action.args.get("operation") == "utility.pay":
        card.update(items=d["items"], amount_fen=d["amount_fen"])
    if "cumulative_after_fen" in d:
        card["today_after"] = fmt_yuan(d["cumulative_after_fen"])
    for k in ("warning", "not_before", "cooling_off_s", "edit", "nopwd"):  # 风险提示、冷静期（如反诈）、「修改」能改的项
        if k in d:
            card[k] = d[k]
    if d.get("void_action_ids"):
        card.update(void_action_ids=d["void_action_ids"], void_reason=d["void_reason"])
    return card


FACTOR_LABELS = {"face": "人脸识别（模拟）", "sms": "短信验证码（模拟）", "pay_password": "支付密码（演示）"}


def auth_hint(action) -> str:
    """确认卡上提示确认后要过哪些验证：小额只因额度升级的只要人脸，其余人脸 + 短信（policy 里算好存在 display）。"""
    if action.level == "YELLOW" and action.display.get("auth_mode") == "none":
        return "免密额度内，确认后直接付款，不再核身"
    if action.level == "YELLOW":
        return "确认后完成模拟人脸识别，也可在银行页面改用本人演示支付密码"
    factors = action.display.get("auth_factors") or ["face", "sms"]
    if action.display.get("auth_mode") == "any":
        return "确认后完成人脸识别即可，也可改用短信验证码（模拟）"
    return "确认后需完成" + " + ".join({"face": "人脸识别", "sms": "短信验证码"}[f] for f in factors) + "（模拟）"


def auth_reply(card: dict) -> str:
    """规则 / 模板回复里的验证提示，和确认卡上的 auth_hint 同一句（小额只因额度升级的 🔴 人脸、短信任选一种）。"""
    hint = card.get("auth_hint") if card.get("level") == "RED" else ""
    return f"{hint}。" if hint else ""


def auth_card(challenge, action, *, sms_preview: str | None, attempts_left: int, password_available: bool) -> dict:
    from .auth.pay_password import UNAVAILABLE

    return {
        "type": "auth",
        "challenge_id": challenge.id,
        "action_id": action.id,
        "digest": action.digest,
        "summary": action.display["summary"],
        "level": action.level,
        "factors": [
            {"factor": f, "label": FACTOR_LABELS[f], "passed": f in challenge.factors_passed,
             "available": f != "pay_password" or password_available,
             **({"unavailable_reason": UNAVAILABLE} if f == "pay_password" and not password_available else {})}
            for f in challenge.factors_required
        ],
        "mode": action.display.get("auth_mode") or "all",
        "sms_preview": sms_preview,
        "attempts_left": attempts_left,
        "status": challenge.status,
        "expires_in_s": max(0, int((action.expires_at - now()).total_seconds())),
    }


def receipt_card(action, result: dict) -> dict:
    """回执：动作的展示行 + 写工具返回的结果行（result["receipt_rows"]，如流水号、时间）。"""
    d = action.display
    verb = d["verb"]
    card = {
        "type": "receipt",
        "status": result["status"],
        "status_label": {"succeeded": f"{verb}成功", "failed": f"{verb}失败", "unknown": "结果待确认"}[result["status"]],
        "title": d["title"],
        "rows": [*d["rows"], *result.get("receipt_rows", [])],
        "txn_no": result.get("txn_no"),
        "action_id": action.id,
        "watermark": "模拟回执 · 非真实交易",
        "source": SOURCE_CORE,
    }
    if action.tool in {"scene.pay", "scene.refund", "scene.service"} and result.get("order_id"):
        card["order_id"] = result["order_id"]
    if "items" in result and action.args.get("operation") == "utility.pay":
        items = result["items"]
        card.update(title=f"银行已扣款 {len(items)} 笔", amount_fen=d["amount_fen"], items=items)
    if "amount_fen" in d:
        card["amount"] = fmt_yuan(d["amount_fen"])
    if proof := d.get("authorization"):
        card["authorization"] = {key: proof[key] for key in
                                 ("version", "source", "confirmed_at", "verified_at", "factors", "result",
                                  "signing_action_id") if key in proof}
    return card
