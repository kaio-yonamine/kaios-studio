"""軽量化済みの glb の焼き込み画像を、頂点に触れずに直す（python3 fill_hidden.py、Pillow・numpy・scipy が必要）。

壁と窓枠の画像には、ほかの部品に隠れて光が届かない所が真っ黒に焼かれている。見える面との境目がにじむと、
部屋の角や窓枠に黒い点線が出る。そこで黒い所を、いちばん近い明るい所の色で塗りつぶす。
glb の中の画像だけを入れ替え、圧縮済みの頂点データはそのまま写す（polish.mjs と違い、再圧縮はしない）。
"""

import io
import json
import os
import struct

import numpy as np
from PIL import Image
from scipy import ndimage

ATELIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../public/atelier')
TARGETS = {'baked_Walls': 3, 'baked_Window': 2}  # 材質名: 黒い所の縁から何画素ぶんを塗り直すか（4096px・2048px のとき）
DARK = 26


def fill(im, rim):
    a = np.asarray(im.convert('RGB'))
    dark = ndimage.binary_opening(a.max(axis=2) < DARK, iterations=1)
    bad = ndimage.binary_dilation(dark, iterations=rim)
    idx = ndimage.distance_transform_edt(bad, return_distances=False, return_indices=True)
    return Image.fromarray(a[idx[0], idx[1]])


def patch(path, light):
    b = open(path, 'rb').read()
    n = struct.unpack('<I', b[12:16])[0]
    j, bin_ = json.loads(b[20 : 20 + n]), b[28 + n :]
    new = {}
    for m in j['materials']:
        if m['name'] not in TARGETS:
            continue
        t = j['textures'][m['pbrMetallicRoughness']['baseColorTexture']['index']]
        src = t.get('source', t.get('extensions', {}).get('EXT_texture_webp', {}).get('source'))
        vi = j['images'][src]['bufferView']
        v = j['bufferViews'][vi]
        o = v.get('byteOffset', 0)
        im = Image.open(io.BytesIO(bin_[o : o + v['byteLength']]))
        out = io.BytesIO()
        fill(im, max(1, TARGETS[m['name']] - light)).save(out, 'WEBP', quality=90, method=6)
        new[vi] = out.getvalue()
        print(os.path.basename(path), m['name'], im.size, v['byteLength'], '→', len(new[vi]))
    refs = []
    for vi, v in enumerate(j['bufferViews']):
        if v.get('buffer', 0) == 0:
            refs.append((v, vi))
        e = v.get('extensions', {}).get('EXT_meshopt_compression')
        if e and e.get('buffer', 0) == 0:
            refs.append((e, None))
    out = bytearray()
    for r, vi in sorted(refs, key=lambda x: x[0].get('byteOffset', 0)):
        o = r.get('byteOffset', 0)
        d = new.get(vi, bin_[o : o + r['byteLength']])
        out += b'\0' * (-len(out) % 8)
        r['byteOffset'], r['byteLength'] = len(out), len(d)
        out += d
    out += b'\0' * (-len(out) % 4)
    j['buffers'][0]['byteLength'] = len(out)
    js = json.dumps(j, separators=(',', ':'), ensure_ascii=False).encode()
    js += b' ' * (-len(js) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(out)))
        f.write(struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(out), 0x004E4942) + out)


if __name__ == '__main__':
    patch(f'{ATELIER}/interior.glb', 0)
    patch(f'{ATELIER}/interior-sm.glb', 1)
