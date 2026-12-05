"""微信公众号 HTML 排版引擎：100% 原生调用 @wenyan-md/cli（支持 8 套内置主题 + pipeline/themes 下 13 套主题 + 单篇定制 CSS）。

准则：
1. 绝不做静默降级兜底：未安装 `wenyan` 或编译报错时直接抛出 `RenderError`；
2. 绝不对 `wenyan` 产出的 HTML 做二次正则魔改：脚注、公式、代码高亮、伪元素与内联样式全部交由 `@wenyan-md/core` 原生完成。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .env import WORKSPACE_ROOT

ROOT = WORKSPACE_ROOT
CUSTOM_THEMES_DIR = WORKSPACE_ROOT / "pipeline" / "themes"
ASSETS = WORKSPACE_ROOT / "assets"

WENYAN_BUILTIN_THEMES = {
    "default",
    "lapis",
    "pie",
    "phycat",
    "orangeheart",
    "maize",
    "purple",
    "rainbow",
}

DOOCS_SHORT_ALIAS = {
    "grace": "doocs-grace",
    "simple": "doocs-simple",
}

FONTS = {
    "system": "-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif",
    "serif": "'Songti SC','STSong','SimSun','Noto Serif CJK SC',Georgia,serif",
    "sans": "'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC',sans-serif",
    "kai": "'Kaiti SC','STKaiti','KaiTi','Noto Serif CJK SC',serif",
}


class RenderError(RuntimeError):
    pass


def _find_wenyan_bin() -> str:
    return shutil.which("wenyan") or ""


def list_available_themes() -> list[str]:
    custom = sorted(p.stem for p in CUSTOM_THEMES_DIR.glob("*.css")) if CUSTOM_THEMES_DIR.is_dir() else []
    return sorted(WENYAN_BUILTIN_THEMES | set(custom))


def render_wenyan(
    markdown: str,
    theme: str = "lapis",
    primary_color: str = "#0F4C81",
    font: str = "",
    hl_theme: str = "atom-one-dark",
    footnote: bool = True,
    mac_style: bool = True,
    custom_css: str = "",
    custom_theme_name: str = "",
) -> dict:
    wenyan_bin = _find_wenyan_bin()
    if not wenyan_bin:
        raise RenderError("未安装 wenyan 命令行工具，请先执行：npm install -g @wenyan-md/cli")

    raw_theme = DOOCS_SHORT_ALIAS.get((theme or "lapis").strip().lower(), (theme or "lapis").strip().lower())
    if raw_theme in ("", "auto"):
        raw_theme = "lapis"

    effective_theme = custom_theme_name or raw_theme
    css_content = custom_css.strip()

    if not css_content:
        theme_file = CUSTOM_THEMES_DIR / f"{raw_theme}.css"
        if theme_file.is_file():
            css_content = theme_file.read_text(encoding="utf-8")
            effective_theme = raw_theme
        elif raw_theme not in WENYAN_BUILTIN_THEMES:
            raise RenderError(f"未知公众号主题 {theme!r}；可选主题：{', '.join(list_available_themes())}")

    if css_content and primary_color:
        css_content = re.sub(
            r"(--md-primary-color\s*:\s*)([^;}\n]+)",
            rf"\g<1>{primary_color}",
            css_content,
        )
    font_stack = FONTS.get(font)
    if css_content and font_stack:
        css_content += f"\n#wenyan {{ font-family: {font_stack}; }}\n"

    tmp_md = ""
    tmp_css = ""
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fm:
            fm.write(markdown or "")
            tmp_md = fm.name

        cmd = [
            wenyan_bin,
            "render",
            "-f",
            tmp_md,
            "-h",
            hl_theme,
            "--mac-style" if mac_style else "--no-mac-style",
            "--footnote" if footnote else "--no-footnote",
        ]
        if css_content:
            with tempfile.NamedTemporaryFile("w", suffix=".css", delete=False, encoding="utf-8") as fc:
                fc.write(css_content)
                tmp_css = fc.name
            cmd.extend(["-c", tmp_css])
        else:
            cmd.extend(["-t", effective_theme])

        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=120,
        )
        out = proc.stdout.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 or "<section" not in out:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RenderError(f"wenyan 渲染失败：{(err or out)[-400:]}")

        return {
            "ok": True,
            "html": out,
            "theme": effective_theme,
            "hlTheme": hl_theme,
        }
    finally:
        for p in (tmp_md, tmp_css):
            if p:
                try:
                    Path(p).unlink(missing_ok=True)
                except OSError:
                    pass


def render_wechat_html(
    markdown: str,
    renderer: str = "wenyan",
    theme: str = "lapis",
    primary_color: str = "#0F4C81",
    font: str = "",
    footnote: bool = True,
    custom_css: str = "",
    custom_theme_name: str = "",
) -> tuple[str, dict]:
    data = render_wenyan(
        markdown,
        theme=theme,
        primary_color=primary_color,
        font=font,
        footnote=footnote,
        custom_css=custom_css,
        custom_theme_name=custom_theme_name,
    )
    return data["html"], {"renderer": "wenyan", "theme": data.get("theme", theme)}


def save_rendered_html(html: str, out_path: str | Path | None = None) -> str:
    if out_path:
        p = Path(out_path)
    else:
        out_dir = ASSETS / "rendered"
        out_dir.mkdir(parents=True, exist_ok=True)
        p = out_dir / "wechat.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")
    return str(p)
