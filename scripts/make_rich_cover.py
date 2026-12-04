#!/usr/bin/env python3
"""把 AI 生成的背景图做成「带文字的强视觉封面」。

思路：视觉冲击交给 AI 图，文字准确性交给程序。
AI 图容易把中文写错，所以图里不留文字，标题在本地叠上去。

用法：
  python3 scripts/make_rich_cover.py --bg assets/gen-xxx.png --out articles/x/images/cover.png \
      --kicker "AI 数学 · 突发" --title1 "两家同时交卷" --title2 "首发权没人裁定" \
      --sub "VP ≠ VNP 的两份 Lean 证明" --badge "21 篇" --footer "极客小云"
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"


def f(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD if bold else FONT, size)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--kicker", default="")
    ap.add_argument("--title1", required=True)
    ap.add_argument("--title2", default="")
    ap.add_argument("--sub", default="")
    ap.add_argument("--badge", default="")
    ap.add_argument("--footer", default="")
    ap.add_argument("--w", type=int, default=1800)
    ap.add_argument("--h", type=int, default=771)
    a = ap.parse_args()

    img = Image.open(a.bg).convert("RGB").resize((a.w, a.h), Image.LANCZOS)

    # 左侧压暗，保证文字可读
    veil = Image.new("L", (a.w, a.h), 0)
    vd = ImageDraw.Draw(veil)
    for x in range(int(a.w * 0.62)):
        alpha = int(228 * (1 - x / (a.w * 0.62)) ** 0.85)
        vd.line([(x, 0), (x, a.h)], fill=alpha)
    veil = veil.filter(ImageFilter.GaussianBlur(6))
    dark = Image.new("RGB", (a.w, a.h), (16, 20, 26))
    img = Image.composite(dark, img, veil)

    d = ImageDraw.Draw(img)
    pad = 84
    y = 96

    if a.kicker:
        kw = d.textlength(a.kicker, font=f(26, True))
        d.rounded_rectangle((pad, y, pad + kw + 44, y + 52), radius=26, fill=(214, 74, 56))
        d.text((pad + 22, y + 12), a.kicker, font=f(26, True), fill=(255, 255, 255))
        y += 84

    # 主标题：粗、大、两行
    size = 110 if len(a.title1) <= 7 else 92
    d.text((pad, y), a.title1, font=f(size, True), fill=(255, 255, 255))
    y += int(size * 1.22)
    if a.title2:
        d.text((pad, y), a.title2, font=f(size, True), fill=(255, 214, 102))
        y += int(size * 1.12)

    if a.sub:
        # 按标点切句再合并，避免行首出现逗号
        parts, cur = [], ""
        for ch in a.sub:
            cur += ch
            if ch in "，。、；！？" and len(cur) >= 10:
                parts.append(cur); cur = ""
        if cur:
            parts.append(cur)
        lines, buf = [], ""
        for part in parts:
            if len(buf) + len(part) <= 24:
                buf += part
            else:
                if buf:
                    lines.append(buf)
                buf = part
        if buf:
            lines.append(buf)
        for line in lines[:2]:
            d.text((pad, y + 14), line, font=f(30), fill=(226, 230, 236))
            y += 46

    if a.badge:
        by = a.h - 132
        bw = d.textlength(a.badge, font=f(28, True))
        d.rounded_rectangle((pad, by, pad + bw + 48, by + 56), radius=10, fill=(255, 255, 255))
        d.text((pad + 24, by + 12), a.badge, font=f(28, True), fill=(20, 24, 30))

    if a.footer:
        d.text((pad, a.h - 66), a.footer, font=f(24), fill=(180, 188, 198))

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
