# 漆喰・紙・木目・芝に使う、継ぎ目のない質感の画像を作る（RG=凹凸の傾き、B=色むら）
#   python surface_tile.py out.webp
import sys
import numpy as np
from PIL import Image

N = 512
rng = np.random.default_rng(7)
f = np.fft.fftfreq(N) * N
fx, fy = np.meshgrid(f, f)
r = np.hypot(fx, fy)
r[0, 0] = 1


def noise(lo, hi, slope):
    """lo〜hi（1 枚あたりの波の数）だけを含む、継ぎ目のないノイズ（平均 0・標準偏差 1）"""
    band = np.exp(-(lo / r) ** 4) * np.exp(-(r / hi) ** 4) * r ** -slope
    a = np.fft.ifft2(np.fft.fft2(rng.standard_normal((N, N))) * band).real
    return (a - a.mean()) / a.std()


# こてで撫でた跡: ゆるい面の高低差を、場所ごとに段をつけてならす
big = noise(1, 7, 1.2)
trowel = np.tanh(noise(3, 22, 1.4) * 1.6)
fine = noise(30, 170, 0.6)
pits = np.clip(noise(20, 90, 0.4) - 2.0, 0, None)
height = big * 1.6 + trowel * 0.9 + fine * 0.10 - pits * 0.55
dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) / 2
dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) / 2
s = np.percentile(np.abs(np.concatenate([dx, dy])), 99.5)
mott = noise(2, 120, 1.1)
rgb = np.stack([dx / s, dy / s, mott / 3.0], -1)
Image.fromarray(np.uint8(np.clip(rgb * 0.5 + 0.5, 0, 1) * 255)).save(sys.argv[1], quality=86, method=6)
