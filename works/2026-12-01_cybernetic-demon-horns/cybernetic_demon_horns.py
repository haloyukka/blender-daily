"""
Blender制作日記 2026-12-01 : サイバネティックな悪魔の角 (Cybernetic Demon Horns)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_demon_horns.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 暗い金属のヘッドバンドに、赤い光沢の角を2本付けた架空のサイバー装備
  - 角は3次ベジェ曲線を弧長で等分し、平行移動フレーム（parallel transport）で
    ねじれずに断面を掃引したチューブ。根元から先端へ半径を細らせて尖らせる
  - 角を6つの節（装甲プレート）に分け、節の根元を少し太らせて重なった殻に見せる
  - 節のすき間に暗い金属の芯と赤く光るリング、節の前面に光るライン、背面にケーブル
  - 根元は六角ボルト付きのソケットでバンドに固定
  - 暗いホリゾント、ストリップライトで光沢の輪郭を拾う
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import sys
from mathutils import Vector, Matrix

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
HORN_DARK = (0.10, 0.004, 0.008, 1.0)   # 角の根元の色（暗い赤）
HORN_COLOR = (0.62, 0.012, 0.025, 1.0)  # 角の中ほどの色（赤）
HORN_TIP = (0.85, 0.06, 0.07, 1.0)      # 角の先端の色（明るい赤）
HORN_ROUGH = 0.22                       # 角の粗さ（上にコートが乗る）
METAL_COLOR = (0.08, 0.085, 0.10, 1.0)  # 関節・ソケット・バンドの金属色（ガンメタル）
GLOW_COLOR = (1.0, 0.06, 0.12, 1.0)     # 発光色（赤）
GLOW_STRENGTH = 8.0                     # 発光の強さ
CAVITY = 0.6                            # 溝の奥の汚れの濃さ
HORN_LENGTH_SCALE = 1.0                 # 角の長さの倍率
HORN_RADIUS = 0.42                      # 角の根元の半径
HORN_SEGMENTS = 6                       # 角の節の数
SEGMENT_FLARE = 0.16                    # 節の根元の膨らみ（0で段差なし）
GROWTH_RINGS = 70.0                     # 角の表面の細かい輪の本数
BAND_RADIUS = 1.9                       # ヘッドバンドの半径
FLOOR_COLOR = (0.035, 0.035, 0.042, 1.0)  # 床・背景の色
FSTOP = 4.0                             # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)               # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                       # True で120フレームの回転アニメ

# 角の中心線（ローカル座標：+Z がソケットの向き、+X が外側、+Y が後ろ）
HORN_CTRL = [(0.0, 0.0, 0.0), (0.1, 0.05, 1.15), (1.3, 0.25, 1.75), (0.35, -0.3, 3.2)]


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.curves,
                 bpy.data.lights, bpy.data.cameras):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)


def set_input(node, names, value):
    """Blenderのバージョン差でソケット名が違うものに対応"""
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return node.inputs[n]
    return None


def link_obj(ob):
    bpy.context.collection.objects.link(ob)
    return ob


def make_obj(name, bm, mat, parent=None, bevel=0.0, segments=2, smooth=True, angle=40):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    me.materials.append(mat)
    ob = link_obj(bpy.data.objects.new(name, me))
    if parent:
        ob.parent = parent
    if bevel > 0:
        md = ob.modifiers.new("Bevel", "BEVEL")
        md.width = bevel
        md.segments = segments
        md.limit_method = "ANGLE"
        md.angle_limit = math.radians(angle)
        md.harden_normals = False
    if smooth and hasattr(me, "set_sharp_from_angle"):
        me.set_sharp_from_angle(angle=math.radians(50))
    return ob


def bezier(ctrl, t):
    p0, p1, p2, p3 = [Vector(c) for c in ctrl]
    u = 1 - t
    return p0 * u ** 3 + p1 * 3 * u * u * t + p2 * 3 * u * t * t + p3 * t ** 3


def resample_by_length(fn, n, dense=3000):
    """曲線 fn(t) を弧長で n 等分した点列"""
    pts = [fn(i / dense) for i in range(dense + 1)]
    acc = [0.0]
    for a, b in zip(pts, pts[1:]):
        acc.append(acc[-1] + (b - a).length)
    total = acc[-1]
    out, j = [], 0
    for i in range(n + 1):
        s = total * i / n
        while j < dense - 1 and acc[j + 1] < s:
            j += 1
        f = (s - acc[j]) / max(acc[j + 1] - acc[j], 1e-9)
        out.append(pts[j].lerp(pts[j + 1], f))
    return out, total


def transport_frames(pts, n0):
    """平行移動フレーム：接線 T と、ねじれない法線 N・従法線 B"""
    T = []
    for i in range(len(pts)):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, len(pts) - 1)]
        T.append((b - a).normalized())
    N = [(n0 - T[0] * n0.dot(T[0])).normalized()]
    for i in range(1, len(pts)):
        ax = T[i - 1].cross(T[i])
        if ax.length < 1e-8:
            N.append(N[-1].copy())
            continue
        ang = T[i - 1].angle(T[i])
        N.append((Matrix.Rotation(ang, 3, ax.normalized()) @ N[-1]).normalized())
    B = [t.cross(n) for t, n in zip(T, N)]
    return T, N, B


def sweep(bm, C, T, N, B, i0, i1, radius_fn, ring=40, cap0=True, cap1=True, tlayer=None, tvals=None):
    """中心線 C[i0..i1] に沿って断面を掃引。radius_fn(i, theta) が半径"""
    rings = []
    for i in range(i0, i1 + 1):
        r = []
        for k in range(ring):
            th = math.tau * k / ring
            rad = radius_fn(i, th)
            d = N[i] * math.cos(th) + B[i] * math.sin(th)
            v = bm.verts.new(C[i] + d * rad)
            if tlayer is not None:
                v[tlayer] = tvals[i]
            r.append(v)
        rings.append(r)
    for a, b in zip(rings, rings[1:]):
        for k in range(ring):
            j = (k + 1) % ring
            bm.faces.new((a[k], a[j], b[j], b[k]))
    if cap0:
        bm.faces.new(rings[0][::-1])
    if cap1 and radius_fn(i1, 0) > 1e-4:
        bm.faces.new(rings[-1])
    elif cap1:
        tip = bm.verts.new(C[i1] + T[i1] * 0.004)
        if tlayer is not None:
            tip[tlayer] = 1.0
        for k in range(ring):
            bm.faces.new((rings[-1][k], rings[-1][(k + 1) % ring], tip))


def tube_through(bm, pts, radius, ring=12):
    """点列を通る一定半径のチューブ（ケーブル用）"""
    T, N, B = transport_frames(pts, Vector((0, 0, 1)) if abs(pts[1].z - pts[0].z) < 0.9 * (pts[1] - pts[0]).length else Vector((1, 0, 0)))
    sweep(bm, pts, T, N, B, 0, len(pts) - 1, lambda i, th: radius, ring=ring)


def add_cyl_axis(bm, p0, p1, r, n=24):
    p0, p1 = Vector(p0), Vector(p1)
    ax = (p1 - p0).normalized()
    up = Vector((0, 0, 1)) if abs(ax.z) < 0.9 else Vector((1, 0, 0))
    u = ax.cross(up).normalized()
    v = ax.cross(u)
    a = [bm.verts.new(p0 + (u * math.cos(t) + v * math.sin(t)) * r) for t in (math.tau * i / n for i in range(n))]
    b = [bm.verts.new(p1 + (u * math.cos(t) + v * math.sin(t)) * r) for t in (math.tau * i / n for i in range(n))]
    fs = [bm.faces.new(a[::-1]), bm.faces.new(b)]
    for i in range(n):
        j = (i + 1) % n
        fs.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    bmesh.ops.recalc_face_normals(bm, faces=fs)


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, metallic, rough, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = color
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = rough
    set_input(b, ["Coat Weight", "Clearcoat"], coat)
    set_input(b, ["Coat Roughness", "Clearcoat Roughness"], 0.04)
    return m


def horn_material():
    """根元→先端のグラデーション（属性 t）＋細かい輪のバンプ＋クリアコート"""
    m = principled("Horn", HORN_COLOR, 0.0, HORN_ROUGH, coat=1.0)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "t"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, HORN_DARK
    el[1].position, el[1].color = 1.0, HORN_TIP
    mid = el.new(0.55)
    mid.color = HORN_COLOR
    nt.links.new(attr.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    # 薄く透ける感じ（サブサーフェス）
    set_input(b, ["Subsurface Weight", "Subsurface"], 0.15)
    set_input(b, ["Subsurface Radius"], (0.4, 0.05, 0.05))
    # 細かい輪：t * 本数 → sin → バンプ
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = GROWTH_RINGS * math.tau
    sn = nt.nodes.new("ShaderNodeMath")
    sn.operation = "SINE"
    nt.links.new(attr.outputs["Fac"], mul.inputs[0])
    nt.links.new(mul.outputs[0], sn.inputs[0])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.06
    bump.inputs["Distance"].default_value = 0.01
    nt.links.new(sn.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def metal_material(name, color, rough):
    """ガンメタル：粗さのムラ＋溝の奥をAOで暗く＋角をBevelノードで丸める"""
    m = principled(name, color, 1.0, rough)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 6.0
    set_input(noise, ["Detail"], 8.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = rough * 0.6
    mr.inputs["To Max"].default_value = rough * 1.5
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.only_local = True
    ao.inputs["Distance"].default_value = 0.08
    mr2 = nt.nodes.new("ShaderNodeMapRange")
    mr2.inputs["To Min"].default_value = 1.0 - CAVITY
    nt.links.new(ao.outputs["AO"], mr2.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    mix.inputs[6].default_value = color
    nt.links.new(mr2.outputs["Result"], mix.inputs[7])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    bev = nt.nodes.new("ShaderNodeBevel")
    bev.inputs["Radius"].default_value = 0.01
    bev.samples = 4
    nt.links.new(bev.outputs["Normal"], b.inputs["Normal"])
    return m


def glow_material():
    m = bpy.data.materials.new("Glow")
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = GLOW_COLOR
    set_input(b, ["Emission Color", "Emission"], GLOW_COLOR)
    set_input(b, ["Emission Strength"], GLOW_STRENGTH)
    b.inputs["Roughness"].default_value = 0.3
    return m


def floor_material():
    return principled("Floor", FLOOR_COLOR, 0.0, 0.32)


# ---------------------------------------------------------------
# 角
# ---------------------------------------------------------------
def build_horn(name, frame, side, M, parent):
    """frame=(origin, X外側, Y後ろ, Z上) のワールド座標系に角を作る。side=±1 で左右反転"""
    o, X, Y, Z = frame
    ctrl = [(c[0] * side, c[1], c[2]) for c in HORN_CTRL]

    def to_world(p):
        p = p * HORN_LENGTH_SCALE
        return o + X * p.x + Y * p.y + Z * p.z

    n = 600
    C, length = resample_by_length(lambda t: to_world(bezier(ctrl, t)), n)
    T, N, B = transport_frames(C, X * side)
    tv = [i / n for i in range(n + 1)]
    R0 = HORN_RADIUS

    def base_r(i):
        t = tv[i]
        return R0 * (1 - t) ** 0.9

    # カメラ側（-Y）を向いた外向き方向：前面のライン用
    def front_dir(i):
        d = Vector((0, -1, 0.15))
        d = d - T[i] * d.dot(T[i])
        return d.normalized()

    # 節の境目（先に行くほど短く）
    K = HORN_SEGMENTS
    w = [0.82 ** k for k in range(K)]
    acc, bnd = 0.0, [0.0]
    for x in w:
        acc += x
        bnd.append(acc / sum(w))
    bnd[-1] = 1.0
    gap = 0.011
    idx = lambda t: max(0, min(n, int(round(t * n))))

    # ---- 殻（節） ----
    bm = bmesh.new()
    tl = bm.verts.layers.float.new("t")
    for k in range(K):
        t0 = bnd[k] + (gap if k > 0 else 0.0)
        t1 = bnd[k + 1] - (gap if k < K - 1 else 0.0)
        i0, i1 = idx(t0), idx(t1)
        span = max(t1 - t0, 1e-6)

        def rf(i, th, t0=t0, span=span, last=(k == K - 1)):
            u = (tv[i] - t0) / span
            flare = 1 + SEGMENT_FLARE * math.exp(-u * 7.0)
            lip = 1.0 if last else (0.94 + 0.06 * min(1.0, (1 - u) * 18))  # 節の終わりをすぼめる
            keel = 1 + 0.07 * max(0.0, math.cos(th)) ** 6                  # 外側の稜線
            return base_r(i) * flare * lip * keel

        sweep(bm, C, T, N, B, i0, i1, rf, ring=48, tlayer=tl, tvals=tv)
    shell = make_obj(name + "_Shell", bm, M["horn"], parent, bevel=0.01, segments=2, angle=50)

    # ---- 関節：金属の芯と光るリング ----
    bm = bmesh.new()
    bmg = bmesh.new()
    for k in range(1, K):
        tb = bnd[k]
        sweep(bm, C, T, N, B, idx(tb - gap * 2.2), idx(tb + gap * 2.2),
              lambda i, th: base_r(i) * 0.9, ring=40)
        sweep(bmg, C, T, N, B, idx(tb - gap * 0.45), idx(tb + gap * 0.45),
              lambda i, th: base_r(i) * 0.97, ring=40)
    make_obj(name + "_Joints", bm, M["metal"], parent, bevel=0.006, angle=40)

    # ---- 前面の光るライン（節ごと） ----
    for k in range(K - 1):
        t0, t1 = bnd[k] + 0.03, bnd[k + 1] - 0.035
        pts = []
        for j in range(25):
            i = idx(t0 + (t1 - t0) * j / 24)
            u = (tv[i] - (bnd[k] + gap)) / (bnd[k + 1] - bnd[k] - 2 * gap)
            r = base_r(i) * (1 + SEGMENT_FLARE * math.exp(-u * 7.0))
            pts.append(C[i] + front_dir(i) * (r * 0.985))
        tube_through(bmg, pts, 0.016 * (1 - bnd[k]) + 0.006)
    make_obj(name + "_Glow", bmg, M["glow"], parent)

    # ---- ソケット（根元） ----
    bm = bmesh.new()
    ax0 = C[0] - T[0] * 0.12
    add_cyl_axis(bm, ax0, C[0] + T[0] * 0.22, R0 * 1.45, n=6)          # 六角の台座
    add_cyl_axis(bm, C[0] + T[0] * 0.2, C[0] + T[0] * 0.34, R0 * 1.3, n=40)
    for a in range(6):
        th = math.tau * (a + 0.5) / 6
        d = N[0] * math.cos(th) + B[0] * math.sin(th)
        p = C[0] + d * R0 * 1.26 + T[0] * 0.22
        add_cyl_axis(bm, p, p + T[0] * 0.05, 0.045, n=6)              # ボルト
    make_obj(name + "_Socket", bm, M["metal"], parent, bevel=0.012, angle=40)
    bm = bmesh.new()
    add_cyl_axis(bm, C[0] + T[0] * 0.155, C[0] + T[0] * 0.19, R0 * 1.465, n=48)
    make_obj(name + "_SocketGlow", bm, M["glow"], parent)

    # ---- 背面のケーブル（ソケットから2節目へ） ----
    bm = bmesh.new()
    for off in (-0.45, 0.45):
        pts = []
        for j in range(31):
            t = 0.02 + (bnd[2] - 0.06) * j / 30
            i = idx(t)
            back = (B[i] * math.cos(off) * 0 + (Y - T[i] * Y.dot(T[i])).normalized())
            side_v = T[i].cross(back).normalized()
            dirv = (back * math.cos(off) + side_v * math.sin(off)).normalized()
            lift = 0.07 * math.sin(math.pi * j / 30) + 0.03
            pts.append(C[i] + dirv * (base_r(i) * (1 + SEGMENT_FLARE) + lift))
        tube_through(bm, pts, 0.03)
    make_obj(name + "_Cables", bm, M["rubber"], parent)
    return shell


# ---------------------------------------------------------------
# ヘッドバンド
# ---------------------------------------------------------------
def band_point(a, R, cz):
    return Vector((R * math.cos(a), 0.0, cz + R * math.sin(a)))


def build_band(M, parent, cz):
    R = BAND_RADIUS
    hw, ht = 0.3, 0.085            # 半分の幅（Y）・半分の厚み（半径方向）
    a0, a1 = math.radians(12), math.radians(168)
    n = 120
    prof = [(-ht, -hw), (ht, -hw), (ht, hw), (-ht, hw)]
    bm = bmesh.new()
    rings = []
    for i in range(n + 1):
        a = a0 + (a1 - a0) * i / n
        rad = Vector((math.cos(a), 0, math.sin(a)))
        c = band_point(a, R, cz)
        rings.append([bm.verts.new(c + rad * dr + Vector((0, dy, 0))) for dr, dy in prof])
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(4):
            j = (k + 1) % 4
            bm.faces.new((r0[k], r0[j], r1[j], r1[k]))
    bm.faces.new(rings[0])
    bm.faces.new(rings[-1][::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    make_obj("Band", bm, M["metal"], parent, bevel=0.03, segments=3, angle=30)

    # 前面の溝に光るライン・ボルト・両端のパッド
    bmg = bmesh.new()
    pts = [band_point(a0 + 0.12 + (a1 - a0 - 0.24) * i / 80, R, cz) + Vector((0, -hw - 0.004, 0)) for i in range(81)]
    T, N, B = transport_frames(pts, Vector((0, -1, 0)))
    sweep(bmg, pts, T, N, B, 0, 80, lambda i, th: 0.018, ring=10)
    make_obj("BandGlow", bmg, M["glow"], parent)
    bm = bmesh.new()
    for deg in (30, 45, 90, 135, 150):
        p = band_point(math.radians(deg), R, cz)
        rad = Vector((math.cos(math.radians(deg)), 0, math.sin(math.radians(deg))))
        for s in (-1, 1):
            q = p + rad * s * 0.045 + Vector((0, -hw, 0))
            add_cyl_axis(bm, q, q + Vector((0, -0.03, 0)), 0.032, n=6)
    for a in (a0, a1):
        p = band_point(a, R, cz)
        add_cyl_axis(bm, p + Vector((0, -hw - 0.06, 0)), p + Vector((0, hw + 0.06, 0)), 0.2, n=32)
    make_obj("BandParts", bm, M["metal"], parent, bevel=0.015, angle=40)
    bm = bmesh.new()
    for a in (a0, a1):
        p = band_point(a, R, cz)
        add_cyl_axis(bm, p + Vector((0, -hw - 0.075, 0)), p + Vector((0, -hw - 0.06, 0)), 0.12, n=32)
    make_obj("PadGlow", bm, M["glow"], parent)


def build_headpiece():
    root = link_obj(bpy.data.objects.new("Headpiece", None))
    M = {
        "horn": horn_material(),
        "metal": metal_material("Gunmetal", METAL_COLOR, 0.28),
        "rubber": principled("Rubber", (0.01, 0.01, 0.012, 1), 0.0, 0.5),
        "glow": glow_material(),
    }
    # 両端のパッド（半径0.2）が床に接する高さ
    a0 = math.radians(12)
    cz = 0.2 - BAND_RADIUS * math.sin(a0)
    build_band(M, root, cz)
    for side, deg in ((1, 62), (-1, 118)):
        a = math.radians(deg)
        rad = Vector((math.cos(a), 0, math.sin(a)))
        o = band_point(a, BAND_RADIUS, cz) + rad * 0.05
        Z = (rad * 0.5 + Vector((0, 0, 1)) * 0.5).normalized()
        Yv = Vector((0, 1, 0))
        X = Yv.cross(Z).normalized() * (-1)   # +X 方向（右）
        X = X if X.x > 0 else -X
        build_horn("Horn_R" if side > 0 else "Horn_L", (o, X, Yv, Z), side, M, root)
    return root


# ---------------------------------------------------------------
# ステージ・ライト・カメラ
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -16 + t * 2 * 22, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 6 + math.sin(a) * 6, 6 - math.cos(a) * 6
        prof.append((y, z))
    prof.append((12, 20))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-20, 20)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    me = bpy.data.meshes.new("Backdrop")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(floor_material())
    return link_obj(bpy.data.objects.new("Backdrop", me))


def build_lights_camera(target_loc):
    def area(name, loc, energy, size, color=(1, 1, 1), size_y=None):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        if size_y:
            ld.shape = "RECTANGLE"
            ld.size, ld.size_y = size, size_y
        else:
            ld.size = size
        ld.color = color
        lo = link_obj(bpy.data.objects.new(name, ld))
        lo.location = loc
        lo.visible_camera = False  # ライト自体は写さない
        d = Vector(target_loc) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    t = Vector(target_loc)
    area("Key", t + Vector((-5.0, -6.0, 4.0)), 900, 3.0, (1.0, 0.97, 0.95))
    area("StripL", t + Vector((-5.5, 3.0, 1.0)), 700, 0.35, (0.85, 0.9, 1.0), size_y=9.0)
    area("StripR", t + Vector((5.5, 2.5, 1.0)), 700, 0.35, (1.0, 0.55, 0.55), size_y=9.0)
    area("Top", t + Vector((0.0, 1.0, 7.0)), 300, 5.0, (0.95, 0.95, 1.0))
    area("Fill", t + Vector((4.0, -7.0, 1.5)), 120, 6.0)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 70
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = t + Vector((-3.0, -13.5, 1.2))
    tcn = cam.constraints.new("TRACK_TO")
    tcn.target = target
    tcn.track_axis = "TRACK_NEGATIVE_Z"
    tcn.up_axis = "UP_Y"
    bpy.context.scene.camera = cam

    if TURNTABLE:
        pivot = link_obj(bpy.data.objects.new("Pivot", None))
        pivot.location = target.location
        cam.parent = pivot
        cam.location = Vector(cam.location) - Vector(pivot.location)
        sc = bpy.context.scene
        sc.frame_start, sc.frame_end = 1, 120
        pivot.keyframe_insert("rotation_euler", frame=1)
        pivot.rotation_euler = (0, 0, math.tau)
        pivot.keyframe_insert("rotation_euler", frame=121)
        for fc in getattr(pivot.animation_data.action, "fcurves", []):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 8
    sc.render.resolution_x, sc.render.resolution_y = RESOLUTION
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = FLOOR_COLOR
    bg.inputs["Strength"].default_value = 0.25


# ---------------------------------------------------------------
def main():
    clear_scene()
    build_headpiece()
    build_stage()
    bpy.context.view_layer.update()
    build_lights_camera((0.0, 0.0, 2.65))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    sc = bpy.context.scene
    if "--res" in argv:
        i = argv.index("--res")
        sc.render.resolution_x, sc.render.resolution_y = int(argv[i + 1]), int(argv[i + 2])
    if "--samples" in argv:
        sc.cycles.samples = int(argv[argv.index("--samples") + 1])
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        sc.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
