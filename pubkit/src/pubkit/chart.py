"""出版级极简数据图表渲染（Economist / SemiAnalysis 风格，300 DPI，跨平台中文字体自适应）。"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .env import WORKSPACE_ROOT

ASSETS = WORKSPACE_ROOT / "assets"

# 出版级克制色板（主蓝、祖母绿、琥珀、深红、岩灰）
EDITORIAL_PALETTE = [
    "#0F4C81",
    "#059669",
    "#D97706",
    "#BE123C",
    "#475569",
]
MUTED_BAR = "#CBD5E1"
BG_PAPER = "#FAF9F6"
TEXT_MAIN = "#18181B"
TEXT_MUTED = "#52525B"
TEXT_SOURCE = "#71717A"
GRID_COLOR = "#E4E4E7"

_CJK_FONT_PATHS = [
    # Windows
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/Deng.ttf",
    "C:/Windows/Fonts/simhei.ttf",
    # macOS
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    # Linux
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]

_CJK_FONT_FAMILIES = [
    "Microsoft YaHei",
    "PingFang SC",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "WenQuanYi Micro Hei",
    "SimHei",
    "DejaVu Sans",
]


class ChartError(RuntimeError):
    pass


def _configure_cjk_font() -> str:
    import matplotlib
    from matplotlib import font_manager

    chosen_family = ""
    for fp in _CJK_FONT_PATHS:
        p = Path(fp)
        if p.is_file():
            try:
                font_manager.fontManager.addfont(str(p))
                prop = font_manager.FontProperties(fname=str(p))
                chosen_family = prop.get_name()
                if chosen_family:
                    break
            except Exception:  # noqa: BLE001
                continue

    families = ([chosen_family] if chosen_family else []) + _CJK_FONT_FAMILIES
    matplotlib.rcParams["font.sans-serif"] = families
    matplotlib.rcParams["axes.unicode_minus"] = False
    return chosen_family or families[0]


def _format_num(val: float, unit: str = "") -> str:
    if abs(val - round(val)) < 1e-6:
        s = f"{int(round(val)):,}"
    elif abs(val) >= 100:
        s = f"{val:,.1f}"
    else:
        s = f"{val:.2f}".rstrip("0").rstrip(".")
    return f"{s}{unit}"


def _normalize_chart_data(data: Any) -> tuple[list[str], list[dict[str, Any]], list[bool]]:
    """统一解析多种输入格式，返回 (labels, series_list, highlights)。

    支持格式：
      1. [{"label": "A", "value": 10, "highlight": True}, ...]
      2. [{"label": "Q1", "方案A": 12, "方案B": 25}, ...]
      3. {"labels": ["Q1", "Q2"], "series": [{"name": "A", "values": [1, 2]}]}
      4. {"A": 10, "B": 20}
    """
    if isinstance(data, dict):
        if "labels" in data and "series" in data:
            labels = [str(x) for x in data["labels"]]
            series = [
                {"name": str(s.get("name", f"系列{i+1}")), "values": [float(v) for v in s["values"]]}
                for i, s in enumerate(data["series"])
            ]
            if not labels or not series:
                raise ChartError("data.labels 与 data.series 不能为空")
            for s in series:
                if len(s["values"]) != len(labels):
                    raise ChartError(f"系列「{s['name']}」数值长度与 labels 不一致")
            highlights = [bool(x) for x in data.get("highlights", [False] * len(labels))]
            return labels, series, highlights

        labels = [str(k) for k in data.keys()]
        vals = [float(v) for v in data.values()]
        if not labels:
            raise ChartError("data 不能为空")
        return labels, [{"name": "", "values": vals}], [False] * len(labels)

    if isinstance(data, list) and data:
        if not all(isinstance(row, dict) for row in data):
            raise ChartError("data 列表元素必须是对象（包含 label 与数值字段）")
        label_key = next((k for k in ("label", "name", "category", "x") if k in data[0]), None)
        if not label_key:
            raise ChartError("data 每项需包含 label（或 name / category / x）字段")
        labels = [str(r.get(label_key, "")) for r in data]
        highlights = [bool(r.get("highlight", False)) for r in data]
        if "value" in data[0] or "y" in data[0]:
            vkey = "value" if "value" in data[0] else "y"
            series = [{"name": "", "values": [float(r[vkey]) for r in data]}]
            return labels, series, highlights

        ignore = {label_key, "highlight", "color", "note"}
        s_keys = [k for k in data[0].keys() if k not in ignore]
        if not s_keys:
            raise ChartError("未找到数值字段（如 value 或多序列列名）")
        series = [{"name": str(k), "values": [float(r[k]) for r in data]} for k in s_keys]
        return labels, series, highlights

    raise ChartError("不支持的 data 格式：请传对象数组或 {labels, series} 字典")


def render_chart(
    data: Any,
    kind: str = "bar",
    title: str = "",
    subtitle: str = "",
    source: str = "",
    unit: str = "",
    accent: str = "#0F4C81",
    out_path: str = "",
) -> dict[str, Any]:
    """渲染出版级高清数据图（300 DPI PNG），摒弃手绘抖动风。"""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    kind_norm = (kind or "bar").strip().lower()
    if kind_norm not in ("bar", "barh", "line"):
        raise ChartError(f"不支持的图表类型 {kind!r}；可选：bar, barh, line")

    labels, series, highlights = _normalize_chart_data(data)
    font_used = _configure_cjk_font()

    palette = [accent] + [c for c in EDITORIAL_PALETTE if c.lower() != accent.lower()]
    n_labels = len(labels)
    n_series = len(series)

    fig_w = 8.6
    if kind_norm == "barh":
        fig_h = max(4.4, 1.9 + 0.56 * n_labels * max(1, n_series * 0.75))
    else:
        fig_h = 5.2

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=300)
    fig.patch.set_facecolor(BG_PAPER)
    ax.set_facecolor(BG_PAPER)

    # 预留顶部标题带与底部来源带
    top_margin = 0.78 if (title and subtitle) else (0.83 if title else 0.90)
    if n_series > 1:
        top_margin -= 0.05
    bottom_margin = 0.16 if source else 0.11
    left_margin = 0.22 if kind_norm == "barh" else 0.09
    fig.subplots_adjust(left=left_margin, right=0.94, top=top_margin, bottom=bottom_margin)

    # 顶部经济学人式强调短横线 + 结论式主标题 + 副标题
    fig.add_artist(
        Line2D(
            [0.05, 0.13],
            [0.955, 0.955],
            transform=fig.transFigure,
            color=accent,
            linewidth=3.2,
            solid_capstyle="butt",
        )
    )
    if title:
        fig.text(0.05, 0.905, title, fontsize=15.5, fontweight="bold", color=TEXT_MAIN, ha="left", va="top")
    if subtitle:
        y_sub = 0.842 if title else 0.905
        fig.text(0.05, y_sub, subtitle, fontsize=10.5, color=TEXT_MUTED, ha="left", va="top")

    all_vals = [v for s in series for v in s["values"]]
    max_val = max(all_vals) if all_vals else 1.0
    min_val = min(all_vals) if all_vals else 0.0
    span = max(abs(max_val - min(0.0, min_val)), 1e-6)

    has_explicit_hl = any(highlights) and n_series == 1

    if kind_norm == "bar":
        x = list(range(n_labels))
        total_w = 0.62 if n_series > 1 else 0.50
        bar_w = total_w / n_series
        for s_idx, s in enumerate(series):
            offset = (s_idx - (n_series - 1) / 2) * bar_w
            xs = [i + offset for i in x]
            colors = (
                [accent if highlights[i] else MUTED_BAR for i in range(n_labels)]
                if has_explicit_hl
                else [palette[s_idx % len(palette)]] * n_labels
            )
            bars = ax.bar(xs, s["values"], width=bar_w * 0.92, color=colors, zorder=3, label=s["name"] or None)
            for idx_b, rect in enumerate(bars):
                v = s["values"][idx_b]
                va = "bottom" if v >= 0 else "top"
                dy = span * 0.022 if v >= 0 else -span * 0.025
                is_focus = (not has_explicit_hl and s_idx == 0) or (has_explicit_hl and highlights[idx_b])
                ax.text(
                    rect.get_x() + rect.get_width() / 2,
                    v + dy,
                    _format_num(v, unit),
                    ha="center",
                    va=va,
                    fontsize=9.5,
                    fontweight="bold" if is_focus else "normal",
                    color=TEXT_MAIN if is_focus else TEXT_MUTED,
                )
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=10.5, color=TEXT_MAIN)
        ax.set_ylim(min(0.0, min_val * 1.15), max_val + span * 0.18)
        ax.yaxis.grid(True, color=GRID_COLOR, linewidth=0.8, zorder=0)
        ax.xaxis.grid(False)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color("#A1A1AA")
        ax.spines["bottom"].set_linewidth(0.9)
        ax.tick_params(axis="y", length=0, labelsize=9.5, colors=TEXT_MUTED)
        ax.tick_params(axis="x", length=0, pad=7)

    elif kind_norm == "barh":
        # 从上往下按输入顺序排列（第一项在最上方）
        y = list(range(n_labels))[::-1]
        total_h = 0.64 if n_series > 1 else 0.54
        bar_h = total_h / n_series
        for s_idx, s in enumerate(series):
            offset = ((n_series - 1) / 2 - s_idx) * bar_h
            ys = [pos + offset for pos in y]
            colors = (
                [accent if highlights[i] else MUTED_BAR for i in range(n_labels)]
                if has_explicit_hl
                else [palette[s_idx % len(palette)]] * n_labels
            )
            bars = ax.barh(ys, s["values"], height=bar_h * 0.90, color=colors, zorder=3, label=s["name"] or None)
            for idx_b, rect in enumerate(bars):
                v = s["values"][idx_b]
                dx = span * 0.018 if v >= 0 else -span * 0.018
                is_focus = (not has_explicit_hl and s_idx == 0) or (has_explicit_hl and highlights[idx_b])
                ax.text(
                    v + dx,
                    rect.get_y() + rect.get_height() / 2,
                    _format_num(v, unit),
                    ha="left" if v >= 0 else "right",
                    va="center",
                    fontsize=9.5,
                    fontweight="bold" if is_focus else "normal",
                    color=TEXT_MAIN if is_focus else TEXT_MUTED,
                )
        ax.set_yticks(y)
        ax.set_yticklabels(labels, fontsize=10.5, color=TEXT_MAIN)
        ax.set_xlim(min(0.0, min_val * 1.15), max_val + span * 0.20)
        ax.xaxis.grid(True, color=GRID_COLOR, linewidth=0.8, zorder=0)
        ax.yaxis.grid(False)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["bottom"].set_visible(False)
        ax.spines["left"].set_color("#A1A1AA")
        ax.spines["left"].set_linewidth(0.9)
        ax.tick_params(axis="x", length=0, labelsize=9.5, colors=TEXT_MUTED)
        ax.tick_params(axis="y", length=0, pad=8)

    else:  # line
        x = list(range(n_labels))
        for s_idx, s in enumerate(series):
            col = palette[s_idx % len(palette)]
            lw = 2.6 if s_idx == 0 else 2.0
            ax.plot(
                x,
                s["values"],
                color=col,
                linewidth=lw,
                marker="o",
                markersize=5.5,
                markerfacecolor=col,
                markeredgecolor=BG_PAPER,
                markeredgewidth=1.4,
                zorder=3 + (n_series - s_idx),
                label=s["name"] or None,
            )
            # 点数 <= 8 标全部点，否则标首尾与峰值点
            idxs_to_label = (
                range(n_labels)
                if n_labels <= 8
                else sorted({0, n_labels - 1, s["values"].index(max(s["values"]))})
            )
            for i_pt in idxs_to_label:
                v = s["values"][i_pt]
                ax.annotate(
                    _format_num(v, unit),
                    (i_pt, v),
                    textcoords="offset points",
                    xytext=(0, 8),
                    ha="center",
                    fontsize=9.0,
                    fontweight="bold" if (i_pt == n_labels - 1 and s_idx == 0) else "normal",
                    color=col if s_idx == 0 else TEXT_MUTED,
                )
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=10.5, color=TEXT_MAIN)
        pad_low = span * 0.12 if min_val > 0 else 0.0
        ax.set_ylim(min_val - pad_low, max_val + span * 0.20)
        ax.yaxis.grid(True, color=GRID_COLOR, linewidth=0.8, zorder=0)
        ax.xaxis.grid(False)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color("#A1A1AA")
        ax.spines["bottom"].set_linewidth(0.9)
        ax.tick_params(axis="y", length=0, labelsize=9.5, colors=TEXT_MUTED)
        ax.tick_params(axis="x", length=0, pad=7)

    if n_series > 1 and any(s["name"] for s in series):
        ax.legend(
            frameon=False,
            loc="lower left",
            bbox_to_anchor=(0.0, 1.01),
            ncol=min(n_series, 4),
            fontsize=9.5,
            handlelength=1.6,
        )

    if source:
        src_text = source if source.startswith(("数据来源", "来源", "Source")) else f"数据来源：{source}"
        fig.text(0.05, 0.032, src_text, fontsize=8.8, color=TEXT_SOURCE, ha="left", va="bottom")

    if out_path:
        dest = Path(out_path)
        if not dest.is_absolute():
            dest = WORKSPACE_ROOT / dest
    else:
        ASSETS.mkdir(parents=True, exist_ok=True)
        dest = ASSETS / f"chart-{int(time.time() * 1000)}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)

    fig.savefig(dest, dpi=300, facecolor=BG_PAPER, bbox_inches="tight", pad_inches=0.22)
    plt.close(fig)

    from PIL import Image

    with Image.open(dest) as im:
        width, height = im.size

    return {
        "ok": True,
        "path": str(dest),
        "kind": kind_norm,
        "width": width,
        "height": height,
        "bytes": dest.stat().st_size,
        "font": font_used,
    }
