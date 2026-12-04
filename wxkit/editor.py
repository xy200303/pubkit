"""公众号后台（mp.weixin.qq.com）编辑器自动化。

核心事实：后台正文编辑器是 ProseMirror，粘贴 text/html 时会保留内联样式，
所以「把渲染好的 HTML 放进系统剪贴板 + 真实 Ctrl+V」就能得到完整排版，
不需要任何开放平台接口权限（个人订阅号也能用）。
"""
from __future__ import annotations

import base64
import io
import json
import tempfile
import time
from pathlib import Path

from .bp import BPError, BrowserPilot

EDITOR_URL = (
    "https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit"
    "&type=10&isMul=1&lang=zh_CN&token={token}"
)
HOME_URL = "https://mp.weixin.qq.com/"

TITLE_X = "(//div[contains(@class,'ProseMirror')])[1]"
BODY_X = "(//div[contains(@class,'ProseMirror')])[2]"
BODY_N = "document.querySelectorAll('.ProseMirror')[1]"
ROOT_DIR = Path(__file__).resolve().parent.parent


class EditorError(RuntimeError):
    pass


def _now() -> str:
    return time.strftime("%H:%M:%S")


class WeChatEditor:
    def __init__(self, bp: BrowserPilot, tab: str | None = None, display: str = ":1.0"):
        self.bp = bp
        self.tab = tab or self.find_tab()
        self.display = display

    # ---------- 环境 ----------
    def find_tab(self) -> str:
        tabs = self.bp.call("tab_list").get("tabs", [])
        mp = [t for t in tabs if "mp.weixin.qq.com" in (t.get("url") or "")]
        if not mp:
            raise EditorError("没有打开公众号后台的标签，请先登录 mp.weixin.qq.com")
        edit = [t for t in mp if "appmsg_edit" in t["url"]]
        return (edit or mp)[0]["id"]

    def current_url(self) -> str:
        tabs = self.bp.call("tab_list").get("tabs", [])
        for t in tabs:
            if t["id"] == self.tab:
                return t.get("url") or ""
        raise EditorError("标签已关闭")

    def token(self) -> str:
        url = self.current_url()
        if "token=" not in url:
            self.bp.call("page_navigate", tabId=self.tab, url=HOME_URL)
            time.sleep(2)
            url = self.current_url()
        if "token=" not in url:
            raise EditorError("未登录或 token 丢失，请在浏览器里扫码登录公众号后台")
        return url.split("token=")[1].split("&")[0]

    # ---------- 打开编辑器 ----------
    def open_new(self) -> None:
        url = EDITOR_URL.format(token=self.token())
        self.bp.call("page_navigate", tabId=self.tab, url=url)
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(document.querySelectorAll('.ProseMirror').length>=2))()",
            timeout=30,
            desc="编辑器加载",
        )
        self._close_dialogs()
        self.clear_body()
        self.clear_title()

    def _close_dialogs(self) -> None:
        n = self.bp.js_json(
            self.tab,
            "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".filter(e=>e.getBoundingClientRect().width>0);"
            "ds.forEach(d=>{const x=d.querySelector('.weui-desktop-dialog__close,[class*=close]');"
            "if(x)x.click()});"
            "return JSON.stringify(ds.length)})()",
        )
        if n:
            try:
                self.bp.call("page_key", tabId=self.tab, shortcut="escape")
            except BPError:
                pass
            time.sleep(0.3)

    # ---------- 清空 ----------
    def _clear_pm(self, index: int) -> None:
        self.bp.js_json(
            self.tab,
            "(()=>{const pm=document.querySelectorAll('.ProseMirror')[%d];if(!pm)return JSON.stringify(false);"
            "pm.focus();const r=document.createRange();r.selectNodeContents(pm);"
            "const s=getSelection();s.removeAllRanges();s.addRange(r);document.execCommand('delete');"
            "return JSON.stringify(true)})()" % index,
        )

    def clear_body(self) -> None:
        self._clear_pm(1)

    def clear_title(self) -> None:
        self._clear_pm(0)

    # ---------- 元信息 ----------
    def set_meta(self, title: str, author: str = "", digest: str = "") -> None:
        self.clear_title()
        self.bp.call("page_click", tabId=self.tab, xpath=TITLE_X)
        self.bp.call("page_type", tabId=self.tab, xpath=TITLE_X, text=title, entry="paste")
        got = self.bp.js_json(self.tab, "(()=>JSON.stringify(document.querySelector('#title')?.value||''))()")
        if got != title:
            raise EditorError(f"标题写入失败：{got!r}")

        if author:
            self.bp.call("page_click", tabId=self.tab, selector="#author")
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+a")
            self.bp.call("page_type", tabId=self.tab, selector="#author", text=author, entry="paste")

        if digest:
            self.bp.call("page_click", tabId=self.tab, selector="#js_description")
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+a")
            self.bp.call(
                "page_type", tabId=self.tab, selector="#js_description", text=digest, entry="paste"
            )

    # ---------- 原创声明 ----------
    def original_row_text(self) -> str:
        return self.bp.js_json(
            self.tab,
            "(()=>{const t=[...document.querySelectorAll('.setting-group__title')]"
            ".find(e=>(e.innerText||'').trim()==='原创');if(!t)return JSON.stringify('');"
            "const g=t.closest('.setting-group,.appmsg-editor__setting-group')||t.parentElement.parentElement;"
            "return JSON.stringify((g.innerText||'').replace(/\\s+/g,' ').trim())})()",
        ) or ""

    def declare_original(self, author: str = "") -> str:
        """声明文字原创。已声明则跳过，返回状态字符串。"""
        row = self.original_row_text()
        if "文字原创" in row or "已声明" in row:
            return "already"

        self.bp.js_json(
            self.tab,
            "(()=>{const e=document.querySelector('.js_original_apply');if(!e)return JSON.stringify(false);"
            "e.scrollIntoView({block:'center'});e.click();return JSON.stringify(true)})()",
        )
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify([...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".some(e=>e.getBoundingClientRect().width>0)))()",
            timeout=15,
            desc="原创声明弹窗",
        )
        time.sleep(0.6)

        # 1) 选「文字原创」
        self.bp.js_json(
            self.tab,
            "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".filter(e=>e.getBoundingClientRect().width>0);"
            "const d=ds[ds.length-1];if(!d)return JSON.stringify(false);"
            "const radios=[...d.querySelectorAll('input[type=radio]')];"
            "const first=radios[0];if(first&&!first.checked)first.click();"
            "return JSON.stringify({radios:radios.length,checked:first?first.checked:null})})()",
        )
        # 2) 勾协议（找 label 含「同意」且未勾选的 checkbox）
        self.bp.js_json(
            self.tab,
            "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".filter(e=>e.getBoundingClientRect().width>0);"
            "const d=ds[ds.length-1];if(!d)return JSON.stringify(false);"
            "const cbs=[...d.querySelectorAll('input[type=checkbox]')];"
            "const agree=cbs.find(c=>{const p=c.closest('label,div');"
            "return !c.checked&&p&&(p.innerText||'').includes('同意')});"
            "if(agree){agree.click()}return JSON.stringify({checked:agree?agree.checked:null})})()",
        )
        # 3) 若给了作者就填
        if author:
            self.bp.js_json(
                self.tab,
                "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
                ".filter(e=>e.getBoundingClientRect().width>0);const d=ds[ds.length-1];"
                "const inp=d&&d.querySelector('input.js_author');if(inp&&!inp.value)inp.value=%s;"
                "return JSON.stringify(!!inp)})()" % json.dumps(author, ensure_ascii=False),
            )
        # 4) 确定
        done = self.bp.click_js(
            self.tab,
            "e=>['确定','确认'].includes((e.innerText||'').trim())&&String(e.className).includes('primary')",
        )
        if not done:
            self.bp.click_text(self.tab, "确定")
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(![...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".some(e=>e.getBoundingClientRect().width>0)))()",
            timeout=20,
            desc="原创弹窗关闭",
        )
        self.bp.wait_js(
            self.tab,
            "(()=>{const t=[...document.querySelectorAll('.setting-group__title')]"
            ".find(e=>(e.innerText||'').trim()==='原创');if(!t)return JSON.stringify(false);"
            "const g=t.closest('.setting-group,.appmsg-editor__setting-group')||t.parentElement.parentElement;"
            "return JSON.stringify((g.innerText||'').includes('文字原创'))})()",
            timeout=15,
            desc="原创声明生效",
        )
        return "declared"

    # ---------- 正文 ----------
    def _dismiss_structure_warning(self) -> bool:
        """关掉微信的「内容结构检测」提示（点继续插入），返回是否点了。"""
        hit = self.bp.js_json(
            self.tab,
            "(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".filter(e=>e.getBoundingClientRect().width>0);"
            "let n=0;"
            "ds.forEach(d=>{const txt=(d.innerText||'');"
            "if(/结构检测|结构问题|存在风险/.test(txt)){"
            "const bs=[...d.querySelectorAll('a,button')];"
            "const b=bs.find(x=>/继续插入|继续发表|继续/.test((x.innerText||'').trim()));"
            "if(b){b.scrollIntoView({block:'center'});b.click();n++}}});"
            "return JSON.stringify(n)})()",
        )
        if hit:
            time.sleep(0.8)
        return bool(hit)

    def paste_body(self, html_path: str) -> dict:
        self._dismiss_structure_warning()
        html = Path(html_path).read_text(encoding="utf-8")
        if len(html) < 50:
            raise EditorError("HTML 为空")
        # 期望字数：按 HTML 去标签后的文本量算，避免固定阈值误判短稿
        import re as _re

        plain = _re.sub(r"<[^>]+>", "", html)
        plain = _re.sub(r"\s+", "", plain)
        min_chars = max(6, int(len(plain) * 0.5))

        for attempt in range(3):
            self.clear_body()
            self.bp.set_clipboard_html(html_path, display=self.display)
            try:
                self.bp.call("page_click", tabId=self.tab, xpath=BODY_X)
            except BPError:
                self._close_dialogs()
                self.bp.call("page_click", tabId=self.tab, xpath=BODY_X)
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+v")
            time.sleep(0.6)
            for _ in range(3):
                if not self._dismiss_structure_warning():
                    break
            try:
                js = (
                    "(()=>{const pm=" + BODY_N + ";if(!pm)return JSON.stringify(null);"
                    "const t=pm.innerText||'';const m=pm.querySelector('h1,h2,blockquote,pre');"
                    "const styled=[...pm.querySelectorAll('[style]')].length;"
                    f"if(t.trim().length<{min_chars}||!m||styled<2)return JSON.stringify(null);"
                    "return JSON.stringify({chars:t.trim().length,styled,head:t.trim().slice(0,30)})})()"
                )
                return self.bp.wait_js(self.tab, js, timeout=15, desc="正文粘贴结果")
            except BPError:
                time.sleep(1 + attempt)
        raise EditorError("正文粘贴失败（重试 3 次）")

    # ---------- 正文图片：上传到官方图床后替换成直链 ----------
    def upload_image_file(self, path: str) -> str:
        """用编辑器自带的官方上传器传一张图，返回 mmbiz 直链（随后撤销插入）。"""
        before = self.bp.js_json(
            self.tab,
            "(()=>JSON.stringify([...document.querySelectorAll('.ProseMirror img')].map(i=>i.src)))()",
        ) or []
        self.bp.call("page_upload", tabId=self.tab, selector="input[type=file]", paths=[str(Path(path).resolve())])
        url = self.bp.wait_js(
            self.tab,
            "(()=>{const s=[...document.querySelectorAll('.ProseMirror img')].map(i=>i.src);"
            "const b=%s;const n=s.find(x=>x&&!b.includes(x)&&/^https:\\/\\/mmbiz\\./.test(x));"
            "return n?JSON.stringify(n):JSON.stringify(null)})()" % json.dumps(before),
            timeout=25,
            interval=1.0,
            desc=f"上传图片 {Path(path).name}",
        )
        try:
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+z")
        except BPError:
            pass
        return url

    def embed_images(self, markdown: str) -> tuple[str, int]:
        """把 md 里的本地图片路径换成公众号直链。"""
        import re as _re

        pattern = _re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
        cache: dict[str, str] = {}
        count = 0
        for m in pattern.finditer(markdown):
            src = m.group(2)
            if src.startswith(("http://", "https://", "data:")):
                continue
            p = Path(src)
            if not p.is_absolute():
                p = ROOT_DIR / src
            if not p.exists():
                continue
            key = str(p.resolve())
            if key not in cache:
                cache[key] = self.upload_image_file(key)
                count += 1
        out = markdown
        for key, url in cache.items():
            out = out.replace(f"]({key})", f"]({url})")
            try:
                out = out.replace(f"]({Path(key).relative_to(ROOT_DIR)})", f"]({url})")
            except ValueError:
                pass
            out = out.replace(f"]({str(Path(key))})", f"]({url})")
        return out, count

    # ---------- 封面 ----------
    def has_cover(self) -> bool:
        return bool(
            self.bp.js_json(
                self.tab,
                "(()=>{const c=document.querySelector('.setting-group__cover_primary');"
                "return JSON.stringify(!!c&&!!c.querySelector('img'))})()",
            )
        )

    def set_cover(self, png_path: str, replace: bool = False) -> str:
        """设置封面。已有封面时默认保留；replace=True 才覆盖。"""
        p = Path(png_path)
        if not p.exists():
            raise EditorError(f"封面不存在：{png_path}")
        self._close_dialogs()

        if self.has_cover() and not replace:
            return "kept"
        if self.has_cover() and replace:
            # 悬停出现删除按钮，删掉旧封面回到空态
            self.bp.js_json(
                self.tab,
                "(()=>{const c=document.querySelector('.setting-group__cover_primary');"
                "if(!c)return JSON.stringify(false);c.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));"
                "const del=c.querySelector('[class*=del],[class*=delete]');if(del){del.click();return JSON.stringify(true)}"
                "return JSON.stringify(false)})()",
            )
            time.sleep(1.2)

        self.bp.js_json(
            self.tab,
            "(()=>{const e=document.querySelector('.js_cover_btn_area,.setting-group__cover_primary');"
            "if(e)e.scrollIntoView({block:'center'});return JSON.stringify(!!e)})()",
        )
        clicked = False
        try:
            self.bp.call(
                "page_click", tabId=self.tab, text="拖拽或选择封面", textMatch="contains"
            )
            clicked = True
        except BPError:
            clicked = bool(
                self.bp.js_json(
                    self.tab,
                    "(()=>{const els=[...document.querySelectorAll('div,span,a')]"
                    ".filter(e=>{const r=e.getBoundingClientRect();"
                    "return r.width>0&&r.height>0&&(e.innerText||'').trim()==='拖拽或选择封面'});"
                    "if(!els.length)return JSON.stringify(false);"
                    "els[els.length-1].click();return JSON.stringify(true)})()",
                )
            )
        if not clicked:
            raise EditorError("找不到封面选择入口")
        # 点击封面入口后可能是下拉菜单，也可能直接弹出「选择图片」对话框
        self.bp.wait_js(
            self.tab,
            "(()=>{const vis=t=>[...document.querySelectorAll('a,button,span,div')].some("
            "e=>{const r=e.getBoundingClientRect();return r.width>0&&(e.innerText||'').trim()===t});"
            "return JSON.stringify(vis('从图片库选择')||"
            "!!document.querySelector('input[type=\"file\"][accept*=\"bmp\"]'))})()",
            timeout=12,
            desc="封面入口弹出",
        )
        has_menu = self.bp.js_json(
            self.tab,
            "(()=>{const v=[...document.querySelectorAll('a,button,span,div')].some("
            "e=>{const r=e.getBoundingClientRect();return r.width>0&&(e.innerText||'').trim()==='从图片库选择'});"
            "return JSON.stringify(v)})()",
        )
        if has_menu:
            ok = self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='从图片库选择'")
            if not ok:
                self.bp.click_text(self.tab, "从图片库选择")

        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(!!document.querySelector('input[type=\"file\"][accept*=\"bmp\"]')))()",
            timeout=20,
            desc="图片库弹窗",
        )
        self.bp.call(
            "page_upload",
            tabId=self.tab,
            xpath="(//input[@type='file'][contains(@accept,'bmp')])[1]",
            paths=[str(p.resolve())],
        )
        self.bp.wait_js(
            self.tab,
            "(()=>{const b=[...document.querySelectorAll('a,button')].find(e=>"
            "(e.innerText||'').trim()==='下一步');"
            "return JSON.stringify(!!b&&!b.className.includes('disabled'))})()",
            timeout=90,
            interval=1.0,
            desc="封面图上传完成",
        )
        self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='下一步'")
        # 进入「编辑封面」；个别情况下会直接跳过裁剪步骤
        self.bp.wait_js(
            self.tab,
            "(()=>{const has=t=>[...document.querySelectorAll('a,button,h3,div,span')].some("
            "e=>{const r=e.getBoundingClientRect();return r.width>0&&(e.innerText||'').trim()===t});"
            "return JSON.stringify(has('编辑封面')||has('确认'))})()",
            timeout=25,
            desc="编辑封面弹窗",
        )
        self.bp.wait_js(
            self.tab,
            "(()=>{const ok=[...document.querySelectorAll('a,button')].some(e=>{"
            "const r=e.getBoundingClientRect();const t=(e.innerText||'').trim();"
            "return r.width>0&&(t==='确认'||t==='完成')&&String(e.className).includes('primary')});"
            "return JSON.stringify(ok)})()",
            timeout=20,
            desc="封面确认按钮出现",
        )
        ok = self.bp.click_js(
            self.tab,
            "e=>['确认','完成'].includes((e.innerText||'').trim())&&String(e.className).includes('primary')",
        )
        if not ok:
            raise EditorError("封面确认按钮点击失败")
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(![...document.querySelectorAll('.weui-desktop-dialog__wrp')]"
            ".some(e=>e.getBoundingClientRect().width>0)))()",
            timeout=30,
            desc="封面弹窗关闭",
        )
        return "updated"

    # ---------- 草稿箱（就地修改用）----------
    def list_drafts(self, count: int = 20) -> list[dict]:
        """通过后台同源接口取草稿列表（type=77），带 appmsgid。"""
        token = self.token()
        src = (
            "(()=>{const x=new XMLHttpRequest();"
            "x.open('GET','/cgi-bin/appmsg?token=%s&lang=zh_CN&f=json&ajax=1&random='+Math.random()"
            "+'&action=list_ex&begin=0&count=%d&type=77&query_type=0',false);"
            "x.send();const j=JSON.parse(x.responseText);"
            "return JSON.stringify((j.app_msg_list||[]).map(a=>({id:a.appmsgid,title:a.title||'',"
            "update:a.update_time||0})))})()" % (token, count)
        )
        data = self.bp.js_json(self.tab, src) or []
        return data if isinstance(data, list) else []

    def find_draft(self, title: str) -> dict:
        drafts = self.list_drafts()
        hit = [d for d in drafts if (d.get("title") or "").strip() == title.strip()]
        if not hit:
            raise EditorError(f"草稿箱里没有《{title}》")
        return sorted(hit, key=lambda d: d.get("update", 0), reverse=True)[0]

    def delete_drafts(self, ids: list[int]) -> list[dict]:
        """批量删除草稿（后台 ajax-del 接口）。"""
        results = []
        for appmsgid in ids:
            src = (
                "(()=>{const x=new XMLHttpRequest();"
                "x.open('POST','/cgi-bin/operate_appmsg?t=ajax-del&sub=del&type=77&lang=zh_CN&token=%s',false);"
                "x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');"
                "x.send('appmsgid=%d');"
                "try{const j=JSON.parse(x.responseText);"
                "return JSON.stringify({id:%d,ret:(j.base_resp||{}).ret})}"
                "catch(e){return JSON.stringify({id:%d,ret:-1,raw:x.responseText.slice(0,80)})}})()"
                % (self.token(), appmsgid, appmsgid, appmsgid)
            )
            results.append(self.bp.js_json(self.tab, src) or {"id": appmsgid, "ret": -1})
        return results

    def open_draft_id(self, appmsgid: int) -> str:
        token = self.token()
        url = (
            "https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit"
            f"&type=10&appmsgid={appmsgid}&token={token}&lang=zh_CN&isMul=1"
        )
        self.bp.call("page_navigate", tabId=self.tab, url=url)
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(document.querySelectorAll('.ProseMirror').length>=2))()",
            timeout=30,
            desc="草稿打开",
        )
        self._close_dialogs()
        return self.current_title()

    def open_draft(self, title: str) -> None:
        d = self.find_draft(title)
        got = self.open_draft_id(d["id"])
        if got.strip() != title.strip():
            raise EditorError(f"打开的草稿标题不符：{got!r}")

    # ---------- 保存 ----------
    def save_draft(self, timeout: float = 60) -> None:
        try:
            self.bp.click_text(self.tab, "保存为草稿")
        except BPError:
            # 有弹层挡着，先关掉再点一次
            self._close_dialogs()
            time.sleep(0.5)
            self.bp.click_text(self.tab, "保存为草稿")
        self.bp.wait_js(
            self.tab,
            "(()=>{const t=document.body.innerText;"
            "return JSON.stringify(t.includes('已保存')||t.includes('保存成功'))})()",
            timeout=timeout,
            interval=0.8,
            desc="草稿保存完成",
        )


    # ---------- 二维码 ----------
    def capture_qr(self, kind: str = "auto", timeout: float = 20) -> Path:
        """把页面上的二维码存成 PNG，返回路径。

        kind="preview"：点「预览」，取弹窗里的预览二维码（base64 图）
        kind="verify" ：取发表流程里的微信验证二维码（safeqrcode 元素截图）
        kind="auto"   ：先试 verify，没有再试 preview
        """
        out = Path(tempfile.gettempdir()) / f"wx-qr-{kind}.png"

        def grab_verify() -> bool:
            found = self.bp.js_json(
                self.tab,
                "(()=>{const i=[...document.querySelectorAll('img')]"
                ".find(e=>e.src.includes('safeqrcode')&&e.getBoundingClientRect().width>80);"
                "return JSON.stringify(!!i)})()",
            )
            if not found:
                return False
            shot = self.bp.call(
                "page_screenshot", tabId=self.tab,
                xpath="(//img[contains(@src,'safeqrcode')])[1]", grid=False,
            )
            src = shot.get("path") if isinstance(shot, dict) else None
            if not src:
                return False
            out.write_bytes(Path(src).read_bytes())
            return True

        def grab_preview() -> bool:
            self._close_dialogs()
            self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='预览'")
            js = ("(()=>{const i=[...document.querySelectorAll('img')]"
                  ".find(e=>e.src.startsWith('data:image/png')&&(e.naturalWidth>100||e.width>80));"
                  "return i?JSON.stringify(i.src):JSON.stringify(null)})()")
            try:
                data = self.bp.wait_js(self.tab, js, timeout=timeout, desc="预览二维码")
            except Exception:  # noqa: BLE001
                return False
            if not data:
                return False
            out.write_bytes(base64.b64decode(data.split(",", 1)[1]))
            self._close_dialogs()
            return True

        order = {"verify": [grab_verify], "preview": [grab_preview],
                 "auto": [grab_verify, grab_preview]}.get(kind)
        if order is None:
            raise EditorError(f"未知的二维码类型：{kind}")
        for fn in order:
            if fn():
                return out
        raise EditorError(f"没取到 {kind} 二维码")

    # ---------- 预览链接 ----------
    def preview_url(self, timeout: float = 30) -> str:
        qr_js = (
            "(()=>{const i=[...document.querySelectorAll('img')]"
            ".find(e=>e.src.startsWith('data:image/png')&&(e.naturalWidth>100||e.width>80));"
            "return i?JSON.stringify(i.src):JSON.stringify(null)})()"
        )
        last_err = None
        for attempt in range(3):
            self._close_dialogs()
            self.bp.click_js(self.tab, "e=>(e.innerText||'').trim()==='预览'")
            try:
                src = self.bp.wait_js(self.tab, qr_js, timeout=timeout / 2, desc="预览二维码")
                url = self.decode_qr(src)
                self._close_dialogs()
                return url
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(1.5 + attempt)
        # 草稿已保存，预览失败不应让整次调用失败
        return ""

    @staticmethod
    def decode_qr(data_url: str) -> str:
        from PIL import Image
        from pyzbar.pyzbar import decode

        raw = base64.b64decode(data_url.split(",", 1)[1])
        res = decode(Image.open(io.BytesIO(raw)))
        if not res:
            raise EditorError("预览二维码解析失败")
        return res[0].data.decode("utf-8", "replace")

    # ---------- 按标题打开草稿（审批流：隔天也能找回）----------
    def open_draft(self, title: str) -> None:
        token = self.token()
        self.bp.call(
            "page_navigate",
            tabId=self.tab,
            url=f"https://mp.weixin.qq.com/cgi-bin/home?t=home/index&lang=zh_CN&token={token}",
        )
        try:
            self.bp.wait_text(self.tab, title, timeout=20)
        except BPError as e:
            raise EditorError(f"首页近期草稿里找不到《{title}》（可能已被清理或超过 4 条）") from e
        clicked = self.bp.click_js(
            self.tab, "e=>(e.innerText||'').trim()===%s" % json.dumps(title, ensure_ascii=False)
        )
        if not clicked:
            raise EditorError(f"草稿卡片点击失败：《{title}》")
        # 首页卡片通常在新标签打开，切换过去
        deadline = time.time() + 20
        while time.time() < deadline:
            tabs = self.bp.call("tab_list").get("tabs", [])
            cand = [t for t in tabs if "appmsg_edit" in (t.get("url") or "") and t["id"] != self.tab]
            if cand:
                self.tab = cand[-1]["id"]
                break
            time.sleep(0.5)
        self.bp.wait_js(
            self.tab,
            "(()=>{const t=document.querySelector('#title');"
            "return JSON.stringify(!!t&&t.value.trim().length>0)})()",
            timeout=30,
            desc="草稿打开",
        )
        got = self.bp.js_json(self.tab, "(()=>JSON.stringify(document.querySelector('#title').value.trim()))()")
        if got != title.strip():
            raise EditorError(f"打开的草稿标题不符：{got!r}")

    # ---------- 发表（不可逆，需显式调用）----------
    def current_title(self) -> str:
        return (self.bp.js_json(self.tab, "(()=>JSON.stringify(document.querySelector('#title')?.value||''))()") or "").strip()

    def publish(self, expect_title: str, timeout: float = 40) -> str:
        """发表当前草稿。必须先校验标题，防止把别的草稿发出去。"""
        got = self.current_title()
        if not got:
            raise EditorError("当前标签不是编辑中的草稿，无法发表")
        if got != expect_title.strip():
            raise EditorError(f"标题不符，拒绝发表：当前《{got}》≠ 期望《{expect_title}》")
        self.bp.click_js(self.tab, "e=>e.className&&e.className.includes('mass_send')")
        time.sleep(1.5)
        btn = self.bp.click_js(
            self.tab,
            "e=>['确定','确认','发表'].includes((e.innerText||'').trim())&&"
            "e.className.includes('primary')&&e.getBoundingClientRect().width>0",
        )
        state = "已点击确认" if btn else "未发现二次确认弹窗"
        self.bp.wait_js(
            self.tab,
            "(()=>{const t=document.body.innerText;"
            "return JSON.stringify(t.includes('发表成功')||t.includes('已发表')||t.includes('发送成功'))})()",
            timeout=timeout,
            interval=1.0,
            desc="发表结果",
        )
        return state
