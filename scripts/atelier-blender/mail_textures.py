# 郵便受けに届いた郵便物の絵柄を作る（interior.py が読む）。
#   python3 mail_textures.py [出力先]   （PIL と numpy が要る。既定の出力先は /tmp/blend/mail）
# 封筒の表（手書きの宛名・切手・消印）、裏（ふたの折り目）、絵はがき。紙には細かい繊維のむらを入れる。
# 宛名は読める文字ではなく、手書きの筆記体に見える線（近くで読まれない大きさで写る）。
import math, os, random, sys

WORK = os.environ.get('WORK', '/tmp/blend')  # 作業フォルダ（.blend・焼き込み画像の置き場）

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = sys.argv[1] if len(sys.argv) > 1 else f'{WORK}/mail'
os.makedirs(OUT, exist_ok=True)
SERIF = '/System/Library/Fonts/Supplemental/Georgia.ttf'
SERIF_B = '/System/Library/Fonts/Supplemental/Georgia Bold.ttf'
INK = (36, 46, 78)
POST = (52, 50, 56)


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def paper(w, h, base, seed, fiber=10):
    """紙: 色のむら（大きいゆらぎ）と繊維（細い短い線）"""
    rng = np.random.default_rng(seed)
    a = np.ones((h, w, 3), np.float32) * np.array(base, np.float32)
    low = rng.normal(0, 1, (h // 32 + 2, w // 32 + 2)).astype(np.float32)
    low = np.array(Image.fromarray(low).resize((w, h), Image.BICUBIC))
    a += low[..., None] * 3.0
    a += rng.normal(0, 2.2, (h, w, 1))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im, 'RGBA')
    r = random.Random(seed)
    for _ in range(w * h // 900):
        x, y = r.uniform(0, w), r.uniform(0, h)
        ang = r.uniform(0, math.pi)
        ln = r.uniform(3, 12)
        c = r.choice([-1, 1]) * r.uniform(6, fiber)
        col = tuple(int(max(0, min(255, v + c))) for v in base) + (90,)
        d.line((x, y, x + math.cos(ang) * ln, y + math.sin(ang) * ln), fill=col, width=1)
    return im


def handwriting(d, x0, y0, width, size, seed, color=INK):
    """筆記体に見える 1 行。トロコイド（輪を描きながら進む線）で文字をつなぎ、
    文字ごとに高さを変え（a・e は低く、l・h は上へ、g・y は下へ伸ばす）、語の間をあける。
    3 倍の大きさで描いて縮め、線の縁をなめらかにする"""
    r = random.Random(seed)
    S = 3
    w = int(width + size * 4)
    h = int(size * 4)
    lay = Image.new('L', (w * S, h * S), 0)
    ld = ImageDraw.Draw(lay)
    base = h * 0.62
    x = size * 0.3
    slant = 0.28
    while x < width:
        n = r.randint(3, 7)
        pts = []
        for i in range(n):
            kind = r.random()
            up = size * (0.42 if kind < 0.8 else 1.15)  # 背の低い字か、上へ伸びる字
            down = size * (0.75 if kind > 0.9 else 0.0)  # 下へ伸びる字
            adv = size * r.uniform(0.5, 0.68)
            loop = size * r.uniform(0.12, 0.2)
            for k in range(24):
                t = k / 23
                th = t * 2 * math.pi
                yy = -(up * 0.5) * (1 - math.cos(th)) if t < 0.5 or not down else (down * 0.5) * (1 - math.cos(th))
                xx = x + adv * t - loop * math.sin(th)
                pts.append(((xx - yy * slant) * S, (base + yy) * S))
            x += adv
        wv = max(2, int(size * 0.075 * S))
        ld.line(pts, fill=255, width=wv, joint='curve')
        if r.random() < 0.35:  # i の点や t の横棒
            px = x - size * r.uniform(0.6, 1.6)
            ld.ellipse(((px - 2) * S, (base - size * 1.0 - 2) * S, (px + 2) * S, (base - size * 1.0 + 2) * S), fill=255)
        x += size * r.uniform(0.55, 0.9)
    lay = lay.resize((w, h), Image.LANCZOS)
    im = d._image
    ink = Image.new('RGBA', (w, h), color + (0,))
    ink.putalpha(lay.point(lambda v: int(v * 0.92)))
    im.alpha_composite(ink, (int(x0), int(y0 - base)))


def stamp(w, h, fill, accent, value, seed):
    """切手: 目打ち（縁のぎざぎざ）、白い余白、簡単な絵柄（山と太陽、葉）、額面"""
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w - 1, h - 1), fill=(246, 243, 234, 255))
    hole = 4
    for x in range(0, w + 1, 11):
        d.ellipse((x - hole, -hole, x + hole, hole), fill=(0, 0, 0, 0))
        d.ellipse((x - hole, h - hole, x + hole, h + hole), fill=(0, 0, 0, 0))
    for y in range(0, h + 1, 11):
        d.ellipse((-hole, y - hole, hole, y + hole), fill=(0, 0, 0, 0))
        d.ellipse((w - hole, y - hole, w + hole, y + hole), fill=(0, 0, 0, 0))
    m = 11
    d.rectangle((m, m, w - m, h - m), fill=fill)
    r = random.Random(seed)
    cx = r.uniform(0.3, 0.7) * w
    d.ellipse((cx - 13, m + 12, cx + 13, m + 38), fill=(240, 222, 180))
    d.polygon([(m, h - m - 30), (w * 0.38, h * 0.42), (w * 0.62, h - m - 42), (w * 0.8, h * 0.5), (w - m, h - m - 34), (w - m, h - m), (m, h - m)], fill=accent)
    d.text((m + 6, m + 4), value, font=font(SERIF_B, 20), fill=(250, 246, 236))
    return im


def postmark(d, cx, cy, rad, seed, color=POST):
    """消印: 二重の円に日付と局名、左へ伸びる波線"""
    r = random.Random(seed)
    col = color + (175,)
    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=col, width=3)
    d.ellipse((cx - rad + 9, cy - rad + 9, cx + rad - 9, cy + rad - 9), outline=col, width=2)
    d.text((cx, cy - 12), 'KAMAKURA', font=font(SERIF, 14), fill=col, anchor='mm')
    d.text((cx, cy + 10), '12.10.26', font=font(SERIF_B, 17), fill=col, anchor='mm')
    for k in range(5):
        y = cy - 26 + k * 13
        pts = [(cx - rad - 8 - t * 2.4, y + 4 * math.sin(t * 0.35 + k)) for t in range(70)]
        d.line(pts, fill=col, width=3)


def smudge(im, seed, n=6):
    """指の跡や薄い汚れ"""
    r = random.Random(seed)
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(n):
        x, y = r.uniform(0, im.width), r.uniform(0, im.height)
        s = r.uniform(30, 90)
        d.ellipse((x - s, y - s * 0.6, x + s, y + s * 0.6), fill=(120, 100, 80, r.randint(4, 10)))
    ov = ov.filter(ImageFilter.GaussianBlur(20))
    return Image.alpha_composite(im.convert('RGBA'), ov)


def layer(size):
    """透明な重ね用の層（半透明の線は、アルファのある画像へ直に描くと混ざらずに置き換わるため）"""
    ly = Image.new('RGBA', size, (0, 0, 0, 0))
    return ly, ImageDraw.Draw(ly)


def envelope_front(name, base, seed, stamp_fill, stamp_accent, value, label=False):
    W, H = 1024, 512
    im = paper(W, H, base, seed).convert('RGBA')
    ly, d = layer((W, H))
    if label:
        # 印刷した白いラベル（少し傾けて貼る）
        lab = paper(470, 170, (247, 245, 238), seed + 5).convert('RGBA')
        ld = ImageDraw.Draw(lab)
        for k in range(4):
            ld.text((26, 18 + k * 34), ['Kaio\'s studio', 'The Atelier', 'by the old oak', 'KAMAKURA'][k], font=font(SERIF, 24), fill=(48, 48, 52))
        lab = lab.rotate(-1.2, expand=True, resample=Image.BICUBIC)
        sh = Image.new('RGBA', lab.size, (0, 0, 0, 0))
        sh.putalpha(lab.getchannel('A').point(lambda v: v // 7))
        im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(3)), (298, 254))
        im.alpha_composite(lab, (294, 248))
    else:
        for k in range(4):
            handwriting(d, 320 + k * 6, 300 + k * 48, 380 - k * 40, 34, seed * 10 + k)
        for k in range(2):  # 差出人（左上、小さく）
            handwriting(d, 48, 70 + k * 26, 190, 16, seed * 20 + k)
    im = Image.alpha_composite(im, ly)
    st = stamp(118, 140, stamp_fill, stamp_accent, value, seed)
    st = st.rotate(random.Random(seed).uniform(-4, 4), expand=True, resample=Image.BICUBIC)
    im.alpha_composite(st, (W - 160, 34))
    ly, d = layer((W, H))
    postmark(d, W - 175, 120, 56, seed)
    im = Image.alpha_composite(im, ly.filter(ImageFilter.GaussianBlur(0.7)))
    im = smudge(im, seed)
    im.convert('RGB').save(f'{OUT}/{name}.png')


def envelope_back(name, base, seed):
    """裏: 下のふた（台形）と上のふた（三角）の折り目。折り目は細い影と光"""
    W, H = 1024, 512
    im = paper(W, H, base, seed + 7).convert('RGBA')
    ly, d = layer((W, H))
    d.line([(0, H), (W * 0.42, H * 0.46), (W * 0.58, H * 0.46), (W, H)], fill=(0, 0, 0, 30), width=3)
    d.line([(0, H + 3), (W * 0.42, H * 0.46 + 3), (W * 0.58, H * 0.46 + 3), (W, H + 3)], fill=(255, 255, 255, 70), width=2)
    # 上のふたの影（ふたの縁の下へ少しにじむ）
    d.polygon([(0, 0), (W, 0), (W / 2, H * 0.6 + 6)], fill=(0, 0, 0, 38))
    im = Image.alpha_composite(im, ly.filter(ImageFilter.GaussianBlur(3)))
    flap = paper(W, H, base, seed + 9).convert('RGBA')
    mask = Image.new('L', (W, H), 0)
    ImageDraw.Draw(mask).polygon([(0, 0), (W, 0), (W / 2, H * 0.6)], fill=255)
    im.paste(flap, (0, 0), mask.filter(ImageFilter.GaussianBlur(0.8)))
    ly, d = layer((W, H))
    d.line([(0, 1), (W / 2, H * 0.6), (W, 1)], fill=(255, 255, 255, 60), width=2)
    im = Image.alpha_composite(im, ly)
    im = smudge(im, seed + 3, 4)
    im.convert('RGB').save(f'{OUT}/{name}.png')


def paper_merge(im, seed):
    """上のふたを塗ったところにも繊維のむらを戻す"""
    p = paper(im.width, im.height, (128, 128, 128), seed + 11).convert('L')
    arr = np.asarray(im).astype(np.float32)
    g = (np.asarray(p).astype(np.float32) - 128) * 0.6
    arr[..., :3] = np.clip(arr[..., :3] + g[..., None], 0, 255)
    return Image.fromarray(arr.astype(np.uint8))


def postcard(name, seed):
    """絵はがきの絵の面: 水彩風の空と丘と小屋の屋根"""
    W, H = 768, 512
    r = random.Random(seed)
    im = Image.new('RGB', (W, H))
    a = np.zeros((H, W, 3), np.float32)
    yy = np.linspace(0, 1, H)[:, None]
    a[...] = (np.array([196, 214, 226]) * (1 - yy) + np.array([236, 228, 210]) * yy)[..., :] if False else 0
    for i, c in enumerate(np.linspace(0, 1, H)):
        a[i] = np.array([186, 208, 224]) * (1 - c) + np.array([238, 230, 212]) * c
    im = Image.fromarray(a.astype(np.uint8))
    d = ImageDraw.Draw(im, 'RGBA')
    for k, (col, base_y) in enumerate((((147, 163, 137, 230), 215), ((111, 132, 102, 235), 265), ((92, 112, 86, 240), 330))):
        pts = [(x, base_y + 30 * math.sin(x / (120 + 40 * k) + k * 2.1) + r.uniform(-3, 3)) for x in range(0, W + 8, 8)]
        d.polygon(pts + [(W, H), (0, H)], fill=col)
    # 小屋（屋根と白い壁）
    d.rectangle((430, 190, 520, 250), fill=(242, 238, 228, 255))
    d.polygon([(418, 194), (475, 142), (532, 194)], fill=(120, 96, 78, 255))
    d.rectangle((464, 212, 484, 250), fill=(250, 250, 246, 255))
    im = im.filter(ImageFilter.GaussianBlur(1.2))
    # 白いふち
    out = Image.new('RGB', (W, H), (246, 243, 236))
    out.paste(im.resize((W - 40, H - 40)), (20, 20))
    paper_px = paper(W, H, (128, 128, 128), seed).convert('L')
    arr = np.asarray(out).astype(np.float32) + (np.asarray(paper_px).astype(np.float32)[..., None] - 128) * 0.5
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(f'{OUT}/{name}.png')


envelope_front('env_cream_front', (240, 230, 206), 1, (111, 132, 102), (82, 102, 76), '84')
envelope_front('env_kraft_front', (196, 156, 112), 2, (194, 113, 79), (150, 82, 58), '120', label=True)
envelope_front('env_white_front', (247, 245, 239), 3, (194, 113, 79), (150, 82, 58), '84')
envelope_back('env_cream_back', (240, 230, 206), 1)
envelope_back('env_kraft_back', (196, 156, 112), 2)
envelope_back('env_white_back', (247, 245, 239), 3)
postcard('postcard_front', 5)
def brass_label(name, text):
    """真鍮の名札: ヘアライン（横の細い筋）に、彫った文字（暗い溝と、下の縁の光）"""
    W, H = 768, 192
    rng = np.random.default_rng(7)
    a = np.ones((H, W, 3), np.float32) * np.array([176, 142, 84], np.float32)
    lines = rng.normal(0, 1, (H, 1)).astype(np.float32)
    lines = np.repeat(lines, W, 1) + rng.normal(0, 0.4, (H, W))
    a += lines[..., None] * 7
    a += np.linspace(10, -14, W)[None, :, None]
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert('RGBA')
    f = font(SERIF, 92)
    hi, dh = layer((W, H))
    dh.text((W / 2 + 2, H / 2 + 4), text, font=f, fill=(255, 236, 190, 120), anchor='mm')
    im = Image.alpha_composite(im, hi.filter(ImageFilter.GaussianBlur(1)))
    gr, dg = layer((W, H))
    dg.text((W / 2, H / 2), text, font=f, fill=(46, 34, 18, 235), anchor='mm')
    im = Image.alpha_composite(im, gr.filter(ImageFilter.GaussianBlur(0.8)))
    # 縁の面取りの光
    ed, de = layer((W, H))
    de.rectangle((3, 3, W - 4, H - 4), outline=(255, 238, 200, 90), width=4)
    im = Image.alpha_composite(im, ed.filter(ImageFilter.GaussianBlur(2)))
    im.convert('RGB').save(f'{OUT}/{name}.png')


brass_label('brass_label', 'LETTERS')
print('MAIL TEXTURES', OUT)
