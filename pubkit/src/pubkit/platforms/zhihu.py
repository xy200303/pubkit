"""知乎专栏驱动（https://zhuanlan.zhihu.com/write）。

针对知乎无独立 Markdown 编辑器的真实限制，采用内置 md2zhihu 管线：
  1. 本地图逐张上传至知乎 picx.zhimg.com 图床（按哈希缓存）；
  2. LaTeX 公式转为知乎原生 <img eeimg="1" src="https://www.zhihu.com/equation?tex=..." data-formula="...">；
  3. 管道表格转为标准 HTML <table>，标题归一为知乎支持的 h2/h3，代码块保留语言高亮；
  4. 注入写文章编辑区，上传 16:9 题图，搜索绑定 1~3 个话题，并强制勾选收录进 meta.json 指定的 zhihu_column 专栏。
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

from ..adapt import adapt_for_zhihu, extract_local_images, strip_foreign_blocks
from ..bp import BPError, BrowserPilot
from ..cache import get_cached_image, set_cached_image
from ..env import AccountConfig
from ..image import crop_cover_16x9

WRITE_URL = "https://zhuanlan.zhihu.com/write"


class ZhihuError(RuntimeError):
    pass


class ZhihuBrowser:
    def __init__(self, bp: BrowserPilot, cfg: AccountConfig, env_spec: str = ""):
        self.bp = bp
        self.cfg = cfg
        self.env_info = bp.resolve_env(env_spec or cfg.bp_env_for("zhihu"), ensure_open=True)
        self.env_id = self.env_info["id"]
        self.tab = self.bp.ensure_tab(self.env_id, "zhihu.com", WRITE_URL)

    def current_url(self) -> str:
        for t in self.bp.tabs_in_env(self.env_id):
            if t["id"] == self.tab:
                return t.get("url") or ""
        return ""

    def ensure_logged_in(self) -> None:
        url = self.current_url()
        if "/signin" in url or "passport.zhihu.com" in url:
            self.bp.front_for_handoff(self.env_id, self.tab)
            raise ZhihuError("知乎未登录，已在浏览器唤起窗口，请扫码/登录后重试")

        unauth = self.bp.js_json(
            self.tab,
            "(()=>JSON.stringify(/安全验证|系统监测到您的网络环境存在异常/.test(document.body?.innerText||'')))()",
        )
        if unauth:
            self.bp.front_for_handoff(self.env_id, self.tab)
            raise ZhihuError("知乎触发安全验证，已在浏览器唤起窗口，请手动完成验证后重试")

    def open_editor(self, draft_id: str = "") -> None:
        target = f"https://zhuanlan.zhihu.com/p/{draft_id}/edit" if draft_id else WRITE_URL
        if draft_id and f"/p/{draft_id}" not in self.current_url():
            self.bp.call("page_navigate", tabId=self.tab, url=target)
        elif not draft_id and not self.current_url().rstrip("/").endswith("/write"):
            self.bp.call("page_navigate", tabId=self.tab, url=WRITE_URL)

        try:
            self.bp.call("page_wait_load", tabId=self.tab, timeout=25)
        except BPError:
            pass
        self.ensure_logged_in()
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(!!document.querySelector('textarea.Input,textarea[placeholder*=\"请输入标题\"]')&&"
            "!!document.querySelector('.public-DraftEditor-content,[contenteditable=\"true\"]')))()",
            timeout=30,
            desc="知乎写文章编辑器加载",
        )

    def me_and_columns(self) -> dict[str, Any]:
        """利用已登录标签页同源请求拉取当前知乎身份与可投稿专栏列表。"""
        info: dict[str, Any] = {"name": "", "url_token": "", "columns": []}
        try:
            me_res = self.bp.call(
                "page_fetch",
                tabId=self.tab,
                url="https://www.zhihu.com/api/v4/me",
                method="GET",
            )
            raw_me = me_res.get("body") or me_res.get("text") or ""
            me = json.loads(raw_me) if isinstance(raw_me, str) and raw_me.strip() else (raw_me if isinstance(raw_me, dict) else {})
            info["name"] = str(me.get("name") or "")
            info["url_token"] = str(me.get("url_token") or "")
            if info["url_token"]:
                col_res = self.bp.call(
                    "page_fetch",
                    tabId=self.tab,
                    url=(
                        f"https://www.zhihu.com/api/v4/members/{info['url_token']}/column-contributions"
                        "?include=data[*].column.title,id&offset=0&limit=50"
                    ),
                    method="GET",
                )
                raw_col = col_res.get("body") or col_res.get("text") or ""
                col_data = json.loads(raw_col) if isinstance(raw_col, str) and raw_col.strip() else {}
                cols = []
                for item in col_data.get("data") or []:
                    col = item.get("column") or {}
                    if col.get("title"):
                        cols.append({"id": col.get("id"), "title": col.get("title")})
                info["columns"] = cols
        except Exception:  # noqa: BLE001
            pass
        return info

    def verify_account_match(self) -> dict[str, Any]:
        info = self.me_and_columns()
        expected = self.cfg.get("ZHIHU_ACCOUNT")
        if expected:
            name = (info.get("name") or "").strip()
            tok = (info.get("url_token") or "").strip()
            if (name or tok) and expected not in (name, tok):
                raise ZhihuError(
                    f"防串号拦截：环境 {self.env_id} 当前登录知乎为「{name or tok}」，与绑定账号 {self.cfg.account_id} 配置的 ZHIHU_ACCOUNT「{expected}」不一致！"
                )
        return info

    def upload_inline_image(self, path: Path) -> str:
        hit = get_cached_image(self.cfg, "zhihu", path)
        if hit:
            return hit

        before = (
            self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify([...document.querySelectorAll('.public-DraftEditor-content img,[contenteditable=\"true\"] img')]"
                ".map(i=>i.getAttribute('data-original')||i.src).filter(Boolean)))()",
            )
            or []
        )

        # 点击工具栏「图片」按钮唤醒上传弹窗/文件控件（避免误点到顶部的题图上传 input）
        self.bp.js_json(
            self.tab,
            "(()=>{const btn=[...document.querySelectorAll('.ToolbarButton,button')]"
            ".find(e=>/图片/.test(e.getAttribute('aria-label')||e.title||e.innerText||''));"
            "if(btn)btn.click();return !!btn})()",
        )
        time.sleep(0.4)

        # 选择非题图区域的上传 input（弹窗内最后一个 image file input）
        inputs_count = (
            self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify(document.querySelectorAll('input[type=\"file\"][accept*=\"image\"]').length))()",
            )
            or 1
        )
        xpath = f"(//input[@type='file'][contains(@accept,'image')])[{max(1, int(inputs_count))}]"
        self.bp.call("page_upload", tabId=self.tab, xpath=xpath, paths=[str(path.resolve())])

        url = self.bp.wait_js(
            self.tab,
            "(()=>{const imgs=[...document.querySelectorAll('.public-DraftEditor-content img,[contenteditable=\"true\"] img')]"
            ".map(i=>i.getAttribute('data-original')||i.getAttribute('data-actualsrc')||i.src);"
            "const b=%s;const hit=imgs.find(u=>u&&!b.includes(u)&&/zhimg\\.com/.test(u));"
            "return hit?JSON.stringify(hit):JSON.stringify(null)})()" % json.dumps(before),
            timeout=35,
            interval=0.8,
            desc=f"上传知乎图片 {path.name}",
        )
        try:
            self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+z")
        except BPError:
            pass
        set_cached_image(self.cfg, "zhihu", path, str(url))
        return str(url)

    def set_title_cover_and_body(
        self,
        title: str,
        html: str,
        cover_path: Path | None,
        replace_cover: bool = False,
    ) -> dict[str, Any]:
        # 1) 标题
        title_sel = 'textarea[placeholder*="请输入标题"], .WriteIndex-titleInput textarea'
        self.bp.call("page_click", tabId=self.tab, selector=title_sel)
        self.bp.call("page_key", tabId=self.tab, shortcut="ctrl+a")
        self.bp.call("page_type", tabId=self.tab, selector=title_sel, text=title[:100], entry="paste")

        # 2) 题图（若本地封面哈希已更新，先点删除按钮清掉旧题图再重传）
        if cover_path and cover_path.exists():
            if replace_cover:
                removed = bool(
                    self.bp.js_json(
                        self.tab,
                        "(()=>{const rm=document.querySelector('.WriteCover-deleteButton,button[aria-label*=\"删除\"],.TitleImage button');"
                        "if(rm){rm.click();return true}return false})()",
                    )
                )
                if removed:
                    time.sleep(0.5)
            has_cover = self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify(!!document.querySelector('.WriteCover-previewWrapper img,.TitleImage img')))()",
            )
            if not has_cover:
                cov_16x9 = crop_cover_16x9(cover_path, cover_path.parent / ".cover-zhihu-16x9.png")
                try:
                    self.bp.call(
                        "page_upload",
                        tabId=self.tab,
                        selector='.WriteCover-wrapper input[type="file"], input.UploadPicture-input',
                        paths=[cov_16x9],
                    )
                    time.sleep(2.0)
                except BPError:
                    pass

        # 3) 清空正文并粘贴转换好的知乎原生 HTML
        editor_js = "document.querySelector('.public-DraftEditor-content')||document.querySelector('[contenteditable=\"true\"]')"
        self.bp.js_json(
            self.tab,
            f"(()=>{{const el={editor_js};if(!el)return false;el.focus();"
            "const r=document.createRange();r.selectNodeContents(el);"
            "const s=getSelection();s.removeAllRanges();s.addRange(r);document.execCommand('delete');return true})()",
        )
        time.sleep(0.3)
        paste_res = self.bp.paste_html(self.tab, html, editor_js)
        plain_len = len(re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", html)))
        min_chars = max(6, int(plain_len * 0.4))
        stats = self.bp.wait_js(
            self.tab,
            f"(()=>{{const el={editor_js};if(!el)return JSON.stringify(null);"
            "const t=(el.innerText||'').trim();"
            f"if(t.length<{min_chars})return JSON.stringify(null);"
            "return JSON.stringify({chars:t.length,imgs:el.querySelectorAll('img').length,codes:el.querySelectorAll('pre').length})})()",
            timeout=15,
            desc="知乎正文富文本落地校验",
        )
        return {**(paste_res if isinstance(paste_res, dict) else {}), **stats}

    def bind_topics_and_column(self, topics: list[str], column_name: str) -> None:
        """在底部发布设置区绑定 1~3 个文章话题，并强制选中指定的知乎收录专栏。"""
        self.bp.js_json(self.tab, "(()=>{window.scrollTo(0, document.body.scrollHeight);return true})()")
        time.sleep(0.6)

        # 1) 绑定话题（最多 3 个）
        for topic in topics[:3]:
            t_clean = topic.strip()
            if not t_clean:
                continue
            already = self.bp.js_json(
                self.tab,
                "(()=>JSON.stringify([...document.querySelectorAll('.Tag, .PublishPanel-tag, span')]"
                ".some(e=>(e.innerText||'').replace('×','').trim()===%s)))()" % json.dumps(t_clean, ensure_ascii=False),
            )
            if already:
                continue
            self.bp.click_js(self.tab, "e=>/添加话题|绑定合适的话题/.test((e.innerText||'').trim())")
            time.sleep(0.3)
            inp_sel = 'input[placeholder*="搜索话题"], input[placeholder*="话题"]'
            try:
                self.bp.call("page_type", tabId=self.tab, selector=inp_sel, text=t_clean, entry="paste")
                time.sleep(0.8)
                if not self.bp.click_js(
                    self.tab,
                    "e=>e.getBoundingClientRect().width>0&&(e.innerText||'').trim()===%s"
                    % json.dumps(t_clean, ensure_ascii=False),
                ):
                    self.bp.call("page_key", tabId=self.tab, shortcut="enter")
                time.sleep(0.4)
            except BPError:
                pass

        # 2) 强制绑定收录专栏（zhihu_column）
        col_clean = column_name.strip()
        info = self.me_and_columns()
        owned_cols = [c["title"] for c in (info.get("columns") or [])]
        if owned_cols and col_clean not in owned_cols:
            raise ZhihuError(f"当前知乎账号下不存在专栏《{col_clean}》；可用专栏：{owned_cols}")

        # 勾选「收录至专栏」单选并选择目标专栏
        self.bp.click_js(self.tab, "e=>/专栏收录|收录至专栏|发布到专栏/.test((e.innerText||'').trim())")
        time.sleep(0.4)
        picked = self.bp.click_js(
            self.tab,
            "e=>(e.innerText||'').trim()===%s" % json.dumps(col_clean, ensure_ascii=False),
        )
        if not picked:
            # 展开下拉选择框再选一次
            self.bp.click_js(self.tab, "e=>/选择专栏|请选择专栏/.test((e.innerText||'').trim())")
            time.sleep(0.4)
            picked = self.bp.click_js(
                self.tab,
                "e=>(e.innerText||'').trim()===%s" % json.dumps(col_clean, ensure_ascii=False),
            )
        if not picked and not owned_cols:
            raise ZhihuError(f"未能在知乎发布设置区选中专栏《{col_clean}》，请确认该账号已开通此专栏")

    def wait_draft_saved(self) -> str:
        self.bp.wait_js(
            self.tab,
            "(()=>JSON.stringify(/\\/p\\/\\d+/.test(location.href)||/草稿已保存|已保存/.test(document.body.innerText||'')))()",
            timeout=25,
            interval=0.8,
            desc="知乎草稿自动保存",
        )
        m = re.search(r"/p/(\d+)", self.current_url())
        return m.group(1) if m else ""


def check_status(bp: BrowserPilot, cfg: AccountConfig) -> dict[str, Any]:
    env_spec = cfg.bp_env_for("zhihu")
    expected = cfg.get("ZHIHU_ACCOUNT")
    out: dict[str, Any] = {"account_id": cfg.account_id, "env": env_spec, "expected_account": expected}
    try:
        env_info = bp.resolve_env(env_spec, ensure_open=False)
        out["env_id"] = env_info["id"]
        out["window_open"] = bool(env_info.get("windowOpen"))
        if not env_info.get("windowOpen"):
            out.update({"logged_in": False, "ok": False, "note": "BrowserPilot 窗口未打开"})
            return out

        pre_existing = bp.find_tab(env_info["id"], "zhihu.com")
        zb = ZhihuBrowser(bp, cfg, env_spec=env_spec)
        try:
            url = zb.current_url()
            logged = "/signin" not in url and "passport.zhihu.com" not in url
            profile = zb.me_and_columns() if logged else {}
            acct_name = profile.get("name") or ""
            url_tok = profile.get("url_token") or ""
            mismatch = bool(expected and (acct_name or url_tok) and expected not in (acct_name, url_tok))
            out.update(
                {
                    "logged_in": logged,
                    "account": acct_name,
                    "columns": [c["title"] for c in (profile.get("columns") or [])],
                }
            )
            if mismatch:
                out["account_mismatch"] = f"当前登录知乎「{acct_name}」与 {cfg.account_id}.env 中 ZHIHU_ACCOUNT「{expected}」不一致"
            out["ok"] = logged and not mismatch
        finally:
            if not pre_existing and not out.get("logged_in"):
                try:
                    bp.call("tab_close", tabId=zb.tab)
                except BPError:
                    pass
    except Exception as e:  # noqa: BLE001
        out.update({"logged_in": False, "ok": False, "error": str(e)})
    return out


def sync_draft(bp: BrowserPilot, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], body: str) -> dict[str, Any]:
    steps: list[str] = []
    title = meta["title"].strip()
    column_name = str(meta["zhihu_column"]).strip()
    topics = [str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()]
    cover_rel = str(meta.get("cover") or "").strip()
    cover_path = ((article_dir / cover_rel) if not Path(cover_rel).is_absolute() else Path(cover_rel)) if cover_rel else None

    prev_state = ((meta.get("platforms") or {}).get("zhihu") or {})
    draft_id = str(prev_state.get("draft_id") or "")
    cur_cover_hash = (
        hashlib.sha256(cover_path.read_bytes()).hexdigest()[:16]
        if (cover_path and cover_path.is_file())
        else ""
    )
    replace_cover = bool(cur_cover_hash and cur_cover_hash != str(prev_state.get("cover_hash") or ""))

    zb = ZhihuBrowser(bp, cfg)
    zb.open_editor(draft_id=draft_id)
    zb.verify_account_match()
    steps.append(f"editor:{'reopen:' + draft_id if draft_id else 'new'}")

    # 1. 上传当前平台实际用到的本地图片到知乎 zhimg.com 图床
    local_imgs = extract_local_images(strip_foreign_blocks(body, "zhihu"), article_dir)
    img_map: dict[str, str] = {}
    for raw_src, p in local_imgs.items():
        img_map[raw_src] = zb.upload_inline_image(p)
    if img_map:
        steps.append(f"images:{len(img_map)}")

    # 2. 执行内置 md2zhihu 转换（原生公式 + HTML 表格 + h2/h3 标题归一）并落盘备份
    adapted = adapt_for_zhihu(body, image_map=img_map)
    render_dir = article_dir / "render"
    render_dir.mkdir(parents=True, exist_ok=True)
    html_out = render_dir / "zhihu.html"
    md_out = render_dir / "zhihu.md"
    html_out.write_text(adapted["html"], encoding="utf-8")
    md_out.write_text(adapted["markdown"], encoding="utf-8")

    # 3. 写入标题、题图与知乎富文本正文
    zb.set_title_cover_and_body(
        title=title,
        html=adapted["html"],
        cover_path=cover_path,
        replace_cover=replace_cover,
    )
    steps.append("body_injected")

    # 4. 绑定话题与强制必填的知乎专栏
    zb.bind_topics_and_column(topics=topics, column_name=column_name)
    steps.append(f"column:{column_name}")

    saved_id = zb.wait_draft_saved()
    if saved_id:
        draft_id = saved_id
    steps.append("draft_saved")

    preview_dir = article_dir / ".preview"
    shot_path = bp.screenshot(zb.tab, preview_dir / "zhihu.png")
    bp.unlock_env(zb.env_id)
    edit_url = f"https://zhuanlan.zhihu.com/p/{draft_id}/edit" if draft_id else WRITE_URL

    return {
        "ok": True,
        "platform": "zhihu",
        "draft_id": draft_id,
        "edit_url": edit_url,
        "column": column_name,
        "cover_hash": cur_cover_hash,
        "html_path": str(html_out),
        "screenshot": shot_path,
        "steps": steps,
    }


def publish_draft(bp: BrowserPilot, cfg: AccountConfig, article_dir: Path, meta: dict[str, Any], expect_title: str, body: str = "") -> dict[str, Any]:
    prev = ((meta.get("platforms") or {}).get("zhihu") or {})
    draft_id = str(prev.get("draft_id") or "")
    if not draft_id:
        raise ZhihuError("meta.json 未记录知乎 draft_id，请先运行 pub_sync_drafts 建立并核验草稿")

    zb = ZhihuBrowser(bp, cfg)
    zb.open_editor(draft_id=draft_id)
    zb.verify_account_match()
    got_title = (
        zb.bp.js_json(
            zb.tab,
            "(()=>JSON.stringify(document.querySelector('textarea[placeholder*=\"请输入标题\"],.WriteIndex-titleInput textarea')?.value||''))()",
        )
        or ""
    ).strip()
    if got_title != expect_title[:100].strip():
        raise ZhihuError(f"知乎标题不匹配，拒绝发布：当前《{got_title}》≠ 期望《{expect_title}》")

    zb.bind_topics_and_column(
        topics=[str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()],
        column_name=str(meta["zhihu_column"]).strip(),
    )
    if not zb.bp.click_js(zb.tab, "e=>(e.innerText||'').trim()==='发布'", last=True):
        zb.bp.click_text(zb.tab, "发布")

    time.sleep(2.0)
    zb.ensure_logged_in()
    zb.bp.wait_js(
        zb.tab,
        "(()=>JSON.stringify(location.href.includes('/p/')&&!location.href.endsWith('/edit')))()",
        timeout=30,
        interval=1.0,
        desc="知乎专栏发布完成",
    )
    bp.unlock_env(zb.env_id)
    return {
        "ok": True,
        "platform": "zhihu",
        "draft_id": draft_id,
        "url": f"https://zhuanlan.zhihu.com/p/{draft_id}",
    }
