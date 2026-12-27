"""室内を焼くとき・確かめるときの光（bake_interior.py と確認用のレンダリングで共通）。

窓からの日差しを主役にする: 差し込む向きを窓に正対ぎみにして、桟の格子の影が床・腰板・石膏像にはっきり落ちるようにする。
天井からの補いの明かりは弱く、少し冷たくして、影はやや青く、灯りのまわりだけ暖かくする。
外観の見た目（photo.blend の日差し）はそのままで、変えるのは室内の焼き込みだけ。
"""

import math
import os

import bpy
from mathutils import Vector

# 庭の植木・木・生け垣は窓の日差しを細切れにするので、室内を焼くときは外す（建物と地面は残す）
HIDE = ('Plants', 'Rest', 'Gobo', 'Yard')


def prepare(scene):
    for o in list(scene.objects):
        if o.instance_type == 'COLLECTION' or any(m.type == 'NODES' for m in getattr(o, 'modifiers', [])):
            o.hide_render = True
    for n in HIDE:
        c = bpy.data.collections.get(n)
        if c:
            for o in c.all_objects:
                o.hide_render = True
    # 進む向き: 部屋の中（+x）へ、少し奥（+y）へ。高さは el 度
    az = math.radians(float(os.environ.get('IN_SUN_AZ', '42')))
    el = math.radians(float(os.environ.get('IN_SUN_EL', '37')))
    to_sun = Vector((-math.cos(az) * math.cos(el), -math.sin(az) * math.cos(el), math.sin(el)))
    sun = bpy.data.objects['sun']
    sun.rotation_euler = to_sun.to_track_quat('Z', 'Y').to_euler()
    sun.data.energy = float(os.environ.get('IN_SUN', '17'))
    sun.data.color = (1.0, 0.80, 0.56)
    sun.data.angle = math.radians(0.9)
    fill = bpy.data.objects['ceiling_fill']
    fill.data.energy = float(os.environ.get('FILL', '58'))
    fill.data.color = (0.98, 0.96, 0.92)
    bulb = bpy.data.objects['desk_bulb']
    bulb.data.energy = float(os.environ.get('BULB', '34'))
    bulb.data.color = (1.0, 0.68, 0.38)
    # 傘の口から下へ広がる光にする（点光源のままだと傘の影が壁に大きな染みのように出る）
    bulb.data.type = 'SPOT'
    bulb = bpy.data.objects['desk_bulb']
    bulb.data.shadow_soft_size = 0.03
    bulb.data.spot_size = math.radians(158)
    bulb.data.spot_blend = 1.0
    bulb.rotation_euler = Vector((0.30, 0.10, -1.0)).to_track_quat('-Z', 'Y').to_euler()
    # 笠からもれて壁に広がる暖かい光の輪（影を落とさない、大きくやわらかい灯り）
    g = bpy.data.lights.new('lamp_halo', 'POINT')
    g.energy = float(os.environ.get('HALO', '4.5'))
    g.color = (1.0, 0.66, 0.36)
    g.shadow_soft_size = 0.12
    g.use_shadow = False
    go = bpy.data.objects.new('lamp_halo', g)
    bpy.data.collections['Interior'].objects.link(go)
    go.location = (-0.34, 1.46, 1.16)
    go.visible_camera = False
    go.visible_glossy = False
    # 開いた扉からの外光が床と壁に回り込んで、扉の側の壁（郵便受け）を照らすぶん
    d = bpy.data.lights.new('door_bounce', 'AREA')
    d.shape = 'RECTANGLE'
    d.size, d.size_y = 1.8, 1.4
    d.energy = float(os.environ.get('BOUNCE', '30'))
    d.color = (1.0, 0.93, 0.82)
    o = bpy.data.objects.new('door_bounce', d)
    bpy.data.collections['Interior'].objects.link(o)
    o.location = (-0.5, -0.7, 1.9)
    o.rotation_euler = (Vector((1.4, -2.6, 1.0)) - Vector(o.location)).to_track_quat('-Z', 'Y').to_euler()
    o.visible_camera = False
    o.visible_glossy = False
