"""品牌排版：Markdown -> 公众号内联样式 HTML（纯 Python，无 node 依赖）。

和 wenyan 的区别：这里不做通用主题，只为「极客小云」这一个账号做一套固定版式，
组件（导语卡、章节标题、要点条、引用、代码、结尾）全部固定，渲染结果可预期。

设计约束（公众号编辑器）：
- 只能用行内 style，不能用 class / <style> / 外部 CSS；
- 只用 section/p/h2/h3/ul/li/blockquote/pre/code/strong/span/a/br/hr 这些安全标签；
- 不用 flex/grid（公众号会清洗），一律用 padding / border 做版式。
"""
from __future__ import annotations

import html as pyhtml
import re

# 深蓝 + 亮青，和封面配色一致
INK = "#1a1a1a"
SUB = "#6b7280"
ACCENT = "#2f62c9"
ACCENT_SOFT = "#eef3fd"
CODE_BG = "#f6f8fa"
DIVIDER = "#e5e7eb"

FONT = (
    "-apple-system,BlinkMacSystemFont,'PingFang SC','Helvetica Neue',"
    "'Microsoft YaHei',sans-serif"
)
MONO = "Menlo,Monaco,Consolas,'Liberation Mono',monospace"


def _inline(text: str) -> str:
    """行内元素：链接 / 加粗 / 行内代码 / 斜体。先转义，再替换。"""
    t = pyhtml.escape(text, quote=False)
    t = re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        lambda m: (
            f'<a href="{m.group(2)}" style="color:{ACCENT};text-decoration:none;'
            f'border-bottom:1px solid {ACCENT_SOFT};">{m.group(1)}</a>'
        ),
        t,
    )
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(
        r"`([^`]+)`",
        lambda m: (
            f'<code style="background:{CODE_BG};border-radius:3px;padding:1px 5px;'
            f'font-family:{MONO};font-size:14px;color:#b3271e;">{m.group(1)}</code>'
        ),
        t,
    )
    t = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", t)
    return t


def _p(text: str) -> str:
    return (
        f'<p style="margin:0 0 18px;font-size:16px;line-height:1.85;color:{INK};'
        f'letter-spacing:.3px;">{_inline(text)}</p>'
    )


def _h1(text: str) -> str:
    return (
        f'<h1 style="margin:8px 0 6px;font-size:23px;line-height:1.45;color:{INK};'
        f'font-weight:700;letter-spacing:.2px;">{_inline(text)}</h1>'
    )


def _h2(text: str) -> str:
    return (
        f'<h2 style="margin:34px 0 14px;font-size:19px;line-height:1.5;color:{INK};'
        f'font-weight:700;">'
        f'<span style="display:inline-block;width:4px;height:17px;background:{ACCENT};'
        f'border-radius:2px;margin-right:8px;vertical-align:-2px;"></span>'
        f"{_inline(text)}</h2>"
    )


def _h3(text: str) -> str:
    return (
        f'<h3 style="margin:24px 0 10px;font-size:16.5px;color:{INK};font-weight:600;">'
        f"{_inline(text)}</h3>"
    )


def _quote(text: str) -> str:
    return (
        f'<blockquote style="margin:20px 0;padding:14px 16px;background:{ACCENT_SOFT};'
        f'border-left:3px solid {ACCENT};border-radius:0 6px 6px 0;">'
        f'<p style="margin:0;font-size:15.5px;line-height:1.8;color:#334155;">'
        f"{_inline(text)}</p></blockquote>"
    )


def _ul(items: list[str]) -> str:
    lis = "".join(
        f'<li style="margin:0 0 8px;font-size:16px;line-height:1.8;color:{INK};">'
        f"{_inline(i)}</li>"
        for i in items
    )
    return f'<ul style="margin:0 0 18px;padding-left:22px;">{lis}</ul>'


def _ol(items: list[str]) -> str:
    lis = "".join(
        f'<li style="margin:0 0 8px;font-size:16px;line-height:1.8;color:{INK};">'
        f"{_inline(i)}</li>"
        for i in items
    )
    return f'<ol style="margin:0 0 18px;padding-left:24px;">{lis}</ol>'


def _code(code: str, lang: str = "") -> str:
    body = pyhtml.escape(code.rstrip("\n"), quote=False)
    head = (
        f'<span style="display:inline-block;width:8px;height:8px;border-radius:50%;'
        f'background:#ff5f57;margin-right:6px;"></span>'
        f'<span style="display:inline-block;width:8px;height:8px;border-radius:50%;'
        f'background:#febc2e;margin-right:6px;"></span>'
        f'<span style="display:inline-block;width:8px;height:8px;border-radius:50%;'
        f'background:#28c840;"></span>'
    )
    return (
        f'<section style="margin:20px 0;border-radius:8px;overflow:hidden;'
        f'border:1px solid {DIVIDER};">'
        f'<section style="padding:8px 12px;background:#eef1f4;">{head}</section>'
        f'<pre style="margin:0;padding:14px 16px;background:{CODE_BG};overflow-x:auto;">'
        f'<code style="font-family:{MONO};font-size:13px;line-height:1.7;color:#24292f;">'
        f"{body}</code></pre></section>"
    )


def _lede(text: str) -> str:
    return (
        f'<section style="margin:14px 0 26px;padding:16px 18px;background:{ACCENT_SOFT};'
        f'border-radius:8px;">'
        f'<p style="margin:0;font-size:15.5px;line-height:1.8;color:#334155;">'
        f"{_inline(text)}</p></section>"
    )


def _hr() -> str:
    return f'<hr style="border:none;border-top:1px solid {DIVIDER};margin:30px 0;">'


def _footer(text: str) -> str:
    return (
        f'<p style="margin:26px 0 8px;font-size:13.5px;line-height:1.9;color:{SUB};'
        f'text-align:center;">{_inline(text)}</p>'
    )


def render_brand(markdown: str, brand: str = "极客小云", footer: str = "") -> str:
    """把 Markdown 渲染成本账号风格的公众号 HTML。"""
    lines = markdown.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    first_block_done = False

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append(_code("\n".join(buf), lang))
            continue

        if not stripped:
            i += 1
            continue

        m = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if m:
            level, text = len(m.group(1)), m.group(2).strip()
            out.append(_h1(text) if level == 1 else _h2(text) if level == 2 else _h3(text))
            first_block_done = True
            i += 1
            continue

        if stripped.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            block = " ".join(buf)
            out.append(_lede(block) if not first_block_done else _quote(block))
            first_block_done = True
            continue

        if re.match(r"^[-*]\s+", stripped):
            buf = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                buf.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            out.append(_ul(buf))
            first_block_done = True
            continue

        if re.match(r"^\d+\.\s+", stripped):
            buf = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                buf.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            out.append(_ol(buf))
            first_block_done = True
            continue

        if re.match(r"^(-{3,}|\*{3,})$", stripped):
            out.append(_hr())
            i += 1
            continue

        # 普通段落：吃到空行或下一个块级标记
        buf = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or re.match(r"^(#{1,3}\s|>\s?|[-*]\s|\d+\.\s|```|-{3,}$)", nxt):
                break
            buf.append(nxt)
            i += 1
        out.append(_p(" ".join(buf)))
        first_block_done = True

    tail = _footer(footer or f"— {brand} · 每天十分钟 —")
    body = "\n".join(out)
    return (
        f'<section style="font-family:{FONT};font-size:16px;line-height:1.85;'
        f'color:{INK};padding:0 2px;">{body}{tail}</section>'
    )
