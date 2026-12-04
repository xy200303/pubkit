"""用 BrowserPilot SDK 做「等待」，替代 editor.py 里的固定 sleep。

为什么要它：微信后台是 SPA，动作发出后 DOM 要过一会儿才变。以前一律 sleep(0.6)，
短了没等到、长了白等，偶发失败基本都出在这里。

只借 SDK 的等待能力，动作仍走原来的 MCP 调用，避免两套客户端抢控制权。
SDK 不可用时全部降级为 sleep，不影响现有流程。
"""
from __future__ import annotations

import time

_SDK = None
_SDK_ERROR = ""
_ACTIVE = None


def _sdk():
    global _SDK, _SDK_ERROR
    if _SDK is not None or _SDK_ERROR:
        return _SDK
    try:
        from browserpilot import launch  # noqa: PLC0415

        _SDK = launch()
    except Exception as e:  # noqa: BLE001
        _SDK_ERROR = str(e)
        _SDK = None
    return _SDK


def _focus(url_part: str = "mp.weixin.qq.com"):
    """把目标标签切到前台，locator 才有明确的作用对象。"""
    global _ACTIVE
    bp = _sdk()
    if bp is None:
        return None
    try:
        for t in bp.tabs.list():
            if url_part in (t.get("url") or ""):
                if _ACTIVE != t["id"]:
                    bp.tabs.activate(t["id"])
                    _ACTIVE = t["id"]
                    time.sleep(0.15)
                return bp
    except Exception:  # noqa: BLE001
        return None
    return None


def wait_visible(selector: str = "", xpath: str = "", timeout: float = 8, fallback: float = 0.6) -> bool:
    """等元素可见。成功返回 True；SDK 不可用/超时返回 False（并 sleep 兜底）。"""
    bp = _focus()
    if bp is None:
        time.sleep(fallback)
        return False
    sel = xpath if xpath else selector
    if not sel:
        time.sleep(fallback)
        return False
    try:
        bp.locator(sel).first.wait_for(state="visible", timeout=int(timeout * 1000))
        return True
    except Exception:  # noqa: BLE001
        time.sleep(fallback)
        return False


def wait_text(needle: str, timeout: float = 8, fallback: float = 0.6) -> bool:
    """等页面上出现某段文字（用 body 的 locator 轮询文本）。"""
    bp = _focus()
    if bp is None:
        time.sleep(fallback)
        return False
    deadline = time.time() + timeout
    try:
        body = bp.locator("body").first
        while time.time() < deadline:
            txt = body.text_content() or ""
            if needle in txt:
                return True
            time.sleep(0.2)
    except Exception:  # noqa: BLE001
        pass
    time.sleep(fallback)
    return False


def available() -> bool:
    return _sdk() is not None


def status() -> dict:
    bp = _sdk()
    return {"ok": bp is not None, "error": _SDK_ERROR, "sdk": getattr(bp, "sdk_version", None) if bp else None}
