"""公众号浏览器兜底通道：官方接口没权限时，用已登录的后台网页完成发表与已发表查询。

未认证订阅号的 freepublish 接口会返回 48001，只能用网页后台发表；
「发表记录」也只有网页里有。这个模块只依赖 BrowserPilot，不改动官方接口主线。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..bp import BrowserPilot, BPError
from ..env import AccountConfig


class WeChatBrowserError(RuntimeError):
    pass


@dataclass
class PublishStep:
    step: str
    ok: bool
    detail: str = ""


def _mp_tab(bp: BrowserPilot, cfg: AccountConfig) -> str:
    """找公众号**后台**标签页；正在读的文章页也算 mp.weixin.qq.com，必须排除。"""
    env_id = bp.resolve_env(cfg.bp_env_for("wechat"))["id"]
    for t in bp.tabs_in_env(env_id):
        url = t.get("url") or ""
        if "mp.weixin.qq.com/cgi-bin" in url:
            return t["id"]
    return bp.ensure_tab(env_id, "mp.weixin.qq.com/cgi-bin", "https://mp.weixin.qq.com/")


def list_published(bp: BrowserPilot, cfg: AccountConfig, count: int = 30) -> list[dict[str, Any]]:
    """读公众号后台「发表记录」：标题 + 链接，只含真正发表过的文章。"""
    tab = _mp_tab(bp, cfg)
    bp.wait_js(tab, "(()=>JSON.stringify(!!(location.href.split('token=')[1]||'')))()", timeout=15, desc="公众号后台 token")
    src = (
        "(()=>{const tok=(location.href.split('token=')[1]||'').split('&')[0];"
        "const x=new XMLHttpRequest();"
        "x.open('GET','/cgi-bin/appmsg?token='+tok+'&lang=zh_CN&f=json&ajax=1&random='+Math.random()"
        "+'&action=list_ex&begin=0&count=%d&type=9&query_type=0',false);x.send();"
        "const j=JSON.parse(x.responseText);"
        "return JSON.stringify({total:j.app_msg_cnt,list:(j.app_msg_list||[]).map(a=>({title:a.title,link:a.link,create:a.create_time}))})})()"
    ) % count
    data = bp.js_json(tab, src) or {}
    if "err_msg" in str(data):
        raise WeChatBrowserError(f"读取发表记录失败：{data}")
    bp.unlock_env(bp.resolve_env(cfg.bp_env_for("wechat"), ensure_open=False).get("id", ""))
    return data.get("list") or []


COMMENT_ENSURE_JS = """(()=>{
  const title = document.querySelector('.js_comment_btn_title');
  if (!title) return JSON.stringify({ok:false, reason:'no-comment-row'});
  let row = title;
  for (let i = 0; i < 6; i++) {
    row = row.parentElement;
    if (!row) break;
    const inp = row.querySelector('input.weui-desktop-switch__input, input[type=checkbox]');
    if (inp) {
      const before = !!inp.checked;
      if (!before) { inp.click(); }
      return JSON.stringify({ok:true, before, after: !!inp.checked});
    }
  }
  return JSON.stringify({ok:false, reason:'no-switch'});
})()"""


def ensure_comments_enabled(bp: BrowserPilot, tab: str) -> dict[str, Any]:
    """确保草稿的「留言」开关是打开的。

    个人号走网页发表时，留言默认可能是关的，而且「快捷私信」和留言互斥；
    这里只负责把留言勾上，勾不上就如实返回原因，不硬来。
    """
    try:
        info = bp.js_json(tab, COMMENT_ENSURE_JS) or {}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "reason": str(e)[:120]}
    return info


def open_draft_by_title(bp: BrowserPilot, cfg: AccountConfig, title: str) -> str:
    """在后台草稿箱里按标题打开草稿，返回编辑页 tab。"""
    tab = _mp_tab(bp, cfg)
    tok = bp.js_json(tab, "(()=>JSON.stringify((location.href.split('token=')[1]||'').split('&')[0]))()")
    if not tok:
        raise WeChatBrowserError("公众号后台未登录或没有 token，请先扫码登录")
    home = f"https://mp.weixin.qq.com/cgi-bin/home?t=home/index&token={tok}&lang=zh_CN"
    bp.call("page_navigate", tabId=tab, url=home)
    time.sleep(2)

    # 用后台接口拿 appmsgid，再直接开编辑页，避免依赖列表 DOM
    src = (
        "(()=>{const tok=%r;const x=new XMLHttpRequest();"
        "x.open('GET','/cgi-bin/appmsg?token='+tok+'&lang=zh_CN&f=json&ajax=1&random='+Math.random()"
        "+'&action=list_ex&begin=0&count=50&type=77&query_type=0',false);x.send();"
        "const j=JSON.parse(x.responseText);const t=%r;const hit=(j.app_msg_list||[]).find(a=>a.title===t);"
        "return JSON.stringify(hit?{id:hit.appmsgid}:{})})()"
    ) % (tok, title)
    hit = bp.js_json(tab, src) or {}
    if not hit.get("id"):
        raise WeChatBrowserError(f"草稿箱里没有《{title}》，先跑 wx_sync_html 或 pub_sync_drafts")
    edit = ("https://mp.weixin.qq.com/cgi-bin/appmsg?t=media/appmsg_edit&action=edit"
            f"&type=77&appmsgid={hit['id']}&token={tok}&lang=zh_CN")
    bp.call("page_navigate", tabId=tab, url=edit)
    time.sleep(3)
    return tab


def _ensure_active_tab(bp: BrowserPilot, tab: str, env_id: str) -> tuple[str, bool]:
    """确保草稿编辑页所在标签是「可见且激活」的。

    后台标签页的 innerWidth/innerHeight 会是 0，此时任何坐标点击都会落空，
    表现就是「点了发表但没有任何弹窗」。这种情况下把同一个 URL 在可见窗口里重开一个标签。
    """
    try:
        bp.call("page_unlock", tabId=tab)
    except Exception:  # noqa: BLE001
        pass
    time.sleep(0.8)
    try:
        size = bp.js_json(tab, "(()=>JSON.stringify({w:innerWidth,h:innerHeight}))()") or {}
    except Exception:  # noqa: BLE001
        size = {}
    if isinstance(size, dict) and (size.get("w") or 0) > 0:
        return tab, False
    try:
        url = bp.js_json(tab, "(()=>JSON.stringify(location.href))()")
        url = url if isinstance(url, str) else ""
        if not url:
            return tab, False
        opened = bp.call("tab_open", env=env_id, url=url)
        new_tab = opened.get("tabId") or opened.get("id") or ""
        if new_tab:
            time.sleep(2.5)
            return new_tab, True
    except Exception:  # noqa: BLE001
        pass
    return tab, False


def publish_current_draft(bp: BrowserPilot, cfg: AccountConfig, title: str, qr_out: Path) -> dict[str, Any]:
    """在已打开的草稿编辑页点「发表」，处理弹窗，最后抓验证二维码。

    返回的 status：submitted（已提交待扫码）/ blocked（缺步骤）/ error。
    """
    tab = open_draft_by_title(bp, cfg, title)
    steps: list[dict[str, Any]] = []

    # 关键前置：后台标签页点不动。先确保标签可见，必要时在可见窗口重开。
    try:
        _env_id = bp.resolve_env(cfg.bp_env_for("wechat") if hasattr(cfg, "bp_env_for") else "")["id"]
    except Exception:  # noqa: BLE001
        _env_id = ""
    tab, reopened = _ensure_active_tab(bp, tab, _env_id)
    steps.append({"step": "active_tab", "ok": True, "detail": f"reopened={reopened}"})

    def js(src: str) -> Any:
        return bp.js_json(tab, src)

    got = js("(()=>JSON.stringify({title:(document.querySelector('#js_title, input[placeholder*=标题]')||{}).value||''}))()")
    steps.append({"step": "open", "ok": True, "detail": str(got)[:80]})

    # 发表前确保「留言」是开启的（个人号网页发表时默认可能是关的）
    cm = ensure_comments_enabled(bp, tab)
    steps.append({"step": "comments", "ok": bool(cm.get("ok")), "detail": str(cm)[:80]})

    clicked = js("""(()=>{const b=document.querySelector('.mass_send')
        || [...document.querySelectorAll('a,button')].find(x=>(x.innerText||'').trim()==='发表');
        if(!b)return JSON.stringify({ok:false});
        b.click();return JSON.stringify({ok:true})})()""")
    if not (clicked or {}).get("ok"):
        return {"ok": False, "status": "blocked", "reason": "找不到「发表」按钮", "steps": steps}
    steps.append({"step": "click_publish", "ok": True})
    time.sleep(2.5)

    # 弹窗是串联的：群发通知确认 → 未开启群发通知提示 → 可能还有原创/定时。
    # 不同账号状态不同（群发次数用完时提示文案也变），所以按「继续发表 / 主按钮」逐个点掉。
    for _ in range(4):
        dlg = js(r"""(()=>{const ds=[...document.querySelectorAll('.weui-desktop-dialog__wrp')]
            .filter(d=>d.getBoundingClientRect().width>0);
            if(!ds.length)return JSON.stringify({open:false});
            const d=ds[ds.length-1];
            const cont=[...d.querySelectorAll('a,button')].find(x=>/继续发表/.test((x.innerText||'').trim()));
            const primary=[...d.querySelectorAll('a,button')].find(x=>String(x.className).includes('btn_primary'));
            const target=cont||primary;
            if(!target)return JSON.stringify({open:true,clicked:false,txt:(d.innerText||'').slice(0,40)});
            target.click();
            return JSON.stringify({open:true,clicked:true,kind:cont?'continue':'primary',
                                   txt:(d.innerText||'').replace(/\s+/g,' ').slice(0,40)})})()""") or {}
        if not dlg.get("open"):
            break
        steps.append({"step": "dialog", "ok": bool(dlg.get("clicked")), "detail": f"{dlg.get('kind','')} {dlg.get('txt','')}".strip()})
        if not dlg.get("clicked"):
            break
        time.sleep(2.5)

    need_qr = js("(()=>JSON.stringify({qr:!!document.querySelector(\"img[src*=safeqrcode]\"),"
                 "done:/发表成功|已发表/.test(document.body.innerText)}))()") or {}
    if need_qr.get("qr"):
        qr_out.parent.mkdir(parents=True, exist_ok=True)
        shot = bp.call("page_screenshot", tabId=tab,
                       xpath="(//img[contains(@src,'safeqrcode')])[1]")
        if shot.get("path"):
            Path(shot["path"]).replace(qr_out) if False else None
            import shutil
            shutil.copy(shot["path"], qr_out)
        steps.append({"step": "verify_qr", "ok": True, "detail": str(qr_out)})
        return {"ok": True, "status": "submitted", "reason": "已提交，等待管理员微信扫码验证",
                "qr": str(qr_out), "steps": steps}

    if need_qr.get("done"):
        bp.unlock_env(bp.resolve_env(cfg.bp_env_for("wechat"), ensure_open=False).get("id", ""))
        steps.append({"step": "published", "ok": True})
        return {"ok": True, "status": "published", "steps": steps}

    return {"ok": False, "status": "blocked", "reason": "未出现验证二维码，也未显示发表成功", "steps": steps}
