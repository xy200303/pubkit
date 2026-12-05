# pubkit

面向 Agent 的**微信公众号 · CSDN · 知乎「一稿三投」自动生产与分发流水线**（跨支持 Windows / macOS / Linux）。

只需维护一份标准 Markdown 原稿（`body.md` + `meta.json`），本地 `pubkit` 服务（MCP + CLI 一体）自动完成三端图床隔离转存、各自原生排版编译、草稿幂等同步与预览截图，人工确认后一键发布。

## 核心特性

- **无状态多账号矩阵隔离（`accounts/<id>.env`）**：你有几套号就建几份 `.env`，每套号绑定独立的 `BROWSERPILOT_ENV` 浏览器窗口与独立的 `state/accounts/<id>/` 图床/Token 缓存；每篇文章通过 `meta.json` 的 `"account"` 强制绑定目标账号并核验登录身份，多号并行绝不串号。
- **三端各自最优排版，互不污染**：
  - **微信公众号**：基于 `wenyan`（`@wenyan-md/cli`）渲染，内置 8 套文颜主题 + `pipeline/themes/` 下 13 套 `#wenyan` 扩展主题 + 单篇 `theme.css` 自由定制，全程通过微信官方 HTTP 接口（`draft/add` / `draft/update` / `draft/get`）零浏览器依赖落库并生成预览二维码（同时提供 `wx_sync_html` 原生 HTML 直投工具）；
  - **CSDN**：直驱官方双栏 Markdown 编辑器（`editor.csdn.net/md/`），自动转存 `csdnimg` 图床，完整保留代码高亮、LaTeX 公式、表格与外链；
  - **知乎专栏**：基于 `@wenyan-md/core` 语法树转换，自动转存 `zhimg` 图床、将 `$...$`/`$$...$$` 转为知乎原生公式节点、管道表格转 HTML `<table>`、标题归一为知乎二级标题体系。
- **深度写作与出版级视觉体系**：
  - **`pipeline/` 创作总控**：以「读者读完能带走什么」为唯一价值试金石，追求优美从容的现代汉语文气；
  - **三个高纯度内置 Skills**：`deep-writing`（一手取证 + 同案例因果推演 + 31 条中文去 AI 味手术刀）、`visual-craft`（一手原图截取 + `@2x` 精确几何框图 + 300 DPI 极简数据图 + 杂志级留白封面）、`multi-platform-publisher`（防串号三端同步）；
  - **全套配图工具链**：内置 `page_capture`（论文/GitHub 原图无网格截取）、`diagram_render`（`@2x` 锐利零错字 SVG/HTML 框图）、`chart_render`（Economist / SemiAnalysis 风格高清数据图）与 `image_generate`。
- **草稿先行、人工把关**：`pub_sync_drafts` 同稿原地更新不堆垃圾草稿，并产出三端编辑器实况截图；`pub_publish` 默认预检，仅在显式 `confirm=True` 且标题精确匹配时发表。

## 快速上手

### 1. 安装依赖与配置多账号 `accounts/<id>.env`

```bash
pip install -e ./pubkit
npm install -g @wenyan-md/cli
cp accounts/_template.env accounts/geek_cloud.env
```

在 `accounts/<账号名>.env` 中填入微信公众号 `WX_APPID` 与 `WX_SECRET`（并在公众号后台配置本机出口 IP 白名单，公众号全程无需浏览器）；同时打开 [BrowserPilot](https://browser.xyun.dev) 开启本地 MCP，为每个运营账号创建独立窗口扫码登录 CSDN 与知乎，将环境名或 ID 填入 `BROWSERPILOT_ENV`。

### 2. 检查全部或指定账号状态与已有专栏

```bash
# Linux / macOS / Git Bash
./pubkit/pubkit status
./pubkit/pubkit status --account geek_cloud

# Windows PowerShell / CMD
pubkit\pubkit.cmd status --account geek_cloud
```

### 3. 新建文章（绑定 `account` 与专栏）并同步三端草稿

```bash
cp -r articles/_template articles/2026-12-04-hello
# 编辑 articles/2026-12-04-hello/meta.json（强制必填 account、csdn_category、zhihu_column）和 body.md

# 本地离线编译三端格式并校验 meta.json
pubkit\pubkit.cmd render articles/2026-12-04-hello

# 一键上传三端图床并同步到微信、CSDN、知乎草稿箱
pubkit\pubkit.cmd sync articles/2026-12-04-hello

# 人工确认预览无误后正式发表
pubkit\pubkit.cmd publish articles/2026-12-04-hello --expect-title "文章标题" --confirm
```

### 4. IDE / Agent 自动接入

仓库内置 `.agents/plugins/pubkit/` 与 `.agents/skills/`，使用支持 `.agents` 协议的客户端打开本工作区即可自动挂载 `pubkit` MCP 工具与写作排版技能。

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `AGENTS.md` | Agent 工作总纲：写作标准、一稿三投流程、质量红线与汇报规范 |
| `accounts/` | 多账号凭据目录：一套矩阵一份 `<id>.env`（仅 `_template.env` 入库，真实凭据已忽略） |
| `.agents/` | 自动挂载的 `pubkit` MCP 插件与三大核心技能（`deep-writing` / `visual-craft` / `multi-platform-publisher`） |
| `pubkit/` | 核心 Python 服务包（MCP `stdio`/`http` + 跨平台 CLI） |
| `pipeline/` | `WRITING.md`（深度写作与文气总纲）、`SOURCES.md`（一手信源与选题池）、`DAILY.md`（操作手册）、`themes/`（13 套 `#wenyan` 扩展主题） |
| `articles/` | 文章目录与 `_template/` 模板 |
| `state/` | 纯运行时本地缓存（全目录已被 Git 忽略，不存放人工文档） |
