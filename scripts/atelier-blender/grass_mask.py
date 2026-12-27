# 地面の画像（ground_a）から、芝の生えている所だけを白くした小さな画像を作る（石畳・砂利・建物の下を除く）
#   python grass_mask.py ground_a.webp out.png
import sys
import numpy as np
from PIL import Image, ImageFilter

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
# 階段前の広場と小道（cottage.py の path_mid と同じ S 字）。画像は x -13〜13、y 11（上）〜-13（下）
S2, CX = -3.68, 0.05
px_x = lambda x: int(round((x + 13.0) * 512 / 26))
px_y = lambda y: int(round((11.0 - y) * 512 / 24))
off[px_y(S2 + 0.1) : px_y(S2 - 1.5), px_x(-1.42) : px_x(2.42)] = True
for row in range(px_y(S2 - 1.4), px_y(-9.4)):
    y = 11.0 - (row + 0.5) * 24 / 512
    t = max(0.0, (S2 - 1.54 - y) / 4.5)
    mid = CX + 0.25 + np.sin(t * 2.3) * 0.34 * min(1.0, t * 3)
    off[row, px_x(mid - 0.72) : px_x(mid + 0.72)] = True
off = Image.fromarray(np.uint8(off * 255)).filter(ImageFilter.MedianFilter(7)).filter(ImageFilter.MaxFilter(3))
m = np.where(np.asarray(off) > 0, 0, 255) * (al > 60)
Image.fromarray(np.uint8(m)).resize((256, 256), Image.BOX).save(sys.argv[2], optimize=True)
