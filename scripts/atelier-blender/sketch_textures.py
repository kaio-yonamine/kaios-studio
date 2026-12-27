"""壁に掛ける小さな素描 2 点を描く（架空の静物と植物。実在の作品の写しではない）
  python3 sketch_textures.py [出力先]   （PIL と numpy。既定: $WORK/frames）
"""
import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get('WORK', '/tmp/blend'), 'frames')
os.makedirs(OUT, exist_ok=True)
W, H, SS = 960, 1200, 2


class Pencil:
    """鉛筆の線を重ねる。濃さは 0〜1 の面に足していき、最後に紙の目で粗くする"""

    def __init__(self, seed):
        self.r = random.Random(seed)
        self.a = np.zeros((H * SS, W * SS), np.float32)

    def stroke(self, pts, w=2.0, d=0.5, jit=1.5, taper=True):
        n = len(pts)
        im = Image.new('L', (W * SS, H * SS), 0)
        dr = ImageDraw.Draw(im)
        ph = [self.r.uniform(0, 6.28) for _ in range(4)]
        q = []
        for i, (x, y) in enumerate(pts):
            t = i / max(1, n - 1)
            j = jit * (math.sin(t * 5 + ph[0]) + 0.5 * math.sin(t * 13 + ph[1]))
            k = jit * (math.sin(t * 4 + ph[2]) + 0.5 * math.sin(t * 11 + ph[3]))
            q.append(((x + j) * SS, (y + k) * SS))
        for i in range(n - 1):
            t = i / max(1, n - 1)
            f = (0.35 + 0.65 * math.sin(math.pi * min(1, max(0, t))) ** 0.5) if taper else 1
            dr.line([q[i], q[i + 1]], fill=int(255 * d * f), width=max(1, int(w * SS * f)))
        a = np.asarray(im, np.float32) / 255
        self.a = 1 - (1 - self.a) * (1 - a)

    def outline(self, pts, w=2.2, d=0.55, times=2):
        for _ in range(times):
            self.stroke(pts, w * self.r.uniform(0.7, 1.1), d * self.r.uniform(0.7, 1.0), 2.0)

    def hatch(self, inside, box, ang, gap, d, w=1.4, tone=lambda x, y: 1.0):
        """inside(x, y) の所だけに斜線を引く"""
        x0, y0, x1, y1 = box
        cx, cy, R = (x0 + x1) / 2, (y0 + y1) / 2, math.hypot(x1 - x0, y1 - y0) / 2
        c, s = math.cos(ang), math.sin(ang)
        o = -R
        im = Image.new('L', (W * SS, H * SS), 0)
        dr = ImageDraw.Draw(im)
        while o < R:
            prev = None
            wob = self.r.uniform(-1.5, 1.5)
            for k in range(int(2 * R / 6) + 1):
                t = -R + k * 6
                x, y = cx + c * t - s * o, cy + s * t + c * o + wob
                if inside(x, y):
                    v = d * tone(x, y) * self.r.uniform(0.75, 1.0)
                    if prev and v > 0.02:
                        dr.line([prev, (x * SS, y * SS)], fill=int(255 * min(1, v)), width=int(w * SS))
                    prev = (x * SS, y * SS)
                else:
                    prev = None
            o += gap * self.r.uniform(0.75, 1.25)
        a = np.asarray(im.filter(ImageFilter.GaussianBlur(0.8)), np.float32) / 255
        self.a = 1 - (1 - self.a) * (1 - a)

    def save(self, name, ink, paper=(205, 189, 156), wash=None):
        # 部屋では幅 10cm ほどに小さく映り、朝日も当たる。紙は日焼けした色、線は太め、陰は擦筆でぼかした面にして、遠くからでも絵と分かるようにする
        self.a = np.asarray(Image.fromarray(np.uint8(np.clip(self.a, 0, 1) * 255)).filter(ImageFilter.MaxFilter(7)), np.float32) / 255
        rng = np.random.default_rng(3)
        a = np.asarray(Image.fromarray(np.uint8(np.clip(self.a, 0, 1) * 255)).resize((W, H), Image.LANCZOS), np.float32) / 255
        tooth = np.asarray(Image.fromarray(np.uint8(rng.uniform(0, 255, (H, W)))).filter(ImageFilter.GaussianBlur(0.9)), np.float32)
        tooth = (tooth - tooth.mean()) / tooth.std()
        a = 1 - (1 - a) ** 2.0  # 小さく映っても線が読める濃さ
        a = np.clip(a * (1 + 0.28 * tooth), 0, 1)[..., None]
        big = np.asarray(Image.fromarray(np.uint8(rng.uniform(0, 255, (10, 8)))).resize((W, H), Image.BICUBIC), np.float32) / 255 - 0.5
        yy, xx = np.mgrid[0:H, 0:W]
        edge = np.minimum(np.minimum(xx, W - xx), np.minimum(yy, H - yy))
        p = np.array(paper, np.float32) * (1 + 0.035 * big[..., None] + 0.008 * tooth[..., None] - 0.07 * np.exp(-edge / 60.0)[..., None])
        if wash is not None:
            m, col = wash
            m = np.asarray(m.resize((W, H)).filter(ImageFilter.GaussianBlur(2)), np.float32)[..., None] / 255
            p = p * (1 - m) + p * np.array(col, np.float32) * m
        smudge = np.asarray(Image.fromarray(np.uint8(a[..., 0] * 255)).filter(ImageFilter.GaussianBlur(9)), np.float32)[..., None] / 255
        p = p * (1 - 0.55 * smudge)
        out = p * (1 - a) + np.array(ink, np.float32) * a
        Image.fromarray(np.uint8(np.clip(out, 0, 255))).save(f'{OUT}/{name}.png')


def smooth(ctrl, n=24):
    out = []
    P = [ctrl[0]] + list(ctrl) + [ctrl[-1]]
    for i in range(1, len(P) - 2):
        a, b, c, e = P[i - 1:i + 3]
        for k in range(n):
            t = k / n
            out.append(tuple(0.5 * (2 * b[j] + (c[j] - a[j]) * t + (2 * a[j] - 5 * b[j] + 4 * c[j] - e[j]) * t * t + (3 * b[j] - a[j] - 3 * c[j] + e[j]) * t ** 3) for j in (0, 1)))
    out.append(ctrl[-1])
    return out


def still_life():
    p = Pencil(4)
    # 水差し: 左右対称の輪郭
    prof = [(62, 330), (70, 372), (58, 430), (92, 520), (150, 620), (160, 720), (128, 815), (92, 850)]
    cx = 420
    L, R = smooth([(cx - a, b) for a, b in prof]), smooth([(cx + a, b) for a, b in prof])

    def half(y):
        for (a0, b0), (a1, b1) in zip(prof, prof[1:]):
            if b0 <= y <= b1:
                t = (y - b0) / (b1 - b0)
                return a0 + (a1 - a0) * t
        return 0
    inj = lambda x, y: abs(x - cx) < half(y)
    p.hatch(inj, (240, 330, 600, 860), 1.15, 9, 0.50, tone=lambda x, y: max(0, min(1, (x - cx + 40) / max(1, half(y)))) ** 1.1)
    p.hatch(inj, (240, 330, 600, 860), 0.55, 10, 0.42, tone=lambda x, y: max(0, min(1, (x - cx - 25) / max(1, half(y)))) ** 1.3)
    p.hatch(inj, (240, 330, 600, 860), 1.35, 16, 0.14)
    p.outline(L)
    p.outline(R, 2.8, 0.7)
    p.outline([(cx + 63 * math.cos(t / 20 * math.tau), 330 + 15 * math.sin(t / 20 * math.tau)) for t in range(21)])
    p.outline(smooth([(cx - 58, 326), (cx - 92, 318), (cx - 66, 352)]))
    h1 = smooth([(cx + 66, 372), (cx + 150, 372), (cx + 192, 450), (cx + 150, 560), (cx + 122, 575)])
    h2 = smooth([(cx + 64, 396), (cx + 136, 398), (cx + 168, 455), (cx + 134, 540), (cx + 108, 552)])
    p.outline(h1, 2.6, 0.65)
    p.outline(h2, 1.8, 0.5)
    p.outline([(cx + 92 * math.cos(t / 20 * math.pi), 848 + 14 * math.sin(t / 20 * math.pi)) for t in range(21)], 2.6, 0.7)

    def pear(x, y, s, tilt):
        c, sn = math.cos(tilt), math.sin(tilt)
        loc = []
        for k in range(49):
            t = k / 48 * math.tau
            r = 78 + 10 * math.cos(2 * t) + 34 * max(0, math.cos(t)) ** 5
            loc.append((r * math.sin(t) * 0.92, -r * math.cos(t)))
        pts = [(x + s * (a * c - b * sn), y + s * (a * sn + b * c)) for a, b in loc]

        def ins(px, py):
            a, b = (px - x) / s, (py - y) / s
            a, b = a * c + b * sn, -a * sn + b * c
            t = math.atan2(a / 0.92, -b)
            return math.hypot(a / 0.92, b) < 78 + 10 * math.cos(2 * t) + 34 * max(0, math.cos(t)) ** 5
        bx = (x - 130 * s, y - 130 * s, x + 130 * s, y + 130 * s)
        tn = lambda px, py: max(0, min(1, ((px - x) * 0.8 + (py - y) * 0.55) / (70 * s) + 0.15))
        p.hatch(ins, bx, 0.9, 8, 0.50, tone=tn)
        p.hatch(ins, bx, 0.3, 9, 0.38, tone=lambda a, b: tn(a, b) ** 2)
        p.outline(pts, 2.4, 0.65)
        tx, ty = x + s * (112 * sn), y - s * 112 * c
        p.outline(smooth([(tx, ty), (tx + 6, ty - 26 * s), (tx + 20 * s, ty - 46 * s)]), 3.4, 0.75)
    pear(640, 800, 0.86, 0.22)
    pear(270, 846, 0.72, -1.15)
    # 台の線と落ちる影
    p.stroke([(70 + i * 41, 742 + 2 * math.sin(i)) for i in range(5)], 1.8, 0.4)
    p.stroke([(745 + i * 28, 744) for i in range(6)], 1.8, 0.4)

    def shade(x, y):
        return ((x - 690) / 210) ** 2 + ((y - 890) / 26) ** 2 < 1 or ((x - 420) / 230) ** 2 + ((y - 902) / 24) ** 2 < 1
    p.hatch(shade, (180, 860, 910, 935), 0.12, 7, 0.50)
    p.hatch(lambda x, y: 120 < x < 850 and 200 < y < 735 and not inj(x, y) and math.hypot(x - 640, y - 800) > 96, (560, 260, 850, 735), 1.0, 15, 0.13,
            tone=lambda x, y: max(0, min(1, (x - 520) / 90)) * max(0, min(1, (850 - x) / 120)))
    p.save('still_life', (62, 56, 52))


def botanical():
    p = Pencil(9)
    wash = Image.new('L', (W, H), 0)
    wd = ImageDraw.Draw(wash)
    stem = smooth([(500, 1010), (486, 860), (512, 700), (488, 520), (470, 360), (486, 250)])
    p.outline(stem, 3.0, 0.6, 3)

    def leaf(b, ang, ln, wd_):
        c, s = math.cos(ang), math.sin(ang)
        f = lambda t, k: (b[0] + c * ln * t - s * k * wd_ * math.sin(math.pi * t ** 0.8) - s * 0.10 * ln * t * t, b[1] + s * ln * t + c * k * wd_ * math.sin(math.pi * t ** 0.8) + c * 0.10 * ln * t * t)
        A, B = [f(t / 20, 1) for t in range(21)], [f(t / 20, -1) for t in range(21)]
        wd.polygon(A + B[::-1], fill=105)
        p.outline(A, 2.0, 0.6)
        p.outline(B, 2.0, 0.6)
        p.outline([f(t / 20, 0) for t in range(21)], 1.8, 0.5, 1)
        for i in range(2, 9):
            for k in (-1, 1):
                a, e = f(i / 10, 0), f(min(1, i / 10 + 0.12), 0.86 * k)
                p.stroke([a, ((a[0] + e[0]) / 2 + 2, (a[1] + e[1]) / 2 - 2), e], 1.2, 0.34, 0.6)
        for i in range(26):  # 片側だけ陰
            t = 0.08 + 0.84 * i / 26
            p.stroke([f(t, 0.05), f(t + 0.035, 0.75)], 1.3, 0.26, 0.6)
    for t, sg, ln in ((0.16, 1, 235), (0.24, -1, 250), (0.40, 1, 225), (0.50, -1, 210), (0.64, 1, 170), (0.73, -1, 150)):
        b = stem[int(t * (len(stem) - 1))]
        leaf(b, -math.pi / 2 + sg * (1.05 - 0.35 * t), ln, 44 - 18 * t)

    def flower(x, y, r, seed, tilt):
        rr = random.Random(seed)
        for k in range(6):
            a = k / 6 * math.tau + tilt
            L, Q = [], []
            for i in range(15):
                t = i / 14
                w_ = r * 0.40 * math.sin(math.pi * min(1, t * 0.94 + 0.03)) ** 0.75
                e = r * (0.16 + 0.88 * t)
                for sg, lst in ((1, L), (-1, Q)):
                    lx, ly = math.cos(a) * e - math.sin(a) * w_ * sg, (math.sin(a) * e + math.cos(a) * w_ * sg) * 0.80
                    lst.append((x + lx, y + ly))
            wd.polygon(L + Q[::-1], fill=34)
            p.outline(L, 1.8, 0.55)
            p.outline(Q, 1.8, 0.55)
            for m in range(5):
                e0, e1 = r * 0.2, r * rr.uniform(0.45, 0.75)
                b_ = a + (m - 2) * 0.09
                p.stroke([(x + math.cos(b_) * e0, y + math.sin(b_) * e0 * 0.8), (x + math.cos(b_) * e1, y + math.sin(b_) * e1 * 0.8)], 1.1, 0.30, 0.5)
        for _ in range(42):
            a, q = rr.uniform(0, 6.28), rr.uniform(0, r * 0.17)
            cx_, cy_ = x + math.cos(a) * q, y + math.sin(a) * q * 0.8
            p.stroke([(cx_, cy_), (cx_ + 3, cy_ + 2)], 3.0, 0.7, 0.2, False)
    flower(486, 232, 128, 1, 0.3)
    s2 = smooth([stem[int(0.58 * (len(stem) - 1))], (590, 470), (668, 372)])
    p.outline(s2, 2.4, 0.55)
    flower(684, 348, 84, 2, 0.1)
    s3 = smooth([stem[int(0.66 * (len(stem) - 1))], (400, 420), (330, 372)])
    p.outline(s3, 2.2, 0.55)
    for k in (-0.35, 0, 0.35):  # つぼみ
        p.outline(smooth([(332, 376), (306 + k * 46, 340), (318 + k * 20, 298)]), 2.0, 0.6)
    p.outline(smooth([(322, 300), (296, 334), (330, 376), (352, 334), (322, 300)]), 2.0, 0.6)
    # 下に小さな実の図と、読めない走り書き
    for i, (x, y) in enumerate(((330, 1060), (392, 1068))):
        p.outline([(x + 17 * math.cos(t / 16 * math.tau), y + 22 * math.sin(t / 16 * math.tau)) for t in range(17)], 1.7, 0.5)
    x = 560
    for w_ in (70, 44, 88):
        p.stroke([(x + i * 4, 1066 + 7 * math.sin(i * 1.9 + w_) * (0.5 + 0.5 * math.sin(i * 0.7))) for i in range(w_ // 4)], 1.6, 0.55, 0.4)
        x += w_ + 16
    p.save('botanical', (74, 62, 50), wash=(wash.point(lambda v: min(255, int(v * 2.1))), (0.56, 0.68, 0.42)))


still_life()
botanical()
print('SKETCH OK', OUT)
