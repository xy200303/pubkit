# AGENTS.md · 公众号内容生产线

> 给任何接手这个仓库的 agent 看：这里不是一个「日报脚本」，而是**每天产出一篇高质量公众号文章**的工作台。
> 工具和流程由人提供，**选题、研究、写作、编排由 agent 自己决定**。

---

## 1. 这里在做什么

每天产出**一篇**可以发布的公众号文章，质量优先于数量：

- 可以是当日 AI/技术新闻综述，也可以是**深度分析、工具测评、数据解读、趋势判断**
- 偶尔应当做点「重活」：抓数据做图表分析、爬取公开数据做对比、跑个小实验再写结论
- 不追求日更体量，追求「读完有收获」；宁可一篇写三天，也不要三篇注水

人工只做两件事：**定方向**、**最后点发布**。其余全部由 agent 完成。

## 2. 仓库结构

```
AGENTS.md                 # 本文件：总纲
.env                      # 密钥（OpenAI 生图、公众号 AppID/Secret）
wxkit/                    # 本地 MCP 服务（排版 / 图片 / 草稿 / 发布）
  server.py               # 工具定义（唯一入口）
  editor.py               # 公众号后台自动化（打开/填充/封面/保存/预览/发表）
  doocs.py                # doocs/md 渲染引擎桥接
  render.py / brand.py    # wenyan、自有版式两种备选渲染
  image.py                # 生图 + 下载
  wxapi.py                # 官方接口（access_token、图床上传）
  history.py              # 选题去重（used_urls / runs / last_style）
pipeline/
  DAILY.md                # 操作手册（工具怎么用）
  WRITING.md              # 写法指导（唯一的写作文档）
skills/
  gzh-design-skill/       # 公众号排版技能包：6 套主题组件库 + 校验脚本
  skills-zh/              # 中文写作技能包（natural-writing / qu-ai-wei / prose-audit ...）
  wechat-writer/          # 写作技能：选题标准 / 结构 / 润色 / 事实核查
  data-chart/             # 数据 → 手绘风图表
drafts/                   # 每天产出的 Markdown 原稿
assets/                   # 渲染好的 HTML、生成的图片
state/                    # 运行状态（token 缓存、历史、最近一次草稿）
logs/                     # 每日运行日志
```

## 3. 可用工具（MCP: wxkit，共 12 个）

| 工具 | 用途 | 关键参数 |
| --- | --- | --- |
| `md_render` | Markdown → 可粘贴的内联样式 HTML | `renderer=doocs/wenyan/brand`、`theme`、`primary_color` |
| `image_generate` | AI 生图 / 图生图 | `prompt`、`aspect_ratio`(封面 21:9)、`resolution`、`reference`、`wait` |
| `image_task` | 查生图任务 | `task_id`（配 `wait=false` 用） |
| `image_download` | 下载网图到本地 | `url` |
| `diagram_render` | **手绘风流程图**（AI 生图，中文准确） | `nodes`、`edges`、`direction`、`style`、`title` |
| `md_localize_images` | **把 md 里的本地图片转成 mmbiz 直链**（带缓存，同一图只传一次） | `path` 或 `markdown`、`write_back` |
| `wx_status` | 体检：浏览器 / 登录态 / 官方接口 | — |
| `wx_list_drafts` | 列草稿（拿 appmsgid） | `limit` |
| `wx_delete_drafts` | 按 appmsgid 删草稿 | `appmsgids` |
| `wx_create_draft` | 新建草稿 + 预览链接 | `title`、`markdown`、`cover`、`digest`、`author`、`original`、`dedupe`、`engine`(默认 api)、`resume_from` |
| `wx_edit_draft` | 就地改稿（不新建） | `draft_title`（原标题）、`markdown`、`new_title` |
| `wx_preview_url` | 重新取预览链接 | — |
| `wx_publish` | 发表（不可逆） | **`expect_title` 必填**，标题不符直接拒绝 |

## 4. 每天的基本流程

1. `wx_status` 体检；掉登录就停下报告，**不要尝试自动登录**
2. **先学写法再动笔**：见 `pipeline/WRITING.md`（找 3–5 篇同题材热点文章复刻）；读 `state/style-notes.md` 最新几条；避开 `state/history.json` 里写过的
3. 写稿到 `drafts/YYYY-MM-DD.md`（结构见 `pipeline/DAILY.md`）
4. 配图（**不用手绘插画**，2026-11-26 用户要求）：
   - 优先用**论文原图、官方博客图、评测截图**，注明出处
   - 需要自己画时用信息图/图表（`data-chart`、`diagram_render`），不要手绘插画风
   - 封面与配图：**全部用生图模型生成，禁止程序合成**（2026-11-30 用户要求）。要带的文字直接写进 prompt（标题、标签、署名都要模型画出来），不再用 PIL 叠字
   - 封面必须有冲击力：戏剧化 3D 渲染感、冷暖对撞、体积光、21:9，右侧主体左侧文字
   - 禁止：程序绘制/合成的封面（`make_rich_cover.py`、`make_diagram.py` 这类只作历史工具，不再用于封面）
   - 流程图 / 结构图：`diagram_render(nodes, edges)` —— 它内部就是调 gpt-image-2 画手绘流程图
   - 想要统一视觉风格：先定一张「主视觉」，之后每期用它当 `reference` 做图生图，只改配色/季节/情绪
5. **图片本地化**：`md_localize_images(path="drafts/xxx.md")` —— 把本地图换成官方图床直链，md 文件原地改写
   - 之后 `md_render` 预览、`wx_create_draft` 都直接用，不用再传图
   - 同一张图按内容哈希缓存，重复引用不会重复上传
6. `wx_create_draft(title, markdown, cover, digest, source_urls)`
   - **默认 `engine="api"`**：图片走官方图床转 mmbiz 直链 → `draft/add` 建草稿 → 浏览器补原创声明和预览
   - 接口没权限（48001）会自动退回浏览器粘贴方案，日志里能看到 `engine:api-failed`
   - 返回里看 `artifacts.{html,cover,preview}`；`warnings` 有内容要处理（比如封面比例不对）
   - 同名草稿已存在时自动改稿（`dedupe=true`），不会重复创建
7. 会话里发简报 + `feishu-notify` 推送预览链接
8. **等人工确认**，不自动发表

## 5. 写法

所有写作指导都在 `pipeline/WRITING.md`。
**动笔前必须回答一句话：读者读完这篇会带走什么？** 答不出就不写。能带走的只有四种：新事实、框架、明确判断、可复现方法，至少占一样。
主题范围（2026-12 起）：开源项目、企业 AI 化落地、AI 与人性/管理、个体发展。
数据分析与建模是可选手段，不是每篇必须；但整篇必须「有分量」，不能是水稿。
操作步骤在 `pipeline/DAILY.md`。

## 6. 质量红线（不可妥协）

1. **事实可溯源**：每个数字、版本号、日期、引言都要有能点开的原始链接；查不到就写「未证实」或删掉
2. **不编造**：不虚构数据、不虚构采访、不虚构「业内人士表示」
3. **署名与原创**：**正文末尾不加 AI 声明**（用户明确要求，2026-11-25）；`original=True` 会自动声明文字原创，非原创内容必须传 `original=False`
4. **不自动发布**：`wx_publish` 只在人工明确同意后调用

## 7. 视觉规范

- 渲染器默认 `doocs`，`theme` 三选一（default/grace/simple）；传 `theme="auto"` 会按轮换表自动避开上一期
- **每期换视觉**：读 `state/history.json` 的 `last_style`，不连续重复主题+主色组合
- 主色建议：深蓝 `#0F4C81`（公司/严肃）、墨绿 `#2F5D50`（研究）、砖红 `#B3414A`（争议/事故）、靛紫 `#4B3F72`（产品/趋势）、暖橙 `#C2610F`（轻松/工具）
- **封面必须是真实图片**（生成的或下载的），不接受程序绘制的模板图
- 只有万不得已（对文字像素级精确有要求）才用 `engine="svg"` 的代码绘制版

## 8. 技能库

| 技能 | 位置 | 什么时候用 |
| --- | --- | --- |
| `wechat-writer` | `skills/wechat-writer/` | 每次写稿的默认流程：选题、结构、去 AI 味、事实核查 |
| `gzh-design` | `skills/gzh-design-skill/` | 想要更花哨的版式时（6 套主题组件库 + 校验脚本） |
| `natural-writing` | `skills/skills-zh/skills/writing/natural-writing/` | 通用中文写作总控，起草长篇时用 |
| `qu-ai-wei` | 同上 `qu-ai-wei/` | 想改得更像人写的时候用 |
| `prose-audit` | 同上 `prose-audit/` | 只审不改，给修改优先级（自查用） |
| `precise-prose` | 同上 `precise-prose/` | 技术类稿件润色，保护术语、数字、单位 |
| `voice-profile` | 同上 `voice-profile/` | 从样文提炼「极客小云」的文风，保持长期一致 |
| `data-chart` | `skills/data-chart/` | **数据解读类文章必用**：CSV/JSON → 手绘风图表，别用 AI 画数据 |

所有技能都软链到了 `~/.dsh/skills/`，DSH 会话里可直接 `skill` 加载。

技能按需取用，不强制顺序。

## 9. 常见故障

| 现象 | 处理 |
| --- | --- |
| 建稿中途失败 | 用 `resume_from="paste"` / `"cover"` / `"preview"` 续跑，不用整条重来 |
| 想复盘某次调用 | 看 `logs/tool-calls.jsonl`（工具名、耗时、参数摘要、结果） |
| `wx_status` 显示掉登录 | 让用户重新扫码，停 |
| 建草稿报「缺少封面图」 | 先 `image_generate` / `image_download` 拿图 |
| 建稿报 48001 / engine:api-failed | 账号无草稿接口权限，会自动退回浏览器方案，不用手动改 |
| 正文粘贴失败（3 次） | 检查是否有弹层挡着；`_close_dialogs` 会自动处理一次 |
| 预览取不到 | 草稿已保存，把草稿箱状态报给用户即可 |
| 官方接口报 40164 | 出口 IP 不在白名单，让用户加 `42.194.149.138` |
| 官方接口报 48001 | 账号无该接口权限（未认证订阅号常见），改走浏览器方案 |

## 10. 汇报规范（2026-11-24 起，适用于**所有**回复）

**默认短。** 不管在网页还是飞书，都用聊天口吻报结论，不写长文、不堆格式。

上限：**3–6 句 / 200 字以内**。超出说明没想清楚，先删再发。

禁止：Markdown 表格、多级标题、贴整篇 md、一次列五个方案。

只保留三样：**干了什么、结果如何、需要用户做什么**。

需要用户决策时给 1–3 个选项，一句话一个。链接单独一行。图片用直链或先上传，**绝不出现本地路径**。

长内容放文件里（草稿、长图、链接），对话里只放指针。

（以下为飞书专项细节）

飞书是**聊天窗口**，不是文档预览器。汇报按聊天的方式写：

- **3–6 句**，口语，像跟同事说"今天的活儿干完了"
- 不用 Markdown 表格、不用多级标题、不贴整篇 md
- 需要用户决策时，给 1–3 个选项，一句话一个
- 链接单独一行，前面一句话说明它是什么
- 图片用 mmbiz 直链或先上传，**绝不出现 `/root/...` 本地路径**

反例（不要这样）：

```
## 建稿记录
| 步骤 | 耗时 |
|---|---|
| render | 1.2s |
```

正例：

```
今天的稿子写完了，标题是《xxx》。
配了 6 张图，排版用了极简风格。
预览：https://mp.weixin.qq.com/mp/previewdraft?...
要改哪里告诉我，没问题我就留着了。
```

发送方式：`scripts/feishu_send_md.py`（自动转图片直链，默认只发摘要，`--full` 才发全文）。
