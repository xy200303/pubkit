#!/usr/bin/env python3
"""发文前检查：挡住「图没了」「全是二手来源」这类低级失误。

  python3 scripts/check_article.py articles/<slug>

检查项：
  1. 正文至少 2 张配图，且每张引用的文件都存在
  2. 封面文件存在，且 meta 里指对了
  3. 至少一个一手来源（arxiv / 官方文档 / 官方博客 / 论文 DOI）
  4. 正文没有残留的 mmbiz 直链（应该是本地路径）
  5. 段落平均长度 ≤ 60 字（太长的段落读起来累）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

PRIMARY = re.compile(r"arxiv\.org|doi\.org|github\.com|openreview|\.edu/|\.gov/|cnstock\.com|huggingface\.co|lmsys\.org|官方|报告|Technical Report", re.I)


def main() -> int:
    d = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    body = (d / "body.md").read_text(encoding="utf-8")

    problems: list[str] = []

    imgs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", body)
    if len(imgs) < 2:
        problems.append(f"正文只有 {len(imgs)} 张配图，至少 2 张")
    for src in imgs:
        if src.startswith("http"):
            if "mmbiz" in src:
                problems.append("正文里有 mmbiz 直链，应该写本地路径 images/xxx.png")
            continue
        if not (d / src).exists():
            problems.append(f"图片不存在：{src}")

    cover = meta.get("cover", "")
    if not cover:
        problems.append("meta 里没有 cover")
    elif not (d / cover).exists():
        problems.append(f"封面不存在：{cover}")

    sources = meta.get("sources") or []
    if not any(PRIMARY.search(s) for s in sources):
        problems.append("没有一手来源（arxiv / 官方文档 / DOI / GitHub）")

    paras = [p.strip() for p in body.split("\n") if p.strip() and not p.startswith(("#", "!", ">", "-"))]
    chars = len(re.sub(r"\s", "", "".join(paras)))
    avg = chars / max(len(paras), 1)
    if avg > 60:
        problems.append(f"段均 {avg:.0f} 字，偏长（建议 ≤60）")

    print(f"{d.name}: 图 {len(imgs)} 张 / 段均 {avg:.0f} 字 / 来源 {len(sources)} 条")
    if problems:
        for p in problems:
            print("  ✗", p)
        return 1
    print("  ✓ 通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
