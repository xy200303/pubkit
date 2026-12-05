"""测试 BrowserPilot 自动解锁窗口遮罩与知乎改稿题图替换逻辑。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pubkit.bp import BPError, BrowserPilot
from pubkit.platforms import zhihu as zh_plat


class BrowserPlatformFixesTests(unittest.TestCase):
    def test_unlock_env_calls_page_unlock_and_ignores_errors(self):
        bp = BrowserPilot.__new__(BrowserPilot)
        calls: list[tuple] = []

        def fake_call(tool, **kwargs):
            calls.append((tool, kwargs))
            if kwargs.get("env") == "env-broken":
                raise BPError("disconnected")
            return {"ok": True}

        bp.call = fake_call  # type: ignore[method-assign]
        bp.unlock_env("")
        bp.unlock_env("env-default")
        bp.unlock_env("env-broken")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "page_unlock")
        self.assertEqual(calls[0][1]["env"], "env-default")

    def test_zhihu_replace_cover_clicks_delete_button_before_upload(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cov = tmp / "cover.png"
            Image.new("RGB", (2100, 900), color=(15, 76, 129)).save(cov)

            zb = zh_plat.ZhihuBrowser.__new__(zh_plat.ZhihuBrowser)
            zb.tab = "tab-1"
            zb.env_id = "env-default"
            zb.bp = MagicMock()

            js_scripts: list[str] = []

            def fake_js_json(_tab, src: str):
                js_scripts.append(src)
                if "WriteCover-deleteButton" in src:
                    return True
                if "WriteCover-previewWrapper" in src:
                    return False
                return True

            zb.bp.js_json.side_effect = fake_js_json
            zb.bp.paste_html.return_value = {"ok": True, "chars": 20}
            zb.bp.wait_js.return_value = {"chars": 20, "imgs": 0, "codes": 0}

            with patch("pubkit.platforms.zhihu.time.sleep"):
                zb.set_title_cover_and_body("测试标题", "<p>正文内容足够长用于校验</p>", cov, replace_cover=True)

            self.assertTrue(any("WriteCover-deleteButton" in s for s in js_scripts))
            upload_calls = [c for c in zb.bp.call.call_args_list if c.args and c.args[0] == "page_upload"]
            self.assertEqual(len(upload_calls), 1)


if __name__ == "__main__":
    unittest.main()
