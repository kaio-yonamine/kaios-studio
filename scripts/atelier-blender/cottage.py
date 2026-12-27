# アトリエの外観を、工芸的な木造コテージとイングリッシュガーデンとして作る（→ /tmp/blend/photo.blend）
# - 1枚ずつ厚みと反りを持つ 3D 杉シングル外壁＋自然石積みの基礎（腰回り）
# - 1枚ずつ重なる 3D 天然スレート屋根＋棟瓦＋水切り板金＋軒先の化粧垂木＋半丸雨樋と縦樋
# - 緑青を帯びた銅の縦ハゼ葺きキューポラ＋鍛鉄の風見鶏＋修復済みのドーマー妻壁
# - 割木（ほぞ穴差し込み）の左柵＋笠木・釘頭・板ごとの反りを持つ右板塀
# - 3D 乱張り石畳＋コテージ石プランター＋小花の集まりで作る紫陽花・ラベンダー・デルフィニウム・
#   斑入りギボウシ・つるアイビー＆バラ・Poly Haven CC0 のシダ・低木・苔石・草花
# 部屋の寸法（interior.py）と看板・扉の座標（config.ts）を厳密に保つ。
#   Blender -b --python cottage.py
import bpy, bmesh, math, os, random, sys

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）
import numpy as np
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import garden_path as GP

ASSETS = os.environ.get('ASSETS', os.path.expanduser('~/開発/atelier-assets/ph'))
BOTANICAL = os.environ.get('BOTANICAL', f'{WORK}/botanical')
REPO = os.environ.get('REPO', os.path.expanduser('~/開発/kaios-studio'))
HDRI = os.environ.get('HDRI', 'kloofendal_48d_partly_cloudy_puresky')
OUT = os.environ.get('OUT', f'{WORK}/photo.blend')
random.seed(21)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---------------- 寸法（Blender。three の (x, y, z) = Blender の (x, -z, y)） ----------------
# 室内の箱・扉・左の窓・看板の位置は interior.py / src/scripts/atelier/config.ts と厳密に一致させる
X0, X1 = -2.6, 2.7
YFi, YBi = -2.6, 2.0
H = 3.0
T = 0.12
XL, XR = X0 - T, X1 + T
YF, YB = YFi - T, YBi + T
CX = (X0 + X1) / 2
YM = (YF + YB) / 2
G = -0.42
DW, DH = 1.0, 2.15
DL, DR = CX - DW / 2, CX + DW / 2
WIN_Y, WIN_Z, WIN_W, WIN_H = 0.6, 1.62, 1.2, 1.55
PITCH = math.radians(40)
TANP = math.tan(PITCH)
RT = 0.13
OV = 0.36
RAKE = 0.26
RIDGE = H + 0.02 + (YM - YF) * TANP
# 看板（扉の右。Three.js の SIGN と 0.0mm で一致）
SX, SZ = DR + 0.78, 1.62
SIGN_W, SIGN_H, SIGN_R = 0.78, 0.48, 0.065
SIGN_D = 0.026
SIGN_Y = YF - 0.014
TEXT_W = 0.64

# ---------------- コレクション ----------------
def col(name, parent=None):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    p = parent or scene.collection
    if c.name not in p.children:
        p.children.link(c)
    return c


GROUPS = {g: col(g) for g in ('Front', 'Roof', 'Rest', 'Door', 'Sign', 'Yard', 'Plants', 'Ground', 'Preview')}
GROUPS['Preview'].hide_render = True


def link(o, group):
    for c in list(o.users_collection):
        c.objects.unlink(o)
    GROUPS[group].objects.link(o)
    return o


# ---------------- 質感ヘルパー ----------------
def hexc(h, a=1.0):
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (lin(r), lin(g), lin(b), a)


class NT:
    """ノードを組む小さな道具"""

    def __init__(self, m):
        self.m = m
        self.nt = m.node_tree
        self.n = self.nt.nodes
        self.l = self.nt.links

    def node(self, kind, **kw):
        nd = self.n.new(kind)
        for k, v in kw.items():
            if k.startswith('i_'):
                nd.inputs[k[2:].replace('__', ' ')].default_value = v
            else:
                setattr(nd, k, v)
        return nd

    def link(self, a, b):
        self.l.new(a, b)

    def math(self, op, a, b=None, clamp=False):
        nd = self.node('ShaderNodeMath', operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                nd.inputs[i].default_value = v
            else:
                self.link(v, nd.inputs[i])
        return nd.outputs[0]

    def vmath(self, op, a, b=None):
        nd = self.node('ShaderNodeVectorMath', operation=op)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (tuple, list)):
                nd.inputs[i].default_value = v
            else:
                self.link(v, nd.inputs[i])
        return nd.outputs[0]

    def mix(self, fac, a, b, blend='MIX'):
        nd = self.node('ShaderNodeMix', data_type='RGBA', blend_type=blend)
        for sock, v in ((nd.inputs[0], fac), (nd.inputs[6], a), (nd.inputs[7], b)):
            if isinstance(v, (int, float)):
                sock.default_value = v
            elif isinstance(v, tuple):
                sock.default_value = v
            else:
                self.link(v, sock)
        return nd.outputs[2]

    def ramp(self, fac, stops):
        nd = self.node('ShaderNodeValToRGB')
        cr = nd.color_ramp
        while len(cr.elements) < len(stops):
            cr.elements.new(0.5)
        for e, (p, c) in zip(cr.elements, stops):
            e.position = p
            e.color = hexc(c) if isinstance(c, str) else c
        self.link(fac, nd.inputs['Fac'])
        return nd.outputs['Color']

    def maprange(self, v, a, b, c=0.0, d=1.0, smooth=True):
        nd = self.node('ShaderNodeMapRange', interpolation_type='SMOOTHSTEP' if smooth else 'LINEAR')
        self.link(v, nd.inputs['Value'])
        nd.inputs['From Min'].default_value = a
        nd.inputs['From Max'].default_value = b
        nd.inputs['To Min'].default_value = c
        nd.inputs['To Max'].default_value = d
        return nd.outputs['Result']

    def xyz(self, v):
        nd = self.node('ShaderNodeSeparateXYZ')
        self.link(v, nd.inputs[0])
        return nd.outputs

    def comb(self, x, y, z):
        nd = self.node('ShaderNodeCombineXYZ')
        for i, v in enumerate((x, y, z)):
            if isinstance(v, (int, float)):
                nd.inputs[i].default_value = v
            else:
                self.link(v, nd.inputs[i])
        return nd.outputs[0]

    def noise(self, vec, scale, detail=4.0, rough=0.5, dim='3D'):
        nd = self.node('ShaderNodeTexNoise', noise_dimensions=dim)
        nd.inputs['Scale'].default_value = scale
        nd.inputs['Detail'].default_value = detail
        nd.inputs['Roughness'].default_value = rough
        if vec is not None:
            self.link(vec, nd.inputs['Vector'] if dim != '1D' else nd.inputs['W'])
        return nd.outputs['Fac']

    def voronoi(self, w=None, vec=None, scale=1.0, feature='F1', dim='1D', rand=1.0):
        nd = self.node('ShaderNodeTexVoronoi', voronoi_dimensions=dim, feature=feature)
        nd.inputs['Scale'].default_value = scale
        nd.inputs['Randomness'].default_value = rand
        if w is not None:
            self.link(w, nd.inputs['W'])
        if vec is not None:
            self.link(vec, nd.inputs['Vector'])
        return nd.outputs

    def img(self, path, vec=None, colorspace='sRGB', proj='FLAT', blend=0.2):
        nd = self.node('ShaderNodeTexImage', projection=proj)
        nd.image = bpy.data.images.load(path, check_existing=True)
        nd.image.colorspace_settings.name = colorspace
        if proj == 'BOX':
            nd.projection_blend = blend
        if vec is not None:
            self.link(vec, nd.inputs['Vector'])
        return nd

    def bump(self, height, strength, dist, normal=None):
        nd = self.node('ShaderNodeBump')
        nd.inputs['Strength'].default_value = strength
        nd.inputs['Distance'].default_value = dist
        self.link(height, nd.inputs['Height'])
        if normal is not None:
            self.link(normal, nd.inputs['Normal'])
        return nd.outputs['Normal']

    def ao(self, dist=0.14, samples=12, local=False):
        nd = self.node('ShaderNodeAmbientOcclusion', samples=samples, only_local=local)
        nd.inputs['Distance'].default_value = dist
        return nd.outputs['AO']


def new_mat(name):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    t = NT(m)
    p = t.node('ShaderNodeBsdfPrincipled')
    out = t.node('ShaderNodeOutputMaterial')
    t.link(p.outputs['BSDF'], out.inputs['Surface'])
    return m, t, p


def set_in(t, p, name, v):
    if isinstance(v, (int, float, tuple)):
        p.inputs[name].default_value = v
    else:
        t.link(v, p.inputs[name])


def plain(name, color, rough=0.5, metal=0.0, bump=0.0, bump_scale=200.0, spec=0.45, coat=0.0,
          noise_amt=0.0, noise_scale=6.0, color2=None, ao_dist=0.12, ao_str=0.35):
    m, t, p = new_mat(name)
    geo = t.node('ShaderNodeNewGeometry')
    c = hexc(color)
    if noise_amt > 0:
        n = t.noise(geo.outputs['Position'], noise_scale, 5)
        c = t.mix(t.maprange(n, 0.5 - noise_amt, 0.5 + noise_amt), hexc(color), hexc(color2 or color))
    if ao_str > 0:
        ao = t.maprange(t.ao(ao_dist), 0.15, 0.95, 1.0 - ao_str, 1.0)
        c = t.mix(1.0, c, t.comb(ao, ao, ao), 'MULTIPLY')
    set_in(t, p, 'Base Color', c)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    p.inputs['Specular IOR Level'].default_value = spec
    p.inputs['Coat Weight'].default_value = coat
    if bump > 0:
        n2 = t.noise(geo.outputs['Position'], bump_scale, 6)
        t.link(t.bump(n2, bump, 0.002), p.inputs['Normal'])
    return m


def pbr(name, tdir, scale=1.0, tint=None, tint_amt=0.0, rough=None, rough_bias=0.0, normal=1.0,
        coord='Object', blend=0.25, bright=1.0, ao_dist=0.18, ao_str=0.32, moss_z=None):
    """Poly Haven PBR 質感。AO と（任意で）地際の苔・湿りを加える"""
    m, t, p = new_mat(name)
    tc = t.node('ShaderNodeTexCoord')
    mp = t.node('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (scale, scale, scale)
    t.link(tc.outputs[coord], mp.inputs['Vector'])
    v = mp.outputs['Vector']
    d = f'{ASSETS}/tex/{tdir}'
    col = t.img(f'{d}/Diffuse.jpg', v, proj='BOX', blend=blend).outputs['Color']
    if tint is not None and tint_amt > 0:
        bw = t.node('ShaderNodeRGBToBW')
        t.link(col, bw.inputs[0])
        lum = t.math('MULTIPLY_ADD', bw.outputs[0], 1.35)
        lum.node.inputs[2].default_value = 0.35
        tinted = t.mix(1.0, t.comb(lum, lum, lum), hexc(tint), 'MULTIPLY')
        col = t.mix(tint_amt, col, tinted)
    if bright != 1.0:
        col = t.mix(1.0, col, (bright, bright, bright, 1), 'MULTIPLY')
    geo = t.node('ShaderNodeNewGeometry')
    if moss_z is not None:
        # 地際（z < moss_z）に柔らかな湿りと苔のニュアンスを乗せる
        P = t.xyz(geo.outputs['Position'])
        mn = t.noise(geo.outputs['Position'], 2.4, 5, 0.65)
        z_pert = t.math('ADD', P[2], t.math('MULTIPLY', t.math('SUBTRACT', mn, 0.5), 0.28))
        mf = t.maprange(z_pert, moss_z + 0.25, moss_z - 0.12, 0.0, 0.55)
        col = t.mix(mf, col, hexc('#445234'))
    if ao_str > 0:
        ao = t.maprange(t.ao(ao_dist), 0.15, 0.95, 1.0 - ao_str, 1.0)
        col = t.mix(1.0, col, t.comb(ao, ao, ao), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    if rough is not None:
        p.inputs['Roughness'].default_value = rough
    elif os.path.exists(f'{d}/Rough.jpg'):
        r_out = t.img(f'{d}/Rough.jpg', v, 'Non-Color', 'BOX', blend).outputs['Color']
        if rough_bias != 0.0:
            r_out = t.math('ADD', r_out, rough_bias, clamp=True)
        t.link(r_out, p.inputs['Roughness'])
    if normal > 0 and os.path.exists(f'{d}/nor_gl.jpg'):
        nm = t.node('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = normal
        t.link(t.img(f'{d}/nor_gl.jpg', v, 'Non-Color', 'BOX', blend).outputs['Color'], nm.inputs['Color'])
        t.link(nm.outputs['Normal'], p.inputs['Normal'])
    return m


def weathered_cedar_shingle_mat():
    """1 枚ごとに色の違う杉板。色は頂点色 piece_tint（蜂蜜色〜銀灰）で決め、写真の質感からは木目の明暗だけをもらう"""
    m, t, p = new_mat('shingle_3d')
    uv = t.node('ShaderNodeUVMap', uv_map='UVMap')
    d_ced = f'{ASSETS}/tex/japanese_cedar_planks'
    d_wth = f'{ASSETS}/tex/weathered_planks'
    c_ced = t.img(f'{d_ced}/Diffuse.jpg', uv.outputs['UV']).outputs['Color']
    c_wth = t.img(f'{d_wth}/Diffuse.jpg', uv.outputs['UV']).outputs['Color']
    wood = t.mix(0.55, c_ced, c_wth)
    bw = t.node('ShaderNodeRGBToBW')
    t.link(wood, bw.inputs[0])
    k = t.maprange(bw.outputs[0], 0.03, 0.42, 0.52, 1.34, smooth=False)
    attr = t.node('ShaderNodeAttribute', attribute_name='piece_tint')
    col = t.mix(1.0, attr.outputs['Color'], t.comb(k, k, k), 'MULTIPLY')
    col = t.mix(0.18, col, wood)
    geo = t.node('ShaderNodeNewGeometry')
    P = t.xyz(geo.outputs['Position'])
    # 雨だれ（縦に長い）と、足元の湿り・軒下の陰り
    drip = t.noise(t.comb(t.math('MULTIPLY', P[0], 5.0), t.math('MULTIPLY', P[1], 5.0), t.math('MULTIPLY', P[2], 0.5)), 1.0, 4, 0.6)
    col = t.mix(t.maprange(drip, 0.52, 0.78, 0.0, 0.34), col, hexc('#5b4d40'))
    wet = t.math('ADD', P[2], t.math('MULTIPLY', t.math('SUBTRACT', t.noise(geo.outputs['Position'], 3.0, 4, 0.6), 0.5), 0.5))
    col = t.mix(t.maprange(wet, 0.42, -0.16, 0.0, 0.55), col, hexc('#4d4437'))
    sh = t.maprange(P[2], 2.25, 2.95, 1.0, 0.80)
    col = t.mix(1.0, col, t.comb(sh, sh, sh), 'MULTIPLY')
    ao = t.maprange(t.ao(0.05, samples=16), 0.12, 0.92, 0.36, 1.0)
    col = t.mix(1.0, col, t.comb(ao, ao, ao), 'MULTIPLY')
    streak = t.noise(t.comb(t.math('MULTIPLY', P[0], 130.0), t.math('MULTIPLY', P[1], 130.0), t.math('MULTIPLY', P[2], 5.0)), 1.0, 4, 0.65)
    sk = t.maprange(streak, 0.3, 0.7, 0.78, 1.12)
    col = t.mix(1.0, col, t.comb(sk, sk, sk), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    r_ced = t.img(f'{d_ced}/Rough.jpg', uv.outputs['UV'], 'Non-Color').outputs['Color']
    t.link(t.maprange(r_ced, 0.0, 1.0, 0.70, 0.94), p.inputs['Roughness'])
    p.inputs['Specular IOR Level'].default_value = 0.26
    nm = t.node('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = 0.85
    t.link(t.img(f'{d_ced}/nor_gl.jpg', uv.outputs['UV'], 'Non-Color').outputs['Color'], nm.inputs['Color'])
    grain = t.noise(t.comb(t.math('MULTIPLY', P[0], 60.0), t.math('MULTIPLY', P[1], 60.0), t.math('MULTIPLY', P[2], 6.0)), 1.0, 5, 0.6)
    t.link(t.bump(grain, 0.5, 0.004, normal=nm.outputs['Normal']), p.inputs['Normal'])
    return m


def slate_roof_mat():
    """実形状 3D 天然スレート屋根: 1枚の天然スレート石肌（微小タイル模様が出ない連続岩肌＋深い青灰＋苔）"""
    m, t, p = new_mat('slate_roof')
    geo = t.node('ShaderNodeNewGeometry')
    tc = t.node('ShaderNodeTexCoord')
    mp = t.node('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (0.45, 0.45, 0.45)
    t.link(tc.outputs['Object'], mp.inputs['Vector'])
    # roof_slates_02 のタイル目地が二重に出ないよう、連続岩肌の white_plaster_rough_01＋層状スレート剥離ノイズを使う
    d = f'{ASSETS}/tex/white_plaster_rough_01'
    rock = t.img(f'{d}/Diffuse.jpg', mp.outputs['Vector'], proj='BOX', blend=0.25).outputs['Color']
    # スレート特有の深いブルーチャコールへ色調変換
    bw = t.node('ShaderNodeRGBToBW')
    t.link(rock, bw.inputs[0])
    slate_base = t.ramp(bw.outputs[0], [(0.2, '#2c3138'), (0.55, '#4a525b'), (0.85, '#69717a')])
    attr = t.node('ShaderNodeAttribute', attribute_name='piece_tint')
    col = t.mix(0.95, slate_base, t.mix(1.0, slate_base, attr.outputs['Color'], 'MULTIPLY'))

    # 層状の鉱物すじと控えめな地衣類・苔
    cleav = t.noise(t.comb(t.math('MULTIPLY', t.xyz(geo.outputs['Position'])[0], 14.0),
                           t.math('MULTIPLY', t.xyz(geo.outputs['Position'])[1], 4.5),
                           t.math('MULTIPLY', t.xyz(geo.outputs['Position'])[2], 4.5)), 1.0, 5, 0.65)
    col = t.mix(t.maprange(cleav, 0.35, 0.72, 0.0, 0.25), col, hexc('#22262b'))
    lichen = t.noise(geo.outputs['Position'], 1.8, 5, 0.65)
    col = t.mix(t.maprange(lichen, 0.60, 0.80, 0.0, 0.35), col, hexc('#6a725c'))
    # 苔: 瓦の重なりの隙間と、軒に近い低い所・所々のまとまりに
    zz = t.xyz(geo.outputs['Position'])[2]
    gap = t.maprange(t.ao(0.05, samples=12), 0.75, 0.35, 0.0, 1.0)
    patch = t.maprange(t.noise(geo.outputs['Position'], 1.1, 4, 0.6), 0.48, 0.66, 0.0, 1.0)
    low = t.math('MAXIMUM', t.maprange(zz, 4.4, 2.8, 0.2, 0.8), t.maprange(zz, 4.55, 4.95, 0.0, 1.1))
    fine = t.maprange(t.noise(geo.outputs['Position'], 34.0, 5, 0.7), 0.42, 0.58, 0.0, 1.0)
    mossf = t.math('MULTIPLY', t.math('MULTIPLY', t.math('MAXIMUM', gap, t.math('MULTIPLY', patch, 0.55)), low), fine)
    col = t.mix(t.math('MULTIPLY', mossf, 0.8), col, t.mix(fine, hexc('#3c4a25'), hexc('#667338')))
    ao = t.maprange(t.ao(0.10, samples=16), 0.15, 0.92, 0.46, 1.0)
    col = t.mix(1.0, col, t.comb(ao, ao, ao), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)

    p.inputs['Roughness'].default_value = 0.72
    p.inputs['Specular IOR Level'].default_value = 0.34
    nm = t.node('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = 0.65
    t.link(t.img(f'{d}/nor_gl.jpg', mp.outputs['Vector'], 'Non-Color', 'BOX', 0.25).outputs['Color'], nm.inputs['Color'])
    t.link(t.bump(cleav, 0.22, 0.004, normal=nm.outputs['Normal']), p.inputs['Normal'])
    return m


def painted_trim_mat(name='trim', base='#ede8dc', shade='#dcd5c6', rough=0.52, thin_col='#a3967f'):
    """手塗り木製トリム: 真っ白なプラスチックではなく、温かみのある生成り塗装・微かな刷毛目・接合部の陰影"""
    m, t, p = new_mat(name)
    geo = t.node('ShaderNodeNewGeometry')
    n_mac = t.noise(geo.outputs['Position'], 2.2, 4, 0.55)
    col = t.mix(t.maprange(n_mac, 0.3, 0.72, 0.0, 0.9), hexc(base), hexc(shade))
    Pb = t.xyz(geo.outputs['Position'])
    # 刷毛の筋（縦に長い）と、塗り重ねの薄い所から透ける下地
    streak = t.noise(t.comb(t.math('MULTIPLY', Pb[0], 21.0), t.math('MULTIPLY', Pb[1], 21.0), t.math('MULTIPLY', Pb[2], 2.2)), 1.0, 5, 0.62)
    k_ = t.maprange(streak, 0.32, 0.7, 0.93, 1.03)
    col = t.mix(1.0, col, t.comb(k_, k_, k_), 'MULTIPLY')
    thin = t.math('MULTIPLY', t.maprange(streak, 0.62, 0.74, 0.0, 0.55), t.maprange(n_mac, 0.52, 0.66, 0.0, 1.0))
    col = t.mix(thin, col, hexc(thin_col))
    ao = t.maprange(t.ao(0.12, samples=14), 0.15, 0.94, 0.58, 1.0)
    col = t.mix(1.0, col, t.comb(ao, ao, ao), 'MULTIPLY')
    cav = t.maprange(t.ao(0.022, samples=12), 0.35, 0.95, 0.0, 1.0)  # 継ぎ目・くぼみの埃
    col = t.mix(cav, t.mix(1.0, col, hexc('#8d8069'), 'MULTIPLY'), col)
    # 軒まわりの長い板は 1.83m ごとに継ぐ（細い目地）
    fr = t.math('ABSOLUTE', t.math('SUBTRACT', t.math('FRACT', t.math('ADD', t.math('DIVIDE', Pb[0], 1.83), 0.31)), 0.5))
    seam = t.math('MULTIPLY', t.math('LESS_THAN', fr, 0.0011), t.math('GREATER_THAN', Pb[2], 2.62))
    col = t.mix(t.math('MULTIPLY', seam, 0.75), col, hexc('#4a4236'))
    # 地際（水切り下端）のわずかな泥跳ね
    P = t.xyz(geo.outputs['Position'])
    dirt = t.maprange(P[2], -0.18, -0.35, 0.0, 0.25)
    col = t.mix(dirt, col, hexc('#7b7060'))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = 0.35
    p.inputs['Coat Weight'].default_value = 0.08
    # 微細な木目と塗装むら
    grain = t.noise(t.comb(t.math('MULTIPLY', P[0], 18.0), t.math('MULTIPLY', P[1], 18.0), t.math('MULTIPLY', P[2], 90.0)), 1.0, 5, 0.6)
    t.link(t.bump(grain, 0.14, 0.002), p.inputs['Normal'])
    return m


def copper_patina_mat():
    """歳月を経た銅屋根: 温かな赤銅色に、ハゼの窪みと縁から淡い緑青（ろくしょう）が差す"""
    m, t, p = new_mat('copper_patina')
    geo = t.node('ShaderNodeNewGeometry')
    n1 = t.noise(geo.outputs['Position'], 3.5, 6, 0.65)
    n2 = t.noise(geo.outputs['Position'], 14.0, 4, 0.6)
    copper = t.mix(t.maprange(n1, 0.3, 0.75, 0.0, 1.0), hexc('#7b4a2e'), hexc('#9e6442'))
    ao = t.ao(0.12, samples=12)
    # 窪みと上部寄りに緑青（patina）
    pat_f = t.math('MULTIPLY', t.maprange(ao, 0.92, 0.45, 0.0, 0.85), t.maprange(n2, 0.32, 0.68, 0.25, 1.0))
    pat_f = t.math('MAXIMUM', pat_f, t.maprange(n1, 0.62, 0.82, 0.0, 0.55))
    col = t.mix(pat_f, copper, hexc('#5e8574'))
    set_in(t, p, 'Base Color', col)
    t.link(t.maprange(pat_f, 0.0, 0.8, 0.88, 0.22), p.inputs['Metallic'])
    t.link(t.maprange(pat_f, 0.0, 0.8, 0.36, 0.76), p.inputs['Roughness'])
    t.link(t.bump(n2, 0.08, 0.002), p.inputs['Normal'])
    return m


def split_rail_mat():
    """手割り丸太柵: UVMap（丸太の長手方向＝V）に沿って樹皮と風化木目を流す。地際は自然な苔と湿り"""
    m, t, p = new_mat('split_rail_wood')
    uv = t.node('ShaderNodeUVMap', uv_map='UVMap')
    mp = t.node('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1.0, 1.0, 1.0)
    t.link(uv.outputs['UV'], mp.inputs['Vector'])
    v = mp.outputs['Vector']
    d_b = f'{ASSETS}/tex/bark_brown_02'
    d_w = f'{ASSETS}/tex/weathered_planks'
    c_b = t.img(f'{d_b}/Diffuse.jpg', v).outputs['Color']
    c_w = t.img(f'{d_w}/Diffuse.jpg', v).outputs['Color']
    geo = t.node('ShaderNodeNewGeometry')
    n_mix = t.noise(geo.outputs['Position'], 2.2, 4, 0.6)
    col = t.mix(t.maprange(n_mix, 0.25, 0.75, 0.42, 0.82), c_b, c_w)
    col = t.mix(0.32, col, hexc('#857b6d'))
    # 地際の湿りと苔
    P = t.xyz(geo.outputs['Position'])
    mn = t.noise(geo.outputs['Position'], 4.2, 5, 0.65)
    z_m = t.math('ADD', P[2], t.math('MULTIPLY', t.math('SUBTRACT', mn, 0.5), 0.22))
    mf = t.maprange(z_m, G + 0.30, G - 0.02, 0.0, 0.62)
    col = t.mix(mf, col, hexc('#485836'))
    ao = t.maprange(t.ao(0.16, samples=14), 0.15, 0.92, 0.50, 1.0)
    col = t.mix(1.0, col, t.comb(ao, ao, ao), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.88
    p.inputs['Specular IOR Level'].default_value = 0.24
    nm = t.node('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = 0.95
    t.link(t.img(f'{d_b}/nor_gl.jpg', v, 'Non-Color').outputs['Color'], nm.inputs['Color'])
    t.link(nm.outputs['Normal'], p.inputs['Normal'])
    return m


def board_fence_mat():
    """右側の経年木板塀: Poly Haven old_planks_02＋weathered_planks＋板ごとの色幅＋地際の苔"""
    m, t, p = new_mat('board_fence_wood')
    uv = t.node('ShaderNodeUVMap', uv_map='UVMap')
    d_o = f'{ASSETS}/tex/old_planks_02'
    d_w = f'{ASSETS}/tex/weathered_planks'
    col = t.mix(0.45, t.img(f'{d_o}/Diffuse.jpg', uv.outputs['UV']).outputs['Color'],
                t.img(f'{d_w}/Diffuse.jpg', uv.outputs['UV']).outputs['Color'])
    attr = t.node('ShaderNodeAttribute', attribute_name='piece_tint')
    col = t.mix(0.60, col, t.mix(1.0, col, attr.outputs['Color'], 'MULTIPLY'))
    geo = t.node('ShaderNodeNewGeometry')
    P = t.xyz(geo.outputs['Position'])
    mn = t.noise(geo.outputs['Position'], 3.2, 5, 0.65)
    z_m = t.math('ADD', P[2], t.math('MULTIPLY', t.math('SUBTRACT', mn, 0.5), 0.25))
    mf = t.maprange(z_m, G + 0.38, G + 0.0, 0.0, 0.58)
    col = t.mix(mf, col, hexc('#465434'))
    ao = t.maprange(t.ao(0.14, samples=12), 0.15, 0.94, 0.58, 1.0)
    col = t.mix(1.0, col, t.comb(ao, ao, ao), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    t.link(t.maprange(t.img(f'{d_o}/Rough.jpg', uv.outputs['UV'], 'Non-Color').outputs['Color'], 0.0, 1.0, 0.72, 0.94), p.inputs['Roughness'])
    nm = t.node('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = 0.95
    t.link(t.img(f'{d_o}/nor_gl.jpg', uv.outputs['UV'], 'Non-Color').outputs['Color'], nm.inputs['Color'])
    t.link(nm.outputs['Normal'], p.inputs['Normal'])
    return m


def flagstone_mat():
    """3D 乱張り石畳: 明るく温かなコッツウォルズ砂岩・灰石の色味（目地際にほのかな苔）"""
    m, t, p = new_mat('flagstone')
    tc = t.node('ShaderNodeTexCoord')
    mp = t.node('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (0.58, 0.58, 0.58)
    t.link(tc.outputs['Object'], mp.inputs['Vector'])
    v = mp.outputs['Vector']
    d = f'{ASSETS}/tex/white_plaster_rough_01'
    geo_ = t.node('ShaderNodeNewGeometry')
    f_ = t.math('ADD', t.math('MULTIPLY', t.noise(geo_.outputs['Position'], 7.0, 8, 0.68), 0.7), t.math('MULTIPLY', t.noise(geo_.outputs['Position'], 70.0, 5, 0.7), 0.3))
    col = t.ramp(f_, [(0.32, '#6d6353'), (0.5, '#998d7a'), (0.68, '#bbae97')])
    attr = t.node('ShaderNodeAttribute', attribute_name='piece_tint')
    col = t.mix(0.60, col, t.mix(1.0, col, attr.outputs['Color'], 'MULTIPLY'))
    geo = t.node('ShaderNodeNewGeometry')
    mn = t.noise(geo.outputs['Position'], 2.4, 4, 0.6)
    ao = t.ao(0.10, samples=12)
    edge_moss = t.math('MULTIPLY', t.maprange(ao, 0.82, 0.42, 0.0, 0.52), t.maprange(mn, 0.44, 0.72, 0.0, 1.0))
    col = t.mix(edge_moss, col, hexc('#4d6036'))
    ao_d = t.maprange(ao, 0.15, 0.94, 0.58, 1.0)
    col = t.mix(1.0, col, t.comb(ao_d, ao_d, ao_d), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.84
    nm = t.node('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = 0.6
    t.link(t.img(f'{d}/nor_gl.jpg', v, 'Non-Color', 'BOX', 0.25).outputs['Color'], nm.inputs['Color'])
    t.link(t.bump(f_, 0.75, 0.018, normal=nm.outputs['Normal']), p.inputs['Normal'])
    return m


def joint_mat():
    """石畳の目地: 湿った砂に、苔が半分ほど広がる"""
    m, t, p = new_mat('joint_sand')
    geo = t.node('ShaderNodeNewGeometry')
    v = geo.outputs['Position']
    col = t.mix(t.maprange(t.noise(v, 90.0, 4, 0.7), 0.3, 0.7, 0.0, 1.0), hexc('#71664f'), hexc('#998b70'))
    moss = t.maprange(t.noise(v, 3.2, 5, 0.65), 0.36, 0.54, 0.0, 0.92)
    col = t.mix(moss, col, t.mix(t.noise(v, 60.0, 3, 0.6), hexc('#46582c'), hexc('#7d8f4c')))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.95
    p.inputs['Specular IOR Level'].default_value = 0.15
    t.link(t.bump(t.noise(v, 160.0, 4, 0.7), 0.7, 0.004), p.inputs['Normal'])
    return m


def pebble_mat():
    m, t, p = new_mat('pebble')
    attr = t.node('ShaderNodeAttribute', attribute_name='piece_tint')
    n = t.noise(t.node('ShaderNodeNewGeometry').outputs['Position'], 120.0, 3, 0.6)
    k = t.maprange(n, 0.3, 0.7, 0.82, 1.12)
    set_in(t, p, 'Base Color', t.mix(1.0, attr.outputs['Color'], t.comb(k, k, k), 'MULTIPLY'))
    p.inputs['Roughness'].default_value = 0.8
    return m


def lawn_mat():
    """芝生: leafy_grass 2K PBR に大きな草原の濃淡・日なたの黄緑・木陰の深い緑を混ぜ、平板な緑面をなくす"""
    m, t, p = new_mat('lawn')
    tc = t.node('ShaderNodeTexCoord')
    mp = t.node('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (0.48, 0.48, 0.48)
    t.link(tc.outputs['Object'], mp.inputs['Vector'])
    v = mp.outputs['Vector']
    d1 = f'{ASSETS}/tex/leafy_grass'
    d2 = f'{ASSETS}/tex/sparse_grass'
    c1 = t.img(f'{d1}/Diffuse.jpg', v, proj='BOX', blend=0.25).outputs['Color']
    c2 = t.img(f'{d2}/Diffuse.jpg', v, proj='BOX', blend=0.25).outputs['Color']
    geo = t.node('ShaderNodeNewGeometry')
    patch = t.noise(geo.outputs['Position'], 0.22, 4, 0.6)
    col = t.mix(t.maprange(patch, 0.35, 0.72, 0.0, 0.55), c1, c2)
    # 草原らしい自然な色むら（深緑〜柔らかな枯草色）
    n_col = t.noise(geo.outputs['Position'], 0.09, 3, 0.5)
    col = t.mix(t.maprange(n_col, 0.3, 0.75, 0.25, 0.60), col, hexc('#587a35'))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.88
    p.inputs['Specular IOR Level'].default_value = 0.22
    nm = t.node('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = 0.9
    t.link(t.img(f'{d1}/nor_gl.jpg', v, 'Non-Color', 'BOX', 0.25).outputs['Color'], nm.inputs['Color'])
    t.link(nm.outputs['Normal'], p.inputs['Normal'])
    return m


def glass(name='glass', clear=False):
    m, t, p = new_mat(name)
    p.inputs['Base Color'].default_value = (0.02, 0.028, 0.032, 1) if not clear else (0.94, 0.92, 0.88, 1)
    p.inputs['Roughness'].default_value = 0.035 if not clear else 0.10
    p.inputs['Specular IOR Level'].default_value = 1.0
    p.inputs['Coat Weight'].default_value = 0.65
    if clear:
        p.inputs['Transmission Weight'].default_value = 1.0
        p.inputs['IOR'].default_value = 1.45
    return m


def win_inside_mat():
    """窓の奥の暗い室内: 上は暗く、下へ向かって部屋の灯りがほのかに回る。桟の影が落ちて見えるよう、真っ黒にはしない"""
    m, t, p = new_mat('win_inside')
    tc = t.node('ShaderNodeTexCoord')
    g = t.xyz(tc.outputs['Generated'])
    n = t.noise(tc.outputs['Object'], 3.0, 3, 0.5)
    k = t.math('ADD', t.maprange(g[2], 0.0, 1.0, 0.62, 0.0), t.maprange(n, 0.3, 0.7, -0.1, 0.18))
    col = t.mix(t.maprange(k, 0.0, 0.8, 0.0, 1.0), hexc('#0b0c0e'), hexc('#33281d'))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.9
    p.inputs['Specular IOR Level'].default_value = 0.1
    t.link(col, p.inputs['Emission Color'])
    p.inputs['Emission Strength'].default_value = 0.12
    return m


def glass_quad(corners):
    """サイトで空と森を映す窓ガラス 1 枚（焼き込まない。角は外から見て左下から反時計回り）"""
    me = bpy.data.meshes.new('glass_pane')
    me.from_pydata([tuple(c) for c in corners], [], [(0, 1, 2, 3)])
    o = bpy.data.objects.new('glass_pane', me)
    col('Glass').objects.link(o)
    o.hide_render = True
    return o


def emit(name, color, strength):
    m, t, p = new_mat(name)
    p.inputs['Base Color'].default_value = hexc(color)
    p.inputs['Emission Color'].default_value = hexc(color)
    p.inputs['Emission Strength'].default_value = strength
    return m


def botanical_img_mat(name, fname, rough=0.48, sss=0.22, tint_attr=None, bright=1.0, tint_amt=0.45, glow=0.0):
    """高精細アルファ付き葉・花弁マテリアル（botanical_textures.py が生成した PNG を使用）"""
    m, t, p = new_mat(name)
    uv = t.node('ShaderNodeUVMap', uv_map='UVMap')
    tx = t.img(f'{BOTANICAL}/{fname}', uv.outputs['UV'])
    col = tx.outputs['Color']
    if tint_attr:
        attr = t.node('ShaderNodeAttribute', attribute_name=tint_attr)
        col = t.mix(tint_amt, col, t.mix(1.0, col, attr.outputs['Color'], 'MULTIPLY'))
    if bright != 1.0:
        col = t.mix(1.0, col, (bright, bright, bright * 0.8, 1), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    t.link(tx.outputs['Alpha'], p.inputs['Alpha'])
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = 0.35
    p.inputs['Subsurface Weight'].default_value = sss
    p.inputs['Subsurface Scale'].default_value = 0.008
    if glow:  # 薄い花びらを透ける光
        t.link(col, p.inputs['Emission Color'])
        p.inputs['Emission Strength'].default_value = glow
    m.use_backface_culling = False
    return m


def sign_face_image():
    """看板の表の画像: クリーム色の板に、角の欠けた形に沿う細い焦げ茶の線（文字はサイト側で描く）"""
    px_per_m = 2400
    w, h = int(SIGN_W * px_per_m), int(SIGN_H * px_per_m)
    ys, xs = np.mgrid[0:h, 0:w]
    x = (xs + 0.5) / px_per_m - SIGN_W / 2
    y = (ys + 0.5) / px_per_m - SIGN_H / 2

    def sdf(inset):
        hw, hh = SIGN_W / 2 - inset, SIGN_H / 2 - inset
        dx, dy = np.abs(x) - hw, np.abs(y) - hh
        rect = np.maximum(dx, dy)
        cx, cy = np.abs(x) - (SIGN_W / 2), np.abs(y) - (SIGN_H / 2)
        circ = (SIGN_R + inset) - np.sqrt(cx * cx + cy * cy)
        return np.maximum(rect, circ)

    rng = np.random.default_rng(3)
    base = np.array(hexc('#efe6d0')[:3])
    img = np.ones((h, w, 3)) * base
    lo = rng.random((h // 40 + 2, w // 40 + 2))
    blot = np.kron(lo, np.ones((40, 40)))[:h, :w]
    k = 9
    for _ in range(2):
        blot = (blot + np.roll(blot, k, 0) + np.roll(blot, -k, 0) + np.roll(blot, k, 1) + np.roll(blot, -k, 1)) / 5
    streak = rng.random((h, 1)) * 0.5 + 0.5
    streak = (streak + np.roll(streak, 1, 0) + np.roll(streak, -1, 0)) / 3
    img *= (0.975 + 0.04 * (blot[..., None] - 0.5) + 0.012 * (streak[..., None] - 0.5))
    line = np.abs(sdf(0.024)) < 0.0026
    soft = np.clip(1 - (np.abs(sdf(0.024)) - 0.0026) / 0.0008, 0, 1)
    ink = np.array(hexc('#3b2b21')[:3])
    a = np.where(line, 1.0, soft)[..., None]
    img = img * (1 - a) + ink * a
    edge = np.clip(-sdf(0.0) / 0.01, 0, 1)[..., None]
    img *= 0.88 + 0.12 * edge
    rgba = np.concatenate([img, np.ones((h, w, 1))], -1)[::-1]
    im = bpy.data.images.new('sign_face', w, h, alpha=False, float_buffer=True)
    im.colorspace_settings.name = 'Linear Rec.709'
    im.pixels.foreach_set(rgba.astype(np.float32).ravel())
    im.pack()
    return im


def sign_mat():
    m, t, p = new_mat('sign_face')
    im = sign_face_image()
    uv = t.node('ShaderNodeUVMap', uv_map='UVMap')
    tx = t.node('ShaderNodeTexImage')
    tx.image = im
    tx.interpolation = 'Cubic'
    t.link(uv.outputs['UV'], tx.inputs['Vector'])
    t.link(tx.outputs['Color'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.42
    p.inputs['Coat Weight'].default_value = 0.18
    geo = t.node('ShaderNodeNewGeometry')
    t.link(t.bump(t.noise(geo.outputs['Position'], 400.0, 4), 0.04, 0.001), p.inputs['Normal'])
    return m


M = {
    'wall_core': plain('wall_core', '#2c2219', 0.95, ao_str=0.2),  # 杉板の隙間の奥に見える暗い下地
    'shingle': weathered_cedar_shingle_mat(),
    'slate': slate_roof_mat(),
    'trim': painted_trim_mat('trim', '#ddd6c6', '#c6bca8', 0.55),
    'door': painted_trim_mat('door_paint', '#2c4a3a', '#223b2e', 0.34, thin_col='#4d6350'),
    'door_groove': plain('door_groove', '#101d17', 0.6, ao_str=0.6, ao_dist=0.03),
    'shutter': painted_trim_mat('shutter_paint', '#31503f', '#264233', 0.46, thin_col='#5a6c58'),
    'brass_ext': plain('brass_ext', '#c39a4e', 0.30, metal=0.72, noise_amt=0.3, noise_scale=30, color2='#8f6a30', ao_dist=0.04, ao_str=0.5),
    'transom_in': emit('transom_in', '#4a3420', 0.9),
    'glass': glass(),
    'win_inside': win_inside_mat(),
    'joint_sand': joint_mat(),
    'pebble': pebble_mat(),
    'clear': glass('clear_glass', clear=True),
    'zinc': plain('zinc_metal', '#282b2e', 0.44, metal=0.82, noise_amt=0.22, noise_scale=22, color2='#3a3e42', ao_dist=0.12, ao_str=0.4),
    'black': plain('black_metal', '#181818', 0.42, metal=0.78, noise_amt=0.2, noise_scale=35, color2='#282624', ao_dist=0.1, ao_str=0.35),
    'copper': copper_patina_mat(),
    'bronze': plain('bronze', '#4d3b2b', 0.36, metal=0.86, noise_amt=0.3, noise_scale=28, color2='#6b543e', ao_dist=0.08, ao_str=0.4),
    'stone_planter': pbr('stone_planter', 'white_plaster_rough_01', 1.4, '#6d6960', 0.72, rough=0.82, normal=0.75, ao_dist=0.14, ao_str=0.48, moss_z=G + 0.18),
    'stone_wall': pbr('stone_wall', 'mossy_stone_wall', 0.78, '#958f82', 0.28, normal=1.1, ao_dist=0.18, ao_str=0.42, moss_z=G + 0.22),
    'soil': pbr('soil', 'leaves_forest_ground', 1.8, '#36281c', 0.55, rough=0.96, normal=0.9),
    'mulch': pbr('mulch', 'leaves_forest_ground', 0.75, '#4c3927', 0.30, rough=0.95, normal=1.0, ao_dist=0.22, ao_str=0.40),
    'bulb': emit('bulb', '#ffd394', 20.0),
    'steps': pbr('steps', 'old_planks_02', 0.9, '#9f7d58', 0.42, normal=0.9, bright=0.92, ao_dist=0.16, ao_str=0.40),
    'split_rail': split_rail_mat(),
    'board_fence': board_fence_mat(),
    'lawn': lawn_mat(),
    'flagstone': flagstone_mat(),
    'sign_face': sign_mat(),
    'sign_edge': plain('sign_edge', '#3a2b20', 0.5),
    'ink': plain('vane_black', '#141414', 0.45, metal=0.72),
    # 植物用（高精細アルファテクスチャ＋頂点色ライティング対応）
    'hyd_leaf': botanical_img_mat('hyd_leaf', 'hydrangea_leaf.png', rough=0.44, sss=0.18, tint_attr='leaf_tint'),
    'hyd_floret': botanical_img_mat('hyd_floret', 'hydrangea_floret.png', rough=0.58, sss=0.35, tint_attr='leaf_tint', glow=0.14),
    'floret': botanical_img_mat('floret', 'hydrangea_floret.png', rough=0.6, sss=0.3, tint_attr='leaf_tint', tint_amt=1.0, glow=0.10),
    'small_leaf': plain('small_leaf', '#4f7038', 0.62, noise_amt=0.25, noise_scale=14, color2='#7c9450', ao_str=0.35),
    'thyme': plain('thyme', '#5a6d35', 0.8, noise_amt=0.3, noise_scale=30, color2='#83904e', ao_str=0.4),
    'hosta_leaf': botanical_img_mat('hosta_leaf', 'hosta_leaf.png', rough=0.42, sss=0.16, tint_attr='leaf_tint'),
    'ivy_leaf': botanical_img_mat('ivy_leaf', 'ivy_leaf.png', rough=0.36, sss=0.12, tint_attr='leaf_tint', bright=1.7),
    'rose_bloom': botanical_img_mat('rose_bloom', 'rose_bloom.png', rough=0.55, sss=0.32, tint_attr='leaf_tint'),
    'delph_flower': botanical_img_mat('delph_flower', 'delphinium_flower.png', rough=0.55, sss=0.30, tint_attr='leaf_tint'),
    'stem_green': plain('stem_green', '#3f5a30', 0.68, bump=0.12, bump_scale=120, ao_str=0.35),
    'woody_stem': plain('woody_stem', '#544332', 0.85, bump=0.25, bump_scale=100, ao_str=0.40),
    'lav_leaf': plain('lav_leaf', '#6f8468', 0.72, noise_amt=0.15, noise_scale=40, color2='#889c80', ao_str=0.35),
    'lav_bloom': plain('lav_bloom', '#7962a8', 0.62, noise_amt=0.22, noise_scale=80, color2='#9b84c8', ao_str=0.32),
    'grass_blade': plain('grass_blade', '#5f7a34', 0.7, noise_amt=0.2, noise_scale=9, color2='#8a9450', ao_str=0.3),
    'bench_wood': pbr('bench_wood', 'weathered_planks', 1.5, '#8d7c66', 0.45, normal=0.9, ao_dist=0.08, ao_str=0.5),
    'tin': plain('tin', '#8c908f', 0.42, metal=0.75, noise_amt=0.2, noise_scale=30, color2='#6d706d', ao_dist=0.06, ao_str=0.45),
    'log_bark': pbr('log_bark', 'bark_brown_02', 1.6, '#7a6550', 0.35, normal=1.0, ao_dist=0.08, ao_str=0.6),
    'log_cut': plain('log_cut', '#c09a6a', 0.85, bump=0.3, bump_scale=160, noise_amt=0.22, noise_scale=45, color2='#94703f', ao_dist=0.06, ao_str=0.6),
    'box_leaf': plain('box_leaf', '#2d5224', 0.50, noise_amt=0.18, noise_scale=35, color2='#446e34', ao_str=0.42),
}


# ---------------- 形状ヘルパー ----------------
def mesh_obj(name, bm, mats, group):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for mm in mats:
        me.materials.append(M[mm] if isinstance(mm, str) else mm)
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    return link(o, group)


def box(name, x0, x1, y0, y1, z0, z1, mat, group='Front', bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x = (x0 + x1) / 2 + v.co.x * abs(x1 - x0)
        v.co.y = (y0 + y1) / 2 + v.co.y * abs(y1 - y0)
        v.co.z = (z0 + z1) / 2 + v.co.z * abs(z1 - z0)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=2, affect='EDGES', profile=0.5)
    return mesh_obj(name, bm, [mat], group)


def prism(name, pts, z0, z1, mat, group, axis='z'):
    bm = bmesh.new()
    if axis == 'z':
        vs = [bm.verts.new((x, y, z0)) for x, y in pts]
    else:
        vs = [bm.verts.new((x, z0, y)) for x, y in pts]
    f = bm.faces.new(vs)
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in r['geom']:
        if isinstance(v, bmesh.types.BMVert):
            if axis == 'z':
                v.co.z = z1
            else:
                v.co.y = z1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(name, bm, [mat], group)


def cyl(name, x, y, z, r, depth, mat, group, verts=24, r2=None, rot=None, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=depth)
    if rot is not None:
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(rot[1], 3, rot[0]))
    bmesh.ops.translate(bm, verts=bm.verts, vec=(x, y, z))
    if smooth:
        for f in bm.faces:
            f.smooth = True
    return mesh_obj(name, bm, [mat], group)


def sphere(name, x, y, z, r, mat, group, sub=2, scale=(1, 1, 1)):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    for v in bm.verts:
        v.co = Vector((v.co.x * scale[0] + x, v.co.y * scale[1] + y, v.co.z * scale[2] + z))
    for f in bm.faces:
        f.smooth = True
    return mesh_obj(name, bm, [mat], group)


def join(objs, name):
    objs = [o for o in objs if o is not None]
    if len(objs) == 1:
        objs[0].name = name
        return objs[0]
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = name
    return o


def tube(name, pts, r, mat, group, res=6):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = r
    cu.bevel_resolution = res
    sp = cu.splines.new('BEZIER')
    sp.bezier_points.add(len(pts) - 1)
    for bp, p in zip(sp.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = 'AUTO'
    o = bpy.data.objects.new(name, cu)
    scene.collection.objects.link(o)
    o.data.materials.append(M[mat])
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    bpy.data.objects.remove(o)
    mo = bpy.data.objects.new(name, me)
    scene.collection.objects.link(mo)
    return link(mo, group)


def swap_xy(o):
    me = o.data
    for v in me.vertices:
        a, b, c = v.co
        v.co = Vector((b, a, c))
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return o


# ================= 1. 外壁（下地＋1枚ずつ厚みと反りを持つ 3D 杉シングル） =================
ZW0 = -0.14  # 外壁の下端（自然石基礎の上の水切り位置）
ZF = 2.84    # 外壁の上端（幕板の下）


def wall_pieces(name, rects, axis, plane0, plane1, group, mat='wall_core'):
    objs = []
    for i, (a0, a1, z0, z1) in enumerate(rects):
        if axis == 'x':
            objs.append(box(f'{name}{i}', a0, a1, plane0, plane1, z0, z1, mat, group))
        else:
            objs.append(box(f'{name}{i}', plane0, plane1, a0, a1, z0, z1, mat, group))
    return join(objs, name)


# 暗い下地壁（板の隙間の奥から自然な影が覗くように、外面を 2mm だけ内側に引く）
wall_pieces('wall_front', [(XL, DL, ZW0, H), (DR, XR, ZW0, H), (DL, DR, DH + 0.21, H), (DL, DR, ZW0, 0.0)], 'x', YF + 0.002, YF + T, 'Front')
wy0, wy1 = WIN_Y - WIN_W / 2, WIN_Y + WIN_W / 2
wz0, wz1 = WIN_Z - WIN_H / 2, WIN_Z + WIN_H / 2
# wall_left は interior.py の boolean cut が参照するため元の名前・範囲を保つ
wall_pieces('wall_left', [(YF, wy0, ZW0, H), (wy1, YB, ZW0, H), (wy0, wy1, wz1, H), (wy0, wy1, ZW0, wz0)], 'y', XL + 0.002, XL + T, 'Rest')
wall_pieces('wall_right', [(YF, YB, ZW0, H)], 'y', XR - T, XR - 0.002, 'Rest')
wall_pieces('wall_back', [(XL, XR, ZW0, H)], 'x', YB - T, YB - 0.002, 'Rest')


def gable_core(name, x0, x1, group):
    pts = [(YF, H), (YB, H), (YM, RIDGE + 0.04)]
    return swap_xy(prism(name, pts, x0, x1, 'wall_core', group, axis='y'))


gable_core('gable_left', XL + 0.002, XL + T, 'Rest')
gable_core('gable_right', XR - T, XR - 0.002, 'Rest')

# 3D 杉シングル生成: 1枚ずつ幅・厚み・反り・色味・木目 UV オフセットが異なる実形状
CEDAR_TONES = [(0.68, 0.53, 0.39), (0.61, 0.48, 0.36), (0.59, 0.50, 0.41), (0.58, 0.515, 0.445), (0.60, 0.565, 0.515), (0.63, 0.615, 0.585)]  # 蜂蜜色 → 銀灰


def cedar_tone(rnd, u, z):
    """雨と日に当たる下の方ほど銀灰に、軒に守られた上の方ほど蜂蜜色に寄せて、1 枚ごとに色を選ぶ"""
    big = noise.noise(Vector((u * 0.55, z * 0.8, 3.7)))
    w = 0.74 - 0.17 * z + 0.60 * big + rnd.gauss(0, 0.27)
    f = max(0.0, min(0.999, w)) * (len(CEDAR_TONES) - 1)
    a, b = CEDAR_TONES[int(f)], CEDAR_TONES[int(f) + 1]
    r = f - int(f)
    mul = rnd.uniform(0.84, 1.10) * (0.72 if rnd.random() < 0.06 else 1.0)
    return tuple(min(1.0, (a[k] * (1 - r) + b[k] * r) * mul) for k in range(3)) + (1.0,)


def add_tapered_board(bm, uvl, clayer, p00, p10, p11, p01, nrm, t_bot, t_top, uv_off, uv_sc, tone):
    """下端が厚く(t_bot)上端が薄い(t_top)テーパー板を bmesh に追加"""
    b00, b10, b11, b01 = p00, p10, p11, p01
    f00 = p00 + nrm * t_bot
    f10 = p10 + nrm * t_bot
    f11 = p11 + nrm * t_top
    f01 = p01 + nrm * t_top
    vs = [bm.verts.new(p) for p in (b00, b10, b11, b01, f00, f10, f11, f01)]
    # 表面・下端（影を落とす重要なエッジ）・左右側面・上端（裏面は壁に密着して見えないため省略して軽量化）
    fspecs = [
        (4, 5, 6, 7),  # 表
        (0, 1, 5, 4),  # 下端（厚み）
        (1, 2, 6, 5),  # 右側面
        (3, 0, 4, 7),  # 左側面
        (7, 6, 2, 3),  # 上端
    ]
    w = (p10 - p00).length
    h = (p01 - p00).length
    # japanese_cedar_planks は縦木目（14 列の縦板）なので u=幅（1 板の内側 0.048 幅以内に収め横目地を消す）, v=縦木目
    du = min(0.046, w * uv_sc * 0.22)
    dv = h * uv_sc
    uv_face = [
        (uv_off[0], uv_off[1]),
        (uv_off[0] + du, uv_off[1]),
        (uv_off[0] + du, uv_off[1] + dv),
        (uv_off[0], uv_off[1] + dv),
    ]
    for fi, idx in enumerate(fspecs):
        f = bm.faces.new([vs[i] for i in idx])
        for li, lp in enumerate(f.loops):
            lp[clayer] = tone
            if fi == 0:
                lp[uvl].uv = uv_face[li]
            else:
                lp[uvl].uv = (uv_off[0] + 0.05 * (li % 2), uv_off[1] + 0.05 * (li // 2))


def build_shingle_wall(name, axis, plane, out_dir, u_range_fn, z0, z1, holes, group, seed=1, ch=0.165):
    """1 面ぶんの 3D 杉シングル外壁を組み立てる。
    axis='x': 面は y=plane（u は x）, axis='y': 面は x=plane（u は y）。
    out_dir: 外向き法線符号 (-1 or +1)。
    u_range_fn(z): 高さ z における有効な (u_min, u_max) を返す（妻壁やドーマー側面にもそのまま対応）。
    holes: 避ける矩形リスト [(u0, u1, hz0, hz1)]。
    """
    rnd = random.Random(seed)
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    clayer = bm.loops.layers.color.new('piece_tint')
    nrm = Vector((0, out_dir, 0)) if axis == 'x' else Vector((out_dir, 0, 0))

    def pt(u, z):
        return Vector((u, plane, z)) if axis == 'x' else Vector((plane, u, z))

    row = 0
    z = z0
    while z < z1 - 0.005:
        zb = z
        zt = min(z + ch + 0.008, z1)  # 上の段と 8mm だけ重なる
        u_lo, u_hi = u_range_fn((zb + zt) * 0.5)
        u_lo_b, u_hi_b = u_range_fn(zb)
        u_lo_t, u_hi_t = u_range_fn(zt)
        if u_hi - u_lo < 0.02:
            z += ch
            row += 1
            continue
        # この段の有効区間から開口（holes）を差し引く
        spans = [(min(u_lo_b, u_lo_t), max(u_hi_b, u_hi_t))]
        for hu0, hu1, hz0, hz1 in holes:
            if zt <= hz0 or zb >= hz1:
                continue
            new_spans = []
            for sa, sb in spans:
                if sb <= hu0 or sa >= hu1:
                    new_spans.append((sa, sb))
                else:
                    if sa < hu0:
                        new_spans.append((sa, hu0))
                    if sb > hu1:
                        new_spans.append((hu1, sb))
            spans = new_spans

        gap = 0.0042  # 板間の本物の隙間 4.2mm
        for sa, sb in spans:
            u = sa + (rnd.uniform(0.0, 0.06) if row % 2 else 0.0)
            if u > sa + 0.015:
                # 段頭の端板
                spans_u = [(sa, min(u - gap, sb))]
            else:
                u = sa
                spans_u = []
            while u < sb - 0.01:
                w = rnd.uniform(0.115, 0.225)
                u2 = min(u + w, sb)
                if sb - u2 < 0.045:
                    u2 = sb
                spans_u.append((u, u2 - (gap if u2 < sb else 0.0)))
                u = u2
            for ua, ub in spans_u:
                if ub - ua < 0.012:
                    continue
                # 妻壁などの斜め輪郭に合わせて上下 4 隅をクリップ
                ua_b = max(ua, u_lo_b)
                ub_b = min(ub, u_hi_b)
                ua_t = max(ua, u_lo_t)
                ub_t = min(ub, u_hi_t)
                if ub_b - ua_b < 0.008 or ub_t - ua_t < 0.008:
                    continue
                # 1枚ごとの自然な揺らぎ（下端高さ ±2.5mm、厚みと反りの微妙な差）
                dz_b = rnd.uniform(-0.0025, 0.0025) if zb > z0 + 0.01 else 0.0
                t_bot = rnd.uniform(0.0125, 0.0165)
                t_top = rnd.uniform(0.0035, 0.0055)
                # コーナー方向へ向きを揃えて面の表が必ず外を向くようにする
                if (axis == 'x' and out_dir < 0) or (axis == 'y' and out_dir > 0):
                    p00, p10 = pt(ua_b, zb + dz_b), pt(ub_b, zb + dz_b)
                    p11, p01 = pt(ub_t, zt), pt(ua_t, zt)
                else:
                    p00, p10 = pt(ub_b, zb + dz_b), pt(ua_b, zb + dz_b)
                    p11, p01 = pt(ua_t, zt), pt(ub_t, zt)
                tone = cedar_tone(rnd, (ua + ub) * 0.5, zb)
                # 14 枚の縦板のどこか 1 枚の板幅中央からサンプルし、板の中央に不自然な継ぎ目が出ないようにする
                plank_i = rnd.randrange(14)
                uv_off = (plank_i / 14.0 + 0.012, rnd.uniform(0.0, 0.72))
                add_tapered_board(bm, uvl, clayer, p00, p10, p11, p01, nrm, t_bot, t_top, uv_off, 0.85, tone)
        z += ch
        row += 1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(name, bm, ['shingle'], group)


# 4面の3D杉シングル（コーナー板の内側にきっちり収まる）
build_shingle_wall('shingle_front', 'x', YF, -1, lambda z: (XL + 0.13, XR - 0.13), ZW0, ZF,
                   [(DL - 0.11, DR + 0.11, -0.5, DH + 0.30)], 'Front', seed=101)
build_shingle_wall('shingle_left', 'y', XL, -1, lambda z: (YF + 0.13, YB - 0.13), ZW0, ZF,
                   [(wy0 - 0.09, wy1 + 0.09, wz0 - 0.05, wz1 + 0.11)], 'Rest', seed=102)
# 右と裏の壁はどのカメラからも見えないので、板は並べない（下地の壁が影を受け持つ）
if False:
    build_shingle_wall('shingle_right', 'y', XR, 1, lambda z: (YF + 0.13, YB - 0.13), ZW0, ZF, [], 'Rest', seed=103)
    build_shingle_wall('shingle_back', 'x', YB, 1, lambda z: (XL + 0.13, XR - 0.13), ZW0, ZF, [], 'Rest', seed=104)

# 左右の妻壁（三角）の 3D 杉シングル
def gable_span(z):
    dz = max(0.0, z - H)
    half = max(0.0, (YM - YF) - dz / TANP)
    return (YM - half, YM + half)


vent_hole = [(YM - 0.27, YM + 0.27, RIDGE - 0.99, RIDGE - 0.58)]
build_shingle_wall('shingle_gable_l', 'y', XL, -1, gable_span, H, RIDGE + 0.02, vent_hole, 'Rest', seed=105)
if False:
    build_shingle_wall('shingle_gable_r', 'y', XR, 1, gable_span, H, RIDGE + 0.02, vent_hole, 'Rest', seed=106)


# ---------------- 自然石積みの基礎（フラットな灰色コンクリート箱を置き換え） ----------------
def stone_foundation_side(name, axis, plane, out_dir, u0, u1, z0, z1, group, seed=201):
    """角を面取りした不揃いの自然石ブロックを 2〜3 段積み上げた基礎腰回り"""
    rnd = random.Random(seed)
    bm = bmesh.new()
    # 目地となる少し奥まったモルタル芯
    core_w = abs(u1 - u0)
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        if axis == 'x':
            v.co.x = (u0 + u1) / 2 + v.co.x * core_w
            v.co.y = plane - out_dir * 0.02 + v.co.y * 0.08
        else:
            v.co.x = plane - out_dir * 0.02 + v.co.x * 0.08
            v.co.y = (u0 + u1) / 2 + v.co.y * core_w
        v.co.z = (z0 + z1) / 2 + v.co.z * (z1 - z0)
    # 2段の自然石ブロック
    rows = [(z0, (z0 + z1) * 0.52), ((z0 + z1) * 0.52, z1)]
    for ri, (za, zb) in enumerate(rows):
        u = u0
        while u < u1 - 0.03:
            w = rnd.uniform(0.24, 0.44)
            u2 = min(u + w, u1)
            if u1 - u2 < 0.14:
                u2 = u1
            gap = 0.011
            ua, ub = u + gap * 0.5, u2 - gap * 0.5
            z_lo, z_hi = za + 0.005, zb - 0.005
            proj = rnd.uniform(0.016, 0.030)
            cb = bmesh.new()
            bmesh.ops.create_cube(cb, size=1.0)
            for v in cb.verts:
                if axis == 'x':
                    v.co.x = (ua + ub) / 2 + v.co.x * (ub - ua)
                    v.co.y = plane + out_dir * (proj * 0.5) + v.co.y * (proj + 0.03)
                else:
                    v.co.x = plane + out_dir * (proj * 0.5) + v.co.x * (proj + 0.03)
                    v.co.y = (ua + ub) / 2 + v.co.y * (ub - ua)
                v.co.z = (z_lo + z_hi) / 2 + v.co.z * (z_hi - z_lo)
            bmesh.ops.bevel(cb, geom=list(cb.edges), offset=0.012, segments=2, affect='EDGES', profile=0.55)
            # 石らしい微かな揺らぎ
            for v in cb.verts:
                v.co += Vector((rnd.uniform(-0.003, 0.003), rnd.uniform(-0.003, 0.003), rnd.uniform(-0.002, 0.002)))
            me_tmp = bpy.data.meshes.new('st')
            cb.to_mesh(me_tmp)
            cb.free()
            bm.from_mesh(me_tmp)
            bpy.data.meshes.remove(me_tmp)
            u = u2
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(name, bm, ['stone_wall'], group)


stone_foundation_side('foundation_front', 'x', YF, -1, XL - 0.02, XR + 0.02, G - 0.05, -0.15, 'Front', seed=201)
stone_foundation_side('foundation_left', 'y', XL, -1, YF - 0.02, YB + 0.02, G - 0.05, -0.15, 'Rest', seed=202)
stone_foundation_side('foundation_right', 'y', XR, 1, YF - 0.02, YB + 0.02, G - 0.05, -0.15, 'Rest', seed=203)
stone_foundation_side('foundation_back', 'x', YB, 1, XL - 0.02, XR + 0.02, G - 0.05, -0.15, 'Rest', seed=204)

# ---------------- 見切り（角板・多段モールディング幕板・水切り棚） ----------------
TR = 0.032  # 3D シングル（最大 16.5mm）よりしっかり手前に出る見切り
for (x, sx) in ((XL, 1), (XR, -1)):
    for (y, sy, grp) in ((YF, 1, 'Front'), (YB, -1, 'Rest')):
        box('corner', min(x, x + sx * 0.145), max(x, x + sx * 0.145), min(y, y - sy * TR), max(y, y - sy * TR), -0.15, ZF, 'trim', grp, bevel=0.005)
        box('corner', min(x, x - sx * TR), max(x, x - sx * TR), min(y, y + sy * 0.145), max(y, y + sy * 0.145), -0.15, ZF, 'trim', 'Rest', bevel=0.005)
        # コーナーの細帯装飾（上下）
        box('corner_cap', min(x - sx * TR - 0.006, x + sx * 0.152), max(x - sx * TR - 0.006, x + sx * 0.152),
            min(y - sy * TR - 0.006, y + sy * 0.152), max(y - sy * TR - 0.006, y + sy * 0.152), ZF - 0.045, ZF, 'trim', grp, bevel=0.004)

# 幕板（下段バンド＋主幕板＋上段モールディング）
for (x0, x1, y0, y1, grp) in (
    (XL - TR, XR + TR, YF - TR, YF, 'Front'),
    (XL - TR, XR + TR, YB, YB + TR, 'Rest'),
    (XL - TR, XL, YF, YB, 'Rest'),
    (XR, XR + TR, YF, YB, 'Rest'),
):
    box('frieze', x0, x1, y0, y1, ZF, H + 0.03, 'trim', grp, bevel=0.004)
# 正面と側面の幕板下段の細い見切り縁（影を落とす）
box('frieze_bead_f', XL - TR - 0.008, XR + TR + 0.008, YF - TR - 0.012, YF - TR + 0.002, ZF - 0.025, ZF + 0.005, 'trim', 'Front', bevel=0.004)
box('frieze_bead_l', XL - TR - 0.012, XL - TR + 0.002, YF - TR, YB + TR, ZF - 0.025, ZF + 0.005, 'trim', 'Rest', bevel=0.004)
box('frieze_bead_r', XR + TR - 0.002, XR + TR + 0.012, YF - TR, YB + TR, ZF - 0.025, ZF + 0.005, 'trim', 'Rest', bevel=0.004)

# 水切り棚（石積み基礎と杉シングルの境目: 2段の水切り＋傾斜ドリップエッジ）
for (x0, x1, y0, y1, grp) in (
    (XL - TR - 0.012, XR + TR + 0.012, YF - TR - 0.016, YF + 0.004, 'Front'),
    (XL - TR - 0.012, XR + TR + 0.012, YB - 0.004, YB + TR + 0.016, 'Rest'),
    (XL - TR - 0.016, XL + 0.004, YF - TR, YB + TR, 'Rest'),
    (XR - 0.004, XR + TR + 0.016, YF - TR, YB + TR, 'Rest'),
):
    box('watertable', x0, x1, y0, y1, -0.17, -0.11, 'trim', grp, bevel=0.006)
    box('watertable_cap', x0 - 0.006, x1 + 0.006, y0 - 0.006, y1 + 0.006, -0.125, -0.10, 'trim', grp, bevel=0.004)


# ================= 2. 屋根（3D 積層天然スレート・棟瓦・化粧垂木・水切り・雨樋・ドーマー・塔） =================
UPT = RT / math.cos(PITCH)
Z_EAVE = H + 0.02 - OV * TANP
RIDGE_Z = RIDGE + UPT


def roof_top(y):
    """主屋根のデッキ上面高さ（正面側の斜面）"""
    return H + 0.02 + (y - YF) * TANP + UPT


def roof_deck(name, side):
    eave_y = (YF - OV) if side < 0 else (YB + OV)
    x0, x1 = XL - RAKE, XR + RAKE
    lo = [(x0, eave_y, Z_EAVE), (x1, eave_y, Z_EAVE), (x1, YM, RIDGE), (x0, YM, RIDGE)]
    hi = [(x, y, z + UPT) for x, y, z in lo]
    bm = bmesh.new()
    V = [bm.verts.new(p) for p in lo + hi]
    F = [bm.faces.new([V[i] for i in f]) for f in ((4, 5, 6, 7), (0, 3, 2, 1), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uvl = bm.loops.layers.uv.new('UVMap')
    for f in bm.faces:
        for lp in f.loops:
            p = lp.vert.co
            s = math.hypot(p.y - eave_y, (p.z - UPT if lp.vert.index >= 4 else p.z) - Z_EAVE)
            lp[uvl].uv = (p.x * 0.5, s * 0.5)
    F[0].material_index = 0
    for f in F[1:]:
        f.material_index = 1
    return mesh_obj(name, bm, ['slate', 'trim'], 'Roof')


roof_deck('roof_deck_f', -1)
roof_deck('roof_deck_b', 1)

SLATE_TONES = [
    (0.80, 0.86, 0.96, 1.0),  # 青灰
    (0.56, 0.60, 0.66, 1.0),  # 濃い炭色
    (1.08, 1.08, 1.04, 1.0),  # 風化して白けた石
    (0.90, 0.86, 0.78, 1.0),  # 錆びを含んだ温かい灰
    (0.70, 0.78, 0.72, 1.0),  # 苔を帯びた灰
    (0.86, 0.80, 0.90, 1.0),  # 紫がかった石
]


def build_slate_slope(name, x0, x1, y_eave, z_eave, slope_len, pitch, side, group='Roof',
                      course=0.165, tile_w=(0.24, 0.34), seed=301, hole=None):
    """斜面の上に 1 枚ずつ重なり合う 3D 天然スレート瓦を並べる。
    side=-1: 正面側（y が増えると上がる）, side=+1: 背面側（y が減ると上がる）。
    hole: ドーマー下の切り欠き (hx0, hx1, hs0, hs1)（任意）。
    """
    rnd = random.Random(seed)
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    clayer = bm.loops.layers.color.new('piece_tint')
    # 斜面に沿って上がる単位ベクトルと、斜面外向きの法線
    t_up = Vector((0, -side * math.cos(pitch), math.sin(pitch)))
    n_out = Vector((0, side * math.sin(pitch), math.cos(pitch)))

    def pt(x, s, lift=0.0):
        return Vector((x, y_eave, z_eave)) + t_up * s + n_out * lift

    row = 0
    s = -0.025  # 軒先へ 2.5cm 突き出して水切りを作る
    while s < slope_len - 0.02:
        sb = s
        st = min(s + course + 0.015, slope_len)
        x = x0 + (rnd.uniform(0.08, 0.16) if row % 2 else 0.0)
        xs = []
        if x > x0 + 0.02:
            xs.append((x0, x - 0.005))
        else:
            x = x0
        while x < x1 - 0.02:
            w = rnd.uniform(*tile_w)
            x2 = min(x + w, x1)
            if x1 - x2 < 0.08:
                x2 = x1
            xs.append((x, x2 - (0.005 if x2 < x1 else 0.0)))
            x = x2
        for xa, xb in xs:
            if hole and xa > hole[0] and xb < hole[1] and sb > hole[2] and st < hole[3]:
                continue
            ds = rnd.uniform(-0.008, 0.007)  # 段のそろい方・厚みを 1 枚ずつ変える
            t_bot = rnd.uniform(0.012, 0.026)
            t_top = 0.0035
            if side < 0:
                p00, p10 = pt(xa, sb + ds), pt(xb, sb + ds)
                p11, p01 = pt(xb, st), pt(xa, st)
            else:
                p00, p10 = pt(xb, sb + ds), pt(xa, sb + ds)
                p11, p01 = pt(xa, st), pt(xb, st)
            tone = rnd.choice(SLATE_TONES)
            mul = rnd.uniform(0.74, 1.22)
            tone = (tone[0] * mul, tone[1] * mul, tone[2] * mul, 1.0)
            uv_off = (rnd.uniform(0.0, 0.7), rnd.uniform(0.0, 0.7))
            add_tapered_board(bm, uvl, clayer, p00, p10, p11, p01, n_out, t_bot, t_top, uv_off, 0.55, tone)
        s += course
        row += 1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(name, bm, ['slate'], group)


MAIN_SLOPE_LEN = math.hypot(YM - (YF - OV), RIDGE - Z_EAVE)
build_slate_slope('slate_front', XL - RAKE - 0.01, XR + RAKE + 0.01, YF - OV, Z_EAVE + UPT, MAIN_SLOPE_LEN, PITCH, -1, seed=301)
# 裏の斜面はどのカメラからも見えないので、瓦は並べない（下地の板が影を受け持つ）
if False:
    build_slate_slope('slate_back', XL - RAKE - 0.01, XR + RAKE + 0.01, YB + OV, Z_EAVE + UPT, MAIN_SLOPE_LEN, PITCH, 1, seed=302)

# 3D 棟瓦（重ね合わせた半丸／山形スレート棟包み）
def build_ridge_tiles(name, x0, x1, ym, rz, group='Roof'):
    rnd = random.Random(309)
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    clayer = bm.loops.layers.color.new('piece_tint')
    tile_l = 0.28
    half_w = 0.145
    h_arch = 0.085
    thick = 0.016
    x = x0 - 0.02
    while x < x1 + 0.01:
        x2 = min(x + tile_l + 0.025, x1 + 0.02)
        # 5 点アーチ断面（左垂れ → 左肩 → 棟頂 → 右肩 → 右垂れ）
        prof = [(-half_w, -0.055), (-half_w * 0.55, 0.025), (0.0, h_arch), (half_w * 0.55, 0.025), (half_w, -0.055)]
        lift_e = 0.014  # 次の瓦に重なる端をわずかに上げる
        ring0_o = [bm.verts.new((x, ym + py, rz + pz + lift_e)) for py, pz in prof]
        ring0_i = [bm.verts.new((x, ym + py, rz + pz + lift_e - thick)) for py, pz in prof]
        ring1_o = [bm.verts.new((x2, ym + py, rz + pz)) for py, pz in prof]
        ring1_i = [bm.verts.new((x2, ym + py, rz + pz - thick)) for py, pz in prof]
        tone = rnd.choice(SLATE_TONES)
        u0 = rnd.uniform(0.0, 0.6)
        for k in range(len(prof) - 1):
            for quad in (
                (ring0_o[k], ring1_o[k], ring1_o[k + 1], ring0_o[k + 1]),
                (ring0_i[k + 1], ring1_i[k + 1], ring1_i[k], ring0_i[k]),
            ):
                f = bm.faces.new(quad)
                f.smooth = True
                for li, lp in enumerate(f.loops):
                    lp[clayer] = tone
                    lp[uvl].uv = (u0 + (li % 2) * 0.2, k * 0.15 + (li // 2) * 0.15)
            # 重なり端の小口
            for cap in (
                (ring0_o[k], ring0_o[k + 1], ring0_i[k + 1], ring0_i[k]),
                (ring1_i[k], ring1_i[k + 1], ring1_o[k + 1], ring1_o[k]),
            ):
                f = bm.faces.new(cap)
                for lp in f.loops:
                    lp[clayer] = tone
                    lp[uvl].uv = (u0, 0.1)
        x += tile_l
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(name, bm, ['slate'], group)


build_ridge_tiles('ridge_tiles', XL - RAKE, XR + RAKE, YM, RIDGE_Z + 0.01)

# 軒先の鼻隠し・軒裏・破風板（けらば）＋工芸的な化粧垂木（rafter tails）
for side, grp in ((-1, 'Front'), (1, 'Rest')):
    ey = (YF - OV) if side < 0 else (YB + OV)
    y0, y1 = (ey - 0.032, ey) if side < 0 else (ey, ey + 0.032)
    box('fascia', XL - RAKE - 0.035, XR + RAKE + 0.035, y0, y1, Z_EAVE - 0.13, Z_EAVE + UPT + 0.008, 'trim', grp, bevel=0.005)
    # 鼻隠し上端のクラウンモールディングと金属水切りエッジ
    box('fascia_crown', XL - RAKE - 0.04, XR + RAKE + 0.04, y0 - (0.016 if side < 0 else 0), y1 + (0.016 if side > 0 else 0),
        Z_EAVE + UPT - 0.032, Z_EAVE + UPT + 0.012, 'trim', grp, bevel=0.004)
    box('drip_edge', XL - RAKE - 0.038, XR + RAKE + 0.038, y0 - (0.024 if side < 0 else 0), y1 + (0.024 if side > 0 else 0),
        Z_EAVE + UPT + 0.004, Z_EAVE + UPT + 0.024, 'zinc', 'Roof')
    # 軒裏（壁までしっかり閉じる）
    sy0, sy1 = (ey, YF) if side < 0 else (YB, ey)
    box('soffit', XL - RAKE, XR + RAKE, sy0, sy1, Z_EAVE - 0.125, Z_EAVE - 0.10, 'trim', grp)
    # 化粧垂木（軒下に等間隔で並ぶ、先を丸く切り欠いた垂木）
    n_raf = 12
    for k in range(n_raf):
        rx = (XL + 0.12) + (XR - XL - 0.24) * k / (n_raf - 1)
        # 垂木断面: 幅 5.5cm、高さ 11cm、先端が緩く斜めにカットされた工芸形状
        y_in = YF + 0.01 if side < 0 else YB - 0.01
        y_out = ey + (0.015 if side < 0 else -0.015)
        pts = [
            (y_in, Z_EAVE - 0.10),
            (y_in, Z_EAVE - 0.21),
            (y_out - side * 0.09, Z_EAVE - 0.205),
            (y_out, Z_EAVE - 0.165),
            (y_out, Z_EAVE - 0.10),
        ]
        swap_xy(prism('rafter_tail', pts, rx - 0.026, rx + 0.026, 'trim', grp, axis='y'))

# 破風板（けらば）と軒先のコーニス返し（軒裏がペラペラの板に見えないよう側面を閉じる）
for x0 in (XL - RAKE - 0.038, XR + RAKE):
    for side in (-1, 1):
        ey = (YF - OV) if side < 0 else (YB + OV)
        L = math.hypot(YM - ey, RIDGE - Z_EAVE) + 0.04
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x = x0 + 0.019 + v.co.x * 0.038
            v.co.y = v.co.y * L
            v.co.z = v.co.z * 0.21 + 0.015
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.004, segments=2, affect='EDGES')
        ang = math.atan2(RIDGE - Z_EAVE, (YM - ey))
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, 'X'))
        mid = Vector((0, (ey + YM) / 2, (Z_EAVE + RIDGE) / 2 + UPT * 0.5))
        bmesh.ops.translate(bm, verts=bm.verts, vec=mid)
        mesh_obj('rake', bm, ['trim'], 'Front' if (x0 < 0 and side < 0) else 'Rest')
        # 破風の縁の金属水切り
        bm2 = bmesh.new()
        bmesh.ops.create_cube(bm2, size=1.0)
        for v in bm2.verts:
            v.co.x = x0 + 0.019 + v.co.x * 0.052
            v.co.y = v.co.y * L
            v.co.z = v.co.z * 0.024 + 0.125
        bmesh.ops.rotate(bm2, verts=bm2.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, 'X'))
        bmesh.ops.translate(bm2, verts=bm2.verts, vec=mid)
        mesh_obj('rake_drip', bm2, ['zinc'], 'Roof')
        # 軒先コーニス返し（妻側の軒下を立体的に閉じる箱）
        box('eave_return', x0, x0 + 0.038, min(ey, YF if side < 0 else YB), max(ey, YF if side < 0 else YB),
            Z_EAVE - 0.13, Z_EAVE + 0.05, 'trim', 'Rest', bevel=0.004)

# ---- 半丸の雨樋（暗亜鉛金属）＋受け金具＋左前コーナーの縦樋＆受け石 ----
def build_half_round_gutter(name, x0, x1, yg, zg, side):
    bm = bmesh.new()
    rad = 0.055
    thick = 0.006
    segs = 10
    prof_o, prof_i = [], []
    for k in range(segs + 1):
        a = math.pi + math.pi * k / segs  # 下半円
        prof_o.append((math.cos(a) * rad, math.sin(a) * rad))
        prof_i.append((math.cos(a) * (rad - thick), math.sin(a) * (rad - thick)))
    # 内側巻き縁（ビード）
    r0o = [bm.verts.new((x0, yg + py, zg + pz)) for py, pz in prof_o]
    r1o = [bm.verts.new((x1, yg + py, zg + pz)) for py, pz in prof_o]
    r0i = [bm.verts.new((x0, yg + py, zg + pz)) for py, pz in prof_i]
    r1i = [bm.verts.new((x1, yg + py, zg + pz)) for py, pz in prof_i]
    for k in range(segs):
        bm.faces.new([r0o[k], r1o[k], r1o[k + 1], r0o[k + 1]]).smooth = True
        bm.faces.new([r0i[k + 1], r1i[k + 1], r1i[k], r0i[k]]).smooth = True
    # 両端の止め板（エンドキャップ）
    bm.faces.new(r0o + r0i[::-1])
    bm.faces.new(r1i + r1o[::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh_obj(name, bm, ['zinc'], 'Roof')
    # 受け金具（65cm ごと）
    nb = max(4, int((x1 - x0) / 0.68))
    for i in range(nb):
        bx = x0 + 0.18 + (x1 - x0 - 0.36) * i / (nb - 1)
        box('gutter_bracket', bx - 0.008, bx + 0.008, min(yg, yg - side * 0.08), max(yg, yg - side * 0.08),
            zg - rad - 0.012, zg - rad + 0.006, 'zinc', 'Roof')
        box('gutter_strap', bx - 0.01, bx + 0.01, yg - side * 0.075, yg - side * 0.055,
            zg - rad - 0.012, zg + 0.03, 'zinc', 'Roof')


GUT_Y_F = YF - OV - 0.088
GUT_Z = Z_EAVE + UPT - 0.025
build_half_round_gutter('gutter_front', XL - RAKE - 0.04, XR + RAKE + 0.04, GUT_Y_F, GUT_Z, -1)
build_half_round_gutter('gutter_back', XL - RAKE - 0.04, XR + RAKE + 0.04, YB + OV + 0.088, GUT_Z, 1)

# 左前コーナーの縦樋（集水桝 → S字エルボ → コーナー板に沿う竪管 → 留め金具 → 排水口 → 受け石）
DX_PIPE = XL - TR - 0.045
DY_PIPE = YF - TR - 0.042
# 集水ホッパー
box('hopper_top', DX_PIPE - 0.065, DX_PIPE + 0.065, GUT_Y_F - 0.06, GUT_Y_F + 0.06, GUT_Z - 0.16, GUT_Z - 0.02, 'zinc', 'Roof', bevel=0.008)
# S 字エルボ（雨樋から壁コーナーへ優雅に寄せる）
tube('downspout_elbow', [
    (DX_PIPE, GUT_Y_F, GUT_Z - 0.15),
    (DX_PIPE, GUT_Y_F + 0.08, GUT_Z - 0.28),
    (DX_PIPE, DY_PIPE - 0.06, GUT_Z - 0.38),
    (DX_PIPE, DY_PIPE, GUT_Z - 0.50),
], 0.033, 'zinc', 'Roof', res=8)
# 縦管本体
cyl('downspout_main', DX_PIPE, DY_PIPE, (G + 0.18 + GUT_Z - 0.50) / 2, 0.032, (GUT_Z - 0.50) - (G + 0.18), 'zinc', 'Roof', 16)
# 下端のエルボ（外へ逃がす）
tube('downspout_shoe', [
    (DX_PIPE, DY_PIPE, G + 0.22),
    (DX_PIPE, DY_PIPE - 0.04, G + 0.12),
    (DX_PIPE - 0.09, DY_PIPE - 0.11, G + 0.08),
], 0.033, 'zinc', 'Roof', res=8)
# 縦樋を壁へ留める金物バンド（3 箇所）
for bz in (0.35, 1.35, 2.25):
    cyl('pipe_strap', DX_PIPE, DY_PIPE, bz, 0.038, 0.028, 'black', 'Roof', 16)
    box('pipe_tab', DX_PIPE, XL, DY_PIPE, DY_PIPE + 0.05, bz - 0.014, bz + 0.014, 'black', 'Roof')
# 排水を受ける自然石スプラッシュブロック
box('splash_stone', DX_PIPE - 0.36, DX_PIPE + 0.06, DY_PIPE - 0.26, DY_PIPE + 0.04, G - 0.02, G + 0.05, 'stone_wall', 'Yard', bevel=0.018)

# ---- ドーマー（正面の屋根から立ち上がる横長ドーマー。妻壁の黒バグを完全修復し 3D 杉張り＋水切り板金） ----
DX0, DX1 = -1.85, 2.3
DYF = YF + 0.42
DZ1 = 4.44
D_PITCH = math.radians(14)
DOV = 0.24
d_base = roof_top(DYF) - 0.04


def dormer_roof_z(y):
    return DZ1 + 0.02 + (y - (DYF - DOV)) * math.tan(D_PITCH)


yy = DYF
while dormer_roof_z(yy) + RT / math.cos(D_PITCH) > roof_top(yy) and yy < YM:
    yy += 0.005
D_YEND = yy + 0.14

DWW, DWH, DWX = 1.08, 0.36, (-1.32, 0.0, 1.32)
WZc = (d_base + 0.09 + DZ1 - 0.2) / 2
dcx = (DX0 + DX1) / 2
xs_ = [DX0] + [v for xo in DWX for v in (dcx + xo - DWW / 2, dcx + xo + DWW / 2)] + [DX1]
pieces = [box('dormer_face', DX0, DX1, DYF, DYF + 0.1, d_base, WZc - DWH / 2, 'trim', 'Front'),
          box('dormer_face', DX0, DX1, DYF, DYF + 0.1, WZc + DWH / 2, DZ1, 'trim', 'Front')]
for i in range(0, len(xs_), 2):
    pieces.append(box('dormer_face', xs_[i], xs_[i + 1], DYF, DYF + 0.1, WZc - DWH / 2, WZc + DWH / 2, 'trim', 'Front'))
join(pieces, 'dormer_face')

# ドーマー両側の三角の壁（コア＋3D杉シングル＋金属ステップフラッシング）
def dormer_cheek_span(z):
    # 下辺は主屋根斜面 roof_top(y)、上辺はドーマー屋根 dormer_roof_z(y)
    # z に対応する y の範囲を厳密に計算
    y_hi = min(D_YEND, YF + (z - (H + 0.02 + UPT) + 0.04) / TANP)
    y_lo = max(DYF, (DYF - DOV) + (z - (DZ1 + 0.02)) / math.tan(D_PITCH)) if z > dormer_roof_z(DYF) else DYF
    return (y_lo, y_hi)


for x_plane, x_in, out_s, sd in ((DX0, DX0 + 0.10, -1, 108), (DX1, DX1 - 0.10, 1, 109)):
    pts = [(DYF, d_base), (D_YEND, roof_top(D_YEND) - 0.05), (D_YEND, dormer_roof_z(D_YEND)), (DYF, DZ1)]
    swap_xy(prism('dormer_cheek_core', pts, min(x_plane, x_in) + (0.002 if out_s < 0 else 0),
                  max(x_plane, x_in) - (0.002 if out_s > 0 else 0), 'wall_core', 'Roof', axis='y'))
    build_shingle_wall(f'dormer_shingle_{sd}', 'y', x_plane, out_s, dormer_cheek_span,
                       d_base + 0.02, dormer_roof_z(D_YEND) - 0.01, [], 'Roof', seed=sd, ch=0.145)
    # コーナー見切り柱と主屋根取り合いの鉛／亜鉛ステップフラッシング
    box('dormer_corner', min(x_plane, x_plane + out_s * 0.024), max(x_plane, x_plane + out_s * 0.024),
        DYF - 0.024, DYF + 0.08, d_base, DZ1, 'trim', 'Front', bevel=0.004)
    # 屋根との取り合いフラッシング（斜めに沿う亜鉛板金）
    L_fl = math.hypot(D_YEND - DYF, roof_top(D_YEND) - roof_top(DYF))
    bm_fl = bmesh.new()
    bmesh.ops.create_cube(bm_fl, size=1.0)
    for v in bm_fl.verts:
        v.co.x = x_plane + out_s * 0.032 + v.co.x * 0.085
        v.co.y = v.co.y * (L_fl + 0.08)
        v.co.z = v.co.z * 0.06
    bmesh.ops.rotate(bm_fl, verts=bm_fl.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(PITCH, 3, 'X'))
    bmesh.ops.translate(bm_fl, verts=bm_fl.verts, vec=(0, (DYF + D_YEND) / 2, (roof_top(DYF) + roof_top(D_YEND)) / 2 + 0.018))
    mesh_obj('dormer_flashing', bm_fl, ['zinc'], 'Roof')

# ドーマー前面下の水切り板金エプロン
box('dormer_apron', DX0 - 0.04, DX1 + 0.04, DYF - 0.14, DYF + 0.01, d_base - 0.04, d_base + 0.01, 'zinc', 'Roof')

# ドーマーの屋根（デッキ＋3D 天然スレート）
dx0, dx1 = DX0 - 0.18, DX1 + 0.18
y0, y1 = DYF - DOV, D_YEND
up_d = RT / math.cos(D_PITCH)
bm = bmesh.new()
lo = [(dx0, y0, dormer_roof_z(y0)), (dx1, y0, dormer_roof_z(y0)), (dx1, y1, dormer_roof_z(y1)), (dx0, y1, dormer_roof_z(y1))]
hi = [(x, y, z + up_d) for x, y, z in lo]
V = [bm.verts.new(p) for p in lo + hi]
F = [bm.faces.new([V[i] for i in f]) for f in ((4, 5, 6, 7), (0, 3, 2, 1), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
uvl = bm.loops.layers.uv.new('UVMap')
for f in bm.faces:
    for lp in f.loops:
        p = lp.vert.co
        lp[uvl].uv = (p.x * 0.5, (p.y - y0) / math.cos(D_PITCH) * 0.5)
F[0].material_index = 0
for f in F[1:]:
    f.material_index = 1
mesh_obj('dormer_roof_deck', bm, ['slate', 'trim'], 'Roof')

DORMER_SLOPE_LEN = (y1 - y0) / math.cos(D_PITCH)
build_slate_slope('dormer_slate', dx0 - 0.01, dx1 + 0.01, y0, dormer_roof_z(y0) + up_d, DORMER_SLOPE_LEN, D_PITCH, -1,
                  group='Roof', course=0.16, tile_w=(0.22, 0.30), seed=303)
box('dormer_fascia', dx0 - 0.032, dx1 + 0.032, y0 - 0.032, y0, dormer_roof_z(y0) - 0.14, dormer_roof_z(y0) + up_d + 0.01, 'trim', 'Front', bevel=0.005)
box('dormer_drip', dx0 - 0.036, dx1 + 0.036, y0 - 0.048, y0, dormer_roof_z(y0) + up_d + 0.002, dormer_roof_z(y0) + up_d + 0.022, 'zinc', 'Roof')
for x in (dx0 - 0.032, dx1):
    # ドーマー屋根の勾配（D_PITCH）に沿う斜めの破風板（水平棒になって三角の隙間が出ないよう正確に傾ける）
    pts_dr = [
        (y0 - 0.01, dormer_roof_z(y0) - 0.14),
        (D_YEND, dormer_roof_z(D_YEND) - 0.14),
        (D_YEND, dormer_roof_z(D_YEND) + up_d + 0.01),
        (y0 - 0.01, dormer_roof_z(y0) + up_d + 0.01),
    ]
    swap_xy(prism('dormer_rake', pts_dr, x, x + 0.032, 'trim', 'Roof', axis='y'))
# ドーマーの化粧小腕木（4 本）
for bx in (DX0 + 0.12, dcx - 0.66, dcx + 0.66, DX1 - 0.12):
    box('dormer_bracket', bx - 0.025, bx + 0.025, y0 + 0.02, DYF, dormer_roof_z(y0) - 0.22, dormer_roof_z(y0) - 0.12, 'trim', 'Front', bevel=0.004)
box('dormer_sill', DX0 - 0.03, DX1 + 0.03, DYF - 0.06, DYF + 0.02, d_base, d_base + 0.095, 'trim', 'Front', bevel=0.006)
box('dormer_head', DX0 - 0.03, DX1 + 0.03, DYF - 0.055, DYF, DZ1 - 0.20, DZ1 - 0.115, 'trim', 'Front', bevel=0.005)


def window(name, xc, zc, w, h, y_face, cols, rows, group, axis='x', casing=0.08, depth=0.06):
    parts = []

    def B(a0, a1, d0, d1, z0, z1, mat, bev=0.0):
        if axis == 'x':
            parts.append(box(name, xc + a0, xc + a1, y_face + d0, y_face + d1, z0, z1, mat, group, bevel=bev))
        else:
            parts.append(box(name, y_face + d0, y_face + d1, xc + a0, xc + a1, z0, z1, mat, group, bevel=bev))

    hw, hh = w / 2, h / 2
    if casing > 0:
        B(-hw - casing, -hw, -0.038, 0.0, zc - hh - 0.02, zc + hh + 0.02, 'trim', 0.005)
        B(hw, hw + casing, -0.038, 0.0, zc - hh - 0.02, zc + hh + 0.02, 'trim', 0.005)
        B(-hw - casing - 0.025, hw + casing + 0.025, -0.045, 0.0, zc + hh, zc + hh + casing, 'trim', 0.005)
        B(-hw - casing - 0.035, hw + casing + 0.035, -0.068, 0.01, zc - hh - 0.055, zc - hh, 'trim', 0.005)
    # 反射する窓ガラス（奥に暗い室内箱を置いて奥行きを出す）
    B(-hw, hw, depth + 0.03, depth + 0.05, zc - hh, zc + hh, 'win_inside')
    gy = y_face + depth - 0.012
    if axis == 'x':
        glass_quad([(xc - hw, gy, zc - hh), (xc + hw, gy, zc - hh), (xc + hw, gy, zc + hh), (xc - hw, gy, zc + hh)])
    fw = 0.045
    B(-hw, -hw + fw, depth - 0.035, depth, zc - hh, zc + hh, 'trim', 0.002)
    B(hw - fw, hw, depth - 0.035, depth, zc - hh, zc + hh, 'trim', 0.002)
    B(-hw, hw, depth - 0.035, depth, zc + hh - fw, zc + hh, 'trim', 0.002)
    B(-hw, hw, depth - 0.035, depth, zc - hh, zc - hh + fw, 'trim', 0.002)
    for i in range(1, cols):
        a = -hw + w * i / cols
        B(a - 0.011, a + 0.011, depth - 0.026, depth, zc - hh, zc + hh, 'trim', 0.002)
    for j in range(1, rows):
        z = zc - hh + h * j / rows
        B(-hw, hw, depth - 0.026, depth, z - 0.011, z + 0.011, 'trim', 0.002)
    B(-hw, hw, 0.0, depth, zc + hh - 0.01, zc + hh, 'trim')
    B(-hw - 0.005, -hw, 0.0, depth, zc - hh, zc + hh, 'trim')
    B(hw, hw + 0.005, 0.0, depth, zc - hh, zc + hh, 'trim')
    return join(parts, name)


for xo in DWX:
    window('dormer_win', dcx + xo, WZc, DWW, DWH, DYF, 6, 1, 'Front', casing=0.07, depth=0.065)

# 左の窓のガラス（桟は interior.py の窓。外を向く -x の面）
glass_quad([(X0 - 0.0905, wy1, wz0), (X0 - 0.0905, wy0, wz0), (X0 - 0.0905, wy0, wz1), (X0 - 0.0905, wy1, wz1)])
# 左側面の窓の外枠（障子と桟は interior.py が作る）
for (a0, a1) in ((wy0 - 0.115, wy0), (wy1, wy1 + 0.115)):
    box('win_casing', XL - 0.042, XL + 0.002, a0, a1, wz0 - 0.02, wz1 + 0.02, 'trim', 'Rest', bevel=0.005)
box('win_head', XL - 0.052, XL + 0.002, wy0 - 0.135, wy1 + 0.135, wz1, wz1 + 0.125, 'trim', 'Rest', bevel=0.005)
box('win_cap', XL - 0.082, XL + 0.002, wy0 - 0.16, wy1 + 0.16, wz1 + 0.125, wz1 + 0.155, 'trim', 'Rest', bevel=0.005)
# 窓台の下と笠木の上の幕板（板壁の段と窓の高さが合わない分のすき間をふさぐ）
box('win_apron', XL - 0.034, XL + 0.002, wy0 - 0.125, wy1 + 0.125, wz0 - 0.175, wz0 - 0.060, 'trim', 'Rest', bevel=0.005)
box('win_frieze', XL - 0.030, XL + 0.002, wy0 - 0.125, wy1 + 0.125, wz1 + 0.150, wz1 + 0.265, 'trim', 'Rest', bevel=0.005)
box('win_drip', XL - 0.086, XL, wy0 - 0.16, wy1 + 0.16, wz1 + 0.155, wz1 + 0.166, 'zinc', 'Rest')
box('win_sill', XL - 0.078, XL + 0.01, wy0 - 0.145, wy1 + 0.145, wz0 - 0.062, wz0, 'trim', 'Rest', bevel=0.006)


# ---- 左の窓の鎧戸（扉と同じ緑）と花箱 ----
def shutter(y0, y1, z0, z1):
    ps = []

    def B(a0, a1, x0, x1, b0, b1, bev=0.004):
        ps.append(box('shutter', XL - x1, XL - x0, a0, a1, b0, b1, 'shutter', 'Rest', bevel=bev))
    st = 0.052
    B(y0, y0 + st, 0.018, 0.052, z0, z1)
    B(y1 - st, y1, 0.018, 0.052, z0, z1)
    zm = z0 + (z1 - z0) * 0.44
    for a, b in ((z0, z0 + 0.085), (z1 - 0.07, z1), (zm - 0.035, zm + 0.035)):
        B(y0 + st, y1 - st, 0.018, 0.050, a, b)
    B(y0 + st, y1 - st, 0.016, 0.022, z0, z1, 0)  # 羽根の奥
    for a, b in ((z0 + 0.085, zm - 0.035), (zm + 0.035, z1 - 0.07)):
        n = int((b - a) / 0.044)
        for k in range(n):
            zc = a + (b - a) * (k + 0.5) / n
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            for v in bm.verts:
                v.co = Vector((v.co.x * 0.040, v.co.y * (y1 - y0 - 2 * st + 0.004), v.co.z * 0.007))
            bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(-38), 3, 'Y'))
            bmesh.ops.translate(bm, verts=bm.verts, vec=(XL - 0.034, (y0 + y1) / 2, zc))
            ps.append(mesh_obj('shutter_slat', bm, ['shutter'], 'Rest'))
    for zc in (z0 + 0.16, z1 - 0.16):  # 蝶番
        ps.append(box('shutter_hinge', XL - 0.057, XL - 0.050, y0 + 0.004 if y0 > WIN_Y else y1 - 0.13, y0 + 0.13 if y0 > WIN_Y else y1 - 0.004, zc - 0.013, zc + 0.013, 'black', 'Rest', bevel=0.002))
    return join(ps, 'shutter')


shutter(wy0 - 0.135 - 0.40, wy0 - 0.140, wz0 - 0.03, wz1 + 0.085)
shutter(wy1 + 0.140, wy1 + 0.135 + 0.40, wz0 - 0.03, wz1 + 0.085)
FBY0, FBY1, FBZ0, FBZ1 = wy0 - 0.10, wy1 + 0.10, wz0 - 0.335, wz0 - 0.115
FBX0, FBX1 = XL - 0.275, XL - 0.036
box('flower_box', FBX0, FBX0 + 0.022, FBY0, FBY1, FBZ0, FBZ1, 'trim', 'Rest', bevel=0.004)
box('flower_box', FBX1 - 0.02, FBX1, FBY0, FBY1, FBZ0, FBZ1, 'trim', 'Rest', bevel=0.004)
for a_ in (FBY0, FBY1 - 0.022):
    box('flower_box', FBX0, FBX1, a_, a_ + 0.022, FBZ0, FBZ1, 'trim', 'Rest', bevel=0.004)
box('flower_box_base', FBX0 - 0.012, FBX1, FBY0 - 0.012, FBY1 + 0.012, FBZ0 - 0.022, FBZ0 + 0.012, 'trim', 'Rest', bevel=0.005)
box('flower_box_rim', FBX0 - 0.014, FBX0 + 0.030, FBY0 - 0.014, FBY1 + 0.014, FBZ1 - 0.004, FBZ1 + 0.018, 'trim', 'Rest', bevel=0.005)
box('flower_box_soil', FBX0 + 0.02, FBX1 - 0.02, FBY0 + 0.02, FBY1 - 0.02, FBZ0 + 0.10, FBZ1 - 0.03, 'soil', 'Rest')
for a_ in (FBY0 + 0.16, FBY1 - 0.16):  # 持ち送り
    pr_ = prism('flower_box_bracket', [(XL - 0.012, FBZ0 - 0.24), (XL - 0.045, FBZ0 - 0.23), (XL - 0.12, FBZ0 - 0.10), (XL - 0.225, FBZ0 - 0.052), (XL - 0.225, FBZ0 - 0.02), (XL - 0.012, FBZ0 - 0.02)],
                a_ - 0.018, a_ + 0.018, 'trim', 'Rest', axis='y')


# ---- 妻の換気口（左右とも正しく外側へ傾いたルーバー羽根） ----
def vent(x_face, out_s):
    parts = []
    y0, y1 = YM - 0.24, YM + 0.24
    z0, z1 = RIDGE - 0.96, RIDGE - 0.60
    xo = x_face + out_s * 0.042
    xa, xb = min(x_face, xo), max(x_face, xo)
    # 枠と雨避け笠木
    parts.append(box('vent_frame', xa, xb, y0 - 0.055, y1 + 0.055, z0 - 0.05, z1 + 0.05, 'trim', 'Rest', bevel=0.005))
    parts.append(box('vent_cap', xa - (0.02 if out_s < 0 else 0), xb + (0.02 if out_s > 0 else 0),
                     y0 - 0.075, y1 + 0.075, z1 + 0.05, z1 + 0.08, 'trim', 'Rest', bevel=0.004))
    # 奥の暗い開口
    parts.append(box('vent_back', xa + (0.004 if out_s < 0 else -0.004), xb + (0.004 if out_s < 0 else -0.004),
                     y0, y1, z0, z1, 'black', 'Rest'))
    # 35 度下向きのルーバー羽根（左右どちらも正しく外側へ突き出す）
    for k in range(7):
        z = z0 + 0.025 + k * (z1 - z0 - 0.05) / 6
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x = v.co.x * 0.036
            v.co.y = (y0 + y1) / 2 + v.co.y * (y1 - y0)
            v.co.z = v.co.z * 0.011
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, (y0 + y1) / 2, 0), matrix=Matrix.Rotation(out_s * math.radians(32), 3, 'Y'))
        bmesh.ops.translate(bm, verts=bm.verts, vec=(x_face + out_s * 0.030, 0, z))
        parts.append(mesh_obj('vent_slat', bm, ['trim'], 'Rest'))
    join(parts, f'vent_{"l" if out_s < 0 else "r"}')


vent(XL, -1)
vent(XR, 1)

# ---- 屋根の上の塔（キューポラ: 金属フラッシング・縦ハゼ緑青銅屋根・鍛鉄風見鶏） ----
CUX, CUY = CX + 0.62, YM
cb = 0.37
cz0 = RIDGE - 0.42
cz1 = RIDGE_Z + 0.44
parts = [
    box('cupola_base', CUX - cb, CUX + cb, CUY - cb, CUY + cb, cz0, cz1, 'trim', 'Roof', bevel=0.006),
    # 棟に跨がる亜鉛フラッシングカラー
    box('cupola_flash', CUX - cb - 0.04, CUX + cb + 0.04, CUY - cb - 0.04, CUY + cb + 0.04, RIDGE_Z - 0.04, RIDGE_Z + 0.06, 'zinc', 'Roof', bevel=0.005),
    box('cupola_band', CUX - cb - 0.032, CUX + cb + 0.032, CUY - cb - 0.032, CUY + cb + 0.032, cz1 - 0.05, cz1 + 0.025, 'trim', 'Roof', bevel=0.006),
]
lz0, lz1 = cz1 + 0.025, cz1 + 0.54
lb = cb - 0.03
parts.append(box('cupola_post', CUX - lb, CUX + lb, CUY - lb, CUY + lb, lz0, lz1, 'trim', 'Roof'))
# 四隅の付け柱（ピラスター）
for sx in (-1, 1):
    for sy in (-1, 1):
        parts.append(box('cupola_pil', CUX + sx * lb - 0.04, CUX + sx * lb + 0.04, CUY + sy * lb - 0.04, CUY + sy * lb + 0.04, lz0, lz1, 'trim', 'Roof', bevel=0.004))
for ang in range(4):
    R = Matrix.Rotation(ang * math.pi / 2, 4, 'Z')
    for (a0, a1, d0, d1, z0, z1, mat) in (
        (-lb + 0.07, lb - 0.07, -lb - 0.002, -lb + 0.02, lz0 + 0.06, lz1 - 0.06, 'win_inside'),
        (-lb + 0.07, lb - 0.07, -lb - 0.016, -lb, lz0 + 0.06, lz0 + 0.088, 'trim'),
        (-lb + 0.07, lb - 0.07, -lb - 0.016, -lb, lz1 - 0.088, lz1 - 0.06, 'trim'),
        (-0.012, 0.012, -lb - 0.016, -lb, lz0 + 0.06, lz1 - 0.06, 'trim'),
        (-lb + 0.07, lb - 0.07, -lb - 0.016, -lb, (lz0 + lz1) / 2 - 0.011, (lz0 + lz1) / 2 + 0.011, 'trim'),
    ):
        o = box('cupola_win', a0, a1, d0, d1, z0, z1, mat, 'Roof')
        o.data.transform(Matrix.Translation((CUX, CUY, 0)) @ R)
        parts.append(o)
    glass_quad([Matrix.Translation((CUX, CUY, 0)) @ R @ Vector(c) for c in (
        (-lb + 0.07, -lb - 0.007, lz0 + 0.06), (lb - 0.07, -lb - 0.007, lz0 + 0.06), (lb - 0.07, -lb - 0.007, lz1 - 0.06), (-lb + 0.07, -lb - 0.007, lz1 - 0.06))])
# 2 段のクラウンコーニス
parts.append(box('cupola_cornice1', CUX - cb - 0.03, CUX + cb + 0.03, CUY - cb - 0.03, CUY + cb + 0.03, lz1, lz1 + 0.04, 'trim', 'Roof', bevel=0.006))
parts.append(box('cupola_cornice2', CUX - cb - 0.068, CUX + cb + 0.068, CUY - cb - 0.068, CUY + cb + 0.068, lz1 + 0.035, lz1 + 0.09, 'trim', 'Roof', bevel=0.008))
join(parts, 'cupola')

# 銅の反り屋根（ベルキャスト曲面＋4隅と各面の縦ハゼ立ち上がりリブ）
rz0 = lz1 + 0.09
bm = bmesh.new()
rb = cb + 0.115
levels = [
    (rb, 0.0),
    (rb * 0.72, 0.12),
    (rb * 0.48, 0.27),
    (rb * 0.24, 0.42),
    (0.035, 0.54),
]
rings = [[bm.verts.new((CUX + sx * r, CUY + sy * r, rz0 + dz)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for r, dz in levels]
for li in range(len(rings) - 1):
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new([rings[li][i], rings[li][j], rings[li + 1][j], rings[li + 1][i]]).smooth = True
bm.faces.new(rings[0][::-1])
bm.faces.new(rings[-1])
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
mesh_obj('cupola_roof', bm, ['copper'], 'Roof')
# 銅屋根の 4 隅・中央の縦ハゼ（standing seam）リブ
for i in range(4):
    sx, sy = ((-1, -1), (1, -1), (1, 1), (-1, 1))[i]
    pts = [(CUX + sx * r, CUY + sy * r, rz0 + dz + 0.004) for r, dz in levels]
    tube(f'cupola_hip_{i}', pts, 0.011, 'copper', 'Roof', res=5)
    # 各面の中央にもハゼ
    sx2, sy2 = ((-1, -1), (1, -1), (1, 1), (-1, 1))[(i + 1) % 4]
    mx, my = (sx + sx2) * 0.5, (sy + sy2) * 0.5
    pts_m = [(CUX + mx * r, CUY + my * r, rz0 + dz + 0.005) for r, dz in levels]
    tube(f'cupola_seam_{i}', pts_m, 0.008, 'copper', 'Roof', res=4)

# 擬宝珠と風見鶏
vz = rz0 + 0.54
sphere('vane_ball', CUX, CUY, vz + 0.07, 0.072, 'copper', 'Roof', sub=3)
cyl('vane_collar', CUX, CUY, vz + 0.01, 0.055, 0.04, 'copper', 'Roof', 20, r2=0.032)
cyl('vane_rod', CUX, CUY, vz + 0.56, 0.012, 1.02, 'ink', 'Roof', 14)
cz = vz + 0.40
for (dx, dy) in ((1, 0), (0, 1)):
    box('vane_cross', CUX - 0.28 * dx - 0.006 * dy, CUX + 0.28 * dx + 0.006 * dy,
        CUY - 0.28 * dy - 0.006 * dx, CUY + 0.28 * dy + 0.006 * dx, cz - 0.006, cz + 0.006, 'ink', 'Roof')
FONT_SERIF = '/System/Library/Fonts/Supplemental/Georgia.ttf'
for ch, (dx, dy) in (('N', (0, 1)), ('S', (0, -1)), ('E', (1, 0)), ('W', (-1, 0))):
    bpy.ops.object.text_add(location=(CUX + dx * 0.34, CUY + dy * 0.34, cz - 0.05))
    tx = bpy.context.object
    tx.data.body = ch
    if os.path.exists(FONT_SERIF):
        tx.data.font = bpy.data.fonts.load(FONT_SERIF, check_existing=True)
    tx.data.size = 0.13
    tx.data.align_x = 'CENTER'
    tx.data.extrude = 0.006
    tx.rotation_euler = (math.pi / 2, 0, 0)
    tx.data.materials.append(M['ink'])
    bpy.ops.object.convert(target='MESH')
    link(bpy.context.object, 'Roof')
az = vz + 0.62
box('vane_arrow', CUX - 0.36, CUX + 0.3, CUY - 0.006, CUY + 0.006, az - 0.008, az + 0.008, 'ink', 'Roof')
prism('vane_head', [(CUX + 0.3, az - 0.05), (CUX + 0.43, az), (CUX + 0.3, az + 0.05)], CUY - 0.005, CUY + 0.005, 'ink', 'Roof', axis='y')
prism('vane_tail', [(CUX - 0.36, az - 0.08), (CUX - 0.24, az - 0.01), (CUX - 0.24, az + 0.01), (CUX - 0.36, az + 0.08),
                    (CUX - 0.43, az + 0.07), (CUX - 0.33, az), (CUX - 0.43, az - 0.07)], CUY - 0.005, CUY + 0.005, 'ink', 'Roof', axis='y')
rooster = [(-0.02, 0.0), (0.04, 0.0), (0.03, 0.06), (0.09, 0.1), (0.13, 0.17), (0.14, 0.25), (0.17, 0.28), (0.2, 0.27), (0.18, 0.3),
           (0.16, 0.33), (0.13, 0.33), (0.11, 0.3), (0.1, 0.24), (0.06, 0.2), (-0.02, 0.2), (-0.1, 0.26), (-0.17, 0.33), (-0.19, 0.27),
           (-0.15, 0.2), (-0.2, 0.24), (-0.18, 0.15), (-0.12, 0.1), (-0.05, 0.07)]
rz = vz + 0.72
prism('vane_rooster', [(CUX + x * 1.25, rz + z * 1.25) for x, z in rooster], CUY - 0.005, CUY + 0.005, 'ink', 'Roof', axis='y')


# ================= 3. 扉・ランタン・看板・郵便受け・階段 =================
FZ = YF
# 扉額縁（3D シングルより手前に出る重厚なクラフツマン枠＋水切り笠木）
for (x0, x1) in ((DL - 0.135, DL), (DR, DR + 0.135)):
    box('casing', x0, x1, FZ - 0.036, FZ + 0.006, 0.0, DH + 0.205, 'trim', 'Front', bevel=0.006)
    box('casing_plinth', x0 - 0.006, x1 + 0.006, FZ - 0.044, FZ + 0.006, -0.02, 0.16, 'trim', 'Front', bevel=0.005)
# 扉の上の小さな明かり取り窓（部屋の灯りがほのかに見える）
TZ0, TZ1 = DH + 0.035, DH + 0.190
box('transom_bar', DL, DR, FZ - 0.034, FZ + 0.05, DH - 0.001, TZ0, 'trim', 'Front', bevel=0.005)
box('transom_in', DL, DR, FZ + 0.060, FZ + 0.075, TZ0 - 0.02, TZ1 + 0.03, 'transom_in', 'Front')
glass_quad([(DL, FZ + 0.020, TZ0), (DR, FZ + 0.020, TZ0), (DR, FZ + 0.020, TZ1), (DL, FZ + 0.020, TZ1)])
for k in range(5):
    cx_ = DL + (DR - DL) * k / 4
    w_ = 0.016 if k in (0, 4) else 0.009
    box('transom_mun', max(DL, cx_ - w_), min(DR, cx_ + w_), FZ + 0.004, FZ + 0.034, TZ0, TZ1, 'trim', 'Front', bevel=0.002)
box('transom_side_l', DL - 0.01, DL + 0.004, FZ, FZ + 0.075, TZ0, TZ1, 'trim', 'Front')
box('transom_side_r', DR - 0.004, DR + 0.01, FZ, FZ + 0.075, TZ0, TZ1, 'trim', 'Front')
HZ = DH + 0.190
box('casing_head', DL - 0.155, DR + 0.155, FZ - 0.042, FZ + 0.075, HZ, HZ + 0.125, 'trim', 'Front', bevel=0.006)
box('casing_cap', DL - 0.19, DR + 0.19, FZ - 0.080, FZ + 0.006, HZ + 0.125, HZ + 0.158, 'trim', 'Front', bevel=0.006)
box('casing_drip', DL - 0.195, DR + 0.195, FZ - 0.086, FZ, HZ + 0.158, HZ + 0.169, 'zinc', 'Front')
box('threshold', DL - 0.03, DR + 0.03, FZ - 0.04, FZ + T, -0.035, 0.0, 'steps', 'Front', bevel=0.005)
box('jamb_l', DL, DL + 0.02, FZ, FZ + T + 0.01, 0.0, DH, 'trim', 'Front')
box('jamb_r', DR - 0.02, DR, FZ, FZ + T + 0.01, 0.0, DH, 'trim', 'Front')
box('jamb_t', DL, DR, FZ, FZ + T + 0.01, DH - 0.02, DH, 'trim', 'Front')

# 扉（6 枚鏡板＋古美真鍮キックプレート＋鍛鉄レバー＆ストラップ金具。蝶番原点は完全維持）
HX, HY = DL + 0.02, FZ + T / 2
dw = DW - 0.04
DT = 0.022
parts = [box('door_leaf', 0, dw, -DT, DT, 0.01, DH - 0.01, 'door', 'Door', bevel=0.004)]
cols = ((0.12, 0.43), (dw - 0.43, dw - 0.12))
rows = ((0.24, 0.80), (0.95, 1.67), (1.82, 2.02))
for (a0, a1) in cols:
    for (z0, z1) in rows:
        for s in (-1, 1):
            y_out = s * DT
            parts.append(box('door_mould', a0 - 0.022, a1 + 0.022, min(y_out - s * 0.006, y_out + s * 0.013), max(y_out - s * 0.006, y_out + s * 0.013), z0 - 0.022, z1 + 0.022, 'door', 'Door', bevel=0.008))
            # 見切りの内側の溝（影の線になる）
            parts.append(box('door_groove', a0 - 0.001, a1 + 0.001, min(y_out, y_out + s * 0.0136), max(y_out, y_out + s * 0.0136), z0 - 0.001, z1 + 0.001, 'door_groove', 'Door'))
            parts.append(box('door_panel', a0 + 0.012, a1 - 0.012, min(y_out - s * 0.006, y_out + s * 0.021), max(y_out - s * 0.006, y_out + s * 0.021), z0 + 0.012, z1 - 0.012, 'door', 'Door', bevel=0.007))
# 外側のブロンズキックプレートと飾り蝶番ストラップ
parts.append(box('door_kick', 0.03, dw - 0.03, -DT - 0.004, -DT + 0.002, 0.018, 0.155, 'brass_ext', 'Door', bevel=0.002))
for hz in (0.34, 1.84):
    parts.append(box('door_hinge_strap', 0.005, 0.098, -DT - 0.005, -DT + 0.002, hz - 0.016, hz + 0.016, 'black', 'Door', bevel=0.003))
    parts.append(cyl('door_hinge_pin', 0.008, -DT - 0.008, hz, 0.011, 0.06, 'black', 'Door', 12))
# 取っ手と鍵（両面）
for s in (-1, 1):
    y = s * DT
    parts.append(box('door_plate', dw - 0.105, dw - 0.052, min(y, y + s * 0.009), max(y, y + s * 0.009), 0.89, 1.19, 'brass_ext', 'Door', bevel=0.004))
    parts.append(box('door_lever', dw - 0.21, dw - 0.07, min(y + s * 0.045, y + s * 0.062), max(y + s * 0.045, y + s * 0.062), 0.962, 0.986, 'brass_ext', 'Door', bevel=0.006))
    parts.append(cyl('door_neck', dw - 0.078, y + s * 0.03, 0.974, 0.012, 0.052, 'brass_ext', 'Door', 14, rot=('X', math.pi / 2)))
    parts.append(cyl('door_bolt', dw - 0.078, y + s * 0.013, 1.115, 0.022, 0.013, 'brass_ext', 'Door', 20, rot=('X', math.pi / 2)))
# 真鍮のノッカー（外側だけ。上の鏡板のあいだの中桟に付く）
kx, kz, ky = dw / 2, 1.60, -DT - 0.004
parts.append(cyl('door_knock_plate', kx, ky, kz, 0.030, 0.012, 'brass_ext', 'Door', 28, r2=0.024, rot=('X', math.pi / 2)))
parts.append(sphere('door_knock_boss', kx, ky - 0.012, kz, 0.013, 'brass_ext', 'Door', sub=2))
ring_ = [(kx + math.sin(a) * 0.043, ky - 0.014 - 0.010 * (1 - math.cos(a)) * 0.5, kz - 0.043 + math.cos(a) * 0.043) for a in (math.tau * q / 12 for q in range(13))]
parts.append(tube('door_knock_ring', ring_, 0.0062, 'brass_ext', 'Door', res=3))
parts.append(cyl('door_knock_strike', kx, ky, kz - 0.086, 0.013, 0.014, 'brass_ext', 'Door', 18, rot=('X', math.pi / 2)))
door = join(parts, 'Door')
door.location = (HX, HY, 0)


# ランタン（鍛鉄の装飾スクロール腕木＋煙突キャップ＋暖かい灯り）
def lantern(x, zc):
    parts = []
    ly = YF - 0.26
    parts.append(box('lan_plate', x - 0.05, x + 0.05, YF - 0.028, YF + 0.004, zc + 0.08, zc + 0.38, 'black', 'Front', bevel=0.008))
    parts.append(tube('lan_arm', [(x, YF - 0.02, zc + 0.31), (x, YF - 0.14, zc + 0.38), (x, ly, zc + 0.33), (x, ly, zc + 0.23)], 0.012, 'black', 'Front'))
    # 下支えの優美な S 字鍛鉄スクロール
    parts.append(tube('lan_scroll', [(x, YF - 0.022, zc + 0.13), (x, YF - 0.11, zc + 0.18), (x, YF - 0.16, zc + 0.28), (x, ly + 0.05, zc + 0.32)], 0.007, 'black', 'Front'))
    s = 0.088
    z0, z1 = zc - 0.155, zc + 0.125
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        parts.append(box('lan_post', x + sx * s - 0.008, x + sx * s + 0.008, ly + sy * s - 0.008, ly + sy * s + 0.008, z0, z1, 'black', 'Front'))
    parts.append(box('lan_base', x - s - 0.022, x + s + 0.022, ly - s - 0.022, ly + s + 0.022, z0 - 0.032, z0, 'black', 'Front', bevel=0.007))
    parts.append(box('lan_ring', x - s - 0.014, x + s + 0.014, ly - s - 0.014, ly + s + 0.014, z1, z1 + 0.02, 'black', 'Front', bevel=0.003))
    parts.append(box('lan_glass', x - s + 0.004, x + s - 0.004, ly - s + 0.004, ly + s - 0.004, z0, z1, 'clear', 'Front'))
    cap = cyl('lan_cap', x, ly, z1 + 0.02 + 0.055, (s + 0.048) * math.sqrt(2), 0.11, 'black', 'Front', 4, r2=0.032, smooth=False)
    cap.data.transform(Matrix.Translation((x, ly, 0)) @ Matrix.Rotation(math.pi / 4, 4, 'Z') @ Matrix.Translation((-x, -ly, 0)))
    parts.append(cap)
    parts.append(cyl('lan_vent', x, ly, z1 + 0.145, 0.026, 0.035, 'black', 'Front', 12))
    parts.append(sphere('lan_finial', x, ly, z1 + 0.175, 0.020, 'black', 'Front'))
    parts.append(cyl('lan_candle', x, ly, z0 + 0.06, 0.018, 0.12, 'trim', 'Front', 12))
    parts.append(sphere('lan_bulb', x, ly, z0 + 0.15, 0.028, 'bulb', 'Front', sub=2, scale=(1, 1, 1.4)))
    L = bpy.data.lights.new('lantern', 'POINT')
    L.energy = 8
    L.color = (1.0, 0.76, 0.46)
    L.shadow_soft_size = 0.035
    lo_ = bpy.data.objects.new('lantern_light', L)
    lo_.location = (x, ly, z0 + 0.15)
    GROUPS['Front'].objects.link(lo_)
    join(parts, 'lantern')


lantern(DL - 0.46, 1.8)
lantern(SX + 0.82, 1.8)


# 看板（座標・寸法・角欠き形状を完全維持）
def notched(w, h, r, seg=10):
    hw, hh = w / 2, h / 2
    pts = []
    for (cx, cy, a0) in ((hw, -hh, math.pi / 2), (hw, hh, math.pi), (-hw, hh, -math.pi / 2), (-hw, -hh, 0.0)):
        for k in range(seg + 1):
            a = a0 + (math.pi / 2) * (1 - k / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


outline = notched(SIGN_W, SIGN_H, SIGN_R)
bm = bmesh.new()
front = [bm.verts.new((SX + x, SIGN_Y - SIGN_D, SZ + z)) for x, z in outline]
back = [bm.verts.new((SX + x, SIGN_Y, SZ + z)) for x, z in outline]
ff = bm.faces.new(front[::-1])
bf = bm.faces.new(back)
n = len(outline)
for i in range(n):
    j = (i + 1) % n
    f = bm.faces.new([front[i], front[j], back[j], back[i]])
    f.material_index = 1
bf.material_index = 1
ff.material_index = 0
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
uvl = bm.loops.layers.uv.new('UVMap')
for f in bm.faces:
    for lp in f.loops:
        p = lp.vert.co
        lp[uvl].uv = ((p.x - SX) / SIGN_W + 0.5, (p.z - SZ) / SIGN_H + 0.5)
mesh_obj('sign_board', bm, ['sign_face', 'sign_edge'], 'Sign')
for dx in (-0.25, 0.25):
    cyl('sign_post', SX + dx, SIGN_Y + 0.008, SZ, 0.012, 0.022, 'black', 'Sign', 10, rot=('X', math.pi / 2))

# 郵便受け（看板の下。3D シングルより手前にすっきり配置）
MZ = 1.08
box('mail_plate', SX - 0.215, SX + 0.215, YF - 0.026, YF - 0.008, MZ - 0.068, MZ + 0.068, 'bronze', 'Front', bevel=0.005)
box('mail_flap', SX - 0.17, SX + 0.17, YF - 0.040, YF - 0.026, MZ - 0.012, MZ + 0.044, 'bronze', 'Front', bevel=0.004)
bpy.ops.object.text_add(location=(SX, YF - 0.041, MZ - 0.046))
tx = bpy.context.object
tx.data.body = 'MAIL'
if os.path.exists(FONT_SERIF):
    tx.data.font = bpy.data.fonts.load(FONT_SERIF, check_existing=True)
tx.data.size = 0.028
tx.data.align_x = 'CENTER'
tx.data.extrude = 0.0008
tx.rotation_euler = (math.pi / 2, 0, 0)
tx.data.materials.append(M['ink'])
bpy.ops.object.convert(target='MESH')
link(bpy.context.object, 'Front').name = 'mail_text'

# ---- ポーチ階段（石積み蹴上げ＋重厚な古材オーク踏板） ----
SW0, SW1 = DL - 0.44, DR + 0.44
S1 = YF - 0.58
S2 = S1 - 0.38
for (ya, yb, top, nm, nb) in ((S1, YF, -0.025, 'step_top', 3), (S2, S1, -0.225, 'step_low', 2)):
    # 石積みの蹴上げ土台
    box(nm + '_stone', SW0 + 0.025, SW1 - 0.025, ya + 0.025, yb, G - 0.02, top - 0.045, 'stone_wall', 'Front', bevel=0.01)
    # 重厚な古材オークの踏板（4.5cm 厚・角を丸く面取り・隙間あり）
    bw = (yb - ya) / nb
    for k in range(nb):
        box(nm + '_board', SW0 - 0.01, SW1 + 0.01, ya + k * bw + 0.005, ya + (k + 1) * bw - 0.005,
            top - 0.048, top, 'steps', 'Front', bevel=0.008)


# ---- コテージ風・古石造りのプランター（階段の両脇） ----
def cottage_planter(x, y):
    b, t_, hgt = 0.215, 0.275, 0.60
    # 下段の段付き台座
    box('planter_foot', x - b - 0.03, x + b + 0.03, y - b - 0.03, y + b + 0.03, G, G + 0.065, 'stone_planter', 'Front', bevel=0.010)
    # テーパー本体
    bm = bmesh.new()
    lo = [bm.verts.new((x + sx * b, y + sy * b, G + 0.06)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    hi = [bm.verts.new((x + sx * t_, y + sy * t_, G + hgt - 0.04)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new([lo[i], lo[j], hi[j], hi[i]])
    bm.faces.new(lo[::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.bevel(bm, geom=[e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.1], offset=0.016, segments=2, affect='EDGES')
    mesh_obj('planter_body', bm, ['stone_planter'], 'Front')
    # 4面のクラシカルな額縁モールディング
    mid_r = (b + t_) * 0.5
    for ang in range(4):
        R = Matrix.Rotation(ang * math.pi / 2, 4, 'Z')
        o = box('planter_mould', -mid_r * 0.65, mid_r * 0.65, -mid_r - 0.014, -mid_r + 0.015, G + 0.16, G + hgt - 0.14, 'stone_planter', 'Front', bevel=0.008)
        o.data.transform(Matrix.Translation((x, y, 0)) @ R)
    # 2段の巻き縁リップ（rolled rim）
    box('planter_collar', x - t_ - 0.012, x + t_ + 0.012, y - t_ - 0.012, y + t_ + 0.012, G + hgt - 0.075, G + hgt - 0.035, 'stone_planter', 'Front', bevel=0.008)
    box('planter_rim', x - t_ - 0.032, x + t_ + 0.032, y - t_ - 0.032, y + t_ + 0.032, G + hgt - 0.042, G + hgt + 0.01, 'stone_planter', 'Front', bevel=0.012)
    box('planter_soil', x - t_ + 0.015, x + t_ - 0.015, y - t_ + 0.015, y + t_ - 0.015, G + hgt - 0.055, G + hgt - 0.032, 'soil', 'Front')
    return G + hgt - 0.035


# ================= 4. 地面・花壇・3D 乱張り石畳 =================
def flat(name, pts, z, mat, group='Ground'):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z)) for x, y in pts]
    bm.faces.new(vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if f.normal.z < 0:
            f.normal_flip()
    return mesh_obj(name, bm, [mat], group)


flat('Ground', [(-32, -32), (32, -32), (32, 32), (-32, 32)], G, 'lawn')
flat('far_ground', [(-240, -240), (240, -240), (240, 240), (-240, 240)], G - 0.012, 'lawn')


def build_rolling_hills():
    """遠くの草原が水平な CG 平面に見えないよう、半径 22m〜110m の周囲に穏やかな森の丘陵を巡らせる"""
    bm = bmesh.new()
    na, nr = 72, 8
    radii = [22.0, 28.0, 36.0, 46.0, 60.0, 78.0, 96.0, 118.0]
    rings = []
    for ir, r in enumerate(radii):
        t = ir / (nr - 1)
        ring = []
        for ia in range(na):
            a = ia / na * math.tau
            # カメラの背後（南西 -120°付近）は抑えめ、建物の背後・左右の視界に自然な緩丘を作る
            hill = (0.55 + 0.45 * math.sin(a * 2.0 + 0.6) * 0.6 + 0.35 * math.cos(a * 3.0 - 1.1) + 0.20 * math.sin(a * 5.0 + 0.2))
            z = G - 0.04 + (t ** 1.45) * 6.8 * max(0.15, hill)
            ring.append(bm.verts.new((math.cos(a) * r, math.sin(a) * r, z)))
        rings.append(ring)
    for ir in range(nr - 1):
        for ia in range(na):
            ib = (ia + 1) % na
            bm.faces.new([rings[ir][ia], rings[ir][ib], rings[ir + 1][ib], rings[ir + 1][ia]]).smooth = True
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj('distant_hills', bm, ['lawn'], 'Ground')


build_rolling_hills()


def blob_poly(cx, cy, rx, ry, n=48, wob=0.14, seed=1):
    rnd = random.Random(seed)
    ph = [rnd.uniform(0, math.tau) for _ in range(4)]
    pts = []
    for i in range(n):
        a = i / n * math.tau
        k = 1 + wob * (math.sin(2 * a + ph[0]) * 0.45 + math.sin(3 * a + ph[1]) * 0.30 +
                       math.sin(5 * a + ph[2]) * 0.15 + math.sin(7 * a + ph[3]) * 0.10)
        pts.append((cx + math.cos(a) * rx * k, cy + math.sin(a) * ry * k))
    return pts


def mounded_bed(name, cx, cy, rx, ry, seed=1, h_center=0.055):
    """平らな泥の楕円ではなく、中央が緩く盛り上がり縁が自然に芝へ沈み込む有機的な花壇土"""
    pts = blob_poly(cx, cy, rx, ry, n=40, wob=0.15, seed=seed)
    bm = bmesh.new()
    ctr = bm.verts.new((cx, cy, G + h_center))
    mid = [bm.verts.new((cx + (px - cx) * 0.62, cy + (py - cy) * 0.62, G + h_center * 0.72)) for px, py in pts]
    out = [bm.verts.new((px, py, G - 0.004)) for px, py in pts]
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new([ctr, mid[i], mid[j]]).smooth = True
        bm.faces.new([mid[i], out[i], out[j], mid[j]]).smooth = True
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(name, bm, ['mulch'], 'Ground')


mounded_bed('bed_front_left', -2.0, YF - 0.85, 1.38, 0.98, seed=2)
mounded_bed('bed_left', XL - 0.80, YM - 0.1, 1.05, 3.15, seed=3)
mounded_bed('bed_front_right', XR - 0.05, YF - 0.62, 1.05, 0.85, seed=4)
mounded_bed('bed_right', XR + 0.72, YM, 0.95, 2.8, seed=5)
mounded_bed('bed_fence_right', 6.8, -1.65, 2.8, 0.78, seed=6, h_center=0.04)

# 3D 乱張り石畳（階段前の広場と手前へ緩やかに伸びるコテージ小道）
FLAG_TONES = [
    (0.95, 0.92, 0.86, 1.0),  # 温かなコッツウォルズ砂岩色
    (0.84, 0.83, 0.80, 1.0),  # 落ち着いた灰石
    (0.90, 0.85, 0.77, 1.0),  # 淡いハニーベージュ
    (0.76, 0.77, 0.75, 1.0),  # 濃いスレート石
    (0.88, 0.87, 0.82, 1.0),  # 自然な生成り石
]


def build_flagstone_path():
    """不揃いの面取り自然石を 3D 板として敷き詰め、目地から芝・苔・土が覗く小道を作る"""
    # 目地の土・苔の下地（縁が直線になりすぎないよう控えめに配置）
    flat('paving_bed', [
        (SW0 - 0.40, S2 + 0.04), (SW1 + 1.30, S2 + 0.04),
        (SW1 + 1.22, S2 - 1.10), (SW0 - 0.36, S2 - 1.10),
    ], G + 0.002, 'mulch', 'Ground')

    rnd = random.Random(401)
    bm = bmesh.new()
    clayer = bm.loops.layers.color.new('piece_tint')
    SLABS = []

    def add_slab(cx, cy, wx, wy, ang, dz, thick=0.032):
        # 6〜8 角形の自然な不規則角丸スラブ
        ns = rnd.choice([6, 7, 8])
        pts = []
        hx, hy = wx * 0.5, wy * 0.5
        # 四角寄りの自然な乱形石
        base_corners = [(-hx, -hy), (0.0, -hy * rnd.uniform(0.95, 1.05)), (hx, -hy),
                        (hx * rnd.uniform(0.95, 1.05), 0.0), (hx, hy),
                        (0.0, hy * rnd.uniform(0.95, 1.05)), (-hx, hy), (-hx * rnd.uniform(0.95, 1.05), 0.0)]
        ca, sa = math.cos(ang), math.sin(ang)
        for px, py in base_corners[:ns] if ns < 8 else base_corners:
            px += rnd.uniform(-0.025, 0.025)
            py += rnd.uniform(-0.025, 0.025)
            rx = px * ca - py * sa + cx
            ry = px * sa + py * ca + cy
            pts.append((rx, ry))
        # 角を丸める（踏まれて角の取れた石）: 角ごとに、手前と先の辺の途中を結ぶ弧に置き換える
        rp = []
        for i, c in enumerate(pts):
            a, b = pts[i - 1], pts[(i + 1) % len(pts)]
            la, lb_ = math.dist(a, c), math.dist(b, c)
            r = min(0.055, la * 0.3, lb_ * 0.3)
            s_ = (c[0] + (a[0] - c[0]) / la * r, c[1] + (a[1] - c[1]) / la * r)
            e_ = (c[0] + (b[0] - c[0]) / lb_ * r, c[1] + (b[1] - c[1]) / lb_ * r)
            for q in (0.0, 0.5, 1.0):
                rp.append(tuple((1 - q) ** 2 * s_[k] + 2 * q * (1 - q) * c[k] + q * q * e_[k] for k in (0, 1)))
        pts = rp
        SLABS.append(pts)
        cb = bmesh.new()
        bot = [cb.verts.new((x, y, G + dz)) for x, y in pts]
        top = [cb.verts.new((x, y, G + dz + thick)) for x, y in pts]
        cb.faces.new(top)
        cb.faces.new(bot[::-1])
        m = len(pts)
        for i in range(m):
            j = (i + 1) % m
            cb.faces.new([bot[i], bot[j], top[j], top[i]])
        bmesh.ops.recalc_face_normals(cb, faces=cb.faces)
        bmesh.ops.bevel(cb, geom=[e for e in cb.edges if e.verts[0].co.z > G + dz + 0.01 and e.verts[1].co.z > G + dz + 0.01],
                        offset=0.013, segments=2, affect='EDGES', profile=0.55)
        tone = rnd.choice(FLAG_TONES)
        mul = rnd.uniform(0.93, 1.07)
        tone = (tone[0] * mul, tone[1] * mul, tone[2] * mul, 1.0)
        # メイン bm に結合しつつ頂点色を付与
        vmap = [bm.verts.new(v.co) for v in cb.verts]
        for f in cb.faces:
            nf = bm.faces.new([vmap[v.index] for v in f.verts])
            for lp in nf.loops:
                lp[clayer] = tone
        cb.free()

    # 1) 階段前の広場エリア（乱張りグリッド＋ゆらぎ）
    y = S2 - 0.18
    row = 0
    while y > S2 - 1.48:
        x_lo = SW0 - 0.56 + rnd.uniform(-0.04, 0.06)
        x_hi = SW1 + 1.45 + rnd.uniform(-0.06, 0.04)
        x = x_lo + (0.14 if row % 2 else 0.0)
        dy = rnd.uniform(0.36, 0.46)
        while x < x_hi - 0.16:
            dx = rnd.uniform(0.38, 0.58)
            if x + dx > x_hi:
                dx = max(0.24, x_hi - x)
            add_slab(x + dx * 0.5, y - dy * 0.5, dx - 0.05, dy - 0.05, rnd.uniform(-0.05, 0.05), rnd.uniform(-0.002, 0.002))
            x += dx
        y -= dy
        row += 1

    # 2) 広場から左手前へ曲がりながら抜ける小道（中心線は garden_path.py）
    sp = 0.0
    while GP.at(sp)[1] > min(S2 - 1.54, y - 0.03):
        sp += 0.05
    while sp < GP.LENGTH - 0.3:
        dy = rnd.uniform(0.40, 0.54)
        w_path = GP.WIDTH + rnd.uniform(-0.14, 0.16)
        n_col = rnd.choice([2, 2, 3])
        a = -w_path * 0.5 + rnd.uniform(-0.09, 0.09)  # 縁をそろえない
        for c in range(n_col):
            dx = (w_path / n_col) * rnd.uniform(0.84, 1.16)
            if c == n_col - 1:
                dx = max(0.26, w_path * 0.5 - a)
            ss = sp + dy * 0.5 + rnd.uniform(-0.03, 0.03)
            sx_, sy_ = GP.side(ss, a + dx * 0.5)
            add_slab(sx_, sy_, dx - 0.07, dy - 0.07, GP.at(ss)[2] + rnd.uniform(-0.07, 0.07), rnd.uniform(-0.002, 0.002))
            a += dx
        sp += dy
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    st = mesh_obj('flagstones', bm, ['flagstone'], 'Yard')

    # 目地: 石の天端より 8mm ほど下まで砂を詰める（黒い穴に見えないように）。外へ向かって地面へなだらかに落とす
    def inside(x, y, poly):
        c, j = False, len(poly) - 1
        for i in range(len(poly)):
            (xi, yi), (xj, yj) = poly[i], poly[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                c = not c
            j = i
        return c
    boxes = [(min(p[0] for p in q), max(p[0] for p in q), min(p[1] for p in q), max(p[1] for p in q), q) for q in SLABS]

    def near_slab(x, y, d):
        return any(a - d < x < b + d and c - d < y < e + d for a, b, c, e, _ in boxes)
    step = 0.05
    bx0, bx1 = min(b[0] for b in boxes) - 0.12, max(b[1] for b in boxes) + 0.12
    by0, by1 = min(b[2] for b in boxes) - 0.12, max(b[3] for b in boxes) + 0.12
    # 花壇の土に潜る所は作らない（潜った面は真っ黒に焼け、平らな地面の画像の上に黒い抜けとして出る）
    beds = []
    for o_ in bpy.data.objects:
        if o_.name.startswith('bed_') and o_.type == 'MESH':
            beds.append(BVHTree.FromPolygons([o_.matrix_world @ v.co for v in o_.data.vertices], [tuple(p.vertices) for p in o_.data.polygons]))

    def buried(cs, z):
        for cx, cy in cs:
            for t_ in beds:
                h = t_.ray_cast(Vector((cx, cy, G + 1.0)), Vector((0, 0, -1)))[0]
                if h is not None and h.z > z - 0.004:
                    return True
        return False
    sb = bmesh.new()
    vs = {}

    def V(i, j):
        if (i, j) not in vs:
            x, y = bx0 + i * step, by0 + j * step
            k = 1.0 if near_slab(x, y, 0.035) else 0.0
            z = G + (0.023 + rnd.uniform(-0.002, 0.003) if k else -0.012)
            vs[(i, j)] = sb.verts.new((x + rnd.uniform(-0.008, 0.008), y + rnd.uniform(-0.008, 0.008), z))
        return vs[(i, j)]
    for i in range(int((bx1 - bx0) / step)):
        for j in range(int((by1 - by0) / step)):
            x, y = bx0 + (i + 0.5) * step, by0 + (j + 0.5) * step
            if not near_slab(x, y, 0.06):
                continue
            # 石の真下に隠れる升目は作らない
            cs = [(bx0 + (i + a) * step, by0 + (j + b) * step) for a in (0, 1) for b in (0, 1)]
            if any(all(inside(cx, cy, q) for cx, cy in cs) for a, b, c, e, q in boxes if a < x < b and c < y < e):
                continue
            if buried(cs, G + 0.023):
                continue
            sb.faces.new((V(i, j), V(i + 1, j), V(i + 1, j + 1), V(i, j + 1))).smooth = True
    mesh_obj('joint_sand', sb, ['joint_sand'], 'Yard')
    # 階段と石畳の間: 地面は真上から撮った画像なので、階段の下の暗がりがにじむ。落ち葉の土を実際の面で敷く
    mb = bmesh.new()
    mx0, mx1, my0, my1 = SW0 - 0.75, SW1 + 1.55, S2 - 0.32, S2 + 0.06
    nx_ = 48
    grid_ = [[mb.verts.new((mx0 + (mx1 - mx0) * i / nx_, my0 + (my1 - my0) * j / 6, G + 0.012 + rnd.uniform(-0.004, 0.004))) for j in range(7)] for i in range(nx_ + 1)]
    for i in range(nx_):
        for j in range(6):
            if buried([v.co.xy for v in (grid_[i][j], grid_[i + 1][j], grid_[i + 1][j + 1], grid_[i][j + 1])], G + 0.012):
                continue
            mb.faces.new((grid_[i][j], grid_[i + 1][j], grid_[i + 1][j + 1], grid_[i][j + 1])).smooth = True
    mesh_obj('step_mulch', mb, ['mulch'], 'Yard')
    # 小石: 目地と石畳の縁に散らす
    pb = bmesh.new()
    pl = pb.loops.layers.color.new('piece_tint')
    n_p = 0
    for _ in range(9000):
        if n_p >= 520:
            break
        x, y = rnd.uniform(bx0, bx1), rnd.uniform(by0, by1)
        if not near_slab(x, y, 0.03) or any(inside(x, y, q) for a, b, c, e, q in boxes if a < x < b and c < y < e):
            continue
        r = rnd.uniform(0.006, 0.014)
        M_ = Matrix.Translation((x, y, G + 0.025)) @ Matrix.Rotation(rnd.uniform(0, 6.28), 4, 'Z') @ Matrix.Diagonal((r, r * rnd.uniform(0.6, 0.95), r * 0.55, 1))
        res = bmesh.ops.create_icosphere(pb, subdivisions=1, radius=1.0, matrix=M_)
        g = rnd.uniform(0.34, 0.62)
        tone = (g * 1.05, g * 0.98, g * 0.87, 1.0)
        for f in {f for v in res['verts'] for f in v.link_faces}:
            f.smooth = True
            for lp in f.loops:
                lp[pl] = tone
        n_p += 1
    mesh_obj('pebbles', pb, ['pebble'], 'Yard')
    print('PATH slabs', len(SLABS), 'pebbles', n_p)
    return st


build_flagstone_path()


# ================= 5. 柵（本物の手割り丸太柵＆経年木板塀） =================
FENCE_POST_BASES = []  # 柵の根元に草・苔を植えるための座標記録


def make_hewn_post(name, x, y, h=1.24, r_base=0.074, r_top=0.064, seed=1):
    """不揃いな手割り丸太の支柱（有機的な歪み・割肌面取り・風化した斜め天端・ほぞ穴溝）"""
    rnd = random.Random(seed)
    bm = bmesh.new()
    segs = 18
    rings_z = 11
    lean_x = rnd.uniform(-0.018, 0.018)
    lean_y = rnd.uniform(-0.018, 0.018)
    rot0 = rnd.uniform(0, math.tau)
    # 割木らしい非円形プロファイル（角度ごとの半径倍率）
    ang_r = [1.0 + 0.12 * math.sin(3 * (k / segs * math.tau) + rot0) +
             0.08 * math.cos(5 * (k / segs * math.tau) - rot0) + rnd.uniform(-0.05, 0.05) for k in range(segs)]
    rings = []
    for iz in range(rings_z + 1):
        t = iz / rings_z
        zz = G - 0.05 + (h + 0.05) * t
        rad = r_base * (1 - t) + r_top * t
        if t > 0.94:  # 天端を少し面取り
            rad *= 0.88
        cx = x + lean_x * t + math.sin(t * math.pi) * rnd.uniform(-0.008, 0.008)
        cy = y + lean_y * t + math.sin(t * math.pi) * rnd.uniform(-0.008, 0.008)
        ring = []
        for k in range(segs):
            a = k / segs * math.tau
            rk = rad * ang_r[k] * (1.0 + rnd.uniform(-0.025, 0.025))
            # 天端を微妙に斜めカット（雨仕舞い）
            dz_top = (math.cos(a) * 0.014 if iz == rings_z else 0.0)
            ring.append(bm.verts.new((cx + math.cos(a) * rk, cy + math.sin(a) * rk, zz + dz_top)))
        rings.append(ring)
    for iz in range(rings_z):
        for k in range(segs):
            kn = (k + 1) % segs
            f = bm.faces.new([rings[iz][k], rings[iz][kn], rings[iz + 1][kn], rings[iz + 1][k]])
            f.smooth = True
    bm.faces.new(rings[-1])
    bm.faces.new(rings[0][::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # 樹皮・木目が柱の縦方向（V）に素直に流れる円筒 UV
    uvl = bm.loops.layers.uv.new('UVMap')
    for f in bm.faces:
        for lp in f.loops:
            v = lp.vert.co
            a = math.atan2(v.y - y, v.x - x)
            lp[uvl].uv = ((a / math.tau + 0.5) * 0.65, (v.z - G) * 0.9)
    return mesh_obj(name, bm, ['split_rail'], 'Yard')


def make_split_rail(name, p0, p1, z, seed=1):
    """手割り杉・栗の横木（断面が丸ではなく割木の五角／楔形、自然な反り、ほぞ差し込み用に両端を細く削る）"""
    rnd = random.Random(seed)
    bm = bmesh.new()
    p0, p1 = Vector((p0.x, p0.y, z)), Vector((p1.x, p1.y, z))
    d = p1 - p0
    L = d.length
    fwd = d.normalized()
    side = Vector((-fwd.y, fwd.x, 0))
    up = Vector((0, 0, 1))
    # 割り材の断面（丸太を 4 つ割りにしたような不規則 7 角形）
    base_prof = [
        (-0.044, -0.026), (-0.012, -0.046), (0.036, -0.034),
        (0.048, 0.010), (0.024, 0.048), (-0.022, 0.042), (-0.046, 0.012),
    ]
    rot_p = rnd.uniform(-0.4, 0.4)
    cr, sr = math.cos(rot_p), math.sin(rot_p)
    prof = [(u * cr - v * sr, u * sr + v * cr) for u, v in base_prof]
    bow_z = rnd.uniform(-0.024, 0.020)
    bow_s = rnd.uniform(-0.020, 0.020)
    nst = 14
    rings = []
    # 両端をほぞ穴の奥まで少し突き出す
    for i in range(nst + 1):
        t = i / nst
        s_pos = -0.07 + (L + 0.14) * t
        # 端部はほぞ穴へ差し込むためわずかに細く削る
        end_taper = 0.72 + 0.28 * min(1.0, min(t, 1.0 - t) / 0.12)
        bend = math.sin(t * math.pi)
        ctr = p0 + fwd * s_pos + up * (bow_z * bend + rnd.uniform(-0.003, 0.003)) + side * (bow_s * bend + rnd.uniform(-0.003, 0.003))
        ring = []
        for u, v in prof:
            uu = u * end_taper * (1.0 + rnd.uniform(-0.06, 0.06))
            vv = v * end_taper * (1.0 + rnd.uniform(-0.06, 0.06))
            ring.append(bm.verts.new(ctr + side * uu + up * vv))
        rings.append(ring)
    m = len(prof)
    uvl = bm.loops.layers.uv.new('UVMap')
    for i in range(nst):
        for k in range(m):
            kn = (k + 1) % m
            f = bm.faces.new([rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]])
            f.smooth = True
            # 木目が横木の長手方向（V）に沿って素直に走る UV（斜め縞を解消）
            u0, u1 = (k / m) * 0.55, ((k + 1) / m) * 0.55
            v0, v1 = (i / nst) * L * 0.75, ((i + 1) / nst) * L * 0.75
            for lp, uv_c in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uvl].uv = uv_c
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_obj(name, bm, ['split_rail'], 'Yard')


def build_split_rail_fence(pts_xy, seed=500):
    """手割り支柱＋各スパンごとに 2 段の割木横木をほぞ差しした本格スプリットレール柵"""
    parts = []
    rnd = random.Random(seed)
    posts = [Vector(p) for p in pts_xy]
    for i, p in enumerate(posts):
        FENCE_POST_BASES.append((p.x, p.y))
        parts.append(make_hewn_post(f'rail_post_{i}', p.x, p.y, h=rnd.uniform(1.18, 1.28), seed=seed + i * 7))
    for i in range(len(posts) - 1):
        p0, p1 = posts[i], posts[i + 1]
        for j, z in enumerate((G + 0.48, G + 0.92)):
            # 交互に前後にわずかにずらして重ね差し（lap-jointed mortise）を表現
            off = Vector((-(p1 - p0).y, (p1 - p0).x)).normalized() * ((0.016 if (i + j) % 2 else -0.016))
            parts.append(make_split_rail(f'rail_{i}_{j}', p0 + off, p1 + off, z + rnd.uniform(-0.012, 0.012), seed=seed + 50 + i * 11 + j))
    return join(parts, 'split_rail')


# 左の曲がり柵（4 本＋1 本＝計 5 本の支柱で自然な折れ角を繋ぐ）
p_a, p_b, p_c = Vector((-8.5, -6.4)), Vector((-3.6, -4.3)), Vector((-3.3, -1.8))
fence_pts = [p_a, p_a.lerp(p_b, 1 / 3), p_a.lerp(p_b, 2 / 3), p_b, p_c]
build_split_rail_fence([(p.x, p.y) for p in fence_pts], seed=501)

# 右の経年木板塀（角柱＋ピラミッド笠＋横桟＋地際土留め板＋1枚ずつ反りと色の違う縦板＋釘頭）
BOARD_TONES = [
    (0.86, 0.80, 0.72, 1.0),
    (0.76, 0.72, 0.66, 1.0),
    (0.92, 0.86, 0.78, 1.0),
    (0.70, 0.65, 0.59, 1.0),
    (0.82, 0.78, 0.73, 1.0),
]


def build_board_fence(p0, p1, h=1.78, seed=600):
    rnd = random.Random(seed)
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = d.length
    ang = math.atan2(d.y, d.x)
    M_ = Matrix.Translation(p0.to_3d()) @ Matrix.Rotation(ang, 4, 'Z')
    parts = []

    # 1) 1.8m おきの 10.5cm 角柱＋ピラミッド柱頭キャップ
    n_posts = max(2, int(round(L / 1.85)) + 1)
    for i in range(n_posts):
        px = L * i / (n_posts - 1)
        wp = M_ @ Vector((px, 0.0, 0.0))
        FENCE_POST_BASES.append((wp.x, wp.y))
        post = box(f'bf_post_{i}', px - 0.055, px + 0.055, -0.025, 0.085, G - 0.04, G + h + 0.08, 'split_rail', 'Yard', bevel=0.008)
        post.data.transform(M_)
        parts.append(post)
        # ピラミッド笠
        bm_c = bmesh.new()
        b0 = [bm_c.verts.new((px + sx * 0.068, 0.03 + sy * 0.068, G + h + 0.075)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        b1 = [bm_c.verts.new((px + sx * 0.068, 0.03 + sy * 0.068, G + h + 0.10)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        ap = bm_c.verts.new((px, 0.03, G + h + 0.145))
        for k in range(4):
            kn = (k + 1) % 4
            bm_c.faces.new([b0[k], b0[kn], b1[kn], b1[k]])
            bm_c.faces.new([b1[k], b1[kn], ap])
        bm_c.faces.new(b0[::-1])
        bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces)
        cap = mesh_obj(f'bf_cap_{i}', bm_c, ['split_rail'], 'Yard')
        cap.data.transform(M_)
        parts.append(cap)

    # 2) 地際の土留め板（gravel board）と裏の横桟 2 本＋上端の笠木レール
    gb = box('bf_gravel', 0, L, -0.012, 0.026, G - 0.02, G + 0.14, 'split_rail', 'Yard', bevel=0.004)
    gb.data.transform(M_)
    parts.append(gb)
    for rz in (G + 0.42, G + h - 0.36):
        rl = box('bf_rail', 0, L, 0.022, 0.076, rz - 0.048, rz + 0.048, 'split_rail', 'Yard', bevel=0.004)
        rl.data.transform(M_)
        parts.append(rl)

    # 3) 1枚ずつ幅・高さ・反り・色味・UVが異なる縦板＋錆びた釘頭
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    clayer = bm.loops.layers.color.new('piece_tint')
    bm_nails = bmesh.new()
    x = 0.0
    while x < L - 0.02:
        bw = rnd.uniform(0.125, 0.155)
        x2 = min(x + bw, L)
        if L - x2 < 0.06:
            x2 = L
        gap = rnd.uniform(0.005, 0.009)
        xa, xb = x, x2 - gap
        hh = h + rnd.uniform(-0.018, 0.018)
        yb = rnd.uniform(-0.005, 0.005)
        yt = yb + rnd.uniform(-0.008, 0.008)  # わずかな前後の反り
        thick = 0.022
        # 少し丸みのある尖り頭（ドギーイヤー／ピケット）
        pts_2d = [
            (xa, G + 0.12), (xb, G + 0.12),
            (xb, G + hh - 0.055), ((xa + xb) * 0.5, G + hh), (xa, G + hh - 0.055),
        ]
        front_v = [bm.verts.new(M_ @ Vector((px, yb + (yt - yb) * ((pz - G) / h), pz))) for px, pz in pts_2d]
        back_v = [bm.verts.new(M_ @ Vector((px, yb + thick + (yt - yb) * ((pz - G) / h), pz))) for px, pz in pts_2d]
        tone = rnd.choice(BOARD_TONES)
        mul = rnd.uniform(0.92, 1.08)
        tone = (tone[0] * mul, tone[1] * mul, tone[2] * mul, 1.0)
        u0, v0 = rnd.uniform(0.0, 0.7), rnd.uniform(0.0, 0.4)
        ff = bm.faces.new(front_v)
        bf = bm.faces.new(back_v[::-1])
        for f in (ff, bf):
            for lp in f.loops:
                lp[clayer] = tone
                co_l = M_.inverted() @ lp.vert.co
                lp[uvl].uv = (u0 + (co_l.x - xa) * 1.4, v0 + (co_l.z - G) * 0.55)
        m = len(pts_2d)
        for k in range(m):
            kn = (k + 1) % m
            sf = bm.faces.new([front_v[k], front_v[kn], back_v[kn], back_v[k]])
            for lp in sf.loops:
                lp[clayer] = tone
                lp[uvl].uv = (u0 + 0.05, v0 + 0.05)
        # 2 段の横桟位置に小さな釘頭（各板 2 発×2 段）
        for nz in (G + 0.42, G + h - 0.36):
            for nx in (xa + (xb - xa) * 0.28, xa + (xb - xa) * 0.72):
                ny = yb + (yt - yb) * ((nz - G) / h) - 0.002
                pos_n = M_ @ Vector((nx, ny, nz))
                bmesh.ops.create_icosphere(bm_nails, subdivisions=1, radius=0.0055,
                                           matrix=Matrix.Translation(pos_n))
        x = x2
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    parts.append(mesh_obj('bf_boards', bm, ['board_fence'], 'Yard'))
    parts.append(mesh_obj('bf_nails', bm_nails, ['black'], 'Yard'))
    return join(parts, f'board_fence_{seed}')


build_board_fence((4.4, -1.2), (11.0, -1.2), h=1.78, seed=601)
build_board_fence((4.4, -1.2), (4.4, 5.2), h=1.78, seed=602)


# ================= 6. イングリッシュ・コテージガーデン植栽 =================
# 葉カード（中央で緩く折れて先が垂れる高精細葉メッシュ。UV は 0..1 全体）
def add_leaf_card(bm, uvl, clayer, base, direction, up, length, width, curl=0.28, segs=5, tone=(1, 1, 1, 1), fold_amt=0.16):
    d = direction.normalized()
    side = d.cross(up)
    if side.length < 1e-4:
        side = d.cross(Vector((1, 0, 0)))
    side.normalize()
    nrm = side.cross(d).normalized()
    rows = []
    for i in range(segs + 1):
        tt = i / segs
        droop = -curl * length * (tt ** 1.8)
        c = base + d * (length * tt) + nrm * droop
        row = []
        for si, s in enumerate((-1.0, 0.0, 1.0)):
            fold = abs(s) * width * fold_amt * math.sin(math.pi * tt)
            p = c + side * (s * width * 0.5) + nrm * fold
            row.append((bm.verts.new(p), (si * 0.5, tt)))
        rows.append(row)
    for i in range(segs):
        for k in range(2):
            vs = [rows[i][k], rows[i][k + 1], rows[i + 1][k + 1], rows[i + 1][k]]
            f = bm.faces.new([v for v, _ in vs])
            f.smooth = True
            for lp, (_, uv) in zip(f.loops, vs):
                lp[uvl].uv = uv
                lp[clayer] = tone


def add_floret_quad(bm, uvl, clayer, center, normal, radius, rot_a, cup=0.22, tone=(1, 1, 1, 1)):
    """4 弁の装飾花（中央がわずかにくぼむ 5 頂点カップ形状）"""
    n = normal.normalized()
    ref = Vector((0, 0, 1)) if abs(n.z) < 0.92 else Vector((1, 0, 0))
    u = n.cross(ref).normalized()
    v = n.cross(u).normalized()
    ca, sa = math.cos(rot_a), math.sin(rot_a)
    u2 = u * ca + v * sa
    v2 = -u * sa + v * ca
    # 中心 1 点＋周囲 4 隅（4 枚の三角形で立体的なカップになる）
    vc = bm.verts.new(center - n * (radius * cup))
    corners = [
        (bm.verts.new(center + (-u2 - v2) * radius), (0.0, 0.0)),
        (bm.verts.new(center + (u2 - v2) * radius), (1.0, 0.0)),
        (bm.verts.new(center + (u2 + v2) * radius), (1.0, 1.0)),
        (bm.verts.new(center + (-u2 + v2) * radius), (0.0, 1.0)),
    ]
    for i in range(4):
        j = (i + 1) % 4
        f = bm.faces.new([vc, corners[i][0], corners[j][0]])
        f.smooth = True
        for lp, uv in zip(f.loops, ((0.5, 0.5), corners[i][1], corners[j][1])):
            lp[uvl].uv = uv
            lp[clayer] = tone


def build_hydrangea(x, y, z0, scale=1.0, n_heads=11, seed=700, blush='cream'):
    """本物のモップヘッド紫陽花:
    木質の枝＋深い鋸歯葉（hydrangea_leaf.png）＋各花房 55〜70 個の 4 弁装飾花（hydrangea_floret.png）。
    雪玉のような球は一切使わず、繊細な小花の重なりでふんわりとした花房を作る。
    """
    rnd = random.Random(seed)
    # 1) 葉（濃い緑・鋸歯葉）
    bm_l = bmesh.new()
    uvl_l = bm_l.loops.layers.uv.new('UVMap')
    cl_l = bm_l.loops.layers.color.new('leaf_tint')
    c = Vector((x, y, z0 + 0.04 * scale))
    for i in range(int(95 * scale)):
        a = rnd.uniform(0, math.tau)
        el = rnd.uniform(-0.10, 0.95)
        dvec = Vector((math.cos(a) * math.cos(el), math.sin(a) * math.cos(el), math.sin(el) * 0.85 + 0.12))
        rr = rnd.uniform(0.04, 0.22) * scale
        base = c + Vector((math.cos(a) * rr, math.sin(a) * rr, rnd.uniform(0.0, 0.24) * scale))
        t_mul = rnd.uniform(0.84, 1.14)
        add_leaf_card(bm_l, uvl_l, cl_l, base, dvec, Vector((0, 0, 1)),
                      rnd.uniform(0.18, 0.26) * scale, rnd.uniform(0.12, 0.17) * scale,
                      curl=rnd.uniform(0.28, 0.48), segs=5, tone=(t_mul * 0.95, t_mul, t_mul * 0.92, 1.0))
    o_leaves = mesh_obj(f'hyd_leaves_{seed}', bm_l, ['hyd_leaf'], 'Plants')

    # 2) 花房（各花房 60 個の小花を半球状に密に重ねる）＋細い枝
    bm_f = bmesh.new()
    uvl_f = bm_f.loops.layers.uv.new('UVMap')
    cl_f = bm_f.loops.layers.color.new('leaf_tint')
    bm_s = bmesh.new()
    if blush == 'blue':
        floret_tones = [(0.82, 0.90, 1.0, 1.0), (0.88, 0.93, 1.0, 1.0), (0.94, 0.96, 0.98, 1.0), (0.76, 0.84, 0.97, 1.0)]
    else:
        floret_tones = [(1.0, 0.98, 0.92, 1.0), (0.98, 0.98, 0.88, 1.0), (1.0, 0.97, 0.94, 1.0), (0.93, 0.95, 0.83, 1.0)]
    for hi in range(n_heads):
        a = (hi / max(1, n_heads)) * math.tau * 1.618 + rnd.uniform(-0.25, 0.25)
        r = (0.02 if hi == 0 else rnd.uniform(0.11, 0.30)) * scale
        hz = z0 + (0.44 - (r / max(0.1, scale)) * 0.58 + rnd.uniform(-0.04, 0.04)) * scale
        hctr = Vector((x + math.cos(a) * r, y + math.sin(a) * r, hz))
        hr = rnd.uniform(0.085, 0.115) * scale
        # 花房の芯（小花の隙間から薄緑の蕾芯がほんのり覗くように小さく配置）
        bmesh.ops.create_icosphere(bm_s, subdivisions=1, radius=hr * 0.42, matrix=Matrix.Translation(hctr))
        # 花房を支える細い茎
        stem_dir = (hctr - c).normalized()
        s_len = (hctr - c).length
        q_rot = Vector((0, 0, 1)).rotation_difference(stem_dir).to_matrix().to_4x4()
        bmesh.ops.create_cone(bm_s, cap_ends=False, segments=5, radius1=0.007 * scale, radius2=0.005 * scale,
                              depth=s_len, matrix=Matrix.Translation((hctr + c) * 0.5) @ q_rot)
        # 58 個の 4 弁装飾花を黄金角フィボナッチ分布＋有機的ゆらぎで配置
        nf = 58
        for fi in range(nf):
            # 上半球〜側面（-0.25..1.0）
            z_u = -0.22 + 1.22 * (fi + 0.5) / nf
            phi = fi * 2.39996 + rnd.uniform(-0.2, 0.2)
            rad_u = math.sqrt(max(0.0, 1.0 - z_u * z_u))
            nrm = Vector((rad_u * math.cos(phi), rad_u * math.sin(phi), z_u)).normalized()
            fpos = hctr + nrm * (hr * rnd.uniform(0.76, 1.08))
            fnrm = (nrm + Vector((rnd.uniform(-0.35, 0.35), rnd.uniform(-0.35, 0.35), rnd.uniform(-0.2, 0.35)))).normalized()
            tone = rnd.choice(floret_tones)
            # 内側の花ほどほんのり影色にして立体感を深める
            dep = 0.86 + 0.14 * ((fpos - hctr).length / max(0.01, hr))
            tone = (tone[0] * dep, tone[1] * dep, tone[2] * dep, 1.0)
            add_floret_quad(bm_f, uvl_f, cl_f, fpos, fnrm, rnd.uniform(0.022, 0.032) * scale,
                            rnd.uniform(0, math.tau), cup=0.24, tone=tone)
    o_florets = mesh_obj(f'hyd_florets_{seed}', bm_f, ['hyd_floret'], 'Plants')
    o_stems = mesh_obj(f'hyd_stems_{seed}', bm_s, ['stem_green'], 'Plants')
    return o_leaves, o_florets, o_stems


def build_hosta(x, y, z0=G, scale=1.0, seed=750):
    """斑入りギボウシ（幅広の心形葉が放射状に優雅に弧を描いて広がる）"""
    rnd = random.Random(seed)
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    cl = bm.loops.layers.color.new('leaf_tint')
    n_leaves = 20
    for i in range(n_leaves):
        tier = 0 if i < 8 else 1
        a = (i / n_leaves) * math.tau + rnd.uniform(-0.22, 0.22)
        el = rnd.uniform(0.55, 0.95) if tier == 0 else rnd.uniform(0.22, 0.52)
        d = Vector((math.cos(a) * math.cos(el), math.sin(a) * math.cos(el), math.sin(el)))
        t_m = rnd.uniform(0.90, 1.10)
        add_leaf_card(bm, uvl, cl, Vector((x + math.cos(a) * 0.03, y + math.sin(a) * 0.03, z0 + 0.02)),
                      d, Vector((0, 0, 1)),
                      rnd.uniform(0.28, 0.40) * scale, rnd.uniform(0.18, 0.26) * scale,
                      curl=rnd.uniform(0.42, 0.62), segs=6, tone=(t_m, t_m, t_m, 1.0), fold_amt=0.22)
    return mesh_obj(f'hosta_{seed}', bm, ['hosta_leaf'], 'Plants')


def bud(bm, r, m):
    """小さなつぼみ（八面体）"""
    v = [bm.verts.new(m @ (Vector(c) * r)) for c in ((1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((v[i], v[j], v[4])).smooth = True
        bm.faces.new((v[j], v[i], v[5])).smooth = True


def build_lavender(x, y, z0=G, scale=1.0, seed=800):
    """イングリッシュ・ラベンダー: 銀緑色の細葉の株立ち＋3D の小花を段状に付けた細い花穂"""
    rnd = random.Random(seed)
    bm_leaf = bmesh.new()
    bm_blm = bmesh.new()
    ctr = Vector((x, y, z0 + 0.02))
    # 1) 銀緑の細い葉（約 90 本がドーム状に広がる）
    for i in range(int(85 * scale)):
        a = rnd.uniform(0, math.tau)
        el = rnd.uniform(0.22, 1.25)
        d = Vector((math.cos(a) * math.cos(el), math.sin(a) * math.cos(el), math.sin(el))).normalized()
        side = Vector((-math.sin(a), math.cos(a), 0))
        L = rnd.uniform(0.18, 0.30) * scale
        w = 0.008 * scale
        p0 = ctr + Vector((math.cos(a) * rnd.uniform(0, 0.08), math.sin(a) * rnd.uniform(0, 0.08), 0))
        p1 = p0 + d * (L * 0.55) + Vector((0, 0, 0.015))
        p2 = p0 + d * L + Vector((0, 0, -0.04 * scale))
        v0, v1 = bm_leaf.verts.new(p0 - side * w), bm_leaf.verts.new(p0 + side * w)
        v2, v3 = bm_leaf.verts.new(p1 + side * w * 0.8), bm_leaf.verts.new(p1 - side * w * 0.8)
        v4 = bm_leaf.verts.new(p2)
        bm_leaf.faces.new([v0, v1, v2, v3])
        bm_leaf.faces.new([v3, v2, v4])
    # 2) 花穂（26〜34 本の細い茎＋各茎の上部に 5 段の小さな 3D 紫花蕾）
    for i in range(int(30 * scale)):
        a = rnd.uniform(0, math.tau)
        tilt = rnd.uniform(0.12, 0.58)
        d = Vector((math.cos(a) * math.sin(tilt), math.sin(a) * math.sin(tilt), math.cos(tilt))).normalized()
        stem_h = rnd.uniform(0.36, 0.54) * scale
        p_base = ctr + Vector((math.cos(a) * rnd.uniform(0, 0.09), math.sin(a) * rnd.uniform(0, 0.09), 0.04))
        p_top = p_base + d * stem_h
        q_rot = Vector((0, 0, 1)).rotation_difference(d).to_matrix().to_4x4()
        bmesh.ops.create_cone(bm_leaf, cap_ends=False, segments=4, radius1=0.0035, radius2=0.0022,
                              depth=stem_h, matrix=Matrix.Translation((p_base + p_top) * 0.5) @ q_rot)
        # 花穂の上部 30% に輪生する小さな紫の花蕾（4 段×4 粒）
        for wi, t in enumerate((0.72, 0.80, 0.87, 0.93, 0.98)):
            wp = p_base + d * (stem_h * t)
            r_ring = (0.012 - wi * 0.0014) * scale
            n_b = 4 if wi < 4 else 2
            for k in range(n_b):
                ba = k * math.tau / n_b + wi * 0.8 + rnd.uniform(-0.2, 0.2)
                off = Vector((math.cos(ba) * r_ring, math.sin(ba) * r_ring, rnd.uniform(-0.005, 0.005)))
                bud(bm_blm, rnd.uniform(0.009, 0.013) * scale,
                    Matrix.Translation(wp + off) @ Matrix.Diagonal((0.8, 0.8, 1.35, 1.0)))
    o1 = mesh_obj(f'lav_foliage_{seed}', bm_leaf, ['lav_leaf'], 'Plants')
    o2 = mesh_obj(f'lav_blooms_{seed}', bm_blm, ['lav_bloom'], 'Plants')
    return o1, o2


def build_delphinium_cluster(x, y, z0=G, n_spires=5, height=1.18, seed=850, tones=None):
    """デルフィニウム／カンパニュラの花穂: コテージ壁際を彩る優しいダスティブルーの縦のアクセント"""
    rnd = random.Random(seed)
    bm_s = bmesh.new()
    bm_f = bmesh.new()
    uvl_f = bm_f.loops.layers.uv.new('UVMap')
    cl_f = bm_f.loops.layers.color.new('leaf_tint')
    fmat = 'floret' if tones else 'delph_flower'  # tones を渡すと、白い花に色を掛けてジギタリス風にする
    tones = tones or [(0.92, 0.96, 1.0, 1.0), (0.84, 0.90, 1.0, 1.0), (1.0, 0.98, 0.94, 1.0), (0.88, 0.93, 1.0, 1.0)]
    for si in range(n_spires):
        ox = rnd.uniform(-0.18, 0.18)
        oy = rnd.uniform(-0.16, 0.16)
        sh = height * rnd.uniform(0.75, 1.08)
        lean = Vector((rnd.uniform(-0.12, 0.12), rnd.uniform(-0.12, 0.12), 1.0)).normalized()
        p0 = Vector((x + ox, y + oy, z0))
        p1 = p0 + lean * sh
        q_rot = Vector((0, 0, 1)).rotation_difference(lean).to_matrix().to_4x4()
        bmesh.ops.create_cone(bm_s, cap_ends=False, segments=5, radius1=0.008, radius2=0.003,
                              depth=sh, matrix=Matrix.Translation((p0 + p1) * 0.5) @ q_rot)
        # 上部 55% に小花をらせん状に配置（上ほど小さく密に）
        nf = 28
        for fi in range(nf):
            t = 0.42 + 0.56 * (fi / nf)
            a = fi * 2.39996 + rnd.uniform(-0.2, 0.2)
            rad_s = (0.048 * (1.0 - 0.72 * ((t - 0.42) / 0.56)))
            nrm = Vector((math.cos(a), math.sin(a), rnd.uniform(0.05, 0.4))).normalized()
            fp = p0 + lean * (sh * t) + Vector((math.cos(a) * rad_s, math.sin(a) * rad_s, 0))
            fl_r = rnd.uniform(0.024, 0.036) * (1.05 - 0.45 * ((t - 0.42) / 0.56))
            add_floret_quad(bm_f, uvl_f, cl_f, fp, nrm, fl_r, rnd.uniform(0, math.tau), cup=0.28, tone=rnd.choice(tones))
    return (
        mesh_obj(f'delph_stems_{seed}', bm_s, ['stem_green'], 'Plants'),
        mesh_obj(f'delph_flw_{seed}', bm_f, [fmat], 'Plants'),
    )


WHITE_ = [(1.0, 0.98, 0.93, 1.0), (0.97, 0.97, 0.98, 1.0)]
PINK_ = [(1.0, 0.80, 0.82, 1.0), (1.0, 0.88, 0.88, 1.0), (0.98, 0.74, 0.78, 1.0)]
VIOLET_ = [(0.74, 0.70, 0.96, 1.0), (0.82, 0.78, 0.98, 1.0), (0.66, 0.66, 0.94, 1.0)]
APRICOT_ = [(1.0, 0.82, 0.62, 1.0), (1.0, 0.88, 0.74, 1.0), (1.0, 0.77, 0.58, 1.0)]


def flower_mound(x, y, z0=G, r=0.16, h=0.16, n=26, tones=WHITE_, seed=0, size=(0.014, 0.022), leaves=26, trail=0.0, lean=Vector((0, 0, 0))):
    """低くこんもり咲く花の株（アリッサム・ゼラニウム・バーベナのつもり）。trail を付けると手前へ垂れる"""
    rnd = random.Random(seed)
    bl, bf = bmesh.new(), bmesh.new()
    uvl = bf.loops.layers.uv.new('UVMap')
    cl = bf.loops.layers.color.new('leaf_tint')

    def pt(k):
        a = rnd.uniform(0, math.tau)
        q = math.sqrt(rnd.random())
        c = Vector((math.cos(a) * q * r, math.sin(a) * q * r, h * math.sqrt(max(0.05, 1 - q * q * 0.92)) * k))
        n_ = Vector((math.cos(a) * q, math.sin(a) * q, 0.75)).normalized()
        dr = rnd.random() ** 2 * trail
        return Vector((x, y, z0)) + c + lean * dr + Vector((0, 0, -dr * 0.9)), n_
    for _ in range(leaves):
        p_, n_ = pt(rnd.uniform(0.35, 0.92))
        d = (n_ + Vector((rnd.uniform(-0.6, 0.6), rnd.uniform(-0.6, 0.6), rnd.uniform(-0.2, 0.4)))).normalized()
        sd = d.cross(Vector((0, 0, 1))).normalized() * rnd.uniform(0.010, 0.017)
        L_ = rnd.uniform(0.035, 0.06) + h * 0.12
        v = [bl.verts.new(q) for q in (p_, p_ + d * L_ * 0.5 + sd, p_ + d * L_ - Vector((0, 0, L_ * 0.2)), p_ + d * L_ * 0.5 - sd)]
        bl.faces.new(v).smooth = True
    for _ in range(n):
        p_, n_ = pt(rnd.uniform(0.95, 1.12))
        t_ = rnd.choice(tones)
        k = rnd.uniform(0.88, 1.0)
        add_floret_quad(bf, uvl, cl, p_, (n_ + Vector((rnd.uniform(-0.4, 0.4), rnd.uniform(-0.4, 0.4), 0.1))).normalized(),
                        rnd.uniform(*size), rnd.uniform(0, math.tau), cup=0.25, tone=(t_[0] * k, t_[1] * k, t_[2] * k, 1.0))
    return mesh_obj('mound_leaf', bl, ['small_leaf'], 'Plants'), mesh_obj('mound_flower', bf, ['floret'], 'Plants')


def rose_bush(x, y, z0=G, r=0.30, h=0.75, n=12, tone=(1.0, 0.90, 0.84), seed=0):
    """こんもりした木立ちのバラ"""
    rnd = random.Random(seed)
    bl, br, bs = bmesh.new(), bmesh.new(), bmesh.new()
    uvl, cl = bl.loops.layers.uv.new('UVMap'), bl.loops.layers.color.new('leaf_tint')
    cr = br.loops.layers.color.new('leaf_tint')
    c = Vector((x, y, z0))
    for _ in range(6):
        a = rnd.uniform(0, math.tau)
        top = c + Vector((math.cos(a) * r * 0.6, math.sin(a) * r * 0.6, h * 0.8))
        q_ = Vector((0, 0, 1)).rotation_difference((top - c).normalized()).to_matrix().to_4x4()
        bmesh.ops.create_cone(bs, cap_ends=False, segments=5, radius1=0.009, radius2=0.005, depth=(top - c).length, matrix=Matrix.Translation((top + c) / 2) @ q_)

    def shell(k):
        u = rnd.uniform(-0.35, 1.0)
        a = rnd.uniform(0, math.tau)
        w = math.sqrt(1 - u * u)
        d = Vector((math.cos(a) * w, math.sin(a) * w, u))
        return c + Vector((d.x * r * k, d.y * r * k, h * 0.62 + d.z * h * 0.40 * k)), d
    for _ in range(120):
        p_, d = shell(rnd.uniform(0.45, 1.0))
        tm = rnd.uniform(0.85, 1.2)
        add_leaf_card(bl, uvl, cl, p_, (d + Vector((rnd.uniform(-0.6, 0.6), rnd.uniform(-0.6, 0.6), rnd.uniform(-0.3, 0.4)))).normalized(), Vector((0, 0, 1)),
                      rnd.uniform(0.06, 0.09), rnd.uniform(0.045, 0.062), curl=0.25, segs=2, tone=(tm, tm, tm * 0.95, 1.0))
    for _ in range(n):
        p_, d = shell(rnd.uniform(1.0, 1.1))
        if d.z < -0.1:
            d.z = 0.1
        k = rnd.uniform(0.94, 1.0)
        add_rose(br, cr, p_, (d + Vector((-0.1, -0.35, 0.3))).normalized(), rnd.uniform(0.032, 0.048), (tone[0] * k, tone[1] * k, tone[2] * k), rnd)
    return (mesh_obj('rose_bush_leaf', bl, ['hyd_leaf'], 'Plants'), mesh_obj('rose_bush_stem', bs, ['woody_stem'], 'Plants'), mesh_obj('rose_bush_flower', br, ['rose_petal'], 'Plants'))


def add_rose(bm, clayer, center, normal, radius, tone, rnd):
    """花びらを 1 枚ずつ重ねた八重のバラ。芯は丸く巻き、外ほど開いて縁が反る"""
    n = normal.normalized()
    q = Vector((0, 0, 1)).rotation_difference(n).to_matrix()
    a0 = rnd.uniform(0, math.tau)
    np_ = 0
    for ring, (cnt, open_, r0, hgt) in enumerate(((3, 0.10, 0.10, 0.62), (4, 0.34, 0.20, 0.58), (5, 0.66, 0.30, 0.44), (6, 0.98, 0.36, 0.22))):
        for k in range(cnt):
            a = a0 + ring * 0.7 + k * math.tau / cnt + rnd.uniform(-0.12, 0.12)
            half = math.pi / cnt * rnd.uniform(1.15, 1.35)
            op = open_ * rnd.uniform(0.88, 1.10)
            grid = []
            for i in range(3):  # 根もと → 縁
                f = i / 2
                row = []
                for j in range(3):  # 左 → 右
                    e = j - 1
                    rr = radius * (r0 + (op - r0 * 0.4) * f * (1.0 - 0.10 * abs(e)))
                    zz = radius * (hgt * math.sin(f * 1.9) + (0.05 if e else 0.0) * f - 0.10 * ring * f * f)
                    ang = a + e * half * (0.55 + 0.45 * math.sin(f * 2.2 + 0.4))
                    row.append(bm.verts.new(center + q @ Vector((math.cos(ang) * rr, math.sin(ang) * rr, zz))))
                grid.append(row)
            sh = rnd.uniform(0.94, 1.05)
            for i in range(2):
                for j in range(2):
                    face = bm.faces.new((grid[i][j], grid[i][j + 1], grid[i + 1][j + 1], grid[i + 1][j]))
                    face.smooth = True
                    # 奥（根もと）ほど濃い桃色、縁ほど白い
                    for lp in face.loops:
                        edge = 1.0 if lp.vert in grid[2] else 0.62 if lp.vert in grid[1] else 0.35
                        w = (0.74 + 0.26 * edge) * (0.90 + 0.033 * ring)
                        lp[clayer] = (min(1, tone[0] * sh * (0.86 + 0.14 * edge)), min(1, tone[1] * sh * w), min(1, tone[2] * sh * w), 1.0)
            np_ += 1
    return np_


def tree_bark(name, tint):
    """高い木の幹。同じ節の輪が等間隔に並んで見えないよう、縦に引き伸ばし、ずらした 2 枚を大きなむらで混ぜる"""
    m, t, p = new_mat(name)
    tc = t.node('ShaderNodeTexCoord')
    X = t.xyz(tc.outputs['Object'])
    wob = t.noise(tc.outputs['Object'], 0.55, 3, 0.5)
    d = f'{ASSETS}/tex/bark_brown_02'

    def layer(sx, sz, ox, oz):
        v = t.comb(t.math('ADD', t.math('MULTIPLY', X[0], sx), ox), t.math('ADD', t.math('MULTIPLY', X[1], sx), ox * 1.7),
                   t.math('ADD', t.math('ADD', t.math('MULTIPLY', X[2], sz), oz), t.math('MULTIPLY', wob, 0.8)))
        return t.img(f'{d}/Diffuse.jpg', v, proj='BOX', blend=0.4).outputs['Color'], t.img(f'{d}/nor_gl.jpg', v, 'Non-Color', 'BOX', 0.4).outputs['Color']
    c1, n1 = layer(1.5, 0.23, 0.0, 0.0)
    c2, n2 = layer(1.15, 0.137, 0.37, 0.61)
    k = t.maprange(t.noise(tc.outputs['Object'], 1.3, 4, 0.6), 0.40, 0.60, 0.0, 1.0)
    bw = t.node('ShaderNodeRGBToBW')
    t.link(t.mix(k, c1, c2), bw.inputs[0])
    lum = t.maprange(bw.outputs[0], 0.02, 0.30, 0.62, 1.30)  # 濃い節だけが目立たないように明暗をならす
    big = t.maprange(t.noise(tc.outputs['Object'], 0.8, 4, 0.6), 0.3, 0.7, 0.82, 1.16)
    lum = t.math('MULTIPLY', lum, big)
    # 縦に割れた厚い樹皮（割れ目は暗く、板の面は明るい）
    wv = t.comb(t.math('ADD', t.math('MULTIPLY', X[0], 13.0), t.math('MULTIPLY', wob, 3.0)), t.math('ADD', t.math('MULTIPLY', X[1], 13.0), t.math('MULTIPLY', wob, 3.0)), t.math('MULTIPLY', X[2], 4.2))
    plate = t.maprange(t.voronoi(vec=wv, scale=1.0, feature='DISTANCE_TO_EDGE', dim='3D')['Distance'], 0.03, 0.24, 0.0, 1.0)
    fine = t.noise(t.comb(t.math('MULTIPLY', X[0], 30.0), t.math('MULTIPLY', X[1], 30.0), t.math('MULTIPLY', X[2], 7.0)), 1.0, 5, 0.65)
    k2 = t.math('ADD', t.math('MULTIPLY', plate, 0.98), t.maprange(fine, 0.3, 0.7, 0.10, 0.50))
    lum = t.math('MULTIPLY', lum, k2)
    col = t.mix(1.0, t.comb(lum, lum, lum), hexc(tint), 'MULTIPLY')
    # 苔: 根もとと、北（奥）を向いた面に多い
    geo = t.node('ShaderNodeNewGeometry')
    N_ = t.xyz(geo.outputs['Normal'])
    pz = t.xyz(geo.outputs['Position'])[2]
    low = t.maprange(pz, 3.6, 0.2, 0.0, 1.0)
    mo = t.math('MULTIPLY', t.maprange(t.math('ADD', t.noise(tc.outputs['Object'], 4.0, 5, 0.7), t.math('MULTIPLY', N_[0], 0.10)), 0.50, 0.66, 0.0, 0.55), low)
    col = t.mix(mo, col, t.mix(fine, hexc('#3a4326'), hexc('#6b7345')))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.92
    nm = t.node('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = 0.9
    t.link(t.mix(k, n1, n2), nm.inputs['Color'])
    t.link(t.bump(k2, 0.9, 0.035, normal=nm.outputs['Normal']), p.inputs['Normal'])
    return m


def rose_petal_mat():
    m, t, p = new_mat('rose_petal')
    a = t.node('ShaderNodeAttribute', attribute_name='leaf_tint')
    ao = t.maprange(t.ao(0.02), 0.1, 0.9, 0.82, 1.0)
    c = t.mix(1.0, a.outputs['Color'], hexc('#fff4ea'), 'MULTIPLY')
    set_in(t, p, 'Base Color', t.mix(1.0, c, t.comb(ao, ao, ao), 'MULTIPLY'))
    p.inputs['Roughness'].default_value = 0.6
    p.inputs['Subsurface Weight'].default_value = 0.25
    p.inputs['Subsurface Radius'].default_value = (0.012, 0.006, 0.005)
    # 花びらは薄く光を通すので、日陰側もほんのり明るい
    t.link(c, p.inputs['Emission Color'])
    p.inputs['Emission Strength'].default_value = 0.22
    return m


M['rose_petal'] = rose_petal_mat()


def build_climbing_ivy_roses(pts_path, n_leaves=95, n_roses=12, spread=0.22, out_nrm=Vector((0, -1, 0)), seed=900, rose=(0.026, 0.038), blush=0.0, leaf=1.0):
    """壁コーナーや柵に絡むつるアイビー＋小さなコテージローズ"""
    rnd = random.Random(seed)
    pts = [Vector(p) for p in pts_path]
    # つる（木質の細い茎）
    o_vine = tube(f'ivy_vine_{seed}', pts, 0.0085, 'woody_stem', 'Plants', res=5)
    bm_l = bmesh.new()
    uvl_l = bm_l.loops.layers.uv.new('UVMap')
    cl_l = bm_l.loops.layers.color.new('leaf_tint')
    bm_r = bmesh.new()
    uvl_r = bm_r.loops.layers.uv.new('UVMap')
    cl_r = bm_r.loops.layers.color.new('leaf_tint')

    def sample_path(t):
        s = t * (len(pts) - 1)
        i = min(len(pts) - 2, int(s))
        f = s - i
        return pts[i].lerp(pts[i + 1], f)

    for i in range(n_leaves):
        t = rnd.uniform(0.02, 0.99)
        p = sample_path(t) + Vector((rnd.uniform(-spread, spread), rnd.uniform(-spread * 0.4, spread * 0.4), rnd.uniform(-spread, spread)))
        # 壁から少し外へ向いて垂れ下がる自然な向き
        d = (out_nrm * rnd.uniform(0.5, 1.0) + Vector((rnd.uniform(-0.8, 0.8), rnd.uniform(-0.6, 0.6), rnd.uniform(-0.7, 0.4)))).normalized()
        tm = rnd.uniform(0.82, 1.15)
        add_leaf_card(bm_l, uvl_l, cl_l, p, d, Vector((0, 0, 1)),
                      rnd.uniform(0.075, 0.125) * leaf, rnd.uniform(0.068, 0.115) * leaf,
                      curl=rnd.uniform(0.18, 0.38), segs=3, tone=(tm, tm, tm, 1.0), fold_amt=0.12)
    for i in range(n_roses):
        t = rnd.uniform(0.16, 0.94)
        p = sample_path(t) + out_nrm * rnd.uniform(0.025, 0.065) + Vector((rnd.uniform(-spread * 0.5, spread * 0.5), 0, rnd.uniform(-0.07, 0.07)))
        base_n = (out_nrm + Vector((rnd.uniform(-0.4, 0.4), rnd.uniform(-0.4, 0.4), rnd.uniform(0.15, 0.55)))).normalized()
        rr = rnd.uniform(*rose)
        bl = rnd.uniform(0.3, 1.0) * blush  # 1 輪ごとに淡い桃色の濃さを変える
        r_tone = (1.0, rnd.uniform(0.92, 0.99) - 0.20 * bl, rnd.uniform(0.90, 0.97) - 0.13 * bl, 1.0)
        add_rose(bm_r, cl_r, p, base_n, rr, r_tone, rnd)
        # バラのすぐ背後に濃いアイビー葉を 3 枚添えて宙に浮いて見えないようにする
        for _ in range(3):
            ld = (out_nrm * 0.4 + Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-0.8, 0.5)))).normalized()
            add_leaf_card(bm_l, uvl_l, cl_l, p - base_n * 0.012, ld, Vector((0, 0, 1)), 0.085, 0.078, curl=0.25, segs=3, tone=(0.9, 0.95, 0.9, 1.0))
    return (
        o_vine,
        mesh_obj(f'ivy_leaves_{seed}', bm_l, ['ivy_leaf'], 'Plants'),
        mesh_obj(f'ivy_roses_{seed}', bm_r, ['rose_petal'], 'Plants'),
    )


# 階段両脇のコテージ石プランター＋本物のモップヘッド紫陽花＋縁から垂れるアイビー
PL = [(DL - 0.80, S1 - 0.24, 'cream', 701), (DR + 0.80, S1 - 0.20, 'cream', 702)]
for (px, py, bl, sd) in PL:
    top = cottage_planter(px, py)
    build_hydrangea(px, py, top, scale=1.02, n_heads=12, seed=sd, blush=bl)
    # 鉢の縁から柔らかく垂れるつるアイビー
    build_climbing_ivy_roses([(px - 0.24, py - 0.24, top), (px - 0.29, py - 0.29, top - 0.14), (px - 0.27, py - 0.30, top - 0.30)],
                             n_leaves=28, n_roses=0, spread=0.06, out_nrm=Vector((-0.7, -0.7, -0.3)), seed=sd + 50)

# 建物の左角・右角に咲く庭植えの淡青モップヘッド紫陽花（イングリッシュコテージの主役）
build_hydrangea(-2.25, YF - 0.88, G + 0.04, scale=1.18, n_heads=13, seed=703, blush='blue')
build_hydrangea(XR + 0.52, YF - 0.55, G + 0.04, scale=1.05, n_heads=10, seed=704, blush='blue')

# 石畳の縁を彩るイングリッシュ・ラベンダーの株
for i, (lx, ly, sc) in enumerate([
    (SW0 - 0.72, S2 - 0.55, 1.05),
    (SW0 - 0.52, S2 - 1.22, 0.95),
    (SW1 + 1.48, S2 - 0.45, 1.05),
    (SW1 + 1.15, S2 - 1.25, 0.92),
    (-1.65, YF - 1.55, 1.0),
    (XR + 0.85, YF - 1.05, 0.95),
    (-2.42, YF - 1.62, 0.85), (-3.02, YF - 1.20, 0.95), (XL - 1.42, -1.15, 1.0), (XL - 1.45, 0.45, 0.95),
]):
    build_lavender(lx, ly, G + 0.02, scale=sc, seed=801 + i)

# 杉シングル壁際を縦に引き立てるデルフィニウムの花穂
build_delphinium_cluster(-2.45, YF - 0.38, G + 0.04, n_spires=6, height=1.28, seed=851)
build_delphinium_cluster(XR - 0.08, YF - 0.38, G + 0.04, n_spires=5, height=1.15, seed=852)
build_delphinium_cluster(XL - 0.42, -1.25, G + 0.04, n_spires=5, height=1.22, seed=853)
build_delphinium_cluster(-1.72, YF - 0.30, G + 0.04, n_spires=6, height=1.42, seed=854)
build_delphinium_cluster(XL - 0.40, 0.95, G + 0.04, n_spires=6, height=1.35, seed=855)

# 斑入りギボウシ（プランターに干渉しない位置へ整理し、幅広の葉で陰りのある壁際・窓下を彩る）
for i, (hx, hy, sc) in enumerate([
    (-1.68, YF - 0.58, 0.92),
    (-2.85, YF - 0.45, 1.00),
    (XL - 0.58, -0.45, 1.05),
    (XL - 0.55, 1.25, 0.92),
    (SW1 + 0.95, YF - 0.42, 0.88),
]):
    build_hosta(hx, hy, G + 0.03, scale=sc, seed=751 + i)

# 建物の左角コーナーと左の丸太柵に絡むつるアイビー＆立体コテージローズ
build_climbing_ivy_roses([
    (XL - 0.04, YF - 0.05, G + 0.18),
    (XL - 0.03, YF - 0.06, 0.65),
    (XL - 0.04, YF - 0.05, 1.45),
    (XL + 0.14, YF - 0.05, 2.25),
    (XL + 0.52, YF - 0.05, 2.72),
], n_leaves=230, n_roses=38, spread=0.13, out_nrm=Vector((-0.45, -0.88, 0.1)), seed=901, rose=(0.034, 0.054), blush=0.8, leaf=1.3)

# 扉のまわりのつるバラ: 左の柱のわきから登り、笠木の上を越えて右へ垂れる（灯り・看板・扉の開く所は空ける）
build_climbing_ivy_roses([
    (DL - 0.27, YF - 0.07, G + 0.30),
    (DL - 0.23, YF - 0.06, 0.55),
    (DL - 0.27, YF - 0.07, 1.25),
    (DL - 0.21, YF - 0.07, 1.95),
    (DL - 0.13, YF - 0.11, 2.50),
    (CX - 0.05, YF - 0.13, 2.57),
    (DR + 0.12, YF - 0.11, 2.52),
    (DR + 0.27, YF - 0.07, 2.26),
], n_leaves=250, n_roses=44, spread=0.085, out_nrm=Vector((0, -1, 0.05)), seed=903, rose=(0.034, 0.054), blush=0.8, leaf=1.3)

# 左の丸太柵の折れ角（上横木にしっかり沿わせて宙浮きを防止）
build_climbing_ivy_roses([
    (p_b.x - 0.04, p_b.y - 0.04, G + 0.10),
    (p_b.x - 0.02, p_b.y - 0.02, G + 0.52),
    (p_b.x, p_b.y, G + 0.94),
    (p_b.x + 0.10, p_b.y + 0.85, G + 0.92),
    (p_b.x + 0.20, p_b.y + 1.65, G + 0.91),
], n_leaves=95, n_roses=7, spread=0.07, out_nrm=Vector((-0.6, -0.75, 0.25)), seed=902)


# ---------------- 花壇を高・中・低の 3 段に ----------------
# 高: ジギタリス風の花穂（白・淡桃・杏色）を壁ぎわに
for i, (fx, fy, fh, tn, k) in enumerate([
    (-2.10, YF - 0.42, 1.10, PINK_, 4), (-2.72, YF - 0.62, 1.22, WHITE_, 4), (-1.40, YF - 0.50, 0.95, APRICOT_, 3),
    (XL - 0.62, -1.85, 1.15, PINK_, 4), (XL - 0.55, -0.30, 1.0, WHITE_, 3), (XL - 0.70, 1.72, 1.2, PINK_, 4), (XR + 0.42, YF - 0.30, 1.1, APRICOT_, 3),
]):
    build_delphinium_cluster(fx, fy, G + 0.04, n_spires=k, height=fh, seed=870 + i, tones=tn)
# 中: 木立ちのバラ
for i, (bx_, by_, br_, bh_, tn) in enumerate([
    (-1.55, YF - 1.02, 0.27, 0.66, (1.0, 0.88, 0.78)), (-2.92, YF - 0.95, 0.30, 0.74, (1.0, 0.86, 0.87)), (XL - 1.02, -0.62, 0.30, 0.72, (1.0, 0.97, 0.93)),
    (XL - 1.05, 1.05, 0.30, 0.76, (1.0, 0.86, 0.87)), (XR + 0.72, YF - 0.95, 0.27, 0.62, (1.0, 0.88, 0.78)),
]):
    rose_bush(bx_, by_, G + 0.03, br_, bh_, 13, tn, seed=880 + i)
# 低: 花壇の縁と小道の両わき
rnd_m = random.Random(890)
MOUND_T = [WHITE_, WHITE_, PINK_, VIOLET_, VIOLET_, APRICOT_]
for i, (mx_, my_) in enumerate([(-1.02, YF - 1.22), (-1.30, YF - 1.62), (-1.95, YF - 1.82), (-2.30, YF - 1.78), (-2.80, YF - 1.72), (-3.30, YF - 1.32), (-3.55, -2.30), (-3.72, -1.55),
                                (-3.80, -0.95), (-3.82, -0.20), (-3.78, 0.42), (-3.75, 1.20), (XR + 0.40, YF - 1.30), (XR + 1.05, YF - 0.95), (XR + 1.15, YF - 0.30), (XR + 0.05, YF - 1.05)]):
    flower_mound(mx_, my_, G + 0.01, rnd_m.uniform(0.15, 0.21), rnd_m.uniform(0.12, 0.18), 30, MOUND_T[i % 6], seed=1000 + i)
sp_ = 0.9
k_ = 0
while sp_ < GP.LENGTH - 0.2:
    for sd in (-1, 1):
        if rnd_m.random() < 0.80:
            mx_, my_ = GP.side(sp_ + rnd_m.uniform(-0.12, 0.12), sd * rnd_m.uniform(0.76, 0.98))
            flower_mound(mx_, my_, G, rnd_m.uniform(0.09, 0.17), rnd_m.uniform(0.07, 0.13), rnd_m.randint(14, 24), MOUND_T[(k_ * 5 + (0 if sd < 0 else 2)) % 6], seed=1100 + k_, leaves=20)
            k_ += 1
    sp_ += rnd_m.uniform(0.34, 0.62)
# 花箱: 上はゼラニウム風にふっくら、手前は垂れる
for i in range(11):
    fy = FBY0 + 0.07 + (FBY1 - FBY0 - 0.14) * i / 10
    flower_mound((FBX0 + FBX1) / 2 + rnd_m.uniform(-0.03, 0.02), fy, FBZ1 - 0.04, 0.135, rnd_m.uniform(0.17, 0.27), 44, (PINK_, WHITE_, PINK_, APRICOT_)[i % 4], seed=1200 + i, size=(0.021, 0.032), leaves=60)
for i in range(9):
    fy = FBY0 + 0.05 + (FBY1 - FBY0 - 0.10) * i / 8
    flower_mound(FBX0 + 0.01, fy, FBZ1 - 0.03, 0.085, 0.08, 34, (VIOLET_, WHITE_, VIOLET_)[i % 3], seed=1230 + i, size=(0.015, 0.022), leaves=56, trail=rnd_m.uniform(0.22, 0.42), lean=Vector((-0.22, 0, 0)))


def meadow_daisies():
    """芝に散る白い小花の群れ"""
    rnd = random.Random(941)
    bs, bf = bmesh.new(), bmesh.new()
    uvl, cl = bf.loops.layers.uv.new('UVMap'), bf.loops.layers.color.new('leaf_tint')
    n = 0
    for cx_, cy_, rx, ry, m in ((-7.6, -9.6, 1.3, 0.8, 90), (-4.3, -10.9, 1.2, 0.9, 90), (-2.2, -9.6, 1.3, 0.8, 80), (-5.9, -7.6, 1.6, 0.7, 80), (0.4, -8.3, 1.4, 0.9, 70),
                                (-6.4, -4.2, 1.5, 0.8, 60), (3.4, -6.4, 1.4, 0.8, 60), (-7.9, -11.6, 0.7, 0.5, 40)):
        for _ in range(m):
            x, y = rnd.gauss(cx_, rx * 0.5), rnd.gauss(cy_, ry * 0.5)
            if GP.dist(x, y) < 0.80:
                continue
            h = rnd.uniform(0.05, 0.12)
            b = Vector((x, y, G))
            tp = b + Vector((rnd.uniform(-0.02, 0.02), rnd.uniform(-0.02, 0.02), h))
            w = Vector((0.0018, -0.0018, 0))
            bs.faces.new([bs.verts.new(q) for q in (b - w, b + w, tp)])
            add_floret_quad(bf, uvl, cl, tp, Vector((rnd.uniform(-0.45, 0.2), rnd.uniform(-0.6, 0.1), 1)).normalized(), rnd.uniform(0.013, 0.021), rnd.uniform(0, 6.28), cup=0.12, tone=(1.0, 0.99, 0.94, 1.0))
            n += 1
    print('DAISIES', n)
    return mesh_obj('daisy_stem', bs, ['stem_green'], 'Plants'), mesh_obj('daisy_flower', bf, ['floret'], 'Plants')


meadow_daisies()


def joint_thyme():
    """石の目地に這うタイムと苔のクッション"""
    rnd = random.Random(951)
    slabs = next(o for o in bpy.data.objects if o.name == 'flagstones')
    tree = BVHTree.FromPolygons([v.co for v in slabs.data.vertices], [tuple(p.vertices) for p in slabs.data.polygons])
    bl, bf = bmesh.new(), bmesh.new()
    uvl, cl = bf.loops.layers.uv.new('UVMap'), bf.loops.layers.color.new('leaf_tint')
    n = 0
    for _ in range(4000):
        if n >= 210:
            break
        x, y = GP.side(rnd.uniform(0.0, GP.LENGTH - 0.2), rnd.uniform(-0.66, 0.66))
        if rnd.random() < 0.25:
            x, y = rnd.uniform(SW0 - 0.5, SW1 + 1.4), rnd.uniform(S2 - 1.45, S2 - 0.25)
        if tree.ray_cast(Vector((x, y, G + 0.5)), Vector((0, 0, -1)))[0] is not None:
            continue
        n += 1
        r = rnd.uniform(0.022, 0.050)
        for _ in range(16):
            a, q = rnd.uniform(0, 6.28), math.sqrt(rnd.random())
            b = Vector((x + math.cos(a) * q * r, y + math.sin(a) * q * r, G + 0.020 + (1 - q) * 0.018))
            d = Vector((math.cos(a) * 0.7, math.sin(a) * 0.7, rnd.uniform(0.5, 1.2))).normalized() * rnd.uniform(0.012, 0.022)
            w = Vector((-math.sin(a), math.cos(a), 0)) * 0.0045
            bl.faces.new([bl.verts.new(v) for v in (b - w, b + w, b + d)])
        if rnd.random() < 0.5:
            for _ in range(5):
                a, q = rnd.uniform(0, 6.28), rnd.random()
                add_floret_quad(bf, uvl, cl, Vector((x + math.cos(a) * q * r, y + math.sin(a) * q * r, G + 0.046)), Vector((rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3), 1)).normalized(),
                                rnd.uniform(0.007, 0.011), rnd.uniform(0, 6.28), tone=rnd.choice(PINK_ + VIOLET_))
    print('THYME', n)
    mesh_obj('thyme_leaf', bl, ['thyme'], 'Plants')
    mesh_obj('thyme_flower', bf, ['floret'], 'Plants')


joint_thyme()


# ================= 6b. 庭の暮らしの物と、石畳の縁の草 =================
def grass_clump(bm, x, y, h, n, rnd):
    for _ in range(n):
        a = rnd.uniform(0, math.tau)
        r = rnd.uniform(0.0, 0.075)
        b = Vector((x + math.cos(a) * r, y + math.sin(a) * r, G + 0.004))
        d = Vector((math.cos(a), math.sin(a), 0))
        s_ = Vector((-d.y, d.x, 0)) * rnd.uniform(0.0028, 0.0048)
        hh = h * rnd.uniform(0.55, 1.1)
        ln = rnd.uniform(0.15, 0.75) * hh
        m = b + d * ln * 0.35 + Vector((0, 0, hh * 0.62))
        t = b + d * ln + Vector((0, 0, hh * rnd.uniform(0.75, 1.0)))
        v = [bm.verts.new(p) for p in (b - s_, b + s_, m + s_ * 0.8, m - s_ * 0.8, t)]
        bm.faces.new((v[0], v[1], v[2], v[3])).smooth = True
        bm.faces.new((v[3], v[2], v[4])).smooth = True


def edge_grass():
    rnd = random.Random(977)
    bm = bmesh.new()
    n = 0
    sp = 0.15
    while sp < GP.LENGTH:  # 小道の両わき
        for sd in (-1, 1):
            if rnd.random() < 0.90:
                gx_, gy_ = GP.side(sp + rnd.uniform(-0.06, 0.06), sd * rnd.uniform(0.60, 0.84))
                grass_clump(bm, gx_, gy_, rnd.uniform(0.06, 0.15), rnd.randint(8, 14), rnd)
                n += 1
        sp += rnd.uniform(0.10, 0.17)
    for x0, y0, x1, y1 in ((SW0 - 0.62, S2 - 0.1, SW0 - 0.62, S2 - 1.5), (SW1 + 1.50, S2 - 0.1, SW1 + 1.50, S2 - 1.5),
                           (SW0 - 0.6, S2 - 1.52, CX - 0.45, S2 - 1.56), (CX + 1.02, S2 - 1.56, SW1 + 1.5, S2 - 1.52)):  # 広場の縁
        L_ = math.hypot(x1 - x0, y1 - y0)
        for k in range(int(L_ / 0.10)):
            f = (k + rnd.random()) / (L_ / 0.10)
            grass_clump(bm, x0 + (x1 - x0) * f + rnd.uniform(-0.05, 0.05), y0 + (y1 - y0) * f + rnd.uniform(-0.05, 0.05), rnd.uniform(0.07, 0.17), rnd.randint(9, 16), rnd)
            n += 1
    print('EDGE GRASS', n, len(bm.faces))
    return mesh_obj('edge_grass', bm, ['grass_blade'], 'Plants')


edge_grass()


def garden_bench(x, y, yaw):
    """背もたれのある古い木のベンチ"""
    ps = []

    def B(x0, x1, y0, y1, z0, z1):
        ps.append(box('bench', x0, x1, y0, y1, z0, z1, 'bench_wood', 'Yard', bevel=0.006))
    W2 = 0.62
    for sx in (-1, 1):
        a = sx * (W2 - 0.03)
        B(a - 0.03, a + 0.03, -0.24, -0.18, 0, 0.60)  # 前脚
        B(a - 0.03, a + 0.03, 0.20, 0.26, 0, 0.90)  # 後ろ脚
        B(a - 0.035, a + 0.035, -0.27, 0.21, 0.60, 0.635)  # 肘
        B(a - 0.02, a + 0.02, -0.18, 0.20, 0.33, 0.40)
    for k in range(4):
        B(-W2 + 0.01, W2 - 0.01, -0.235 + k * 0.108, -0.235 + k * 0.108 + 0.096, 0.402 - 0.004 * (k % 2), 0.426 - 0.004 * (k % 2))
    B(-W2 + 0.06, W2 - 0.06, 0.212, 0.248, 0.83, 0.90)
    B(-W2 + 0.06, W2 - 0.06, 0.212, 0.248, 0.50, 0.55)
    for k in range(11):
        cx_ = -W2 + 0.12 + (2 * W2 - 0.24) * k / 10
        B(cx_ - 0.018, cx_ + 0.018, 0.222, 0.238, 0.55, 0.83)
    o = join(ps, 'garden_bench')
    o.data.transform(Matrix.Translation((x, y, G)) @ Matrix.Rotation(yaw, 4, 'Z'))
    return o


def watering_can(x, y, yaw, s=1.0):
    """ブリキのじょうろ"""
    ps = [cyl('can', 0, 0, 0.115, 0.092, 0.23, 'tin', 'Yard', 28, r2=0.084), cyl('can', 0, 0, 0.012, 0.096, 0.016, 'tin', 'Yard', 28), cyl('can', 0, 0, 0.226, 0.088, 0.012, 'tin', 'Yard', 28)]
    ps.append(tube('can_spout', [(0.075, 0, 0.055), (0.17, 0, 0.14), (0.275, 0, 0.285)], 0.013, 'tin', 'Yard', res=2))
    rose_ = cyl('can_rose', 0, 0, 0, 0.018, 0.045, 'tin', 'Yard', 18, r2=0.040)
    rose_.data.transform(Matrix.Translation((0.293, 0, 0.312)) @ Matrix.Rotation(0.75, 4, 'Y'))
    ps.append(rose_)
    ps.append(tube('can_handle', [(-0.086, 0, 0.06), (-0.17, 0, 0.13), (-0.14, 0, 0.27), (0.0, 0, 0.335), (0.075, 0, 0.232)], 0.0075, 'tin', 'Yard', res=2))
    o = join(ps, 'watering_can')
    o.data.transform(Matrix.Translation((x, y, G + 0.034)) @ Matrix.Rotation(yaw, 4, 'Z') @ Matrix.Scale(s, 4))
    return o


def firewood(x, y, yaw, w=0.95, rows=6, seed=5):
    """割った薪の小さな山（切り口が手前を向く）"""
    rnd = random.Random(seed)
    bark, cutf = bmesh.new(), bmesh.new()
    zc = 0.055
    T_ = Matrix.Translation((x, y, G)) @ Matrix.Rotation(yaw, 4, 'Z')
    for r in range(rows):
        n = int(w / 0.112) - r // 2
        for k in range(n):
            cx_ = -w / 2 + 0.056 + (k + (0.5 if r % 2 else 0) + r // 4) * 0.112 + rnd.uniform(-0.006, 0.006)
            ra = rnd.uniform(0.047, 0.060)
            seg = rnd.choice((3, 4, 4, 9))  # 三つ割り・四つ割り・丸
            a0 = rnd.uniform(0, math.tau)
            L_ = rnd.uniform(0.30, 0.36)
            yo = rnd.uniform(-0.025, 0.025)
            ring = []
            for q in range(seg):
                a = a0 + q * math.tau / seg
                ring.append((cx_ + math.cos(a) * ra, zc + r * 0.093 + math.sin(a) * ra))
            f = [bark.verts.new(T_ @ Vector((px, yo - L_ / 2, pz))) for px, pz in ring]
            b = [bark.verts.new(T_ @ Vector((px, yo + L_ / 2, pz))) for px, pz in ring]
            for q in range(seg):
                j = (q + 1) % seg
                bark.faces.new((f[q], b[q], b[j], f[j]))
            cutf.faces.new([cutf.verts.new(v.co) for v in f])
    bmesh.ops.recalc_face_normals(bark, faces=bark.faces)
    fwd = T_.to_3x3() @ Vector((0, -1, 0))
    for f in cutf.faces:
        f.normal_update()
        if f.normal.dot(fwd) < 0:
            f.normal_flip()
    ps = [mesh_obj('firewood_bark', bark, ['log_bark'], 'Yard'), mesh_obj('firewood_cut', cutf, ['log_cut'], 'Yard')]
    for sx in (-1, 1):  # 両端の杭
        p_ = box('firewood_post', sx * (w / 2 + 0.05) - 0.025, sx * (w / 2 + 0.05) + 0.025, -0.03, 0.03, 0, 0.66, 'bench_wood', 'Yard', bevel=0.005)
        p_.data.transform(T_)
        ps.append(p_)
    return ps


garden_bench(5.70, -3.05, 0.12)
watering_can(SW0 + 0.02, S2 - 0.26, 2.5)
firewood(4.62, -2.45, -0.05)


# ================= 7. Poly Haven CC0 モデル（低木・シダ・草花・苔石・鉢・周囲の森） =================
SRC = bpy.data.collections.new('src')
scene.collection.children.link(SRC)
bpy.context.view_layer.layer_collection.children['src'].exclude = True
VARIANTS = {}
WHOLE = {'tree_small_02', 'planter_pot_clay', 'shrub_01', 'shrub_04'}


def load_model(name):
    if name in VARIANTS:
        return VARIANTS[name]
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=f'{ASSETS}/models/{name}/{name}.gltf')
    objs = [o for o in bpy.data.objects if o not in before]
    groups = [objs] if name in WHOLE else [[o] + list(o.children_recursive) for o in objs if o.parent is None]
    out = []
    for i, gg in enumerate(groups):
        c = bpy.data.collections.new(f'src_{name}_{i}')
        SRC.children.link(c)
        for o in gg:
            for uc in list(o.users_collection):
                uc.objects.unlink(o)
            c.objects.link(o)
        if name not in WHOLE:
            gg[0].location.x = 0
            gg[0].location.y = 0
        bpy.context.view_layer.update()
        pts = [(o.matrix_world @ Vector(b)) for o in gg if o.type == 'MESH' for b in o.bound_box]
        if not pts:
            continue
        if name in WHOLE:
            cx = (min(p.x for p in pts) + max(p.x for p in pts)) / 2
            cy = (min(p.y for p in pts) + max(p.y for p in pts)) / 2
            c.instance_offset = (cx, cy, 0)
        c['h'] = max(0.01, max(p.z for p in pts) - min(p.z for p in pts))
        c['z0'] = min(p.z for p in pts)
        out.append(c)
    # 葉（アルファのある材質）に透過光を足す。元の材質は光を通さず、日陰側が黒くつぶれるため
    for gg in groups:
        for o in gg:
            if o.type != 'MESH':
                continue
            for sl in o.material_slots:
                m = sl.material
                if not m or not m.use_nodes or m.get('leafy'):
                    continue
                nt = m.node_tree
                p = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                if not p or not p.inputs['Alpha'].is_linked or not p.inputs['Base Color'].is_linked:
                    continue
                m['leafy'] = True
                src = p.inputs['Base Color'].links[0].from_socket
                hs = nt.nodes.new('ShaderNodeHueSaturation')
                tree = 'tree' in name
                hs.inputs['Hue'].default_value = 0.492
                hs.inputs['Saturation'].default_value = 1.08 if tree else 1.3
                hs.inputs['Value'].default_value = 2.1 if tree else 0.78
                nt.links.new(src, hs.inputs['Color'])
                nt.links.new(hs.outputs['Color'], p.inputs['Base Color'])
                p.inputs['Subsurface Weight'].default_value = 0.0
                out_n = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
                tl = nt.nodes.new('ShaderNodeBsdfTranslucent')
                nt.links.new(hs.outputs['Color'], tl.inputs['Color'])
                tp = nt.nodes.new('ShaderNodeBsdfTransparent')
                a_mix = nt.nodes.new('ShaderNodeMixShader')
                nt.links.new(p.inputs['Alpha'].links[0].from_socket, a_mix.inputs[0])
                nt.links.new(tp.outputs[0], a_mix.inputs[1])
                nt.links.new(tl.outputs[0], a_mix.inputs[2])
                mx = nt.nodes.new('ShaderNodeMixShader')
                mx.inputs[0].default_value = 0.38 if tree else 0.24
                nt.links.new(p.outputs[0], mx.inputs[1])
                nt.links.new(a_mix.outputs[0], mx.inputs[2])
                nt.links.new(mx.outputs[0], out_n.inputs['Surface'])
    if name in ('pine_tree_01', 'fir_tree_01'):
        bark = M.get('tree_' + name) or tree_bark('tree_' + name, '#6a5d50' if 'fir' in name else '#6f5b4c')
        M['tree_' + name] = bark
        for gg in groups:
            for o in gg:
                if o.type == 'MESH':
                    for sl in o.material_slots:
                        if sl.material and ('_trunk_' in sl.material.name or '_bark' in sl.material.name):
                            sl.material = bark
    VARIANTS[name] = out
    return out


def place(name, loc, height, rot=None, group='Rest', variant=None):
    vs = load_model(name)
    if not vs:
        return None
    c = vs[variant % len(vs)] if variant is not None else random.choice(vs)
    e = bpy.data.objects.new(f'inst_{name}', None)
    e.instance_type = 'COLLECTION'
    e.instance_collection = c
    s = height / c['h']
    e.scale = (s, s, s)
    e.location = (loc[0], loc[1], G - c['z0'] * s + (loc[2] if len(loc) > 2 else 0))
    e.rotation_euler = (0, 0, rot if rot is not None else random.uniform(0, math.tau))
    GROUPS[group].objects.link(e)
    return e


# 1) 花壇を自然に縁取る苔石（rock_moss_set_01 → Yard グループへ焼き込む）
for i, (rx, ry, rh) in enumerate([
    (-0.98, YF - 1.38, 0.16), (-1.52, YF - 1.68, 0.19), (-2.38, YF - 1.65, 0.21),
    (-3.12, YF - 1.22, 0.18), (-3.52, -1.95, 0.22), (-3.65, -0.65, 0.19),
    (-3.62, 0.85, 0.21), (XR + 0.92, YF - 1.15, 0.18), (XR + 1.25, YF - 0.45, 0.20),
    (SW0 - 0.72, S2 - 0.15, 0.15), (SW1 + 1.55, S2 - 0.95, 0.17),
]):
    place('rock_moss_set_01', (rx, ry, -0.025), rh, group='Yard', variant=i)

# 2) 階段脇にさりげなく添える苔むした素焼き鉢（プランターと干渉しない位置へ）
place('planter_pot_clay', (SW0 - 0.66, S2 - 0.36), 0.24, group='Yard')
place('planter_pot_clay', (SW1 + 0.98, S1 - 0.08), 0.34, group='Yard')
place('planter_pot_clay', (SW1 + 1.22, S1 - 0.34), 0.22, group='Yard')

# 3) 骨格となる豊かな常緑・広葉の低木（shrub_02 / shrub_03 / shrub_04 / shrub_sorrel_01 → Plants）
for (x, y, h_, nm, v) in [
    (-2.85, YF - 1.05, 1.08, 'shrub_02', 0),
    (-3.45, -1.45, 1.18, 'shrub_04', 0),
    (-3.48, 1.45, 1.12, 'shrub_02', 3),
    (-3.35, 0.25, 0.82, 'shrub_03', 1),
    (XR + 0.85, YF + 0.35, 1.05, 'shrub_04', 0),
    # 右の板塀前をふんわり柔らかく彩るボーダー低木
    (5.15, -1.65, 1.15, 'shrub_04', 0),
    (6.35, -1.68, 0.95, 'shrub_02', 2),
    (7.65, -1.65, 1.10, 'shrub_02', 0),
    (8.85, -1.70, 0.88, 'shrub_03', 0),
]:
    place(nm, (x, y), h_, group='Plants', variant=v)

# 4) 繊細なシダ（fern_02）とツルニチニチソウ（periwinkle_plant）と草花（shrub_sorrel_01 / flower_ursinia / weed_plant_02）
for (x, y, h_, v) in [
    (DX_PIPE - 0.25, DY_PIPE - 0.18, 0.52, 0),  # 縦樋受け石の脇のシダ
    (-3.18, -1.95, 0.56, 1),
    (-3.15, 0.88, 0.62, 2),
    (-3.05, 2.05, 0.58, 0),
    (4.85, -1.85, 0.58, 2),
    (7.05, -1.90, 0.52, 0),
]:
    place('fern_02', (x, y), h_, group='Plants', variant=v)

# ツルニチニチソウ（薄紫の小花が咲くイングリッシュガーデン定番のグラウンドカバー）
for i, (x, y, h_) in enumerate([
    (-1.45, YF - 1.32, 0.32), (-2.15, YF - 1.48, 0.34), (-3.05, -0.95, 0.35),
    (XR + 0.32, YF - 0.95, 0.32), (XR + 0.98, YF - 0.72, 0.34),
    (SW0 - 0.85, S2 - 0.85, 0.28), (5.65, -1.88, 0.36), (8.15, -1.92, 0.34),
]):
    place('periwinkle_plant', (x, y), h_, group='Plants', variant=i)

# 優しい草花・小花（periwinkle / flower_ursinia / weed_plant_02 — 大きなギシギシ葉の sorrel は奥へ下げて繊細に）
for i, (x, y, h_, nm) in enumerate([
    (-1.82, YF - 1.38, 0.32, 'periwinkle_plant'),
    (-2.68, YF - 1.52, 0.38, 'weed_plant_02'),
    (-3.28, -0.05, 0.36, 'periwinkle_plant'),
    (XR + 0.62, YF - 1.12, 0.36, 'flower_ursinia'),
    (-1.35, YF - 1.52, 0.30, 'flower_ursinia'),
    (6.05, -1.92, 0.42, 'weed_plant_02'),
    (7.35, -1.88, 0.36, 'periwinkle_plant'),
]):
    place(nm, (x, y), h_, group='Plants', variant=i)

# 5) 柵の根元・石畳の脇・花壇縁に自然な芝草束（alpha 付きで綺麗に抜ける grass_medium_01 / grass_medium_02 を使用）
rnd_g = random.Random(950)
for px, py in FENCE_POST_BASES:
    if (Vector((px, py)) - Vector((0.05, -0.3))).length > 13.0:
        continue
    for k in range(3):
        a = rnd_g.uniform(0, math.tau)
        r = rnd_g.uniform(0.09, 0.28)
        place(rnd_g.choice(['grass_medium_01', 'grass_medium_02']),
              (px + math.cos(a) * r, py + math.sin(a) * r), rnd_g.uniform(0.20, 0.38), group='Plants')

# 石畳小道の両縁に自然な草束を散らす（カメラ導線の中央は空ける）
for iy in range(13):
    for side_s in (-1, 1):
        gx, gy = GP.side(0.3 + iy * 0.72 + rnd_g.uniform(-0.15, 0.15), side_s * rnd_g.uniform(0.80, 1.05))
        place(rnd_g.choice(['grass_medium_01', 'grass_medium_02']), (gx, gy), rnd_g.uniform(0.14, 0.24), group='Plants')

# 6) 木々: 近くの木＋背景の森（松・モミは根元の土スカートを地面下へ -0.26m 沈めて浮きを完全に解消）
NEAR_TREES = [
    (6.6, -4.6, 8.2, 'tree_small_02', -0.05),
    (4.2, 2.8, 6.8, 'tree_small_02', -0.05),
    (-5.2, 0.4, 13.0, 'pine_tree_01', -0.28),
    (-4.2, 4.2, 11.2, 'fir_tree_01', -0.28),
    (-1.0, 5.5, 14.0, 'pine_tree_01', -0.28),
    (2.8, 6.2, 12.5, 'fir_tree_01', -0.28),
    (-7.2, -2.5, 10.8, 'fir_tree_01', -0.28),
    (7.2, 3.5, 12.2, 'pine_tree_01', -0.28),
    # 家と森のあいだをつなぐ中景の木（立て板。背景の筒の内側）
    (-9.5, 5.5, 13.5, 'fir_tree_01', -0.28), (-13.5, 0.5, 12.0, 'pine_tree_01', -0.28), (-15.5, -6.5, 11.5, 'fir_tree_01', -0.28),
    (9.8, 7.2, 13.0, 'fir_tree_01', -0.28), (12.6, -0.6, 11.0, 'tree_small_02', -0.05), (14.8, -7.0, 12.5, 'pine_tree_01', -0.28),
    (5.4, 10.5, 14.5, 'pine_tree_01', -0.28), (-5.0, 11.0, 13.5, 'fir_tree_01', -0.28), (11.2, 3.4, 8.0, 'tree_small_02', -0.05),
]
for (x, y, h_, kind, z_sink) in NEAR_TREES:
    place(kind, (x, y, z_sink), h_, group='Rest')
    for k in range(3):
        a = rnd_g.uniform(0, math.tau)
        place(rnd_g.choice(['grass_medium_01', 'grass_medium_02']),
              (x + math.cos(a) * 0.45, y + math.sin(a) * 0.45), rnd_g.uniform(0.28, 0.48), group='Plants')

# 遠くの森。背景の中心（exterior_web.py の C）から見て、筒の半径 28m より外だけに植える。
# 内側に植えると、地面の高さの低木が地面に投影されて斜めに伸びる
FC = Vector((-5.5, -10.5))
for i in range(520):
    a = random.uniform(0, math.tau)
    r = 31.0 + 40.0 * random.random() ** 1.3
    kind = random.choice(['fir_tree_01', 'pine_tree_01', 'fir_tree_01', 'tree_small_02', 'tree_small_02'])
    z_s = -0.28 if kind != 'tree_small_02' else -0.05
    place(kind, (FC.x + math.cos(a) * r, FC.y + math.sin(a) * r, z_s), random.uniform(9.0, 16.5), group='Rest')
for i in range(620):  # 林の縁の低木と若木
    a = random.uniform(0, math.tau)
    r = random.uniform(29.5, 52.0)
    place(random.choice(['shrub_02', 'shrub_04', 'shrub_02', 'tree_small_02']), (FC.x + math.cos(a) * r, FC.y + math.sin(a) * r, -0.05), random.uniform(1.6, 5.5), group='Rest')


# ================= 8. 空（HDRI）とレンダリング設定 =================
def setup_world():
    img = bpy.data.images.load(f'{ASSETS}/hdri/{HDRI}.hdr')
    small = img.copy()
    small.scale(512, 256)
    px = np.empty(512 * 256 * 4, dtype=np.float32)
    small.pixels.foreach_get(px)
    lum = px.reshape(256, 512, 4)[..., :3].sum(-1)
    iy, ix = np.unravel_index(np.argmax(lum), lum.shape)
    bpy.data.images.remove(small)
    sun_u = (ix + 0.5) / 512
    # 太陽を建物の左手前・上から斜めに当て、3D 杉シングルとスレート瓦の凹凸に美しい立体陰影を出す
    want_az = math.atan2(-1.0, -0.68)
    sun_az = (sun_u - 0.5) * 2 * math.pi
    cur_az = math.atan2(math.sin(sun_az), -math.cos(sun_az))
    rot = want_az - cur_az
    w = bpy.data.worlds.new('sky')
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Rotation'].default_value[2] = rot
    env = nt.nodes.new('ShaderNodeTexEnvironment')
    env.image = img
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Strength'].default_value = float(os.environ.get('SKY', '1.35'))
    out = nt.nodes.new('ShaderNodeOutputWorld')
    nt.links.new(tc.outputs['Generated'], mp.inputs['Vector'])
    nt.links.new(mp.outputs['Vector'], env.inputs['Vector'])
    # 空の写真の太陽は高いので、明るさの上限で切って空の光だけにし、日差しは別の太陽で低く当てる
    clamp = nt.nodes.new('ShaderNodeVectorMath')
    clamp.operation = 'MINIMUM'
    clamp.inputs[1].default_value = (3.0, 3.0, 3.0)
    nt.links.new(env.outputs['Color'], clamp.inputs[0])
    nt.links.new(clamp.outputs[0], bg.inputs['Color'])
    nt.links.new(bg.outputs['Background'], out.inputs['Surface'])
    scene.world = w


setup_world()
SUN_DIR = Vector((-0.72, -1.0, 0)).normalized()
SUN_EL = math.radians(float(os.environ.get('SUN_EL', '26')))
sun_v = SUN_DIR * math.cos(SUN_EL) + Vector((0, 0, math.sin(SUN_EL)))
sl_ = bpy.data.lights.new('sun', 'SUN')
sl_.energy = float(os.environ.get('SUN', '8.2'))
sl_.color = (1.0, 0.85, 0.66)
sl_.angle = math.radians(0.7)
so_ = bpy.data.objects.new('sun', sl_)
so_.rotation_euler = sun_v.to_track_quat('Z', 'Y').to_euler()
scene.collection.objects.link(so_)
# 木漏れ日: カメラに写らない木を、日差しの通り道に置いて影だけ落とす
gob = col('Gobo')
for (tx, tz, dist, h_, var) in ((-3.9, 3.3, 11.0, 5.2, 0), (4.6, 3.6, 12.0, 5.6, 0)):
    src = load_model('tree_small_02')[var]
    foot = Vector((tx, YF, tz)) + sun_v * dist
    e = bpy.data.objects.new('gobo', None)
    e.instance_type = 'COLLECTION'
    e.instance_collection = src
    k = h_ / src['h']
    e.scale = (k, k, k)
    e.location = (foot.x, foot.y, foot.z - h_ * 0.62)
    e.rotation_euler = (0, 0, tx)
    e.visible_camera = False
    e.visible_glossy = False
    gob.objects.link(e)
scene.render.engine = 'CYCLES'
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Medium High Contrast'
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 8
scene.cycles.transparent_max_bounces = 24

# 室内の仮のあかり（interior.py が本物に置き換える）
room_c = col('Interior')
for pos, e in (((0.05, 0.4, 1.9), 260), ((-1.6, -1.2, 2.2), 120), ((1.7, -1.2, 2.2), 120)):
    L = bpy.data.lights.new('room', 'POINT')
    L.energy = e
    L.color = (1.0, 0.8, 0.58)
    L.shadow_soft_size = 0.6
    o = bpy.data.objects.new('room_light', L)
    o.location = pos
    room_c.objects.link(o)
fl = box('room_floor', X0, X1, YFi, YBi, -0.02, 0.0, 'steps', 'Front')
for c in list(fl.users_collection):
    c.objects.unlink(fl)
room_c.objects.link(fl)

# 確認用の看板文字（焼き込みには入れず、サイトでは SIGN_TEXT で描く）
if os.path.exists('/tmp/kaushan.ttf'):
    bpy.ops.object.text_add(location=(SX, SIGN_Y - SIGN_D - 0.001, SZ + 0.012))
    tx = bpy.context.object
    tx.data.body = "Kaio's\nstudio"
    tx.data.font = bpy.data.fonts.load('/tmp/kaushan.ttf', check_existing=True)
    tx.data.size = 0.165
    tx.data.space_line = 0.82
    tx.data.align_x = 'CENTER'
    tx.data.align_y = 'CENTER'
    tx.data.extrude = 0.0004
    tx.rotation_euler = (math.pi / 2, 0, 0)
    tx.data.materials.append(M['ink'])
    bpy.ops.object.convert(target='MESH')
    link(bpy.context.object, 'Preview').name = 'sign_text_preview'

bpy.ops.wm.save_as_mainfile(filepath=OUT)
print('COTTAGE OK', len(bpy.data.objects))
