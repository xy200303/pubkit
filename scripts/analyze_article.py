#!/usr/bin/env python3
"""拆解一篇公众号文章的结构，用来「学别人怎么写」。

用法：
  python3 scripts/analyze_article.py <url> [<url> ...]
  python3 scripts/analyze_article.py --file /tmp/page.html --name "标题"

输出（每篇）：
  标题 / 正文字数 / 段数 / 段均字数 / 图片数 / 小标题数
  每 500 字配图数 / 首段字数 / 平均句长 / 问句数 / 数字出现次数
  首段摘录 / 小标题列表（前三）
"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from html import unescape

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "replace")


def strip_tags(h: str) -> str:
    h = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", h, flags=re.S | re.I)
    h = re.sub(r"<br\s*/?>", "\n", h, flags=re.I)
    h = re.sub(r"</(p|section|div|h[1-6]|li|blockquote)>", "\n", h, flags=re.I)
    h = re.sub(r"<[^>]+>", "", h)
    h = unescape(h)
    h = re.sub(r"[ \t\u3000]+", " ", h)
    return h


def analyze(html: str, name: str = "") -> dict:
    title = ""
    for pat in (r'<meta property="og:title" content="([^"]*)"',
                r'var msg_title = "([^"]*)"',
                r"<h1[^>]*>(.*?)</h1>"):
        m = re.search(pat, html, re.S)
        if m:
            title = unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
            if title:
                break

    i = html.find('id="js_content"')
    if i >= 0:
        close = html.find(">", i)
        seg = html[close + 1:]
    else:
        seg = html
    # 只取正文块，避免把页脚评论算进去
    end = seg.find('id="js_pc_qr_code"')
    if end > 0:
        seg = seg[:end]

    text = strip_tags(seg)
    paras = [p.strip() for p in text.split("\n") if len(p.strip()) > 1]
    body = "".join(paras)
    n_chars = len(re.sub(r"\s", "", body))
    n_imgs = len(re.findall(r"<img", seg))
    heads = re.findall(r"<h[1-6][^>]*>(.*?)</h[1-6]>", seg, re.S)
    heads = [unescape(re.sub(r"<[^>]+>", "", h)).strip() for h in heads]
    heads = [h for h in heads if h]

    sentences = [s for s in re.split(r"[。！？!?]", body) if len(s.strip()) > 1]
    q = len(re.findall(r"[？?]", body))
    nums = len(re.findall(r"\d+(?:\.\d+)?%?", body))

    return {
        "name": name or title,
        "title": title,
        "chars": n_chars,
        "paras": len(paras),
        "avg_para": round(n_chars / len(paras), 1) if paras else 0,
        "imgs": n_imgs,
        "imgs_per_500": round(n_imgs / max(n_chars, 1) * 500, 2),
        "headings": len(heads),
        "heading_samples": heads[:3],
        "sentences": len(sentences),
        "avg_sentence": round(n_chars / len(sentences), 1) if sentences else 0,
        "questions": q,
        "numbers": nums,
        "first_para": (paras[0][:90] if paras else ""),
        "last_para": (paras[-1][:90] if paras else ""),
        "para_len_top5": sorted((len(p) for p in paras), reverse=True)[:5],
    }


def show(r: dict) -> None:
    print(f"\n=== {r['name'][:60] or r['title'][:60]} ===")
    print(f"标题      {r['title'][:70]}")
    print(f"正文      {r['chars']} 字 / {r['paras']} 段 / 段均 {r['avg_para']} 字")
    print(f"配图      {r['imgs']} 张（每 500 字 {r['imgs_per_500']} 张）")
    print(f"小标题    {r['headings']} 个 {r['heading_samples']}")
    print(f"句子      均长 {r['avg_sentence']} 字 / 问句 {r['questions']} 句 / 数字 {r['numbers']} 处")
    print(f"首段      {r['first_para']}")
    print(f"末段      {r['last_para']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--file")
    ap.add_argument("--name", default="")
    a = ap.parse_args()

    if a.file:
        show(analyze(open(a.file, encoding="utf-8", errors="replace").read(), a.name))
        return 0

    if not a.urls:
        print("需要 URL 或 --file", file=sys.stderr)
        return 1

    for u in a.urls:
        try:
            show(analyze(fetch(u), u))
        except Exception as e:  # noqa: BLE001
            print(f"\n=== {u[:60]} ===\n抓取失败：{e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
