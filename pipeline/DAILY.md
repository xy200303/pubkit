# 操作手册（一稿三投）

只管工具怎么用。深度写法与文气见 `WRITING.md`，一手信源与选题池见 `SOURCES.md`，总纲与红线见 `AGENTS.md`。

## 1. 多账号配置（`accounts/<account>.env`）

每套运营矩阵一份独立配置文件，复制 `accounts/_template.env` 为 `accounts/<账号名>.env`（如 `accounts/geek_cloud.env`）：
- `WX_APPID` / `WX_SECRET`：微信公众号官方接口凭据（公众号全程走纯官方 HTTP 接口，无需浏览器）；
- `BROWSERPILOT_ENV`：该套账号专属的 BrowserPilot 环境 ID 或环境名称（供 CSDN 与知乎物理隔离 Cookie），在该窗口内提前扫码登录好对应的 CSDN、知乎；
- `CSDN_ACCOUNT` / `ZHIHU_ACCOUNT`：用于同步前防串号强核验（浏览器实际登录身份与 `.env` 不一致会直接拦截）；
- **注意**：`csdn_category` 与 `zhihu_column` 严禁放 `.env`，必须在每篇文章自己的 `meta.json` 里与 `account` 一起按篇显式填写。

## 2. 文章目录结构

复制 `articles/_template/` 为 `articles/<YYYY-MM-DD-slug>/`：

```text
articles/<日期-slug>/
  meta.json    强制必填：account / title / digest / cover / tags / csdn_category / zhihu_column
  body.md      唯一正文真源（不含一级标题，本地图片统一写 images/xxx.png）
  images/      封面与正文配图（原图截取 / @2x 技术框图 / 300 DPI 数据图）
  prompts/     封面提示词与可复现 SVG/HTML 框图源码
  render/      三端编译产物（wechat.html / csdn.md / zhihu.html / zhihu.md）
  .preview/    三端草稿预览截图与公众号预览二维码
```

## 3. 命令行与 MCP 常用操作

Windows 下把 `./pubkit/pubkit` 替换为 `pubkit\pubkit.cmd`，参数一致：

```bash
# 1. 开工体检：盘点全部（或 --account 指定单个）运营账号的登录态与已有专栏
./pubkit/pubkit status
./pubkit/pubkit status --account geek_cloud

# 2. 本地离线编译预览（不碰浏览器，顺带校验 meta.json 必填项）
./pubkit/pubkit render articles/2026-12-04-demo

# 3. 一键同步三端草稿（也可加 --platforms csdn 只推单端）
./pubkit/pubkit sync articles/2026-12-04-demo

# 4. 人工确认后单平台独立一键发布（未建稿或改过图文会自动先重同步草稿；不带 --confirm 仅输出预检单）
./pubkit/pubkit publish-wx articles/2026-12-04-demo --confirm
./pubkit/pubkit publish-csdn articles/2026-12-04-demo --confirm
./pubkit/pubkit publish-zhihu articles/2026-12-04-demo --confirm

# 或多端联合一键发布
./pubkit/pubkit publish articles/2026-12-04-demo --confirm
```

MCP 会话中直接调用同名工具：`pub_status` → `page_capture` / `diagram_render` / `chart_render` / `image_generate` → `pub_sync_drafts` →（等人工确认）→ `pub_publish(confirm=True)`。

## 4. 常见故障处理

| 现象 | 处理 |
| --- | --- |
| 报缺少 `csdn_category` / `zhihu_column` | 先调 `pub_status` 看账号已有专栏，补进该篇 `meta.json` |
| 某端提示未登录或安全验证 | 工具会自动把对应 BrowserPilot 窗口拉到前台，手动扫码/验证后重跑即可 |
| 公众号报 `40164` | 本机出口 IP 未加公众号白名单，去公众号后台「设置与开发 → 基本配置」添加本机出口 IP |
| 公众号发表返回 `48001` | 个人号无官方发表接口权限（仅企业认证号开放），草稿已无损就绪，用手机「订阅号助手」勾原创一键发表 |

## 发表默认开启留言

网页端发表时，`wx_publish_browser` 会先确保草稿的「留言」开关是打开的，再点发表。
勾不上会在返回的 steps 里给出 `comments` 一步的失败原因；「快捷私信」与留言互斥，遇到就是它挡着。
