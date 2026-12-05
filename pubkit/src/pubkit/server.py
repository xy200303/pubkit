"""pubkit MCP 服务定义：无状态多账号 · 微信公众号 / CSDN / 知乎 一稿三投核心工具集。"""
from __future__ import annotations

import functools
import inspect
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer

    _IS_MCP_V2 = True
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer

    _IS_MCP_V2 = False

from . import __version__
from .adapt import (
    ArticleValidationError,
    adapt_for_csdn,
    adapt_for_wechat,
    adapt_for_zhihu,
    compute_platform_signature,
    extract_local_images,
    load_article,
    resolve_article_custom_css,
    save_article_meta,
    strip_foreign_blocks,
    validate_article,
)
from .bp import BPError, BrowserPilot
from .cache import record_history
from .chart import render_chart
from .env import (
    WORKSPACE_ROOT,
    AccountConfig,
    AccountConfigError,
    list_accounts,
    load_account,
    resolve_optional_account,
)
from .image import (
    download_image,
    generate_image,
    poll_task,
    submit_task,
)
from .platforms import wechat_browser as wx_browser
from .platforms import csdn as csdn_plat
from .platforms import wechat as wx_plat
from .platforms import zhihu as zhihu_plat
from .visual import capture_web_figure, render_diagram

ROOT = WORKSPACE_ROOT
LOG_DIR = WORKSPACE_ROOT / "logs"
CALL_LOG = LOG_DIR / "tool-calls.jsonl"
ALL_PLATFORMS = ("wechat", "csdn", "zhihu")

mcp = _MCPServer(
    "pubkit",
    instructions=(
        "无状态多账号 · 微信公众号、CSDN、知乎「一稿三投」本地排版与分发服务。\n"
        "关键约定：\n"
        "1. 多账号配置存放在 accounts/<account>.env（每套号独立绑定 BROWSERPILOT_ENV 与专属图床/Token 缓存）；\n"
        "2. 每篇文章存放在 articles/<日期-slug>/，其 meta.json 强制必填三项绑定：account、csdn_category、zhihu_column；\n"
        "3. 默认先调 pub_sync_drafts 同步三端草稿并核验截图，人工确认后再调 pub_publish(confirm=True) 正式发表。"
    ),
)

_bp_pool: dict[tuple[str, str], BrowserPilot] = {}


def get_bp(cfg: AccountConfig | None = None) -> BrowserPilot:
    key = (
        cfg.get("BROWSERPILOT_URL") if cfg else "",
        cfg.get("BROWSERPILOT_TOKEN") if cfg else "",
    )
    if key not in _bp_pool:
        _bp_pool[key] = BrowserPilot(cfg=cfg)
    return _bp_pool[key]


def _infer_account_from_out_path(out_path: str, explicit_account: str = "") -> AccountConfig:
    if explicit_account.strip():
        return load_account(explicit_account)
    if out_path:
        p = Path(out_path)
        if not p.is_absolute():
            p = ROOT / p
        for parent in [p.parent, *p.parents]:
            meta_file = parent / "meta.json"
            if meta_file.exists():
                try:
                    _, meta, _ = load_article(parent)
                    if meta.get("account"):
                        return load_account(str(meta["account"]))
                except Exception:  # noqa: BLE001
                    break
    return resolve_optional_account()


def parse_platforms(raw: str | list[str] | None) -> list[str]:
    if not raw or raw == "all":
        return list(ALL_PLATFORMS)
    items = raw if isinstance(raw, list) else [x.strip().lower() for x in str(raw).split(",") if x.strip()]
    alias = {"wx": "wechat", "mp": "wechat", "weixin": "wechat"}
    normalized = [alias.get(x, x) for x in items]
    invalid = [x for x in normalized if x not in ALL_PLATFORMS]
    if invalid:
        raise ValueError(f"不支持的平台：{invalid}；可选：{list(ALL_PLATFORMS)}")
    return list(dict.fromkeys(normalized))


def logged(fn):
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
                LOG_DIR.mkdir(parents=True, exist_ok=True)
                brief = {
                    k: (str(v)[:60] + "…") if len(str(v)) > 60 else v
                    for k, v in list(kwargs.items())[:6]
                }
                with CALL_LOG.open("a", encoding="utf-8") as f:
                    f.write(
                        json.dumps(
                            {
                                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                                "tool": fn.__name__,
                                "ms": int((time.time() - t0) * 1000),
                                "status": status,
                                "args": brief,
                                **extra,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
            except Exception:  # noqa: BLE001
                pass

    return wrapper


HINTS = [
    ("缺少强制必填字段 account", "在文章 meta.json 中填写 account，对应 accounts/<account>.env"),
    ("找不到账号配置文件", "将 accounts/_template.env 复制为 accounts/<account>.env 并填入该账号配置"),
    ("防串号拦截", "当前 BrowserPilot 窗口登录的账号与该文章绑定的 .env 不一致，请切换环境或登录正确账号"),
    ("缺少强制必填字段 csdn_category", "在文章 meta.json 中填写 csdn_category（可先调 pub_status 查看该号已有 CSDN 分类专栏）"),
    ("缺少强制必填字段 zhihu_column", "在文章 meta.json 中填写 zhihu_column（可先调 pub_status 查看该号已有知乎专栏）"),
    ("未登录", "在对应 BrowserPilot 环境窗口扫码登录该平台后重试，严禁尝试自动账密登录"),
    ("安全验证", "在已唤起的 BrowserPilot 窗口手动完成安全验证后重试"),
    ("40164", "本机出口 IP 不在公众号白名单：去公众号后台 → 设置与开发 → 基本配置 添加本机出口 IP"),
    ("未配置公众号开发者凭据", "在对应 accounts/<account>.env 填写 WX_APPID 与 WX_SECRET"),
    ("IMAGE_API_KEY", "在对应 accounts/<account>.env 或环境变量填入 IMAGE_API_KEY"),
    ("未安装 wenyan", "请先安装文颜 CLI：npm install -g @wenyan-md/cli"),
]


def _err(e: Exception, step: str = "") -> dict[str, Any]:
    msg = str(e)
    hint = next((h for k, h in HINTS if k in msg), "")
    out: dict[str, Any] = {"ok": False, "error": msg, "type": type(e).__name__}
    if step:
        out["step"] = step
    if hint:
        out["hint"] = hint
    return out


# ------------------------------------------------------------------ 1. 多账号状态与专栏盘点
@mcp.tool()
@logged
def pub_status(account: str = "", platforms: str = "wechat,csdn,zhihu") -> dict[str, Any]:
    """体检多账号凭据与登录态（公众号走官方 HTTP 接口，CSDN/知乎走 BrowserPilot），并返回已有专栏列表。

    - 传 account='<id>' 检查单个账号配置（accounts/<id>.env）；
    - 留空 account 时自动扫描并汇总 accounts/*.env 下全部已配置运营账号。
    """
    try:
        targets = parse_platforms(platforms)
    except Exception as e:  # noqa: BLE001
        return _err(e, step="pub_status")

    need_bp = any(p != "wechat" for p in targets)
    envs: list[dict[str, Any]] = []
    if need_bp:
        try:
            base_bp = get_bp()
            envs = base_bp.call("env_list").get("envs", [])
        except Exception as e:  # noqa: BLE001
            return {
                "ok": False,
                "browserpilot": "down",
                "error": str(e),
                "hint": "CSDN / 知乎依赖 BrowserPilot，请先启动 BrowserPilot 并在设置中开启 MCP（若仅体检公众号可传 platforms='wechat'）",
            }

    try:
        target_accts = [account.strip()] if account.strip() else list_accounts()
        if not target_accts:
            return {
                "ok": False,
                "version": __version__,
                "configured_accounts": [],
                "available_envs": [{"id": e.get("id"), "name": e.get("name"), "open": e.get("windowOpen")} for e in envs],
                "error": "accounts/ 目录下尚未配置任何账号文件",
                "hint": "请将 accounts/_template.env 复制为 accounts/<账号名>.env 并填入公众号 AppID/Secret 与三端配置",
            }

        checkers = {
            "wechat": wx_plat.check_status,
            "csdn": csdn_plat.check_status,
            "zhihu": zhihu_plat.check_status,
        }
        accounts_report: dict[str, Any] = {}
        for acct_id in target_accts:
            cfg = load_account(acct_id)
            bp = get_bp(cfg) if need_bp else None
            plat_res = {p: checkers[p](bp, cfg) for p in targets}
            accounts_report[acct_id] = {
                "ok": all(plat_res[p].get("ok") for p in targets),
                "browserpilot_env": cfg.bp_env_for(),
                "platforms": plat_res,
            }

        return {
            "ok": all(v.get("ok") for v in accounts_report.values()),
            "version": __version__,
            "configured_accounts": list_accounts(),
            "available_envs": [{"id": e.get("id"), "name": e.get("name"), "open": e.get("windowOpen")} for e in envs],
            "accounts": accounts_report,
        }
    except Exception as e:  # noqa: BLE001
        return _err(e, step="pub_status")


# --------------------------------------------------- 1.5 文章一致性自检（防旧图旧稿）
@mcp.tool()
@logged
def pub_verify_article(article_dir: str, platforms: str = "") -> dict[str, Any]:
    """发前一致性自检：核查正文配图（跳过代码块内示例）、封面存在性，以及各目标平台的草稿同步状态与过期原因。"""
    try:
        d = Path(article_dir).expanduser().resolve()
        meta_path = d / "meta.json"
        body_path = d / "body.md"
        if not meta_path.exists() or not body_path.exists():
            return {"ok": False, "issues": ["缺少 meta.json 或 body.md"]}
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        body = body_path.read_text(encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return _err(e, step="verify:read")

    issues: list[str] = []
    warnings: list[str] = []

    import re

    # 用代码块感知扫描检查不存在的本地图片引用（不会误判 ``` 代码块里的示例语法）
    code_free = re.sub(r"^```[\s\S]*?^```", "", body, flags=re.MULTILINE)
    raw_refs = [
        m.group(2).strip()
        for m in re.finditer(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", code_free)
        if not m.group(2).strip().startswith(("http://", "https://", "data:", "//"))
    ]
    if not raw_refs and "![".lower() not in code_free:
        warnings.append("正文没有配图")

    image_files: list[Path] = []
    for ref in raw_refs:
        f = Path(ref) if Path(ref).is_absolute() else (d / ref).resolve()
        if not f.exists():
            issues.append(f"正文引用的图片不存在：{ref}")
        else:
            image_files.append(f)

    cover = str(meta.get("cover") or "").strip()
    cover_file = (Path(cover) if Path(cover).is_absolute() else (d / cover).resolve()) if cover else None
    if cover and (not cover_file or not cover_file.exists()):
        issues.append(f"封面不存在：{cover}")
    if cover_file and cover_file.exists():
        image_files.append(cover_file)

    plat_records = meta.get("platforms") or {}
    if platforms.strip():
        try:
            check_plats = parse_platforms(platforms)
        except Exception as e:  # noqa: BLE001
            return _err(e, step="verify:platforms")
    else:
        synced_plats = [p for p in ALL_PLATFORMS if (plat_records.get(p) or {}).get("draft_id")]
        check_plats = synced_plats or ["wechat"]

    platform_status: dict[str, Any] = {}
    for p in check_plats:
        rec = plat_records.get(p) or {}
        needs, reason = _platform_needs_sync(d, meta, body, p)
        platform_status[p] = {
            "draft_id": rec.get("draft_id"),
            "updated_at": rec.get("updated_at") or "",
            "published": bool(rec.get("published")),
            "needs_sync": needs,
            "reason": reason,
        }
        if needs and reason != "missing_draft":
            issues.append(f"{p} 草稿已过期（{reason}），发前需重新同步")

    if not any((plat_records.get(p) or {}).get("draft_id") for p in check_plats):
        warnings.append("还没有同步记录，先跑 pub_sync_drafts")

    primary = plat_records.get(check_plats[0]) or {}
    return {
        "ok": not issues,
        "article_dir": str(d),
        "draft_id": primary.get("draft_id"),
        "last_sync": primary.get("updated_at") or "",
        "images": len({str(p) for p in image_files}),
        "platform_status": platform_status,
        "issues": issues,
        "warnings": warnings,
    }


def _host_preview_image(cfg: AccountConfig, path_str: str | Path) -> str:
    """若目标账号已配置微信官方接口且本地预览图/二维码存在，自动上传为可直接在对话展示的 mmbiz 直链（命中哈希缓存零额外开销）。"""
    if not path_str or not wx_plat.api_configured(cfg):
        return ""
    p = Path(path_str)
    if not p.is_file():
        return ""
    try:
        return wx_plat.api_upload_inline_image(cfg, p)
    except Exception:  # noqa: BLE001
        return ""


def _platform_needs_sync(article_dir: Path, meta: dict[str, Any], body: str, plat: str) -> tuple[bool, str]:
    """检查指定平台是否尚未建稿或本地正文/配图/封面在同步后被修改过。"""
    rec = ((meta.get("platforms") or {}).get(plat) or {})
    draft_id = rec.get("draft_id")
    if not draft_id:
        return True, "missing_draft"
    if plat == "wechat" and str(draft_id).isdigit() and not rec.get("media_id"):
        return True, "legacy_draft_id"
    updated_at = str(rec.get("updated_at") or "").strip()
    if not updated_at:
        return True, "missing_timestamp"
    try:
        synced_ts = time.mktime(time.strptime(updated_at, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return True, "invalid_timestamp"

    saved_sig = str(rec.get("content_sig") or "").strip()
    if saved_sig:
        cur_sig = compute_platform_signature(article_dir, meta, body, plat)
        if cur_sig != saved_sig:
            return True, "content_or_meta_changed"

    watched: list[Path] = [article_dir / "body.md"]
    if plat == "wechat" and (article_dir / "theme.css").is_file():
        watched.append(article_dir / "theme.css")
    cover_rel = str(meta.get("cover") or "").strip()
    if cover_rel:
        cov = (article_dir / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)
        if cov.is_file():
            watched.append(cov)
    watched.extend(extract_local_images(strip_foreign_blocks(body, plat), article_dir).values())

    stale = [f.name for f in watched if f.is_file() and f.stat().st_mtime > synced_ts + 1]
    if stale:
        return True, f"modified:{','.join(sorted(set(stale)))}"
    return False, ""


# ----------------------------------------- 1.6 浏览器兜底：发表与已发表列表
@mcp.tool()
@logged
def wx_publish_browser(account: str, title: str) -> dict[str, Any]:
    """用浏览器后台发表指定草稿（官方接口无权限时的兜底）。

    流程：打开草稿 → 点发表 → 处理群发通知/继续发表 → 抓验证二维码并自动转存为 mmbiz 直链。
    返回 status=submitted 表示已提交、等管理员微信扫码；二维码直链在 qr_url 字段。
    """
    try:
        cfg = load_account(account)
        bp = get_bp(cfg)
        qr = Path(WORKSPACE_ROOT) / "state" / "accounts" / account / "publish-verify-qr.png"
        res = wx_browser.publish_current_draft(bp, cfg, title, qr)
        if res.get("qr"):
            res["qr_url"] = _host_preview_image(cfg, res["qr"])
        return res
    except Exception as e:  # noqa: BLE001
        return _err(e, step="publish_browser")


@mcp.tool()
@logged
def csdn_past_articles(account: str, exclude: str = "", limit: int = 4, links: bool = True) -> dict[str, Any]:
    """取 CSDN 博客已发表的文章列表，用于文末往期推荐（只含 CSDN 自己的文章）。

    两个平台的往期推荐必须各用各的：公众号内链在 CSDN 点不开，CSDN 链接在公众号也点不动。
    """
    try:
        cfg = load_account(account)
        bp = BrowserPilot(cfg)
        env_id = bp.resolve_env(cfg.bp_env_for("csdn"))["id"]
        user = (cfg.get("CSDN_ACCOUNT") or "").strip()
        if not user:
            raise ValueError("accounts/<id>.env 里没有填 CSDN_ACCOUNT")
        tab = bp.ensure_tab(env_id, f"blog.csdn.net/{user}", f"https://blog.csdn.net/{user}")
        js = (
            "(()=>{const q='a[href*=\"/article/details/\"]';"
            "const as=[...document.querySelectorAll(q)]"
            ".map(a=>({title:(a.innerText||'').trim().split(String.fromCharCode(10))[0],link:a.href}))"
            ".filter(x=>x.title&&x.link.indexOf('/m0_')>0);"
            "return JSON.stringify({list:as})})()"
        )
        data = bp.js_json(tab, js) or {}
    except Exception as e:  # noqa: BLE001
        return _err(e, step="csdn_past_articles")

    rows = [x for x in (data.get("list") or []) if x["title"] != exclude.strip()][:limit]
    markdown = "\n".join(
        f"- [{x['title']}]({x['link']})" if links else f"- {x['title']}" for x in rows
    )
    return {"ok": True, "count": len(rows), "markdown": "**往期推荐**\n\n" + markdown, "items": rows}


@mcp.tool()
@logged
def wx_past_articles(account: str, exclude: str = "", limit: int = 4, links: bool = True) -> dict[str, Any]:
    """只读公众号后台「发表记录」生成文末往期推荐（完全不读本地目录与本地历史；exclude 填需排除的文章标题）。"""
    try:
        cfg = load_account(account)
        bp = get_bp(cfg)
        items = wx_browser.list_published(bp, cfg, count=max(30, int(limit) + 5))
    except Exception as e:  # noqa: BLE001
        return _err(e, step="past_articles")

    excl_title = exclude.strip()
    # 微信列表会把超长标题截断，于是同一篇会同时出现「完整标题」和「它的前缀」。
    # 先把被截断的前缀去掉，避免往期推荐里出现两条几乎一样的条目。
    titles = [(x.get("title") or "").strip() for x in items]
    items = [
        x for x in items
        if not any(o != (x.get("title") or "").strip() and o.startswith((x.get("title") or "").strip())
                   and len(o) > len((x.get("title") or "").strip()) for o in titles)
    ]
    rows = [x for x in items if (x.get("title") or "").strip() != excl_title][: max(1, int(limit))]
    markdown = "\n".join(
        f"- [{x['title']}]({x.get('link','')})" if (links and x.get("link")) else f"- {x['title']}" for x in rows
    )
    return {
        "ok": True,
        "account": cfg.account_id,
        "total_published": len(items),
        "count": len(rows),
        "markdown": ("**往期推荐**\n\n" + markdown) if rows else "",
        "items": rows,
    }


# ------------------------------------------------------------------ 2. 本地离线三端编译预览
@mcp.tool()
@logged
def md_render(
    article_dir: str = "",
    markdown: str = "",
    theme: str = "auto",
    primary_color: str = "#0F4C81",
    font: str = "",
    custom_css: str = "",
    account: str = "",
) -> dict[str, Any]:
    """离线编译三端排版产物（不打开浏览器、不传图床）：产出公众号内联 HTML、CSDN GFM Markdown、知乎原生公式/表格 HTML。

    传 article_dir='articles/<slug>' 时会顺带执行完整 meta.json 校验，并自动加载文章目录下的定制 theme.css（若存在）。
    """
    try:
        acct_cfg: AccountConfig | None = None
        custom_name = ""
        if article_dir:
            d, meta, body, acct_cfg = validate_article(article_dir, platforms=list(ALL_PLATFORMS))
            theme = meta.get("theme", theme)
            primary_color = meta.get("primary_color", primary_color)
            font = meta.get("font", font)
            if not custom_css:
                custom_css, custom_name = resolve_article_custom_css(d, meta)
            render_dir = d / "render"
        else:
            if not markdown.strip():
                return {"ok": False, "error": "article_dir 与 markdown 至少提供一个"}
            if account.strip():
                acct_cfg = load_account(account)
            body = markdown
            render_dir = ROOT / "assets" / "preview"

        render_dir.mkdir(parents=True, exist_ok=True)
        wx_res = adapt_for_wechat(
            body,
            theme=theme,
            primary_color=primary_color,
            font=font,
            account=acct_cfg,
            custom_css=custom_css,
            custom_theme_name=custom_name,
        )
        csdn_res = adapt_for_csdn(body)
        zh_res = adapt_for_zhihu(body)

        wx_path = render_dir / "wechat.html"
        csdn_path = render_dir / "csdn.md"
        zh_html_path = render_dir / "zhihu.html"
        zh_md_path = render_dir / "zhihu.md"

        wx_path.write_text(wx_res["html"], encoding="utf-8")
        csdn_path.write_text(csdn_res["markdown"], encoding="utf-8")
        zh_html_path.write_text(zh_res["html"], encoding="utf-8")
        zh_md_path.write_text(zh_res["markdown"], encoding="utf-8")

        return {
            "ok": True,
            "account": acct_cfg.account_id if acct_cfg else "",
            "wechat_html": str(wx_path),
            "csdn_md": str(csdn_path),
            "zhihu_html": str(zh_html_path),
            "zhihu_md": str(zh_md_path),
            "wechat_theme": wx_res["theme"],
            "styled_nodes": wx_res["html"].count("style="),
        }
    except Exception as e:  # noqa: BLE001
        return _err(e, step="md_render")


# ------------------------------------------------------------------ 3. 生图、下载图与流程图
@mcp.tool()
@logged
def image_generate(
    prompt: str,
    aspect_ratio: str = "21:9",
    resolution: str = "2K",
    reference: str = "",
    out_path: str = "",
    account: str = "",
    wait: bool = True,
) -> dict[str, Any]:
    """AI 生成文章封面（推荐 21:9，同步 CSDN/知乎时自动居中适配 16:9）或配图。out_path 在文章目录内时自动读取该文章绑定的 account。"""
    try:
        cfg = _infer_account_from_out_path(out_path, explicit_account=account)
        if not wait:
            return submit_task(prompt, aspect_ratio=aspect_ratio, resolution=resolution, ref=reference, account=cfg)
        return generate_image(
            prompt,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            ref=reference,
            out_path=out_path,
            account=cfg,
        )
    except Exception as e:  # noqa: BLE001
        return _err(e, step="image_generate")


@mcp.tool()
@logged
def image_task(task_id: str, out_path: str = "", account: str = "", timeout: int = 120) -> dict[str, Any]:
    """轮询异步生图任务（配合 image_generate 的 wait=False）。"""
    try:
        cfg = _infer_account_from_out_path(out_path, explicit_account=account)
        return poll_task(task_id, timeout=timeout, out_path=out_path, account=cfg)
    except Exception as e:  # noqa: BLE001
        return _err(e, step="image_task")


@mcp.tool()
@logged
def image_download(url: str, out_path: str = "") -> dict[str, Any]:
    """下载公开论文原图或官方博客配图到本地（out_path 可传 articles/<slug>/images/fig1.png）。"""
    try:
        return download_image(url, out_path=out_path)
    except Exception as e:  # noqa: BLE001
        return _err(e, step="image_download")


@mcp.tool()
@logged
def page_capture(
    url: str,
    out_path: str = "",
    selector: str = "",
    xpath: str = "",
    wait_seconds: float = 1.5,
    account: str = "",
) -> dict[str, Any]:
    """从 arXiv HTML 论文、GitHub 仓库/PR 或官方技术博客截取一手高清原图或实验表（无坐标网格，截完自动关闭临时标签）。

    - 传 selector（如 'figure#S3.F2'、'article table'）或 xpath 精准截取目标图表；留空则截取首屏视口；
    - 遇到登录墙或人机验证会立即停止并报错，绝不尝试绕过。
    """
    try:
        cfg = _infer_account_from_out_path(out_path, explicit_account=account)
        bp = get_bp(cfg)
        return capture_web_figure(
            bp=bp,
            url=url,
            out_path=out_path,
            selector=selector,
            xpath=xpath,
            wait_seconds=wait_seconds,
        )
    except Exception as e:  # noqa: BLE001
        return _err(e, step="page_capture")


@mcp.tool()
@logged
def diagram_render(
    svg: str = "",
    html: str = "",
    nodes: list[dict] | None = None,
    edges: list[dict] | None = None,
    direction: str = "LR",
    theme: str = "light",
    title: str = "",
    subtitle: str = "",
    scale: float = 2.0,
    out_path: str = "",
    account: str = "",
) -> dict[str, Any]:
    """以 @2x Retina 高清分辨率渲染零错字技术架构图、流程图或对比信息卡（彻底废除 AI 扩散糊字框图）。

    三种输入任选其一：
      1. svg：自包含精确矢量 SVG（推荐，遵循 visual-craft 的 7 层遮罩与 CSS 变量规范）；
      2. html：自包含双栏/多栏技术机制对比卡 HTML；
      3. nodes + edges：结构化拓扑节点与有向连线，自动分层排布为学术级矢量图并光栅化为 @2x PNG。
    """
    try:
        bp: BrowserPilot | None = None
        if not out_path.lower().endswith(".svg"):
            try:
                cfg = _infer_account_from_out_path(out_path, explicit_account=account)
                bp = get_bp(cfg)
            except Exception:  # noqa: BLE001
                bp = None
        return render_diagram(
            svg=svg,
            html=html,
            nodes=nodes,
            edges=edges,
            direction=direction,
            theme=theme,
            title=title,
            subtitle=subtitle,
            scale=scale,
            out_path=out_path,
            bp=bp,
        )
    except Exception as e:  # noqa: BLE001
        return _err(e, step="diagram_render")


@mcp.tool()
@logged
def chart_render(
    data: list[dict] | dict,
    kind: str = "bar",
    title: str = "",
    subtitle: str = "",
    source: str = "",
    unit: str = "",
    accent: str = "#0F4C81",
    out_path: str = "",
) -> dict[str, Any]:
    """渲染出版级高清数据图（Economist / SemiAnalysis 极简风格，300 DPI PNG，跨平台中文字体自适应，无手绘抖动）。

    - kind 支持 'bar'（柱状）、'barh'（横向榜单柱状）、'line'（趋势折线）；
    - data 支持 [{'label': 'A', 'value': 42, 'highlight': True}, ...]、多序列字典行或 {'labels': [...], 'series': [...]}。
    """
    try:
        return render_chart(
            data=data,
            kind=kind,
            title=title,
            subtitle=subtitle,
            source=source,
            unit=unit,
            accent=accent,
            out_path=out_path,
        )
    except Exception as e:  # noqa: BLE001
        return _err(e, step="chart_render")


# ------------------------------------------------------------------ 4. 无状态绑号：一稿三投草稿同步与受控发布
@mcp.tool()
@logged
def pub_sync_drafts(article_dir: str, platforms: str = "wechat,csdn,zhihu") -> dict[str, Any]:
    """核心工具：读取文章 meta.json 绑定的 account，一键同步到该账号矩阵的微信公众号、CSDN、知乎草稿箱。

    - 前置硬校验 meta.json 的 account（对应 accounts/<account>.env）、csdn_category 与 zhihu_column；
    - 同步前校验对应 BrowserPilot 窗口登录身份一致，严防跨账号串发；
    - 按 account + platform 双重隔离缓存图床直链，原地幂等更新草稿并保存预览截图。
    """
    t0 = time.time()
    try:
        targets = parse_platforms(platforms)
        d, meta, body, cfg = validate_article(article_dir, platforms=targets)
        assert cfg is not None
        need_bp = any(p != "wechat" for p in targets)
        bp = get_bp(cfg) if need_bp else None
    except (ArticleValidationError, AccountConfigError, ValueError, BPError) as e:
        return _err(e, step="preflight")

    runners = {
        "wechat": wx_plat.sync_draft,
        "csdn": csdn_plat.sync_draft,
        "zhihu": zhihu_plat.sync_draft,
    }

    meta.setdefault("platforms", {})
    results: dict[str, Any] = {}
    wx_style: dict[str, Any] = {}

    for plat in targets:
        try:
            res = runners[plat](bp, cfg, d, meta, body)
            if res.get("preview_qr"):
                res["preview_qr_url"] = _host_preview_image(cfg, res["preview_qr"])
            if res.get("screenshot"):
                res["screenshot_url"] = _host_preview_image(cfg, res["screenshot"])
            results[plat] = res
            meta["platforms"][plat] = {
                "account": cfg.account_id,
                "draft_id": res.get("draft_id"),
                "media_id": res.get("media_id") or "",
                "edit_url": res.get("edit_url") or res.get("preview_url") or "",
                "preview_url": res.get("preview_url") or "",
                "screenshot": res.get("screenshot") or "",
                "screenshot_url": res.get("screenshot_url") or "",
                "preview_qr": res.get("preview_qr") or "",
                "preview_qr_url": res.get("preview_qr_url") or "",
                "cover_hash": res.get("cover_hash") or "",
                "content_sig": compute_platform_signature(d, meta, body, plat),
                "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            if plat == "wechat" and res.get("style"):
                wx_style = res["style"]
            save_article_meta(d, meta)
        except Exception as e:  # noqa: BLE001
            results[plat] = _err(e, step=f"sync:{plat}")

    all_ok = all(results[p].get("ok") for p in targets)
    if any(results[p].get("ok") for p in targets):
        record_history(
            account=cfg,
            title=meta["title"],
            platforms_result={p: {"ok": results[p].get("ok"), "draft_id": results[p].get("draft_id")} for p in targets},
            source_urls=meta.get("sources") or [],
            style=wx_style,
        )

    return {
        "ok": all_ok,
        "account": cfg.account_id,
        "browserpilot_env": cfg.bp_env_for(),
        "title": meta["title"],
        "article_dir": str(d),
        "csdn_category": meta.get("csdn_category", ""),
        "zhihu_column": meta.get("zhihu_column", ""),
        "results": results,
        "seconds": round(time.time() - t0, 1),
    }


def _run_publish_pipeline(
    article_dir: str,
    targets: list[str],
    expect_title: str = "",
    confirm: bool = False,
    auto_sync: bool = True,
) -> dict[str, Any]:
    t0 = time.time()
    try:
        d, meta, body, cfg = validate_article(article_dir, platforms=targets)
        assert cfg is not None
    except Exception as e:  # noqa: BLE001
        return _err(e, step="publish-preflight")

    real_title = meta["title"].strip()
    if expect_title.strip() and real_title != expect_title.strip():
        return {
            "ok": False,
            "error": f"expect_title 与 meta.json 标题不一致：《{expect_title}》≠《{real_title}》",
        }

    plat_records = meta.get("platforms") or {}
    stale_map = {p: _platform_needs_sync(d, meta, body, p) for p in targets}
    to_sync = [p for p, (need, _) in stale_map.items() if need]

    if not confirm:
        return {
            "ok": True,
            "mode": "dry_run_preview",
            "note": "当前为预检模式（confirm=False），尚未发表。人工确认无误后传 confirm=True 即可一键自动同步并发表。",
            "account": cfg.account_id,
            "browserpilot_env": cfg.bp_env_for(),
            "title": real_title,
            "platforms": targets,
            "needs_sync": {p: reason for p, (need, reason) in stale_map.items() if need},
            "targets": {
                p: {
                    "draft_id": (plat_records.get(p) or {}).get("draft_id"),
                    "needs_sync": stale_map[p][0],
                    "column_or_category": (
                        meta.get("csdn_category")
                        if p == "csdn"
                        else (meta.get("zhihu_column") if p == "zhihu" else "公众号")
                    ),
                }
                for p in targets
            },
        }

    if auto_sync and to_sync:
        sync_res = pub_sync_drafts(article_dir=str(d), platforms=",".join(to_sync))
        sync_summary = sync_res.get("results") or {}
        if not sync_res.get("ok"):
            return {
                "ok": False,
                "step": "auto_sync",
                "account": cfg.account_id,
                "title": real_title,
                "error": "发前自动同步草稿未全部成功，已中止正式发表",
                "sync_results": sync_summary,
            }
        _, meta, body = load_article(d)

    need_bp = any(p != "wechat" for p in targets)
    bp: BrowserPilot | None = None
    if need_bp:
        try:
            bp = get_bp(cfg)
        except Exception as e:  # noqa: BLE001
            return _err(e, step="browserpilot")

    publishers = {
        "wechat": wx_plat.publish_draft,
        "csdn": csdn_plat.publish_draft,
        "zhihu": zhihu_plat.publish_draft,
    }

    results: dict[str, Any] = {}
    meta.setdefault("platforms", {})
    for plat in targets:
        try:
            pub_fn = publishers[plat]
            if len(inspect.signature(pub_fn).parameters) >= 6:
                res = pub_fn(bp, cfg, d, meta, real_title, body)
            else:
                res = pub_fn(bp, cfg, d, meta, real_title)
            if plat == "wechat" and res.get("code") == 48001:
                try:
                    wx_bp = bp or get_bp(cfg)
                    qr_file = Path(WORKSPACE_ROOT) / "state" / "accounts" / cfg.account_id / "publish-verify-qr.png"
                    fb = wx_browser.publish_current_draft(wx_bp, cfg, real_title, qr_file)
                    if fb.get("qr"):
                        fb["verify_qr_url"] = _host_preview_image(cfg, fb["qr"])
                    res = {**res, **fb, "fallback": "wx_publish_browser"}
                except Exception as fb_err:  # noqa: BLE001
                    res["browser_fallback_error"] = str(fb_err)
                    if res.get("preview_qr"):
                        res["preview_qr_url"] = _host_preview_image(cfg, res["preview_qr"])

            results[plat] = res
            is_live = bool(res.get("ok")) and (
                res.get("state") in ("published", "submitted")
                or res.get("status") == "published"
                or bool(res.get("url"))
            )
            if is_live:
                meta["platforms"].setdefault(plat, {}).update(
                    {
                        "account": cfg.account_id,
                        "published": True,
                        "published_url": res.get("url") or "",
                        "published_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    }
                )
                save_article_meta(d, meta)
        except Exception as e:  # noqa: BLE001
            results[plat] = _err(e, step=f"publish:{plat}")

    out: dict[str, Any] = {
        "ok": all(results[p].get("ok") for p in targets),
        "account": cfg.account_id,
        "title": real_title,
        "auto_synced_platforms": to_sync if auto_sync else [],
        "results": results,
        "seconds": round(time.time() - t0, 1),
    }
    if len(targets) == 1:
        single = results[targets[0]]
        out["platform"] = targets[0]
        if single.get("url"):
            out["url"] = single["url"]
        if single.get("verify_qr_url"):
            out["verify_qr_url"] = single["verify_qr_url"]
    return out


@mcp.tool()
@logged
def wx_publish(
    article_dir: str,
    confirm: bool = False,
    auto_sync: bool = True,
) -> dict[str, Any]:
    """微信公众号单平台一键发布工具（仅校验并发布公众号，不触碰 CSDN / 知乎）。

    - 默认 confirm=False 返回公众号待发预检单；
    - 人工确认后传 confirm=True：若未建稿或改过图文/主题会自动先通过官方接口无损同步最新草稿；
      随后企业号直调官方发布接口，个人号遇 48001 自动串联后台网页点发表并返回扫码验证二维码直链（verify_qr_url）。
    """
    return _run_publish_pipeline(article_dir=article_dir, targets=["wechat"], confirm=confirm, auto_sync=auto_sync)


@mcp.tool()
@logged
def csdn_publish(
    article_dir: str,
    confirm: bool = False,
    auto_sync: bool = True,
) -> dict[str, Any]:
    """CSDN 单平台一键发布工具（仅校验并发布 CSDN，不触碰公众号 / 知乎）。

    - 默认 confirm=False 返回 CSDN 待发预检单（含绑定账号与 csdn_category 分类专栏）；
    - 人工确认后传 confirm=True：若未建稿或改过图文会自动先传 csdnimg 图床、注入双栏 Markdown、
      填好标签/专栏/摘要/无损 16:9 封面建好最新草稿，再直接点确认发布并返回线上博客文章链接（url）。
    """
    return _run_publish_pipeline(article_dir=article_dir, targets=["csdn"], confirm=confirm, auto_sync=auto_sync)


@mcp.tool()
@logged
def zhihu_publish(
    article_dir: str,
    confirm: bool = False,
    auto_sync: bool = True,
) -> dict[str, Any]:
    """知乎专栏单平台一键发布工具（仅校验并发布知乎，不触碰公众号 / CSDN）。

    - 默认 confirm=False 返回知乎待发预检单（含绑定账号与 zhihu_column 收录专栏）；
    - 人工确认后传 confirm=True：若未建稿或改过图文会自动先传 zhimg 图床、转换文颜语法树公式与表格建好最新草稿，
      再绑定话题与收录专栏完成正式发布并返回知乎文章链接（url）。
    """
    return _run_publish_pipeline(article_dir=article_dir, targets=["zhihu"], confirm=confirm, auto_sync=auto_sync)


@mcp.tool()
@logged
def pub_publish(
    article_dir: str,
    expect_title: str = "",
    platforms: str = "wechat,csdn,zhihu",
    confirm: bool = False,
    auto_sync: bool = True,
) -> dict[str, Any]:
    """多平台联合一键发布工具（单平台发布请优先调用独立的 wx_publish / csdn_publish / zhihu_publish）。"""
    try:
        targets = parse_platforms(platforms)
    except Exception as e:  # noqa: BLE001
        return _err(e, step="publish-preflight")
    return _run_publish_pipeline(
        article_dir=article_dir,
        targets=targets,
        expect_title=expect_title,
        confirm=confirm,
        auto_sync=auto_sync,
    )


# ------------------------------------------------------------------ 5. 公众号官方接口辅助工具（零浏览器依赖，强制显式传 account）
@mcp.tool()
@logged
def wx_list_drafts(account: str, limit: int = 20) -> dict[str, Any]:
    """通过微信官方接口列出指定运营账号（account）下的公众号草稿箱。"""
    try:
        cfg = load_account(account)
        drafts = wx_plat.api_list_drafts(cfg, count=limit)
        return {"ok": True, "mode": "official_api", "account": cfg.account_id, "count": len(drafts), "drafts": drafts}
    except Exception as e:  # noqa: BLE001
        return _err(e, step="wx_list_drafts")


@mcp.tool()
@logged
def wx_delete_drafts(account: str, media_ids: list[str]) -> dict[str, Any]:
    """按官方 media_id 批量删除指定运营账号（account）下的公众号草稿。"""
    try:
        cfg = load_account(account)
        res = wx_plat.api_delete_drafts(cfg, media_ids)
        deleted = [r for r in res if r.get("ret") == 0]
        return {"ok": len(deleted) == len(res), "account": cfg.account_id, "deleted": len(deleted), "results": res}
    except Exception as e:  # noqa: BLE001
        return _err(e, step="wx_delete_drafts")


@mcp.tool()
@logged
def wx_sync_html(
    account: str,
    title: str,
    cover: str,
    html: str = "",
    html_path: str = "",
    digest: str = "",
    author: str = "",
    base_dir: str = "",
) -> dict[str, Any]:
    """自定义 HTML 直投工具：将内联样式 HTML（字符串或本地文件）通过微信官方接口零损写入草稿箱。

    - 自动扫描 HTML 内的本地 <img src="..."> 并上传替换为该账号专属 mmbiz 图床直链；
    - 全程走官方 draft/add 与 draft/update 接口（零浏览器依赖、不经 ProseMirror 重存）；
    - 同标题草稿自动就地更新并清理重复旧稿，返回 media_id 与预览二维码。
    """
    try:
        cfg = load_account(account)
        return wx_plat.sync_html_draft(
            cfg=cfg,
            title=title,
            html=html,
            html_path=html_path,
            cover=cover,
            digest=digest,
            author=author,
            base_dir=base_dir,
        )
    except Exception as e:  # noqa: BLE001
        return _err(e, step="wx_sync_html")


@mcp.tool()
@logged
def wx_preview_qr(account: str, out_dir: str = "", title: str = "") -> dict[str, Any]:
    """通过微信官方接口获取公众号草稿的临时预览链接并生成预览二维码 PNG（可按 title 指定，留空取最新草稿）。"""
    try:
        cfg = load_account(account)
        dest = Path(out_dir) if out_dir else (ROOT / "assets" / "qr" / cfg.account_id)
        drafts = wx_plat.api_list_drafts(cfg, count=20)
        target = next(
            (d for d in drafts if title.strip() and d["title"].strip() == title.strip()),
            drafts[0] if drafts else None,
        )
        if not target or not target.get("url"):
            return {"ok": False, "account": cfg.account_id, "error": "公众号草稿箱为空或未找到匹配草稿"}
        qr_path = wx_plat.render_qr_png(target["url"], dest / "wechat-preview-qr.png")
        return {
            "ok": True,
            "mode": "official_api",
            "account": cfg.account_id,
            "media_id": target["media_id"],
            "title": target["title"],
            "path": qr_path,
            "preview_url": target["url"],
        }
    except Exception as e:  # noqa: BLE001
        return _err(e, step="wx_preview_qr")


# ------------------------------------------------------------------ 可选 HTTP 服务兼容
def create_http_app() -> FastAPI:
    mcp_http_app = mcp.streamable_http_app(stateless_http=True) if _IS_MCP_V2 else mcp.streamable_http_app()

    @asynccontextmanager
    async def _lifespan(app: FastAPI):
        if getattr(mcp, "session_manager", None) is not None:
            async with mcp.session_manager.run():
                yield
        else:
            yield

    http_app = FastAPI(title="pubkit", version=__version__, lifespan=_lifespan)

    @http_app.get("/healthz")
    def healthz():
        return {"ok": True, "service": "pubkit", "version": __version__, "accounts": list_accounts()}

    http_app.mount("/", mcp_http_app)
    return http_app


app = create_http_app
