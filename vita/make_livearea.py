# The bubble's pictures: a plain drawn flame, nothing from the game.
import math, pathlib, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
out = pathlib.Path(__file__).resolve().parent / "sce_sys"
def flame(d, cx, cy, r, col):
    pts = []
    for i in range(121):
        a = math.pi * 2 * i / 120; up = max(0, -math.sin(a))
        pts.append((cx + math.cos(a) * r * (1 - .75 * up ** 2), cy + math.sin(a) * r * (1 + 1.1 * up ** 3)))
    d.polygon(pts, fill=col)
def art(w, h, r, text, size):
    s = 3; im = Image.new("RGB", (w * s, h * s), (18, 14, 22)); g = im.copy(); cx, cy = w * s // 2, int(h * s * (.5 if text else .62))
    flame(ImageDraw.Draw(g), cx, cy, r * s * 1.25, (150, 60, 16)); im = g.filter(ImageFilter.GaussianBlur(r * s * .35)); d = ImageDraw.Draw(im)
    for k, c in ((1, (226, 92, 22)), (.7, (250, 160, 40)), (.4, (255, 232, 150))): flame(d, cx, cy + r * s * (1 - k) * .9, r * s * k, c)
    if text:
        f = ImageFont.load_default(size * s); d.text((cx, h * s * .84), text, font=f, fill=(240, 226, 200), anchor="mm")
    return im.resize((w, h), Image.LANCZOS).quantize(255)
(out / "livearea/contents").mkdir(parents=True, exist_ok=True)
art(128, 128, 34, "", 0).save(out / "icon0.png")
art(840, 500, 90, "Torchlight", 56).save(out / "livearea/contents/bg.png")
art(280, 158, 30, "Start", 20).save(out / "livearea/contents/startup.png")
(out / "livearea/contents/template.xml").write_text('''<?xml version="1.0" encoding="utf-8"?>
<livearea style="a1" format-ver="01.00" content-rev="1">
  <livearea-background><image>bg.png</image></livearea-background>
  <gate><startup-image>startup.png</startup-image></gate>
</livearea>
''')
