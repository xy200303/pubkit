"""无状态多账号配置加载器（accounts/<account>.env）。

设计原则（防串号铁律）：
  - 不设全局激活账号，不向 os.environ 写回账号私有键值，多任务/多账号并发互不污染；
  - 每套运营矩阵对应一份 accounts/<account>.env，文章操作强制显式绑定 account；
  - 图床缓存、微信 access_token 与样式轮换记录按 state/accounts/<account>/ 物理隔离。
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

def find_workspace_root() -> Path:
    """定位工作区根目录：优先 PUBKIT_WORKSPACE → 向上查找含 accounts/ 或 AGENTS.md 的根目录 → 回退源码包第 4 级父目录。"""
    env_ws = os.environ.get("PUBKIT_WORKSPACE", "").strip()
    if env_ws:
        p = Path(env_ws).expanduser().resolve()
        if p.exists():
            return p

    here = Path(__file__).resolve()
    for base in [here, Path.cwd().resolve()]:
        for cand in [base, *base.parents]:
            if (cand / "AGENTS.md").exists() and (cand / "accounts").exists():
                return cand

    # repo/pubkit/src/pubkit/env.py -> parents[3] == repo/
    return here.parents[3] if len(here.parents) >= 4 else Path.cwd().resolve()


WORKSPACE_ROOT = find_workspace_root()
ROOT = WORKSPACE_ROOT
ACCOUNTS_DIR = WORKSPACE_ROOT / "accounts"
STATE_ACCOUNTS_DIR = WORKSPACE_ROOT / "state" / "accounts"

PLATFORM_ENV_KEYS = {
    "wechat": "WX_BP_ENV",
    "csdn": "CSDN_BP_ENV",
    "zhihu": "ZHIHU_BP_ENV",
}

ACCOUNT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class AccountConfigError(RuntimeError):
    pass


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip()
        if val and val[0] not in ('"', "'") and " #" in val:
            val = val.split(" #", 1)[0].strip()
        values[key] = val.strip('"').strip("'")
    return values


def list_accounts(accounts_dir: Path | None = None) -> list[str]:
    base = accounts_dir or ACCOUNTS_DIR
    if not base.exists():
        return []
    out = []
    for p in sorted(base.glob("*.env")):
        if p.name.startswith("_"):
            continue
        out.append(p.stem)
    return out


@dataclass(frozen=True)
class AccountConfig:
    account_id: str
    env_path: Path
    values: dict[str, str] = field(default_factory=dict)
    state_root: Path = STATE_ACCOUNTS_DIR

    def get(self, key: str, default: str = "") -> str:
        if key in self.values and self.values[key] != "":
            return self.values[key].strip()
        return os.environ.get(key, default).strip()

    def require(self, keys: list[str]) -> None:
        missing = [k for k in keys if not self.get(k)]
        if missing:
            raise AccountConfigError(f"账号 {self.account_id!r} 缺少配置：{', '.join(missing)}（请检查 {self.env_path}）")

    def bp_env_for(self, platform: str = "") -> str:
        if platform in PLATFORM_ENV_KEYS:
            override = self.get(PLATFORM_ENV_KEYS[platform])
            if override:
                return override
        return self.get("BROWSERPILOT_ENV", "env-default") or "env-default"

    def author_default(self) -> str:
        return self.get("AUTHOR_NAME", "")

    @property
    def state_dir(self) -> Path:
        d = self.state_root / self.account_id
        d.mkdir(parents=True, exist_ok=True)
        return d


def load_account(account_id: str, accounts_dir: Path | None = None, state_root: Path | None = None) -> AccountConfig:
    acct = (account_id or "").strip()
    if not acct:
        avail = list_accounts(accounts_dir)
        hint = f"（当前已配置账号：{avail}）" if avail else "（请先复制 accounts/_template.env 为 accounts/<账号名>.env）"
        raise AccountConfigError(f"必须显式指定 account 账号标识{hint}")
    if acct.startswith("_") or not ACCOUNT_ID_RE.match(acct):
        raise AccountConfigError(f"非法账号标识：{acct!r}")

    base = accounts_dir or ACCOUNTS_DIR
    env_path = base / f"{acct}.env"
    if not env_path.exists():
        avail = list_accounts(base)
        hint = f"已配置账号：{avail}" if avail else f"请先将 {base / '_template.env'} 复制为 {env_path}"
        raise AccountConfigError(f"找不到账号配置文件：{env_path}（{hint}）")

    return AccountConfig(
        account_id=acct,
        env_path=env_path,
        values=parse_env_file(env_path),
        state_root=state_root or STATE_ACCOUNTS_DIR,
    )


def resolve_optional_account(account_id: str = "", accounts_dir: Path | None = None) -> AccountConfig:
    """供纯生图等非平台绑定工具使用：传了 account 就严格加载；未传且仅存在唯一账号时自动采用，否则走环境变量。"""
    if account_id.strip():
        return load_account(account_id, accounts_dir=accounts_dir)
    accts = list_accounts(accounts_dir)
    if len(accts) == 1:
        return load_account(accts[0], accounts_dir=accounts_dir)
    return AccountConfig(account_id="_default", env_path=ROOT / ".env", values={})
