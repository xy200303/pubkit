#!/usr/bin/env python3
"""公众号后台会话保活：检查登录态，掉了就把登录二维码推到飞书。

用法：
  python3 scripts/wx_session_keeper.py            # 检查一次
  python3 scripts/wx_session_keeper.py --send     # 掉了就把二维码发飞书（默认发）

原理：BrowserPilot 的 env-default 里存着公众号 Cookie。会话有效时打开
mp.weixin.qq.com 会直接进后台；失效时会停在扫码登录页，此时截二维码发出去。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "wx_session.json"
CHAT_ID = os.environ.get("FEISHU_CHAT_ID", "oc_f54d1258f95d7c29d07df32e737182d9")
ENV = os.environ.get("WX_BP_ENV", "env-default")


class BP:
    def __init__(self) -> None:
        cfg = json.loads(Path(os.path.expanduser("~/.config/BrowserPilot/mcp.json")).read_text())
        self.tok, self.url, self.sid = cfg["token"], cfg["url"], None
        self.rpc("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "wx-keeper", "version": "1"},
        })
        try:
            self.rpc("notifications/initialized", {})
        except Exception:  # noqa: BLE001
            pass

    def rpc(self, method: str, params: dict | None = None):
        headers = {
            "Authorization": "Bearer " + self.tok,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.sid:
            headers["Mcp-Session-Id"] = self.sid
        body = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            body["params"] = params
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=headers, method="POST")
        resp = urllib.request.urlopen(req, timeout=120)
        self.sid = resp.headers.get("Mcp-Session-Id") or self.sid
        return [json.loads(l[6:]) for l in resp.read().decode().splitlines() if l.startswith("data: ")]

    def call(self, tool: str, **args):
        res = self.rpc("tools/call", {"name": tool, "arguments": args})
        return json.loads(res[0]["result"]["content"][0]["text"])


def send_qr(path: Path) -> bool:
    shutil.copy(path, "/tmp/wx-keeper-qr.png")
    out = subprocess.run(
        ["lark-cli", "im", "+messages-send", "--chat-id", CHAT_ID, "--image", "wx-keeper-qr.png"],
        cwd="/tmp", capture_output=True, text=True, timeout=120,
    )
    return '"ok": true' in out.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", dest="send", action="store_true", default=True)
    ap.add_argument("--no-send", dest="send", action="store_false")
    a = ap.parse_args()

    bp = BP()
    tabs = bp.call("tab_list").get("tabs", [])
    mp = [t for t in tabs if "mp.weixin.qq.com" in (t.get("url") or "")]
    tab = mp[0]["id"] if mp else bp.call("tab_open", url="https://mp.weixin.qq.com/", env=ENV)["tabId"]
    time.sleep(3)

    state = bp.call("page_script", tabId=tab, source="""(()=>JSON.stringify({
        url: location.href,
        login: /扫码登录|使用账号登录/.test(document.body.innerText.slice(0, 400)),
        qr: !!document.querySelector("img[src*=scanlog]")
    }))()""")
    info = json.loads(state["value"])

    ok = not info["login"]
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"ok": ok, "url": info["url"], "checkedAt": int(time.time())}, ensure_ascii=False, indent=2))
    print(("✓ 登录有效：" if ok else "✗ 会话失效：") + info["url"][:70])

    if not ok and a.send and info["qr"]:
        shot = bp.call("page_screenshot", tabId=tab, xpath="(//img[contains(@src,'scanlog')])[1]")
        path = shot.get("path")
        if path and send_qr(Path(path)):
            print("已把登录二维码发到飞书")
            return 2
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
