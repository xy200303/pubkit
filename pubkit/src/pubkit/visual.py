"""一手原图截取（page_capture）与 @2x 精确几何技术框图/信息卡渲染（diagram_render）。"""
from __future__ import annotations

import base64
import html as html_lib
import json
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from .bp import BPError, BrowserPilot
from .env import WORKSPACE_ROOT

ASSETS = WORKSPACE_ROOT / "assets"


class VisualError(RuntimeError):
    pass


DIAGRAM_THEMES: dict[str, dict[str, str]] = {
    "light": {
        "--bg": "#FAF9F6",
        "--bg-grid": "#ECEAE4",
        "--mask": "#FAF9F6",
        "--text": "#18181B",
        "--text-muted": "#52525B",
        "--arrow": "#64748B",
        "--color-primary-fill": "rgba(15, 76, 129, 0.10)",
        "--color-primary-stroke": "#0F4C81",
        "--color-secondary-fill": "rgba(5, 150, 105, 0.10)",
        "--color-secondary-stroke": "#059669",
        "--color-accent-fill": "rgba(180, 83, 9, 0.10)",
        "--color-accent-stroke": "#B45309",
        "--color-alert-fill": "rgba(190, 18, 60, 0.10)",
        "--color-alert-stroke": "#BE123C",
        "--color-neutral-fill": "rgba(100, 116, 139, 0.10)",
        "--color-neutral-stroke": "#64748B",
    },
    "dark": {
        "--bg": "#0F172A",
        "--bg-grid": "#1E293B",
        "--mask": "#0F172A",
        "--text": "#F8FAFC",
        "--text-muted": "#94A3B8",
        "--arrow": "#64748B",
        "--color-primary-fill": "rgba(8, 51, 68, 0.55)",
        "--color-primary-stroke": "#22D3EE",
        "--color-secondary-fill": "rgba(6, 78, 59, 0.50)",
        "--color-secondary-stroke": "#34D399",
        "--color-accent-fill": "rgba(120, 53, 15, 0.45)",
        "--color-accent-stroke": "#FBBF24",
        "--color-alert-fill": "rgba(136, 19, 55, 0.50)",
        "--color-alert-stroke": "#FB7185",
        "--color-neutral-fill": "rgba(30, 41, 59, 0.65)",
        "--color-neutral-stroke": "#94A3B8",
    },
}


def _resolve_theme_vars(theme: str) -> dict[str, str]:
    key = (theme or "light").strip().lower()
    if "dark" in key or "slate" in key:
        return DIAGRAM_THEMES["dark"]
    return DIAGRAM_THEMES["light"]


def apply_svg_theme(svg_text: str, theme: str = "") -> str:
    """当显式传入 theme='light' 或 'dark' 时，替换 SVG :root 中的标准 CSS 变量值。"""
    if not theme or theme.strip().lower() in ("auto", "keep", ""):
        return svg_text
    tv = _resolve_theme_vars(theme)

    def _repl_root(m: re.Match[str]) -> str:
        block = m.group(1)
        for k, v in tv.items():
            block = re.sub(rf"({re.escape(k)}\s*:\s*)([^;}}]+)", rf"\g<1>{v}", block)
        return f":root {{{block}}}"

    return re.sub(r":root\s*\{([^}]*)\}", _repl_root, svg_text, count=1)


def _char_display_units(text: str) -> float:
    return sum(1.75 if ord(ch) > 127 else 0.95 for ch in text)


def build_precision_svg(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]] | None = None,
    direction: str = "LR",
    theme: str = "light",
    title: str = "",
    subtitle: str = "",
) -> str:
    """根据结构化 nodes/edges 生成符合 baoyu-diagram 7 层遮罩规范的精确矢量 SVG。

    支持有向无环分层排布（自动计算 rank 列/行）、主副标签（label / sublabel）与角色配色（role）。
    """
    if not nodes:
        raise VisualError("nodes 至少包含一个节点")
    edges = edges or []
    is_lr = (direction or "LR").strip().upper() != "TB"
    tv = _resolve_theme_vars(theme)

    node_map: dict[str, dict[str, Any]] = {}
    order_ids: list[str] = []
    for n in nodes:
        nid = str(n.get("id") or n.get("label") or len(order_ids))
        node_map[nid] = n
        order_ids.append(nid)

    # 计算层级（支持分叉与汇合拓扑，有环时按声明顺序安全降级）
    ranks: dict[str, int] = {nid: 0 for nid in order_ids}
    valid_edges = [
        e for e in edges if str(e.get("from", "")) in node_map and str(e.get("to", "")) in node_map
    ]
    if valid_edges:
        for _ in range(len(order_ids)):
            changed = False
            for e in valid_edges:
                u, v = str(e["from"]), str(e["to"])
                idx_u, idx_v = order_ids.index(u), order_ids.index(v)
                if idx_u < idx_v and ranks[v] < ranks[u] + 1:
                    ranks[v] = ranks[u] + 1
                    changed = True
            if not changed:
                break
    else:
        ranks = {nid: idx for idx, nid in enumerate(order_ids)}

    layers: dict[int, list[str]] = {}
    for nid in order_ids:
        layers.setdefault(ranks[nid], []).append(nid)
    sorted_ranks = sorted(layers.keys())

    # 尺寸与间距计算（中文字符自动加宽，防止出框）
    max_units = max(
        max(
            _char_display_units(str(n.get("label", n.get("id", "")))),
            _char_display_units(str(n.get("sublabel") or n.get("desc") or "")) * 0.82,
        )
        for n in nodes
    )
    box_w = int(max(188, min(280, round(max_units * 9.5 + 52))))
    has_any_sub = any(bool(n.get("sublabel") or n.get("desc")) for n in nodes)
    box_h = 80 if has_any_sub else 62
    has_edge_labels = any(bool(e.get("label")) for e in valid_edges)
    gap_main = 104 if has_edge_labels else 74
    gap_cross = 44

    pad_x = 40
    header_h = (64 if subtitle else 44) if title else 0
    pad_top = 36 + header_h
    pad_bottom = 40

    max_layer_count = max(len(v) for v in layers.values())
    n_ranks = len(sorted_ranks)

    if is_lr:
        content_w = n_ranks * box_w + (n_ranks - 1) * gap_main
        content_h = max_layer_count * box_h + (max_layer_count - 1) * gap_cross
    else:
        content_w = max_layer_count * box_w + (max_layer_count - 1) * gap_cross
        content_h = n_ranks * box_h + (n_ranks - 1) * gap_main

    title_min_w = int(_char_display_units(title) * 11.5 + 80) if title else 0
    sub_min_w = int(_char_display_units(subtitle) * 8.2 + 80) if subtitle else 0
    canvas_w = max(content_w + pad_x * 2, title_min_w, sub_min_w, 560)
    canvas_h = content_h + pad_top + pad_bottom
    offset_x = (canvas_w - content_w) / 2

    pos: dict[str, tuple[float, float]] = {}
    for r_idx, rk in enumerate(sorted_ranks):
        group = layers[rk]
        k = len(group)
        if is_lr:
            x = offset_x + r_idx * (box_w + gap_main)
            span_h = k * box_h + (k - 1) * gap_cross
            start_y = pad_top + (content_h - span_h) / 2
            for i, nid in enumerate(group):
                pos[nid] = (x, start_y + i * (box_h + gap_cross))
        else:
            y = pad_top + r_idx * (box_h + gap_main)
            span_w = k * box_w + (k - 1) * gap_cross
            start_x = offset_x + (content_w - span_w) / 2
            for i, nid in enumerate(group):
                pos[nid] = (start_x + i * (box_w + gap_cross), y)

    css_vars = "\n      ".join(f"{k}: {v};" for k, v in tv.items())
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(canvas_w)} {int(canvas_h)}">',
        "  <style>",
        f"    :root {{\n      {css_vars}\n    }}",
        '    text { font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "JetBrains Mono", sans-serif; }',
        "  </style>",
        "  <defs>",
        '    <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">',
        '      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="var(--bg-grid)" stroke-width="0.6"/>',
        "    </pattern>",
        '    <marker id="arrow" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">',
        '      <polygon points="0 0, 10 3.5, 0 7" fill="var(--arrow)"/>',
        "    </marker>",
        "  </defs>",
        '  <rect width="100%" height="100%" fill="var(--bg)"/>',
        '  <rect width="100%" height="100%" fill="url(#grid)"/>',
    ]

    # 第 3 层：连线与箭头（置于遮罩层下方；多条线汇入/发出同一节点时微调端口避免箭头叠压）
    out_groups: dict[str, list[dict[str, Any]]] = {}
    in_groups: dict[str, list[dict[str, Any]]] = {}
    for e in valid_edges:
        out_groups.setdefault(str(e["from"]), []).append(e)
        in_groups.setdefault(str(e["to"]), []).append(e)
    for u_id, grp in out_groups.items():
        grp.sort(key=lambda item: pos[str(item["to"])][1 if is_lr else 0])
    for v_id, grp in in_groups.items():
        grp.sort(key=lambda item: pos[str(item["from"])][1 if is_lr else 0])

    def _port_offset(grp: list[dict[str, Any]], edge_obj: dict[str, Any], max_span: float) -> float:
        if len(grp) <= 1:
            return 0.0
        idx = next((i for i, it in enumerate(grp) if it is edge_obj), 0)
        step = min(14.0, max_span / max(len(grp), 1))
        return (idx - (len(grp) - 1) / 2) * step

    edge_label_items: list[tuple[float, float, str]] = []
    for e in valid_edges:
        u_id, v_id = str(e["from"]), str(e["to"])
        ax_x, ax_y = pos[u_id]
        bx_x, bx_y = pos[v_id]
        off_out = _port_offset(out_groups[u_id], e, box_h * 0.55 if is_lr else box_w * 0.55)
        off_in = _port_offset(in_groups[v_id], e, box_h * 0.55 if is_lr else box_w * 0.55)
        if is_lr:
            x1, y1 = ax_x + box_w, ax_y + box_h / 2 + off_out
            x2, y2 = bx_x, bx_y + box_h / 2 + off_in
            mx = (x1 + x2) / 2
            path_d = (
                f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"
                if abs(y1 - y2) < 1.5
                else f"M {x1:.1f} {y1:.1f} C {mx:.1f} {y1:.1f}, {mx:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
            )
        else:
            x1, y1 = ax_x + box_w / 2 + off_out, ax_y + box_h
            x2, y2 = bx_x + box_w / 2 + off_in, bx_y
            my = (y1 + y2) / 2
            path_d = (
                f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"
                if abs(x1 - x2) < 1.5
                else f"M {x1:.1f} {y1:.1f} C {x1:.1f} {my:.1f}, {x2:.1f} {my:.1f}, {x2:.1f} {y2:.1f}"
            )
        out.append(
            f'  <path d="{path_d}" fill="none" stroke="var(--arrow)" stroke-width="1.8" marker-end="url(#arrow)"/>'
        )
        if e.get("label"):
            edge_label_items.append(((x1 + x2) / 2, (y1 + y2) / 2, str(e["label"])))

    # 连线文字遮罩与文字（防止箭头穿字）
    for lx, ly, ltxt in edge_label_items:
        lw = max(44, int(_char_display_units(ltxt) * 7.6 + 16))
        out.append(
            f'  <rect x="{lx - lw / 2:.1f}" y="{ly - 11:.1f}" width="{lw}" height="22" rx="4" fill="var(--mask)"/>'
        )
        out.append(
            f'  <text x="{lx:.1f}" y="{ly + 4:.1f}" fill="var(--text-muted)" font-size="11.5" text-anchor="middle">{html_lib.escape(ltxt)}</text>'
        )

    # 第 4/5/6 层：组件不透明遮罩 + 语义描边盒 + 文本
    role_palette = ("primary", "secondary", "accent", "alert", "neutral")
    for nid in order_ids:
        n = node_map[nid]
        x, y = pos[nid]
        role = str(n.get("role") or n.get("color") or "primary").strip().lower()
        if role not in role_palette:
            role = "primary"
        lbl = html_lib.escape(str(n.get("label", nid)))
        sub = html_lib.escape(str(n.get("sublabel") or n.get("desc") or ""))

        out.append(f'  <rect x="{x:.1f}" y="{y:.1f}" width="{box_w}" height="{box_h}" rx="8" fill="var(--mask)"/>')
        out.append(
            f'  <rect x="{x:.1f}" y="{y:.1f}" width="{box_w}" height="{box_h}" rx="8" '
            f'fill="var(--color-{role}-fill)" stroke="var(--color-{role}-stroke)" stroke-width="1.7"/>'
        )
        if sub:
            out.append(
                f'  <text x="{x + box_w / 2:.1f}" y="{y + 33:.1f}" fill="var(--text)" font-size="14.5" '
                f'font-weight="600" text-anchor="middle">{lbl}</text>'
            )
            out.append(
                f'  <text x="{x + box_w / 2:.1f}" y="{y + 56:.1f}" fill="var(--text-muted)" font-size="11.5" '
                f'text-anchor="middle">{sub}</text>'
            )
        else:
            out.append(
                f'  <text x="{x + box_w / 2:.1f}" y="{y + box_h / 2 + 5.5:.1f}" fill="var(--text)" font-size="14.5" '
                f'font-weight="600" text-anchor="middle">{lbl}</text>'
            )

    # 第 7 层：顶部标题块
    if title:
        out.append(
            f'  <text x="{pad_x}" y="38" fill="var(--text)" font-size="17.5" font-weight="700">{html_lib.escape(title)}</text>'
        )
        if subtitle:
            out.append(
                f'  <text x="{pad_x}" y="60" fill="var(--text-muted)" font-size="12">{html_lib.escape(subtitle)}</text>'
            )

    out.append("</svg>")
    return "\n".join(out)


def _extract_svg_dimensions(svg_text: str) -> tuple[int, int]:
    m_vb = re.search(r'viewBox\s*=\s*["\']\s*([-\d.]+)[\s,]+([-\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)\s*["\']', svg_text)
    if m_vb:
        return max(100, int(round(float(m_vb.group(3))))), max(60, int(round(float(m_vb.group(4)))))
    m_w = re.search(r'<svg[^>]*\bwidth\s*=\s*["\'](\d+)', svg_text)
    m_h = re.search(r'<svg[^>]*\bheight\s*=\s*["\'](\d+)', svg_text)
    w = int(m_w.group(1)) if m_w else 840
    h = int(m_h.group(1)) if m_h else 360
    return w, h


def _ensure_svg_explicit_size(svg_text: str, w: int, h: int) -> str:
    """为 <canvas> 光栅化补齐根 <svg> 的显式像素宽高。"""
    def _patch(m: re.Match[str]) -> str:
        tag = m.group(0)
        tag = re.sub(r'\s+width\s*=\s*["\'][^"\']*["\']', "", tag)
        tag = re.sub(r'\s+height\s*=\s*["\'][^"\']*["\']', "", tag)
        return tag[:-1] + f' width="{w}" height="{h}">'

    return re.sub(r"<svg\b[^>]*>", _patch, svg_text, count=1)


def _render_via_browserpilot(
    bp: BrowserPilot,
    out_file: Path,
    svg_text: str = "",
    html_text: str = "",
    scale: float = 2.0,
) -> dict[str, Any]:
    """使用 BrowserPilot 内核渲染 @2x 锐利 PNG，渲染完毕立即关闭临时标签。"""
    env_id = bp.resolve_env(ensure_open=True)["id"]
    scale = max(1.0, min(4.0, float(scale)))

    if svg_text:
        base_w, base_h = _extract_svg_dimensions(svg_text)
        target_w, target_h = int(round(base_w * scale)), int(round(base_h * scale))
        sized_svg = _ensure_svg_explicit_size(svg_text, target_w, target_h)
        svg_b64 = base64.b64encode(sized_svg.encode("utf-8")).decode("ascii")
        wrapper = f"""<!doctype html>
<html><head><meta charset="utf-8"><style>html,body{{margin:0;padding:0;background:transparent;}}</style></head>
<body>
<canvas id="c" width="{target_w}" height="{target_h}"></canvas>
<script>
window.__DONE = false;
window.__ERR = "";
window.__PNG = "";
const img = new Image();
img.onload = () => {{
  try {{
    const c = document.getElementById('c');
    const ctx = c.getContext('2d');
    ctx.drawImage(img, 0, 0, {target_w}, {target_h});
    window.__PNG = c.toDataURL('image/png');
    window.__DONE = true;
  }} catch (e) {{
    window.__ERR = String(e);
    window.__DONE = true;
  }}
}};
img.onerror = (e) => {{ window.__ERR = "svg-load-failed"; window.__DONE = true; }};
img.src = "data:image/svg+xml;base64,{svg_b64}";
</script></body></html>"""
    else:
        wrapper = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; background: #FAF9F6;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  #diagram-root {{ display: inline-block; }}
</style></head>
<body><div id="diagram-root">{html_text}</div></body></html>"""

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
        tf.write(wrapper)
        tmp_html = Path(tf.name)

    tab_id = ""
    try:
        opened = bp.call("tab_open", env=env_id, url=tmp_html.resolve().as_uri())
        tab_id = opened.get("id") or opened.get("tabId") or ""
        if not tab_id:
            raise VisualError("无法打开临时渲染标签")
        try:
            bp.call("page_wait_load", tabId=tab_id, timeout=15)
        except BPError:
            pass

        if svg_text:
            bp.wait_js(tab_id, "window.__DONE", timeout=12.0, interval=0.15, desc="SVG @2x 光栅化")
            err = bp.js(tab_id, "window.__ERR") or ""
            data_url = bp.js(tab_id, "window.__PNG") or ""
            if err or not str(data_url).startswith("data:image/png;base64,"):
                raise VisualError(f"SVG 光栅化失败：{err or '无输出数据'}")
            raw = base64.b64decode(str(data_url).split(",", 1)[1])
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(raw)
            return {
                "ok": True,
                "engine": "browser-canvas-2x",
                "path": str(out_file),
                "width": target_w,
                "height": target_h,
                "scale": scale,
                "bytes": len(raw),
            }

        # HTML 技术对比卡：先按窗口视口自适应最大无裁剪 zoom（最高 scale），再精准截取 #diagram-root
        metrics = bp.js_json(
            tab_id,
            """(()=>{
              const el = document.getElementById('diagram-root');
              const r = el.getBoundingClientRect();
              const vw = window.innerWidth || 1280;
              const vh = window.innerHeight || 800;
              const fit = Math.min(%s, Math.max(1.0, Math.min((vw - 16) / Math.max(r.width, 1), (vh - 16) / Math.max(r.height, 1))));
              el.style.zoom = String(fit);
              const r2 = el.getBoundingClientRect();
              return JSON.stringify({zoom: fit, w: Math.round(r2.width), h: Math.round(r2.height)});
            })()"""
            % json.dumps(scale),
        ) or {}
        time.sleep(0.15)
        res = bp.call("page_screenshot", tabId=tab_id, selector="#diagram-root", grid=False)
        shot_path = res.get("path") if isinstance(res, dict) else ""
        if not shot_path or not Path(shot_path).exists():
            raise VisualError("HTML 卡片截图失败")
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_bytes(Path(shot_path).read_bytes())
        from PIL import Image

        with Image.open(out_file) as im:
            w, h = im.size
        return {
            "ok": True,
            "engine": "browser-dom-2x",
            "path": str(out_file),
            "width": w,
            "height": h,
            "scale": round(float(metrics.get("zoom", 1.0)), 2),
            "bytes": out_file.stat().st_size,
        }
    finally:
        if tab_id:
            try:
                bp.call("tab_close", tabId=tab_id)
            except Exception:  # noqa: BLE001
                pass
        try:
            tmp_html.unlink(missing_ok=True)
        except OSError:
            pass


def _fallback_pillow_svg_png(svg_text: str, out_file: Path, scale: float = 2.0) -> dict[str, Any]:
    """当本机未开启 BrowserPilot 时，使用纯 Python PIL 解析标准框图 SVG 产出 @2x PNG 兜底。"""
    from PIL import Image, ImageDraw, ImageFont

    from .chart import _CJK_FONT_PATHS

    w0, h0 = _extract_svg_dimensions(svg_text)
    s = max(1.0, float(scale))
    W, H = int(round(w0 * s)), int(round(h0 * s))

    # 解析 :root CSS 变量
    vars_map = dict(DIAGRAM_THEMES["light"])
    m_root = re.search(r":root\s*\{([^}]*)\}", svg_text)
    if m_root:
        for kv in re.finditer(r"(--[\w-]+)\s*:\s*([^;}\n]+)", m_root.group(1)):
            vars_map[kv.group(1).strip()] = kv.group(2).strip()

    def _col(raw: str, default: tuple[int, int, int, int] = (24, 24, 27, 255)) -> tuple[int, int, int, int]:
        val = raw.strip()
        if val.startswith("var(") and val.endswith(")"):
            val = vars_map.get(val[4:-1].strip(), "")
        if val.startswith("#"):
            hx = val[1:]
            if len(hx) == 6:
                return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), 255)
        m_rgba = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\s*\)", val)
        if m_rgba:
            alpha = int(round(float(m_rgba.group(4) or "1") * 255))
            return (int(m_rgba.group(1)), int(m_rgba.group(2)), int(m_rgba.group(3)), alpha)
        return default

    font_path = next((p for p in _CJK_FONT_PATHS if Path(p).is_file()), "")

    def _font(px: float) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        sz = max(10, int(round(px * s)))
        if font_path:
            try:
                return ImageFont.truetype(font_path, sz)
            except Exception:  # noqa: BLE001
                pass
        return ImageFont.load_default()

    bg_rgba = _col(vars_map.get("--bg", "#FAF9F6"), (250, 249, 246, 255))
    im = Image.new("RGBA", (W, H), bg_rgba)
    draw = ImageDraw.Draw(im, "RGBA")

    # 网格
    grid_c = _col(vars_map.get("--bg-grid", "#ECEAE4"), (236, 234, 228, 255))
    step = int(round(32 * s))
    for gx in range(0, W, step):
        draw.line([(gx, 0), (gx, H)], fill=grid_c, width=1)
    for gy in range(0, H, step):
        draw.line([(0, gy), (W, gy)], fill=grid_c, width=1)

    # 直线/三次曲线首尾连接近似
    arrow_c = _col(vars_map.get("--arrow", "#64748B"), (100, 116, 139, 255))
    for pm in re.finditer(r'<path\s+[^>]*d="M\s*([-\d.]+)\s+([-\d.]+)[^"]*?([-\d.]+)\s+([-\d.]+)"[^>]*/>', svg_text):
        if "pattern" in pm.group(0) or "32 0 L 0 0" in pm.group(0):
            continue
        x1, y1, x2, y2 = (float(pm.group(i)) * s for i in (1, 2, 3, 4))
        draw.line([(x1, y1), (x2, y2)], fill=arrow_c, width=max(2, int(round(1.8 * s))))

    # 矩形
    for rm in re.finditer(r"<rect\s+([^>]+)/>", svg_text):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', rm.group(1)))
        if attrs.get("width", "").endswith("%"):
            continue
        rx_x = float(attrs.get("x", "0")) * s
        ry_y = float(attrs.get("y", "0")) * s
        rw = float(attrs.get("width", "0")) * s
        rh = float(attrs.get("height", "0")) * s
        rad = float(attrs.get("rx", "0")) * s
        fill = _col(attrs["fill"]) if attrs.get("fill") and attrs["fill"] != "none" else None
        stroke = _col(attrs["stroke"]) if attrs.get("stroke") and attrs["stroke"] != "none" else None
        sw = max(1, int(round(float(attrs.get("stroke-width", "1.5")) * s))) if stroke else 0
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay, "RGBA")
        od.rounded_rectangle([rx_x, ry_y, rx_x + rw, ry_y + rh], radius=rad, fill=fill, outline=stroke, width=sw)
        im = Image.alpha_composite(im, overlay)

    draw = ImageDraw.Draw(im, "RGBA")
    for tm in re.finditer(r"<text\s+([^>]*)>(.*?)</text>", svg_text, re.DOTALL):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', tm.group(1)))
        txt = html_lib.unescape(re.sub(r"<[^>]+>", "", tm.group(2)).strip())
        if not txt:
            continue
        tx = float(attrs.get("x", "0")) * s
        ty = float(attrs.get("y", "0")) * s
        fs = float(attrs.get("font-size", "14"))
        fc = _col(attrs.get("fill", "var(--text)"))
        fnt = _font(fs)
        anchor = "ms" if attrs.get("text-anchor") == "middle" else "ls"
        try:
            draw.text((tx, ty), txt, fill=fc, font=fnt, anchor=anchor)
        except ValueError:
            draw.text((tx, ty - fs * s * 0.8), txt, fill=fc, font=fnt)

    out_file.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(out_file, "PNG")
    return {
        "ok": True,
        "engine": "pillow-fallback-2x",
        "path": str(out_file),
        "width": W,
        "height": H,
        "scale": s,
        "bytes": out_file.stat().st_size,
    }


def render_diagram(
    svg: str = "",
    html: str = "",
    nodes: list[dict[str, Any]] | None = None,
    edges: list[dict[str, Any]] | None = None,
    direction: str = "LR",
    theme: str = "light",
    title: str = "",
    subtitle: str = "",
    scale: float = 2.0,
    out_path: str = "",
    bp: BrowserPilot | None = None,
) -> dict[str, Any]:
    """统一技术框图渲染器：支持自定义 SVG、自定义 HTML 对比卡、或结构化 nodes/edges，默认直出 @2x PNG。"""
    svg_src = svg.strip()
    html_src = html.strip()

    if not svg_src and not html_src:
        if not nodes:
            raise VisualError("请提供 svg、html 或 nodes（结构化节点列表）三者之一")
        svg_src = build_precision_svg(
            nodes=nodes,
            edges=edges or [],
            direction=direction,
            theme=theme,
            title=title,
            subtitle=subtitle,
        )
    elif svg_src and theme:
        svg_src = apply_svg_theme(svg_src, theme=theme)

    if out_path:
        dest = Path(out_path)
        if not dest.is_absolute():
            dest = WORKSPACE_ROOT / dest
    else:
        ASSETS.mkdir(parents=True, exist_ok=True)
        dest = ASSETS / f"diagram-{int(time.time() * 1000)}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)

    # 若目标本身指定 .svg，直接落盘矢量源文件
    if dest.suffix.lower() == ".svg":
        if not svg_src:
            raise VisualError("HTML 模式输出路径需为 .png")
        dest.write_text(svg_src, encoding="utf-8")
        w, h = _extract_svg_dimensions(svg_src)
        return {"ok": True, "engine": "svg-source", "path": str(dest), "width": w, "height": h}

    # 若目标在 articles/<slug>/images/xxx.png 下，顺带把可复现源码落盘到 articles/<slug>/prompts/
    for parent in [dest.parent, *dest.parents]:
        if (parent / "meta.json").exists() or parent.parent.name == "articles":
            pdir = parent / "prompts"
            pdir.mkdir(parents=True, exist_ok=True)
            ext = ".svg" if svg_src else ".html"
            (pdir / f"{dest.stem}{ext}").write_text(svg_src or html_src, encoding="utf-8")
            break

    if bp is not None:
        try:
            return _render_via_browserpilot(bp, dest, svg_text=svg_src, html_text=html_src, scale=scale)
        except Exception:  # noqa: BLE001
            if not svg_src:
                raise
    if svg_src:
        return _fallback_pillow_svg_png(svg_src, dest, scale=scale)
    raise VisualError("HTML 对比卡渲染需要本机开启 BrowserPilot")


def capture_web_figure(
    bp: BrowserPilot,
    url: str,
    out_path: str = "",
    selector: str = "",
    xpath: str = "",
    wait_seconds: float = 1.5,
) -> dict[str, Any]:
    """从 arXiv HTML 论文、GitHub 仓库/PR 或官方技术博客无网格高清截取一手原图/实验表。

    自动在临时标签页打开、滚动定位并隐藏固定悬浮广告栏，截完立即关闭临时标签。
    严禁尝试自动登录或绕过人机验证码：若检测到验证码/登录拦截立即报错交回用户。
    """
    if not url.strip().startswith(("http://", "https://")):
        raise VisualError("url 必须是有效的 http/https 链接")

    env_id = bp.resolve_env(ensure_open=True)["id"]
    opened = bp.call("tab_open", env=env_id, url=url.strip())
    tab_id = opened.get("id") or opened.get("tabId") or ""
    if not tab_id:
        raise VisualError(f"无法在环境 {env_id} 打开链接：{url}")

    try:
        try:
            bp.call("page_wait_load", tabId=tab_id, timeout=30)
        except BPError:
            pass
        if wait_seconds > 0:
            time.sleep(min(float(wait_seconds), 10.0))

        # 检测是否被验证码或强制登录页拦截（严格遵守红线，绝不绕过）
        gate = bp.js_json(
            tab_id,
            """(()=>{
              const t = (document.title || '') + ' ' + ((document.body && document.body.innerText) || '').slice(0, 800);
              const blocked = /verify you are human|cloudflare|captcha|安全验证|人机验证/i.test(t)
                && document.querySelectorAll('iframe[src*="turnstile"],iframe[src*="recaptcha"],iframe[src*="hcaptcha"],#challenge-running').length > 0;
              return JSON.stringify({blocked, title: document.title || ''});
            })()""",
        ) or {}
        if isinstance(gate, dict) and gate.get("blocked"):
            raise VisualError(f"目标页面触发人机验证拦截（{gate.get('title')}），已停止自动截取，请换公开信源或手动处理")

        # 清理遮挡视线的 Cookie 横幅与固定悬浮顶栏（不影响目标元素本身）
        if selector or xpath:
            bp.js_json(
                tab_id,
                """(()=>{
                  const sel = %s;
                  const xp = %s;
                  let target = null;
                  if (sel) target = document.querySelector(sel);
                  else if (xp) {
                    const r = document.evaluate(xp, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null);
                    target = r.singleNodeValue;
                  }
                  if (!target) return JSON.stringify({found: false});
                  for (const el of document.querySelectorAll('header,nav,[class*="cookie"],[id*="cookie"],[class*="banner"]')) {
                    const st = window.getComputedStyle(el);
                    if ((st.position === 'fixed' || st.position === 'sticky') && !el.contains(target)) {
                      el.style.visibility = 'hidden';
                    }
                  }
                  const preRect = target.getBoundingClientRect();
                  const blk = preRect.height > (window.innerHeight || 800) * 0.8 ? 'start' : 'center';
                  target.scrollIntoView({block: blk, inline: 'center'});
                  const rect = target.getBoundingClientRect();
                  return JSON.stringify({found: true, w: Math.round(rect.width), h: Math.round(rect.height)});
                })()"""
                % (json.dumps(selector), json.dumps(xpath)),
            )
            time.sleep(0.35)

        shot_kwargs: dict[str, Any] = {"tabId": tab_id, "grid": False}
        if selector:
            shot_kwargs["selector"] = selector
        elif xpath:
            shot_kwargs["xpath"] = xpath

        res = bp.call("page_screenshot", **shot_kwargs)
        shot_src = res.get("path") if isinstance(res, dict) else ""
        if not shot_src or not Path(shot_src).exists():
            raise VisualError("页面截图未返回有效图片文件")

        if out_path:
            dest = Path(out_path)
            if not dest.is_absolute():
                dest = WORKSPACE_ROOT / dest
        else:
            ASSETS.mkdir(parents=True, exist_ok=True)
            dest = ASSETS / f"capture-{int(time.time() * 1000)}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(Path(shot_src).read_bytes())

        from PIL import Image

        with Image.open(dest) as im:
            w, h = im.size

        return {
            "ok": True,
            "url": url,
            "selector": selector or xpath or "viewport",
            "path": str(dest),
            "width": w,
            "height": h,
            "bytes": dest.stat().st_size,
        }
    finally:
        try:
            bp.call("tab_close", tabId=tab_id)
        except Exception:  # noqa: BLE001
            pass
