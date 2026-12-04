"""图片生成：HiAPI 任务式接口（文生图 / 图生图）+ 网络图片下载。

参考 ./tools/ai_image_tool.py 的实现，改成 wxkit 的同步返回风格：
  POST {base}/tasks          {model, input:{prompt, aspect_ratio, resolution, input_urls?}}
  GET  {base}/tasks/{id}     轮询到 status=success
  下载 output[].url 落盘

.env 配置：
  IMAGE_API_BASE=https://api.hiapi.ai/v1
  IMAGE_API_KEY=...
  IMAGE_MODEL_T2I=gpt-image-2/text-to-image
  IMAGE_MODEL_I2I=gpt-image-2/image-to-image
  IMAGE_ASPECT_RATIO=16:9        # 公众号封面建议 2.35:1 附近，用 16:9 再裁
  IMAGE_RESOLUTION=2K
"""
from __future__ import annotations

import base64
import json
import mimetypes
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import env

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

POLL_INTERVAL = 3
POLL_TIMEOUT = 300


class ImageError(RuntimeError):
    pass


def _cfg() -> dict:
    env.load_env()
    return {
        "base": env.get("IMAGE_API_BASE", "https://api.hiapi.ai/v1").rstrip("/"),
        "key": env.get("IMAGE_API_KEY", ""),
        "t2i": env.get("IMAGE_MODEL_T2I", "gpt-image-2/text-to-image"),
        "i2i": env.get("IMAGE_MODEL_I2I", "gpt-image-2/image-to-image"),
        "ratio": env.get("IMAGE_ASPECT_RATIO", "16:9"),
        "resolution": env.get("IMAGE_RESOLUTION", "2K"),
    }


def _request(url: str, key: str, payload: dict | None = None, timeout: int = 60, retries: int = 3) -> dict:
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            data = json.dumps(payload).encode() if payload is not None else None
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                method="POST" if payload is not None else "GET",
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise ImageError(f"HTTP {e.code}：{body}") from e
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
    raise ImageError(f"请求失败：{last}")


def _data_url(path: Path) -> str:
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def submit_task(
    prompt: str,
    aspect_ratio: str = "",
    resolution: str = "",
    ref: str = "",
) -> dict:
    """只提交任务，立刻返回 task_id（配合 poll_task 做异步）。"""
    cfg = _cfg()
    if not cfg["key"]:
        raise ImageError("缺少 IMAGE_API_KEY（在 .env 里填写）")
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
        raise ImageError(f"提交任务失败：{json.dumps(submitted)[:300]}")
    return {"ok": True, "task_id": task_id, "model": model, "aspect_ratio": ratio, "resolution": res,
            "used_ref": bool(ref_path)}


def poll_task(task_id: str, timeout: int = POLL_TIMEOUT, save: bool = True) -> dict:
    """轮询任务状态；success 时（save=True）下载到本地。"""
    cfg = _cfg()
    deadline = time.time() + timeout
    task_data: dict = {}
    while time.time() < deadline:
        got = _request(f"{cfg['base']}/tasks/{task_id}", cfg["key"], None, timeout=20)
        task_data = got.get("data") or got
        status = (task_data.get("status") or "").lower()
        if status == "success":
            break
        if status in ("fail", "failed", "error"):
            raise ImageError(f"生成失败：{task_data.get('error') or task_data}")
        time.sleep(POLL_INTERVAL)
    else:
        return {"ok": True, "status": "running", "task_id": task_id,
                "elapsed": int(time.time() - (deadline - timeout))}

    urls = [i.get("url") for i in (task_data.get("output") or []) if i.get("url")]
    if not urls:
        raise ImageError(f"任务成功但没有输出 URL：{json.dumps(task_data)[:300]}")
    if not save:
        return {"ok": True, "status": "success", "task_id": task_id, "url": urls[0]}

    ASSETS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = ASSETS / f"gen-{stamp}-{int(time.time() * 1000) % 1000:03d}.png"
    req = urllib.request.Request(urls[0], headers={"User-Agent": env.get("WXKIT_FETCH_UA", "Mozilla/5.0")})
    with urllib.request.urlopen(req, timeout=120) as r:
        out.write_bytes(r.read())
    return {"ok": True, "status": "success", "task_id": task_id, "path": str(out),
            "bytes": out.stat().st_size}


def generate_image(
    prompt: str,
    aspect_ratio: str = "",
    resolution: str = "",
    ref: str = "",
    out_path: str = "",
    timeout: int = POLL_TIMEOUT,
) -> dict:
    """文生图 / 图生图（阻塞直到完成）。"""
    sub = submit_task(prompt, aspect_ratio=aspect_ratio, resolution=resolution, ref=ref)
    res = poll_task(sub["task_id"], timeout=timeout)
    res.update({"model": sub["model"], "aspect_ratio": sub["aspect_ratio"],
                "resolution": sub["resolution"], "used_ref": sub["used_ref"]})
    if out_path and res.get("path"):
        Path(out_path).write_bytes(Path(res["path"]).read_bytes())
        res["path"] = out_path
    return res


def download_image(url: str, out_path: str = "", timeout: int = 60) -> dict:
    """下载网络图片到本地（给「自己上网找素材」用）。"""
    req = urllib.request.Request(url, headers={"User-Agent": env.get("WXKIT_FETCH_UA", "Mozilla/5.0")})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
    except Exception as e:  # noqa: BLE001
        raise ImageError(f"下载失败：{e}") from e

    if len(raw) < 1024:
        raise ImageError(f"下载内容太小（{len(raw)} 字节），可能不是图片")
    if "image" not in ctype and not url.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        raise ImageError(f"不是图片：Content-Type={ctype}")

    ASSETS.mkdir(parents=True, exist_ok=True)
    out = Path(out_path) if out_path else ASSETS / f"dl-{int(time.time() * 1000)}.png"
    out.write_bytes(raw)
    return {"ok": True, "path": str(out), "bytes": len(raw), "content_type": ctype}
