# アトリエの外観を Blender で作る（Z 上向き。three.js 側の座標は (x, y, z)_three = (x, z, -y)_blender）
import bpy, bmesh, math, random
from mathutils import Vector, Matrix

random.seed(7)
FONT = '/tmp/kaushan.ttf'

# three 側の部屋の寸法（exterior.ts の ROOM / DOOR と一致させる）
X0, X1 = -2.6, 2.7
Z0, Z1 = -2.0, 2.6  # three の z。Blender では y = -z
H = 3.0
T = 0.12
RIDGE = 4.35
CX = (X0 + X1) / 2
DW, DH = 1.0, 2.15
DL, DR = CX - DW / 2, CX + DW / 2
YF = -(Z1 + T)  # 正面の外側の面（Blender y）
YB = -(Z0 - 0.01 - T)  # 奥の外側の面
WIN = [(CX - 1.55, 1.55), (CX + 1.55, 1.55)]  # 窓の中心 (x, z)
WW, WH = 0.98, 1.18

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

scene = bpy.context.scene


def col(name):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in scene.collection.children:
        scene.collection.children.link(c)
    return c


GROUPS = {g: col(g) for g in ['Front', 'Rest', 'Door', 'Ground', 'Cutters']}


def link(o, group):
    for c in o.users_collection:
        c.objects.unlink(o)
    GROUPS[group].objects.link(o)
    return o


# ---------------- マテリアル ----------------
def hexc(h, a=1.0):
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (lin(r), lin(g), lin(b), a)


def material(name, base, rough=0.6, metal=0.0, noise=0.0, noise_scale=8.0, bump=0.0, base2=None, wood=False, spec=0.4):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes['Principled BSDF']
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    if 'Specular IOR Level' in p.inputs:
        p.inputs['Specular IOR Level'].default_value = spec
    tc = nt.nodes.new('ShaderNodeTexCoord')
    if wood:
        w = nt.nodes.new('ShaderNodeTexWave')
        w.wave_type = 'BANDS'
        w.bands_direction = 'Z'
        w.inputs['Scale'].default_value = 3.0
        w.inputs['Distortion'].default_value = 6.0
        w.inputs['Detail'].default_value = 3.0
        nt.links.new(tc.outputs['Object'], w.inputs['Vector'])
        ramp = nt.nodes.new('ShaderNodeValToRGB')
        ramp.color_ramp.elements[0].color = hexc(base)
        ramp.color_ramp.elements[1].color = hexc(base2 or base)
        nt.links.new(w.outputs['Fac'], ramp.inputs['Fac'])
        nt.links.new(ramp.outputs['Color'], p.inputs['Base Color'])
    elif noise > 0:
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = noise_scale
        n.inputs['Detail'].default_value = 6.0
        nt.links.new(tc.outputs['Object'], n.inputs['Vector'])
        ramp = nt.nodes.new('ShaderNodeValToRGB')
        ramp.color_ramp.elements[0].position = 0.5 - noise
        ramp.color_ramp.elements[1].position = 0.5 + noise
        ramp.color_ramp.elements[0].color = hexc(base)
        ramp.color_ramp.elements[1].color = hexc(base2 or base)
        nt.links.new(n.outputs['Fac'], ramp.inputs['Fac'])
        nt.links.new(ramp.outputs['Color'], p.inputs['Base Color'])
        if bump:
            bp = nt.nodes.new('ShaderNodeBump')
            bp.inputs['Strength'].default_value = bump
            bp.inputs['Distance'].default_value = 0.01
            nt.links.new(n.outputs['Fac'], bp.inputs['Height'])
            nt.links.new(bp.outputs['Normal'], p.inputs['Normal'])
    else:
        p.inputs['Base Color'].default_value = hexc(base)
    return m


M = {
    'paint': material('paint', '#efece6', 0.7, noise=0.25, noise_scale=40, base2='#f6f4ef', bump=0.05),
    'trim': material('trim', '#faf8f4', 0.5),
    'plinth': material('plinth', '#b9b4ac', 0.85, noise=0.35, noise_scale=25, base2='#cbc6be', bump=0.2),
    'roof': material('roof', '#3c3f42', 0.42, metal=0.35, noise=0.15, noise_scale=6, base2='#46494c'),
    'door': material('door', '#5c7356', 0.5, noise=0.15, noise_scale=30, base2='#64795e'),
    'wood': material('wood', '#c9a47a', 0.6, wood=True, base2='#d6b58c'),
    'darkwood': material('darkwood', '#86684b', 0.7, wood=True, base2='#957657'),
    'glass': material('glass', '#33434a', 0.06, spec=0.8),
    'terracotta': material('terracotta', '#b0603c', 0.8, noise=0.3, noise_scale=20, base2='#c4734d', bump=0.1),
    'leaf': material('leaf', '#5f7552', 0.8, noise=0.4, noise_scale=12, base2='#87996f', bump=0.3),
    'leafdeep': material('leafdeep', '#4a5e43', 0.8, noise=0.4, noise_scale=10, base2='#6b7f5d', bump=0.3),
    'conifer': material('conifer', '#4f6448', 0.85, noise=0.45, noise_scale=9, base2='#718666', bump=0.5),
    'bark': material('bark', '#6e5741', 0.9, noise=0.4, noise_scale=30, base2='#8c735a', bump=0.4),
    'grass': material('grass', '#b9c4a4', 0.95, noise=0.35, noise_scale=3, base2='#ccd5b8', bump=0.1),
    'stone': material('stone', '#cfc6b9', 0.9, noise=0.35, noise_scale=12, base2='#e0d8cc', bump=0.3),
    'gravel': material('gravel', '#d9d1c4', 0.95, noise=0.45, noise_scale=60, base2='#c7bfb1', bump=0.4),
    'brass': material('brass', '#b08b4f', 0.35, metal=0.9),
    'ink': material('ink', '#1d1d1d', 0.6),
    'lamp': material('lamp', '#fff6e0', 0.3),
}


# ---------------- 形の部品 ----------------
def apply_all(o):
    bpy.context.view_layer.objects.active = o
    for ob in bpy.context.selected_objects:
        ob.select_set(False)
    o.select_set(True)
    for md in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=md.name)


def box(name, x0, x1, y0, y1, z0, z1, mat, group='Front', bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
    o = bpy.context.object
    o.name = name
    o.scale = (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))
    bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(M[mat])
    if bevel:
        b = o.modifiers.new('bevel', 'BEVEL')
        b.width = bevel
        b.segments = 2
        b.limit_method = 'ANGLE'
        apply_all(o)
    return link(o, group)


def cutter(name, x0, x1, y0, y1, z0, z1):
    o = box(name, x0, x1, y0, y1, z0, z1, 'trim', 'Cutters')
    o.hide_render = True
    return o


def subtract(o, cutters):
    for c in cutters:
        md = o.modifiers.new('cut', 'BOOLEAN')
        md.operation = 'DIFFERENCE'
        md.object = c
        md.solver = 'EXACT'
    apply_all(o)


def cyl(name, x, y, z, r, depth, mat, group='Front', verts=24, r2=None, rot=None):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r, radius2=r if r2 is None else r2, depth=depth, location=(x, y, z))
    o = bpy.context.object
    o.name = name
    if rot:
        o.rotation_euler = rot
        bpy.ops.object.transform_apply(rotation=True)
    o.data.materials.append(M[mat])
    bpy.ops.object.shade_smooth()
    return link(o, group)


def blob(name, x, y, z, r, mat, group, sx=1, sy=1, sz=1, strength=0.35, scale=2.5, sub=2):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=r, location=(x, y, z))
    o = bpy.context.object
    o.name = name
    o.scale = (sx, sy, sz)
    tex = bpy.data.textures.new(name + '_n', 'CLOUDS')
    tex.noise_scale = r * 0.6
    d = o.modifiers.new('disp', 'DISPLACE')
    d.texture = tex
    d.strength = r * strength
    d.mid_level = 0.5
    apply_all(o)
    o.data.materials.append(M[mat])
    bpy.ops.object.shade_smooth()
    return link(o, group)


openings_front = [
    cutter('cut_door', DL, DR, YF - 0.5, YF + T + 0.5, -0.1, DH),
] + [cutter(f'cut_win{i}', wx - WW / 2, wx + WW / 2, YF - 0.5, YF + T + 0.5, wz - WH / 2, wz + WH / 2) for i, (wx, wz) in enumerate(WIN)]

# ---------------- 土台と壁 ----------------
plinth = box('plinth', X0 - T - 0.03, X1 + T + 0.03, YF - 0.03, YB + 0.03, -0.05, 0.22, 'plinth', 'Rest', bevel=0.01)
subtract(plinth, [cutter('cut_plinth_in', X0 - 0.015, X1 + 0.015, YF + T - 0.015, YB - T + 0.015, -0.5, 1.0), cutter('cut_plinth_door', DL, DR, YF - 0.5, YF + T + 0.5, 0.0, 1.0)])

front = box('wall_front', X0 - T, X1 + T, YF, YF + T, 0.2, H, 'paint')
subtract(front, openings_front)
box('wall_left', X0 - T - 0.01, X0 - 0.01, YF + T, YB - T, 0.2, H, 'paint', 'Rest')
box('wall_right', X1, X1 + T, YF + T, YB - T, 0.2, H, 'paint', 'Rest')
box('wall_back', X0 - T, X1 + T, YB - T, YB, 0.2, H, 'paint', 'Rest')


def gable(name, y, group):
    half = (X1 - X0) / 2 + T
    bm = bmesh.new()
    vs = [bm.verts.new((CX - half, y, H)), bm.verts.new((CX + half, y, H)), bm.verts.new((CX, y, RIDGE))]
    f = bm.faces.new(vs)
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in r['geom']:
        if isinstance(v, bmesh.types.BMVert):
            v.co.y += T
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    o.data.materials.append(M['paint'])
    return link(o, group)


g_front = gable('gable_front', YF, 'Front')
oculus_cut = cyl('cut_oculus', CX, YF + T / 2, H + 0.55, 0.24, 1.0, 'trim', 'Cutters', 32, rot=(math.pi / 2, 0, 0))
oculus_cut.hide_render = True
subtract(g_front, [oculus_cut])
gable('gable_back', YB - T, 'Rest')
# 丸窓の枠とガラス
oc_ring = cyl('oculus_ring', CX, YF - 0.01, H + 0.55, 0.29, 0.06, 'trim', 'Front', 40, rot=(math.pi / 2, 0, 0))
oc_hole = cyl('cut_oc_ring', CX, YF - 0.01, H + 0.55, 0.22, 0.2, 'trim', 'Cutters', 40, rot=(math.pi / 2, 0, 0))
oc_hole.hide_render = True
subtract(oc_ring, [oc_hole])
cyl('oculus_glass', CX, YF + 0.05, H + 0.55, 0.23, 0.01, 'glass', 'Front', 40, rot=(math.pi / 2, 0, 0))
box('oculus_bar', CX - 0.22, CX + 0.22, YF + 0.03, YF + 0.045, H + 0.54, H + 0.56, 'trim', 'Front')
box('oculus_bar2', CX - 0.01, CX + 0.01, YF + 0.03, YF + 0.045, H + 0.33, H + 0.77, 'trim', 'Front')

# 縦張りの押縁（正面・破風・側面）
def battens(name, xs, y, z_top_fn, depth, group, cutters=None, axis='x'):
    objs = []
    for i, x in enumerate(xs):
        zt = z_top_fn(x)
        if axis == 'x':
            o = box(f'{name}{i}', x - 0.025, x + 0.025, y - depth, y, 0.22, zt, 'paint', group, bevel=0.004)
        else:
            o = box(f'{name}{i}', y - depth, y, x - 0.025, x + 0.025, 0.22, zt, 'paint', group, bevel=0.004)
        objs.append(o)
    # まとめて、窓と扉の穴を抜く
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    j = bpy.context.object
    j.name = name
    if cutters:
        subtract(j, cutters)
    return j


def top_front(x):
    half = (X1 - X0) / 2 + T
    return H + max(0.0, (RIDGE - H) * (1 - abs(x - CX) / half)) - 0.03


xs = [X0 - T + 0.1 + i * 0.3 for i in range(int((X1 - X0 + 2 * T - 0.15) / 0.3) + 1)]
oc2 = cyl('cut_oculus2', CX, YF, H + 0.55, 0.3, 1.0, 'trim', 'Cutters', 32, rot=(math.pi / 2, 0, 0))
oc2.hide_render = True
big = [cutter('cut_door2', DL - 0.08, DR + 0.08, YF - 0.5, YF + 0.5, -0.1, DH + 0.1)] + [
    cutter(f'cut_win2_{i}', wx - WW / 2 - 0.08, wx + WW / 2 + 0.08, YF - 0.5, YF + 0.5, wz - WH / 2 - 0.12, wz + WH / 2 + 0.08) for i, (wx, wz) in enumerate(WIN)
]
battens('battens_front', xs, YF, top_front, 0.022, 'Front', big + [oc2])
ys = [YF + 0.2 + i * 0.3 for i in range(int((YB - YF - 0.3) / 0.3) + 1)]
battens('battens_left', ys, X0 - T - 0.01, lambda x: H - 0.03, 0.022, 'Rest', None, axis='y')
battens('battens_right', ys, X1 + T + 0.022, lambda x: H - 0.03, 0.022, 'Rest', None, axis='y')

# 角の見切り板
for x in (X0 - T - 0.04, X1 + T - 0.06):
    box('corner_f', x, x + 0.1, YF - 0.03, YF + 0.07, 0.2, H, 'trim', 'Front', bevel=0.005)
    box('corner_b', x, x + 0.1, YB - 0.07, YB + 0.03, 0.2, H, 'trim', 'Rest', bevel=0.005)
# 幕板（壁と屋根の取り合い）
box('frieze_f', X0 - T - 0.04, X1 + T + 0.04, YF - 0.04, YF + 0.06, H - 0.16, H, 'trim', 'Front', bevel=0.005)

# ---------------- 屋根 ----------------
OV = 0.35
half = (X1 - X0) / 2 + T + OV
rise = (RIDGE - H) * (half / ((X1 - X0) / 2 + T))
ang = math.atan2(rise, half)
slope = math.hypot(half, rise)
ry0, ry1 = YF - 0.32, YB + 0.32
for side in (-1, 1):
    bpy.ops.mesh.primitive_cube_add(size=1)
    r = bpy.context.object
    r.name = f'roof{side}'
    r.scale = (slope, ry1 - ry0, 0.08)
    bpy.ops.object.transform_apply(scale=True)
    r.rotation_euler = (0, side * ang, 0)
    bpy.ops.object.transform_apply(rotation=True)
    eave_z = RIDGE - rise
    r.location = (CX + side * half / 2, (ry0 + ry1) / 2, (RIDGE + eave_z) / 2 + 0.06)
    r.data.materials.append(M['roof'])
    bev = r.modifiers.new('bevel', 'BEVEL')
    bev.width = 0.01
    apply_all(r)
    link(r, 'Rest')
    # 立はぜ（屋根の継ぎ目）: 棟から軒へ流れる向きに、奥行き方向へ等間隔
    n = int((ry1 - ry0) / 0.42)
    for i in range(1, n):
        y = ry0 + (ry1 - ry0) * i / n
        bpy.ops.mesh.primitive_cube_add(size=1)
        s = bpy.context.object
        s.name = f'seam{side}_{i}'
        s.scale = (slope, 0.025, 0.035)
        bpy.ops.object.transform_apply(scale=True)
        s.rotation_euler = (0, side * ang, 0)
        bpy.ops.object.transform_apply(rotation=True)
        s.location = (CX + side * half / 2, y, (RIDGE + eave_z) / 2 + 0.1)
        s.data.materials.append(M['roof'])
        link(s, 'Rest')
    # 破風板（正面側の屋根の縁）
    bpy.ops.mesh.primitive_cube_add(size=1)
    fb = bpy.context.object
    fb.name = f'fascia{side}'
    fb.scale = (slope, 0.04, 0.16)
    bpy.ops.object.transform_apply(scale=True)
    fb.rotation_euler = (0, side * ang, 0)
    bpy.ops.object.transform_apply(rotation=True)
    fb.location = (CX + side * half / 2, ry0 - 0.02, (RIDGE + eave_z) / 2 + 0.0)
    fb.data.materials.append(M['trim'])
    link(fb, 'Front')
# 棟包み
box('ridge', CX - 0.09, CX + 0.09, ry0, ry1, RIDGE + 0.07, RIDGE + 0.15, 'roof', 'Rest', bevel=0.01)
# 煙突
box('chimney', CX + 1.05, CX + 1.4, YB - 1.4, YB - 1.05, RIDGE - 0.9, RIDGE + 0.55, 'plinth', 'Rest', bevel=0.01)
box('chimney_cap', CX + 1.01, CX + 1.44, YB - 1.44, YB - 1.01, RIDGE + 0.55, RIDGE + 0.62, 'roof', 'Rest', bevel=0.005)

# ---------------- 扉 ----------------
FZ = YF - 0.0
for (x0, x1) in ((DL - 0.1, DL), (DR, DR + 0.1)):
    box('casing', x0, x1, FZ - 0.04, FZ + 0.02, 0.0, DH + 0.1, 'trim', 'Front', bevel=0.006)
box('casing_top', DL - 0.14, DR + 0.14, FZ - 0.06, FZ + 0.02, DH, DH + 0.14, 'trim', 'Front', bevel=0.008)
box('threshold', DL - 0.02, DR + 0.02, FZ - 0.02, FZ + T, 0.18, 0.22, 'darkwood', 'Front')
# 扉の内側の見込み（開いたときに見える壁の厚み）
box('jamb_l', DL, DL + 0.02, FZ, FZ + T + 0.01, 0.2, DH, 'trim', 'Front')
box('jamb_r', DR - 0.02, DR, FZ, FZ + T + 0.01, 0.2, DH, 'trim', 'Front')
box('jamb_t', DL, DR, FZ, FZ + T + 0.01, DH - 0.02, DH, 'trim', 'Front')

# 扉の板（蝶番の位置を原点にする）
HX, HY = DL + 0.02, FZ + T / 2
dw = DW - 0.04
leaf = box('door_leaf', 0, dw, -0.025, 0.025, 0.22, DH - 0.01, 'door', 'Door', bevel=0.006)
parts = [leaf]
for (z0, z1) in ((0.36, 1.05), (1.2, 2.0)):
    parts.append(box('door_panel', 0.13, dw - 0.13, -0.04, -0.02, z0, z1, 'door', 'Door', bevel=0.012))
# 小窓（上の鏡板の代わりに細いガラス）
parts.append(box('door_glass', 0.24, dw - 0.24, -0.045, -0.03, 1.4, 1.85, 'glass', 'Door'))
parts.append(cyl('knob_rose', dw - 0.1, -0.03, 1.05, 0.035, 0.02, 'brass', 'Door', 20, rot=(math.pi / 2, 0, 0)))
parts.append(box('knob_lever', dw - 0.24, dw - 0.09, -0.075, -0.055, 1.04, 1.065, 'brass', 'Door', bevel=0.006))
parts.append(cyl('kick', dw / 2, -0.03, 0.26, 0.0, 0.0, 'brass', 'Door', 4))
bpy.ops.object.select_all(action='DESELECT')
for o in parts:
    o.select_set(True)
bpy.context.view_layer.objects.active = leaf
bpy.ops.object.join()
door = bpy.context.object
door.name = 'Door'
door.location = (HX, HY, 0)

# 庇（扉の上）
box('canopy', DL - 0.35, DR + 0.35, FZ - 0.62, FZ, DH + 0.42, DH + 0.48, 'roof', 'Front', bevel=0.008)
for x in (DL - 0.25, DR + 0.25):
    box('bracket', x - 0.03, x + 0.03, FZ - 0.5, FZ, DH + 0.3, DH + 0.42, 'darkwood', 'Front', bevel=0.004)
    box('bracket2', x - 0.03, x + 0.03, FZ - 0.08, FZ, DH + 0.05, DH + 0.42, 'darkwood', 'Front', bevel=0.004)

# 看板
box('sign', CX - 0.78, CX + 0.78, FZ - 0.05, FZ - 0.01, DH + 0.6, DH + 0.98, 'wood', 'Front', bevel=0.01)
bpy.ops.object.text_add(location=(CX, FZ - 0.052, DH + 0.79))
txt = bpy.context.object
txt.data.body = "Kaio's studio"
txt.data.font = bpy.data.fonts.load(FONT)
txt.data.size = 0.24
txt.data.align_x = 'CENTER'
txt.data.align_y = 'CENTER'
txt.data.extrude = 0.004
txt.rotation_euler = (math.pi / 2, 0, 0)
txt.data.materials.append(M['ink'])
bpy.ops.object.convert(target='MESH')
txt = bpy.context.object
txt.name = 'sign_text'
link(txt, 'Front')

# 外灯（扉の左右）
for x in (DL - 0.32, DR + 0.32):
    box('lamp_back', x - 0.06, x + 0.06, FZ - 0.02, FZ, 1.55, 1.85, 'roof', 'Front', bevel=0.004)
    box('lamp_body', x - 0.07, x + 0.07, FZ - 0.18, FZ - 0.04, 1.5, 1.75, 'lamp', 'Front', bevel=0.004)
    box('lamp_top', x - 0.09, x + 0.09, FZ - 0.2, FZ - 0.02, 1.75, 1.79, 'roof', 'Front', bevel=0.004)
    box('lamp_arm', x - 0.012, x + 0.012, FZ - 0.11, FZ, 1.79, 1.82, 'roof', 'Front')

# ポーチ（扉の前の木の段）
box('porch', DL - 0.55, DR + 0.55, FZ - 0.95, FZ, -0.02, 0.16, 'wood', 'Front', bevel=0.01)
for i in range(7):
    box('porch_gap', DL - 0.55, DR + 0.55, FZ - 0.95 + 0.135 * i + 0.13, FZ - 0.95 + 0.135 * i + 0.137, 0.155, 0.162, 'darkwood', 'Front')

# ---------------- 窓 ----------------
for i, (wx, wz) in enumerate(WIN):
    x0, x1, z0, z1 = wx - WW / 2, wx + WW / 2, wz - WH / 2, wz + WH / 2
    # 外枠
    box('wcase_l', x0 - 0.09, x0, FZ - 0.04, FZ + 0.01, z0 - 0.02, z1 + 0.02, 'trim', 'Front', bevel=0.005)
    box('wcase_r', x1, x1 + 0.09, FZ - 0.04, FZ + 0.01, z0 - 0.02, z1 + 0.02, 'trim', 'Front', bevel=0.005)
    box('wcase_t', x0 - 0.12, x1 + 0.12, FZ - 0.06, FZ + 0.01, z1, z1 + 0.11, 'trim', 'Front', bevel=0.006)
    box('wsill', x0 - 0.12, x1 + 0.12, FZ - 0.09, FZ + 0.04, z0 - 0.07, z0, 'trim', 'Front', bevel=0.006)
    # 奥まった位置の窓
    gy = FZ + 0.07
    box('wglass', x0, x1, gy, gy + 0.01, z0, z1, 'glass', 'Front')
    box('wframe_l', x0, x0 + 0.05, gy - 0.04, gy, z0, z1, 'trim', 'Front')
    box('wframe_r', x1 - 0.05, x1, gy - 0.04, gy, z0, z1, 'trim', 'Front')
    box('wframe_t', x0, x1, gy - 0.04, gy, z1 - 0.05, z1, 'trim', 'Front')
    box('wframe_b', x0, x1, gy - 0.04, gy, z0, z0 + 0.06, 'trim', 'Front')
    box('wmull_v', wx - 0.018, wx + 0.018, gy - 0.035, gy, z0, z1, 'trim', 'Front')
    box('wmull_h', x0, x1, gy - 0.035, gy, wz + 0.12, wz + 0.155, 'trim', 'Front')
    for (a, b) in ((x0, gy + 0.01), (x1 - 0.05, gy + 0.01)):
        box('wreveal', a, a + 0.05, FZ, gy, z0, z1, 'trim', 'Front')
    box('wreveal_t', x0, x1, FZ, gy, z1 - 0.02, z1, 'trim', 'Front')
    # 花台と植物
    box('planter', x0 - 0.02, x1 + 0.02, FZ - 0.3, FZ - 0.09, z0 - 0.33, z0 - 0.1, 'terracotta', 'Front', bevel=0.012)
    for k in range(9):
        px = x0 + 0.06 + k * (WW - 0.12) / 8 + random.uniform(-0.02, 0.02)
        blob(f'flower{i}{k}', px, FZ - 0.2 + random.uniform(-0.03, 0.03), z0 - 0.05 + random.uniform(0, 0.05), random.uniform(0.07, 0.1),
             random.choice(['leaf', 'leafdeep']), 'Front', sz=random.uniform(0.9, 1.3))

# ---------------- 鉢植え（扉の脇） ----------------
def potted(x, y, s, group):
    cyl('pot', x, y, 0.2 * s + 0.16, 0.19 * s, 0.4 * s, 'terracotta', group, 32, r2=0.23 * s)
    cyl('pot_rim', x, y, 0.4 * s + 0.16, 0.245 * s, 0.05 * s, 'terracotta', group, 32)
    for k in range(7):
        a = k / 7 * math.tau
        rr = 0.12 * s if k else 0
        blob('shrub', x + math.cos(a) * rr, y + math.sin(a) * rr, 0.62 * s + 0.16 + random.uniform(0, 0.25) * s, random.uniform(0.15, 0.2) * s,
             random.choice(['leaf', 'leafdeep']), group, sz=1.25)


potted(DR + 0.85, FZ - 0.55, 1.0, 'Front')
potted(DL - 0.85, FZ - 0.5, 0.8, 'Front')

# ---------------- 木と低木 ----------------
def conifer(x, y, s):
    cyl('trunk', x, y, 0.6 * s, 0.08 * s, 1.2 * s, 'bark', 'Rest', 10, r2=0.06 * s)
    for k, (z, r, h) in enumerate(((1.2, 0.95, 1.5), (2.0, 0.75, 1.3), (2.7, 0.52, 1.1), (3.3, 0.3, 0.8))):
        bpy.ops.mesh.primitive_cone_add(vertices=14, radius1=r * s, depth=h * s, location=(x, y, z * s))
        c = bpy.context.object
        c.name = 'crown'
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.subdivide(number_cuts=3)
        bpy.ops.object.mode_set(mode='OBJECT')
        tex = bpy.data.textures.new('crown_n', 'CLOUDS')
        tex.noise_scale = 0.25 * s
        d = c.modifiers.new('disp', 'DISPLACE')
        d.texture = tex
        d.strength = 0.18 * s
        apply_all(c)
        c.data.materials.append(M['conifer'])
        bpy.ops.object.shade_smooth()
        link(c, 'Rest')


for (x, zt, s) in ((X0 - 1.6, Z1 + 1.2, 1.15), (X1 + 1.7, Z1 + 0.3, 0.95), (X1 + 2.6, Z0 + 0.4, 1.3), (X0 - 2.4, Z0 + 0.8, 1.05)):
    conifer(x, -zt, s)
for (x, zt, r) in ((X0 - 0.3, Z1 + 0.55, 0.35), (X1 + 0.35, Z1 + 0.5, 0.3), (X0 - 0.75, Z1 + 0.5, 0.25), (X1 + 0.8, Z1 + 0.7, 0.28)):
    blob('bush', x, -zt, r * 0.8, r, random.choice(['leaf', 'leafdeep']), 'Rest', sz=0.85, strength=0.4)

# ---------------- 地面と小道 ----------------
bpy.ops.mesh.primitive_plane_add(size=1, location=(CX, -(Z1 + 2.5), -0.004))
gnd = bpy.context.object
gnd.name = 'Ground'
gnd.scale = (16, 16, 1)
bpy.ops.object.transform_apply(scale=True)
gnd.data.materials.append(M['grass'])
link(gnd, 'Ground')
# 砂利の小道
box('path', CX - 0.55, CX + 0.55, FZ - 6.0, FZ - 0.9, -0.004, 0.006, 'gravel', 'Ground')
for i in range(7):
    s = random.uniform(0.85, 1.1)
    st = cyl('stone', CX + random.uniform(-0.12, 0.12), FZ - 1.25 - i * 0.68, 0.012, 0.27 * s, 0.035, 'stone', 'Ground', 18)
    st.scale = (1.0, random.uniform(0.75, 0.95), 1)

bpy.ops.wm.save_as_mainfile(filepath='/tmp/blend/exterior.blend')
print('MODEL OK', len(bpy.data.objects))
