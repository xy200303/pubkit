#!/usr/bin/env python3
"""把 doocs 的主题 CSS 转成 wxmd 能直接用的静态样式。

doocs 的样式靠 CSS 变量 + calc() 组织，juice 解析不了。这里在构建期把变量算成具体值，
主色留占位符 __PRIMARY__，运行时替换。

产物：libs/wxmd/themes/doocs-{default,grace,simple}.css
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "doocs-md" / "packages" / "shared" / "src" / "configs" / "theme-css"
DST = ROOT / "libs" / "wxmd" / "themes"

VARS = {
    "--md-primary-color": "__PRIMARY__",
    "--md-font-family": "-apple-system,BlinkMacSystemFont,'PingFang SC','Helvetica Neue','Microsoft YaHei',sans-serif",
    "--md-font-size": "16px",
    "--md-line-height": "1.75",
    "--md-block-spacing": "1",
    "--md-link-color": "__PRIMARY__",
    "--foreground": "222 12% 12%",
}

CALC = re.compile(r"calc\(\s*([\d.]+)(px|em|rem|%)?\s*([*/])\s*([\d.]+)\s*\)")


def simplify(css: str) -> str:
    for k, v in VARS.items():
        css = css.replace(f"var({k})", v)
    css = css.replace("hsl(var(--foreground))", "#1f2328")
    css = re.sub(r"var\(--[\w-]+\)", "0", css)
    for _ in range(4):
        new = CALC.sub(lambda m: f"{round(float(m.group(1)) * float(m.group(4)) if m.group(3) == '*' else float(m.group(1)) / float(m.group(4)), 3)}{m.group(2) or ''}", css)
        if new == css:
            break
        css = new
    return css


def build(name: str) -> None:
    base = (SRC / "base.css").read_text(encoding="utf-8")
    theme = (SRC / f"{name}.css").read_text(encoding="utf-8")
    root = ":root {" + "".join(f"\n  {k}: {v};" for k, v in VARS.items()) + "\n}\n\n"
    css = simplify(root + base + "\n" + theme)
    css = css.replace("#output", "#wemd")          # wxmd 的容器 id 是 wemd
    out = DST / f"doocs-{name}.css"
    out.write_text(css, encoding="utf-8")
    print(out.name, len(css))


if __name__ == "__main__":
    for n in ("default", "grace", "simple"):
        build(n)
