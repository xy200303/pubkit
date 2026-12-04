# AGENTS.md · 多平台技术内容生产线（公众号 · CSDN · 知乎）

> 给接手这个仓库的 agent 看：这里不是一个「日报脚本」，而是**每天产出一篇高质量技术文章，并一键同步到微信公众号、CSDN、知乎**的工作台。
> 工具和流程由人提供，**选题、研究、写作、排版与草稿同步由 agent 自己完成**。

---

## 1. 这里在做什么

产出真正有分量的技术文章，写一次 Markdown，自动适配并同步到三个平台：

- 可以是深度技术分析、开源项目拆解、工具实测、数据解读、趋势判断
- 追求「读完有收获」；宁可一篇写透，也不要注水凑数
- 人工只做两件事：**定方向**、**看草稿点头确认发布**。其余全部由 agent 完成

## 2. 仓库结构

```text
AGENTS.md                 # 本文件：总纲
README.md                 # 快速上手说明
accounts/                 # 多账号配置：一账号矩阵一份 <id>.env（绑定独立 BROWSERPILOT_ENV，不入库）
.agents/
  plugins/pubkit/         # 自动挂载 pubkit MCP 服务
  skills/                 # 核心技能（multi-platform-publisher / wechat-writer / data-chart）
pubkit/                   # 标准 src/ 布局 Python 包（MCP + CLI 服务，跨 Windows / macOS / Linux）
  pyproject.toml          # PEP 621 标准项目定义
  pubkit / pubkit.cmd     # 免安装跨平台启动器
  src/pubkit/
    server.py             # MCP 工具定义（唯一入口）
    __main__.py           # stdio MCP 与命令行入口
    env.py                # 无状态多账号配置加载（accounts/<id>.env）
    bp.py                 # BrowserPilot 跨平台客户端（支持按环境名或 ID 路由、合成富文本粘贴）
    adapt.py              # 一源三端编译器（公众号内联 HTML / CSDN GFM / 知乎 md2zhihu）
    cache.py              # 按账号 + 平台双重隔离的图床哈希缓存与历史去重
    image.py / render.py  # AI 生图、流程图、公众号样式渲染
    platforms/            # wechat.py / csdn.py / zhihu.py 三端驱动
  tests/                  # 单元测试
libs/wxmd/                # 微信公众号 13 套主题 CSS 内联渲染器
pipeline/
  DAILY.md                # 操作手册（命令与工具怎么用）
  WRITING.md              # 写法指导（唯一的写作文档）
articles/                 # 每篇文章一个目录：meta.json + body.md + images/
state/                    # 写作参考笔记与本地缓存（token 及缓存 JSON 已忽略不入库）
```

## 3. 可用工具（MCP: `pubkit`，共 10 个）

| 工具 | 用途 | 关键参数 |
| --- | --- | --- |
| `pub_status` | 体检：盘点全部或指定 `account` 的 BrowserPilot 环境、三端登录态与已有专栏列表 | `account`、`platforms` |
| `md_render` | 离线编译三端排版文件并校验 `meta.json` | `article_dir` 或 `markdown`、`theme` |
| `image_generate` | AI 生封面（21:9）或正文配图 | `prompt`、`aspect_ratio`、`out_path`、`reference` |
| `image_task` | 查询异步生图任务 | `task_id`、`out_path` |
| `image_download` | 下载论文原图 / 官方博客图到本地 | `url`、`out_path` |
| `diagram_render` | 架构图 / 流程图生成 | `nodes`、`edges`、`direction`、`out_path` |
| `pub_sync_drafts` | **核心**：一键传三端图床、转各自排版、同步微信/CSDN/知乎草稿并截图 | `article_dir`、`platforms` |
| `pub_publish` | 人工确认后正式发布（默认 `confirm=False` 只预检） | `article_dir`、`expect_title`、`confirm` |
| `wx_list_drafts` | 列指定账号公众号草稿箱 | `account`、`limit` |
| `wx_delete_drafts` / `wx_preview_qr` | 删多余公众号草稿 / 重取预览或验证二维码 | `account`、`appmsgids` / `kind` |

## 4. 每天的标准流程

1. **`pub_status` 体检**：检查目标 `account`（`accounts/<id>.env`）绑定的 `BROWSERPILOT_ENV` 下微信、CSDN、知乎登录态与身份一致性，顺带记下该号已有的 **CSDN 分类专栏**与**知乎专栏**列表；哪端掉登录就停下提醒用户扫码，**严禁尝试自动登录或绕过验证码**。
2. **先学写法再动笔**：见 `pipeline/WRITING.md`；读 `state/style-notes.md`；避开该号 `history.json` 里写过的题目。
3. **建文章目录 `articles/YYYY-MM-DD-<slug>/`**（参考 `articles/_template/`）：
   - `body.md`：唯一 Markdown 正文（不含一级标题，本地图片写相对路径 `images/xxx.png`，公式与表格按标准写）；
   - `meta.json`：**强制必填 `account`（绑定 `accounts/<account>.env`）、`csdn_category` 与 `zhihu_column`**（不设全局默认账号、不把专栏塞进 `.env`，缺项或串号直接硬拦截）。
4. **配图规范**：
   - 优先用**论文原图、官方博客图、评测截图**，注明出处；
   - 需要画图时用数据图表（`data-chart`）或结构图（`diagram_render`），不用手绘插画；
   - 封面全部用生图模型生成（`21:9` 宽幅，右侧主体左侧标题文字，戏剧化光影对比，禁止 PIL 叠字合成）；同步 CSDN 与知乎时会自动居中适配 `16:9` 封面/题图。
5. **一键同步三端草稿**：`pub_sync_drafts(article_dir="articles/<slug>")`
   - 自动将同一张本地图片按哈希缓存分别传到微信 `mmbiz`、CSDN `csdnimg`、知乎 `zhimg` 图床，彻底杜绝跨平台防盗链裂图；
   - **公众号**走 `wxmd` 内联 CSS + 外链转文末脚注；**CSDN** 走官方双栏 Markdown 编辑器；**知乎**走内置 `md2zhihu` 转换（原生公式标签 + HTML 表格 + 二级标题归一）；
   - 同稿重复同步会自动原地更新已有草稿，并在 `<article_dir>/.preview/` 生成三端实况截图与公众号预览二维码。
6. **汇报并等人工确认**：把三端草稿状态报给用户，**未经人工明确同意，绝不调用 `pub_publish(confirm=True)`**。

## 5. 写法（2026-12 起）

所有写作指导在 `pipeline/WRITING.md`。

**动笔前必须回答一句话：读者读完这篇会带走什么？** 答不出就不写。能带走的只有四种：新事实、框架、明确判断、可复现方法，至少占一样。

主题范围：开源项目、企业 AI 化落地、AI 与人性/管理、个体发展。

数据分析与建模是可选手段，不是每篇必须；但整篇必须有分量，不能是水稿。

## 6. 质量红线（不可妥协）

1. **事实可溯源**：每个数字、版本号、日期、引言都要有可核查原始链接；查不到就写「未证实」或删掉。
2. **不编造**：不虚构数据、不虚构采访、不虚构「业内人士表示」。
3. **署名与原创**：**正文末尾不加 AI 声明**；原创文章设 `original: true`。
4. **绑号与绑专栏必填且不自动发布**：每篇 `meta.json` 必填 `account`、`csdn_category`、`zhihu_column`；`pub_publish` 只在人工明确同意后传 `confirm=True`。

## 7. 汇报规范（适用于所有回复）

**默认短。** 不管在网页还是飞书，都用聊天口吻报结论，不写长文、不堆格式。

上限：**3–6 句 / 200 字以内**。超出说明没想清楚，先删再发。

禁止：Markdown 表格、多级标题、贴整篇 md、一次列五个方案。

只保留三样：**干了什么、结果如何、需要用户做什么**。

需要用户决策时给 1–3 个选项，一句话一个。链接单独一行。图片用直链或先上传，**绝不出现本地路径**。

长内容放文件里（草稿、长图、链接），对话里只放指针。
