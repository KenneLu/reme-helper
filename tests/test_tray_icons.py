# -*- coding: utf-8 -*-
"""tray_icons 静态贴图断言：状态定义 == 资产目录 + 帧在位 + 加载回退。
（与 l-s2t 同款；dsh 状态集 = {running, stopped} + default 兜底。）"""
import sys
from pathlib import Path

import conftest  # noqa: E402, F401  (sets sys.path and isolates data/scratch dirs)

from template.tray_icons import tray_icons  # noqa: E402
from template.appconfig import ICON_STATE_ARTISTS  # noqa: E402
from template.icons.icons import STATE_SIZES, TUNNEL_BADGE_FILL  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("  ok  " if ok else "  FAIL") + " " + name + ("  " + str(detail) if not ok else ""), flush=True)
    if not ok:
        FAILS.append(name)


ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "resources" / "icons"

want = set(ICON_STATE_ARTISTS or {}) | {"default"}
have = {p.name for p in ASSET_DIR.iterdir() if p.is_dir()} if ASSET_DIR.is_dir() else set()
check("状态键集 == 资产目录状态集", want == have,
      "定义=%s 资产=%s 差=%s" % (sorted(want), sorted(have), sorted(want ^ have)))

missing = [f"{s}/{z}.png" for s in have for z in STATE_SIZES
           if not (ASSET_DIR / s / f"{z}.png").is_file()]
check("全套帧在位（%d 状态 × %d 档）" % (len(have), len(STATE_SIZES)), not missing, missing[:4])

dirs = tray_icons.init()
check("init 解析到资产目录", any(d == ASSET_DIR for d in dirs), [str(d) for d in dirs])
check("按档加载 running/32", tray_icons.get("running", 32).size == (32, 32))
check("缺图回退 default 永不崩", tray_icons.get("__nope__", 24).size == (24, 24))
check("set_state 去重", tray_icons.set_state("stopped") in (True, False) and not tray_icons.set_state("stopped"))

# 16px 原分辨率隧道角标与绿/灰底色校验（icons 2.2.0 tunnel_badge_artist）
tr, tg, tb, _ = TUNNEL_BADGE_FILL


def _count_yellow(img):
    px = img.load()
    return sum(
        1 for y in range(img.height) for x in range(img.width)
        if px[x, y][3] > 200 and abs(px[x, y][0] - tr) <= 25
        and abs(px[x, y][1] - tg) <= 25 and abs(px[x, y][2] - tb) <= 25
    )


ok16 = tray_icons.get("ok", 16)
ok_t16 = tray_icons.get("ok_tunnel", 16)
down_t16 = tray_icons.get("down_tunnel", 16)
check("ok/16 无黄角标", _count_yellow(ok16) == 0, _count_yellow(ok16))
check("ok_tunnel/16 含清晰右下角黄点（>=10px）", _count_yellow(ok_t16) >= 10, _count_yellow(ok_t16))
check("down_tunnel/16 含清晰右下角黄点（>=10px）", _count_yellow(down_t16) >= 10, _count_yellow(down_t16))
# 绿底 vs 灰底校验：取左侧圆底像素，确保 ok_tunnel 为绿、down_tunnel 为灰
ok_px = ok_t16.getpixel((3, 8))
down_px = down_t16.getpixel((3, 8))
check("ok_tunnel/16 保持绿底", ok_px[1] > ok_px[0] + 40 and ok_px[1] > ok_px[2] + 20, ok_px)
check("down_tunnel/16 保持灰底", abs(down_px[0] - down_px[1]) <= 20 and abs(down_px[1] - down_px[2]) <= 20, down_px)

print("TRAY ICONS TEST " + ("FAILED: " + ",".join(FAILS) if FAILS else "OK"), flush=True)
sys.exit(1 if FAILS else 0)
