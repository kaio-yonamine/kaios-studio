# 新しいロゴ（黒のスクリプト体「Kaio's」＋細い線＋字間の広い「STUDIO」）をベクターにし、
# オープニングで「Kaio's」を筆で書くためのデータ（書き順の線・その線で現れる範囲）を作る。
#
#   python -I scripts/logo/build.py /tmp/BodoniModa.ttf
#   （numpy・pillow・scipy・scikit-image・networkx・potracer・fonttools が要る）
#
# - Kaio's: 元画像（scripts/logo/source.png）を 8 倍に拡大・ぼかしてから potrace で輪郭をとる。
# - STUDIO: 元画像の字に近い Bodoni Moda（OFL）の輪郭を、元画像の各字の枠に合わせて置く。
# - 細い線: 中央が濃く両端へ消えていく線（元画像の濃さを測ると、両端から中央へまっすぐ濃くなる）。
# - 書き順: 文字を細線化した骨組みの上で、下の STROKES の通過点を順にたどる最短の道を筆の線にする。
#   太さは各点での字の太さ（輪郭までの距離）に合わせ、短いかけらに分けて持つ（細い所で隣の線まで見えないように）。
#   各線の「受け持ち範囲」（字の画素のうち、その線に一番近いもの）も書き出し、筆はその範囲の中だけを見せる。
# 出力: src/data/logo.ts（手で書き換えない）
import json, math, sys
import numpy as np
import networkx as nx
import potrace
from PIL import Image, ImageFilter
from scipy import ndimage
from skimage.morphology import skeletonize
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.varLib.instancer import instantiateVariableFont

FONT = sys.argv[1] if len(sys.argv) > 1 else '/tmp/BodoniModa.ttf'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'src/data/logo.ts'
SRC = 'scripts/logo/source.png'

# 元画像の中で処理する範囲（px）と、書き出す枠（この範囲の中での位置と大きさ）
CX0, CY0, CX1, CY1 = 60, 45, 740, 360
FX, FY, FW, FH = 4, 5, 670, 305
SC = 8  # 輪郭をとる倍率
K = 4  # 骨組みをとる倍率
RULE_Y = (262, 269)  # 細い線の行（元画像）

def P(x, y):
    """処理範囲の座標 → 書き出す枠の座標の文字列"""
    return f'{x - FX:.2f} {y - FY:.2f}'

src = Image.open(SRC).convert('L').crop((CX0, CY0, CX1, CY1))
W, H = src.size

# ---------------- Kaio's の輪郭 ----------------
big = src.resize((W * SC, H * SC), Image.BICUBIC).filter(ImageFilter.GaussianBlur(SC * 0.75))
m8 = np.array(big) < 140
m8[(RULE_Y[0] - CY0) * SC:] = False


def trace(mask, scale, tol):
    # potracer は False の側を形として扱うので反転して渡す
    pl = potrace.Bitmap(~mask).trace(turdsize=40, alphamax=1.2, opticurve=True, opttolerance=tol)
    out = []
    for c in pl:
        f = lambda p: P(p.x / scale, p.y / scale)
        d = 'M' + f(c.start_point)
        for s in c.segments:
            d += ('L' + f(s.c) + 'L' + f(s.end_point)) if s.is_corner else ('C' + f(s.c1) + ' ' + f(s.c2) + ' ' + f(s.end_point))
        out.append(d + 'Z')
    return ''.join(out)


script_d = trace(m8, SC, 0.8)

# ---------------- STUDIO ----------------
tt = TTFont(FONT)
if 'fvar' in tt:
    tt = instantiateVariableFont(tt, {'wght': 600, 'opsz': 18})
gs = tt.getGlyphSet()
cmap = tt.getBestCmap()
# 元画像での各字の枠（px、x0 y0 x1 y1）
BOXES = [('S', (154, 301, 184, 344)), ('T', (239, 302, 276, 343)), ('U', (332, 302, 374, 344)),
         ('D', (429, 302, 472, 343)), ('I', (527, 302, 547, 343)), ('O', (601, 301, 645, 344))]
letters = []
for ch, (x0, y0, x1, y1) in BOXES:
    g = cmap[ord(ch)]
    bp = BoundsPen(gs)
    gs[g].draw(bp)
    gx0, gy0, gx1, gy1 = bp.bounds
    # 枠に合わせる（縦は高さ、横は幅に。元の字は少し幅広なので横だけわずかに伸びる）
    x0, y0, x1, y1 = x0 - CX0, y0 - CY0, x1 - CX0, y1 - CY0
    sy = (y1 - y0) / (gy1 - gy0)
    sx = (x1 - x0) / (gx1 - gx0)
    pen = SVGPathPen(gs, ntos=lambda v: f'{v:.2f}')
    tp = TransformPen(pen, (sx, 0, 0, -sy, x0 - gx0 * sx - FX, y1 + gy0 * sy - FY))
    gs[g].draw(tp)
    letters.append({'ch': ch, 'd': pen.getCommands(), 'cx': round((x0 + x1) / 2 - FX, 2), 'cy': round((y0 + y1) / 2 - FY, 2)})

# ---------------- 細い線 ----------------
a = 255 - np.array(Image.open(SRC).convert('L'), float)
prof = a[RULE_Y[0]:RULE_Y[1]].sum(0) / 255
xs = np.nonzero(prof > 0.05)[0]
peak = int(np.argmax(prof))
rule = {'x0': round(xs[0] - 1 - CX0 - FX, 1), 'x1': round(xs[-1] + 1 - CX0 - FX, 1), 'y': round(265.5 - CY0 - FY, 2),
        'h': round(float(prof.max()), 2), 'peak': round((peak - xs[0] + 1) / (xs[-1] - xs[0] + 2), 3)}

# ---------------- 書き順 ----------------
# 通過点（処理範囲の座標、px）。書く順に並べる
STROKES = [
    # K: 内側の小さな巻きから入り、輪を描いて上へ回り、頭の線を右端まで
    [(128, 58), (130, 75), (100, 106), (70, 85), (95, 40), (180, 20), (224, 19), (257, 18)],
    # K: 頭の折り返しから太い縦の線を左下へ下ろし、下で左へ回って玉で止める
    [(224, 20), (150, 100), (60, 180), (30, 170), (28, 150)],
    # K: 右上の鉤から入り、腕を左下へ（中央で小さく左へ払う）
    [(311, 50), (321, 35), (305, 19), (250, 50), (183, 96), (170, 96)],
    # K: 中央から脚を下ろし、下で折り返して細い線で a へ
    [(183, 97), (194, 123), (180, 165), (190, 180), (239, 147), (251, 154)],
    # a: 右肩から左回りに丸を描く
    [(320, 111), (305, 97), (265, 140), (251, 154), (260, 179), (292, 165), (305, 167)],
    # a: 右上から縦の線を下ろし、細い線で i へ
    [(352, 100), (326, 117), (305, 167), (312, 180), (360, 152), (366, 157)],
    # i: 上から下ろし、細い線で o へ
    [(414, 100), (398, 108), (366, 158), (372, 179), (420, 152), (428, 156)],
    # o: 右上から左回りに丸を描き、右へ抜ける
    [(499, 107), (485, 97), (428, 156), (447, 182), (502, 122), (530, 135), (551, 121)],
    # アポストロフィ: 玉を置いて左下へ払う
    [(575, 51), (581, 56), (536, 93)],
    # s: 右上の玉から上へ回り、背骨を下ろして左下の玉で止める
    [(610, 127), (618, 115), (601, 97), (582, 108), (581, 123), (596, 150), (591, 176), (560, 182), (545, 170), (555, 149)],
    # s: 下から右上へ長く払って終える
    [(592, 177), (625, 155), (660, 121)],
    # i の点（Kaio's を書き終えてから打つ）
    [(424.5, 58), (428, 61)],
]

m4 = np.array(Image.fromarray(m8.astype('uint8') * 255).resize((W * K, H * K), Image.BILINEAR)) > 127
dt = ndimage.distance_transform_edt(m4) / K  # 輪郭までの距離（px）
sk = skeletonize(m4)
ys, xs_ = np.nonzero(sk)
G = nx.Graph()
pix = set(zip(ys.tolist(), xs_.tolist()))
for (y, x) in pix:
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        q = (y + dy, x + dx)
        if q in pix:
            G.add_edge((y, x), q, weight=math.hypot(dy, dx))
skel_pts = np.array(list(pix))


def snap(pt):
    x, y = pt
    d = np.hypot(skel_pts[:, 0] - y * K, skel_pts[:, 1] - x * K)
    i = int(np.argmin(d))
    return tuple(skel_pts[i]), d[i] / K


def smooth(pts, k):
    P_ = np.array(pts, float)
    out = P_.copy()
    for i in range(1, len(P_) - 1):
        lo, hi = max(0, i - k), min(len(P_), i + k + 1)
        out[i] = P_[lo:hi].mean(0)
    return out


strokes = []
label = np.zeros(m4.shape, np.int32)
for si, wps in enumerate(STROKES):
    nodes = []
    for p in wps:
        n, dist = snap(p)
        if dist > 4:
            print(f'warning: stroke {si} point {p} is {dist:.1f}px from the skeleton')
        nodes.append(n)
    path = [nodes[0]]
    if len(set(nodes)) == 1:
        # 点: 骨組みがほぼ無いので、通過点そのものを結ぶ
        path = [(p[1] * K, p[0] * K) for p in wps]
    else:
        for a_, b_ in zip(nodes, nodes[1:]):
            if a_ == b_:
                continue
            seg = nx.shortest_path(G, a_, b_, weight='weight')
            path += seg[1:]
    pts = smooth(np.array(path, float), 3)  # (y, x) at K
    # 骨組みは字の端（尖った先や玉の外側）まで届かないので、両端をその場の太さぶん先へ伸ばす
    if len(pts) > 6:
        def ext(p0, p1):
            v = p0 - p1
            n_ = np.linalg.norm(v) or 1
            r_ = dt[int(min(dt.shape[0] - 1, round(p0[0]))), int(min(dt.shape[1] - 1, round(p0[1])))] * K
            return p0 + v / n_ * r_ * 0.9
        pts = np.vstack([ext(pts[0], pts[5]), pts, ext(pts[-1], pts[-6])])
    # 受け持ち範囲の目印（先に書く線が優先）
    for (y, x) in path:
        if label[y, x] == 0:
            label[y, x] = si + 1
    strokes.append(pts)

# 字の画素ごとに、一番近い骨組みの点の線へ割り当てる
idx = ndimage.distance_transform_edt(label == 0, return_distances=False, return_indices=True)
owner = label[idx[0], idx[1]] * m4

out_strokes = []
total_t = 0
prev_end = None
for si, pts in enumerate(strokes):
    # 受け持ち範囲（少し広げて継ぎ目を隠す。外側は字の塗りで切られる）
    reg = ndimage.binary_dilation(owner == si + 1, iterations=int(1.5 * K))
    region_d = trace(reg, K, 1.0)
    # かけらに分ける（長さ CH px ごと）。太さはそのかけらの中で一番太い所に合わせる
    P_ = pts / K  # (y, x) px
    seglen = np.hypot(*np.diff(P_, axis=0).T)
    cum = np.concatenate([[0], np.cumsum(seglen)])
    L = cum[-1]
    CH = 7.0
    n = max(1, int(math.ceil(L / CH)))
    chunks = []
    for c in range(n):
        a0, a1 = L * c / n, L * (c + 1) / n
        sel = np.nonzero((cum >= a0 - 1e-6) & (cum <= a1 + 1e-6))[0]
        i0 = max(0, sel[0] - 1) if len(sel) else 0
        i1 = min(len(P_) - 1, sel[-1] + 1) if len(sel) else len(P_) - 1
        q = P_[i0:i1 + 1]
        r = max(dt[int(round(y * K)) if int(round(y * K)) < dt.shape[0] else -1, min(dt.shape[1] - 1, int(round(x * K)))] for y, x in q)
        w = 2.5 * r + 3
        # 間引く（ほぼ直線の点を落とす）
        keep = [q[0]]
        for k_ in range(1, len(q) - 1):
            if math.dist(keep[-1], q[k_]) >= 1.2:
                keep.append(q[k_])
        keep.append(q[-1])
        d = 'M' + 'L'.join(P(x, y) for y, x in keep)
        ln = sum(math.dist(keep[i], keep[i + 1]) for i in range(len(keep) - 1)) + 0.5
        # 書く速さ: 太い所（押す所）はゆっくり、細い線はすっと
        t = ln * (0.55 + 0.09 * min(r, 8))
        chunks.append({'d': d, 'w': round(w, 2), 'len': round(ln, 2), 't': round(t, 2)})
    start = (P_[0][1], P_[0][0])
    # 筆を持ち上げて次の書きはじめへ移る間
    gap = 0 if prev_end is None else round(6 + 0.12 * math.dist(prev_end, start), 2)
    prev_end = (P_[-1][1], P_[-1][0])
    out_strokes.append({'region': region_d, 'gap': gap, 'chunks': chunks})
    total_t += gap + sum(c['t'] for c in chunks)

shape = {'w': FW, 'h': FH, 'script': script_d, 'rule': rule, 'letters': letters}
ts = (
    "// ロゴ「Kaio's / STUDIO」のベクター。scripts/logo/build.py が作る（手で書き換えない）。座標は w×h の枠の中。\n"
    "// script: Kaio's の塗り。rule: 細い線（x0〜x1、太さ h、中央 peak の位置が一番濃く両端へ消える）。\n"
    '// letters: STUDIO の各字（Bodoni Moda〈OFL〉の輪郭を、元画像の字の枠に合わせたもの）。\n'
    "/** ロゴの色（黒に近い墨色） */\nexport const LOGO_INK = '#14110f';\n"
    f'export const LOGO = {json.dumps(shape, ensure_ascii=False, default=float)} as const;\n'
)
open(OUT, 'w').write(ts)
ts2 = (
    "// オープニングでロゴの Kaio's を筆で書くためのデータ。scripts/logo/build.py が作る（手で書き換えない）。\n"
    '// 書く順に並べた線。region＝その線で現れる範囲、chunks＝筆の通り道のかけら（d・太さ w・長さ len・書く時間の重み t）、\n'
    '// gap＝筆を持ち上げて次の線へ移る間。座標は LOGO と同じ枠。\n'
    f'export const LOGO_STROKES = {json.dumps(out_strokes, ensure_ascii=False, default=float)} as const;\n'
)
open(OUT.replace('logo.ts', 'logo-strokes.ts'), 'w').write(ts2)
print('strokes', len(out_strokes), 'chunks', sum(len(s['chunks']) for s in out_strokes), 'bytes', len(ts), len(ts2))
