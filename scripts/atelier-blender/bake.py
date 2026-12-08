# 外観の光と質感を画像に焼き込み、圧縮した glTF に書き出す
import bpy, sys, os, time
sys.path.insert(0, '/tmp/blend')
from light import setup_light

SIZES = {'Front': 4096, 'Rest': 2048, 'Door': 1024, 'Ground': 2048}
SAMPLES = {'Front': 64, 'Rest': 64, 'Door': 96, 'Ground': 48}
if os.environ.get('QUICK'):
    SIZES = {k: v // 4 for k, v in SIZES.items()}
    SAMPLES = {k: 16 for k in SAMPLES}
OUT = '/tmp/blend/out'
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath='/tmp/blend/exterior.blend')
scene = bpy.context.scene
setup_light(scene)
for o in list(bpy.data.collections['Cutters'].objects):
    bpy.data.objects.remove(o, do_unlink=True)


def select_only(objs, active):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active


def join(group):
    objs = [o for o in bpy.data.collections[group].objects if o.type == 'MESH']
    if group == 'Door':
        return objs[0]
    select_only(objs, objs[0])
    bpy.ops.object.join()
    o = bpy.context.object
    o.name = group
    return o


joined = {g: join(g) for g in SIZES}

# UV を展開（面積に比例した詰め込み）
for g, o in joined.items():
    select_only([o], o)
    if not o.data.uv_layers:
        o.data.uv_layers.new(name='UVMap')
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    if g == 'Ground':
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.004, scale_to_bounds=False)
    else:
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.003)
    bpy.ops.uv.pack_islands(margin=0.004, rotate=True)
    bpy.ops.object.mode_set(mode='OBJECT')

scene.render.bake.margin = 6
scene.render.bake.use_pass_direct = True
scene.render.bake.use_pass_indirect = True
scene.render.bake.use_pass_diffuse = True
scene.render.bake.use_pass_glossy = True
scene.render.bake.use_pass_transmission = False
scene.render.bake.use_pass_emit = True
scene.cycles.max_bounces = 4
scene.cycles.diffuse_bounces = 3

images = {}
for g, o in joined.items():
    t0 = time.time()
    img = bpy.data.images.new(f'bake_{g}', SIZES[g], SIZES[g], alpha=False, float_buffer=False)
    img.colorspace_settings.name = 'sRGB'
    images[g] = img
    for slot in o.material_slots:
        nt = slot.material.node_tree
        node = nt.nodes.get('bake_target') or nt.nodes.new('ShaderNodeTexImage')
        node.name = 'bake_target'
        node.image = img
        nt.nodes.active = node
    scene.cycles.samples = SAMPLES[g]
    select_only([o], o)
    bpy.ops.object.bake(type='COMBINED', use_clear=True, margin=6)
    img.filepath_raw = f'{OUT}/{g}.png'
    img.file_format = 'PNG'
    img.save()
    print('BAKED', g, round(time.time() - t0, 1), 's', flush=True)

# 焼き込んだ画像だけを貼ったマテリアルに置き換えて書き出す
for g, o in joined.items():
    m = bpy.data.materials.new(f'baked_{g}')
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes['Principled BSDF']
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = images[g]
    nt.links.new(tex.outputs['Color'], p.inputs['Base Color'])
    o.data.materials.clear()
    o.data.materials.append(m)

bpy.ops.wm.save_as_mainfile(filepath='/tmp/blend/exterior-baked.blend')
print('DONE')
