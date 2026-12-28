"""焼いた壁の画像の仕上げ直し（in_Walls.exr を上書き）。

- 天井ぎわの飾り（cornice）は帯が細く、ノイズ除去が効きにくいので、帯の長い向きにだけならす
- 飾りの裏の黒い所が、部屋の角で数ピクセルだけ壁の見える所へはみ出すので、まわりの壁の色でつなぐ

使い方: WORK=... UV_LOCK=... blender -b --python touchup_walls.py（bake_interior.py のあと、export_interior.py の前）
"""
import os

import bpy
import numpy as np

WORK = os.environ['WORK']
PATH = f'{WORK}/out/in_Walls.exr'
bpy.ops.wm.open_mainfile(filepath=f'{WORK}/atelier-baked.blend')
img = bpy.data.images.load(PATH)
img.colorspace_settings.name = 'Linear Rec.709'
W, H = img.size
a = np.empty(W * H * 4, np.float32)
img.pixels.foreach_get(a)
a = a.reshape(H, W, 4)

uv = np.load(os.environ['UV_LOCK'])['cornice'].reshape(-1, 2) * (W, H)
o = bpy.data.objects['cornice']
masks = {0: np.zeros((H, W), bool), 1: np.zeros((H, W), bool)}  # 0: 縦に長い帯、1: 横に長い帯
for p in o.data.polygons:
    q = uv[list(p.loop_indices)]
    lo, hi = np.floor(q.min(0)).astype(int), np.ceil(q.max(0)).astype(int)
    lo, hi = np.maximum(lo, 0), np.minimum(hi, (W, H))
    w, h = hi - lo
    if w <= 0 or h <= 0:
        continue
    ys, xs = np.mgrid[lo[1]:hi[1], lo[0]:hi[0]] + 0.5
    s = []
    for i in range(len(q)):
        (x0, y0), (x1, y1) = q[i], q[(i + 1) % len(q)]
        s.append((x1 - x0) * (ys - y0) - (y1 - y0) * (xs - x0))
    s = np.stack(s)
    masks[int(w > h)][lo[1]:hi[1], lo[0]:hi[0]] |= (s >= 0).all(0) | (s <= 0).all(0)

R = 20
k = np.exp(-0.5 * (np.arange(-R, R + 1) / 8.0) ** 2)
src = a[..., :3].copy()
for axis, m in masks.items():
    num = np.zeros_like(src)
    den = np.zeros((H, W, 1), np.float32)
    f = m[..., None].astype(np.float32)
    for d, w in zip(range(-R, R + 1), k):
        num += np.roll(src * f, d, axis) * w
        den += np.roll(f, d, axis) * w
    a[..., :3] = np.where(m[..., None], num / np.maximum(den, 1e-6), a[..., :3])
    print('SMOOTH', axis, int(m.sum()), flush=True)


# 飾りや額長押の裏は光が届かず黒い。部屋の角ではその黒が見える所へはみ出すので、壁の上のほう（z > 2.2m）の黒い所を、まわりの壁の色でつなぐ
def fill(rgb, bad):
    """bad の画素を、縁から内側へ 1 画素ずつ、隣の平均で埋める"""
    rgb, ok = rgb.copy(), ~bad
    while not ok.all():
        num, den = np.zeros_like(rgb), np.zeros(ok.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            q = np.roll(ok, (dy, dx), (0, 1))
            if dy:
                q[0 if dy > 0 else -1] = False
            else:
                q[:, 0 if dx > 0 else -1] = False
            num += np.roll(rgb, (dy, dx), (0, 1)) * q[..., None]
            den += q
        new = ~ok & (den > 0)
        if not new.any():
            break
        rgb[new] = num[new] / den[new][:, None]
        ok |= new
    return rgb


# 額長押の裏の帯（上下 4mm まで）は、ランプの光がすき間から漏れて茶色い線になるので、明るさによらず塗り直す
rail = [(c.matrix_world @ v.co).z for c in bpy.data.objects if c.name.startswith('cornice.') for v in c.data.vertices]
RAIL = (min(rail) - 0.004, max(rail) + 0.004)
print('RAIL', RAIL)
for name in ('wall_back_in', 'wall_right_in', 'wall_left_in', 'wall_front_in'):
    o = bpy.data.objects[name]
    me = o.data
    lock = np.load(os.environ['UV_LOCK'])[name].reshape(-1, 2) * (W, H)
    assert len(lock) == len(me.loops), name
    me.calc_loop_triangles()
    for t in me.loop_triangles:
        z = np.array([(o.matrix_world @ me.vertices[v].co).z for v in t.vertices])
        U = lock[list(t.loops)]
        d = (U[1, 0] - U[0, 0]) * (U[2, 1] - U[0, 1]) - (U[1, 1] - U[0, 1]) * (U[2, 0] - U[0, 0])
        lo = np.maximum(np.floor(U.min(0)).astype(int), 0)
        hi = np.minimum(np.ceil(U.max(0)).astype(int), (W, H))
        if abs(d) < 1e-6 or (hi <= lo).any():
            continue
        ys, xs = np.mgrid[lo[1]:hi[1], lo[0]:hi[0]] + 0.5
        b1 = ((xs - U[0, 0]) * (U[2, 1] - U[0, 1]) - (ys - U[0, 1]) * (U[2, 0] - U[0, 0])) / d
        b2 = ((U[1, 0] - U[0, 0]) * (ys - U[0, 1]) - (U[1, 1] - U[0, 1]) * (xs - U[0, 0])) / d
        height = z[0] + b1 * (z[1] - z[0]) + b2 * (z[2] - z[0])
        zone = (b1 >= 0) & (b2 >= 0) & (b1 + b2 <= 1) & (height > 2.2)
        if not zone.any():
            continue
        box = (slice(lo[1], hi[1]), slice(lo[0], hi[0]))
        lum = a[box][..., :3].mean(-1)
        dark = zone & (lum < 0.22 * np.median(lum[zone]))  # 天井ぎわの自然な陰（明るさ 4 割ほど）は残す
        for _ in range(14):  # 飾りの陰に沿う、にじんだ茶色の縁まで含める
            dark |= np.roll(dark, 1, 0) | np.roll(dark, -1, 0) | np.roll(dark, 1, 1) | np.roll(dark, -1, 1)
        dark |= (height > RAIL[0]) & (height < RAIL[1])
        dark &= zone
        # 壁の外側（別の部品の画像）の色は混ぜない
        out_ = fill(np.where(zone[..., None], a[box][..., :3], 0), dark | ~zone)
        a[box][..., :3][dark] = out_[dark]
        print('FILLED', name, int(dark.sum()), flush=True)
img.pixels.foreach_set(a.ravel())
img.filepath_raw = PATH
img.file_format = 'OPEN_EXR'
img.save()
print('TOUCHED', PATH)
