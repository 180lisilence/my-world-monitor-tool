"""
生成 Android launcher 图标（ic_launcher.png）到各 mipmap 密度目录。

设计：紫→粉渐变背景（呼应面板配色），中央白色圆角卡片，
卡片内一条监控折线 + 三个状态点。无外部素材依赖，仅用 Pillow。

运行：
    pip install pillow
    python tools/gen_icons.py
"""
import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "MCServerPanel", "app", "src", "main", "res")

# 密度 -> 图标边长（dp=48 基准）
DENSITIES = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}

# 渐变三色（对角）
C1 = (90, 103, 216)    # #5a67d8
C2 = (107, 70, 193)    # #6b46c1
C3 = (213, 63, 140)    # #d53f8c


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def gradient(size):
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size)
            if t < 0.5:
                col = lerp(C1, C2, t * 2)
            else:
                col = lerp(C2, C3, (t - 0.5) * 2)
            px[x, y] = col
    return img


def render(size):
    img = gradient(size)
    d = ImageDraw.Draw(img)
    # 中央白色圆角卡片
    pad = int(size * 0.19)
    card = [pad, pad, size - pad, size - pad]
    radius = int(size * 0.16)
    d.rounded_rectangle(card, radius=radius, fill=(255, 255, 255))

    # 监控折线（低→高→回落→再升）
    plot_l = int(size * 0.28)
    plot_r = int(size * 0.72)
    plot_t = int(size * 0.38)
    plot_b = int(size * 0.62)
    pts = [
        (plot_l, plot_b),
        (plot_l + (plot_r - plot_l) * 0.28, plot_t + (plot_b - plot_t) * 0.55),
        (plot_l + (plot_r - plot_l) * 0.55, plot_t),
        (plot_l + (plot_r - plot_l) * 0.8, plot_t + (plot_b - plot_t) * 0.6),
        (plot_r, plot_t + (plot_b - plot_t) * 0.25),
    ]
    d.line(pts, fill=(107, 70, 193), width=max(2, size // 32), joint="curve")

    # 三个状态点（绿/黄/绿）
    r = max(2, size // 26)
    for (px, py), col in zip([pts[0], pts[2], pts[4]],
                             [(34, 197, 94), (234, 179, 8), (34, 197, 94)]):
        d.ellipse([px - r, py - r, px + r, py + r], fill=col)
    return img


def main():
    for dpi, px in DENSITIES.items():
        out_dir = os.path.join(RES, "mipmap-" + dpi)
        os.makedirs(out_dir, exist_ok=True)
        render(px).save(os.path.join(out_dir, "ic_launcher.png"), "PNG")
        print("mipmap-%s/ic_launcher.png  %dx%d" % (dpi, px, px))


if __name__ == "__main__":
    main()
