# photo.blend を描く。
#   MODE=still   … 外観と扉前の 2 枚（見た目の確認）
#   MODE=seq     … 外観 → 扉の前（扉が開く）までの連番。FRAMES 枚、OUT に書き出す
# W, H, SAMPLES, FRAMES, START, END で大きさ・質・範囲を変えられる
import bpy, math, os, sys

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）
from mathutils import Vector

sys.path.insert(0, WORK)
from light import three_to_blender

MODE = os.environ.get('MODE', 'still')
W = int(os.environ.get('W', 1280))
H = int(os.environ.get('H', 800))
SAMPLES = int(os.environ.get('SAMPLES', 128))
OUT = os.environ.get('OUT', f'{WORK}/out')
FOV = float(os.environ.get('FOV', 38))

bpy.ops.wm.open_mainfile(filepath=os.environ.get('SRC', f'{WORK}/photo.blend'))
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
s.cycles.samples = SAMPLES
s.cycles.use_adaptive_sampling = True
s.cycles.adaptive_threshold = 0.02
s.render.resolution_x = W
s.render.resolution_y = H
s.render.resolution_percentage = 100
s.render.image_settings.file_format = 'PNG'
s.render.use_persistent_data = True  # 連番で BVH・画像を作り直さない

cam = bpy.data.cameras.new('cam')
cam.sensor_fit = 'VERTICAL'
cam.angle_y = math.radians(FOV)
cam.clip_start = 0.02
co = bpy.data.objects.new('cam', cam)
s.collection.objects.link(co)
s.camera = co

door = bpy.data.objects['Door']
door_rest = door.rotation_euler.z

# サイト（src/scripts/atelier/index.ts、横長）のカメラの道順と同じ点
DZ = 2.6
KEYS = [
    ((0.05, 2.05, DZ + 7.6), (0.05, 1.95, DZ)),  # outside
    ((0.05, 1.6, DZ + 3.0), (0.05, 1.3, DZ)),  # approach
    ((0.05, 1.5, DZ + 0.35), (0.05, 1.2, DZ - 3)),  # threshold
]


def lerp(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def smooth(t):
    return t * t * (3 - 2 * t)


def pose(u):
    """u: 0（外観）→ 1（approach）→ 2（threshold）"""
    i = min(1, int(u))
    t = u - i
    pos = lerp(KEYS[i][0], KEYS[i + 1][0], t)
    look = lerp(KEYS[i][1], KEYS[i + 1][1], t)
    p = Vector(three_to_blender(pos))
    l = Vector(three_to_blender(look))
    co.location = p
    co.rotation_euler = (l - p).to_track_quat('-Z', 'Y').to_euler()
    # サイトと同じ: approach の 0.45 手前から開きはじめ、0.95 かけて開ききる
    open_ = smooth(max(0, min(1, (u - 1 + 0.45) / 0.95)))
    door.rotation_euler.z = door_rest + open_ * 1.75


# 室内の止まる場所（index.ts の keysFor、横長。works は作品 1 件・16:10 のとき）
STOPS = {
    'inside': ((0.4, 1.58, DZ - 0.7), (0, 1.05, -1.35)),
    'room': ((1.25, 1.7, 1.35), (-0.15, 0.95, -1.35)),
    'works': ((-0.3607, 1.5415, -0.4393), (-0.2407, 1.5215, -2)),
    'about': ((0.45, 1.38, 1.15), (1.5, 1.22, -0.62)),
    'contact': ((-1.2, 1.45, 1.25), (-2.45, 0.95, 0.4)),
}


def aim(pos, look):
    p = Vector(three_to_blender(pos))
    l = Vector(three_to_blender(look))
    co.location = p
    co.rotation_euler = (l - p).to_track_quat('-Z', 'Y').to_euler()


# サイトと同じ道順（CatmullRomCurve3・centripetal）。kp は道順の点の番号（0 外観 → 3 室内）
PATH = [
    ((0.05, 2.05, DZ + 7.6), (0.05, 1.95, DZ)),  # outside
    ((0.05, 1.6, DZ + 3.0), (0.05, 1.3, DZ)),  # approach
    ((0.05, 1.5, DZ + 0.35), (0.05, 1.2, DZ - 3)),  # threshold
    ((0.4, 1.58, DZ - 0.7), (0, 1.05, -1.35)),  # inside
    ((1.25, 1.7, 1.35), (-0.15, 0.95, -1.35)),  # room
    ((-0.3607, 1.5415, -0.4393), (-0.2407, 1.5215, -2)),  # works（作品 1 件・16:10）
    ((0.45, 1.38, 1.15), (1.5, 1.22, -0.62)),  # about
    ((-1.2, 1.45, 1.25), (-2.45, 0.95, 0.4)),  # contact
]
# 縦長の画面（index.ts の keysFor の portrait）。FOV=52 で描く
if os.environ.get('ORIENT') == 'portrait':
    PATH = [
        ((0.05, 2.0, DZ + 10), (0.05, 1.75, DZ)),  # outside
        ((0.05, 1.6, DZ + 3.4), (0.05, 1.35, DZ)),  # approach
        ((0.05, 1.5, DZ + 0.35), (0.05, 1.2, DZ - 3)),  # threshold
        ((0.35, 1.6, DZ - 0.4), (0, 1.05, -1.35)),  # inside
        ((1.0, 1.75, 1.9), (-0.1, 0.95, -1.35)),  # room
        ((-0.3607, 1.5415, -0.4393), (-0.2407, 1.5215, -2)),  # works（道順の計算で使わない区間のため仮の点）
        ((0.3, 1.5, 1.75), (1.72, 0.98, -0.5)),  # about
        ((-0.95, 1.55, 1.15), (-2.4, 0.85, 0.5)),  # contact
    ]


def catmull(pts, t):
    """three.js の CatmullRomCurve3.getPoint（centripetal・閉じない）と同じ計算"""
    l = len(pts)
    p = (l - 1) * t
    i = math.floor(p)
    w = p - i
    if w == 0 and i == l - 1:
        i, w = l - 2, 1.0
    V = lambda a: Vector(a)
    p0 = V(pts[i - 1]) if i > 0 else V(pts[0]) * 2 - V(pts[1])
    p1, p2 = V(pts[i]), V(pts[i + 1])
    p3 = V(pts[i + 2]) if i + 2 < l else V(pts[l - 1]) * 2 - V(pts[l - 2])
    d0 = ((p1 - p0).length_squared) ** 0.25
    d1 = ((p2 - p1).length_squared) ** 0.25
    d2 = ((p3 - p2).length_squared) ** 0.25
    if d1 < 1e-4:
        d1 = 1.0
    if d0 < 1e-4:
        d0 = d1
    if d2 < 1e-4:
        d2 = d1
    out = []
    for k in range(3):
        x0, x1, x2, x3 = p0[k], p1[k], p2[k], p3[k]
        t1 = ((x1 - x0) / d0 - (x2 - x0) / (d0 + d1) + (x2 - x1) / d1) * d1
        t2 = ((x2 - x1) / d1 - (x3 - x1) / (d1 + d2) + (x3 - x2) / d2) * d1
        c2 = -3 * x1 + 3 * x2 - 2 * t1 - t2
        c3 = 2 * x1 - 2 * x2 + t1 + t2
        out.append(x1 + t1 * w + c2 * w * w + c3 * w ** 3)
    return tuple(out)


def smooth5(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def pose_kp(kp):
    u = kp / (len(PATH) - 1)
    aim(catmull([k[0] for k in PATH], u), catmull([k[1] for k in PATH], u))
    door.rotation_euler.z = door_rest + smooth5(max(0, min(1, (kp - 1 + 0.45) / 0.95))) * 1.75


os.makedirs(OUT, exist_ok=True)
if MODE == 'path':
    # 外観 → 扉をくぐって室内まで。kp を等間隔に FRAMES 枚。露出は室内に入るにつれて上げる（目が慣れる）
    n = int(os.environ.get('FRAMES', 72))
    a = float(os.environ.get('START', 0.0))
    b = float(os.environ.get('END', 2.4))
    ex_in = float(os.environ.get('EXPOSURE', '0.4'))
    only = os.environ.get('ONLY')
    for f in range(n):
        if only and str(f) not in only.split(','):
            continue
        path = f'{OUT}/f{f:03d}.png'
        if os.path.exists(path):
            continue
        kp = a + (b - a) * f / (n - 1)
        pose_kp(kp)
        s.view_settings.exposure = ex_in * smooth5(max(0, min(1, (kp - 1.6) / 0.8)))
        s.render.filepath = path
        bpy.ops.render.render(write_still=True)
        print('FRAME', f, round(kp, 3), flush=True)
elif MODE == 'window':
    # 左の窓から見える外（サイトでは窓の外に立てた板にこの画像を貼る）。水平の画角 HFOV 度で、真横（-x）を見る
    hfov = float(os.environ.get('HFOV', 110))
    cam.sensor_fit = 'HORIZONTAL'
    cam.angle_x = math.radians(hfov)
    aim((-2.75, 1.65, -0.6), (-12, 1.65, -0.6))
    s.view_settings.exposure = float(os.environ.get('EXPOSURE', '0.4'))
    s.render.filepath = f'{OUT}/window.png'
    bpy.ops.render.render(write_still=True)
    print('WINDOW', hfov, flush=True)
elif MODE == 'stops':
    door.rotation_euler.z = door_rest + 1.75
    s.view_settings.exposure = float(os.environ.get('EXPOSURE', '0.4'))  # 室内は外より暗いので、目が慣れたぶん明るく
    for name in os.environ.get('ONLY', ','.join(STOPS)).split(','):
        aim(*STOPS[name])
        s.render.filepath = f'{OUT}/{name}.png'
        bpy.ops.render.render(write_still=True)
        print('STOP', name, flush=True)
elif MODE == 'still':
    for name, u in (('outside', 0.0), ('approach', 1.0)):
        pose(u)
        s.render.filepath = f'{OUT}/{name}.png'
        bpy.ops.render.render(write_still=True)
else:
    n = int(os.environ.get('FRAMES', 60))
    a = float(os.environ.get('START', 0.0))
    b = float(os.environ.get('END', 1.6))
    only = os.environ.get('ONLY')
    for f in range(n):
        if only and str(f) not in only.split(','):
            continue
        path = f'{OUT}/f{f:03d}.png'
        if os.path.exists(path):
            continue
        pose(a + (b - a) * f / (n - 1))
        s.render.filepath = path
        bpy.ops.render.render(write_still=True)
        print('FRAME', f, flush=True)
print('RENDER OK')
