"""多平台文颜渲染桥接：基于 @wenyan-md/cli 与底层 @wenyan-md/core 语法树输出公众号与知乎 HTML。

准则：
1. 绝不做静默降级兜底：未安装 `wenyan` 或编译报错时直接抛出 `RenderError`；
2. 公众号直接调用 `wenyan render` 原生完成；知乎直接调用 `@wenyan-md/core` 的 `createWenyanCore + getContentForZhihu` 语法树转换，彻底替代手写 Markdown 正则解析器。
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


def _find_wenyan_cli_dir() -> Path:
    """跨平台定位已安装 @wenyan-md/cli 包目录（供 Node 加载其底层 @wenyan-md/core 与 jsdom）。"""
    wenyan_bin = _find_wenyan_bin()
    if not wenyan_bin:
        raise RenderError("未安装 wenyan 命令行工具，请先执行：npm install -g @wenyan-md/cli")

    bin_path = Path(wenyan_bin)
    resolved = bin_path.resolve()

    candidates: list[Path] = [
        # macOS / Linux: bin/wenyan -> .../lib/node_modules/@wenyan-md/cli/dist/cli.js
        resolved.parent.parent,
        # Windows npm / nvm4w: wenyan.cmd 同级的 node_modules/@wenyan-md/cli
        resolved.parent / "node_modules" / "@wenyan-md" / "cli",
        bin_path.parent / "node_modules" / "@wenyan-md" / "cli",
    ]
    if bin_path.suffix.lower() in (".cmd", ".bat", ".ps1") and bin_path.is_file():
        wrapper_txt = bin_path.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"([^\s\"']*node_modules[\\/]+@wenyan-md[\\/]+cli)", wrapper_txt)
        if m:
            raw_rel = m.group(1).replace("%dp0%", str(bin_path.parent) + "/").replace("%~dp0", str(bin_path.parent) + "/")
            candidates.append(Path(raw_rel).resolve())

    for cand in candidates:
        pkg_json = cand / "package.json"
        if pkg_json.is_file() and "@wenyan-md/cli" in pkg_json.read_text(encoding="utf-8", errors="ignore"):
            return cand

    raise RenderError(f"无法从 {wenyan_bin} 定位 @wenyan-md/cli 安装目录，请重新执行：npm install -g @wenyan-md/cli")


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


_ZHIHU_WENYAN_MJS = r"""
import fs from 'node:fs';
import { createWenyanCore, getContentForZhihu } from '@wenyan-md/core';
import { JSDOM } from 'jsdom';

const md = fs.readFileSync(process.argv[1], 'utf-8');
const core = await createWenyanCore({ isConvertMathJax: true, isWechat: false });
const rawHtml = await core.renderMarkdown(md, true);
const dom = new JSDOM(`<body><div id="wenyan">${rawHtml}</div></body>`);
const doc = dom.window.document;
const root = doc.querySelector('#wenyan');

getContentForZhihu(root);

// 1. 补齐知乎原生公式节点属性（eeimg="1" + www.zhihu.com/equation?tex=...）并区分行内/块级容器
root.querySelectorAll('img[data-eeimg]').forEach((img) => {
  const tex = (img.getAttribute('alt') || '').trim();
  img.removeAttribute('data-eeimg');
  img.removeAttribute('style');
  img.setAttribute('eeimg', '1');
  img.setAttribute('src', 'https://www.zhihu.com/equation?tex=' + encodeURIComponent(tex));
  img.setAttribute('alt', tex);
  img.setAttribute('data-formula', tex);

  const parent = img.parentElement;
  if (parent && parent.classList.contains('inline-equation')) {
    parent.replaceWith(img);
  } else if (parent && parent.classList.contains('block-equation')) {
    const p = doc.createElement('p');
    p.appendChild(img);
    parent.replaceWith(p);
  }
});

// 2. 知乎专栏仅支持两级标题（h2 / h3），将最高级标题归一为 h2、其余归一为 h3 并拆掉多余内层 span
const headings = Array.from(root.querySelectorAll('h1, h2, h3, h4, h5, h6'));
if (headings.length > 0) {
  const topLevel = Math.min(...headings.map((h) => Number(h.tagName.slice(1))));
  headings.forEach((h) => {
    const lvl = Number(h.tagName.slice(1));
    const targetTag = lvl <= topLevel ? 'h2' : 'h3';
    const nh = doc.createElement(targetTag);
    if (h.children.length === 1 && h.firstElementChild.tagName === 'SPAN') {
      nh.innerHTML = h.firstElementChild.innerHTML;
    } else {
      nh.innerHTML = h.innerHTML;
    }
    h.replaceWith(nh);
  });
}

// 3. 知乎代码块规范：<pre lang="python"><code class="language-python">纯文本代码</code></pre>
root.querySelectorAll('pre').forEach((pre) => {
  const code = pre.querySelector('code');
  if (!code) return;
  let lang = 'text';
  code.classList.forEach((cls) => {
    if (cls.startsWith('language-')) lang = cls.slice('language-'.length) || 'text';
  });
  pre.setAttribute('lang', lang);
  code.className = `language-${lang}`;
  code.textContent = (code.textContent || '').replace(/\n$/, '');
});

// 4. 独立图片段落转为知乎标准 <figure><img ...><figcaption>...</figcaption></figure>
root.querySelectorAll('p').forEach((p) => {
  if (p.children.length === 1 && p.firstElementChild.tagName === 'IMG') {
    const img = p.firstElementChild;
    if (!img.hasAttribute('eeimg') && (p.textContent || '').trim() === '') {
      const fig = doc.createElement('figure');
      const cleanImg = doc.createElement('img');
      cleanImg.setAttribute('src', img.getAttribute('src') || '');
      cleanImg.setAttribute('data-rawwidth', '1080');
      fig.appendChild(cleanImg);
      const capText = (img.getAttribute('alt') || '').trim();
      if (capText) {
        const cap = doc.createElement('figcaption');
        cap.textContent = capText;
        fig.appendChild(cap);
      }
      p.replaceWith(fig);
    }
  }
});

const compact = root.innerHTML
  .replace(/>\s+(?=<(?:thead|tbody|tr|th|td|\/thead|\/tbody|\/tr|\/table)\b)/g, '>')
  .trim();
process.stdout.write(compact);
"""


def render_zhihu_wenyan(markdown: str) -> str:
    """调用 @wenyan-md/core 语法树与 getContentForZhihu 生成知乎专栏清洁 HTML。"""
    node_bin = shutil.which("node")
    if not node_bin:
        raise RenderError("未安装 Node.js，无法调用 @wenyan-md/core 渲染知乎 HTML")
    cli_dir = _find_wenyan_cli_dir()

    tmp_md = ""
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fm:
            fm.write(markdown or "")
            tmp_md = fm.name

        proc = subprocess.run(
            [node_bin, "--input-type=module", "-e", _ZHIHU_WENYAN_MJS, tmp_md],
            cwd=str(cli_dir),
            capture_output=True,
            timeout=120,
        )
        out = proc.stdout.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RenderError(f"@wenyan-md/core 知乎渲染失败：{(err or out)[-400:]}")
        return out
    finally:
        if tmp_md:
            try:
                Path(tmp_md).unlink(missing_ok=True)
            except OSError:
                pass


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
