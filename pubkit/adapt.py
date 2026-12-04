"""一源三端核心适配器（adapt.py）：

将同一份 articles/<slug>/body.md + meta.json 编译为三端最优格式：
  1. 微信公众号（wechat）：剥离首行 H1 → 外部超链接自动转文末「参考链接 [n]」脚注 → wxmd 内联 CSS HTML；
  2. CSDN（csdn）：强制校验 csdn_category 必填 → 剥离首行 H1 → 保留原生 GFM Markdown（代码高亮/公式/表格/超链接）；
  3. 知乎专栏（zhihu）：强制校验 zhihu_column 必填 → 内置 md2zhihu 转换（LaTeX 转知乎原生 equation 公式标签、
     管道表格转标准 HTML <table>、标题层级归一为 h2/h3、代码块带 lang 属性、图片转 figure）→ 知乎清洁 HTML 与 .zhihu.md。
"""
from __future__ import annotations

import html as pyhtml
import json
import re
import urllib.parse
from pathlib import Path
from typing import Any

from .cache import pick_wechat_style
from .env import AccountConfig, AccountConfigError, load_account
from .render import render_wechat_html

IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\((https?://[^)\s]+)\)")
FENCE_SPLIT_RE = re.compile(r"(^```[\s\S]*?^```)", re.MULTILINE)


class ArticleValidationError(ValueError):
    pass


def load_article(article_dir: str | Path) -> tuple[Path, dict[str, Any], str]:
    d = Path(article_dir).expanduser().resolve()
    if not d.exists() or not d.is_dir():
        raise ArticleValidationError(f"文章目录不存在：{d}")
    meta_path = d / "meta.json"
    body_path = d / "body.md"
    if not meta_path.exists():
        raise ArticleValidationError(f"缺少 meta.json：{meta_path}")
    if not body_path.exists():
        raise ArticleValidationError(f"缺少 body.md：{body_path}")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    body = body_path.read_text(encoding="utf-8")
    return d, meta, body


def save_article_meta(article_dir: str | Path, meta: dict[str, Any]) -> None:
    d = Path(article_dir).expanduser().resolve()
    meta_path = d / "meta.json"
    tmp = meta_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(meta_path)


def validate_article(
    article_dir: str | Path,
    platforms: list[str],
    accounts_dir: Path | None = None,
    require_account: bool = True,
) -> tuple[Path, dict[str, Any], str, AccountConfig | None]:
    """发前硬校验：强制绑定 account 账号配置、标题、正文红线、封面存在性，以及 CSDN/知乎每篇强制必填的专栏字段。"""
    d, meta, body = load_article(article_dir)

    acct_cfg: AccountConfig | None = None
    acct_id = str(meta.get("account") or "").strip()
    if require_account:
        if not acct_id:
            raise ArticleValidationError(
                "meta.json 缺少强制必填字段 account（每篇文章必须绑定 accounts/<account>.env 中的对应运营账号）"
            )
        try:
            acct_cfg = load_account(acct_id, accounts_dir=accounts_dir)
        except AccountConfigError as e:
            raise ArticleValidationError(str(e)) from e
    elif acct_id:
        try:
            acct_cfg = load_account(acct_id, accounts_dir=accounts_dir)
        except AccountConfigError:
            acct_cfg = None

    title = str(meta.get("title") or "").strip()
    if not title:
        raise ArticleValidationError("meta.json 缺少必填字段 title")
    if len(body.strip()) < 20:
        raise ArticleValidationError("body.md 内容过短或为空")

    # 检查未脱敏本机绝对路径
    if re.search(r"([A-Za-z]:\\Users\\|/root/|/home/[a-zA-Z0-9_-]+/)", body):
        raise ArticleValidationError("body.md 含有本机绝对路径残留，请改为相对路径 images/xxx.png")

    cover_rel = str(meta.get("cover") or "").strip()
    if "wechat" in platforms:
        if not cover_rel:
            raise ArticleValidationError("微信公众号要求必填封面：请在 meta.json 设置 cover（如 images/cover.png）")
        cover_path = (d / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)
        if not cover_path.exists():
            raise ArticleValidationError(f"封面文件不存在：{cover_path}")

    if "csdn" in platforms:
        cat = str(meta.get("csdn_category") or "").strip()
        if not cat:
            raise ArticleValidationError(
                "meta.json 缺少强制必填字段 csdn_category（每篇文章必须明确指定 CSDN 分类专栏，不能放 .env）"
            )
        tags = meta.get("tags") or []
        if not tags or not isinstance(tags, list):
            raise ArticleValidationError("CSDN 要求在 meta.json 提供至少 1 个 tags 标签（如 [\"AI\", \"开源\"]）")

    if "zhihu" in platforms:
        col = str(meta.get("zhihu_column") or "").strip()
        if not col:
            raise ArticleValidationError(
                "meta.json 缺少强制必填字段 zhihu_column（每篇文章必须明确指定知乎收录专栏，不能放 .env）"
            )
        tags = meta.get("tags") or []
        if not tags or not isinstance(tags, list):
            raise ArticleValidationError("知乎要求在 meta.json 提供至少 1 个 tags 话题（如 [\"人工智能\"]）")

    if not meta.get("author"):
        meta["author"] = (acct_cfg.author_default() if acct_cfg else "") or "极客小云"

    return d, meta, body, acct_cfg


def strip_leading_h1(markdown: str) -> str:
    """三端编辑器均有独立标题栏，剥离正文首行一级标题防止重复。"""
    return re.sub(r"\A\s*#\s+[^\n]*\n*", "", markdown).lstrip("\n")


def _transform_outside_fences(markdown: str, fn) -> str:
    parts = FENCE_SPLIT_RE.split(markdown)
    out: list[str] = []
    for idx, chunk in enumerate(parts):
        if idx % 2 == 1:  # 代码块原样保护
            out.append(chunk)
        else:
            out.append(fn(chunk))
    return "".join(out)


def extract_local_images(markdown: str, base_dir: Path) -> dict[str, Path]:
    """提取代码块之外引用的全部本地图片路径。返回 {原始引用字符串: 本地绝对路径}。"""
    found: dict[str, Path] = {}

    def scan(chunk: str) -> str:
        for m in IMG_RE.finditer(chunk):
            raw_src = m.group(2).strip()
            if raw_src.startswith(("http://", "https://", "data:", "//")):
                continue
            p = Path(raw_src)
            resolved = p if p.is_absolute() else (base_dir / p)
            if resolved.exists():
                found[raw_src] = resolved.resolve()
        return chunk

    _transform_outside_fences(markdown, scan)
    return found


def replace_image_urls(markdown: str, url_map: dict[str, str]) -> str:
    if not url_map:
        return markdown

    def repl(chunk: str) -> str:
        def _sub(m: re.Match) -> str:
            alt, src = m.group(1), m.group(2).strip()
            if src in url_map:
                return f"![{alt}]({url_map[src]})"
            return m.group(0)

        return IMG_RE.sub(_sub, chunk)

    return _transform_outside_fences(markdown, repl)


# ==============================================================================
# 1. 微信公众号适配
# ==============================================================================
def convert_wechat_footnotes(markdown: str) -> str:
    """将非 mp.weixin.qq.com 外链抽成文末「参考链接」编号脚注（公众号普通正文外链不可点）。"""
    footnotes: list[tuple[str, str]] = []
    seen: dict[str, int] = {}

    def repl_chunk(chunk: str) -> str:
        def _sub(m: re.Match) -> str:
            label, url = m.group(1).strip(), m.group(2).strip()
            if "mp.weixin.qq.com" in url:
                return m.group(0)
            if url not in seen:
                footnotes.append((label, url))
                seen[url] = len(footnotes)
            idx = seen[url]
            return f"{label} [{idx}]"

        return LINK_RE.sub(_sub, chunk)

    converted = _transform_outside_fences(markdown, repl_chunk)
    if not footnotes:
        return converted

    ref_lines = ["", "---", "", "## 参考链接", ""]
    for i, (lbl, url) in enumerate(footnotes, 1):
        ref_lines.append(f"- [{i}] {lbl}：{url}")
    return converted.rstrip() + "\n" + "\n".join(ref_lines) + "\n"


def adapt_for_wechat(
    markdown: str,
    image_map: dict[str, str] | None = None,
    theme: str = "auto",
    primary_color: str = "#0F4C81",
    font: str = "",
    footnote: bool = True,
    account: AccountConfig | str | None = None,
) -> dict[str, Any]:
    md = strip_leading_h1(markdown)
    md = replace_image_urls(md, image_map or {})
    if footnote:
        md = convert_wechat_footnotes(md)

    if theme in ("", "auto"):
        theme, primary_color = pick_wechat_style(account)

    html, render_meta = render_wechat_html(
        md,
        renderer="wemd",
        theme=theme,
        primary_color=primary_color,
        font=font,
    )
    return {
        "html": html,
        "markdown": md,
        "theme": render_meta.get("theme", theme),
        "renderer": render_meta.get("renderer", "wemd"),
        "primary_color": primary_color,
    }


# ==============================================================================
# 2. CSDN 适配（原生双栏 Markdown 编辑器）
# ==============================================================================
def adapt_for_csdn(markdown: str, image_map: dict[str, str] | None = None) -> dict[str, Any]:
    md = strip_leading_h1(markdown)
    md = replace_image_urls(md, image_map or {})
    return {"markdown": md.strip() + "\n"}


# ==============================================================================
# 3. 知乎专栏适配（内置 md2zhihu：zhimg 图床 + 原生公式标签 + HTML 表格 + h2/h3 标题归一）
# ==============================================================================
def _zhihu_eq_tag(tex: str, block: bool = False) -> str:
    clean = tex.strip()
    encoded = urllib.parse.quote(clean)
    escaped = pyhtml.escape(clean, quote=True)
    img = (
        f'<img eeimg="1" src="https://www.zhihu.com/equation?tex={encoded}" '
        f'alt="{escaped}" data-formula="{escaped}">'
    )
    return f"<p>{img}</p>" if block else img


def _zhihu_inline(text: str) -> str:
    """行内转换顺序：保护行内代码 → 行内公式 $...$ → 图片 → 超链接 → 加粗 / 斜体。"""
    code_slots: list[str] = []

    def stash_code(m: re.Match) -> str:
        code_slots.append(f"<code>{pyhtml.escape(m.group(1), quote=False)}</code>")
        return f"\x00CODE{len(code_slots) - 1}\x00"

    s = re.sub(r"`([^`\n]+)`", stash_code, text)

    math_slots: list[str] = []

    def stash_math(m: re.Match) -> str:
        inner = m.group(1).strip()
        if not inner:
            return m.group(0)
        math_slots.append(_zhihu_eq_tag(inner, block=False))
        return f"\x00MATH{len(math_slots) - 1}\x00"

    # 匹配非转义单美元行内公式（排除 $100 这类后跟空白或纯数字价格的常见误判：右侧不以空白开头、不以空白结尾）
    s = re.sub(r"(?<!\\)\$(?!\s)([^$\n]+?)(?<!\s)\$", stash_math, s)

    s = pyhtml.escape(s, quote=False)

    # 行内图片与超链接
    s = re.sub(
        r"!\[([^\]]*)\]\((https?://[^)\s]+)\)",
        lambda m: f'<img src="{m.group(2)}" alt="{m.group(1)}">',
        s,
    )
    s = re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>',
        s,
    )
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", s)

    for idx, tag in enumerate(math_slots):
        s = s.replace(f"\x00MATH{idx}\x00", tag)
    for idx, tag in enumerate(code_slots):
        s = s.replace(f"\x00CODE{idx}\x00", tag)
    return s


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return bool(cells) and all(bool(re.match(r"^:?-{2,}:?$", c)) for c in cells)


def _split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def adapt_for_zhihu(markdown: str, image_map: dict[str, str] | None = None) -> dict[str, Any]:
    """将 Markdown 转换为知乎专栏原生可识别的清洁语义 HTML 及预处理 Markdown。"""
    md = strip_leading_h1(markdown)
    md = replace_image_urls(md, image_map or {})
    lines = md.replace("\r\n", "\n").split("\n")

    # 扫描正文最高标题级别，统一映射为知乎仅支持的两级标题 h2 / h3
    heading_levels = []
    in_fence = False
    for ln in lines:
        st = ln.strip()
        if st.startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            mh = re.match(r"^(#{1,6})\s+", st)
            if mh:
                heading_levels.append(len(mh.group(1)))
    top_level = min(heading_levels) if heading_levels else 2

    html_blocks: list[str] = []
    zhihu_md_blocks: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        raw = lines[i]
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        # 1) 围栏代码块 ```lang
        if stripped.startswith("```"):
            lang = stripped[3:].strip().split()[0] if stripped[3:].strip() else "text"
            i += 1
            buf: list[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            code_raw = "\n".join(buf)
            escaped_code = pyhtml.escape(code_raw, quote=False)
            lang_attr = pyhtml.escape(lang, quote=True)
            html_blocks.append(f'<pre lang="{lang_attr}"><code class="language-{lang_attr}">{escaped_code}</code></pre>')
            zhihu_md_blocks.append(f"```{lang}\n{code_raw}\n```")
            continue

        # 2) 块级公式 $$ ... $$
        if stripped.startswith("$$"):
            if stripped.endswith("$$") and len(stripped) > 4:
                tex = stripped[2:-2].strip()
                i += 1
            else:
                buf = [stripped[2:]] if len(stripped) > 2 else []
                i += 1
                while i < n and not lines[i].strip().endswith("$$"):
                    buf.append(lines[i])
                    i += 1
                if i < n:
                    tail = lines[i].strip()[:-2]
                    if tail:
                        buf.append(tail)
                    i += 1
                tex = "\n".join(buf).strip()
            eq_html = _zhihu_eq_tag(tex, block=True)
            html_blocks.append(eq_html)
            zhihu_md_blocks.append(eq_html)
            continue

        # 3) 独立图片行 ![alt](url)
        m_img = re.match(r"^!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)$", stripped)
        if m_img:
            alt, src = m_img.group(1).strip(), m_img.group(2).strip()
            src_esc = pyhtml.escape(src, quote=True)
            cap = f"<figcaption>{pyhtml.escape(alt)}</figcaption>" if alt else ""
            html_blocks.append(f'<figure><img src="{src_esc}" data-rawwidth="1080">{cap}</figure>')
            zhihu_md_blocks.append(f"![{alt}]({src})")
            i += 1
            continue

        # 4) Markdown 管道表格
        if "|" in stripped and (i + 1) < n and _is_table_sep(lines[i + 1]):
            headers = _split_table_row(lines[i])
            i += 2  # 跳过表头与分隔行
            rows: list[list[str]] = []
            while i < n and "|" in lines[i].strip() and lines[i].strip():
                rows.append(_split_table_row(lines[i]))
                i += 1
            th_html = "".join(f"<th>{_zhihu_inline(h)}</th>" for h in headers)
            tr_html = "".join(
                "<tr>" + "".join(f"<td>{_zhihu_inline(c)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            tbl = f"<table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table>"
            html_blocks.append(tbl)
            zhihu_md_blocks.append(tbl)
            continue

        # 5) 标题（归一为知乎 h2 / h3）
        m_h = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m_h:
            lvl, txt = len(m_h.group(1)), m_h.group(2).strip()
            tag = "h2" if lvl <= top_level else "h3"
            md_prefix = "##" if tag == "h2" else "###"
            html_blocks.append(f"<{tag}>{_zhihu_inline(txt)}</{tag}>")
            zhihu_md_blocks.append(f"{md_prefix} {txt}")
            i += 1
            continue

        # 6) 引用块
        if stripped.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            joined = " ".join(x for x in buf if x)
            html_blocks.append(f"<blockquote>{_zhihu_inline(joined)}</blockquote>")
            zhihu_md_blocks.append("> " + joined)
            continue

        # 7) 无序列表
        if re.match(r"^[-*+]\s+", stripped):
            items = []
            while i < n and re.match(r"^[-*+]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*+]\s+", "", lines[i].strip()))
                i += 1
            html_blocks.append("<ul>" + "".join(f"<li>{_zhihu_inline(it)}</li>" for it in items) + "</ul>")
            zhihu_md_blocks.append("\n".join(f"- {it}" for it in items))
            continue

        # 8) 有序列表
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            html_blocks.append("<ol>" + "".join(f"<li>{_zhihu_inline(it)}</li>" for it in items) + "</ol>")
            zhihu_md_blocks.append("\n".join(f"{idx}. {it}" for idx, it in enumerate(items, 1)))
            continue

        # 9) 分割线
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            html_blocks.append("<hr>")
            zhihu_md_blocks.append("---")
            i += 1
            continue

        # 10) 普通段落
        buf = [stripped]
        i += 1
        while i < n:
            nxt = lines[i].strip()
            if not nxt or re.match(r"^(#{1,6}\s|>\s?|[-*+]\s|\d+\.\s|```|\$\$|-{3,}$|\*{3,}$|!\[)", nxt):
                break
            if "|" in nxt and (i + 1) < n and _is_table_sep(lines[i + 1]):
                break
            buf.append(nxt)
            i += 1
        para = " ".join(buf)
        html_blocks.append(f"<p>{_zhihu_inline(para)}</p>")
        zhihu_md_blocks.append(para)

    return {
        "html": "\n".join(html_blocks),
        "markdown": "\n\n".join(zhihu_md_blocks) + "\n",
    }
