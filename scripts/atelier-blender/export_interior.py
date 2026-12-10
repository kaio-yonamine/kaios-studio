# 焼き込んだ室内を glTF に書き出す（atelier-baked.blend → out/interior.glb）
# 焼いた画像（EXR）は写真と同じ見え方（AgX・露出）で PNG にしてから貼る。
#   OUT=out/interior.glb TEXSCALE=1 Blender -b --python export_interior.py
import bpy, os

out = os.environ.get('OUT', '/tmp/blend/out/interior.glb')
scale = float(os.environ.get('TEXSCALE', '1'))
D = '/tmp/blend/out'
bpy.ops.wm.open_mainfile(filepath='/tmp/blend/atelier-baked.blend')
scene = bpy.context.scene
scene.view_settings.exposure = float(os.environ.get('EXPOSURE', '0.4'))
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'

IN = bpy.data.collections['Interior']
baked = {}
# ONLY で一部のグループだけ焼き直したときは、ほかのグループの画像を前に焼いた EXR から読む
import glob
for f in glob.glob(f'{D}/in_*.exr'):
    g = os.path.basename(f)[3:-4]
    if f'bake_{g}' not in bpy.data.images:
        bpy.data.images.load(f).name = f'bake_{g}'
for img in list(bpy.data.images):
    if not img.name.startswith('bake_'):
        continue
    g = img.name[5:]
    img.filepath = f'{D}/in_{g}.exr'
    img.reload()
    # 表示用の色（AgX）にして PNG で保存し、それを読み直して貼る
    img.save_render(f'{D}/in_{g}.png', scene=scene)
    png = bpy.data.images.load(f'{D}/in_{g}.png')
    png.name = f'tex_{g}'
    if scale != 1:
        png.scale(max(256, int(png.size[0] * scale)), max(256, int(png.size[1] * scale)))
    baked[g] = (img, png)

# どのグループの画像に焼いたか（bake_interior.py が bake_group に書いておく）
groups = {}
for o in [o for o in IN.all_objects if o.type == 'MESH']:
    g = o.get('bake_group')
    if g and o.data.uv_layers.get('bake'):
        groups.setdefault(g, []).append(o)


def select_only(objs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


keep = []
for g, objs in groups.items():
    m = bpy.data.materials.new(f'baked_{g}')
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes['Principled BSDF']
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = baked[g][1]
    nt.links.new(t.outputs['Color'], p.inputs['Base Color'])
    for o in objs:
        # 焼き込み用の UV だけ残す
        for uv in [u for u in o.data.uv_layers if u.name != 'bake']:
            o.data.uv_layers.remove(uv)
        o.data.materials.clear()
        o.data.materials.append(m)
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    select_only(objs)
    bpy.ops.object.join()
    j = bpy.context.object
    j.name = f'In_{g}'
    j.data.uv_layers[0].name = 'UVMap'
    keep.append(j)

for o in bpy.context.view_layer.objects:
    o.select_set(o in keep)
bpy.ops.export_scene.gltf(
    filepath=out, export_format='GLB', use_selection=True, export_apply=True,
    export_draco_mesh_compression_enable=False,
    export_image_format='WEBP', export_image_quality=85, export_normals=False, export_materials='EXPORT',
    export_yup=True)
print('EXPORTED', out, os.path.getsize(out))
