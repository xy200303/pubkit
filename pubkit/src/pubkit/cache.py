"""分账号隔离状态存储：多平台图床哈希缓存（按 account + platform 双重隔离）与选题样式轮换记录。"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from .env import STATE_ACCOUNTS_DIR, WORKSPACE_ROOT, AccountConfig

ROOT = WORKSPACE_ROOT
GLOBAL_HISTORY_FILE = WORKSPACE_ROOT / "state" / "history.json"

STYLE_POOL: list[tuple[str, str]] = [
    ("doocs-default", "#0F4C81"),
    ("doocs-grace", "#2F5D50"),
    ("doocs-simple", "#B3414A"),
    ("knowledge-base", "#4B3F72"),
    ("morandi-forest", "#2F5D50"),
    ("doocs-default", "#C2610F"),
]


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _account_cache_file(account: str | AccountConfig) -> Path:
    if isinstance(account, AccountConfig):
        return account.state_dir / "image-cache.json"
    acct_id = (account or "_default").strip() or "_default"
    return STATE_ACCOUNTS_DIR / acct_id / "image-cache.json"


def _account_history_file(account: str | AccountConfig | None) -> Path:
    if isinstance(account, AccountConfig):
        return account.state_dir / "history.json"
    if isinstance(account, str) and account.strip():
        return STATE_ACCOUNTS_DIR / account.strip() / "history.json"
    return GLOBAL_HISTORY_FILE


def file_digest(path: str | Path) -> str:
    p = Path(path)
    raw = p.read_bytes()
    h = hashlib.sha256(raw).hexdigest()[:24]
    return f"{h}-{len(raw)}"


def get_cached_image(account: str | AccountConfig, platform: str, path: str | Path) -> str:
    """读取指定账号 + 指定平台（wechat / csdn / zhihu）下同一张本地图片的图床直链。"""
    p = Path(path)
    if not p.exists():
        return ""
    key = f"{platform}:{file_digest(p)}"
    store = _read_json(_account_cache_file(account), {})
    hit = store.get(key)
    if isinstance(hit, dict):
        return str(hit.get("url") or "")
    return ""


def set_cached_image(account: str | AccountConfig, platform: str, path: str | Path, url: str) -> None:
    if not url:
        return
    p = Path(path)
    if not p.exists():
        return
    cache_file = _account_cache_file(account)
    key = f"{platform}:{file_digest(p)}"
    store = _read_json(cache_file, {})
    store[key] = {
        "platform": platform,
        "url": url,
        "name": p.name,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if len(store) > 1200:
        store = dict(list(store.items())[-1200:])
    _write_json(cache_file, store)


def load_history(account: str | AccountConfig | None = None) -> dict[str, Any]:
    data = _read_json(_account_history_file(account), {"used_urls": [], "runs": [], "last_style": {}})
    data.setdefault("used_urls", [])
    data.setdefault("runs", [])
    data.setdefault("last_style", {})
    return data


def pick_wechat_style(account: str | AccountConfig | None = None) -> tuple[str, str]:
    """按账号独立轮换公众号主题与主色，避免同号连续两期撞款。"""
    last = load_history(account).get("last_style") or {}
    last_combo = (last.get("theme"), last.get("primary_color"))
    for combo in STYLE_POOL:
        if combo != last_combo:
            return combo
    return STYLE_POOL[0]


def record_history(
    account: str | AccountConfig,
    title: str,
    platforms_result: dict[str, Any],
    source_urls: list[str] | None = None,
    style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    hist_file = _account_history_file(account)
    data = load_history(account)
    urls = [u for u in (source_urls or []) if u]
    data["used_urls"] = sorted(set(data["used_urls"]) | set(urls))
    acct_id = account.account_id if isinstance(account, AccountConfig) else str(account)
    data["runs"].append(
        {
            "date": time.strftime("%Y-%m-%d"),
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "account": acct_id,
            "title": title,
            "platforms": platforms_result,
            "urls": urls,
            "style": style or {},
        }
    )
    data["runs"] = data["runs"][-150:]
    if style:
        data["last_style"] = style
    _write_json(hist_file, data)
    return {"account": acct_id, "used_urls": len(data["used_urls"]), "runs": len(data["runs"])}
