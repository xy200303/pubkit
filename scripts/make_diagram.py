#!/usr/bin/env python3
"""画干净的信息图（非手绘），用于文章配图。

为什么不用 AI 生图：图里的中文标签经常写错或写成英文。程序画可以保证文字准确。

用法示例见文件末尾的 EXAMPLES。
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

INK = (38, 38, 38)
MUTED = (110, 110, 110)
LINE = (180, 185, 190)
BG = (255, 255, 255)
FILL = (244, 246, 248)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(BOLD_PATH if bold else FONT_PATH, size)


def canvas(w: int, h: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (w, h), BG)
    return img, ImageDraw.Draw(img)


def box(d: ImageDraw.ImageDraw, xy, title: str, sub: str = "", pad: int = 22, radius: int = 14) -> None:
    x0, y0, x1, y1 = xy
    d.rounded_rectangle(xy, radius=radius, fill=FILL, outline=LINE, width=2)
    tw = d.textlength(title, font=font(34, True))
    ty = y0 + pad + 6
    d.text(((x0 + x1 - tw) / 2, ty), title, font=font(34, True), fill=INK)
    if sub:
        sub_f, line_h = font(22), 34
        lines = []
        for raw in sub.split("\n"):
            cur = ""
            for ch in raw:
                if d.textlength(cur + ch, font=sub_f) > (x1 - x0 - 2 * pad):
                    lines.append(cur)
                    cur = ch
                else:
                    cur += ch
            lines.append(cur)
        sy = ty + 52
        for ln in lines:
            w = d.textlength(ln, font=sub_f)
            d.text(((x0 + x1 - w) / 2, sy), ln, font=sub_f, fill=MUTED)
            sy += line_h


def arrow_down(d: ImageDraw.ImageDraw, x: int, y0: int, y1: int, color=LINE) -> None:
    d.line([(x, y0), (x, y1 - 12)], fill=color, width=3)
    d.polygon([(x - 9, y1 - 14), (x + 9, y1 - 14), (x, y1)], fill=color)


def three_gates(path: str) -> None:
    img, d = canvas(1400, 640)
    titles = [("① 能复跑", "同一任务跑十次，结果分布一致"), ("② 能打分", "确定性检查 + 自动 Rubric"), ("③ 能复核", "留出集涨了才算真涨")]
    w, h, gap = 400, 200, 60
    x = (1400 - (3 * w + 2 * gap)) // 2
    y = (640 - h) // 2 - 20
    for i, (t, s) in enumerate(titles):
        cx = x + i * (w + gap)
        box(d, (cx, y, cx + w, y + h), t, s, pad=26)
        if i < 2:
            ax0, ax1 = cx + w + 8, cx + w + gap - 8
            ay = y + h // 2
            d.line([(ax0, ay), (ax1 - 12, ay)], fill=LINE, width=3)
            d.polygon([(ax1 - 14, ay - 9), (ax1 - 14, ay + 9), (ax1, ay)], fill=LINE)
    d.text((70, 70), "Agent 后训练的验收链", font=font(40, True), fill=INK)
    img.save(path)


def rubric_split(path: str) -> None:
    img, d = canvas(1400, 700)
    w, h = 560, 360
    y = 220
    box(d, (100, y, 100 + w, y + h), "确定性检查", "测试过没过 / 文件在不在 / 格式对不对\n能跑代码判定，最可靠", pad=30)
    box(d, (740, y, 740 + w, y + h), "自动 Rubric", "这版好在哪、差在哪、给几分\n灵活，但会漂", pad=30)
    d.text((70, 90), "评分为什么要拆成两层", font=font(40, True), fill=INK)
    d.text((70, 150), "前者兜底，后者补足", font=font(26), fill=MUTED)
    img.save(path)




def hop_break(path: str) -> None:
    """多跳断链示意：三份文档 + 一个问题 + 断点。"""
    img, d = canvas(1400, 780)
    d.text((70, 60), "为什么向量检索会在第三步断掉", font=font(40, True), fill=INK)

    docs = [
        ("文档 1", "A 公司全资收购了 B 公司"),
        ("文档 2", "张三被任命为 A 公司 CTO"),
        ("文档 3", "张三离职，加入盘古项目"),
    ]
    w, h, gap, y = 380, 130, 60, 170
    x = (1400 - (3 * w + 2 * gap)) // 2
    for i, (t, s) in enumerate(docs):
        cx = x + i * (w + gap)
        box(d, (cx, y, cx + w, y + h), t, s, pad=24)
        if i < 2:
            d.line([(cx + w + 6, y + h // 2), (cx + w + gap - 8, y + h // 2)], fill=LINE, width=3)

    qy = 400
    d.rounded_rectangle((x, qy, x + 3 * w + 2 * gap, qy + 110), radius=14, fill=(250, 245, 240), outline=(200, 150, 130), width=2)
    d.text((x + 30, qy + 26), "问题：收购了 B 公司的企业，其 CTO 后来加入了哪个项目？", font=font(26, True), fill=(120, 70, 50))
    d.text((x + 30, qy + 70), "「收购」「B 公司」「CTO」在文档 3 里一个都没出现", font=font(22), fill=MUTED)

    d.line([(700, qy - 8), (700, y + h + 8)], fill=(200, 120, 100), width=3)
    d.text((720, qy - 60), "线索在这里断", font=font(24, True), fill=(180, 90, 70))
    img.save(path)


def routes_matrix(path: str) -> None:
    """四条路线的成本/适用对照。"""
    img, d = canvas(1400, 760)
    d.text((70, 56), "四条路线的取舍", font=font(40, True), fill=INK)
    d.text((70, 118), "入库越贵，多跳越强；但查询和更新也越重", font=font(24), fill=MUTED)

    rows = [
        ("混合检索", "几乎为零", "低", "单文档问答"),
        ("图谱（GraphRAG）", "很贵", "中", "全局总结、多跳"),
        ("轻量图谱（LightRAG）", "中等", "中", "多跳但预算有限"),
        ("记忆结构（HippoRAG 类）", "中等", "低", "持续学习式问答"),
    ]
    x0, y0, col = 70, 200, [370, 300, 260, 380]
    head = ["路线", "入库成本", "查询成本", "适用场景"]
    cx = x0
    for i, h in enumerate(head):
        d.text((cx, y0), h, font=font(26, True), fill=INK)
        cx += col[i]
    d.line([(x0, y0 + 44), (x0 + sum(col) - 20, y0 + 44)], fill=LINE, width=2)
    ry = y0 + 66
    for r in rows:
        cx = x0
        for i, cell in enumerate(r):
            d.text((cx, ry), cell, font=font(24, i == 0), fill=INK if i == 0 else MUTED)
            cx += col[i]
        ry += 78
    img.save(path)




def stanford_trend(path: str) -> None:
    """22–25 岁在 AI 高暴露岗位上的相对就业率缺口（带注释与来源）。"""
    img, d = canvas(1400, 760)
    d.rectangle((0, 0, 12, 760), fill=(32, 96, 160))
    d.text((70, 54), "AI 高暴露岗位上，22–25 岁先承压", font=font(38, True), fill=INK)
    d.text((70, 112), "同岗位的资深员工基本平稳，降幅主要来自初级岗位缩招", font=font(23), fill=MUTED)

    base_y, x0 = 540, 200
    bars = [("2025.08", -13, (96, 132, 190)), ("2026.06", -19, (176, 80, 68))]
    w = 200
    for i, (label, v, color) in enumerate(bars):
        cx = x0 + i * 460
        h = abs(v) * 15
        d.rectangle((cx, base_y - h, cx + w, base_y), fill=color)
        d.text((cx + 12, base_y - h - 58), f"{v}%", font=font(40, True), fill=color)
        d.text((cx + 34, base_y + 18), label, font=font(25), fill=MUTED)

    # 基线与刻度
    d.line([(x0 - 60, base_y), (x0 + 800, base_y)], fill=(170, 176, 184), width=2)
    for tick in (0, -10, -20):
        ty = base_y + tick * 15
        d.line([(x0 - 70, ty), (x0 - 60, ty)], fill=(170, 176, 184), width=2)
        d.text((x0 - 130, ty - 14), f"{tick}%", font=font(20), fill=MUTED)

    # 注释
    ax, ay = x0 + 460 + 100, base_y - 19 * 15
    d.line([(ax + 120, ay - 30), (ax + 20, ay - 6)], fill=(176, 80, 68), width=2)
    d.text((ax + 130, ay - 62), "缺口扩大 6 个百分点", font=font(22, True), fill=(176, 80, 68))
    d.text((ax + 130, ay - 30), "同期资深员工基本持平", font=font(20), fill=MUTED)

    d.text((70, 700), "数据：Stanford Digital Economy Lab《Canaries in the Coal Mine》", font=font(20), fill=(150, 156, 164))
    img.save(path)


def experiments_panel(path: str) -> None:
    """两个实验的对照结论（双卡片 + 注释）。"""
    img, d = canvas(1400, 700)
    d.rectangle((0, 0, 12, 700), fill=(32, 96, 160))
    d.text((70, 46), "两组实验：AI 帮你的地方，和骗你的地方", font=font(36, True), fill=INK)
    d.text((70, 102), "前者是能力增益，后者是信任代价", font=font(22), fill=MUTED)

    w, h, y = 580, 320, 160
    x1, x2 = 70, 750

    d.rounded_rectangle((x1, y, x1 + w, y + h), radius=16, fill=(240, 247, 242), outline=(150, 195, 165), width=2)
    d.text((x1 + 30, y + 24), "HBS / 沃顿 / MIT / BCG", font=font(22, True), fill=(40, 90, 60))
    d.text((x1 + 30, y + 62), "758 名咨询顾问", font=font(30, True), fill=INK)
    d.text((x1 + 30, y + 122), "+40%", font=font(56, True), fill=(40, 120, 70))
    d.text((x1 + 230, y + 146), "AI 擅长任务内的产出质量", font=font(22), fill=MUTED)
    d.line([(x1 + 30, y + 206), (x1 + w - 30, y + 206)], fill=(200, 220, 206), width=2)
    d.text((x1 + 30, y + 224), "−19 个百分点", font=font(36, True), fill=(170, 70, 58))
    d.text((x1 + 30, y + 274), "跨出能力边界后，用 AI 的正确率反而更低", font=font(20), fill=MUTED)

    d.rounded_rectangle((x2, y, x2 + w, y + h), radius=16, fill=(252, 245, 242), outline=(226, 190, 180), width=2)
    d.text((x2 + 30, y + 24), "微软研究院 / CMU · CHI 2025", font=font(22, True), fill=(130, 80, 60))
    d.text((x2 + 30, y + 62), "319 位知识工作者 · 936 个案例", font=font(28, True), fill=INK)
    d.text((x2 + 30, y + 128), "对 AI 越信任", font=font(26), fill=MUTED)
    d.text((x2 + 30, y + 168), "↑", font=font(30, True), fill=(170, 70, 58))
    d.text((x2 + 30, y + 210), "批判性思考投入越少", font=font(30, True), fill=(170, 70, 58))
    d.text((x2 + 30, y + 274), "信任与核验是此消彼长的关系", font=font(20), fill=MUTED)

    d.text((70, 640), "来源：SSRN 4573321 ｜ DOI 10.1145/3706598.3713778", font=font(20), fill=(150, 156, 164))
    img.save(path)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("images")
    out.mkdir(parents=True, exist_ok=True)
    three_gates(str(out / "checks.png"))
    rubric_split(str(out / "rubric.png"))
    hop_break(str(out / "hop.png"))
    routes_matrix(str(out / "routes.png"))
    stanford_trend(str(out / "stanford.png"))
    experiments_panel(str(out / "experiments.png"))
    print("ok")
