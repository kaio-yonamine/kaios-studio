# 照明（確認用のレンダリングと、焼き込みで共通）
import bpy, math
from mathutils import Vector


def setup_light(scene):
    for o in list(bpy.data.objects):
        if o.type in ('LIGHT', 'CAMERA'):
            bpy.data.objects.remove(o, do_unlink=True)
    sun = bpy.data.lights.new('sun', 'SUN')
    sun.energy = 3.2
    sun.angle = math.radians(3.5)
    sun.color = (1.0, 0.97, 0.92)
    so = bpy.data.objects.new('sun', sun)
    scene.collection.objects.link(so)
    d = Vector((0.55, 1.0, -1.05)).normalized()  # 光の進む向き（左手前の上から）
    so.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()

    w = bpy.data.worlds.new('sky')
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (0.62, 0.70, 0.80, 1)
    bg.inputs['Strength'].default_value = 0.85
    scene.world = w

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.view_settings.view_transform = 'Standard'
    scene.view_settings.look = 'None'


def setup_camera(scene, pos, look, fov=38, w=1280, h=800):
    cam = bpy.data.cameras.new('cam')
    cam.sensor_fit = 'VERTICAL'
    cam.angle_y = math.radians(fov)
    co = bpy.data.objects.new('cam', cam)
    scene.collection.objects.link(co)
    co.location = pos
    co.rotation_euler = (Vector(look) - Vector(pos)).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = co
    scene.render.resolution_x = w
    scene.render.resolution_y = h
    return co


def three_to_blender(p):
    return (p[0], -p[2], p[1])
