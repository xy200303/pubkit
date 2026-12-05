"""测试平台级内容指纹（改标题/摘要/标签触发重同步）与多端发前自检。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pubkit.adapt import compute_platform_signature
from pubkit.server import _platform_needs_sync, pub_sync_drafts, pub_verify_article


class SyncSignatureAndVerifyTests(unittest.TestCase):
    def _make_workspace(self, tmp: Path) -> tuple[Path, Path, Path]:
        accts = tmp / "accounts"
        state = tmp / "state"
        accts.mkdir(parents=True)
        (accts / "geek.env").write_text(
            "BROWSERPILOT_ENV=env-default\nCSDN_ACCOUNT=m0_demo\n",
            encoding="utf-8",
        )
        art = tmp / "2026-12-05-sig-test"
        (art / "images").mkdir(parents=True)
        Image.new("RGB", (1600, 900), color=(15, 76, 129)).save(art / "images" / "cover.png")
        Image.new("RGB", (600, 300), color=(30, 80, 50)).save(art / "images" / "fig1.png")

        meta = {
            "account": "geek",
            "title": "初始标题",
            "digest": "初始摘要",
            "cover": "images/cover.png",
            "tags": ["AI", "MCP"],
            "csdn_category": "开发工具",
            "zhihu_column": "AI 与开源工程",
            "original": True,
        }
        (art / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        body = (
            "正文段落。\n\n"
            "![真实图](images/fig1.png)\n\n"
            "```markdown\n![代码块示例不校验](images/fake_in_fence.png)\n```\n"
        )
        (art / "body.md").write_text(body, encoding="utf-8")
        return accts, state, art

    def test_meta_digest_and_tag_edits_trigger_needs_sync_and_verify_ignores_fences(self):
        with tempfile.TemporaryDirectory() as td:
            accts, state, art = self._make_workspace(Path(td))
            body = (art / "body.md").read_text(encoding="utf-8")
            meta_before = json.loads((art / "meta.json").read_text(encoding="utf-8"))
            sig_a = compute_platform_signature(art, meta_before, body, "csdn")
            sig_b = compute_platform_signature(art, {**meta_before, "tags": ["AI", "新标签"]}, body, "csdn")
            self.assertNotEqual(sig_a, sig_b)

            with (
                patch("pubkit.env.ACCOUNTS_DIR", accts),
                patch("pubkit.env.STATE_ACCOUNTS_DIR", state),
                patch("pubkit.server.get_bp", return_value=object()),
                patch(
                    "pubkit.platforms.csdn.sync_draft",
                    return_value={"ok": True, "platform": "csdn", "draft_id": "171999", "edit_url": "https://editor.csdn.net/md/?articleId=171999"},
                ),
            ):
                sync_res = pub_sync_drafts(article_dir=str(art), platforms="csdn")
                self.assertTrue(sync_res["ok"])

                ver = pub_verify_article(article_dir=str(art), platforms="csdn")
                self.assertTrue(ver["ok"], ver)
                self.assertFalse(ver["platform_status"]["csdn"]["needs_sync"])

                # 修改 meta.json 的摘要（不改 body.md 修改时间），应立即检出过期
                meta_after = json.loads((art / "meta.json").read_text(encoding="utf-8"))
                meta_after["digest"] = "改写后的新摘要"
                (art / "meta.json").write_text(json.dumps(meta_after, ensure_ascii=False, indent=2), encoding="utf-8")

                needs, reason = _platform_needs_sync(art, meta_after, body, "csdn")
                self.assertTrue(needs)
                self.assertEqual(reason, "content_or_meta_changed")

                ver_stale = pub_verify_article(article_dir=str(art), platforms="csdn")
                self.assertFalse(ver_stale["ok"])
                self.assertTrue(any("content_or_meta_changed" in msg for msg in ver_stale["issues"]))


if __name__ == "__main__":
    unittest.main()
