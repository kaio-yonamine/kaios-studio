# 地面の画像（ground_a）から、芝の生えている所だけを白くした小さな画像を作る（石畳・砂利・建物の下を除く）
#   python grass_mask.py ground_a.webp out.png
import sys
import numpy as np
from PIL import Image, ImageFilter

im = Image.open(sys.argv[1]).convert('RGBA').resize((512, 512), Image.BOX)
soft = np.asarray(im.filter(ImageFilter.GaussianBlur(2.5))).astype(float)
r, g, al = soft[..., 0], soft[..., 1], soft[..., 3]
lum = np.asarray(im.convert('L')).astype(float)
# 砂利は橙が強く、石畳と建物の下は真っ黒。石畳の小道は砂利の色が芝に近いので、場所で除く
off = (r > g * 1.225) | (lum < 9)
off[306:438, 238:290] = True
off = Image.fromarray(np.uint8(off * 255)).filter(ImageFilter.MedianFilter(7)).filter(ImageFilter.MaxFilter(3))
m = np.where(np.asarray(off) > 0, 0, 255) * (al > 60)
Image.fromarray(np.uint8(m)).resize((256, 256), Image.BOX).save(sys.argv[2], optimize=True)
