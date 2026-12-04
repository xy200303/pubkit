"""wxmd 渲染后端（Markdown → 公众号 HTML，10 套主题）。

WeMD 的主题是「HTML 结构 + CSS」配套的，必须走它自己的 parser + processHtml，
实现见 libs/wxmd（解析 + 主题 + juice 内联 + 微信修补），这里只做进程调用。

可用主题：academic-paper / aurora-glass / bauhaus / cyberpunk-neon / knowledge-base
         luxury-gold / morandi-forest / neo-brutalism / receipt / sunset-film
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIDGE = ROOT / "libs" / "wxmd" / "render.mjs"

THEMES = [
    "academic-paper", "aurora-glass", "bauhaus", "cyberpunk-neon", "knowledge-base",
    "luxury-gold", "morandi-forest", "neo-brutalism", "receipt", "sunset-film",
    "doocs-default", "doocs-grace", "doocs-simple",
]


class WemdError(RuntimeError):
    pass


def available() -> bool:
    return BRIDGE.exists()


def render_wemd(markdown: str, theme: str = "morandi-forest", primary_color: str = "", font: str = "", timeout: int = 180) -> dict:
    if not available():
        raise WemdError(f"找不到 WeMD 桥接脚本：{BRIDGE}")
    if theme not in THEMES:
        raise WemdError(f"未知 WeMD 主题 {theme}；可用：{', '.join(THEMES)}")

    payload = json.dumps({"markdown": markdown, "theme": theme, "options": {"primaryColor": primary_color, "font": font}}, ensure_ascii=False)
    proc = subprocess.run(
        ["node", str(BRIDGE)],
        cwd=str(BRIDGE.parent),
        input=payload.encode(),
        capture_output=True,
        timeout=timeout,
    )
    raw = proc.stdout.decode(errors="replace")
    lines = [l.strip() for l in raw.splitlines() if l.strip().startswith("{")]
    out = lines[-1] if lines else ""
    if not out:
        raise WemdError(f"WeMD 渲染无输出：{proc.stderr.decode(errors='replace')[-400:]}")
    try:
        data = json.loads(out)
    except Exception as e:  # noqa: BLE001
        raise WemdError(f"WeMD 输出非 JSON：{out[:200]}") from e
    if not data.get("ok"):
        raise WemdError(f"WeMD 渲染失败：{data.get('error')}")
    return data
