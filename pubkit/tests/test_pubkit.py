"""pubkit 核心单元测试：无状态多账号隔离、文章强制绑号与绑专栏校验、一源三端编译转换、封面裁切与干跑安全锁。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pubkit.adapt import (
    ArticleValidationError,
    adapt_for_csdn,
    adapt_for_wechat,
    adapt_for_zhihu,
    extract_local_images,
    validate_article,
)
from pubkit.cache import get_cached_image, set_cached_image
from pubkit.env import WORKSPACE_ROOT, list_accounts, load_account
from pubkit.image import crop_cover_16x9
from pubkit.server import md_render, pub_publish

ROOT = WORKSPACE_ROOT


class PubkitMultiAccountTestSuite(unittest.TestCase):
    def _setup_accounts(self, tmp: Path) -> tuple[Path, Path]:
        accts_dir = tmp / "accounts"
        state_dir = tmp / "state_accounts"
        accts_dir.mkdir(parents=True)
        (accts_dir / "_template.env").write_text("BROWSERPILOT_ENV=env-default\n", encoding="utf-8")
        (accts_dir / "geek_main.env").write_text(
            "BROWSERPILOT_ENV=极客主号环境\n"
            "AUTHOR_NAME=极客小云\n"
            "WX_ACCOUNT=极客小云\n"
            "CSDN_ACCOUNT=geek_main\n"
            "ZHIHU_ACCOUNT=极客小云\n",
            encoding="utf-8",
        )
        (accts_dir / "ai_lab.env").write_text(
            "BROWSERPILOT_ENV=AI副号环境\n"
            "AUTHOR_NAME=AI实验室\n"
            "WX_ACCOUNT=AI实验室\n"
            "CSDN_ACCOUNT=ai_lab\n"
            "ZHIHU_ACCOUNT=AI实验室\n",
            encoding="utf-8",
        )
        return accts_dir, state_dir

    def _make_sample_article(
        self,
        tmp_dir: Path,
        account: str = "geek_main",
        meta_overrides: dict | None = None,
        extra_body: str = "",
    ) -> Path:
        art = tmp_dir / "2026-12-04-sample"
        (art / "images").mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (2100, 900), color=(15, 76, 129)).save(art / "images" / "cover.png")
        Image.new("RGB", (800, 450), color=(47, 93, 80)).save(art / "images" / "arch.png")

        meta = {
            "account": account,
            "title": "大模型推理加速实测",
            "digest": "实测三种 KV Cache 压缩策略的吞吐与精度折中。",
            "author": "",
            "cover": "images/cover.png",
            "tags": ["大模型", "推理优化"],
            "csdn_category": "AI 推理工程",
            "zhihu_column": "大模型底层拆解",
            "theme": "doocs-default",
            "original": True,
            "sources": ["https://arxiv.org/abs/2401.00001"],
        }
        if meta_overrides:
            meta.update(meta_overrides)
        (art / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        body = (
            "# 大模型推理加速实测\n\n"
            "导语：实测表明两比特量化在长上下文场景可省一半显存，详见 [arXiv 论文](https://arxiv.org/abs/2401.00001) "
            "与 [往期公众号](https://mp.weixin.qq.com/s/abc123)。\n\n"
            "## 核心架构\n\n"
            "架构如下：\n\n"
            "![系统架构图](images/arch.png)\n\n"
            "### 复杂度与公式\n\n"
            "注意力复杂度为 $O(N^2 d)$，其中缩放点积定义为：\n\n"
            "$$\n\\text{Attention}(Q,K,V) = \\text{softmax}\\left(\\frac{QK^T}{\\sqrt{d_k}}\\right)V\n$$\n\n"
            "| 方案 | 显存占用 | 吞吐提升 |\n"
            "| --- | --- | --- |\n"
            "| FP16 基线 | 16 GB | 1.0x |\n"
            "| INT4 量化 | 6 GB | 2.1x |\n\n"
            "```python\n"
            "# 代码块里的图片与链接不应被改写：![fake](images/arch.png) [x](https://example.com)\n"
            "def speedup(a: float, b: float) -> float:\n"
            "    return round(a / b, 2)\n"
            "```\n" + extra_body
        )
        (art / "body.md").write_text(body, encoding="utf-8")
        return art

    def test_template_env_excludes_columns_and_gitignore_protects_accounts(self):
        tpl = (ROOT / "accounts" / "_template.env").read_text(encoding="utf-8")
        self.assertIn("BROWSERPILOT_ENV=", tpl)
        self.assertIn("WX_ACCOUNT=", tpl)
        self.assertIn("CSDN_ACCOUNT=", tpl)
        self.assertIn("ZHIHU_ACCOUNT=", tpl)
        self.assertNotIn("CSDN_CATEGORY=", tpl)
        self.assertNotIn("ZHIHU_COLUMN=", tpl)

        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("accounts/*.env", gi)
        self.assertIn("!accounts/_template.env", gi)

    def test_multi_account_stateless_isolation_and_guards(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            accts_dir, state_dir = self._setup_accounts(tmp)
            self.assertEqual(list_accounts(accts_dir), ["ai_lab", "geek_main"])

            cfg_main = load_account("geek_main", accounts_dir=accts_dir, state_root=state_dir)
            cfg_sub = load_account("ai_lab", accounts_dir=accts_dir, state_root=state_dir)

            # 不污染全局 os.environ
            self.assertNotIn("WX_ACCOUNT", os.environ)
            self.assertEqual(cfg_main.bp_env_for(), "极客主号环境")
            self.assertEqual(cfg_sub.bp_env_for(), "AI副号环境")

            # 缺失 account 或指向不存在的 .env 必须直接拦截
            art_no_acct = self._make_sample_article(tmp / "c1", account="")
            with self.assertRaisesRegex(ArticleValidationError, "account"):
                validate_article(art_no_acct, ["wechat"], accounts_dir=accts_dir)

            art_bad_acct = self._make_sample_article(tmp / "c2", account="nonexistent_acct")
            with self.assertRaisesRegex(ArticleValidationError, "找不到账号配置文件"):
                validate_article(art_bad_acct, ["wechat"], accounts_dir=accts_dir)

            # 缺失 csdn_category / zhihu_column 必须直接拦截
            art_no_cat = self._make_sample_article(tmp / "c3", meta_overrides={"csdn_category": ""})
            with self.assertRaisesRegex(ArticleValidationError, "csdn_category"):
                validate_article(art_no_cat, ["csdn"], accounts_dir=accts_dir)

            art_no_col = self._make_sample_article(tmp / "c4", meta_overrides={"zhihu_column": " "})
            with self.assertRaisesRegex(ArticleValidationError, "zhihu_column"):
                validate_article(art_no_col, ["zhihu"], accounts_dir=accts_dir)

            # 同一张图片在不同运营账号下的图床直链完全物理隔离
            img_path = art_no_cat / "images" / "arch.png"
            set_cached_image(cfg_main, "wechat", img_path, "https://mmbiz.qpic.cn/main_acct_img")
            set_cached_image(cfg_sub, "wechat", img_path, "https://mmbiz.qpic.cn/sub_acct_img")
            self.assertEqual(get_cached_image(cfg_main, "wechat", img_path), "https://mmbiz.qpic.cn/main_acct_img")
            self.assertEqual(get_cached_image(cfg_sub, "wechat", img_path), "https://mmbiz.qpic.cn/sub_acct_img")
            self.assertEqual(get_cached_image(cfg_main, "csdn", img_path), "")

    def test_three_platform_adaptation(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            accts_dir, _ = self._setup_accounts(tmp)
            art = self._make_sample_article(tmp, account="ai_lab")
            _, meta, body, cfg = validate_article(art, ["wechat", "csdn", "zhihu"], accounts_dir=accts_dir)
            self.assertEqual(cfg.account_id, "ai_lab")
            self.assertEqual(meta["author"], "AI实验室")
            self.assertEqual(list(extract_local_images(body, art).keys()), ["images/arch.png"])

            wx = adapt_for_wechat(
                body,
                image_map={"images/arch.png": "https://mmbiz.qpic.cn/mmbiz_png/mock/0"},
                theme="doocs-default",
                account=cfg,
            )
            self.assertIn("style=", wx["html"])
            self.assertNotIn("<style", wx["html"].lower())
            self.assertIn("参考链接", wx["html"])

            csdn = adapt_for_csdn(body, image_map={"images/arch.png": "https://i-blog.csdnimg.cn/direct/mock.png"})
            self.assertFalse(csdn["markdown"].startswith("# "))
            self.assertIn("[arXiv 论文](https://arxiv.org/abs/2401.00001)", csdn["markdown"])

            zh = adapt_for_zhihu(body, image_map={"images/arch.png": "https://picx.zhimg.com/80/v2-mock_1440w.png"})
            zh_html = zh["html"]
            self.assertIn("https://www.zhihu.com/equation?tex=", zh_html)
            self.assertIn('eeimg="1"', zh_html)
            self.assertIn("<table><thead><tr><th>方案</th>", zh_html)
            self.assertIn("<h2>核心架构</h2>", zh_html)
            self.assertIn('<pre lang="python"><code class="language-python">', zh_html)

    def test_render_and_dry_run_publish_with_bound_account(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            accts_dir, state_dir = self._setup_accounts(tmp)
            art = self._make_sample_article(tmp, account="geek_main")

            cov_16x9 = crop_cover_16x9(art / "images" / "cover.png", art / "images" / "cover_16x9.png")
            with Image.open(cov_16x9) as im:
                self.assertEqual(im.size, (1600, 900))

            with patch("pubkit.env.ACCOUNTS_DIR", accts_dir), patch("pubkit.env.STATE_ACCOUNTS_DIR", state_dir):
                render_res = md_render(article_dir=str(art))
                self.assertTrue(render_res["ok"])
                self.assertEqual(render_res["account"], "geek_main")

                dry = pub_publish(article_dir=str(art), expect_title="大模型推理加速实测", confirm=False)
                self.assertTrue(dry["ok"])
                self.assertEqual(dry["mode"], "dry_run_preview")
                self.assertEqual(dry["account"], "geek_main")
                self.assertEqual(dry["browserpilot_env"], "极客主号环境")


if __name__ == "__main__":
    unittest.main()
