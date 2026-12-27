# 写真風の外観を、サイトでその場で描ける形にする（atelier.blend → out/exterior-web.glb）
# 建物（Front / Roof / Rest / Door / Sign）・柵と石畳（Yard）・イングリッシュガーデン植栽
# （Plants_Hero / Plants_Border / Plants_Shrubs）はそれぞれ高解像度で光と影を焼き込み、
# 地面は真上から撮った写真、遠くの空と森はぐるりと撮ったパノラマ背景、近くの木は立て板にする。
#   STEP=renders  地面・背景・木の板の画像を描く
#   STEP=bake     建物・屋根・柵・石畳・植栽を焼き込む（→ web/ext_baked.blend）
#   STEP=export   glTF に書き出す（OUT・TEXSCALE）
#   QUICK=1 で試し（画像 1/4・少ないサンプル）
import bpy, bmesh, json, math, os, sys, time

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bake_util import fill_empty, finish, load_linear

STEP = os.environ.get('STEP', 'renders')
QUICK = bool(os.environ.get('QUICK'))
QDIV = int(os.environ.get('QDIV', '4'))  # 試し焼きで画像を何分の 1 にするか
W = f'{WORK}/web'
os.makedirs(W, exist_ok=True)
Q = QDIV if QUICK else 1

# サイトの道順の、外から家を眺める場所（左手前）。近くの木の板はここへ向ける
P = Vector((-8.6, -13.0, 1.6))  # three の (-8.6, 1.6, 13.0)
GROUND = (-13.0, 13.0, -13.0, 11.0)  # 地面（草・花壇・影）の範囲 x0, x1, y0, y1（Blender）
# 背景: C からぐるりと撮った景色（正距円筒）
C = Vector((-5.5, -10.5, 1.6))
BACK_R = 28.0  # この内側の木は立て板、外側の森は背景の画像（cottage.py の FC と同じ中心）
LAT = (-24.0, 66.0)
BACK_RES = (8192 // Q, int(8192 * (LAT[1] - LAT[0]) / 360) // Q)
GLEVEL = -0.42  # 地面の高さ（cottage.py の G）


def open_scene(path):
    bpy.ops.wm.open_mainfile(filepath=path)
    s = bpy.context.scene
    prefs = bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type = 'METAL'
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == 'METAL'
        s.cycles.device = 'GPU'
    except TypeError:
        s.cycles.device = 'CPU'
    s.view_settings.exposure = 0.0
    s.cycles.use_denoising = True
    s.cycles.transparent_max_bounces = 24
    s.render.resolution_percentage = 100
    s.render.image_settings.file_format = 'PNG'
    return s


def lift(path, g, tint=(1, 1, 1)):
    """暗い所だけを持ち上げる（明るい空や日なたの色は変えない）"""
    img = bpy.data.images.load(path, check_existing=False)
    a = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(-1, 4)
    k = ((1 - np.clip(a[:, :3].max(1), 0, 1)) ** 2)[:, None]
    m = np.maximum(a[:, :3].max(1, keepdims=True), 1e-4)
    a[:, :3] = np.clip(a[:, :3] * (1 - k + k * m ** (g - 1) * np.array(tint, np.float32)), 0, 1)
    img.pixels.foreach_set(a.ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


def is_near(o):
    return (Vector((o.location.x, o.location.y)) - C.to_2d()).length < BACK_R


def classify(scene):
    insts = [o for o in scene.objects if o.instance_type == 'COLLECTION' and o.instance_collection
             and not (o.users_collection and o.users_collection[0].name == 'Gobo')]
    rest_insts = [o for o in insts if o.users_collection and o.users_collection[0].name == 'Rest']
    near = [o for o in rest_insts if 'tree' in o.instance_collection.name and is_near(o)]
    far = [o for o in rest_insts if o not in near]
    plant_insts = [o for o in insts if o.users_collection and o.users_collection[0].name == 'Plants']
    yard_insts = [o for o in insts if o.users_collection and o.users_collection[0].name == 'Yard']
    cols = [c for c in ('Front', 'Roof', 'Rest', 'Door', 'Sign', 'Yard', 'Plants') if c in bpy.data.collections]
    building = [o for c in cols for o in bpy.data.collections[c].objects if o.type == 'MESH']
    ground = [o for o in bpy.data.collections['Ground'].objects]
    return insts, near, far, plant_insts, yard_insts, building, ground


def camera(scene, name, loc, look=None, rot=None, ortho=None, hfov=None):
    cd = bpy.data.cameras.new(name)
    co = bpy.data.objects.new(name, cd)
    scene.collection.objects.link(co)
    co.location = loc
    if look is not None:
        co.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    if rot is not None:
        co.rotation_euler = rot
    if ortho:
        cd.type = 'ORTHO'
        cd.ortho_scale = ortho
    if hfov:
        cd.sensor_fit = 'HORIZONTAL'
        cd.angle_x = math.radians(hfov)
    cd.clip_end = 1000
    scene.camera = co
    return co


def render(scene, path, w, h, samples, transparent=False):
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    scene.cycles.samples = samples
    scene.render.film_transparent = transparent
    scene.render.image_settings.color_mode = 'RGBA' if transparent and not scene.render.use_compositing else 'RGB'
    scene.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print('RENDERED', path, round(time.time() - t, 1), 's', flush=True)


FOG = (0.86, 0.76, 0.58)  # 朝の光を含んだ淡い金色の霞
FOG_AMT = float(os.environ.get('FOG', '0.36'))


def air(scene):
    """朝の空: 淡い水色に薄い雲を散らし、地平の近くは淡い金色へ溶かす"""
    nt = scene.world.node_tree
    bg = next(n for n in nt.nodes if n.type == 'BACKGROUND')
    src = bg.inputs['Color'].links[0].from_socket
    N, L = nt.nodes.new, nt.links.new
    tc = N('ShaderNodeTexCoord')
    sp = N('ShaderNodeSeparateXYZ')
    L(tc.outputs['Generated'], sp.inputs[0])

    def mr(v, a, b, c, d):
        n = N('ShaderNodeMapRange')
        n.interpolation_type = 'SMOOTHERSTEP'
        for k, x in (('From Min', a), ('From Max', b), ('To Min', c), ('To Max', d)):
            n.inputs[k].default_value = x
        L(v, n.inputs['Value'])
        return n.outputs['Result']

    def mix(f, a, b):
        n = N('ShaderNodeMix')
        n.data_type = 'RGBA'
        for sk, v in ((n.inputs['Factor'], f), (n.inputs[6], a), (n.inputs[7], b)):
            if isinstance(v, (tuple, float)):
                sk.default_value = v
            else:
                L(v, sk)
        return n.outputs[2]

    def m(op, a, b):
        n = N('ShaderNodeMath')
        n.operation = op
        for k, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[k].default_value = v
            else:
                L(v, n.inputs[k])
        return n.outputs[0]
    # 写真の空の雲は残し、青を淡い水色へ寄せる
    grad = mix(mr(sp.outputs['Z'], 0.15, 0.95, 0.0, 1.0), (0.42, 0.60, 0.74, 1), (0.17, 0.33, 0.56, 1))
    col = mix(0.62, src, grad)
    # 薄い筋雲: 頭上の平面に写して、風の向きに引き伸ばす
    zz = m('MAXIMUM', sp.outputs['Z'], 0.06)
    cb = N('ShaderNodeCombineXYZ')
    u, v = m('DIVIDE', sp.outputs['X'], zz), m('DIVIDE', sp.outputs['Y'], zz)
    L(m('ADD', m('MULTIPLY', u, 0.55), m('MULTIPLY', v, 0.25)), cb.inputs[0])
    L(m('ADD', m('MULTIPLY', v, 1.5), m('MULTIPLY', u, -0.7)), cb.inputs[1])
    cb.inputs[2].default_value = float(os.environ.get('CIRRUS', '3.1'))  # 雲の模様の位置（家の上に薄く掛かる所を選ぶ）
    ns = N('ShaderNodeTexNoise')
    ns.inputs['Scale'].default_value = 0.85
    ns.inputs['Detail'].default_value = 9.0
    ns.inputs['Roughness'].default_value = 0.60
    ns.inputs['Distortion'].default_value = 0.7
    L(cb.outputs[0], ns.inputs['Vector'])
    cl = m('MULTIPLY', mr(ns.outputs['Fac'], 0.42, 0.72, 0.0, 0.85), mr(sp.outputs['Z'], 0.08, 0.30, 0.0, 1.0))
    col = mix(cl, col, (0.86, 0.84, 0.80, 1))
    col = mix(mr(sp.outputs['Z'], 0.04, 0.42, 1.0, 0.0), col, (0.80, 0.74, 0.61, 1))
    L(col, bg.inputs['Color'])


def light_shafts(path):
    """左奥の木立にだけ、斜めに差す光の筋を足す（背景の画像の上で。横は方位、縦は高さ）"""
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(h, w, 4)
    lon = ((np.arange(w) + 0.5) / w - 0.5) * 360
    lat = LAT[0] + (np.arange(h) + 0.5) / h * (LAT[1] - LAT[0])
    x, y = np.meshgrid(lon, lat)
    rng = np.random.default_rng(7)
    out = np.zeros_like(x, np.float32)
    for c in np.linspace(-16, 16, 11):
        c += rng.uniform(-1.2, 1.2)
        wd = rng.uniform(0.45, 1.3)
        # 右上から左下へ傾く筋。下へ行くほど広がって薄れる
        d = (x - c - (y - 8) * 0.62) / (wd * (1.0 + np.clip(16 - y, 0, 20) * 0.045))
        out += rng.uniform(0.35, 1.0) * np.exp(-d * d)
    env = np.clip((y + 1.5) / 5, 0, 1) * np.clip((21 - y) / 11, 0, 1) * np.exp(-((x + 2) / 13.0) ** 4)
    k = (np.clip(out, 0, 1.4) * env * 0.17)[..., None]
    a[..., :3] = 1 - (1 - a[..., :3]) * (1 - k * np.array([1.0, 0.90, 0.66], np.float32))
    img.pixels.foreach_set(a.ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


def render_air(scene, path, w, h, samples):
    """空だけの絵と、空を抜いた森の絵を分けて描き、森にだけ霧を掛けて重ねる（1 枚で混ぜると梢のまわりに白い縁が出る）"""
    air(scene)
    im = scene.render.image_settings
    # 1. 空だけ
    shown = [o for o in scene.objects if not o.hide_render and o.type not in ('LIGHT', 'CAMERA')]
    for o in shown:
        o.hide_render = True
    im.file_format, im.color_depth = 'OPEN_EXR', '16'
    render(scene, f'{W}/sky.exr', w, h, 4)
    im.file_format = 'PNG'
    im.color_depth = '8'
    for o in shown:
        o.hide_render = False
    # 2. 森と地面（空は透明）。奥行き（ミスト）は、空の混ざった縁の画素では森の分だけに戻して使う
    vl = scene.view_layers[0]
    vl.use_pass_mist = True
    ms = scene.world.mist_settings
    ms.start, ms.depth, ms.falloff = 24.0, 62.0, 'LINEAR'
    g = bpy.data.node_groups.new('air', 'CompositorNodeTree')
    g.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    N = g.nodes.new
    rl = N('CompositorNodeRLayers')
    rl.scene = scene
    sky = N('CompositorNodeImage')
    sky.image = bpy.data.images.load(f'{W}/sky.exr', check_existing=False)

    def math_(op, x, y):
        n = N('ShaderNodeMath')
        n.operation = op
        for i, v in enumerate((x, y)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                g.links.new(v, n.inputs[i])
        return n.outputs[0]

    def mix_(kind, fac, x, y):
        n = N('ShaderNodeMix')
        n.data_type, n.blend_type = 'RGBA', kind
        for k, v in (('Factor', fac), ('A', x), ('B', y)):
            # 同じ名前の入力が型ごとに並んでいるので、使える方を選ぶ
            sk = next(i for i in n.inputs if i.name == k and i.enabled)
            if isinstance(v, (int, float, tuple)):
                sk.default_value = v
            else:
                g.links.new(v, sk)
        return next(o for o in n.outputs if o.enabled)

    cov = rl.outputs['Alpha']
    gap = math_('SUBTRACT', 1.0, cov)
    mist = math_('DIVIDE', math_('SUBTRACT', rl.outputs['Mist'], gap), math_('MAXIMUM', cov, 0.02))
    f = math_('MULTIPLY', math_('MINIMUM', math_('MAXIMUM', mist, 0.0), 0.85), FOG_AMT)
    fog = mix_('MULTIPLY', 1.0, (*FOG, 1), cov)
    col = mix_('ADD', gap, mix_('MIX', f, rl.outputs['Image'], fog), sky.outputs['Image'])
    o = N('NodeGroupOutput')
    g.links.new(col, o.inputs[0])
    scene.compositing_node_group = g
    scene.render.use_compositing = True
    render(scene, path, w, h, samples, transparent=True)
    scene.render.use_compositing = False
    scene.render.film_transparent = False


def select_only(objs, active=None):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    if objs or active:
        bpy.context.view_layer.objects.active = active or objs[0]


def pin_source_uvs(o):
    """元の UVMap を参照している glTF マテリアル（Vector 未接続の Image Texture 等）が、
    ベイク用 UV 'bake' をアクティブにしても元の UV を読み続けるよう明示接続する。
    """
    orig_uv = next((u.name for u in o.data.uv_layers if u.name != 'bake'), None)
    if not orig_uv:
        return
    o.data.uv_layers[orig_uv].active_render = True
    for s in o.material_slots:
        m = s.material
        if not m or not m.use_nodes:
            continue
        nt = m.node_tree
        src_uv = None
        for nd in list(nt.nodes):
            if nd.type == 'TEX_IMAGE' and nd.name != 'bake_target' and not nd.inputs['Vector'].is_linked:
                if src_uv is None:
                    src_uv = nt.nodes.new('ShaderNodeUVMap')
                    src_uv.uv_map = orig_uv
                nt.links.new(src_uv.outputs['UV'], nd.inputs['Vector'])
            elif nd.type == 'NORMAL_MAP' and not nd.uv_map:
                nd.uv_map = orig_uv


def realize_instances(inst_list, decimate_map=None):
    """コレクションインスタンスを実メッシュ化し、種類に応じたデシメートと法線整理を行う"""
    if not inst_list:
        return []
    out_names = []
    for inst in inst_list:
        cname = inst.instance_collection.name
        select_only([inst])
        before = set(bpy.data.objects)
        bpy.ops.object.duplicates_make_real()
        created = [o for o in bpy.data.objects if o not in before and o.type == 'MESH']
        inst.hide_render = True
        if not created:
            continue
        select_only(created)
        bpy.ops.object.make_single_user(object=True, obdata=True, material=False)
        bpy.ops.object.convert(target='MESH')
        created = [o for o in bpy.context.selected_objects if o.type == 'MESH']
        ratio = 1.0
        if decimate_map:
            for key, r in decimate_map.items():
                if key in cname:
                    ratio = r
                    break
        for o in created:
            o['src_col'] = cname
            if ratio < 0.99 and len(o.data.polygons) > 300:
                select_only([o])
                dec = o.modifiers.new('dec', 'DECIMATE')
                dec.ratio = ratio
                bpy.ops.object.modifier_apply(modifier='dec')
            # デシメート後の破損したカスタム分割法線をクリアして滑らかに整える（苔石の黒三角を防止）
            if 'rock_moss' in cname or 'planter_pot' in cname:
                select_only([o])
                try:
                    bpy.ops.mesh.customdata_custom_splitnormals_clear()
                except Exception:
                    pass
                for poly in o.data.polygons:
                    poly.use_smooth = True
            out_names.append(o.name)
    return out_names


def unwrap_zero_overlap(o, angle_deg=66, margin=0.0016, repair=True, shape='CONCAVE', method='SCALED'):
    """滑らかな UV 展開＋重なった面だけを再展開してオーバーラップをゼロにする"""
    select_only([o])
    me = o.data
    uv = me.uv_layers.get('bake') or me.uv_layers.new(name='bake')
    me.uv_layers.active = uv
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(angle_deg), island_margin=margin, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(margin=margin, margin_method=method, rotate=True, shape_method=shape)
    if repair:
        for step_a in (30, 10, 1):
            bpy.ops.mesh.select_all(action='DESELECT')
            bpy.ops.uv.select_all(action='DESELECT')
            bpy.ops.uv.select_overlap()
            bpy.ops.object.mode_set(mode='OBJECT')
            ov = sum(1 for p in me.polygons if p.select)
            if ov == 0:
                break
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.uv.smart_project(angle_limit=math.radians(step_a), island_margin=margin, scale_to_bounds=False)
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.pack_islands(margin=margin, margin_method=method, rotate=True, shape_method=shape)
        else:
            bpy.ops.object.mode_set(mode='OBJECT')
    else:
        bpy.ops.object.mode_set(mode='OBJECT')


# =====================================================================
if STEP == 'renders':
    scene = open_scene(f'{WORK}/atelier.blend')
    insts, near, far, plant_insts, yard_insts, building, ground = classify(scene)
    bpy.data.collections['Interior'].hide_render = True
    print('near_trees', len(near), 'far_trees', len(far), 'plant_insts', len(plant_insts), 'yard_insts', len(yard_insts))

    def cam_vis(objs, v):
        for o in objs:
            o.visible_camera = v

    # ---- 地面: 真上から（建物・木・花・柵・石畳は写さず、影だけ落とす） ----
    cam_vis(building + insts, False)
    # 遠景丘陵は真上カメラには写さない
    hills = bpy.data.objects.get('distant_hills')
    if hills:
        hills.visible_camera = False
    # 石畳と目地は地面にぴったり載っているので、影も落とさない（真下の真っ黒な影が、縁からのぞくため）
    PAVE = [o for o in scene.objects if o.name.startswith(('flagstones', 'joint_sand', 'step_mulch', 'pebbles'))]
    print('PAVE', [o.name for o in PAVE])
    for o in PAVE:
        o.hide_render = True
    x0, x1, y0, y1 = GROUND
    # 範囲は 26×24m なのに画像は正方形なので、画素の縦横比で合わせる（合わせないと影や花壇が最大 1m ずれる）
    scene.render.pixel_aspect_x = (x1 - x0) / (y1 - y0)
    camera(scene, 'cam_ground', ((x0 + x1) / 2, (y0 + y1) / 2, 40), rot=(0, 0, 0), ortho=x1 - x0)
    render(scene, f'{W}/ground.png', 4096 // Q, 4096 // Q, 16 if QUICK else 256)
    scene.render.pixel_aspect_x = 1.0
    for o in PAVE:
        o.hide_render = False
    if hills:
        hills.visible_camera = True

    # 縁を滑らかに透かして、背景の地面へなじませる
    img = bpy.data.images.load(f'{W}/ground.png')
    n = img.size[0]
    a = np.empty(n * n * 4, np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(n, n, 4)
    u = (np.arange(n) + 0.5) / n
    edge = np.minimum(np.minimum(u, 1 - u)[None, :], np.minimum(u, 1 - u)[:, None]) * (x1 - x0)
    # 鉢・石・茂みの真下は光が届かず真っ黒に写る。平らな画像では縁からのぞくので、まわりの土の色を暗くして敷く
    lum = a[..., :3].max(-1)
    a[..., :3] = np.maximum(a[..., :3], fill_empty(a, lum > 0.14)[..., :3] * 0.45)
    fade = np.clip(edge / 2.4, 0, 1)
    a[..., 3] = fade * fade * (3 - 2 * fade)
    ga = bpy.data.images.new('ground_a', n, n, alpha=True)
    ga.pixels.foreach_set(a.ravel())
    ga.filepath_raw = f'{W}/ground_a.png'
    ga.file_format = 'PNG'
    ga.save()

    # ---- 背景: 最初の場所から 360 度ぐるりと撮った空・遠景丘陵・遠くの森 ----
    cam_vis(insts, True)
    cam_vis(building + near + plant_insts + yard_insts, False)
    cam_vis(ground, True)
    cb = camera(scene, 'cam_back', C, rot=(math.pi / 2, 0, 0))
    cb.data.type = 'PANO'
    cb.data.panorama_type = 'EQUIRECTANGULAR'
    cb.data.latitude_min = math.radians(LAT[0])
    cb.data.latitude_max = math.radians(LAT[1])
    cb.data.longitude_min = -math.pi
    cb.data.longitude_max = math.pi
    render_air(scene, f'{W}/backdrop.png', BACK_RES[0], BACK_RES[1], 16 if QUICK else 256)
    lift(f'{W}/backdrop.png', 0.82)  # 木陰の森を少し明るく（黒は締めたまま）
    light_shafts(f'{W}/backdrop.png')

    # ---- 近くの木: 形違いごとに正面から撮った高精細アルファ板（根元スカートをカットして接地を綺麗に） ----
    keep = {o.name: o.hide_render for o in scene.objects}
    srcs = {o.name for c in bpy.data.collections if c.name.startswith('src') for o in c.all_objects}
    for o in scene.objects:
        if o.type != 'LIGHT' and o.name not in srcs:
            o.hide_render = True
    variants = sorted({o.instance_collection.name for o in near})
    for v in variants:
        c = bpy.data.collections[v]
        e = bpy.data.objects.new('bb_src', None)
        e.instance_type = 'COLLECTION'
        e.instance_collection = c
        scene.collection.objects.link(e)
        bpy.context.view_layer.update()
        pts = [o.matrix_world @ Vector(b) - c.instance_offset for o in c.all_objects if o.type == 'MESH' for b in o.bound_box]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        # 松・モミの根元の広がる土スカート部分を下端 2.4% 切り落として、芝生に幹だけが自然に生えるようにする
        if 'pine_tree' in v or 'fir_tree' in v:
            lo.z += (hi.z - lo.z) * 0.024
        bw, bh = hi.x - lo.x, hi.z - lo.z
        c['bb'] = (lo.x, lo.z, bw, bh)
        res_h = 2048 // Q
        res_w = max(64, int(res_h * bw / bh))
        camera(scene, 'cam_bb', ((lo.x + hi.x) / 2, lo.y - 50, (lo.z + hi.z) / 2), rot=(math.pi / 2, 0, 0), ortho=max(bw, bh))
        render(scene, f'{W}/bb_{v}.png', res_w, res_h, 16 if QUICK else 192, transparent=True)
        lift(f'{W}/bb_{v}.png', 0.66 if 'pine' in v else 0.88, (0.94, 1.05, 0.90) if 'pine' in v else (1, 1, 1))
        bpy.data.objects.remove(e, do_unlink=True)
        print('BB', v, [round(x, 2) for x in c['bb']], flush=True)
    for o in scene.objects:
        if o.name in keep:
            o.hide_render = keep[o.name]
    json.dump({v: list(bpy.data.collections[v]['bb']) for v in variants}, open(f'{W}/bb.json', 'w'))
    print('RENDERS OK')

# =====================================================================
elif STEP == 'window':
    # 左の窓から見える外（サイトの scene.ts の WINDOW_VIEW と同じ目の位置・画角）。window-view.webp にする
    scene = open_scene(f'{WORK}/atelier.blend')
    bpy.data.collections['Interior'].hide_render = True
    for n in ('Glass', 'Rest', 'Front', 'Roof', 'Door', 'Sign'):  # 建物は影だけ残す
        for o in (bpy.data.collections[n].objects if n in bpy.data.collections else ()):
            if o.type == 'MESH':
                o.visible_camera = False
    camera(scene, 'cam_window', (-2.75, 0.6, 1.65), rot=(math.pi / 2, 0, math.pi / 2), hfov=110)
    render_air(scene, f'{W}/window.png', 1600, 1000, 32 if QUICK else 384)
    lift(f'{W}/window.png', 0.80)

# =====================================================================
elif STEP == 'bake':
    scene = open_scene(f'{WORK}/atelier.blend')
    insts, near, far, plant_insts, yard_insts, building, ground = classify(scene)
    bpy.data.collections['Interior'].hide_render = True
    # 遠くの木と林縁低木は焼き込みを遅くするだけなので外す（近くの木の影は残す）
    for o in far:
        o.hide_render = True

    # 1) Yard のインスタンス（苔石・素焼き鉢）を実メッシュ化
    yard_real = realize_instances(yard_insts, decimate_map={'rock_moss': 0.35, 'planter_pot': 0.85})
    # 2) カスタム植栽（紫陽花・ラベンダー・デルフィニウム・ギボウシ・アイビー＆バラ）を先に記録してからインスタンス展開
    hero_plant_names = [o.name for o in bpy.data.collections['Plants'].objects if o.type == 'MESH' and not o.hide_render]
    plant_real = realize_instances(plant_insts, decimate_map={
        'shrub_02': 0.34, 'shrub_03': 0.65, 'shrub_04': 0.38,
        'fern_02': 0.55, 'periwinkle': 0.55, 'flower_': 0.55,
        'weed_plant': 0.55, 'grass_medium': 0.75,
    })
    hero_set = set(hero_plant_names)
    plant_real = [n for n in plant_real if n not in hero_set]
    border_plant_names = [n for n in plant_real if not any(k in bpy.data.objects[n].get('src_col', '') for k in ('shrub_02', 'shrub_03', 'shrub_04'))]
    shrub_plant_names = [n for n in plant_real if n not in border_plant_names]
    bpy.context.view_layer.update()

    all_real_set = set(yard_real) | set(plant_real)

    def members(cname):
        return [o for o in bpy.data.collections[cname].objects
                if o.type == 'MESH' and not o.hide_render and o.name not in all_real_set]

    def join_objs(objs, name):
        objs = [o for o in objs if o and o.type == 'MESH']
        select_only(objs)
        bpy.ops.object.convert(target='MESH')
        if len(objs) > 1:
            bpy.ops.object.join()
        o = bpy.context.view_layer.objects.active
        o.name = name
        return o.name

    groups = {
        'Plants_Hero': join_objs([bpy.data.objects[n] for n in hero_plant_names], 'Plants_Hero'),
        'Plants_Border': join_objs([bpy.data.objects[n] for n in border_plant_names], 'Plants_Border'),
        'Plants_Shrubs': join_objs([bpy.data.objects[n] for n in shrub_plant_names], 'Plants_Shrubs'),
        'Front': join_objs(members('Front'), 'Front'),
        'Roof': join_objs(members('Roof'), 'Roof'),
        'Rest': join_objs(members('Rest'), 'Rest'),
        'Door': 'Door',
        'Sign': join_objs(members('Sign'), 'Sign'),
        'Yard': join_objs(members('Yard') + [bpy.data.objects[n] for n in yard_real], 'Yard'),
    }
    print('GROUPS', {g: len(bpy.data.objects[n].data.polygons) for g, n in groups.items()}, flush=True)
    groups = {g: bpy.data.objects[n] for g, n in groups.items()}

    SIZES = {
        'Front': 4096, 'Roof': 4096, 'Rest': 4096, 'Yard': 4096,
        'Door': 2048, 'Sign': 1024,
        'Plants_Hero': 4096, 'Plants_Border': 4096, 'Plants_Shrubs': 4096,
    }
    SAMPLES = {
        'Front': 512, 'Roof': 384, 'Rest': 384, 'Yard': 384,
        'Door': 512, 'Sign': 512,
        'Plants_Hero': 320, 'Plants_Border': 256, 'Plants_Shrubs': 256,
    }
    if os.environ.get('SPP'):  # 画素数はそのままで、サンプルだけ減らして確かめる
        SAMPLES = {k: int(os.environ['SPP']) for k in SAMPLES}
    if QUICK:
        SIZES = {k: max(512, v // QDIV) for k, v in SIZES.items()}
        SAMPLES = {k: 16 for k in SAMPLES}

    # UV 展開（元の UVMap を全マテリアルに明示固定してからベイク UV を作成する）
    for g, o in groups.items():
        pin_source_uvs(o)
        t_u = time.time()
        is_plant = g.startswith('Plants_')
        unwrap_zero_overlap(o, angle_deg=66, margin=0.0007 if not is_plant else 0.0004,
                            repair=not is_plant, shape='CONVEX' if is_plant else 'CONCAVE',
                            method='FRACTION' if is_plant else 'SCALED')  # 小さな花びらが何万枚もあるので、余白は画像の実寸で決める（2 画素弱）
        o['bake_group'] = g
        print(f'UV {g}: {len(o.data.polygons)} tris ({round(time.time()-t_u, 1)}s)', flush=True)

    # RESUME=1: 組ごとに済みの印（ext_<組>.done）を残し、途中で止まっても続きから焼く。UV の並びは ext_uv.npz に固定する
    RESUME = bool(os.environ.get('RESUME'))

    def corner_points(o):
        """面の角ごとの頂点の位置（面の順番が同じかを確かめる）"""
        me = o.data
        vi, co = np.empty(len(me.loops), np.int32), np.empty(len(me.vertices) * 3, np.float32)
        me.loops.foreach_get('vertex_index', vi)
        me.vertices.foreach_get('co', co)
        return co.reshape(-1, 3)[vi]

    if RESUME:
        lock = f'{W}/ext_uv.npz'
        if os.path.exists(lock):
            saved = np.load(lock)
            for g, o in groups.items():
                assert len(saved[g]) == len(o.data.loops) * 2, f'{g} の形が変わっています。{lock} と *.done を外して焼き直してください'
                if g + '_co' in saved.files:  # 場面を組み直すと、面取りした部品の面の順番が変わることがある。その組の UV と画像はもう合わない
                    co = corner_points(o)
                    assert np.abs(co - saved[g + '_co']).max() < 1e-3, f'{g} の面の順番が変わっています。焼いたときの場面を使うか、{lock} と *.done を外して全部焼き直してください'
                o.data.uv_layers['bake'].data.foreach_set('uv', saved[g])
                o.data.update()
            print('UV LOCKED', flush=True)
        else:
            out_ = {}
            for g, o in groups.items():
                out_[g] = np.empty(len(o.data.loops) * 2, np.float32)
                o.data.uv_layers['bake'].data.foreach_get('uv', out_[g])
                out_[g + '_co'] = corner_points(o)
            np.savez(lock, **out_)
            print('UV SAVED', flush=True)

    def done(g, mark=False):
        f = f'{W}/ext_{g}.done'
        if mark and RESUME:
            open(f, 'w').close()
        return RESUME and os.path.exists(f)

    scene.render.bake.margin_type = 'EXTEND'
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 4
    scene.cycles.sample_clamp_indirect = 8.0
    scene.cycles.use_denoising = False

    def target(o, img):
        for s in o.material_slots:
            if not s.material:
                continue
            nt = s.material.node_tree
            n = nt.nodes.get('bake_target') or nt.nodes.new('ShaderNodeTexImage')
            n.name = 'bake_target'
            n.image = img
            u = nt.nodes.get('bake_uv') or nt.nodes.new('ShaderNodeUVMap')
            u.name = 'bake_uv'
            u.uv_map = 'bake'
            nt.links.new(u.outputs['UV'], n.inputs['Vector'])
            nt.nodes.active = n

    only = {s.strip() for s in os.environ.get('ONLY_GROUPS', '').split(',') if s.strip()}
    for g, o in groups.items():
        if (only and g not in only) or done(g):
            continue
        t = time.time()
        is_plant = g.startswith('Plants_')
        # 扉や正面・窓まわりの焼き込みには室内の明かりを生かす
        bpy.data.collections['Interior'].hide_render = is_plant
        img = bpy.data.images.new(f'ext_{g}', SIZES[g], SIZES[g], alpha=True, float_buffer=True)
        target(o, img)
        scene.cycles.samples = SAMPLES[g]
        scene.render.bake.margin = 0
        # 葉のつやは見る向きで変わる白い照り返しなので焼かない（白っぽく抜けて見えるため）
        scene.render.bake.use_pass_glossy = not is_plant
        select_only([o])
        bpy.ops.object.bake(type='COMBINED', use_clear=True, margin=scene.render.bake.margin)
        # 葉は細かい島の集まりなので、ノイズ取りで隣の葉とにじませない
        finish(img, f'{W}/ext_{g}.exr', clean=not is_plant)
        img = load_linear(f'{W}/ext_{g}.exr')
        if is_plant:  # 強い日差しで抜けた花と葉の色みを戻す
            px = np.empty(SIZES[g] * SIZES[g] * 4, np.float32)
            img.pixels.foreach_get(px)
            px = px.reshape(-1, 4)
            lum = px[:, :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)
            px[:, :3] = np.maximum(0, lum[:, None] + (px[:, :3] - lum[:, None]) * 1.3)
            img.pixels.foreach_set(px.ravel())
        scene.view_settings.exposure = -0.3 if is_plant else 0.0  # 日なたの花びらと葉が白く飛ばないように
        img.save_render(f'{W}/ext_{g}.png', scene=scene)
        scene.view_settings.exposure = 0.0
        done(g, True)
        print('BAKED', g, SIZES[g], f'{SAMPLES[g]}spp', round(time.time() - t, 1), 's', flush=True)

    bpy.data.collections['Interior'].hide_render = True
    # 各植物グループの透過アルファ（葉・花弁の正確な輪郭）を別パスで焼き、RGBA 画像に合成する
    plant_groups = ('Plants_Hero', 'Plants_Border', 'Plants_Shrubs')
    for g in plant_groups:
        if (only and g not in only) or done(g + '_alpha'):
            continue
        o = groups[g]
        for s in o.material_slots:
            m = s.material
            if not m or m.get('_alpha_switched'):
                continue
            nt = m.node_tree
            out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
            bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            em = nt.nodes.new('ShaderNodeEmission')
            if bsdf and bsdf.inputs['Alpha'].is_linked:
                nt.links.new(bsdf.inputs['Alpha'].links[0].from_socket, em.inputs['Color'])
            else:
                em.inputs['Color'].default_value = (1, 1, 1, 1)
            nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
            m['_alpha_switched'] = True
        alpha = bpy.data.images.new(f'ext_{g}_alpha', SIZES[g], SIZES[g], alpha=False, float_buffer=False)
        alpha.colorspace_settings.name = 'Non-Color'
        target(o, alpha)
        scene.cycles.samples = 4
        select_only([o])
        bpy.ops.object.bake(type='EMIT', use_clear=True, margin=2)
        col = bpy.data.images.load(f'{W}/ext_{g}.png')
        n = col.size[0]
        c = np.empty(n * n * 4, np.float32)
        col.pixels.foreach_get(c)
        al = np.empty(n * n * 4, np.float32)
        alpha.pixels.foreach_get(al)
        av = al.reshape(n, n, 4)[..., 0]
        # 葉の透けた所の色は背景が混ざっているので、葉の内側の色で埋めてから透けを付ける
        c = fill_empty(c.reshape(n, n, 4), av > 0.85).reshape(-1, 4)
        c[:, 3] = av.ravel()
        out_img = bpy.data.images.new(f'{g}_rgba', n, n, alpha=True)
        out_img.pixels.foreach_set(c.ravel())
        out_img.filepath_raw = f'{W}/ext_{g}_rgba.png'
        out_img.file_format = 'PNG'
        out_img.save()
        done(g + '_alpha', True)
        print('ALPHA OK', g, flush=True)

    bpy.ops.wm.save_as_mainfile(filepath=f'{W}/ext_baked.blend')
    print('BAKE OK')

# =====================================================================
elif STEP == 'export':
    out_path = os.environ.get('OUT', f'{WORK}/out/exterior-web.glb')
    scale = float(os.environ.get('TEXSCALE', '1'))
    webp_q = int(os.environ.get('WEBP_Q', '86'))
    scene = open_scene(f'{W}/ext_baked.blend')
    keep = []

    def load(path):
        img = bpy.data.images.load(path, check_existing=False)
        if scale != 1:
            img.scale(max(64, int(img.size[0] * scale)), max(64, int(img.size[1] * scale)))
        return img

    def mat(name, img, alpha=False):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        p = nt.nodes['Principled BSDF']
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = img
        nt.links.new(t.outputs['Color'], p.inputs['Base Color'])
        if alpha:
            nt.links.new(t.outputs['Alpha'], p.inputs['Alpha'])
        return m

    GROUPS_OUT = ('Front', 'Roof', 'Rest', 'Door', 'Sign', 'Yard', 'Plants_Hero', 'Plants_Border', 'Plants_Shrubs')
    for g in GROUPS_OUT:
        o = bpy.data.objects[g]
        is_plant = g.startswith('Plants_')
        img = load(f'{W}/ext_{g}_rgba.png' if is_plant else f'{W}/ext_{g}.png')
        for uv in [u for u in o.data.uv_layers if u.name != 'bake']:
            o.data.uv_layers.remove(uv)
        o.data.uv_layers[0].name = 'UVMap'
        # 焼き込み済みなのでシェーダー用の頂点カラー（piece_tint / leaf_tint）をすべて外す
        for ca in list(o.data.color_attributes):
            o.data.color_attributes.remove(ca)
        o.data.materials.clear()
        o.data.materials.append(mat(f'web_{g}', img, alpha=is_plant))
        keep.append(o)

    def quad(name, corners, uvs, m):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new('UVMap')
        f = bm.faces.new([bm.verts.new(c) for c in corners])
        for loop, uv in zip(f.loops, uvs):
            loop[uvl].uv = uv
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(m)
        o = bpy.data.objects.new(name, me)
        scene.collection.objects.link(o)
        keep.append(o)
        return o

    for n in ('Ground', 'Backdrop', 'Glass'):
        if n in bpy.data.objects:
            bpy.data.objects[n].name = n + '_src'
    UV4 = ((0, 0), (1, 0), (1, 1), (0, 1))
    # 地面（4096 RGBA は WebP でも 4MB になるため、PC 2048px・スマホ 1536px へ最適化）
    x0, x1, y0, y1 = GROUND
    gz = GLEVEL + 0.002
    g_img = bpy.data.images.load(f'{W}/ground_a.png', check_existing=False)
    g_sz = 3072 if scale >= 1 else 1536
    if g_img.size[0] > g_sz:
        g_img.scale(g_sz, g_sz)
    quad('Ground', ((x0, y0, gz), (x1, y0, gz), (x1, y1, gz), (x0, y1, gz)), UV4,
         mat('web_Ground', g_img, alpha=True))

    # 背景パノラマ（空＋丘陵＋遠くの森）
    NU, NV = 128, 48
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    grid = []
    for j in range(NV + 1):
        lat = math.radians(LAT[0] + (LAT[1] - LAT[0]) * j / NV)
        row = []
        for i in range(NU + 1):
            lon = -math.pi + 2 * math.pi * i / NU
            d = Vector((math.sin(lon) * math.cos(lat), math.cos(lon) * math.cos(lat), math.sin(lat)))
            hz = math.hypot(d.x, d.y)
            t = BACK_R / hz
            if d.z < 0:
                t = min(t, (C.z - (GLEVEL - 0.01)) / -d.z)
            row.append((bm.verts.new(C + d * t), (i / NU, j / NV)))
        grid.append(row)
    for j in range(NV):
        for i in range(NU):
            q = [grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]]
            f = bm.faces.new([v for v, _ in q])
            for lp, (_, uv) in zip(f.loops, q):
                lp[uvl].uv = uv
    me = bpy.data.meshes.new('Backdrop')
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat('web_Backdrop', load(f'{W}/backdrop.png')))
    bo = bpy.data.objects.new('Backdrop', me)
    scene.collection.objects.link(bo)
    keep.append(bo)

    # 近くの木（立て板）
    bb = json.load(open(f'{W}/bb.json'))
    tmats = {v: mat(f'web_{v}', load(f'{W}/bb_{v}.png'), alpha=True) for v in bb}
    insts = [o for o in scene.objects if o.instance_type == 'COLLECTION' and o.instance_collection and o.instance_collection.name in bb]
    k = 0
    for o in insts:
        if not is_near(o):
            continue
        lx, lz, w, h = bb[o.instance_collection.name]
        s = o.scale.x
        d = Vector((o.location.x - P.x, o.location.y - P.y, 0)).normalized()
        ax = Vector((d.y, -d.x, 0))
        if ax.x < 0:
            ax = -ax
        base = o.location
        a0 = base + ax * (lx * s)
        a1 = base + ax * ((lx + w) * s)
        z0 = max(GLEVEL - 0.04, base.z + lz * s)
        z1 = base.z + (lz + h) * s
        quad(f'Tree{k:02d}', ((a0.x, a0.y, z0), (a1.x, a1.y, z0), (a1.x, a1.y, z1), (a0.x, a0.y, z1)), UV4, tmats[o.instance_collection.name])
        k += 1
    print('TREES', k)

    # 窓ガラス: 材質なし・外向き。サイト側で空と森を映す
    panes = [o for o in bpy.data.collections['Glass'].objects if o.type == 'MESH']
    for o in panes:
        o.hide_render = False
        o.hide_set(False)
    select_only(panes)
    bpy.ops.object.join()
    gl = bpy.context.view_layer.objects.active
    gl.name = 'Glass'
    gl.data.materials.clear()
    keep.append(gl)
    print('GLASS panes', len(gl.data.polygons))

    # 扉の蝶番親ノードを維持（量子化で回転軸がずれないように）
    d = bpy.data.objects['Door']
    d.name = 'DoorMesh'
    hinge = bpy.data.objects.new('Door', None)
    scene.collection.objects.link(hinge)
    hinge.matrix_world = d.matrix_world.copy()
    d.parent = hinge
    d.matrix_parent_inverse = hinge.matrix_world.inverted()
    keep.append(hinge)

    for o in bpy.context.view_layer.objects:
        o.select_set(o in keep)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=out_path, export_format='GLB', use_selection=True, export_apply=True,
        export_draco_mesh_compression_enable=False,
        export_image_format=os.environ.get('IMGFMT', 'WEBP'), export_image_quality=webp_q, export_normals=False, export_materials='EXPORT',
        export_yup=True)
    print('EXPORTED', out_path, os.path.getsize(out_path))
