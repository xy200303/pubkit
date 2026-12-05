"""一源三端核心适配器（adapt.py）：

将同一份 articles/<slug>/body.md + meta.json 编译为三端最优格式：
  1. 微信公众号（wechat）：剥离首行 H1 → 替换 mmbiz 图床直链 → @wenyan-md/cli 原生编译内联 CSS HTML；
  2. CSDN（csdn）：强制校验 csdn_category 必填 → 剥离首行 H1 → 替换 csdnimg 图床直链 → 原生 GFM Markdown；
  3. 知乎专栏（zhihu）：强制校验 zhihu_column 必填 → 剥离首行 H1 → 替换 zhimg 图床直链 → @wenyan-md/core 语法树转换为知乎原生公式/表格/二级标题 HTML。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .cache import pick_wechat_style
from .env import AccountConfig, AccountConfigError, load_account
from .render import render_wechat_html, render_zhihu_wenyan

IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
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
# 1. 微信公众号适配（原生委托 @wenyan-md/cli 处理排版、公式、代码高亮与外链脚注）
# ==============================================================================
def resolve_article_custom_css(article_dir: Path, meta: dict[str, Any]) -> tuple[str, str]:
    """解析文章级自定义公众号主题 CSS（优先 meta.theme_css，其次文章目录下的 theme.css）。"""
    css_rel = str(meta.get("theme_css") or "").strip()
    if css_rel:
        cand = Path(css_rel)
        if not cand.is_absolute():
            cand = (article_dir / cand) if (article_dir / cand).is_file() else (article_dir.parent.parent / cand)
        if cand.is_file():
            return cand.read_text(encoding="utf-8"), cand.stem
    local_theme = article_dir / "theme.css"
    if local_theme.is_file():
        return local_theme.read_text(encoding="utf-8"), f"{article_dir.name}:theme.css"
    return "", ""


def adapt_for_wechat(
    markdown: str,
    image_map: dict[str, str] | None = None,
    theme: str = "auto",
    primary_color: str = "#0F4C81",
    font: str = "",
    footnote: bool = True,
    account: AccountConfig | str | None = None,
    custom_css: str = "",
    custom_theme_name: str = "",
) -> dict[str, Any]:
    md = strip_leading_h1(markdown)
    md = replace_image_urls(md, image_map or {})

    if not custom_css and theme in ("", "auto"):
        theme, primary_color = pick_wechat_style(account)

    html, render_meta = render_wechat_html(
        md,
        renderer="wenyan",
        theme=theme,
        primary_color=primary_color,
        font=font,
        footnote=footnote,
        custom_css=custom_css,
        custom_theme_name=custom_theme_name,
    )
    return {
        "html": html,
        "markdown": md,
        "theme": render_meta.get("theme", theme),
        "renderer": render_meta.get("renderer", "wenyan"),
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
# 3. 知乎专栏适配（委托 @wenyan-md/core 语法树 + getContentForZhihu 转换）
# ==============================================================================
def adapt_for_zhihu(markdown: str, image_map: dict[str, str] | None = None) -> dict[str, Any]:
    """将 Markdown 委托 @wenyan-md/core 转换为知乎专栏原生可识别的清洁语义 HTML。"""
    md = strip_leading_h1(markdown)
    md = replace_image_urls(md, image_map or {})
    clean_md = md.strip() + "\n"
    html = render_zhihu_wenyan(clean_md)
    return {
        "html": html,
        "markdown": clean_md,
    }
