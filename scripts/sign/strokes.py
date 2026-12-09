# 看板の文字「Kaio's / studio」（Kaushan Script）を、筆で一画ずつ書くためのデータを作る。
# 文字の形（塗り）は TTF の輪郭をそのまま SVG のパスにし、書き順の線は文字を画像にして細線化（骨組み）した線から作る。
# 出力: src/scripts/atelier/sign-text.ts（塗りのパスと、書き順に並べた線・太さ・長さ）
#   python -I scripts/sign/strokes.py /tmp/kaushan.ttf  （numpy・pillow・scikit-image・fonttools が要る）
import json, math, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from scipy import ndimage
from skimage.morphology import skeletonize

FONT = sys.argv[1] if len(sys.argv) > 1 else '/tmp/kaushan.ttf'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'src/scripts/atelier/sign-text.ts'
LINES = [("Kaio's", 1.0), ('studio', 0.82)]
S = 420  # 1 行目の文字の大きさ（px）。座標の単位もこれ
PAD = 40

tt = TTFont(FONT)
U = tt['head'].unitsPerEm
cmap = tt.getBestCmap()
gs = tt.getGlyphSet()
hmtx = tt['hmtx']


def kern_pairs():
    # GPOS の PairPos（形式 1）だけ拾う（Kaushan Script はこれで足りる）
    out = {}
    if 'GPOS' not in tt:
        return out
    for lk in tt['GPOS'].table.LookupList.Lookup:
        for st in lk.SubTable:
            st = getattr(st, 'ExtSubTable', st)
            if getattr(st, 'Format', None) == 1 and hasattr(st, 'PairSet'):
                cov = st.Coverage.glyphs
                for g1, ps in zip(cov, st.PairSet):
                    for pv in ps.PairValueRecord:
                        v = getattr(pv.Value1, 'XAdvance', 0) or 0
                        if v:
                            out[(g1, pv.SecondGlyph)] = v
    return out


KERN = kern_pairs()

# ---- 行ごとに字を並べる ----
glyphs = []  # (char, glyphName, x, baseline, scale)
lines_w = []
for text, size in LINES:
    sc = S * size / U
    x = 0.0
    row = []
    prev = None
    for ch in text:
        g = cmap[ord(ch)]
        if prev is not None:
            x += KERN.get((prev, g), 0) * sc
        row.append([ch, g, x, sc])
        x += hmtx[g][0] * sc
        prev = g
    lines_w.append((row, x, size))

# 文字の実際の上下の広がりから行の位置を決める
def glyph_bounds(g, sc):
    from fontTools.pens.boundsPen import BoundsPen
    bp = BoundsPen(gs)
    gs[g].draw(bp)
    if bp.bounds is None:
        return None
    x0, y0, x1, y1 = bp.bounds
    return x0 * sc, -y1 * sc, x1 * sc, -y0 * sc  # y は下向き


rows = []
y = 0.0
for i, (row, w, size) in enumerate(lines_w):
    bs = [glyph_bounds(g, sc) for _, g, _, sc in row]
    top = min(b[1] for b in bs if b)
    bot = max(b[3] for b in bs if b)
    xs0 = min(gx + b[0] for (_, _, gx, _), b in zip(row, bs) if b)
    xs1 = max(gx + b[2] for (_, _, gx, _), b in zip(row, bs) if b)
    if i == 0:
        base = -top
    else:
        base = y - top + S * 0.02
    rows.append((row, base, xs0, xs1))
    y = base + bot
H = y
Wd = max(r[3] - r[2] for r in rows)
VW, VH = Wd + PAD * 2, H + PAD * 2
for i, (row, base, xs0, xs1) in enumerate(rows):
    off = PAD + (Wd - (xs1 - xs0)) / 2 - xs0
    for gl in row:
        glyphs.append(dict(ch=gl[0], g=gl[1], x=gl[2] + off, base=base + PAD, sc=gl[3]))

# ---- 塗りのパスと、字ごとの画像 ----
R = 2  # 骨組みを取る画像の倍率（細かいほど線がなめらか）
paths = []
masks = []
for gd in glyphs:
    pen = SVGPathPen(gs, ntos=lambda v: f'{v:.1f}')
    tp = TransformPen(pen, (gd['sc'], 0, 0, -gd['sc'], gd['x'], gd['base']))
    gs[gd['g']].draw(tp)
    d = pen.getCommands()
    paths.append(d)
    img = Image.new('L', (int(VW * R), int(VH * R)), 0)
    font = ImageFont.truetype(FONT, int(round(gd['sc'] * U * R)))
    ImageDraw.Draw(img).text((gd['x'] * R, gd['base'] * R), gd['ch'], font=font, fill=255, anchor='ls')
    masks.append(np.array(img) > 127)


def trace(skel):
    """骨組みの画素を、分かれ道（3 方向以上）と端で区切った線の集まりにする"""
    ys, xs = np.nonzero(skel)
    pix = set(zip(ys.tolist(), xs.tolist()))
    nb = lambda p: [(p[0] + dy, p[1] + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy or dx) and (p[0] + dy, p[1] + dx) in pix]
    deg = {p: len(nb(p)) for p in pix}
    nodes = {p for p in pix if deg[p] != 2}
    seen = set()
    edges = []
    for n in nodes:
        for q in nb(n):
            if (n, q) in seen:
                continue
            path = [n, q]
            seen.add((n, q))
            prev, cur = n, q
            while cur not in nodes:
                nxt = [r for r in nb(cur) if r != prev and r not in path[-3:]]
                if not nxt:
                    break
                prev, cur = cur, nxt[0]
                path.append(cur)
            seen.add((path[-1], path[-2]))
            edges.append(path)
    # 輪だけでできた部分（o の中など、分かれ道も端もない）
    done = {p for e in edges for p in e}
    rest = pix - done
    while rest:
        s = next(iter(rest))
        path = [s]
        prev, cur = None, s
        while True:
            nxt = [r for r in nb(cur) if r != prev and r in rest and r not in path]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            path.append(cur)
        path.append(s)
        edges.append(path)
        rest -= set(path)
    return edges


def plen(p):
    return sum(math.dist(p[i], p[i + 1]) for i in range(len(p) - 1))


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = np.array(pts[0], float), np.array(pts[-1], float)
    ab = b - a
    n = np.linalg.norm(ab)
    P = np.array(pts, float)
    if n < 1e-9:
        dists = np.linalg.norm(P - a, axis=1)
    else:
        dists = np.abs(ab[0] * (P[:, 1] - a[1]) - ab[1] * (P[:, 0] - a[0])) / n
    i = int(np.argmax(dists))
    if dists[i] > eps:
        return rdp(pts[: i + 1], eps)[:-1] + rdp(pts[i:], eps)
    return [pts[0], pts[-1]]


def smooth(pts, k=2):
    if len(pts) < 5:
        return pts
    P = np.array(pts, float)
    out = P.copy()
    for i in range(1, len(P) - 1):
        lo, hi = max(0, i - k), min(len(P), i + k + 1)
        out[i] = P[lo:hi].mean(0)
    return out.tolist()


strokes = []  # 字ごとに書き順に並べた線
for gi, m in enumerate(masks):
    if not m.any():
        strokes.append([])
        continue
    dt = ndimage.distance_transform_edt(m)
    sk = skeletonize(m)
    edges = trace(sk)
    # 短いひげ（端から出た短い枝）を落とす
    for _ in range(3):
        cnt = {}
        for e in edges:
            for p in (e[0], e[-1]):
                cnt[p] = cnt.get(p, 0) + 1
        keep = []
        for e in edges:
            tip = cnt[e[0]] == 1 or cnt[e[-1]] == 1
            branch = cnt[e[0]] > 1 or cnt[e[-1]] > 1
            w = max(dt[p] for p in e)
            if tip and branch and plen(e) < w * 1.4:
                continue
            keep.append(e)
        edges = keep
    # 書き順: 左上の端から筆を進め、曲がりの少ない線へつないでいく。離れた部分（点など）は大きい順
    lab, nlab = ndimage.label(sk, structure=np.ones((3, 3)))
    comp = lambda e: lab[e[len(e) // 2]]
    area = {c: (lab == c).sum() for c in range(1, nlab + 1)}
    order = []
    left = list(edges)
    pen_at = None
    pen_dir = None
    while left:
        if pen_at is None:
            # 次に書きはじめる部分: 大きい部分から、その中の左上の端
            cands = []
            for e in left:
                for rev in (False, True):
                    p = e[-1] if rev else e[0]
                    cands.append((-area[comp(e)], p[1] + p[0] * 0.35, e, rev))
            cands.sort(key=lambda c: (c[0], c[1]))
            _, _, e, rev = cands[0]
        else:
            best = None
            for e in left:
                for rev in (False, True):
                    p = e[-1] if rev else e[0]
                    if math.dist(p, pen_at) > 3:
                        continue
                    seg = e[::-1] if rev else e
                    q = seg[min(len(seg) - 1, 8)]
                    d = (q[0] - p[0], q[1] - p[1])
                    nd = math.hypot(*d) or 1
                    turn = 1 - (d[0] * pen_dir[0] + d[1] * pen_dir[1]) / nd
                    if best is None or turn < best[0]:
                        best = (turn, e, rev)
            if best is None:
                pen_at = None
                continue
            _, e, rev = best
        seg = e[::-1] if rev else e
        left.remove(e)
        a = seg[max(0, len(seg) - 9)]
        b = seg[-1]
        nd = math.dist(a, b) or 1
        pen_dir = ((b[0] - a[0]) / nd, (b[1] - a[1]) / nd)
        pen_at = b
        w = max(dt[p] for p in seg)
        # 続けて書ける線は 1 本にまとめる
        if order and order[-1]['end'] == seg[0] and order[-1]['joined'] < 6:
            o = order[-1]
            o['pts'] += seg[1:]
            o['w'] = max(o['w'], w)
            o['end'] = seg[-1]
            o['joined'] += 1
        else:
            order.append({'pts': list(seg), 'w': w, 'end': seg[-1], 'joined': 0})
    out = []
    for o in order:
        pts = [(x / R, y / R) for (y, x) in o['pts']]
        pts = smooth(rdp(smooth(pts, 2), 0.35), 1)
        if plen(pts) < 2:
            continue
        out.append({'d': 'M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in pts), 'w': round(o['w'] * 2 / R + 6, 1), 'len': round(plen(pts) + 2, 1)})
    strokes.append(out)

data = {
    'w': round(VW, 1),
    'h': round(VH, 1),
    'glyphs': [{'d': d, 'strokes': s} for d, s in zip(paths, strokes) if d],
}
ts = (
    '// 看板の文字「Kaio\'s / studio」（Kaushan Script）。scripts/sign/strokes.py が作る（手で書き換えない）。\n'
    '// d は字の形（塗り）、strokes は筆で書く順の線（太さ w・長さ len）。座標は w×h の枠の中。\n'
    f'export const SIGN_TEXT = {json.dumps(data, ensure_ascii=False)} as const;\n'
)
open(OUT, 'w').write(ts)
print('glyphs', len(data['glyphs']), 'strokes', sum(len(s) for s in strokes), 'size', data['w'], data['h'], 'bytes', len(ts))
