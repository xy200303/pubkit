"""极简编辑部版式：照着一篇「原生手写」的公众号好文提炼出来的参数。

参考样本（LeapCore 1.8 那篇）的实测参数：
  正文 15px / 行距 1.9 / 正文色 rgb(31,41,55)
  唯一强调色 rgb(122,79,214) 紫，只给关键词和加粗
  段间距 24px，转场处 48px
  图片居中、宽 478px 级、无边框装饰
  没有引用块、没有花哨标题组件

所以这套版式的核心不是「加东西」，而是「克制」：一个强调色、两种段距、图大字小。
"""
from __future__ import annotations

import html as pyhtml
import re

INK = "#1f2937"        # rgb(31,41,55)
SUB = "#6b7f93"        # rgb(107,127,147)
ACCENT = "#7a4fd6"     # rgb(122,79,214)
CODE_BG = "#f7f7fa"
CODE_FG = "#5b3fb8"

FONT = (
    "-apple-system,BlinkMacSystemFont,'PingFang SC','Helvetica Neue',"
    "'Microsoft YaHei',sans-serif"
)
MONO = "Menlo,Monaco,Consolas,'Liberation Mono',monospace"

BODY = "15px"
LH = "1.9"


def _inline(text: str) -> str:
    t = pyhtml.escape(text, quote=False)
    t = re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        lambda m: f'<a href="{m.group(2)}" style="color:{ACCENT};text-decoration:none;">{m.group(1)}</a>',
        t,
    )
    t = re.sub(r"\*\*([^*]+)\*\*", lambda m: f'<strong style="color:{ACCENT};font-weight:600;">{m.group(1)}</strong>', t)
    t = re.sub(
        r"`([^`]+)`",
        lambda m: (
            f'<code style="background:{CODE_BG};color:{CODE_FG};border-radius:3px;'
            f'padding:1px 5px;font-size:13px;font-family:{MONO};">{m.group(1)}</code>'
        ),
        t,
    )
    t = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", t)
    return t


def _p(text: str) -> str:
    return (
        f'<p style="margin:0 0 24px;font-size:{BODY};line-height:{LH};'
        f'color:{INK};letter-spacing:.3px;text-align:justify;">{_inline(text)}</p>'
    )


def _h1(text: str) -> str:
    return (
        f'<h1 style="margin:6px 0 28px;font-size:20px;line-height:1.6;font-weight:600;'
        f'color:{INK};text-align:center;letter-spacing:.5px;">{_inline(text)}</h1>'
    )


def _h2(text: str) -> str:
    return (
        f'<h2 style="margin:44px 0 16px;font-size:17px;line-height:1.6;font-weight:600;'
        f'color:{ACCENT};letter-spacing:.3px;">{_inline(text)}</h2>'
    )


def _h3(text: str) -> str:
    return (
        f'<h3 style="margin:32px 0 12px;font-size:16px;line-height:1.6;font-weight:600;'
        f'color:{INK};">{_inline(text)}</h3>'
    )


def _quote(text: str) -> str:
    return (
        f'<blockquote style="margin:28px 0;padding:2px 0 2px 14px;'
        f'border-left:2px solid {ACCENT};">'
        f'<p style="margin:0;font-size:14px;line-height:1.85;color:{SUB};'
        f'letter-spacing:.3px;">{_inline(text)}</p></blockquote>'
    )


def _ul(items: list[str]) -> str:
    lis = "".join(
        f'<li style="margin:0 0 10px;font-size:{BODY};line-height:{LH};color:{INK};'
        f'letter-spacing:.3px;"><span style="color:{ACCENT};">·</span> {_inline(i)}</li>'
        for i in items
    )
    return f'<ul style="margin:0 0 24px;padding-left:0;list-style:none;">{lis}</ul>'


def _ol(items: list[str]) -> str:
    lis = "".join(
        f'<li style="margin:0 0 12px;font-size:{BODY};line-height:{LH};color:{INK};'
        f'letter-spacing:.3px;">{_inline(i)}</li>'
        for i in items
    )
    return f'<ol style="margin:0 0 24px;padding-left:1.4em;">{lis}</ol>'


def _code(code: str) -> str:
    body = pyhtml.escape(code.rstrip("\n"), quote=False)
    return (
        f'<pre style="margin:28px 0;padding:14px 16px;background:{CODE_BG};'
        f'border-radius:6px;overflow-x:auto;max-width:100%;box-sizing:border-box;">'
        f'<code style="font-family:{MONO};font-size:13px;line-height:1.7;color:{INK};'
        f'white-space:pre;">{body}</code></pre>'
    )


def _hr() -> str:
    return '<hr style="border:none;margin:48px 0;height:0;">'


def _footer(text: str) -> str:
    return (
        f'<p style="margin:40px 0 8px;font-size:13px;line-height:1.8;color:{SUB};'
        f'text-align:center;letter-spacing:.3px;">{_inline(text)}</p>'
    )


def _img(src: str, alt: str = "") -> str:
    alt_attr = f' alt="{pyhtml.escape(alt)}"' if alt else ""
    return (
        f'<img src="{pyhtml.escape(src, quote=True)}"{alt_attr} '
        f'style="display:block;max-width:100%;margin:32px auto;border-radius:4px;">'
    )


def render_editorial(markdown: str, brand: str = "极客小云", footer: str = "") -> str:
    lines = markdown.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    first_block = True

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append(_code("\n".join(buf)))
            continue

        if not stripped:
            i += 1
            continue

        m = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if m:
            level, text = len(m.group(1)), m.group(2).strip()
            out.append(_h1(text) if level == 1 else _h2(text) if level == 2 else _h3(text))
            first_block = False
            i += 1
            continue

        m = re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)$", stripped)
        if m:
            out.append(_img(m.group(2), m.group(1)))
            i += 1
            continue

        if stripped.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            block = " ".join(buf)
            out.append(_quote(block) if not first_block else _quote(block))
            first_block = False
            continue

        if re.match(r"^[-*]\s+", stripped):
            buf = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                buf.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            out.append(_ul(buf))
            first_block = False
            continue

        if re.match(r"^\d+\.\s+", stripped):
            buf = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                buf.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            out.append(_ol(buf))
            first_block = False
            continue

        if re.match(r"^(-{3,}|\*{3,})$", stripped):
            out.append(_hr())
            i += 1
            continue

        # 普通段落
        buf = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or re.match(r"^(#{1,3}\s|>\s?|[-*]\s|\d+\.\s|```|-{3,}$|!\[)", nxt):
                break
            buf.append(nxt)
            i += 1
        out.append(_p(" ".join(buf)))
        first_block = False

    body = "\n".join(out)
    return (
        f'<section style="font-family:{FONT};font-size:{BODY};line-height:{LH};'
        f'color:{INK};">{body}{_footer(footer or f"— {brand} · 每天一篇 —")}</section>'
    )
