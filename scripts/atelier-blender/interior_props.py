# 画家の仕事場の物（interior.py から exec で読み込む。interior.py の関数と質感をそのまま使う）
# 天井の梁・麻のカーテン・右の壁の棚・裏返したキャンバス・巻いた紙のかご・エプロン・床布・机に散らした紙。
# 奥の壁の作品の場所（x -1.2〜1.2、y 1.2〜2.8）には何も置かない。About（イーゼル）と Contact（郵便受け）より目立たせない。
# 名前のいちばん上の親で焼き込みの組が決まる（bake_interior.py の GROUPS）: wain_* は In_Wainscot、curtain は In_Window、ほかは In_Furniture
from mathutils import noise as _mn

_pr = random.Random(77)


def _nz(x, y=0.0, z=0.0):
    return _mn.noise(Vector((x, y, z)))


def grid_mesh(name, nu, nv, fn, mat, parent=None, closed_u=False, smooth=True, outward=None):
    """fn(u, v) → three の座標（親の中）の格子の面。outward は面の向きをそろえる three の向き"""
    bm = bmesh.new()
    G = [[bm.verts.new(tb(fn(i / nu, j / nv))) for i in range(nu if closed_u else nu + 1)] for j in range(nv + 1)]
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu if closed_u else i + 1
            f = bm.faces.new((G[j][i], G[j][k], G[j + 1][k], G[j + 1][i]))
            f.smooth = smooth
    bm.normal_update()
    if outward is None:  # 輪や筒は、中心から見て外を向かせる（裏返しだと焼いたとき真っ暗になる）
        c_ = sum((v.co for v in bm.verts), Vector()) / len(bm.verts)
        if sum(f.normal.dot(f.calc_center_median() - c_) * f.calc_area() for f in bm.faces) < 0:
            print('FLIP', name)
            bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    elif sum(f.normal.dot(tb(outward)) * f.calc_area() for f in bm.faces) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    o = from_bm(name, bm)
    o.data.materials.append(mat)
    return put(o, parent, (0, 0, 0), (0, 0, 0))


def lathe(name, prof, mat, parent, pos, seg=24, rot=(0, 0, 0)):
    """(半径, 高さ) の並びを回した形。外を向く"""
    bm = bmesh.new()
    rings = []
    for r, y in prof:
        rings.append([bm.verts.new((0, 0, y))] if r < 1e-5 else
                     [bm.verts.new((r * math.cos(2 * math.pi * i / seg), r * math.sin(2 * math.pi * i / seg), y)) for i in range(seg)])
    for A_, B_ in zip(rings, rings[1:]):
        for i in range(seg):
            j = (i + 1) % seg
            q = [A_[i % len(A_)], A_[j % len(A_)], B_[j % len(B_)], B_[i % len(B_)]]
            q = list(dict.fromkeys(q))
            if len(q) > 2:
                bm.faces.new(q).smooth = True
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = from_bm(name, bm)
    o.data.materials.append(mat)
    return put(o, parent, pos, rot)


# ---- 天井の梁（手斧で削った古い材。上の面は天井に付くので作らない） ----
M['beam'] = oak_mat('in_beam', tint=0.55, warm=0.12, tex_dir='old_planks_02', size=(0.5, 1.5), tone=0x9a7a5e, end=(0x5a402c, 0x3d2a1c))
age(M['beam'], edge=0x7d5c40, edge_amt=0.5, radius=0.008, dirt=0x140d08, dirt_amt=0.5, dist=0.05)


def beam(z3, w=0.15, d=0.16, seed=0):
    N_ = 26
    L_ = RW - 2 * E
    bm = bmesh.new()
    c = 0.012  # 角の丸み
    rows = []
    for i in range(N_ + 1):
        x = -L_ / 2 + L_ * i / N_
        j = lambda k, a=0.0045: a * _nz(x * 3.1, k * 4.7, seed * 9.3)
        hw = w / 2
        pts = [(-hw + j(0), 0), (-hw + j(1), -d + c + j(2)), (-hw + c + j(3), -d + j(4)), (hw - c + j(5), -d + j(6)), (hw + j(7), -d + c + j(8)), (hw + j(9), 0)]
        rows.append([bm.verts.new((x, a, b)) for a, b in pts])
    for A_, B_ in zip(rows, rows[1:]):
        for k in range(5):
            bm.faces.new((A_[k], B_[k], B_[k + 1], A_[k + 1])).smooth = True
    bm.normal_update()
    if sum(f.normal.z * f.calc_area() for f in bm.faces) > 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    o = from_bm('wain_beam', bm)
    o.data.materials.append(M['beam'])
    o.location = (RCX, -z3, H)
    IN.objects.link(o)


for i_, z_ in enumerate((-1.42, -0.42, 0.58, 1.58)):
    beam(z_, seed=i_)

# ---- 麻のカーテン（窓の手前側に寄せて束ねる。日差しを少し透かす） ----
lin, nt_, p_, L_, N_ = mat_nodes('in_linen')
tc_ = N_('ShaderNodeTexCoord')
t_ = teximg(nt_, f'{ASSETS}/tex/rough_linen/Diffuse.jpg', 'sRGB')
mp_ = N_('ShaderNodeMapping')
mp_.inputs['Scale'].default_value = (4, 4, 4)
L_.new(tc_.outputs['Object'], mp_.inputs['Vector'])
L_.new(mp_.outputs[0], t_.inputs['Vector'])
bw_ = N_('ShaderNodeRGBToBW')
L_.new(t_.outputs['Color'], bw_.inputs[0])
mr_ = N_('ShaderNodeMapRange', i_From__Min=0.2, i_From__Max=0.7, i_To__Min=0.72, i_To__Max=1.08)
L_.new(bw_.outputs[0], mr_.inputs['Value'])
sc_ = N_('ShaderNodeVectorMath', operation='SCALE')
sc_.inputs[0].default_value = hexc(0xd9ccb2)[:3]
L_.new(mr_.outputs['Result'], sc_.inputs['Scale'])
L_.new(sc_.outputs[0], p_.inputs['Base Color'])
p_.inputs['Roughness'].default_value = 0.95
p_.inputs['Specular IOR Level'].default_value = 0.15
trl = N_('ShaderNodeBsdfTranslucent')
L_.new(sc_.outputs[0], trl.inputs['Color'])
msh = N_('ShaderNodeMixShader')
msh.inputs[0].default_value = 0.42
L_.new(p_.outputs[0], msh.inputs[1])
L_.new(trl.outputs[0], msh.inputs[2])
L_.new(msh.outputs[0], next(n for n in nt_.nodes if n.type == 'OUTPUT_MATERIAL').inputs['Surface'])
M['linen'] = lin

cur = node('curtain')
CX_, CTOP, CBOT = -2.40, 2.535, 0.62  # 掛ける位置（窓台の手前）・上・下
CZ0, CZ1 = -0.62, 0.31  # 上の端の幅（窓の側・手前の側）
TIE_V, TIE_Z = 0.62, 0.20  # 束ねる高さ（上からの割合）と場所


def curtain_pt(u, v):
    """u: 横（窓の側 0 → 手前の側 1）、v: 上 0 → 下 1。上は窓の半分まで引き、腰の高さで壁ぎわへ束ねて、弧を描いて垂れる"""
    k = min(1.0, v / TIE_V)
    sweep = k ** 2.1  # 上から束ねる所へ寄っていく
    half0 = (CZ1 - CZ0) * (u - 0.5) + (CZ0 + CZ1) / 2
    halft = TIE_Z + 0.085 * (u - 0.5)
    z = half0 * (1 - sweep) + halft * sweep
    if v > TIE_V:
        w = (v - TIE_V) / (1 - TIE_V)
        z = TIE_Z + (0.085 + 0.15 * min(1, w * 2.2) ** 0.7) * (u - 0.5) + 0.01 * _nz(u * 3, w * 2, 1)
    amp = 0.026 * (1 - 0.35 * math.exp(-((v - TIE_V) / 0.1) ** 2))
    ph = u * 2 * math.pi * 8.5 + 0.8 * _nz(u * 2.2, v * 1.3, 5)
    x = CX_ + amp * math.sin(ph) + 0.014 * _nz(u * 6, v * 5, 9)
    sag = 0.05 * math.sin(math.pi * k) * (1 - u) if v < TIE_V else 0  # 窓の側ほど、たるんで下がる
    return (x, CTOP + (CBOT - CTOP) * v - sag, z)


grid_mesh('curtain_cloth', 136, 40, curtain_pt, M['linen'], cur, outward=(1, 0, 0))
_ty = CTOP + (CBOT - CTOP) * TIE_V
grid_mesh('curtain_tie', 36, 2, lambda u, v: (CX_ + 0.050 * math.cos(2 * math.pi * u), _ty + 0.018 * (v - 0.5) * 2 + 0.02 * math.sin(2 * math.pi * u),
                                             TIE_Z + 0.02 + 0.080 * math.sin(2 * math.pi * u)), M['linen'], cur, closed_u=True)
ROD_Y = CTOP + 0.012
rod_z0, rod_z1 = -1.42, 0.36
cyl(0.009, 0.009, rod_z1 - rod_z0, M['metal'], cur, (CX_, ROD_Y, (rod_z0 + rod_z1) / 2), (math.pi / 2, 0, 0), seg=16, name='curtain_rod')
for z_ in (rod_z0, rod_z1):
    lathe('curtain_finial', [(0, -0.018), (0.012, -0.012), (0.016, 0), (0.012, 0.012), (0, 0.018)], M['metal'], cur, (CX_, ROD_Y, z_), 14)
for z_ in (rod_z0 + 0.06, rod_z1 - 0.03):
    box(CX_ + 2.59, 0.012, 0.012, M['metal'], cur, ((CX_ - 2.59) / 2, ROD_Y - 0.012, z_), bevel=0, name='curtain_bracket')
for i_ in range(11):  # 吊り輪
    z_ = CZ0 + 0.02 + (CZ1 - CZ0 - 0.03) * i_ / 10
    bpy.ops.mesh.primitive_torus_add(major_radius=0.014, minor_radius=0.0018, major_segments=12, minor_segments=5)
    o = bpy.context.object
    o.name = 'curtain_ring'
    for c in list(o.users_collection):
        c.objects.unlink(o)
    o.data.materials.append(M['metal'])
    for f in o.data.polygons:
        f.use_smooth = True
    put(o, cur, (CX_, ROD_Y - 0.004, z_), (0, 0, 0))

# ---- 右の壁の棚板（イーゼルの奥。鍛鉄の腕木、本・瓶・筆立て・小さな石膏像・巻いた紙） ----
SHY, SHZ, SHL, SHD = 1.60, -0.80, 1.12, 0.21
ws = node('wall_shelf', pos=(x1 - E - 0.005, SHY, SHZ), rot=(0, -math.pi / 2, 0))  # 中では x が壁に沿い（+x が手前 = three の +z）、+z が部屋の側
M['shelf_wood'] = oak_mat('in_shelf_wood', tint=0.72, warm=0.1, tex_dir='white_oak_veneer', size=(0.32, 1.3), tone=0xb08a66, end=(0x8a6646, 0x6a4a30))
age(M['shelf_wood'], edge=0xb48c62, edge_amt=0.6, radius=0.005, dirt=0x1a1009, dirt_amt=0.4, dist=0.05)
scratches(M['shelf_wood'], 0.3, 8.0, 0xb08c64)
timber('shelf_board', SHL, SHD, 0.028, ws, (0, -SHD / 2, -0.014), 'x', 0.004, 2, mat=M['shelf_wood'])
M['iron'] = flat('in_iron', 0x1d1b19, 0.55, metal=0.6, noise=0.12)
for sx in (-1, 1):
    bx = sx * (SHL / 2 - 0.14)
    box(0.022, 0.17, 0.005, M['iron'], ws, (bx, -0.028 - 0.085, 0.0025), bevel=0, name='shelf_bracket')
    box(0.022, 0.005, SHD - 0.03, M['iron'], ws, (bx, -0.028 - 0.0025, (SHD - 0.03) / 2), bevel=0, name='shelf_bracket')
    grid_mesh('shelf_bracket_arm', 10, 1, lambda u, v, bx=bx: (bx + (v - 0.5) * 0.014, -0.17 + 0.135 * (1 - math.cos(u * math.pi / 2)), 0.006 + (SHD - 0.06) * math.sin(u * math.pi / 2)),
              M['iron'], ws, outward=(0, -1, 1))
# 本（寝かせた 2 冊と、立てた 5 冊）
_bk = [(0x5a2a22, 0.034, 0.205), (0x2e4236, 0.026, 0.225), (0x6d4c2e, 0.040, 0.195), (0x2b3140, 0.022, 0.215), (0x8a6b45, 0.030, 0.185)]


def book(parent, w, h, d, color, pos, rot=(0, 0, 0), i=0):
    """背の丸い布張りの本。小口の紙も見える"""
    g = node('book', parent, pos, rot)
    bm_ = pbr(f'in_wbook{i}', 'rough_linen', 5.0, hexc(color), 0.92, normal=0.6, rough=0.75, spec=0.3)
    age(bm_, edge=0xb09070, edge_amt=0.6, radius=0.003)
    box(w - 0.006, h - 0.008, d - 0.008, M['old_paper'], g, (0, h / 2, -0.002), bevel=0, name='book_pages')
    for sx in (-1, 1):
        box(0.003, h, d, bm_, g, (sx * (w / 2 - 0.0015), h / 2, 0), bevel=0.0008, name='book_cover')
    grid_mesh('book_spine', 8, 1, lambda u, v: (-(w / 2) * math.cos(math.pi * u), h * v, d / 2 - 0.001 + 0.006 * math.sin(math.pi * u)), bm_, g, outward=(0, 0, 1))
    for y_ in (0.18, 0.82):  # 箔の筋
        grid_mesh('book_band', 8, 1, lambda u, v, y_=y_: (-(w / 2) * math.cos(math.pi * u) * 1.01, h * y_ + 0.0035 * v, d / 2 - 0.0002 + 0.0062 * math.sin(math.pi * u)), M['gilt'], g, outward=(0, 0, 1))
    return g


M['old_paper'] = flat('in_old_paper', 0xd8c9a8, 0.9, spec=0.2)
M['gilt'] = flat('in_gilt', 0x9c7d48, 0.45, metal=0.7)
x_ = -SHL / 2 + 0.05
for i_, (c_, w_, h_) in enumerate(_bk):
    book(ws, w_, h_, 0.145, c_, (x_ + w_ / 2, 0, 0.085 + _pr.uniform(-0.006, 0.01)), (0, 0, 0 if i_ < 4 else -0.16), i_)
    x_ += w_ + 0.0015 + (0.014 if i_ == 3 else 0)
# 小さな石膏の頭像（ダビデ像の頭の型取り）
STATUE_COPY = next((o for o in bpy.data.objects['statue_holder'].children_recursive if o.type == 'MESH'), None)


def bust(parent, pos, size, yaw):
    me = STATUE_COPY.data.copy()
    o = bpy.data.objects.new('bust', me)
    mw = STATUE_COPY.matrix_world
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.transform(mw)
    top = max(v.co.z for v in bm.verts)
    cut_ = top - 0.42 * STATUE_H / 2.0
    # 首の付け根より下と、肩・手（頭の軸から離れた所）を外す
    hd = [v.co for v in bm.verts if v.co.z > top - 0.16]
    cx_, cy_ = sum(p.x for p in hd) / len(hd), sum(p.y for p in hd) / len(hd)
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, top - 0.285), plane_no=(0, 0, -1), clear_outer=True)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if (Vector((v.co.x, v.co.y)) - Vector((cx_, cy_))).length > 0.145], context='VERTS')
    lo_ = min(v.co.z for v in bm.verts)
    k = size / (top - lo_)
    bm.transform(Matrix.Scale(k, 4) @ Matrix.Translation((-cx_, -cy_, -lo_)))
    bm.to_mesh(me)
    bm.free()
    put(o, parent, pos, (0, yaw, 0))
    m_ = o.modifiers.new('d', 'DECIMATE')
    m_.ratio = min(1.0, 2600 / max(1, len(me.polygons)))
    return o


bpy.context.view_layer.update()
_bx = 0.06
bust(ws, (_bx, 0.034, 0.10), 0.205, 0.35)
lathe('bust_base', [(0.052, 0), (0.054, 0.006), (0.048, 0.012), (0.038, 0.020), (0.036, 0.034), (0, 0.036)], STATUE_COPY.data.materials[0], ws, (_bx, 0, 0.10), 28)


# ガラス瓶（顔料・テレピン油）: 焼き込みなので、色の濃いガラスとして塗る
def bottle_mat(name, color):
    m_, nt, p, L, N = mat_nodes(name)
    lw = N('ShaderNodeLayerWeight', i_Blend=0.35)
    mx = N('ShaderNodeMix', data_type='RGBA')
    L.new(lw.outputs['Facing'], mx.inputs['Factor'])
    a_ = hexc(color)
    mx.inputs['A'].default_value = a_
    mx.inputs['B'].default_value = tuple(min(1, c * 0.35) for c in a_[:3]) + (1,)
    L.new(mx.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.12
    p.inputs['Coat Weight'].default_value = 1.0
    p.inputs['Coat Roughness'].default_value = 0.04
    p.inputs['Transmission Weight'].default_value = 0.25
    return m_


M['amber'] = bottle_mat('in_amber', 0x6b3a14)
M['bottle_green'] = bottle_mat('in_bottle_green', 0x35503c)
M['cork'] = flat('in_cork', 0xa57c50, 0.9, noise=0.05)


def bottle_(r, h, mat, pos, label=True):
    lathe('shelf_bottle', [(0, 0), (r * 0.9, 0), (r, 0.004), (r, h * 0.60), (r * 0.82, h * 0.70), (r * 0.38, h * 0.80), (r * 0.36, h * 0.93), (r * 0.44, h * 0.94), (r * 0.44, h * 0.97), (r * 0.3, h * 0.975)],
          mat, ws, pos, 22)
    lathe('shelf_cork', [(r * 0.3, h * 0.96), (r * 0.33, h * 1.05), (0, h * 1.055)], M['cork'], ws, pos, 12)
    if label:
        grid_mesh('shelf_label', 10, 1, lambda u, v: (pos[0] + (r + 0.0006) * math.sin((u - 0.5) * 1.9), pos[1] + h * (0.2 + 0.26 * v), pos[2] + (r + 0.0006) * math.cos((u - 0.5) * 1.9)),
                  M['old_paper'], ws, outward=(0, 0, 1))


bottle_(0.034, 0.185, M['amber'], (0.19, 0, 0.085))
bottle_(0.027, 0.14, M['bottle_green'], (0.262, 0, 0.12))
bottle_(0.030, 0.165, M['amber'], (0.330, 0, 0.075), label=False)
# 筆立て（素焼きの壺）
M['clay'] = age(flat('in_clay', 0x8d5b3e, 0.85, spec=0.2, noise=0.08), dirt=0x3a2318, dirt_amt=0.5, dist=0.03)
lathe('shelf_pot', [(0, 0), (0.036, 0), (0.046, 0.02), (0.049, 0.06), (0.041, 0.095), (0.044, 0.108), (0.040, 0.108), (0.037, 0.092), (0.037, 0.05), (0, 0.045)],
      M['clay'], ws, (0.440, 0, 0.10), 26)
for i_ in range(7):
    a_ = i_ * 2.4 + 0.3
    t_ = 0.10 + 0.05 * _pr.random()
    b0 = Vector((0.440 + 0.012 * math.cos(a_), 0.05, 0.10 + 0.012 * math.sin(a_)))
    d_ = Vector((t_ * math.cos(a_), 0.36, t_ * math.sin(a_))).normalized()
    ln_ = _pr.uniform(0.17, 0.225)
    g_ = node('shelf_brush', ws, tuple(b0))
    q_ = Vector((0, 0, 1)).rotation_difference(tb(tuple(d_)))
    g_.matrix_basis = Matrix.Translation(tb(tuple(b0))) @ q_.to_matrix().to_4x4()
    r_ = 0.0032
    lathe('shelf_brush_h', [(r_ * 0.7, 0), (r_ * 1.1, ln_ * 0.55), (r_, ln_ * 0.78)], M['shelf_wood'], g_, (0, 0, 0), 7)
    lathe('shelf_brush_f', [(r_, ln_ * 0.78), (r_ * 1.15, ln_ * 0.9)], M['metal'], g_, (0, 0, 0), 7)
    lathe('shelf_brush_t', [(r_ * 1.15, ln_ * 0.9), (r_ * 1.9, ln_ * 0.96), (r_ * 0.5, ln_ * 1.06)], (M['cork'], M['old_paper'], M['iron'])[i_ % 3], g_, (0, 0, 0), 7)


# ---- 巻いた紙 ----
def paper_roll(parent, r, ln, turns=2.3, name='paper_roll', mat=None, seg=60):
    """渦巻きに巻いた紙。原点が下の端の中心、+y（three）へ伸びる"""
    def pt(u, v):
        a = u * turns * 2 * math.pi
        rr = r * (0.70 + 0.30 * u)
        return (rr * math.cos(a), ln * v, rr * math.sin(a))
    o = grid_mesh(name, seg, 1, pt, mat or M['roll_paper'], parent)
    s_ = o.modifiers.new('solid', 'SOLIDIFY')
    s_.thickness = 0.0011
    return o


M['roll_paper'] = flat('in_roll_paper', 0xe6dcc6, 0.9, spec=0.2)
for i_, (y_, z_, r_) in enumerate(((0.0225, 0.045, 0.022), (0.021, 0.093, 0.0205), (0.058, 0.069, 0.021))):  # 棚の下段代わりに、本の右へ寝かせる
    g_ = node('shelf_roll', ws, (-0.255, y_, z_ + 0.02), (0, 0, -math.pi / 2))
    paper_roll(g_, r_, 0.235 - 0.02 * i_, seg=44)

# ---- 奥の右隅に、裏返して立てかけたキャンバス ----
M['canvas_back'] = pbr('in_canvas_back', 'rough_linen', 3.0, hexc(0xb9a27c), 0.85, normal=1.0, rough=0.95, spec=0.15)
M['stretcher'] = oak_mat('in_stretcher', tint=0.95, warm=0.0, tex_dir='wood_planks_grey' if False else 'white_oak_veneer', size=(0.25, 0.9), tone=0xdcb98e, end=(0xc09a6c, 0xa07c50))
age(M['stretcher'], edge=0xe0c49a, edge_amt=0.4, radius=0.003, dirt=0x3a2818, dirt_amt=0.35, dist=0.03)
cvs = node('canvases')


def canvas(w, h, foot, lean, yaw, cross=True):
    """木枠に張った布の裏。foot: 下の辺の中央の床の位置（three）、lean: 後ろへの傾き、yaw: 向き"""
    g = node('canvas', cvs, foot, (0, yaw, 0))
    t = node('canvas_t', g, (0, 0, 0), (-lean, 0, 0))
    bw, bd = 0.042, 0.018
    grid_mesh('canvas_cloth', 8, 8, lambda u, v: ((u - 0.5) * (w - 0.01), 0.005 + (h - 0.01) * v, -0.004 - 0.004 * math.sin(math.pi * u) * math.sin(math.pi * v)), M['canvas_back'], t, outward=(0, 0, 1))
    # 折り返した布の端（木枠の裏へ回して鋲で留める）
    for sx in (-1, 1):
        timber('canvas_bar', h, bd, bw, t, (sx * (w / 2 - bw / 2), -bd / 2, h / 2), 'z', 0.002, 1, mat=M['stretcher'])
        grid_mesh('canvas_fold', 1, 14, lambda u, v, sx=sx: (sx * (w / 2 + 0.0008 - (0.017 + 0.004 * _nz(v * 9, sx, w)) * u), h * v, bd + 0.0009), M['canvas_back'], t, outward=(0, 0, 1))
        grid_mesh('canvas_side', 1, 1, lambda u, v, sx=sx: (sx * (w / 2 + 0.0012), h * v, -0.003 + (bd + 0.004) * u), M['canvas_back'], t, outward=(sx, 0, 0))
    for y_ in (bw / 2, h - bw / 2):
        timber('canvas_bar', w - 2 * bw, bd, bw, t, (0, -bd / 2, y_), 'x', 0.002, 1, mat=M['stretcher'])
    grid_mesh('canvas_top', 1, 1, lambda u, v: ((u - 0.5) * w, h + 0.001, -0.003 + (bd + 0.004) * v), M['canvas_back'], t, outward=(0, 1, 0))
    if cross:
        timber('canvas_bar', w - 2 * bw, bd * 0.8, bw, t, (0, -bd / 2 + 0.002, h / 2), 'x', 0.002, 1, mat=M['stretcher'])
    for sx in (-1, 1):
        for y_ in (0.07, h * 0.36, h * 0.64, h - 0.07):
            cyl(0.0028, 0.0028, 0.001, M['iron'], t, (sx * (w / 2 - 0.009), y_, bd + 0.0014), (math.pi / 2, 0, 0), seg=6, name='canvas_tack')
    return g


_wz = z0 + 0.05
canvas(0.73, 0.92, (2.20, 0, _wz + 0.19), 0.19, -0.05)
canvas(0.53, 0.65, (2.02, 0, _wz + 0.27), 0.25, 0.10)
canvas(0.41, 0.50, (-2.32, 0, -0.42), 0.32, math.pi / 2 - 0.08, cross=False)

# ---- 机の横の、巻いた紙のかご（柳） ----
wk, nt_, p_, L_, N_ = mat_nodes('in_wicker')
tc_ = N_('ShaderNodeTexCoord')
n1_ = N_('ShaderNodeTexNoise', i_Scale=60.0, i_Detail=4.0)
L_.new(tc_.outputs['Object'], n1_.inputs['Vector'])
mx_ = N_('ShaderNodeMix', data_type='RGBA')
L_.new(n1_.outputs['Fac'], mx_.inputs['Factor'])
mx_.inputs['A'].default_value = hexc(0x6e4a28)
mx_.inputs['B'].default_value = hexc(0xab8250)
L_.new(mx_.outputs['Result'], p_.inputs['Base Color'])
p_.inputs['Roughness'].default_value = 0.7
M['wicker'] = age(wk, dirt=0x1c1008, dirt_amt=0.85, dist=0.012)
BKP = (1.21, 0, -1.62)
bk = node('basket', pos=BKP)
BR_, BH_ = 0.155, 0.36
rad = lambda y: BR_ * (0.82 + 0.18 * math.sin(min(1, y / BH_) * math.pi * 0.62)) + 0.012 * (y / BH_)
_rows = 22
for j_ in range(_rows):  # 編んだ段: 1 段ごとに縦の芯の内と外を交互に通る
    y_ = 0.012 + (BH_ - 0.02) * j_ / (_rows - 1)
    ns, sides = 48, 4
    cr = 0.0082

    def pt(u, v, y_=y_, j_=j_):
        a = 2 * math.pi * u
        r = rad(y_) + 0.0055 * math.sin(a * 12 + math.pi * (j_ % 2)) + 0.003 * _nz(a, j_)
        b = 2 * math.pi * v
        rr = r + cr * math.cos(b) * 0.7
        return (rr * math.cos(a), y_ + cr * math.sin(b), rr * math.sin(a))
    grid_mesh('basket_weave', ns, sides - 1, lambda u, v, pt=pt: pt(u, (v * 0.75 - 0.375)), M['wicker'], bk, closed_u=True)
grid_mesh('basket_rim', 40, 6, lambda u, v: ((rad(BH_) + 0.013 * math.cos(2 * math.pi * v)) * math.cos(2 * math.pi * u), BH_ + 0.013 * math.sin(2 * math.pi * v),
                                            (rad(BH_) + 0.013 * math.cos(2 * math.pi * v)) * math.sin(2 * math.pi * u)), M['wicker'], bk, closed_u=True)
lathe('basket_in', [(rad(BH_) - 0.012, BH_), (rad(0.1) - 0.014, 0.1), (0, 0.09)], M['wicker'], bk, (0, 0, 0), 24)
for i_, (a_, r_, ln_, tl) in enumerate(((0.2, 0.030, 0.74, 0.13), (1.5, 0.024, 0.62, 0.15), (2.9, 0.034, 0.80, 0.10), (4.0, 0.021, 0.56, 0.17), (5.2, 0.027, 0.68, 0.12))):
    b_ = (0.055 * math.cos(a_), 0.10, 0.055 * math.sin(a_))
    g_ = node('basket_roll', bk, b_, (tl * math.sin(a_), 0, -tl * math.cos(a_)))
    paper_roll(g_, r_, ln_, seg=60, mat=M['old_paper'] if i_ % 2 else M['roll_paper'])

# ---- 真鍮の掛け金に掛けたエプロン（作品の右の壁） ----
HKX, HKY = 1.64, 1.72
hk = node('hook', pos=(HKX, 0, z0 + E + 0.005))
lathe('hook_plate', [(0, 0.0), (0.021, 0.0), (0.021, 0.003), (0.017, 0.006), (0, 0.007)], M['metal'], hk, (0, HKY, 0), 20, (math.pi / 2, 0, 0))
grid_mesh('hook_arm', 12, 6, lambda u, v: (0.0045 * math.cos(2 * math.pi * v), HKY - 0.03 * math.sin(u * math.pi) + 0.012 * u + 0.0045 * math.sin(2 * math.pi * v) * abs(math.cos(u * math.pi)),
                                          0.004 + 0.045 * u + 0.0045 * math.sin(2 * math.pi * v) * math.sin(u * math.pi)), M['metal'], hk)
lathe('hook_ball', [(0, -0.008), (0.007, -0.004), (0.007, 0.004), (0, 0.008)], M['metal'], hk, (0, HKY + 0.014, 0.05), 12)
apr = pbr('in_apron', 'rough_linen', 3.5, hexc(0x6a6552), 0.9, normal=1.0, rough=0.95, spec=0.15)
APH = 0.86


def apron_pt(u, v):
    """掛け金から垂れる布。上は 1 点に集まり、下へ広がって縦のひだになる"""
    w = 0.05 + 0.36 * min(1, v * 1.7) ** 0.75 + 0.03 * v
    ph = u * 2 * math.pi * 3.6 + 1.4 * _nz(u * 2, v * 1.6, 3)
    am = 0.030 * min(1, 0.35 + v * 1.2)
    z = 0.030 + 0.012 * v + am * (0.5 + 0.5 * math.sin(ph)) * (0.6 + 0.4 * math.sin(math.pi * u))
    x = (u - 0.5) * w + 0.018 * _nz(v * 2.5, 4) * v
    y = HKY - 0.015 - APH * v - 0.09 * abs(u - 0.5) * 2 * (1 - v) * min(1, v * 6) + 0.012 * _nz(u * 5, 8) * v
    return (x, y, z)


apo = grid_mesh('apron', 46, 30, apron_pt, apr, hk, outward=(0, 0, 1))
grid_mesh('apron_loop', 14, 1, lambda u, v: (0.030 * math.cos(math.pi * u), HKY - 0.03 + 0.024 * math.sin(math.pi * u), 0.030 + 0.012 * v), apr, hk)
add_mess(apr, hk, [
    dict(kind='smear', angle=1.3, stretch=(9.0, 60.0, 1.0), thr=0.55, colors=[PAINT['terra'], MIX['gray'], MIX['ochre_w']], opacity=0.8, seed=3.0),
    dict(kind='splat', scale=26.0, size=0.26, density=0.22, colors=[MIX['terra_w'], PAINT['ochre'], MIX['sage_w'], PAINT['white']], seed=6.0, opacity=0.85),
], top_only=False)

# ---- イーゼルの下の床布（帆布。しわと、絵の具の跡） ----
CLX, CLZ, CLW, CLD = 1.84, -0.62, 0.62, 0.86
clo = node('floor_cloth', pos=(CLX, 0, CLZ), rot=(0, 0.09, 0))
cl_m = pbr('in_dropcloth', 'rough_linen', 2.6, hexc(0x7d705a), 0.9, normal=1.1, rough=0.95, spec=0.15)


def cloth_pt(u, v):
    x, z = (u - 0.5) * CLW, (v - 0.5) * CLD
    r1 = (1 - abs(_nz(x * 2.0 + 3, z * 1.1, 2))) ** 6
    r2 = (1 - abs(_nz(x * 1.0, z * 2.6 + 5, 7))) ** 7
    e = min(u, 1 - u, v, 1 - v)
    h = 0.0022 + 0.017 * r1 + 0.014 * r2
    h = 0.0012 + (h - 0.0012) * min(1, e / 0.03) ** 0.6
    x += 0.028 * _nz(v * 3.2, 1.0 if u < 0.5 else 6.0) * (abs(u - 0.5) * 2) ** 3
    z += 0.028 * _nz(u * 3.2, 2.0 if v < 0.5 else 9.0) * (abs(v - 0.5) * 2) ** 3
    return (x, h, z)


grid_mesh('floor_cloth_mesh', 52, 48, cloth_pt, cl_m, clo, outward=(0, 1, 0))
_ps = [PAINT['terra'], MIX['sage_w'], PAINT['ochre'], MIX['ultra_w'], PAINT['white'], MIX['gray']]
add_mess(cl_m, clo, [
    dict(kind='splat', scale=11.0, size=0.32, density=0.6, warp=0.8, colors=_ps, spots=[(0.0, -0.15, 0.55, 1.0)], seed=21.0, opacity=0.9),
    dict(kind='splat', scale=42.0, size=0.34, density=0.5, colors=_ps, spots=[(0.0, -0.2, 0.65, 1.0)], seed=23.0, opacity=0.95),
    dict(kind='smear', angle=0.7, stretch=(5.0, 34.0, 1.0), thr=0.5, colors=[MIX['terra_w'], PAINT['sage'], MIX['ultra_w']], opacity=0.75, spots=[(0.25, -0.3, 0.30, 1.0), (-0.4, 0.1, 0.22, 0.9)], seed=25.0),
], top_only=False)
# 床板にも、机とイーゼルの間に小さな絵の具の跡
add_mess(M['board'], clo, [
    dict(kind='splat', scale=30.0, size=0.25, density=0.16, colors=_ps, spots=[(-0.75, -0.2, 0.55, 1.0), (-0.2, 0.75, 0.45, 0.8)], seed=31.0, opacity=0.75),
    dict(kind='splat', scale=95.0, size=0.26, density=0.10, colors=_ps, spots=[(-0.7, -0.1, 0.8, 1.0), (0.1, 0.8, 0.5, 0.9)], seed=33.0, opacity=0.8),
], top_only=False)


# ---- 机に散らした紙・スケッチブック・練り消し ----
def loose_sheet(name, w, d, x3, z3, yaw, h0, curl, seed):
    g = bpy.data.objects.new(name + '_h', None)
    on_table(g, x3, z3, h0, yaw=yaw)

    def pt(u, v):
        c = curl * max(0.0, (u + v - 1.25) / 0.75) ** 2
        return ((u - 0.5) * w - c * 0.3, 0.0012 + c + 0.0022 * (_nz(u * 2 + seed, v * 2) + 0.5), -(v - 0.5) * d)
    o = grid_mesh(name, 14, 12, pt, M['roll_paper'] if seed % 2 else M['paper'], g, outward=(0, 1, 0))
    m_ = o.modifiers.new('solid', 'SOLIDIFY')
    m_.thickness = 0.0007
    return o


loose_sheet('desk_sheet_a', 0.21, 0.297, -0.30, -1.74, 0.42, 0.0, 0.0, 1)
loose_sheet('desk_sheet_b', 0.18, 0.25, -0.22, -1.79, -0.22, 0.0032, 0.014, 2)
sk = bpy.data.objects.new('desk_sketchbook', None)
on_table(sk, 0.26, -1.86, 0.0, yaw=-0.18)
_cv = pbr('in_sketch_cover', 'rough_linen', 6.0, hexc(0x2d3530), 0.95, normal=0.7, rough=0.8, spec=0.3)
age(_cv, edge=0x9a8f78, edge_amt=0.6, radius=0.003)
box(0.20, 0.003, 0.148, _cv, sk, (0, 0.0015, 0), bevel=0.0008, name='desk_sketchbook_b')
box(0.194, 0.012, 0.142, M['old_paper'], sk, (0.002, 0.009, 0), bevel=0, name='desk_sketchbook_p')
box(0.20, 0.003, 0.148, _cv, sk, (0, 0.0165, 0), bevel=0.0008, name='desk_sketchbook_t')
box(0.004, 0.0188, 0.149, M['iron'], sk, (0.082, 0.0092, 0), bevel=0, name='desk_sketchbook_e')  # 留めゴム
er = bpy.data.objects.new('desk_eraser', None)
on_table(er, -0.08, -1.13 - 0.52, 0.0, yaw=0.5)
box(0.042, 0.013, 0.02, M['old_paper'], er, (0, 0.0068, 0), bevel=0.003, name='desk_eraser_b')


# =====================================================================
# 第 4 弾の小物: 引き出しのつまみ・額装の素描・窓台の鉢と瓶・机の切り花・図面だんす・鍵掛け・ラベンダー
# =====================================================================
def aim(parent, a, b, name='aim'):
    """three の点 a に置き、+y（three）が b を向く親"""
    g = node(name, parent, a)
    q = Vector((0, 0, 1)).rotation_difference((tb(b) - tb(a)).normalized())
    g.matrix_basis = Matrix.Translation(tb(a)) @ q.to_matrix().to_4x4()
    return g


def stem(name, pts, r, mat, parent, seg=5):
    """点を通る細い茎"""
    n = len(pts) - 1
    P_ = [Vector(p) for p in pts]

    def at(t):
        x = min(n - 1e-6, max(0.0, t * n))
        i = int(x)
        f = x - i
        a, b, c, d = P_[max(0, i - 1)], P_[i], P_[i + 1], P_[min(n, i + 2)]
        return 0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (3 * b - a - 3 * c + d) * f ** 3)

    def pt(u, v):
        c = at(v)
        d = (at(min(1, v + 0.02)) - at(max(0, v - 0.02))).normalized()
        e = d.cross(Vector((0.3, 0.1, 1))).normalized()
        g = d.cross(e)
        a_ = 2 * math.pi * u
        rr = r * (1 - 0.45 * v)
        return tuple(c + e * rr * math.cos(a_) + g * rr * math.sin(a_))
    return grid_mesh(name, seg, max(4, n * 3), pt, mat, parent, closed_u=True), at


def petals(name, items, mat, parent, tiny=False):
    """葉・花びらをまとめて 1 つの形に。tiny は中折れのひし形（三角形 2 枚）だけの小さな花・細い葉。面の向きは日の当たる側（nrm）にそろえる。items: (付け根, 向き, 面の向き, 長さ, 幅, 反り)"""
    bm = bmesh.new()
    for a, d, nrm, ln, wd, curl in items:
        a, d, nrm = Vector(a), Vector(d).normalized(), Vector(nrm)
        sd = d.cross(nrm).normalized()
        up = sd.cross(d).normalized()
        if tiny:
            q = [bm.verts.new(tb(tuple(c))) for c in (a, a + d * ln * 0.55 + sd * wd / 2, a + d * ln + up * curl * ln, a + d * ln * 0.55 - sd * wd / 2)]
            for t_ in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                f = bm.faces.new(t_)
                f.normal_update()
                if f.normal.dot(tb(tuple(up))) < 0:
                    f.normal_flip()
            continue
        rows = []
        for t, w in ((0.0, 0.12), (0.5, 1.0), (0.88, 0.70)):
            c = a + d * ln * t + up * curl * ln * t * t
            rows.append((c - sd * wd * w / 2, c + up * wd * -0.10 * w, c + sd * wd * w / 2))
        tip = a + d * ln + up * curl * ln
        V_ = [[bm.verts.new(tb(tuple(q))) for q in r_] for r_ in rows]
        vt = bm.verts.new(tb(tuple(tip)))
        for A_, B_ in zip(V_, V_[1:]):
            for k in (0, 1):
                bm.faces.new((A_[k], A_[k + 1], B_[k + 1], B_[k])).smooth = True
        for k in (0, 1):
            bm.faces.new((V_[-1][k], V_[-1][k + 1], vt)).smooth = True
        n_ = len(bm.faces)
        bm.faces.ensure_lookup_table()
        for f in bm.faces[n_ - 6:]:
            f.normal_update()
            if f.normal.dot(tb(tuple(up))) < 0:
                f.normal_flip()
    bm.normal_update()
    o = from_bm(name, bm)
    o.data.materials.append(mat)
    return put(o, parent, (0, 0, 0), (0, 0, 0))


def leafy(name, c1, c2, rough=0.6):
    m, nt, p, L, N = mat_nodes(name)
    geo = N('ShaderNodeNewGeometry')
    n = N('ShaderNodeTexNoise', i_Scale=55.0, i_Detail=2.0)
    L.new(geo.outputs['Position'], n.inputs['Vector'])
    r = N('ShaderNodeMapRange', i_From__Min=0.35, i_From__Max=0.65)
    L.new(n.outputs['Fac'], r.inputs['Value'])
    mx = N('ShaderNodeMix', data_type='RGBA')
    L.new(r.outputs['Result'], mx.inputs['Factor'])
    mx.inputs['A'].default_value, mx.inputs['B'].default_value = hexc(c1), hexc(c2)
    L.new(mx.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = rough
    p.inputs['Subsurface Weight'].default_value = 0.15
    p.inputs['Subsurface Scale'].default_value = 0.004
    return m


M['herb'] = leafy('in_herb', 0x4d6b34, 0x7e9a52)
M['herb_gray'] = leafy('in_herb_gray', 0x74856a, 0x98a688)
M['stem_in'] = leafy('in_stem', 0x5a7038, 0x778a4c)
M['petal_white'] = leafy('in_petal_white', 0xece6d6, 0xf6f2e8)
M['petal_pink'] = leafy('in_petal_pink', 0xd9a6a0, 0xecc8c0)
M['lav_dry'] = leafy('in_lav_dry', 0x6c6484, 0x8d86a0, 0.85)
M['lav_stem'] = leafy('in_lav_stem', 0x8a8a62, 0xa5a076, 0.85)
M['pollen'] = flat('in_pollen', 0xc8962e, 0.9)
M['clear_bottle'] = bottle_mat('in_clear_bottle', 0xb9cdc4)

# ---- 引き出しの真鍮のつまみ（机の組はつやを焼かないので、金属にすると真っ黒になる。真鍮色の塗りにする） ----
M['knob'] = age(flat('in_knob', 0xb08a4a, 0.32, noise=0.08), dirt=0x4a3516, dirt_amt=0.5, dist=0.012)
for sx in (-1, 1):
    for q in (-0.14, 0.14):
        kb = node('table_knob', desk, (sx * DRX + q, DRZ, -DRY + 0.010), (math.pi / 2, 0, 0))
        lathe('table_knob', [(0.0105, 0), (0.0105, 0.002), (0.005, 0.0045), (0.0045, 0.011), (0.011, 0.017), (0.0125, 0.021), (0.010, 0.0255), (0, 0.027)], M['knob'], kb, (0, 0, 0), 20)

# ---- 額装の素描 2 点（石膏像とランプの間の壁）。作品の紙の範囲 x -0.95〜 には掛からない ----
fr_ = node('frames')
M['frame_a'] = oak_mat('in_frame_a', tint=0.62, warm=0.02, tex_dir='white_oak_veneer', size=(0.16, 0.7), tone=0x9a7350, end=(0x6a4a30, 0x4f3622))
M['frame_b'] = flat('in_frame_b', 0x9a7c48, 0.42, metal=0.35, noise=0.1)
age(M['frame_a'], edge=0xb08a60, edge_amt=0.5, radius=0.002, dirt=0x1c120a, dirt_amt=0.4, dist=0.01)
age(M['frame_b'], edge=0xd8bc82, edge_amt=0.5, radius=0.002, dirt=0x33240f, dirt_amt=0.6, dist=0.01)
M['mat_board'] = flat('in_mat_board', 0xf2ecdd, 0.9, spec=0.2)


def framed(x, y, w, h, img, mat, bar=0.018, mount=0.032):
    """w, h は額の外の大きさ。画像の縦横比は 4:5"""
    g = node('frame', fr_, (x, y, z0 + E + 0.007), (-0.012, 0, 0))
    for sy in (-1, 1):
        timber('frame_bar', w, 0.020, bar, g, (0, -0.012, sy * (h / 2 - bar / 2)), 'x', 0.003, 2, mat=mat)
    for sx in (-1, 1):
        timber('frame_bar', h - 2 * bar, 0.020, bar, g, (sx * (w / 2 - bar / 2), -0.012, 0), 'z', 0.003, 2, mat=mat)
    plane(w - 2 * bar, h - 2 * bar, M['mat_board'], g, (0, 0, 0.0085), name='frame_mount')
    ah = h - 2 * bar - 2 * mount
    plane(ah * 0.8, ah, image_mat(f'in_{img}', f'{WORK}/frames/{img}.png', 0.85), g, (0, 0.003, 0.0095), name='frame_art')
    grid_mesh('frame_wire', 2, 1, lambda u, v: ((u - 0.5) * w * 0.5, h / 2 + 0.030 * (1 - abs(u - 0.5) * 2) + 0.0012 * v, 0.002), M['iron'], g, outward=(0, 0, 1))
    lathe('frame_nail', [(0.004, 0), (0.004, 0.003), (0, 0.004)], M['metal'], g, (0, h / 2 + 0.030, 0.001), 10, (math.pi / 2, 0, 0))


framed(-1.455, 1.800, 0.255, 0.310, 'still_life', M['frame_a'])
framed(-1.145, 1.690, 0.225, 0.272, 'botanical', M['frame_b'], 0.013, 0.026)

# ---- 窓台の鉢植えのハーブとガラス瓶 ----
SILL_Y = 0.815
sd_ = node('sill_props')


def pot(x, z, r, h, seed, kind):
    g = node('sill_pot', sd_, (x, SILL_Y, z))
    lathe('sill_pot', [(0, 0), (r * 0.70, 0), (r * 0.90, h * 0.76), (r * 1.04, h * 0.77), (r * 1.06, h), (r * 0.94, h), (r * 0.90, h * 0.86), (0, h * 0.86)], M['clay'], g, (0, 0, 0), 26)
    lathe('sill_soil', [(r * 0.90, h * 0.865), (0, h * 0.88)], M['soil'], g, (0, 0, 0), 14)
    rr = random.Random(seed)
    it = []
    for i in range(15 if kind == 'basil' else 22):
        a = i * 2.4 + rr.uniform(-0.3, 0.3)
        q = r * 0.6 * math.sqrt(rr.random())
        ln = rr.uniform(0.07, 0.13) if kind == 'basil' else rr.uniform(0.10, 0.18)
        b0 = Vector((q * math.cos(a), h * 0.86, q * math.sin(a)))
        lean = Vector((math.cos(a) * 0.55, 1.0, math.sin(a) * 0.55)).normalized()
        if b0.x + lean.x * ln < -0.055:  # 窓ガラスの側へは倒れない
            lean.x = 0.05
        _, at = stem('sill_stem', [tuple(b0), tuple(b0 + lean * ln * 0.5 + Vector((0, 0.01, 0))), tuple(b0 + lean * ln)], 0.0014, M['stem_in'], g, 4)
        if kind == 'basil':
            for t in (0.5, 0.78, 1.0):
                for k in range(2 if t < 1 else 4):
                    b = a + k * (math.pi if t < 1 else math.pi / 2) + t * 5
                    d = Vector((math.cos(b), 0.35, math.sin(b)))
                    it.append((at(t), d, (0, 1, 0), rr.uniform(0.026, 0.040), rr.uniform(0.017, 0.025), -0.25))
        else:  # ローズマリー: 細い葉
            for k in range(17):
                t = 0.18 + 0.82 * k / 16
                b = k * 2.4
                it.append((at(t), Vector((math.cos(b), 0.9, math.sin(b))), (0, 1, 0), rr.uniform(0.016, 0.024), 0.0032, -0.1))
    petals('sill_leaf', it, M['herb'] if kind == 'basil' else M['herb_gray'], g, tiny=kind != 'basil')


pot(-2.475, -1.02, 0.052, 0.092, 3, 'basil')
pot(-2.480, -0.80, 0.043, 0.078, 5, 'rosemary')
lathe('sill_bottle', [(0, 0), (0.026, 0), (0.030, 0.005), (0.030, 0.092), (0.024, 0.112), (0.0105, 0.128), (0.010, 0.158), (0.013, 0.160), (0.013, 0.168), (0.008, 0.169)], M['clear_bottle'], sd_, (-2.475, SILL_Y, -0.635), 26)

# ---- 机の小瓶の切り花 ----
vs = bpy.data.objects.new('desk_vase', None)
on_table(vs, 0.015, -1.885, 0.0)
VH = 0.115
lathe('desk_vase_b', [(0, 0), (0.026, 0), (0.031, 0.006), (0.032, 0.050), (0.026, 0.074), (0.0145, 0.090), (0.014, 0.105), (0.0175, VH), (0.0135, VH), (0.011, 0.100), (0, 0.095)], M['clear_bottle'], vs, (0, 0, 0), 30)
_vr = random.Random(12)
lf_, wh_, pk_ = [], [], []
for i, (dx_, dz_, h_, r_, kind) in enumerate(((-0.050, 0.020, 0.245, 0.030, 0), (0.045, 0.030, 0.215, 0.026, 1), (0.010, -0.015, 0.285, 0.028, 0), (-0.018, 0.050, 0.190, 0.024, 1),
                                              (0.070, -0.010, 0.255, 0.020, 0), (-0.085, -0.005, 0.200, 0.020, 1))):
    top = Vector((dx_, h_, dz_))
    _, at = stem('desk_vase_stem', [(dx_ * 0.06, VH - 0.03, dz_ * 0.06), (dx_ * 0.30, VH + (h_ - VH) * 0.45, dz_ * 0.30), tuple(top)], 0.0015, M['stem_in'], vs, 5)
    ax_ = (Vector((dx_ * 5, 1.0, dz_ * 5 + 0.75))).normalized()  # 花は少し手前を向く
    e1 = ax_.cross(Vector((0, 0, 1))).normalized()
    e2 = ax_.cross(e1)
    for ring, (n_, op, k_) in enumerate(((13, 0.18, 1.0), (9, 0.50, 0.74))):
        for q in range(n_):
            a_ = 2 * math.pi * (q + 0.5 * ring) / n_ + _vr.uniform(-0.08, 0.08)
            d_ = (e1 * math.cos(a_) + e2 * math.sin(a_)) + ax_ * op
            (pk_ if kind else wh_).append((top + d_.normalized() * r_ * 0.12, d_, ax_, r_ * k_ * _vr.uniform(0.92, 1.08), r_ * 0.40, 0.10))
    cg = aim(vs, tuple(top), tuple(top + ax_), 'desk_vase_c')
    lathe('desk_vase_eye', [(r_ * 0.26, -0.001), (r_ * 0.25, 0.003), (r_ * 0.13, 0.006), (0, 0.0066)], M['pollen'], cg, (0, 0, 0), 12)
    for t in (0.42, 0.66):
        a_ = _vr.uniform(0, 6.28)
        lf_.append((at(t), (math.cos(a_), 0.55, math.sin(a_)), (0, 1, 0), _vr.uniform(0.034, 0.052), 0.013, -0.25))
petals('desk_vase_w', wh_, M['petal_white'], vs)
petals('desk_vase_p', pk_, M['petal_pink'], vs)
petals('desk_vase_l', lf_, M['herb'], vs)

# ---- 右の壁の棚の下の図面だんす（灰緑の塗り。浅い引き出し 5 段） ----
CHZ0, CHZ1, CHD, CHH = -1.34, -0.36, 0.40, 0.66
pc = node('plan_chest', pos=(x1 - E - 0.040, 0, (CHZ0 + CHZ1) / 2), rot=(0, -math.pi / 2, 0))  # 中では x が壁に沿い、+z が部屋の側
CW = CHZ1 - CHZ0
M['chest'] = age(flat('in_chest', 0x6a7263, 0.55, spec=0.35, noise=0.08), edge=0xb09a72, edge_amt=0.75, radius=0.005, dirt=0x20241a, dirt_amt=0.5, dist=0.02)
M['chest_top'] = oak_mat('in_chest_top', tint=0.9, warm=-0.02, tex_dir='white_oak_veneer', size=(0.32, 1.2), tone=0xb8946a, end=(0x8f6d48, 0x70522f))
timber('chest_top', CW + 0.03, CHD + 0.015, 0.024, pc, (0, -(CHD + 0.015) / 2, CHH - 0.012), 'x', 0.004, 2, mat=M['chest_top'])
for sx in (-1, 1):
    box(0.022, CHH - 0.024 - 0.07, CHD, M['chest'], pc, (sx * (CW / 2 - 0.011), 0.07 + (CHH - 0.094) / 2, CHD / 2), bevel=0.002, name='chest_side')
    for zz in (0.045, CHD - 0.028):
        box(0.045, 0.075, 0.045, M['chest'], pc, (sx * (CW / 2 - 0.026), 0.0375, zz), bevel=0.003, name='chest_foot')
box(CW - 0.044, 0.018, CHD - 0.01, M['chest'], pc, (0, 0.079, CHD / 2 - 0.005), bevel=0, name='chest_bottom')
box(CW - 0.044, CHH - 0.12, 0.004, M['dark'], pc, (0, 0.09 + (CHH - 0.12) / 2, CHD - 0.022), bevel=0, name='chest_gap')
ND = 5
dh_ = (CHH - 0.024 - 0.090) / ND
for i in range(ND):
    yc = 0.090 + dh_ * (i + 0.5)
    pull = 0.028 if i == 3 else 0.0  # 1 段だけ少し開いている
    box(CW - 0.050, dh_ - 0.006, 0.018, M['chest'], pc, (0, yc, CHD - 0.010 + pull), bevel=0.003, name='chest_drawer')
    if pull:
        box(CW - 0.060, 0.003, pull + 0.01, M['roll_paper'], pc, (0, yc + dh_ / 2 - 0.012, CHD - 0.018 + pull / 2), bevel=0, name='chest_sheet')
    for sx in (-1, 1):  # 札入れの付いた真鍮の引手
        g_ = node('chest_pull', pc, (sx * CW * 0.27, yc, CHD - 0.001 + pull))
        box(0.070, 0.034, 0.002, M['metal'], g_, (0, 0, 0.001), bevel=0.0008, name='chest_pull')
        box(0.052, 0.016, 0.0012, M['old_paper'], g_, (0, 0.005, 0.0022), bevel=0, name='chest_tag')
        grid_mesh('chest_cup', 8, 4, lambda u, v: ((u - 0.5) * 0.056, -0.006 - 0.012 * v, 0.002 + 0.013 * math.sin(v * math.pi / 2) * (1 - abs(2 * u - 1) ** 4)), M['metal'], g_, outward=(0, 0.3, 1))
# 上に、寝かせた巻き紙と平積みの紙ばさみ
g_ = node('chest_folio', pc, (-0.20, CHH, 0.20), (0, 0.06, 0))
box(0.42, 0.012, 0.31, pbr('in_folio', 'rough_linen', 4.0, hexc(0x6f3b31), 0.92, normal=0.7, rough=0.8, spec=0.3), g_, (0, 0.006, 0), bevel=0.001, name='chest_folio')
box(0.40, 0.007, 0.295, M['old_paper'], g_, (0.006, 0.0155, 0.004), bevel=0, name='chest_folio_p')
for i_, (y_, z_, r_) in enumerate(((0.024, 0.10, 0.0235), (0.022, 0.150, 0.0215), (0.062, 0.126, 0.022))):
    paper_roll(node('chest_roll', pc, (0.42, CHH + y_, z_), (0, 0.05 * i_, math.pi / 2)), r_, 0.34 - 0.03 * i_, seg=44)

# ---- 郵便受けの横の、真鍮の鍵掛けと乾いたラベンダーの束（扉の側） ----
kr = node('key_rack', pos=(0.785, 1.205, z1 - E - 0.005), rot=(0, math.pi, 0))  # 中では +z が部屋の側、+x が扉の側
timber('key_board', 0.24, 0.016, 0.062, kr, (0, -0.008, 0), 'x', 0.005, 3, mat=M['cedar'])
for i, kx in enumerate((-0.080, -0.027, 0.027, 0.080)):
    g_ = node('key_hook', kr, (kx, -0.004, 0.016))
    lathe('key_hook', [(0.0085, 0), (0.0085, 0.002), (0.004, 0.0035), (0, 0.0035)], M['metal'], g_, (0, 0, 0), 16, (math.pi / 2, 0, 0))
    stem('key_hook', [(0, 0, 0.002), (0, -0.006, 0.014), (0, -0.018, 0.022), (0, -0.018, 0.034), (0, -0.004, 0.038)], 0.0024, M['metal'], g_, 8)


def key(parent, x, y, z, ln, mat, tilt):
    """昔ながらの棒鍵。輪を鉤に掛けて垂れる"""
    g = node('key', parent, (x, y, z), (0.05, 0.25, tilt))
    grid_mesh('key_bow', 18, 6, lambda u, v: ((0.0115 + 0.0024 * math.cos(2 * math.pi * v)) * math.cos(2 * math.pi * u), -0.0115 + (0.0130 + 0.0024 * math.cos(2 * math.pi * v)) * math.sin(2 * math.pi * u), 0.0024 * math.sin(2 * math.pi * v)), mat, g, closed_u=True)
    cyl(0.0027, 0.0027, ln, mat, g, (0, -0.025 - ln / 2, 0), seg=10, name='key_shank')
    cyl(0.0042, 0.0042, 0.004, mat, g, (0, -0.029, 0), seg=12, name='key_collar')
    box(0.013, 0.012, 0.0026, mat, g, (0.0085, -0.025 - ln + 0.010, 0), bevel=0.0006, name='key_bit')


M['old_brass'] = flat('in_old_brass', 0x8a6b3a, 0.4, metal=0.7, noise=0.12)
key(kr, -0.080, -0.013, 0.046, 0.052, M['old_brass'], 0.05)
key(kr, -0.027, -0.013, 0.046, 0.040, M['iron'], -0.08)
key(kr, -0.027, -0.014, 0.041, 0.056, M['old_brass'], 0.14)
key(kr, 0.080, -0.013, 0.046, 0.046, M['old_brass'], -0.04)
# 紙の荷札
tg_ = node('key_tag', kr, (0.078, -0.080, 0.050), (0.03, -0.1, 0.12))
box(0.024, 0.040, 0.0009, M['old_paper'], tg_, (0, -0.012, 0), bevel=0, name='key_tag')

LVX, LVY = 1.000, 1.285
lv = node('lavender', pos=(LVX, LVY, z1 - E - 0.005), rot=(0, math.pi, 0))
lathe('lav_hook', [(0.009, 0), (0.009, 0.002), (0.004, 0.004), (0.004, 0.018), (0.008, 0.024), (0, 0.028)], M['metal'], lv, (0, 0, 0), 14, (math.pi / 2, 0, 0))
_lr = random.Random(21)
TY = -0.105  # 束ねた所
bl_, st_ = [], []
stem('lav_string', [(0, -0.002, 0.014), (0.004, -0.05, 0.022), (0, TY, 0.030)], 0.0012, M['old_paper'], lv, 5)
grid_mesh('lav_tie', 18, 4, lambda u, v: ((0.0155 + 0.002 * math.sin(math.pi * v)) * math.cos(2 * math.pi * u), TY + (v - 0.5) * 0.020, 0.030 + (0.0135 + 0.002 * math.sin(math.pi * v)) * math.sin(2 * math.pi * u)), M['linen'], lv, closed_u=True)
for i in range(30):  # 花を下にして干した束: 上に茎の切り口、下へ花が広がる
    a, q = i * 2.4, math.sqrt((i + 0.5) / 30)
    cx_, cz_ = 0.013 * q * math.cos(a), 0.011 * q * math.sin(a)
    up_ = (cx_ * 1.9, TY + _lr.uniform(0.035, 0.065), 0.030 + cz_ * 1.5)
    fl = _lr.uniform(0.15, 0.20)
    ex, ez = 0.058 * q * math.cos(a), max(-0.022, 0.034 * q * math.sin(a))
    pts = [up_, (cx_, TY, 0.030 + cz_), (ex * 0.6, TY - fl * 0.5, 0.030 + ez * 0.6), (ex * 1.15, TY - fl, 0.032 + ez)]
    _, at = stem('lav_stem', pts, 0.0011, M['lav_stem'], lv, 4)
    for t in (0.72, 0.765, 0.81, 0.855, 0.90, 0.945, 0.99):  # 花穂
        c_ = at(t)
        for k in range(5):
            b = k * 1.257 + t * 40
            bl_.append((c_, (math.cos(b), -1.0, math.sin(b)), (math.cos(b), 0.5, math.sin(b)), _lr.uniform(0.010, 0.014), 0.0062, 0.05))
petals('lav_bloom', bl_, M['lav_dry'], lv, tiny=True)
