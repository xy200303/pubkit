#!/usr/bin/env python3
"""生成带文字的信息图封面（程序绘制，非手绘）。

用法：
  python3 scripts/make_cover.py --out articles/x/images/cover.png \\
      --kicker "判断力 · 01" --title "产出几乎免费之后" \\
      --subtitle "给年轻人的三条判断力建议" \\
      --stat "-19%|AI 高暴露岗位 22–25 岁相对就业率" \\
      --stat "40% vs -19pp|AI 边界内外的表现反转" \\
      --footer "极客小云 · 2026-11"
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
INK = (28, 32, 38)
MUTED = (110, 118, 128)
ACCENT = (32, 96, 160)
ACCENT2 = (176, 72, 60)
BG = (250, 249, 246)
CARD = (255, 255, 255)


def f(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD if bold else FONT, size)


def wrap(d: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    out, cur = [], ""
    for ch in text:
        if d.textlength(cur + ch, font=font) > max_w:
            out.append(cur); cur = ch
        else:
            cur += ch
    out.append(cur)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--kicker", default="")
    ap.add_argument("--title", required=True)
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--stat", action="append", default=[])
    ap.add_argument("--footer", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--w", type=int, default=1800)
    ap.add_argument("--h", type=int, default=771)  # 21:9
    a = ap.parse_args()

    img = Image.new("RGB", (a.w, a.h), BG)
    d = ImageDraw.Draw(img)

    # 左侧装饰：竖线 + 色块
    d.rectangle((0, 0, 14, a.h), fill=ACCENT)
    d.rectangle((14, 0, 26, a.h), fill=(226, 232, 238))

    pad_x = 96
    y = 92

    if a.kicker:
        d.rounded_rectangle((pad_x, y, pad_x + d.textlength(a.kicker, font=f(24, True)) + 40, y + 46),
                            radius=23, fill=(232, 240, 248))
        d.text((pad_x + 20, y + 10), a.kicker, font=f(24, True), fill=ACCENT)
        y += 78

    title_f = f(76, True)
    for line in wrap(d, a.title, title_f, a.w - pad_x * 2 - 420):
        d.text((pad_x, y), line, font=title_f, fill=INK)
        y += 96

    if a.subtitle:
        sub_f = f(34)
        for line in wrap(d, a.subtitle, sub_f, a.w - pad_x * 2 - 420):
            d.text((pad_x, y + 12), line, font=sub_f, fill=MUTED)
            y += 48

    # 右侧数据卡
    if a.stat:
        cw, ch, gap = 380, 150, 24
        cx = a.w - pad_x - cw
        cy = 110
        for i, s in enumerate(a.stat[:3]):
            head, _, desc = s.partition("|")
            fill = (240, 246, 252) if i % 2 == 0 else (252, 244, 242)
            edge = (200, 216, 232) if i % 2 == 0 else (232, 206, 200)
            d.rounded_rectangle((cx, cy, cx + cw, cy + ch), radius=16, fill=fill, outline=edge, width=2)
            d.text((cx + 26, cy + 22), head, font=f(46, True), fill=ACCENT if i % 2 == 0 else ACCENT2)
            dy = cy + 88
            for line in wrap(d, desc, f(20), cw - 52)[:2]:
                d.text((cx + 26, dy), line, font=f(20), fill=MUTED)
                dy += 26
            cy += ch + gap

    # 左下引言块
    if a.note:
        ny = a.h - 250
        nw = a.w - pad_x * 2 - 420
        lines = wrap(d, a.note, f(28), nw - 60)
        nh = 40 + len(lines) * 42
        d.rounded_rectangle((pad_x, ny, pad_x + nw, ny + nh), radius=12, fill=(255, 255, 255), outline=(226, 230, 234), width=2)
        d.rectangle((pad_x, ny, pad_x + 6, ny + nh), fill=ACCENT)
        ty = ny + 22
        for line in lines:
            d.text((pad_x + 30, ty), line, font=f(28), fill=(70, 78, 88))
            ty += 42

    # 底部分隔线 + 署名
    d.line([(pad_x, a.h - 96), (a.w - pad_x, a.h - 96)], fill=(222, 226, 230), width=2)
    if a.footer:
        d.text((pad_x, a.h - 74), a.footer, font=f(22), fill=MUTED)

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
