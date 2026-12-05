"""微信公众号平台驱动：官方开放接口（AppID/Secret）直连优先，无接口凭据时回退 BrowserPilot 网页端。

核心原则（严禁混跑污染）：
1. 凡配置了 `WX_APPID` + `WX_SECRET` 的账号，图片上传、新建草稿（`draft/add`）、原地改稿（`draft/update`）、
   同名旧稿清理（`draft/delete`）及临时预览链接（`draft/get` -> `tempkey` URL + 本地生成预览二维码）全程走微信官方 HTTP 接口，
   日常同步绝不打开网页版 ProseMirror 编辑器重存，彻底保留 `@wenyan-md/cli` 原生 HTML 样式；若官方接口报错则直接抛异常，绝不静默降级到网页粘贴；
2. 仅当账号未配置官方接口凭据（如无开发者权限的个人订阅号）时，才走 BrowserPilot 网页端编辑器通道。
"""
from __future__ import annotations

import base64
import io
import json
import mimetypes
import re
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from ..adapt import adapt_for_wechat, extract_local_images, resolve_article_custom_css
from ..bp import BPError, BrowserPilot
from ..cache import get_cached_image, set_cached_image
from ..env import AccountConfig
from ..render import save_rendered_html

API_BASE = "https://api.weixin.qq.com"
HOME_URL = "https://mp.weixin.qq.com/"
EDITOR_NEW_URL = (
    "https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit"
    "&type=10&isMul=1&lang=zh_CN&token={token}"
)
EDITOR_EDIT_URL = (
    "https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit"
    "&type=10&appmsgid={appmsgid}&token={token}&lang=zh_CN&isMul=1"
)
TITLE_XPATH = "(//div[contains(@class,'ProseMirror')])[1]"
BODY_XPATH = "(//div[contains(@class,'ProseMirror')])[2]"
BODY_JS = "document.querySelectorAll('.ProseMirror')[1]"


class WeChatError(RuntimeError):
    pass


# ------------------------------------------------------------------ 官方接口层（按账号隔离缓存）
def api_configured(cfg: AccountConfig) -> bool:
    return bool(cfg.get("WX_APPID") and cfg.get("WX_SECRET"))


def get_api_token(cfg: AccountConfig, force: bool = False) -> str:
    cfg.require(["WX_APPID", "WX_SECRET"])
    appid, secret = cfg.get("WX_APPID"), cfg.get("WX_SECRET")
    token_cache = cfg.state_dir / "wx_token.json"
    if not force and token_cache.exists():
        try:
            cached = json.loads(token_cache.read_text(encoding="utf-8"))
            if cached.get("appid") == appid and cached.get("expires_at", 0) > time.time() + 120:
                return cached["access_token"]
        except Exception:  # noqa: BLE001
            pass

    url = (
        f"{API_BASE}/cgi-bin/token?grant_type=client_credential"
        f"&appid={urllib.parse.quote(appid)}&secret={urllib.parse.quote(secret)}"
    )
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    if "access_token" not in data:
        code = data.get("errcode")
        hint = {
            40164: "本机出口 IP 不在公众号 IP 白名单（后台 → 设置与开发 → 基本配置）",
            40013: "WX_APPID 不正确",
            40125: "WX_SECRET 不正确",
        }.get(code, "")
        raise WeChatError(f"账号 {cfg.account_id} 获取微信 access_token 失败：{data}{'（' + hint + '）' if hint else ''}")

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
    return data["access_token"]


API_ERR_HINTS: dict[int, str] = {
    40001: "access_token 无效或已失效",
    40007: "不合法的 media_id（素材或草稿可能已在后台被手动删除）",
    40013: "WX_APPID 不正确",
    40125: "WX_SECRET 不正确",
    40164: "本机出口 IP 不在公众号 IP 白名单（公众号后台 → 设置与开发 → 基本配置）",
    45009: "微信接口当日调用频次超限",
    45166: "正文内容超长或包含不合规标签",
    48001: "当前公众号未开通草稿箱/素材管理 API 权限",
}


def _raise_wechat_api_error(data: dict[str, Any], prefix: str = "微信接口错误") -> None:
    code = int(data.get("errcode") or 0)
    if not code:
        return
    hint = API_ERR_HINTS.get(code, "")
    suffix = f"（{hint}）" if hint else ""
    raise WeChatError(f"{prefix} {code}: {data.get('errmsg', '')}{suffix}")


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


def _build_article_payload(
    title: str,
    html: str,
    author: str,
    digest: str,
    thumb_media_id: str,
    source_url: str = "",
) -> dict[str, Any]:
    article: dict[str, Any] = {
        "title": title,
        "author": author,
        "digest": digest[:120] if digest else "",
        "content": html,
        "thumb_media_id": thumb_media_id,
        "need_open_comment": 0,
        "only_fans_can_comment": 0,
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
) -> str:
    article = _build_article_payload(title, html, author, digest, thumb_media_id, source_url)
    data = _api_post_json(cfg, "/cgi-bin/draft/add", {"articles": [article]})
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
) -> None:
    article = _build_article_payload(title, html, author, digest, thumb_media_id, source_url)
    _api_post_json(
        cfg,
        "/cgi-bin/draft/update",
        {"media_id": media_id, "index": index, "articles": article},
    )


def api_get_draft(cfg: AccountConfig, media_id: str) -> dict[str, Any]:
    data = _api_post_json(cfg, "/cgi-bin/draft/get", {"media_id": media_id})
    items = data.get("news_item") or []
    return items[0] if items and isinstance(items[0], dict) else {}


def api_list_drafts(cfg: AccountConfig, count: int = 20, no_content: int = 1) -> list[dict[str, Any]]:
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
) -> dict[str, Any]:
    """纯官方接口幂等建稿/改稿：已有同名或指定 media_id 草稿则原地 update，清理同名多余副本并拉取 tempkey 预览链接。"""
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
                )
                return target_mid, "api:updated"
            except WeChatError as err:
                # 若原 media_id 已在公众号后台被人工删掉，则自动转为新建；其它错误继续上抛以便发现封面失效等异常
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


def capture_readonly_preview_screenshot(
    bp: BrowserPilot | None,
    cfg: AccountConfig,
    preview_url: str,
    out_path: Path,
) -> str:
    """用临时只读标签截取微信真实阅读页（tempkey 预览链接），绝不打开 ProseMirror 编辑器。"""
    if bp is None or not preview_url.strip():
        return ""
    tab_id = ""
    try:
        env_info = bp.resolve_env(cfg.bp_env_for("wechat"), ensure_open=False)
        if not env_info.get("windowOpen"):
            return ""
        opened = bp.call("tab_open", env=env_info["id"], url=preview_url)
        tab_id = str(opened.get("id") or opened.get("tabId") or "")
        if not tab_id:
            return ""
        try:
            bp.wait_js(
                tab_id,
                "(()=>JSON.stringify(!!document.querySelector('#js_content,#img-content')))()",
                timeout=12,
                interval=0.4,
                desc="微信预览阅读页加载",
            )
        except BPError:
            time.sleep(1.2)
        time.sleep(0.5)
        return bp.screenshot(tab_id, out_path)
    except Exception:  # noqa: BLE001
        return ""
    finally:
        if tab_id and bp is not None:
            try:
                bp.call("tab_close", tabId=tab_id)
            except Exception:  # noqa: BLE001
                pass


# ------------------------------------------------------------------ 浏览器编辑器层
class WeChatBrowser:
    def __init__(self, bp: BrowserPilot, cfg: AccountConfig, env_spec: str = ""):
        self.bp = bp
        self.cfg = cfg
        self.env_info = bp.resolve_env(env_spec or cfg.bp_env_for("wechat"), ensure_open=True)
        self.env_id = self.env_info["id"]
        self.tab = self._find_or_open_tab()

    def _find_or_open_tab(self) -> str:
        tabs = self.bp.tabs_in_env(self.env_id)
        mp_tabs = [t for t in tabs if "mp.weixin.qq.com" in (t.get("url") or "")]
        if mp_tabs:
            edit_tabs = [t for t in mp_tabs if "appmsg_edit" in (t.get("url") or "")]
            return (edit_tabs or mp_tabs)[-1]["id"]
        return self.bp.ensure_tab(self.env_id, "mp.weixin.qq.com", HOME_URL)

    def current_url(self) -> str:
        for t in self.bp.tabs_in_env(self.env_id):
            if t["id"] == self.tab:
                return t.get("url") or ""
        return ""

    def token(self) -> str:
        url = self.current_url()
        if "token=" not in url:
            self.bp.call("page_navigate", tabId=self.tab, url=HOME_URL)
            try:
                self.bp.call("page_wait_load", tabId=self.tab, timeout=15)
            except BPError:
                pass
            time.sleep(1.2)
            url = self.current_url()
        if "token=" not in url:
            self.bp.front_for_handoff(self.env_id, self.tab)
            raise WeChatError("微信公众号未登录或登录已过期，已在浏览器唤起页面，请扫码登录后重试")
        return url.split("token=")[1].split("&")[0]

    def account_nickname(self) -> str:
        val = self.bp.js_json(
            self.tab,
            "(()=>{const el=document.querySelector('.weui-desktop-account__nickname,.acount_box-nickname,[class*=nickname]');"
            "return JSON.stringify((el?.innerText||'').trim())})()",
        )
        return str(val or "")

    def verify_account_match(self) -> None:
        expected = self.cfg.get("WX_ACCOUNT")
        if not expected:
            return
        actual = self.account_nickname()
        if actual and expected not in actual:
            raise WeChatError(
                f"防串号拦截：环境 {self.env_id} 当前登录公众号为「{actual}」，与绑定账号 {self.cfg.account_id} 配置的 WX_ACCOUNT「{expected}」不一致！"
            )

    def close_dialogs(self) -> None:
        n = self.bp.js_json(
            self.tab,
            "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".filter(e=>e.getBoundingClientRect().width>0);"
            "ds.forEach(d=>{const x=d.querySelector('.weui-desktop-dialog__close,[class*=close]');if(x)x.click()});"
            "return JSON.stringify(ds.length)})()",
        )
        if n:
            try:
                self.bp.call("page_key", tabId=self.tab, shortcut="escape")
            except BPError:
                pass
            time.sleep(0.3)

    def _clear_pm(self, idx: int) -> None:
        self.bp.js_json(
            self.tab,
            "(()=>{const pm=document.querySelectorAll('.ProseMirror')[%d];if(!pm)return false;"
            "pm.focus();const r=document.createRange();r.selectNodeContents(pm);"
            "const s=getSelection();s.removeAllRanges();s.addRange(r);document.execCommand('delete');return true})()"
            % idx,
        )

    def open_new(self) -> None:
        tok = self.token()
        self.bp.call("page_navigate", tabId=self.tab, url=EDITOR_NEW_URL.format(token=tok))
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(document.querySelectorAll('.ProseMirror').length>=2))()",
            timeout=30,
            desc="公众号编辑器加载",
        )
        self.close_dialogs()
        self._clear_pm(1)
        self._clear_pm(0)

    def open_draft_id(self, appmsgid: int | str) -> None:
        tok = self.token()
        self.bp.call("page_navigate", tabId=self.tab, url=EDITOR_EDIT_URL.format(appmsgid=appmsgid, token=tok))
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(document.querySelectorAll('.ProseMirror').length>=2))()",
            timeout=30,
            desc="公众号草稿打开",
        )
        self.close_dialogs()

    def list_drafts(self, count: int = 20) -> list[dict[str, Any]]:
        tok = self.token()
        src = (
            "(()=>{const x=new XMLHttpRequest();"
            "x.open('GET','/cgi-bin/appmsg?token=%s&lang=zh_CN&f=json&ajax=1&random='+Math.random()"
            "+'&action=list_ex&begin=0&count=%d&type=77&query_type=0',false);"
            "x.send();const j=JSON.parse(x.responseText);"
            "return JSON.stringify((j.app_msg_list||[]).map(a=>({id:a.appmsgid,title:a.title||'',update:a.update_time||0})))})()"
            % (tok, count)
        )
        res = self.bp.js_json(self.tab, src) or []
        return res if isinstance(res, list) else []

    def find_draft_by_title(self, title: str) -> dict[str, Any] | None:
        hits = [d for d in self.list_drafts(30) if (d.get("title") or "").strip() == title.strip()]
        if not hits:
            return None
        return sorted(hits, key=lambda d: d.get("update", 0), reverse=True)[0]

    def purge_duplicate_drafts(self, title: str, keep_id: int | None) -> list[int]:
        """删掉同标题的其它草稿，只留当前这一份。

        同步中途报错时 draft_id 可能没写回 meta，下次同步会再建一份，
        草稿箱里就堆出多份同名稿，预览二维码也可能指向旧的。
        """
        hits = [d for d in self.list_drafts(30) if (d.get("title") or "").strip() == title.strip()]
        stale = [int(d["id"]) for d in hits if keep_id is None or int(d["id"]) != int(keep_id)]
        if stale:
            self.delete_drafts(stale)
        return stale

    def delete_drafts(self, ids: list[int]) -> list[dict[str, Any]]:
        tok = self.token()
        out = []
        for appmsgid in ids:
            src = (
                "(()=>{const x=new XMLHttpRequest();"
                "x.open('POST','/cgi-bin/operate_appmsg?t=ajax-del&sub=del&type=77&lang=zh_CN&token=%s',false);"
                "x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');"
                "x.send('appmsgid=%d');"
                "try{const j=JSON.parse(x.responseText);return JSON.stringify({id:%d,ret:(j.base_resp||{}).ret})}"
                "catch(e){return JSON.stringify({id:%d,ret:-1})}})()" % (tok, appmsgid, appmsgid, appmsgid)
            )
            out.append(self.bp.js_json(self.tab, src) or {"id": appmsgid, "ret": -1})
        return out

    def upload_inline_image(self, path: Path) -> str:
        hit = get_cached_image(self.cfg, "wechat", path)
        if hit:
            return hit
        before = (
            self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify([...document.querySelectorAll('.ProseMirror img')].map(i=>i.src)))()",
            )
            or []
        )
        self.bp.call("page_upload", tabId=self.tab, selector="input[type=file]", paths=[str(path.resolve())])
        url = self.bp.wait_js(
            self.tab,
            "(()=>{const s=[...document.querySelectorAll('.ProseMirror img')].map(i=>i.src);"
            "const b=%s;const n=s.find(x=>x&&!b.includes(x)&&/^https:\\/\\/mmbiz\\./.test(x));"
            "return n?JSON.stringify(n):JSON.stringify(null)})()" % json.dumps(before),
            timeout=30,
            interval=0.8,
            desc=f"上传公众号图片 {path.name}",
        )
        try:
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+z")
        except BPError:
            pass
        set_cached_image(self.cfg, "wechat", path, str(url))
        return str(url)

    def set_meta(self, title: str, author: str, digest: str) -> None:
        self._clear_pm(0)
        self.bp.call("page_click", tabId=self.tab, xpath=TITLE_XPATH)
        self.bp.call("page_type", tabId=self.tab, xpath=TITLE_XPATH, text=title, entry="paste")
        got = self.bp.js_json(self.tab, "(()=>JSON.stringify(document.querySelector('#title')?.value||''))()") or ""
        if got.strip() != title.strip():
            raise WeChatError(f"公众号标题写入校验失败：{got!r}")

        if author:
            self.bp.call("page_click", tabId=self.tab, selector="#author")
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+a")
            self.bp.call("page_type", tabId=self.tab, selector="#author", text=author, entry="paste")

        if digest:
            self.bp.call("page_click", tabId=self.tab, selector="#js_description")
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+a")
            self.bp.call("page_type", tabId=self.tab, selector="#js_description", text=digest[:120], entry="paste")

    def _dismiss_structure_warning(self) -> bool:
        hit = self.bp.js_json(
            self.tab,
            "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".filter(e=>e.getBoundingClientRect().width>0);let n=0;"
            "ds.forEach(d=>{if(/结构检测|结构问题|存在风险/.test(d.innerText||'')){"
            "const b=[...d.querySelectorAll('a,button')].find(x=>/继续插入|继续发表|继续/.test((x.innerText||'').trim()));"
            "if(b){b.click();n++}}});return JSON.stringify(n)})()",
        )
        if hit:
            time.sleep(0.5)
        return bool(hit)

    def paste_body(self, html: str) -> dict[str, Any]:
        plain = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", html))
        min_chars = max(6, int(len(plain) * 0.45))
        for attempt in range(3):
            self._dismiss_structure_warning()
            self._clear_pm(1)
            try:
                self.bp.call("page_click", tabId=self.tab, xpath=BODY_XPATH)
            except BPError:
                self.close_dialogs()
                self.bp.call("page_click", tabId=self.tab, xpath=BODY_XPATH)

            self.bp.paste_html(self.tab, html, BODY_JS)
            time.sleep(0.5)
            for _ in range(3):
                if not self._dismiss_structure_warning():
                    break
            try:
                check_js = (
                    f"(()=>{{const pm={BODY_JS};if(!pm)return JSON.stringify(null);"
                    "const t=(pm.innerText||'').trim();"
                    f"if(t.length<{min_chars})return JSON.stringify(null);"
                    "return JSON.stringify({chars:t.length,styled:pm.querySelectorAll('[style]').length})})()"
                )
                return self.bp.wait_js(self.tab, check_js, timeout=12, desc="公众号正文粘贴校验")
            except BPError:
                time.sleep(0.8 * (attempt + 1))
        raise WeChatError("公众号正文富文本粘贴失败（已重试 3 次）")

    def set_cover(self, cover_path: Path, replace: bool = False) -> str:
        has_cov = bool(
            self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify(!!document.querySelector('.setting-group__cover_primary img')))()",
            )
        )
        if has_cov and not replace:
            return "kept"
        if has_cov and replace:
            self.bp.js_json(
                self.tab,
                "(()=>{const c=document.querySelector('.setting-group__cover_primary');"
                "if(!c)return false;c.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));"
                "const d=c.querySelector('[class*=del],[class*=delete]');if(d){d.click();return true}return false})()",
            )
            time.sleep(1.0)

        self.bp.js_json(
            self.tab,
            "(()=>{const e=document.querySelector('.js_cover_btn_area,.setting-group__cover_primary');"
            "if(e)e.scrollIntoView({block:'center'});return !!e})()",
        )
        try:
            self.bp.click_text(self.tab, "拖拽或选择封面", exact=False)
        except BPError:
            if not self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='拖拽或选择封面'"):
                raise WeChatError("找不到公众号封面上传入口")

        self.bp.wait_js(
            self.tab,
            "(()=>{const vis=t=>[...document.querySelectorAll('a,button,span,div')].some("
            "e=>e.getBoundingClientRect().width>0&&(e.innerText||'').trim()===t);"
            "return JSON.stringify(vis('从图片库选择')||!!document.querySelector('input[type=\"file\"][accept*=\"bmp\"]'))})()",
            timeout=12,
            desc="封面菜单弹出",
        )
        self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='从图片库选择'")
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(!!document.querySelector('input[type=\"file\"][accept*=\"bmp\"]')))()",
            timeout=18,
            desc="图片库上传框",
        )
        self.bp.call(
            "page_upload",
            tabId=self.tab,
            xpath="(//input[@type='file'][contains(@accept,'bmp')])[1]",
            paths=[str(cover_path.resolve())],
        )
        self.bp.wait_js(
            self.tab,
            "(()=>{const b=[...document.querySelectorAll('a,button')].find(e=>(e.innerText||'').trim()==='下一步');"
            "return JSON.stringify(!!b&&!b.className.includes('disabled'))})()",
            timeout=60,
            interval=1.0,
            desc="封面上传完成",
        )
        self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='下一步'")
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify([...document.querySelectorAll('a,button')].some(e=>{"
            "const t=(e.innerText||'').trim();return e.getBoundingClientRect().width>0&&"
            "['确认','完成'].includes(t)&&String(e.className).includes('primary')})))()",
            timeout=20,
            desc="封面裁剪确认按钮",
        )
        self.bp.click_js(
            self.tab,
            "e=>['确认','完成'].includes((e.innerText||'').trim())&&String(e.className).includes('primary')",
        )
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(![...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".some(e=>e.getBoundingClientRect().width>0)))()",
            timeout=25,
            desc="封面弹窗关闭",
        )
        return "updated"

    def declare_original(self, author: str) -> str:
        row = (
            self.bp.js_json(
                self.tab,
                "(()=>{const t=[...document.querySelectorAll('.setting-group__title')]"
                ".find(e=>(e.innerText||'').trim()==='原创');if(!t)return '';"
                "const g=t.closest('.setting-group,.appmsg-editor__setting-group')||t.parentElement.parentElement;"
                "return JSON.stringify((g.innerText||'').replace(/\\s+/g,' ').trim())})()",
            )
            or ""
        )
        if "文字原创" in row or "已声明" in row:
            return "already"

        clicked = self.bp.js_json(
            self.tab,
            "(()=>{const e=document.querySelector('.js_original_apply');if(!e)return false;"
            "e.scrollIntoView({block:'center'});e.click();return true})()",
        )
        if not clicked:
            return "unavailable"
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify([...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".some(e=>e.getBoundingClientRect().width>0)))()",
            timeout=15,
            desc="原创声明弹窗",
        )
        time.sleep(0.5)
        self.bp.js_json(
            self.tab,
            "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".filter(e=>e.getBoundingClientRect().width>0);const d=ds[ds.length-1];if(!d)return false;"
            "const r=d.querySelector('input[type=radio]');if(r&&!r.checked)r.click();"
            "const agree=[...d.querySelectorAll('input[type=checkbox]')].find(c=>!c.checked&&(c.closest('label,div')?.innerText||'').includes('同意'));"
            "if(agree)agree.click();"
            "const inp=d.querySelector('input.js_author');if(inp&&!inp.value&&%s)inp.value=%s;"
            "return true})()" % (json.dumps(bool(author)), json.dumps(author, ensure_ascii=False)),
        )
        if not self.bp.click_js(
            self.tab,
            "e=>['确定','确认'].includes((e.innerText||'').trim())&&String(e.className).includes('primary')",
        ):
            self.bp.click_text(self.tab, "确定")
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(![...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".some(e=>e.getBoundingClientRect().width>0)))()",
            timeout=20,
            desc="原创弹窗关闭",
        )
        return "declared"

    def save_draft(self) -> int | None:
        try:
            self.bp.click_text(self.tab, "保存为草稿")
        except BPError:
            self.close_dialogs()
            time.sleep(0.4)
            self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='保存为草稿'")
        try:
            self.bp.wait_js(
                self.tab,
                "(()=>{const t=document.body.innerText||'';"
                "return JSON.stringify(t.includes('已保存')||t.includes('保存成功')||/\\d{2}:\\d{2}\\s*已保存/.test(t))})()",
                timeout=15,
                interval=0.35,
                desc="草稿保存完成",
            )
        except BPError:
            if "appmsgid=" not in self.current_url():
                raise
            time.sleep(2.5)
        m = re.search(r"appmsgid=(\d+)", self.current_url())
        return int(m.group(1)) if m else None

    def capture_qr(self, out_dir: Path, kind: str = "preview") -> tuple[str, str]:
        """抓取预览或发表验证二维码 PNG，若装有 pyzbar 顺带解码链接。"""
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"wechat-{kind}-qr.png"

        if kind in ("verify", "auto"):
            has_verify = self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify([...document.querySelectorAll('img')]"
                ".some(e=>e.src.includes('safeqrcode')&&e.getBoundingClientRect().width>80)))()",
            )
            if has_verify:
                shot = self.bp.call(
                    "page_screenshot",
                    tabId=self.tab,
                    xpath="(//img[contains(@src,'safeqrcode')])[1]",
                    grid=False,
                )
                src = shot.get("path") if isinstance(shot, dict) else ""
                if src and Path(src).exists():
                    out_path.write_bytes(Path(src).read_bytes())
                    return str(out_path), ""
            if kind == "verify":
                return "", ""

        self.close_dialogs()
        self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='预览'")
        qr_js = (
            "(()=>{const i=[...document.querySelectorAll('img')]"
            ".find(e=>e.src.startsWith('data:image/png')&&(e.naturalWidth>100||e.width>80));"
            "return i?JSON.stringify(i.src):JSON.stringify(null)})()"
        )
        try:
            data_url = self.bp.wait_js(self.tab, qr_js, timeout=18, desc="公众号预览二维码")
        except BPError:
            return "", ""
        finally:
            self.close_dialogs()

        if not data_url:
            return "", ""
        raw = base64.b64decode(data_url.split(",", 1)[1])
        out_path.write_bytes(raw)
        decoded_url = ""
        try:
            from PIL import Image
            from pyzbar.pyzbar import decode

            res = decode(Image.open(io.BytesIO(raw)))
            if res:
                decoded_url = res[0].data.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            pass
        return str(out_path), decoded_url

    def publish_current(self, expect_title: str, out_dir: Path) -> dict[str, Any]:
        got = (self.bp.js_json(self.tab, "(()=>JSON.stringify(document.querySelector('#title')?.value||''))()") or "").strip()
        if not got:
            raise WeChatError("当前公众号标签未打开可发表草稿")
        if got != expect_title.strip():
            raise WeChatError(f"公众号标题不匹配，拒绝发表：当前《{got}》≠ 期望《{expect_title}》")

        self.bp.click_js(self.tab, "e=>e.className&&String(e.className).includes('mass_send')")
        time.sleep(1.5)
        self.bp.click_js(
            self.tab,
            "e=>['确定','确认','发表','继续发表'].includes((e.innerText||'').trim())&&"
            "String(e.className).includes('primary')&&e.getBoundingClientRect().width>0",
        )
        time.sleep(2.0)

        qr_path, _ = self.capture_qr(out_dir, kind="verify")
        if qr_path:
            self.bp.front_for_handoff(self.env_id, self.tab)
            return {
                "ok": False,
                "handoff_required": True,
                "reason": "微信公众号发表触发管理员扫码验证，请扫码确认",
                "verify_qr": qr_path,
            }

        self.bp.wait_js(
            self.tab,
            "(()=>{const t=document.body.innerText||'';"
            "return JSON.stringify(t.includes('发表成功')||t.includes('已发表')||t.includes('发送成功'))})()",
            timeout=35,
            interval=1.0,
            desc="公众号发表确认",
        )
        return {"ok": True, "state": "published", "title": expect_title}


# ------------------------------------------------------------------ 统一对外入口
def check_status(bp: BrowserPilot, cfg: AccountConfig) -> dict[str, Any]:
    env_spec = cfg.bp_env_for("wechat")
    expected_acct = cfg.get("WX_ACCOUNT")
    out: dict[str, Any] = {"account_id": cfg.account_id, "env": env_spec, "expected_account": expected_acct}
    try:
        env_info = bp.resolve_env(env_spec, ensure_open=False)
        out["env_id"] = env_info["id"]
        out["window_open"] = bool(env_info.get("windowOpen"))
        tabs = bp.tabs_in_env(env_info["id"]) if env_info.get("windowOpen") else []
        mp_tabs = [t for t in tabs if "mp.weixin.qq.com" in (t.get("url") or "")]
        logged = any("token=" in (t.get("url") or "") for t in mp_tabs)
        nickname = ""
        if logged and mp_tabs:
            nickname = str(
                bp.js_json(
                    mp_tabs[-1]["id"],
                    "(()=>JSON.stringify((document.querySelector('.weui-desktop-account__nickname,[class*=nickname]')?.innerText||'').trim()))()",
                )
                or ""
            )
        mismatch = bool(expected_acct and nickname and expected_acct not in nickname)
        out.update({"logged_in": logged, "mp_tabs": len(mp_tabs), "account": nickname})
        if mismatch:
            out["account_mismatch"] = f"当前登录公众号「{nickname}」与 {cfg.account_id}.env 中 WX_ACCOUNT「{expected_acct}」不一致"
    except Exception as e:  # noqa: BLE001
        mismatch = False
        out.update({"logged_in": False, "error": str(e)})

    if api_configured(cfg):
        try:
            tok = get_api_token(cfg)
            out["official_api"] = {"configured": True, "ok": True, "token_prefix": tok[:8] + "..."}
        except Exception as e:  # noqa: BLE001
            out["official_api"] = {"configured": True, "ok": False, "error": str(e)}
    else:
        out["official_api"] = {"configured": False}

    out["ok"] = (bool(out.get("logged_in")) or bool(out["official_api"].get("ok"))) and not out.get("account_mismatch")
    return out


def sync_draft(
    bp: BrowserPilot | None,
    cfg: AccountConfig,
    article_dir: Path,
    meta: dict[str, Any],
    body: str,
) -> dict[str, Any]:
    steps: list[str] = []
    title = meta["title"].strip()
    author = meta.get("author") or cfg.author_default() or "极客小云"
    digest = meta.get("digest", "")
    cover_rel = meta["cover"]
    cover_path = (article_dir / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)
    preview_dir = article_dir / ".preview"
    render_dir = article_dir / "render"
    use_api = api_configured(cfg)

    custom_html_file = article_dir / "wechat.html"
    local_imgs = extract_local_images(body, article_dir)
    if custom_html_file.is_file():
        raw_custom = custom_html_file.read_text(encoding="utf-8")
        for m_src in re.finditer(r'src=["\']([^"\']+)["\']', raw_custom):
            rel = m_src.group(1).strip()
            if not rel.startswith(("http://", "https://", "data:", "//")):
                cand = (article_dir / rel).resolve()
                if cand.is_file():
                    local_imgs[rel] = cand

    img_map: dict[str, str] = {}
    wb: WeChatBrowser | None = None

    # 1. 上传正文配图到该账号所属 mmbiz 图床
    for raw_src, img_path in local_imgs.items():
        if use_api:
            img_map[raw_src] = api_upload_inline_image(cfg, img_path)
        else:
            if bp is None:
                raise WeChatError("当前账号未配置 WX_APPID/WX_SECRET，且 BrowserPilot 不可用")
            if wb is None:
                wb = WeChatBrowser(bp, cfg)
                wb.verify_account_match()
                wb.open_new()
            img_map[raw_src] = wb.upload_inline_image(img_path)

    if img_map:
        steps.append(f"images:{len(img_map)}")

    # 2. 编译内联 CSS HTML（若存在定制 wechat.html 则直用，否则走 @wenyan-md/cli 原生编译）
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
            footnote=True,
            account=cfg,
            custom_css=custom_css,
            custom_theme_name=custom_name,
        )
        html = adapted["html"]
        html_path = save_rendered_html(html, out_path=render_dir / "wechat.html")
        steps.append(f"render:{adapted['theme']}")

    prev_state = ((meta.get("platforms") or {}).get("wechat") or {})

    # 3A. 纯官方接口通道（建稿 draft/add + 原地改稿 draft/update，绝不进 ProseMirror 重存）
    if use_api:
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
        )
        media_id = up["media_id"]
        preview_url = up["preview_url"]
        steps.append(up["action"])
        if up["purged"]:
            steps.append(f"purged:{up['purged']}")
        qr_path = render_qr_png(preview_url, preview_dir / "wechat-preview-qr.png")
        shot_path = capture_readonly_preview_screenshot(bp, cfg, preview_url, preview_dir / "wechat.png")
        return {
            "ok": True,
            "platform": "wechat",
            "mode": "official_api",
            "draft_id": media_id,
            "media_id": media_id,
            "html_path": html_path,
            "screenshot": shot_path,
            "preview_qr": qr_path,
            "preview_url": preview_url,
            "style": {"theme": adapted["theme"], "primary_color": adapted["primary_color"]},
            "steps": steps,
        }

    # 3B. 仅在账号未配置官方接口凭据时走浏览器编辑器通道
    if bp is None:
        raise WeChatError("当前账号未配置 WX_APPID/WX_SECRET，且 BrowserPilot 不可用")
    if wb is None:
        wb = WeChatBrowser(bp, cfg)
    wb.token()
    wb.verify_account_match()

    draft_id = prev_state.get("draft_id")
    existing = None
    if draft_id and str(draft_id).isdigit():
        try:
            wb.open_draft_id(draft_id)
            existing = draft_id
            steps.append(f"reopen:{draft_id}")
        except Exception:  # noqa: BLE001
            existing = None
    if not existing:
        hit = wb.find_draft_by_title(title)
        if hit:
            draft_id = hit["id"]
            wb.open_draft_id(draft_id)
            existing = draft_id
            steps.append(f"dedupe:{draft_id}")
        else:
            wb.open_new()
            steps.append("open_new")

    wb.set_meta(title=title, author=author, digest=digest)
    wb.paste_body(html)
    steps.append("body_pasted")
    cov_state = "skip"
    try:
        cov_state = wb.set_cover(cover_path, replace=not bool(existing))
    except Exception as e:  # noqa: BLE001
        cov_state = f"skip:{type(e).__name__}"
    steps.append(f"cover:{cov_state}")
    if meta.get("original", True):
        try:
            steps.append(f"original:{wb.declare_original(author)}")
        except Exception as e:  # noqa: BLE001
            steps.append(f"original_skip:{e}")
    saved_id = wb.save_draft()
    if saved_id:
        draft_id = saved_id
    elif not draft_id:
        hit = wb.find_draft_by_title(title)
        draft_id = hit["id"] if hit else None
    steps.append("saved")

    if draft_id and str(draft_id).isdigit():
        try:
            purged = wb.purge_duplicate_drafts(title, int(draft_id))
            if purged:
                steps.append(f"purged:{len(purged)}")
        except Exception as e:  # noqa: BLE001
            steps.append(f"purge_skip:{e}")

    shot_path = bp.screenshot(wb.tab, preview_dir / "wechat.png")
    qr_path, preview_url = wb.capture_qr(preview_dir, kind="preview")

    return {
        "ok": True,
        "platform": "wechat",
        "mode": "browser",
        "draft_id": draft_id,
        "media_id": "",
        "html_path": html_path,
        "screenshot": shot_path,
        "preview_qr": qr_path,
        "preview_url": preview_url,
        "style": {"theme": adapted["theme"], "primary_color": adapted["primary_color"]},
        "steps": steps,
    }


def sync_html_draft(
    bp: BrowserPilot | None,
    cfg: AccountConfig,
    title: str,
    html: str = "",
    html_path: str = "",
    cover: str = "",
    digest: str = "",
    author: str = "",
    original: bool = True,
    base_dir: str = "",
) -> dict[str, Any]:
    """自定义 HTML 直投内核：接收 Agent 原生编写的内联样式 HTML，自动上传本地图片为 mmbiz 直链，优先走官方接口零损落库。"""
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

    resolve_root = (
        Path(base_dir).resolve()
        if base_dir.strip()
        else (src_file.parent.resolve() if src_file else cfg.state_dir.parent.parent.parent)
    )
    preview_dir = (src_file.parent / ".preview") if src_file else (cfg.state_dir / "preview")
    use_api = api_configured(cfg)

    local_imgs: dict[str, Path] = {}
    for m_src in re.finditer(r'src=["\']([^"\']+)["\']', raw_html):
        rel = m_src.group(1).strip()
        if rel.startswith(("http://", "https://", "data:", "//")):
            continue
        cand = Path(rel) if Path(rel).is_absolute() else (resolve_root / rel)
        if cand.is_file():
            local_imgs[rel] = cand.resolve()

    wb: WeChatBrowser | None = None
    img_map: dict[str, str] = {}
    for rel, img_file in local_imgs.items():
        if use_api:
            img_map[rel] = api_upload_inline_image(cfg, img_file)
        else:
            if bp is None:
                raise WeChatError("当前账号未配置 WX_APPID/WX_SECRET，且 BrowserPilot 不可用")
            if wb is None:
                wb = WeChatBrowser(bp, cfg)
                wb.verify_account_match()
                wb.open_new()
            img_map[rel] = wb.upload_inline_image(img_file)

    final_html = raw_html
    for rel_k, mmbiz_v in img_map.items():
        final_html = final_html.replace(f'"{rel_k}"', f'"{mmbiz_v}"').replace(f"'{rel_k}'", f"'{mmbiz_v}'")

    eff_author = author.strip() or cfg.author_default() or "极客小云"

    if use_api:
        if not cover.strip():
            raise WeChatError("官方草稿接口要求必填封面 cover 路径")
        cov_file = Path(cover) if Path(cover).is_absolute() else (resolve_root / cover)
        if not cov_file.is_file():
            raise WeChatError(f"封面文件不存在：{cov_file}")
        up = api_upsert_draft(
            cfg,
            title=clean_title,
            html=final_html,
            author=eff_author,
            digest=digest,
            cover_path=cov_file,
        )
        qr_path = render_qr_png(up["preview_url"], preview_dir / "wechat-preview-qr.png")
        shot_path = capture_readonly_preview_screenshot(bp, cfg, up["preview_url"], preview_dir / "wechat-html.png")
        return {
            "ok": True,
            "mode": "official_api",
            "account": cfg.account_id,
            "draft_id": up["media_id"],
            "media_id": up["media_id"],
            "action": up["action"],
            "uploaded_images": len(img_map),
            "screenshot": shot_path,
            "preview_qr": qr_path,
            "preview_url": up["preview_url"],
        }

    if bp is None:
        raise WeChatError("当前账号未配置 WX_APPID/WX_SECRET，且 BrowserPilot 不可用")
    if wb is None:
        wb = WeChatBrowser(bp, cfg)
    wb.token()
    wb.verify_account_match()

    hit = wb.find_draft_by_title(clean_title)
    existing = hit["id"] if hit else None
    if existing:
        wb.open_draft_id(existing)
    else:
        wb.open_new()

    wb.set_meta(title=clean_title, author=eff_author, digest=digest)
    paste_info = wb.paste_body(final_html)

    cov_status = "none"
    if cover.strip():
        cov_file = Path(cover) if Path(cover).is_absolute() else (resolve_root / cover)
        if not cov_file.is_file():
            raise WeChatError(f"封面文件不存在：{cov_file}")
        try:
            cov_status = wb.set_cover(cov_file, replace=not bool(existing))
        except Exception as e:  # noqa: BLE001
            cov_status = f"skip:{type(e).__name__}"

    orig_status = "disabled"
    if original:
        try:
            orig_status = wb.declare_original(eff_author)
        except Exception as e:  # noqa: BLE001
            orig_status = f"skip:{type(e).__name__}"

    saved_id = wb.save_draft() or existing
    if not saved_id:
        found = wb.find_draft_by_title(clean_title)
        saved_id = found["id"] if found else None
    if saved_id and str(saved_id).isdigit():
        try:
            wb.purge_duplicate_drafts(clean_title, int(saved_id))
        except Exception:  # noqa: BLE001
            pass

    shot_path = bp.screenshot(wb.tab, preview_dir / "wechat-html.png")
    qr_path, preview_url = wb.capture_qr(preview_dir, kind="preview")
    return {
        "ok": True,
        "mode": "browser",
        "account": cfg.account_id,
        "draft_id": saved_id,
        "uploaded_images": len(img_map),
        "paste": paste_info,
        "cover": cov_status,
        "original": orig_status,
        "screenshot": shot_path,
        "preview_qr": qr_path,
        "preview_url": preview_url,
    }


def publish_draft(bp: BrowserPilot, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], expect_title: str) -> dict[str, Any]:
    wb = WeChatBrowser(bp, cfg)
    wb.token()
    wb.verify_account_match()
    prev = ((meta.get("platforms") or {}).get("wechat") or {})
    draft_id = prev.get("draft_id")
    if draft_id and str(draft_id).isdigit():
        wb.open_draft_id(draft_id)
    else:
        hit = wb.find_draft_by_title(expect_title)
        if not hit:
            raise WeChatError(f"公众号草稿箱未找到《{expect_title}》，请先执行 pub_sync_drafts")
        wb.open_draft_id(hit["id"])
    return wb.publish_current(expect_title=expect_title, out_dir=article_dir / ".preview")
