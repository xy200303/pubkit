"""BrowserPilot MCP 客户端：通过 HTTP 调本机浏览器，带重试与等待原语。"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from typing import Any

BP_CONFIG = os.path.expanduser("~/.config/BrowserPilot/mcp.json")
DEFAULT_DISPLAY = os.environ.get("WXKIT_DISPLAY", ":1.0")


class BPError(RuntimeError):
    pass


class BrowserPilot:
    def __init__(self, url: str | None = None, token: str | None = None, timeout: int = 180):
        cfg = {}
        if os.path.exists(BP_CONFIG):
            cfg = json.load(open(BP_CONFIG))
        self.url = url or cfg.get("url") or "http://127.0.0.1:39221/mcp"
        self.token = token or cfg.get("token")
        if not self.token:
            raise BPError("找不到 BrowserPilot token（~/.config/BrowserPilot/mcp.json）")
        self.timeout = timeout
        self.sid: str | None = None
        self._initialized = False

    # ---------- 协议层 ----------
    def _post(self, payload: dict) -> list[dict]:
        headers = {
            "Authorization": "Bearer " + self.token,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.sid:
            headers["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(
            self.url, data=json.dumps(payload).encode(), headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid:
                self.sid = sid
            body = r.read().decode() or ""
        out = []
        for line in body.splitlines():
            if line.startswith("data: "):
                out.append(json.loads(line[6:]))
        return out

    def _ensure_init(self):
        if self._initialized:
            return
        try:
            self._post(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "wxkit", "version": "1.0"},
                    },
                }
            )
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
            self._initialized = True
        except Exception:
            self._initialized = False
            raise

    # ---------- 工具调用 ----------
    def call(self, tool: str, retry: int = 3, **args: Any) -> Any:
        last: Exception | None = None
        for attempt in range(retry):
            try:
                self._ensure_init()
                res = self._post(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": tool, "arguments": args},
                    }
                )
                if not res:
                    raise BPError("空响应")
                msg = res[0]
                if "error" in msg:
                    raise BPError(str(msg["error"]))
                result = msg.get("result", {})
                texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
                raw = "\n".join(texts)
                try:
                    obj = json.loads(raw)
                except Exception:
                    obj = {"ok": True, "raw": raw}
                if isinstance(obj, dict) and obj.get("ok") is False:
                    raise BPError(obj.get("error") or "unknown browser error")
                return obj
            except Exception as e:  # noqa: BLE001
                last = e
                self.sid = None
                self._initialized = False
                time.sleep(0.8 * (attempt + 1))
        raise BPError(f"{tool} 调用失败：{last}")

    def js(self, tab: str, source: str) -> Any:
        r = self.call("page_script", tabId=tab, source=source)
        return r.get("value")

    def js_json(self, tab: str, source: str) -> Any:
        v = self.js(tab, source)
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return v
        return v

    # ---------- 等待原语 ----------
    def wait_js(self, tab: str, source: str, timeout: float = 20.0, interval: float = 0.4, desc: str = "") -> Any:
        """source 必须返回 JSON 字符串；返回 None/False 视为未就绪。"""
        deadline = time.time() + timeout
        last_err: Exception | None = None
        while time.time() < deadline:
            try:
                v = self.js_json(tab, source)
                if v:
                    return v
            except Exception as e:  # noqa: BLE001
                last_err = e
            time.sleep(interval)
        raise BPError(f"等待超时：{desc or source[:60]}{f'（{last_err}）' if last_err else ''}")

    def wait_text(self, tab: str, text: str, timeout: float = 20.0) -> Any:
        src = (
            "(()=>{const t=%s;const hit=[...document.querySelectorAll('a,button,span,div')]"
            ".some(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&(e.innerText||'').trim()===t});"
            "return JSON.stringify(hit)})()" % json.dumps(text)
        )
        return self.wait_js(tab, src, timeout=timeout, desc=f"文本「{text}」出现")

    # ---------- 点击助手 ----------
    def click_text(self, tab: str, text: str, exact: bool = True, retry: int = 2) -> None:
        last = None
        for _ in range(retry):
            try:
                self.call(
                    "page_click",
                    tabId=tab,
                    text=text,
                    textMatch="exact" if exact else "contains",
                )
                return
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(0.6)
        raise BPError(f"点击「{text}」失败：{last}")

    def click_js(self, tab: str, predicate_js: str, last: bool = True) -> bool:
        """按条件找可见元素并点击；last=True 取最后一个（弹窗里的按钮通常在文档后部）。"""
        src = (
            "(()=>{const pick=%s;"
            "const els=[...document.querySelectorAll('a,button,span,div')].filter(pick)"
            ".filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0});"
            "if(!els.length)return JSON.stringify(false);"
            "const el=%s;el.click();return JSON.stringify(true)})()"
            % (predicate_js, "els[els.length-1]" if last else "els[0]")
        )
        return bool(self.js_json(tab, src))

    # ---------- 剪贴板 ----------
    def set_clipboard_html(self, html_path: str, display: str = DEFAULT_DISPLAY) -> None:
        """把 HTML 文件写成 text/html 剪贴板，供真实 Ctrl+V 粘贴（内联样式得以保留）。"""
        env = os.environ.copy()
        env["DISPLAY"] = display
        subprocess.run(
            ["xclip", "-selection", "clipboard", "-t", "text/html", "-i", html_path],
            env=env,
            check=True,
            timeout=15,
        )
        # 读回确认选择已就绪
        for _ in range(10):
            got = subprocess.run(
                ["xclip", "-selection", "clipboard", "-t", "text/html", "-o"],
                env=env,
                capture_output=True,
                timeout=15,
            )
            if got.returncode == 0 and got.stdout.strip():
                return
            time.sleep(0.2)
        raise BPError("剪贴板写入失败（xclip 未就绪）")
