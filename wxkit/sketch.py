"""手绘风流程图：把「节点 + 连线」画成手账/白板涂鸦的样子。

为什么自己画：Graphviz 2.43 不支持 sketched 风格，AI 生图又写不准中文。
这里用纯 Python 生成带抖动（jitter）的 SVG，再用 rsvg-convert 转 PNG：
  - 每条线画两遍、轻微错位 → 像手抖的笔迹
  - 圆角框、手写字体、略歪的箭头
  - 布局：按层级从左到右 / 从上到下排

输入（JSON 友好，agent 好写）：
  nodes: [{"id":"a","label":"选题"}, ...]
  edges: [{"from":"a","to":"b","label":"可选"}, ...]
  direction: "LR"（默认）或 "TB"
"""
from __future__ import annotations

import random
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONT = ASSETS / "fonts" / "ZCOOLKuaiLe-Regular.ttf"

THEMES = {
    "light": {"bg": "#ffffff", "ink": "#1f2328", "stroke": "#2f62c9", "fill": "#eef3fd"},
    "warm": {"bg": "#fffdf7", "ink": "#2b2118", "stroke": "#c2610f", "fill": "#fdf0dd"},
    "dark": {"bg": "#0e1424", "ink": "#e8eefc", "stroke": "#78beff", "fill": "#1b2740"},
    "green": {"bg": "#fbfdf9", "ink": "#1b2a22", "stroke": "#2f5d50", "fill": "#e8f2ec"},
}

PAD = 44
BOX_W = 168
BOX_H = 74
GAP = 86


class SketchError(RuntimeError):
    pass


def _jitter(pts, amp=1.6, rnd=None):
    rnd = rnd or random.Random(7)
    return [(x + rnd.uniform(-amp, amp), y + rnd.uniform(-amp, amp)) for x, y in pts]


def _path(pts) -> str:
    return "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def _round_rect_pts(x, y, w, h, r=14, per=6):
    """圆角矩形的折线近似，便于加抖动。"""
    pts = []
    corners = [
        (x + r, y, 0), (x + w - r, y, 0), (x + w, y + r, 90),
        (x + w, y + h - r, 90), (x + w - r, y + h, 180),
        (x + r, y + h, 180), (x, y + h - r, 270), (x, y + r, 270),
    ]
    pts.append((x + r, y))
    pts.append((x + w - r, y))
    pts += [(x + w - r + r, y + r)] if False else []
    # 用折线近似四个圆角
    import math

    for cx, cy, start in [
        (x + w - r, y + r, -90),
        (x + w - r, y + h - r, 0),
        (x + r, y + h - r, 90),
        (x + r, y + r, 180),
    ]:
        for i in range(per + 1):
            a = math.radians(start + 90 * i / per)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append((x + r, y))
    return pts


def _layout(nodes, edges, direction):
    """按最长路径分层；DFS 去掉回边（环），避免层级无限增长。"""
    ids = [n["id"] for n in nodes]
    adj: dict[str, list[str]] = {i: [] for i in ids}
    for e in edges:
        if e["from"] in adj and e["to"] in adj:
            adj[e["from"]].append(e["to"])

    # DFS 找回边
    state = {i: 0 for i in ids}  # 0=未访问 1=在栈 2=完成
    back: set[tuple[str, str]] = set()

    def dfs(u: str):
        state[u] = 1
        for v in adj[u]:
            if state[v] == 1:
                back.add((u, v))
            elif state[v] == 0:
                dfs(v)
        state[u] = 2

    for i in ids:
        if state[i] == 0:
            dfs(i)

    dag = {i: [v for v in adj[i] if (i, v) not in back] for i in ids}

    # 最长路径分层（在 DAG 上）
    depth = {i: 0 for i in ids}
    for _ in range(len(ids) + 1):
        changed = False
        for u in ids:
            for v in dag[u]:
                if depth[v] < depth[u] + 1:
                    depth[v] = depth[u] + 1
                    changed = True
        if not changed:
            break

    layers: dict[int, list[str]] = {}
    for i in ids:
        layers.setdefault(depth[i], []).append(i)

    pos: dict[str, tuple[float, float]] = {}
    for d, members in layers.items():
        for k, nid in enumerate(members):
            if direction == "LR":
                pos[nid] = (PAD + d * (BOX_W + GAP), PAD + k * (BOX_H + 42))
            else:
                pos[nid] = (PAD + k * (BOX_W + 42), PAD + d * (BOX_H + GAP))
    return pos, layers


def build_svg(nodes, edges, direction="LR", theme="light") -> str:
    t = THEMES.get(theme, THEMES["light"])
    rnd = random.Random(11)
    pos, layers = _layout(nodes, edges, direction)

    max_x = max(p[0] for p in pos.values()) + BOX_W + PAD
    max_y = max(p[1] for p in pos.values()) + BOX_H + PAD + 40  # 留出回边空间

    W, H = int(max_x), int(max_y)
    # 手写字体若系统未注册会丢字，稳妥起见用可用的中文字体
    font = "'ZCOOL KuaiLe','Noto Sans CJK SC','Noto Sans CJK','sans-serif'"

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'<rect width="{W}" height="{H}" fill="{t["bg"]}"/>',
        f'<g stroke-linecap="round" fill="none">',
    ]

    # 连线（先画，压在框下面）
    for e in edges:
        a, b = e["from"], e["to"]
        if a not in pos or b not in pos:
            continue
        ax, ay = pos[a]
        bx, by = pos[b]
        if direction == "LR" and bx <= ax:
            # 回边：从底部下去，绕到目标底部
            x1, y1 = ax + BOX_W / 2, ay + BOX_H
            x2, y2 = bx + BOX_W / 2, by + BOX_H + 8
            low = max(ay, by) + BOX_H + 34
            pts = [(x1, y1), (x1, low), (x2, low), (x2, y2)]
        elif direction == "LR":
            x1, y1 = ax + BOX_W, ay + BOX_H / 2
            x2, y2 = bx, by + BOX_H / 2
            mx = (x1 + x2) / 2
            pts = [(x1, y1), (mx, y1), (mx, y2), (x2 - 8, y2)]
        else:
            x1, y1 = ax + BOX_W / 2, ay + BOX_H
            x2, y2 = bx + BOX_W / 2, by
            my = (y1 + y2) / 2
            pts = [(x1, y1), (x1, my), (x2, my), (x2, y2 - 8)]

        for dx, dy, op, wd in ((0, 0, 0.95, 2.1), (rnd.uniform(-1.2, 1.2), rnd.uniform(-1.2, 1.2), 0.35, 1.2)):
            jp = [(x + dx + rnd.uniform(-0.9, 0.9), y + dy + rnd.uniform(-0.9, 0.9)) for x, y in pts]
            parts.append(
                f'<path d="{_path(jp)}" stroke="{t["stroke"]}" stroke-width="{wd}" opacity="{op}"/>'
            )
        # 箭头
        ex, ey = pts[-1]
        parts.append(
            f'<path d="M {ex-12},{ey-7} L {ex},{ey} L {ex-12},{ey+7}" '
            f'stroke="{t["stroke"]}" stroke-width="2.1" opacity="0.95"/>'
        )
        if e.get("label"):
            lx = (pts[1][0] + pts[2][0]) / 2
            ly = (pts[1][1] + pts[2][1]) / 2 - 10
            parts.append(
                f'<text x="{lx}" y="{ly}" font-family="{font}" font-size="15" '
                f'fill="{t["ink"]}" text-anchor="middle" opacity="0.85">{e["label"]}</text>'
            )

    # 节点
    for n in nodes:
        nid = n["id"]
        if nid not in pos:
            continue
        x, y = pos[nid]
        base = _round_rect_pts(x, y, BOX_W, BOX_H)
        # 底色
        parts.append(
            f'<path d="{_path(base)} Z" fill="{t["fill"]}" stroke="none" opacity="0.9"/>'
        )
        # 描两遍边，制造手绘重影
        for amp, op, wd in ((1.5, 0.9, 2.0), (2.4, 0.3, 1.3)):
            jp = _jitter(base, amp, rnd)
            parts.append(
                f'<path d="{_path(jp)} Z" stroke="{t["stroke"]}" stroke-width="{wd}" opacity="{op}"/>'
            )
        label = str(n.get("label", nid))
        lines = label.split("\n")
        lh = 22
        start_y = y + BOX_H / 2 - (len(lines) - 1) * lh / 2 + 6
        for i, line in enumerate(lines):
            parts.append(
                f'<text x="{x + BOX_W/2:.1f}" y="{start_y + i*lh:.1f}" font-family="{font}" '
                f'font-size="19" fill="{t["ink"]}" text-anchor="middle">{line}</text>'
            )

    parts.append("</g></svg>")
    return "\n".join(parts)


def render(nodes, edges, direction: str = "LR", theme: str = "light", out_path: str = "", dpi: int = 200) -> dict:
    if not nodes:
        raise SketchError("nodes 不能为空")
    svg = build_svg(nodes, edges, direction, theme)
    ASSETS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = Path(out_path) if out_path else ASSETS / f"sketch-{stamp}-{int(time.time()*1000)%1000:03d}.png"
    svg_path = out.with_suffix(".svg")
    svg_path.write_text(svg, encoding="utf-8")
    proc = subprocess.run(
        ["rsvg-convert", "-d", str(dpi), "-p", str(dpi), "-o", str(out), str(svg_path)],
        capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0 or not out.exists():
        raise SketchError(f"SVG 转 PNG 失败：{proc.stderr[-300:]}")
    return {"ok": True, "path": str(out), "svg": str(svg_path), "bytes": out.stat().st_size, "theme": theme}
