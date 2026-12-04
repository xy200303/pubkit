"""图片与流程图生成、网络图片下载及封面比例转换。"""
from __future__ import annotations

import base64
import json
import math
import mimetypes
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

from .env import WORKSPACE_ROOT, AccountConfig, resolve_optional_account

ROOT = WORKSPACE_ROOT
ASSETS = WORKSPACE_ROOT / "assets"

POLL_INTERVAL = 3
POLL_TIMEOUT = 300


class ImageError(RuntimeError):
    pass


def _cfg(account: AccountConfig | None = None) -> dict[str, str]:
    c = account or resolve_optional_account()
    return {
        "base": c.get("IMAGE_API_BASE", "https://api.hiapi.ai/v1").rstrip("/"),
        "key": c.get("IMAGE_API_KEY", ""),
        "t2i": c.get("IMAGE_MODEL_T2I", "gpt-image-2/text-to-image"),
        "i2i": c.get("IMAGE_MODEL_I2I", "gpt-image-2/image-to-image"),
        "ratio": c.get("IMAGE_ASPECT_RATIO", "21:9"),
        "resolution": c.get("IMAGE_RESOLUTION", "2K"),
    }


def _request(url: str, key: str, payload: dict | None = None, timeout: int = 60, retries: int = 3) -> dict:
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            data = json.dumps(payload).encode("utf-8") if payload is not None else None
            req = urllib.request.Request(
                url,
                data=data,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                method="POST" if payload is not None else "GET",
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2**attempt)
                continue
            raise ImageError(f"HTTP {e.code}：{body}") from e
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                time.sleep(2**attempt)
                continue
    raise ImageError(f"生图接口请求失败：{last}")


def _data_url(path: Path) -> str:
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def submit_task(
    prompt: str,
    aspect_ratio: str = "",
    resolution: str = "",
    ref: str = "",
    account: AccountConfig | None = None,
) -> dict:
    cfg = _cfg(account)
    if not cfg["key"]:
        raise ImageError("缺少 IMAGE_API_KEY（请在对应 accounts/<id>.env 或环境变量中配置）")
    ratio = aspect_ratio or cfg["ratio"]
    res = resolution or cfg["resolution"]

    ref_path = Path(ref) if ref else None
    if ref_path and not ref_path.is_absolute():
        ref_path = ROOT / ref_path
    if ref_path and not ref_path.exists():
        raise ImageError(f"参考图不存在：{ref_path}")

    payload_input: dict = {"prompt": prompt, "aspect_ratio": ratio, "resolution": res}
    model = cfg["t2i"]
    if ref_path:
        payload_input["input_urls"] = [_data_url(ref_path)]
        model = cfg["i2i"]

    submitted = _request(f"{cfg['base']}/tasks", cfg["key"], {"model": model, "input": payload_input})
    task_id = (submitted.get("data") or {}).get("taskId")
    if not task_id:
        raise ImageError(f"提交生图任务失败：{json.dumps(submitted, ensure_ascii=False)[:300]}")
    return {
        "ok": True,
        "task_id": task_id,
        "model": model,
        "aspect_ratio": ratio,
        "resolution": res,
        "used_ref": bool(ref_path),
    }


def poll_task(task_id: str, timeout: int = POLL_TIMEOUT, out_path: str = "", account: AccountConfig | None = None) -> dict:
    cfg = _cfg(account)
    deadline = time.time() + timeout
    task_data: dict = {}
    while time.time() < deadline:
        got = _request(f"{cfg['base']}/tasks/{task_id}", cfg["key"], None, timeout=25)
        task_data = got.get("data") or got
        status = (task_data.get("status") or "").lower()
        if status == "success":
            break
        if status in ("fail", "failed", "error"):
            raise ImageError(f"生图失败：{task_data.get('error') or task_data}")
        time.sleep(POLL_INTERVAL)
    else:
        return {"ok": True, "status": "running", "task_id": task_id}

    urls = [i.get("url") for i in (task_data.get("output") or []) if i.get("url")]
    if not urls:
        raise ImageError(f"生图任务完成但无输出 URL：{json.dumps(task_data, ensure_ascii=False)[:300]}")

    if out_path:
        out = Path(out_path)
        if not out.is_absolute():
            out = ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
    else:
        ASSETS.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out = ASSETS / f"gen-{stamp}-{int(time.time() * 1000) % 1000:03d}.png"

    req = urllib.request.Request(urls[0], headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        out.write_bytes(r.read())
    return {"ok": True, "status": "success", "task_id": task_id, "path": str(out), "bytes": out.stat().st_size}


def generate_image(
    prompt: str,
    aspect_ratio: str = "",
    resolution: str = "",
    ref: str = "",
    out_path: str = "",
    timeout: int = POLL_TIMEOUT,
    account: AccountConfig | None = None,
) -> dict:
    sub = submit_task(prompt, aspect_ratio=aspect_ratio, resolution=resolution, ref=ref, account=account)
    res = poll_task(sub["task_id"], timeout=timeout, out_path=out_path, account=account)
    res.update(
        {
            "model": sub["model"],
            "aspect_ratio": sub["aspect_ratio"],
            "resolution": sub["resolution"],
            "used_ref": sub["used_ref"],
        }
    )
    return res


def download_image(url: str, out_path: str = "", timeout: int = 60) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
    except Exception as e:  # noqa: BLE001
        raise ImageError(f"图片下载失败：{e}") from e

    if len(raw) < 1024:
        raise ImageError(f"下载内容过小（{len(raw)} 字节），疑似非有效图片")
    if "image" not in ctype and not url.lower().split("?")[0].endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
        raise ImageError(f"响应类型不是图片：Content-Type={ctype}")

    if out_path:
        out = Path(out_path)
        if not out.is_absolute():
            out = ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
    else:
        ASSETS.mkdir(parents=True, exist_ok=True)
        out = ASSETS / f"dl-{int(time.time() * 1000)}.png"
    out.write_bytes(raw)
    return {"ok": True, "path": str(out), "bytes": len(raw), "content_type": ctype}


FLOW_STYLE = {
    "hand": (
        "Clean technical infographic flowchart on crisp white background, {direction}, "
        "modern rounded cards connected by directional arrows, deep navy and warm orange accents, "
        "high contrast, generous whitespace, minimal vector diagram aesthetic, no clutter."
    ),
    "notebook": (
        "Structured architecture diagram on subtle light grid background, {direction}, "
        "clean rectangular modules connected by labeled arrows, slate blue and emerald palette, "
        "clear hierarchy, legible typography, minimal."
    ),
}


def build_diagram_prompt(nodes: list[dict], edges: list[dict], direction: str = "LR", style: str = "hand", title: str = "") -> str:
    labels = {n["id"]: str(n.get("label", n["id"])) for n in nodes}
    order = [labels[n["id"]] for n in nodes]
    dir_desc = "horizontal left-to-right" if direction.upper() == "LR" else "vertical top-to-bottom"
    base = FLOW_STYLE.get(style, FLOW_STYLE["hand"]).format(direction=dir_desc)
    parts = [base]
    if title:
        parts.append(f"Top title in Chinese: {title}.")
    parts.append("Boxes in exact order: " + " / ".join(order) + ".")
    if edges:
        conn = "; ".join(
            f"{labels.get(e['from'], e['from'])} -> {labels.get(e['to'], e['to'])}"
            + (f" ({e['label']})" if e.get("label") else "")
            for e in edges
        )
        parts.append(f"Connections: {conn}.")
    parts.append(
        "All Chinese labels inside boxes must match the exact characters provided, crisp and legible, "
        "without extra invented text."
    )
    return " ".join(parts)


def crop_cover_16x9(cover_path: str | Path, out_path: str | Path | None = None) -> str:
    """将 21:9 宽幅封面安全适配为 16:9（居中裁切），供知乎题图与 CSDN 封面使用。"""
    from PIL import Image

    src = Path(cover_path)
    if not src.exists():
        raise ImageError(f"封面不存在：{src}")
    with Image.open(src) as im:
        w, h = im.size
        target_ratio = 16 / 9
        cur_ratio = w / max(h, 1)
        if abs(cur_ratio - target_ratio) <= 0.12:
            return str(src)
        dest = Path(out_path) if out_path else src.with_name(f"{src.stem}-16x9{src.suffix}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if cur_ratio > target_ratio:
            new_w = int(round(h * target_ratio))
            left = max(0, (w - new_w) // 2)
            cropped = im.crop((left, 0, left + new_w, h))
        else:
            new_h = int(round(w / target_ratio))
            top = max(0, (h - new_h) // 2)
            cropped = im.crop((0, top, w, top + new_h))
        cropped.save(dest)
        return str(dest)


def build_svg_diagram(nodes: list[dict], edges: list[dict], direction: str = "LR") -> str:
    """无生图 Key 时的纯本地 SVG 结构图兜底生成。"""
    pad, box_w, box_h, gap = 40, 176, 72, 84
    ids = [n["id"] for n in nodes]
    pos: dict[str, tuple[float, float]] = {}
    for idx, nid in enumerate(ids):
        if direction.upper() == "LR":
            pos[nid] = (pad + idx * (box_w + gap), pad)
        else:
            pos[nid] = (pad, pad + idx * (box_h + gap))
    w = int(max(p[0] for p in pos.values()) + box_w + pad)
    h = int(max(p[1] for p in pos.values()) + box_h + pad)
    rnd = random.Random(7)
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
    ]
    for e in edges:
        if e.get("from") in pos and e.get("to") in pos:
            ax, ay = pos[e["from"]]
            bx, by = pos[e["to"]]
            if direction.upper() == "LR":
                x1, y1, x2, y2 = ax + box_w, ay + box_h / 2, bx, by + box_h / 2
            else:
                x1, y1, x2, y2 = ax + box_w / 2, ay + box_h, bx + box_w / 2, by
            lines.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#0F4C81" stroke-width="2"/>')
    for n in nodes:
        x, y = pos[n["id"]]
        dx = rnd.uniform(-0.5, 0.5)
        lbl = str(n.get("label", n["id"]))
        lines.append(
            f'<rect x="{x + dx:.1f}" y="{y:.1f}" width="{box_w}" height="{box_h}" rx="10" '
            'fill="#EEF3FD" stroke="#0F4C81" stroke-width="2"/>'
        )
        lines.append(
            f'<text x="{x + box_w / 2:.1f}" y="{y + box_h / 2 + 6:.1f}" font-size="16" '
            'font-family="Microsoft YaHei,PingFang SC,sans-serif" fill="#1F2937" text-anchor="middle">'
            f"{lbl}</text>"
        )
    lines.append("</svg>")
    return "\n".join(lines)
