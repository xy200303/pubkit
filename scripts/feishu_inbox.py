#!/usr/bin/env python3
"""飞书 → 本地收件箱：轮询机器人与你的私聊，把新消息落到 inbox/feishu.jsonl。

只收 sender_type == "user" 的消息（忽略机器人自己发的）。
每 15 秒一轮；首次运行会把历史消息标记为已读，不刷屏。

用法：
  python3 scripts/feishu_inbox.py            # 常驻轮询
  python3 scripts/feishu_inbox.py --once     # 跑一轮就退出（给定时任务用）
  python3 scripts/feishu_inbox.py --take     # 取走未处理消息并清空（agent 用）
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INBOX = ROOT / "inbox"
INBOX_FILE = INBOX / "feishu.jsonl"
STATE = ROOT / "state" / "feishu-seen.json"
CHAT_ID = "oc_f54d1258f95d7c29d07df32e737182d9"
POLL_SECONDS = 15


def lark(args: list[str], timeout: int = 60) -> dict:
    proc = subprocess.run(["lark-cli", *args], capture_output=True, text=True, timeout=timeout)
    out = proc.stdout.strip()
    if not out:
        raise RuntimeError(f"lark-cli 无输出：{proc.stderr[-300:]}")
    try:
        return json.loads(out)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"lark-cli 输出非 JSON：{out[:200]}") from e


def fetch_messages(page_size: int = 20) -> list[dict]:
    data = lark([
        "api", "GET", "/open-apis/im/v1/messages",
        "--params", json.dumps({
            "container_id_type": "chat", "container_id": CHAT_ID,
            "sort_type": "ByCreateTimeDesc", "page_size": page_size,
        }),
    ])
    return ((data.get("data") or {}).get("items")) or []


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:  # noqa: BLE001
        return {"last_ts": "0"}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1))


def ack(text: str = "收到，我去处理") -> None:
    try:
        lark([
            "api", "POST", "/open-apis/im/v1/messages",
            "--params", json.dumps({"receive_id_type": "open_id"}),
            "--data", json.dumps({
                "receive_id": "ou_8ee20ed273462a096339709e1601e1bd",
                "msg_type": "text",
                "content": json.dumps({"text": text}, ensure_ascii=False),
            }, ensure_ascii=False),
        ])
    except Exception as e:  # noqa: BLE001
        print(f"ack failed: {e}", file=sys.stderr)


def poll_once(first_run: bool = False, do_ack: bool = True) -> int:
    st = load_state()
    last = st.get("last_ts", "0")
    items = fetch_messages()
    fresh = []
    for it in sorted(items, key=lambda x: x.get("create_time", "0")):
        ts = it.get("create_time", "0")
        if (it.get("sender") or {}).get("sender_type") != "user":
            continue
        if ts <= last:
            continue
        body = it.get("body") or {}
        try:
            text = json.loads(body.get("content") or "{}").get("text", "")
        except Exception:  # noqa: BLE001
            text = body.get("content", "")
        if not text:
            continue
        fresh.append({"ts": ts, "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(ts) / 1000)),
                      "text": text, "message_id": it.get("message_id", "")})

    if first_run:
        # 首次只记录游标，不写收件箱
        if items:
            st["last_ts"] = max(i.get("create_time", "0") for i in items)
            save_state(st)
        return 0

    if not fresh:
        return 0

    INBOX.mkdir(parents=True, exist_ok=True)
    with INBOX_FILE.open("a", encoding="utf-8") as f:
        for m in fresh:
            f.write(json.dumps({**m, "handled": False}, ensure_ascii=False) + "\n")
    st["last_ts"] = max(m["ts"] for m in fresh)
    save_state(st)

    if do_ack:
        ack(f"收到 {len(fresh)} 条，正在处理")
    print(f"[{time.strftime('%H:%M:%S')}] +{len(fresh)} 条")
    return len(fresh)


def take() -> list[dict]:
    """取出未处理消息，并把它们标记为已处理。"""
    if not INBOX_FILE.exists():
        return []
    rows = [json.loads(l) for l in INBOX_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    pending = [r for r in rows if not r.get("handled")]
    for r in rows:
        r["handled"] = True
    INBOX_FILE.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return pending


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--take", action="store_true")
    ap.add_argument("--init", action="store_true", help="只把当前游标对齐，不处理历史")
    a = ap.parse_args()

    if a.take:
        for m in take():
            print(f"- [{m['time']}] {m['text']}")
        return 0

    if a.init:
        return poll_once(first_run=True)

    if a.once:
        return poll_once()

    print(f"轮询 {CHAT_ID}，每 {POLL_SECONDS}s 一次")
    while True:
        try:
            poll_once()
        except Exception as e:  # noqa: BLE001
            print(f"poll error: {e}", file=sys.stderr)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
