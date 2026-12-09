# アトリエの外観を、写真のような小屋として作る（→ /tmp/blend/photo.blend）
# 杉の板（シングル）張りの外壁、グレーのアスファルトの屋根、屋根の上の塔と風見鶏、横長のドーマー窓、
# 白い扉と左右のランタン、扉の右の看板と郵便受け、紫陽花の鉢、木の階段、石畳、柵、植え込みと木々。
# 部屋（interior.py）の箱を包むので、壁・扉・左の窓の位置は部屋に合わせる（座標は README の約束どおり）。
#   Blender -b --python cottage.py
# 質感の多く（外壁の板、屋根、敷石、土）はノードで作る。空・芝・木・植え込みは Poly Haven（CC0）。
import bpy, bmesh, math, os, random, sys
import numpy as np
from mathutils import Matrix, Vector

ASSETS = os.environ.get('ASSETS', os.path.expanduser('~/開発/atelier-assets/ph'))
REPO = os.environ.get('REPO', os.path.expanduser('~/開発/kaios-studio'))
HDRI = os.environ.get('HDRI', 'kloofendal_48d_partly_cloudy_puresky')
OUT = os.environ.get('OUT', '/tmp/blend/photo.blend')
random.seed(21)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---------------- 寸法（Blender。three の (x, y, z) = Blender の (x, -z, y)） ----------------
X0, X1 = -2.6, 2.7  # 部屋の内側
YFi, YBi = -2.6, 2.0
H = 3.0  # 部屋の天井（壁の上端）
T = 0.12  # 壁の厚み
XL, XR = X0 - T, X1 + T
YF, YB = YFi - T, YBi + T
CX = (X0 + X1) / 2
YM = (YF + YB) / 2  # 棟の位置
G = -0.42  # 地面の高さ（室内の床は 0）
DW, DH = 1.0, 2.15
DL, DR = CX - DW / 2, CX + DW / 2
# 左の窓（interior.py の窓と同じ）。three の z=-0.6 → Blender の y=0.6
WIN_Y, WIN_Z, WIN_W, WIN_H = 0.6, 1.62, 1.2, 1.55
PITCH = math.radians(40)
TANP = math.tan(PITCH)
RT = 0.13  # 屋根の厚み（鉛直方向ではなく面に垂直）
OV = 0.34  # 軒の出（水平）
RAKE = 0.24  # けらばの出
RIDGE = H + 0.02 + (YM - YF) * TANP  # 屋根の下面の棟の高さ
# 看板（扉の右）
SX, SZ = DR + 0.78, 1.62
SIGN_W, SIGN_H, SIGN_R = 0.78, 0.48, 0.065
SIGN_D = 0.026
SIGN_Y = YF - 0.014  # 看板の裏面
TEXT_W = 0.55  # 文字の枠の幅（site の看板の文字と同じ）

# ---------------- コレクション ----------------
def col(name, parent=None):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    p = parent or scene.collection
    if c.name not in p.children:
        p.children.link(c)
    return c


GROUPS = {g: col(g) for g in ('Front', 'Rest', 'Door', 'Sign', 'Yard', 'Plants', 'Ground', 'Preview')}
GROUPS['Preview'].hide_render = True  # 確認用（cot_prev.py だけで見せる）


def link(o, group):
    for c in list(o.users_collection):
        c.objects.unlink(o)
    GROUPS[group].objects.link(o)
    return o


# ---------------- 質感 ----------------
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


def plain(name, color, rough=0.5, metal=0.0, bump=0.0, bump_scale=200.0, spec=0.5, coat=0.0, noise_amt=0.0, noise_scale=6.0, color2=None):
    m, t, p = new_mat(name)
    geo = t.node('ShaderNodeNewGeometry')
    c = hexc(color)
    if noise_amt > 0:
        n = t.noise(geo.outputs['Position'], noise_scale, 5)
        c = t.mix(t.maprange(n, 0.5 - noise_amt, 0.5 + noise_amt), hexc(color), hexc(color2 or color))
    set_in(t, p, 'Base Color', c)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    p.inputs['Specular IOR Level'].default_value = spec
    p.inputs['Coat Weight'].default_value = coat
    if bump > 0:
        n2 = t.noise(geo.outputs['Position'], bump_scale, 6)
        t.link(t.bump(n2, bump, 0.002), p.inputs['Normal'])
    return m


def shingle_wall():
    """杉のシングル張り: 横に並ぶ段（高さ CH）、段ごとに幅のばらばらな板。板ごとに色を変え、段の下端に影"""
    m, t, p = new_mat('shingle')
    CH = 0.165
    geo = t.node('ShaderNodeNewGeometry')
    P = t.xyz(geo.outputs['Position'])
    N = t.xyz(geo.outputs['Normal'])
    h = t.math('ADD', t.math('MULTIPLY', P[0], t.math('ABSOLUTE', N[1])), t.math('MULTIPLY', P[1], t.math('ABSOLUTE', N[0])))
    vv = t.math('DIVIDE', P[2], CH)
    row = t.math('FLOOR', vv)
    fr = t.math('FRACT', vv)
    w = t.math('ADD', t.math('MULTIPLY', h, 4.6), t.math('MULTIPLY', row, 7.31))
    vor = t.voronoi(w=w, scale=1.0, rand=1.0)
    edge = t.voronoi(w=w, scale=1.0, feature='DISTANCE_TO_EDGE')[0]
    rc = t.node('ShaderNodeSeparateColor')
    t.link(vor[1], rc.inputs[0])
    rnd = rc.outputs[0]
    rnd2 = rc.outputs[1]
    col = t.ramp(rnd, [(0.0, '#8c5530'), (0.16, '#b07440'), (0.32, '#c99a66'), (0.48, '#9b6a44'), (0.62, '#7a5236'), (0.78, '#d0a674'), (0.9, '#a77a50'), (1.0, '#8a6a52')])
    # 木目（縦に流れる筋）と、板ごとの日焼けのむら
    grain = t.noise(t.comb(t.math('MULTIPLY', h, 90.0), t.math('MULTIPLY', P[2], 4.0), t.math('MULTIPLY', rnd2, 40.0)), 1.0, 6, 0.6)
    col = t.mix(t.maprange(grain, 0.3, 0.75, 0.0, 1.0), col, t.mix(0.5, col, hexc('#6a4a32'), 'MULTIPLY'))
    weather = t.noise(geo.outputs['Position'], 0.6, 3)
    col = t.mix(t.maprange(weather, 0.35, 0.7, 0.0, 0.25), col, hexc('#8d8478'))
    # 板の隙間と、段の下端（上の段の板が重なるところ）の影
    gap = t.maprange(edge, 0.0, 0.022, 1.0, 0.0)
    shade = t.maprange(fr, 0.8, 1.0, 1.0, 0.55)
    dark = t.math('MULTIPLY', shade, t.math('SUBTRACT', 1.0, t.math('MULTIPLY', gap, 0.65)))
    col = t.mix(1.0, col, t.comb(dark, dark, dark), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.78
    p.inputs['Specular IOR Level'].default_value = 0.35
    height = t.math('SUBTRACT', t.math('SUBTRACT', 1.0, fr), t.math('MULTIPLY', gap, 0.6))
    height = t.math('ADD', height, t.math('MULTIPLY', grain, 0.12))
    t.link(t.bump(height, 0.55, 0.012), p.inputs['Normal'])
    return m


def asphalt():
    """アスファルトシングルの屋根: UV（u=棟に沿う, v=軒から斜面に沿う、単位 m）"""
    m, t, p = new_mat('asphalt')
    C = 0.143
    uv = t.node('ShaderNodeUVMap', uv_map='UVMap')
    U = t.xyz(uv.outputs['UV'])
    vv = t.math('DIVIDE', U[1], C)
    row = t.math('FLOOR', vv)
    fr = t.math('FRACT', vv)
    w = t.math('ADD', t.math('MULTIPLY', U[0], 2.9), t.math('MULTIPLY', row, 5.17))
    vor = t.voronoi(w=w, scale=1.0, rand=0.9)
    edge = t.voronoi(w=w, scale=1.0, feature='DISTANCE_TO_EDGE')[0]
    rc = t.node('ShaderNodeSeparateColor')
    t.link(vor[1], rc.inputs[0])
    col = t.ramp(rc.outputs[0], [(0.0, '#2c2e30'), (0.3, '#3c3e40'), (0.55, '#333537'), (0.8, '#46484a'), (1.0, '#37383a')])
    gran = t.noise(t.comb(t.math('MULTIPLY', U[0], 1.0), t.math('MULTIPLY', U[1], 1.0), 0.0), 700.0, 2, 0.5)
    col = t.mix(t.maprange(gran, 0.3, 0.7, 0.0, 1.0), t.mix(0.25, col, hexc('#202122'), 'MULTIPLY'), t.mix(0.18, col, hexc('#8a8c8e'), 'SCREEN'))
    weather = t.noise(t.comb(U[0], U[1], 0.0), 0.5, 3)
    col = t.mix(t.maprange(weather, 0.35, 0.7, 0.0, 0.3), col, hexc('#6f6f6c'))
    gap = t.maprange(edge, 0.0, 0.012, 1.0, 0.0)
    shade = t.maprange(fr, 0.78, 1.0, 1.0, 0.45)
    dark = t.math('MULTIPLY', shade, t.math('SUBTRACT', 1.0, t.math('MULTIPLY', gap, 0.6)))
    col = t.mix(1.0, col, t.comb(dark, dark, dark), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.88
    p.inputs['Specular IOR Level'].default_value = 0.3
    height = t.math('ADD', t.math('SUBTRACT', 1.0, fr), t.math('MULTIPLY', gran, 0.15))
    height = t.math('SUBTRACT', height, t.math('MULTIPLY', gap, 0.5))
    t.link(t.bump(height, 0.6, 0.008), p.inputs['Normal'])
    return m


def pavers():
    """敷石: 横に流れる段に、長さのばらばらな四角い石。灰色とベージュが混ざる"""
    m, t, p = new_mat('pavers')
    RH = 0.205
    geo = t.node('ShaderNodeNewGeometry')
    P = t.xyz(geo.outputs['Position'])
    vv = t.math('DIVIDE', P[1], RH)
    row = t.math('FLOOR', vv)
    fr = t.math('FRACT', vv)
    w = t.math('ADD', t.math('MULTIPLY', P[0], 3.0), t.math('MULTIPLY', row, 3.71))
    vor = t.voronoi(w=w, scale=1.0, rand=0.85)
    edge = t.voronoi(w=w, scale=1.0, feature='DISTANCE_TO_EDGE')[0]
    rc = t.node('ShaderNodeSeparateColor')
    t.link(vor[1], rc.inputs[0])
    col = t.ramp(rc.outputs[0], [(0.0, '#8f8a84'), (0.25, '#a9a39a'), (0.45, '#b8ad9b'), (0.62, '#9d978f'), (0.8, '#c3b8a6'), (1.0, '#a59c8e')])
    speck = t.noise(geo.outputs['Position'], 160.0, 4)
    col = t.mix(t.maprange(speck, 0.35, 0.7, 0.0, 1.0), t.mix(0.2, col, hexc('#5c5852'), 'MULTIPLY'), col)
    joint_v = t.maprange(edge, 0.0, 0.035, 1.0, 0.0)
    joint_h = t.math('MAXIMUM', t.maprange(fr, 0.0, 0.035, 1.0, 0.0), t.maprange(fr, 0.965, 1.0, 0.0, 1.0))
    joint = t.math('MAXIMUM', joint_v, joint_h)
    col = t.mix(joint, col, hexc('#5f5a52'))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.85
    height = t.math('SUBTRACT', 1.0, joint)
    height = t.math('ADD', height, t.math('MULTIPLY', speck, 0.1))
    t.link(t.bump(height, 0.6, 0.006), p.inputs['Normal'])
    return m


def mulch():
    m, t, p = new_mat('mulch')
    geo = t.node('ShaderNodeNewGeometry')
    vor = t.voronoi(vec=geo.outputs['Position'], scale=45.0, dim='3D')
    rc = t.node('ShaderNodeSeparateColor')
    t.link(vor[1], rc.inputs[0])
    col = t.ramp(rc.outputs[0], [(0.0, '#2a1c13'), (0.35, '#3e2a1c'), (0.7, '#55392a'), (1.0, '#33241a')])
    n = t.noise(geo.outputs['Position'], 6.0, 4)
    col = t.mix(t.maprange(n, 0.4, 0.65, 0.0, 0.35), col, hexc('#4a4232'))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.95
    t.link(t.bump(vor[0], 0.8, 0.02), p.inputs['Normal'])
    return m


def pbr(name, tdir, scale=1.0, tint=None, tint_amt=0.0, rough=None, normal=1.0, coord='Object', blend=0.25, bright=1.0):
    """Poly Haven の質感をボックス投影で貼る。tint で色を寄せる"""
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
        lum = t.math('MULTIPLY_ADD', bw.outputs[0], 1.4)
        lum.node.inputs[2].default_value = 0.35
        tinted = t.mix(1.0, t.comb(lum, lum, lum), hexc(tint), 'MULTIPLY')
        col = t.mix(tint_amt, col, tinted)
    if bright != 1.0:
        col = t.mix(1.0, col, (bright, bright, bright, 1), 'MULTIPLY')
    set_in(t, p, 'Base Color', col)
    if rough is not None:
        p.inputs['Roughness'].default_value = rough
    elif os.path.exists(f'{d}/Rough.jpg'):
        t.link(t.img(f'{d}/Rough.jpg', v, 'Non-Color', 'BOX', blend).outputs['Color'], p.inputs['Roughness'])
    if normal > 0 and os.path.exists(f'{d}/nor_gl.jpg'):
        nm = t.node('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = normal
        t.link(t.img(f'{d}/nor_gl.jpg', v, 'Non-Color', 'BOX', blend).outputs['Color'], nm.inputs['Color'])
        t.link(nm.outputs['Normal'], p.inputs['Normal'])
    return m


def glass(name='glass', clear=False):
    m, t, p = new_mat(name)
    p.inputs['Base Color'].default_value = (0.02, 0.025, 0.028, 1) if not clear else (0.9, 0.9, 0.88, 1)
    p.inputs['Roughness'].default_value = 0.03 if not clear else 0.12
    p.inputs['Specular IOR Level'].default_value = 1.0
    p.inputs['Coat Weight'].default_value = 0.6
    if clear:
        p.inputs['Transmission Weight'].default_value = 1.0
        p.inputs['IOR'].default_value = 1.45
    return m


def emit(name, color, strength):
    m, t, p = new_mat(name)
    p.inputs['Base Color'].default_value = hexc(color)
    p.inputs['Emission Color'].default_value = hexc(color)
    p.inputs['Emission Strength'].default_value = strength
    return m


def hydrangea_mat():
    """紫陽花の花房: 小さな花（4 枚の花びら）が集まった、ふくらんだ房。白に少し黄緑"""
    m, t, p = new_mat('hydrangea')
    geo = t.node('ShaderNodeNewGeometry')
    pos = geo.outputs['Position']
    vor = t.voronoi(vec=pos, scale=110.0, dim='3D')
    rc = t.node('ShaderNodeSeparateColor')
    t.link(vor[1], rc.inputs[0])
    dome = t.maprange(vor[0], 0.0, 0.75, 1.0, 0.0)  # 1 つの花の中心ほど高い
    lump = t.noise(pos, 22.0, 3)
    col = t.ramp(rc.outputs[0], [(0.0, '#e8e7d6'), (0.45, '#e2e5cb'), (0.75, '#efeee2'), (1.0, '#d5ddb4')])
    col = t.mix(t.maprange(dome, 0.0, 0.35, 0.35, 0.0), col, hexc('#a9b585'))
    col = t.mix(t.maprange(lump, 0.3, 0.62, 0.3, 0.0), col, hexc('#9fae7c'))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = 0.6
    p.inputs['Specular IOR Level'].default_value = 0.3
    p.inputs['Subsurface Weight'].default_value = 0.3
    p.inputs['Subsurface Radius'].default_value = (0.02, 0.02, 0.015)
    t.link(t.bump(t.math('ADD', dome, t.math('MULTIPLY', lump, 2.0)), 0.7, 0.012), p.inputs['Normal'])
    return m


def leaf_mat(name, base, vein, rough=0.45, variegate=None):
    m, t, p = new_mat(name)
    uv = t.node('ShaderNodeUVMap', uv_map='UVMap')
    U = t.xyz(uv.outputs['UV'])
    # u: 葉の幅方向（-1..1）、v: 付け根→先（0..1）
    mid = t.maprange(t.math('ABSOLUTE', U[0]), 0.0, 0.06, 1.0, 0.0)
    vein_pat = t.math('SINE', t.math('MULTIPLY', t.math('SUBTRACT', U[1], t.math('MULTIPLY', t.math('ABSOLUTE', U[0]), 0.6)), 40.0))
    side = t.maprange(vein_pat, 0.85, 1.0, 0.0, 0.5)
    geo = t.node('ShaderNodeNewGeometry')
    n = t.noise(geo.outputs['Position'], 30.0, 4)
    col = t.mix(t.maprange(n, 0.3, 0.7, 0.0, 0.6), hexc(base), t.mix(0.35, hexc(base), hexc('#c8d89a'), 'SCREEN'))
    if variegate:
        edge = t.maprange(t.math('ABSOLUTE', U[0]), 0.62, 0.8, 0.0, 1.0)
        col = t.mix(edge, col, hexc(variegate))
    col = t.mix(t.math('MULTIPLY', t.math('MAXIMUM', mid, side), 0.6), col, hexc(vein))
    set_in(t, p, 'Base Color', col)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = 0.35
    p.inputs['Subsurface Weight'].default_value = 0.15
    t.link(t.bump(t.math('MAXIMUM', mid, side), -0.4, 0.004), p.inputs['Normal'])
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
        hw, hh, r = SIGN_W / 2 - inset, SIGN_H / 2 - inset, SIGN_R + inset * 0.2
        dx, dy = np.abs(x) - hw, np.abs(y) - hh
        rect = np.maximum(dx, dy)
        cx, cy = np.abs(x) - (SIGN_W / 2), np.abs(y) - (SIGN_H / 2)
        circ = (SIGN_R + inset) - np.sqrt(cx * cx + cy * cy)
        return np.maximum(rect, circ)

    rng = np.random.default_rng(3)
    base = np.array(hexc('#efe6d0')[:3])
    img = np.ones((h, w, 3)) * base
    # 塗りのむら（ごく弱い）と刷毛目（横）
    lo = rng.random((h // 40 + 2, w // 40 + 2))
    from numpy import kron
    blot = kron(lo, np.ones((40, 40)))[:h, :w]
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
    # 縁の近くは少し暗く（板の面取りの陰）
    edge = np.clip(-sdf(0.0) / 0.01, 0, 1)[..., None]
    img *= 0.88 + 0.12 * edge
    rgba = np.concatenate([img, np.ones((h, w, 1))], -1)[::-1]  # Blender の画像は下から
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
    p.inputs['Coat Weight'].default_value = 0.2
    geo = t.node('ShaderNodeNewGeometry')
    t.link(t.bump(t.noise(geo.outputs['Position'], 400.0, 4), 0.04, 0.001), p.inputs['Normal'])
    return m


M = {
    'shingle': shingle_wall(),
    'asphalt': asphalt(),
    'trim': plain('trim', '#f3f1ea', 0.48, bump=0.04, bump_scale=260, noise_amt=0.15, noise_scale=3, color2='#ebe8df'),
    'door': plain('door_paint', '#f5f4ef', 0.32, bump=0.03, bump_scale=300, coat=0.2),
    'glass': glass(),
    'clear': glass('clear_glass', clear=True),
    'black': plain('black_metal', '#161616', 0.42, metal=0.7, noise_amt=0.2, noise_scale=40, color2='#232220'),
    'copper': plain('copper', '#b4643a', 0.32, metal=1.0, noise_amt=0.35, noise_scale=9, color2='#c98252'),
    'bronze': plain('bronze', '#4e3d2d', 0.38, metal=0.85, noise_amt=0.3, noise_scale=30, color2='#6a5440'),
    'planter': plain('planter', '#1c1c1c', 0.5, bump=0.05, bump_scale=120, noise_amt=0.2, noise_scale=20, color2='#262626'),
    'soil': plain('soil', '#2b2018', 0.95, bump=0.4, bump_scale=60, noise_amt=0.4, noise_scale=40, color2='#3b2c20'),
    'concrete': plain('concrete', '#a19d95', 0.9, bump=0.15, bump_scale=60, noise_amt=0.35, noise_scale=8, color2='#8f8b84'),
    'bulb': emit('bulb', '#ffcf8a', 18.0),
    'steps': pbr('steps', 'japanese_cedar_planks', 1.0, '#a8865f', 0.45, normal=0.8, bright=0.95),
    'fence': pbr('fence', 'weathered_planks', 0.8, '#8c857a', 0.7, normal=1.0),
    'lawn': pbr('lawn', 'leafy_grass', 0.45, '#5d8f2c', 0.55, normal=1.0, bright=1.05),
    'pavers': pavers(),
    'mulch': mulch(),
    'sign_face': sign_mat(),
    'sign_edge': plain('sign_edge', '#3a2b20', 0.5),
    'hydrangea': hydrangea_mat(),
    'hleaf': leaf_mat('hydrangea_leaf', '#264d21', '#3f6a32', 0.55),
    'hosta': leaf_mat('hosta_leaf', '#3f6e33', '#5f8a45', 0.5, variegate='#c7cf8a'),
    'box_leaf': leaf_mat('boxwood_leaf', '#2b4f22', '#36602b', 0.5),
    'ink': plain('vane_black', '#121212', 0.5, metal=0.6),
}


# ---------------- 形の部品 ----------------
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
    """多角形（xy）を z0..z1 に押し出す。axis='y' なら多角形を xz に置いて y 方向へ"""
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


def tube(name, pts, r, mat, group):
    """点を通る細い管（ランタンの腕など）"""
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = r
    cu.bevel_resolution = 4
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


# ================= 建物 =================
ZW0 = -0.30  # 外壁の下端（土台の上）
ZF = 2.84  # 外壁の上端（幕板の下）


def wall_pieces(name, rects, axis, plane0, plane1, group):
    """壁を、開口を避けた長方形の板の集まりとして作る。rects は (a0, a1, z0, z1)。axis='x' なら a は x"""
    objs = []
    for i, (a0, a1, z0, z1) in enumerate(rects):
        if axis == 'x':
            objs.append(box(f'{name}{i}', a0, a1, plane0, plane1, z0, z1, 'shingle', group))
        else:
            objs.append(box(f'{name}{i}', plane0, plane1, a0, a1, z0, z1, 'shingle', group))
    return join(objs, name)


# 正面（扉の穴）
wall_pieces('wall_front', [(XL, DL, ZW0, H), (DR, XR, ZW0, H), (DL, DR, DH, H), (DL, DR, ZW0, 0.0)], 'x', YF, YF + T, 'Front')
# 左（窓の穴）。名前は interior.py が参照する
wy0, wy1 = WIN_Y - WIN_W / 2, WIN_Y + WIN_W / 2
wz0, wz1 = WIN_Z - WIN_H / 2, WIN_Z + WIN_H / 2
wall_pieces('wall_left', [(YF, wy0, ZW0, H), (wy1, YB, ZW0, H), (wy0, wy1, wz1, H), (wy0, wy1, ZW0, wz0)], 'y', XL, XL + T, 'Rest')
wall_pieces('wall_right', [(YF, YB, ZW0, H)], 'y', XR - T, XR, 'Rest')
wall_pieces('wall_back', [(XL, XR, ZW0, H)], 'x', YB - T, YB, 'Rest')


def swap_xy(o):
    """prism(axis='y') で作った形の x と y を入れ替える（多角形を yz に置き、x 方向へ押し出した形にする）。
    入れ替えると裏返るので、面の向きを直す"""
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


def gable(name, x0, x1, group):
    pts = [(YF, H), (YB, H), (YM, RIDGE + 0.05)]
    return swap_xy(prism(name, pts, x0, x1, 'shingle', group, axis='y'))


gable('gable_left', XL, XL + T, 'Rest')
gable('gable_right', XR - T, XR, 'Rest')

# 白い見切り: 角の板、幕板、水切り（下端）、土台
TR = 0.026  # 見切りの出
for (x, sx) in ((XL, 1), (XR, -1)):
    for (y, sy, grp) in ((YF, 1, 'Front'), (YB, -1, 'Rest')):
        # 正面（または背面）側の板と、側面側の板
        box('corner', min(x, x + sx * 0.14), max(x, x + sx * 0.14), min(y, y - sy * TR), max(y, y - sy * TR), -0.26, ZF, 'trim', grp, bevel=0.004)
        box('corner', min(x, x - sx * TR), max(x, x - sx * TR), min(y, y + sy * 0.14), max(y, y + sy * 0.14), -0.26, ZF, 'trim', 'Rest', bevel=0.004)
box('frieze_front', XL - TR, XR + TR, YF - TR, YF, ZF, H + 0.02, 'trim', 'Front', bevel=0.004)
box('frieze_back', XL - TR, XR + TR, YB, YB + TR, ZF, H + 0.02, 'trim', 'Rest', bevel=0.004)
box('frieze_left', XL - TR, XL, YF, YB, ZF, H + 0.02, 'trim', 'Rest', bevel=0.004)
box('frieze_right', XR, XR + TR, YF, YB, ZF, H + 0.02, 'trim', 'Rest', bevel=0.004)
box('watertable_front', XL - TR - 0.004, XR + TR + 0.004, YF - TR - 0.004, YF, -0.27, -0.12, 'trim', 'Front', bevel=0.004)
box('watertable_back', XL - TR - 0.004, XR + TR + 0.004, YB, YB + TR + 0.004, -0.27, -0.12, 'trim', 'Rest', bevel=0.004)
box('watertable_left', XL - TR - 0.004, XL, YF, YB, -0.27, -0.12, 'trim', 'Rest', bevel=0.004)
box('watertable_right', XR, XR + TR + 0.004, YF, YB, -0.27, -0.12, 'trim', 'Rest', bevel=0.004)
# 土台（コンクリート）: 室内の床（0）の下。扉の下は木の敷居
box('foundation_front', XL + 0.01, XR - 0.01, YF + 0.008, YF + T, G - 0.05, -0.26, 'concrete', 'Front')
box('foundation_rest', XL + 0.008, XR - 0.008, YF + T, YB - 0.008, G - 0.05, -0.26, 'concrete', 'Rest')


# ---- 屋根（棟は x 方向。前後に下る） ----
def roof_slab(name, side):
    """side=-1: 正面側、+1: 奥側。上面に UV（m）を付け、上面はアスファルト、ほかの面は白"""
    eave_y = (YF - OV) if side < 0 else (YB + OV)
    z_eave = H + 0.02 - OV * TANP
    x0, x1 = XL - RAKE, XR + RAKE
    up = RT / math.cos(PITCH)
    # 下面 4 点と上面 4 点（棟側は反対側の屋根と突き合わせるため少し越す）
    over = 0.0
    yr = YM + side * -over
    lo = [(x0, eave_y, z_eave), (x1, eave_y, z_eave), (x1, yr, RIDGE), (x0, yr, RIDGE)]
    hi = [(x, y, z + up) for x, y, z in lo]
    bm = bmesh.new()
    V = [bm.verts.new(p) for p in lo + hi]
    faces = [
        (4, 5, 6, 7),  # 上
        (0, 3, 2, 1),  # 下
        (0, 1, 5, 4),  # 軒先
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]
    F = [bm.faces.new([V[i] for i in f]) for f in faces]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uvl = bm.loops.layers.uv.new('UVMap')
    slope_len = math.hypot(abs(yr - eave_y), RIDGE - z_eave)
    for f in bm.faces:
        for lp in f.loops:
            p = lp.vert.co
            s = math.hypot(p.y - eave_y, (p.z - up if lp.vert.index >= 4 else p.z) - z_eave)
            lp[uvl].uv = (p.x, s)
    F[0].material_index = 0
    for f in F[1:]:
        f.material_index = 1
    return mesh_obj(name, bm, ['asphalt', 'trim'], 'Rest'), up, z_eave


roof_f, UPT, Z_EAVE = roof_slab('roof_front', -1)
roof_b, _, _ = roof_slab('roof_back', 1)


def roof_top(y):
    """主屋根の上面の高さ（正面側の斜面）"""
    return H + 0.02 + (y - YF) * TANP + UPT


# 棟包み（屋根と同じ素材の細い帯）
ridge_z = RIDGE + UPT
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1.0)
for v in bm.verts:
    v.co.x = CX + v.co.x * (XR - XL + 2 * RAKE)
    v.co.y = YM + v.co.y * 0.26
    v.co.z = ridge_z - 0.03 + (v.co.z + 0.5) * 0.06
uvl = bm.loops.layers.uv.new('UVMap')
for f in bm.faces:
    for lp in f.loops:
        lp[uvl].uv = (lp.vert.co.x, lp.vert.co.y * 3)
mesh_obj('ridge_cap', bm, ['asphalt'], 'Rest')

# 軒先の鼻隠し（白）とけらば（破風板）
for side, grp in ((-1, 'Front'), (1, 'Rest')):
    ey = (YF - OV) if side < 0 else (YB + OV)
    y0, y1 = (ey - 0.03, ey) if side < 0 else (ey, ey + 0.03)
    box('fascia', XL - RAKE - 0.03, XR + RAKE + 0.03, y0, y1, Z_EAVE - 0.12, Z_EAVE + UPT + 0.01, 'trim', grp, bevel=0.004)
    # 軒裏（下から見える白い面）
    box('soffit', XL - RAKE, XR + RAKE, min(ey, YF if side < 0 else YB), max(ey, YF if side < 0 else YB), Z_EAVE - 0.12, Z_EAVE - 0.1, 'trim', grp)
for x0 in (XL - RAKE - 0.035, XR + RAKE):
    for side in (-1, 1):
        ey = (YF - OV) if side < 0 else (YB + OV)
        # 斜めの板: 軒から棟まで
        L = math.hypot(YM - ey, RIDGE - Z_EAVE)
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x = x0 + 0.0175 + v.co.x * 0.035
            v.co.y = v.co.y * L
            v.co.z = v.co.z * 0.2 + 0.02
        ang = math.atan2(RIDGE - Z_EAVE, (YM - ey))
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(ang if side < 0 else ang, 3, 'X'))
        mid = Vector((0, (ey + YM) / 2, (Z_EAVE + RIDGE) / 2 + UPT * 0.5))
        bmesh.ops.translate(bm, verts=bm.verts, vec=mid)
        for f in bm.faces:
            f.smooth = False
        mesh_obj('rake', bm, ['trim'], 'Front' if (x0 < 0 and side < 0) else 'Rest')

# ---- ドーマー（正面の斜面から立ち上がる、横長の窓の箱） ----
DX0, DX1 = -1.85, 2.3
DYF = YF + 0.42  # ドーマーの前の面
DZ1 = 4.42  # ドーマーの前の面の上端
D_PITCH = math.radians(14)
DOV = 0.22
d_base = roof_top(DYF) - 0.04


def dormer_roof_z(y):
    return DZ1 + 0.02 + (y - (DYF - DOV)) * math.tan(D_PITCH)


# ドーマーの屋根が主屋根に当たる位置（上面どうし）
yy = DYF
while dormer_roof_z(yy) + RT / math.cos(D_PITCH) > roof_top(yy) and yy < YM:
    yy += 0.005
D_YEND = yy + 0.12  # 主屋根の中へ少し埋める
# 前の面（白い板）。3 つの窓の穴を避けて板を並べる
DWW, DWH, DWX = 1.08, 0.36, (-1.32, 0.0, 1.32)
WZc = (d_base + 0.09 + DZ1 - 0.2) / 2
dcx = (DX0 + DX1) / 2
xs_ = [DX0] + [v for xo in DWX for v in (dcx + xo - DWW / 2, dcx + xo + DWW / 2)] + [DX1]
pieces = [box('dormer_face', DX0, DX1, DYF, DYF + 0.1, d_base, WZc - DWH / 2, 'trim', 'Front'),
          box('dormer_face', DX0, DX1, DYF, DYF + 0.1, WZc + DWH / 2, DZ1, 'trim', 'Front')]
for i in range(0, len(xs_), 2):
    pieces.append(box('dormer_face', xs_[i], xs_[i + 1], DYF, DYF + 0.1, WZc - DWH / 2, WZc + DWH / 2, 'trim', 'Front'))
join(pieces, 'dormer_face')
# 両側の三角の壁（シングル）
for x0, x1 in ((DX0, DX0 + 0.1), (DX1 - 0.1, DX1)):
    pts = [(DYF, d_base), (D_YEND, roof_top(D_YEND) - 0.05), (D_YEND, dormer_roof_z(D_YEND)), (DYF, DZ1)]
    swap_xy(prism('dormer_cheek', pts, x0, x1, 'shingle', 'Rest', axis='y'))
# ドーマーの屋根
bm = bmesh.new()
dx0, dx1 = DX0 - 0.16, DX1 + 0.16
y0, y1 = DYF - DOV, D_YEND
up = RT / math.cos(D_PITCH)
lo = [(dx0, y0, dormer_roof_z(y0)), (dx1, y0, dormer_roof_z(y0)), (dx1, y1, dormer_roof_z(y1)), (dx0, y1, dormer_roof_z(y1))]
hi = [(x, y, z + up) for x, y, z in lo]
V = [bm.verts.new(p) for p in lo + hi]
F = [bm.faces.new([V[i] for i in f]) for f in ((4, 5, 6, 7), (0, 3, 2, 1), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))]
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
uvl = bm.loops.layers.uv.new('UVMap')
for f in bm.faces:
    for lp in f.loops:
        p = lp.vert.co
        lp[uvl].uv = (p.x, (p.y - y0) / math.cos(D_PITCH))
F[0].material_index = 0
for f in F[1:]:
    f.material_index = 1
mesh_obj('dormer_roof', bm, ['asphalt', 'trim'], 'Rest')
box('dormer_fascia', dx0 - 0.03, dx1 + 0.03, y0 - 0.03, y0, dormer_roof_z(y0) - 0.14, dormer_roof_z(y0) + up + 0.01, 'trim', 'Front', bevel=0.004)
for x in (dx0 - 0.03, dx1):
    box('dormer_rake', x, x + 0.03, y0, DYF + 0.1, dormer_roof_z(y0) - 0.1, dormer_roof_z(DYF) + up + 0.01, 'trim', 'Front')
# ドーマーの下端の見切り（屋根との取り合い）
box('dormer_sill', DX0 - 0.02, DX1 + 0.02, DYF - 0.05, DYF + 0.02, d_base, d_base + 0.09, 'trim', 'Front', bevel=0.005)
box('dormer_head', DX0 - 0.02, DX1 + 0.02, DYF - 0.045, DYF, DZ1 - 0.2, DZ1 - 0.12, 'trim', 'Front', bevel=0.004)


def window(name, xc, zc, w, h, y_face, cols, rows, group, axis='x', casing=0.08, depth=0.05):
    """白い枠の窓（ガラスは奥、桟は手前）。axis='x' は正面（-y 向き）、'y' は左の側面（-x 向き）"""
    parts = []

    def B(a0, a1, d0, d1, z0, z1, mat, bev=0.0):
        if axis == 'x':
            parts.append(box(name, xc + a0, xc + a1, y_face + d0, y_face + d1, z0, z1, mat, group, bevel=bev))
        else:
            parts.append(box(name, y_face + d0, y_face + d1, xc + a0, xc + a1, z0, z1, mat, group, bevel=bev))

    hw, hh = w / 2, h / 2
    # 外枠（壁より前へ出る）
    if casing > 0:
        B(-hw - casing, -hw, -0.035, 0.0, zc - hh - 0.02, zc + hh + 0.02, 'trim', 0.004)
        B(hw, hw + casing, -0.035, 0.0, zc - hh - 0.02, zc + hh + 0.02, 'trim', 0.004)
        B(-hw - casing - 0.02, hw + casing + 0.02, -0.04, 0.0, zc + hh, zc + hh + casing, 'trim', 0.004)
        B(-hw - casing - 0.03, hw + casing + 0.03, -0.06, 0.01, zc - hh - 0.055, zc - hh, 'trim', 0.004)
    # 奥のガラス
    B(-hw, hw, depth, depth + 0.01, zc - hh, zc + hh, 'glass')
    # 障子（框）と桟
    fw = 0.045
    B(-hw, -hw + fw, depth - 0.035, depth, zc - hh, zc + hh, 'trim')
    B(hw - fw, hw, depth - 0.035, depth, zc - hh, zc + hh, 'trim')
    B(-hw, hw, depth - 0.035, depth, zc + hh - fw, zc + hh, 'trim')
    B(-hw, hw, depth - 0.035, depth, zc - hh, zc - hh + fw, 'trim')
    for i in range(1, cols):
        a = -hw + w * i / cols
        B(a - 0.011, a + 0.011, depth - 0.025, depth, zc - hh, zc + hh, 'trim')
    for j in range(1, rows):
        z = zc - hh + h * j / rows
        B(-hw, hw, depth - 0.025, depth, z - 0.011, z + 0.011, 'trim')
    # 窓の穴の内側（見込み）
    B(-hw, hw, 0.0, depth, zc + hh - 0.01, zc + hh, 'trim')
    B(-hw - 0.005, -hw, 0.0, depth, zc - hh, zc + hh, 'trim')
    B(hw, hw + 0.005, 0.0, depth, zc - hh, zc + hh, 'trim')
    return join(parts, name)


# ドーマーの 3 つの窓（1 列 6 枚のガラス）
for i, xo in enumerate(DWX):
    window('dormer_win', dcx + xo, WZc, DWW, DWH, DYF, 6, 1, 'Front', casing=0.07, depth=0.06)

# 左の側面の窓: 上に欄間（6 枚）、下に 3 枚の縦長の窓（それぞれ 2×3 の桟）
TRANS_H = 0.36
low_h = WIN_H - TRANS_H - 0.05
# 窓の障子と桟は部屋の側（interior.py）が壁を貫いて作る。ここは外の枠だけ
# 欄間と下の窓の間の横木、外の大きな枠
for (a0, a1) in ((wy0 - 0.11, wy0), (wy1, wy1 + 0.11)):
    box('win_casing', XL - 0.035, XL, a0, a1, wz0 - 0.02, wz1 + 0.02, 'trim', 'Rest', bevel=0.004)
box('win_head', XL - 0.045, XL, wy0 - 0.13, wy1 + 0.13, wz1, wz1 + 0.12, 'trim', 'Rest', bevel=0.004)
box('win_cap', XL - 0.07, XL, wy0 - 0.15, wy1 + 0.15, wz1 + 0.12, wz1 + 0.145, 'trim', 'Rest', bevel=0.004)
box('win_sill', XL - 0.07, XL + 0.01, wy0 - 0.14, wy1 + 0.14, wz0 - 0.06, wz0, 'trim', 'Rest', bevel=0.005)


# ---- 妻の換気口（左右の三角の上の方） ----
def vent(x_face, sign_x):
    parts = []
    y0, y1 = YM - 0.24, YM + 0.24
    z0, z1 = RIDGE - 0.95, RIDGE - 0.62
    xo = x_face + sign_x * -0.03
    parts.append(box('vent', min(x_face, xo), max(x_face, xo), y0 - 0.05, y1 + 0.05, z0 - 0.05, z1 + 0.05, 'trim', 'Rest', bevel=0.004))
    parts.append(box('vent', min(x_face, xo) - 0.002 * sign_x, max(x_face, xo) - 0.002 * sign_x, y0, y1, z0, z1, 'black', 'Rest'))
    for k in range(6):
        z = z0 + 0.02 + k * (z1 - z0 - 0.04) / 5
        parts.append(box('vent', min(x_face, xo) - 0.01, max(x_face, xo), y0, y1, z - 0.008, z + 0.008, 'trim', 'Rest'))
    join(parts, 'vent')


vent(XL, 1)
vent(XR, -1)

# ---- 屋根の上の塔（キューポラ）と風見鶏 ----
CUX, CUY = CX + 0.62, YM
cb = 0.36  # 半幅
cz0 = RIDGE - 0.4
cz1 = ridge_z + 0.42  # 下の箱の上端
parts = [box('cupola_base', CUX - cb, CUX + cb, CUY - cb, CUY + cb, cz0, cz1, 'trim', 'Rest', bevel=0.006)]
parts.append(box('cupola_band', CUX - cb - 0.025, CUX + cb + 0.025, CUY - cb - 0.025, CUY + cb + 0.025, cz1 - 0.04, cz1 + 0.02, 'trim', 'Rest', bevel=0.005))
lz0, lz1 = cz1 + 0.02, cz1 + 0.5
lb = cb - 0.03
parts.append(box('cupola_post', CUX - lb, CUX + lb, CUY - lb, CUY + lb, lz0, lz1, 'trim', 'Rest'))
# 4 面の窓（格子）。ガラスは面の少し奥
for ang in range(4):
    R = Matrix.Rotation(ang * math.pi / 2, 4, 'Z')
    for (a0, a1, d0, d1, z0, z1, mat) in (
        (-lb + 0.07, lb - 0.07, -lb - 0.001, -lb + 0.02, lz0 + 0.06, lz1 - 0.06, 'glass'),
        (-lb + 0.07, lb - 0.07, -lb - 0.012, -lb, lz0 + 0.06, lz0 + 0.085, 'trim'),
        (-lb + 0.07, lb - 0.07, -lb - 0.012, -lb, lz1 - 0.085, lz1 - 0.06, 'trim'),
        (-0.012, 0.012, -lb - 0.012, -lb, lz0 + 0.06, lz1 - 0.06, 'trim'),
        (-lb + 0.07, lb - 0.07, -lb - 0.012, -lb, (lz0 + lz1) / 2 - 0.01, (lz0 + lz1) / 2 + 0.01, 'trim'),
    ):
        o = box('cupola_win', a0, a1, d0, d1, z0, z1, mat, 'Rest')
        o.data.transform(Matrix.Translation((CUX, CUY, 0)) @ R @ Matrix.Translation((0, 0, 0)))
        # create at origin then rotate: box() put coordinates absolute; shift to cupola-centered
        parts.append(o)
# 上の軒（コーニス）
parts.append(box('cupola_cornice', CUX - cb - 0.05, CUX + cb + 0.05, CUY - cb - 0.05, CUY + cb + 0.05, lz1, lz1 + 0.07, 'trim', 'Rest', bevel=0.008))
join(parts, 'cupola')
# 銅の屋根（四角錐）
rz0 = lz1 + 0.07
bm = bmesh.new()
rb = cb + 0.1
base = [bm.verts.new((CUX + sx * rb, CUY + sy * rb, rz0)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
mid = [bm.verts.new((CUX + sx * rb * 0.55, CUY + sy * rb * 0.55, rz0 + 0.2)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
apex = bm.verts.new((CUX, CUY, rz0 + 0.5))
for i in range(4):
    j = (i + 1) % 4
    bm.faces.new([base[i], base[j], mid[j], mid[i]])
    bm.faces.new([mid[i], mid[j], apex])
bm.faces.new(base[::-1])
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
mesh_obj('cupola_roof', bm, ['copper'], 'Rest')
vz = rz0 + 0.5
sphere('vane_ball', CUX, CUY, vz + 0.06, 0.065, 'copper', 'Rest', sub=3)
cyl('vane_rod', CUX, CUY, vz + 0.55, 0.011, 1.0, 'ink', 'Rest', 12)
# 方角（N/S/E/W）の十字と文字
cz = vz + 0.4
for (dx, dy) in ((1, 0), (0, 1)):
    box('vane_cross', CUX - 0.28 * dx - 0.006 * dy, CUX + 0.28 * dx + 0.006 * dy, CUY - 0.28 * dy - 0.006 * dx, CUY + 0.28 * dy + 0.006 * dx, cz - 0.006, cz + 0.006, 'ink', 'Rest')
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
    # 文字は、カメラ（左手前）から読みやすいよう正面へ向ける
    tx.rotation_euler = (math.pi / 2, 0, 0)
    tx.data.materials.append(M['ink'])
    bpy.ops.object.convert(target='MESH')
    link(bpy.context.object, 'Rest')
# 矢と鶏
az = vz + 0.62
box('vane_arrow', CUX - 0.36, CUX + 0.3, CUY - 0.006, CUY + 0.006, az - 0.008, az + 0.008, 'ink', 'Rest')
prism('vane_head', [(CUX + 0.3, az - 0.05), (CUX + 0.42, az), (CUX + 0.3, az + 0.05)], CUY - 0.005, CUY + 0.005, 'ink', 'Rest', axis='y')
prism('vane_tail', [(CUX - 0.36, az - 0.08), (CUX - 0.24, az - 0.01), (CUX - 0.24, az + 0.01), (CUX - 0.36, az + 0.08), (CUX - 0.42, az + 0.07), (CUX - 0.33, az), (CUX - 0.42, az - 0.07)], CUY - 0.005, CUY + 0.005, 'ink', 'Rest', axis='y')
# 鶏のかたち（横向きのシルエット）。単位は m、足もとが原点
rooster = [(-0.02, 0.0), (0.04, 0.0), (0.03, 0.06), (0.09, 0.1), (0.13, 0.17), (0.14, 0.25), (0.17, 0.28), (0.2, 0.27), (0.18, 0.3),
           (0.16, 0.33), (0.13, 0.33), (0.11, 0.3), (0.1, 0.24), (0.06, 0.2), (-0.02, 0.2), (-0.1, 0.26), (-0.17, 0.33), (-0.19, 0.27),
           (-0.15, 0.2), (-0.2, 0.24), (-0.18, 0.15), (-0.12, 0.1), (-0.05, 0.07)]
rz = vz + 0.72
o = prism('vane_rooster', [(CUX + x * 1.25, rz + z * 1.25) for x, z in rooster], CUY - 0.005, CUY + 0.005, 'ink', 'Rest', axis='y')

# ================= 扉まわり =================
FZ = YF
for (x0, x1) in ((DL - 0.13, DL), (DR, DR + 0.13)):
    box('casing', x0, x1, FZ - 0.03, FZ + 0.004, 0.0, DH, 'trim', 'Front', bevel=0.005)
box('casing_head', DL - 0.15, DR + 0.15, FZ - 0.035, FZ + 0.004, DH, DH + 0.17, 'trim', 'Front', bevel=0.005)
box('casing_cap', DL - 0.18, DR + 0.18, FZ - 0.06, FZ + 0.004, DH + 0.17, DH + 0.2, 'trim', 'Front', bevel=0.005)
box('threshold', DL - 0.02, DR + 0.02, FZ - 0.03, FZ + T, -0.03, 0.0, 'steps', 'Front', bevel=0.004)
box('jamb_l', DL, DL + 0.02, FZ, FZ + T + 0.01, 0.0, DH, 'trim', 'Front')
box('jamb_r', DR - 0.02, DR, FZ, FZ + T + 0.01, 0.0, DH, 'trim', 'Front')
box('jamb_t', DL, DR, FZ, FZ + T + 0.01, DH - 0.02, DH, 'trim', 'Front')

# 扉（6 枚の鏡板の白い扉。蝶番を原点にする）
HX, HY = DL + 0.02, FZ + T / 2
dw = DW - 0.04
DT = 0.022
parts = [box('door_leaf', 0, dw, -DT, DT, 0.01, DH - 0.01, 'door', 'Door', bevel=0.004)]
cols = ((0.12, 0.43), (dw - 0.43, dw - 0.12))
rows = ((0.22, 0.8), (0.95, 1.67), (1.82, 2.02))
for (a0, a1) in cols:
    for (z0, z1) in rows:
        for s in (-1, 1):
            # 一段くぼんだ枠の中に、面取りした板が浮き出る
            y_out = s * DT
            # 面取りが厚みの半分を超えると形が裏返って黒く焼けるので、板は扉に半分埋めて厚みをとる
            parts.append(box('door_mould', a0 - 0.02, a1 + 0.02, min(y_out - s * 0.006, y_out + s * 0.004), max(y_out - s * 0.006, y_out + s * 0.004), z0 - 0.02, z1 + 0.02, 'door', 'Door', bevel=0.003))
            parts.append(box('door_panel', a0 + 0.012, a1 - 0.012, min(y_out - s * 0.006, y_out + s * 0.009), max(y_out - s * 0.006, y_out + s * 0.009), z0 + 0.012, z1 - 0.012, 'door', 'Door', bevel=0.006))
# 取っ手と鍵（黒）。外と内の両側
for s in (-1, 1):
    y = s * DT
    parts.append(box('door_plate', dw - 0.1, dw - 0.055, min(y, y + s * 0.008), max(y, y + s * 0.008), 0.9, 1.18, 'black', 'Door', bevel=0.003))
    parts.append(box('door_lever', dw - 0.2, dw - 0.07, min(y + s * 0.045, y + s * 0.06), max(y + s * 0.045, y + s * 0.06), 0.965, 0.985, 'black', 'Door', bevel=0.005))
    parts.append(cyl('door_neck', dw - 0.0775, y + s * 0.03, 0.975, 0.011, 0.05, 'black', 'Door', 12, rot=('X', math.pi / 2)))
    parts.append(cyl('door_bolt', dw - 0.0775, y + s * 0.012, 1.11, 0.022, 0.012, 'black', 'Door', 20, rot=('X', math.pi / 2)))
door = join(parts, 'Door')
door.location = (HX, HY, 0)

# ランタン（扉の左と、看板の右）
def lantern(x, zc):
    parts = []
    ly = YF - 0.25
    parts.append(box('lan_plate', x - 0.045, x + 0.045, YF - 0.02, YF, zc + 0.12, zc + 0.36, 'black', 'Front', bevel=0.006))
    parts.append(tube('lan_arm', [(x, YF - 0.015, zc + 0.3), (x, YF - 0.13, zc + 0.36), (x, ly, zc + 0.32), (x, ly, zc + 0.23)], 0.011, 'black', 'Front'))
    s = 0.085
    z0, z1 = zc - 0.15, zc + 0.12
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        parts.append(box('lan_post', x + sx * s - 0.008, x + sx * s + 0.008, ly + sy * s - 0.008, ly + sy * s + 0.008, z0, z1, 'black', 'Front'))
    parts.append(box('lan_base', x - s - 0.02, x + s + 0.02, ly - s - 0.02, ly + s + 0.02, z0 - 0.03, z0, 'black', 'Front', bevel=0.006))
    parts.append(box('lan_ring', x - s - 0.012, x + s + 0.012, ly - s - 0.012, ly + s + 0.012, z1, z1 + 0.018, 'black', 'Front'))
    parts.append(box('lan_glass', x - s + 0.004, x + s - 0.004, ly - s + 0.004, ly + s - 0.004, z0, z1, 'clear', 'Front'))
    cap = cyl('lan_cap', x, ly, z1 + 0.018 + 0.05, (s + 0.04) * math.sqrt(2), 0.1, 'black', 'Front', 4, r2=0.03, smooth=False)
    cap.data.transform(Matrix.Translation((x, ly, 0)) @ Matrix.Rotation(math.pi / 4, 4, 'Z') @ Matrix.Translation((-x, -ly, 0)))
    parts.append(cap)
    parts.append(sphere('lan_finial', x, ly, z1 + 0.14, 0.018, 'black', 'Front'))
    parts.append(cyl('lan_candle', x, ly, z0 + 0.06, 0.018, 0.12, 'trim', 'Front', 12))
    parts.append(sphere('lan_bulb', x, ly, z0 + 0.15, 0.028, 'bulb', 'Front', sub=2, scale=(1, 1, 1.4)))
    L = bpy.data.lights.new('lantern', 'POINT')
    L.energy = 6
    L.color = (1.0, 0.75, 0.45)
    L.shadow_soft_size = 0.03
    lo_ = bpy.data.objects.new('lantern_light', L)
    lo_.location = (x, ly, z0 + 0.15)
    GROUPS['Front'].objects.link(lo_)
    join(parts, 'lantern')


lantern(DL - 0.46, 1.8)
lantern(SX + 0.82, 1.8)

# 看板（角を丸く欠いた板。表の画像に枠線。文字はサイト側で描く）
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
    cyl('sign_post', SX + dx, SIGN_Y + 0.007, SZ, 0.012, 0.016, 'black', 'Sign', 10, rot=('X', math.pi / 2))

# 郵便受け（看板の下）
MZ = 1.08
box('mail_plate', SX - 0.21, SX + 0.21, YF - 0.012, YF, MZ - 0.065, MZ + 0.065, 'bronze', 'Front', bevel=0.004)
box('mail_flap', SX - 0.17, SX + 0.17, YF - 0.026, YF - 0.012, MZ - 0.012, MZ + 0.042, 'bronze', 'Front', bevel=0.004)
bpy.ops.object.text_add(location=(SX, YF - 0.027, MZ - 0.045))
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

# ================= 階段・鉢・紫陽花 =================
SW0, SW1 = DL - 0.42, DR + 0.42  # 階段の幅
S1 = YF - 0.55  # 上の段の手前の端
S2 = S1 - 0.36  # 下の段の手前の端
for (ya, yb, top, nm) in ((S1, YF, -0.025, 'step_top'), (S2, S1, -0.225, 'step_low')):
    box(nm + '_body', SW0 + 0.02, SW1 - 0.02, ya + 0.02, yb, G - 0.02, top - 0.04, 'steps', 'Front')
    nb = 3 if nm == 'step_top' else 2
    bw = (yb - ya) / nb
    for k in range(nb):
        box(nm + '_board', SW0, SW1, ya + k * bw + 0.004, ya + (k + 1) * bw - 0.004, top - 0.04, top, 'steps', 'Front', bevel=0.005)
    box(nm + '_riser', SW0 + 0.01, SW1 - 0.01, ya - 0.002, ya + 0.022, G, top - 0.04, 'steps', 'Front', bevel=0.004)


def planter(x, y):
    bm = bmesh.new()
    b, t_, hgt = 0.2, 0.27, 0.62
    lo = [bm.verts.new((x + sx * b, y + sy * b, G)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    hi = [bm.verts.new((x + sx * t_, y + sy * t_, G + hgt)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new([lo[i], lo[j], hi[j], hi[i]])
    bm.faces.new(lo[::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.bevel(bm, geom=[e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.1], offset=0.012, segments=2, affect='EDGES')
    mesh_obj('planter', bm, ['planter'], 'Front')
    box('planter_rim', x - t_ - 0.012, x + t_ + 0.012, y - t_ - 0.012, y + t_ + 0.012, G + hgt - 0.03, G + hgt, 'planter', 'Front', bevel=0.006)
    box('planter_soil', x - t_ + 0.01, x + t_ - 0.01, y - t_ + 0.01, y + t_ - 0.01, G + hgt - 0.05, G + hgt - 0.035, 'soil', 'Front')
    return G + hgt - 0.04


def leaf_mesh(bm, uvl, base, direction, up, length, width, curl=0.25, mat_index=0, segs=7):
    """付け根 base から direction へ伸びる葉（中央の筋で少し折れ、先が下へ垂れる）"""
    d = direction.normalized()
    side = d.cross(up).normalized()
    nrm = side.cross(d).normalized()
    N_ = segs
    rows = []
    for i in range(N_ + 1):
        tt = i / N_
        wdt = width * math.sin(math.pi * min(1.0, tt * 1.05)) ** 0.8 * (1 - 0.25 * tt)
        droop = -curl * length * tt * tt
        c = base + d * (length * tt) + nrm * droop
        row = []
        for s in (-1, 0, 1):
            fold = abs(s) * wdt * 0.18
            p = c + side * (s * wdt) + nrm * fold
            row.append((bm.verts.new(p), (s * 1.0, tt)))
        rows.append(row)
    for i in range(N_):
        for k in range(2):
            vs = [rows[i][k], rows[i][k + 1], rows[i + 1][k + 1], rows[i + 1][k]]
            f = bm.faces.new([v for v, _ in vs])
            f.material_index = mat_index
            f.smooth = True
            for lp, (_, uv) in zip(f.loops, vs):
                lp[uvl].uv = uv


def hydrangea(x, y, z0, scale=1.0):
    """鉢の紫陽花: 濃い緑の葉の茂みの上に、白い花房がたくさん乗る"""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    rnd = random.Random(int(x * 100 + y * 10))
    c = Vector((x, y, z0 + 0.05 * scale))
    for i in range(130):
        a = rnd.uniform(0, math.tau)
        el = rnd.uniform(-0.15, 1.2)
        dvec = Vector((math.cos(a) * math.cos(el), math.sin(a) * math.cos(el), math.sin(el) * 0.8 + 0.2))
        rr = rnd.uniform(0.05, 0.2) * scale
        base = c + Vector((math.cos(a) * rr, math.sin(a) * rr, rnd.uniform(0.0, 0.26) * scale))
        leaf_mesh(bm, uvl, base, dvec, Vector((0, 0, 1)), rnd.uniform(0.17, 0.25) * scale, rnd.uniform(0.055, 0.075) * scale, 0.4)
    leaves = mesh_obj('hyd_leaves', bm, ['hleaf'], 'Plants')
    heads = []
    n = 17
    for i in range(n):
        a = (i / n) * math.tau * 2.3 + rnd.uniform(-0.3, 0.3)
        r = (0.0 if i == 0 else rnd.uniform(0.1, 0.33)) * scale
        hz = z0 + (0.45 - (r / scale) * 0.6 + rnd.uniform(-0.05, 0.03)) * scale
        hr = rnd.uniform(0.08, 0.11) * scale
        o = sphere('hyd_head', x + math.cos(a) * r, y + math.sin(a) * r, hz, hr, 'hydrangea', 'Plants', sub=3, scale=(1, 1, 0.85))
        tex = bpy.data.textures.get('hyd_clouds') or bpy.data.textures.new('hyd_clouds', 'VORONOI')
        tex.noise_scale = 0.03
        md = o.modifiers.new('d', 'DISPLACE')
        md.texture = tex
        md.texture_coords = 'GLOBAL'
        md.strength = 0.02
        heads.append(o)
    for o in heads:
        bpy.context.view_layer.objects.active = o
        for ob in bpy.context.view_layer.objects:
            ob.select_set(ob == o)
        bpy.ops.object.modifier_apply(modifier='d')
    join([leaves] + heads, 'hydrangea')


def mound(x, y, rx, ry, rz, mat='box_leaf', n=None, leaf=0.065, seed=0, name='boxwood'):
    """小さな葉が密に集まった丸い植え込み（ツゲなど）"""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    rnd = random.Random(seed or int(x * 31 + y * 17))
    n = n or int(900 * rx * ry / 0.16)
    c = Vector((x, y, G + rz * 0.92))
    for i in range(n):
        u = rnd.uniform(-1, 1)
        a = rnd.uniform(0, math.tau)
        r0 = math.sqrt(1 - u * u)
        nrm = Vector((r0 * math.cos(a), r0 * math.sin(a), u))
        if nrm.z < -0.3:
            continue
        k = rnd.uniform(0.82, 1.0)
        base = c + Vector((nrm.x * rx * k, nrm.y * ry * k, nrm.z * rz * k))
        d = (nrm + Vector((rnd.uniform(-0.6, 0.6), rnd.uniform(-0.6, 0.6), rnd.uniform(0.0, 0.8)))).normalized()
        leaf_mesh(bm, uvl, base, d, Vector((0, 0, 1)), leaf * rnd.uniform(0.8, 1.2), leaf * 0.42, 0.15, segs=3)
    o = mesh_obj(name, bm, [mat], 'Plants')
    core = sphere(name + '_core', x, y, G + rz * 0.85, 1.0, mat, 'Plants', sub=3, scale=(rx * 0.85, ry * 0.85, rz * 0.85))
    return join([o, core], name)


PL = [(DL - 0.78, S1 - 0.25), (DR + 0.78, S1 - 0.2)]
for (px, py) in PL:
    top = planter(px, py)
    hydrangea(px, py, top, 1.0)


def hosta(x, y, scale=1.0):
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    rnd = random.Random(int(x * 77 + y * 13))
    for i in range(16):
        a = rnd.uniform(0, math.tau)
        el = rnd.uniform(0.35, 1.0)
        d = Vector((math.cos(a) * math.cos(el), math.sin(a) * math.cos(el), math.sin(el)))
        leaf_mesh(bm, uvl, Vector((x, y, G + 0.02)), d, Vector((0, 0, 1)), rnd.uniform(0.26, 0.34) * scale, rnd.uniform(0.09, 0.12) * scale, 0.5)
    return mesh_obj('hosta', bm, ['hosta'], 'Plants')


# ================= 地面 =================
def flat(name, pts, z, mat, group='Ground'):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z)) for x, y in pts]
    bm.faces.new(vs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if f.normal.z < 0:
            f.normal_flip()
    return mesh_obj(name, bm, [mat], group)


g = flat('Ground', [(-30, -30), (30, -30), (30, 30), (-30, 30)], G, 'lawn')
flat('far_ground', [(-240, -240), (240, -240), (240, 240), (-240, 240)], G - 0.012, 'lawn')


def blob_poly(cx, cy, rx, ry, n=40, wob=0.12, seed=1):
    rnd = random.Random(seed)
    ph = [rnd.uniform(0, math.tau) for _ in range(3)]
    pts = []
    for i in range(n):
        a = i / n * math.tau
        k = 1 + wob * (math.sin(2 * a + ph[0]) * 0.5 + math.sin(3 * a + ph[1]) * 0.3 + math.sin(5 * a + ph[2]) * 0.2)
        pts.append((cx + math.cos(a) * rx * k, cy + math.sin(a) * ry * k))
    return pts


# 植え込みの土（家のまわり）
flat('bed_front_left', blob_poly(-1.9, YF - 0.75, 1.25, 0.9, seed=2), G + 0.004, 'mulch')
flat('bed_left', blob_poly(XL - 0.75, YM - 0.1, 0.95, 3.0, seed=3), G + 0.004, 'mulch')
flat('bed_front_right', blob_poly(XR - 0.1, YF - 0.55, 0.95, 0.75, seed=4), G + 0.004, 'mulch')
flat('bed_right', blob_poly(XR + 0.65, YM, 0.8, 2.6, seed=5), G + 0.004, 'mulch')
# 敷石（階段の前の広場と、手前へのびる道）
flat('paving', [(SW0 - 0.75, S2 + 0.02), (SW1 + 1.7, S2 + 0.02), (SW1 + 1.7, S2 - 1.35), (SW1 + 0.6, S2 - 1.6), (SW1 + 0.3, -9.5), (SW0 + 0.4, -9.5), (SW0 + 0.1, S2 - 1.6), (SW0 - 0.75, S2 - 1.3)], G + 0.006, 'pavers')

# ================= 柵 =================
FENCE_T = 0.06


def rail_fence(p0, p1, n_posts):
    parts = []
    p0, p1 = Vector(p0), Vector(p1)
    d = (p1 - p0)
    L = d.length
    ang = math.atan2(d.y, d.x)
    for i in range(n_posts):
        p = p0 + d * (i / (n_posts - 1))
        o = cyl('fence_post', p.x, p.y, G + 0.6, 0.065, 1.2, 'fence', 'Yard', 8, smooth=True)
        o.data.transform(Matrix.Translation(p.to_3d() + Vector((0, 0, 0))) @ Matrix.Rotation(random.uniform(0, 1), 4, 'Z') @ Matrix.Translation(-p.to_3d()))
        parts.append(o)
    for z in (G + 0.5, G + 0.92):
        o = cyl('fence_rail', 0, 0, 0, 0.045, L + 0.12, 'fence', 'Yard', 7, rot=('Y', math.pi / 2))
        o.data.transform(Matrix.Translation(((p0 + p1) / 2).to_3d() + Vector((0, 0, z))) @ Matrix.Rotation(ang, 4, 'Z') @ Matrix.Scale(1.0, 4))
        parts.append(o)
    join(parts, 'split_rail')


rail_fence((-8.5, -6.4), (-3.6, -4.3), 4)
rail_fence((-3.6, -4.3), (-3.3, -1.8), 2)


def board_fence(p0, p1, h=1.75):
    parts = []
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = d.length
    ang = math.atan2(d.y, d.x)
    n = int(L / 0.145)
    M_ = Matrix.Translation(p0.to_3d()) @ Matrix.Rotation(ang, 4, 'Z')
    rnd = random.Random(9)
    for i in range(n):
        x = i * 0.145
        hh = h + rnd.uniform(-0.02, 0.02)
        o = prism('fence_board', [(x, G), (x + 0.135, G), (x + 0.135, G + hh - 0.05), (x + 0.0675, G + hh), (x, G + hh - 0.05)], 0, 0.02, 'fence', 'Yard', axis='y')
        o.data.transform(M_)
        parts.append(o)
    for z in (G + 0.35, G + h - 0.35):
        o = box('fence_rail', 0, L, 0.02, 0.07, z - 0.045, z + 0.045, 'fence', 'Yard')
        o.data.transform(M_)
        parts.append(o)
    join(parts, 'board_fence')


board_fence((4.4, -1.2), (11.0, -1.2))
board_fence((4.4, -1.2), (4.4, 5.0))

# ================= Poly Haven のモデル（木と植え込み） =================
SRC = bpy.data.collections.new('src')
scene.collection.children.link(SRC)
bpy.context.view_layer.layer_collection.children['src'].exclude = True
VARIANTS = {}
WHOLE = {'tree_small_02'}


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
        if name in WHOLE:
            cx = (min(p.x for p in pts) + max(p.x for p in pts)) / 2
            cy = (min(p.y for p in pts) + max(p.y for p in pts)) / 2
            c.instance_offset = (cx, cy, 0)
        c['h'] = max(p.z for p in pts) - min(p.z for p in pts)
        c['z0'] = min(p.z for p in pts)
        out.append(c)
    VARIANTS[name] = out
    return out


def place(name, loc, height, rot=None, group='Rest', variant=None):
    vs = load_model(name)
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


# 植え込み。Poly Haven の低木（shrub_02）と、葉を密に集めた丸い植え込み・ギボウシ・シダ
for (x, y, h_, v) in ((-2.55, YF - 1.0, 1.15, 0), (-3.3, -1.5, 1.2, 1), (-3.35, 1.5, 1.05, 3), (XR + 0.75, YF + 0.35, 1.0, 0), (XR + 0.8, 1.2, 1.1, 1)):
    place('shrub_02', (x, y), h_, group='Front', variant=v)
for (x, y, rx, ry, rz) in ((-1.55, YF - 1.25, 0.32, 0.3, 0.3), (-3.25, -0.35, 0.36, 0.34, 0.34), (-3.2, 0.5, 0.3, 0.28, 0.28),
                           (XR + 0.35, YF - 0.75, 0.33, 0.3, 0.32), (DR + 1.45, YF - 0.42, 0.26, 0.24, 0.24), (-2.05, YF - 0.35, 0.28, 0.26, 0.27)):
    mound(x, y, rx, ry, rz)
for (x, y, s_) in ((-1.15, YF - 0.6, 0.85), (-2.1, YF - 1.6, 0.75), (-3.0, -1.0, 0.8), (XR + 0.45, -1.4, 0.85), (-2.95, 1.0, 0.7), (XR + 0.3, 0.2, 0.75)):
    hosta(x, y, s_)
for (x, y, h_, v) in ((-3.0, 2.0, 0.55, 0), (XR + 0.4, -0.5, 0.5, 1), (-2.6, -2.05, 0.5, 2)):
    place('fern_02', (x, y), h_, group='Front', variant=v)

# 木: 右手前の広葉樹、建物の後ろと左の松・モミ、遠くの森
place('tree_small_02', (6.6, -4.6), 7.8, group='Rest')
place('tree_small_02', (4.0, 2.6), 6.2, group='Rest')
for (x, y, h_, kind) in ((-5.2, 0.4, 13.0, 'pine_tree_01'), (-4.2, 4.2, 11.0, 'fir_tree_01'), (-1.0, 5.5, 14.0, 'pine_tree_01'),
                         (2.8, 6.2, 12.5, 'fir_tree_01'), (-7.2, -2.5, 10.5, 'fir_tree_01'), (7.0, 3.5, 12.0, 'pine_tree_01')):
    place(kind, (x, y), h_, group='Rest')
for i in range(80):
    a = random.uniform(-math.pi * 0.08, math.pi * 1.08)
    r = random.uniform(11, 36)
    place(random.choice(['fir_tree_01', 'pine_tree_01', 'fir_tree_01', 'tree_small_02']), (math.cos(a) * r * 1.25, math.sin(a) * r + 3), random.uniform(7, 15), group='Rest')
for i in range(18):
    side = random.choice([-1, 1])
    place(random.choice(['fir_tree_01', 'pine_tree_01', 'tree_small_02']), (side * random.uniform(9, 18), random.uniform(-14, -2)), random.uniform(6, 11), group='Rest')

# ================= 空（HDRI） =================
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
    # 太陽を建物の左手前・上に
    want_az = math.atan2(-1.0, -0.7)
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
    bg.inputs['Strength'].default_value = float(os.environ.get('SKY', '1.0'))
    out = nt.nodes.new('ShaderNodeOutputWorld')
    nt.links.new(tc.outputs['Generated'], mp.inputs['Vector'])
    nt.links.new(mp.outputs['Vector'], env.inputs['Vector'])
    nt.links.new(env.outputs['Color'], bg.inputs['Color'])
    nt.links.new(bg.outputs['Background'], out.inputs['Surface'])
    scene.world = w


setup_world()
scene.render.engine = 'CYCLES'
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Medium High Contrast'
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 8
scene.cycles.transparent_max_bounces = 16

# ---- 室内の仮のあかり（扉が開いたとき中が真っ暗にならないよう。interior.py が本物に置き換える） ----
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
link(fl, 'Front')
for c in list(fl.users_collection):
    c.objects.unlink(fl)
room_c.objects.link(fl)

# ---- 確認用: 看板の文字（おおよその形。焼き込みには入れず、サイトでは SIGN_TEXT の形で描く） ----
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
