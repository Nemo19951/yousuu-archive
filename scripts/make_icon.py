# -*- coding: utf-8 -*-
"""由 favicon 的视觉语言生成 Windows 应用图标（16/24/32/48/64/128/256）。"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets"
OUT.mkdir(parents=True, exist_ok=True)

S = 1024  # 4x supersample of 256, drawn at 1024 and downsampled per size
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# 暖色底晕 + 墨绿圆角方印
d.rounded_rectangle((40, 40, S - 40, S - 40), radius=252, fill="#173a30")
d.rounded_rectangle((60, 60, S - 60, S - 60), radius=236, fill="#1b3a2f")
d.rounded_rectangle((86, 86, S - 86, S - 86), radius=214, outline="#2c5947", width=10)

# 书本：左页 / 右页（轻微弧线感，用多边形表达翻页）
cx = S // 2
left = [(200, 310), (318, 280), (cx, 322), (cx, 760), (318, 720), (200, 742)]
right = [(S - 200, 310), (S - 318, 280), (cx, 322), (cx, 760), (S - 318, 720), (S - 200, 742)]
# 书页阴影
d.polygon([(x + 14, y + 20) for x, y in left], fill="#091a14")
d.polygon([(x - 14, y + 20) for x, y in right], fill="#091a14")
d.polygon(left, fill="#f5ebd6")
d.polygon(right, fill="#efe2c8")
# 书页顶部翻卷
d.polygon([(200, 310), (318, 280), (cx, 322), (cx, 350), (318, 308), (200, 338)], fill="#fff7e8")
d.polygon([(S - 200, 310), (S - 318, 280), (cx, 322), (cx, 350), (S - 318, 308), (S - 200, 338)], fill="#fbf0da")
# 中缝
d.line((cx, 322, cx, 760), fill="#c9a36a", width=17)
d.line((cx - 9, 342, cx - 9, 738), fill="#b78f58", width=4)
d.line((cx + 9, 342, cx + 9, 738), fill="#d9b77d", width=4)

# 书页上的字迹线
for i in range(4):
    y = 432 + i * 88
    x0 = 268
    x1 = 424 - (60 if i == 3 else 0)
    d.line((x0, y + 14, x1, y - 8), fill="#8d7554", width=16)
    d.ellipse((x0 - 8, y + 6, x0 + 8, y + 22), fill="#8d7554")
    x0r = S - 268
    x1r = S - 424 + (60 if i == 3 else 0)
    d.line((x0r, y + 14, x1r, y - 8), fill="#8d7554", width=16)
    d.ellipse((x0r - 8, y + 6, x0r + 8, y + 22), fill="#8d7554")

# 橙红圆章 + 对勾
cx2, cy2, r = 744, 738, 116
d.ellipse((cx2 - r - 16, cy2 - r - 10, cx2 + r + 16, cy2 + r + 30), fill="#0c2119")
d.ellipse((cx2 - r, cy2 - r, cx2 + r, cy2 + r), fill="#c56b3e")
d.ellipse((cx2 - r + 18, cy2 - r + 18, cx2 + r - 18, cy2 + r - 18), outline="#d88a5c", width=6)
d.line([(cx2 - 54, cy2 + 4), (cx2 - 12, cy2 + 46), (cx2 + 62, cy2 - 42)], fill="#fff4df", width=27, joint="curve")
for p in [(cx2 - 54, cy2 + 4), (cx2 - 12, cy2 + 46), (cx2 + 62, cy2 - 42)]:
    d.ellipse((p[0] - 13, p[1] - 13, p[0] + 13, p[1] + 13), fill="#fff4df")

sizes = [256, 128, 64, 48, 32, 24, 16]
frames = [img.resize((n, n), Image.Resampling.LANCZOS) for n in sizes]
frames[0].save(OUT / "app.ico", format="ICO", sizes=[(n, n) for n in sizes], append_images=frames[1:])
# 也保存一张独立的 256 PNG 供 README 使用
frames[0].save(OUT / "app-icon.png")
print("icon written:", OUT / "app.ico")
