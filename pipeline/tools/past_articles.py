#!/usr/bin/env python3
"""生成文章末尾的「往期推荐」，供公众号 / CSDN / 知乎复用。

数据来源就地取：先读 state/history.json 里已登记的文章，再扫描 articles/
目录里的 meta.json（已写完但没登记的也算），按日期倒序，排除当前这篇。

用法：
  python3 scripts/past_articles.py --exclude 2026-12-05-attention-judgment --limit 4
  python3 scripts/past_articles.py --format md      # 默认输出 markdown 列表
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def collect() -> list[dict]:
    items: dict[str, dict] = {}

    hist = ROOT / "state" / "history.json"
    if hist.exists():
        data = json.loads(hist.read_text(encoding="utf-8"))
        for run in data.get("runs") or []:
            title = run.get("title") or ""
            slug = run.get("slug") or run.get("article_dir") or ""
            if title:
                items[slug or title] = {"title": title, "slug": slug, "date": run.get("date", "")}

    for meta_path in (ROOT / "articles").glob("*/meta.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        title = meta.get("title")
        if not title or "在这里填写" in title:
            continue
        slug = meta_path.parent.name
        items[slug] = {"title": title, "slug": slug, "date": slug[:10]}

    return sorted(items.values(), key=lambda x: (x.get("date") or "", x["slug"]), reverse=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude", default="", help="当前文章目录名，排除自己")
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--format", default="md", choices=["md", "txt"])
    a = ap.parse_args()

    rows = [r for r in collect() if r["slug"] != a.exclude][: a.limit]
    if not rows:
        print("（还没有往期文章）")
        return 0

    if a.format == "md":
        print("**往期推荐**\n")
        for r in rows:
            print(f"- {r['title']}")
    else:
        for r in rows:
            print(f"{r['date']}  {r['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
