import bpy, sys
sys.path.insert(0, '/tmp/blend')
from light import *
bpy.ops.wm.open_mainfile(filepath='/tmp/blend/exterior.blend')
s = bpy.context.scene
setup_light(s)
for o in bpy.data.collections['Cutters'].objects: o.hide_render = True
setup_camera(s, three_to_blender((0.05, 2.05, 10.2)), three_to_blender((0.05, 1.95, 2.6)), 38, 640, 400)
s.cycles.samples = 48
s.cycles.use_denoising = True
s.render.filepath = '/tmp/blend/preview.png'
bpy.ops.render.render(write_still=True)
setup_camera(s, three_to_blender((0.05, 1.6, 5.6)), three_to_blender((0.05, 1.3, 2.6)), 38, 640, 400)
s.render.filepath = '/tmp/blend/preview2.png'
bpy.ops.render.render(write_still=True)
