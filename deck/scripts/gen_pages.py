"""生成 P17 竞品矩阵与 P19/P20 备用问答 SVG（矩阵数据来自竞品调研 §2.2，问答压缩自 PPT 大纲附表）。

    python3 deck/scripts/gen_pages.py
"""
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "saydo_defense_ppt169_20261101/svg_output"


def head(num, section, title, defs=""):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 1280 720" width="1280" height="720" data-pptx-page-role="content" font-family='"PingFang SC", Arial, sans-serif'>
{defs}  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
  <rect id="hdr-bar" data-pptx-role="header" x="56" y="44" width="5" height="18" fill="#C8102E"/>
  <text id="hdr-section" data-pptx-role="header" x="70" y="59" font-size="14" font-weight="bold" fill="#C8102E">{section}</text>
  <line id="ftr-rule" data-pptx-role="footer" x1="56" y1="676" x2="1224" y2="676" stroke="#E5E6EB" stroke-width="1"/>
  <text id="ftr-text" data-pptx-role="footer" x="56" y="700" font-size="13" fill="#646A73">言行 SayDo Agent · 比赛原型 · 模拟业务</text>
  <text id="page-num" data-pptx-role="page-number" x="1224" y="700" text-anchor="end" font-size="13" fill="#646A73">{num}</text>

  <g id="title" data-pptx-bounds="56 70 1168 52">
    <text x="56" y="110" font-size="36" font-weight="bold" fill="#1F2329">{title}</text>
  </g>
'''


def cw(ch):
    return 0.55 if ord(ch) < 0x2E80 else 1.0


def tokens(text):
    """ASCII 连续串（单词、路径、数字）作为一个整体，不在中间断行。"""
    out, buf = [], ""
    for ch in text:
        if ord(ch) < 0x2E80 and ch not in " ":
            buf += ch
        else:
            if buf:
                out.append(buf)
                buf = ""
            out.append(ch)
    if buf:
        out.append(buf)
    return out


def wrap(text, max_units):
    lines, cur, w = [], "", 0.0
    for tok in tokens(text):
        tw = sum(cw(c) for c in tok)
        if w + tw > max_units and cur.strip():
            if tok in "，。；、：）」》" and len(tok) == 1:
                lines.append(cur + tok)
                cur, w = "", 0.0
                continue
            lines.append(cur.rstrip())
            cur, w = "", 0.0
            if tok == " ":
                continue
        cur += tok
        w += tw
    if cur.strip():
        lines.append(cur.rstrip())
    return lines


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------- P17 ----------
COLS = ["转账", "账单", "理财", "卡片", "订阅", "跨场景", "强认证", "执行交易"]
ROWS = [
    ("Revolut AIR", "?●◐●◐?◐◐"),
    ("U.S. Bank SA", "●●?●◐◐◐●"),
    ("BofA Erica", "◐●◐◐◐??◐"),
    ("Starling", "◐●?●◐◐◐◐"),
    ("Cleo Autopilot", "◐●?◐◐◐◐◐"),
    ("招行小招", "◐◐◐???? ◐".replace(" ", "")),
    ("建行金融智能体", "◐◐◐??◐◐◐"),
    ("支付宝阿宝", "?◐◐○◐◐◐◐"),
    ("言行（模拟原型）", "●●●●◐●◐●"),
]


def mark(state, cx, cy, ours=False):
    r = 8
    col = "#C8102E" if ours else "#1F2329"
    if state == "●":
        return f'    <circle cx="{cx}" cy="{cy}" r="{r}" fill="{col}"/>\n'
    if state == "◐":
        return (f'    <circle cx="{cx}" cy="{cy}" r="{r}" fill="#FFFFFF" stroke="{col}" stroke-width="1.6"/>\n'
                f'    <path d="M{cx} {cy - r} A{r} {r} 0 0 0 {cx} {cy + r} Z" fill="{col}"/>\n')
    if state == "○":
        return f'    <circle cx="{cx}" cy="{cy}" r="{r}" fill="#FFFFFF" stroke="#A0A4AB" stroke-width="1.6"/>\n'
    return f'    <text x="{cx}" y="{cy + 6}" text-anchor="middle" font-size="17" font-weight="bold" fill="#A0A4AB">?</text>\n'


def p14():
    x0, name_w, col_w = 56, 172, 70
    y0, hdr_h, row_h = 136, 40, 44
    width = name_w + col_w * len(COLS)
    s = head("17", "Part 5 · 证据与边界", "竞品对比")
    total_h = hdr_h + row_h * len(ROWS)
    s += f'\n  <g id="matrix" data-pptx-bounds="{x0} {y0} {width} {total_h}">\n'
    s += f'    <rect x="{x0}" y="{y0}" width="{width}" height="{hdr_h}" rx="8" ry="8" fill="#F5F6F8"/>\n'
    s += f'    <text x="{x0 + 14}" y="{y0 + 26}" font-size="15" font-weight="bold" fill="#646A73">产品</text>\n'
    for i, c in enumerate(COLS):
        cx = x0 + name_w + col_w * i + col_w / 2
        s += f'    <text x="{cx:g}" y="{y0 + 26}" text-anchor="middle" font-size="15" font-weight="bold" fill="#646A73">{c}</text>\n'
    for r, (name, states) in enumerate(ROWS):
        ry = y0 + hdr_h + row_h * r
        ours = name.startswith("言行")
        if ours:
            s += f'    <rect x="{x0}" y="{ry + 2}" width="{width}" height="{row_h - 4}" rx="8" ry="8" fill="#FCEBEE"/>\n'
        elif r > 0:
            s += f'    <line x1="{x0}" y1="{ry}" x2="{x0 + width}" y2="{ry}" stroke="#E5E6EB" stroke-width="1"/>\n'
        fw = ' font-weight="bold"' if ours else ""
        fill = "#C8102E" if ours else "#1F2329"
        s += f'    <text x="{x0 + 14}" y="{ry + 28}" font-size="16"{fw} fill="{fill}">{name}</text>\n'
        assert len(states) == len(COLS), name
        for i, st in enumerate(states):
            cx = x0 + name_w + col_w * i + col_w / 2
            s += mark(st, round(cx, 1), ry + row_h // 2, ours)
    s += "  </g>\n"
    # 图例
    ly = y0 + total_h + 26
    s += f'\n  <g id="legend" data-pptx-bounds="{x0} {ly - 16} {width} 56">\n'
    lx = x0
    for st, label in [("●", "已公开证实完整覆盖"), ("◐", "部分 / 只查询 / 试点"), ("?", "未证实"), ("○", "明确不支持")]:
        s += mark(st, lx + 8, ly, False).replace('font-size="17"', 'font-size="15"')
        s += f'    <text x="{lx + 24}" y="{ly + 5}" font-size="14" fill="#646A73">{label}</text>\n'
        lx += 24 + sum(cw(c) for c in label) * 14.5 + 28
    s += f'    <text x="{x0}" y="{ly + 30}" font-size="13" fill="#646A73">来源：竞品调研 §2.2（截至 2026 年 10 月的公开资料）；「未证实」不等于「没有能力」</text>\n'
    s += "  </g>\n"
    # 右侧要点
    bx = 860
    s += f'\n  <g id="points" data-pptx-bounds="{bx} 136 364 520">\n'
    pts = [
        ("公开资料", "截至 2026 年 10 月本项目调研的公开资料，多数已有问答、账单或辅助办理"),
        ("资料范围内", "在该资料范围内，未见部分产品公开展示完整的跨场景长任务链路"),
        ("言行聚焦", "可改计划、有限到期授权、订阅停扣边界、证据回放"),
        ("对照口径", "公开能力与比赛原型对照，不代表双方生产成熟度相同"),
    ]
    y = 160
    for i, (label, text) in enumerate(pts):
        if i:
            s += f'    <line x1="{bx}" y1="{y - 34}" x2="1224" y2="{y - 34}" stroke="#E5E6EB" stroke-width="1"/>\n'
        color = "#C8102E" if label == "言行聚焦" else "#646A73"
        s += f'    <text x="{bx}" y="{y}" font-size="15" font-weight="bold" fill="{color}">{label}</text>\n'
        lines = wrap(text, 364 / 19.2 - 0.6)
        s += f'    <text x="{bx}" y="{y + 30}" font-size="18" fill="#1F2329">{esc(lines[0])}'
        for ln in lines[1:]:
            s += f'<tspan x="{bx}" dy="26">{esc(ln)}</tspan>'
        s += "</text>\n"
        y += 30 + 26 * (len(lines) - 1) + 66
    s += "  </g>\n</svg>\n"
    (OUT / "17_competitors.svg").write_text(s)


# ---------- P19 / P20 ----------
QA = [
    ("规则模型分工", "规则这么多，为什么还需要 AI？",
     "规则处理完整识别的高频请求；模型处理开放理解、指代、复杂规划（第 4、6、9 页）。规则录屏不证明真实模型规划能力。"),
    ("完成率口径", "99% 是端到端完成率吗？",
     "不是。156 / 157 是历史出卡正确率；本轮规则端到端 24 / 24 另报，既含办理也含查询。"),
    ("响应耗时边界", "为什么 0.02 秒，现场还要等？",
     "0.02 秒是 10-31 固定账单工作流均值，11-01 复测 0.03 秒；模型轮次平均 8.2 秒、自由分析约 18 秒。尚无用户端延迟分布，不承诺所有问题 < 4 秒。"),
    ("规划拒绝兜底", "模型规划被拒怎么办？",
     "整份丢弃，按用户原话用模板重建并说明，审计 plan_rejected；见 agent/planner.py 与对应后端测试。"),
    ("商品请求边界", "商品没有、只是提醒或问句呢？",
     "不以其他商品替代；无对应商品时如实说明并列出类目，问句 / 提醒不进入计划。8 类商城不是任意商品都有。"),
    ("计划确认规则", "计划确认后还要确认吗？",
     "生日订单逐笔确认；普通购物可授权到期付款，风险升高、补款后价格 / 配送变化再确认。存罐独立验证，罐付 1,099 元可能升高风险。"),
    ("缺款变更处置", "缺钱或改主意怎么办？",
     "锁预算、前一天提醒、到期待补款；点「补款后继续」重询价，超过原送达日不付款。保留已办步骤，不承诺已配送订单任意撤销。"),
    ("免密适用边界", "免密随便转？1000 元是法规吗？",
     "免验证不免确认，限本人卡、对象、额度与期限，风险不豁免。1000 元是原型阈值，不是法规统一阈值，银行硬限额另查。"),
    ("认证防伪边界", "人脸被 AI 换脸怎么办？",
     "人脸 / 短信均为模拟，未测活体抗攻击，生产环境接入行内认证。存罐、关系绑定等可任选其一，并非所有高风险均须双因子；设备绑定尚待实现。"),
    ("自我学习规划", "有没有自我学习？",
     "比赛版未实现自我学习；记忆不能提高信任。下一步经本人同意后保存偏好，安全等级仍来自主数据。"),
    ("知识权限边界", "知识库为何不分权限？",
     "演示库是公开业务 / 法规知识；个人数据走身份校验工具。重排默认开，离线规则版只用关键词，不冒充完整在线检索链。"),
    ("检索对话指标", "检索 100% 为什么对话 93%？",
     "层次、批次、分母不同：只测检索 91 / 91；真实对话历史旧版 64%、路由修复后 93%，新难题集单列，见测试报告 §3.7。"),
    ("安全残余风险", "模型被控制、熔断、审计安全吗？",
     "写工具、令牌隔离；熔断不挡止损，模拟客服核实后解除。哈希链无外部锚点，沙箱为子进程，用户受骗主动确认仍是残余风险。"),
    ("实现规划范围", "已实现 / 规划 / 不覆盖？",
     "已实现：六类模拟主链路、支付与计划授权、熔断回放；规划：真实认证、活体、设备绑定、流式、更强隔离；不覆盖：真实资金、他行卡付款、自动商户解约、多用户登录。"),
    ("离线演示边界", "断网能演示吗？",
     "可运行视频中的规则主线；真实模型理解、自由分析、在线向量 / 重排 / 改写不可展示，画面标明模式。"),
    ("未核实项应答", "未核实的问题怎么答？",
     "未听清时先复述；未测项明确说明未测，不依据旧版推断；说明已有证据、风险和下一步。"),
]


def qa_page(num, title, items, fname, start):
    s = head(num, "Part 6 · 备用问答（不计入讲解时长）", title)
    card_w, card_h, gap_x, gap_y = 572, 122, 24, 12
    for k, (topic, q, a) in enumerate(items):
        col, row = k % 2, k // 2
        x = 56 + col * (card_w + gap_x)
        y = 132 + row * (card_h + gap_y)
        n = start + k
        s += f'\n  <g id="qa-{n:02d}" data-pptx-bounds="{x} {y} {card_w} {card_h}">\n'
        s += f'    <rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="10" ry="10" fill="#F5F6F8"/>\n'
        s += f'    <rect x="{x}" y="{y + 14}" width="4" height="24" fill="#C8102E"/>\n'
        s += (f'    <text x="{x + 16}" y="{y + 32}" font-size="17" font-weight="bold" fill="#1F2329">{n:02d} {topic}'
              f'<tspan font-size="15" font-weight="normal" fill="#646A73">　{esc(q)}</tspan></text>\n')
        lines = wrap(a, (card_w - 32) / 15.9 - 0.4)
        assert len(lines) <= 3, (topic, lines)
        s += f'    <text x="{x + 16}" y="{y + 62}" font-size="15" fill="#1F2329">{esc(lines[0])}'
        for ln in lines[1:]:
            s += f'<tspan x="{x + 16}" dy="22">{esc(ln)}</tspan>'
        s += "</text>\n  </g>\n"
    s += "</svg>\n"
    (OUT / fname).write_text(s)


if __name__ == "__main__":
    p14()
    qa_page("19", "备用问答（一）", QA[:8], "19_backup_qa_1.svg", 1)
    qa_page("20", "备用问答（二）", QA[8:], "20_backup_qa_2.svg", 9)
    print("ok")
