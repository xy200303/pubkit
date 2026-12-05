"""跨平台 BrowserPilot 客户端（Windows / macOS / Linux）。

特性：
  - 自动发现本机 BrowserPilot mcp.json（支持 .env 覆盖与 CLI 兜底）；
  - 绕过本机系统代理（trust_env=False），防止 Clash 等代理劫持 127.0.0.1；
  - 支持按环境 ID（env-xxx）或环境名称（如「默认」「自媒体」）定位并自动打开对应窗口；
  - 跨平台富文本 HTML 粘贴：优先页内合成 ClipboardEvent('paste') 直注编辑器，无需 xclip，
    失败自动回退系统级 HTML 剪贴板（Windows PowerShell / Linux xclip）+ Ctrl+V。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import requests

from .env import AccountConfig


class BPError(RuntimeError):
    pass


def _discover_bp_config() -> tuple[str, str]:
    candidates = [
        os.path.expandvars(r"%APPDATA%\BrowserPilot\mcp.json"),
        os.path.expanduser("~/Library/Application Support/BrowserPilot/mcp.json"),
        os.path.expanduser("~/.config/BrowserPilot/mcp.json"),
    ]
    for raw in candidates:
        if raw and os.path.isfile(raw):
            try:
                data = json.loads(Path(raw).read_text(encoding="utf-8"))
                return str(data.get("url") or ""), str(data.get("token") or "")
            except Exception:  # noqa: BLE001
                continue
    return "", ""


def _discover_bp_cli() -> str:
    win_cli = os.path.expandvars(r"%LOCALAPPDATA%\Programs\BrowserPilot\resources\cli\browserpilot.exe")
    if win_cli and os.path.isfile(win_cli):
        return win_cli
    return shutil.which("browserpilot") or ""


class BrowserPilot:
    def __init__(self, cfg: AccountConfig | None = None, url: str = "", token: str = "", timeout: int = 120):
        self.cfg = cfg
        disc_url, disc_tok = _discover_bp_config()
        cfg_url = cfg.get("BROWSERPILOT_URL") if cfg else os.environ.get("BROWSERPILOT_URL", "")
        cfg_tok = cfg.get("BROWSERPILOT_TOKEN") if cfg else os.environ.get("BROWSERPILOT_TOKEN", "")
        self.url = url or cfg_url or disc_url or "http://127.0.0.1:39221/mcp"
        self.token = token or cfg_tok or disc_tok
        self.cli_path = _discover_bp_cli()
        if not self.token and not self.cli_path:
            raise BPError("找不到 BrowserPilot 配置（请先打开 BrowserPilot 并在设置中开启 MCP）")

        self.timeout = timeout
        self._lock = threading.Lock()
        self._sid: str | None = None
        self._initialized = False
        self._next_id = 0
        self._session = requests.Session()
        self._session.trust_env = False

    # ---------- MCP RPC 层 ----------
    def _headers(self) -> dict[str, str]:
        h = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self._sid:
            h["Mcp-Session-Id"] = self._sid
        return h

    @staticmethod
    def _decode_response(resp: requests.Response) -> dict[str, Any]:
        text = resp.content.decode("utf-8", errors="replace")
        ctype = resp.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            events: list[str] = []
            for block in text.replace("\r\n", "\n").split("\n\n"):
                lines = [ln[5:].lstrip(" ") for ln in block.splitlines() if ln.startswith("data:")]
                if lines:
                    events.append("\n".join(lines))
            if not events:
                raise BPError(f"BrowserPilot 空流响应（HTTP {resp.status_code}）")
            return json.loads(events[-1])
        if not text.strip():
            return {}
        return json.loads(text)

    def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next_id += 1
        resp = self._session.post(
            self.url,
            headers=self._headers(),
            json={"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params},
            timeout=(2.5, self.timeout),
        )
        sid = resp.headers.get("mcp-session-id") or resp.headers.get("Mcp-Session-Id")
        if sid:
            self._sid = sid
        body = self._decode_response(resp)
        if "error" in body:
            err = body["error"]
            raise BPError(str(err.get("message") if isinstance(err, dict) else err))
        return body.get("result") or {}

    def _ensure_init(self) -> None:
        if self._initialized:
            return
        self._rpc(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pubkit", "version": "0.2.0"},
            },
        )
        self._session.post(
            self.url,
            headers=self._headers(),
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            timeout=(2.5, self.timeout),
        )
        self._initialized = True

    def _call_cli(self, tool: str, args: dict[str, Any]) -> Any:
        if not self.cli_path:
            raise BPError("BrowserPilot HTTP 不可达且未找到 browserpilot CLI")
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(args, tf, ensure_ascii=False)
            tmp_path = tf.name
        try:
            proc = subprocess.run(
                [self.cli_path, "call", tool, "--json-file", tmp_path],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(self.timeout, 60),
            )
            if proc.returncode != 0:
                raise BPError(f"{tool} CLI 调用失败：{(proc.stderr or proc.stdout).strip()}")
            out = proc.stdout.strip()
            obj = json.loads(out) if out else {}
            if isinstance(obj, dict) and obj.get("ok") is False:
                raise BPError(obj.get("error") or f"{tool} 返回 ok=false")
            return obj
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    def call(self, tool: str, retry: int = 2, **args: Any) -> Any:
        clean_args = {k: v for k, v in args.items() if v is not None}
        last: Exception | None = None
        for attempt in range(retry):
            if self.token:
                try:
                    with self._lock:
                        self._ensure_init()
                        result = self._rpc("tools/call", {"name": tool, "arguments": clean_args})
                    texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
                    raw = "\n".join(texts).strip()
                    try:
                        obj = json.loads(raw) if raw else {"ok": True}
                    except Exception:  # noqa: BLE001
                        obj = {"ok": True, "raw": raw}
                    if isinstance(obj, dict) and obj.get("ok") is False:
                        raise BPError(obj.get("error") or f"{tool} 调用失败")
                    return obj
                except requests.RequestException as e:
                    last = e
                    self._sid = None
                    self._initialized = False
                    if self.cli_path:
                        return self._call_cli(tool, clean_args)
                except Exception as e:  # noqa: BLE001
                    last = e
                    self._sid = None
                    self._initialized = False
            elif self.cli_path:
                try:
                    return self._call_cli(tool, clean_args)
                except Exception as e:  # noqa: BLE001
                    last = e
            time.sleep(0.5 * (attempt + 1))
        raise BPError(f"{tool} 调用失败：{last}")

    # ---------- 环境与标签管理 ----------
    def resolve_env(self, env_spec: str = "", ensure_open: bool = True) -> dict[str, Any]:
        """按环境 ID（env-xxx）或显示名称（如 默认 / 自媒体）解析环境，必要时自动打开窗口。"""
        default_spec = self.cfg.bp_env_for() if self.cfg else "env-default"
        spec = (env_spec or default_spec).strip() or "env-default"
        envs = self.call("env_list").get("envs", [])
        hit = next((e for e in envs if e.get("id") == spec), None)
        if not hit:
            hit = next((e for e in envs if (e.get("name") or "").strip() == spec), None)
        if not hit:
            low = spec.lower()
            hit = next(
                (e for e in envs if (e.get("id") or "").lower() == low or (e.get("name") or "").strip().lower() == low),
                None,
            )
        if not hit:
            avail = ", ".join(f"{e.get('id')}({e.get('name')})" for e in envs[:12])
            raise BPError(f"找不到 BrowserPilot 环境 {spec!r}；当前可用环境：{avail}")
        if ensure_open and not hit.get("windowOpen"):
            self.call("env_open", env=hit["id"])
            hit["windowOpen"] = True
        return hit

    def tabs_in_env(self, env_id: str) -> list[dict[str, Any]]:
        tabs = self.call("tab_list").get("tabs", [])
        return [t for t in tabs if t.get("envId") == env_id]

    def find_tab(self, env_id: str, url_keyword: str) -> dict[str, Any] | None:
        tabs = self.tabs_in_env(env_id)
        matches = [t for t in tabs if url_keyword in (t.get("url") or "")]
        return matches[-1] if matches else None

    def ensure_tab(self, env_id: str, url_keyword: str, open_url: str) -> str:
        """在指定环境内复用已有匹配的标签，没有则新建标签并等待加载。"""
        hit = self.find_tab(env_id, url_keyword)
        if hit:
            return hit["id"]
        opened = self.call("tab_open", env=env_id, url=open_url)
        tab_id = opened.get("id") or opened.get("tabId")
        if not tab_id:
            hit = self.find_tab(env_id, url_keyword)
            if not hit:
                tabs = self.tabs_in_env(env_id)
                tab_id = tabs[-1]["id"] if tabs else ""
            else:
                tab_id = hit["id"]
        if not tab_id:
            raise BPError(f"无法在环境 {env_id} 打开标签：{open_url}")
        try:
            self.call("page_wait_load", tabId=tab_id, timeout=25)
        except BPError:
            pass
        return tab_id

    def front_for_handoff(self, env_id: str, tab_id: str = "") -> None:
        """遇到扫码登录或安全验证时，把对应浏览器窗口拉到前台交给用户。"""
        try:
            kwargs: dict[str, Any] = {"env": env_id}
            if tab_id:
                kwargs["tabId"] = tab_id
            self.call("env_front", **kwargs)
        except BPError:
            pass

    def unlock_env(self, env_id: str) -> None:
        """任务正常收尾后解除对应 BrowserPilot 环境的防误触遮罩。"""
        if not env_id:
            return
        try:
            self.call("page_unlock", retry=1, env=env_id)
        except Exception:  # noqa: BLE001
            pass

    # ---------- 页面执行与等待原语 ----------
    def js(self, tab: str, source: str) -> Any:
        r = self.call("page_script", tabId=tab, source=source)
        return r.get("value")

    def js_json(self, tab: str, source: str) -> Any:
        v = self.js(tab, source)
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:  # noqa: BLE001
                return v
        return v

    def wait_js(self, tab: str, source: str, timeout: float = 20.0, interval: float = 0.4, desc: str = "") -> Any:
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
            "(()=>{const t=%s;const hit=[...document.querySelectorAll('a,button,span,div,label,li')]"
            ".some(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&(e.innerText||'').trim()===t});"
            "return JSON.stringify(hit)})()" % json.dumps(text, ensure_ascii=False)
        )
        return self.wait_js(tab, src, timeout=timeout, desc=f"文本「{text}」出现")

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
                time.sleep(0.5)
        raise BPError(f"点击「{text}」失败：{last}")

    def click_js(self, tab: str, predicate_js: str, last: bool = True) -> bool:
        src = (
            "(()=>{const pick=%s;"
            "const els=[...document.querySelectorAll('a,button,span,div,label,li')].filter(pick)"
            ".filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0});"
            "if(!els.length)return JSON.stringify(false);"
            "const el=%s;el.scrollIntoView({block:'center'});el.click();return JSON.stringify(true)})()"
            % (predicate_js, "els[els.length-1]" if last else "els[0]")
        )
        return bool(self.js_json(tab, src))

    def screenshot(self, tab: str, out_path: str | Path, grid: bool = False) -> str:
        res = self.call("page_screenshot", tabId=tab, grid=grid)
        src = res.get("path") if isinstance(res, dict) else ""
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        if src and Path(src).exists():
            out.write_bytes(Path(src).read_bytes())
            return str(out)
        return src or ""

    # ---------- 跨平台富文本 HTML 粘贴 ----------
    @staticmethod
    def _set_system_clipboard_html(html: str) -> bool:
        """兜底：写入操作系统级 HTML 剪贴板（Windows PowerShell / Linux xclip）。"""
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
            tf.write(html)
            tmp_html = tf.name
        try:
            if sys.platform == "win32":
                ps = (
                    f"$h = Get-Content -Raw -Encoding UTF8 '{tmp_html}'; "
                    "Set-Clipboard -AsHtml $h"
                )
                p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=15)
                return p.returncode == 0
            if shutil.which("xclip"):
                env_map = os.environ.copy()
                env_map.setdefault("DISPLAY", ":1.0")
                p = subprocess.run(
                    ["xclip", "-selection", "clipboard", "-t", "text/html", "-i", tmp_html],
                    env=env_map,
                    capture_output=True,
                    timeout=15,
                )
                return p.returncode == 0
        except Exception:  # noqa: BLE001
            return False
        finally:
            try:
                os.unlink(tmp_html)
            except OSError:
                pass
        return False

    def paste_html(self, tab: str, html: str, target_js: str) -> dict[str, Any]:
        """将富文本 HTML 注入 contenteditable 编辑器（ProseMirror / Draft.js 等）。

        优先使用页内合成 ClipboardEvent('paste')（不占用系统剪贴板、支持后台窗口、全平台通用）；
        若编辑器未拦截 synthetic paste，则回退 execCommand('insertHTML')，最后回退系统剪贴板 + Ctrl+V。
        """
        plain = re.sub(r"<[^>]+>", "", html)
        script = (
            "(()=>{const el=%s;if(!el)return JSON.stringify({ok:false,reason:'no-target'});"
            "el.focus();"
            "const sel=window.getSelection();"
            "if(sel&&sel.rangeCount===0){const r=document.createRange();r.selectNodeContents(el);r.collapse(false);sel.removeAllRanges();sel.addRange(r);}"
            "const html=%s;const plain=%s;"
            "let handled=false;"
            "try{const dt=new DataTransfer();dt.setData('text/html',html);dt.setData('text/plain',plain);"
            "const ev=new ClipboardEvent('paste',{bubbles:true,cancelable:true,clipboardData:dt});"
            "handled=!el.dispatchEvent(ev);}catch(e){}"
            "const lenAfterPaste=(el.innerText||'').trim().length;"
            "if(!handled&&lenAfterPaste<4){try{document.execCommand('insertHTML',false,html);}catch(e){}}"
            "return JSON.stringify({ok:true,handled,chars:(el.innerText||'').trim().length})})()"
            % (target_js, json.dumps(html, ensure_ascii=False), json.dumps(plain, ensure_ascii=False))
        )
        res = self.js_json(tab, script) or {}
        if isinstance(res, dict) and res.get("chars", 0) >= max(4, min(20, len(plain.strip()) // 3)):
            return {**res, "mode": "synthetic-paste"}

        # 兜底：系统 HTML 剪贴板 + Ctrl+V
        if self._set_system_clipboard_html(html):
            self.js_json(tab, f"(()=>{{const el={target_js};if(el)el.focus();return true}})()")
            self.call("page_key", tabId=tab, shortcut="ctrl+v")
            time.sleep(0.6)
            chars = self.js_json(tab, f"(()=>JSON.stringify(({target_js}?.innerText||'').trim().length))()") or 0
            return {"ok": chars > 0, "chars": chars, "mode": "os-clipboard"}
        return res if isinstance(res, dict) else {"ok": False}
