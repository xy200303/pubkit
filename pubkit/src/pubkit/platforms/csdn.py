"""CSDN 平台驱动：走官方双栏 Markdown 编辑器（https://editor.csdn.net/md/）。

核心能力：
  - 体检与专栏列表拉取：检查登录态、核对 CSDN_ACCOUNT，并拉取账号已有「分类专栏」列表；
  - 图床隔离上传：通过编辑器上传控件将本地图转存至 i-blog.csdnimg.cn，按内容哈希缓存；
  - 原生 GFM 写入：在双栏 Markdown 编辑器写入标题与原生 Markdown（保留代码高亮、LaTeX 公式、表格、外链）；
  - 强制分类专栏校验：打开发布设置抽屉自动填入 tags、摘要、16:9 封面、勾选「原创」及每篇必填的 csdn_category，
    保存草稿（记录 articleId 供后续原地更新）或确认发布。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from ..adapt import adapt_for_csdn, extract_local_images, strip_foreign_blocks
from ..bp import BPError, BrowserPilot
from ..cache import get_cached_image, set_cached_image
from ..env import AccountConfig
from ..image import crop_cover_16x9

MD_EDITOR_URL = "https://editor.csdn.net/md/"
CREATOR_HOME_URL = "https://mp.csdn.net/"


class CSDNError(RuntimeError):
    pass


class CSDNBrowser:
    def __init__(self, bp: BrowserPilot, cfg: AccountConfig, env_spec: str = ""):
        self.bp = bp
        self.cfg = cfg
        self.env_info = bp.resolve_env(env_spec or cfg.bp_env_for("csdn"), ensure_open=True)
        self.env_id = self.env_info["id"]
        self.tab = self.bp.ensure_tab(self.env_id, "csdn.net", MD_EDITOR_URL)

    def current_username(self) -> str:
        val = self.bp.js_json(
            self.tab,
            "(()=>{const m=(document.cookie||'').match(/(?:^|;\\s*)UserName=([^;]+)/);"
            "if(m)return JSON.stringify(decodeURIComponent(m[1]));"
            "const a=document.querySelector('.article-bar__user-box a[href*=\"blog.csdn.net/\"]');"
            "if(a){const u=a.href.split('blog.csdn.net/')[1]?.split('/')[0];if(u)return JSON.stringify(u);}"
            "return JSON.stringify('')})()",
        )
        return str(val or "").strip()

    def verify_account_match(self) -> None:
        expected = self.cfg.get("CSDN_ACCOUNT")
        if not expected:
            return
        actual = self.current_username()
        if actual and expected.lower() != actual.lower():
            raise CSDNError(
                f"防串号拦截：环境 {self.env_id} 当前登录 CSDN 账号为「{actual}」，与绑定账号 {self.cfg.account_id} 配置的 CSDN_ACCOUNT「{expected}」不一致！"
            )

    def current_url(self) -> str:
        for t in self.bp.tabs_in_env(self.env_id):
            if t["id"] == self.tab:
                return t.get("url") or ""
        return ""

    def is_logged_in(self) -> bool:
        url = self.current_url()
        if "passport.csdn.net" in url or "/login" in url:
            return False
        guest = self.bp.js_json(
            self.tab,
            "(()=>{const box=document.querySelector('.article-bar__user-box,.user-box,[class*=user-box]');"
            "if(box&&/登录|注册/.test(box.innerText||'')&&!box.querySelector('img'))return JSON.stringify(true);"
            "const hasCookie=/UserName=|UserToken=/.test(document.cookie||'');"
            "const hasAvatar=!!document.querySelector('.article-bar__user-box img,img[class*=avatar]');"
            "return JSON.stringify(!(hasCookie||hasAvatar))})()",
        )
        return not bool(guest)

    def ensure_logged_in(self) -> None:
        if not self.is_logged_in():
            self.bp.front_for_handoff(self.env_id, self.tab)
            raise CSDNError("CSDN 未登录，已在浏览器唤起登录窗口，请扫码/登录后重试")

        # 检查是否存在滑块或安全验证遮罩
        blocked = self.bp.js_json(
            self.tab,
            "(()=>JSON.stringify(/安全验证|拖动下方滑块|访问过于频繁/.test(document.body?.innerText||'')))()",
        )
        if blocked:
            self.bp.front_for_handoff(self.env_id, self.tab)
            raise CSDNError("CSDN 触发安全验证，已在浏览器唤起窗口，请手动完成验证后重试")

    def open_editor(self, article_id: str = "") -> None:
        target = f"{MD_EDITOR_URL}?articleId={article_id}" if article_id else MD_EDITOR_URL
        if article_id and f"articleId={article_id}" not in self.current_url():
            self.bp.call("page_navigate", tabId=self.tab, url=target)
        elif not article_id and "editor.csdn.net/md" not in self.current_url():
            self.bp.call("page_navigate", tabId=self.tab, url=target)
        elif not article_id and "articleId=" in self.current_url():
            cur_title = (
                self.bp.js_json(
                    self.tab,
                    "(()=>JSON.stringify(document.querySelector('input.article-bar__title,input[placeholder*=\"文章标题\"]')?.value||''))()",
                )
                or ""
            ).strip()
            # 若当前只是刚打开时自动生成的空白草稿（【无标题】），直接复用避免堆废稿；否则新开编辑页防覆盖旧文
            if cur_title and cur_title not in ("【无标题】", "无标题"):
                self.bp.call("page_navigate", tabId=self.tab, url=MD_EDITOR_URL)

        try:
            self.bp.call("page_wait_load", tabId=self.tab, timeout=25)
        except BPError:
            pass
        self.ensure_logged_in()
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(!!document.querySelector('input.article-bar__title,input[placeholder*=\"文章标题\"]')&&"
            "!!document.querySelector('pre.editor__inner,.CodeMirror,[contenteditable=\"true\"]')))()",
            timeout=30,
            desc="CSDN Markdown 编辑器就绪",
        )
        self._dismiss_popups()

    def _dismiss_popups(self) -> None:
        self.bp.js_json(
            self.tab,
            "(()=>{[...document.querySelectorAll('.modal__close-button,.el-dialog__headerbtn,[class*=close-btn]')]"
            ".filter(e=>e.getBoundingClientRect().width>0).forEach(e=>e.click());return true})()",
        )

    def list_categories(self) -> list[str]:
        """读取当前账号已有的分类专栏列表。"""
        if "editor.csdn.net/md" not in self.current_url():
            try:
                self.open_editor()
            except Exception:  # noqa: BLE001
                pass

        dom_cats = self.bp.js_json(
            self.tab,
            "(()=>JSON.stringify([...new Set([...document.querySelectorAll('label.tag__option-label,#tagList label,.categorize-list label')]"
            ".map(e=>(e.textContent||'').trim()).filter(Boolean))]))()",
        )
        if isinstance(dom_cats, list) and dom_cats:
            return dom_cats

        # 打开发布弹窗挂载专栏列表后读取，再关闭弹窗
        opened_modal = self.bp.js_json(
            self.tab,
            "(()=>{if(document.querySelector('.modal__inner-2'))return false;"
            "const b=document.querySelector('button.btn-publish');if(b){b.click();return true}return false})()",
        )
        if opened_modal:
            time.sleep(0.6)
            dom_cats = self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify([...new Set([...document.querySelectorAll('label.tag__option-label')]"
                ".map(e=>(e.textContent||'').trim()).filter(Boolean))]))()",
            )
            self._dismiss_popups()
        return dom_cats if isinstance(dom_cats, list) else []

    def upload_inline_image(self, path: Path) -> str:
        hit = get_cached_image(self.cfg, "csdn", path)
        if hit:
            return hit

        before_urls = (
            self.bp.js_json(
                self.tab,
                "(()=>{const txt=(document.querySelector('pre.editor__inner')?.innerText||'')+' '+"
                "[...document.querySelectorAll('.preview img')].map(i=>i.src).join(' ');"
                "const m=txt.match(/https?:\\/\\/[a-z0-9.-]*csdnimg\\.cn\\/[^\\s)\"#]+/gi)||[];"
                "return JSON.stringify([...new Set(m)])})()",
            )
            or []
        )

        # StackEdit 工具栏按钮在编辑区未聚焦时处于 disabled 状态，必须先点击聚焦 pre.editor__inner 再点「图片」按钮
        has_input = self.bp.js_json(
            self.tab,
            "(()=>JSON.stringify(!!document.querySelector('.uploadPicture input[type=\"file\"]')))()",
        )
        if not has_input:
            try:
                self.bp.call("page_click", tabId=self.tab, selector='pre.editor__inner, [contenteditable="true"].editor__inner')
            except BPError:
                self.bp.js_json(self.tab, "(()=>{document.querySelector('pre.editor__inner')?.focus();return true})()")
            time.sleep(0.25)
            self.bp.js_json(
                self.tab,
                "(()=>{const btn=[...document.querySelectorAll('.navigation-bar__button,button')]"
                ".find(e=>/图片/.test(e.getAttribute('data-title')||e.title||e.getAttribute('aria-label')||''));"
                "if(btn){btn.removeAttribute('disabled');btn.click();return true}return false})()",
            )
            self.bp.wait_js(
                self.tab,
                "(()=>JSON.stringify(!!document.querySelector('.uploadPicture input[type=\"file\"]')))()",
                timeout=10,
                interval=0.3,
                desc="CSDN 图片上传框挂载",
            )

        self.bp.call(
            "page_upload",
            tabId=self.tab,
            selector='.uploadPicture input[type="file"]',
            paths=[str(path.resolve())],
        )

        url = self.bp.wait_js(
            self.tab,
            "(()=>{const txt=(document.querySelector('pre.editor__inner')?.innerText||'')+' '+"
            "[...document.querySelectorAll('.preview img')].map(i=>i.src).join(' ');"
            "const m=txt.match(/https?:\\/\\/[a-z0-9.-]*csdnimg\\.cn\\/[^\\s)\"#]+/gi)||[];"
            "const b=%s;const hit=m.find(u=>!b.includes(u));"
            "return hit?JSON.stringify(hit):JSON.stringify(null)})()" % json.dumps(before_urls),
            timeout=35,
            interval=0.8,
            desc=f"上传 CSDN 图片 {path.name}",
        )
        self._dismiss_popups()
        clean_url = str(url).split("#")[0]
        set_cached_image(self.cfg, "csdn", path, clean_url)
        return clean_url

    def set_title(self, title: str) -> str:
        """只改标题并校验，不用重贴正文。"""
        title_sel = 'input.article-bar__title, input[placeholder*="文章标题"]'
        clean_t = title[:100].strip()
        got = self.bp.js_json(
            self.tab,
            "(()=>{const inp=document.querySelector(%s);if(!inp)return JSON.stringify('');"
            "inp.focus();const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;"
            "setter.call(inp,%s);inp.dispatchEvent(new Event('input',{bubbles:true}));"
            "inp.dispatchEvent(new Event('change',{bubbles:true}));return JSON.stringify(inp.value||'')})()"
            % (json.dumps(title_sel), json.dumps(clean_t, ensure_ascii=False)),
        ) or ""
        if str(got).strip() != clean_t:
            raise CSDNError(f"CSDN 标题写入校验失败：{got!r}")
        return str(got)

    def set_title_and_markdown(self, title: str, markdown: str) -> dict[str, Any]:
        title_sel = 'input.article-bar__title, input[placeholder*="文章标题"]'
        clean_t = title[:100].strip()
        got_title = (
            self.bp.js_json(
                self.tab,
                "(()=>{const inp=document.querySelector(%s);if(!inp)return JSON.stringify('');"
                "inp.focus();"
                "const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;"
                "setter.call(inp,%s);"
                "inp.dispatchEvent(new Event('input',{bubbles:true}));"
                "inp.dispatchEvent(new Event('change',{bubbles:true}));"
                "return JSON.stringify(inp.value||'')})()"
                % (json.dumps(title_sel), json.dumps(clean_t, ensure_ascii=False)),
            )
            or ""
        )
        if str(got_title).strip() != clean_t:
            raise CSDNError(f"CSDN 标题写入校验失败：{got_title!r}")

        # 清空并原样粘贴 Markdown 源码（禁止用 execCommand('insertText')，否则 Chromium 在 pre.editor__inner 中会吞掉换行符；不做任何 strip）
        self.bp.js_json(
            self.tab,
            "(()=>{const el=document.querySelector('pre.editor__inner,[contenteditable=\"true\"].editor__inner');"
            "if(!el)return false;el.focus();"
            "const s=window.getSelection();const r=document.createRange();"
            "r.selectNodeContents(el);s.removeAllRanges();s.addRange(r);"
            "document.execCommand('delete');"
            "el.focus();"
            "const dt=new DataTransfer();"
            "dt.setData('text/plain',%s);"
            "const ev=new ClipboardEvent('paste',{bubbles:true,cancelable:true,clipboardData:dt});"
            "el.dispatchEvent(ev);"
            "return true})()" % json.dumps(markdown, ensure_ascii=False),
        )

        min_len = max(10, min(80, len(markdown) // 4))
        preview_stats = self.bp.wait_js(
            self.tab,
            "(()=>{const ed=document.querySelector('pre.editor__inner');"
            "const pv=document.querySelector('.preview__inner-2,.preview');"
            f"const chars=(ed?.innerText||'').trim().length;if(chars<{min_len})return JSON.stringify(null);"
            "return JSON.stringify({md_chars:chars,preview_chars:(pv?.innerText||'').trim().length})})()",
            timeout=15,
            desc="CSDN 双栏预览渲染",
        )
        return preview_stats

    def _extract_article_id(self) -> str:
        m = re.search(r"articleId=(\d+)", self.current_url())
        return m.group(1) if m else ""

    def save_quick_draft(self) -> str:
        clicked = self.bp.click_js(
            self.tab,
            "e=>['保存草稿','保存'].includes((e.innerText||'').trim())",
            last=False,
        )
        if not clicked:
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+s")
        time.sleep(1.5)
        try:
            self.bp.wait_js(
                self.tab,
                "(()=>JSON.stringify(/articleId=\\d+/.test(location.href)||/已保存|保存草稿成功/.test(document.body.innerText||'')))()",
                timeout=15,
                desc="CSDN 草稿保存",
            )
        except BPError:
            pass
        return self._extract_article_id()

    def fill_publish_modal(
        self,
        tags: list[str],
        category: str,
        digest: str,
        cover_path: Path | None,
        original: bool = True,
        replace_cover: bool = False,
    ) -> None:
        """打开发布设置抽屉，填入必填标签、必填分类专栏、摘要、封面与原创类型。"""
        if not self.bp.js_json(self.tab, "(()=>JSON.stringify(!!document.querySelector('.modal__inner-2')))()"):
            if not self.bp.click_js(self.tab, "e=>e.matches&&e.matches('button.btn-publish')"):
                if not self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='发布文章'"):
                    self.bp.click_text(self.tab, "发布文章")

        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify([...document.querySelectorAll('.modal__inner-2,.el-dialog,.publish-modal')]"
            ".some(e=>e.getBoundingClientRect().width>300&&/文章标签|分类专栏/.test(e.innerText||''))))()",
            timeout=15,
            desc="CSDN 发布设置弹窗",
        )
        time.sleep(0.5)

        # 1) 文章标签（最多 5 个；仅当有未添加标签时才点开浮层，添加后关闭浮层避免遮挡）
        clean_tags = [str(t).strip() for t in tags[:5] if str(t).strip()]
        existing_tags = set(
            self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify([...document.querySelectorAll('.modal__inner-2 .tag__name,.modal__inner-2 .el-tag')]"
                ".map(e=>(e.textContent||'').replace('×','').trim()).filter(Boolean)))()",
            )
            or []
        )
        missing_tags = [t for t in clean_tags if t not in existing_tags]
        if missing_tags:
            self.bp.click_js(self.tab, "e=>e.matches&&e.matches('button.tag__btn-tag')&&/添加文章标签/.test(e.innerText||'')")
            time.sleep(0.4)
            inp_sel = 'input[placeholder*="Enter键入"], input[placeholder*="自定义标签"], .mark_selection_box input'
            for tag_clean in missing_tags:
                try:
                    self.bp.call("page_click", tabId=self.tab, selector=inp_sel)
                    self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+a")
                    self.bp.call("page_type", tabId=self.tab, selector=inp_sel, text=tag_clean, entry="paste")
                    time.sleep(0.25)
                    self.bp.call("page_key", tabId=self.tab, shortcut="enter")
                    time.sleep(0.3)
                except BPError:
                    pass
            self.bp.js_json(
                self.tab,
                "(()=>{const b=document.querySelector('.mark_selection_box button.modal__close-button');"
                "if(b)b.click();return !!b})()",
            )
            time.sleep(0.25)
            # 若关闭标签浮层误关了外层弹窗则重新打开
            if not self.bp.js_json(self.tab, "(()=>JSON.stringify(!!document.querySelector('.modal__inner-2')))()"):
                self.bp.click_js(self.tab, "e=>e.matches&&e.matches('button.btn-publish')")
                time.sleep(0.5)

        # 2) 强制必填分类专栏（优先在 label.tag__option-label 中勾选已有专栏；不存在则点「新建分类专栏」创建）
        cat_clean = category.strip()
        checked = self.bp.js_json(
            self.tab,
            "(()=>{const target=%s;"
            "const lb=[...document.querySelectorAll('label.tag__option-label,.categorize-list label')]"
            ".find(e=>(e.textContent||'').trim()===target);"
            "if(!lb)return JSON.stringify(false);"
            "const cb=lb.querySelector('input[type=checkbox]');"
            "if(cb){if(!cb.checked)cb.click();}else{lb.click();}"
            "return JSON.stringify(true)})()" % json.dumps(cat_clean, ensure_ascii=False),
        )
        if not checked:
            created = self.bp.click_js(
                self.tab,
                "e=>e.matches&&e.matches('button.tag__btn-tag')&&/新建分类专栏/.test(e.innerText||'')",
            )
            if created:
                time.sleep(0.4)
                typed_new = self.bp.js_json(
                    self.tab,
                    "(()=>{const v=%s;"
                    "const inp=[...document.querySelectorAll('.modal__inner-2 .tag__box input, .modal__inner-2 input')]"
                    ".find(e=>/分类专栏|最多选择/.test(e.placeholder||e.parentElement?.innerText||''));"
                    "if(!inp)return JSON.stringify(false);"
                    "inp.focus();inp.value=v;"
                    "inp.dispatchEvent(new Event('input',{bubbles:true}));"
                    "inp.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true}));"
                    "inp.dispatchEvent(new KeyboardEvent('keyup',{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true}));"
                    "return JSON.stringify(true)})()" % json.dumps(cat_clean, ensure_ascii=False),
                )
                if not typed_new:
                    try:
                        cat_inp = '.modal__inner-2 .tag__box input, input[placeholder*="分类专栏"]'
                        self.bp.call("page_type", tabId=self.tab, selector=cat_inp, text=cat_clean, entry="paste")
                        self.bp.call("page_key", tabId=self.tab, shortcut="enter")
                    except BPError:
                        avail = self.list_categories()
                        raise CSDNError(f"未能在 CSDN 发布框勾选或新建分类专栏《{cat_clean}》（当前已有专栏：{avail}）")
                time.sleep(0.5)
            else:
                avail = self.list_categories()
                raise CSDNError(f"未能在 CSDN 发布框勾选分类专栏《{cat_clean}》（当前已有专栏：{avail}）")

        # 3) 摘要（≤256 字）
        if digest:
            self.bp.js_json(
                self.tab,
                "(()=>{const ta=document.querySelector('.modal__inner-2 .txt-desc textarea, .modal__inner-2 textarea.el-textarea__inner')||"
                "[...document.querySelectorAll('textarea')].find(e=>e.getBoundingClientRect().width>150&&/摘要|256/.test(e.placeholder||e.parentElement?.innerText||''));"
                "if(!ta)return false;ta.focus();ta.value=%s;"
                "ta.dispatchEvent(new Event('input',{bubbles:true}));return true})()"
                % json.dumps(digest[:256], ensure_ascii=False),
            )

        # 4) 封面上传（适配 16:9；若本地封面哈希已更新，先点 a.btn-remove-coverimg 清掉旧封面再重传）
        if cover_path and cover_path.exists():
            if replace_cover:
                removed = bool(
                    self.bp.js_json(
                        self.tab,
                        "(()=>{const rm=document.querySelector('.modal__inner-2 a.btn-remove-coverimg');"
                        "if(rm){rm.click();return true}return false})()",
                    )
                )
                if removed:
                    time.sleep(0.5)
            need_cov = bool(
                self.bp.js_json(
                    self.tab,
                    "(()=>{const u=document.querySelector('.modal__inner-2 .upload-img-box');"
                    "return JSON.stringify(!!u&&u.getBoundingClientRect().width>20&&/从本地上传/.test(u.innerText||''))})()",
                )
            )
            if need_cov:
                cov_16x9 = crop_cover_16x9(cover_path, cover_path.parent / ".cover-csdn-16x9.png")
                try:
                    self.bp.call(
                        "page_upload",
                        tabId=self.tab,
                        selector='.modal__inner-2 input.el-upload__input, .cover-upload input[type="file"]',
                        paths=[cov_16x9],
                    )
                    self.bp.wait_js(
                        self.tab,
                        "(()=>JSON.stringify([...document.querySelectorAll('a,button,div,span')]"
                        ".some(e=>e.children.length===0&&e.getBoundingClientRect().width>20&&(e.innerText||'').trim()==='确认上传')))()",
                        timeout=12,
                        interval=0.3,
                        desc="CSDN 封面裁剪确认框",
                    )
                    self.bp.js_json(
                        self.tab,
                        "(()=>{const b=[...document.querySelectorAll('a,button,div,span')]"
                        ".filter(e=>e.children.length===0&&e.getBoundingClientRect().width>20&&(e.innerText||'').trim()==='确认上传').pop();"
                        "if(b)b.click();return !!b})()",
                    )
                    time.sleep(2.0)
                except BPError:
                    pass

        # 5) 原创单选（label.lab-switch）
        target_type = "原创" if original else "转载"
        self.bp.js_json(
            self.tab,
            "(()=>{const lb=[...document.querySelectorAll('.modal__inner-2 label.lab-switch,.modal__inner-2 label,.el-radio')]"
            ".find(e=>e.getBoundingClientRect().width>0&&(e.innerText||'').trim()===%s);"
            "if(lb){lb.click();return true}return false})()" % json.dumps(target_type, ensure_ascii=False),
        )


def check_status(bp: BrowserPilot, cfg: AccountConfig) -> dict[str, Any]:
    env_spec = cfg.bp_env_for("csdn")
    expected = cfg.get("CSDN_ACCOUNT")
    out: dict[str, Any] = {"account_id": cfg.account_id, "env": env_spec, "expected_account": expected}
    try:
        env_info = bp.resolve_env(env_spec, ensure_open=False)
        out["env_id"] = env_info["id"]
        out["window_open"] = bool(env_info.get("windowOpen"))
        if not env_info.get("windowOpen"):
            out.update({"logged_in": False, "ok": False, "note": "BrowserPilot 窗口未打开"})
            return out

        pre_existing = bp.find_tab(env_info["id"], "csdn.net")
        cb = CSDNBrowser(bp, cfg, env_spec=env_spec)
        try:
            url = cb.current_url()
            logged = cb.is_logged_in()
            actual = cb.current_username() if logged else ""
            categories = cb.list_categories() if logged else []
            mismatch = bool(expected and actual and expected.lower() != actual.lower())
            out.update({"logged_in": logged, "account": actual, "url": url, "categories": categories})
            if mismatch:
                out["account_mismatch"] = f"当前登录 CSDN「{actual}」与 {cfg.account_id}.env 中 CSDN_ACCOUNT「{expected}」不一致"
            out["ok"] = logged and not mismatch
        finally:
            if not pre_existing and not out.get("logged_in"):
                try:
                    bp.call("tab_close", tabId=cb.tab)
                except BPError:
                    pass
    except Exception as e:  # noqa: BLE001
        out.update({"logged_in": False, "ok": False, "error": str(e)})
    return out


def sync_draft(bp: BrowserPilot, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], body: str) -> dict[str, Any]:
    steps: list[str] = []
    title = meta["title"].strip()
    category = str(meta["csdn_category"]).strip()
    tags = [str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()]
    digest = str(meta.get("digest") or "").strip()
    cover_rel = str(meta.get("cover") or "").strip()
    cover_path = ((article_dir / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)) if cover_rel else None

    prev_state = ((meta.get("platforms") or {}).get("csdn") or {})
    article_id = str(prev_state.get("draft_id") or "")
    import hashlib
    cur_cover_hash = (
        hashlib.sha256(cover_path.read_bytes()).hexdigest()[:16]
        if (cover_path and cover_path.is_file())
        else ""
    )
    replace_cover = bool(cur_cover_hash and cur_cover_hash != str(prev_state.get("cover_hash") or ""))

    cb = CSDNBrowser(bp, cfg)
    cb.open_editor(article_id=article_id)
    cb.verify_account_match()
    steps.append(f"editor:{'reopen:' + article_id if article_id else 'new'}")

    # 1. 上传当前平台实际用到的本地配图到 CSDN 图床（跳过其他平台专属块中的图片）
    local_imgs = extract_local_images(strip_foreign_blocks(body, "csdn"), article_dir)
    img_map: dict[str, str] = {}
    for raw_src, p in local_imgs.items():
        img_map[raw_src] = cb.upload_inline_image(p)
    if img_map:
        steps.append(f"images:{len(img_map)}")

    # 2. 生成并落盘 CSDN 原生 GFM Markdown
    adapted = adapt_for_csdn(body, image_map=img_map)
    render_dir = article_dir / "render"
    render_dir.mkdir(parents=True, exist_ok=True)
    md_out = render_dir / "csdn.md"
    md_out.write_text(adapted["markdown"], encoding="utf-8")

    # 3. 注入标题与 Markdown 并保存草稿获取 articleId
    cb.set_title_and_markdown(title=title, markdown=adapted["markdown"])
    steps.append("markdown_injected")
    saved_id = cb.save_quick_draft()
    if saved_id:
        article_id = saved_id

    # 4. 打开设置抽屉填入标签、必填分类专栏、摘要与封面，然后点「保存为草稿」
    cb.fill_publish_modal(
        tags=tags,
        category=category,
        digest=digest,
        cover_path=cover_path,
        original=bool(meta.get("original", True)),
        replace_cover=replace_cover,
    )
    steps.append(f"category:{category}")

    preview_dir = article_dir / ".preview"
    shot_path = bp.screenshot(cb.tab, preview_dir / "csdn.png")

    if not cb.bp.click_js(cb.tab, "e=>(e.innerText||'').trim()==='保存为草稿'"):
        cb._dismiss_popups()
        cb.save_quick_draft()
    time.sleep(1.2)
    article_id = cb._extract_article_id() or article_id
    steps.append("draft_saved")
    bp.unlock_env(cb.env_id)

    edit_url = f"{MD_EDITOR_URL}?articleId={article_id}" if article_id else MD_EDITOR_URL
    return {
        "ok": True,
        "platform": "csdn",
        "draft_id": article_id,
        "edit_url": edit_url,
        "category": category,
        "cover_hash": cur_cover_hash,
        "markdown_path": str(md_out),
        "screenshot": shot_path,
        "steps": steps,
    }


def publish_draft(bp: BrowserPilot, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], expect_title: str, body: str = "") -> dict[str, Any]:
    prev = ((meta.get("platforms") or {}).get("csdn") or {})
    article_id = str(prev.get("draft_id") or "")
    if not article_id:
        # 没有草稿就直接建一份，别让用户在 sync 和 publish 之间来回跑
        synced = sync_draft(bp, cfg, article_dir, meta, body)
        article_id = str(synced.get("draft_id") or "")
        if not article_id:
            raise CSDNError("自动建稿失败：没有拿到 CSDN articleId")

    cb = CSDNBrowser(bp, cfg)
    cb.open_editor(article_id=article_id)
    cb.verify_account_match()
    got_title = (
        cb.bp.js_json(
            cb.tab,
            "(()=>JSON.stringify(document.querySelector('input.article-bar__title,input[placeholder*=\"文章标题\"]')?.value||''))()",
        )
        or ""
    ).strip()
    if got_title != expect_title[:100].strip():
        # 常见场景：改完标题先跑了 publish、没重跑 sync。这里自愈一次：
        # 把编辑器标题改过来并保存草稿，再复核，避免用户在两工具间来回跑。
        cb.set_title(expect_title[:100].strip())
        cb.save_quick_draft()
        got_title = (
            cb.bp.js_json(
                cb.tab,
                "(()=>JSON.stringify(document.querySelector('input.article-bar__title,input[placeholder*=\"文章标题\"]')?.value||''))()",
            )
            or ""
        ).strip()
        if got_title != expect_title[:100].strip():
            raise CSDNError(f"CSDN 标题不匹配，拒绝发布：当前《{got_title}》≠ 期望《{expect_title}》")

    cover_rel = str(meta.get("cover") or "").strip()
    cover_path = ((article_dir / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)) if cover_rel else None
    cb.fill_publish_modal(
        tags=[str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()],
        category=str(meta["csdn_category"]).strip(),
        digest=str(meta.get("digest") or "").strip(),
        cover_path=cover_path,
        original=bool(meta.get("original", True)),
    )

    acct_before = cfg.get("CSDN_ACCOUNT") or cb.current_username()

    # 点击弹窗底部确认「发布文章」红色主按钮（button.btn-b-red）
    if not cb.bp.click_js(
        cb.tab,
        "e=>e.matches&&e.matches('.modal__inner-2 button.btn-b-red')&&(e.innerText||'').trim()==='发布文章'",
    ):
        if not cb.bp.click_js(cb.tab, "e=>(e.innerText||'').trim()==='发布文章'", last=True):
            raise CSDNError("未能点击 CSDN 弹窗内的最终「发布文章」确认按钮")

    outcome = cb.bp.wait_js(
        cb.tab,
        "(()=>{const txt=location.href+' '+(document.body.innerText||'');"
        "if(/安全验证|拖动下方滑块|短信验证|访问过于频繁/.test(txt))return JSON.stringify({state:'captcha'});"
        "if(/article\\/details\\/\\d+|mp\\.csdn\\.net.*success|发布成功/.test(txt)){"
        "const a=[...document.querySelectorAll('a[href*=\"article/details/\"]')].map(x=>x.href).find(Boolean)||'';"
        "return JSON.stringify({state:'ok',link:a});}"
        "return JSON.stringify(null)})()",
        timeout=30,
        interval=0.8,
        desc="CSDN 发布完成",
    )
    if isinstance(outcome, dict) and outcome.get("state") == "captcha":
        cb.bp.front_for_handoff(cb.env_id, cb.tab)
        return {
            "ok": False,
            "platform": "csdn",
            "handoff_required": True,
            "article_id": article_id,
            "reason": "CSDN 发布触发安全验证，已在浏览器唤起窗口，请手动完成验证后重试",
        }

    raw_link = (outcome.get("link") or "").strip() if isinstance(outcome, dict) else ""
    acct = acct_before or cb.current_username()
    # 发布完成页常常挂着「推荐阅读」等其它文章链接，不能见到第一个就当自己的。
    # 只接受包含当前 article_id 的链接，否则按 article_id 自己拼。
    direct_link = raw_link if (raw_link and article_id and article_id in raw_link) else ""
    post_url = direct_link or (f"https://blog.csdn.net/{acct}/article/details/{article_id}" if acct else cb.current_url())
    bp.unlock_env(cb.env_id)
    return {"ok": True, "platform": "csdn", "state": "published", "article_id": article_id, "url": post_url}
