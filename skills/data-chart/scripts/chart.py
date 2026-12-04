#!/usr/bin/env python3
"""数据图表：CSV/JSON → 手绘风 PNG（配色跟正文主色）。

用法：
  python chart.py --data data.csv --kind bar --x 年份 --y 数量 --out out.png
  python chart.py --data data.json --kind line --style clean
  python chart.py --demo                      # 生成一张示例图

data 格式：
  CSV：第一行表头，第一列为 x，其余列为系列
  JSON：[{"x": "2023", "a": 10, "b": 12}, ...] 或 {"x": [...], "a": [...]}
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

CJK_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/custom/ZCOOLKuaiLe-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def setup_font() -> None:
    for path in CJK_CANDIDATES:
        if Path(path).exists():
            try:
                font_manager.fontManager.addfont(path)
                name = font_manager.FontProperties(fname=path).get_name()
                plt.rcParams["font.family"] = name
                plt.rcParams["axes.unicode_minus"] = False
                return
            except Exception:  # noqa: BLE001
                continue


def load(path: str) -> tuple[list[str], dict[str, list[float]]]:
    p = Path(path)
    if p.suffix.lower() == ".json":
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            xs = [str(r.get("x", i)) for i, r in enumerate(raw)]
            series = {k: [float(r[k]) for r in raw] for k in raw[0] if k != "x"}
        else:
            xs = [str(v) for v in raw["x"]]
            series = {k: [float(v) for v in vals] for k, vals in raw.items() if k != "x"}
        return xs, series

    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    header, body = rows[0], rows[1:]
    xs = [r[0] for r in body]
    series: dict[str, list[float]] = {}
    for i, name in enumerate(header[1:], start=1):
        series[name] = [float(r[i] or 0) for r in body]
    return xs, series


def draw(xs, series, kind: str, title: str, accent: str, style: str, out: str) -> str:
    if style == "sketch":
        plt.xkcd(scale=0.9, length=140, randomness=2)
    setup_font()

    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=200)
    colors = [accent, "#C2610F", "#2F5D50", "#4B3F72", "#B3414A", "#6b7280"]

    if kind == "line":
        for i, (name, ys) in enumerate(series.items()):
            ax.plot(xs, ys, marker="o", linewidth=2.2, label=name, color=colors[i % len(colors)])
    elif kind == "bar":
        import numpy as np

        n = len(series)
        width = 0.8 / max(n, 1)
        xpos = np.arange(len(xs))
        for i, (name, ys) in enumerate(series.items()):
            ax.bar(xpos + (i - (n - 1) / 2) * width, ys, width, label=name,
                   color=colors[i % len(colors)], edgecolor="#1f2328", linewidth=1.1)
        ax.set_xticks(xpos)
        ax.set_xticklabels(xs)
    else:
        for i, (name, ys) in enumerate(series.items()):
            ax.plot(xs, ys, marker="o", linewidth=2.2, label=name, color=colors[i % len(colors)])

    if title:
        ax.set_title(title, fontsize=15, pad=14)
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=11)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    # xkcd 模式下虚线会被随机化成负值，导致 matplotlib 报错，改用实线
    ax.grid(axis="y", linestyle="-" if style == "sketch" else "--", alpha=0.25)
    fig.tight_layout()

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)
    return str(out_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--kind", default="bar", choices=["bar", "line"])
    ap.add_argument("--title", default="")
    ap.add_argument("--accent", default="#0F4C81")
    ap.add_argument("--style", default="sketch", choices=["sketch", "clean"])
    ap.add_argument("--out", default="chart.png")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()

    if a.demo:
        xs = ["2021", "2022", "2023", "2024", "2025"]
        series = {"推理成本（相对）": [100, 62, 31, 18, 9], "训练成本（相对）": [100, 91, 78, 70, 66]}
    elif a.data:
        xs, series = load(a.data)
    else:
        print("需要 --data 或 --demo", file=sys.stderr)
        return 1

    print(draw(xs, series, a.kind, a.title, a.accent, a.style, a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
