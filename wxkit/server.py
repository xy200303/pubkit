"""wxkit：本地公众号排版/发布 MCP 服务（FastAPI + MCP streamable HTTP）。

工具分四组：

  排版   md_render
  素材   cover_generate / image_generate / image_download / wx_upload_image / md_embed_images
  草稿   wx_create_draft / wx_edit_draft / wx_list_drafts / wx_preview_url
  发布   wx_publish / wx_status

约定：
  - 所有工具都返回 {"ok": true/false, ...}，失败带 error 与异常类型；
  - 渲染统一收口在 render_any()，三种 renderer 参数一致；
  - 图片优先走官方接口（AppID/Secret），浏览器只负责编辑器交互。
"""
from __future__ import annotations

import json
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP

from .bp import BPError, BrowserPilot
from .brand import render_brand
from .diagram import mermaid_to_dot_stub, render_dot
from .sketch import render as render_sketch
from .editor import EditorError, WeChatEditor
from .history import record as history_record
from .image import download_image, generate_image, poll_task, submit_task
from .render import render_html, save_html
from .editorial import render_editorial
from .wemd import THEMES as WEMD_THEMES
from .wemd import render_wemd
from .wxapi import add_draft as api_add_draft
from .wxapi import status as wx_api_status
from .wxapi import upload_article_image, upload_material_image

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STATE.mkdir(exist_ok=True)

mcp = FastMCP("wxkit", stateless_http=True)

LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
CALL_LOG = LOG_DIR / "tool-calls.jsonl"


def logged(fn):
    """记录每次工具调用：名字、参数摘要、耗时、结果。写到 logs/tool-calls.jsonl。"""
    import functools

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        t0 = time.time()
        status, extra = "ok", {}
        try:
            res = fn(*args, **kwargs)
            if isinstance(res, dict) and res.get("ok") is False:
                status, extra = "error", {"error": str(res.get("error"))[:200]}
            return res
        except Exception as e:  # noqa: BLE001
            status, extra = "exception", {"error": f"{type(e).__name__}: {e}"[:200]}
            raise
        finally:
            try:
                brief = {}
                for k, v in list(kwargs.items())[:6]:
                    brief[k] = (str(v)[:60] + "…") if len(str(v)) > 60 else v
                if args:
                    brief["_args"] = len(args)
                with CALL_LOG.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(
                        {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": fn.__name__,
                         "ms": int((time.time() - t0) * 1000), "status": status,
                         "args": brief, **extra}, ensure_ascii=False) + "\n")
            except Exception:  # noqa: BLE001
                pass

    return wrapper


STYLE_POOL = [
    ("default", "#0F4C81"),
    ("grace", "#2F5D50"),
    ("simple", "#B3414A"),
    ("grace", "#4B3F72"),
    ("default", "#C2610F"),
]


def pick_style() -> tuple[str, str]:
    """按轮换表挑一套视觉，避开上一期用过的组合。"""
    from .history import load as _load

    last = (_load().get("last_style") or {})
    last_combo = (last.get("theme"), last.get("primary_color"))
    for combo in STYLE_POOL:
        if combo != last_combo:
            return combo
    return STYLE_POOL[0]

_bp: BrowserPilot | None = None


# ---------------------------------------------------------------- 基础设施
def bp() -> BrowserPilot:
    global _bp
    if _bp is None:
        _bp = BrowserPilot()
    return _bp


def editor(tab: str | None = None) -> WeChatEditor:
    return WeChatEditor(bp(), tab=tab)


HINTS = [
    ("缺少封面图", "先调 image_generate 或 image_download 拿到图片，再传 cover_path"),
    ("缺少配置：WX_APPID", "在项目根目录 .env 填 WX_APPID / WX_SECRET，并把出口 IP 加进公众号白名单"),
    ("40164", "出口 IP 不在白名单：后台 → 设置与开发 → 基本配置 → IP 白名单，加 42.194.149.138"),
    ("48001", "账号没有该接口权限（未认证订阅号常见），图片改走浏览器上传"),
    ("缺少 IMAGE_API_KEY", "在 .env 里填 IMAGE_API_KEY"),
    ("正文粘贴失败", "重试一次；若仍失败，检查浏览器里是否有弹层挡住编辑器"),
    ("预览", "草稿已保存，可先用 wx_list_drafts 确认，稍后调 wx_preview_url 重取"),
    ("掉登录", "让用户在浏览器里重新扫码登录公众号后台"),
]


def _err(e: Exception, step: str = "") -> dict:
    msg = str(e)
    hint = next((h for k, h in HINTS if k in msg), "")
    out = {"ok": False, "error": msg, "type": type(e).__name__}
    if step:
        out["step"] = step
    if hint:
        out["hint"] = hint
    return out


def render_any(
    markdown: str,
    font: str = "",
    renderer: str = "doocs",
    theme: str = "default",
    highlight: str = "solarized-light",
    footnote: bool = True,
    primary_color: str = "#0F4C81",
    mac_code_block: bool = True,
) -> tuple[str, dict]:
    """统一渲染入口：doocs（默认）| wenyan | brand | editorial | wemd。

    正文开头的一级标题会被去掉：公众号编辑器自己有「标题」字段，
    正文再写一遍就是重复。
    """
    markdown = re.sub(r"\A\s*#\s+[^\n]*\n?", "", markdown)
    if renderer == "doocs":
        # 统一走 wxmd：doocs 的 3 套主题已转成静态 CSS，不再依赖 tools/doocs-md
        theme_map = {"default": "doocs-default", "grace": "doocs-grace", "simple": "doocs-simple"}
        data = render_wemd(markdown, theme=theme_map.get(theme, "doocs-default"), primary_color=primary_color, font=font)
        return data["html"], {"renderer": "doocs", "theme": data.get("theme")}
    if renderer == "brand":
        return render_brand(markdown), {"renderer": "brand"}
    if renderer == "editorial":
        return render_editorial(markdown), {"renderer": "editorial", "theme": "minimal"}
    if renderer == "wemd":
        data = render_wemd(markdown, theme=theme if theme in WEMD_THEMES else "morandi-forest", primary_color=primary_color, font=font)
        return data["html"], {"renderer": "wemd", "theme": data.get("theme")}
    return render_html(markdown, theme=theme, highlight=highlight, footnote=footnote), {
        "renderer": "wenyan",
        "theme": theme,
    }


def cover_warning(path: str) -> str:
    """封面比例偏离 2.35:1 太多时给提示（不阻断）。"""
    try:
        from PIL import Image as _Img

        with _Img.open(path) as im:
            w, h = im.size
        ratio = w / h
        if abs(ratio - 2.35) > 0.6:
            return f"封面比例 {ratio:.2f}:1 偏离公众号推荐的 2.35:1，会被裁切；建议 aspect_ratio=21:9"
    except Exception:  # noqa: BLE001
        pass
    return ""


IMG_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")


def _md_base_dir(markdown: str, md_dir: str = "") -> Path | None:
    """文章目录：显式传 md_dir 就用它，否则看 md 里是否有 images/ 并回退到 cwd。"""
    if md_dir:
        return Path(md_dir)
    return None


def local_images(markdown: str, base_dir: Path | None = None) -> dict[str, Path]:
    """找出 md 里的本地图片路径（跳过 http/data）。

    base_dir 用来解析相对路径：文章按目录存放后，md 里的 images/x.png
    是相对文章目录的，不是相对仓库根目录。
    """
    out: dict[str, Path] = {}
    for m in IMG_MD_RE.finditer(markdown):
        src = m.group(2)
        if src.startswith(("http://", "https://", "data:")):
            continue
        p = Path(src)
        if not p.is_absolute():
            cand = (base_dir / src) if base_dir else None
            p = cand if cand and cand.exists() else (ROOT / src)
        if p.exists():
            out[src] = p
    return out


def embed_images_api(markdown: str) -> tuple[str, int]:
    """本地图片 → 官方图床直链（走 AppID/Secret，不碰浏览器）。"""
    imgs = local_images(markdown)
    if not imgs:
        return markdown, 0
    out = markdown
    for src, path in imgs.items():
        res = upload_article_image(str(path))
        out = out.replace(f"]({src})", f"]({res['url']})")
    return out, len(imgs)


# ---------------------------------------------------------------- 排版
def _grab_qr(kind: str = "preview") -> str:
    """尽力取二维码，失败不影响主流程。"""
    try:
        ed = editor(None)
        return str(ed.capture_qr(kind))
    except Exception:  # noqa: BLE001
        return ""


@mcp.tool()
@logged
def md_render(
    markdown: str,
    renderer: str = "doocs",
    theme: str = "default",
    primary_color: str = "#0F4C81",
    footnote: bool = True,
    mac_code_block: bool = True,
    include_html: bool = False,
    font: str = "",
) -> dict:
    """把 Markdown 渲染成带内联样式的、可直接粘贴进公众号编辑器的 HTML。

    renderer:
      doocs （默认，版式最专业）theme=default|grace|simple，primary_color 任意 hex
      wenyan（8 套主题）   theme=default|orangeheart|lapis|pie|maize|purple|rainbow|phycat
      brand （本账号固定版式，纯 Python）
    footnote=True 时链接转成文末脚注。
    not_for: 只想看排版效果或直接出稿（用 wx_create_draft，它一步到位）。
    """
    try:
        if theme == "auto":
            theme, primary_color = pick_style()
        html, meta = render_any(
            markdown,
            font=font,
            renderer=renderer,
            theme=theme,
            footnote=footnote,
            primary_color=primary_color,
            mac_code_block=mac_code_block,
        )
        path = save_html(html)
        stats = {
            "chars": len(html),
            "headings": html.count("<h1") + html.count("<h2") + html.count("<h3"),
            "styled_nodes": html.count("style="),
        }
        out = {"ok": True, "html_path": path, **stats, **meta, "primary_color": primary_color}
        if include_html:
            out["html"] = html
        return out
    except Exception as e:  # noqa: BLE001
        return _err(e, step="render")


# ---------------------------------------------------------------- 素材
@mcp.tool()
@logged
def image_generate(
    prompt: str,
    aspect_ratio: str = "",
    resolution: str = "",
    reference: str = "",
    wait: bool = True,
) -> dict:
    """AI 生图（HiAPI 任务式接口），落盘到 assets/，返回本地路径。

    封面建议 aspect_ratio=21:9；reference 传本地图则转图生图（保持风格一致）。
    wait=False 只提交任务，立刻返回 task_id，之后用 image_task 取结果。
    not_for: 需要逐字精确的图表/流程图（用 diagram_render）。
    """
    try:
        if not wait:
            return submit_task(prompt, aspect_ratio=aspect_ratio, resolution=resolution, ref=reference)
        return generate_image(prompt, aspect_ratio=aspect_ratio, resolution=resolution, ref=reference)
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool()
@logged
def image_task(task_id: str, timeout: int = 120) -> dict:
    """查询生图任务状态；完成时下载到 assets/ 并返回 path。

    status: running（还没好，稍后再查）/ success（已落盘）
    not_for: 想同步等结果（用 image_generate 的默认 wait=True）。
    """
    try:
        return poll_task(task_id, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return _err(e, step="image_task")


@mcp.tool()
@logged
def image_download(url: str) -> dict:
    """下载网络图片到 assets/（用于「自己上网找素材」），返回本地路径。

    not_for: 版权不明的商用图（用 image_generate 自己生成）。
    """
    try:
        return download_image(url)
    except Exception as e:  # noqa: BLE001
        return _err(e)


FLOW_STYLE = {
    "hand": (
        "A hand-drawn whiteboard flowchart, {direction}, rounded rectangles connected by arrows, "
        "blue and orange marker pen linework on white paper, visible marker texture, minimal, "
        "generous white space, no decoration, no other text."
    ),
    "notebook": (
        "A hand-drawn flowchart sketched in a grid notebook, {direction}, boxes connected by arrows, "
        "blue ballpoint pen linework, slight wobble, warm paper, minimal, no other text."
    ),
}


def _flow_prompt(nodes, edges, direction, style, title) -> str:
    """把节点/连线拼成给 gpt-image-2 的提示词。关键是逐字给出中文文案。"""
    labels = {n["id"]: str(n.get("label", n["id"])) for n in nodes}
    order = [labels[n["id"]] for n in nodes]
    dir_cn = "horizontal, left to right" if direction.upper() == "LR" else "vertical, top to bottom"
    body = FLOW_STYLE.get(style, FLOW_STYLE["hand"]).format(direction=dir_cn)

    lines = [
        body,
        "Boxes in this order: " + " / ".join(order) + ".",
        "Connections: " + "; ".join(
            f"{labels.get(e['from'], e['from'])} -> {labels.get(e['to'], e['to'])}"
            + (f" labeled with {e['label']}" if e.get("label") else "")
            for e in edges
        ) + ".",
        "All text inside the boxes must be written exactly as given in Chinese, correct characters, "
        "clean handwriting, large and legible. Do not invent any extra words.",
    ]
    if title:
        lines.insert(1, f"Title at the top in Chinese: {title}.")
    return " ".join(lines)


@mcp.tool()
@logged
def diagram_render(
    nodes: list[dict] | None = None,
    edges: list[dict] | None = None,
    direction: str = "LR",
    theme: str = "light",
    style: str = "hand",
    title: str = "",
    aspect_ratio: str = "16:9",
    resolution: str = "2K",
    engine: str = "ai",
    dot: str = "",
) -> dict:
    """画流程图 / 结构图，默认用 AI 生图（手绘白板风，中文文字准确）。

    nodes=[{"id":"a","label":"选题"},{"id":"b","label":"抓数据"}]
    edges=[{"from":"a","to":"b"},{"from":"b","to":"a","label":"返工"}]
    style: hand（马克笔白板）/ notebook（圆珠笔网格本）
    engine: ai（默认，好看）/ svg（兜底：纯代码绘制，线条抖动但版式朴素）
    not_for: 需要像素级精确的坐标轴、大量文字或严格拓扑（那用 engine="svg" 或另画）。
    """
    try:
        if engine == "svg" or (dot and not nodes):
            src = dot or ""
            return render_dot(src, theme=theme) if dot else render_sketch(
                nodes or [], edges or [], direction=direction, theme=theme
            )
        if not nodes:
            return {"ok": False, "error": "engine=ai 需要 nodes（至少一个节点）"}
        prompt = _flow_prompt(nodes, edges or [], direction, style, title)
        res = generate_image(prompt, aspect_ratio=aspect_ratio, resolution=resolution)
        res["prompt"] = prompt
        return res
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool()
@logged
def md_localize_images(markdown: str = "", path: str = "", write_back: bool = True, md_dir: str = "") -> dict:
    """把 Markdown 里的本地图片路径批量转成公众号图床直链（mmbiz）。

    markdown: 直接给 md 文本；path: 或给 .md 文件路径（write_back=True 会原地改写该文件）
    同一张图（按内容哈希）只上传一次，之后走缓存，不重复占用接口配额。

    建议流程：写完 md → 本工具转直链 → wx_create_draft(markdown=...)，这样 md 本身就是可移植的。
    """
    try:
        target: Path | None = Path(path).expanduser() if path else None
        if target and not target.is_absolute():
            target = ROOT / target
        text = markdown
        base_dir: Path | None = Path(md_dir).expanduser() if md_dir else None
        if target:
            if not target.exists():
                return {"ok": False, "error": f"文件不存在：{target}"}
            text = target.read_text(encoding="utf-8")
            base_dir = base_dir or target.parent

        imgs = local_images(text, base_dir)
        if not imgs:
            return {"ok": True, "uploaded": 0, "cached": 0, "markdown": text,
                    "note": "没有本地图片需要转换"}

        mapping: dict[str, str] = {}
        uploaded = cached = 0
        for src, p in imgs.items():
            res = upload_article_image(str(p))
            mapping[src] = res["url"]
            if res.get("mode") == "cache":
                cached += 1
            else:
                uploaded += 1

        out = text
        for src, url in mapping.items():
            out = out.replace(f"]({src})", f"]({url})")

        if target and write_back:
            target.write_text(out, encoding="utf-8")

        return {
            "ok": True,
            "uploaded": uploaded,
            "cached": cached,
            "mapping": mapping,
            "md_path": str(target) if target else "",
            "written": bool(target and write_back),
            "markdown": "" if (target and write_back) else out,
        }
    except Exception as e:  # noqa: BLE001
        return _err(e, step="localize-images")


@mcp.tool()
@logged
def wx_status() -> dict:
    """体检：MCP 服务、BrowserPilot、公众号后台登录态、AppID/Secret 与 IP 白名单。

    not_for: 判断内容质量或账号数据（它只看环境能不能用）。
    """
    out: dict[str, Any] = {"ok": True}
    try:
        tabs = bp().call("tab_list").get("tabs", [])
        mp = [t for t in tabs if "mp.weixin.qq.com" in (t.get("url") or "")]
        out["browser"] = {
            "browserpilot": "up",
            "mp_tabs": len(mp),
            "logged_in": any("token=" in (t.get("url") or "") for t in mp),
        }
    except Exception as e:  # noqa: BLE001
        out["browser"] = {"browserpilot": "down", "error": str(e)}

    out["official_api"] = wx_api_status()
    out["ok"] = bool(out["browser"].get("logged_in")) or bool(out["official_api"].get("ok"))
    return out


@mcp.tool()
@logged
def wx_list_drafts(limit: int = 20) -> dict:
    """列出草稿箱（含 appmsgid 与更新时间）。

    not_for: 查已发表文章（用公众号后台「发表记录」）。
    """
    try:
        ed = editor(None)
        drafts = ed.list_drafts(limit)
        return {"ok": True, "count": len(drafts), "drafts": drafts}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool()
@logged
def wx_delete_drafts(appmsgids: list[int]) -> dict:
    """按 appmsgid 批量删除草稿（不可逆）。先用 wx_list_drafts 拿 id，确认后再删。

    not_for: 删除已发表文章（这个只删草稿箱）。
    """
    try:
        ed = editor(None)
        results = ed.delete_drafts(appmsgids)
        ok = [r for r in results if r.get("ret") in (0, None)]
        return {"ok": len(ok) == len(results), "deleted": len(ok), "results": results}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool()
@logged
def wx_create_draft(
    title: str,
    markdown: str = "",
    html: str = "",
    author: str = "极客小云",
    digest: str = "",
    renderer: str = "doocs",
    theme: str = "default",
    primary_color: str = "#0F4C81",
    cover: str = "",
    original: bool = True,
    dedupe: bool = True,
    source_urls: list[str] | None = None,
    resume_from: str = "",
    engine: str = "api",
    cover_path: str = "",
) -> dict:
    """一条龙：图片转直链 → 排版 → 封面 → 新建草稿 → 返回预览链接。

    markdown 里可以写本地图片路径，会自动走官方图床上传并替换；
    source_urls 会记进 state/history.json，用于避免选题重复。
    not_for: 修改已有稿件（用 wx_edit_draft，同名时 dedupe 也会自动转过去）。
    """
    t0 = time.time()
    log: list[str] = []
    cover = cover or cover_path
    try:
        # 断点续跑：preview 只取链接，不需要正文
        if resume_from == "preview":
            ed = editor(None)
            url = ed.preview_url()
            return {"ok": bool(url), "artifacts": {"preview": url}, "preview_url": url,
                    "steps": ["resume:preview"], "seconds": round(time.time() - t0, 1)}

        if theme == "auto":
            theme, primary_color = pick_style()
            log.append(f"style:auto:{theme}/{primary_color}")

        if not html:
            if not markdown:
                return {"ok": False, "error": "markdown 与 html 至少给一个"}
            if local_images(markdown):
                try:
                    markdown, n = embed_images_api(markdown)
                    log.append(f"images:{n}")
                except Exception as e:  # noqa: BLE001
                    log.append(f"images:skipped:{e}")
            html, meta = render_any(
                markdown, renderer=renderer, theme=theme, primary_color=primary_color
            )
            log.append(f"render:{meta.get('renderer')}")
        html_path = save_html(html, tag="draft")

        if not cover:
            pics = local_images(markdown or "")
            if pics:
                cover = str(next(iter(pics.values())))
                log.append("cover:from-md")
            else:
                return {
                    "ok": False,
                    "error": "缺少封面图：先用 image_generate 或 image_download 得到图片，再传 cover",
                    "hint": "image_generate(prompt, aspect_ratio='21:9') 然后 cover=<返回的 path>",
                    "steps": log,
                }

        # ---- engine="api"：走开放接口建草稿，再用浏览器补原创与预览 ----
        if engine == "api":
            log.append("engine:api")
            try:
                thumb = upload_material_image(cover)["media_id"]
                log.append("cover-media")
                d = api_add_draft(title, html, author=author, digest=digest, thumb_media_id=thumb)
                log.append("draft:api")
            except Exception as e:  # noqa: BLE001
                # 没有接口权限（48001）等情况，自动退回浏览器方案
                log.append(f"engine:api-failed:{e}")
                engine = "browser"
            else:
                ed = editor(None)
                url = ""
                try:
                    target = ed.find_draft(title)
                    ed.open_draft_id(target["id"])
                    log.append("opened")
                    if original:
                        log.append(f"original:{ed.declare_original(author)}")
                    ed.save_draft()
                    log.append("saved")
                    url = ed.preview_url()
                    log.append("preview" if url else "preview:unavailable")
                except Exception as e:  # noqa: BLE001
                    log.append(f"browser-post:skipped:{e}")

                record = {
                    "ok": True,
                    "title": title,
                    "media_id": d["media_id"],
                    "artifacts": {"html": html_path, "cover": cover, "preview": url, "qr": _grab_qr("preview")},
                    "preview_url": url,
                    "steps": log,
                    "seconds": round(time.time() - t0, 1),
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
                (STATE / "last_draft.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))
                try:
                    record["history"] = history_record(
                        title, url, source_urls or [],
                        style={"renderer": renderer, "theme": theme, "primary_color": primary_color},
                    )
                except Exception as e:  # noqa: BLE001
                    record["history_error"] = str(e)
                return record

        # 断点续跑：preview 只取链接，不需要正文
        if resume_from == "preview":
            ed = editor(None)
            url = ed.preview_url()
            return {"ok": bool(url), "artifacts": {"preview": url}, "preview_url": url,
                    "steps": ["resume:preview"], "seconds": round(time.time() - t0, 1)}

        if theme == "auto":
            theme, primary_color = pick_style()
            log.append(f"style:auto:{theme}/{primary_color}")

        if not html:
            if not markdown:
                return {"ok": False, "error": "markdown 与 html 至少给一个"}
            if local_images(markdown):
                try:
                    markdown, n = embed_images_api(markdown)
                    log.append(f"images:{n}")
                except Exception as e:  # noqa: BLE001
                    log.append(f"images:skipped:{e}")
            html, meta = render_any(
                markdown, renderer=renderer, theme=theme, primary_color=primary_color
            )
            log.append(f"render:{meta.get('renderer')}")
        html_path = save_html(html, tag="draft")

        if not cover:
            pics = local_images(markdown or "")
            if pics:
                cover = str(next(iter(pics.values())))
                log.append("cover:from-md")
            else:
                return {
                    "ok": False,
                    "error": "缺少封面图：先用 image_generate 或 image_download 得到图片，再传 cover",
                    "hint": "image_generate(prompt, aspect_ratio='21:9') 然后 cover=<返回的 path>",
                    "steps": log,
                }

        # ---- engine="api"：走开放接口建草稿（更快更稳），再用浏览器补原创与预览 ----
        if engine == "api":
            log.append("engine:api")
            try:
                thumb = upload_material_image(cover)["media_id"]
                log.append("cover-media")
            except Exception as e:  # noqa: BLE001
                return {**_err(e), "hint": "封面转永久素材失败，检查 WX_APPID/WX_SECRET 与图片尺寸",
                        "steps": log}
            try:
                d = api_add_draft(title, html, author=author, digest=digest, thumb_media_id=thumb)
                log.append("draft:api")
            except Exception as e:  # noqa: BLE001
                return {**_err(e), "steps": log, "hint": "若返回 48001，说明账号无草稿接口权限，改用 engine=\"browser\""}

            ed = editor(None)
            url = ""
            try:
                target = ed.find_draft(title)
                ed.open_draft_id(target["id"])
                log.append("opened")
                if original:
                    log.append(f"original:{ed.declare_original(author)}")
                ed.save_draft()
                log.append("saved")
                url = ed.preview_url()
                log.append("preview" if url else "preview:unavailable")
            except Exception as e:  # noqa: BLE001
                log.append(f"browser-post:skipped:{e}")

            record = {
                "ok": True,
                "title": title,
                "media_id": d["media_id"],
                "artifacts": {"html": html_path, "cover": cover, "preview": url, "qr": _grab_qr("preview")},
                "preview_url": url,
                "steps": log,
                "seconds": round(time.time() - t0, 1),
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            (STATE / "last_draft.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))
            try:
                record["history"] = history_record(
                    title, url, source_urls or [],
                    style={"renderer": renderer, "theme": theme, "primary_color": primary_color},
                )
            except Exception as e:  # noqa: BLE001
                record["history_error"] = str(e)
            return record

        ed = editor(None)

        # 断点续跑：paste 起跳过开新稿；cover 起跳过正文；preview 只取链接
        if resume_from in ("paste", "cover"):
            log.append(f"resume:{resume_from}")
            if resume_from == "cover":
                warn = cover_warning(cover) if cover else ""
                if cover:
                    ed.set_cover(cover)
                    log.append("cover-set")
                if original:
                    log.append(f"original:{ed.declare_original(author)}")
                ed.save_draft()
                log.append("saved")
                url = ed.preview_url()
                return {"ok": True, "artifacts": {"cover": cover, "preview": url},
                        "warnings": [warn] if warn else [], "preview_url": url,
                        "steps": log, "seconds": round(time.time() - t0, 1)}
            # resume_from == "paste"：沿用当前编辑器，从元信息开始
            ed.set_meta(title=title, author=author, digest=digest)
            log.append("meta")
            body = ed.paste_body(html_path) if (html_path := save_html(html, tag="draft")) else {}
            log.append("body")
            warn = cover_warning(cover) if cover else ""
            if cover:
                try:
                    ed.set_cover(cover)
                    log.append("cover-set")
                except Exception as e:  # noqa: BLE001
                    log.append(f"cover:skipped:{e}")
            if original:
                try:
                    log.append(f"original:{ed.declare_original(author)}")
                except Exception as e:  # noqa: BLE001
                    log.append(f"original:skipped:{e}")
            ed.save_draft()
            log.append("saved")
            url = ed.preview_url()
            return {"ok": True, "title": title,
                    "artifacts": {"html": html_path, "cover": cover, "preview": url, "qr": _grab_qr("preview")},
                    "warnings": [warn] if warn else [], "preview_url": url,
                    "body": body, "steps": log, "seconds": round(time.time() - t0, 1)}

        if dedupe:
            try:
                hit = ed.find_draft(title)
            except EditorError:
                hit = None
            if hit:
                log.append(f"dedupe:edit:{hit['id']}")
                res = wx_edit_draft(
                    draft_title=title, html=html, author=author, digest=digest,
                    renderer=renderer, theme=theme, primary_color=primary_color,
                    cover=cover, replace_cover=False,
                )
                res["mode"] = "edited-existing"
                res["steps"] = log + res.get("steps", [])
                return res
        ed.open_new()
        log.append("editor")
        ed.set_meta(title=title, author=author, digest=digest)
        log.append("meta")
        body = ed.paste_body(html_path)
        log.append("body")
        warn = cover_warning(cover)
        if warn:
            log.append("cover:ratio-warning")
        try:
            ed.set_cover(cover)
            log.append("cover-set")
        except Exception as e:  # noqa: BLE001 封面失败不阻断
            log.append(f"cover:skipped:{e}")
        if original:
            try:
                log.append(f"original:{ed.declare_original(author)}")
            except Exception as e:  # noqa: BLE001 原创失败不阻断
                log.append(f"original:skipped:{e}")
        ed.save_draft()
        log.append("saved")
        url = ed.preview_url()
        log.append("preview" if url else "preview:unavailable")

        record = {
            "ok": True,
            "title": title,
            "artifacts": {"html": html_path, "cover": cover, "preview": url, "qr": _grab_qr("preview")},
            "preview_url": url,
            "body": body,
            "warnings": [warn] if warn else [],
            "steps": log,
            "seconds": round(time.time() - t0, 1),
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        (STATE / "last_draft.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))
        try:
            record["history"] = history_record(
                title, url, source_urls or [],
                style={"renderer": renderer, "theme": theme, "primary_color": primary_color},
            )
        except Exception as e:  # noqa: BLE001
            record["history_error"] = str(e)
        return record
    except Exception as e:  # noqa: BLE001
        return {**_err(e), "steps": log, "seconds": round(time.time() - t0, 1)}


@mcp.tool()
@logged
def wx_edit_draft(
    draft_title: str = "",
    markdown: str = "",
    html: str = "",
    new_title: str = "",
    author: str = "极客小云",
    digest: str = "",
    renderer: str = "doocs",
    theme: str = "default",
    primary_color: str = "#0F4C81",
    cover: str = "",
    replace_cover: bool = False,
    title: str = "",
) -> dict:
    """就地修改已有草稿（appmsgid 不变，不新建）。

    draft_title 定位草稿（原标题），new_title 可改标题；
    默认保留原封面，replace_cover=True 才换。
    not_for: 新建内容（用 wx_create_draft，它自带同名去重）。
    """
    t0 = time.time()
    log: list[str] = []
    draft_title = draft_title or title
    try:
        ed = editor(None)
        target = ed.find_draft(draft_title)
        log.append(f"found:{target['id']}")
        got = ed.open_draft_id(target["id"])
        log.append("opened")

        final_title = (new_title or got or draft_title).strip()
        if theme == "auto":
            theme, primary_color = pick_style()
            log.append(f"style:auto:{theme}/{primary_color}")
        if not html:
            if not markdown:
                return {"ok": False, "error": "markdown 与 html 至少给一个"}
            if local_images(markdown):
                try:
                    markdown, n = embed_images_api(markdown)
                    log.append(f"images:{n}")
                except Exception as e:  # noqa: BLE001
                    log.append(f"images:skipped:{e}")
            html, meta = render_any(
                markdown, renderer=renderer, theme=theme, primary_color=primary_color
            )
            log.append(f"render:{meta.get('renderer')}")
        html_path = save_html(html, tag="edit")

        ed.set_meta(title=final_title, author=author, digest=digest)
        log.append("meta")
        ed.clear_body()
        log.append("body:cleared")
        body = ed.paste_body(html_path)
        log.append("body")

        if replace_cover:
            if not cover:
                pics = local_images(markdown or "")
                if pics:
                    cover = str(next(iter(pics.values())))
            try:
                ed.set_cover(cover, replace=True)
                log.append("cover:updated")
            except Exception as e:  # noqa: BLE001
                log.append(f"cover:skipped:{e}")

        ed.save_draft()
        log.append("saved")
        url = ed.preview_url()
        log.append("preview" if url else "preview:unavailable")

        record = {
            "ok": True,
            "appmsgid": target["id"],
            "title": final_title,
            "artifacts": {"html": html_path, "cover": cover, "preview": url, "qr": _grab_qr("preview")},
            "preview_url": url,
            "body": body,
            "steps": log,
            "seconds": round(time.time() - t0, 1),
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        (STATE / "last_edit.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))
        try:
            record["history"] = history_record(
                final_title, url, [],
                style={"renderer": renderer, "theme": theme, "primary_color": primary_color},
            )
        except Exception as e:  # noqa: BLE001
            record["history_error"] = str(e)
        return record
    except Exception as e:  # noqa: BLE001
        return {**_err(e), "steps": log, "seconds": round(time.time() - t0, 1)}


@mcp.tool()
@logged
def wx_preview_url() -> dict:
    """取当前编辑器内草稿的预览（二维码）链接。

    not_for: 发给不用微信的人（previewdraft 链接需要在微信里打开）。
    """
    try:
        ed = editor(None)
        return {"ok": True, "preview_url": ed.preview_url()}
    except Exception as e:  # noqa: BLE001
        return _err(e)


# ---------------------------------------------------------------- 发布
@mcp.tool()
@logged
def wx_publish(expect_title: str) -> dict:
    """发表当前编辑中的草稿（不可逆）。

    expect_title 必须与编辑器里的标题完全一致，否则拒绝执行 —— 防止发错文章。
    not_for: 无人值守的定时发布（必须有人确认后再调）。
    """
    try:
        ed = editor(None)
        state = ed.publish(expect_title)
        return {"ok": True, "title": expect_title, "state": state, "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    except Exception as e:  # noqa: BLE001
        return _err(e)


# ---------------------------------------------------------------- HTTP
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp.session_manager.run():
        yield


mcp_app = mcp.streamable_http_app()
app = FastAPI(title="wxkit", lifespan=lifespan)


@app.get("/healthz")
def healthz():
    out: dict[str, Any] = {"ok": True, "service": "wxkit", "tools": len(mcp._tool_manager.list_tools())}
    try:
        out["browserpilot"] = bool(bp().call("tab_list", retry=1).get("tabs"))
    except Exception as e:  # noqa: BLE001
        out["browserpilot"] = f"down: {e}"
    return out


@app.post("/api/render")
def api_render(payload: dict):
    try:
        html, meta = render_any(
            payload.get("markdown", ""),
            renderer=payload.get("renderer", "doocs"),
            theme=payload.get("theme", "default"),
            primary_color=payload.get("primary_color", "#0F4C81"),
        )
        return {"ok": True, "html": html, **meta}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


app.mount("/", mcp_app)

@mcp.tool()
def wx_qr(kind: str = "auto") -> dict:
    """取公众号后台的二维码并返回本地路径。

    kind: preview（点预览取预览码）| verify（发表流程里的微信验证码）| auto（先找验证码）
    not_for: 发消息（用 feishu_send_file 或 scripts/qr_tool.py --send）
    """
    try:
        ed = editor(None)
        path = ed.capture_qr(kind)
        return {"ok": True, "kind": kind, "path": str(path), "title": ed.current_title()}
    except Exception as e:  # noqa: BLE001
        return _err(e, step="qr")
