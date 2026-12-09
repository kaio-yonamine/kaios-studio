# 室内をフォトリアルに作る（photo.blend → atelier.blend）
# 配置は src/scripts/atelier/scene.ts と同じ（three の座標で書き、Blender へ変換して置く）。
# 質感と小物は Poly Haven（CC0）。光は外の空（HDRI）が窓と扉から入る＋デスクライト。
#   Blender -b --python interior.py
import bpy, bmesh, math, os, random, sys
import numpy as np
from mathutils import Matrix, Vector

ASSETS = os.environ.get('ASSETS', os.path.expanduser('~/開発/atelier-assets/ph'))
REPO = os.environ.get('REPO', os.path.expanduser('~/開発/kaios-studio'))
random.seed(5)

bpy.ops.wm.open_mainfile(filepath='/tmp/blend/photo.blend')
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

box(RW, 0.02, RD, M['floor'], pos=(RCX, -0.01, RCZ), bevel=0, name='floor')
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

# 幅木
box(RW, 0.08, 0.015, M['white'], pos=(RCX, 0.04, z0 + 0.012), name='skirting')
box(0.015, 0.08, RD, M['white'], pos=(x0 + 0.012, 0.04, RCZ), name='skirting')
box(0.015, 0.08, RD, M['white'], pos=(x1 - 0.012, 0.04, RCZ), name='skirting')

# ---------------- 机 ----------------
desk = node('desk', pos=(0, 0, -1.55))
box(1.7, 0.045, 0.82, M['wood'], desk, (0, 0.7375, 0), bevel=0.006, name='desk_top')
for x, z in ((-0.8, -0.36), (0.8, -0.36), (-0.8, 0.36), (0.8, 0.36)):
    box(0.045, 0.715, 0.045, M['wood'], desk, (x, 0.3575, z), bevel=0.004, name='desk_leg')
box(1.555, 0.06, 0.02, M['wood'], desk, (0, 0.68, 0.36), name='desk_apron')
box(1.555, 0.06, 0.02, M['wood'], desk, (0, 0.68, -0.36), name='desk_apron')

# ---------------- 机の上 ----------------
PAPER = dict(x=0, y=0.782, z=-1.25, w=0.62, d=0.44)
box(PAPER['w'], 0.002, PAPER['d'], M['paper'], pos=(PAPER['x'], PAPER['y'] - 0.001, PAPER['z']), bevel=0, name='paper')
for i in range(5):
    box(0.3, 0.004, 0.42, M['paper'], pos=(-0.56, 0.762 + i * 0.004, -1.48), rot=(0, 0.18 + i * 0.05, 0), bevel=0.0008, name='paper_stack')

# 筆立て（ガラスの瓶）と筆
jar = node('jar', pos=(0.52, 0.825, -1.7))
cyl(0.055, 0.05, 0.13, M['glass'], jar, open_=True, name='jar')
cyl(0.05, 0.05, 0.006, M['glass'], jar, (0, -0.062, 0), name='jar_bottom')
BRUSH = [(0.3, 0.006, (0.12, 0.05), 'flat'), (0.26, 0.005, (-0.1, 0.12), 'round'), (0.32, 0.0045, (0.02, -0.14), 'round'), (0.22, 0.004, (-0.16, -0.06), 'pencil')]
for i, (ln, r, tilt, tip) in enumerate(BRUSH):
    g = node(f'brush{i}', jar, (0, -0.055, 0), (tilt[0], 0, tilt[1]))
    cyl(r, r * 0.8, ln, M['wood'] if tip == 'pencil' else (M['dark'] if i % 2 == 0 else M['terra_paint']), g, (0, ln / 2, 0), seg=12)
    cyl(r * 1.15, r * 1.2, 0.035, M['metal'], g, (0, ln + 0.017, 0), seg=12)
    if tip == 'flat':
        box(r * 3.2, 0.04, r * 1.2, M['dark'], g, (0, ln + 0.055, 0), bevel=0.001)
    else:
        cyl(0, r * (1 if tip == 'pencil' else 1.5), 0.025 if tip == 'pencil' else 0.045, M['wood'] if tip == 'pencil' else M['dark'], g, (0, ln + 0.055, 0), seg=12)

# インク瓶
ink = node('ink', pos=(0.38, 0.79, -1.58))
box(0.07, 0.06, 0.07, M['ink'], ink, bevel=0.008)
cyl(0.018, 0.018, 0.025, M['dark'], ink, (0, 0.043, 0), seg=20)
# 机に置いた筆
b = node('desk_brush', pos=(0.43, 0.768, -1.18), rot=(0, -0.5, 0))
cyl(0.005, 0.004, 0.26, M['dark'], b, rot=(0, 0, math.pi / 2), seg=12)
cyl(0, 0.008, 0.05, M['dark'], b, (0.155, 0, 0), (0, 0, -math.pi / 2), seg=12)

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
SKETCH = '/tmp/blend/sketch.png'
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
easel = node('easel', pos=(1.75, 0, -0.55), rot=(0, -0.55, 0))
box(0.035, 1.85, 0.025, M['wood'], easel, (-0.28, 0.9, 0), (0, 0, -0.1), bevel=0.004)
box(0.035, 1.85, 0.025, M['wood'], easel, (0.28, 0.9, 0), (0, 0, 0.1), bevel=0.004)
box(0.03, 1.7, 0.025, M['wood'], easel, (0, 0.85, -0.32), (-0.2, 0, 0), bevel=0.004)
box(0.7, 0.025, 0.06, M['wood'], easel, (0, 0.78, 0.04), bevel=0.004)
box(0.74, 0.92, 0.025, M['white'], easel, (0, 1.252, 0.05), (-0.06, 0, 0), bevel=0.003, name='canvas')
plane(0.72, 0.9, image_mat('in_portrait', f'{REPO}/public/atelier/portrait.webp', 0.8), easel, (0, 1.252, 0.064), (-0.06, 0, 0), name='portrait')

# ---------------- ラグ ----------------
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
    paint = flat('lamp_paint', '#d9583a', rough=0.32, metal=0.0, coat=0.6)
    steel = flat('lamp_steel', '#8e8e8e', rough=0.28, metal=1.0)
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
# 窓辺の角の観葉植物
model('potted_plant_01', (-2.2, 0, -1.6), rot_y=0.4, height=1.05)

# ---------------- 棚と封筒 ----------------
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
# 封筒
env = node('envelope', shelf, (0, SH + 0.003, 0.02), (0, 0.2, 0))
box(0.24, 0.003, 0.16, M['paper'], env, bevel=0.0008)
bm = bmesh.new()
vs = [bm.verts.new(v) for v in ((-0.118, 0.078, 0.0018), (0, -0.012, 0.0018), (0.118, 0.078, 0.0018))]
bm.faces.new(vs)
flap = from_bm('flap', bm)
flap.data.materials.append(M['paper'])
put(flap, env, (0, 0, 0), (0, 0, 0))
# 本（布の背表紙）
cols = [P['white'], P['terracotta'], P['sage'], 0x2b2b2b, 0xe9e2d4, P['sageDeep']]
for i in range(6):
    w = 0.03 + (i % 3) * 0.006
    h = 0.2 + (i % 2) * 0.04
    bm_ = pbr(f'in_book{i}', 'rough_linen', 3.0, hexc(cols[i]), 0.95, normal=0.8, rough=0.8, spec=0.3)
    box(w, h, 0.2, bm_, shelf, (-0.15 + i * 0.047, 0.3 + 0.0075 + h / 2, 0.0), (0, 0, 0.0 if i < 5 else -0.12), bevel=0.003, name='book')

# ---------------- 灯り ----------------
# デスクライトの電球（モデルの傘の中に小さな面光源）
lamp = bpy.data.lights.new('desk_bulb', 'POINT')
lamp.energy = float(os.environ.get('BULB', '25'))
lamp.color = (1.0, 0.82, 0.62)
lamp.shadow_soft_size = 0.03
lo_ = bpy.data.objects.new('desk_bulb', lamp)
IN.objects.link(lo_)
lo_.location = tb((LAMP_X + 0.17, 1.2 + LAMP_UP, -1.55 + LAMP_DZ))
# 天井からのやわらかい明かり（曇りの日の室内の回り込みを補う）
fill = bpy.data.lights.new('ceiling_fill', 'AREA')
fill.shape = 'RECTANGLE'
fill.size = 3.5
fill.size_y = 2.5
fill.energy = float(os.environ.get('FILL', '120'))
fill.color = (1.0, 0.95, 0.9)
fo = bpy.data.objects.new('ceiling_fill', fill)
IN.objects.link(fo)
fo.location = tb((0.05, H - 0.05, 0.1))
fo.rotation_euler = (0, 0, 0)  # 下向き
fo.visible_camera = False

bpy.ops.wm.save_as_mainfile(filepath='/tmp/blend/atelier.blend')
print('INTERIOR OK')
