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
from pubkit.chart import render_chart
from pubkit.env import WORKSPACE_ROOT, list_accounts, load_account
from pubkit.image import crop_cover_16x9
from pubkit.render import RenderError, render_wechat_html
from pubkit.server import (
    chart_render,
    csdn_publish,
    diagram_render,
    md_render,
    page_capture,
    pub_publish,
    wx_past_articles,
    wx_publish,
)
from pubkit.visual import build_precision_svg, capture_web_figure, render_diagram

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
            self.assertIn("引用链接", wx["html"])

            csdn = adapt_for_csdn(body, image_map={"images/arch.png": "https://i-blog.csdnimg.cn/direct/mock.png"})
            self.assertEqual(
                csdn["markdown"],
                body.replace("images/arch.png", "https://i-blog.csdnimg.cn/direct/mock.png", 1),
            )
            self.assertIn("[arXiv 论文](https://arxiv.org/abs/2401.00001)", csdn["markdown"])

            zh = adapt_for_zhihu(body, image_map={"images/arch.png": "https://picx.zhimg.com/80/v2-mock_1440w.png"})
            zh_html = zh["html"]
            self.assertIn('data-eeimg="true"', zh_html)
            self.assertIn('alt="O(N^2 d)"', zh_html)
            self.assertIn("<table>", zh_html)
            self.assertIn("<th>方案</th>", zh_html)
            self.assertIn("<h2", zh_html)
            self.assertIn("核心架构", zh_html)
            self.assertIn("language-python", zh_html)

    def test_render_and_dry_run_publish_with_bound_account(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            accts_dir, state_dir = self._setup_accounts(tmp)
            art = self._make_sample_article(tmp, account="geek_main")

            cov_16x9 = crop_cover_16x9(art / "images" / "cover.png", art / "images" / "cover_16x9.png")
            with Image.open(cov_16x9) as im:
                self.assertEqual(im.size, (1600, 900))

            with patch("pubkit.env.ACCOUNTS_DIR", accts_dir), patch("pubkit.env.STATE_ACCOUNTS_DIR", state_dir):
                (art / "theme.css").write_text(
                    "#wenyan h2 { border-bottom: 2px solid #0f4c81; color: #0f4c81; }\n"
                    "#wenyan .block-equation { background: #faf9f6; padding: 10px; }\n",
                    encoding="utf-8",
                )
                render_res = md_render(article_dir=str(art))
                self.assertTrue(render_res["ok"])
                self.assertEqual(render_res["account"], "geek_main")
                self.assertIn("theme.css", render_res["wechat_theme"])
                wx_out = Path(render_res["wechat_html"]).read_text(encoding="utf-8")
                self.assertIn("<svg", wx_out)

                dry = pub_publish(article_dir=str(art), expect_title="大模型推理加速实测", confirm=False)
                self.assertTrue(dry["ok"])
                self.assertEqual(dry["mode"], "dry_run_preview")
                self.assertEqual(dry["account"], "geek_main")
                self.assertEqual(dry["browserpilot_env"], "极客主号环境")

    def test_pipeline_docs_and_curated_skills_structure(self):
        state_dir = ROOT / "state"
        if state_dir.exists():
            md_in_state = list(state_dir.glob("*.md"))
            self.assertEqual(md_in_state, [], "state/ 目录不应再存放任何人工 .md 文档")

        for doc in ("WRITING.md", "SOURCES.md", "DAILY.md"):
            self.assertTrue((ROOT / "pipeline" / doc).is_file(), f"缺少 pipeline/{doc}")

        writing_text = (ROOT / "pipeline" / "WRITING.md").read_text(encoding="utf-8")
        self.assertIn("共情", writing_text)
        self.assertIn("CSDN", writing_text)

        skills_dir = ROOT / ".agents" / "skills"
        active_skills = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
        self.assertEqual(
            active_skills,
            ["deep-writing", "generate-wechat-theme", "multi-platform-publisher", "visual-craft"],
        )
        self.assertTrue((skills_dir / "deep-writing" / "references" / "humanizer-zh-patterns.md").is_file())
        self.assertTrue((skills_dir / "visual-craft" / "references" / "diagram-spec.md").is_file())
        self.assertTrue((skills_dir / "visual-craft" / "references" / "cover-art-direction.md").is_file())
        self.assertTrue((skills_dir / "generate-wechat-theme" / "SKILL.md").is_file())
        self.assertFalse((ROOT / "libs" / "wxmd").exists(), "冗余 libs/wxmd 目录应已彻底移除")
        migrated_themes = sorted(p.stem for p in (ROOT / "pipeline" / "themes").glob("*.css"))
        self.assertGreaterEqual(len(migrated_themes), 13)
        self.assertIn("ink-slate", migrated_themes)
        self.assertIn("knowledge-base", migrated_themes)
        self.assertIn("morandi-forest", migrated_themes)
        self.assertIn("doocs-default", migrated_themes)

        with patch("pubkit.render._find_wenyan_bin", return_value=""):
            with self.assertRaisesRegex(RenderError, "wenyan"):
                render_wechat_html("## 标题\n\n正文")

    def test_chart_render_and_diagram_render_2x(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            art = tmp / "articles" / "2026-12-05-kv"
            (art / "images").mkdir(parents=True)

            c_bar = chart_render(
                data=[
                    {"label": "基线方案", "value": 420},
                    {"label": "分页显存", "value": 2450, "highlight": True},
                ],
                kind="bar",
                title="分页显存管理使单卡并发吞吐提升 5.8 倍",
                subtitle="A100-80GB 实测吞吐（tokens/s）",
                source="SOSP 2023 论文 Table 2",
                out_path=str(art / "images" / "throughput.png"),
            )
            self.assertTrue(c_bar["ok"])
            self.assertGreater(c_bar["width"], 1800)
            self.assertTrue(Path(c_bar["path"]).is_file())

            c_line = render_chart(
                data={
                    "labels": ["4K", "16K", "64K", "128K"],
                    "series": [
                        {"name": "稀疏注意力", "values": [12, 19, 34, 58]},
                        {"name": "全量注意力", "values": [14, 48, 196, 620]},
                    ],
                },
                kind="line",
                title="上下文超过 64K 后全量注意力延迟呈平方级陡增",
                unit=" ms",
                out_path=str(art / "images" / "latency.png"),
            )
            self.assertTrue(c_line["ok"])
            self.assertTrue(Path(c_line["path"]).is_file())

            # 离线兜底与 @2x 分辨率校验（不依赖外部浏览器也能产出 2x PNG，且自动保存可复现源码到 prompts/）
            svg_code = build_precision_svg(
                nodes=[
                    {"id": "a", "label": "输入请求", "sublabel": "Prompt Tokens", "role": "primary"},
                    {"id": "b", "label": "物理显存块", "sublabel": "Block Table", "role": "secondary"},
                ],
                edges=[{"from": "a", "to": "b", "label": "按需映射"}],
                direction="LR",
                theme="dark",
                title="KV Cache 映射机制",
            )
            self.assertIn("--bg: #0F172A", svg_code)
            self.assertIn('fill="var(--mask)"', svg_code)

            diag_res = render_diagram(
                svg=svg_code,
                theme="light",
                scale=2.0,
                out_path=str(art / "images" / "kv_arch.png"),
                bp=None,
            )
            self.assertTrue(diag_res["ok"])
            self.assertEqual(diag_res["scale"], 2.0)
            self.assertTrue((art / "prompts" / "kv_arch.svg").is_file())
            with Image.open(diag_res["path"]) as im:
                self.assertEqual(im.size, (diag_res["width"], diag_res["height"]))
                self.assertGreaterEqual(im.size[0], 1100)

    def test_page_capture_closes_temp_tab_and_blocks_captcha(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            fake_shot = tmp / "raw_shot.png"
            Image.new("RGB", (1200, 680), color=(250, 249, 246)).save(fake_shot)
            calls: list[tuple[str, dict]] = []

            class DummyBP:
                def resolve_env(self, ensure_open: bool = True):
                    return {"id": "env-default"}

                def call(self, tool: str, **kwargs):
                    calls.append((tool, kwargs))
                    if tool == "tab_open":
                        return {"id": "tab-temp-99"}
                    if tool == "page_screenshot":
                        return {"ok": True, "path": str(fake_shot)}
                    return {"ok": True}

                def js_json(self, tab: str, source: str):
                    if "blocked" in source:
                        return {"blocked": False, "title": "arXiv Paper"}
                    return {"found": True, "w": 900, "h": 500}

            out_fig = tmp / "fig1.png"
            res = capture_web_figure(
                bp=DummyBP(),  # type: ignore[arg-type]
                url="https://arxiv.org/html/2401.00001",
                selector="figure#S2.F1",
                out_path=str(out_fig),
                wait_seconds=0,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["width"], 1200)
            shot_call = next(kw for name, kw in calls if name == "page_screenshot")
            self.assertFalse(shot_call["grid"])
            self.assertEqual(shot_call["selector"], "figure#S2.F1")
            self.assertTrue(any(name == "tab_close" and kw.get("tabId") == "tab-temp-99" for name, kw in calls))

            bad = page_capture(url="ftp://invalid-url")
            self.assertFalse(bad["ok"])

    def test_wechat_pure_official_api_zero_browser_dependency(self):
        from pubkit.platforms import wechat as wx_plat

        self.assertFalse(hasattr(wx_plat, "WeChatBrowser"), "公众号驱动不应残留任何浏览器自动化类")

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            accts_dir, state_dir = self._setup_accounts(tmp)
            cfg_no_api = load_account("ai_lab", accounts_dir=accts_dir, state_root=state_dir)
            art_no_api = self._make_sample_article(tmp / "no_api", account="ai_lab")
            _, meta_no, body_no, _ = validate_article(art_no_api, ["wechat"], accounts_dir=accts_dir)
            with self.assertRaisesRegex(wx_plat.WeChatError, "WX_APPID"):
                wx_plat.sync_draft(None, cfg_no_api, art_no_api, meta_no, body_no)

            (accts_dir / "geek_main.env").write_text(
                "BROWSERPILOT_ENV=极客主号环境\n"
                "AUTHOR_NAME=极客小云\n"
                "WX_ACCOUNT=极客小云\n"
                "WX_APPID=wx_mock_appid\n"
                "WX_SECRET=wx_mock_secret\n",
                encoding="utf-8",
            )
            cfg = load_account("geek_main", accounts_dir=accts_dir, state_root=state_dir)
            art = self._make_sample_article(tmp, account="geek_main")
            _, meta, body, _ = validate_article(art, ["wechat"], accounts_dir=accts_dir)

            api_calls: list[str] = []
            drafts_db: list[dict] = [
                {
                    "media_id": "mid_stale_dup",
                    "content": {"news_item": [{"title": meta["title"], "url": "https://mp.weixin.qq.com/s?stale=1"}]},
                    "update_time": 100,
                }
            ]

            def fake_post_file(c, endpoint, path, field="media"):
                api_calls.append(f"file:{endpoint}:{path.name}")
                if "uploadimg" in endpoint:
                    return {"url": "http://mmbiz.qpic.cn/mmbiz_png/mock_inline/0"}
                return {"media_id": "thumb_mid_001"}

            def fake_post_json(c, endpoint, payload):
                api_calls.append(f"json:{endpoint}")
                if endpoint == "/cgi-bin/draft/batchget":
                    return {"total_count": len(drafts_db), "item": list(drafts_db) if payload.get("offset", 0) == 0 else []}
                if endpoint == "/cgi-bin/draft/add":
                    drafts_db.append(
                        {
                            "media_id": "mid_new_001",
                            "content": {"news_item": [{"title": meta["title"], "url": "https://mp.weixin.qq.com/s?tempkey=ok"}]},
                            "update_time": 200,
                        }
                    )
                    return {"media_id": "mid_new_001"}
                if endpoint == "/cgi-bin/draft/update":
                    return {"errcode": 0, "errmsg": "ok"}
                if endpoint == "/cgi-bin/draft/delete":
                    drafts_db[:] = [d for d in drafts_db if d["media_id"] != payload["media_id"]]
                    return {"errcode": 0, "errmsg": "ok"}
                if endpoint == "/cgi-bin/draft/get":
                    return {"news_item": [{"title": meta["title"], "url": "https://mp.weixin.qq.com/s?tempkey=fresh"}]}
                if endpoint == "/cgi-bin/freepublish/submit":
                    raise wx_plat.WeChatError("微信接口错误 48001: api unauthorized")
                raise AssertionError(f"Unexpected endpoint {endpoint}")

            with (
                patch.object(wx_plat, "get_api_token", return_value="mock_access_token_12345678"),
                patch.object(wx_plat, "_api_post_file_authed", side_effect=fake_post_file),
                patch.object(wx_plat, "_api_post_json", side_effect=fake_post_json),
            ):
                st = wx_plat.check_status(None, cfg)
                self.assertTrue(st["ok"])
                self.assertEqual(st["mode"], "official_api")

                res1 = wx_plat.sync_draft(None, cfg, art, meta, body)
                self.assertTrue(res1["ok"])
                self.assertEqual(res1["media_id"], "mid_stale_dup")
                self.assertIn("api:updated", res1["steps"])
                self.assertTrue(Path(res1["preview_qr"]).is_file())

                pub_res = wx_plat.publish_draft(None, cfg, art, {"platforms": {"wechat": {"media_id": "mid_stale_dup"}}}, meta["title"])
                self.assertFalse(pub_res["ok"])
                self.assertTrue(pub_res["handoff_required"])
                self.assertEqual(pub_res["code"], 48001)

                drafts_db.clear()
                api_calls.clear()
                res2 = wx_plat.sync_draft(None, cfg, art, meta, body)
                self.assertEqual(res2["media_id"], "mid_new_001")
                self.assertIn("api:added", res2["steps"])
                self.assertFalse(any("add_material" in c for c in api_calls))

    def test_wx_past_articles_only_reads_published_records(self):
        self.assertFalse((ROOT / "pipeline" / "tools" / "past_articles.py").exists())
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            accts_dir, state_dir = self._setup_accounts(tmp)
            # 即使本地 articles/ 存在未发表草稿，wx_past_articles 也绝不读取本地目录，只认公众号后台发表记录
            self._make_sample_article(tmp, account="geek_main", meta_overrides={"title": "本地未发草稿：绝不应出现"})
            mock_published = [
                {"title": "当前刚发的标题", "link": "https://mp.weixin.qq.com/s/curr"},
                {"title": "看得清，才敢下注", "link": "https://mp.weixin.qq.com/s/old1"},
                {"title": "8 卡算，64 卡搬", "link": "https://mp.weixin.qq.com/s/old2"},
            ]
            with (
                patch("pubkit.env.ACCOUNTS_DIR", accts_dir),
                patch("pubkit.env.STATE_ACCOUNTS_DIR", state_dir),
                patch("pubkit.server.get_bp", return_value=object()),
                patch("pubkit.platforms.wechat_browser.list_published", return_value=mock_published),
            ):
                res = wx_past_articles(account="geek_main", exclude="当前刚发的标题", limit=4, links=True)
                self.assertTrue(res["ok"])
                self.assertEqual(res["count"], 2)
                self.assertNotIn("本地未发草稿", res["markdown"])
                self.assertNotIn("当前刚发的标题", res["markdown"])
                self.assertIn("[看得清，才敢下注](https://mp.weixin.qq.com/s/old1)", res["markdown"])

    def test_pub_publish_one_click_auto_sync_and_wechat_48001_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            accts_dir, state_dir = self._setup_accounts(tmp)
            (accts_dir / "geek_main.env").write_text(
                "BROWSERPILOT_ENV=极客主号环境\n"
                "AUTHOR_NAME=极客小云\n"
                "WX_ACCOUNT=极客小云\n"
                "WX_APPID=wx_mock_appid\n"
                "WX_SECRET=wx_mock_secret\n"
                "CSDN_ACCOUNT=m0_mock\n",
                encoding="utf-8",
            )
            art = self._make_sample_article(tmp, account="geek_main")
            fake_qr = tmp / "verify_qr.png"
            Image.new("RGB", (200, 200), color=(255, 255, 255)).save(fake_qr)

            call_order: list[str] = []

            def mock_wx_sync(_bp, cfg, d, meta, body):
                call_order.append("wx_sync")
                return {"ok": True, "platform": "wechat", "draft_id": "mid_wx_1", "media_id": "mid_wx_1", "preview_url": "https://mp.weixin.qq.com/s?p=1"}

            def mock_csdn_sync(_bp, cfg, d, meta, body):
                call_order.append("csdn_sync")
                return {"ok": True, "platform": "csdn", "draft_id": "171900001", "edit_url": "https://editor.csdn.net/md/?articleId=171900001"}

            def mock_wx_pub(_bp, cfg, d, meta, title):
                call_order.append("wx_pub_api")
                return {"ok": False, "handoff_required": True, "code": 48001, "media_id": "mid_wx_1"}

            def mock_wx_browser_pub(_bp, cfg, title, qr_out):
                call_order.append("wx_pub_browser")
                return {"ok": True, "status": "submitted", "qr": str(fake_qr)}

            def mock_csdn_pub(_bp, cfg, d, meta, title, body=""):
                call_order.append("csdn_pub")
                self.assertEqual(meta["platforms"]["csdn"]["draft_id"], "171900001")
                return {"ok": True, "platform": "csdn", "state": "published", "article_id": "171900001", "url": "https://blog.csdn.net/m0_mock/article/details/171900001"}

            with (
                patch("pubkit.env.ACCOUNTS_DIR", accts_dir),
                patch("pubkit.env.STATE_ACCOUNTS_DIR", state_dir),
                patch("pubkit.server.get_bp", return_value=object()),
                patch("pubkit.platforms.wechat.sync_draft", side_effect=mock_wx_sync),
                patch("pubkit.platforms.csdn.sync_draft", side_effect=mock_csdn_sync),
                patch("pubkit.platforms.wechat.publish_draft", side_effect=mock_wx_pub),
                patch("pubkit.platforms.wechat_browser.publish_current_draft", side_effect=mock_wx_browser_pub),
                patch("pubkit.platforms.csdn.publish_draft", side_effect=mock_csdn_pub),
                patch("pubkit.platforms.wechat.api_upload_inline_image", return_value="https://mmbiz.qpic.cn/mmbiz_png/verify_qr/0"),
            ):
                # 1) 预检识别出两个平台均尚未同步草稿
                pre = pub_publish(article_dir=str(art), platforms="wechat,csdn", confirm=False)
                self.assertTrue(pre["ok"])
                self.assertEqual(set(pre["needs_sync"].keys()), {"wechat", "csdn"})

                # 2) 一键 confirm=True：自动先跑两平台草稿同步 -> 公众号 48001 自动切浏览器发表并返直链 -> CSDN 直接发表落库
                live = pub_publish(article_dir=str(art), platforms="wechat,csdn", confirm=True)
                self.assertTrue(live["ok"])
                self.assertEqual(live["auto_synced_platforms"], ["wechat", "csdn"])
                self.assertEqual(call_order, ["wx_sync", "csdn_sync", "wx_pub_api", "wx_pub_browser", "csdn_pub"])
                self.assertEqual(live["results"]["wechat"]["verify_qr_url"], "https://mmbiz.qpic.cn/mmbiz_png/verify_qr/0")
                self.assertEqual(live["results"]["csdn"]["url"], "https://blog.csdn.net/m0_mock/article/details/171900001")

                saved_meta = json.loads((art / "meta.json").read_text(encoding="utf-8"))
                self.assertTrue(saved_meta["platforms"]["csdn"]["published"])
                self.assertEqual(saved_meta["platforms"]["csdn"]["published_url"], "https://blog.csdn.net/m0_mock/article/details/171900001")

                # 3) 单平台独立工具（csdn_publish / wx_publish）互不干扰，且不会因其他平台未填专栏报错
                art_csdn_only = self._make_sample_article(tmp / "csdn_only", account="geek_main", meta_overrides={"zhihu_column": ""})
                call_order.clear()
                csdn_res = csdn_publish(article_dir=str(art_csdn_only), confirm=True)
                self.assertTrue(csdn_res["ok"])
                self.assertEqual(csdn_res["platform"], "csdn")
                self.assertEqual(csdn_res["url"], "https://blog.csdn.net/m0_mock/article/details/171900001")
                self.assertEqual(call_order, ["csdn_sync", "csdn_pub"])

                art_wx_only = self._make_sample_article(
                    tmp / "wx_only",
                    account="geek_main",
                    meta_overrides={"csdn_category": "", "zhihu_column": ""},
                )
                call_order.clear()
                wx_res = wx_publish(article_dir=str(art_wx_only), confirm=True)
                self.assertTrue(wx_res["ok"])
                self.assertEqual(wx_res["platform"], "wechat")
                self.assertEqual(wx_res["verify_qr_url"], "https://mmbiz.qpic.cn/mmbiz_png/verify_qr/0")
                self.assertEqual(call_order, ["wx_sync", "wx_pub_api", "wx_pub_browser"])


if __name__ == "__main__":
    unittest.main()
