"""微信公众号平台驱动：纯官方 HTTP 开放接口（AppID + AppSecret），零浏览器依赖。

能力覆盖：
1. 状态体检（`check_status`）：校验 `WX_APPID` / `WX_SECRET`、获取 `access_token` 并探测草稿箱接口连通性；
2. 图床与封面（`api_upload_inline_image` / `api_upload_cover`）：按账号与文件内容哈希缓存 `mmbiz` 直链和永久素材 `thumb_media_id`；
3. 草稿增删改查（`api_add_draft` / `api_update_draft` / `api_get_draft` / `api_list_drafts` / `api_delete_drafts`）：
   同标题或指定 `media_id` 自动原地更新并清理多余副本，直接读取 `tempkey` 临时预览链接生成二维码，全程不经过网页版 ProseMirror 编辑器；
4. 正式发布（`publish_draft`）：优先调 `freepublish/submit`（企业认证号直接发布）；若返回 `48001`（个人号无发布接口权限），返回预览码引导在手机「订阅号助手」一键勾选原创并发表。
"""
from __future__ import annotations

import json
import mimetypes
import re
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from ..adapt import adapt_for_wechat, extract_local_images, resolve_article_custom_css, strip_foreign_blocks
from ..cache import get_cached_image, set_cached_image
from ..env import AccountConfig
from ..render import save_rendered_html

API_BASE = "https://api.weixin.qq.com"

API_ERR_HINTS: dict[int, str] = {
    40001: "access_token 无效或已失效",
    40007: "不合法的 media_id（素材或草稿可能已在后台被手动删除）",
    40013: "WX_APPID 不正确",
    40125: "WX_SECRET 不正确",
    40164: "本机出口 IP 不在公众号 IP 白名单（公众号后台 → 设置与开发 → 基本配置）",
    45009: "微信接口当日调用频次超限",
    45166: "正文内容超长或包含不合规标签",
    48001: "当前公众号未开通该接口权限（微信发布接口仅向企业认证号开放）",
}


class WeChatError(RuntimeError):
    pass


def api_configured(cfg: AccountConfig) -> bool:
    return bool(cfg.get("WX_APPID") and cfg.get("WX_SECRET"))


def require_api(cfg: AccountConfig) -> None:
    if not api_configured(cfg):
        raise WeChatError(
            f"账号 {cfg.account_id!r} 未配置公众号开发者凭据：请在 {cfg.env_path} 填写 WX_APPID 与 WX_SECRET"
        )


def _raise_wechat_api_error(data: dict[str, Any], prefix: str = "微信接口错误") -> None:
    code = int(data.get("errcode") or 0)
    if not code:
        return
    hint = API_ERR_HINTS.get(code, "")
    suffix = f"（{hint}）" if hint else ""
    raise WeChatError(f"{prefix} {code}: {data.get('errmsg', '')}{suffix}")


def get_api_token(cfg: AccountConfig, force: bool = False) -> str:
    require_api(cfg)
    appid, secret = cfg.get("WX_APPID"), cfg.get("WX_SECRET")
    token_cache = cfg.state_dir / "wx_token.json"
    if not force and token_cache.exists():
        try:
            cached = json.loads(token_cache.read_text(encoding="utf-8"))
            if cached.get("appid") == appid and cached.get("expires_at", 0) > time.time() + 120:
                return str(cached["access_token"])
        except Exception:  # noqa: BLE001
            pass

    url = (
        f"{API_BASE}/cgi-bin/token?grant_type=client_credential"
        f"&appid={urllib.parse.quote(appid)}&secret={urllib.parse.quote(secret)}"
    )
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    if "access_token" not in data:
        _raise_wechat_api_error(data, prefix=f"账号 {cfg.account_id} 获取微信 access_token 失败")
        raise WeChatError(f"账号 {cfg.account_id} 获取微信 access_token 失败：{data}")

    token_cache.parent.mkdir(parents=True, exist_ok=True)
    token_cache.write_text(
        json.dumps(
            {
                "appid": appid,
                "access_token": data["access_token"],
                "expires_at": time.time() + int(data.get("expires_in", 7200)),
            }
        ),
        encoding="utf-8",
    )
    return str(data["access_token"])


def _api_post_json(cfg: AccountConfig, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    for force_refresh in (False, True):
        token = get_api_token(cfg, force=force_refresh)
        req = urllib.request.Request(
            f"{API_BASE}{endpoint}?access_token={token}",
            data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8"))
        if int(data.get("errcode") or 0) in (40001, 42001) and not force_refresh:
            continue
        _raise_wechat_api_error(data)
        return data
    raise WeChatError("微信 access_token 刷新后仍校验失败")


def _api_post_file_authed(cfg: AccountConfig, endpoint: str, path: Path, field: str = "media") -> dict[str, Any]:
    sep = "&" if "?" in endpoint else "?"
    for force_refresh in (False, True):
        token = get_api_token(cfg, force=force_refresh)
        boundary = "----pubkit" + uuid.uuid4().hex
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n"
        ).encode("utf-8") + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
        req = urllib.request.Request(
            f"{API_BASE}{endpoint}{sep}access_token={token}",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read().decode("utf-8"))
        if int(data.get("errcode") or 0) in (40001, 42001) and not force_refresh:
            continue
        _raise_wechat_api_error(data)
        return data
    raise WeChatError("微信文件上传 access_token 刷新后仍失败")


def api_upload_inline_image(cfg: AccountConfig, path: Path) -> str:
    hit = get_cached_image(cfg, "wechat", path)
    if hit:
        return hit.replace("http://", "https://", 1)
    data = _api_post_file_authed(cfg, "/cgi-bin/media/uploadimg", path)
    url = str(data.get("url") or "").replace("http://", "https://", 1)
    if not url:
        raise WeChatError(f"微信图床上传未返回 URL：{data}")
    set_cached_image(cfg, "wechat", path, url)
    return url


def api_upload_cover(cfg: AccountConfig, path: Path, force: bool = False) -> str:
    if not force:
        cached_mid = get_cached_image(cfg, "wechat_thumb", path)
        if cached_mid:
            return cached_mid
    data = _api_post_file_authed(cfg, "/cgi-bin/material/add_material?type=image", path)
    mid = str(data.get("media_id") or "")
    if not mid:
        raise WeChatError(f"封面永久素材上传失败：{data}")
    set_cached_image(cfg, "wechat_thumb", path, mid)
    return mid


def _is_comment_privilege_error(err: Exception) -> bool:
    msg = str(err).lower()
    return any(tok in msg for tok in ("88000", "48001", "comment", "留言"))


def _build_article_payload(
    title: str,
    html: str,
    author: str,
    digest: str,
    thumb_media_id: str,
    source_url: str = "",
    open_comment: bool = True,
    only_fans_comment: bool = False,
) -> dict[str, Any]:
    article: dict[str, Any] = {
        "title": title,
        "author": author,
        "digest": digest[:120] if digest else "",
        "content": html,
        "thumb_media_id": thumb_media_id,
        "need_open_comment": 1 if open_comment else 0,
        "only_fans_can_comment": 1 if (open_comment and only_fans_comment) else 0,
    }
    if source_url:
        article["content_source_url"] = source_url
    return article


def api_add_draft(
    cfg: AccountConfig,
    title: str,
    html: str,
    author: str,
    digest: str,
    thumb_media_id: str,
    source_url: str = "",
    open_comment: bool = True,
    only_fans_comment: bool = False,
) -> str:
    article = _build_article_payload(
        title, html, author, digest, thumb_media_id, source_url, open_comment, only_fans_comment
    )
    try:
        data = _api_post_json(cfg, "/cgi-bin/draft/add", {"articles": [article]})
    except WeChatError as e:
        if open_comment and _is_comment_privilege_error(e):
            article = _build_article_payload(title, html, author, digest, thumb_media_id, source_url, False, False)
            data = _api_post_json(cfg, "/cgi-bin/draft/add", {"articles": [article]})
        else:
            raise
    mid = str(data.get("media_id") or "")
    if not mid:
        raise WeChatError(f"官方新增草稿接口未返回 media_id：{data}")
    return mid


def api_update_draft(
    cfg: AccountConfig,
    media_id: str,
    title: str,
    html: str,
    author: str,
    digest: str,
    thumb_media_id: str,
    source_url: str = "",
    index: int = 0,
    open_comment: bool = True,
    only_fans_comment: bool = False,
) -> None:
    article = _build_article_payload(
        title, html, author, digest, thumb_media_id, source_url, open_comment, only_fans_comment
    )
    try:
        _api_post_json(
            cfg,
            "/cgi-bin/draft/update",
            {"media_id": media_id, "index": index, "articles": article},
        )
    except WeChatError as e:
        if open_comment and _is_comment_privilege_error(e):
            article = _build_article_payload(title, html, author, digest, thumb_media_id, source_url, False, False)
            _api_post_json(
                cfg,
                "/cgi-bin/draft/update",
                {"media_id": media_id, "index": index, "articles": article},
            )
        else:
            raise


def api_get_draft(cfg: AccountConfig, media_id: str) -> dict[str, Any]:
    data = _api_post_json(cfg, "/cgi-bin/draft/get", {"media_id": media_id})
    items = data.get("news_item") or []
    return items[0] if items and isinstance(items[0], dict) else {}


def api_list_drafts(cfg: AccountConfig, count: int = 20, no_content: int = 1) -> list[dict[str, Any]]:
    require_api(cfg)
    out: list[dict[str, Any]] = []
    offset = 0
    target = max(1, min(int(count), 100))
    while len(out) < target:
        batch_size = min(20, target - len(out))
        data = _api_post_json(
            cfg,
            "/cgi-bin/draft/batchget",
            {"offset": offset, "count": batch_size, "no_content": no_content},
        )
        items = data.get("item") or []
        if not items:
            break
        for it in items:
            mid = str(it.get("media_id") or "")
            news_list = (it.get("content") or {}).get("news_item") or [{}]
            first = news_list[0] if news_list else {}
            out.append(
                {
                    "id": mid,
                    "media_id": mid,
                    "title": str(first.get("title") or ""),
                    "url": str(first.get("url") or ""),
                    "update": int(it.get("update_time") or 0),
                }
            )
        if len(items) < batch_size:
            break
        offset += len(items)
    return out


def api_delete_drafts(cfg: AccountConfig, media_ids: list[str]) -> list[dict[str, Any]]:
    require_api(cfg)
    results: list[dict[str, Any]] = []
    for mid in media_ids:
        clean_mid = str(mid).strip()
        if not clean_mid:
            continue
        try:
            _api_post_json(cfg, "/cgi-bin/draft/delete", {"media_id": clean_mid})
            results.append({"id": clean_mid, "ret": 0})
        except WeChatError as e:
            results.append({"id": clean_mid, "ret": -1, "error": str(e)})
    return results


def api_upsert_draft(
    cfg: AccountConfig,
    title: str,
    html: str,
    author: str,
    digest: str,
    cover_path: Path,
    source_url: str = "",
    preferred_media_id: str = "",
    open_comment: bool = True,
    only_fans_comment: bool = False,
) -> dict[str, Any]:
    """纯官方接口幂等建稿/改稿：已有同名或指定 media_id 草稿则原地 update，清理同名多余副本并拉取 tempkey 预览链接。"""
    require_api(cfg)
    clean_title = title.strip()
    existing_list = [d for d in api_list_drafts(cfg, count=40) if d["title"].strip() == clean_title]
    existing_list.sort(key=lambda d: d.get("update", 0), reverse=True)

    candidate_mid = preferred_media_id.strip() if preferred_media_id and not str(preferred_media_id).isdigit() else ""
    if not candidate_mid and existing_list:
        candidate_mid = existing_list[0]["media_id"]

    thumb_id = api_upload_cover(cfg, cover_path)

    def _write_once(t_mid: str, target_mid: str) -> tuple[str, str]:
        if target_mid:
            try:
                api_update_draft(
                    cfg,
                    media_id=target_mid,
                    title=clean_title,
                    html=html,
                    author=author,
                    digest=digest,
                    thumb_media_id=t_mid,
                    source_url=source_url,
                    open_comment=open_comment,
                    only_fans_comment=only_fans_comment,
                )
                return target_mid, "api:updated"
            except WeChatError as err:
                if "40007" not in str(err) or "thumb_media_id" in str(err):
                    raise
        new_mid = api_add_draft(
            cfg,
            title=clean_title,
            html=html,
            author=author,
            digest=digest,
            thumb_media_id=t_mid,
            source_url=source_url,
            open_comment=open_comment,
            only_fans_comment=only_fans_comment,
        )
        return new_mid, "api:added"

    try:
        final_mid, action = _write_once(thumb_id, candidate_mid)
    except WeChatError as e:
        if "40007" in str(e):
            thumb_id = api_upload_cover(cfg, cover_path, force=True)
            final_mid, action = _write_once(thumb_id, candidate_mid)
        else:
            raise

    stale_mids = [d["media_id"] for d in existing_list if d["media_id"] and d["media_id"] != final_mid]
    if stale_mids:
        api_delete_drafts(cfg, stale_mids)

    draft_detail = api_get_draft(cfg, final_mid)
    preview_url = str(draft_detail.get("url") or "")
    return {
        "media_id": final_mid,
        "action": action,
        "purged": len(stale_mids),
        "preview_url": preview_url,
    }


def render_qr_png(url: str, out_path: Path) -> str:
    if not url.strip():
        return ""
    import qrcode

    out_path.parent.mkdir(parents=True, exist_ok=True)
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    img.save(out_path)
    return str(out_path)


# ------------------------------------------------------------------ 统一对外入口（零浏览器依赖）
def check_status(_bp: Any, cfg: AccountConfig) -> dict[str, Any]:
    out: dict[str, Any] = {
        "account_id": cfg.account_id,
        "mode": "official_api",
        "expected_account": cfg.get("WX_ACCOUNT"),
        "appid": cfg.get("WX_APPID"),
    }
    if not api_configured(cfg):
        out["ok"] = False
        out["error"] = f"缺少 WX_APPID 或 WX_SECRET（请在 {cfg.env_path.name} 配置）"
        return out
    try:
        tok = get_api_token(cfg)
        probe = _api_post_json(cfg, "/cgi-bin/draft/batchget", {"offset": 0, "count": 1, "no_content": 1})
        out.update(
            {
                "ok": True,
                "token_prefix": tok[:8] + "...",
                "draft_total": int(probe.get("total_count") or 0),
            }
        )
    except Exception as e:  # noqa: BLE001
        out.update({"ok": False, "error": str(e)})
    return out


PAST_PLACEHOLDER = "<!-- PAST_ARTICLES -->"


def build_past_articles_markdown(bp: Any, cfg: AccountConfig, exclude_title: str, limit: int = 3) -> str:
    """从公众号后台「发表记录」生成往期推荐。

    只读已发表的内容——本地写完但没发表的草稿绝不能出现在这里，
    读者点进去只会看到 404 或无权访问。
    """
    from ..bp import BrowserPilot
    from . import wechat_browser

    try:
        items = wechat_browser.list_published(bp, cfg, count=max(20, limit + 5))
    except Exception:  # noqa: BLE001
        return ""
    titles = [(x.get("title") or "").strip() for x in items]
    # 微信列表会把超长标题截断，同一篇会出现「完整标题」和「它的前缀」，去重
    cleaned = [
        x for x in items
        if not any(o != (x.get("title") or "").strip()
                   and o.startswith((x.get("title") or "").strip())
                   and len(o) > len((x.get("title") or "").strip()) for o in titles)
    ]
    rows = [x for x in cleaned if (x.get("title") or "").strip() != exclude_title.strip()][:limit]
    if not rows:
        return ""
    lines = [
        f"- [{x['title']}]({x.get('link','')})" if x.get("link") else f"- {x['title']}"
        for x in rows
    ]
    return "**往期推荐**\n\n" + "\n".join(lines)


def fill_past_articles(bp: Any, cfg: AccountConfig, body: str, title: str) -> tuple[str, bool]:
    """把 body 里的 PAST_ARTICLES 占位符替换成真实的已发表列表。"""
    if PAST_PLACEHOLDER not in body:
        return body, False
    md = build_past_articles_markdown(bp, cfg, title)
    return body.replace(PAST_PLACEHOLDER, md), True


def sync_draft(
    _bp: Any,
    cfg: AccountConfig,
    article_dir: Path,
    meta: dict[str, Any],
    body: str,
) -> dict[str, Any]:
    require_api(cfg)
    steps: list[str] = []
    title = meta["title"].strip()
    if "<!-- PAST_ARTICLES -->" in body:
        try:
            bp_obj = _bp or BrowserPilot(cfg)
            body, filled = fill_past_articles(bp_obj, cfg, body, title)
            steps.append(f"past_articles:{'ok' if filled else 'skip'}")
        except Exception as e:  # noqa: BLE001
            steps.append(f"past_articles:error:{str(e)[:60]}")
    author = meta.get("author") or cfg.author_default() or "极客小云"
    digest = meta.get("digest", "")
    cover_rel = meta["cover"]
    cover_path = (article_dir / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)
    preview_dir = article_dir / ".preview"
    render_dir = article_dir / "render"

    custom_html_file = article_dir / "wechat.html"
    local_imgs = extract_local_images(strip_foreign_blocks(body, "wechat"), article_dir)
    if custom_html_file.is_file():
        raw_custom = custom_html_file.read_text(encoding="utf-8")
        for m_src in re.finditer(r'src=["\']([^"\']+)["\']', raw_custom):
            rel = m_src.group(1).strip()
            if not rel.startswith(("http://", "https://", "data:", "//")):
                cand = (article_dir / rel).resolve()
                if cand.is_file():
                    local_imgs[rel] = cand

    img_map = {raw_src: api_upload_inline_image(cfg, img_path) for raw_src, img_path in local_imgs.items()}
    if img_map:
        steps.append(f"images:{len(img_map)}")

    if custom_html_file.is_file():
        html = custom_html_file.read_text(encoding="utf-8")
        for rel_k, mmbiz_v in img_map.items():
            html = html.replace(f'"{rel_k}"', f'"{mmbiz_v}"').replace(f"'{rel_k}'", f"'{mmbiz_v}'")
        adapted = {"html": html, "theme": "custom-html", "primary_color": meta.get("primary_color", "#0F4C81")}
        html_path = save_rendered_html(html, out_path=render_dir / "wechat.html")
        steps.append("render:custom-html")
    else:
        custom_css, custom_name = resolve_article_custom_css(article_dir, meta)
        adapted = adapt_for_wechat(
            body,
            image_map=img_map,
            theme=meta.get("theme", "auto"),
            primary_color=meta.get("primary_color", "#0F4C81"),
            font=meta.get("font", ""),
            # 公众号正文不生成文末引用脚注：往期推荐等内链要保持可点，
            # 转成脚注反而在文末吐出一串裸链接。
            footnote=False,
            account=cfg,
            custom_css=custom_css,
            custom_theme_name=custom_name,
        )
        html = adapted["html"]
        html_path = save_rendered_html(html, out_path=render_dir / "wechat.html")
        steps.append(f"render:{adapted['theme']}")

    prev_state = ((meta.get("platforms") or {}).get("wechat") or {})
    sources = meta.get("sources") or []
    preferred_mid = str(prev_state.get("media_id") or prev_state.get("draft_id") or "")
    up = api_upsert_draft(
        cfg,
        title=title,
        html=html,
        author=author,
        digest=digest,
        cover_path=cover_path,
        source_url=sources[0] if sources else "",
        preferred_media_id=preferred_mid,
        open_comment=bool(meta.get("open_comment", True)),
        only_fans_comment=bool(meta.get("only_fans_comment", False)),
    )
    media_id = up["media_id"]
    preview_url = up["preview_url"]
    steps.append(up["action"])
    if up["purged"]:
        steps.append(f"purged:{up['purged']}")
    qr_path = render_qr_png(preview_url, preview_dir / "wechat-preview-qr.png")

    return {
        "ok": True,
        "platform": "wechat",
        "mode": "official_api",
        "draft_id": media_id,
        "media_id": media_id,
        "html_path": html_path,
        "screenshot": "",
        "preview_qr": qr_path,
        "preview_url": preview_url,
        "style": {"theme": adapted["theme"], "primary_color": adapted["primary_color"]},
        "steps": steps,
    }


def sync_html_draft(
    cfg: AccountConfig,
    title: str,
    html: str = "",
    html_path: str = "",
    cover: str = "",
    digest: str = "",
    author: str = "",
    base_dir: str = "",
) -> dict[str, Any]:
    """自定义 HTML 直投内核：接收内联样式 HTML，自动上传本地图片为 mmbiz 直链，通过官方接口零损写入草稿箱。"""
    require_api(cfg)
    clean_title = title.strip()
    if not clean_title:
        raise WeChatError("title 不能为空")

    src_file: Path | None = None
    if html_path.strip():
        src_file = Path(html_path)
        if not src_file.is_absolute():
            src_file = cfg.state_dir.parent.parent.parent / src_file
        if not src_file.is_file():
            raise WeChatError(f"找不到 HTML 文件：{src_file}")
        raw_html = src_file.read_text(encoding="utf-8")
    else:
        raw_html = html.strip()
    if not raw_html:
        raise WeChatError("html 与 html_path 至少提供一个非空内容")

    if not cover.strip():
        raise WeChatError("公众号草稿接口要求必填封面 cover 路径")

    resolve_root = (
        Path(base_dir).resolve()
        if base_dir.strip()
        else (src_file.parent.resolve() if src_file else cfg.state_dir.parent.parent.parent)
    )
    cov_file = Path(cover) if Path(cover).is_absolute() else (resolve_root / cover)
    if not cov_file.is_file():
        raise WeChatError(f"封面文件不存在：{cov_file}")

    preview_dir = (src_file.parent / ".preview") if src_file else (cfg.state_dir / "preview")

    local_imgs: dict[str, Path] = {}
    for m_src in re.finditer(r'src=["\']([^"\']+)["\']', raw_html):
        rel = m_src.group(1).strip()
        if rel.startswith(("http://", "https://", "data:", "//")):
            continue
        cand = Path(rel) if Path(rel).is_absolute() else (resolve_root / rel)
        if cand.is_file():
            local_imgs[rel] = cand.resolve()

    img_map = {rel: api_upload_inline_image(cfg, img_file) for rel, img_file in local_imgs.items()}
    final_html = raw_html
    for rel_k, mmbiz_v in img_map.items():
        final_html = final_html.replace(f'"{rel_k}"', f'"{mmbiz_v}"').replace(f"'{rel_k}'", f"'{mmbiz_v}'")

    eff_author = author.strip() or cfg.author_default() or "极客小云"
    up = api_upsert_draft(
        cfg,
        title=clean_title,
        html=final_html,
        author=eff_author,
        digest=digest,
        cover_path=cov_file,
    )
    qr_path = render_qr_png(up["preview_url"], preview_dir / "wechat-preview-qr.png")
    return {
        "ok": True,
        "mode": "official_api",
        "account": cfg.account_id,
        "draft_id": up["media_id"],
        "media_id": up["media_id"],
        "action": up["action"],
        "uploaded_images": len(img_map),
        "preview_qr": qr_path,
        "preview_url": up["preview_url"],
    }


def publish_draft(_bp: Any, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], expect_title: str, body: str = "") -> dict[str, Any]:
    require_api(cfg)
    prev = ((meta.get("platforms") or {}).get("wechat") or {})
    media_id = str(prev.get("media_id") or prev.get("draft_id") or "").strip()
    if media_id.isdigit():
        media_id = ""
    if not media_id:
        matches = [d for d in api_list_drafts(cfg, count=40) if d["title"].strip() == expect_title.strip()]
        if not matches:
            raise WeChatError(f"公众号草稿箱未找到《{expect_title}》，请先执行 pub_sync_drafts")
        media_id = matches[0]["media_id"]

    detail = api_get_draft(cfg, media_id)
    got_title = str(detail.get("title") or "").strip()
    if got_title != expect_title.strip():
        raise WeChatError(f"公众号标题不匹配，拒绝发表：当前《{got_title}》≠ 期望《{expect_title}》")

    preview_url = str(detail.get("url") or "")
    qr_path = render_qr_png(preview_url, article_dir / ".preview" / "wechat-preview-qr.png")
    try:
        data = _api_post_json(cfg, "/cgi-bin/freepublish/submit", {"media_id": media_id})
        return {
            "ok": True,
            "mode": "official_api",
            "state": "submitted",
            "title": expect_title,
            "media_id": media_id,
            "publish_id": str(data.get("publish_id") or ""),
        }
    except WeChatError as e:
        if "48001" in str(e):
            return {
                "ok": False,
                "handoff_required": True,
                "code": 48001,
                "media_id": media_id,
                "preview_url": preview_url,
                "preview_qr": qr_path,
                "reason": "当前公众号无官方发表接口权限（48001，仅企业认证号支持），草稿已无损就绪，请用手机「订阅号助手」或后台草稿箱列表勾选原创直接发表",
            }
        raise
