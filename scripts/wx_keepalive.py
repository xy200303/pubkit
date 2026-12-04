#!/usr/bin/env python3
"""公众号登录态保活。

实测依据：后台 Cookie 有效期 345600 秒（4 天），且是**滑动续期**——
每次签发都从"最近一次签发"重新算 4 天，普通已登录页面的加载就会整组重签。
所以只要每隔一段时间发一个带凭证的请求，登录态就不会因为"久未使用"而过期。

掉线的主因通常不是时间，而是：出口 IP 漂移、账号被踢、服务端主动失效。

做法：在已登录的公众号标签页里，用同源 fetch 请求一次后台首页（不导航、不打断当前编辑），
然后检查响应里是否还带登录态。掉登录就推飞书告警。

用法：
  python3 scripts/wx_keepalive.py            # 保活一次
  python3 scripts/wx_keepalive.py --check    # 只检查不请求
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "keepalive.json"
LOG = ROOT / "logs" / "keepalive.log"
BP_CONFIG = Path.home() / ".config" / "BrowserPilot" / "mcp.json"


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    LOG.open("a", encoding="utf-8").write(line + "\n")
    print(line)


ALERT_AFTER = 2   # 连续失败几次才告警，避免调试/抖动时误报


def load_streak() -> int:
    try:
        return int(json.loads(STATE.read_text()).get("fail_streak", 0))
    except Exception:  # noqa: BLE001
        return 0


def save_streak(n: int, extra: dict | None = None) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    data = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "fail_streak": n}
    if extra:
        data.update(extra)
    STATE.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def alert(text: str) -> None:
    try:
        subprocess.run(["feishu-notify", "-t", "公众号登录态掉了", "-s", "warning", "-b", text],
                       timeout=60, check=False)
    except Exception as e:  # noqa: BLE001
        log(f"飞书告警失败: {e}")


class BP:
    def __init__(self) -> None:
        cfg = json.loads(BP_CONFIG.read_text())
        self.url, self.token = cfg["url"], cfg["token"]
        self.sid = None

    def _post(self, payload: dict) -> list[dict]:
        h = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, data=json.dumps(payload).encode(), headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=60) as r:
            self.sid = r.headers.get("Mcp-Session-Id") or self.sid
            body = r.read().decode()
        return [json.loads(l[6:]) for l in body.splitlines() if l.startswith("data: ")]

    def call(self, name: str, **args) -> dict:
        if self.sid is None:
            self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                   "clientInfo": {"name": "keepalive", "version": "1"}}})
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        res = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                          "params": {"name": name, "arguments": args}})
        text = res[0]["result"]["content"][0]["text"]
        return json.loads(text)


def find_mp_tab(bp: BP) -> str:
    tabs = bp.call("tab_list").get("tabs", [])
    mp = [t for t in tabs if "mp.weixin.qq.com" in (t.get("url") or "")]
    if not mp:
        raise RuntimeError("没有打开公众号后台的标签，无法保活")
    return mp[0]["id"]


def check(bp: BP, tab: str) -> dict:
    """用一次带凭证的接口调用验证登录态（顺带续期 Cookie）。"""
    tabs = bp.call("tab_list").get("tabs", [])
    url = next((t.get("url") or "" for t in tabs if t["id"] == tab), "")
    if "token=" not in url:
        return {"ok": False, "reason": "标签 URL 里没有 token，可能已被踢到登录页", "url": url[:80]}
    token = url.split("token=")[1].split("&")[0]

    src = (
        "(()=>{const x=new XMLHttpRequest();"
        f"x.open('GET','/cgi-bin/appmsg?token={token}&lang=zh_CN&f=json&ajax=1&random='+Math.random()"
        "+'&action=list_ex&begin=0&count=1&type=77&query_type=0',false);"
        "try{x.send()}catch(e){return JSON.stringify({ok:false,reason:String(e)})}"
        "try{const j=JSON.parse(x.responseText);"
        "const ret=(j.base_resp||{}).ret;"
        "return JSON.stringify({ok:ret===0,status:x.status,ret:ret,"
        "count:(j.app_msg_list||[]).length})}"
        "catch(e){return JSON.stringify({ok:false,status:x.status,"
        "reason:'响应不是 JSON（多半是登录页）',head:x.responseText.slice(0,80)})}})()"
    )
    r = bp.call("page_script", tabId=tab, source=src)
    val = r.get("value")
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:  # noqa: BLE001
            return {"ok": False, "reason": val[:120]}
    return val or {"ok": False, "reason": "no value"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--no-alert", action="store_true", help="只记录不推飞书（调试用）")
    a = ap.parse_args()

    streak = load_streak()

    try:
        bp = BP()
        tab = find_mp_tab(bp)
    except Exception as e:  # noqa: BLE001
        # 脚本/环境问题不告警，只记录（多半是 BrowserPilot 没开或标签被关）
        log(f"⚠️ 保活未执行：{e}")
        save_streak(0, {"ok": False, "reason": f"exception: {e}"})
        return 2

    if a.check:
        log(f"标签 {tab} 存在（未发请求）")
        return 0

    info = check(bp, tab)
    ok = bool(info.get("ok"))

    if ok:
        save_streak(0, {"ok": True, "tab": tab, **info})
        if streak:
            log(f"✅ 登录态恢复（之前连续失败 {streak} 次）")
        else:
            log(f"✅ 登录态有效（ret={info.get('ret')}，草稿 {info.get('count')} 条，Cookie 已续）")
        return 0

    streak += 1
    save_streak(streak, {"ok": False, "tab": tab, **info})
    log(f"❌ 第 {streak} 次检测失败：{info}")

    if streak >= ALERT_AFTER and not a.no_alert:
        alert("公众号后台登录态已失效，需要在浏览器里重新扫码登录。\n"
              f"已连续失败 {streak} 次\n"
              f"检测时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n"
              f"返回：{json.dumps(info, ensure_ascii=False)[:200]}")
        save_streak(0, {"ok": False, "alerted": True, **info})  # 报过就重置，避免刷屏
    elif streak < ALERT_AFTER:
        log(f"   （连续 {ALERT_AFTER} 次失败才告警，本次先不打扰）")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
