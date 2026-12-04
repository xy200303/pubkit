#!/usr/bin/env python3
"""一篇文章的完整流水线：渲染 → 图片转直链 → 建/改草稿 → 发预览二维码 → （可选）发表。

用法：
  python3 scripts/run_article.py articles/2026-11-25-glm54             # 建草稿 + 发预览二维码
  python3 scripts/run_article.py articles/2026-11-25-glm54 --publish   # 走发表，卡验证就把二维码发飞书
  python3 scripts/run_article.py articles/2026-11-25-glm54 --render-only

约定：文章目录里有 meta.json / body.md / images/。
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
sys.path.insert(0, str(ROOT))

CHAT = "oc_f54d1258f95d7c29d07df32e737182d9"
MCP = "http://127.0.0.1:8765/mcp"


class Mcp:
    def __init__(self) -> None:
        self.sid = None
        self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                               "clientInfo": {"name": "run", "version": "1"}}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, payload: dict):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        r = urllib.request.urlopen(urllib.request.Request(MCP, data=json.dumps(payload).encode(),
                                                          headers=h, method="POST"), timeout=480)
        self.sid = r.headers.get("Mcp-Session-Id") or self.sid
        return [json.loads(l[6:]) for l in r.read().decode().splitlines() if l.startswith("data: ")]

    def call(self, name: str, args: dict) -> dict:
        res = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                          "params": {"name": name, "arguments": args}})
        return json.loads(res[0]["result"]["content"][0]["text"])


def notify(title: str, body: str) -> None:
    subprocess.run(["feishu-notify", "-t", title, "-s", "success", "-b", body], timeout=60, check=False)


def send_image(path: str) -> None:
    subprocess.run(["lark-cli", "im", "+messages-send", "--chat-id", CHAT, "--image", Path(path).name],
                   cwd=str(Path(path).parent), timeout=120, check=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--render-only", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--no-qr", action="store_true", help="不发预览二维码（批量重建时用）")
    a = ap.parse_args()

    d = Path(a.dir).resolve()
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    body_path = d / "body.md"
    mcp = Mcp()

    # 1. 图片转直链（原地改写 body.md）
    # 注意：不写回 body.md。md 里永远保留本地路径，直链只用于本次渲染和建稿，
    # 否则下次换图时 body.md 里已经全是旧直链，新图根本不会被上传。
    src = body_path.read_text(encoding="utf-8")
    loc = mcp.call("md_localize_images", {
        "markdown": src, "write_back": False, "md_dir": str(d),
    })
    print(f"图片：上传 {loc.get('uploaded', 0)} / 缓存 {loc.get('cached', 0)}")
    md = loc.get("markdown") or src

    # 2. 渲染
    html, info = mcp.call("md_render", {
        "markdown": md, "renderer": "wemd", "theme": meta.get("theme", "knowledge-base"),
        "font": meta.get("font", "")}), None
    print(f"渲染：{html.get('html_path')}")
    if a.render_only:
        return 0

    # 3. 建草稿（同名自动改成改稿）
    draft = mcp.call("wx_create_draft", {
        "title": meta["title"], "markdown": md,
        "cover": str(d / meta["cover"]) if meta.get("cover") else "",
        "digest": meta.get("digest", ""), "author": meta.get("author", "极客小云"),
        "renderer": "wemd", "theme": meta.get("theme", "knowledge-base"),
        "font": meta.get("font", ""), "original": True,
        "source_urls": meta.get("sources", []),
    })
    ok = draft.get("ok")
    print(f"草稿：{ok} {draft.get('steps')} {draft.get('error') or ''}")
    if not ok:
        notify("建稿失败", f"{meta['title']}\n{draft.get('error')}")
        return 1

    # 4. 预览二维码（建稿时已经抓好，这里只负责发出去）
    qr = (draft.get("artifacts") or {}).get("qr") or ""
    if a.no_qr:
        print("预览二维码：跳过（--no-qr）")
    elif qr and Path(qr).exists():
        subprocess.run(["lark-cli", "im", "+messages-send", "--chat-id", CHAT,
                        "--image", Path(qr).name], cwd=str(Path(qr).parent), timeout=120, check=False)
        print("预览二维码：", qr)
    else:
        subprocess.run(["python3", str(ROOT / "scripts" / "qr_tool.py"), "preview", "--send"],
                       timeout=240, check=False)

    if not a.publish:
        return 0

    # 5. 发表（可能卡微信验证，二维码发飞书）
    pub = mcp.call("wx_publish", {"expect_title": meta["title"]})
    print("发表：", pub.get("ok"), pub.get("error", ""))
    qr = mcp.call("wx_qr", {"kind": "verify"})
    if qr.get("path") and Path(qr["path"]).exists():
        subprocess.run(["lark-cli", "im", "+messages-send", "--chat-id", CHAT,
                        "--image", Path(qr["path"]).name], cwd=str(Path(qr["path"]).parent),
                       timeout=120, check=False)
        print("验证二维码：", qr["path"])
    else:
        print("没有验证二维码（可能直接发表成功）")
    return 0 if pub.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
