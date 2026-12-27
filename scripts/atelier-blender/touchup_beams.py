"""天井の梁だけ、焼いた画像を明るくする（in_Wainscot.exr を上書き。元の画像は in_Wainscot.orig.exr に残す）。

梁は濃い色の木で、天井ぎわは光も届きにくいので、そのままでは真っ黒に見える。暗い所ほど強く持ち上げて、木目が見えるようにする。
2 回掛けても結果が変わらないように、いつも元の画像から作り直す。

使い方: WORK=... UV_LOCK=... BEAM=5.5 blender -b --python touchup_beams.py（bake_interior.py のあと、export_interior.py の前）
"""
import os
import shutil

import bpy
import numpy as np

WORK = os.environ['WORK']
GAIN = float(os.environ.get('BEAM', '5.5'))
PATH, ORIG = f'{WORK}/out/in_Wainscot.exr', f'{WORK}/in_Wainscot.orig.exr'
if not os.path.exists(ORIG) or os.path.getmtime(PATH) > os.path.getmtime(ORIG) + 1 and not os.path.exists(f'{ORIG}.done'):
    shutil.copy2(PATH, ORIG)
bpy.ops.wm.open_mainfile(filepath=f'{WORK}/atelier-baked.blend')
img = bpy.data.images.load(ORIG)
img.colorspace_settings.name = 'Linear Rec.709'
W, H = img.size
a = np.empty(W * H * 4, np.float32)
img.pixels.foreach_get(a)
a = a.reshape(H, W, 4)
lock = np.load(os.environ['UV_LOCK'])
mask = np.zeros((H, W), bool)
for name in [k for k in lock.files if k.startswith('wain_beam')]:
    me = bpy.data.objects[name].data
    uv = lock[name].reshape(-1, 2) * (W, H)
    assert len(uv) == len(me.loops), name
    me.calc_loop_triangles()
    for t in me.loop_triangles:
        U = uv[list(t.loops)]
        d = (U[1, 0] - U[0, 0]) * (U[2, 1] - U[0, 1]) - (U[1, 1] - U[0, 1]) * (U[2, 0] - U[0, 0])
        lo = np.maximum(np.floor(U.min(0)).astype(int) - 1, 0)
        hi = np.minimum(np.ceil(U.max(0)).astype(int) + 1, (W, H))
        if abs(d) < 1e-6 or (hi <= lo).any():
            continue
        ys, xs = np.mgrid[lo[1]:hi[1], lo[0]:hi[0]] + 0.5
        b1 = ((xs - U[0, 0]) * (U[2, 1] - U[0, 1]) - (ys - U[0, 1]) * (U[2, 0] - U[0, 0])) / d
        b2 = ((U[1, 0] - U[0, 0]) * (ys - U[0, 1]) - (U[1, 1] - U[0, 1]) * (xs - U[0, 0])) / d
        e = 1.5 / max(np.sqrt(abs(d)), 1.0)
        mask[lo[1]:hi[1], lo[0]:hi[0]] |= (b1 >= -e) & (b2 >= -e) & (b1 + b2 <= 1 + e)
rgb = a[..., :3]
v = rgb[mask]
lum = v.mean(-1, keepdims=True)
print('BEAM px', int(mask.sum()), 'lum pct', np.percentile(lum, [5, 50, 95]).round(4))
up = v * (1 + (GAIN - 1) / (1 + lum / 0.10))  # 暗い所ほど強く
grey = up.mean(-1, keepdims=True)
rgb[mask] = grey + (up - grey) * 0.75  # 暗い焦げ茶を持ち上げると赤みが強く出るので、少し抑える
img.pixels.foreach_set(a.ravel())
img.filepath_raw = PATH
img.file_format = 'OPEN_EXR'
img.save()
open(f'{ORIG}.done', 'w').close()
print('TOUCHED', PATH)
