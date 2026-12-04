#!/usr/bin/env python3
"""判断力那篇文章的补充信息图。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from make_diagram import (  # noqa: E402
    BOLD_PATH, FONT_PATH, INK, LINE, MUTED, canvas, font,
)

ACCENT = (32, 96, 160)
WARN = (176, 80, 68)
GOOD = (40, 120, 70)


def fake_books(out: Path) -> None:
    img, d = canvas(1400, 720)
    d.rectangle((0, 0, 12, 720), fill=WARN)
    d.text((70, 50), "一份书单里，10 本书不存在", font=font(38, True), fill=INK)
    d.text((70, 106), "《芝加哥太阳报》2025 年 5 月夏季推荐书单，共 15 本", font=font(22), fill=MUTED)

    cols, rows, cw, ch, gap = 8, 2, 130, 150, 26
    x0, y0 = 90, 190
    idx = 0
    for r in range(rows):
        for c in range(cols):
            if idx >= 15:
                break
            fake = idx < 10
            x = x0 + c * (cw + gap)
            y = y0 + r * (ch + gap)
            fill = (250, 238, 236) if fake else (238, 245, 240)
            edge = (226, 186, 178) if fake else (176, 208, 188)
            d.rounded_rectangle((x, y, x + cw, y + ch), radius=8, fill=fill, outline=edge, width=2)
            # 简易书脊
            d.rectangle((x + 18, y + 24, x + 46, y + ch - 24), fill=(edge[0], edge[1], edge[2]))
            mx, my = x + 62, y + 34
            if fake:
                d.line([(mx, my), (mx + 26, my + 26)], fill=WARN, width=4)
                d.line([(mx + 26, my), (mx, my + 26)], fill=WARN, width=4)
            else:
                d.line([(mx, my + 14), (mx + 10, my + 26)], fill=GOOD, width=4)
                d.line([(mx + 10, my + 26), (mx + 28, my + 2)], fill=GOOD, width=4)
            idx += 1

    d.text((90, 560), "红框 = AI 编造、实际不存在的书（10 本）", font=font(24, True), fill=WARN)
    d.text((90, 604), "作者包括安迪·威尔、伊莎贝尔·阿连德等知名作家，书名与导读均由模型生成", font=font(21), fill=MUTED)
    d.text((90, 664), "来源：404 Media 调查报道", font=font(19), fill=(150, 156, 164))
    img.save(out)


def time_cost(out: Path) -> None:
    img, d = canvas(1400, 560)
    d.rectangle((0, 0, 12, 560), fill=ACCENT)
    d.text((70, 46), "同一份初稿，两本账", font=font(36, True), fill=INK)

    rows = [("以前：查资料 + 写 + 改", 8 * 60, (150, 158, 168), "一整天"),
            ("现在：AI 生成 + 你审一遍", 30, ACCENT, "30 秒"),
            ("现在：AI 生成 + 逐条核对", 90, GOOD, "约 1.5 小时")]
    x0, y0, maxw = 90, 150, 900
    for label, minutes, color, note in rows:
        d.text((x0, y0 - 34), label, font=font(22), fill=MUTED)
        w = max(12, int(minutes / 480 * maxw))
        d.rounded_rectangle((x0, y0, x0 + w, y0 + 44), radius=8, fill=color)
        d.text((x0 + w + 18, y0 + 6), note, font=font(24, True), fill=color)
        y0 += 110

    d.text((90, 486), "省下的时间不是白来的：核查这一步不做，省的是时间，赔的是信用", font=font(21), fill=MUTED)
    img.save(out)


def three_rules(out: Path) -> None:
    img, d = canvas(1400, 620)
    d.rectangle((0, 0, 12, 620), fill=ACCENT)
    d.text((70, 46), "三条建议，对应三种判断", font=font(36, True), fill=INK)

    items = [("信息", "这条信息可信吗", "查数字出处 / 人名案例 / 反例"),
             ("选题", "这件事值得做吗", "谁会用、什么时候用"),
             ("停手", "这一步该我自己来吗", "定义问题、承担后果，别外包")]
    w, h, gap, y = 400, 240, 40, 170
    x0 = (1400 - (3 * w + 2 * gap)) // 2
    for i, (tag, q, how) in enumerate(items):
        x = x0 + i * (w + gap)
        d.rounded_rectangle((x, y, x + w, y + h), radius=14, fill=(246, 248, 250), outline=(206, 214, 222), width=2)
        d.rounded_rectangle((x + 24, y + 24, x + 24 + 76, y + 64), radius=20, fill=ACCENT)
        d.text((x + 42, y + 30), tag, font=font(22, True), fill=(255, 255, 255))
        d.text((x + 24, y + 92), q, font=font(26, True), fill=INK)
        yy = y + 146
        for line in [how[i:i + 14] for i in range(0, len(how), 14)]:
            d.text((x + 24, yy), line, font=font(20), fill=MUTED)
            yy += 30
    img.save(out)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    fake_books(out / "fake-books.png")
    time_cost(out / "time-cost.png")
    three_rules(out / "three-rules.png")
    print("ok")
