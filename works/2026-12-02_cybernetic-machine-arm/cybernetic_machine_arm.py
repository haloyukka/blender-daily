"""
Blender制作日記 2026-12-02 : サイバネティック・マシンアーム (Cybernetic Machine Arm)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_machine_arm.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 人の背中の脊髄に沿って装備する4本の分節アーム（背骨のような節の連なり）。架空のオリジナル造形
  - 背骨に沿って椎骨フレーム（白いブロック＋黒い棘突起）を縦に並べ、肩甲骨の下と腰の2か所に
    ハブ（左右のソケット）を置いて、そこから4本のアームが生える。ハーネスのベルトで体に固定
  - 4本のアームは ARM_LENGTH で同じ長さに揃える（制御点の形はそのまま、全体を拡縮して合わせる）
  - 各アームは制御点を通るカーブ（Catmull-Rom）を弧長で等分し、1節ずつ位置と向きを計算して置く
    （Array+Curveモディファイアのように節が歪まない。先へ行くほど細く短くなる）
  - 節は白いセラミック装甲＋黒いシェブロン（V字）インレイ＋左右のひれ、継ぎ目に黒い球と発光リング
  - 先端は砲身ユニット（上の2本は単砲身、下の2本は双砲身）
  - 背中側から見る構図。体は顔のないマネキン（装備を見せるための土台）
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
ARMOR_COLOR = (0.80, 0.82, 0.86, 1.0)    # 白い装甲の色
ARMOR_ROUGH = 0.30                       # 装甲の粗さ（小さいほどツヤ）
DARK_COLOR = (0.030, 0.034, 0.042, 1.0)  # 黒い金属（インレイ・球・砲身）の色
DARK_ROUGH = 0.34                        # 黒い金属の粗さ
GLOW_COLOR = (0.10, 0.75, 1.0, 1.0)      # 発光色（シアン）
GLOW_STRENGTH = 14.0                     # 発光の強さ（上げすぎると白く飛ぶ）
CAVITY = 0.55                            # 溝の奥の汚れの濃さ
BODY_COLOR = (0.07, 0.08, 0.10, 1.0)     # マネキンの色
FLOOR_COLOR = (0.030, 0.038, 0.052, 1)   # 床・背景の色
ARM_BASE_RADIUS = 0.36                   # アーム根元の太さ
ARM_TIP_RADIUS = 0.17                    # アーム先端の太さ
ARM_LENGTH = 12.0                        # 4本のアームの長さ（全部同じ）
SEGMENT_RATIO = 1.65                     # 節の長さ／半径
GUN_SCALE = 1.4                         # 先端の砲身の大きさ
FSTOP = 5.6                              # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ

# アームの制御点（1ユニット = 10cm。+Zが上、-Yがカメラ側＝背中側）
# 長さは ARM_LENGTH に自動で揃えるので、ここは形だけ決めればよい
ARMS = {
    "UR": dict(ctrl=[(1.0, -1.45, 5.4), (1.8, -1.8, 7.4), (2.2, -1.9, 10.0), (3.4, -1.7, 11.8),
                     (4.6, -1.4, 11.0), (4.5, -1.1, 9.2)], tip="single"),
    "UL": dict(ctrl=[(-1.0, -1.45, 5.4), (-1.8, -1.8, 7.6), (-2.4, -1.9, 10.2), (-3.6, -1.7, 11.6),
                     (-4.6, -1.4, 10.6), (-4.5, -1.1, 8.8)], tip="single"),
    "LR": dict(ctrl=[(1.0, -1.3, 2.9), (2.8, -2.1, 3.8), (4.6, -2.3, 2.8), (6.0, -2.4, 4.4),
                     (6.4, -2.3, 6.8), (6.2, -2.2, 9.0)], tip="twin"),
    "LL": dict(ctrl=[(-1.0, -1.3, 2.9), (-2.8, -2.1, 3.6), (-4.6, -2.3, 2.6), (-6.0, -2.4, 4.2),
                     (-6.4, -2.3, 6.6), (-6.2, -2.2, 8.8)], tip="twin"),
}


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


def fmat(a, b, c, p=(0, 0, 0)):
    """列ベクトル a,b,c（ローカルX,Y,Z）と原点 p から4x4行列"""
    return Matrix(((a[0], b[0], c[0], p[0]), (a[1], b[1], c[1], p[1]),
                   (a[2], b[2], c[2], p[2]), (0, 0, 0, 1)))


def add_cyl_m(bm, r0, r1, z0, z1, M, n=20, caps=True):
    """ローカルZ方向の円柱（半径 r0→r1）を、行列 M で変換して追加"""
    ring0 = [bm.verts.new(M @ Vector((r0 * math.cos(t), r0 * math.sin(t), z0)))
             for t in [i / n * math.tau for i in range(n)]]
    ring1 = [bm.verts.new(M @ Vector((r1 * math.cos(t), r1 * math.sin(t), z1)))
             for t in [i / n * math.tau for i in range(n)]]
    if caps:
        bm.faces.new(ring0[::-1])
        bm.faces.new(ring1)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))


def add_prism_m(bm, pts, z0, z1, M):
    """ローカルXY平面の輪郭 pts を Z方向 z0→z1 に押し出し、行列 M で変換して追加"""
    a = [bm.verts.new(M @ Vector((x, y, z0))) for x, y in pts]
    b = [bm.verts.new(M @ Vector((x, y, z1))) for x, y in pts]
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))


def add_box_m(bm, c, s, M=None):
    """中心 c・寸法 s=(sx,sy,sz) の箱。M があればローカル→ワールド変換"""
    x, y, z = c
    hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
    pts = [(x - hx, y - hy), (x + hx, y - hy), (x + hx, y + hy), (x - hx, y + hy)]
    add_prism_m(bm, pts, z - hz, z + hz, M or Matrix.Identity(4))


def add_sphere_m(bm, r, M, u=18, v=10):
    rows = []
    for j in range(1, v):
        phi = math.pi * j / v
        rows.append([bm.verts.new(M @ Vector((r * math.sin(phi) * math.cos(t),
                                              r * math.sin(phi) * math.sin(t),
                                              r * math.cos(phi))))
                     for t in [i / u * math.tau for i in range(u)]])
    top = bm.verts.new(M @ Vector((0, 0, r)))
    bot = bm.verts.new(M @ Vector((0, 0, -r)))
    for i in range(u):
        j = (i + 1) % u
        bm.faces.new((top, rows[0][j], rows[0][i]))
        bm.faces.new((bot, rows[-1][i], rows[-1][j]))
    for k in range(len(rows) - 1):
        for i in range(u):
            j = (i + 1) % u
            bm.faces.new((rows[k][i], rows[k][j], rows[k + 1][j], rows[k + 1][i]))


def make_obj(name, bm, mat, bevel=0.0, segments=2):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    ob = link_obj(bpy.data.objects.new(name, me))
    if bevel > 0:
        md = ob.modifiers.new("Bevel", "BEVEL")
        md.width = bevel
        md.segments = segments
        md.limit_method = "ANGLE"
        md.angle_limit = math.radians(35)
        md.harden_normals = True
    return ob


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
    return m


def cavity_and_bevel(nt, b, color, radius=0.012):
    """溝の奥をAOで暗くし、角はBevelノードで丸めて光を拾わせる（Cycles）"""
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.only_local = True
    ao.inputs["Distance"].default_value = 0.12
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 1.0 - CAVITY
    mr.inputs["To Max"].default_value = 1.0
    nt.links.new(ao.outputs["AO"], mr.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    mix.inputs[6].default_value = color
    nt.links.new(mr.outputs["Result"], mix.inputs[7])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    bev = nt.nodes.new("ShaderNodeBevel")
    bev.inputs["Radius"].default_value = radius
    bev.samples = 4
    nt.links.new(bev.outputs["Normal"], b.inputs["Normal"])


def armor_material():
    m = principled("Armor", ARMOR_COLOR, 0.0, ARMOR_ROUGH, coat=0.6)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    cavity_and_bevel(nt, b, ARMOR_COLOR)
    return m


def dark_material():
    m = principled("DarkMetal", DARK_COLOR, 1.0, DARK_ROUGH)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    cavity_and_bevel(nt, b, DARK_COLOR)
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


def body_material():
    return principled("Mannequin", BODY_COLOR, 0.0, 0.55, coat=0.2)


def floor_material():
    return principled("Floor", FLOOR_COLOR, 0.0, 0.5)


# ---------------------------------------------------------------
# 分節アーム
# ---------------------------------------------------------------
def catmull_path(ctrl, per=40):
    """制御点を通る Catmull-Rom 曲線の折れ線"""
    P = [Vector(c) for c in ctrl]
    P = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
    pts = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(per):
            t = k / per
            pts.append(0.5 * ((2 * p1) + (-p0 + p2) * t +
                              (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t +
                              (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    pts.append(P[-2])
    return pts


class Path:
    """折れ線に沿った位置・接線・向き（回転最小フレーム）を弧長で引く"""

    def __init__(self, pts, up_hint=(0, -1, 0)):
        self.pts = pts
        self.cum = [0.0]
        for i in range(1, len(pts)):
            self.cum.append(self.cum[-1] + (pts[i] - pts[i - 1]).length)
        self.length = self.cum[-1]
        self.T, self.B = [], []
        b = Vector(up_hint)
        for i in range(len(pts)):
            a, c = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
            t = (c - a).normalized()
            b = b - t * b.dot(t)           # 前のBを新しい接線に直交させる＝ねじれを最小に
            b.normalize()
            self.T.append(t)
            self.B.append(b.copy())

    def at(self, s):
        s = max(0.0, min(self.length, s))
        lo, hi = 0, len(self.cum) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid
        f = (s - self.cum[lo]) / max(self.cum[hi] - self.cum[lo], 1e-9)
        p = self.pts[lo].lerp(self.pts[hi], f)
        t = self.T[lo].lerp(self.T[hi], f).normalized()
        b = self.B[lo].lerp(self.B[hi], f)
        b = (b - t * b.dot(t)).normalized()
        return p, t, b


def fit_length(ctrl):
    """制御点を根元を中心に拡縮して、アームの長さを ARM_LENGTH に揃える（形はそのまま）"""
    k = ARM_LENGTH / Path(catmull_path(ctrl)).length
    base = Vector(ctrl[0])
    return [tuple(base + (Vector(c) - base) * k) for c in ctrl]


def build_arm(name, ctrl, tip, bms):
    white, dark, glow = bms
    path = Path(catmull_path(ctrl))
    total = path.length
    s = ARM_BASE_RADIUS * 0.4
    end_len = total - ARM_TIP_RADIUS * 3.0     # 先端の砲身の取り付け分を残す
    idx = 0
    last = None
    while True:
        u = min(s / end_len, 1.0)
        r = ARM_BASE_RADIUS + (ARM_TIP_RADIUS - ARM_BASE_RADIUS) * (u ** 0.85)
        L = r * SEGMENT_RATIO
        if s + L > end_len:
            break
        p, t, b = path.at(s + L / 2)
        sd = t.cross(b).normalized()          # 側面方向
        # 1節：白い芯（ローカルZ = 接線）
        M = fmat(sd, b, t, p)
        add_cyl_m(white, r * 0.90, r * 0.86, -L * 0.46, L * 0.46, M, n=18)
        # 継ぎ目の黒い球と発光リング（節の前端）
        jp = p + t * (L * 0.5)
        add_sphere_m(dark, r * 0.80, fmat(sd, b, t, jp), u=14, v=8)
        add_cyl_m(glow, r * 0.97, r * 0.97, -0.012, 0.012,
                  fmat(sd, b, t, jp + t * (L * 0.04)), n=18)
        # 黒いシェブロン（V字）のインレイ：±B 面、先端向きの「く」の字
        W, h = r * 0.80, L * 0.46
        chev = [(-W, -h), (0, h * 0.55), (W, -h), (W, -h + L * 0.30),
                (0, h * 0.55 - L * 0.30), (-W, -h + L * 0.30)]
        Mc = fmat(sd, t, b, p)               # ローカルXY = (側面, 接線)、Z = B
        for sign in (1, -1):
            add_prism_m(dark, chev, r * 0.80 * sign, r * 1.00 * sign, Mc)
        # 白い左右のひれ（±側面）：台形の板
        fin = [(r * 0.80, -L * 0.44), (r * 1.50, -L * 0.22), (r * 1.50, L * 0.22), (r * 0.80, L * 0.44)]
        fin_m = [(-x, y) for x, y in fin][::-1]
        add_prism_m(white, fin, -r * 0.26, r * 0.26, Mc)
        add_prism_m(white, fin_m, -r * 0.26, r * 0.26, Mc)
        last = (s + L, r)
        s += L * 1.07
        idx += 1
    # 先端：砲身ユニット
    s_tip = last[0] + last[1] * 0.5
    p, t, b = path.at(s_tip)
    sd = t.cross(b).normalized()
    build_tip(tip, fmat(sd, b, t, p), last[1], bms)
    return path


def build_tip(kind, M, r_end, bms):
    """先端の砲身ユニット（ローカル +Z が前方、+Y が上）"""
    white, dark, glow = bms
    g = GUN_SCALE
    Mg = M @ Matrix.Scale(g, 4)
    add_sphere_m(dark, r_end * 0.95 / g, Mg, u=14, v=8)
    add_cyl_m(white, r_end * 1.25 / g, r_end * 1.25 / g, 0.0, 0.32, Mg, n=18)
    # 本体
    add_box_m(white, (0, 0.04, 0.95), (0.70, 0.60, 1.30), Mg)
    add_box_m(dark, (0.37, 0.02, 0.95), (0.06, 0.36, 0.80), Mg)
    add_box_m(dark, (-0.37, 0.02, 0.95), (0.06, 0.36, 0.80), Mg)
    add_box_m(dark, (0, 0.38, 0.95), (0.22, 0.10, 1.05), Mg)           # 上のレール
    add_box_m(white, (0, 0.50, 0.70), (0.28, 0.20, 0.46), Mg)          # 照準器
    add_box_m(glow, (0, 0.50, 0.94), (0.20, 0.12, 0.03), Mg)           # レンズ
    add_box_m(dark, (0, -0.42, 0.55), (0.24, 0.30, 0.34), Mg)          # 下のグリップ
    add_box_m(glow, (0.372, 0.02, 0.95), (0.02, 0.06, 0.60), Mg)       # 側面の発光スリット
    add_box_m(glow, (-0.372, 0.02, 0.95), (0.02, 0.06, 0.60), Mg)
    if kind == "single":
        add_cyl_m(white, 0.24, 0.22, 1.60, 2.30, Mg, n=20)             # シュラウド
        add_cyl_m(dark, 0.14, 0.14, 1.55, 3.00, Mg, n=18)              # 砲身
        add_cyl_m(glow, 0.19, 0.19, 2.30, 2.36, Mg, n=20)
        add_cyl_m(dark, 0.20, 0.20, 2.80, 3.15, Mg, n=20)              # マズルブレーキ
        add_cyl_m(glow, 0.17, 0.17, 3.15, 3.17, Mg, n=20)
    else:
        for x in (-0.19, 0.19):
            add_cyl_m(white, 0.15, 0.14, 1.60, 2.10, Mg.copy() @ Matrix.Translation((x, 0, 0)), n=18)
            add_cyl_m(dark, 0.085, 0.085, 1.55, 2.70, Mg @ Matrix.Translation((x, 0, 0)), n=16)
            add_cyl_m(glow, 0.115, 0.115, 2.10, 2.15, Mg @ Matrix.Translation((x, 0, 0)), n=18)
            add_cyl_m(dark, 0.125, 0.125, 2.50, 2.78, Mg @ Matrix.Translation((x, 0, 0)), n=18)
            add_cyl_m(glow, 0.10, 0.10, 2.78, 2.80, Mg @ Matrix.Translation((x, 0, 0)), n=18)


# ---------------------------------------------------------------
# マネキン（背中側が -Y）と、背骨に沿った装備フレーム
# ---------------------------------------------------------------
# 断面の輪郭：(高さz, 半幅a(x), 半奥行b(y))
TORSO = [(1.2, 1.90, 1.00), (2.2, 1.70, 0.95), (3.0, 1.58, 0.92), (4.0, 1.78, 1.02),
         (5.0, 2.05, 1.14), (5.8, 2.30, 1.06), (6.4, 2.20, 0.90), (6.7, 1.40, 0.70)]


def torso_ab(z):
    """高さ z での胴の半幅と半奥行（線形補間）"""
    for (z0, a0, b0), (z1, a1, b1) in zip(TORSO, TORSO[1:]):
        if z0 <= z <= z1:
            f = (z - z0) / (z1 - z0)
            return a0 + (a1 - a0) * f, b0 + (b1 - b0) * f
    return TORSO[-1][1], TORSO[-1][2]


def ellipse_ring(bm, z, a, b, n=40):
    return [bm.verts.new((a * math.cos(t), b * math.sin(t), z))
            for t in [i / n * math.tau for i in range(n)]]


def bridge(bm, r0, r1):
    n = len(r0)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((r0[i], r0[j], r1[j], r1[i]))


def build_mannequin(bm):
    rings = []
    for z, a, b in TORSO:
        rings.append(ellipse_ring(bm, z, a, b))
    for r0, r1 in zip(rings, rings[1:]):
        bridge(bm, r0, r1)
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    add_cyl_m(bm, 0.55, 0.50, 6.6, 7.7, Matrix.Translation((0, 0.05, 0)), n=24)         # 首
    add_sphere_m(bm, 1.0, Matrix.Translation((0, 0.15, 8.35)) @ Matrix.Diagonal((0.86, 1.0, 1.08, 1.0)),
                 u=32, v=20)                                                              # 頭


def add_band(bm, z, h, t):
    """胴に巻くハーネスのベルト（高さ h、厚み t の楕円リング）"""
    a, b = torso_ab(z)
    o0, o1 = ellipse_ring(bm, z - h / 2, a + t, b + t), ellipse_ring(bm, z + h / 2, a + t, b + t)
    i0, i1 = ellipse_ring(bm, z - h / 2, a, b), ellipse_ring(bm, z + h / 2, a, b)
    bridge(bm, o0, o1)
    bridge(bm, o1, i1)
    bridge(bm, i0, o0)
    bridge(bm, i1, i0)


def build_spine_rig(bms, chassis, belts):
    white, dark, glow = bms
    z_lo, z_hi = 1.6, 6.3
    n = 14
    # 脊椎に沿った背面のレール（黒）と椎骨ブロック（白）＋棘突起（黒）
    a0, b0 = torso_ab(3.5)
    for i in range(n):
        z = z_lo + (z_hi - z_lo) * i / (n - 1)
        _, b = torso_ab(z)
        yv = -b - 0.20
        w = 0.62 + 0.30 * (1 - i / (n - 1))            # 腰ほど太い椎骨
        add_box_m(white, (0, yv, z), (w, 0.40, 0.27))
        add_box_m(dark, (0, yv - 0.26, z), (0.16, 0.18, 0.20))
        add_box_m(glow, (0, yv - 0.357, z), (0.07, 0.02, 0.06))
        add_box_m(dark, (0, yv + 0.02, z + 0.17), (w * 0.62, 0.30, 0.06))   # 椎間板
    for sx in (-1, 1):                                       # 左右のサイドレール
        pts = [(z_lo + (z_hi - z_lo) * k / 6) for k in range(7)]
        for za, zb in zip(pts, pts[1:]):
            zm = (za + zb) / 2
            _, b = torso_ab(zm)
            add_box_m(dark, (sx * 0.68, -b - 0.12, zm), (0.09, 0.26, zb - za + 0.02))
    # ハーネスのベルト（胸・腰）と発光ライン
    for z in (5.4, 2.9):
        add_band(belts, z, 0.55, 0.06)
    # ハブ：椎骨に固定した板と左右のソケット
    for z in (5.4, 2.9):
        _, b = torso_ab(z)
        yh = -b - 0.34
        add_box_m(chassis, (0, yh, z), (2.5, 0.30, 1.05))
        add_box_m(glow, (0, yh - 0.17, z), (1.05, 0.03, 0.07))
        for sx in (-1, 1):
            c = (sx * 1.0, yh - 0.12, z)
            add_sphere_m(dark, 0.52, Matrix.Translation(c), u=20, v=12)
            M = fmat((0, 1, 0), (0, 0, 1), (sx, 0, 0), c)
            add_cyl_m(white, 0.60, 0.60, -0.08, 0.08, M, n=24)
            add_cyl_m(glow, 0.56, 0.56, 0.085, 0.105, M, n=24)
    # 台座：胸像の下の短い支柱と円盤
    add_cyl_m(dark, 1.25, 1.35, 0.30, 1.20, Matrix.Translation((0, 0.0, 0)), n=40)
    add_cyl_m(white, 3.0, 3.2, 0.0, 0.30, Matrix.Translation((0, 0.0, 0)), n=56)
    add_cyl_m(glow, 2.6, 2.6, 0.30, 0.33, Matrix.Translation((0, 0.0, 0)), n=56, caps=False)


# ---------------------------------------------------------------
# ステージ・ライト・カメラ・レンダー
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
    prof.append((12, 24))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-24, 24)]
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
    area("Key", t + Vector((-9.0, -11.0, 9.0)), 4500, 5.0, (1.0, 0.98, 0.96))
    area("TopStrip", t + Vector((0.0, -2.0, 11.0)), 1800, 14.0, (0.92, 0.96, 1.0), size_y=0.6)
    area("RimR", t + Vector((11.0, 6.0, 2.0)), 3600, 0.8, (0.7, 0.88, 1.0), size_y=12.0)
    area("RimL", t + Vector((-11.0, 6.0, 2.0)), 3000, 0.8, (0.7, 0.88, 1.0), size_y=12.0)
    area("Fill", t + Vector((5.0, -12.0, 1.0)), 700, 8.0)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 85
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = t + Vector((-6.0, -48.0, 1.5))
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
    sc.cycles.device = "CPU"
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
    m_white, m_dark, m_glow = armor_material(), dark_material(), glow_material()
    bw, bd, bg, bc, bb, bt = (bmesh.new() for _ in range(6))
    bms = (bw, bd, bg)
    build_mannequin(bb)
    build_spine_rig(bms, bc, bt)
    for name, a in ARMS.items():
        build_arm(name, fit_length(a["ctrl"]), a["tip"], bms)
    make_obj("ArmorWhite", bw, m_white, bevel=0.012)
    make_obj("DarkMetal", bd, m_dark, bevel=0.010)
    make_obj("GlowParts", bg, m_glow)
    make_obj("Chassis", bc, m_white, bevel=0.07, segments=4)
    make_obj("Mannequin", bb, body_material())
    make_obj("Belts", bt, m_dark, bevel=0.012)
    build_stage()
    bpy.context.view_layer.update()
    build_lights_camera((0.0, -0.8, 6.9))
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
