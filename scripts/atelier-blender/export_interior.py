# 焼き込んだ室内を glTF に書き出す（atelier-baked.blend → out/interior.glb）
# 焼いた画像（EXR）は写真と同じ見え方（AgX・露出）で PNG にしてから貼る。
#   OUT=out/interior.glb TEXSCALE=1 Blender -b --python export_interior.py
import bpy, bmesh, os

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）

out = os.environ.get('OUT', f'{WORK}/out/interior.glb')
scale = float(os.environ.get('TEXSCALE', '1'))
D = f'{WORK}/out'
bpy.ops.wm.open_mainfile(filepath=f'{WORK}/atelier-baked.blend')
scene = bpy.context.scene
scene.view_settings.exposure = float(os.environ.get('EXPOSURE', '0.4'))
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'

IN = bpy.data.collections['Interior']
baked = {}
# ONLY で一部のグループだけ焼き直したときは、ほかのグループの画像を前に焼いた EXR から読む
import glob
for img in [i for i in bpy.data.images if i.name.startswith('bake_')]:
    bpy.data.images.remove(img)
for f in sorted(glob.glob(f'{D}/in_*.exr')):
    g = os.path.basename(f)[3:-4]
    img = bpy.data.images.load(f, check_existing=False)
    img.colorspace_settings.name = 'Linear Rec.709'
    # 表示用の色（AgX）にして PNG で保存し、それを読み直して貼る
    img.save_render(f'{D}/in_{g}.png', scene=scene)
    png = bpy.data.images.load(f'{D}/in_{g}.png')
    png.name = f'tex_{g}'
    if scale != 1:
        png.scale(max(256, int(png.size[0] * scale)), max(256, int(png.size[1] * scale)))
    baked[g] = (img, png)

# 法線・粗さの画像（あるグループだけ）。色ではないので変換せずに貼る
extra = {}
for f in glob.glob(f'{D}/nrm_*.png') + glob.glob(f'{D}/orm_*.png'):
    kind, g = os.path.basename(f)[:-4].split('_', 1)
    im = bpy.data.images.load(f)
    im.colorspace_settings.name = 'Non-Color'
    if scale != 1:
        im.scale(max(256, int(im.size[0] * scale)), max(256, int(im.size[1] * scale)))
    extra[(kind, g)] = im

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
    if ('nrm', g) in extra:
        # 接線空間ではなくワールドの法線。サイト側（three.js）で読み替える
        n = nt.nodes.new('ShaderNodeTexImage')
        n.image = extra[('nrm', g)]
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nt.links.new(n.outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], p.inputs['Normal'])
    if ('orm', g) in extra:
        r = nt.nodes.new('ShaderNodeTexImage')
        r.image = extra[('orm', g)]
        sp = nt.nodes.new('ShaderNodeSeparateColor')
        nt.links.new(r.outputs['Color'], sp.inputs['Color'])
        nt.links.new(sp.outputs['Green'], p.inputs['Roughness'])
        nt.links.new(sp.outputs['Blue'], p.inputs['Metallic'])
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
    if g == 'Walls':
        # 左の窓の縦の切り口は、窓枠の板とまったく同じ面にあってちらつく。隠れる壁の側を外す
        mw = j.matrix_world
        bm = bmesh.new()
        bm.from_mesh(j.data)
        cut = [f for f in bm.faces if all((mw @ v.co).x < -2.58 and min(abs((mw @ v.co).y), abs((mw @ v.co).y - 1.2)) < 5e-4 for v in f.verts)
               and len({round((mw @ v.co).y, 3) for v in f.verts}) == 1]
        print('CUT', len(cut), flush=True)
        bmesh.ops.delete(bm, geom=cut, context='FACES')
        bm.to_mesh(j.data)
        bm.free()
    keep.append(j)

for o in bpy.context.view_layer.objects:
    o.select_set(o in keep)
bpy.ops.export_scene.gltf(
    filepath=out, export_format='GLB', use_selection=True, export_apply=True,
    export_draco_mesh_compression_enable=False,
    export_image_format=os.environ.get('IMGFMT', 'WEBP'), export_image_quality=int(os.environ.get('WEBP_Q', '90')), export_normals=False, export_materials='EXPORT',
    export_yup=True)
print('EXPORTED', out, os.path.getsize(out))
