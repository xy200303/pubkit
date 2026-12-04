#!/usr/bin/env python3
"""把一篇文章渲染成一张长图，直接发飞书。

为什么要有它：公众号的 previewdraft 链接只能在微信里打开，桌面浏览器一律显示
「临时链接已失效」。长图不依赖链接，任何设备都能看。

用法：
  python3 scripts/article_longimg.py drafts/2026-11-25.md --title "可选"
  python3 scripts/article_longimg.py drafts/x.md --renderer doocs --theme grace --send
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
MCP = "http://127.0.0.1:8765/mcp"
BP_CFG = Path.home() / ".config" / "BrowserPilot" / "mcp.json"
WIDTH = 430
CHUNK = 640


class Mcp:
    def __init__(self) -> None:
        self.sid = None
        self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                               "clientInfo": {"name": "longimg", "version": "1"}}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, payload: dict):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        r = urllib.request.urlopen(urllib.request.Request(MCP, data=json.dumps(payload).encode(),
                                                          headers=h, method="POST"), timeout=420)
        self.sid = r.headers.get("Mcp-Session-Id") or self.sid
        return [json.loads(l[6:]) for l in r.read().decode().splitlines() if l.startswith("data: ")]

    def call(self, name: str, args: dict) -> dict:
        res = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                          "params": {"name": name, "arguments": args}})
        return json.loads(res[0]["result"]["content"][0]["text"])


class BP:
    def __init__(self) -> None:
        cfg = json.loads(BP_CFG.read_text())
        self.url, self.tok = cfg["url"], cfg["token"]
        self.sid = None

    def _post(self, payload: dict):
        h = {"Authorization": f"Bearer {self.tok}", "Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        r = urllib.request.urlopen(urllib.request.Request(self.url, data=json.dumps(payload).encode(),
                                                          headers=h, method="POST"), timeout=120)
        return [json.loads(l[6:]) for l in r.read().decode().splitlines() if l.startswith("data: ")]

    def call(self, name: str, **args) -> dict:
        if self.sid is None:
            self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                   "clientInfo": {"name": "longimg", "version": "1"}}})
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        res = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                          "params": {"name": name, "arguments": args}})
        return json.loads(res[0]["result"]["content"][0]["text"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("md")
    ap.add_argument("--renderer", default="wemd")
    ap.add_argument("--theme", default="academic-paper")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    md = Path(a.md).read_text(encoding="utf-8")
    data = Mcp().call("md_render", {"markdown": md, "renderer": a.renderer, "theme": a.theme})
    html_path = data["html_path"]
    print("render:", html_path)

    bp = BP()
    tab = bp.call("tab_open", url=f"file://{html_path}")["tabId"]
    time.sleep(1.5)
    # 收窄到手机宽度，去掉多余留白，保证每屏都能容纳一行正文
    bp.call("page_script", tabId=tab, source=(
        "(()=>{const s=document.createElement('style');"
        f"s.textContent='html,body{{background:#fff;margin:0}}"
        f"section,body>div{{max-width:{WIDTH}px !important;width:{WIDTH}px !important;"
        "margin:0 auto !important;padding:8px 6px !important;box-sizing:border-box}}"
        "img{max-width:100% !important;height:auto !important}';"
        "document.head.appendChild(s);return JSON.stringify(1)})()"))

    info = json.loads(bp.call("page_script", tabId=tab, source=(
        "(()=>JSON.stringify({h:document.body.scrollHeight}))()"))["value"])
    total = info["h"]
    print("page height:", total)

    shots = []
    y = 0
    covered = 0
    while covered < total:
        sy = json.loads(bp.call("page_script", tabId=tab, source=(
            f"(()=>{{window.scrollTo(0,{y});return JSON.stringify(window.scrollY)}})()"))["value"])
        h = min(CHUNK, total - sy)
        shot = bp.call("page_screenshot", tabId=tab, x=0, y=0, width=WIDTH, height=max(h, 80), grid=False)
        p = shot.get("path")
        if p:
            shots.append((sy, p))
        covered = sy + h
        if sy + CHUNK >= total:
            break
        y = sy + CHUNK - 40
    print("chunks:", len(shots))

    imgs = []
    prev_end = None
    for sy, p in shots:
        im = Image.open(p).convert("RGB")
        if prev_end is not None and sy < prev_end:
            im = im.crop((0, prev_end - sy, im.width, im.height))
        imgs.append(im)
        prev_end = sy + im.height + (prev_end - sy if prev_end and sy < prev_end else 0)

    W = max(i.width for i in imgs)
    H = sum(i.height for i in imgs)
    out = Image.new("RGB", (W, H), "white")
    yy = 0
    for im in imgs:
        out.paste(im, (0, yy))
        yy += im.height
    dst = Path(a.out or ROOT / "assets" / f"long-{int(time.time())}.png")
    out.save(dst)
    print("saved:", dst, out.size)
    bp.call("page_close", tabId=tab)

    if a.send:
        import shutil
        tmp = Path("/tmp/longimg.png")
        shutil.copy(dst, tmp)
        r = subprocess.run(["lark-cli", "im", "+messages-send",
                            "--chat-id", "oc_f54d1258f95d7c29d07df32e737182d9",
                            "--image", "longimg.png"], cwd="/tmp", capture_output=True, text=True, timeout=180)
        print("sent:", '"ok": true' in r.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
