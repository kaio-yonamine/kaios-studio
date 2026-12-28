"""小道の中心線（cottage.py と grass_mask.py で共通。Blender の座標、bpy は使わない）

階段前の広場から、左手前のスマホ縦画面の下端へ、S 字に曲がりながら抜ける。
"""
import math

WIDTH = 1.30
PTS = [(0.42, -4.30), (0.34, -5.20), (-0.30, -6.25), (-1.80, -7.35), (-3.90, -8.55), (-5.75, -9.85), (-6.55, -11.30), (-6.80, -12.70), (-6.85, -14.00)]


def _build(step=0.05):
    out = []
    n = len(PTS)
    for i in range(1, n - 2):
        p0, p1, p2, p3 = PTS[i - 1], PTS[i], PTS[i + 1], PTS[i + 2]
        for k in range(40):
            t = k / 40
            out.append(tuple(0.5 * (2 * p1[a] + (p2[a] - p0[a]) * t + (2 * p0[a] - 5 * p1[a] + 4 * p2[a] - p3[a]) * t * t
                                    + (3 * p1[a] - p0[a] - 3 * p2[a] + p3[a]) * t ** 3) for a in (0, 1)))
    out.append(PTS[n - 2])
    # 等間隔に取り直す
    res, acc = [out[0]], 0.0
    for a, b in zip(out, out[1:]):
        d = math.dist(a, b)
        while acc + d >= step:
            f = (step - acc) / d
            a = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            res.append(a)
            d, acc = math.dist(a, b), 0.0
        acc += d
    return res


LINE = _build()
LENGTH = (len(LINE) - 1) * 0.05


def at(s):
    """始点から s メートルの所の (x, y, 向きの角度)。角度は、小道に沿って手前へ進む向きを -y としたときの回転"""
    i = max(0, min(len(LINE) - 2, int(s / 0.05)))
    f = min(1.0, max(0.0, s / 0.05 - i))
    a, b = LINE[i], LINE[i + 1]
    c, d = LINE[max(0, i - 4)], LINE[min(len(LINE) - 1, i + 5)]
    return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, math.atan2(d[1] - c[1], d[0] - c[0]) + math.pi / 2


def side(s, off):
    """s の所から、小道の右（手前へ進む向きに見て左）へ off メートル離れた点"""
    x, y, a = at(s)
    return x + math.cos(a) * off, y + math.sin(a) * off


def dist(x, y):
    return min(math.dist((x, y), p) for p in LINE)
