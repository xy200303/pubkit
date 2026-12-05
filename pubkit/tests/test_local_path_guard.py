"""测试 body.md 本机绝对路径拦截：该拦的要拦住，网址和代码示例不能误伤。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pubkit.adapt import ArticleValidationError, validate_article


def _make_article(tmp: Path, body: str) -> Path:
    art = tmp / "art"
    art.mkdir(parents=True)
    meta = {"title": "路径拦截测试", "tags": ["测试"], "csdn_category": "开发工具"}
    (art / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (art / "body.md").write_text(body, encoding="utf-8")
    return art


class LocalPathGuardTests(unittest.TestCase):
    def _check(self, body: str) -> None:
        with tempfile.TemporaryDirectory() as td:
            art = _make_article(Path(td), body)
            validate_article(art, ["csdn"], require_account=False)

    def test_blocks_real_local_paths(self):
        leaks = [
            "配图见 ![图](C:\\Users\\me\\Desktop\\a.png) 这里。",
            "配图见 ![图](C:/Users/me/Desktop/a.png) 这里。",
            "配图见 ![图](/Users/me/Pictures/a.png) 这里。",
            "配图见 ![图](/home/ubuntu/work/a.png) 这里。",
            "日志在 /root/logs/run.txt 里。",
        ]
        for body in leaks:
            with self.subTest(body=body):
                with self.assertRaisesRegex(ArticleValidationError, "本机绝对路径"):
                    self._check(body + "\n\n正文正文正文正文正文正文正文。")

    def test_allows_urls_and_code_examples(self):
        body = (
            "官网文档在 https://example.com/home/guide/ 和 https://cdn.site.io/Users/list/ 里。\n\n"
            "行内示例：把文件放到 `/home/ubuntu/app/` 目录。\n\n"
            "```bash\ncp model.bin /home/ubuntu/models/\nls C:\\Users\\me\\Downloads\n```\n\n"
            "正文正文正文正文正文正文正文正文。\n"
        )
        self._check(body)


if __name__ == "__main__":
    unittest.main()
