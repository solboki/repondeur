#!/usr/bin/env python3
"""Cut the drop out of the drawing (white background) and write the app icons.

Usage: python3 tools/make-icons.py icons/source.jpg icons
"""
import sys
from PIL import Image
src, outdir = sys.argv[1], sys.argv[2]
im = Image.open(src).convert("RGB")
W, H = im.size
corners = [im.getpixel((x, y)) for x in (5, W - 6) for y in (5, H - 6)]
bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))
def alpha(p):
    d = ((p[0]-bg[0])**2 + (p[1]-bg[1])**2 + (p[2]-bg[2])**2) ** 0.5
    return min(1.0, max(0.0, (d - 10) / 25))
px = list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
out = []
xs, ys = [], []
for i, p in enumerate(px):
    a = alpha(p)
    if a <= 0:
        out.append((0, 0, 0, 0)); continue
    # remove the white fringe: un-blend the background
    c = tuple(int(min(255, max(0, (p[k] - (1 - a) * bg[k]) / a))) for k in range(3))
    out.append(c + (int(a * 255),))
    if a > 0.05:
        xs.append(i % W); ys.append(i // W)
rgba = Image.new("RGBA", (W, H)); rgba.putdata(out)
x0, x1, y0, y1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
side = max(x1 - x0, y1 - y0)
canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
canvas.paste(rgba.crop((x0, y0, x1, y1)), ((side - (x1 - x0)) // 2, (side - (y1 - y0)) // 2))
print("bg", bg, "bbox", x0, y0, x1, y1)
canvas.resize((1024, 1024), Image.LANCZOS).save(outdir + "/1024.png", optimize=True)
for s in (86, 108, 128, 172, 256):
    canvas.resize((s, s), Image.LANCZOS).save("%s/%d.png" % (outdir, s), optimize=True)
