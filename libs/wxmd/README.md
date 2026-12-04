# wxmd

Markdown 转微信公众号 HTML。解析、主题来自 WeMD，其余是公众号侧的适配。

## 用法

```bash
echo '{"markdown":"正文","theme":"knowledge-base","options":{"font":"serif","fontSize":18}}' | node render.mjs
```

```js
import { render, themes } from './render.mjs'
const html = render('# 标题\n\n正文', 'knowledge-base', { font: 'serif' })
```

主题：academic-paper / aurora-glass / bauhaus / cyberpunk-neon / knowledge-base /
luxury-gold / morandi-forest / neo-brutalism / receipt / sunset-film /
doocs-default / doocs-grace / doocs-simple

字体：system / serif / sans / kai（公众号不能加载字体文件，只能靠设备自带字体栈）

## 流程（和 WeMD 复制链路对齐，顺序不能改）

1. `formatMarkdown()` —— WeMD 的主题靠它把标题包进 `.content` 之类的结构，少了这步样式全落空
2. markdown-it 解析
3. 展开 CSS 变量（`expandCSSVars`）
4. 套主题 CSS
5. juice 内联（processHtml）
6. **把继承样式落到每个节点**（`flattenInheritedStyles`）
7. 按字号缩放（`scaleFontSize`，jsdom 读计算样式）
8. 清掉 `<style>` / `id` / `class` / `data-tool`

## 第 6 步为什么不能省

公众号会清洗**最外层容器**的样式。WeMD 复制走的是原生选区 + `execCommand('copy')`，
浏览器会把继承后的计算样式落到每个节点上；我们如果只内联 CSS 规则，字号、行高
这些继承属性留在根节点，粘进公众号后根节点被清洗，剩下的就是微信默认间距——
表现就是「边距和字号跟 WeMD 对不上」。

所以要用 jsdom 逐元素算 `getComputedStyle`，把 font-size / line-height /
letter-spacing / color / text-align 等显式写回节点。

## 依赖

- `vendor/wemd-core.cjs`：WeMD core 的预打包产物（解析器 + 主题处理）
- `jsdom`：算计算样式用

主题 CSS 是从 WeMD `packages/core/src/themes/*.ts` 提取的，**不要用 `templates/*.css`**，
那是导出用的旧文件，padding 都不一样（30px vs 5px）。
