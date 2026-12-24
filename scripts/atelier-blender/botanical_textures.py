# 外観のイングリッシュガーデン植物用の高精細テクスチャ（葉・花弁）を生成する。
#   python3 botanical_textures.py [出力先]  （PIL と numpy が必要。既定: /tmp/blend/botanical）
# 紫陽花の鋸歯葉・装飾花（小花）、斑入りギボウシの広い葉、イングリッシュ・ラベンダー、
# つるアイビー、コテージローズ、デルフィニウム／ジギタリスの花弁をアルファ付き PNG で書き出す。
import math, os

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUT = sys.argv[1] if len(sys.argv) > 1 else f'{WORK}/botanical'
os.makedirs(OUT, exist_ok=True)


def save_rgba(path, arr):
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    Image.fromarray(arr, mode='RGBA').save(path)


def make_hydrangea_leaf(size=512):
    """紫陽花の広い楕円形・鋸歯縁（ギザギザ）・深い葉脈の葉"""
    ys, xs = np.mgrid[0:size, 0:size]
    # u: -1..1 (幅), v: 0..1 (付け根=下=0, 先端=上=1 → 画像は上が v=1)
    u = (xs + 0.5) / size * 2.0 - 1.0
    v = 1.0 - (ys + 0.5) / size
    rng = np.random.default_rng(11)

    # 葉の輪郭（卵型＋先端がやや尖る＋鋸歯）
    # 付け根 v=0.05..先端 v=0.96
    t = np.clip((v - 0.05) / 0.91, 0.0, 1.0)
    base_w = 0.86 * (np.sin(math.pi * (t ** 0.72)) ** 0.85) * (1.0 - 0.14 * (t ** 2))
    # 細かい鋸歯（葉縁のギザギザ）
    teeth_phase = t * 24.0 * math.pi
    teeth = 0.052 * (0.5 + 0.5 * np.sin(teeth_phase - 0.8 * np.cos(teeth_phase))) * np.sin(math.pi * t)
    half_w = base_w + teeth
    au = np.abs(u)
    dist = half_w - au
    alpha = np.clip(dist * size * 0.35, 0.0, 1.0)
    alpha *= (v >= 0.045) & (v <= 0.97)
    # 葉柄（付け根の細い茎）
    stem = (v >= 0.0) & (v < 0.09) & (au < 0.042 * (1.0 + 0.4 * (0.09 - v)))
    alpha = np.maximum(alpha, stem.astype(np.float32))

    # 主脈と側脈（V 字に湾曲して葉縁へ抜ける）
    mid_vein = np.exp(-((au / (0.022 * (1.0 - 0.65 * t) + 0.004)) ** 2))
    side_coord = t * 10.5 - (au ** 0.88) * 3.1
    side_vein = np.exp(-(((side_coord - np.round(side_coord)) / 0.085) ** 2)) * np.clip(au * 6.0, 0, 1) * np.clip(1.0 - t * 0.4, 0.3, 1.0)
    # 葉脈間のふくらみ（細かい立体感）
    rib = 0.5 + 0.5 * np.sin(side_coord * math.tau)
    vein = np.clip(np.maximum(mid_vein, side_vein * 0.72), 0, 1)

    # 自然な深緑〜黄緑のむら
    lo = rng.normal(0, 1, (32, 32)).astype(np.float32)
    mottle = np.array(Image.fromarray(lo).resize((size, size), Image.BICUBIC))
    mottle = np.clip(0.5 + 0.22 * mottle, 0, 1)

    # ベースカラー（深い艶のある緑、縁に向かって少し明るく、葉脈は明るい黄緑）
    r = 44 + 22 * mottle + 16 * (au / (half_w + 1e-4)) * 0.5 + 10 * rib * 0.4
    g = 86 + 28 * mottle + 18 * (t * 0.5) + 14 * rib * 0.4
    b = 34 + 14 * mottle + 6 * rib * 0.3
    # 葉脈色
    vr, vg, vb = 102, 138, 66
    r = r * (1 - vein * 0.65) + vr * (vein * 0.65)
    g = g * (1 - vein * 0.65) + vg * (vein * 0.65)
    b = b * (1 - vein * 0.65) + vb * (vein * 0.65)
    # 葉柄
    r = np.where(stem, 95, r)
    g = np.where(stem, 125, g)
    b = np.where(stem, 62, b)

    rgba = np.stack([r, g, b, alpha * 255.0], axis=-1)
    save_rgba(f'{OUT}/hydrangea_leaf.png', rgba)


def make_hosta_leaf(size=512):
    """斑入りギボウシ（Hosta）: 幅広の心形、縦に沿う深い葉脈とクリーム色の覆輪（ふくりん）"""
    ys, xs = np.mgrid[0:size, 0:size]
    u = (xs + 0.5) / size * 2.0 - 1.0
    v = 1.0 - (ys + 0.5) / size
    t = np.clip((v - 0.04) / 0.93, 0.0, 1.0)
    # 幅広のハート〜卵形（付け根が丸く張り出し、先端がすっと尖る）
    half_w = 0.92 * (np.sin(math.pi * (t ** 0.62)) ** 0.72) * (1.0 - 0.08 * t)
    au = np.abs(u)
    alpha = np.clip((half_w - au) * size * 0.35, 0.0, 1.0) * ((v >= 0.035) & (v <= 0.975))

    # ギボウシ特有の平行弧状脈（付け根から先端へ弧を描いて走る 7 対の深い筋）
    rel_u = au / np.maximum(half_w, 0.02)
    arc = rel_u * 6.5
    vein = np.exp(-(((arc - np.round(arc)) / 0.11) ** 2)) * (1.0 - 0.35 * t)
    mid = np.exp(-((au / 0.024) ** 2))
    pleat = 0.5 + 0.5 * np.cos(arc * math.tau)

    # クリーム色の覆輪（縁の 16% が柔らかな波打ちでクリーム黄白になる）
    wob = 0.045 * np.sin(t * 17.0) + 0.025 * np.cos(t * 31.0)
    edge_mask = np.clip((rel_u - (0.76 + wob)) / 0.10, 0.0, 1.0)

    # 中央: 落ち着いた青みのあるセージグリーン、縁: クリームアイボリー
    cr, cg, cb = 66 + 14 * pleat, 114 + 20 * pleat, 60 + 10 * pleat
    er, eg, eb = 212 + 12 * pleat, 218 + 10 * pleat, 166 + 10 * pleat
    r = cr * (1 - edge_mask) + er * edge_mask
    g = cg * (1 - edge_mask) + eg * edge_mask
    b = cb * (1 - edge_mask) + eb * edge_mask

    v_fac = np.clip(np.maximum(mid, vein * 0.55), 0, 1) * 0.45
    r = r * (1 - v_fac) + 145 * v_fac
    g = g * (1 - v_fac) + 178 * v_fac
    b = b * (1 - v_fac) + 108 * v_fac

    save_rgba(f'{OUT}/hosta_leaf.png', np.stack([r, g, b, alpha * 255.0], axis=-1))


def make_ivy_leaf(size=512):
    """イングリッシュ・アイビー（Hedera helix）の広幅で角のある 5 裂葉（濃い艶緑に繊細な銀緑の脈）"""
    ys, xs = np.mgrid[0:size, 0:size]
    u = (xs + 0.5) / size * 2.0 - 1.0
    v = 1.0 - (ys + 0.5) / size
    rng = np.random.default_rng(29)
    # 中心を (0, 0.34) にして広幅の五角〜三裂アイビー輪郭を滑らかな多角形 SDF 的に作る
    dx = u
    dy = v - 0.34
    rad = np.hypot(dx, dy)
    ang = np.arctan2(dy, dx)
    # 典型的なセイヨウキヅタの幅広で先が尖った裂片（間が深くえぐれすぎない）
    lobes = [
        (math.pi / 2, 0.44, 0.56),        # 中央の広い主裂片
        (math.pi / 2 - 0.92, 0.34, 0.52), # 右側裂片
        (math.pi / 2 + 0.92, 0.34, 0.52), # 左側裂片
        (math.pi / 2 - 1.85, 0.19, 0.48), # 右下耳片
        (math.pi / 2 + 1.85, 0.19, 0.48), # 左下耳片
    ]
    r_max = np.full_like(rad, 0.28)
    for a0, amp, wid in lobes:
        da = np.abs(np.arctan2(np.sin(ang - a0), np.cos(ang - a0)))
        # 先端がやや尖る三角寄りの山
        lobe = np.maximum(0.0, 1.0 - (da / wid)) ** 1.35
        r_max = np.maximum(r_max, 0.25 + amp * lobe)
    # 付け根の心形のくぼみ
    notch = np.exp(-((np.arctan2(np.sin(ang + math.pi / 2), np.cos(ang + math.pi / 2)) / 0.42) ** 2))
    r_max = r_max - 0.14 * notch
    alpha = np.clip((r_max - rad) * size * 0.32, 0.0, 1.0)
    stem = (v >= 0.0) & (v < 0.24) & (np.abs(u) < 0.024)
    alpha = np.maximum(alpha, stem.astype(np.float32))

    # 繊細な放射状主脈＋微細な網状ムラ
    vein = np.zeros_like(rad)
    for a0, amp, _ in lobes:
        da = np.abs(np.arctan2(np.sin(ang - a0), np.cos(ang - a0)))
        line = np.exp(-((da * (rad + 0.05) / 0.010) ** 2)) * np.clip((amp + 0.18 - rad) * 8.0, 0, 1)
        vein = np.maximum(vein, line)
    lo = rng.normal(0, 1, (28, 28)).astype(np.float32)
    mottle = np.array(Image.fromarray(lo).resize((size, size), Image.BICUBIC))

    r = 30 + 12 * np.clip(rad * 1.2, 0, 1) + 7 * mottle
    g = 62 + 18 * np.clip(rad * 1.2, 0, 1) + 10 * mottle
    b = 30 + 10 * np.clip(rad * 1.2, 0, 1) + 5 * mottle
    r = r * (1 - vein * 0.55) + 126 * (vein * 0.55)
    g = g * (1 - vein * 0.55) + 154 * (vein * 0.55)
    b = b * (1 - vein * 0.55) + 100 * (vein * 0.55)
    save_rgba(f'{OUT}/ivy_leaf.png', np.stack([r, g, b, alpha * 255.0], axis=-1))


def make_hydrangea_floret(size=256):
    """紫陽花の 4 枚装飾花（丸い 4 弁＋中央の小さな芯、淡いクリーム白〜ほんのりペールセージ／ブルー）"""
    ys, xs = np.mgrid[0:size, 0:size]
    u = (xs + 0.5) / size * 2.0 - 1.0
    v = (ys + 0.5) / size * 2.0 - 1.0
    alpha = np.zeros((size, size), np.float32)
    petal_shade = np.zeros((size, size), np.float32)
    # 4 枚の花弁（わずかに非対称で自然）
    centers = [(0.44, 0.0, 0.48, 0.43), (-0.44, 0.02, 0.47, 0.44), (0.02, 0.44, 0.44, 0.48), (-0.01, -0.43, 0.43, 0.47)]
    for cx, cy, rx, ry in centers:
        d = np.hypot((u - cx) / rx, (v - cy) / ry)
        p_a = np.clip((1.0 - d) * size * 0.12, 0.0, 1.0)
        # 花弁の縁ほど少し明るく、中央（付け根）に繊細な陰り
        sh = np.clip(1.0 - 0.25 * (1.0 - d), 0.72, 1.0)
        petal_shade = np.where(p_a > alpha, sh, petal_shade)
        alpha = np.maximum(alpha, p_a)

    rad = np.hypot(u, v)
    # 中心の小さな淡緑の蕾芯
    eye = np.exp(-((rad / 0.13) ** 2))
    # 花弁の繊細な筋
    ang = np.arctan2(v, u)
    vein = 0.5 + 0.5 * np.sin(ang * 24.0) * np.exp(-((rad - 0.5) / 0.35) ** 2)

    # アンティークホワイト〜淡いペールセージの優しいグラデーション
    r = (234 + 14 * petal_shade - 8 * vein) * (1 - eye * 0.35) + 178 * (eye * 0.35)
    g = (236 + 12 * petal_shade - 6 * vein) * (1 - eye * 0.25) + 196 * (eye * 0.25)
    b = (224 + 14 * petal_shade - 6 * vein) * (1 - eye * 0.42) + 150 * (eye * 0.42)

    save_rgba(f'{OUT}/hydrangea_floret.png', np.stack([r, g, b, alpha * 255.0], axis=-1))


def make_lavender_spike(size=512):
    """イングリッシュ・ラベンダーの花穂（細長い茎に段状に集まる淡紫の小花）"""
    img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    rng = np.random.default_rng(7)
    cx = size // 2
    # 銀緑色の細い茎
    draw.line([(cx, size - 1), (cx, int(size * 0.14))], fill=(116, 134, 102, 255), width=max(4, size // 55))
    # 茎の下方に細い対生の葉を 2 対
    for ly, span in [(int(size * 0.86), 88), (int(size * 0.74), 70)]:
        for sgn in (-1, 1):
            pts = [(cx, ly), (cx + sgn * int(span * 0.45), ly - 26), (cx + sgn * span, ly - 58), (cx + sgn * int(span * 0.35), ly - 10)]
            draw.polygon(pts, fill=(108, 128, 100, 255))
    # 5〜7 段の輪生花序（上へ行くほど細く密に）
    whorls = [0.60, 0.50, 0.41, 0.33, 0.26, 0.20, 0.15, 0.11]
    palette = [(118, 96, 168), (134, 112, 184), (102, 82, 152), (148, 128, 196), (92, 74, 138)]
    for wi, vy in enumerate(whorls):
        y0 = int(size * vy)
        spread = int(size * (0.11 - wi * 0.008))
        for _ in range(14 - wi):
            ox = int(rng.normal(0, spread * 0.48))
            oy = int(rng.normal(0, size * 0.022))
            rx = int(rng.uniform(size * 0.024, size * 0.042))
            ry = int(rng.uniform(size * 0.032, size * 0.052))
            col = palette[int(rng.integers(0, len(palette)))]
            # 萼（少し濃い灰紫）＋花弁
            draw.ellipse([cx + ox - rx, y0 + oy - ry, cx + ox + rx, y0 + oy + ry], fill=col + (255,))
    img = img.filter(ImageFilter.GaussianBlur(radius=0.6))
    img.save(f'{OUT}/lavender_spike.png')


def make_rose_bloom(size=256):
    """コテージローズ（柔らかいクリーム〜淡いアプリコットブラッシュの八重咲き花）"""
    img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx = cy = size // 2
    rng = np.random.default_rng(19)
    # 外側から内側へ重なる花弁の層
    layers = [
        (7, 0.34, 0.28, (242, 224, 214)),
        (6, 0.25, 0.24, (238, 210, 200)),
        (5, 0.17, 0.19, (232, 194, 184)),
        (5, 0.10, 0.14, (222, 174, 164)),
        (4, 0.04, 0.09, (212, 158, 146)),
    ]
    for cnt, rad_f, pr_f, base_c in layers:
        a0 = rng.uniform(0, math.tau)
        for k in range(cnt):
            a = a0 + k * math.tau / cnt + rng.uniform(-0.18, 0.18)
            px = cx + math.cos(a) * rad_f * size
            py = cy + math.sin(a) * rad_f * size
            pr = pr_f * size * rng.uniform(0.92, 1.08)
            c = tuple(int(np.clip(v + rng.integers(-8, 9), 0, 255)) for v in base_c)
            draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=c + (255,), outline=(196, 150, 142, 180), width=1)
    img.save(f'{OUT}/rose_bloom.png')


def make_delphinium_flower(size=256):
    """デルフィニウム／カンパニュラ系の優しいダスティブルーの小花"""
    ys, xs = np.mgrid[0:size, 0:size]
    u = (xs + 0.5) / size * 2.0 - 1.0
    v = (ys + 0.5) / size * 2.0 - 1.0
    rad = np.hypot(u, v)
    ang = np.arctan2(v, u)
    # 5 枚の花弁
    petals = 0.52 + 0.40 * (0.5 + 0.5 * np.cos(ang * 5.0))
    alpha = np.clip((petals - rad) * size * 0.18, 0.0, 1.0)
    eye = np.exp(-((rad / 0.22) ** 2))
    # 柔らかいダスティブルー〜中心はクリーム白
    r = 126 * (1 - eye) + 236 * eye
    g = 152 * (1 - eye) + 232 * eye
    b = 204 * (1 - eye) + 216 * eye
    save_rgba(f'{OUT}/delphinium_flower.png', np.stack([r, g, b, alpha * 255.0], axis=-1))


if __name__ == '__main__':
    make_hydrangea_leaf()
    make_hosta_leaf()
    make_ivy_leaf()
    make_hydrangea_floret()
    make_lavender_spike()
    make_rose_bloom()
    make_delphinium_flower()
    print('BOTANICAL TEXTURES OK:', OUT)
