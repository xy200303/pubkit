---
name: generate-wechat-theme
description: >-
  微信公众号个性化排版主题 CSS 生成与定制技能（基于文颜 @wenyan-md/core 的 #wenyan 规范，Apache-2.0）。
  当用户希望告别千篇一律的内置模板、按文章气质定制专属公众号排版风格，或用自然语言生成/微调公众号主题 CSS 时加载。
metadata:
  credits: 改编自 caol64/wenyan-cli 官方 generate-wechat-theme 与 apply-wechat-custom-theme 技能 (Apache-2.0)
---

# 微信公众号专属主题定制技能（`generate-wechat-theme`）

拒绝每篇文章都套同一套现成模板。借助 `@wenyan-md/core` 的 CSS 编译与内联引擎，我们可以根据每篇文章的题材与气质（硬核系统工程、前沿论文精读、深度商业观察、人文随笔），用纯 CSS 打造独一无二的公众号排版，同时**完整保留 MathJax 原生矢量公式与代码块语法高亮**。

---

## 一、与 `pubkit` 无缝衔接的两种落盘方式

生成好 CSS 后，直接按需存放，`md_render` 与 `pub_sync_drafts` 会**自动识别并注入内联样式**，无需额外敲外部命令：

1. **单篇量身定制（一文一韵 · 推荐）**：
   直接保存为 `<article_dir>/theme.css`（例如 `articles/2026-12-05-xxx/theme.css`）。只要文章目录下存在 `theme.css`，编译和同步公众号草稿时会自动优先生效。
2. **沉淀为可复用命名主题**：
   若某套风格希望在后续多篇文章中复用，保存为 `pipeline/themes/<theme-name>.css`，之后在任意文章的 `meta.json` 中填 `"theme": "<theme-name>"` 即可直接调用。

---

## 二、`#wenyan` CSS 编写硬约束（违反将导致样式失效）

### 1. 强制 `#wenyan` 命名空间前缀（最关键）
除 `:root` 变量声明外，**每一条 CSS 选择器都必须以 `#wenyan ` 开头**（中间带空格）：
- 正确：`#wenyan h2 { ... }`、`#wenyan blockquote::before { ... }`
- 错误：`h2 { ... }`（缺少 `#wenyan` 前缀会被引擎忽略）

### 2. 字体与外部资源红线
- **严禁 `@font-face` 与远程字体**，不要在 `#wenyan` 强锁死偏门字体族，优先沿用微信客户端原生系统字体栈；
- **严禁本地相对图片路径**（如 `url("./bg.png")` 在公众号后台必裂）；需要几何角标、引号纹样或网格底纹时，**使用内联 SVG Data URI**：
  `background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' ...>...</svg>");`
- **严禁依赖 `position: absolute` / `fixed`**：微信公众号后台安全清洗器会剥离绝对定位属性，导致绝对定位的伪元素掉入普通文档流独占一行；`::before` / `::after` 装饰请一律使用 `display: inline-block` 流式排布；

### 3. 可自由发挥设计感的高级特性
`@wenyan-md/core` 会通过 JSDOM 将以下特性自动展开为微信兼容的内联节点：
- `:root { --accent: #0F4C81; ... }` CSS 变量体系；
- `::before` / `::after` 伪元素（可用于标题章节装饰块、引用块巨型引号 `“"`、分割线几何徽标）；
- `linear-gradient(...)` 渐变色块、细边框卡片阴影与圆角标签。

---

## 三、核心选择器速查与高质量骨架模板

| 目标元素 | 选择器 | 设计切入点 |
| --- | --- | --- |
| 全局正文画布 | `#wenyan` | 字号 `15.5px`、行高 `1.82`、正文墨色 `#27272A` |
| 段落 | `#wenyan p` | 段距 `1.15em 0`、字间距 `0.03em`、左对齐防英文单词拉扯 |
| 二级主标题 | `#wenyan h2` / `h2::before` / `h2::after` | 杂志感顶线、侧边双色竖条、底部短横线或淡底编号条 |
| 三级子标题 | `#wenyan h3` / `h3::before` | 几何圆点/方块前缀、紧凑左边框 |
| 引用/导读卡 | `#wenyan blockquote` / `blockquote::before` | 纸感暖灰底、装饰引号、细圆角信息卡 |
| 行内代码 | `#wenyan p code`、`#wenyan li code` | 低饱和底色胶囊，字号 `0.88em` |
| 代码块容器 | `#wenyan pre` / `#wenyan pre code` | 圆角 `8px`、柔和阴影（语法着色与 Mac 圆点由引擎自动注入） |
| 数据表格 | `#wenyan table` / `th` / `td` | 极简三线表或淡灰表头，字号 `13px` |
| 块级公式 | `#wenyan .block-equation` | 居中展示、上下留白或浅色衬底框，横向可滑动 |
| 文末脚注区 | `#wenyan #footnotes p` | 小字号次级灰，避免喧宾夺主 |

### 骨架起点示例

```css
:root {
  --ink: #18181b;
  --ink-body: #27272a;
  --ink-muted: #71717a;
  --accent: #0f4c81;
  --accent-soft: #f0f6fc;
  --surface: #faf9f6;
  --border: #e4e4e7;
}

#wenyan {
  font-size: 15.5px;
  line-height: 1.84;
  color: var(--ink-body);
  letter-spacing: 0.02em;
}

#wenyan p {
  margin: 1.15em 0;
  text-align: left;
}

#wenyan h2 {
  position: relative;
  margin: 2.4em 0 1.1em;
  padding: 0 0 0.55em 0;
  font-size: 1.24em;
  line-height: 1.45;
  font-weight: 700;
  color: var(--ink);
  border-bottom: 1px solid var(--border);
}

#wenyan h2::after {
  content: "";
  position: absolute;
  left: 0;
  bottom: -2px;
  width: 44px;
  height: 3px;
  background: var(--accent);
}

#wenyan h3 {
  margin: 1.8em 0 0.8em;
  padding-left: 10px;
  font-size: 1.08em;
  font-weight: 700;
  color: var(--ink);
  border-left: 3px solid var(--accent);
}

#wenyan blockquote {
  position: relative;
  margin: 1.6em 0;
  padding: 14px 16px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 3.5px solid var(--accent);
  border-radius: 0 8px 8px 0;
  color: #3f3f46;
}

#wenyan blockquote p {
  margin: 0.4em 0;
  font-size: 0.94em;
  line-height: 1.75;
}

#wenyan strong {
  color: var(--accent);
  font-weight: 600;
}

#wenyan p code,
#wenyan li code,
#wenyan td code {
  padding: 2px 5px;
  margin: 0 2px;
  font-size: 0.86em;
  color: var(--accent);
  background: var(--accent-soft);
  border-radius: 4px;
}

#wenyan pre {
  margin: 1.4em 0;
  padding: 0.6em;
  border-radius: 8px;
  font-size: 12.5px;
  line-height: 1.85;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.12);
}

#wenyan pre code {
  display: block;
  overflow-x: auto;
  margin: 0.4em;
  padding: 0;
}

#wenyan table {
  border-collapse: collapse;
  margin: 1.5em auto;
  width: 100%;
  display: table;
  text-align: left;
}

#wenyan table th,
#wenyan table td {
  padding: 8px 10px;
  font-size: 13px;
  line-height: 1.6;
  border: 1px solid var(--border);
}

#wenyan table th {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 700;
}

#wenyan .block-equation {
  margin: 1.4em 0;
  padding: 12px 8px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 6px;
  text-align: center;
  overflow-x: auto;
}

#wenyan img {
  display: block;
  max-width: 100%;
  height: auto;
  margin: 1.4em auto 0.4em;
  border-radius: 6px;
}

#wenyan hr {
  border: none;
  border-top: 1px solid var(--border);
  margin: 2.2em 0;
}
```

---

## 四、执行与质检闭环

1. **读文章定调**：先看文章主题与语气（例如底层架构拆解适合冷峻瑞士蓝图风，人文管理思考适合暖调杂志纸本书风），不要套千篇一律的大色块标题；
2. **写 CSS 落盘**：写入 `articles/<slug>/theme.css`（或 `pipeline/themes/<name>.css`）；
3. **编译校验**：调用 `md_render(article_dir="articles/<slug>")` 验证无报错且 `wechat_theme` 显示自定义主题已生效；
4. **预览把关**：同步草稿后截图核查标题、表格、公式块与代码块的视觉呼吸感，不满意直接改几行 CSS 重新同步即可。
