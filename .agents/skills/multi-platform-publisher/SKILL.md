---
name: multi-platform-publisher
description: 微信公众号、CSDN、知乎「一稿三投」自动排版、图床转存、草稿同步与发布操作技能。同步多平台草稿、检查登录态与专栏、发布文章时使用。
---

# 一稿三投操作流程（公众号 · CSDN · 知乎）

## 1. 开工体检与专栏盘点

动手前先调 `pub_status()`（或 `pub_status(account="<id>")`）：
- 确认 `accounts/<id>.env` 的微信公众号官方接口连通（`WX_APPID` / `WX_SECRET`），以及对应 BrowserPilot 环境（`BROWSERPILOT_ENV`）下 CSDN、知乎已登录且无串号告警；
- 若 CSDN 或知乎掉登录，提醒用户在对应 BrowserPilot 窗口扫码登录，**严禁尝试自动账密重登或绕过验证码**；
- 从返回结果查看该账号已有的 **CSDN 分类专栏（`categories`）** 与 **知乎专栏（`columns`）**，供填写本文 `meta.json`。

## 2. 单篇文章目录规范

在 `articles/<YYYY-MM-DD-slug>/` 下维护三样东西（可复制 `articles/_template/`）：
- `meta.json`：
  - **`account`（强制必填）**：本文绑定的运营账号标识（对应 `accounts/<account>.env`，严禁串号）；
  - `title`、`digest`、`author`、`cover`（如 `images/cover.png`，推荐 `21:9` 宽幅，CSDN/知乎会自动适配 `16:9`）；
  - `tags`：1–5 个关键词标签（CSDN 用作文章标签，知乎用作文章话题）；
  - **`csdn_category`（强制必填）**：本文在该账号下的 CSDN 分类专栏，严禁留空；
  - **`zhihu_column`（强制必填）**：本文在该账号下的知乎收录专栏，严禁留空；
- `body.md`：唯一 Markdown 真源。**不含一级标题**，图片一律写本地相对路径 `images/xxx.png`，外链保持标准 `[文字](https://...)`，公式保持标准 `$...$` / `$$...$$`。
- `images/`：封面图与正文配图（配图创作与质检统一遵循 `visual-craft` 技能，写作与去 AI 味遵循 `deep-writing` 技能；本技能只负责三端编译、图床转存与草稿分发，绝不向正文掺入额外装饰标记）。

## 3. 同步三端草稿

调用 `pub_sync_drafts(article_dir="articles/<slug>")`（或命令行 `pubkit sync articles/<slug>`）：
- **微信公众号**：纯官方 HTTP 接口零浏览器依赖 → 自动传 `mmbiz` 图床 → `@wenyan-md/cli` 原生编译内联 CSS（矢量公式、代码高亮与引用链接脚注） → 经 `draft/add` 与 `draft/update` 无损落库，并由 `draft/get` 临时预览链接生成二维码；
- **CSDN**：走官方双栏 Markdown 编辑器 `editor.csdn.net/md/` → 传 `csdnimg` 图床 → 写入原生 GFM Markdown → 勾选必填 `csdn_category`、标签、摘要与封面存草稿；
- **知乎专栏**：委托 `@wenyan-md/core` 语法树转换 → 传 `zhimg` 图床、LaTeX 转知乎原生公式节点、表格转 HTML `<table>`、标题归一 `h2/h3` → 写入草稿、上传题图、绑定话题并强制勾选 `zhihu_column`。

同步完成后，检查 `<article_dir>/.preview/` 下的三端预览截图与公众号预览二维码，发给用户确认。

## 4. 人工确认后发布

- 未经用户明确同意，绝不调用正式发布；
- **单平台独立发布**（推荐，互不干扰且只校验对应平台必填项）：
  - 只发微信公众号：`wx_publish(article_dir="articles/<slug>", confirm=True)`（自动按需走官方接口同步草稿；个人号遇 `48001` 自动切网页点发表并返回 `verify_qr_url` 扫码直链）；
  - 只发 CSDN：`csdn_publish(article_dir="articles/<slug>", confirm=True)`（自动按需传 `csdnimg` 图床、填标签专栏与无损封面建稿，确认后直接发表并返回文章 `url`）；
  - 只发知乎专栏：`zhihu_publish(article_dir="articles/<slug>", confirm=True)`；
- **多端联合发布**：`pub_publish(article_dir="articles/<slug>", platforms="wechat,csdn,zhihu", confirm=True)`。
