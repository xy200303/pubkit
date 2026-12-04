"""极简 .env 读取：项目根目录下的 .env，进程环境变量优先。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def load_env() -> None:
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


def get(key: str, default: str = "") -> str:
    load_env()
    return os.environ.get(key, default)


def require(keys: list[str]) -> None:
    missing = [k for k in keys if not get(k)]
    if missing:
        raise RuntimeError(f"缺少配置：{', '.join(missing)}（请在 {ENV_FILE} 里填写）")
