"""测试公众号官方草稿接口默认开启留言、无权限自动降级与分平台配图过滤。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pubkit.env import load_account
from pubkit.platforms import wechat as wx_plat


class WeChatCommentAndImageFilterTests(unittest.TestCase):
    def _make_cfg(self, tmp: Path):
        accts = tmp / "accounts"
        state = tmp / "state"
        accts.mkdir(parents=True)
        (accts / "main.env").write_text("WX_APPID=wx123\nWX_SECRET=sec456\n", encoding="utf-8")
        return load_account("main", accounts_dir=accts, state_root=state)

    def test_add_draft_opens_comment_by_default_and_falls_back_on_88000(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self._make_cfg(Path(td))
            calls: list[dict] = []

            def fake_post(_cfg, endpoint, payload):
                calls.append((endpoint, payload))
                art = payload["articles"][0]
                if art["need_open_comment"] == 1:
                    raise wx_plat.WeChatError("微信接口错误 88000: without comment privilege")
                return {"media_id": "mid_ok"}

            with patch("pubkit.platforms.wechat._api_post_json", side_effect=fake_post):
                mid = wx_plat.api_add_draft(cfg, "测试标题", "<p>正文</p>", "极客小云", "摘要", "thumb_1")
                self.assertEqual(mid, "mid_ok")
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0][1]["articles"][0]["need_open_comment"], 1)
                self.assertEqual(calls[1][1]["articles"][0]["need_open_comment"], 0)

    def test_sync_draft_skips_foreign_platform_images(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = self._make_cfg(tmp)
            art = tmp / "art"
            (art / "images").mkdir(parents=True)
            Image.new("RGB", (600, 300), color=(10, 20, 30)).save(art / "images" / "cover.png")
            Image.new("RGB", (400, 200), color=(20, 40, 60)).save(art / "images" / "wx_card.png")
            Image.new("RGB", (400, 200), color=(60, 40, 20)).save(art / "images" / "csdn_only.png")

            body = (
                "正文段落。\n\n"
                "<!-- platform:wechat -->\n![资源卡](images/wx_card.png)\n<!-- /platform -->\n"
                "<!-- platform:csdn -->\n![CSDN图](images/csdn_only.png)\n<!-- /platform -->\n"
            )
            meta = {
                "title": "分平台配图隔离测试",
                "digest": "摘要",
                "cover": "images/cover.png",
                "theme": "doocs-default",
                "open_comment": False,
            }
            uploaded: list[str] = []

            def fake_upload(_cfg, path: Path) -> str:
                uploaded.append(path.name)
                return f"https://mmbiz.qpic.cn/{path.name}"

            with (
                patch("pubkit.platforms.wechat.api_upload_inline_image", side_effect=fake_upload),
                patch(
                    "pubkit.platforms.wechat.adapt_for_wechat",
                    return_value={"html": "<section><p>ok</p></section>", "theme": "doocs-default", "primary_color": "#0F4C81"},
                ),
                patch(
                    "pubkit.platforms.wechat.api_upsert_draft",
                    return_value={"media_id": "mid_2", "action": "api:added", "purged": 0, "preview_url": ""},
                ),
            ):
                res = wx_plat.sync_draft(None, cfg, art, meta, body)
                self.assertTrue(res["ok"])
                self.assertEqual(uploaded, ["wx_card.png"])


if __name__ == "__main__":
    unittest.main()
