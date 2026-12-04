#!/usr/bin/env python3
"""从文章目录构建一篇公众号草稿。

约定目录结构（一篇文章一个目录）：

  articles/2026-11-25-agent-sim/
    meta.json     标题、摘要、作者、主题、封面、来源
    body.md       正文（不含一级标题）
    images/       配图（md 里用 images/xxx.png 引用）
    render/       产物：article.html

用法：
  python3 scripts/build_article.py articles/2026-11-25-agent-sim
  python3 scripts/build_article.py articles/xxx --draft     # 顺带建草稿
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wxkit.wemd import render_wemd  # noqa: E402


def build(article_dir: Path) -> dict:
    meta = json.loads((article_dir / "meta.json").read_text(encoding="utf-8"))
    body = (article_dir / "body.md").read_text(encoding="utf-8")

    data = render_wemd(body, theme=meta.get("theme", "knowledge-base"), font=meta.get("font", ""))
    out_dir = article_dir / "render"
    out_dir.mkdir(exist_ok=True)
    html_path = out_dir / "article.html"
    html_path.write_text(data["html"], encoding="utf-8")

    cover = article_dir / meta["cover"] if meta.get("cover") else None
    return {
        "title": meta["title"],
        "digest": meta.get("digest", ""),
        "author": meta.get("author", ""),
        "theme": data.get("theme"),
        "html": str(html_path),
        "cover": str(cover) if cover and cover.exists() else None,
        "sources": meta.get("sources", []),
        "markdown": body,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--draft", action="store_true", help="渲染后直接建草稿")
    a = ap.parse_args()

    article_dir = Path(a.dir).resolve()
    info = build(article_dir)
    print(f"标题：{info['title']}")
    print(f"主题：{info['theme']}")
    print(f"HTML：{info['html']}")

    if a.draft:
        sys.path.insert(0, str(ROOT / "scripts"))
        import urllib.request  # noqa: PLC0415

        payload = {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "wx_create_draft", "arguments": {
                "title": info["title"],
                "markdown": info["markdown"],
                "cover": info["cover"],
                "digest": info["digest"],
                "author": info["author"],
                "renderer": "wemd",
                "theme": info["theme"],
                "source_urls": info["sources"],
                "original": True,
            }},
        }
        req = urllib.request.Request(
            "http://127.0.0.1:8765/mcp",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Accept": "application/json, text/event-stream"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=420) as r:
            body = r.read().decode()
        print(body[:400])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
