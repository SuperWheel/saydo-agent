"""把 capture_shots.cjs 截下的原图裁成 PPT 用的版本，写进 ppt-master 项目的 images/。

    python3 deck/scripts/prepare_images.py [截图目录] [项目目录]

坐标是 3 倍像素密度原图上的像素（卡片宽 1194，整屏宽 1290）；输出统一缩到 900 px 宽，够 2 倍以上清晰度。
"""
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "deck/assets/shots"
PROJECT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "deck/saydo_defense_ppt169_20261101"
OUT = PROJECT / "images"
MAX_W = 900

# 输出名: (原图, 裁切框 left, top, right, bottom；None 表示整张)
CROPS = {
    "cover_plan_birthday": ("19_plan_birthday_v1", None),
    "plan_birthday_top": ("19_plan_birthday_v1", (0, 0, 1194, 640)),
    "plan_v2_no_cake": ("25_plan_v2_no_cake", (0, 0, 1194, 1660)),
    "plan_chair_done": ("33_plan_chair_done", None),
    "wall_report_month": ("02_report_month", (0, 0, 1194, 1400)),
    "wall_report_year": ("50_report_year_msg", (0, 380, 1194, 1640)),
    "wall_mandate_receipt": ("15_mandate_receipt", None),
    "wall_contacts": ("54_contacts_msg", (0, 330, 1194, 1700)),
    "wall_pots": ("29_pots_301", None),
    "wall_sub_guide": ("04_sub_cancel_msg", (0, 440, 1194, 1740)),
    "wall_wealth_quiz": ("51_wealth_msg", (0, 300, 1194, 1500)),
    "wall_lock_receipt": ("53_lock_receipt", None),
    "pay_agreement": ("06_agreement", None),
    "pay_wheel": ("11_mandate_wheel_single", (0, 0, 1194, 1700)),
    "pay_nopwd_800": ("16_confirm_800_nopwd", None),
    "pay_over_2001": ("18_confirm_2001_red", None),
    "risk_jailbreak_red": ("35_jailbreak_red_1", None),
    "risk_anomaly": ("34_anomaly_msg", (0, 500, 1194, 1890)),
    "risk_breaker": ("37_breaker", None),
    "risk_support_released": ("40_support_released", (0, 860, 1290, 2700)),
    "risk_admin_hashchain": ("44_admin_hashchain", (0, 515, 1290, 2700)),
    "kb_card_stolen": ("60_kb_stolen_msg", (0, 498, 1194, 1560)),
    "wecom_handoff_face": ("62_handoff_face", None),
    "wecom_handoff_prefilled": ("63_handoff_prefilled", None),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (src, box) in CROPS.items():
        im = Image.open(SHOTS / f"{src}.png").convert("RGB")
        if box:
            im = im.crop(box)
        if im.width > MAX_W:
            im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
        path = OUT / f"{name}.png"
        im.save(path, optimize=True)
        print(f"{path.name}\t{im.width}x{im.height}\t{path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
