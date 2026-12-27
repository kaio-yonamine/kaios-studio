"""焼いた壁の画像の仕上げ直し（in_Walls.exr を上書き）。

- 天井ぎわの飾り（cornice）は帯が細く、ノイズ除去が効きにくいので、帯の長い向きにだけならす
- 飾りの裏の穴埋めが、右奥の角で数ピクセルだけ壁の見える所へはみ出すので、両どなりの色でつなぐ

使い方: WORK=... UV_LOCK=... blender -b --python touchup_walls.py（bake_interior.py のあと、export_interior.py の前）
"""
import os

import bpy
import numpy as np

WORK = os.environ['WORK']
PATH = f'{WORK}/out/in_Walls.exr'
bpy.ops.wm.open_mainfile(filepath=f'{WORK}/atelier.blend')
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


def bridge(x0, x1, y0, y1):
    """上から数えた y0〜y1 の行で、x0〜x1 を両どなりの色でつなぐ（4096 の画像での位置）"""
    f = W / 4096
    x0, x1, y0, y1 = (int(v * f) for v in (x0, x1, y0, y1))
    t = np.linspace(0, 1, x1 - x0)[None, :, None]
    rows = slice(H - y1, H - y0)
    le = a[rows, x0 - 4:x0, :3].mean((0, 1))[None, None]
    ri = a[rows, x1:x1 + 4, :3].mean((0, 1))[None, None]
    a[rows, x0:x1, :3] = le * (1 - t) + ri * t


bridge(1016, 1044, 0, 18)
bridge(1912, 1942, 2030, 2048)
img.pixels.foreach_set(a.ravel())
img.filepath_raw = PATH
img.file_format = 'OPEN_EXR'
img.save()
print('TOUCHED', PATH)
