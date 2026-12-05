"""测试命令行 pubkit verify 子命令能调到发前自检并按结果返回退出码。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pubkit import __main__ as cli


class CliVerifyTests(unittest.TestCase):
    def _run(self, result: dict) -> tuple[int, list]:
        seen: list = []

        def fake_verify(article_dir: str):
            seen.append(article_dir)
            return result

        with (
            patch.object(cli, "pub_verify_article", side_effect=fake_verify),
            patch.object(sys, "argv", ["pubkit", "verify", "articles/demo"]),
        ):
            with self.assertRaises(SystemExit) as ctx:
                cli.main()
        return int(ctx.exception.code), seen

    def test_verify_ok_exits_zero(self):
        code, seen = self._run({"ok": True, "issues": [], "warnings": []})
        self.assertEqual(code, 0)
        self.assertEqual(seen, ["articles/demo"])

    def test_verify_issues_exit_nonzero(self):
        code, _ = self._run({"ok": False, "issues": ["封面不存在：images/cover.png"]})
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
