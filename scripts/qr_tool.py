#!/usr/bin/env python3
"""取公众号后台的二维码并（可选）发到飞书。

  python3 scripts/qr_tool.py preview          # 点「预览」，取预览二维码
  python3 scripts/qr_tool.py verify           # 取发表流程里的微信验证二维码
  python3 scripts/qr_tool.py auto --send      # 自动判断，并直接发飞书
  python3 scripts/qr_tool.py verify --out /tmp/qr.png

预览链接是一次性的（验证一次就失效），所以给别人看用二维码最稳。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wxkit.bp import BrowserPilot  # noqa: E402
from wxkit.editor import WeChatEditor  # noqa: E402

CHAT = "oc_f54d1258f95d7c29d07df32e737182d9"


def send(path: Path) -> bool:
    dst = Path(tempfile.gettempdir()) / "wx-qr-send.png"
    shutil.copy(path, dst)
    r = subprocess.run(["lark-cli", "im", "+messages-send", "--chat-id", CHAT,
                        "--image", dst.name], cwd=str(dst.parent),
                       capture_output=True, text=True, timeout=120)
    ok = '"ok": true' in r.stdout
    if not ok:
        print(r.stdout[:200] or r.stderr[:200], file=sys.stderr)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", nargs="?", default="auto", choices=["auto", "preview", "verify"])
    ap.add_argument("--send", action="store_true", help="发到飞书")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    ed = WeChatEditor(BrowserPilot())
    print("草稿：", ed.current_title())
    p = ed.capture_qr(a.kind)
    if a.out:
        shutil.copy(p, a.out)
        print("已保存：", a.out)
    else:
        print("已保存：", p)
    if a.send and send(p):
        print("已发飞书")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
