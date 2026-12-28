# 室内をフォトリアルに作る（photo.blend → atelier.blend）
# 配置は src/scripts/atelier/scene.ts と同じ（three の座標で書き、Blender へ変換して置く）。
# 質感と小物は Poly Haven（CC0）。光は外の空（HDRI）が窓と扉から入る＋デスクライト。
#   Blender -b --python interior.py
import bpy, bmesh, math, os, random, sys

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）
import numpy as np
from mathutils import Matrix, Vector

ASSETS = os.environ.get('ASSETS', os.path.expanduser('~/開発/atelier-assets/ph'))
REPO = os.environ.get('REPO', os.path.expanduser('~/開発/kaios-studio'))
random.seed(5)

bpy.ops.wm.open_mainfile(filepath=f'{WORK}/photo.blend')
scene = bpy.context.scene

# 外観用に置いた仮の室内（床と点光源）を消す
old = bpy.data.collections.get('Interior')
if old:
    for o in list(old.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.collections.remove(old)
IN = bpy.data.collections.new('Interior')
scene.collection.children.link(IN)

ROOM = dict(x0=-2.6, x1=2.7, z0=-2.0, z1=2.6, h=3.0)


# ---------------- 座標（three → Blender） ----------------
def tb(v):
    return Vector((v[0], -v[2], v[1]))


def rot3(r):
    """three の Euler（XYZ）を Blender の回転行列に"""
    a, b, c = r
    return Matrix.Rotation(a, 4, 'X') @ Matrix.Rotation(b, 4, 'Z') @ Matrix.Rotation(-c, 4, 'Y')


def put(o, parent, pos, rot):
    o.parent = parent
    o.matrix_parent_inverse = Matrix.Identity(4)
    o.matrix_basis = Matrix.Translation(tb(pos)) @ rot3(rot)
    IN.objects.link(o)
    return o


def node(name, parent=None, pos=(0, 0, 0), rot=(0, 0, 0)):
    return put(bpy.data.objects.new(name, None), parent, pos, rot)


# ---------------- 質感 ----------------
def hexc(h):
    h = f'{h:06x}' if isinstance(h, int) else h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (lin(r), lin(g), lin(b), 1.0)


def newmat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    p = nt.nodes.new('ShaderNodeBsdfPrincipled')
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(p.outputs['BSDF'], out.inputs['Surface'])
    return m, nt, p


def teximg(nt, path, cs='sRGB', vec=None, box=True):
    n = nt.nodes.new('ShaderNodeTexImage')
    n.image = bpy.data.images.load(path, check_existing=True)
    n.image.colorspace_settings.name = cs
    if box:
        n.projection = 'BOX'
        n.projection_blend = 0.2
    if vec is not None:
        nt.links.new(vec, n.inputs['Vector'])
    return n


def pbr(name, tdir, scale=1.0, tint=None, tint_amt=0.0, rough=None, rough_mul=1.0, normal=1.0, spec=0.5, stretch=(1, 1, 1)):
    """Poly Haven の質感をボックス投影で貼る。tint で scene.ts の色へ寄せる"""
    m, nt, p = newmat(name)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (scale * stretch[0], scale * stretch[1], scale * stretch[2])
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])
    v = mp.outputs['Vector']
    d = f'{ASSETS}/tex/{tdir}'
    col = teximg(nt, f'{d}/Diffuse.jpg', 'sRGB', v).outputs['Color']
    if tint is not None and tint_amt > 0:
        hsv = nt.nodes.new('ShaderNodeSeparateColor')
        hsv.mode = 'HSV'
        nt.links.new(col, hsv.inputs['Color'])
        mul = nt.nodes.new('ShaderNodeMath')
        mul.operation = 'MULTIPLY_ADD'
        mul.inputs[1].default_value = 0.5
        mul.inputs[2].default_value = 0.6
        nt.links.new(hsv.outputs['Blue'], mul.inputs[0])
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        gray = nt.nodes.new('ShaderNodeCombineColor')
        for ch in ('Red', 'Green', 'Blue'):
            nt.links.new(mul.outputs['Value'], gray.inputs[ch])
        nt.links.new(gray.outputs['Color'], mix.inputs['A'])
        mix.inputs['B'].default_value = tint
        mix2 = nt.nodes.new('ShaderNodeMix')
        mix2.data_type = 'RGBA'
        mix2.inputs['Factor'].default_value = tint_amt
        nt.links.new(col, mix2.inputs['A'])
        nt.links.new(mix.outputs['Result'], mix2.inputs['B'])
        col = mix2.outputs['Result']
    nt.links.new(col, p.inputs['Base Color'])
    if rough is not None:
        p.inputs['Roughness'].default_value = rough
    elif os.path.exists(f'{d}/Rough.jpg'):
        r = teximg(nt, f'{d}/Rough.jpg', 'Non-Color', v)
        m2 = nt.nodes.new('ShaderNodeMath')
        m2.operation = 'MULTIPLY'
        m2.use_clamp = True
        m2.inputs[1].default_value = rough_mul
        nt.links.new(r.outputs['Color'], m2.inputs[0])
        nt.links.new(m2.outputs['Value'], p.inputs['Roughness'])
    if normal > 0 and os.path.exists(f'{d}/nor_gl.jpg'):
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = normal
        nt.links.new(teximg(nt, f'{d}/nor_gl.jpg', 'Non-Color', v).outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], p.inputs['Normal'])
    p.inputs['Specular IOR Level'].default_value = spec
    return m


def flat(name, color, rough=0.5, metal=0.0, spec=0.5, coat=0.0, noise=0.0):
    m, nt, p = newmat(name)
    p.inputs['Base Color'].default_value = hexc(color) if not isinstance(color, tuple) else color
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    p.inputs['Specular IOR Level'].default_value = spec
    p.inputs['Coat Weight'].default_value = coat
    if noise:
        # 塗りのごく小さなムラ
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = 40
        r = nt.nodes.new('ShaderNodeMapRange')
        r.inputs['To Min'].default_value = rough - noise
        r.inputs['To Max'].default_value = rough + noise
        nt.links.new(n.outputs['Fac'], r.inputs['Value'])
        nt.links.new(r.outputs['Result'], p.inputs['Roughness'])
    return m


def image_mat(name, path, rough=0.7):
    m, nt, p = newmat(name)
    t = teximg(nt, path, box=False)
    nt.links.new(t.outputs['Color'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = 0.3
    return m


P = dict(white=0xfbfaf7, wall=0xf8f7f4, sageWall=0xd3d9cb, wood=0xe6cfab, floor=0xe3d0b4, sage=0x93a389, sageDeep=0x6f8466,
         terracotta=0xc2714f, rug=0xf0ebe2, tapeSage=0xbcc7b2, tapeTerra=0xe0b19b)

M = {
    'wall': pbr('in_wall', 'white_plaster_rough_01', 0.8, hexc(P['wall']), 0.92, normal=0.25, rough_mul=1.0, spec=0.35),
    'sageWall': pbr('in_sagewall', 'white_plaster_rough_01', 0.8, hexc(P['sageWall']), 0.95, normal=0.25, spec=0.35),
    'floor': pbr('in_floor', 'laminate_floor_02', 0.45, hexc(P['floor']), 0.3, normal=0.5, rough_mul=0.9),
    'wood': pbr('in_wood', 'ash_veneer', 1.2, hexc(P['wood']), 0.35, normal=0.4, rough_mul=0.9, spec=0.45),
    'white': flat('in_white', P['white'], 0.42, spec=0.45, noise=0.06),
    'paper': flat('in_paper', 0xfbfbf8, 0.85, spec=0.25),
    'rug': pbr('in_rug', 'rough_linen', 2.2, hexc(P['rug']), 0.9, normal=1.2, rough=0.95, spec=0.2),
    'terracotta': flat('in_terracotta', P['terracotta'], 0.6, spec=0.35, noise=0.1),
    'terra_paint': flat('in_terra_paint', P['terracotta'], 0.35, spec=0.5),
    'sage': flat('in_sage', P['sage'], 0.45, noise=0.08),
    'sageDeep': flat('in_sagedeep', P['sageDeep'], 0.5),
    'dark': flat('in_dark', 0x1c1c1c, 0.3, coat=0.4),
    'metal': flat('in_metal', 0xc8c6c0, 0.28, metal=1.0),
    'tapeSage': flat('in_tape_sage', P['tapeSage'], 0.7, spec=0.3),
    'tapeTerra': flat('in_tape_terra', P['tapeTerra'], 0.7, spec=0.3),
    'soil': flat('in_soil', 0x2a2118, 0.95),
}
# ガラス（瓶・窓）
m, nt, p = newmat('in_glass')
p.inputs['Transmission Weight'].default_value = 1.0
p.inputs['Roughness'].default_value = 0.03
p.inputs['IOR'].default_value = 1.47
p.inputs['Base Color'].default_value = (0.95, 0.98, 0.97, 1)
M['glass'] = m
m, nt, p = newmat('in_inkglass')
p.inputs['Base Color'].default_value = (0.02, 0.02, 0.025, 1)
p.inputs['Roughness'].default_value = 0.05
p.inputs['Coat Weight'].default_value = 1.0
M['ink'] = m

# ---------------- アンティーク（STYLE=antique） ----------------
# 北欧風の白と明るい木から、古い画家のアトリエへ: 生成りの漆喰、くすんだ緑の壁、濃い古材の床、
# 黒ずんだクルミ色の木部、象牙色の建具、えんじのラグ、真鍮。腰板を回し、灯りを暖かくする。
STYLE = os.environ.get('STYLE', 'antique')
ANTIQUE = STYLE == 'antique'
if ANTIQUE:
    P.update(wall=0xf5ecd9, sageWall=0x76806a, wood=0x6a4a33, floor=0x5c4029, white=0xece7da, rug=0x6e2a24,
             terracotta=0xb0763a, sage=0x7c8461, sageDeep=0x4f5a44)
    M['wall'] = pbr('in_wall', 'painted_plaster_wall', 0.9, hexc(P['wall']), 0.86, normal=0.9, rough_mul=1.0, spec=0.3)
    M['sageWall'] = pbr('in_sagewall', 'painted_plaster_wall', 0.9, hexc(P['sageWall']), 0.85, normal=0.9, spec=0.3)
    M['floor'] = pbr('in_floor', 'oak_wood_planks', 0.5, hexc(P['floor']), 0.55, normal=0.8, rough_mul=1.0, spec=0.4)
    M['wood'] = pbr('in_wood', 'oak_veneer_01', 1.2, hexc(P['wood']), 0.75, normal=0.4, rough_mul=0.9, spec=0.45)
    M['white'] = flat('in_white', P['white'], 0.5, spec=0.4, noise=0.08)
    M['rug'] = pbr('in_rug', 'rough_linen', 2.2, hexc(P['rug']), 0.95, normal=1.2, rough=0.95, spec=0.2)
    M['terracotta'] = flat('in_terracotta', P['terracotta'], 0.6, spec=0.35, noise=0.1)
    M['sage'] = flat('in_sage', P['sage'], 0.45, noise=0.08)
    M['sageDeep'] = flat('in_sagedeep', P['sageDeep'], 0.5)
    M['metal'] = flat('in_metal', 0xb38f55, 0.34, metal=1.0)  # 真鍮
    def _brass(m):
        nt = m.node_tree
        L = nt.links
        p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
        tc = nt.nodes.new('ShaderNodeTexCoord')
        a = nt.nodes.new('ShaderNodeTexNoise')
        a.inputs['Scale'].default_value = 38.0
        a.inputs['Detail'].default_value = 7.0
        L.new(tc.outputs['Object'], a.inputs['Vector'])
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        f = nt.nodes.new('ShaderNodeMapRange')
        f.inputs['From Min'].default_value = 0.45
        f.inputs['From Max'].default_value = 0.75
        f.inputs['To Max'].default_value = 0.6
        L.new(a.outputs['Fac'], f.inputs['Value'])
        L.new(f.outputs['Result'], mx.inputs['Factor'])
        mx.inputs['A'].default_value = hexc(0xb8945a)
        mx.inputs['B'].default_value = hexc(0x7a5c34)
        L.new(mx.outputs['Result'], p.inputs['Base Color'])
        mp = nt.nodes.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (1800.0, 60.0, 900.0)
        L.new(tc.outputs['Object'], mp.inputs['Vector'])
        sc = nt.nodes.new('ShaderNodeTexNoise')
        sc.inputs['Scale'].default_value = 1.0
        L.new(mp.outputs[0], sc.inputs['Vector'])
        r = nt.nodes.new('ShaderNodeMath')
        r.operation = 'MULTIPLY_ADD'
        r.inputs[1].default_value = 0.22
        r.inputs[2].default_value = 0.20
        L.new(sc.outputs['Fac'], r.inputs[0])
        r2 = nt.nodes.new('ShaderNodeMath')
        r2.operation = 'MULTIPLY_ADD'
        r2.inputs[1].default_value = 0.25
        L.new(f.outputs['Result'], r2.inputs[0])
        L.new(r.outputs['Value'], r2.inputs[2])
        L.new(r2.outputs['Value'], p.inputs['Roughness'])
    _brass(M['metal'])
    M['rug_navy'] = flat('in_rug_navy', 0x2b3248, 0.95, spec=0.2)


# ---------------- 形 ----------------
def finish(o, mat, bevel=0.0, smooth=False):
    o.data.materials.append(mat)
    if bevel:
        b = o.modifiers.new('bevel', 'BEVEL')
        b.width = bevel
        b.segments = 3
        b.limit_method = 'ANGLE'
        b.harden_normals = True
        for poly in o.data.polygons:
            poly.use_smooth = True
    elif smooth:
        for poly in o.data.polygons:
            poly.use_smooth = True
        o.modifiers.new('smooth', 'WEIGHTED_NORMAL')
    return o


def from_bm(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return bpy.data.objects.new(name, me)


def box(w, h, d, mat, parent=None, pos=(0, 0, 0), rot=(0, 0, 0), bevel=0.003, name='box'):
    """three の BoxGeometry(w, h, d)（中心が原点）"""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
    o = from_bm(name, bm)
    finish(o, mat, bevel=min(bevel, w / 3, h / 3, d / 3) if bevel else 0)
    return put(o, parent, pos, rot)


def cyl(rt, rb, h, mat, parent=None, pos=(0, 0, 0), rot=(0, 0, 0), seg=32, open_=False, name='cyl'):
    """three の CylinderGeometry（Y 軸向き、中心が原点）"""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=not open_, cap_tris=False, segments=seg, radius1=rb, radius2=max(rt, 1e-5), depth=h)
    o = from_bm(name, bm)
    if open_:
        s = o.modifiers.new('solid', 'SOLIDIFY')
        s.thickness = 0.003
    finish(o, mat, smooth=True)
    return put(o, parent, pos, rot)


def plane(w, h, mat, parent=None, pos=(0, 0, 0), rot=(0, 0, 0), name='plane'):
    """three の PlaneGeometry(w, h)（+Z 向き）。UV つき"""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')
    vs = [bm.verts.new((x, 0, y)) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
    f = bm.faces.new(vs)
    for loop, (u, v) in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop[uv].uv = (u, v)
    # three の +Z（手前）= Blender の -Y。法線を -Y に向ける
    f.normal_update()
    if f.normal.y > 0:
        bmesh.ops.reverse_faces(bm, faces=[f])
    o = from_bm(name, bm)
    o.data.materials.append(mat)
    return put(o, parent, pos, rot)


def cut(target, x0, x1, y0, y1, z0, z1):
    """Blender 座標の箱でくり抜く"""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(x1 - x0, y1 - y0, z1 - z0), verts=bm.verts)
    c = from_bm('cutter', bm)
    c.location = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    scene.collection.objects.link(c)
    mod = target.modifiers.new('cut', 'BOOLEAN')
    mod.operation = 'DIFFERENCE'
    mod.object = c
    mod.solver = 'EXACT'
    bpy.context.view_layer.objects.active = target
    for o in bpy.context.view_layer.objects:
        o.select_set(o == target)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(c, do_unlink=True)


# ---------------- 部屋 ----------------
x0, x1, z0, z1, H = ROOM['x0'], ROOM['x1'], ROOM['z0'], ROOM['z1'], ROOM['h']
RW, RD = x1 - x0, z1 - z0
RCX, RCZ = (x0 + x1) / 2, (z0 + z1) / 2
E = 0.004  # 外観の壁の内側に、少しだけ浮かせて貼る

box(RW, 0.02, RD, M['floor'], pos=(RCX, -0.01 - (0.006 if ANTIQUE else 0), RCZ), bevel=0, name='floor_sub' if ANTIQUE else 'floor')
box(RW, 0.02, RD, M['white'], pos=(RCX, H + 0.01, RCZ), bevel=0, name='ceiling')
box(RW, H, 0.01, M['wall'], pos=(RCX, H / 2, z0 + E), bevel=0, name='wall_back_in')
box(0.01, H, RD, M['wall'], pos=(x1 - E, H / 2, RCZ), bevel=0, name='wall_right_in')
left = box(0.01, H, RD, M['sageWall'], pos=(x0 + E, H / 2, RCZ), bevel=0, name='wall_left_in')

# 窓（左の壁）。scene.ts の窓と同じ位置に、外の壁ごと穴をあける
# 外観（cottage.py）の窓と同じ: 上に欄間、下に縦長の窓 3 枚
WZ, WY, WWd, WHt = -0.6, 1.62, 1.2, 1.55
TRANS = 0.36  # 欄間の高さ
wy0, wy1 = -(WZ + WWd / 2), -(WZ - WWd / 2)
cut(left, x0 - 0.5, x0 + 0.5, wy0, wy1, WY - WHt / 2, WY + WHt / 2)
cut(bpy.data.objects['wall_left'], x0 - 0.5, x0 + 0.5, wy0, wy1, WY - WHt / 2, WY + WHt / 2)
win = node('window', pos=(x0, WY, WZ))
T = 0.15  # 壁の厚み（外まで）
for (dx, dy, dz, w, h, d) in (
    (-T / 2, WHt / 2 + 0.03, 0, T + 0.04, 0.06, WWd + 0.12),  # 上の枠
    (-T / 2, -WHt / 2 - 0.03, 0, T + 0.04, 0.06, WWd + 0.12),  # 下の枠
    (-T / 2, 0, WWd / 2 + 0.03, T + 0.04, WHt, 0.06),
    (-T / 2, 0, -WWd / 2 - 0.03, T + 0.04, WHt, 0.06),
):
    box(w, h, d, M['white'], win, (dx, dy, dz), bevel=0.004)
box(0.2, 0.03, WWd + 0.2, M['white'], win, (0.07, -WHt / 2 - 0.045, 0), bevel=0.004, name='sill')  # 窓台
# 外壁のくり抜きの面（暗い下地）と下枠の上の面が同じ高さで重なり、黒い帯に見えるので、薄い板で覆う
box(T + 0.02, 0.006, WWd - 0.002, M['white'], win, (-T / 2, -WHt / 2 + 0.003, 0), bevel=0.001, name='sill_liner')
gx = -T * 0.55
mid_y = WHt / 2 - TRANS - 0.025  # 欄間と下の窓の間の横木
low_h = WHt - TRANS - 0.05
box(0.05, 0.05, WWd, M['white'], win, (gx, mid_y, 0), bevel=0.003)
for dz in (-WWd / 6, WWd / 6):
    box(0.05, low_h, 0.035, M['white'], win, (gx, -WHt / 2 + low_h / 2, dz), bevel=0.003)
# 細い桟: 欄間は 6 枚、下の 3 枚の窓はそれぞれ 2×3 枚
for k in range(1, 6):
    box(0.03, TRANS, 0.02, M['white'], win, (gx, WHt / 2 - TRANS / 2, -WWd / 2 + WWd * k / 6), bevel=0.002)
for i in range(3):
    zc_ = -WWd / 2 + WWd * (i + 0.5) / 3
    box(0.03, low_h, 0.02, M['white'], win, (gx, -WHt / 2 + low_h / 2, zc_), bevel=0.002)
    for j in (1, 2):
        box(0.03, 0.02, WWd / 3, M['white'], win, (gx, -WHt / 2 + low_h * j / 3, zc_), bevel=0.002)
for (dy, h) in ((-WHt / 2 + 0.03, 0.06), (WHt / 2 - 0.03, 0.06)):
    box(0.05, h, WWd, M['white'], win, (gx, dy, 0), bevel=0.003)
for dz in (-WWd / 2 + 0.03, WWd / 2 - 0.03):
    box(0.05, WHt, 0.06, M['white'], win, (gx, 0, dz), bevel=0.003)
g = box(0.006, WHt, WWd, M['glass'], win, (gx, 0, 0), bevel=0, name='window_glass')
g.visible_shadow = False  # 日差しはそのまま通す

# 外を向く面は、室内用の強い日差しで白く飛んで焼けるので、色を落とした塗りにする（外観から見える窓枠の外側）
M['white_win'] = M['white'].copy()
_nt = M['white_win'].node_tree
_p = next(n for n in _nt.nodes if n.type == 'BSDF_PRINCIPLED')
_g = _nt.nodes.new('ShaderNodeNewGeometry')
_s = _nt.nodes.new('ShaderNodeSeparateXYZ')
_nt.links.new(_g.outputs['True Normal'], _s.inputs[0])
_l = _nt.nodes.new('ShaderNodeMapRange')
_l.inputs['From Min'].default_value, _l.inputs['From Max'].default_value = -0.9, -0.3
_l.inputs['To Min'].default_value, _l.inputs['To Max'].default_value = 1.0, 0.0
_nt.links.new(_s.outputs['X'], _l.inputs['Value'])
_x = _nt.nodes.new('ShaderNodeMix')
_x.data_type = 'RGBA'
_nt.links.new(_l.outputs['Result'], _x.inputs['Factor'])
_x.inputs['A'].default_value = hexc(P['white'])
_x.inputs['B'].default_value = tuple(c * 0.12 for c in hexc(P['white'])[:3]) + (1,)
_nt.links.new(_x.outputs['Result'], _p.inputs['Base Color'])
for _o in win.children_recursive:
    if _o.type == 'MESH' and _o.name.split('.')[0] != 'window_glass':
        _o.data.materials[0] = M['white_win']

# 幅木
box(RW, 0.08, 0.015, M['white'], pos=(RCX, 0.04, z0 + 0.012), name='skirting')
box(0.015, 0.08, RD, M['white'], pos=(x0 + 0.012, 0.04, RCZ), name='skirting')
box(0.015, 0.08, RD, M['white'], pos=(x1 - 0.012, 0.04, RCZ), name='skirting')

# 腰板（アンティーク）: 窓台の下までの高さに、濃いオークの板と縦の框、上に笠木
WAIN_H, WAIN_T = 0.72, 0.022


def raised_panel(name, h, w, center, shift, y, along_x, inward):
    """框にはめる鏡板: 中央が少し盛り上がり、まわりが斜めに落ちる 1 枚板。ローカルの X が縦（木目の向き）"""
    bm = bmesh.new()

    def ring(m_, d):
        return [bm.verts.new((sx * (h / 2 - m_), sy * (w / 2 - m_), d)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    loops = [ring(0, 0.006), ring(0.012, 0.006), ring(0.05, 0.015), ring(0.0525, 0.019)]
    for A_, B_ in zip(loops, loops[1:]):
        for k in range(4):
            bm.faces.new((A_[k], A_[(k + 1) % 4], B_[(k + 1) % 4], B_[k]))
    bm.faces.new(loops[-1])
    bm.normal_update()
    o = from_bm(name, bm)
    o.data.materials.append(M['wain_panel'])
    # ローカル X → 上、ローカル Z → 部屋の内側
    X = Vector((0, 0, 1))
    Z = Vector((0, -inward, 0)) if along_x else Vector((inward, 0, 0))
    Y = Z.cross(X)
    c = Vector((center[0] + shift, -center[1], y)) if along_x else Vector((center[0], -(center[1] + shift), y))
    o.matrix_basis = Matrix.Translation(c) @ Matrix((X, Y, Z)).transposed().to_4x4()
    IN.objects.link(o)
    return o


def wainscot(name, length, center, along_x, inward):
    """壁に沿う腰板。along_x なら x 方向に長い（奥・手前の壁）、でなければ z 方向（左右の壁）。inward は部屋の内側への向き(±1)。
    框（縦・横）の間に、間ごとに 1 枚ずつ縦目の鏡板をはめる。隠れる面は作らない"""
    cx, cz = center
    ax = 'x' if along_x else 'y'

    def b(ln, h, t, y, off, nm, bevel, shift=0.0, vertical=False, mat=None):
        c = (cx + shift, -(cz + inward * off), y) if along_x else (cx + inward * off, -(cz + shift), y)
        if vertical:  # 長さが z。timber の z 向きは (長さ, 幅, 高さ) → 幅は y、高さは x
            w, d = (t, ln) if along_x else (ln, t)
            return timber(nm, h, w, d, None, c, 'z', bevel, 2, mat=mat or M['wainscot'])
        return timber(nm, ln, t, h, None, c, ax, bevel, 2, mat=mat or M['wainscot'])
    n = max(1, round(length / 0.55))
    ST_W = 0.066
    pitch = (length - ST_W) / n
    b(length, 0.045, 0.045, WAIN_H + 0.0225, 0.0225, name + '_cap', 0.009)  # 笠木
    b(length, 0.13, 0.03, 0.065, 0.015, name + '_base', 0.004)  # 幅木
    b(length, 0.07, 0.03, WAIN_H - 0.035, 0.015, name + '_rail', 0.003)  # 上の横框
    for i in range(n + 1):
        b(ST_W, WAIN_H - 0.13 - 0.07, 0.028, (0.13 + WAIN_H - 0.07) / 2, 0.014, name + '_stile', 0.003,
          shift=-length / 2 + ST_W / 2 + pitch * i, vertical=True)
    for i in range(n):  # 鏡板（框より奥まり、まわりに細い見切り）
        s_ = -length / 2 + ST_W + pitch * i + (pitch - ST_W) / 2
        raised_panel(name + '_panel', WAIN_H - 0.2 + 0.004, pitch - ST_W + 0.004, (cx, cz), s_, (0.13 + WAIN_H - 0.07) / 2, along_x, inward)


# ---------------- テーブル ----------------
# 厚いオークの無垢板（3 枚をはぎ合わせた天板、厚さ 6.5cm）に、太い角脚（9cm 角）と幕板、低い位置の H 形の貫。
# 木目はどの部材も長さの方向に流れ、切り口（天板の両端・脚の下）には年輪が出る。
# 部材はすべて「長さの方向がローカルの X」になるように作り、質感はその向きを前提に木目を貼る。
OAK = f'{ASSETS}/tex/oak_veneer_01'


def oak_mat(name, tint=1.0, warm=0.0, tex_dir=None, size=(0.6, 1.1), axis='x', tone=None, ring=900.0, end=(0xc2a283, 0xa0805f)):
    """木の質感。tex_dir で木の種類、size で目の細かさ（m）、axis で長さの向き、tone で染め色、ring で年輪の細かさを変える"""
    OAK = f'{ASSETS}/tex/{tex_dir or "oak_veneer_01"}'
    m, nt, p = newmat(name)
    L = nt.links

    def N(kind, **kw):
        n = nt.nodes.new(kind)
        for k, v in kw.items():
            if k.startswith('i_'):
                key = k[2:].replace('__', ' ')
                n.inputs[int(key) if key.isdigit() else key].default_value = v
            else:
                setattr(n, k, v)
        return n

    tc = N('ShaderNodeTexCoord')
    P = N('ShaderNodeSeparateXYZ')
    Nn = N('ShaderNodeSeparateXYZ')
    if axis == 'x':
        L.new(tc.outputs['Object'], P.inputs[0])
        L.new(tc.outputs['Normal'], Nn.inputs[0])
    else:  # 長さの向きが x になるように、座標と法線の成分を入れ替える
        for key, dst in (('Object', P), ('Normal', Nn)):
            a_ = N('ShaderNodeSeparateXYZ')
            c_ = N('ShaderNodeCombineXYZ')
            L.new(tc.outputs[key], a_.inputs[0])
            for k, src_ in enumerate({'y': 'YZX', 'z': 'ZXY'}[axis]):
                L.new(a_.outputs[src_], c_.inputs[k])
            L.new(c_.outputs[0], dst.inputs[0])
    ay = N('ShaderNodeMath', operation='ABSOLUTE')
    L.new(Nn.outputs['Y'], ay.inputs[0])
    az = N('ShaderNodeMath', operation='ABSOLUTE')
    L.new(Nn.outputs['Z'], az.inputs[0])
    ax = N('ShaderNodeMath', operation='ABSOLUTE')
    L.new(Nn.outputs['X'], ax.inputs[0])
    # 側面の横方向: 法線が Y 寄りなら Z、Z 寄りなら Y
    side = N('ShaderNodeMath', operation='GREATER_THAN')
    L.new(ay.outputs['Value'], side.inputs[0])
    L.new(az.outputs['Value'], side.inputs[1])
    u = N('ShaderNodeMix', data_type='FLOAT')
    L.new(side.outputs['Value'], u.inputs['Factor'])
    L.new(P.outputs['Y'], u.inputs[2])
    L.new(P.outputs['Z'], u.inputs[3])
    # 部材ごとに木目の場所をずらす
    oi = N('ShaderNodeObjectInfo')
    off = N('ShaderNodeMath', operation='MULTIPLY', i_1=7.3)
    L.new(oi.outputs['Random'], off.inputs[0])
    uu = N('ShaderNodeMath', operation='ADD')
    L.new(u.outputs[0], uu.inputs[0])
    L.new(off.outputs['Value'], uu.inputs[1])
    vv = N('ShaderNodeMath', operation='ADD')
    L.new(P.outputs['X'], vv.inputs[0])
    off2 = N('ShaderNodeMath', operation='MULTIPLY', i_1=3.1)
    L.new(oi.outputs['Random'], off2.inputs[0])
    L.new(off2.outputs['Value'], vv.inputs[1])
    vec = N('ShaderNodeCombineXYZ')
    s1 = N('ShaderNodeMath', operation='DIVIDE', i_1=size[0])
    L.new(uu.outputs['Value'], s1.inputs[0])
    s2 = N('ShaderNodeMath', operation='DIVIDE', i_1=size[1])
    L.new(vv.outputs['Value'], s2.inputs[0])
    # トネリコの画像は木目が横向きなので、縦横を入れ替える
    turned = tex_dir == 'ash_veneer'
    L.new(s1.outputs['Value'], vec.inputs[1 if turned else 0])
    L.new(s2.outputs['Value'], vec.inputs[0 if turned else 1])

    def tex(fn, cs):
        t = N('ShaderNodeTexImage', interpolation='Cubic')
        t.image = bpy.data.images.load(f'{OAK}/{fn}', check_existing=True)
        t.image.colorspace_settings.name = cs
        L.new(vec.outputs[0], t.inputs['Vector'])
        return t

    col = tex('Diffuse.jpg', 'sRGB').outputs['Color']
    # 部材ごとの色のちがい（はぎ合わせの板が少しずつ違って見える）
    hue = N('ShaderNodeHueSaturation', i_Hue=0.508, i_Saturation=1.0, i_Value=1.0)
    hv = N('ShaderNodeMath', operation='MULTIPLY_ADD', i_1=0.1, i_2=1.0 * tint)
    L.new(oi.outputs['Random'], hv.inputs[0])
    L.new(hv.outputs['Value'], hue.inputs['Value'])
    hs = N('ShaderNodeMath', operation='MULTIPLY_ADD', i_1=0.1, i_2=0.76 + warm)
    L.new(oi.outputs['Random'], hs.inputs[0])
    L.new(hs.outputs['Value'], hue.inputs['Saturation'])
    L.new(col, hue.inputs['Color'])
    side_col = hue.outputs['Color']
    if tone is not None:  # 染め色（木目の濃淡は残す）
        tn = N('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY', i_Factor=1.0)
        L.new(side_col, tn.inputs['A'])
        tn.inputs['B'].default_value = hexc(tone)
        side_col = tn.outputs['Result']
    # 切り口（法線が X 向き）: 年輪
    ry = N('ShaderNodeMath', operation='ADD')
    L.new(P.outputs['Y'], ry.inputs[0])
    off3 = N('ShaderNodeMath', operation='MULTIPLY_ADD', i_1=0.08, i_2=0.06)
    L.new(oi.outputs['Random'], off3.inputs[0])
    turn = N('ShaderNodeMath', operation='MULTIPLY', i_1=17.0)
    L.new(oi.outputs['Random'], turn.inputs[0])
    tsn = N('ShaderNodeMath', operation='SINE')
    L.new(turn.outputs['Value'], tsn.inputs[0])
    tcs = N('ShaderNodeMath', operation='COSINE')
    L.new(turn.outputs['Value'], tcs.inputs[0])
    offy = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(off3.outputs['Value'], offy.inputs[0])
    L.new(tsn.outputs['Value'], offy.inputs[1])
    L.new(offy.outputs['Value'], ry.inputs[1])
    offz = N('ShaderNodeMath', operation='MULTIPLY', i_1=0.1)
    L.new(tcs.outputs['Value'], offz.inputs[0])
    rz = N('ShaderNodeMath', operation='ADD')
    L.new(P.outputs['Z'], rz.inputs[0])
    L.new(offz.outputs['Value'], rz.inputs[1])
    rv = N('ShaderNodeCombineXYZ')
    L.new(ry.outputs['Value'], rv.inputs[0])
    L.new(rz.outputs['Value'], rv.inputs[1])
    rl = N('ShaderNodeVectorMath', operation='LENGTH')
    L.new(rv.outputs[0], rl.inputs[0])
    wob = N('ShaderNodeTexNoise', i_Scale=40.0, i_Detail=4.0)
    L.new(tc.outputs['Object'], wob.inputs['Vector'])
    rr = N('ShaderNodeMath', operation='MULTIPLY_ADD', i_1=0.004)
    L.new(wob.outputs['Fac'], rr.inputs[0])
    L.new(rl.outputs['Value'], rr.inputs[2])
    ring = N('ShaderNodeMath', operation='MULTIPLY', i_1=ring)
    L.new(rr.outputs['Value'], ring.inputs[0])
    sn = N('ShaderNodeMath', operation='SINE')
    L.new(ring.outputs['Value'], sn.inputs[0])
    rmap = N('ShaderNodeMapRange', i_From__Min=0.5, i_From__Max=1.0, i_To__Min=0.0, i_To__Max=0.55)
    L.new(sn.outputs['Value'], rmap.inputs['Value'])
    pores = N('ShaderNodeTexNoise', i_Scale=900.0, i_Detail=2.0)
    L.new(tc.outputs['Object'], pores.inputs['Vector'])
    endc = N('ShaderNodeMix', data_type='RGBA')
    L.new(rmap.outputs['Result'], endc.inputs['Factor'])
    endc.inputs['A'].default_value = hexc(end[0])
    endc.inputs['B'].default_value = hexc(end[1])
    endc2 = N('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY')
    L.new(pores.outputs['Fac'], endc2.inputs['Factor'])
    L.new(endc.outputs['Result'], endc2.inputs['A'])
    endc2.inputs['B'].default_value = (0.75, 0.7, 0.65, 1)
    isend = N('ShaderNodeMapRange', i_From__Min=0.7, i_From__Max=0.9, i_To__Min=0.0, i_To__Max=1.0)
    L.new(ax.outputs['Value'], isend.inputs['Value'])
    fin = N('ShaderNodeMix', data_type='RGBA')
    L.new(isend.outputs['Result'], fin.inputs['Factor'])
    L.new(side_col, fin.inputs['A'])
    L.new(endc2.outputs['Result'], fin.inputs['B'])
    L.new(fin.outputs['Result'], p.inputs['Base Color'])
    # 油で仕上げた落ち着いたつや
    rt = tex('Rough.jpg', 'Non-Color')
    rm = N('ShaderNodeMapRange', i_To__Min=0.32, i_To__Max=0.62)
    L.new(rt.outputs['Color'], rm.inputs['Value'])
    L.new(rm.outputs['Result'], p.inputs['Roughness'])
    p.inputs['Specular IOR Level'].default_value = 0.45
    p.inputs['Coat Weight'].default_value = 0.12
    p.inputs['Coat Roughness'].default_value = 0.25
    nm = N('ShaderNodeNormalMap', i_Strength=0.6)
    L.new(tex('nor_gl.jpg', 'Non-Color').outputs['Color'], nm.inputs['Color'])
    bump = N('ShaderNodeBump', i_Strength=0.25, i_Distance=0.0008)
    L.new(rmap.outputs['Result'], bump.inputs['Height'])
    L.new(nm.outputs['Normal'], bump.inputs['Normal'])
    nmix = N('ShaderNodeMix', data_type='VECTOR')
    L.new(isend.outputs['Result'], nmix.inputs['Factor'])
    L.new(nm.outputs['Normal'], nmix.inputs[4])
    L.new(bump.outputs['Normal'], nmix.inputs[5])
    L.new(nmix.outputs[1], p.inputs['Normal'])
    return m


_OT, _OW = (0.66, 0.10) if ANTIQUE else (1.0, 0.0)  # アンティークは年を経た濃いオーク
M['oak'] = oak_mat('in_oak', tint=_OT, warm=_OW)
M['oak_top'] = oak_mat('in_oak_top', tint=_OT, warm=_OW)  # 天板（上の面に絵の具の汚れを足す）


def timber(name, length, w, h, parent, center, axis, bevel, segs=3, mat=None):
    """長さ方向をローカル X にした角材。axis: 長さの向き（Blender の座標で 'x'・'y'・'z'）。center は親の中の位置（Blender）"""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(length, w, h), verts=bm.verts)
    o = from_bm(name, bm)
    o.data.materials.append(mat or M['oak'])
    b = o.modifiers.new('bevel', 'BEVEL')
    b.width = bevel
    b.segments = segs
    b.limit_method = 'ANGLE'
    b.harden_normals = True
    for poly in o.data.polygons:
        poly.use_smooth = True
    R = {'x': Matrix.Identity(4), 'y': Matrix.Rotation(math.pi / 2, 4, 'Z'), 'z': Matrix.Rotation(-math.pi / 2, 4, 'Y')}[axis]
    o.parent = parent
    o.matrix_parent_inverse = Matrix.Identity(4)
    o.matrix_basis = Matrix.Translation(Vector(center)) @ R
    IN.objects.link(o)
    return o


if ANTIQUE:
    # 腰板はクルミ（框は目が細かく、鏡板は大きな板目）、机はオーク、郵便受けは杉で、木の種類と目の大きさを変える
    M['wainscot'] = oak_mat('in_wainscot', tint=1.02, warm=-0.12, tex_dir='ash_veneer', size=(0.30, 0.95), tone=0xd9c39c, ring=620.0, end=(0xa88a60, 0x86693f))
    M['wain_panel'] = oak_mat('in_wain_panel', tint=1.04, warm=-0.12, tex_dir='ash_veneer', size=(0.95, 2.1), tone=0xd3bb92, ring=500.0, end=(0xa88a60, 0x86693f))
    wainscot('wain_back', RW - 0.02, (RCX, z0 + E + 0.005), True, 1)
    wainscot('wain_left', RD - 0.06, (x0 + E + 0.005, RCZ), False, 1)
    wainscot('wain_right', RD - 0.06, (x1 - E - 0.005, RCZ), False, -1)
    _dx0, _dx1 = 0.05 - 0.5, 0.05 + 0.5  # 扉の穴（下の DOOR_X0/X1 と同じ）
    wainscot('wain_front_l', _dx0 - x0 - 0.04, ((x0 + _dx0) / 2 + 0.01, z1 - E - 0.005), True, -1)
    wainscot('wain_front_r', x1 - _dx1 - 0.04, ((_dx1 + x1) / 2 - 0.01, z1 - E - 0.005), True, -1)


TW, TD, TT = 1.8, 0.84, 0.034  # 天板の幅・奥行き・厚さ
TOP = 0.76  # 天板の上面（机の上の物はこの高さに置いてある）
LEG = 0.058  # 脚の太さ（上端。床へ向けて細くなる）
desk = node('table', pos=(0, 0, -1.55))
# 天板: 3 枚の板をはぎ合わせる（板の間にごく細い継ぎ目）
nb = 3
bw = TD / nb
for i in range(nb):
    y0 = -TD / 2 + i * bw
    timber(f'table_top{i}', TW, bw - 0.0006, TT, desk, (0, y0 + bw / 2, TOP - TT / 2), 'x', 0.006, 4, mat=M['oak_top'])
# 脚: 幕板の下から床へ向けて細くなる、面取りした角脚
ix, iy = TW / 2 - 0.085, TD / 2 - 0.070
leg_h = TOP - TT
for sx in (-1, 1):
    for sy in (-1, 1):
        lg_ = timber('table_leg', leg_h, LEG, LEG, desk, (sx * ix, sy * iy, leg_h / 2), 'z', 0.007)
        bm_ = bmesh.new()
        bm_.from_mesh(lg_.data)
        bmesh.ops.bisect_plane(bm_, geom=bm_.verts[:] + bm_.edges[:] + bm_.faces[:], plane_co=(leg_h / 2 - 0.15, 0, 0), plane_no=(1, 0, 0))
        for v_ in bm_.verts:  # ローカル -X が床の側
            if v_.co.x < 0:
                v_.co.y *= 0.62
                v_.co.z *= 0.62
        bm_.to_mesh(lg_.data)
        bm_.free()
# 幕板（天板の下、脚の間。脚の面より少し内側）
ap_h, ap_t = 0.125, 0.022
for sy in (-1, 1):
    timber('table_apron', 2 * ix - LEG, ap_t, ap_h, desk, (0, sy * (iy - LEG / 2 + ap_t / 2 + 0.012), leg_h - ap_h / 2 - 0.002), 'x', 0.003)
for sx in (-1, 1):
    timber('table_apron', 2 * iy - LEG, ap_t, ap_h, desk, (sx * (ix - LEG / 2 + ap_t / 2 + 0.012), 0, leg_h - ap_h / 2 - 0.002), 'y', 0.003)
# 低い位置の貫（H 形）: 両端の脚をつなぐ横木と、その真ん中をつなぐ長い横木
st = 0.030
sz = 0.15
for sx in (-1, 1):
    timber('table_stretcher', 2 * iy - LEG * 0.70, st * 0.8, st, desk, (sx * ix, 0, sz), 'y', 0.005)
timber('table_stretcher', 2 * ix - st * 0.8, st * 0.8, st, desk, (0, 0, sz), 'x', 0.005)
# 手前の幕板に引き出し 2 杯（細い影の溝、少しだけ前に出た前板。つまみは interior_props.py）
DRW, DRH, DRX = 0.56, 0.088, 0.36
DRY = -(iy - LEG / 2 + ap_t / 2 + 0.012) - ap_t / 2  # 幕板の表（手前が -Y）
DRZ = leg_h - ap_h / 2 - 0.004
for sx in (-1, 1):
    box(DRW + 0.007, DRH + 0.007, 0.002, M['dark'], desk, (sx * DRX, DRZ, -DRY + 0.0005), bevel=0, name='table_drawer_gap')
    timber('table_drawer', DRW, 0.012, DRH, desk, (sx * DRX, DRY - 0.005, DRZ), 'x', 0.004, 3)
# 脚の床に当たるところのフェルト（影を締める）
for sx in (-1, 1):
    for sy in (-1, 1):
        box(LEG * 0.62 - 0.006, 0.004, LEG * 0.62 - 0.006, M['dark'], desk, (sx * ix, 0.002, -sy * iy), bevel=0.001, name='table_foot')

# ---------------- 床板・廻り縁（アンティーク） ----------------
def age(m, edge=None, edge_amt=0.5, radius=0.004, dirt=None, dirt_amt=0.4, dist=0.03, rough_edge=None):
    """使い込んだ跡: 角は擦れて明るく（Bevel で角を見つける）、溝やきわは埃で暗く（AO）。やり過ぎないよう、むらで途切れさせる"""
    nt = m.node_tree
    L = nt.links
    p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    inp = p.inputs['Base Color']
    src = inp.links[0].from_socket if inp.is_linked else None
    base = tuple(inp.default_value)

    def N(kind, **kw):
        n = nt.nodes.new(kind)
        for k, v in kw.items():
            if k.startswith('i_'):
                n.inputs[k[2:].replace('__', ' ')].default_value = v
            else:
                setattr(n, k, v)
        return n
    tc = N('ShaderNodeTexCoord')
    brk = N('ShaderNodeTexNoise', i_Scale=23.0, i_Detail=6.0, i_Roughness=0.7)
    L.new(tc.outputs['Object'], brk.inputs['Vector'])

    def layer(col, fac, color, blend='MIX'):
        mx = N('ShaderNodeMix', data_type='RGBA', blend_type=blend)
        L.new(fac, mx.inputs['Factor'])
        if col is None:
            mx.inputs['A'].default_value = base
        else:
            L.new(col, mx.inputs['A'])
        mx.inputs['B'].default_value = hexc(color)
        return mx.outputs['Result']
    if dirt is not None:
        ao = N('ShaderNodeAmbientOcclusion', samples=12)
        ao.inputs['Distance'].default_value = dist
        f = N('ShaderNodeMapRange', i_From__Min=0.35, i_From__Max=0.95, i_To__Min=dirt_amt, i_To__Max=0.0)
        L.new(ao.outputs['AO'], f.inputs['Value'])
        src = layer(src, f.outputs['Result'], dirt)
    if edge is not None:
        bv = N('ShaderNodeBevel', samples=8)
        bv.inputs['Radius'].default_value = radius
        geo = N('ShaderNodeNewGeometry')
        dot = N('ShaderNodeVectorMath', operation='DOT_PRODUCT')
        L.new(bv.outputs['Normal'], dot.inputs[0])
        L.new(geo.outputs['Normal'], dot.inputs[1])
        e = N('ShaderNodeMapRange', i_From__Min=0.90, i_From__Max=0.995, i_To__Min=1.0, i_To__Max=0.0)
        L.new(dot.outputs['Value'], e.inputs['Value'])
        g = N('ShaderNodeMapRange', i_From__Min=0.42, i_From__Max=0.66, i_To__Min=0.0, i_To__Max=edge_amt)
        L.new(brk.outputs['Fac'], g.inputs['Value'])
        mul = N('ShaderNodeMath', operation='MULTIPLY')
        L.new(e.outputs['Result'], mul.inputs[0])
        L.new(g.outputs['Result'], mul.inputs[1])
        src = layer(src, mul.outputs['Value'], edge)
    L.new(src, inp)
    return m


def scratches(m, amt=0.35, scale=9.0, color=0xb99468, thr=0.70):
    """長く使った木の、細い擦り傷（向きの違う 2 組）。所々だけに出る"""
    nt = m.node_tree
    L = nt.links
    p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    src = p.inputs['Base Color'].links[0].from_socket
    where = nt.nodes.new('ShaderNodeTexNoise')
    where.inputs['Scale'].default_value = 4.0
    where.inputs['Detail'].default_value = 3.0
    L.new(tc.outputs['Object'], where.inputs['Vector'])
    wr = nt.nodes.new('ShaderNodeMapRange')
    wr.inputs['From Min'].default_value = 0.48
    wr.inputs['From Max'].default_value = 0.62
    wr.inputs['To Max'].default_value = amt
    L.new(where.outputs['Fac'], wr.inputs['Value'])
    for ang in ((0.35, 0.5, 0.3), (-0.9, 0.2, 1.1)):
        mp = nt.nodes.new('ShaderNodeMapping')
        mp.inputs['Rotation'].default_value = ang
        mp.inputs['Scale'].default_value = (scale, scale * 60, scale * 60)
        L.new(tc.outputs['Object'], mp.inputs['Vector'])
        ad = nt.nodes.new('ShaderNodeVectorMath')
        L.new(mp.outputs[0], ad.inputs[0])
        L.new(oi.outputs['Random'], ad.inputs[1])
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = 1.0
        n.inputs['Detail'].default_value = 1.0
        L.new(ad.outputs[0], n.inputs['Vector'])
        r = nt.nodes.new('ShaderNodeMapRange')
        r.inputs['From Min'].default_value = thr
        r.inputs['From Max'].default_value = thr + 0.05
        L.new(n.outputs['Fac'], r.inputs['Value'])
        mu = nt.nodes.new('ShaderNodeMath')
        mu.operation = 'MULTIPLY'
        L.new(r.outputs['Result'], mu.inputs[0])
        L.new(wr.outputs['Result'], mu.inputs[1])
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        L.new(mu.outputs['Value'], mx.inputs['Factor'])
        L.new(src, mx.inputs['A'])
        mx.inputs['B'].default_value = hexc(color)
        src = mx.outputs['Result']
    L.new(src, p.inputs['Base Color'])
    return m


if ANTIQUE:
    M['board'] = oak_mat('in_board', tint=0.46, warm=0.16)
    age(M['board'], edge=0x9a7048, edge_amt=0.35, radius=0.003, dirt=0x1d130b, dirt_amt=0.6, dist=0.012)

    def board_sheen(m):
        """床板: 1 枚ごとの明るさの差を広げ、人の歩く所（扉から机まで）は磨かれて艶が出て、壁ぎわは曇る"""
        nt = m.node_tree
        L = nt.links
        p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
        oi = nt.nodes.new('ShaderNodeObjectInfo')
        v = nt.nodes.new('ShaderNodeMapRange')
        v.inputs['To Min'].default_value = 0.74
        v.inputs['To Max'].default_value = 1.2
        L.new(oi.outputs['Random'], v.inputs['Value'])
        mx = nt.nodes.new('ShaderNodeVectorMath')
        mx.operation = 'SCALE'
        L.new(p.inputs['Base Color'].links[0].from_socket, mx.inputs[0])
        L.new(v.outputs['Result'], mx.inputs['Scale'])
        warm = nt.nodes.new('ShaderNodeVectorMath')  # 部屋の木部に合わせて、少し赤みの茶へ
        warm.operation = 'MULTIPLY'
        warm.inputs[1].default_value = (0.98, 0.84, 0.76)
        L.new(mx.outputs[0], warm.inputs[0])
        L.new(warm.outputs[0], p.inputs['Base Color'])
        geo = nt.nodes.new('ShaderNodeNewGeometry')
        mp = nt.nodes.new('ShaderNodeMapping')
        # 通り道: 中心 (0.2, -0.6)、x に狭く y に長い楕円（Blender の座標）
        mp.inputs['Location'].default_value = (-0.2 / 1.5, 0.6 / 2.4, 0)
        mp.inputs['Scale'].default_value = (1 / 1.5, 1 / 2.4, 0)
        L.new(geo.outputs['Position'], mp.inputs['Vector'])
        ln = nt.nodes.new('ShaderNodeVectorMath')
        ln.operation = 'LENGTH'
        L.new(mp.outputs[0], ln.inputs[0])
        ns = nt.nodes.new('ShaderNodeTexNoise')
        ns.inputs['Scale'].default_value = 3.0
        ns.inputs['Detail'].default_value = 5.0
        L.new(geo.outputs['Position'], ns.inputs['Vector'])
        ad = nt.nodes.new('ShaderNodeMath')
        ad.operation = 'MULTIPLY_ADD'
        ad.inputs[1].default_value = 0.6
        L.new(ns.outputs['Fac'], ad.inputs[0])
        L.new(ln.outputs['Value'], ad.inputs[2])
        r = nt.nodes.new('ShaderNodeMapRange')
        r.inputs['From Min'].default_value = 0.4
        r.inputs['From Max'].default_value = 1.4
        r.inputs['To Min'].default_value = -0.10
        r.inputs['To Max'].default_value = 0.14
        L.new(ad.outputs['Value'], r.inputs['Value'])
        a2 = nt.nodes.new('ShaderNodeMath')
        a2.operation = 'ADD'
        L.new(p.inputs['Roughness'].links[0].from_socket, a2.inputs[0])
        L.new(r.outputs['Result'], a2.inputs[1])
        L.new(a2.outputs['Value'], p.inputs['Roughness'])
    board_sheen(M['board'])
    M['nail'] = flat('in_nail', 0x1b1714, 0.5, metal=0.8, noise=0.1)
    _r = random.Random(41)
    BW, BT, GAP = 0.142, 0.018, 0.0012
    rows = math.ceil(RD / BW)
    bw_ = RD / rows
    nails = bmesh.new()
    for i in range(rows):
        zc = z0 + (i + 0.5) * bw_
        x = x0 - _r.uniform(0.0, 1.2)
        while x < x1:
            ln_ = _r.uniform(1.3, 2.3)
            a, b_ = max(x, x0), min(x + ln_, x1)
            if x1 - b_ < 0.3:
                b_ = x1
            if b_ - a > 0.12:
                lift = _r.uniform(-0.0006, 0.0)  # 古い床のわずかな段差
                o = timber('floor', b_ - a - GAP, bw_ - GAP, BT, None, ((a + b_) / 2, -zc, lift - BT / 2), 'x', 0.0016, 2, mat=M['board'])
                for xe in (a + 0.028, b_ - 0.028):
                    for dy in (-bw_ * 0.28, bw_ * 0.28):
                        bmesh.ops.create_circle(nails, cap_ends=True, segments=8, radius=0.0032, matrix=Matrix.Translation(
                            (xe + _r.uniform(-0.003, 0.003), -zc + dy + _r.uniform(-0.003, 0.003), lift + 0.0003)))
            if b_ == x1:
                break
            x += ln_
    no_ = from_bm('floor_nail', nails)
    no_.data.materials.append(M['nail'])
    IN.objects.link(no_)
    # 廻り縁: 漆喰を型で引いた、控えめな蛇腹。部屋をひと回りする 1 本の形
    prof = [(0, -0.085), (0.010, -0.085), (0.010, -0.074), (0.016, -0.070), (0.021, -0.058), (0.030, -0.044), (0.043, -0.034),
            (0.056, -0.029), (0.060, -0.024), (0.060, -0.014), (0.070, -0.014), (0.070, 0.0)]
    bm = bmesh.new()
    loops = []
    for d_, h_ in prof:
        loops.append([bm.verts.new((x, y, H + h_)) for x, y in ((x0 + E + d_, -(z0 + E + d_)), (x1 - E - d_, -(z0 + E + d_)),
                                                             (x1 - E - d_, -(z1 - E - d_)), (x0 + E + d_, -(z1 - E - d_)))])
    for A_, B_ in zip(loops, loops[1:]):
        for k in range(4):
            bm.faces.new((A_[k], A_[(k + 1) % 4], B_[(k + 1) % 4], B_[k]))
    bm.normal_update()
    if sum(f.normal.z * f.calc_area() for f in bm.faces) > 0:  # 下・部屋の中を向ける
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    co_ = from_bm('cornice', bm)
    co_.data.materials.append(M['white'])
    IN.objects.link(co_)
    # 額長押: 壁の上の方をひと回りする細い見切り（窓の枠とカーテンの所は切る）。壁と同じ画像に焼くので名前は cornice
    rprof = [(0, -0.030), (0.009, -0.030), (0.013, -0.024), (0.013, -0.010), (0.021, -0.004), (0.024, 0.004), (0.021, 0.012), (0.012, 0.016), (0.012, 0.022), (0, 0.022)]
    RAIL_Y = 2.40

    def picture_rail(x_a, z_a, x_b, z_b, nx_, nz_):
        """(x, z) は three。n は部屋の内側への向き。両端は 45 度で突き合わせず、隣の壁まで通す"""
        bm = bmesh.new()
        ra, rb = [], []
        for d_, h_ in rprof:
            ra.append(bm.verts.new((x_a + nx_ * d_, -(z_a + nz_ * d_), RAIL_Y + h_)))
            rb.append(bm.verts.new((x_b + nx_ * d_, -(z_b + nz_ * d_), RAIL_Y + h_)))
        for k in range(len(rprof) - 1):
            bm.faces.new((ra[k], rb[k], rb[k + 1], ra[k + 1]))
        bm.faces.new(ra)
        bm.faces.new(rb[::-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        c_ = Vector(((x_a + x_b) / 2 + nx_ * 0.008, -((z_a + z_b) / 2 + nz_ * 0.008), RAIL_Y))
        if sum((f.calc_center_median() - c_).dot(f.normal) * f.calc_area() for f in bm.faces) < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
        o_ = from_bm('cornice', bm)
        o_.data.materials.append(M['white'])
        IN.objects.link(o_)
    xa, xb, za, zb = x0 + E + 0.005, x1 - E - 0.005, z0 + E + 0.005, z1 - E - 0.005
    picture_rail(xa, za, xb, za, 0, 1)
    picture_rail(xb, za, xb, zb, -1, 0)
    picture_rail(xb, zb, xa, zb, 0, -1)
    picture_rail(xa, zb, xa, 0.055, 1, 0)
    picture_rail(xa, -1.255, xa, za, 1, 0)
    age(M['wainscot'], edge=0xd2b384, edge_amt=0.5, radius=0.006, dirt=0x3a2816, dirt_amt=0.55, dist=0.022)
    age(M['wain_panel'], edge=0xc8a878, edge_amt=0.4, radius=0.005, dirt=0x382614, dirt_amt=0.55, dist=0.03)
    scratches(M['wainscot'], 0.22, 6.0, 0xd0b58c)
    scratches(M['wain_panel'], 0.18, 5.0, 0xc8ab80)
    age(M['oak'], edge=0xb08a5e, edge_amt=0.5, radius=0.006, dirt=0x2a1a0e, dirt_amt=0.3, dist=0.03)
    age(M['oak_top'], edge=0xb08a5e, edge_amt=0.65, radius=0.007)
    scratches(M['oak_top'], 0.45, 7.0, 0xb08f66)
    scratches(M['oak'], 0.3, 7.0, 0x9a7850)
    scratches(M['board'], 0.3, 5.0, 0x8c6a48)

    def trowel(m):
        """漆喰: こてで撫でた跡（ゆるいうねりと細い筋）と、ごく薄い色むら"""
        nt = m.node_tree
        L = nt.links
        p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
        geo = nt.nodes.new('ShaderNodeNewGeometry')
        a = nt.nodes.new('ShaderNodeTexNoise')
        a.inputs['Scale'].default_value = 5.5
        a.inputs['Detail'].default_value = 3.0
        a.inputs['Distortion'].default_value = 1.4
        L.new(geo.outputs['Position'], a.inputs['Vector'])
        bp = nt.nodes.new('ShaderNodeBump')
        bp.inputs['Strength'].default_value = 0.35
        bp.inputs['Distance'].default_value = 0.012
        L.new(a.outputs['Fac'], bp.inputs['Height'])
        if p.inputs['Normal'].is_linked:
            L.new(p.inputs['Normal'].links[0].from_socket, bp.inputs['Normal'])
        L.new(bp.outputs['Normal'], p.inputs['Normal'])
        b = nt.nodes.new('ShaderNodeTexNoise')
        b.inputs['Scale'].default_value = 1.3
        b.inputs['Detail'].default_value = 6.0
        L.new(geo.outputs['Position'], b.inputs['Vector'])
        r = nt.nodes.new('ShaderNodeMapRange')
        r.inputs['From Min'].default_value = 0.3
        r.inputs['From Max'].default_value = 0.7
        r.inputs['To Min'].default_value = 0.93
        r.inputs['To Max'].default_value = 1.04
        L.new(b.outputs['Fac'], r.inputs['Value'])
        sc = nt.nodes.new('ShaderNodeVectorMath')
        sc.operation = 'SCALE'
        L.new(p.inputs['Base Color'].links[0].from_socket, sc.inputs[0])
        L.new(r.outputs['Result'], sc.inputs['Scale'])
        L.new(sc.outputs[0], p.inputs['Base Color'])
    trowel(M['wall'])
    trowel(M['sageWall'])

# ---------------- 机の上 ----------------
PAPER = dict(x=0, y=0.782, z=-1.25, w=0.62, d=0.44)
box(PAPER['w'], 0.002, PAPER['d'], M['paper'], pos=(PAPER['x'], PAPER['y'] - 0.001, PAPER['z']), bevel=0, name='paper')
for i in range(5):
    box(0.3, 0.004, 0.42, M['paper'], pos=(-0.56, 0.762 + i * 0.004, -1.48), rot=(0, 0.18 + i * 0.05, 0), bevel=0.0008, name='paper_stack')


# ---------------- ペン立てとペン ----------------
# 絵筆・鉛筆などの部品と、その質感。机の上の並べ方は下の「画家の作業台」。
# 形はろくろのように断面を回して作り（lathe）、鉛筆は六角の断面で作る。どれも焼き込むので、質感はノードで細かく描く。
def mat_nodes(name):
    m, nt, p = newmat(name)
    L = nt.links

    def N(kind, **kw):
        n = nt.nodes.new(kind)
        for k, v in kw.items():
            if k.startswith('i_'):
                key = k[2:].replace('__', ' ')
                n.inputs[int(key) if key.isdigit() else key].default_value = v
            else:
                setattr(n, k, v)
        return n
    return m, nt, p, L, N


def glaze_mat():
    """陶器の釉薬: くすんだセージ色に、鉄の粒（黒い点）、縁で釉薬が薄くなり下の土が透ける。高台は素焼きの土"""
    m, nt, p, L, N = mat_nodes('pen_glaze')
    tc = N('ShaderNodeTexCoord')
    sep = N('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    # 色のむら
    n1 = N('ShaderNodeTexNoise', i_Scale=18.0, i_Detail=6.0, i_Roughness=0.6)
    L.new(tc.outputs['Object'], n1.inputs['Vector'])
    ramp = N('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.3
    ramp.color_ramp.elements[0].color = hexc(0x7f907a)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color = hexc(0xa9b6a0)
    L.new(n1.outputs['Fac'], ramp.inputs['Fac'])
    # 鉄の粒
    vor = N('ShaderNodeTexVoronoi', i_Scale=180.0)
    L.new(tc.outputs['Object'], vor.inputs['Vector'])
    spk = N('ShaderNodeMapRange', i_From__Min=0.0, i_From__Max=0.12, i_To__Min=1.0, i_To__Max=0.0)
    L.new(vor.outputs['Distance'], spk.inputs['Value'])
    n2 = N('ShaderNodeTexNoise', i_Scale=60.0, i_Detail=2.0)
    L.new(tc.outputs['Object'], n2.inputs['Vector'])
    gate = N('ShaderNodeMath', operation='GREATER_THAN')
    gate.inputs[1].default_value = 0.45
    L.new(n2.outputs['Fac'], gate.inputs[0])
    spk2 = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(spk.outputs['Result'], spk2.inputs[0])
    L.new(gate.outputs['Value'], spk2.inputs[1])
    mix1 = N('ShaderNodeMix', data_type='RGBA')
    L.new(spk2.outputs['Value'], mix1.inputs['Factor'])
    L.new(ramp.outputs['Color'], mix1.inputs['A'])
    mix1.inputs['B'].default_value = hexc(0x3b3326)
    # 縁（上の端）は釉薬が薄く、茶色く透ける
    rim = N('ShaderNodeMapRange', i_From__Min=0.096, i_From__Max=0.104, i_To__Min=0.0, i_To__Max=0.75)
    L.new(sep.outputs['Z'], rim.inputs['Value'])
    mix2 = N('ShaderNodeMix', data_type='RGBA')
    L.new(rim.outputs['Result'], mix2.inputs['Factor'])
    L.new(mix1.outputs['Result'], mix2.inputs['A'])
    mix2.inputs['B'].default_value = hexc(0x9b7b5a)
    # 下の釉薬の溜まり（濃い）と、釉薬のかかっていない高台（素焼きの土）
    pool = N('ShaderNodeMapRange', i_From__Min=0.012, i_From__Max=0.02, i_To__Min=0.45, i_To__Max=0.0)
    L.new(sep.outputs['Z'], pool.inputs['Value'])
    mix3 = N('ShaderNodeMix', data_type='RGBA')
    L.new(pool.outputs['Result'], mix3.inputs['Factor'])
    L.new(mix2.outputs['Result'], mix3.inputs['A'])
    mix3.inputs['B'].default_value = hexc(0x4d5a49)
    # 釉薬の端は少し波打つ
    wav = N('ShaderNodeTexNoise', i_Scale=40.0, i_Detail=3.0)
    L.new(tc.outputs['Object'], wav.inputs['Vector'])
    edge = N('ShaderNodeMath', operation='MULTIPLY_ADD')
    L.new(wav.outputs['Fac'], edge.inputs[0])
    edge.inputs[1].default_value = 0.004
    edge.inputs[2].default_value = 0.008
    bare = N('ShaderNodeMath', operation='LESS_THAN')
    L.new(sep.outputs['Z'], bare.inputs[0])
    L.new(edge.outputs['Value'], bare.inputs[1])
    clay_n = N('ShaderNodeTexNoise', i_Scale=300.0, i_Detail=4.0)
    L.new(tc.outputs['Object'], clay_n.inputs['Vector'])
    clay = N('ShaderNodeMix', data_type='RGBA')
    L.new(clay_n.outputs['Fac'], clay.inputs['Factor'])
    clay.inputs['A'].default_value = hexc(0xb79a7a)
    clay.inputs['B'].default_value = hexc(0xd2b996)
    mix4 = N('ShaderNodeMix', data_type='RGBA')
    L.new(bare.outputs['Value'], mix4.inputs['Factor'])
    L.new(mix3.outputs['Result'], mix4.inputs['A'])
    L.new(clay.outputs['Result'], mix4.inputs['B'])
    L.new(mix4.outputs['Result'], p.inputs['Base Color'])
    rough = N('ShaderNodeMix', data_type='FLOAT')
    L.new(bare.outputs['Value'], rough.inputs['Factor'])
    rough.inputs[2].default_value = 0.22
    rough.inputs[3].default_value = 0.85
    L.new(rough.outputs[0], p.inputs['Roughness'])
    p.inputs['Coat Weight'].default_value = 0.0
    # 表面のわずかなうねり（釉薬）と、土のざらつき
    bmp_h = N('ShaderNodeMath', operation='ADD')
    L.new(n1.outputs['Fac'], bmp_h.inputs[0])
    cl = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(clay_n.outputs['Fac'], cl.inputs[0])
    L.new(bare.outputs['Value'], cl.inputs[1])
    L.new(cl.outputs['Value'], bmp_h.inputs[1])
    bump = N('ShaderNodeBump', i_Strength=0.25, i_Distance=0.002)
    L.new(bmp_h.outputs['Value'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


def lacquer(name, color, rough=0.18, coat=0.6):
    m, nt, p, L, N = mat_nodes(name)
    p.inputs['Base Color'].default_value = hexc(color)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Coat Weight'].default_value = coat
    p.inputs['Coat Roughness'].default_value = 0.08
    n = N('ShaderNodeTexNoise', i_Scale=90.0, i_Detail=4.0)
    bump = N('ShaderNodeBump', i_Strength=0.05, i_Distance=0.001)
    L.new(n.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


def brushed_metal(name, color, rough=0.28):
    """細い横筋（回して削った跡）の入った金属。筋は物の Z 軸（長さ方向）に直交"""
    m, nt, p, L, N = mat_nodes(name)
    tc = N('ShaderNodeTexCoord')
    w = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='Z', i_Scale=600.0, i_Distortion=2.0, i_Detail=4.0)
    L.new(tc.outputs['Object'], w.inputs['Vector'])
    p.inputs['Base Color'].default_value = hexc(color)
    p.inputs['Metallic'].default_value = 1.0
    r = N('ShaderNodeMapRange', i_To__Min=rough - 0.06, i_To__Max=rough + 0.08)
    L.new(w.outputs['Fac'], r.inputs['Value'])
    L.new(r.outputs['Result'], p.inputs['Roughness'])
    bump = N('ShaderNodeBump', i_Strength=0.06, i_Distance=0.0005)
    L.new(w.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


def hair_mat(name, base, tip):
    """筆の毛: 長さ方向（Z）に流れる細い筋。根元は base、穂先は tip の色"""
    m, nt, p, L, N = mat_nodes(name)
    tc = N('ShaderNodeTexCoord')
    mp = N('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (900.0, 900.0, 6.0)
    L.new(tc.outputs['Object'], mp.inputs['Vector'])
    n = N('ShaderNodeTexNoise', i_Scale=1.0, i_Detail=3.0)
    L.new(mp.outputs['Vector'], n.inputs['Vector'])
    sep = N('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Generated'], sep.inputs[0])  # 毛の根元 0 → 穂先 1
    g = N('ShaderNodeMapRange', i_From__Min=0.45, i_From__Max=1.0)
    L.new(sep.outputs['Z'], g.inputs['Value'])
    mix = N('ShaderNodeMix', data_type='RGBA')
    L.new(g.outputs['Result'], mix.inputs['Factor'])
    mix.inputs['A'].default_value = hexc(base)
    mix.inputs['B'].default_value = hexc(tip)
    shade = N('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY')
    L.new(n.outputs['Fac'], shade.inputs['Factor'])
    L.new(mix.outputs['Result'], shade.inputs['A'])
    shade.inputs['B'].default_value = (0.45, 0.42, 0.4, 1)
    L.new(shade.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.45
    p.inputs['Specular IOR Level'].default_value = 0.6
    bump = N('ShaderNodeBump', i_Strength=0.5, i_Distance=0.0006)
    L.new(n.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


def pencil_paint(name, color, foil=None):
    """鉛筆の塗り: つやのある塗装。foil を渡すと、側面に金の文字の帯（細い線の集まり）を入れる"""
    m, nt, p, L, N = mat_nodes(name)
    p.inputs['Base Color'].default_value = hexc(color)
    p.inputs['Roughness'].default_value = 0.22
    p.inputs['Coat Weight'].default_value = 0.5
    if foil:
        tc = N('ShaderNodeTexCoord')
        sep = N('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        # 1 つの面（+x 側）だけ、長さ方向の 0.08〜0.13m に文字のような短い線
        face = N('ShaderNodeMath', operation='GREATER_THAN')
        L.new(sep.outputs['X'], face.inputs[0])
        face.inputs[1].default_value = 0.0030
        band = N('ShaderNodeMapRange', i_From__Min=0.08, i_From__Max=0.0801, i_To__Min=0.0, i_To__Max=1.0)
        L.new(sep.outputs['Z'], band.inputs['Value'])
        band2 = N('ShaderNodeMapRange', i_From__Min=0.13, i_From__Max=0.1301, i_To__Min=1.0, i_To__Max=0.0)
        L.new(sep.outputs['Z'], band2.inputs['Value'])
        stripes = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='Z', i_Scale=420.0, i_Distortion=0.0)
        L.new(tc.outputs['Object'], stripes.inputs['Vector'])
        st = N('ShaderNodeMath', operation='GREATER_THAN')
        L.new(stripes.outputs['Fac'], st.inputs[0])
        st.inputs[1].default_value = 0.62
        lane = N('ShaderNodeMath', operation='LESS_THAN')
        ay = N('ShaderNodeMath', operation='ABSOLUTE')
        L.new(sep.outputs['Y'], ay.inputs[0])
        L.new(ay.outputs['Value'], lane.inputs[0])
        lane.inputs[1].default_value = 0.0009
        f = face.outputs['Value']
        for other in (band.outputs['Result'], band2.outputs['Result'], st.outputs['Value'], lane.outputs['Value']):
            mm = N('ShaderNodeMath', operation='MULTIPLY')
            L.new(f, mm.inputs[0])
            L.new(other, mm.inputs[1])
            f = mm.outputs['Value']
        mix = N('ShaderNodeMix', data_type='RGBA')
        L.new(f, mix.inputs['Factor'])
        mix.inputs['A'].default_value = hexc(color)
        mix.inputs['B'].default_value = hexc(foil)
        L.new(mix.outputs['Result'], p.inputs['Base Color'])
        met = N('ShaderNodeMath', operation='MULTIPLY')
        L.new(f, met.inputs[0])
        met.inputs[1].default_value = 1.0
        L.new(met.outputs['Value'], p.inputs['Metallic'])
    return m


def wood_end_mat():
    """削った鉛筆の木（杉）: 明るい木に、削り跡の筋"""
    m, nt, p, L, N = mat_nodes('pencil_wood')
    tc = N('ShaderNodeTexCoord')
    w = N('ShaderNodeTexWave', wave_type='RINGS', i_Scale=60.0, i_Distortion=4.0, i_Detail=3.0)
    L.new(tc.outputs['Object'], w.inputs['Vector'])
    mix = N('ShaderNodeMix', data_type='RGBA')
    L.new(w.outputs['Fac'], mix.inputs['Factor'])
    mix.inputs['A'].default_value = hexc(0xe2c39a)
    mix.inputs['B'].default_value = hexc(0xc99e6e)
    L.new(mix.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.75
    bump = N('ShaderNodeBump', i_Strength=0.3, i_Distance=0.0006)
    L.new(w.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


PM = {
    'glaze': glaze_mat(),
    'graphite': flat('pen_graphite', 0x2b2b2e, 0.38, metal=0.6),
    'pwood': wood_end_mat(),
    'pgreen': pencil_paint('pencil_green', 0x2f4a3a, foil=0xc8a45a),
    'pblack': pencil_paint('pencil_black', 0x1d1d1f, foil=0xd8d8d8),
    'pend_white': lacquer('pencil_end', 0xf1eee6, 0.3),
    'brass': brushed_metal('pen_brass', 0xc9a86a, 0.25),
    'nickel': brushed_metal('pen_nickel', 0xcfcfcf, 0.2),
    'gold': brushed_metal('pen_gold', 0xe0b866, 0.15),
    'eraser': flat('pen_eraser', 0xd98b7d, 0.75),
    'handle_red': lacquer('brush_red', 0x8e3b2a, 0.2),
    'handle_wood': lacquer('brush_wood', 0xc29a6b, 0.28, 0.4),
    'resin': lacquer('pen_resin', 0x101012, 0.12, 0.8),
    'hair_dark': hair_mat('hair_sable', 0x2a1d14, 0x6b4a33),
    'hair_light': hair_mat('hair_light', 0x8c6a45, 0x3a2a1d),
    'paint_dab': flat('paint_dab', 0x6f8466, 0.35),
    # 絵の具が残った穂先
    'hair_terra': hair_mat('hair_terra', 0x2a1d14, 0xb0603f),
    'hair_sage': hair_mat('hair_sage', 0x2a1d14, 0x7f9277),
    'hair_ultra': hair_mat('hair_ultra', 0x8c6a45, 0x3d4f86),
}


def loft(name, rings, mats, seg=48, cap0=True, cap1=True):
    """長さ方向が Z の回転体。rings: (z, r(θ) または半径, 質感の番号)。端の半径 0 は 1 点に閉じる"""
    bm = bmesh.new()
    loops = []
    for z, r, mi in rings:
        f = r if callable(r) else (lambda th, r=r: r)
        if (not callable(r)) and r <= 1e-6:
            loops.append(([bm.verts.new((0, 0, z))], mi))
        else:
            loops.append(([bm.verts.new((f(t) * math.cos(t), f(t) * math.sin(t), z)) for t in (2 * math.pi * i / seg for i in range(seg))], mi))
    for (a, _), (b, mi) in zip(loops, loops[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        for i in range(seg):
            j = (i + 1) % seg
            if len(a) == 1:
                f = bm.faces.new((a[0], b[i], b[j]))
            elif len(b) == 1:
                f = bm.faces.new((a[i], a[j], b[0]))
            else:
                f = bm.faces.new((a[i], a[j], b[j], b[i]))
            f.material_index = mi
            f.smooth = True
    if cap0 and len(loops[0][0]) > 1:
        f = bm.faces.new(loops[0][0][::-1])
        f.material_index = loops[0][1]
    if cap1 and len(loops[-1][0]) > 1:
        f = bm.faces.new(loops[-1][0])
        f.material_index = loops[-1][1]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = from_bm(name, bm)
    for mm in mats:
        o.data.materials.append(PM[mm])
    w = o.modifiers.new('wn', 'WEIGHTED_NORMAL')
    w.keep_sharp = True
    return o


def hexr(R, chamfer=0.12):
    """六角の断面（角を少し丸める）"""
    def f(t):
        a = (t % (math.pi / 3)) - math.pi / 6
        r = R * math.cos(math.pi / 6) / math.cos(a)
        return min(r, R * (1 - chamfer * 0.35))
    return f


def pencil(name, L_, mats_body, rot0=0.0, eraser=False):
    """削った六角の鉛筆。原点が下端、+Z が先。mats_body: 塗りの質感"""
    R = 0.0037
    H = hexr(R)
    Hr = lambda t: H(t + rot0)
    sharp = 0.022
    body = L_ - sharp
    rings = []
    if eraser:
        rings += [(-0.016, 0.0, 4), (-0.0155, 0.0024, 4), (-0.015, 0.0031, 4), (-0.0105, 0.0032, 4),
                  (-0.0105, 0.0036, 3), (-0.0095, 0.00375, 3), (-0.0085, 0.0036, 3), (-0.0075, 0.00375, 3), (-0.0065, 0.0036, 3), (-0.0005, 0.0036, 3), (0.0, 0.0034, 3)]
    else:
        rings += [(0.0, 0.0, 2), (0.0, lambda t: Hr(t) * 0.8, 2), (0.0006, Hr, 2), (0.0035, Hr, 2)]
    rings += [(0.0 if eraser else 0.0035, Hr, 0), (body, Hr, 0)]
    # 削った境目は、六角の角が先へ少し伸びる波形（円錐と六角柱の交わり）
    def scallop(t):
        return min(Hr(t), R * 0.88)
    rings += [(body + 0.0015, scallop, 1), (body + 0.004, R * 0.74, 1), (body + 0.016, 0.00105, 1), (body + 0.0162, 0.00095, 5), (body + sharp - 0.0006, 0.0002, 5), (body + sharp, 0.0, 5)]
    mats = [mats_body, 'pwood', 'pend_white', 'brass', 'eraser', 'graphite']
    return loft(name, rings, mats, seg=60)


def paintbrush(name, L_, handle, hair, kind='round', size=1.0):
    """絵筆: 細い柄（先が細くなる）、金具（口金）、毛。原点が柄の端、+Z が穂先"""
    s = size
    hl = L_ - 0.035 * s
    rings = [(0.0, 0.0, 0), (0.0, 0.0018 * s, 0), (0.002, 0.0022 * s, 0), (hl * 0.55, 0.0036 * s, 0), (hl * 0.78, 0.0037 * s, 0), (hl * 0.92, 0.0031 * s, 0), (hl, 0.003 * s, 0)]
    fe = 0.026 * s
    rings += [(hl, 0.0032 * s, 1), (hl + fe * 0.15, 0.0032 * s, 1), (hl + fe * 0.18, 0.0029 * s, 1), (hl + fe * 0.22, 0.0032 * s, 1),
              (hl + fe * 0.85, 0.0034 * s, 1), (hl + fe, 0.0033 * s, 1)]
    o = loft(name, rings, [handle, 'nickel'], seg=40, cap1=True)
    # 毛（穂）
    hz = hl + fe - 0.002 * s
    if kind == 'round':
        ln = 0.024 * s
        prof = [(0.0, 0.0031 * s), (0.25, 0.0036 * s), (0.5, 0.0031 * s), (0.75, 0.002 * s), (0.92, 0.0008 * s), (1.0, 0.0)]
        hr = [(hz + ln * u, r, 0) for u, r in prof]
        tuft = loft(name + '_hair', hr, [hair], seg=40)
    else:
        ln = 0.018 * s
        bm = bmesh.new()
        prof = [(0.0, 0.0031, 0.0031), (0.3, 0.0045, 0.0019), (0.8, 0.0047, 0.0011), (1.0, 0.0046, 0.0004)]
        loops = []
        for u, wx, wy in prof:
            loops.append([bm.verts.new((wx * s * math.cos(t), wy * s * math.sin(t), hz + ln * u)) for t in (2 * math.pi * i / 40 for i in range(40))])
        for a, b in zip(loops, loops[1:]):
            for i in range(40):
                j = (i + 1) % 40
                f = bm.faces.new((a[i], a[j], b[j], b[i]))
                f.smooth = True
        bm.faces.new(loops[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        tuft = from_bm(name + '_hair', bm)
        tuft.data.materials.append(PM[hair])
    # 毛の流れ（細かい凹凸）を形にも少し: 縦の細い波
    tex = bpy.data.textures.get('hair_wave') or bpy.data.textures.new('hair_wave', 'STUCCI')
    tex.noise_scale = 0.0008
    d = tuft.modifiers.new('d', 'DISPLACE')
    d.texture = tex
    d.strength = 0.00025
    sub = tuft.modifiers.new('sub', 'SUBSURF')
    sub.levels = sub.render_levels = 1
    tuft.modifiers.move(1, 0)
    return o, tuft


def fountain_pen(name):
    """キャップをした万年筆（黒い樹脂、金のクリップと帯）。原点が尻、+Z がキャップの先"""
    L_ = 0.14
    rings = [(0.0, 0.0, 0), (0.0, 0.0035, 0), (0.0012, 0.0045, 0), (0.004, 0.0052, 0), (0.07, 0.0058, 0), (0.072, 0.0059, 1), (0.0745, 0.0059, 1),
             (0.0745, 0.006, 0), (0.125, 0.0062, 0), (0.1265, 0.0063, 1), (0.1285, 0.0063, 1), (0.1285, 0.006, 0), (0.135, 0.0058, 0),
             (0.1385, 0.0047, 0), (L_, 0.0032, 0), (L_, 0.0, 0)]
    o = loft(name, rings, ['resin', 'gold'], seg=48)
    # クリップ（キャップの先から下へ）
    bm = bmesh.new()
    pts = [(0.0062, 0.133), (0.0074, 0.128), (0.0078, 0.11), (0.0076, 0.092), (0.0068, 0.088)]
    w = 0.0014
    rows = []
    for x, z in pts:
        rows.append([bm.verts.new((x, -w, z)), bm.verts.new((x, w, z)), bm.verts.new((x + 0.0009, w, z)), bm.verts.new((x + 0.0009, -w, z))])
    for a, b in zip(rows, rows[1:]):
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(rows[0][::-1])
    bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    clip = from_bm(name + '_clip', bm)
    clip.data.materials.append(PM['gold'])
    return o, [clip]


def place_in(o, parent, base, direction, spin=0.0):
    """部品（+Z が長さ方向）を、Blender の座標の base から direction へ向けて置く（親の中の座標）"""
    d = Vector(direction).normalized()
    q = Vector((0, 0, 1)).rotation_difference(d)
    o.parent = parent
    o.matrix_parent_inverse = Matrix.Identity(4)
    o.matrix_basis = Matrix.Translation(Vector(base)) @ q.to_matrix().to_4x4() @ Matrix.Rotation(spin, 4, 'Z')
    IN.objects.link(o)
    return o


# ---------------- 画家の作業台 ----------------
# 机の右半分を絵を描く場所にする: 木のパレット（絵の具の山と混ぜた跡）、筆洗いのホーローカップ（濁った水と、
# 穂先を水に沈めて縁にもたせた筆 1 本）、寝かせて置いた筆、絵の具のチューブ、絵の具を拭いた布。
# 天板には絵の具の飛び・筆を拭った跡・カップの輪じみ・鉛筆の擦れを、質感（ノード）で描く。
# 机の上に置く物は desk_props の子にする。desk_props の中の座標は Blender の向き（x 右・y 奥・z 上）で、
# 原点は天板の中央の上面。three の (x, z) は (x, -(z + 1.55)) になる。
from mathutils import noise as mnoise

props = node('desk_props', pos=(0, TOP, -1.55))


def dz(z3):
    return -(z3 + 1.55)


def on_table(o, x3, z3, h=0.0, yaw=0.0, parent=None):
    """台の上（parent の中）に置く。yaw は上から見た回り（ラジアン）"""
    o.parent = parent or props
    o.matrix_parent_inverse = Matrix.Identity(4)
    o.matrix_basis = Matrix.Translation(Vector((x3, dz(z3) if parent is None else z3, h))) @ Matrix.Rotation(yaw, 4, 'Z')
    if o.name not in IN.objects:
        IN.objects.link(o)
    return o


def shade_smooth(o):
    for poly in o.data.polygons:
        poly.use_smooth = True


# ---- 汚れ（絵の具の飛び・擦れ・輪じみ）を質感に足す ----
def add_mess(m, frame, layers, top_only=True, bump_dist=0.0004, paint_rough=0.3):
    """m の色・つや・凹凸に汚れを重ねる。座標は frame（空のオブジェクト）の中の位置（メートル）"""
    nt = m.node_tree
    L = nt.links
    p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')

    def N(kind, **kw):
        n = nt.nodes.new(kind)
        # 種類の設定（4D など）を先に。入力（W など）はそのあとでないと現れない
        for k, v in sorted(kw.items(), key=lambda kv: kv[0].startswith('i_')):
            if k.startswith('i_'):
                key = k[2:].replace('__', ' ')
                n.inputs[int(key) if key.isdigit() else key].default_value = v
            else:
                setattr(n, k, v)
        return n

    def src(inp, kind):
        if inp.links:
            return inp.links[0].from_socket
        if kind == 'rgb':
            n = N('ShaderNodeRGB')
            n.outputs[0].default_value = inp.default_value
        else:
            n = N('ShaderNodeValue')
            n.outputs[0].default_value = inp.default_value
        return n.outputs[0]

    def math_(op, a, b=None, clamp=False):
        n = N('ShaderNodeMath', operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]

    def mrange(v, a, b, c=0.0, d=1.0):
        n = N('ShaderNodeMapRange', i_From__Min=a, i_From__Max=b, i_To__Min=c, i_To__Max=d)
        L.new(v, n.inputs['Value'])
        return n.outputs['Result']

    col = src(p.inputs['Base Color'], 'rgb')
    rough = src(p.inputs['Roughness'], 'val')
    nrm = p.inputs['Normal'].links[0].from_socket if p.inputs['Normal'].links else None
    tc = N('ShaderNodeTexCoord', object=frame)
    sp = N('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sp.inputs[0])
    co = N('ShaderNodeCombineXYZ')
    L.new(sp.outputs['X'], co.inputs[0])
    L.new(sp.outputs['Y'], co.inputs[1])
    co = co.outputs[0]
    if top_only:
        tn = N('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Normal'], tn.inputs[0])
        top = mrange(tn.outputs['Z'], 0.8, 0.95)
    else:
        top = None

    def region(spots):
        """(x, y, 半径, 濃さ) の円の和。縁はぼかす"""
        acc = None
        for cx, cy, r, w in spots:
            d = N('ShaderNodeVectorMath', operation='DISTANCE')
            L.new(co, d.inputs[0])
            d.inputs[1].default_value = (cx, cy, 0)
            f = mrange(d.outputs['Value'], r * 0.35, r, w, 0.0)
            acc = f if acc is None else math_('MAXIMUM', acc, f)
        return acc

    def ramp_colors(fac, colors):
        r = N('ShaderNodeValToRGB')
        r.color_ramp.interpolation = 'CONSTANT'
        els = r.color_ramp.elements
        n_ = len(colors)
        for i in range(1, n_ - 1):
            els.new(i / n_)
        els[-1].position = (n_ - 1) / n_
        for e, c in zip(els, colors):
            e.color = hexc(c)
        L.new(fac, r.inputs['Fac'])
        return r.outputs['Color']

    gloss = None
    relief = None
    for ly in layers:
        k = ly['kind']
        reg = region(ly['spots']) if ly.get('spots') else None
        color = None
        if k == 'splat':
            # 絵の具の飛び: ボロノイの点のうち一部を、形をゆがませた丸い粒にする
            S = ly['scale']
            nz = N('ShaderNodeTexNoise', i_Scale=S * 2.2, i_Detail=3.0)
            L.new(co, nz.inputs['Vector'])
            off = N('ShaderNodeVectorMath', operation='SUBTRACT')
            L.new(nz.outputs['Color'], off.inputs[0])
            off.inputs[1].default_value = (0.5, 0.5, 0.5)
            sc = N('ShaderNodeVectorMath', operation='SCALE')
            L.new(off.outputs[0], sc.inputs[0])
            sc.inputs['Scale'].default_value = ly.get('warp', 0.45) / S
            ad = N('ShaderNodeVectorMath', operation='ADD')
            L.new(co, ad.inputs[0])
            L.new(sc.outputs[0], ad.inputs[1])
            v = N('ShaderNodeTexVoronoi', voronoi_dimensions='4D', i_Scale=S, i_W=ly.get('seed', 0.0))
            L.new(ad.outputs[0], v.inputs['Vector'])
            cs = N('ShaderNodeSeparateColor')
            L.new(v.outputs['Color'], cs.inputs[0])
            nn = N('ShaderNodeMath', operation='MULTIPLY_ADD')
            L.new(cs.outputs['Blue'], nn.inputs[0])
            nn.inputs[1].default_value = ly['size'] * 0.8
            nn.inputs[2].default_value = ly['size'] * 0.2
            edge = math_('SUBTRACT', nn.outputs[0], v.outputs['Distance'])
            dot = mrange(edge, 0.0, 0.004)
            keep = math_('LESS_THAN', cs.outputs['Green'], ly['density'])
            mask = math_('MULTIPLY', dot, keep)
            color = ramp_colors(cs.outputs['Red'], ly['colors'])
        elif k == 'smear':
            # 筆を拭った跡・乾いた筆の擦れ: 細長く伸ばした模様に、毛の筋を重ねる
            mp = N('ShaderNodeMapping')
            mp.inputs['Rotation'].default_value = (0, 0, ly['angle'])
            L.new(co, mp.inputs['Vector'])
            mp2 = N('ShaderNodeMapping')
            mp2.inputs['Scale'].default_value = ly['stretch']
            L.new(mp.outputs[0], mp2.inputs['Vector'])
            nz = N('ShaderNodeTexNoise', i_Scale=1.0, i_Detail=6.0, i_Roughness=0.55, i_W=ly.get('seed', 0.0), noise_dimensions='4D')
            L.new(mp2.outputs[0], nz.inputs['Vector'])
            base = mrange(nz.outputs['Fac'], ly['thr'], ly['thr'] + ly.get('soft', 0.03))
            mp3 = N('ShaderNodeMapping')
            mp3.inputs['Scale'].default_value = (2.0, 500.0, 1.0)
            L.new(mp.outputs[0], mp3.inputs['Vector'])
            br = N('ShaderNodeTexNoise', i_Scale=1.0, i_Detail=2.0)
            L.new(mp3.outputs[0], br.inputs['Vector'])
            bristle = mrange(br.outputs['Fac'], 0.35, 0.6, 0.35, 1.0)
            mask = math_('MULTIPLY', base, bristle)
            if len(ly['colors']) > 1:
                cn = N('ShaderNodeTexNoise', i_Scale=3.0, i_Detail=1.0)
                L.new(co, cn.inputs['Vector'])
                color = ramp_colors(cn.outputs['Fac'], ly['colors'])
            else:
                rgb = N('ShaderNodeRGB')
                rgb.outputs[0].default_value = hexc(ly['colors'][0])
                color = rgb.outputs[0]
        elif k == 'blot':
            # 柔らかいしみ（布の絵の具・鉛筆の粉の擦れ・手垢）
            mp = N('ShaderNodeMapping')
            mp.inputs['Rotation'].default_value = (0, 0, ly.get('angle', 0.0))
            mp.inputs['Scale'].default_value = ly.get('stretch', (1, 1, 1))
            L.new(co, mp.inputs['Vector'])
            nz = N('ShaderNodeTexNoise', i_Scale=ly['scale'], i_Detail=8.0, i_Roughness=0.6, i_W=ly.get('seed', 0.0), noise_dimensions='4D')
            L.new(mp.outputs[0], nz.inputs['Vector'])
            mask = mrange(nz.outputs['Fac'], ly['thr'], ly['thr'] + ly.get('soft', 0.12))
            if len(ly['colors']) > 1:
                cn = N('ShaderNodeTexNoise', i_Scale=ly['scale'] * 0.5, i_Detail=1.0, i_W=ly.get('seed', 0.0) + 3.0, noise_dimensions='4D')
                L.new(co, cn.inputs['Vector'])
                color = ramp_colors(cn.outputs['Fac'], ly['colors'])
            else:
                rgb = N('ShaderNodeRGB')
                rgb.outputs[0].default_value = hexc(ly['colors'][0])
                color = rgb.outputs[0]
        elif k == 'ring':
            # 濡れたカップの輪じみ: 中心からの距離が半径のところの細い輪（ところどころ途切れる）
            d = N('ShaderNodeVectorMath', operation='DISTANCE')
            L.new(co, d.inputs[0])
            d.inputs[1].default_value = (ly['c'][0], ly['c'][1], 0)
            a = math_('ABSOLUTE', math_('SUBTRACT', d.outputs['Value'], ly['r']))
            ring = mrange(a, 0.0, ly['w'], 1.0, 0.0)
            nz = N('ShaderNodeTexNoise', i_Scale=60.0, i_Detail=3.0)
            L.new(co, nz.inputs['Vector'])
            mask = math_('MULTIPLY', ring, mrange(nz.outputs['Fac'], 0.35, 0.6))
            rgb = N('ShaderNodeRGB')
            rgb.outputs[0].default_value = hexc(ly['colors'][0])
            color = rgb.outputs[0]
        if reg is not None:
            mask = math_('MULTIPLY', mask, reg)
        if top is not None:
            mask = math_('MULTIPLY', mask, top)
        mask = math_('MULTIPLY', mask, ly.get('opacity', 1.0), clamp=True)
        mx = N('ShaderNodeMix', data_type='RGBA', blend_type=ly.get('blend', 'MIX'))
        L.new(mask, mx.inputs['Factor'])
        L.new(col, mx.inputs['A'])
        L.new(color, mx.inputs['B'])
        col = mx.outputs['Result']
        if ly.get('paint'):
            gloss = mask if gloss is None else math_('MAXIMUM', gloss, mask)
            h = math_('MULTIPLY', mask, ly.get('relief', 1.0))
            relief = h if relief is None else math_('MAXIMUM', relief, h)
    L.new(col, p.inputs['Base Color'])
    if gloss is not None:
        rm = N('ShaderNodeMix', data_type='FLOAT')
        L.new(gloss, rm.inputs['Factor'])
        L.new(rough, rm.inputs[2])
        rm.inputs[3].default_value = paint_rough
        L.new(rm.outputs[0], p.inputs['Roughness'])
    if relief is not None:
        bump = N('ShaderNodeBump', i_Strength=1.0, i_Distance=bump_dist)
        L.new(relief, bump.inputs['Height'])
        if nrm is not None:
            L.new(nrm, bump.inputs['Normal'])
        L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


# 絵の具の色（どれも部屋の色に合わせて少しくすませる）
PAINT = dict(white=0xf3f0e8, terra=0xc2714f, sage=0x8fa086, ochre=0xd1a04a, ultra=0x3d4f86, umber=0x5c4231, rose=0xd99a86, black=0x2b2a28)
MIX = dict(sage_w=0xc4ccb8, terra_w=0xe6bba6, ultra_w=0x9aa6c6, ochre_w=0xead0a0, gray=0x8f8c84, olive=0x7d7a4e)


def paint_mat(name, color, rough=0.26):
    m, nt, p, L, N = mat_nodes(name)
    p.inputs['Base Color'].default_value = hexc(color)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = 0.55
    p.inputs['Coat Weight'].default_value = 0.25
    p.inputs['Coat Roughness'].default_value = 0.2
    n = N('ShaderNodeTexNoise', i_Scale=500.0, i_Detail=3.0)
    bump = N('ShaderNodeBump', i_Strength=0.15, i_Distance=0.0003)
    L.new(n.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


PAINT_M = {k: paint_mat(f'paint_{k}', c) for k, c in {**PAINT, **MIX}.items()}

# ---- 天板の汚れ ----
# 机の右（パレット・筆洗いのまわり）ほど濃く、左（紙・鉛筆のまわり）は鉛筆の粉の擦れ
PAL = (0.56, -1.42)   # パレットの中心（three の x, z）
CUP = (0.74, -1.84)   # 筆洗いカップ
RAG = (0.8, -1.65)    # 布
cupL = (CUP[0], dz(CUP[1]))
palL = (PAL[0], dz(PAL[1]))
add_mess(M['oak_top'], props, [
    # 全体のくすみ（手と道具の擦れ）
    dict(kind='blot', scale=3.5, thr=0.45, soft=0.25, colors=[0x9c8164], opacity=0.35, blend='MULTIPLY'),
    # 鉛筆・木炭の粉の擦れ（紙のまわり）
    dict(kind='blot', scale=9.0, thr=0.47, soft=0.14, colors=[0x77726b], opacity=0.55, stretch=(1.0, 2.6, 1.0), angle=0.3,
         spots=[(0.0, dz(-1.28), 0.55, 1.0), (-0.56, dz(-1.48), 0.35, 0.8)], seed=2.0),
    # 筆を拭った跡（パレットの手前と右）
    dict(kind='smear', angle=0.25, stretch=(9.0, 70.0, 1.0), thr=0.56, colors=[PAINT['sage'], MIX['sage_w']], opacity=0.85,
         spots=[(0.44, dz(-1.2), 0.11, 1.0)], seed=1.0, paint=True, relief=0.3),
    dict(kind='smear', angle=-0.5, stretch=(7.0, 60.0, 1.0), thr=0.56, colors=[PAINT['terra'], MIX['terra_w']], opacity=0.85,
         spots=[(0.83, dz(-1.3), 0.1, 1.0)], seed=4.0, paint=True, relief=0.3),
    dict(kind='smear', angle=0.05, stretch=(6.0, 60.0, 1.0), thr=0.56, colors=[PAINT['sage'], MIX['olive']], opacity=0.8,
         spots=[(0.12, dz(-1.17), 0.1, 1.0), (-0.45, dz(-1.22), 0.09, 1.0)], seed=12.0, paint=True, relief=0.3),
    dict(kind='smear', angle=1.2, stretch=(8.0, 70.0, 1.0), thr=0.57, colors=[PAINT['ultra'], MIX['ultra_w']], opacity=0.8,
         spots=[(0.22, dz(-1.62), 0.08, 1.0)], seed=7.0, paint=True, relief=0.3),
    # 絵の具の飛び（大きめの粒）
    # 乾いた絵の具のたまり（大きめのしみ）
    dict(kind='splat', scale=14.0, size=0.24, density=0.45, warp=0.8, colors=[PAINT['sage'], MIX['terra_w'], PAINT['ochre'], PAINT['ultra'], MIX['gray'], PAINT['terra']],
         spots=[(palL[0], palL[1], 0.36, 1.0), (cupL[0], cupL[1], 0.2, 1.0), (-0.45, dz(-1.25), 0.2, 0.8)], seed=11.0, paint=True, relief=0.8, opacity=0.95),
    dict(kind='splat', scale=30.0, size=0.34, density=0.3, colors=[PAINT['terra'], PAINT['sage'], PAINT['ochre'], PAINT['ultra'], PAINT['white'], MIX['sage_w']],
         spots=[(palL[0], palL[1], 0.5, 1.0), (cupL[0], cupL[1], 0.25, 1.0), (0.1, dz(-1.6), 0.45, 0.8), (-0.4, dz(-1.2), 0.3, 0.7)], seed=3.0, paint=True, relief=1.0),
    # 細かいしぶき
    dict(kind='splat', scale=120.0, size=0.28, density=0.16, colors=[PAINT['terra'], PAINT['sage'], PAINT['ultra'], PAINT['umber'], PAINT['ochre']],
         spots=[(palL[0], palL[1], 0.5, 1.0), (cupL[0], cupL[1], 0.25, 1.0), (-0.2, dz(-1.5), 0.5, 0.5)], seed=9.0, paint=True, relief=0.6),
    # 筆洗いカップの輪じみ（今の場所と、少しずらした前の場所）
    dict(kind='ring', c=(cupL[0] - 0.07, cupL[1] + 0.05), r=0.044, w=0.0025, colors=[0x6e6a5c], opacity=0.55),
    dict(kind='ring', c=(cupL[0] - 0.16, cupL[1] - 0.02), r=0.044, w=0.002, colors=[0x7a6f62], opacity=0.4),
    dict(kind='ring', c=(-0.25, dz(-1.82)), r=0.044, w=0.002, colors=[0x7a6f62], opacity=0.3),
], top_only=True)

# ---- パレット（薄い合板。親指の穴、くびれ。使い込んで縁と面に乾いた絵の具） ----
PW, PD, PT = 0.36, 0.26, 0.006


def palette_outline(n=160):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        r = 1.0 / ((abs(math.cos(t)) ** 2.4 + abs(math.sin(t)) ** 2.4) ** (1 / 2.4))
        # 親指の側（-x）にくびれ
        r *= 1 - 0.2 * math.exp(-((math.atan2(math.sin(t - math.pi * 0.92), math.cos(t - math.pi * 0.92))) / 0.32) ** 2)
        pts.append((PW / 2 * r * math.cos(t), PD / 2 * r * math.sin(t)))
    return pts


bm = bmesh.new()
vs = [bm.verts.new((x, y, 0)) for x, y in palette_outline()]
f = bm.faces.new(vs)
ext = bmesh.ops.extrude_face_region(bm, geom=[f])
bmesh.ops.translate(bm, verts=[e for e in ext['geom'] if isinstance(e, bmesh.types.BMVert)], vec=(0, 0, PT))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
pal = from_bm('palette', bm)
# 机（明るいオーク）と見分けやすいよう、濃いウォールナット色にする
pal.data.materials.append(oak_mat('in_palette', tint=0.13, warm=0.2))
on_table(pal, PAL[0], PAL[1], 0.0, yaw=0.32)
# 親指の穴
hole_bm = bmesh.new()
bmesh.ops.create_cone(hole_bm, cap_ends=True, segments=48, radius1=0.017, radius2=0.017, depth=0.05)
hole = from_bm('palette_hole', hole_bm)
hole.location = (-PW / 2 + 0.06, 0.035, 0)
hole.parent = pal
IN.objects.link(hole)
hole.hide_render = True
bo = pal.modifiers.new('hole', 'BOOLEAN')
bo.operation = 'DIFFERENCE'
bo.object = hole
bo.solver = 'EXACT'
bv = pal.modifiers.new('bevel', 'BEVEL')
bv.width = 0.0018
bv.segments = 3
bv.limit_method = 'ANGLE'
bv.harden_normals = True
shade_smooth(pal)
# パレットの面の乾いた絵の具（座標はパレットの中）
pal_frame = pal
add_mess(pal.data.materials[0], pal, [
    dict(kind='blot', scale=14.0, thr=0.52, soft=0.06, colors=[MIX['sage_w'], MIX['terra_w'], MIX['ochre_w'], MIX['gray'], MIX['ultra_w'], MIX['olive']],
         opacity=0.55, seed=5.0, paint=True, relief=0.4),
    dict(kind='smear', angle=0.6, stretch=(6.0, 50.0, 1.0), thr=0.58, colors=[PAINT['terra'], MIX['gray'], PAINT['sage']], opacity=0.6, seed=2.0, paint=True, relief=0.4),
    dict(kind='splat', scale=90.0, size=0.25, density=0.18, colors=[PAINT['terra'], PAINT['sage'], PAINT['ultra'], PAINT['ochre'], PAINT['white']], seed=6.0, paint=True),
], top_only=True, bump_dist=0.0005)


def blob(name, r, h, mat, seed, elong=1.0, peak=0.5, wob=0.22):
    """絞り出した絵の具の山。底は平ら、上に少しとがった巻き"""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=20, radius=1.0)
    rnd_ = random.Random(seed)
    o3 = Vector((rnd_.uniform(0, 50), rnd_.uniform(0, 50), rnd_.uniform(0, 50)))
    tw = rnd_.uniform(0, math.tau)
    for v in bm.verts:
        x, y, z = v.co
        z = max(z, 0.0)
        n = mnoise.noise(Vector((x * 1.6, y * 1.6, 0.0)) + o3)
        s = 1 + wob * n
        rr = math.hypot(x, y)
        # 渦（絞り出したときのねじれ）
        a = math.atan2(y, x) + 1.2 * z
        x2, y2 = rr * math.cos(a) * s, rr * math.sin(a) * s
        zz = z ** 0.8 * h * (1 + 0.15 * mnoise.noise(Vector((x * 3, y * 3, z * 2)) + o3))
        zz += peak * h * math.exp(-((x2 - 0.15 * math.cos(tw)) ** 2 + (y2 - 0.15 * math.sin(tw)) ** 2) / 0.05) * z
        v.co = (x2 * r * elong, y2 * r, zz)
    o = from_bm(name, bm)
    o.data.materials.append(mat)
    shade_smooth(o)
    return o


# 絵の具の山（パレットの縁に沿って）と、真ん中の混ぜた跡
blobs = [
    ('white', 0.016, 0.011, 0.11, 0.07, 1.2), ('ochre', 0.011, 0.008, 0.13, 0.025, 1.0), ('terra', 0.012, 0.009, 0.125, -0.03, 1.1),
    ('rose', 0.009, 0.006, 0.09, -0.075, 1.0), ('umber', 0.01, 0.007, 0.035, -0.1, 1.15), ('ultra', 0.011, 0.008, -0.03, -0.1, 1.0),
    ('sage', 0.012, 0.009, -0.09, -0.07, 1.1), ('black', 0.007, 0.005, 0.0, 0.1, 1.0),
]
for i, (c, r, h, x, y, el) in enumerate(blobs):
    b = blob(f'paint_blob{i}', r, h, PAINT_M[c], seed=i + 1, elong=el)
    on_table(b, x, y, PT - 0.0004, yaw=random.uniform(0, math.tau), parent=pal)
# 混ぜた跡（薄く広がった絵の具。ナイフで寄せた筋）
mixes = [('sage_w', 0.03, 0.0012, 0.02, 0.0, 1.8, 0.4), ('terra_w', 0.026, 0.001, -0.03, 0.04, 1.6, -0.3), ('ultra_w', 0.02, 0.0009, 0.05, -0.05, 1.7, 1.0),
         ('olive', 0.017, 0.0009, -0.04, -0.03, 1.4, 2.0), ('ochre_w', 0.014, 0.0008, 0.06, 0.04, 1.5, 0.2)]
for i, (c, r, h, x, y, el, yaw) in enumerate(mixes):
    b = blob(f'paint_mix{i}', r, h, PAINT_M[c], seed=20 + i, elong=el, peak=0.0, wob=0.4)
    on_table(b, x, y, PT - 0.0003, yaw=yaw, parent=pal)

# ---- 筆洗い（白いホーローのカップ、紺の縁。中に濁った水） ----
CH, CR = 0.085, 0.043
enamel, nt_, p_, L_, N_ = mat_nodes('enamel')
tc_ = N_('ShaderNodeTexCoord')
sp_ = N_('ShaderNodeSeparateXYZ')
L_.new(tc_.outputs['Object'], sp_.inputs[0])
lenxy = N_('ShaderNodeVectorMath', operation='LENGTH')
cxy = N_('ShaderNodeCombineXYZ')
L_.new(sp_.outputs['X'], cxy.inputs[0])
L_.new(sp_.outputs['Y'], cxy.inputs[1])
L_.new(cxy.outputs[0], lenxy.inputs[0])
rimm = N_('ShaderNodeMapRange', i_From__Min=CH - 0.0045, i_From__Max=CH - 0.0040)
L_.new(sp_.outputs['Z'], rimm.inputs['Value'])
c1 = N_('ShaderNodeMix', data_type='RGBA')
L_.new(rimm.outputs['Result'], c1.inputs['Factor'])
c1.inputs['A'].default_value = hexc(0xf2f0ea)
c1.inputs['B'].default_value = hexc(0x26324f)
# 内側の水の線より下は、絵の具の色水で染まっている
inner = N_('ShaderNodeMath', operation='LESS_THAN')
L_.new(lenxy.outputs['Value'], inner.inputs[0])
inner.inputs[1].default_value = CR - 0.0022
below = N_('ShaderNodeMapRange', i_From__Min=0.058, i_From__Max=0.05, i_To__Min=0.0, i_To__Max=0.8)
L_.new(sp_.outputs['Z'], below.inputs['Value'])
st_ = N_('ShaderNodeMath', operation='MULTIPLY')
L_.new(inner.outputs['Value'], st_.inputs[0])
L_.new(below.outputs['Result'], st_.inputs[1])
c2 = N_('ShaderNodeMix', data_type='RGBA')
L_.new(st_.outputs['Value'], c2.inputs['Factor'])
L_.new(c1.outputs['Result'], c2.inputs['A'])
c2.inputs['B'].default_value = hexc(0x8a8f78)
# 縁の欠け（黒い地金が見える）
vor_ = N_('ShaderNodeTexVoronoi', i_Scale=70.0)
L_.new(tc_.outputs['Object'], vor_.inputs['Vector'])
chip = N_('ShaderNodeMapRange', i_From__Min=0.09, i_From__Max=0.07)
L_.new(vor_.outputs['Distance'], chip.inputs['Value'])
gate_ = N_('ShaderNodeSeparateColor')
L_.new(vor_.outputs['Color'], gate_.inputs[0])
g2_ = N_('ShaderNodeMath', operation='GREATER_THAN')
L_.new(gate_.outputs['Red'], g2_.inputs[0])
g2_.inputs[1].default_value = 0.8
nearrim = N_('ShaderNodeMapRange', i_From__Min=CH - 0.012, i_From__Max=CH - 0.004)
L_.new(sp_.outputs['Z'], nearrim.inputs['Value'])
ch1 = N_('ShaderNodeMath', operation='MULTIPLY')
L_.new(chip.outputs['Result'], ch1.inputs[0])
L_.new(g2_.outputs['Value'], ch1.inputs[1])
ch2 = N_('ShaderNodeMath', operation='MULTIPLY')
L_.new(ch1.outputs['Value'], ch2.inputs[0])
L_.new(nearrim.outputs['Result'], ch2.inputs[1])
c3 = N_('ShaderNodeMix', data_type='RGBA')
L_.new(ch2.outputs['Value'], c3.inputs['Factor'])
L_.new(c2.outputs['Result'], c3.inputs['A'])
c3.inputs['B'].default_value = hexc(0x1d1d1f)
L_.new(c3.outputs['Result'], p_.inputs['Base Color'])
p_.inputs['Roughness'].default_value = 0.12
p_.inputs['Coat Weight'].default_value = 0.6
p_.inputs['Coat Roughness'].default_value = 0.05
nz_ = N_('ShaderNodeTexNoise', i_Scale=30.0, i_Detail=4.0)
bp_ = N_('ShaderNodeBump', i_Strength=0.08, i_Distance=0.001)
L_.new(nz_.outputs['Fac'], bp_.inputs['Height'])
L_.new(bp_.outputs['Normal'], p_.inputs['Normal'])
PM['enamel'] = enamel

rings = [(0.0, 0.0, 0), (0.0, CR - 0.004, 0), (0.0015, CR - 0.0012, 0), (0.004, CR, 0), (CH - 0.003, CR + 0.0004, 0),
         (CH - 0.0012, CR + 0.0016, 0), (CH, CR + 0.0006, 0), (CH - 0.0004, CR - 0.0012, 0), (CH - 0.002, CR - 0.0016, 0),
         (0.006, CR - 0.0016, 0), (0.0035, CR - 0.004, 0), (0.0032, 0.0, 0)]
cupo = loft('wash_cup', rings, ['enamel'], seg=96, cap0=False, cap1=False)
on_table(cupo, CUP[0], CUP[1], 0.0, yaw=0.4)
# 取っ手（輪を半分に切った形）
bm = bmesh.new()
HR, hr = 0.021, 0.0034
segs, rs = 40, 16
ring_vs = []
for i in range(segs + 1):
    a = -1.75 + 3.5 * i / segs
    cx_, cz_ = HR * math.cos(a), HR * math.sin(a)
    row = []
    for j in range(rs):
        b_ = 2 * math.pi * j / rs
        rr = HR + hr * math.cos(b_) * 1.25
        row.append(bm.verts.new((rr * math.cos(a), hr * math.sin(b_) * 0.85, rr * math.sin(a))))
    ring_vs.append(row)
for a_, b_ in zip(ring_vs, ring_vs[1:]):
    for j in range(rs):
        k_ = (j + 1) % rs
        bm.faces.new((a_[j], a_[k_], b_[k_], b_[j])).smooth = True
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
hd = from_bm('wash_cup_handle', bm)
hd.data.materials.append(PM['enamel'])
hd.parent = cupo
hd.matrix_parent_inverse = Matrix.Identity(4)
hd.matrix_basis = Matrix.Translation((CR + 0.004, 0, CH * 0.52))
IN.objects.link(hd)
# 濁った水（絵の具を洗った色）。ほとんど鏡のような面に、ごく小さなさざ波
water, nt_, p_, L_, N_ = mat_nodes('wash_water')
p_.inputs['Base Color'].default_value = hexc(0x6d7462)
p_.inputs['Roughness'].default_value = 0.03
p_.inputs['Specular IOR Level'].default_value = 0.5
p_.inputs['Coat Weight'].default_value = 0.0
nz_ = N_('ShaderNodeTexNoise', i_Scale=120.0, i_Detail=2.0)
bp_ = N_('ShaderNodeBump', i_Strength=0.05, i_Distance=0.0006)
L_.new(nz_.outputs['Fac'], bp_.inputs['Height'])
L_.new(bp_.outputs['Normal'], p_.inputs['Normal'])
bm = bmesh.new()
bmesh.ops.create_circle(bm, cap_ends=True, segments=96, radius=CR - 0.0014)
wtr = from_bm('wash_water', bm)
wtr.data.materials.append(water)
wtr.parent = cupo
wtr.matrix_parent_inverse = Matrix.Identity(4)
wtr.matrix_basis = Matrix.Translation((0, 0, 0.056))
IN.objects.link(wtr)

# 筆洗いに沈めた筆: 穂先を水の底へ、柄を縁にもたせる
WB_L = 0.24
tip = Vector((0.012, -0.006, 0.006))  # カップの中（カップの原点は底の中心）
lean = Vector((-0.55, 0.35, 1.0)).normalized()
hb, tb_ = paintbrush('wash_brush', WB_L, 'handle_red', 'hair_terra', 'round', 1.0)
place_in(hb, cupo, tip + lean * WB_L, -lean, 0.4)
place_in(tb_, cupo, tip + lean * WB_L, -lean, 0.4)

# ---- 寝かせて置いた筆（柄の太いところが机に触れる高さ） ----
def lay_brush(name, L_, handle, hair, kind, size, x3, z3, yaw, h0=0.0, parent=None):
    holder = bpy.data.objects.new(name, None)
    on_table(holder, x3, z3, h0, yaw=yaw, parent=parent)
    h, t = paintbrush(name + '_body', L_, handle, hair, kind, size)
    r = 0.0037 * size
    place_in(h, holder, (-L_ / 2, 0, r), (1, 0, 0))
    place_in(t, holder, (-L_ / 2, 0, r), (1, 0, 0))
    return holder


lay_brush('desk_brush_a', 0.23, 'handle_wood', 'hair_sage', 'round', 0.95, 0.52, -1.19, 0.1)
lay_brush('desk_brush_b', 0.205, 'handle_red', 'hair_light', 'flat', 1.15, 0.55, -1.217, 0.02)
lay_brush('desk_brush_c', 0.19, 'handle_wood', 'hair_ultra', 'round', 0.8, 0.18, -1.74, 2.4)
# パレットの上に 1 本（パレットの座標で）
lay_brush('pal_brush', 0.2, 'handle_red', 'hair_terra', 'flat', 1.0, -0.005, 0.045, -0.25, h0=PT, parent=pal)


# ---- 絵の具のチューブ（使いかけ。お尻を折って平らにつぶしてある） ----
def tube_mat(name, color):
    m, nt, p, L, N = mat_nodes(name)
    tc = N('ShaderNodeTexCoord')
    sp = N('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sp.inputs[0])
    lab = N('ShaderNodeMapRange', i_From__Min=0.028, i_From__Max=0.029)
    L.new(sp.outputs['X'], lab.inputs['Value'])
    lab2 = N('ShaderNodeMapRange', i_From__Min=0.082, i_From__Max=0.081)
    L.new(sp.outputs['X'], lab2.inputs['Value'])
    lb = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(lab.outputs['Result'], lb.inputs[0])
    L.new(lab2.outputs['Result'], lb.inputs[1])
    # ラベル: 色の帯と、白い地に細い文字の線
    band = N('ShaderNodeMapRange', i_From__Min=0.06, i_From__Max=0.061)
    L.new(sp.outputs['X'], band.inputs['Value'])
    c1 = N('ShaderNodeMix', data_type='RGBA')
    L.new(band.outputs['Result'], c1.inputs['Factor'])
    c1.inputs['A'].default_value = hexc(0xf1ede4)
    c1.inputs['B'].default_value = hexc(color)
    wv = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='X', i_Scale=500.0)
    L.new(tc.outputs['Object'], wv.inputs['Vector'])
    txt = N('ShaderNodeMath', operation='GREATER_THAN')
    L.new(wv.outputs['Fac'], txt.inputs[0])
    txt.inputs[1].default_value = 0.8
    zone = N('ShaderNodeMapRange', i_From__Min=0.035, i_From__Max=0.036)
    L.new(sp.outputs['X'], zone.inputs['Value'])
    zone2 = N('ShaderNodeMapRange', i_From__Min=0.05, i_From__Max=0.049)
    L.new(sp.outputs['X'], zone2.inputs['Value'])
    zl = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(zone.outputs['Result'], zl.inputs[0])
    L.new(zone2.outputs['Result'], zl.inputs[1])
    zz = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(zl.outputs['Value'], zz.inputs[0])
    L.new(txt.outputs['Value'], zz.inputs[1])
    up = N('ShaderNodeMath', operation='GREATER_THAN')
    L.new(sp.outputs['Z'], up.inputs[0])
    up.inputs[1].default_value = 0.008
    zz2 = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(zz.outputs['Value'], zz2.inputs[0])
    L.new(up.outputs['Value'], zz2.inputs[1])
    c2 = N('ShaderNodeMix', data_type='RGBA')
    L.new(zz2.outputs['Value'], c2.inputs['Factor'])
    L.new(c1.outputs['Result'], c2.inputs['A'])
    c2.inputs['B'].default_value = hexc(0x3a3a3a)
    c3 = N('ShaderNodeMix', data_type='RGBA')
    L.new(lb.outputs['Value'], c3.inputs['Factor'])
    c3.inputs['A'].default_value = hexc(0xbdbdbb)  # アルミの地
    L.new(c2.outputs['Result'], c3.inputs['B'])
    L.new(c3.outputs['Result'], p.inputs['Base Color'])
    met = N('ShaderNodeMath', operation='SUBTRACT')
    met.inputs[0].default_value = 1.0
    L.new(lb.outputs['Value'], met.inputs[1])
    L.new(met.outputs['Value'], p.inputs['Metallic'])
    rr = N('ShaderNodeMapRange', i_To__Min=0.3, i_To__Max=0.45)
    L.new(lb.outputs['Value'], rr.inputs['Value'])
    L.new(rr.outputs['Result'], p.inputs['Roughness'])
    # 折り目のしわ（お尻の平らなところに細い筋）
    cr = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='X', i_Scale=250.0, i_Distortion=1.0)
    L.new(tc.outputs['Object'], cr.inputs['Vector'])
    crz = N('ShaderNodeMapRange', i_From__Min=0.012, i_From__Max=0.01)
    L.new(sp.outputs['X'], crz.inputs['Value'])
    crm = N('ShaderNodeMath', operation='MULTIPLY')
    L.new(cr.outputs['Fac'], crm.inputs[0])
    L.new(crz.outputs['Result'], crm.inputs[1])
    dn = N('ShaderNodeTexNoise', i_Scale=150.0, i_Detail=4.0)
    L.new(tc.outputs['Object'], dn.inputs['Vector'])
    hh = N('ShaderNodeMath', operation='MULTIPLY_ADD', i_1=0.3)
    L.new(dn.outputs['Fac'], hh.inputs[0])
    L.new(crm.outputs['Value'], hh.inputs[2])
    bp = N('ShaderNodeBump', i_Strength=0.35, i_Distance=0.0006)
    L.new(hh.outputs['Value'], bp.inputs['Height'])
    L.new(bp.outputs['Normal'], p.inputs['Normal'])
    return m


cap_m = lacquer('tube_cap', 0x1f1f1f, 0.35, 0.2)


def paint_tube(name, color, squeeze=0.0, seed=0):
    """x がお尻（0）→ 口、z が上、底が z=0。断面は楕円（a: 横、b: 高さの半分）"""
    rnd_ = random.Random(seed)
    TL, B0, A0 = 0.098, 0.0082, 0.0098

    def sm(t):
        t = max(0.0, min(1.0, t))
        return t * t * (3 - 2 * t)
    prof = []
    for i in range(60):
        x = TL * i / 59
        if x < 0.012:
            a, b = 0.0128, 0.0007
        elif x < 0.04 + squeeze:
            u = sm((x - 0.012) / (0.028 + squeeze))
            a, b = 0.0128 + (A0 - 0.0128) * u, 0.0007 + (B0 * (1 - 0.25 * squeeze / 0.03) - 0.0007) * u
        elif x < 0.086:
            a, b = A0, B0 * (1 - 0.25 * squeeze / 0.03)
        else:
            u = sm((x - 0.086) / 0.008)
            a, b = A0 + (0.0052 - A0) * u, B0 + (0.0052 - B0) * u
        prof.append((x, a, b, 0))
    prof.append((TL + 0.0002, 0.0058, 0.0058, 1))
    prof.append((TL + 0.016, 0.0058, 0.0058, 1))
    prof.append((TL + 0.0162, 0.0, 0.0, 1))
    Bc = prof[45][2]
    bm = bmesh.new()
    seg = 40
    rows = []
    for x, a, b, mi in prof:
        zc = b if x < 0.086 else Bc
        row = []
        for j in range(seg):
            t = 2 * math.pi * j / seg
            dn = 1 + 0.05 * mnoise.noise(Vector((x * 60, math.cos(t) * 2, math.sin(t) * 2 + seed)))
            row.append(bm.verts.new((x, a * math.cos(t) * dn, zc + b * math.sin(t) * dn)))
        rows.append((row, mi))
    for (ra, _), (rb, mi) in zip(rows, rows[1:]):
        for j in range(seg):
            k_ = (j + 1) % seg
            f = bm.faces.new((ra[j], ra[k_], rb[k_], rb[j]))
            f.material_index = mi
            f.smooth = True
    bm.faces.new(rows[0][0][::-1]).material_index = 0
    bm.faces.new(rows[-1][0]).material_index = 1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = from_bm(name, bm)
    o.data.materials.append(tube_mat(name + '_mat', color))
    o.data.materials.append(cap_m)
    return o


for i, (c, x3, z3, yaw, sq) in enumerate([(PAINT['terra'], 0.36, -1.66, 2.9, 0.02), (PAINT['ultra'], 0.4, -1.75, 2.5, 0.0),
                                           (PAINT['ochre'], 0.84, -1.36, -1.9, 0.03)]):
    on_table(paint_tube(f'paint_tube{i}', c, sq, seed=i), x3, z3, 0.0, yaw=yaw)

# ---- 絵の具を拭いた布（四つにたたんだ綿の布。ゆるく波打ち、縁は丸い） ----
GW, GD, GN = 0.17, 0.14, 56
bm = bmesh.new()
grid = []
for j in range(GN + 1):
    row = []
    for i in range(GN + 1):
        u, v = i / GN, j / GN
        x, y = (u - 0.5) * GW, (v - 0.5) * GD
        p3 = Vector((x * 9, y * 9, 0.3))
        # 重ねた布の厚み（4 枚分）に、ゆるいふくらみと、ところどころのしわ
        ridge = (1 - abs(mnoise.noise(p3 * 1.4 + Vector((3, 8, 0))))) ** 6
        h = 0.0035 + 0.0022 * (mnoise.noise(p3 * 0.7) + 0.5) + 0.0025 * ridge
        edge = min(u, 1 - u, v, 1 - v)
        h = 0.0008 + (h - 0.0008) * min(1.0, edge / 0.05) ** 0.5
        x += 0.003 * mnoise.noise(Vector((u * 5, v * 5, 2.0)))
        y += 0.003 * mnoise.noise(Vector((u * 5, v * 5, 7.0)))
        row.append(bm.verts.new((x, y, h)))
    grid.append(row)
for j in range(GN):
    for i in range(GN):
        f = bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
        f.smooth = True
rag = from_bm('rag', bm)
rag_m = pbr('in_rag', 'rough_linen', 9.0, hexc(0xd8d1c2), 0.85, rough=0.95, normal=1.5, spec=0.2)
rag.data.materials.append(rag_m)
sol = rag.modifiers.new('solid', 'SOLIDIFY')
sol.thickness = 0.0008
on_table(rag, RAG[0], RAG[1], 0.0, yaw=0.3)
add_mess(rag_m, rag, [
    dict(kind='smear', angle=0.4, stretch=(14.0, 60.0, 1.0), thr=0.49, colors=[PAINT['terra'], MIX['gray'], PAINT['sage'], MIX['ochre_w']], opacity=1.0, seed=1.0),
    dict(kind='blot', scale=30.0, thr=0.56, soft=0.1, colors=[PAINT['umber'], MIX['ultra_w'], PAINT['sage']], opacity=0.6, seed=8.0),
], top_only=False)

# ---- 鉛筆 1 本（紙の右に転がしてある） ----
pc = bpy.data.objects.new('desk_pencil', None)
on_table(pc, 0.05, -1.56, 0.0, yaw=0.12)
place_in(pencil('desk_pencil_body', 0.165, 'pgreen', rot0=math.pi / 6, eraser=True), pc, (-0.08, 0, 0.0033), (1, 0, 0), 0.0)


# インク瓶: 角の丸い四角いガラス瓶（中は黒いインク）、紙のラベル、細かい刻みのある黒いキャップ
def squircle(R, n=5.0):
    return lambda t: R / ((abs(math.cos(t)) ** n + abs(math.sin(t)) ** n) ** (1 / n))


ink = node('ink', pos=(0.52, 0.76, -1.87), rot=(0, 0.35, 0))
rings = [(0.0, 0.0, 0), (0.0, squircle(0.031), 0), (0.0015, squircle(0.0335), 0), (0.004, squircle(0.0345), 0), (0.046, squircle(0.0345), 0),
         (0.051, squircle(0.031, 3.2), 0), (0.0545, squircle(0.022, 2.4), 0), (0.0565, 0.0135, 0), (0.06, 0.0125, 0), (0.06, 0.0, 0)]
bottle = loft('ink_bottle', rings, [], seg=96)
bottle.data.materials.append(M['ink'])
bottle.parent = ink
bottle.matrix_parent_inverse = Matrix.Identity(4)
IN.objects.link(bottle)
knurl = lambda t: 0.0158 + 0.00045 * (0.5 + 0.5 * math.cos(48 * t))
cap = loft('ink_cap', [(0.0585, 0.0, 0), (0.0585, knurl, 0), (0.078, knurl, 0), (0.0795, 0.0152, 0), (0.0805, 0.0, 0)], ['resin'], seg=192)
cap.parent = ink
cap.matrix_parent_inverse = Matrix.Identity(4)
IN.objects.link(cap)
lab_m, nt_, p_, L_, N_ = mat_nodes('ink_label')
tc_ = N_('ShaderNodeTexCoord')
sp_ = N_('ShaderNodeSeparateXYZ')
L_.new(tc_.outputs['Generated'], sp_.inputs[0])
band_ = N_('ShaderNodeMapRange', i_From__Min=0.62, i_From__Max=0.63, i_To__Min=0.0, i_To__Max=1.0)
L_.new(sp_.outputs['Z'], band_.inputs['Value'])
band2_ = N_('ShaderNodeMapRange', i_From__Min=0.7, i_From__Max=0.71, i_To__Min=1.0, i_To__Max=0.0)
L_.new(sp_.outputs['Z'], band2_.inputs['Value'])
bm_ = N_('ShaderNodeMath', operation='MULTIPLY')
L_.new(band_.outputs['Result'], bm_.inputs[0])
L_.new(band2_.outputs['Result'], bm_.inputs[1])
mx_ = N_('ShaderNodeMix', data_type='RGBA')
L_.new(bm_.outputs['Value'], mx_.inputs['Factor'])
mx_.inputs['A'].default_value = hexc(0xf3ede0)
mx_.inputs['B'].default_value = hexc(P['terracotta'])
L_.new(mx_.outputs['Result'], p_.inputs['Base Color'])
p_.inputs['Roughness'].default_value = 0.8
lab = box(0.044, 0.03, 0.0006, lab_m, ink, (0, 0.025, 0.0348), bevel=0, name='ink_label')



# ---------------- 壁に貼った作品 ----------------
SHEET_W, SHEET_H = 0.36, 0.5


def layout(count):
    n = count + 1
    out = []
    for i in range(n):
        row, col = divmod(i, 4)
        in_row = min(4, n - row * 4)
        j = math.sin(i * 12.9898) * 0.5
        out.append(((col - (in_row - 1) / 2) * 0.48, 1.58 + row * 0.6 + j * 0.06, j * 0.05))
    return out


COVERS = [f'{REPO}/public/works/taskmemo/board.webp']
SKETCH = f'{WORK}/sketch.png'
if not os.path.exists(SKETCH):
    # 下描きの紙（鉛筆の線）を作る
    w, h = 256, 360
    a = np.ones((h, w, 4), np.float32)
    rng = np.random.default_rng(3)

    def line(x0_, y0_, x1_, y1_, k=0.55):
        for t in np.linspace(0, 1, 400):
            x = min(w - 2, max(0, int(x0_ + (x1_ - x0_) * t)))
            y = min(h - 2, max(0, h - 1 - int(y0_ + (y1_ - y0_) * t + math.sin(t * 3.1) * 2)))
            a[y:y + 2, x:x + 2, :3] = np.minimum(a[y:y + 2, x:x + 2, :3], k)
    for i in range(9):
        y = 60 + i * 28 + rng.uniform(0, 6)
        line(40, y, 205 + rng.uniform(0, 20), y + rng.uniform(-3, 3), 0.72)
    for (p, q, r, s) in ((40, 40, 216, 40), (216, 40, 216, 160), (216, 160, 40, 160), (40, 160, 40, 40)):
        line(p, q, r, s)
    img = bpy.data.images.new('sketch', w, h)
    img.pixels[:] = a.ravel()
    img.filepath_raw = SKETCH
    img.file_format = 'PNG'
    img.save()

works = node('works')
for i, (x, y, r) in enumerate(layout(len(COVERS))):
    g = node(f'sheet{i}', works, (x, y, -1.985), (0, 0, r))
    box(SHEET_W, SHEET_H, 0.0015, M['paper'], g, bevel=0, name='sheet')
    if i < len(COVERS):
        ih = SHEET_H * 0.84
        iw = ih * 390 / 664
        plane(iw, ih, image_mat(f'in_cover{i}', COVERS[i], 0.35), g, (0, SHEET_H * 0.02, 0.0009), name=f'cover{i}')
    else:
        plane(SHEET_W * 0.86, SHEET_H * 0.86, image_mat('in_sketch', SKETCH, 0.85), g, (0, 0, 0.0009), name='sketch')
    box(0.09, 0.028, 0.0012, M['tapeTerra'] if i % 2 else M['tapeSage'], g, (0, SHEET_H / 2 - 0.005, 0.0012), (0, 0, 0.08), bevel=0, name='tape')

# ---------------- イーゼル ----------------
# ブナ材のスタジオ用 A 形イーゼル。前の 2 本脚と、中央の支柱、後ろ脚（上で真鍮の蝶番）、
# 画板を受けるトレー（前に縁）、上から画板を押さえるクランプ（真鍮の蝶ねじ）。
# 画板は合板（切り口に薄い層が見える）。デッサンの紙は厚手の画用紙で、上を 2 つの目玉クリップで留める。
# 紙の上の絵そのものはサイトで重ねる（掛け合わせで、ここで焼いた紙の陰影と凹凸が絵に乗る）。
M['beech'] = oak_mat('in_beech', tint=1.1, warm=-0.12)


def stick(name, a, b, w, d, parent, mat=None, bevel=0.003):
    """three の座標（親の中）の a から b へ伸びる角材。w は横幅、d は奥行き"""
    A = Vector((a[0], -a[2], a[1]))
    B = Vector((b[0], -b[2], b[1]))
    x = (B - A)
    ln = x.length
    x.normalize()
    up = Vector((0, 0, 1))
    y = up.cross(x)
    if y.length < 1e-4:
        y = Vector((1, 0, 0))
    y.normalize()
    z = x.cross(y)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(ln, d, w), verts=bm.verts)
    o = from_bm(name, bm)
    o.data.materials.append(mat or M['beech'])
    bv = o.modifiers.new('bevel', 'BEVEL')
    bv.width = bevel
    bv.segments = 3
    bv.limit_method = 'ANGLE'
    bv.harden_normals = True
    for poly in o.data.polygons:
        poly.use_smooth = True
    R = Matrix((x, -z, y)).transposed().to_4x4()  # 右手系（鏡写しにすると書き出しで面の向きが裏返る）
    o.parent = parent
    o.matrix_parent_inverse = Matrix.Identity(4)
    o.matrix_basis = Matrix.Translation((A + B) / 2) @ R
    IN.objects.link(o)
    return o


def wing_screw(parent, pos, rot=(0, 0, 0), s=1.0):
    """真鍮の蝶ねじ（座金＋軸＋羽）。pos は three の座標、+Z（three）向きに出る"""
    g = node('wing', parent, pos, rot)
    cyl(0.013 * s, 0.013 * s, 0.002, PM['brass'], g, (0, 0, 0.001), (math.pi / 2, 0, 0), seg=32)
    cyl(0.0045 * s, 0.0045 * s, 0.014, PM['brass'], g, (0, 0, 0.008), (math.pi / 2, 0, 0), seg=24)
    box(0.034 * s, 0.012 * s, 0.003, PM['brass'], g, (0, 0, 0.015), bevel=0.0012)
    return g


def plywood_mat():
    m, nt, p, L, N = mat_nodes('in_plywood')
    tc = N('ShaderNodeTexCoord')
    sep = N('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    nrm = N('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Normal'], nrm.inputs[0])
    # 合板の層（厚さ方向 = Blender の Y）
    w = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='Y', i_Scale=0.0, i_Distortion=0.0)
    lay = N('ShaderNodeMath', operation='MULTIPLY', i_1=330.0)
    L.new(sep.outputs['Y'], lay.inputs[0])
    sn = N('ShaderNodeMath', operation='SINE')
    L.new(lay.outputs['Value'], sn.inputs[0])
    band = N('ShaderNodeMapRange', i_From__Min=0.2, i_From__Max=0.9, i_To__Min=0.0, i_To__Max=1.0)
    L.new(sn.outputs['Value'], band.inputs['Value'])
    edge_c = N('ShaderNodeMix', data_type='RGBA')
    L.new(band.outputs['Result'], edge_c.inputs['Factor'])
    edge_c.inputs['A'].default_value = hexc(0xe6d8bf)
    edge_c.inputs['B'].default_value = hexc(0xa98a63)
    # 面: 白樺の薄い木目
    n = N('ShaderNodeTexNoise', i_Scale=3.0, i_Detail=8.0, i_Roughness=0.55)
    mp = N('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (14.0, 60.0, 1.2)
    L.new(tc.outputs['Object'], mp.inputs['Vector'])
    L.new(mp.outputs['Vector'], n.inputs['Vector'])
    face_c = N('ShaderNodeMix', data_type='RGBA')
    L.new(n.outputs['Fac'], face_c.inputs['Factor'])
    face_c.inputs['A'].default_value = hexc(0xd6c7ad)
    face_c.inputs['B'].default_value = hexc(0xeee5d4)
    ay = N('ShaderNodeMath', operation='ABSOLUTE')
    L.new(nrm.outputs['Y'], ay.inputs[0])
    isface = N('ShaderNodeMapRange', i_From__Min=0.6, i_From__Max=0.8)
    L.new(ay.outputs['Value'], isface.inputs['Value'])
    mix = N('ShaderNodeMix', data_type='RGBA')
    L.new(isface.outputs['Result'], mix.inputs['Factor'])
    L.new(edge_c.outputs['Result'], mix.inputs['A'])
    L.new(face_c.outputs['Result'], mix.inputs['B'])
    L.new(mix.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.6
    bump = N('ShaderNodeBump', i_Strength=0.15, i_Distance=0.0005)
    L.new(n.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    nt.nodes.remove(w)
    return m


def drawing_paper_mat():
    """厚手の画用紙: わずかに温かい白に、紙の目（細かい凹凸）と、端のかすかな鉛筆の汚れ"""
    m, nt, p, L, N = mat_nodes('in_drawing_paper')
    tc = N('ShaderNodeTexCoord')
    n = N('ShaderNodeTexNoise', i_Scale=1400.0, i_Detail=3.0, i_Roughness=0.7)
    L.new(tc.outputs['Object'], n.inputs['Vector'])
    fib = N('ShaderNodeTexNoise', i_Scale=90.0, i_Detail=6.0)
    L.new(tc.outputs['Object'], fib.inputs['Vector'])
    c = N('ShaderNodeMix', data_type='RGBA')
    L.new(fib.outputs['Fac'], c.inputs['Factor'])
    c.inputs['A'].default_value = hexc(0xf2efe7)
    c.inputs['B'].default_value = hexc(0xfbf9f4)
    L.new(c.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.9
    p.inputs['Specular IOR Level'].default_value = 0.2
    bump = N('ShaderNodeBump', i_Strength=0.35, i_Distance=0.0003)
    L.new(n.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


M['plywood'] = plywood_mat()
M['dpaper'] = drawing_paper_mat()
M['clip_black'] = flat('in_clip', 0x1b1b1d, 0.35, metal=0.6)
M['steel'] = brushed_metal('in_steel', 0xd4d4d2, 0.22)

easel = node('easel', pos=(1.75, 0, -0.55), rot=(0, -0.55, 0))
# 前の 2 本脚（上で寄る A 形）と、後ろ脚
for sx in (-1, 1):
    stick('easel_leg', (sx * 0.31, 0, 0.1), (sx * 0.075, 1.93, -0.035), 0.042, 0.03, easel)
stick('easel_backleg', (0, 1.86, -0.075), (0, 0.0, -0.62), 0.04, 0.028, easel)
# 中央の支柱（画板と同じ傾き）
TILT = -0.06
# 下の横木（脚と支柱をつなぐ）と後ろ脚への突っ張り
stick('easel_rail', (-0.265, 0.42, 0.1), (0.265, 0.42, 0.1), 0.035, 0.03, easel)
stick('easel_rail', (-0.13, 1.6, 0.02), (0.13, 1.6, 0.02), 0.03, 0.026, easel)
stick('easel_stay', (0, 0.42, 0.06), (0, 0.42, -0.5), 0.026, 0.02, easel)
for sx in (-1, 1):
    wing_screw(easel, (sx * 0.24, 0.42, 0.115), s=0.8)
# 後ろ脚の真鍮の蝶番
box(0.05, 0.06, 0.003, PM['brass'], easel, (0, 1.86, -0.06), (-0.3, 0, 0), bevel=0.001, name='easel_hinge')

face = node('easel_face', easel, (0, 1.25, 0.05), (TILT, 0, 0))
# 中央の支柱（画板の後ろ。下の横木から画板の上のクランプまで）
stick('easel_mast', (0, -0.83, -0.035), (0, 0.83, -0.035), 0.05, 0.035, face)
# 画板（合板 18mm）
BW, BH, BT = 0.74, 0.92, 0.018
bb = bmesh.new()
bmesh.ops.create_cube(bb, size=1.0)
bmesh.ops.scale(bb, vec=(BW, BT, BH), verts=bb.verts)
board = from_bm('easel_board', bb)
board.data.materials.append(M['plywood'])
bv = board.modifiers.new('bevel', 'BEVEL')
bv.width = 0.0015
bv.segments = 2
board.parent = face
board.matrix_parent_inverse = Matrix.Identity(4)
board.location = (0, 0.0, 0)
IN.objects.link(board)
# トレー（画板の下を受ける棚）。小さいが目に入るので、別の物として細かく焼く（bake の Tray グループ）。
# 奥行き 10cm の棚板に、厚さ 1.6cm で 4cm 立ち上がる前の縁（上は丸い）、両端の板、下に支柱へつなぐ支え。
# 上には鉛筆 2 本、短くなった鉛筆、木炭、練り消し、紙の巻かれた消しゴム。棚板には鉛筆の粉の汚れ。
def tray_wood():
    m = oak_mat('in_tray_wood', tint=1.1, warm=-0.12)
    nt = m.node_tree
    L = nt.links
    p = nt.nodes['Principled BSDF']
    base = p.inputs['Base Color'].links[0].from_socket
    tc = nt.nodes.new('ShaderNodeTexCoord')
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 35.0
    n.inputs['Detail'].default_value = 8.0
    L.new(tc.outputs['Object'], n.inputs['Vector'])
    r = nt.nodes.new('ShaderNodeMapRange')
    r.inputs['From Min'].default_value = 0.5
    r.inputs['From Max'].default_value = 0.75
    r.inputs['To Max'].default_value = 0.55
    L.new(n.outputs['Fac'], r.inputs['Value'])
    mix = nt.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    L.new(r.outputs['Result'], mix.inputs['Factor'])
    L.new(base, mix.inputs['A'])
    mix.inputs['B'].default_value = (0.32, 0.32, 0.34, 1)
    L.new(mix.outputs['Result'], p.inputs['Base Color'])
    return m


M['tray_wood'] = tray_wood()
TW_ = M['tray_wood']
tray_root = node('easel_tray', pos=(1.75, 0, -0.55), rot=(0, -0.55, 0))
tf = node('easel_tray_face', tray_root, (0, 1.25, 0.05), (TILT, 0, 0))
ST = -BH / 2 - 0.001  # 棚板の上面（画板が載る）
SD0, SD1 = -0.014, 0.098  # 棚板の奥と手前
TWID = 0.84
LIP_T, LIP_H = 0.015, 0.017
LIP_Z = SD1 - 0.007 - LIP_T / 2  # 縁は棚板の上に載せ、棚板の前の端を 7mm 見せる（段になって影が出る）
box(TWID, 0.02, SD1 - SD0, TW_, tf, (0, ST - 0.01, (SD0 + SD1) / 2), bevel=0.004, name='tray_shelf')
box(TWID - 0.02, LIP_H + 0.001, LIP_T, TW_, tf, (0, ST - 0.001 + (LIP_H + 0.001) / 2, LIP_Z), bevel=0.0055, name='tray_lip')
for sx in (-1, 1):
    box(0.012, LIP_H + 0.004, LIP_Z - LIP_T / 2 - SD0 - 0.002, TW_, tf, (sx * (TWID / 2 - 0.016), ST - 0.001 + (LIP_H + 0.004) / 2, (SD0 + LIP_Z - LIP_T / 2) / 2 + 0.001), bevel=0.003, name='tray_end')
# 下の支え（支柱へのブロックと、斜めの支え 2 本）
box(0.07, 0.075, 0.05, M['beech'], tf, (0, ST - 0.02 - 0.0375, -0.035), bevel=0.003, name='tray_block')
wing_screw(tf, (0, ST - 0.02 - 0.04, -0.06), (0, math.pi, 0))
for sx in (-1, 1):
    stick('tray_brace', (sx * 0.2, ST - 0.022, 0.07), (sx * 0.03, ST - 0.1, -0.02), 0.022, 0.018, tf)
# 載っているもの（Blender の座標: x, -z, y）
LY = ST + 0.0034  # 寝かせた鉛筆の中心の高さ
def lay(o, x, z, ang, spin):
    place_in(o, tf, (x, -z, LY), (math.cos(ang), -math.sin(ang), 0), spin)
_pb = pencil('tray_pencil', 0.17, 'pblack', eraser=True)
_a = Vector((-0.3, -0.006, ST + 0.0034))
_b = Vector((-0.17, -LIP_Z, ST + LIP_H + 0.0036))
place_in(_pb, tf, _a, _b - _a, 0.35)
lay(pencil('tray_pencil', 0.125, 'pgreen'), -0.03, 0.022, -0.06, 1.2)
lay(pencil('tray_pencil', 0.058, 'pgreen'), 0.2, 0.045, 0.25, 0.7)
# 木炭（ごつごつした黒い棒）
ch = bmesh.new()
bmesh.ops.create_cone(ch, cap_ends=True, segments=10, radius1=0.0042, radius2=0.0038, depth=0.07)
crnd = random.Random(5)
for v in ch.verts:
    v.co.x += crnd.uniform(-0.0006, 0.0006)
    v.co.y += crnd.uniform(-0.0006, 0.0006)
ch_o = from_bm('tray_charcoal', ch)
ch_o.data.materials.append(flat('in_charcoal', 0x1a1918, 0.92))
place_in(ch_o, tf, (0.075, -0.042, ST + 0.0042), (math.cos(0.4), -math.sin(0.4), 0), 0.0)
# 練り消し
gum = bmesh.new()
bmesh.ops.create_icosphere(gum, subdivisions=3, radius=0.012)
for v in gum.verts:
    v.co.x *= 1.45
    v.co.z *= 0.62
    v.co += v.co.normalized() * 0.001 * math.sin(v.co.x * 700 + v.co.y * 400)
gum_o = from_bm('tray_gum', gum)
gum_o.data.materials.append(flat('in_gum', 0x8f9093, 0.8))
for poly in gum_o.data.polygons:
    poly.use_smooth = True
gum_o.parent = tf
gum_o.matrix_parent_inverse = Matrix.Identity(4)
gum_o.location = (0.31, -0.03, ST + 0.0072)
IN.objects.link(gum_o)
# 紙の巻かれたプラスチック消しゴム（角が少し丸く減っている）
er = node('tray_eraser', tf, (0.145, ST + 0.021, 0.026), (0, 0.5, math.pi / 2))
box(0.042, 0.012, 0.02, flat('in_eraser_white', 0xf3f2ee, 0.7), er, bevel=0.0025, name='tray_eraser_body')
box(0.026, 0.0128, 0.0208, flat('in_eraser_sleeve', 0x3d5a80, 0.55), er, (0.006, 0, 0), bevel=0.0006, name='tray_eraser_sleeve')
# 上のクランプ（支柱を滑る木のブロックと、画板の上端を押さえる爪）
cy_ = BH / 2 + 0.03
box(0.09, 0.07, 0.05, M['beech'], face, (0, cy_, -0.035), bevel=0.003, name='easel_clamp')
box(0.09, 0.022, 0.05, M['beech'], face, (0, cy_ - 0.016, 0.012), bevel=0.003, name='easel_clamp')
wing_screw(face, (0, cy_, -0.06), (0, math.pi, 0))

# 画用紙（0.64 × 0.80）。紙はかすかに波打つ。上の 2 か所を目玉クリップで留める
PW, PH = 0.64, 0.80
PY = 0.04  # 紙は画板の上寄り（上端をクリップで挟む）
pb = bmesh.new()
nx, ny = 64, 80
vs = []
for j in range(ny + 1):
    row = []
    for i in range(nx + 1):
        u, v = i / nx, j / ny
        x = (u - 0.5) * PW
        y = (v - 0.5) * PH + PY
        # 紙の波打ち（クリップの近くは押さえられて平ら）
        wv = 0.0011 * math.sin(u * 7.0 + 0.7) * math.sin(v * 5.0 + 0.3) + 0.0006 * math.sin(u * 17 + v * 11)
        wv *= min(1.0, (1 - v) * 4) * min(1.0, v * 7)
        row.append(pb.verts.new((x, -(BT / 2 + 0.0004 + 0.0019 + wv), y)))
    vs.append(row)
for j in range(ny):
    for i in range(nx):
        f = pb.faces.new((vs[j][i], vs[j][i + 1], vs[j + 1][i + 1], vs[j + 1][i]))
        f.smooth = True
bmesh.ops.recalc_face_normals(pb, faces=pb.faces)
for f in pb.faces:
    if f.normal.y > 0:
        f.normal_flip()
paper_o = from_bm('easel_paper', pb)
paper_o.data.materials.append(M['dpaper'])
paper_o.parent = face
paper_o.matrix_parent_inverse = Matrix.Identity(4)
IN.objects.link(paper_o)
# 目玉クリップ（黒い鋼の本体と、銀色の持ち手）
for sx in (-1, 1):
    g = node('easel_clip', face, (sx * 0.2, BH / 2 - 0.01, 0.0))
    box(0.05, 0.032, 0.006, M['clip_black'], g, (0, 0, BT / 2 + 0.004), bevel=0.0015)
    box(0.05, 0.032, 0.006, M['clip_black'], g, (0, 0, -BT / 2 - 0.004), bevel=0.0015)
    box(0.05, 0.008, BT + 0.012, M['clip_black'], g, (0, 0.017, 0), bevel=0.002)
    for sx2 in (-1, 1):
        stick('easel_clip_wire', (sx2 * 0.02, 0.02, BT / 2 + 0.006), (sx2 * 0.017, 0.05, BT / 2 + 0.018), 0.0024, 0.0024, g, M['steel'], bevel=0.0008)
        stick('easel_clip_wire', (sx2 * 0.02, 0.02, -BT / 2 - 0.006), (sx2 * 0.017, 0.045, -BT / 2 - 0.03), 0.0024, 0.0024, g, M['steel'], bevel=0.0008)
    stick('easel_clip_wire', (-0.017, 0.05, BT / 2 + 0.018), (0.017, 0.05, BT / 2 + 0.018), 0.0024, 0.0024, g, M['steel'], bevel=0.0008)
    stick('easel_clip_wire', (-0.017, 0.045, -BT / 2 - 0.03), (0.017, 0.045, -BT / 2 - 0.03), 0.0024, 0.0024, g, M['steel'], bevel=0.0008)
# 絵（サイトでは重ねて描く。ここは確認用で、焼き込みには入れない）
plane(PW, PH, image_mat('in_portrait', f'{REPO}/public/atelier/portraits/portrait-01.webp', 0.8), face, (0, PY, 0.0135), name='portrait')
# 下の角はマスキングテープで留める。テープは紙の角に斜めにまたがり、紙の上から画板の上へ段差に沿って下りる。
# 両端は手でちぎった形（ぎざぎざ）、表面は和紙のような細かい縮み（クレープ）。
def tape_mat():
    m, nt, p, L, N = mat_nodes('in_masking_tape')
    tc = N('ShaderNodeTexCoord')
    crepe = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='X', i_Scale=0.0, i_Distortion=6.0, i_Detail=3.0)
    mp = N('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (900.0, 40.0, 1.0)
    L.new(tc.outputs['UV'], mp.inputs['Vector'])
    L.new(mp.outputs['Vector'], crepe.inputs['Vector'])
    crepe.inputs['Scale'].default_value = 1.0
    n = N('ShaderNodeTexNoise', i_Scale=40.0, i_Detail=4.0)
    L.new(tc.outputs['UV'], n.inputs['Vector'])
    c = N('ShaderNodeMix', data_type='RGBA')
    L.new(n.outputs['Fac'], c.inputs['Factor'])
    c.inputs['A'].default_value = hexc(0xe2d3ad)
    c.inputs['B'].default_value = hexc(0xeadfc0)
    L.new(c.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.62
    p.inputs['Specular IOR Level'].default_value = 0.35
    # 薄い紙なので、光が少し透ける
    p.inputs['Subsurface Weight'].default_value = 0.15
    p.inputs['Subsurface Radius'].default_value = (0.002, 0.0018, 0.0012)
    bump = N('ShaderNodeBump', i_Strength=0.18, i_Distance=0.0002)
    L.new(crepe.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


M['mtape'] = tape_mat()
PAPER_Z = BT / 2 + 0.0004 + 0.0019  # 紙の表（下の端は波打たない）
BOARD_Z = BT / 2
trnd = random.Random(7)
for sx in (-1, 1):
    cx, cy = sx * PW / 2, -PH / 2 + PY  # 紙の角
    ang = sx * 0.78 + trnd.uniform(-0.08, 0.08)  # 角を斜めに横切る
    TL, TW = 0.072 + trnd.uniform(-0.006, 0.006), 0.024
    ux, uy = math.cos(ang), math.sin(ang)  # テープの長さの向き
    vx, vy = -uy, ux  # 幅の向き
    # 中心は角より少し紙の内側
    ox, oy = cx - sx * 0.006, cy + 0.006
    nu, nv = 48, 20
    tb_ = bmesh.new()
    uvl = tb_.loops.layers.uv.new('UVMap')
    # ちぎった端: 両端の形をぎざぎざに
    def tear():
        a_, out = 0.0, []
        for _ in range(nv + 1):
            a_ = 0.55 * a_ + trnd.uniform(-0.0016, 0.0016)
            out.append(a_)
        return out
    tear0, tear1 = tear(), tear()
    grid = []
    for j in range(nv + 1):
        row = []
        w = (j / nv - 0.5) * TW
        for i in range(nu + 1):
            u = (i / nu - 0.5) * TL
            if i == 0:
                u += tear0[j]
            elif i == nu:
                u += tear1[j]
            x = ox + ux * u + vx * w
            y = oy + uy * u + vy * w
            # 紙の端からの距離（内側が正）。段差は 2mm の幅でなめらかに下りる
            d = min(PW / 2 - abs(x), y - cy)
            t = max(0.0, min(1.0, (d + 0.001) / 0.003))
            t = t * t * (3 - 2 * t)
            z = BOARD_Z + 0.00035 + (PAPER_Z - BOARD_Z) * t
            row.append((tb_.verts.new((x, -z, y)), (i / nu, j / nv)))
        grid.append(row)
    for j in range(nv):
        for i in range(nu):
            q = (grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i])
            f = tb_.faces.new([e[0] for e in q])
            f.smooth = True
            for lp, e in zip(f.loops, q):
                lp[uvl].uv = e[1]
    bmesh.ops.recalc_face_normals(tb_, faces=tb_.faces)
    for f in tb_.faces:
        if f.normal.y > 0:
            f.normal_flip()
    to = from_bm('easel_tape', tb_)
    to.data.materials.append(M['mtape'])
    so = to.modifiers.new('sol', 'SOLIDIFY')
    so.thickness = 0.00012
    so.offset = 1.0
    to.parent = face
    to.matrix_parent_inverse = Matrix.Identity(4)
    IN.objects.link(to)

# ---------------- 扉の側の壁と、郵便受け ----------------
# 扉のある壁（手前の壁）の内側。外観の看板の下の投函口（cottage.py の mail_plate: x=1.33、高さ 1.08）の裏に、
# 真鍮の内側の板と、投函口から落ちた手紙を受ける木の箱を付ける。箱には届いた手紙が入っていて、1 通は投函口から差し込まれたところ。
front_in = box(RW, H, 0.01, M['wall'], pos=(RCX, H / 2, z1 - E), bevel=0, name='wall_front_in')
DOOR_X0, DOOR_X1, DOOR_H = 0.05 - 0.5, 0.05 + 0.5, 2.15  # cottage.py の扉の穴（CX±DW/2、DH）
cut(front_in, DOOR_X0, DOOR_X1, -z1 - 0.3, -z1 + 0.3, -0.1, DOOR_H)
box(DOOR_X0 - x0, 0.08, 0.015, M['white'], pos=((x0 + DOOR_X0) / 2, 0.04, z1 - 0.012), name='skirting')
box(x1 - DOOR_X1, 0.08, 0.015, M['white'], pos=((DOOR_X1 + x1) / 2, 0.04, z1 - 0.012), name='skirting')

MAIL_X, MAIL_Y = 1.33, 1.08
# 郵便物の絵柄（手書きの宛名・切手・消印・裏のふた・絵はがき・真鍮の名札）は mail_textures.py で先に作っておく
MAILTEX = f'{WORK}/mail'
SLOT_W, SLOT_H, SLOT_CY = 0.29, 0.036, MAIL_Y + 0.015  # 投函口の穴（外の mail_flap と同じ高さ）
cut(front_in, MAIL_X - SLOT_W / 2, MAIL_X + SLOT_W / 2, -z1 - 0.05, -z1 + 0.05, SLOT_CY - SLOT_H / 2, SLOT_CY + SLOT_H / 2)


def paper_img(name, fn, rough=0.82):
    """紙: 絵柄の画像に、紙のごく細かい凹凸"""
    m, nt, p, L, N = mat_nodes(name)
    t = teximg(nt, f'{MAILTEX}/{fn}', box=False)
    L.new(t.outputs['Color'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = 0.3
    p.inputs['Sheen Weight'].default_value = 0.15
    nz = N('ShaderNodeTexNoise', i_Scale=900.0, i_Detail=4.0)
    bump = N('ShaderNodeBump', i_Strength=0.08, i_Distance=0.0003)
    L.new(nz.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


def attach(o, parent, mats, bevel=0.0):
    for mt in mats:
        o.data.materials.append(mt)
    if bevel:
        bv = o.modifiers.new('bevel', 'BEVEL')
        bv.width = bevel
        bv.segments = 3
        bv.limit_method = 'ANGLE'
        bv.harden_normals = True
    for poly in o.data.polygons:
        poly.use_smooth = True
    return put(o, parent, (0, 0, 0), (0, 0, 0))


def sheet(name, parent, w, h, front, back, t=0.0013, bow=0.0, curl=0.0, nx=14, ny=8):
    """紙 1 枚（封筒・はがき）。下の辺の中央が原点で +y へ伸び、表は +z。
    bow は横方向のわずかな反り、curl は上へ行くほど表の側へ曲がる量。表と裏に別の絵柄（UV）を貼る"""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')

    def P3(u, v, side):
        x, y = (u - 0.5) * w, v * h
        z = bow * (1 - (2 * u - 1) ** 2) + curl * v * v + side * t / 2
        return (x, -z, y)  # three (x, y, z) → Blender (x, -z, y)
    F = [[bm.verts.new(P3(i / nx, j / ny, 1)) for i in range(nx + 1)] for j in range(ny + 1)]
    B = [[bm.verts.new(P3(i / nx, j / ny, -1)) for i in range(nx + 1)] for j in range(ny + 1)]

    def quad(G, idx, mi, mirror):
        f = bm.faces.new([G[j][i] for (i, j) in idx])
        f.material_index = mi
        for lp, (i, j) in zip(f.loops, idx):
            lp[uv].uv = ((1 - i / nx) if mirror else i / nx, j / ny)
    for j in range(ny):
        for i in range(nx):
            quad(F, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)), 0, False)
            quad(B, ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)), 1, True)  # 裏から見て正しい向き
    ring = [(i, 0) for i in range(nx)] + [(nx, j) for j in range(ny)] + [(i, ny) for i in range(nx, 0, -1)] + [(0, j) for j in range(ny, 0, -1)]
    for k in range(len(ring)):
        (i0, j0), (i1, j1) = ring[k], ring[(k + 1) % len(ring)]
        f = bm.faces.new((F[j0][i0], B[j0][i0], B[j1][i1], F[j1][i1]))
        f.material_index = 1
        for lp in f.loops:
            lp[uv].uv = (0.02, 0.5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return attach(from_bm(name, bm), parent, [front, back])


M['mail_brass'] = flat('in_mail_brass', 0x94784a, 0.4, metal=0.75, noise=0.12)
M['slot_dark'] = flat('in_slot_dark', 0x17130f, 0.9)
M['slot_back'] = flat('in_slot_back', 0x3a2f22, 0.6, metal=0.4)
MAILP = {k: paper_img(f'in_{k}', f'{k}.png') for k in ('env_cream_front', 'env_cream_back', 'env_kraft_front', 'env_kraft_back',
                                                      'env_white_front', 'env_white_back', 'postcard_front')}


def bristle_mat():
    """すき間風よけのブラシ: 黒いナイロンの毛（細い筋の明暗と、つやのむら）"""
    m, nt, p, L, N = mat_nodes('in_mail_brush')
    tc = N('ShaderNodeTexCoord')
    wv = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='X', i_Scale=900.0, i_Distortion=6.0, i_Detail=3.0)
    L.new(tc.outputs['Object'], wv.inputs['Vector'])
    ramp = N('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = hexc(0x0c0c0d)
    ramp.color_ramp.elements[1].color = hexc(0x3a3a3c)
    L.new(wv.outputs['Fac'], ramp.inputs['Fac'])
    L.new(ramp.outputs['Color'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.45
    bump = N('ShaderNodeBump', i_Strength=0.6, i_Distance=0.0006)
    L.new(wv.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], p.inputs['Normal'])
    return m


def label_mat():
    m, nt, p, L, N = mat_nodes('in_mail_label')
    t = teximg(nt, f'{MAILTEX}/brass_label.png', box=False)
    L.new(t.outputs['Color'], p.inputs['Base Color'])
    p.inputs['Metallic'].default_value = 0.65
    p.inputs['Roughness'].default_value = 0.4
    return m


def frame_plate(name, parent, w, h, hw, hh, hy, t, mat, pos):
    """穴のあいた板（三 の座標で、板の中心が pos、穴の中心は板の中心から y=hy、表は +z）"""
    bm = bmesh.new()
    O = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    I = [(-hw / 2, hy - hh / 2), (hw / 2, hy - hh / 2), (hw / 2, hy + hh / 2), (-hw / 2, hy + hh / 2)]
    px, py, pz = pos
    vf = lambda pts, z: [bm.verts.new((px + x, -(pz + z), py + y)) for x, y in pts]
    of, inf, ob, inb = vf(O, t / 2), vf(I, t / 2), vf(O, -t / 2), vf(I, -t / 2)
    for k in range(4):
        j = (k + 1) % 4
        bm.faces.new((of[k], of[j], inf[j], inf[k]))
        bm.faces.new((ob[k], inb[k], inb[j], ob[j]))
        bm.faces.new((of[k], ob[k], ob[j], of[j]))
        bm.faces.new((inf[k], inf[j], inb[j], inb[k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return attach(from_bm(name, bm), parent, [mat], bevel=0.0018)


def screw(parent, pos, r=0.0052, ang=0.0):
    """皿ねじ（真鍮、頭に一文字の溝）"""
    g = node('mail_screw', parent, pos, (math.pi / 2, 0, 0))
    cyl(r * 0.92, r, 0.0016, M['mail_brass'], g, (0, 0.0008, 0), seg=24, name='mail_screw')
    box(r * 1.7, 0.0012, 0.0011, M['slot_dark'], g, (0, 0.0016, 0), (0, ang, 0), bevel=0, name='mail_screw')


mail = node('mailbox', pos=(MAIL_X, 0, z1 - E - 0.005), rot=(0, math.pi, 0))
# --- 内側の投函口: 穴のあいた真鍮の板、壁の厚みぶんの暗いトンネル、すき間風よけのブラシ、内側のふた ---
PL_W, PL_H, PL_T = 0.40, 0.12, 0.005
frame_plate('mail_inner_plate', mail, PL_W, PL_H, SLOT_W, SLOT_H, SLOT_CY - MAIL_Y, PL_T, M['mail_brass'], (0, MAIL_Y, PL_T / 2))
TD = 0.11  # 壁の厚み（外の板の裏まで）
for y_ in (SLOT_CY + SLOT_H / 2 + 0.002, SLOT_CY - SLOT_H / 2 - 0.002):
    box(SLOT_W + 0.008, 0.004, TD, M['slot_dark'], mail, (0, y_, -TD / 2), bevel=0, name='mail_tunnel')
for sx in (-1, 1):
    box(0.004, SLOT_H, TD, M['slot_dark'], mail, (sx * (SLOT_W / 2 + 0.002), SLOT_CY, -TD / 2), bevel=0, name='mail_tunnel')
box(SLOT_W, SLOT_H, 0.003, M['slot_back'], mail, (0, SLOT_CY, -TD), bevel=0, name='mail_tunnel')  # 外のふたの裏
# ブラシ（上と下から、毛先が真ん中で合わさる）
BR = bristle_mat()
for sgn in (1, -1):
    hold = node('mail_brush', mail, (0, SLOT_CY + sgn * (SLOT_H / 2 - 0.002), -0.006), (sgn * 0.35, 0, 0))
    box(SLOT_W - 0.006, 0.004, 0.006, M['mail_brass'], hold, (0, 0, 0), bevel=0.0006, name='mail_brush')
    box(SLOT_W - 0.01, SLOT_H / 2 + 0.002, 0.003, BR, hold, (0, -sgn * (SLOT_H / 4 + 0.001), 0), bevel=0.0008, name='mail_brush')
for sx in (-1, 1):
    for sy in (-1, 1):
        screw(mail, (sx * (PL_W / 2 - 0.018), MAIL_Y + sy * (PL_H / 2 - 0.016), PL_T), ang=0.4 * sx * sy + 0.3)
# 内側のふた（上で蝶番。差し込まれた手紙に押されて開いている）
hinge = node('mail_inner_flap', mail, (0, SLOT_CY + SLOT_H / 2 + 0.006, PL_T + 0.003), (-1.12, 0, 0))
cyl(0.0035, 0.0035, SLOT_W + 0.02, M['mail_brass'], hinge, (0, 0, 0), (0, 0, math.pi / 2), seg=20, name='mail_hinge')
box(SLOT_W + 0.02, 0.052, 0.0025, M['mail_brass'], hinge, (0, -0.027, 0.0006), bevel=0.0009, name='mail_flap')
box(0.05, 0.007, 0.006, M['mail_brass'], hinge, (0, -0.049, 0.004), bevel=0.0015, name='mail_flap')  # ふたのつまみ
# 投函口から差し込まれた封筒（表を上に、ブラシとふたを押し分けて部屋の中へ垂れる）
# 原点は部屋の側の先（封筒の下の辺）。上の辺（切手の側）は投函口の奥にあり、表が上を向くので宛名が正しく読める
slot_env = node('mail_env_in', mail, (0.015, SLOT_CY - 0.034, 0.083), (-1.2, 0, 0))
sheet('mail_env', slot_env, 0.2, 0.1, MAILP['env_white_front'], MAILP['env_white_back'], bow=0.0015, curl=-0.006)

_cedar = dict(tint=1.0, warm=-0.02, tex_dir='white_oak_veneer', size=(0.16, 0.42), tone=0xe2c09a, ring=1500.0, end=(0xa67c55, 0x85603f))
M['cedar'] = oak_mat('in_cedar', **_cedar)  # 目は左右
M['cedar_side'] = oak_mat('in_cedar_side', axis='z', **_cedar)  # 横板: 目は縦
for _m in (M['cedar'], M['cedar_side']):
    if ANTIQUE:
        age(_m, edge=0xe0bb8c, edge_amt=0.7, radius=0.004, dirt=0x2a180c, dirt_amt=0.55, dist=0.03)
        scratches(_m, 0.4, 12.0, 0xd8b588)
# --- 受け箱（杉）: 背板・底・前板（低め）・横は台形 ---
BXW, BXD, BXH, BXF = 0.46, 0.15, 0.27, 0.1  # 幅・奥行き・背の高さ・前の高さ
BY0 = MAIL_Y - 0.08 - BXH  # 箱の底
box(BXW, BXH, 0.012, M['cedar'], mail, (0, BY0 + BXH / 2, 0.006), bevel=0.002, name='mail_box')
box(BXW - 0.024, 0.014, BXD - 0.024, M['cedar'], mail, (0, BY0 + 0.007, 0.012 + (BXD - 0.024) / 2), bevel=0.0015, name='mail_box')
box(BXW, BXF, 0.014, M['cedar'], mail, (0, BY0 + BXF / 2, BXD - 0.007), bevel=0.003, name='mail_box')
for sx in (-1, 1):
    sb = bmesh.new()
    prof = [(0.0, 0.0), (BXD, 0.0), (BXD, BXF), (0.012, BXH)]
    xs = (sx * (BXW / 2 - 0.012), sx * BXW / 2)
    vv = [[sb.verts.new((xx, -zz, BY0 + yy)) for (zz, yy) in prof] for xx in xs]
    sb.faces.new(vv[0])
    sb.faces.new(vv[1][::-1])
    for i in range(4):
        j = (i + 1) % 4
        sb.faces.new((vv[0][i], vv[1][i], vv[1][j], vv[0][j]))
    bmesh.ops.recalc_face_normals(sb, faces=sb.faces)
    attach(from_bm('mail_box_side', sb), mail, [M['cedar_side']], bevel=0.0025)
    # 横板と前板・背板を留める木の栓（ダボ）
    for (zz, yy) in ((BXD - 0.007, BXF * 0.3), (BXD - 0.007, BXF * 0.75), (0.006, BXH * 0.35), (0.006, BXH * 0.8)):
        cyl(0.004, 0.004, 0.0012, M['cedar'], mail, (sx * (BXW / 2 + 0.0004), BY0 + yy, zz), (0, 0, math.pi / 2), seg=16, name='mail_box_peg')
# 前板の真鍮の名札（LETTERS の彫り）と、背板を壁に留めるねじ
lab = node('mail_label', mail, (0, BY0 + BXF * 0.56, BXD + 0.0005), (0, 0, 0))
box(0.12, 0.03, 0.002, M['mail_brass'], lab, (0, 0, 0.001), bevel=0.0007, name='mail_label')
plane(0.116, 0.029, label_mat(), lab, (0, 0, 0.00205), name='mail_label_face')
for sx in (-1, 1):
    screw(mail, (sx * 0.17, BY0 + BXH - 0.03, 0.012), ang=0.7 * sx)
# 届いた郵便物（底に立てかけて、背板へもたれる）
FY = BY0 + 0.014
g = node('mail_env', mail, (-0.095, FY, 0.032), (-0.17, 0, 0.025))
sheet('mail_env', g, 0.22, 0.11, MAILP['env_cream_front'], MAILP['env_cream_back'], bow=0.002, curl=-0.004)
g = node('mail_env', mail, (0.07, FY, 0.062), (-0.23, 0, -0.035))
sheet('mail_env', g, 0.2, 0.1, MAILP['env_kraft_front'], MAILP['env_kraft_back'], bow=0.0025, curl=-0.003, t=0.0018)
g = node('mail_card', mail, (-0.03, FY, 0.09), (-0.3, 0, 0.06))
sheet('mail_card', g, 0.148, 0.1, MAILP['postcard_front'], M['paper'], bow=0.001, t=0.0009)
g = node('mail_env', mail, (0.12, FY, 0.112), (-0.36, 0, 0.08))
sheet('mail_env', g, 0.15, 0.105, MAILP['env_white_back'], MAILP['env_white_front'], bow=0.002, curl=0.003)

# ---------------- ラグ ----------------
def rug_antique():
    """えんじの平織りの敷物。1 枚の布に縁の柄（紺・黄土）を織り込み、端は房。わずかに波打って床になじむ"""
    CX, CZ, RWd, RDp = 0.05, -0.95, 1.9, 1.35
    m, nt, p, L, N = mat_nodes('in_rug_woven')
    tc = N('ShaderNodeTexCoord')
    sp = N('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sp.inputs[0])

    def math_(op, a, b=None, c=None):
        n = N('ShaderNodeMath', operation=op)
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n.outputs['Value']
    # 糸のゆれ: 柄の境目がまっすぐ過ぎないように
    wb = N('ShaderNodeTexNoise', i_Scale=14.0, i_Detail=3.0)
    L.new(tc.outputs['Object'], wb.inputs['Vector'])
    wob = math_('MULTIPLY_ADD', wb.outputs['Fac'], 0.008, -0.004)
    ax = math_('ABSOLUTE', sp.outputs['X'])
    ay = math_('ABSOLUTE', sp.outputs['Y'])
    # 縁からの距離
    d = math_('ADD', math_('MINIMUM', math_('SUBTRACT', RWd / 2, ax), math_('SUBTRACT', RDp / 2, ay)), wob)
    # 経糸と緯糸（織り目 約 4mm）
    wx = math_('SINE', math_('MULTIPLY', sp.outputs['X'], 2 * math.pi / 0.0085))
    wy = math_('SINE', math_('MULTIPLY', sp.outputs['Y'], 2 * math.pi / 0.0085))
    weave = math_('MULTIPLY_ADD', math_('MULTIPLY', wx, wy), 0.5, 0.5)
    ribs = math_('ABSOLUTE', math_('SINE', math_('MULTIPLY', sp.outputs['Y'], math.pi / 0.0085)))
    col = None
    base = N('ShaderNodeRGB')
    base.outputs[0].default_value = hexc(0x5c2320)
    col = base.outputs[0]

    def band(col, lo, hi, color):
        f = math_('MULTIPLY', math_('GREATER_THAN', d, lo), math_('LESS_THAN', d, hi))
        mx = N('ShaderNodeMix', data_type='RGBA')
        L.new(f, mx.inputs['Factor'])
        L.new(col, mx.inputs['A'])
        mx.inputs['B'].default_value = hexc(color)
        return mx.outputs['Result']
    col = band(col, 0.032, 0.080, 0x2b3248)
    col = band(col, 0.100, 0.132, 0xa8773c)
    col = band(col, 0.144, 0.149, 0xa8773c)
    # 色むら（草木染めのアブラッシュ: 緯糸の向きに濃淡の帯）と、踏まれて褪せた所
    ab = N('ShaderNodeMapping')
    ab.inputs['Scale'].default_value = (1.2, 26.0, 1.0)
    L.new(tc.outputs['Object'], ab.inputs['Vector'])
    abn = N('ShaderNodeTexNoise', i_Scale=1.0, i_Detail=4.0)
    L.new(ab.outputs[0], abn.inputs['Vector'])
    big = N('ShaderNodeTexNoise', i_Scale=2.2, i_Detail=5.0)
    L.new(tc.outputs['Object'], big.inputs['Vector'])
    fibre = N('ShaderNodeTexNoise', i_Scale=420.0, i_Detail=2.0)
    L.new(tc.outputs['Object'], fibre.inputs['Vector'])
    val = math_('ADD', math_('ADD', math_('MULTIPLY_ADD', abn.outputs['Fac'], 0.6, 0.28), math_('MULTIPLY', big.outputs['Fac'], 0.35)),
                math_('ADD', math_('MULTIPLY_ADD', weave, 0.34, -0.17), math_('MULTIPLY_ADD', fibre.outputs['Fac'], 0.4, -0.2)))
    sc = N('ShaderNodeVectorMath', operation='SCALE')
    L.new(col, sc.inputs[0])
    L.new(val, sc.inputs['Scale'])
    L.new(sc.outputs[0], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.95
    p.inputs['Specular IOR Level'].default_value = 0.15
    p.inputs['Sheen Weight'].default_value = 0.25
    p.inputs['Sheen Roughness'].default_value = 0.5
    bp = N('ShaderNodeBump', i_Strength=0.9, i_Distance=0.0016)
    L.new(math_('ADD', math_('MULTIPLY', weave, 0.6), math_('ADD', math_('MULTIPLY', ribs, 0.5), math_('MULTIPLY', fibre.outputs['Fac'], 0.35))), bp.inputs['Height'])
    L.new(bp.outputs['Normal'], p.inputs['Normal'])
    # 布: 細かい格子を、ごくゆるく波打たせる（縁は丸く床へ落とす）
    rr = random.Random(12)
    ph = [rr.uniform(0, 6.28) for _ in range(4)]
    nx, ny = 76, 54
    bm = bmesh.new()

    def top(x, y):
        e = min(RWd / 2 - abs(x), RDp / 2 - abs(y))
        w = 0.0011 * (math.sin(x * 5.1 + ph[0]) * math.sin(y * 6.3 + ph[1]) + 0.6 * math.sin(x * 9.7 + y * 4.0 + ph[2]))
        return 0.0072 * min(1.0, 0.25 + math.sqrt(max(0, e) / 0.012)) + w * min(1, e / 0.1) + 0.0004
    vs = [[bm.verts.new((RWd * (i / nx - 0.5), RDp * (j / ny - 0.5), top(RWd * (i / nx - 0.5), RDp * (j / ny - 0.5)))) for j in range(ny + 1)] for i in range(nx + 1)]
    for i in range(nx):
        for j in range(ny):
            bm.faces.new((vs[i][j], vs[i + 1][j], vs[i + 1][j + 1], vs[i][j + 1]))
    rim = [vs[i][0] for i in range(nx + 1)] + [vs[nx][j] for j in range(1, ny + 1)] + [vs[i][ny] for i in range(nx - 1, -1, -1)] + [vs[0][j] for j in range(ny - 1, 0, -1)]
    low = [bm.verts.new((v.co.x, v.co.y, 0.0002)) for v in rim]
    for k in range(len(rim)):
        j = (k + 1) % len(rim)
        bm.faces.new((rim[j], rim[k], low[k], low[j]))
    o = from_bm('rug', bm)
    for f in o.data.polygons:
        f.use_smooth = True
    o.data.materials.append(m)
    put(o, None, (CX, 0, CZ), (0, 0, 0))
    # 房: 生成りの糸を 2 本ずつ撚った束。端ごとに向きと長さが少し違う
    fm = flat('in_rug_fringe', 0xc9b48e, 0.95, spec=0.15)
    bm = bmesh.new()
    n = 92
    for sx in (-1, 1):
        for k in range(n):
            y = RDp * ((k + 0.5) / n - 0.5) + rr.uniform(-0.002, 0.002)
            ln_, dy = rr.uniform(0.045, 0.062), rr.uniform(-0.011, 0.011)
            prev = None
            for t, r_, zz in ((0, 0.0030, 0.0042), (0.25, 0.0040, 0.0040), (0.45, 0.0030, 0.0033), (0.8, 0.0044, 0.0036), (1.0, 0.0050, 0.0022)):
                cx, cy = sx * (RWd / 2 - 0.004 + ln_ * t), y + dy * t * t
                ring = [bm.verts.new((cx, cy + r_ * math.cos(q), max(0.0003, zz + 0.6 * r_ * math.sin(q)))) for q in (0.3, 1.57, 2.84, 4.71)]
                if prev:
                    for q in range(4):
                        bm.faces.new((prev[q], prev[(q + 1) % 4], ring[(q + 1) % 4], ring[q]))
                prev = ring
    bm.normal_update()
    # 左右の端で面の向きが逆になるので、糸の芯から外を向くようにそろえる
    per = 4 * 4
    fs = bm.faces[:]
    for k in range(0, len(fs), per):
        tube_ = fs[k:k + per]
        out_ = 0.0
        for q in range(0, per, 4):
            c = sum((f.calc_center_median() for f in tube_[q:q + 4]), Vector()) / 4
            out_ += sum(f.normal.dot(f.calc_center_median() - c) for f in tube_[q:q + 4])
        if out_ < 0:
            bmesh.ops.reverse_faces(bm, faces=tube_)
    fr = from_bm('rug_fringe', bm)
    for f in fr.data.polygons:
        f.use_smooth = True
    fr.data.materials.append(fm)
    put(fr, None, (CX, 0, CZ), (0, 0, 0))


if ANTIQUE:
    rug_antique()
else:
    box(1.9, 0.008, 1.35, M['rug'], pos=(0.05, 0.004, -0.95), bevel=0.003, name='rug')
    for dz in (-0.575, 0.575):
        box(1.7, 0.009, 0.035, M['terracotta'], pos=(0.05, 0.0046, -0.95 + dz), bevel=0, name='rug_line')

# ---------------- Poly Haven のモデル ----------------
def import_model(name):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=f'{ASSETS}/models/{name}/{name}.gltf')
    objs = [o for o in bpy.data.objects if o not in before]
    for o in objs:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        IN.objects.link(o)
    roots = [o for o in objs if o.parent is None]
    return objs, roots


def model(name, pos, rot_y=0.0, height=None, pick=None):
    """モデルを読み込んで床（pos）に置く。形違いが横に並ぶものは pick 番目だけ残す"""
    objs, roots = import_model(name)
    if pick is not None and len(roots) > 1:
        roots.sort(key=lambda o: o.location.x)
        keep = roots[pick]
        for r in roots:
            if r is not keep:
                for o in [r] + list(r.children_recursive):
                    bpy.data.objects.remove(o, do_unlink=True)
        roots = [keep]
    holder = node(f'{name}_holder')
    for r in roots:
        r.parent = holder
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in holder.children_recursive if o.type == 'MESH' for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    s = height / (hi.z - lo.z) if height else 1.0
    for r in roots:
        r.location -= Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    holder.scale = (s, s, s)
    holder.matrix_basis = Matrix.Translation(tb(pos)) @ rot3((0, rot_y, 0)) @ Matrix.Scale(s, 4)
    print('MODEL', name, 'size', [round(v, 3) for v in (hi - lo)], 'scale', round(s, 3))
    return holder


# デスクライト。アームの後ろが壁（z=-2）にめり込まないよう、机の縁から少し手前に置く。
# もとのモデルは机の縁に挟む金具付きなので、金具を外して、重い丸い台座（スタンド）の上に立てる
LAMP_DZ = 0.15
LAMP_UP = -0.01
LAMP_X = -0.72
DESK_TOP = 0.76
model('desk_lamp_arm_01', (LAMP_X, float(os.environ.get('LAMP_Y', '0.62')) + LAMP_UP, -1.88 + LAMP_DZ), rot_y=float(os.environ.get('LAMP_ROT', '3.74')), height=None)


def lamp_stand():
    arm = bpy.data.objects['desk_lamp_arm_01']
    bpy.context.view_layer.update()
    mw = arm.matrix_world
    z0 = min((mw @ v.co).z for v in arm.data.vertices)
    cut = z0 + 0.20  # 金具（挟む部分とねじ）の上端
    bm = bmesh.new()
    bm.from_mesh(arm.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if (mw @ v.co).z < cut], context='VERTS')
    bm.to_mesh(arm.data)
    bm.free()
    # 切り口のすぐ上の、アームの付け根の位置
    foot = [mw @ v.co for v in arm.data.vertices if cut <= (mw @ v.co).z < cut + 0.02]
    fx = sum(p.x for p in foot) / len(foot)
    fy = sum(p.y for p in foot) / len(foot)
    paint = flat('lamp_paint', '#18271f' if ANTIQUE else '#d9583a', rough=0.36, metal=0.0, coat=0.5, noise=0.08)
    steel = flat('lamp_steel', '#8b7046' if ANTIQUE else '#8e8e8e', rough=0.42, metal=1.0, noise=0.12)
    if ANTIQUE:  # モデルの橙の塗りを、深緑のほうろうに塗り替える（色相をずらして暗く）
        lm = bpy.data.materials.get('desk_lamp_arm_01')
        bsdf = next(n for n in lm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        lk = bsdf.inputs['Base Color'].links
        if lk:
            hs = lm.node_tree.nodes.new('ShaderNodeHueSaturation')
            hs.inputs['Hue'].default_value = 0.87
            hs.inputs['Saturation'].default_value = 0.42
            hs.inputs['Value'].default_value = 0.13
            lm.node_tree.links.new(lk[0].from_socket, hs.inputs['Color'])
            lm.node_tree.links.new(hs.outputs['Color'], bsdf.inputs['Base Color'])
        else:
            bsdf.inputs['Base Color'].default_value = (0.03, 0.07, 0.045, 1)
    rubber = flat('lamp_rubber', '#1b1b1b', rough=0.7)
    # three の座標（x, 高さ, z）。z は Blender の -y
    cx, cz = fx, -fy
    stand = node('lamp_stand', pos=(cx, 0, cz))
    BASE_H = 0.026
    cyl(0.085, 0.09, BASE_H, paint, stand, (0, DESK_TOP + BASE_H / 2, 0), seg=64, name='lamp_base')
    cyl(0.088, 0.088, 0.004, rubber, stand, (0, DESK_TOP + 0.002, 0), seg=64, name='lamp_foot')  # 底のゴム
    cyl(0.03, 0.036, 0.014, paint, stand, (0, DESK_TOP + BASE_H + 0.007, 0), seg=48, name='lamp_boss')  # 台座の盛り上がり
    top = DESK_TOP + BASE_H + 0.014
    cyl(0.011, 0.011, cut + 0.025 - top, steel, stand, (0, (top + cut + 0.025) / 2, 0), seg=32, name='lamp_post')  # 支柱
    cyl(0.016, 0.016, 0.018, steel, stand, (0, cut + 0.006, 0), seg=32, name='lamp_collar')  # 付け根の金具
    # スイッチ（台座の手前）
    box(0.024, 0.008, 0.016, rubber, stand, (0.045, DESK_TOP + BASE_H + 0.004, 0.035), rot=(0, 0.6, 0), bevel=0.002, name='lamp_switch')
    # 電源コード（台座の後ろから机の奥の縁へ垂れる）
    cd = bpy.data.curves.new('lamp_cord', 'CURVE')
    cd.dimensions = '3D'
    cd.bevel_depth = 0.0028
    cd.bevel_resolution = 3
    sp = cd.splines.new('BEZIER')
    pts = [(0.0, DESK_TOP + 0.006, -0.08), (-0.03, DESK_TOP + 0.004, -0.16), (-0.02, DESK_TOP - 0.03, -1.96 - cz + 0.003), (0.0, DESK_TOP - 0.4, -1.97 - cz)]
    sp.bezier_points.add(len(pts) - 1)
    for bp, p in zip(sp.bezier_points, pts):
        bp.co = tb(p)
        bp.handle_left_type = bp.handle_right_type = 'AUTO'
    cd.materials.append(rubber)
    tmp = bpy.data.objects.new('lamp_cord_curve', cd)
    IN.objects.link(tmp)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(tmp, do_unlink=True)
    for poly in me.polygons:
        poly.use_smooth = True
    put(bpy.data.objects.new('lamp_cord', me), stand, (0, 0, 0), (0, 0, 0))


lamp_stand()
# 椅子
# 座面を机に向け（モデルの正面は +z なので半回転）、少しだけ引いて斜めにする（座ろうとして引いたところ）。
# 質感は Poly Haven の 4K の画像を使う（atelier-assets の glTF を 4K に差し替えてある）
model('painted_wooden_chair_02', (-0.05, 0, -0.78), rot_y=math.pi + float(os.environ.get('CHAIR_ROT', '0.12')), height=0.9)


def walnut_chair():
    """塗りの椅子を胡桃の木地に替え、座面に、い草を編んで張る"""
    m = bpy.data.materials['painted_wooden_chair_02']
    nt = m.node_tree
    L = nt.links
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    src = b.inputs['Base Color'].links[0].from_socket
    bw = nt.nodes.new('ShaderNodeRGBToBW')
    L.new(src, bw.inputs[0])
    r = nt.nodes.new('ShaderNodeValToRGB')
    for e_, (p_, c_) in zip(r.color_ramp.elements, ((0.02, 0x3a2415), (0.55, 0x8a603c))):
        e_.position, e_.color = p_, hexc(c_)
    L.new(bw.outputs[0], r.inputs['Fac'])
    # 部材の長い方向は縦の脚と横の桟で違うので、細かい木目は両方向をまぜて薄く
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (70, 70, 5)
    L.new(tc.outputs['Object'], mp.inputs['Vector'])
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 1.0
    n.inputs['Detail'].default_value = 5.0
    L.new(mp.outputs[0], n.inputs['Vector'])
    k = nt.nodes.new('ShaderNodeMapRange')
    k.inputs['From Min'].default_value, k.inputs['From Max'].default_value = 0.3, 0.7
    k.inputs['To Min'].default_value, k.inputs['To Max'].default_value = 0.72, 1.18
    L.new(n.outputs['Fac'], k.inputs['Value'])
    sc = nt.nodes.new('ShaderNodeVectorMath')
    sc.operation = 'SCALE'
    L.new(r.outputs['Color'], sc.inputs[0])
    L.new(k.outputs['Result'], sc.inputs['Scale'])
    L.new(sc.outputs[0], b.inputs['Base Color'])
    for l_ in list(b.inputs['Roughness'].links):
        L.remove(l_)
    b.inputs['Roughness'].default_value = 0.42
    # い草の座面: 四方の枠から中心へ向けて、枠に直角に張った縄が対角線で折れ合う
    HX, HZ, Y0 = 0.198, 0.196, 0.415
    rm, rn, rp = newmat('in_rush')
    RL = rn.links

    def N(kind, **kw):
        q = rn.nodes.new(kind)
        for a_, v_ in kw.items():
            setattr(q, a_, v_)
        return q
    at = N('ShaderNodeAttribute', attribute_name='rush')
    sp = N('ShaderNodeSeparateXYZ')
    RL.new(at.outputs['Vector'], sp.inputs[0])
    fr = N('ShaderNodeMath', operation='PINGPONG')
    fr.inputs[1].default_value = 0.5
    RL.new(sp.outputs[0], fr.inputs[0])
    prof_ = N('ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    prof_.inputs['From Max'].default_value = 0.34
    RL.new(fr.outputs[0], prof_.inputs['Value'])
    fl = N('ShaderNodeMath', operation='ROUND')
    RL.new(sp.outputs[0], fl.inputs[0])
    wn = N('ShaderNodeTexWhiteNoise', noise_dimensions='2D')
    cb = N('ShaderNodeCombineXYZ')
    RL.new(fl.outputs[0], cb.inputs[0])
    RL.new(sp.outputs[2], cb.inputs[1])
    RL.new(cb.outputs[0], wn.inputs['Vector'])
    c1 = N('ShaderNodeMix', data_type='RGBA')
    RL.new(wn.outputs['Value'], c1.inputs['Factor'])
    c1.inputs['A'].default_value, c1.inputs['B'].default_value = hexc(0xb39a63), hexc(0xd3bf8a)
    c2 = N('ShaderNodeMix', data_type='RGBA')
    RL.new(prof_.outputs['Result'], c2.inputs['Factor'])
    c2.inputs['A'].default_value = hexc(0x59441f)
    RL.new(c1.outputs['Result'], c2.inputs['B'])
    RL.new(c2.outputs['Result'], rp.inputs['Base Color'])
    tw = N('ShaderNodeTexWave', wave_type='BANDS', bands_direction='DIAGONAL')
    tw.inputs['Scale'].default_value = 0.9
    RL.new(at.outputs['Vector'], tw.inputs['Vector'])
    h_ = N('ShaderNodeMath', operation='MULTIPLY_ADD')
    h_.inputs[1].default_value = 0.12
    RL.new(tw.outputs['Fac'], h_.inputs[0])
    RL.new(prof_.outputs['Result'], h_.inputs[2])
    bp = N('ShaderNodeBump')
    bp.inputs['Strength'].default_value, bp.inputs['Distance'].default_value = 0.9, 0.0035
    RL.new(h_.outputs[0], bp.inputs['Height'])
    RL.new(bp.outputs[0], rp.inputs['Normal'])
    rp.inputs['Roughness'].default_value = 0.72
    rp.inputs['Specular IOR Level'].default_value = 0.25
    bm = bmesh.new()
    lay = bm.loops.layers.float_vector.new('rush')
    NN = 14
    PITCH = 0.0085
    for side in range(4):  # 四つの三角。外の縁は枠を巻いて下へ回り込む
        ca, sa = ((1, 0), (0, 1), (-1, 0), (0, -1))[side]
        ho, hi_ = (HZ, HX) if side % 2 == 0 else (HX, HZ)
        rings = []
        for t in (1.0, 1.0, 1.0, 0.97, 0.90, 0.75, 0.55, 0.30, 0.02):
            k_ = len(rings)
            drop = (-0.036, -0.018, -0.006, 0.0, 0.004, 0.005, 0.003, 0.0, -0.002)[k_]
            out_ = (0.004, 0.009, 0.006, 0, 0, 0, 0, 0, 0)[k_]
            row = []
            for i in range(NN + 1):
                u = (i / NN * 2 - 1) * hi_ * t
                v = ho * t + out_
                x_, z_ = (u, v) if side == 0 else (v, u) if side == 1 else (u, -v) if side == 2 else (-v, u)
                row.append((bm.verts.new((x_, -z_, Y0 + 0.010 + drop)), (u / PITCH, (ho * (1 - t) - drop) / PITCH, side)))
            rings.append(row)
        for A_, B_ in zip(rings, rings[1:]):
            for i in range(NN):
                q = [A_[i], A_[i + 1], B_[i + 1], B_[i]]
                f = bm.faces.new([w_[0] for w_ in q])
                f.smooth = True
                for lp, w_ in zip(f.loops, q):
                    lp[lay] = w_[1]
    bm.normal_update()
    for f in bm.faces:
        c_ = f.calc_center_median()
        if f.normal.dot(Vector((c_.x * 2, c_.y * 2, 1.0 if abs(f.normal.z) > 0.5 else 0))) < 0:
            f.normal_flip()
    o = from_bm('chair_rush', bm)
    o.data.materials.append(rm)
    ch = bpy.data.objects['painted_wooden_chair_02_holder']
    IN.objects.link(o)
    o.parent = ch
    bpy.context.view_layer.update()
    s_ = ch.matrix_world.to_scale().x
    o.matrix_parent_inverse = Matrix.Identity(4)
    o.matrix_basis = Matrix.Scale(1 / s_, 4) @ Matrix.Translation((-0.003, -0.048, 0))


if ANTIQUE:
    walnut_chair()
# ---------------- ダビデ像（石膏像）----------------
# 窓辺の奥の角に、高さ約 2m（台座込み）のミケランジェロのダビデ像の石膏像。体を部屋の中（右手前）へ向ける。
# 形は Scan the World の "David (Michelangelo)"（Wikimedia Commons、CC BY-SA 4.0、約 120 万三角形の完全多様体スキャン）。
# モデルの正面は Blender の -Y（three の +z）。質感は焼き込みで年を経た石膏キャストに置き換える
STATUE_GLB = os.environ.get('STATUE_GLB', os.path.expanduser('~/開発/atelier-assets/david/david-stw.stl'))
STATUE_POS = tuple(float(v) for v in os.environ.get('STATUE_POS', '-2.05,-1.55').split(','))
STATUE_ROT = float(os.environ.get('STATUE_ROT', '0.85'))  # three の y 回転。0 で +z（扉）を向く、π/2 で +x（右の壁）
STATUE_H = float(os.environ.get('STATUE_H', '2.0'))
STATUE_DECIMATE = float(os.environ.get('STATUE_DECIMATE', '0.10'))


def plaster_mat():
    """年を経た石膏キャスト: 象牙色のマット、2層 AO（大きな陰り＋巻き毛・目元・指間の深い陰り）、
    曲率による凸部の明るさ、薄い部位の SSS、2層の細かい石膏の粒"""
    m, nt, p, L, N = mat_nodes('in_plaster')
    base = hexc(0xd6cdbd if ANTIQUE else 0xf1eee7)
    ridge = hexc(0xece4d6 if ANTIQUE else 0xf8f6f2)
    dust_mid = hexc(0xab9b82 if ANTIQUE else 0xd1cac0)
    dust_deep = hexc(0x6b5b47 if ANTIQUE else 0xb5ada1)

    ao_w = N('ShaderNodeAmbientOcclusion', samples=16, only_local=True, i_Distance=0.11)
    rng_w = N('ShaderNodeMapRange', i_From__Min=0.25, i_From__Max=0.96)
    L.new(ao_w.outputs['AO'], rng_w.inputs['Value'])
    mix_w = N('ShaderNodeMix', data_type='RGBA')
    mix_w.inputs['A'].default_value = dust_mid
    mix_w.inputs['B'].default_value = base
    L.new(rng_w.outputs['Result'], mix_w.inputs['Factor'])

    ao_t = N('ShaderNodeAmbientOcclusion', samples=16, only_local=True, i_Distance=0.02)
    rng_t = N('ShaderNodeMapRange', i_From__Min=0.15, i_From__Max=0.88)
    L.new(ao_t.outputs['AO'], rng_t.inputs['Value'])
    inv_t = N('ShaderNodeMath', operation='SUBTRACT')
    inv_t.inputs[0].default_value = 1.0
    L.new(rng_t.outputs['Result'], inv_t.inputs[1])
    mul_t = N('ShaderNodeMath', operation='MULTIPLY')
    mul_t.inputs[1].default_value = 0.72
    L.new(inv_t.outputs['Value'], mul_t.inputs[0])
    mix_deep = N('ShaderNodeMix', data_type='RGBA')
    L.new(mul_t.outputs['Value'], mix_deep.inputs['Factor'])
    L.new(mix_w.outputs['Result'], mix_deep.inputs['A'])
    mix_deep.inputs['B'].default_value = dust_deep

    geom = N('ShaderNodeNewGeometry')
    rng_p = N('ShaderNodeMapRange', i_From__Min=0.505, i_From__Max=0.58)
    L.new(geom.outputs['Pointiness'], rng_p.inputs['Value'])
    mix_r = N('ShaderNodeMix', data_type='RGBA')
    L.new(rng_p.outputs['Result'], mix_r.inputs['Factor'])
    L.new(mix_deep.outputs['Result'], mix_r.inputs['A'])
    mix_r.inputs['B'].default_value = ridge

    # 型の継ぎ目や歳月による、ごく弱い色むら
    tc = N('ShaderNodeTexCoord')
    n1 = N('ShaderNodeTexNoise', i_Scale=3.2, i_Detail=5.0, i_Roughness=0.58)
    L.new(tc.outputs['Object'], n1.inputs['Vector'])
    mix2 = N('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY', i_Factor=0.08)
    L.new(mix_r.outputs['Result'], mix2.inputs['A'])
    L.new(n1.outputs['Color'], mix2.inputs['B'])
    L.new(mix2.outputs['Result'], p.inputs['Base Color'])

    # 本物のつや消し石膏キャスト（角度依存のテカリを避けてマットに保つ）
    rng_r = N('ShaderNodeMapRange', i_From__Min=0.25, i_From__Max=0.95, i_To__Min=0.94, i_To__Max=0.80)
    L.new(ao_w.outputs['AO'], rng_r.inputs['Value'])
    L.new(rng_r.outputs['Result'], p.inputs['Roughness'])
    p.inputs['Specular IOR Level'].default_value = 0.20
    p.inputs['Subsurface Weight'].default_value = 0.05
    p.inputs['Subsurface Scale'].default_value = 0.006
    try:
        p.inputs['Subsurface Radius'].default_value = (1.0, 0.72, 0.45)
    except Exception:
        pass

    # 石膏の2層微粒グレイン
    n_mid = N('ShaderNodeTexNoise', i_Scale=480.0, i_Detail=3.0, i_Roughness=0.65)
    L.new(tc.outputs['Object'], n_mid.inputs['Vector'])
    n_fine = N('ShaderNodeTexNoise', i_Scale=1800.0, i_Detail=2.0)
    L.new(tc.outputs['Object'], n_fine.inputs['Vector'])
    bump1 = N('ShaderNodeBump', i_Strength=0.16, i_Distance=0.0004)
    L.new(n_mid.outputs['Fac'], bump1.inputs['Height'])
    bump2 = N('ShaderNodeBump', i_Strength=0.14, i_Distance=0.00018)
    L.new(n_fine.outputs['Fac'], bump2.inputs['Height'])
    L.new(bump1.outputs['Normal'], bump2.inputs['Normal'])
    L.new(bump2.outputs['Normal'], p.inputs['Normal'])
    return m


def statue():
    before = set(bpy.data.objects)
    if STATUE_GLB.lower().endswith('.stl'):
        bpy.ops.wm.stl_import(filepath=STATUE_GLB)
    else:
        bpy.ops.import_scene.gltf(filepath=STATUE_GLB)
    objs = [o for o in bpy.data.objects if o not in before]
    for o in objs:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        IN.objects.link(o)
    pm = plaster_mat()
    meshes = [o for o in objs if o.type == 'MESH']
    for o in meshes:
        o.data.materials.clear()
        o.data.materials.append(pm)
        # 元の UV は要らない（複数枚あると、焼き込み用の UV を足せない）
        while o.data.uv_layers:
            o.data.uv_layers.remove(o.data.uv_layers[0])
        # glTF の三角形が分離している場合に頂点を結合し、スムーズ法線と連続 UV が効くようにする
        if not STATUE_GLB.lower().endswith('.stl'):
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
            bm.to_mesh(o.data)
            bm.free()
        for poly in o.data.polygons:
            poly.use_smooth = True
        if STATUE_DECIMATE < 1.0:
            mod = o.modifiers.new('decimate', 'DECIMATE')
            mod.ratio = STATUE_DECIMATE
            bpy.context.view_layer.objects.active = o
            for sel in bpy.context.view_layer.objects:
                sel.select_set(sel == o)
            bpy.ops.object.modifier_apply(modifier=mod.name)
    holder = node('statue_holder')
    for r in [o for o in objs if o.parent is None]:
        r.parent = holder
    bpy.context.view_layer.update()
    def verts():
        return [o.matrix_world @ v.co for o in holder.children_recursive if o.type == 'MESH' for v in o.data.vertices]
    pts = verts()
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    s = STATUE_H / (hi.z - lo.z)
    # 足もとの台座の中心を原点に（腕や脚が片寄って出るので、外形の中心ではなく台座の位置で置く）
    foot = [p for p in pts if p.z < lo.z + 0.08 * (hi.z - lo.z)]
    fx = (min(p.x for p in foot) + max(p.x for p in foot)) / 2
    fy = (min(p.y for p in foot) + max(p.y for p in foot)) / 2
    for r in holder.children:
        r.location -= Vector((fx, fy, lo.z))
    holder.matrix_basis = Matrix.Translation(tb((STATUE_POS[0], 0, STATUE_POS[1]))) @ rot3((0, STATUE_ROT, 0)) @ Matrix.Scale(s, 4)
    bpy.context.view_layer.update()
    # 床に接地して絶対に見えない台座の真裏（底面）を削り、顔や体へ UV 面積を多く割り当てる
    for o in meshes:
        bm_c = bmesh.new()
        bm_c.from_mesh(o.data)
        mw_c = o.matrix_world
        nmat = mw_c.to_3x3().inverted().transposed()
        to_del = [
            f for f in bm_c.faces
            if (mw_c @ f.calc_center_median()).z < 0.008 and (nmat @ f.normal).normalized().z < -0.75
        ]
        if to_del:
            bmesh.ops.delete(bm_c, geom=to_del, context='FACES')
            bm_c.to_mesh(o.data)
            print(f'STATUE culled {len(to_del)} hidden bottom faces')
        bm_c.free()
    w = verts()
    print('STATUE bbox three x', round(min(p.x for p in w), 3), round(max(p.x for p in w), 3),
          'z', round(-max(p.y for p in w), 3), round(-min(p.y for p in w), 3), 'h', round(max(p.z for p in w), 3), 'scale', round(s, 3))
    return holder


statue()

# ---------------- 棚 ----------------
if ANTIQUE:
    age(M['wood'], edge=0x9c7450, edge_amt=0.6, radius=0.005, dirt=0x140c07, dirt_amt=0.45, dist=0.03)
    scratches(M['wood'], 0.3, 8.0, 0x9a744e)
shelf = node('shelf', pos=(-2.38, 0, 0.55), rot=(0, math.pi / 2, 0))
SW, SH, SD, ST = 0.42, 0.9, 0.32, 0.018
# 板どうしは重ねない（重なると、焼き込みで黒くなった面が角にちらつく）
box(ST, SH - ST, SD, M['wood'], shelf, (-SW / 2 + ST / 2, (SH - ST) / 2, 0), bevel=0.003)
box(ST, SH - ST, SD, M['wood'], shelf, (SW / 2 - ST / 2, (SH - ST) / 2, 0), bevel=0.003)
box(SW, ST, SD, M['wood'], shelf, (0, SH - ST / 2, 0), bevel=0.003)
box(SW - 2 * ST, ST, SD, M['wood'], shelf, (0, ST / 2 + 0.04, 0), bevel=0.003)
box(SW - 0.01, 0.04, 0.012, M['wood'], shelf, (0, 0.02, SD / 2 - 0.02), bevel=0.002)
box(SW - 2 * ST, SH - 0.06, 0.008, M['wood'], shelf, (0, SH / 2 + 0.02, -SD / 2 + 0.004), bevel=0)
for y in (0.3, 0.6):
    box(SW - 2 * ST, 0.015, SD - 0.01, M['wood'], shelf, (0, y, 0.005), bevel=0.002)
# 本（布の背表紙）
cols = [P['white'], P['terracotta'], P['sage'], 0x2b2b2b, 0xe9e2d4, P['sageDeep']]
if ANTIQUE:  # 革の背表紙
    cols = [0x5e2420, 0x2f4a3a, 0x6b4527, 0x2a3346, 0x9b7650, 0x3a2a1e]
for i in range(6):
    w = 0.03 + (i % 3) * 0.006
    h = 0.2 + (i % 2) * 0.04
    bm_ = pbr(f'in_book{i}', 'rough_linen', 3.0, hexc(cols[i]), 0.95, normal=0.8, rough=0.8, spec=0.3)
    box(w, h, 0.2, bm_, shelf, (-0.15 + i * 0.047, 0.3 + 0.0075 + h / 2, 0.0), (0, 0, 0.0 if i < 5 else -0.12), bevel=0.003, name='book')

exec(compile(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'interior_props.py')).read(), 'interior_props.py', 'exec'))

# ---------------- 灯り ----------------
# デスクライトの電球（モデルの傘の中に小さな面光源）
lamp = bpy.data.lights.new('desk_bulb', 'POINT')
lamp.energy = float(os.environ.get('BULB', '25'))
lamp.color = (1.0, 0.74, 0.48) if ANTIQUE else (1.0, 0.82, 0.62)
lamp.shadow_soft_size = 0.03
lo_ = bpy.data.objects.new('desk_bulb', lamp)
IN.objects.link(lo_)
lo_.location = tb((LAMP_X + 0.17, 1.2 + LAMP_UP, -1.55 + LAMP_DZ))
# 点いている電球（ランプのモデルに付いている電球を、暖かく光らせる。傘の内側もこの光で明るくなる）
_bp = next(n for n in bpy.data.materials['desk_lamp_arm_01_light'].node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
for _k in ('Base Color', 'Emission Color', 'Emission Strength'):
    for _l in list(_bp.inputs[_k].links):
        bpy.data.materials['desk_lamp_arm_01_light'].node_tree.links.remove(_l)
_bp.inputs['Base Color'].default_value = (1.0, 0.80, 0.5, 1)
_bp.inputs['Emission Color'].default_value = (1.0, 0.62, 0.28, 1)
_bp.inputs['Emission Strength'].default_value = float(os.environ.get('GLOW', '22'))
# 天井からのやわらかい明かり（曇りの日の室内の回り込みを補う）
fill = bpy.data.lights.new('ceiling_fill', 'AREA')
fill.shape = 'RECTANGLE'
fill.size = 3.5
fill.size_y = 2.5
fill.energy = float(os.environ.get('FILL', '105' if ANTIQUE else '120'))
fill.color = (1.0, 0.86, 0.7) if ANTIQUE else (1.0, 0.95, 0.9)
fo = bpy.data.objects.new('ceiling_fill', fill)
IN.objects.link(fo)
fo.location = tb((0.05, H - 0.05, 0.1))
fo.rotation_euler = (0, 0, 0)  # 下向き
fo.visible_camera = False

if ANTIQUE:  # 白い幅木は腰板の中に埋まるので消す
    for o in [o for o in bpy.data.objects if o.name.startswith('skirting')]:
        bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.wm.save_as_mainfile(filepath=os.environ.get('SAVE', f'{WORK}/atelier.blend'))
print('INTERIOR OK')
