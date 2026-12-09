# 写真風の外観を、サイトでその場で描ける形にする（atelier.blend → out/exterior.glb）
# 建物は光と質感を画像に焼き込み、地面は真上から撮った写真を貼り、遠くの空と森は 1 枚の背景、
# 近くの木は立てた板（ビルボード）、鉢植えと花は形のまま焼き込む。
#   STEP=renders  地面・背景・木の板の画像を描く
#   STEP=bake     建物と鉢植え・花を焼き込む（→ web/ext_baked.blend）
#   STEP=export   glTF に書き出す（OUT・TEXSCALE）
#   QUICK=1 で試し（画像 1/4・少ないサンプル）
import bpy, bmesh, math, os, sys, time
import numpy as np
from mathutils import Matrix, Vector

STEP = os.environ.get('STEP', 'renders')
QUICK = bool(os.environ.get('QUICK'))
W = '/tmp/blend/web'
os.makedirs(W, exist_ok=True)
Q = 4 if QUICK else 1

# サイトの道順の最初の場所（横長の画面の outside）。背景はここから見た景色
P = Vector((0.05, -12.6, 2.0))  # three の (0.05, 2.0, 12.6)
HOUSE = Vector((0.05, -0.3))
NEAR = 14.0  # 建物からこの距離より近い木は板にし、遠い木は背景に入れる
GROUND = (-8.0, 8.0, -8.0, 8.0)  # 地面（草）の範囲 x0, x1, y0, y1（Blender）
BACK_D = 30.0  # 背景の板までの距離
BACK_HFOV = 100.0
BACK_RES = (3200 // Q, 2400 // Q)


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
    s.render.resolution_percentage = 100
    s.render.image_settings.file_format = 'PNG'
    return s


def classify(scene):
    insts = [o for o in scene.objects if o.instance_type == 'COLLECTION' and o.instance_collection]
    trees = [o for o in insts if 'tree' in o.instance_collection.name]
    near = [o for o in trees if (Vector((o.location.x, o.location.y)) - HOUSE).length < NEAR]
    plants = [o for o in insts if o.users_collection[0].name == 'Front']
    building = [o for c in ('Front', 'Rest', 'Door') for o in bpy.data.collections[c].objects if o.type == 'MESH']
    ground = [o for o in bpy.data.collections['Ground'].objects]
    return insts, trees, near, plants, building, ground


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
    scene.render.image_settings.color_mode = 'RGBA' if transparent else 'RGB'
    scene.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print('RENDERED', path, round(time.time() - t, 1), 's', flush=True)


# =====================================================================
if STEP == 'renders':
    scene = open_scene('/tmp/blend/atelier.blend')
    insts, trees, near, plants, building, ground = classify(scene)
    bpy.data.collections['Interior'].hide_render = True
    print('trees', len(trees), 'near', len(near), 'plants', len(plants))

    def cam_vis(objs, v):
        for o in objs:
            o.visible_camera = v

    # ---- 地面: 真上から（建物・木・鉢は写さず、影だけ落とす） ----
    cam_vis(building + insts, False)
    x0, x1, y0, y1 = GROUND
    camera(scene, 'cam_ground', ((x0 + x1) / 2, (y0 + y1) / 2, 40), rot=(0, 0, 0), ortho=x1 - x0)
    render(scene, f'{W}/ground.png', 4096 // Q, 4096 // Q, 16 if QUICK else 64)
    # 縁を透かして、背景の地面へなじませる
    img = bpy.data.images.load(f'{W}/ground.png')
    n = img.size[0]
    a = np.empty(n * n * 4, np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(n, n, 4)
    u = (np.arange(n) + 0.5) / n
    edge = np.minimum(np.minimum(u, 1 - u)[None, :], np.minimum(u, 1 - u)[:, None]) * (x1 - x0)
    fade = np.clip(edge / 2.0, 0, 1)
    a[..., 3] = fade * fade * (3 - 2 * fade)
    ga = bpy.data.images.new('ground_a', n, n, alpha=True)
    ga.pixels.foreach_set(a.ravel())
    ga.filepath_raw = f'{W}/ground_a.png'
    ga.file_format = 'PNG'
    ga.save()

    # ---- 背景: 最初の場所から奥を見た景色（近くの物は写さない） ----
    cam_vis(insts, True)
    cam_vis(building + near + plants, False)
    cam_vis(ground, True)
    camera(scene, 'cam_back', P, look=P + Vector((0, 1, 0)), hfov=BACK_HFOV)
    render(scene, f'{W}/backdrop.png', BACK_RES[0], BACK_RES[1], 16 if QUICK else 64)

    # ---- 近くの木: 形違いごとに、正面から撮った板の画像 ----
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
        bw, bh = hi.x - lo.x, hi.z - lo.z
        c['bb'] = (lo.x, lo.z, bw, bh)
        res_h = 1024 // Q
        res_w = max(64, int(res_h * bw / bh))
        camera(scene, 'cam_bb', ((lo.x + hi.x) / 2, lo.y - 50, (lo.z + hi.z) / 2), rot=(math.pi / 2, 0, 0), ortho=max(bw, bh))
        render(scene, f'{W}/bb_{v}.png', res_w, res_h, 16 if QUICK else 48, transparent=True)
        bpy.data.objects.remove(e, do_unlink=True)
        print('BB', v, [round(x, 2) for x in c['bb']], flush=True)
    for o in scene.objects:
        if o.name in keep:
            o.hide_render = keep[o.name]
    # 板の大きさの記録を残す
    import json
    json.dump({v: list(bpy.data.collections[v]['bb']) for v in variants}, open(f'{W}/bb.json', 'w'))
    print('RENDERS OK')

# =====================================================================
elif STEP == 'bake':
    scene = open_scene('/tmp/blend/atelier.blend')
    insts, trees, near, plants, building, ground = classify(scene)
    bpy.data.collections['Interior'].hide_render = True
    # 遠くの木と草は、焼き込みを遅くするだけなので外す（近くの木の影は残す）
    for o in trees:
        if o not in near:
            o.hide_render = True
    bpy.data.objects['grass_scatter'].hide_render = True

    def select_only(objs, active=None):
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = active or objs[0]

    # 鉢植え・花・草を形にする
    select_only(plants)
    before = set(bpy.data.objects)
    bpy.ops.object.duplicates_make_real()
    real = [o for o in bpy.data.objects if o not in before and o.type == 'MESH']
    for o in plants:
        o.hide_render = True
    select_only(real)
    bpy.ops.object.make_single_user(object=True, obdata=True, material=False)
    bpy.ops.object.convert(target='MESH')
    real_names = {o.name for o in bpy.context.selected_objects if o.type == 'MESH'}
    bpy.context.view_layer.update()

    def members(col):
        return [o for o in bpy.data.collections[col].objects if o.type == 'MESH' and not o.hide_render and o.name not in real_names and o.name != 'Plants']

    def join(objs, name):
        objs = [o for o in objs if o.type == 'MESH']
        select_only(objs)
        bpy.ops.object.convert(target='MESH')
        if len(objs) > 1:
            bpy.ops.object.join()
        o = bpy.context.view_layer.objects.active
        o.name = name
        return o.name

    groups = {
        'Plants': join([bpy.data.objects[n] for n in real_names], 'Plants'),
        'Front': join(members('Front'), 'Front'),
        'Rest': join(members('Rest'), 'Rest'),
        'Door': 'Door',
    }
    print('GROUPS', groups, flush=True)
    groups = {g: bpy.data.objects[n] for g, n in groups.items()}
    # 鉢植えと花は細かすぎるので、面の数を減らす（焼き込むので見た目はほぼ変わらない）
    pl = groups['Plants']
    select_only([pl])
    dec = pl.modifiers.new('dec', 'DECIMATE')
    dec.ratio = 0.25
    bpy.ops.object.modifier_apply(modifier='dec')
    for a in list(pl.data.color_attributes):
        pl.data.color_attributes.remove(a)
    SIZES = {'Front': 4096, 'Rest': 2048, 'Door': 1024, 'Plants': 2048}
    SAMPLES = {'Front': 96, 'Rest': 96, 'Door': 128, 'Plants': 64}
    if QUICK:
        SIZES = {k: v // 4 for k, v in SIZES.items()}
        SAMPLES = {k: 16 for k in SAMPLES}
    for g, o in groups.items():
        select_only([o])
        uv = o.data.uv_layers.get('bake') or o.data.uv_layers.new(name='bake')
        o.data.uv_layers.active = uv
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.003, scale_to_bounds=False)
        bpy.ops.uv.pack_islands(margin=0.004, rotate=True)
        bpy.ops.object.mode_set(mode='OBJECT')
        o['bake_group'] = g

    scene.render.bake.margin = 16
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.cycles.max_bounces = 6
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

    for g, o in groups.items():
        t = time.time()
        # 扉の内側や敷居は部屋の明かりで照らす（扉をくぐるときに見える）
        bpy.data.collections['Interior'].hide_render = g == 'Plants'
        img = bpy.data.images.new(f'ext_{g}', SIZES[g], SIZES[g], alpha=False, float_buffer=True)
        target(o, img)
        scene.cycles.samples = SAMPLES[g]
        select_only([o])
        bpy.ops.object.bake(type='COMBINED', use_clear=True, margin=16)
        img.save_render(f'{W}/ext_{g}.png', scene=scene)
        print('BAKED', g, round(time.time() - t, 1), 's', flush=True)

    bpy.data.collections['Interior'].hide_render = True
    # 鉢植え・花の透け（葉の形）を別の画像に焼き、色の画像に重ねる
    o = groups['Plants']
    for s in o.material_slots:
        m = s.material
        if not m:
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
    alpha = bpy.data.images.new('ext_Plants_alpha', SIZES['Plants'], SIZES['Plants'], alpha=False, float_buffer=False)
    alpha.colorspace_settings.name = 'Non-Color'
    target(o, alpha)
    scene.cycles.samples = 4
    select_only([o])
    bpy.ops.object.bake(type='EMIT', use_clear=True, margin=4)
    col = bpy.data.images.load(f'{W}/ext_Plants.png')
    n = col.size[0]
    c = np.empty(n * n * 4, np.float32)
    col.pixels.foreach_get(c)
    al = np.empty(n * n * 4, np.float32)
    alpha.pixels.foreach_get(al)
    c = c.reshape(-1, 4)
    c[:, 3] = al.reshape(-1, 4)[:, 0]
    out = bpy.data.images.new('plants_rgba', n, n, alpha=True)
    out.pixels.foreach_set(c.ravel())
    out.filepath_raw = f'{W}/ext_Plants_rgba.png'
    out.file_format = 'PNG'
    out.save()
    bpy.ops.wm.save_as_mainfile(filepath=f'{W}/ext_baked.blend')
    print('BAKE OK')

# =====================================================================
elif STEP == 'export':
    import json
    out_path = os.environ.get('OUT', '/tmp/blend/out/exterior-web.glb')
    scale = float(os.environ.get('TEXSCALE', '1'))
    scene = open_scene(f'{W}/ext_baked.blend')
    keep = []

    def load(path, alpha=False):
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

    for g in ('Front', 'Rest', 'Door', 'Plants'):
        o = bpy.data.objects[g]
        img = load(f'{W}/ext_Plants_rgba.png' if g == 'Plants' else f'{W}/ext_{g}.png')
        for uv in [u for u in o.data.uv_layers if u.name != 'bake']:
            o.data.uv_layers.remove(uv)
        o.data.uv_layers[0].name = 'UVMap'
        o.data.materials.clear()
        o.data.materials.append(mat(f'web_{g}', img, alpha=g == 'Plants'))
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

    for n in ('Ground', 'Backdrop'):
        if n in bpy.data.objects:
            bpy.data.objects[n].name = n + '_src'
    UV4 = ((0, 0), (1, 0), (1, 1), (0, 1))
    # 地面
    x0, x1, y0, y1 = GROUND
    quad('Ground', ((x0, y0, 0.002), (x1, y0, 0.002), (x1, y1, 0.002), (x0, y1, 0.002)), UV4,
         mat('web_Ground', load(f'{W}/ground_a.png'), alpha=True))
    # 背景（最初の場所から奥へ BACK_D の板。描いたときの画角と同じ大きさ）
    bw = 2 * BACK_D * math.tan(math.radians(BACK_HFOV / 2))
    bh = bw * BACK_RES[1] / BACK_RES[0]
    by = P.y + BACK_D
    quad('Backdrop', ((P.x - bw / 2, by, P.z - bh / 2), (P.x + bw / 2, by, P.z - bh / 2), (P.x + bw / 2, by, P.z + bh / 2), (P.x - bw / 2, by, P.z + bh / 2)), UV4,
         mat('web_Backdrop', load(f'{W}/backdrop.png')))
    # 近くの木（最初の場所の方を向けて立てる）
    bb = json.load(open(f'{W}/bb.json'))
    tmats = {v: mat(f'web_{v}', load(f'{W}/bb_{v}.png'), alpha=True) for v in bb}
    insts = [o for o in scene.objects if o.instance_type == 'COLLECTION' and o.instance_collection and o.instance_collection.name in bb]
    k = 0
    for o in insts:
        if (Vector((o.location.x, o.location.y)) - HOUSE).length >= NEAR:
            continue
        lx, lz, w, h = bb[o.instance_collection.name]
        s = o.scale.x
        # 板の横軸: P から木への向きに直交
        d = Vector((o.location.x - P.x, o.location.y - P.y, 0)).normalized()
        ax = Vector((d.y, -d.x, 0))
        if ax.x < 0:
            ax = -ax
        base = o.location
        a0 = base + ax * (lx * s)
        a1 = base + ax * ((lx + w) * s)
        z0 = base.z + lz * s
        z1 = z0 + h * s
        quad(f'Tree{k:02d}', ((a0.x, a0.y, z0), (a1.x, a1.y, z0), (a1.x, a1.y, z1), (a0.x, a0.y, z1)), UV4, tmats[o.instance_collection.name])
        k += 1
    print('TREES', k)
    # 扉は、蝶番の位置に置いた空の親「Door」の下に入れる。glTF を軽くするとき（量子化）、形を持つ節の原点は
    # 形の中心へ移されるので、そのままでは扉が真ん中を軸に回ってしまう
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
    bpy.ops.export_scene.gltf(
        filepath=out_path, export_format='GLB', use_selection=True, export_apply=True,
        export_draco_mesh_compression_enable=False,
        export_image_format='WEBP', export_image_quality=85, export_normals=False, export_materials='EXPORT',
        export_yup=True)
    print('EXPORTED', out_path, os.path.getsize(out_path))
