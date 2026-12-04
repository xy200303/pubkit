#!/usr/bin/env python3
"""把 Markdown 发到飞书私聊，且保证图片看得见。

背景：飞书里贴 `/root/Desktop/.../assets/x.png` 这种本地路径是打不开的，
所以发送前必须先把本地图片换成 mmbiz 直链（公众号图床），再以 markdown 发出去。

做法：
  1. 扫描 md 里的本地图片路径
  2. 调 wxkit 的 md_localize_images 原地改写（带哈希缓存，同一张图只传一次）
  3. 用 lark-cli 以 markdown 形式发送（图片 URL 会被飞书解析成可看图）

用法：
  python3 scripts/feishu_send_md.py drafts/2026-11-24.md
  python3 scripts/feishu_send_md.py drafts/2026-11-24.md --chat oc_xxx --title "今天的稿子"
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MCP = "http://127.0.0.1:8765/mcp"
DEFAULT_CHAT = "oc_f54d1258f95d7c29d07df32e737182d9"


class Mcp:
    def __init__(self) -> None:
        self.sid = None
        self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                               "clientInfo": {"name": "feishu-md", "version": "1"}}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, payload: dict) -> list[dict]:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(MCP, data=json.dumps(payload).encode(), headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=420) as r:
            self.sid = r.headers.get("Mcp-Session-Id") or self.sid
            body = r.read().decode()
        return [json.loads(l[6:]) for l in body.splitlines() if l.startswith("data: ")]

    def call(self, name: str, args: dict) -> dict:
        res = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                          "params": {"name": name, "arguments": args}})
        return json.loads(res[0]["result"]["content"][0]["text"])


LOCAL_IMG = re.compile(r"!\[([^\]]*)\]\((?![a-z]+://)([^)]+)\)")


def localize(md_path: Path) -> dict:
    text = md_path.read_text(encoding="utf-8")
    if not LOCAL_IMG.search(text):
        return {"ok": True, "skipped": True}
    return Mcp().call("md_localize_images", {"path": str(md_path), "write_back": True})


def to_feishu_markdown(text: str) -> str:
    """标题降级为粗体行（飞书消息里 # 渲染不明显），并去掉 HTML 注释。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    lines = []
    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            lines.append(f"**{m.group(2)}**")
        else:
            lines.append(line)
    return "\n".join(lines).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("md")
    ap.add_argument("--chat", default=DEFAULT_CHAT)
    ap.add_argument("--title", default="")
    ap.add_argument("--full", action="store_true", help="发全文（默认只发摘要+链接，聊天风格）")
    a = ap.parse_args()

    md_path = Path(a.md).resolve()
    if not md_path.exists():
        print(f"文件不存在：{md_path}", file=sys.stderr)
        return 1

    r = localize(md_path)
    if not r.get("ok"):
        print(f"图片本地化失败：{r.get('error')}", file=sys.stderr)
        return 2
    if not r.get("skipped"):
        print(f"图片已转直链：上传 {r.get('uploaded', 0)}，缓存命中 {r.get('cached', 0)}")

    if not a.full:
        # 聊天风：只发标题 + 首段 + 链接，不发整篇
        raw = md_path.read_text(encoding="utf-8")
        title = a.title
        for line in raw.splitlines():
            if line.startswith("# "):
                title = title or line[2:].strip()
                break
        first = ""
        for line in raw.splitlines():
            t = line.strip()
            if t and not t.startswith(("#", "!", ">", "-", "*")) and "http" not in t:
                first = t
                break
        links = re.findall(r"https?://\S+", raw)
        link = next((l for l in links if "previewdraft" in l), links[0] if links else "")
        text = f"《{title}》\n\n{first}\n\n预览：{link}" if link else f"《{title}》\n\n{first}"
        print(f"（摘要模式，{len(text)} 字；发全文用 --full）")
    else:
        text = to_feishu_markdown(md_path.read_text(encoding="utf-8"))
    if a.title:
        text = f"**{a.title}**\n\n{text}"

    # 太长会超限，截断到 12000 字符
    if len(text) > 12000:
        text = text[:12000] + "\n\n…（已截断，完整内容见草稿箱）"

    tmp = Path("/tmp/feishu-md.txt")
    tmp.write_text(text, encoding="utf-8")
    cmd = ["lark-cli", "im", "+messages-send", "--chat-id", a.chat, "--markdown", f"@{tmp}"]
    p = subprocess.run(cmd, cwd="/tmp", capture_output=True, text=True, timeout=180)
    out = (p.stdout or "") + (p.stderr or "")
    ok = '"ok": true' in out.replace("'", '"')
    print(out[:300])
    return 0 if ok else 3


if __name__ == "__main__":
    raise SystemExit(main())
