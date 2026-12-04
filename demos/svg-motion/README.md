# 微信 SVG 动效长图

公众号可以跑纯 SVG + SMIL 动画：无 JS、无外部依赖，粘贴进编辑器就能动。

## 六步

1. **先画静态版。** 用 `<svg width height viewBox>` 把版式摆好，普通图形和文字，先不写动画。
2. **确定动画类型。** 进入即动（`begin="0s"` + `repeatCount="indefinite"`），还是点击才动（`begin="click"` + `fill="freeze" restart="never"`）。
3. **写触发组。** 把要动的内容包进 `<g>`，动画标签写在 `<g>` 内第一层；点击类动画的初始状态用属性写死（比如 `opacity="0"`），否则点击前就可见了。
4. **排序与延迟。** 多张卡片用 `begin="click+0.2s"` 依次进场，比一次性全动更有节奏。
5. **透明触发器放最底层。** 一个覆盖全图的 `<rect fill="#FFF" opacity="0">` 放在最后，保证整张图都能点。
6. **整段 HTML 粘进公众号。** 编辑器接受内联 SVG；粘贴后检查 `<svg>` 和 `<animate>` 是否都还在。

## 硬约束（违反会被微信过滤）

- 不用 `id` / `class` / `defs` / `url(#id)` / `foreignObject`
- 不用 JS、不用块级 CSS
- 动画属性名必须在白名单内：`x y width height opacity d points stroke-width stroke-dashoffset fill`、`animateTransform` 的 `translate/scale/rotate`、`set visibility`
- 箭头不要用 `marker`，直接画 `<polygon>`
- 尺寸写显式像素，别用 `width="100%"`

## 本目录示例

`demo.html`：三张卡片点击依次进场 + 底部循环进度线。已验证：

- 浏览器里 8 个动画节点正常
- 粘进公众号编辑器后 `svg: 1 / anims: 8` 全保留
- 内嵌进 body.md 经 md_render 渲染后依然是原生 `<svg>`
