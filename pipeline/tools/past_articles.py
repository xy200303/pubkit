#!/usr/bin/env python3
"""生成文末「往期推荐」，只列公众号后台里**已发表**的文章。

为什么不用官方接口：未认证订阅号没有 freepublish 权限（48001），
只能用浏览器里已登录的公众号后台查「发表记录」。

  python3 pipeline/tools/past_articles.py --account geekxiaoyun --limit 4
  python3 pipeline/tools/past_articles.py --account geekxiaoyun --exclude "当前标题" --links
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

JS = """(()=>{const tok=(location.href.split('token=')[1]||'').split('&')[0];
if(!tok)return JSON.stringify({err:'no token'});
const x=new XMLHttpRequest();
x.open('GET','/cgi-bin/appmsg?token='+tok+'&lang=zh_CN&f=json&ajax=1&random='+Math.random()
+'&action=list_ex&begin=0&count=%d&type=9&query_type=0',false);
x.send();const j=JSON.parse(x.responseText);
return JSON.stringify({total:j.app_msg_cnt,list:(j.app_msg_list||[]).map(a=>({
  title:a.title, link:a.link
}))})})()"""


class BP:
    def __init__(self) -> None:
        cfg = json.loads(Path(os.path.expanduser("~/.config/BrowserPilot/mcp.json")).read_text())
        self.tok, self.url, self.sid = cfg["token"], cfg["url"], None
        self.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                "clientInfo": {"name": "past-articles", "version": "1"}})
        try:
            self.rpc("notifications/initialized", {})
        except Exception:  # noqa: BLE001
            pass

    def rpc(self, method, params=None):
        h = {"Authorization": "Bearer " + self.tok, "Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        body = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            body["params"] = params
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=h, method="POST")
        r = urllib.request.urlopen(req, timeout=60)
        self.sid = r.headers.get("Mcp-Session-Id") or self.sid
        return [json.loads(l[6:]) for l in r.read().decode().splitlines() if l.startswith("data: ")]

    def call(self, tool, **args):
        res = self.rpc("tools/call", {"name": tool, "arguments": args})
        return json.loads(res[0]["result"]["content"][0]["text"])


def account_env(account: str) -> dict:
    p = ROOT / "accounts" / f"{account}.env"
    if not p.exists():
        raise SystemExit(f"找不到账号配置：{p}")
    env = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*([A-Z_]+)\s*=\s*(.*)$", line)
        if m:
            env[m.group(1)] = m.group(2).strip()
    return env


def fetch_published(account: str, count: int = 30) -> list[dict]:
    env = account_env(account)
    bp = BP()
    tabs = bp.call("tab_list").get("tabs", [])
    mp = [t for t in tabs if "mp.weixin.qq.com" in (t.get("url") or "")]
    if mp:
        tab = mp[0]["id"]
    else:
        tab = bp.call("tab_open", url="https://mp.weixin.qq.com/", env=env.get("BROWSERPILOT_ENV") or "env-default")["tabId"]
    r = bp.call("page_script", tabId=tab, source=JS % count)
    data = json.loads(r.get("value") or "{}")
    if data.get("err"):
        raise SystemExit("公众号后台没有登录，先扫码。")
    return data.get("list") or []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", required=True)
    ap.add_argument("--exclude", default="")
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--links", action="store_true")
    a = ap.parse_args()

    items = fetch_published(a.account, 30)
    rows = [x for x in items if (x.get("title") or "").strip() != a.exclude.strip()][: a.limit]
    if not rows:
        print("（没有已发表的文章）")
        return 0

    print("**往期推荐**\n")
    for x in rows:
        t = (x.get("title") or "").strip()
        print(f"- [{t}]({x['link']})" if a.links and x.get("link") else f"- {t}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
