# 杂志级封面艺术指导规范（`cover-art-direction`）

> 融合 `canvas-design` 的极简空间工艺观与跨平台封面几何约束，彻底告别一眼廉价的「AI 公众号配图」。

---

## 一、封面美学总纲：少即高级

一张高级的技术文章封面，应当像《MIT Technology Review》《The Economist》专栏插画、Stripe Press 书封或建筑摄影特写——**靠空间张力、克制色域与准确隐喻抓人，而不是靠塞满元素喊口号**。

1. **40%–60% 呼吸留白**：画面至少留出一半安静区域（深邃暗部、纯净纸感米白、雾面单色景深或几何静默面），绝不铺满碎屑。
2. **单一具象视觉母题**：整张图只讲**一个**能被眼睛瞬间记住的物理/几何意象，不拼贴三四个概念。
3. **跨端中央 60% 安全区**：
   - 源图比例统一用 **`21:9`**（适配公众号大图顶栏）；
   - 同步知乎与 CSDN 时会自动居中裁为 **`16:9`**，公众号信息流卡片还会取中央 **`1:1`** 缩略；
   - 因此**主体焦点与任何文字必须稳稳落在画面水平中央 60% 区域内**，左右各 20% 只放延展背景、光影渐变或次要纹理，裁掉也不伤筋骨。

---

## 二、四大选题域的视觉母题词库（拒绝套话意象）

动笔写 `articles/<slug>/prompts/cover.md` 时，先从正文最核心的矛盾里挑一个具象物象，再选下表对应的材质与光影语言：

### 1. 开源项目与底层工程（算子、推理引擎、编译器、基础设施）
- **视觉母题**：精密光学棱镜分光、黄铜与黑曜石咬合齿轮截面、包豪斯几何切面导轨、整齐排列的石英晶圆微距、包覆拉丝铝壳的极简模块阵列。
- **材质与光影**：冷峻工作室侧逆光（Studio rim lighting）、亚光阳极氧化铝、高折射玻璃切面、瑞士网格秩序（Swiss International Typographic Style）。
- **推荐色域**：深岩板蓝 `#0F172A` + 冰青点睛 `#38BDF8` + 暖钨丝微光 `#F59E0B`；或暖灰亚麻底 `#F4F1EA` + 普鲁士蓝 `#0F4C81` + 朱砂一点 `#C83E2B`。

### 2. 前沿论文解读（架构创新、训练范式、评测发现）
- **视觉母题**：暗室里一束白光穿过狭缝投射出清晰光谱、层叠半透明硫酸纸上的几何拓扑折痕、极简等高线地形雕塑、天平两端悬停的一粒高密度金属球与大块泡沫。
- **材质与光影**：博物馆展柜聚光（Museum spotlight）、特种棉纸肌理、克制双色调版画质感（Editorial screenprint / Josef Albers chromatic study）。
- **推荐色域**：象牙米白 `#FAF8F5` + 墨黑 `#18181B` + 祖母绿 `#059669`（或深琥珀 `#B45309`）。

### 3. 企业 AI 化落地与工程账单（ROI、成本、架构取舍、治理）
- **视觉母题**：粗野主义清水混凝土拱门下的一道精准激光水平线、工业仪表盘指针定格在临界刻度、干净桌面上一枚切开的精密机械剖面。
- **材质与光影**：建筑摄影自然侧光（Architectural daylight, sharp cast shadows）、清水混凝土、拉丝不锈钢、胡桃木与哑光陶土。
- **推荐色域**：暖石色 `#E7E5E4` + 炭黑 `#1C1917` + 铁锈橙 `#C2410C`。

### 4. AI 与人性、组织管理、个体成长
- **视觉母题**：日式摄影集式的寂静长廊与一扇透光的窗、水面落下一滴墨刚刚晕开的第一圈涟漪、雾中孤立而笃定的灯塔几何剪影、手写钢笔尖与空白信纸的微距静物。
- **材质与光影**：柔和胶片颗粒（35mm medium format photography, subtle grain）、纸张纤维、晨雾漫射光、大面积负空间（Analog meditation）。
- **推荐色域**：雾灰青 `#CBD5E1` + 深松绿 `#134E4A` + 暖米白 `#F8FAFC`。

---

## 三、封面文字铁律（宁缺毋烂）

1. **默认推荐「无字纯视觉封面（`no-title`）」或「`≤ 5` 字极简主词」**：公众号与知乎/CSDN 标题本身就紧挨在封面图正下方或正上方，封面上再印一长串标题纯属画蛇添足。
2. 若确需印字点睛，只印 **2–5 个汉字或 1–2 个英文关键词**（如 `KV 碎片`、`真伪 Agent`、`算力税`），明确指定粗黑无衬线或现代衬线大字融入构图中央偏左安全区，绝不印副标题、绝不印小字段落。
3. **绝对禁止后天打补丁**：生图后若发现笔画粘连或错别字，直接把提示词改成 `No text, no letters, no typography, pure visual composition` 重出一张干净视觉大片，严禁用代码叠文本框。

---

## 四、永久拉黑的廉价 AI 视觉元素（写入提示词负向约束）

任何封面提示词末尾都应主动规避以下俗套：
- ❌ 发光的透明人脑 / 蓝色神经网络连线球
- ❌ 机械手指触碰人类手指（伪米开朗基罗套路）
- ❌ 紫色+青色赛博朋克霓虹街道或黑客帝国绿代码雨
- ❌ 站在山顶或摩天楼前看全息屏幕的背影小人
- ❌ 扁平互联网插画小人搬砖、握手、举放大镜
- ❌ 画面角落乱飘的假英文字符、乱码仪表盘与水印

---

## 五、提示词文件标准模板（`articles/<slug>/prompts/cover.md`）

```markdown
Editorial magazine cover art, 21:9 ultrawide aspect ratio, centered 60% composition safe zone.
Subject: [单一具象视觉母题，例如：A single precision-cut optical glass prism resting on matte dark slate, splitting a thin warm beam into three crisp parallel rays, symbolizing one source compiled cleanly into three channels].
Aesthetic & Material: Minimalist architectural still-life photography, tactile matte stone and high-index optical glass, sharp directional studio lighting with long calm shadows, 55% generous negative space on both left and right edges.
Color Palette: Deep slate (#0F172A), warm tungsten ivory (#FAF8F5), subtle Prussian blue (#0F4C81) and amber (#D97706) refraction accents.
Text: No text, no letters, no watermarks, no UI overlays.
Avoid: glowing brains, neon cyberpunk grids, holograms, robot hands, cartoon characters, cluttered background.
```
