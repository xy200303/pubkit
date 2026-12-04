#!/usr/bin/env python3
"""点「预览」并把二维码发飞书（等价于 qr_tool.py preview --send）。"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.exit(subprocess.call(["python3", str(ROOT / "scripts" / "qr_tool.py"), "preview", "--send"]))
