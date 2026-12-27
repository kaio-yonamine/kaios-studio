# 地面の画像（ground_a）から、芝の生えている所だけを白くした小さな画像を作る（石畳・砂利・建物の下を除く）
#   python grass_mask.py ground_a.webp out.png
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from garden_path import WIDTH, dist

im = Image.open(sys.argv[1]).convert('RGBA').resize((512, 512), Image.BOX)
soft = np.asarray(im.filter(ImageFilter.GaussianBlur(2.5))).astype(float)
r, g, al = soft[..., 0], soft[..., 1], soft[..., 3]
lum = np.asarray(im.convert('L')).astype(float)
# 花壇の落ち葉は橙が強い。夕方寄りの日差しでは芝も橙に見えるので、花壇のある範囲だけで見分ける。
# 建物の下と石畳の小道は、色では見分けられないので場所で除く
off = (r > g * 1.225) | (lum < 9)
bed = np.zeros_like(off)
bed[178:328, 156:450] = True
off &= bed
off[193:292, 201:313] = True
# 階段前の広場と小道（形は garden_path.py）。画像は x -13〜13、y 11（上）〜-13（下）
S2, CX = -3.68, 0.05
px_x = lambda x: int(round((x + 13.0) * 512 / 26))
px_y = lambda y: int(round((11.0 - y) * 512 / 24))
off[px_y(S2 + 0.1) : px_y(S2 - 1.5), px_x(-1.42) : px_x(2.42)] = True
for row in range(px_y(S2 - 1.3), 512):
    y = 11.0 - (row + 0.5) * 24 / 512
    for c in range(512):
        if off[row, c]:
            continue
        x = -13.0 + (c + 0.5) * 26 / 512
        if -8.6 < x < 1.8 and dist(x, y) < WIDTH / 2 + 0.07:
            off[row, c] = True
off = Image.fromarray(np.uint8(off * 255)).filter(ImageFilter.MedianFilter(7)).filter(ImageFilter.MaxFilter(3))
m = np.where(np.asarray(off) > 0, 0, 255) * (al > 60)
# 外の芝とつながっていない白い穴（階段や花壇の下）には生やさない
fill = Image.fromarray(np.uint8(m)).copy()
ImageDraw.floodfill(fill, (40, 40), 128)
m = np.where(np.asarray(fill) == 128, 255, 0)
Image.fromarray(np.uint8(m)).resize((256, 256), Image.BOX).save(sys.argv[2], optimize=True)
