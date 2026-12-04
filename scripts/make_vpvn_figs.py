#!/usr/bin/env python3
"""VP≠VNP 文章的时间线与验证边界图。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from make_diagram import INK, LINE, MUTED, canvas, font  # noqa: E402

ACCENT = (32, 96, 160)
WARN = (176, 80, 68)


def timeline(out: Path) -> None:
    img, d = canvas(1400, 640)
    d.rectangle((0, 0, 12, 640), fill=ACCENT)
    d.text((70, 46), "两份证明，两个日期", font=font(38, True), fill=INK)
    d.text((70, 104), "一个报公开日，一个报完成日", font=font(22), fill=MUTED)

    y = 300
    d.line([(120, y), (1280, y)], fill=LINE, width=3)
    marks = [(260, "11.06", "OpenAI 自报完成日", ACCENT),
             (700, "11.20", "黎曼猜想 Lean 验证通过", (110, 118, 128)),
             (1120, "11.23", "Anthropic 公开日", WARN)]
    for x, date, label, color in marks:
        d.ellipse((x - 10, y - 10, x + 10, y + 10), fill=color)
        d.text((x - 32, y - 66), date, font=font(30, True), fill=color)
        for i, line in enumerate([label[i:i + 12] for i in range(0, len(label), 12)]):
            d.text((x - 60, y + 26 + i * 30), line, font=font(21), fill=MUTED)
    d.text((120, 560), "注：两家均未发布公告，论文与 Lean 代码直接提交到 GitHub；首发权暂无第三方裁定",
           font=font(20), fill=(150, 156, 164))
    img.save(out)


def lean(out: Path) -> None:
    img, d = canvas(1400, 620)
    d.rectangle((0, 0, 12, 620), fill=ACCENT)
    d.text((70, 46), "Lean 能担保什么，不能担保什么", font=font(36, True), fill=INK)

    items = [("能担保", "从代码里的前提出发，每一步推导都合法", (40, 120, 70), (238, 245, 240)),
             ("不能担保", "代码里的命题，就是你想证的那个命题", WARN, (250, 238, 236)),
             ("还要人做", "判断命题是否成立、是否有价值、谁先做出来", (110, 118, 128), (244, 246, 248))]
    w, h, gap, y = 400, 200, 40, 160
    x0 = (1400 - (3 * w + 2 * gap)) // 2
    for i, (tag, body, color, fill) in enumerate(items):
        x = x0 + i * (w + gap)
        d.rounded_rectangle((x, y, x + w, y + h), radius=14, fill=fill, outline=color, width=2)
        d.text((x + 26, y + 24), tag, font=font(24, True), fill=color)
        yy = y + 80
        for line in [body[i:i + 15] for i in range(0, len(body), 15)]:
            d.text((x + 26, yy), line, font=font(22), fill=INK)
            yy += 34
    img.save(out)


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    timeline(out / "timeline.png"); lean(out / "lean.png"); print("ok")
