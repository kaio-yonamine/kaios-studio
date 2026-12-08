import bpy, sys, os
src = os.environ.get('SRC', '/tmp/blend/exterior-baked.blend')
out = os.environ.get('OUT', '/tmp/blend/out/exterior.glb')
scale = float(os.environ.get('TEXSCALE', '1'))
bpy.ops.wm.open_mainfile(filepath=src)
for img in bpy.data.images:
    if img.name.startswith('bake_'):
        g = img.name[5:]
        p = f'/tmp/blend/out/{g}.png'
        img.filepath = p
        img.reload()
        if scale != 1:
            img.scale(max(256, int(img.size[0] * scale)), max(256, int(img.size[1] * scale)))
for o in bpy.context.view_layer.objects:
    o.select_set(o.type == 'MESH' and o.name in ('Front', 'Rest', 'Door', 'Ground'))
bpy.ops.export_scene.gltf(
    filepath=out, export_format='GLB', use_selection=True, export_apply=True,
    export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=7,
    export_draco_position_quantization=14, export_draco_normal_quantization=8, export_draco_texcoord_quantization=12,
    export_image_format='WEBP', export_image_quality=82, export_normals=False, export_materials='EXPORT',
    export_yup=True)
print('EXPORTED', out, os.path.getsize(out))
