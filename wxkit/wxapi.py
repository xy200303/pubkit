"""微信公众号开放平台：access_token 与图片上传（官方图床）。

配置（.env）：
  WX_APPID / WX_SECRET

注意：调用方出口 IP 必须在公众平台「开发 → 基本配置 → IP 白名单」里，
否则会返回 40164 invalid ip。本机出口 IP 见 wx_api_status 的输出。

两个上传接口的差别：
  media/uploadimg      正文内嵌图，只返回 url（mmbiz 直链），不占素材库配额
  material/add_material 永久素材，返回 media_id + url，适合封面
"""
from __future__ import annotations

import json
import mimetypes
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import env

API = "https://api.weixin.qq.com"
ROOT = Path(__file__).resolve().parent.parent
TOKEN_CACHE = ROOT / "state" / "wx_token.json"


class WxApiError(RuntimeError):
    pass


def _get_json(url: str, timeout: int = 30) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode())


def get_token(force: bool = False) -> str:
    env.require(["WX_APPID", "WX_SECRET"])
    appid = env.get("WX_APPID")
    secret = env.get("WX_SECRET")

    if not force and TOKEN_CACHE.exists():
        try:
            cache = json.loads(TOKEN_CACHE.read_text())
            if cache.get("appid") == appid and cache.get("expires_at", 0) > time.time() + 120:
                return cache["access_token"]
        except Exception:
            pass

    url = (
        f"{API}/cgi-bin/token?grant_type=client_credential"
        f"&appid={urllib.parse.quote(appid)}&secret={urllib.parse.quote(secret)}"
    )
    data = _get_json(url)
    if "access_token" not in data:
        code = data.get("errcode")
        hint = {
            40164: "出口 IP 不在公众号 IP 白名单里，去 后台 → 开发 → 基本配置 添加本机出口 IP",
            40013: "AppID 不对",
            40125: "AppSecret 不对",
            40001: "AppSecret 不对或已被重置",
        }.get(code, "")
        raise WxApiError(f"获取 access_token 失败：{data}{'（' + hint + '）' if hint else ''}")

    TOKEN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_CACHE.write_text(
        json.dumps(
            {
                "appid": appid,
                "access_token": data["access_token"],
                "expires_at": time.time() + int(data.get("expires_in", 7200)),
            }
        )
    )
    return data["access_token"]


def _post_file(url: str, path: Path, field: str = "media", timeout: int = 120) -> dict:
    boundary = "----wxkit" + uuid.uuid4().hex
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    body = b""
    body += f"--{boundary}\r\n".encode()
    body += (
        f'Content-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode()
    body += path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode())
    if data.get("errcode"):
        code = data["errcode"]
        hint = {
            40164: "出口 IP 不在白名单",
            48001: "该接口未授权（账号类型/认证状态不支持，未认证订阅号通常没有素材接口权限）",
            45009: "接口调用次数超限",
            40005: "文件类型不支持",
            40009: "图片太大",
            41005: "缺少媒体文件",
        }.get(code, "")
        raise WxApiError(f"接口返回 {code} {data.get('errmsg','')}{'（' + hint + '）' if hint else ''}")
    return data


CACHE_FILE = ROOT / "state" / "image-cache.json"


def _cache_load() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _cache_save(data: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def _file_key(p: Path) -> str:
    import hashlib

    h = hashlib.sha1(p.read_bytes()).hexdigest()[:20]
    return f"{h}-{p.stat().st_size}"


def upload_article_image(path: str, use_cache: bool = True) -> dict:
    """正文图片：上传到官方图床，返回 mmbiz 直链（同一张图只传一次）。"""
    p = Path(path)
    if not p.exists():
        raise WxApiError(f"文件不存在：{path}")

    key = _file_key(p)
    if use_cache:
        hit = _cache_load().get(key)
        if hit:
            return {"ok": True, "url": hit["url"], "mode": "cache", "bytes": p.stat().st_size}

    token = get_token()
    data = _post_file(f"{API}/cgi-bin/media/uploadimg?access_token={token}", p)
    if "url" not in data:
        raise WxApiError(f"上传失败：{data}")

    try:
        cache = _cache_load()
        cache[key] = {"url": data["url"], "file": str(p), "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
        if len(cache) > 500:
            cache = dict(list(cache.items())[-500:])
        _cache_save(cache)
    except Exception:  # noqa: BLE001
        pass

    return {"ok": True, "url": data["url"], "mode": "uploadimg", "bytes": p.stat().st_size}


def upload_material_image(path: str) -> dict:
    """封面/永久素材：返回 media_id + url。"""
    p = Path(path)
    if not p.exists():
        raise WxApiError(f"文件不存在：{path}")
    token = get_token()
    data = _post_file(f"{API}/cgi-bin/material/add_material?access_token={token}&type=image", p)
    if "media_id" not in data:
        raise WxApiError(f"上传失败：{data}")
    return {
        "ok": True,
        "media_id": data["media_id"],
        "url": data.get("url", ""),
        "mode": "material",
        "bytes": p.stat().st_size,
    }


def add_draft(
    title: str,
    content: str,
    author: str = "",
    digest: str = "",
    thumb_media_id: str = "",
    content_source_url: str = "",
) -> dict:
    """用开放接口新建草稿（不经过浏览器）。content 里的图片必须是 mmbiz 直链。"""
    token = get_token()
    article = {
        "title": title,
        "author": author,
        "digest": digest,
        "content": content,
        "need_open_comment": 0,
        "only_fans_can_comment": 0,
    }
    if thumb_media_id:
        article["thumb_media_id"] = thumb_media_id
    if content_source_url:
        article["content_source_url"] = content_source_url

    req = urllib.request.Request(
        f"{API}/cgi-bin/draft/add?access_token={token}",
        data=json.dumps({"articles": [article]}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode())
    if "media_id" not in data:
        code = data.get("errcode")
        hint = {48001: "该账号没有草稿接口权限（未认证订阅号常见）",
                40164: "出口 IP 不在白名单"}.get(code, "")
        raise WxApiError(f"建草稿失败：{data}{'（' + hint + '）' if hint else ''}")
    return {"ok": True, "media_id": data["media_id"]}


def delete_draft(media_id: str) -> dict:
    token = get_token()
    req = urllib.request.Request(
        f"{API}/cgi-bin/draft/delete?access_token={token}",
        data=json.dumps({"media_id": media_id}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    return {"ok": data.get("errcode", 0) == 0, **data}


def status() -> dict:
    env.load_env()
    out = {
        "appid": env.get("WX_APPID") or "",
        "secret_set": bool(env.get("WX_SECRET")),
    }
    try:
        token = get_token(force=True)
        out.update({"ok": True, "token": token[:12] + "...", "token_len": len(token)})
    except Exception as e:  # noqa: BLE001
        out.update({"ok": False, "error": str(e)})
    return out
