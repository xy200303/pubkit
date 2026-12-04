"""选题历史：避免天天写同一条新闻。

state/history.json 结构：
{
  "used_urls": ["https://..."],
  "runs": [{"date": "2026-11-23", "title": "...", "preview_url": "...", "urls": [...]}]
}
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

STATE = Path(__file__).resolve().parent.parent / "state" / "history.json"


def load() -> dict[str, Any]:
    if not STATE.exists():
        return {"used_urls": [], "runs": []}
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"used_urls": [], "runs": []}
    data.setdefault("used_urls", [])
    data.setdefault("runs", [])
    return data


def save(data: dict[str, Any]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE)


def used_urls() -> set[str]:
    return set(load().get("used_urls", []))


def record(
    title: str,
    preview_url: str,
    urls: list[str] | None = None,
    style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = load()
    urls = [u for u in (urls or []) if u]
    data["used_urls"] = sorted(set(data["used_urls"]) | set(urls))
    data["runs"].append(
        {
            "date": time.strftime("%Y-%m-%d"),
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "title": title,
            "preview_url": preview_url,
            "urls": urls,
            "style": style or {},
        }
    )
    data["runs"] = data["runs"][-120:]
    data["last_style"] = style or {}
    save(data)
    return {"used": len(data["used_urls"]), "runs": len(data["runs"]), "last_style": data["last_style"]}
