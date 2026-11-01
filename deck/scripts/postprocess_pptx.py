"""ppt-master 导出后的 PPTX 后处理，产出交付版。

    python3 deck/scripts/postprocess_pptx.py 输入.pptx 输出.pptx ["PingFang SC"]

1. 主题东亚字体：ppt-master 为 Windows 兼容把 PingFang SC 映射成 Microsoft YaHei；
   比赛要求苹方，且本机没有雅黑时 soffice 导出的 PDF 会丢中文。幻灯片文字都引用主题字体
   （+mn-ea / +mj-ea），改主题即可；Windows 上没有苹方时 PowerPoint 自动回退。
2. 不换行文本框加宽：导出的文本框是 wrap="none"，宽度按 SVG 估算的字宽贴边。PowerPoint
   只在显式换行处断行，不受影响；LibreOffice 会按框宽折行，加上中西文自动间距后常把
   行尾一两个字挤到下一行。按段落对齐方向把框加宽 WIDEN，左对齐向右、居中两侧、右对齐向左。
"""
import re
import sys
import zipfile

WIDEN = 0.12

src, dst = sys.argv[1], sys.argv[2]
font = sys.argv[3] if len(sys.argv) > 3 else "PingFang SC"

SP_RE = re.compile(r"<p:sp>.*?</p:sp>", re.S)
XFRM_RE = re.compile(r'<a:off x="(-?\d+)" y="(-?\d+)"/>\s*<a:ext cx="(\d+)" cy="(\d+)"/>')


def widen(sp: str) -> str:
    if 'wrap="none"' not in sp:
        return sp
    m = XFRM_RE.search(sp)
    if not m:
        return sp
    x, y, cx, cy = map(int, m.groups())
    algn = re.search(r'<a:pPr[^>]*algn="(\w+)"', sp)
    algn = algn.group(1) if algn else "l"
    extra = int(cx * WIDEN)
    if algn == "ctr":
        x -= extra // 2
    elif algn == "r":
        x -= extra
    return sp[: m.start()] + f'<a:off x="{x}" y="{y}"/>\n<a:ext cx="{cx + extra}" cy="{cy}"/>' + sp[m.end():]


with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
    fonts = boxes = 0
    for item in zin.infolist():
        data = zin.read(item.filename)
        if re.match(r"ppt/(theme/theme\d+|slideMasters/slideMaster\d+|slides/slide\d+)\.xml$", item.filename):
            text = data.decode("utf-8")
            fonts += text.count('typeface="Microsoft YaHei"')
            text = text.replace('typeface="Microsoft YaHei"', f'typeface="{font}"')
            if item.filename.startswith("ppt/slides/"):
                boxes += text.count('wrap="none"')
                text = SP_RE.sub(lambda mm: widen(mm.group(0)), text)
            data = text.encode("utf-8")
        zout.writestr(item, data)
print(f"{dst}: 字体替换 {fonts} 处 → {font}；加宽不换行文本框 {boxes} 个")
