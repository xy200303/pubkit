"""pubkit 统一启动入口：

1. 无子命令运行（`python -m pubkit`）：作为 stdio MCP 服务启动（由 .agents/plugins/pubkit 自动挂载）；
2. 命令行直调（Windows `pubkit\\pubkit.cmd` 或 Linux/macOS `./pubkit/pubkit`）：
   - pubkit status [--platforms wechat,csdn,zhihu]
   - pubkit render articles/<slug>
   - pubkit sync articles/<slug> [--platforms wechat,csdn,zhihu]
   - pubkit verify articles/<slug>
   - pubkit publish articles/<slug> --expect-title "标题" [--platforms ...] [--confirm]
   - pubkit tools
   - pubkit call <tool_name> [key=val ...] [--json-file args.json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from .server import (
    csdn_publish,
    mcp,
    md_render,
    pub_publish,
    pub_status,
    pub_sync_drafts,
    pub_verify_article,
    wx_past_articles,
    wx_publish,
    wx_sync_html,
    zhihu_publish,
)


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if reconf:
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def _print_json(data: Any) -> int:
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if isinstance(data, dict) and data.get("ok") is False:
        return 1
    return 0


def _coerce_val(raw: str) -> Any:
    low = raw.lower()
    if low in ("true", "false"):
        return low == "true"
    if raw.startswith(("[", "{")):
        return json.loads(raw)
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def _cmd_tools() -> int:
    tools = asyncio.run(mcp.list_tools())
    rows = []
    for t in tools:
        schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {}
        req = set(schema.get("required") or [])
        args = [f"{k}*" if k in req else k for k in (schema.get("properties") or {}).keys()]
        rows.append(
            {
                "name": t.name,
                "args": args,
                "description": (t.description or "").splitlines()[0],
            }
        )
    return _print_json({"count": len(rows), "tools": rows})


def _cmd_call(tool_name: str, kv_tokens: list[str], json_file: str) -> int:
    payload: dict[str, Any] = {}
    if json_file:
        payload.update(json.loads(Path(json_file).expanduser().read_text(encoding="utf-8")))
    for tok in kv_tokens:
        if tok.startswith("{"):
            payload.update(json.loads(tok))
        elif "=" in tok:
            k, v = tok.split("=", 1)
            payload[k.lstrip("-").replace("-", "_")] = _coerce_val(v)
        else:
            print(json.dumps({"ok": False, "error": f"参数格式应为 key=value：{tok}"}, ensure_ascii=False), file=sys.stderr)
            return 2

    res = asyncio.run(mcp.call_tool(tool_name, payload))
    # FastMCP call_tool 在不同小版本可能返回序列或 CallToolResult
    items = getattr(res, "content", res) if not isinstance(res, (list, tuple)) else res
    texts = [getattr(x, "text", str(x)) for x in (items or [])]
    out_str = "\n".join(texts).strip()
    try:
        parsed = json.loads(out_str)
        return _print_json(parsed)
    except Exception:  # noqa: BLE001
        print(out_str)
        return 0


def main() -> None:
    _utf8_stdio()
    ap = argparse.ArgumentParser(prog="pubkit", description="微信公众号 · CSDN · 知乎 一稿三投 MCP 服务与 CLI")
    ap.add_argument("--http", action="store_true", help="以 HTTP 模式启动 MCP 服务（默认端口 8765）")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)

    sub = ap.add_subparsers(dest="cmd")

    p_status = sub.add_parser("status", help="检查多账号或指定账号的 BrowserPilot 环境、三端登录态与专栏列表")
    p_status.add_argument("--account", default="", help="指定账号标识（留空扫描 accounts/*.env 全部账号）")
    p_status.add_argument("--platforms", default="wechat,csdn,zhihu")

    p_render = sub.add_parser("render", help="本地离线编译三端排版文件并校验 meta.json")
    p_render.add_argument("article_dir")

    p_sync = sub.add_parser("sync", help="一键将文章同步到三端草稿箱（自动传图、转格式、原地改稿）")
    p_sync.add_argument("article_dir")
    p_sync.add_argument("--platforms", default="wechat,csdn,zhihu")

    p_verify = sub.add_parser("verify", help="发前自检：配图与封面是否齐全、草稿是否落后于本地改动")
    p_verify.add_argument("article_dir")

    p_html = sub.add_parser("sync-html", help="将自定义内联 HTML 文件通过官方接口零损同步至指定公众号草稿箱")
    p_html.add_argument("html_path")
    p_html.add_argument("--account", required=True)
    p_html.add_argument("--title", required=True)
    p_html.add_argument("--cover", required=True, help="封面图片路径（公众号官方草稿接口必填）")
    p_html.add_argument("--digest", default="")
    p_html.add_argument("--author", default="")

    for sub_cmd, label in (("publish-wx", "微信公众号"), ("publish-csdn", "CSDN"), ("publish-zhihu", "知乎专栏")):
        p_single = sub.add_parser(sub_cmd, help=f"单独一键同步并发表到{label}（默认预检，加 --confirm 正式发表）")
        p_single.add_argument("article_dir")
        p_single.add_argument("--confirm", action="store_true")
        p_single.add_argument("--no-auto-sync", action="store_true")

    p_pub = sub.add_parser("publish", help="多平台联合快速发表文章（单端可用 publish-wx / publish-csdn / publish-zhihu）")
    p_pub.add_argument("article_dir")
    p_pub.add_argument("--expect-title", default="", help="可选：额外核对期望标题（留空直接采用 meta.json 标题）")
    p_pub.add_argument("--platforms", default="wechat,csdn,zhihu")
    p_pub.add_argument("--confirm", action="store_true")
    p_pub.add_argument("--no-auto-sync", action="store_true", help="跳过发前自动同步草稿检查")

    p_past = sub.add_parser("past", help="只读指定公众号后台「发表记录」生成文末往期推荐 Markdown")
    p_past.add_argument("--account", required=True)
    p_past.add_argument("--exclude", default="", help="排除指定文章标题")
    p_past.add_argument("--limit", type=int, default=4)
    p_past.add_argument("--no-links", action="store_true", help="仅输出纯标题列表，不附带文章链接")

    sub.add_parser("tools", help="列出全部可用 MCP 工具")

    p_call = sub.add_parser("call", help="直接调用任意 MCP 工具")
    p_call.add_argument("tool_name")
    p_call.add_argument("args", nargs="*")
    p_call.add_argument("--json-file", default="")

    ns = ap.parse_args()

    if ns.cmd == "status":
        raise SystemExit(_print_json(pub_status(account=ns.account, platforms=ns.platforms)))
    if ns.cmd == "render":
        raise SystemExit(_print_json(md_render(article_dir=ns.article_dir)))
    if ns.cmd == "sync":
        raise SystemExit(_print_json(pub_sync_drafts(article_dir=ns.article_dir, platforms=ns.platforms)))
    if ns.cmd == "verify":
        raise SystemExit(_print_json(pub_verify_article(article_dir=ns.article_dir)))
    if ns.cmd == "sync-html":
        raise SystemExit(
            _print_json(
                wx_sync_html(
                    account=ns.account,
                    title=ns.title,
                    html_path=ns.html_path,
                    cover=ns.cover,
                    digest=ns.digest,
                    author=ns.author,
                )
            )
        )
    if ns.cmd == "publish-wx":
        raise SystemExit(_print_json(wx_publish(article_dir=ns.article_dir, confirm=ns.confirm, auto_sync=not ns.no_auto_sync)))
    if ns.cmd == "publish-csdn":
        raise SystemExit(_print_json(csdn_publish(article_dir=ns.article_dir, confirm=ns.confirm, auto_sync=not ns.no_auto_sync)))
    if ns.cmd == "publish-zhihu":
        raise SystemExit(_print_json(zhihu_publish(article_dir=ns.article_dir, confirm=ns.confirm, auto_sync=not ns.no_auto_sync)))
    if ns.cmd == "publish":
        raise SystemExit(
            _print_json(
                pub_publish(
                    article_dir=ns.article_dir,
                    expect_title=ns.expect_title,
                    platforms=ns.platforms,
                    confirm=ns.confirm,
                    auto_sync=not ns.no_auto_sync,
                )
            )
        )
    if ns.cmd == "past":
        raise SystemExit(
            _print_json(
                wx_past_articles(
                    account=ns.account,
                    exclude=ns.exclude,
                    limit=ns.limit,
                    links=not ns.no_links,
                )
            )
        )
    if ns.cmd == "tools":
        raise SystemExit(_cmd_tools())
    if ns.cmd == "call":
        raise SystemExit(_cmd_call(ns.tool_name, ns.args, ns.json_file))

    if ns.http:
        import uvicorn

        uvicorn.run("pubkit.server:app", host=ns.host, port=ns.port, log_level="info", factory=True)
        return

    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
