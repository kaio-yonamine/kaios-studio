# 室内の光と質感を画像に焼き込み、glTF に書き出す（atelier.blend → out/interior.glb）
# 画像は写真と同じ見え方（AgX・露出）で保存するので、サイト側は画像を貼るだけでよい。
#   Blender -b --python bake_interior.py
#   QUICK=1 で試し焼き（画像 1/4・少ないサンプル）
import bpy, math, os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bake_util import finish
from interior_light import prepare

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）

QUICK = bool(os.environ.get('QUICK'))
QDIV = int(os.environ.get('QDIV', '4'))  # 試し焼きで画像を何分の 1 にするか
OUT = f'{WORK}/out'
os.makedirs(OUT, exist_ok=True)
EXPOSURE = float(os.environ.get('EXPOSURE', '0.4'))

bpy.ops.wm.open_mainfile(filepath=f'{WORK}/atelier.blend')
scene = bpy.context.scene
prefs = bpy.context.preferences.addons['cycles'].preferences
try:
    prefs.compute_device_type = 'METAL'
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == 'METAL'
    scene.cycles.device = 'GPU'
except TypeError:
    scene.cycles.device = 'CPU'
scene.view_settings.exposure = EXPOSURE

# 扉は開けた状態で焼く（中に入るときには開いている）
door = bpy.data.objects['Door']
door.rotation_euler.z += 1.75

IN = bpy.data.collections['Interior']

# 外の草と木は焼き込みを何倍も遅くし、窓の日差しも細切れにするので外す。日差しと補いの明かりもここで決める
prepare(scene)

# サイト側で別に描くもの（画像そのもの・ガラス）は焼かない
SKIP = ('window_glass', 'jar', 'cover', 'sketch', 'portrait')
# 壁の作品（紙・テープ）と肖像はサイト側で描く（作品が増えると紙も増えるため）。影も落とさないよう隠す
for o in list(IN.all_objects):
    root = o
    while root.parent:
        root = root.parent
    if root.name.startswith('works') or o.name.startswith(('portrait', 'window_glass')):
        o.hide_render = True
# いちばん上の親の名前で分ける（それ以外は小物）
GROUPS = {
    # 広い面は 1 枚ずつ画像を使い、1m あたりの画素を増やす
    'Floor': {'floor', 'floor_nail', 'floor_sub'},
    'Walls': {'ceiling', 'cornice', 'wall_back_in', 'wall_right_in', 'wall_left_in', 'wall_front_in', 'skirting'},
    'Window': {'window', 'curtain'},
    'Rug': {'rug', 'rug_line', 'rug_fringe'},
    'Furniture': {'paper', 'paper_stack', 'shelf', 'wall_shelf', 'canvases', 'basket', 'hook', 'floor_cloth', 'plan_chest'},
    # デスクライトは目に入りやすいので、ひとつだけで 1 枚の画像を使い、細かく焼く
    'Lamp': {'desk_lamp_arm_01_holder', 'lamp_stand'},
    # 椅子も手前に大きく映るので、ひとつで 1 枚の画像を使う
    'Chair': {'painted_wooden_chair_02_holder'},
    # 机の上の画材（パレット・筆洗い・筆・チューブ・布・インク瓶）は細かいので、ひとまとめで 1 枚の大きな画像を使う
    'Pens': {'desk_props', 'ink', 'sill_props'},
    # テーブルは部屋の主役なので、ひとつで 1 枚の大きな画像を使う
    'Table': {'table'},
    'Easel': {'easel'},
    # イーゼルの受け皿は小さいが目に入るので、1 枚の画像で細かく焼く
    'Tray': {'easel_tray', 'frames'},
    # Contact で写す郵便受け
    'Mail': {'mailbox', 'key_rack', 'lavender'},
    # 窓辺の角のダビデ像（高さ 2m の石膏像）。大きく映るので、ひとつで 1 枚の大きな画像を使う
    'Statue': {'statue_holder'},
    # 壁の腰板（アンティーク）。四方の壁に回るので、1 枚の大きな画像を使う
    'Wainscot': set(),
}
SIZES = {'Floor': 4096, 'Walls': 4096, 'Window': 2048, 'Rug': 4096, 'Furniture': 4096, 'Props': 2048, 'Lamp': 2048, 'Chair': 4096, 'Pens': 4096, 'Table': 4096, 'Easel': 4096, 'Tray': 2048, 'Mail': 4096, 'Statue': 4096, 'Wainscot': 4096}
SAMPLES = dict.fromkeys(SIZES, int(os.environ.get('SAMPLES', '512')))
# サイトで映り込みを足すグループ: ワールドの法線と、粗さ（G）・金属度（B）の画像も焼く
PBR = {'Floor': 2048, 'Table': 2048, 'Wainscot': 2048, 'Mail': 2048, 'Lamp': 1024, 'Pens': 1024}
# 映り込みが二重にならないよう、光込みの画像からつやを外すグループ（ダビデ像はつや消しの石膏なので、もともと外す）
NO_GLOSSY = ('Statue', 'Floor', 'Table', 'Wainscot')
if QUICK:
    SIZES = {k: v // QDIV for k, v in SIZES.items()}
    SAMPLES = {k: 32 for k in SAMPLES}
    PBR = {k: v // QDIV for k, v in PBR.items()}


def top_parent(o):
    while o.parent:
        o = o.parent
    return o


def group_of(o):
    if o.name.startswith(SKIP):
        return None
    root = top_parent(o).name.split('.')[0]
    if root.startswith('wain_'):
        return 'Wainscot'
    for g, names in GROUPS.items():
        if root in names:
            return g
    return 'Props'


def select_only(objs, active=None):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or (objs[0] if objs else None)


# 形を確定させる（面取り・くり抜き・骨組みを形に焼く）。親子関係はそのまま
meshes = [o for o in IN.all_objects if o.type == 'MESH']
select_only(meshes)
bpy.ops.object.make_single_user(object=True, obdata=True, material=False)
for o in meshes:
    select_only([o])
    for m in list(o.modifiers):
        try:
            bpy.ops.object.modifier_apply(modifier=m.name)
        except RuntimeError as e:
            print('modifier', o.name, m.name, e)
            o.modifiers.remove(m)
# 骨組みは要らない
for o in list(IN.all_objects):
    if o.type == 'ARMATURE':
        for c in o.children:
            mw = c.matrix_world.copy()
            c.parent = o.parent
            c.matrix_world = mw
        bpy.data.objects.remove(o, do_unlink=True)

# 壁の裏・床板の裏など、部屋から決して見えない面は画像の無駄なので消す（影は外の壁と下地が受け持つ）
import bmesh
from mathutils import Vector
CENTER = Vector((0.05, -0.3, 1.5))
for o in [o for o in IN.all_objects if o.type == 'MESH' and group_of(o) in ('Floor', 'Walls', 'Wainscot')]:
    if o.name.startswith('floor_sub'):
        o['no_bake'] = True
        continue
    mw = o.matrix_world
    nm = mw.to_3x3().inverted().transposed()
    up = group_of(o) == 'Floor'
    bm = bmesh.new()
    bm.from_mesh(o.data)
    dead = []
    for f in bm.faces:
        n = (nm @ f.normal).normalized()
        c = mw @ f.calc_center_median()
        if up:
            hide = n.z < -0.5
        elif c.z > 2.8 and abs(n.z) > 0.9:
            hide = n.z > 0
        else:
            hide = abs(n.z) < 0.3 and n.dot((CENTER - c).normalized()) < 0 and (
                min(c.x + 2.6, 2.7 - c.x) < 0.012 or min(c.y + 2.6, 2.0 - c.y) < 0.012)
        if hide:
            dead.append(f)
    n_dead = len(dead)
    bmesh.ops.delete(bm, geom=dead, context='FACES')
    bm.to_mesh(o.data)
    bm.free()
    # 面を消すと面取りの法線（角ごとの向き）が崩れるので、広い面を基準に計算し直す
    if n_dead and any(p.use_smooth for p in o.data.polygons):
        select_only([o])
        if o.data.has_custom_normals:
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
        w = o.modifiers.new('wn', 'WEIGHTED_NORMAL')
        w.weight = 100
        bpy.ops.object.modifier_apply(modifier=w.name)

# 腰板に隠れる壁の下と、目の高さから決して見えない下向きの面（机の裏・敷物の裏など）も消して、画素を見える面に回す
for o in [o for o in IN.all_objects if o.type == 'MESH' and not o.hide_render]:
    n_ = o.name.split('.')[0]
    wall = n_ in ('wall_back_in', 'wall_left_in', 'wall_right_in')
    if not wall and group_of(o) not in ('Table', 'Rug', 'Furniture', 'Chair', 'Pens', 'Tray', 'Wainscot', 'Lamp'):
        continue
    mw = o.matrix_world
    nm = mw.to_3x3().inverted().transposed()
    bm = bmesh.new()
    bm.from_mesh(o.data)
    if wall:
        inv = mw.inverted()
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=inv @ Vector((0, 0, 0.70)),
                               plane_no=(mw.to_3x3().transposed() @ Vector((0, 0, -1))).normalized(), clear_outer=True)
    else:
        dead = [f for f in bm.faces if (nm @ f.normal).normalized().z < -0.97 and (mw @ f.calc_center_median()).z < 1.15]
        if not dead or len(dead) == len(bm.faces):
            bm.free()
            continue
        bmesh.ops.delete(bm, geom=dead, context='FACES')
    bm.to_mesh(o.data)
    bm.free()

groups = {}
for o in [o for o in IN.all_objects if o.type == 'MESH']:
    g = None if o.get('no_bake') else group_of(o)
    if g and not o.hide_render:
        groups.setdefault(g, []).append(o)
        o['bake_group'] = g  # 書き出しで、どの画像に焼いたかを知るため
for g, objs in groups.items():
    print('GROUP', g, len(objs), flush=True)


FLAT_UV = ('mail_env', 'mail_card', 'mail_label_face', 'frame_art')


def flat_uv(o):
    """表（材質 0）と裏（材質 1 の大きな面）をそれぞれ紙の面へ平らに写し、縁の細い面は 1 枚ずつ写す（単位はメートル）"""
    from mathutils import Vector
    me = o.data
    uv = me.uv_layers['bake']
    P = me.polygons
    n0 = sum((p.normal * p.area for p in P if p.material_index == 0), Vector()).normalized()

    def basis(n):
        ax = Vector((1, 0, 0)) if abs(n.x) < 0.9 else Vector((0, 0, 1))
        u = (ax - n * ax.dot(n)).normalized()
        return u, n.cross(u)
    off = 0.0
    for sel in ('front', 'back'):
        n = n0 if sel == 'front' else -n0
        u, v = basis(n)
        faces = [p for p in P if (p.material_index == 0 if sel == 'front' else (p.material_index != 0 and p.normal.dot(n) > 0.7))]
        for p in faces:
            for li in p.loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co
                uv.data[li].uv = (co.dot(u) + off, co.dot(v))
        off += 1.0
    for p in P:
        if p.material_index != 0 and p.normal.dot(-n0) <= 0.7:
            u, v = basis(p.normal)
            for li in p.loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co
                uv.data[li].uv = (co.dot(u) + off, co.dot(v))
            off += 0.05


def cloth_uv(o, nu, nv):
    """ひだのある布を、広げた 1 枚の布として並べる（ひだごとに切り離すと、すき間が多くノイズ除去も効きにくい）"""
    me = o.data
    uv = me.uv_layers['bake']
    assert len(me.polygons) == nu * nv
    rows = [[me.vertices[j * (nu + 1) + i].co for i in range(nu + 1)] for j in range(nv + 1)]
    # 横の位置は、布に沿った長さ（全部の段の平均）で決める
    step = [sum((r[i + 1] - r[i]).length for r in rows) / len(rows) for i in range(nu)]
    xs = [0.0]
    for d in step:
        xs.append(xs[-1] + d)
    h = max(v.co.z for v in me.vertices) - min(v.co.z for v in me.vertices)
    for p in me.polygons:
        # 頂点の番号は格子の並びのまま（段 × 列）
        for li in p.loop_indices:
            row, col = divmod(me.loops[li].vertex_index, nu + 1)
            uv.data[li].uv = (xs[col], h * row / nv)


# 焼き込み用の UV（グループごとに 1 枚の画像へ詰める）
# UV の操作（smart_project・pack_islands）は、オブジェクトごとに材質の画像の縦横比で UV を縮める。
# 横長の絵柄を貼った紙はそれで潰れるので、UV を作るあいだだけ紙の材質から画像を外しておく
_held = []
for o in IN.all_objects:
    if o.type == 'MESH' and o.name.startswith(FLAT_UV):
        for sl in o.material_slots:
            if sl.material and sl.material.use_nodes:
                for n in sl.material.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image:
                        _held.append((n, n.image))
                        n.image = None
for g, objs in groups.items():
    for o in objs:
        uv = o.data.uv_layers.get('bake') or o.data.uv_layers.new(name='bake')
        o.data.uv_layers.active = uv
    # UV の操作は、アクティブなオブジェクトの材質の画像の縦横比で UV を縮める。横長の絵柄の紙がアクティブだと、
    # グループ全体の UV が潰れるので、紙でないものをアクティブにする
    select_only(objs, next((o for o in objs if not o.name.startswith(FLAT_UV)), objs[0]))
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    if g == 'Statue':
        bpy.ops.uv.smart_project(angle_limit=1.22, island_margin=0.0012, scale_to_bounds=False)
    else:
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.002, scale_to_bounds=False)
    # 薄い紙（封筒・はがき・名札の絵）は smart_project が真横から写して潰すことがあるので、紙の面に沿って自分で写す
    bpy.ops.object.mode_set(mode='OBJECT')
    for o in objs:
        if o.name.startswith(FLAT_UV):
            flat_uv(o)
        elif o.name.split('.')[0] == 'curtain_cloth':
            cloth_uv(o, 136, 40)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    if g == 'Statue':
        bpy.ops.uv.pack_islands(margin=0.0012, rotate=True, shape_method='CONCAVE')
        # 耳の奥など急な窪みで自己交差した島だけを段階的に再展開し、重なりによるノイズを防ぐ
        for step_angle in (30, 10, 1):
            bpy.ops.mesh.select_all(action='DESELECT')
            bpy.ops.uv.select_all(action='DESELECT')
            bpy.ops.uv.select_overlap()
            bpy.ops.object.mode_set(mode='OBJECT')
            if not any(p.select for o in objs for p in o.data.polygons):
                bpy.ops.object.mode_set(mode='EDIT')
                break
            bpy.ops.object.mode_set(mode='EDIT')
            # 重なっている面だけを再展開し、大きな滑らか UV 島と高いテクスチャ占有率を維持する
            bpy.ops.uv.smart_project(angle_limit=math.radians(step_angle), island_margin=0.0012, scale_to_bounds=False)
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.pack_islands(margin=0.0012, rotate=True, shape_method='CONCAVE')
    else:
        # 床板のように部品の多い組は、すき間を詰めて画素を面に回す
        bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(margin=0.0016 if g in ('Floor', 'Rug') else 0.0025, rotate=True, shape_method='CONCAVE')
    bpy.ops.object.mode_set(mode='OBJECT')

for n, im in _held:
    n.image = im

# UV の詰め方は実行のたびに変わることがある。グループごとに分けて焼くときは UV_LOCK=ファイル.npz を付けて、最初の並びを使い回す
# （付けないと、先に焼いた画像と書き出す UV が食い違って、絵がばらばらに貼られる）
if os.environ.get('UV_LOCK'):
    lock = os.environ['UV_LOCK']
    objs_ = [o for ob in groups.values() for o in ob]
    if os.path.exists(lock):
        saved = np.load(lock)
        redo = {o.name for g in os.environ.get('UV_REDO', '').split(',') if g for o in groups[g]}
        for o in objs_:
            if o.name in redo:  # UV_REDO=Window のように名指しした組は、並びを作り直す
                continue
            d = saved[o.name]
            assert len(d) == len(o.data.loops) * 2, f'UV_LOCK: {o.name} の形が変わっています。{lock} を消して全部焼き直してください'
            o.data.uv_layers['bake'].data.foreach_set('uv', d)
            o.data.update()
        if redo:
            out_ = {k: saved[k] for k in saved.files if k not in redo}
            for o in objs_:
                if o.name in redo:
                    out_[o.name] = np.empty(len(o.data.loops) * 2, np.float32)
                    o.data.uv_layers['bake'].data.foreach_get('uv', out_[o.name])
            np.savez(lock, **out_)
        print('UV LOCKED', len(objs_), flush=True)
    else:
        out_ = {}
        for o in objs_:
            d = np.empty(len(o.data.loops) * 2, np.float32)
            o.data.uv_layers['bake'].data.foreach_get('uv', d)
            out_[o.name] = d
        np.savez(lock, **out_)
        print('UV SAVED', len(objs_), flush=True)

scene.render.bake.margin = 0
scene.render.bake.use_pass_direct = True
scene.render.bake.use_pass_indirect = True
scene.render.bake.use_pass_diffuse = True
scene.render.bake.use_pass_glossy = True
scene.render.bake.use_pass_transmission = True
scene.render.bake.use_pass_emit = True
scene.cycles.max_bounces = 6
scene.cycles.diffuse_bounces = 4
scene.cycles.use_denoising = False
scene.cycles.sample_clamp_indirect = 6.0  # 明るい点（ホタル）を抑える


images = {}
ONLY = [g for g in os.environ.get('ONLY', '').split(',') if g]
for g, objs in groups.items():
    if ONLY and g not in ONLY:
        continue
    print('START', g, flush=True)
    t0 = time.time()
    img = bpy.data.images.new(f'bake_{g}', SIZES[g], SIZES[g], alpha=True, float_buffer=True)
    images[g] = img
    mats = {s.material for o in objs for s in o.material_slots if s.material}
    for m in mats:
        nt = m.node_tree
        n = nt.nodes.get('bake_target') or nt.nodes.new('ShaderNodeTexImage')
        n.name = 'bake_target'
        n.image = img
        uvn = nt.nodes.get('bake_uv') or nt.nodes.new('ShaderNodeUVMap')
        uvn.name = 'bake_uv'
        uvn.uv_map = 'bake'
        nt.links.new(uvn.outputs['UV'], n.inputs['Vector'])
        nt.nodes.active = n
    scene.cycles.samples = SAMPLES[g]
    # ダビデ像はつや消し石膏なので glossy パスを外し、どの角度からも不自然にテカらないように焼く
    scene.render.bake.use_pass_glossy = g not in NO_GLOSSY
    select_only(objs)
    bpy.ops.object.bake(type="COMBINED", use_clear=True, margin=0)
    finish(img, f'{OUT}/in_{g}.exr', dark=0.010 if g in ('Walls', 'Window') else 0.0)
    print('BAKED', g, round(time.time() - t0, 1), 's', flush=True)

# ---------------- 法線と粗さ ----------------
# 材質の Normal・Roughness・Metallic につながっている値をそのまま発光にして焼く。凹凸（Bump・Normal Map）も入る。
# 法線は three.js の向き（Y が上）のワールド座標: (x, y, z) = Blender の (x, z, -y)
def emit_setup(m, kind):
    nt = m.node_tree
    L = nt.links
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
    p = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    em = nt.nodes.new('ShaderNodeEmission')
    com = nt.nodes.new('ShaderNodeCombineXYZ')
    if kind == 'nrm':
        if p and p.inputs['Normal'].is_linked:
            src = p.inputs['Normal'].links[0].from_socket
        else:
            src = nt.nodes.new('ShaderNodeNewGeometry').outputs['Normal']
        nz = nt.nodes.new('ShaderNodeVectorMath')
        nz.operation = 'NORMALIZE'
        L.new(src, nz.inputs[0])
        sep = nt.nodes.new('ShaderNodeSeparateXYZ')
        L.new(nz.outputs[0], sep.inputs[0])
        for axis, k, sgn in (('X', 0, 0.5), ('Z', 1, 0.5), ('Y', 2, -0.5)):
            a = nt.nodes.new('ShaderNodeMath')
            a.operation = 'MULTIPLY_ADD'
            a.inputs[1].default_value = sgn
            a.inputs[2].default_value = 0.5
            L.new(sep.outputs[axis], a.inputs[0])
            L.new(a.outputs[0], com.inputs[k])
    else:
        com.inputs[0].default_value = 1.0
        for name, k, dflt in (('Roughness', 1, 0.8), ('Metallic', 2, 0.0)):
            if p and p.inputs[name].is_linked:
                L.new(p.inputs[name].links[0].from_socket, com.inputs[k])
            else:
                com.inputs[k].default_value = p.inputs[name].default_value if p else dflt
    L.new(com.outputs[0], em.inputs['Color'])
    old = out.inputs['Surface'].links[0].from_socket if out.inputs['Surface'].is_linked else None
    L.new(em.outputs[0], out.inputs['Surface'])
    return lambda: old and L.new(old, out.inputs['Surface'])


for g, size in PBR.items():
    if g not in groups or (ONLY and g not in ONLY):
        continue
    objs = groups[g]
    mats = {s.material for o in objs for s in o.material_slots if s.material}
    for kind in ('nrm', 'orm'):
        img = bpy.data.images.new(f'{kind}_{g}', size, size, alpha=True, float_buffer=False)
        img.colorspace_settings.name = 'Non-Color'
        undo = []
        for m in mats:
            nt = m.node_tree
            undo.append(emit_setup(m, kind))
            nt.nodes['bake_target'].image = img
            nt.nodes.active = nt.nodes['bake_target']
        scene.cycles.samples = 8 if QUICK else 32
        select_only(objs)
        bpy.ops.object.bake(type='EMIT', use_clear=True, margin=0)
        finish(img, f'{OUT}/{kind}_{g}.png')
        for u in undo:
            u()
    print('PBR', g, size, flush=True)

bpy.ops.wm.save_as_mainfile(filepath=f'{WORK}/atelier-baked.blend')
print('BAKE OK')
