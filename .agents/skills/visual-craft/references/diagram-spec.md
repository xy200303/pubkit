# `@2x` 精确技术框图与信息卡设计规范

> 萃取自开源 `baoyu-diagram`（MIT）几何图层体系，专为微信公众号手机端阅读与知乎/CSDN 桌面端高清展示校准。

当需要画**系统架构、机制拆解、调用链路、状态机、新旧方案对比**时，手写自包含的精确 SVG（或极简 HTML 对比卡）传给 `diagram_render`，输出 `@2x` 锐利 PNG。

---

## 一、核心纪律

1. **零外部依赖**：SVG/HTML 内禁止 `@import` 远程字体、禁止外链图片或脚本，确保离线渲染毫秒级一致。
2. **全部颜色走 CSS 变量**：在 `<style>:root { ... }</style>` 统一声明色板，图元只引用 `var(--...)`，严禁满篇硬编码散乱色值。
3. **手机端字号放大校准**：公众号读者 85% 在手机竖屏看图，画布逻辑宽度控制在 `760px–920px`，正文字号不得小于 `13px`，次级注解不得小于 `11px`（避免桌面能看、手机眯眼的通病）。
4. **中文宽框留余量**：等字号下中文字符比英文宽约 1.7 倍。组件框宽度按 `字数 × 16px + 48px` 估算，宁宽勿挤。

---

## 二、两套内置学术/出版色板（默认选 `editorial-light`）

### 1. `editorial-light`（默认 · 清澈学术浅底，三端最耐看）

```css
:root {
  --bg: #FAF9F6;
  --bg-grid: #ECEAE4;
  --mask: #FAF9F6;
  --text: #18181B;
  --text-muted: #52525B;
  --arrow: #64748B;
  --color-primary-fill: rgba(15, 76, 129, 0.10);
  --color-primary-stroke: #0F4C81;
  --color-secondary-fill: rgba(5, 150, 105, 0.10);
  --color-secondary-stroke: #059669;
  --color-accent-fill: rgba(180, 83, 9, 0.10);
  --color-accent-stroke: #B45309;
  --color-alert-fill: rgba(190, 18, 60, 0.10);
  --color-alert-stroke: #BE123C;
  --color-neutral-fill: rgba(100, 116, 139, 0.10);
  --color-neutral-stroke: #64748B;
}
```

### 2. `slate-dark`（深色架构图 · 适合底层内核/算子/网络拓扑）

```css
:root {
  --bg: #0F172A;
  --bg-grid: #1E293B;
  --mask: #0F172A;
  --text: #F8FAFC;
  --text-muted: #94A3B8;
  --arrow: #64748B;
  --color-primary-fill: rgba(8, 51, 68, 0.55);
  --color-primary-stroke: #22D3EE;
  --color-secondary-fill: rgba(6, 78, 59, 0.50);
  --color-secondary-stroke: #34D399;
  --color-accent-fill: rgba(120, 53, 15, 0.45);
  --color-accent-stroke: #FBBF24;
  --color-alert-fill: rgba(136, 19, 55, 0.50);
  --color-alert-stroke: #FB7185;
  --color-neutral-fill: rgba(30, 41, 59, 0.65);
  --color-neutral-stroke: #94A3B8;
}
```

---

## 三、SVG 从底到顶的 7 层绘制顺序（彻底杜绝箭头穿字）

SVG 按声明顺序从后往前叠涂，**必须严格按以下顺序落笔**：

1. **画布底色与极淡点阵/网格**：铺满 `100% × 100%`；
2. **分组虚线边界框（Region）**：框住逻辑子系统，内边距至少留 `24px`；
3. **连线与箭头（Lines / Paths）**：直线或正交折线（`stroke-width="1.8"`），带标准 `marker-end="url(#arrow)"`；
4. **不透明遮罩层（Opaque Mask Rects · 关键）**：在每个组件框完全相同的 `(x, y, width, height)` 先垫一层 `fill="var(--mask)"`，挡住底下穿过的线条；**连线上的文字标签底下也必须垫一块 `fill="var(--mask)"` 小圆角块**；
5. **组件视觉框**：半透明填充 `fill="var(--color-primary-fill)"` + 实色描边 `stroke="var(--color-primary-stroke)"`（`rx="8"`，`stroke-width="1.6"`）；
6. **组件主副标题文字**：主名 `14px–15px` 加粗居中，副说明 `11.5px–12px` 次级灰居中；
7. **顶部标题栏与底部图例**：标题居左上（离顶与左各 `28px`），图例放在最低图元下方至少 `24px` 处。

### 标准 SVG 骨架模板

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 340">
  <style>
    :root {
      --bg: #FAF9F6; --bg-grid: #ECEAE4; --mask: #FAF9F6;
      --text: #18181B; --text-muted: #52525B; --arrow: #64748B;
      --color-primary-fill: rgba(15, 76, 129, 0.10); --color-primary-stroke: #0F4C81;
      --color-secondary-fill: rgba(5, 150, 105, 0.10); --color-secondary-stroke: #059669;
      --color-accent-fill: rgba(180, 83, 9, 0.10); --color-accent-stroke: #B45309;
    }
    text {
      font-family: "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "JetBrains Mono", sans-serif;
    }
  </style>
  <defs>
    <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="var(--bg-grid)" stroke-width="0.6"/>
    </pattern>
    <marker id="arrow" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">
      <polygon points="0 0, 10 3.5, 0 7" fill="var(--arrow)"/>
    </marker>
  </defs>

  <!-- 1. 背景 -->
  <rect width="100%" height="100%" fill="var(--bg)"/>
  <rect width="100%" height="100%" fill="url(#grid)"/>

  <!-- 7. 顶栏结论式标题 -->
  <text x="32" y="42" fill="var(--text)" font-size="18" font-weight="700">KV Cache 分页管理：把显存碎片率从 60% 压到 4% 以内</text>
  <text x="32" y="64" fill="var(--text-muted)" font-size="12">逻辑连续块通过 Block Table 映射到非连续物理显存页，按需分配零预留</text>

  <!-- 3. 连线（先画线，后盖遮罩与框） -->
  <line x1="252" y1="185" x2="332" y2="185" stroke="var(--arrow)" stroke-width="1.8" marker-end="url(#arrow)"/>

  <!-- 4 & 5 & 6. 组件节点（遮罩层 + 视觉层 + 文本层） -->
  <rect x="52" y="145" width="200" height="80" rx="8" fill="var(--mask)"/>
  <rect x="52" y="145" width="200" height="80" rx="8" fill="var(--color-primary-fill)" stroke="var(--color-primary-stroke)" stroke-width="1.6"/>
  <text x="152" y="179" fill="var(--text)" font-size="15" font-weight="600" text-anchor="middle">Logical KV Blocks</text>
  <text x="152" y="203" fill="var(--text-muted)" font-size="12" text-anchor="middle">序列视角连续生长</text>
</svg>
```

---

## 四、间距硬约束（画前先算坐标）

- **标准节点框高**：单行标题 `56px`，主标题 + 副标题双行 `76px–84px`；
- **最小节点间距**：水平间隔 `≥ 64px`（带线上文字时 `≥ 96px`），垂直间隔 `≥ 48px`；
- **画布四周安全边距**：最外围图元离 `viewBox` 四边至少留 `32px`；
- **色彩克制**：同一张图使用的语义色不超过 **3 种**（主链路 `primary`、关键增益/新机制 `secondary`、瓶颈/代价点 `alert` 或 `accent`，其余外部依赖一律用 `neutral`）。

---

## 五、何时改用 HTML 技术对比卡

当你要表达的是**「两套方案三项核心指标/机制并排拆解」**且文字较多（每格 15–30 字）时，手算 SVG 换行容易溢出，此时直接给 `diagram_render` 传自包含的 `html` 片段：
- 固定外层容器 `width: 860px; padding: 36px; background: #FAF9F6;`，使用 CSS Grid 双栏或三栏对齐；
- 顶部写清对比结论，左栏浅灰呈现旧方案痛点，右栏主色描边呈现新机制解法；
- 严禁加阴影泛滥的营销徽章、严禁渐变彩虹字。
