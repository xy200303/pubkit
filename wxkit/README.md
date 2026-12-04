# wxkit · 本地公众号排版 / 发布 MCP 服务

把「Markdown → 排版 → 封面 → 建草稿 → 预览链接」做成一组稳定工具，跑在本机，
通过 MCP（Streamable HTTP）暴露给 DSH / Claude / Cursor 等任意 MCP 客户端。

不需要 AppID / AppSecret，也不需要认证服务号的接口权限 —— 用的是浏览器驱动公众号后台。
适用于**未认证个人订阅号**（开放平台接口基本不可用）的场景。

---

## 为什么 Markdown 能直接变成公众号排版

公众号正文编辑器是 ProseMirror。粘贴时它会解析系统剪贴板里的 `text/html`，
**逐节点保留 inline style 和标签结构**（会丢 `<style>/<script>`，但保留 `style=""`）。

所以 mdnice / 文颜这类工具的原理只有三步：

1. Markdown → HTML；
2. 把主题 CSS **内联**到每个标签的 `style` 属性上（css-inline / juice 做的事）；
3. 把这段 HTML 以 `text/html` 放进剪贴板，用户按 Ctrl+V。

本项目把第 3 步自动化了：`xclip -t text/html` 写系统剪贴板 + Playwright 发真实 `Ctrl+V`，
ProseMirror 走的是正常 paste 流程，排版完整落地。

图片是唯一的例外：公众号会过滤外链图片，必须先传到 `mmbiz.qpic.cn`。
本项目直接复用后台自带上传器（编辑器/图片库的 file input），
上传后从 DOM 里读出官方 mmbiz 链接 —— 等于「用官方图床」但不用开放接口。

---

## 工具清单（MCP）

| 工具 | 作用 |
| --- | --- |
| `md_render` | Markdown → 内联样式 HTML（`renderer=doocs` 默认，可选 wenyan / brand） |
| `image_generate` / `image_download` | 生图 / 下网图，作为**封面或正文插图**（封面不程序绘制） |
| `wx_status` | 检查 BrowserPilot 连接、后台标签、登录态 |
| `wx_create_draft` | **一条龙**：排版 → 封面 → 建草稿 → 返回预览链接 |
| `wx_preview_url` | 取当前草稿的预览（二维码）链接 |
| `wx_list_drafts` / `wx_delete_drafts` | 列草稿 / 按 appmsgid 批量删除 |
| `wx_upload_cdn` | **官方接口**上传图片（AppID/Secret），返回 mmbiz 直链，不碰浏览器 |
| `wx_api_status` | 检查 AppID/Secret + IP 白名单 |
| `image_generate` / `image_download` | 生图 / 下载网图到 assets/ |
| `wx_upload_image` | 旧的浏览器上传方式（保留兜底） |
| `wx_publish` | 发表当前草稿（不可逆，需显式调用） |

实测：`wx_create_draft` 全流程 **12～15 秒**，返回
`https://mp.weixin.qq.com/mp/previewdraft?...`，在微信里打开即可看到真实排版效果。

## 依赖

- BrowserPilot 在运行，且已登录 `mp.weixin.qq.com`（扫码一次，登录态保留在环境里）
- Python 3.10+，`mcp<2`、`fastapi`、`uvicorn`、`pillow`、`pyzbar`（+ 系统 `libzbar0`、`xclip`）
- 排版引擎：`tools/node_modules/.bin/wenyan`（文颜 CLI）

## 渲染后端

| renderer | 说明 |
| --- | --- |
| `doocs`（默认） | doocs/md 引擎：`theme` = default / grace / simple，`primary_color` 任意 hex，支持 mac 代码块、行号、脚注、首行缩进、两端对齐 |
| `wenyan` | 文颜 8 套主题，`theme` = default / orangeheart / lapis / pie / maize / purple / rainbow / phycat |
| `brand` | 本账号固定版式（纯 Python，无 node 依赖） |

doocs 后端需要 `tools/doocs-md`（已 clone + pnpm install，约 1.1G）。
渲染耗时约 1.3s/次，进程隔离，挂了不影响主服务。

## 启动

```bash
./wxkit/run.sh          # 起在 127.0.0.1:8765
curl localhost:8765/healthz
```

MCP 端点：`http://127.0.0.1:8765/mcp`

## 目录

```
wxkit/
  bp.py       BrowserPilot MCP 客户端（重试 / 等待原语 / 剪贴板）
  editor.py   公众号后台自动化（打开编辑器 → 元信息 → 正文 → 封面 → 保存 → 预览）
  render.py   Markdown 渲染（wenyan / brand）
  server.py   FastAPI + FastMCP，工具定义
  run.sh      启动脚本
assets/       渲染出的 html、图片
state/        最近一次草稿记录（last_draft.json）
```

## 稳定性设计

- 每一步都有**后置条件校验**（标题值等于预期、正文含 h1/blockquote 且 `[style]` 数量 ≥3、封面弹窗关闭）
- 全部用 `wait_js` 轮询等待，不用固定 sleep
- 正文粘贴失败自动重试 3 次（重新清空 + 重写剪贴板 + 重新粘贴）
- 预览二维码最多重试 3 次（关弹窗 → 点击 → 等待）
- 任何异常返回结构化 JSON（`ok:false / error / steps`），便于上游判断与告警

## 已知限制

- 预览是**二维码**，不是可直接转发的链接；本项目解出二维码里的 `previewdraft` URL，可直接推送
- `tempkey` 有时效，预览链接不宜长期保存
- 后台改版会改选择器，选择器集中在 `editor.py` 顶部，便于维护
