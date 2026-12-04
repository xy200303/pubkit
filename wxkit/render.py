"""排版与封面：Markdown -> 公众号可用 HTML（内联样式），以及封面图生成。"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WENYAN = ROOT / "tools" / "node_modules" / ".bin" / "wenyan"
ASSETS = ROOT / "assets"
DRAFTS = ROOT / "drafts"

FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


class RenderError(RuntimeError):
    pass


def render_html(markdown: str, theme: str = "default", highlight: str = "solarized-light", footnote: bool = True) -> str:
    """调用 wenyan 把 Markdown 渲染成带内联样式的 HTML（公众号编辑器可直接粘贴）。"""
    if not WENYAN.exists():
        raise RenderError(f"找不到 wenyan：{WENYAN}")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(markdown)
        md_path = f.name
    try:
        proc = subprocess.run(
            [
                str(WENYAN), "render", "-f", md_path, "-t", theme, "-h", highlight,
                "--footnote" if footnote else "--no-footnote",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            raise RenderError(f"wenyan 渲染失败：{proc.stderr[-500:]}")
        return proc.stdout
    finally:
        os.unlink(md_path)


def save_html(html: str, tag: str = "article") -> str:
    ASSETS.mkdir(parents=True, exist_ok=True)
    path = ASSETS / f"{tag}-{int(time.time())}.html"
    path.write_text(html, encoding="utf-8")
    return str(path)
