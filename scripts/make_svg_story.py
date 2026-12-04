#!/usr/bin/env python3
"""生成可粘进公众号的 SVG 动效长图（点击依次进场 + 循环装饰）。

约束（来自 wechat-svg skill）：
- 不用 id / class / defs / url(#) / foreignObject / JS
- 动画属性只用白名单：opacity/x/y/stroke-dashoffset/fill + animateTransform
- 尺寸写显式像素

用法：
  python3 scripts/make_svg_story.py --out demos/story.svg --title "标题" --steps steps.json
steps.json: [{"tag":"01","head":"...","desc":"..."}, ...]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

W = 1080
PAD = 72
CARD_H = 220
GAP = 36


def esc(t: str) -> str:
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def build(title: str, subtitle: str, steps: list[dict], footer: str, trigger: str = "load") -> str:
    top = 210
    height = top + len(steps) * (CARD_H + GAP) + 260
    colors = ["#2E6BE6", "#37B3A4", "#E0A437", "#B565C8", "#E06B57", "#4FA3D1"]

    inner: list[str] = []
    inner.append(f'<text x="{PAD}" y="110" fill="#FFFFFF" font-size="52" font-weight="bold" '
                 f"font-family=\"'PingFang SC',sans-serif\">{esc(title)}</text>")
    inner.append(f'<text x="{PAD}" y="162" fill="#8C99AD" font-size="26" '
                 f"font-family=\"'PingFang SC',sans-serif\">{esc(subtitle)}</text>")
    inner.append(f'<line x1="{PAD}" y1="{top-40}" x2="{W-PAD}" y2="{top-40}" stroke="#22304A" stroke-width="4"/>')
    inner.append(f'<line x1="{PAD}" y1="{top-40}" x2="{PAD+180}" y2="{top-40}" stroke="#2E6BE6" stroke-width="4" stroke-linecap="round">'
                 f'<animate attributeName="opacity" values="0.35;1;0.35" dur="2.6s" repeatCount="indefinite"/></line>')

    for i, st in enumerate(steps):
        y = top + i * (CARD_H + GAP)
        c = colors[i % len(colors)]
        inner.append(f'<rect x="{PAD}" y="{y}" width="{W-2*PAD}" height="{CARD_H}" rx="20" fill="#141C2E" stroke="{c}" stroke-width="3"/>')
        inner.append(f'<text x="{PAD+40}" y="{y+62}" fill="{c}" font-size="24" font-family="\'PingFang SC\',sans-serif">{esc(st.get("tag",""))}</text>')
        inner.append(f'<text x="{PAD+40}" y="{y+128}" fill="#FFFFFF" font-size="44" font-weight="bold" font-family="\'PingFang SC\',sans-serif">{esc(st.get("head",""))}</text>')
        inner.append(f'<text x="{PAD+40}" y="{y+182}" fill="#8C99AD" font-size="24" font-family="\'PingFang SC\',sans-serif">{esc(st.get("desc",""))}</text>')

    inner.append(f'<text x="{PAD}" y="{height-96}" fill="#5C6A80" font-size="22" '
                 f"font-family=\"'PingFang SC',sans-serif\">{esc(footer)}</text>")

    out: list[str] = ['<section style="margin:0;padding:0;">']
    out.append(f'<svg width="540" height="{int(height/2)}" viewBox="0 0 {W} {height}" '
               f'xmlns="http://www.w3.org/2000/svg" style="display:block;width:100%;height:auto;">')
    out.append(f'<rect x="0" y="0" width="{W}" height="{height}" fill="#0C1220"/>')
    out.append(f'<rect x="0" y="0" width="10" height="{height}" fill="#2E6BE6"/>')
    # 可点击的容器：透明触发器是它的子元素，点击冒泡到容器，begin="click" 才生效
    begin = "click" if trigger == "click" else "0.2s"
    out.append(f'<g opacity="0">')
    out.append(f'<animate attributeName="opacity" from="0" to="1" begin="{begin}" dur="0.8s" fill="freeze" restart="never"/>')
    out.append(f'<animateTransform attributeName="transform" type="translate" from="0 24" to="0 0" begin="{begin}" dur="0.8s" fill="freeze" restart="never"/>')
    out.extend(inner)
    out.append(f'<rect x="0" y="0" width="{W}" height="{height}" fill="#FFFFFF" opacity="0"/>')
    out.append('</g>')
    out.append('</svg>')
    out.append('</section>')
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--steps", required=True)
    ap.add_argument("--footer", default="极客小云")
    ap.add_argument("--trigger", default="load", choices=["load", "click"])
    a = ap.parse_args()
    steps = json.loads(Path(a.steps).read_text(encoding="utf-8"))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(build(a.title, a.subtitle, steps, a.footer, a.trigger), encoding="utf-8")
    print(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
