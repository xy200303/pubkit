#!/usr/bin/env python3
"""从公众号文章里取配图样本，供学习配图风格。

只负责取图，不做判断：把原图下载到 state/refimages/<slug>/，然后由 agent 看图、
把风格写成一句话存进 state/image-style.md，之后生成配图时按那句话来。

用法：
  python3 scripts/learn_image_style.py <article_url> [--max 5]
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.request
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "refimages"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def image_urls(html: str) -> list[str]:
    i = html.find('id="js_content"')
    seg = html[i:] if i >= 0 else html
    seg = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", seg, flags=re.S | re.I)
    urls = []
    for m in re.finditer(r'<img[^>]+(?:data-src|src)="([^"]+)"', seg):
        u = unescape(m.group(1))
        if u.startswith("//"):
            u = "https:" + u
        if "mmbiz" in u and u not in urls:
            urls.append(u)
    return urls


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--max", type=int, default=5)
    a = ap.parse_args()

    html = fetch(a.url).decode("utf-8", "replace")
    urls = image_urls(html)[: a.max]
    if not urls:
        print("没找到图片")
        return 1

    slug = hashlib.md5(a.url.encode()).hexdigest()[:8]
    d = OUT / slug
    d.mkdir(parents=True, exist_ok=True)

    saved = []
    for n, u in enumerate(urls):
        try:
            data = fetch(u)
        except Exception as e:  # noqa: BLE001
            print(f"第 {n+1} 张失败：{e}")
            continue
        ext = ".png" if "png" in u else ".jpg"
        p = d / f"{n+1}{ext}"
        p.write_bytes(data)
        saved.append(str(p))
        print(p)

    (d / "source.txt").write_text(a.url + "\n", encoding="utf-8")
    print(f"\n共 {len(saved)} 张，目录：{d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
