"""微信公众号 HTML 排版引擎：集成 wxmd（13 套内联 CSS 主题）与纯 Python 极简/品牌兜底渲染。"""
from __future__ import annotations

import html as pyhtml
import json
import re
import subprocess
import time
from pathlib import Path

from .env import WORKSPACE_ROOT

ROOT = WORKSPACE_ROOT
BRIDGE = WORKSPACE_ROOT / "libs" / "wxmd" / "render.mjs"
ASSETS = WORKSPACE_ROOT / "assets"

WEMD_THEMES = [
    "academic-paper",
    "aurora-glass",
    "bauhaus",
    "cyberpunk-neon",
    "knowledge-base",
    "luxury-gold",
    "morandi-forest",
    "neo-brutalism",
    "receipt",
    "sunset-film",
    "doocs-default",
    "doocs-grace",
    "doocs-simple",
]

DOOCS_ALIAS = {
    "default": "doocs-default",
    "grace": "doocs-grace",
    "simple": "doocs-simple",
}


class RenderError(RuntimeError):
    pass


def render_wemd(markdown: str, theme: str = "doocs-default", primary_color: str = "#0F4C81", font: str = "") -> dict:
    resolved_theme = DOOCS_ALIAS.get(theme, theme)
    if resolved_theme not in WEMD_THEMES:
        resolved_theme = "doocs-default"
    if not BRIDGE.exists():
        raise RenderError(f"找不到 wxmd 渲染脚本：{BRIDGE}")

    payload = json.dumps(
        {
            "markdown": markdown,
            "theme": resolved_theme,
            "options": {"primaryColor": primary_color, "font": font},
        },
        ensure_ascii=False,
    )
    proc = subprocess.run(
        ["node", str(BRIDGE)],
        cwd=str(BRIDGE.parent),
        input=payload.encode("utf-8"),
        capture_output=True,
        timeout=120,
    )
    raw = proc.stdout.decode("utf-8", errors="replace")
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip().startswith("{")]
    if not lines:
        raise RenderError(f"wxmd 无输出：{proc.stderr.decode('utf-8', errors='replace')[-400:]}")
    data = json.loads(lines[-1])
    if not data.get("ok"):
        raise RenderError(f"wxmd 渲染失败：{data.get('error')}")
    return data


def render_editorial_fallback(markdown: str, primary_color: str = "#0F4C81") -> str:
    """无 Node 环境时的纯 Python 内联样式渲染兜底。"""
    ink = "#1f2937"
    sub = "#6b7280"
    code_bg = "#f6f8fa"
    font = "-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif"
    mono = "Menlo,Monaco,Consolas,monospace"

    def inline(t: str) -> str:
        s = pyhtml.escape(t, quote=False)
        s = re.sub(
            r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
            lambda m: f'<a href="{m.group(2)}" style="color:{primary_color};text-decoration:none;">{m.group(1)}</a>',
            s,
        )
        s = re.sub(
            r"\*\*([^*]+)\*\*",
            lambda m: f'<strong style="color:{primary_color};font-weight:600;">{m.group(1)}</strong>',
            s,
        )
        s = re.sub(
            r"`([^`]+)`",
            lambda m: (
                f'<code style="background:{code_bg};color:#b3271e;border-radius:3px;'
                f'padding:1px 5px;font-size:13.5px;font-family:{mono};">{m.group(1)}</code>'
            ),
            s,
        )
        return s

    lines = markdown.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            code_body = pyhtml.escape("\n".join(buf), quote=False)
            out.append(
                f'<pre style="margin:22px 0;padding:14px 16px;background:{code_bg};border-radius:6px;overflow-x:auto;">'
                f'<code style="font-family:{mono};font-size:13px;line-height:1.7;color:{ink};white-space:pre;">{code_body}</code></pre>'
            )
            continue
        m_img = re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)$", stripped)
        if m_img:
            alt, src = pyhtml.escape(m_img.group(1)), pyhtml.escape(m_img.group(2), quote=True)
            out.append(
                f'<img src="{src}" alt="{alt}" style="display:block;max-width:100%;height:auto;margin:24px auto;border-radius:4px;">'
            )
            i += 1
            continue
        m_h = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m_h:
            lvl, txt = len(m_h.group(1)), m_h.group(2).strip()
            size = "19px" if lvl <= 2 else "16.5px"
            out.append(
                f'<h2 style="margin:32px 0 14px;font-size:{size};line-height:1.5;font-weight:700;color:{primary_color};">'
                f"{inline(txt)}</h2>"
            )
            i += 1
            continue
        if stripped.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(
                f'<blockquote style="margin:20px 0;padding:10px 14px;border-left:3px solid {primary_color};background:#f8fafc;">'
                f'<p style="margin:0;font-size:14.5px;line-height:1.8;color:{sub};">{inline(" ".join(buf))}</p></blockquote>'
            )
            continue
        if re.match(r"^[-*]\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            lis = "".join(
                f'<li style="margin:0 0 8px;font-size:15.5px;line-height:1.85;color:{ink};">{inline(it)}</li>'
                for it in items
            )
            out.append(f'<ul style="margin:0 0 20px;padding-left:20px;">{lis}</ul>')
            continue
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            lis = "".join(
                f'<li style="margin:0 0 8px;font-size:15.5px;line-height:1.85;color:{ink};">{inline(it)}</li>'
                for it in items
            )
            out.append(f'<ol style="margin:0 0 20px;padding-left:22px;">{lis}</ol>')
            continue
        if re.match(r"^(-{3,}|\*{3,})$", stripped):
            out.append('<hr style="border:none;border-top:1px solid #e5e7eb;margin:30px 0;">')
            i += 1
            continue
        buf = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or re.match(r"^(#{1,4}\s|>\s?|[-*]\s|\d+\.\s|```|-{3,}$|!\[)", nxt):
                break
            buf.append(nxt)
            i += 1
        out.append(
            f'<p style="margin:0 0 20px;font-size:15.5px;line-height:1.88;color:{ink};letter-spacing:.3px;">'
            f"{inline(' '.join(buf))}</p>"
        )

    body = "\n".join(out)
    return f'<section style="font-family:{font};font-size:15.5px;line-height:1.88;color:{ink};">{body}</section>'


def render_wechat_html(
    markdown: str,
    renderer: str = "wemd",
    theme: str = "doocs-default",
    primary_color: str = "#0F4C81",
    font: str = "",
) -> tuple[str, dict]:
    if renderer in ("wemd", "doocs"):
        try:
            data = render_wemd(markdown, theme=theme, primary_color=primary_color, font=font)
            return data["html"], {"renderer": "wemd", "theme": data.get("theme")}
        except Exception:  # noqa: BLE001
            html = render_editorial_fallback(markdown, primary_color=primary_color)
            return html, {"renderer": "editorial-fallback", "theme": "minimal"}
    html = render_editorial_fallback(markdown, primary_color=primary_color)
    return html, {"renderer": "editorial", "theme": "minimal"}


def save_rendered_html(html: str, out_path: str | Path | None = None, tag: str = "wechat") -> str:
    if out_path:
        p = Path(out_path)
    else:
        ASSETS.mkdir(parents=True, exist_ok=True)
        p = ASSETS / f"{tag}-{int(time.time())}.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")
    return str(p)
