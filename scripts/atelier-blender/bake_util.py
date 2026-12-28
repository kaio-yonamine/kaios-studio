# 焼き込みの共通部品（bake_interior.py・exterior_web.py から使う）
import os

import bpy
import numpy as np


def denoise(path):
    """焼いた EXR に OIDN（Open Image Denoise）を掛けて上書きする。板目や織り目は残り、粒だけが消える"""
    tmp = bpy.data.scenes.new('denoise')
    im = bpy.data.images.load(path, check_existing=False)
    tmp.render.resolution_x, tmp.render.resolution_y = im.size
    tmp.render.resolution_percentage = 100
    tmp.render.image_settings.file_format = 'OPEN_EXR'
    tmp.render.image_settings.color_mode = 'RGB'
    tmp.render.image_settings.color_depth = '16'
    tmp.render.use_compositing = True
    nt = bpy.data.node_groups.new('denoise', 'CompositorNodeTree')
    nt.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    a = nt.nodes.new('CompositorNodeImage')
    a.image = im
    d = nt.nodes.new('CompositorNodeDenoise')
    o_ = nt.nodes.new('NodeGroupOutput')
    nt.links.new(a.outputs['Image'], d.inputs['Image'])
    nt.links.new(d.outputs['Image'], o_.inputs[0])
    tmp.compositing_node_group = nt
    tmp.camera = bpy.data.objects.new('dcam', bpy.data.cameras.new('dcam'))
    tmp.collection.objects.link(tmp.camera)
    tmp.render.engine = 'BLENDER_WORKBENCH'
    tmp.render.filepath = path[:-4] + '_dn.exr'
    bpy.ops.render.render(write_still=True, scene=tmp.name)
    os.replace(path[:-4] + '_dn.exr', path)
    cam = tmp.camera
    bpy.data.scenes.remove(tmp)
    bpy.data.objects.remove(cam)
    bpy.data.node_groups.remove(nt)
    bpy.data.images.remove(im)


def read(img):
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    return a.reshape(h, w, 4)


def fill_empty(a, cover):
    """焼いていない画素を、まわりの焼いた色で埋める。a: (N, N, 4)、cover: 焼けた画素が True。
    Blender の余白（margin）は、複数の物を 1 枚に焼くと先に焼いた隣の物を上書きするので使わない"""
    levels = [(a[..., :3] * cover[..., None], cover.astype(np.float32))]
    while levels[-1][1].shape[0] > 1:
        c, w = levels[-1]
        n = c.shape[0] // 2
        c2 = c.reshape(n, 2, n, 2, 3).sum((1, 3))
        w2 = w.reshape(n, 2, n, 2).sum((1, 3))
        k = np.maximum(w2, 1e-6)
        on = w2 > 0
        levels.append((c2 / k[..., None] * on[..., None], on.astype(np.float32)))
    up = levels[-1][0]
    for c, w in reversed(levels[:-1]):
        big = up.repeat(2, 0).repeat(2, 1)
        up = np.where(w[..., None] > 0, c, big)
    out = a.copy()
    out[..., :3] = up
    out[..., 3] = 1.0
    return out


def finish(img, path, clean=True, dark=0.0):
    """焼いた画像の穴を埋めて保存する。.exr は光の画像（clean ならノイズも取る）、.png は法線・粗さなどの値の画像"""
    a = read(img)
    cover = a[..., 3] > 0.5
    if dark:  # ほかの部品に隠れて真っ黒に焼けた所も穴とみなし、まわりの明るい色で埋める（縁の 2 画素も含める）
        # 粒（ノイズ）で 1 画素だけ暗い所は残し、5×5 画素がそろって暗い所だけを対象にする
        def shift(m, n, op):
            for _ in range(n):
                h = m.copy()
                h[1:] = op(h[1:], m[:-1])
                h[:-1] = op(h[:-1], m[1:])
                h[:, 1:] = op(h[:, 1:], m[:, :-1])
                h[:, :-1] = op(h[:, :-1], m[:, 1:])
                m = h
            return m

        black = ~cover | (a[..., :3].max(-1) < dark)
        hid = cover & shift(cover & shift(black, 3, np.logical_and), 6, np.logical_or)
        cover &= ~hid
    print('COVER', os.path.basename(path), f'{cover.mean():.2f}', flush=True)
    a = fill_empty(a, cover)
    exr = path.endswith('.exr')
    n = bpy.data.images.new('finish', img.size[0], img.size[1], alpha=False, float_buffer=exr)
    n.colorspace_settings.name = 'Linear Rec.709' if exr else 'Non-Color'
    n.pixels.foreach_set(a.ravel())
    n.filepath_raw = path
    n.file_format = 'OPEN_EXR' if exr else 'PNG'
    n.save()
    bpy.data.images.remove(n)
    if exr and clean:
        denoise(path)


def load_linear(path):
    img = bpy.data.images.load(path, check_existing=False)
    img.colorspace_settings.name = 'Linear Rec.709'
    return img
