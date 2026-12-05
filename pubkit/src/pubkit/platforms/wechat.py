"""微信公众号平台驱动：混合官方开放接口（AppID/Secret）与 BrowserPilot 网页后台。

- 图片上传：按内容哈希查缓存 → 有 WX_APPID/WX_SECRET 优先走官方 uploadimg → 无权限(48001)或未配置自动走编辑器上传；
- 草稿同步：同名/同 draft_id 自动就地改稿，不重复堆草稿；跨平台合成 ClipboardEvent('paste') 注入内联 HTML（无需 xclip）；
- 原创与预览：自动声明文字原创、保存预览截图与预览二维码；发表卡扫码验证时自动抓二维码并唤起窗口交接。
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

from ..adapt import adapt_for_wechat, extract_local_images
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


def _api_post_file(url: str, path: Path, field: str = "media") -> dict[str, Any]:
    boundary = "----pubkit" + uuid.uuid4().hex
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode("utf-8") + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode("utf-8"))
    if data.get("errcode"):
        raise WeChatError(f"微信接口错误 {data.get('errcode')}: {data.get('errmsg', '')}")
    return data


def api_upload_inline_image(cfg: AccountConfig, path: Path) -> str:
    hit = get_cached_image(cfg, "wechat", path)
    if hit:
        return hit
    token = get_api_token(cfg)
    data = _api_post_file(f"{API_BASE}/cgi-bin/media/uploadimg?access_token={token}", path)
    url = str(data.get("url") or "")
    if not url:
        raise WeChatError(f"微信图床上传未返回 URL：{data}")
    set_cached_image(cfg, "wechat", path, url)
    return url


def api_upload_cover(cfg: AccountConfig, path: Path) -> str:
    token = get_api_token(cfg)
    data = _api_post_file(f"{API_BASE}/cgi-bin/material/add_material?access_token={token}&type=image", path)
    mid = str(data.get("media_id") or "")
    if not mid:
        raise WeChatError(f"封面永久素材上传失败：{data}")
    return mid


def api_add_draft(
    cfg: AccountConfig,
    title: str,
    html: str,
    author: str,
    digest: str,
    thumb_media_id: str,
    source_url: str = "",
) -> str:
    token = get_api_token(cfg)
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
    req = urllib.request.Request(
        f"{API_BASE}/cgi-bin/draft/add?access_token={token}",
        data=json.dumps({"articles": [article]}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode("utf-8"))
    if "media_id" not in data:
        raise WeChatError(f"官方草稿接口失败：{data}")
    return str(data["media_id"])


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
            self.bp.click_text(self.tab, "保存为草稿")
        self.bp.wait_js(
            self.tab,
            "(()=>{const t=document.body.innerText||'';return JSON.stringify(t.includes('已保存')||t.includes('保存成功'))})()",
            timeout=45,
            interval=0.8,
            desc="草稿保存完成",
        )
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


def sync_draft(bp: BrowserPilot, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], body: str) -> dict[str, Any]:
    steps: list[str] = []
    title = meta["title"].strip()
    author = meta.get("author") or cfg.author_default() or "极客小云"
    digest = meta.get("digest", "")
    cover_rel = meta["cover"]
    cover_path = (article_dir / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)
    preview_dir = article_dir / ".preview"
    render_dir = article_dir / "render"

    local_imgs = extract_local_images(body, article_dir)
    img_map: dict[str, str] = {}
    wb: WeChatBrowser | None = None

    # 1. 上传正文配图到该账号所属 mmbiz 图床
    for raw_src, img_path in local_imgs.items():
        if api_configured(cfg):
            try:
                img_map[raw_src] = api_upload_inline_image(cfg, img_path)
                continue
            except Exception as e:  # noqa: BLE001
                steps.append(f"api_img_fallback:{e}")
        if wb is None:
            wb = WeChatBrowser(bp, cfg)
            wb.verify_account_match()
            wb.open_new()
        img_map[raw_src] = wb.upload_inline_image(img_path)

    if img_map:
        steps.append(f"images:{len(img_map)}")

    # 2. 编译内联 CSS HTML
    adapted = adapt_for_wechat(
        body,
        image_map=img_map,
        theme=meta.get("theme", "auto"),
        primary_color=meta.get("primary_color", "#0F4C81"),
        font=meta.get("font", ""),
        footnote=True,
        account=cfg,
    )
    html = adapted["html"]
    html_path = save_rendered_html(html, out_path=render_dir / "wechat.html")
    steps.append(f"render:{adapted['theme']}")

    prev_state = ((meta.get("platforms") or {}).get("wechat") or {})
    draft_id = prev_state.get("draft_id")
    media_id = ""

    # 3. 优先尝试开放接口建稿，失败自动退回浏览器
    used_api = False
    if api_configured(cfg) and not draft_id:
        try:
            thumb_id = api_upload_cover(cfg, cover_path)
            sources = meta.get("sources") or []
            media_id = api_add_draft(
                cfg,
                title=title,
                html=html,
                author=author,
                digest=digest,
                thumb_media_id=thumb_id,
                source_url=sources[0] if sources else "",
            )
            used_api = True
            steps.append("draft:api")
        except Exception as e:  # noqa: BLE001
            steps.append(f"api_draft_fallback:{e}")

    # 4. 浏览器侧防串号核验 + 就地改稿 / 原创声明 / 预览二维码与截图
    if wb is None:
        wb = WeChatBrowser(bp, cfg)
    wb.token()
    wb.verify_account_match()

    if used_api:
        hit = wb.find_draft_by_title(title)
        if hit:
            draft_id = hit["id"]
            wb.open_draft_id(draft_id)
            if meta.get("original", True):
                steps.append(f"original:{wb.declare_original(author)}")
            wb.save_draft()
    else:
        existing = None
        if draft_id:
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
        # 封面失败不该拖垮整篇同步：老草稿里已经有封面时，微信不一定能再次弹出
        # 上传菜单（等待超时），这时保留原封面继续走正文与保存即可。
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

    # 只留这一份草稿：同标题的历史副本删掉，避免预览二维码指向旧稿
    if draft_id:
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
        "draft_id": draft_id,
        "media_id": media_id,
        "html_path": html_path,
        "screenshot": shot_path,
        "preview_qr": qr_path,
        "preview_url": preview_url,
        "style": {"theme": adapted["theme"], "primary_color": adapted["primary_color"]},
        "steps": steps,
    }


def publish_draft(bp: BrowserPilot, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], expect_title: str) -> dict[str, Any]:
    wb = WeChatBrowser(bp, cfg)
    wb.token()
    wb.verify_account_match()
    prev = ((meta.get("platforms") or {}).get("wechat") or {})
    draft_id = prev.get("draft_id")
    if draft_id:
        wb.open_draft_id(draft_id)
    else:
        hit = wb.find_draft_by_title(expect_title)
        if not hit:
            raise WeChatError(f"公众号草稿箱未找到《{expect_title}》，请先执行 pub_sync_drafts")
        wb.open_draft_id(hit["id"])
    return wb.publish_current(expect_title=expect_title, out_dir=article_dir / ".preview")
