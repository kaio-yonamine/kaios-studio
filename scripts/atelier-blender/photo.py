# 外観をフォトリアルな見た目に仕立てる（exterior.blend → photo.blend）
# Poly Haven（CC0）の空・質感・植物を使い、Cycles（Mac なら Metal GPU）で描く。
#   Blender -b --python photo.py
# 素材は ASSETS（既定 ~/開発/atelier-assets/ph）に置く。取り方は README を参照。
import bpy, bmesh, math, os, random, sys
import numpy as np
from mathutils import Vector

sys.path.insert(0, '/tmp/blend')
from light import three_to_blender

ASSETS = os.environ.get('ASSETS', os.path.expanduser('~/開発/atelier-assets/ph'))
HDRI = os.environ.get('HDRI', 'kloofendal_48d_partly_cloudy_puresky')
random.seed(11)

bpy.ops.wm.open_mainfile(filepath='/tmp/blend/exterior.blend')
scene = bpy.context.scene
for o in bpy.data.collections['Cutters'].objects:
    o.hide_render = True
    o.hide_viewport = True
for o in list(bpy.data.objects):
    if o.type in ('LIGHT', 'CAMERA'):
        bpy.data.objects.remove(o, do_unlink=True)


# ---------------- GPU ----------------
def use_gpu():
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('METAL', 'OPTIX', 'CUDA', 'HIP', 'ONEAPI'):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == kind]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == kind
            scene.cycles.device = 'GPU'
            print('GPU', kind, [d.name for d in gpus])
            return
    scene.cycles.device = 'CPU'
    print('GPU none, CPU')


use_gpu()
scene.render.engine = 'CYCLES'
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Medium High Contrast'
scene.cycles.use_denoising = True
scene.cycles.denoiser = 'OPENIMAGEDENOISE'
scene.cycles.max_bounces = 8
scene.cycles.transparent_max_bounces = 16
scene.render.film_transparent = False


# ---------------- 空（HDRI）と太陽 ----------------
def setup_world():
    img = bpy.data.images.load(f'{ASSETS}/hdri/{HDRI}.hdr')
    # 一番明るい点（太陽）の向きを探し、建物の左手前・上から光が来るよう空を回す
    small = img.copy()
    small.scale(512, 256)
    px = np.empty(512 * 256 * 4, dtype=np.float32)
    small.pixels.foreach_get(px)
    lum = px.reshape(256, 512, 4)[..., :3].sum(-1)
    iy, ix = np.unravel_index(np.argmax(lum), lum.shape)
    bpy.data.images.remove(small)
    sun_u = (ix + 0.5) / 512  # 0..1（equirect の経度）
    sun_el = ((iy + 0.5) / 256 - 0.5) * math.pi  # 下から数えた行なので上が +
    # 望む太陽の方位（Blender、+Y が建物の奥）: 左手前（-x, -y）
    want_az = math.atan2(-1.0, -0.55)
    # equirect の u=0.5 が -Y? Blender の環境テクスチャでは u は atan2(dir.y, -dir.x)
    sun_az = (sun_u - 0.5) * 2 * math.pi  # この向きが atan2(y, -x)
    cur_az = math.atan2(math.sin(sun_az), -math.cos(sun_az))
    rot = want_az - cur_az
    print(f'HDRI sun elevation {math.degrees(sun_el):.1f}°, rotate {math.degrees(rot):.1f}°')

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
    return sun_el


setup_world()


# ---------------- 質感 ----------------
def tex(nt, path, colorspace='sRGB', vec=None, blend=0.25):
    n = nt.nodes.new('ShaderNodeTexImage')
    n.image = bpy.data.images.load(path, check_existing=True)
    n.image.colorspace_settings.name = colorspace
    n.projection = 'BOX'
    n.projection_blend = blend
    if vec is not None:
        nt.links.new(vec, n.inputs['Vector'])
    return n


def pbr(name, tdir, scale=1.0, tint=None, tint_amt=0.0, rough=None, rough_mul=1.0, normal=1.0, metal=0.0, spec=0.5, coord='Object', blend=0.25):
    """Poly Haven の質感をボックス投影で貼る（UV なしで済む）。tint で元の色に寄せる"""
    m = bpy.data.materials.get(name)
    nt = m.node_tree
    nt.nodes.clear()
    p = nt.nodes.new('ShaderNodeBsdfPrincipled')
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(p.outputs['BSDF'], out.inputs['Surface'])
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (scale, scale, scale)
    nt.links.new(tc.outputs[coord], mp.inputs['Vector'])
    v = mp.outputs['Vector']
    d = f'{ASSETS}/tex/{tdir}'
    col = tex(nt, f'{d}/Diffuse.jpg', 'sRGB', v, blend).outputs['Color']
    if tint is not None and tint_amt > 0:
        # 明るさの起伏は残しつつ、色味を tint へ寄せる
        hsv = nt.nodes.new('ShaderNodeSeparateColor')
        hsv.mode = 'HSV'
        nt.links.new(col, hsv.inputs['Color'])
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        gray = nt.nodes.new('ShaderNodeCombineColor')
        # 明度（V）を 1 付近に正規化した濃淡 × tint
        mul = nt.nodes.new('ShaderNodeMath')
        mul.operation = 'MULTIPLY_ADD'
        mul.inputs[1].default_value = 0.6
        mul.inputs[2].default_value = 0.55
        nt.links.new(hsv.outputs['Blue'], mul.inputs[0])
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
        r = tex(nt, f'{d}/Rough.jpg', 'Non-Color', v, blend)
        m2 = nt.nodes.new('ShaderNodeMath')
        m2.operation = 'MULTIPLY'
        m2.use_clamp = True
        m2.inputs[1].default_value = rough_mul
        nt.links.new(r.outputs['Color'], m2.inputs[0])
        nt.links.new(m2.outputs['Value'], p.inputs['Roughness'])
    if normal > 0 and os.path.exists(f'{d}/nor_gl.jpg'):
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = normal
        nt.links.new(tex(nt, f'{d}/nor_gl.jpg', 'Non-Color', v, blend).outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], p.inputs['Normal'])
    p.inputs['Metallic'].default_value = metal
    p.inputs['Specular IOR Level'].default_value = spec
    return m


def hexc(h):
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (lin(r), lin(g), lin(b), 1.0)


pbr('paint', 'white_plaster_rough_01', 0.7, hexc('#f1eee8'), 0.85, normal=0.6, rough_mul=1.0)
pbr('trim', 'white_plaster_rough_01', 1.4, hexc('#f7f5f0'), 0.9, normal=0.25, rough_mul=0.8)
pbr('plinth', 'painted_plaster_wall', 0.8, hexc('#b3aea6'), 0.75, normal=0.9)
pbr('door', 'wood_planks_grey', 0.9, hexc('#56704f'), 0.92, normal=0.55, rough_mul=0.75, spec=0.55)
pbr('wood', 'oak_wood_planks', 1.0, normal=0.7)
pbr('darkwood', 'wood_planks_grey', 1.2, hexc('#6f5640'), 0.75, normal=0.7)
pbr('gravel', 'gravel_floor_02', 0.9, normal=1.2, coord='Object')
pbr('stone', 'painted_plaster_wall', 1.5, hexc('#cdc4b6'), 0.7, normal=1.0)
pbr('grass', 'sparse_grass', 0.3, hexc('#6f8a4c'), 0.35, normal=1.0)

# 屋根（立平の金属）: 細かな粗さのムラだけ足す
m = bpy.data.materials['roof']
p = m.node_tree.nodes['Principled BSDF']
p.inputs['Metallic'].default_value = 0.55
p.inputs['Roughness'].default_value = 0.38
# ガラス: 空と木が映り込む濃いガラス
m = bpy.data.materials['glass']
p = m.node_tree.nodes['Principled BSDF']
p.inputs['Base Color'].default_value = (0.012, 0.016, 0.018, 1)
p.inputs['Roughness'].default_value = 0.02
p.inputs['Specular IOR Level'].default_value = 1.0
p.inputs['Coat Weight'].default_value = 1.0
# 灯り: あたたかく灯す
m = bpy.data.materials['lamp']
p = m.node_tree.nodes['Principled BSDF']
p.inputs['Emission Color'].default_value = (1.0, 0.78, 0.5, 1)
p.inputs['Emission Strength'].default_value = 6.0

# ---------------- 室内のあかり（窓と扉の向こうがほんのり温かく見える） ----------------
room_c = bpy.data.collections.new('Interior')
scene.collection.children.link(room_c)
for pos, e in (((0.05, 1.9, 0.4), 260), ((-1.6, 2.2, 1.2), 120), ((1.7, 2.2, 1.2), 120)):
    L = bpy.data.lights.new('room', 'POINT')
    L.energy = e
    L.color = (1.0, 0.8, 0.58)
    L.shadow_soft_size = 0.6
    o = bpy.data.objects.new('room_light', L)
    o.location = three_to_blender(pos)
    room_c.objects.link(o)
# 室内の床と奥の壁（扉が開いたとき真っ黒にならないよう、木の床と白い壁だけ置く）
bpy.ops.mesh.primitive_plane_add(size=1, location=three_to_blender((0.05, 0.005, 0.3)))
fl = bpy.context.object
fl.scale = (5.2, 4.5, 1)
bpy.ops.object.transform_apply(scale=True)  # 質感の投影が引き伸ばされないよう、大きさを形に焼く
fl.data.materials.append(bpy.data.materials['wood'])
for c in fl.users_collection:
    c.objects.unlink(fl)
room_c.objects.link(fl)


# ---------------- Poly Haven のモデルを読み込む ----------------
# Poly Haven のモデルは、形違い（a, b, c…）が横に並んだ状態で入っている。
# 形違いごとに原点へ寄せたコレクションにし、置くときはそのどれかを選ぶ。
# WHOLE に挙げたものは、部品の集まりで 1 つの形（鉢＋土＋葉など）。
WHOLE = {'potted_plant_02'}
SRC = bpy.data.collections.new('src')
scene.collection.children.link(SRC)
bpy.context.view_layer.layer_collection.children['src'].exclude = True


def load_model(name):
    if name in VARIANTS:
        return VARIANTS[name]
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=f'{ASSETS}/models/{name}/{name}.gltf')
    objs = [o for o in bpy.data.objects if o not in before]
    groups = [objs] if name in WHOLE else [[o] + list(o.children_recursive) for o in objs if o.parent is None]
    out = []
    for i, g in enumerate(groups):
        c = bpy.data.collections.new(f'src_{name}_{i}')
        SRC.children.link(c)
        for o in g:
            for uc in list(o.users_collection):
                uc.objects.unlink(o)
            c.objects.link(o)
        if name not in WHOLE:
            g[0].location.x = 0
            g[0].location.y = 0
        bpy.context.view_layer.update()
        zs = [(o.matrix_world @ Vector(b)).z for o in g if o.type == 'MESH' for b in o.bound_box]
        c['h'] = max(zs) - min(zs)
        c['z0'] = min(zs)
        out.append(c)
    VARIANTS[name] = out
    return out


VARIANTS = {}


def place(name, loc, height, rot=None, parent_col='Rest', variant=None):
    vs = load_model(name)
    c = vs[variant] if variant is not None else random.choice(vs)
    e = bpy.data.objects.new(f'inst_{name}', None)
    e.instance_type = 'COLLECTION'
    e.instance_collection = c
    s = height / c['h']
    e.scale = (s, s, s)
    e.location = (loc[0], loc[1], loc[2] - c['z0'] * s)
    e.rotation_euler = (0, 0, rot if rot is not None else random.uniform(0, math.tau))
    bpy.data.collections[parent_col].objects.link(e)
    return e


def bbox(o):
    pts = [o.matrix_world @ Vector(b) for b in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


bpy.context.view_layer.update()

# 円錐の針葉樹 → 本物のモミ／マツ
trees = []
for o in [o for o in bpy.data.objects if o.name.startswith('trunk')]:
    lo, hi = bbox(o)
    trees.append(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2))
crowns = [o for o in bpy.data.objects if o.name.startswith(('crown', 'trunk'))]
top = {}
for o in crowns:
    lo, hi = bbox(o)
    cx, cy = (lo.x + hi.x) / 2, (lo.y + hi.y) / 2
    k = min(range(len(trees)), key=lambda i: (trees[i][0] - cx) ** 2 + (trees[i][1] - cy) ** 2)
    top[k] = max(top.get(k, 0), hi.z)
for o in crowns:
    bpy.data.objects.remove(o, do_unlink=True)
for i, (x, y) in enumerate(trees):
    place('fir_tree_01' if i % 2 == 0 else 'pine_tree_01', (x, y, 0), top.get(i, 4.0) * 1.25)

# 丸い植え込み → 本物の低木
for o in [o for o in bpy.data.objects if o.name.startswith('bush')]:
    lo, hi = bbox(o)
    place('shrub_02', ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, 0), random.uniform(0.7, 1.0))
    bpy.data.objects.remove(o, do_unlink=True)

# 扉の脇の鉢（植木鉢＋丸い葉）→ 鉢植えのモデル
pots = [bbox(o) for o in bpy.data.objects if o.name.startswith('pot') and not o.name.startswith('pot_rim')]
for o in [o for o in bpy.data.objects if o.name.startswith(('pot', 'shrub'))]:
    bpy.data.objects.remove(o, do_unlink=True)
for lo, hi in pots:
    place('potted_plant_02', ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, 0.0), 1.15, parent_col='Front')

# 窓の下のプランターの丸い葉 → 草花を植える
fl = [o for o in bpy.data.objects if o.name.startswith('flower')]
boxes = [bbox(o) for o in bpy.data.objects if o.name.startswith('planter')]
for o in fl:
    bpy.data.objects.remove(o, do_unlink=True)
for lo, hi in boxes:
    n = 9
    for i in range(n):
        x = lo.x + 0.07 + (hi.x - lo.x - 0.14) * i / (n - 1) + random.uniform(-0.02, 0.02)
        y = (lo.y + hi.y) / 2 + random.uniform(-0.04, 0.04)
        kind = 'flower_gazania' if i % 2 else 'flower_ursinia'
        place(kind, (x, y, hi.z - 0.03), random.uniform(0.16, 0.24), parent_col='Front')
    for i in range(6):  # すき間を草で埋める
        x = lo.x + 0.1 + (hi.x - lo.x - 0.2) * i / 5
        place('grass_medium_02', (x, (lo.y + hi.y) / 2, hi.z - 0.03), random.uniform(0.14, 0.2), parent_col='Front')

# ---------------- 奥に広がる森と、遠くの地面 ----------------
bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, -0.012))
far = bpy.context.object
far.name = 'far_ground'
far.scale = (240, 240, 1)
bpy.ops.object.transform_apply(scale=True)
far.data.materials.append(bpy.data.materials['grass'])
for c in far.users_collection:
    c.objects.unlink(far)
bpy.data.collections['Ground'].objects.link(far)
for i in range(70):
    a = random.uniform(-math.pi * 0.05, math.pi * 1.05)  # 建物の奥側（+y）の半円
    r = random.uniform(10, 34)
    x = math.cos(a) * r * 1.3
    y = math.sin(a) * r + 2
    place(random.choice(['fir_tree_01', 'pine_tree_01', 'fir_tree_01']), (x, y, 0), random.uniform(6, 13))
for i in range(16):  # 両脇の手前側にも少し
    side = random.choice([-1, 1])
    x = side * random.uniform(7, 16)
    y = random.uniform(-12, 0)
    place(random.choice(['fir_tree_01', 'pine_tree_01']), (x, y, 0), random.uniform(5, 10))

# ---------------- 草: 地面の上に草の株をまく（建物・小道・石の上は避ける） ----------------
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
pts = []
want = int(os.environ.get('GRASS', '40000'))
tries = 0
while len(pts) < want and tries < want * 6:
    tries += 1
    x = random.uniform(-9, 9)
    y = random.uniform(-14, 6)
    hit, loc, nrm, idx, obj, mat = scene.ray_cast(dg, Vector((x, y, 12)), Vector((0, 0, -1)))
    if not hit or obj is None or obj.name not in ('Ground',):
        continue
    pts.append((x, y, 0.0))
me = bpy.data.meshes.new('grass_pts')
me.from_pydata(pts, [], [])
go = bpy.data.objects.new('grass_scatter', me)
bpy.data.collections['Ground'].objects.link(go)
# 草の株（ごく小さな tiny は除く）を 1 つのコレクションへ。Collection Info で 1 株ずつ選ぶ
gc = bpy.data.collections.new('src_grass')
SRC.children.link(gc)
for nm in ('grass_medium_01', 'grass_medium_02'):
    for c in load_model(nm):
        if c['h'] < 0.1:
            continue
        for o in c.objects:
            if o.parent is None:
                gc.objects.link(o)
n_grass = len(gc.objects)

def rin(node, name, typ):
    return next(i for i in node.inputs if i.name == name and i.type == typ and i.enabled)


gn = bpy.data.node_groups.new('scatter', 'GeometryNodeTree')
gn.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
gn.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
N = gn.nodes
gi = N.new('NodeGroupInput')
go_ = N.new('NodeGroupOutput')
m2p = N.new('GeometryNodeMeshToPoints')
ci = N.new('GeometryNodeCollectionInfo')
ci.inputs['Collection'].default_value = gc
ci.inputs['Separate Children'].default_value = True
ci.inputs['Reset Children'].default_value = True
ci.transform_space = 'ORIGINAL'
iop = N.new('GeometryNodeInstanceOnPoints')
iop.inputs['Pick Instance'].default_value = True
rr = N.new('FunctionNodeRandomValue')
rr.data_type = 'FLOAT_VECTOR'
rin(rr, 'Max', 'VECTOR').default_value = (0.08, 0.08, math.tau)
rin(rr, 'Min', 'VECTOR').default_value = (-0.08, -0.08, 0)
rs = N.new('FunctionNodeRandomValue')
rs.data_type = 'FLOAT'
gscale = float(os.environ.get('GRASS_SCALE', '0.8'))
rin(rs, 'Min', 'VALUE').default_value = gscale * 0.6
rin(rs, 'Max', 'VALUE').default_value = gscale * 1.15
ri = N.new('FunctionNodeRandomValue')
ri.data_type = 'INT'
rin(ri, 'Min', 'INT').default_value = 0
rin(ri, 'Max', 'INT').default_value = n_grass - 1
L = gn.links
L.new(gi.outputs[0], m2p.inputs['Mesh'])
L.new(m2p.outputs['Points'], iop.inputs['Points'])
L.new(ci.outputs['Instances'], iop.inputs['Instance'])
L.new(next(o for o in ri.outputs if o.type == 'INT' and o.enabled), iop.inputs['Instance Index'])
L.new(next(o for o in rr.outputs if o.type == 'VECTOR' and o.enabled), iop.inputs['Rotation'])
L.new(next(o for o in rs.outputs if o.type == 'VALUE' and o.enabled), iop.inputs['Scale'])
L.new(iop.outputs['Instances'], go_.inputs[0])
mod = go.modifiers.new('scatter', 'NODES')
mod.node_group = gn
print('grass clumps', len(pts), 'kinds', n_grass)

bpy.ops.wm.save_as_mainfile(filepath='/tmp/blend/photo.blend')
print('PHOTO OK')
