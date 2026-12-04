"""流程图 / 示意图：Graphviz 渲染 + 手绘（sketched）外观。

为什么用 Graphviz 而不是让 AI 画图：
  流程图里的文字必须准确，AI 生图的文字基本不可控；
  Graphviz 是「代码即图」，节点文字 100% 正确，再用 style=sketched + 手写字体做手绘感。

示例：
  diagram_render(dot='digraph { A -> B }')
  diagram_render(mermaid='A[选题] --> B[写稿]', theme='warm')
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
FONT_CN = FONTS / "ZCOOLKuaiLe-Regular.ttf"

THEMES = {
    "light": {"bg": "#ffffff", "ink": "#1a1a1a", "accent": "#2f62c9", "fill": "#eef3fd"},
    "dark": {"bg": "#0e1424", "ink": "#e8eefc", "accent": "#78beff", "fill": "#1b2740"},
    "warm": {"bg": "#fffdf7", "ink": "#2b2118", "accent": "#c2610f", "fill": "#fdf0dd"},
    "green": {"bg": "#fbfdf9", "ink": "#1b2a22", "accent": "#2f5d50", "fill": "#e8f2ec"},
}


class DiagramError(RuntimeError):
    pass


def _defaults(theme: str) -> str:
    t = THEMES.get(theme, THEMES["light"])
    font = str(FONT_CN) if FONT_CN.exists() else "Noto Sans CJK SC"
    return (
        f'  graph [bgcolor="{t["bg"]}", style="sketched", fontname="{font}", fontcolor="{t["ink"]}", '
        f'pad="0.35", nodesep="0.45", ranksep="0.55"];\n'
        f'  node [shape=box, style="rounded,sketched,filled", fillcolor="{t["fill"]}", '
        f'color="{t["accent"]}", fontcolor="{t["ink"]}", fontname="{font}", fontsize=16, '
        f'penwidth=1.6, margin="0.18,0.12"];\n'
        f'  edge [style="sketched", color="{t["accent"]}", fontcolor="{t["ink"]}", '
        f'fontname="{font}", fontsize=13, penwidth=1.4, arrowsize=0.8];\n'
    )


def _normalize(dot: str, theme: str) -> str:
    src = dot.strip()
    if not src.lower().startswith(("digraph", "graph", "strict")):
        # 允许只给 body
        src = "digraph G {\n" + src + "\n}"
    idx = src.find("{")
    if idx < 0:
        raise DiagramError("DOT 源码里找不到 {")
    head, body = src[: idx + 1], src[idx + 1 :]
    if "sketched" in body or "fontname" in body:
        return src  # 用户自己管样式
    return head + "\n" + _defaults(theme) + body


def render_dot(
    dot: str,
    theme: str = "light",
    dpi: int = 200,
    out_path: str = "",
    fmt: str = "png",
    timeout: int = 60,
) -> dict:
    if not dot.strip():
        raise DiagramError("dot 源码为空")
    src = _normalize(dot, theme)

    ASSETS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = Path(out_path) if out_path else ASSETS / f"diagram-{stamp}-{int(time.time()*1000)%1000:03d}.{fmt}"
    out.parent.mkdir(parents=True, exist_ok=True)

    src_file = out.with_suffix(".dot")
    src_file.write_text(src, encoding="utf-8")

    proc = subprocess.run(
        ["dot", f"-T{fmt}", f"-Gdpi={dpi}", "-o", str(out), str(src_file)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0 or not out.exists():
        raise DiagramError(f"graphviz 渲染失败：{(proc.stderr or '')[-500:]}")

    return {
        "ok": True,
        "path": str(out),
        "source": str(src_file),
        "bytes": out.stat().st_size,
        "theme": theme,
        "format": fmt,
    }


def mermaid_to_dot_stub(mermaid: str) -> str:
    """极简 Mermaid flowchart → DOT（只支持 A-->B / A[标签] 这类基础语法）。"""
    import re

    nodes: dict[str, str] = {}
    edges: list[tuple[str, str, str]] = []
    for raw in mermaid.splitlines():
        line = raw.strip()
        if not line or line.startswith(("flowchart", "graph", "%%")):
            continue
        m = re.match(r"([A-Za-z0-9_]+)(?:\[(.+?)\])?\s*-{1,2}>\s*([A-Za-z0-9_]+)(?:\[(.+?)\])?", line)
        if not m:
            continue
        a, al, b, bl = m.groups()
        if al:
            nodes[a] = al
        if bl:
            nodes[b] = bl
        edges.append((a, b, ""))
    if not edges:
        raise DiagramError("Mermaid 解析失败（只支持 A-->B、A[文字]-->B[文字]）")
    parts = ["digraph G {"]
    for k, v in nodes.items():
        parts.append(f'  {k} [label="{v}"];')
    for a, b, lbl in edges:
        parts.append(f'  {a} -> {b};' if not lbl else f'  {a} -> {b} [label="{lbl}"];')
    parts.append("}")
    return "\n".join(parts)
