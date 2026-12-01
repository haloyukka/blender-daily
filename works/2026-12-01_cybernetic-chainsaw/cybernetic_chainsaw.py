"""
Blender制作日記 2026-12-01 : サイバネティック・チェーンソー (Cybernetic Chainsaw)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_chainsaw.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 長いガイドバーと大きなサメのヒレ型の刃を持つ、架空のSF風チェーンソー（実在製品の再現ではない）
  - チェーンの刃は、ガイドバーの楕円トラック（直線＋半円）を弧長で等分し、1枚ずつ接線・法線に合わせて配置
    （Array＋Curve モディファイアだと刃が曲がって歪むため）
  - 本体は側面プロファイルを押し出してベベル。紺の外装パネル・放熱スリット・クラッチカバー
  - シアンに光るライン・リング・コアでサイバネティックな雰囲気
  - 明るいホリゾントの床に寝かせ、真上寄りのカメラで対角線に構図
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import sys
from mathutils import Vector

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
STEEL_COLOR = (0.46, 0.51, 0.62, 1.0)   # ガイドバー・刃の金属色（青みの銀）
STEEL_ROUGH = 0.26                      # 金属の粗さ
PANEL_COLOR = (0.012, 0.025, 0.075, 1)  # 外装パネル（紺）
GRIP_COLOR = (0.012, 0.014, 0.022, 1)   # ハンドル（ゴム）
GLOW_COLOR = (0.05, 0.62, 1.0, 1.0)     # 発光色（シアン）
GLOW_STRENGTH = 12.0                    # 発光の強さ
CAVITY = 0.65                           # 溝の奥の汚れの濃さ
BRUSH_STRENGTH = 0.08                   # ヘアラインの凹凸の強さ
HEX_SCALE = 10.0                        # 外装の六角セルの細かさ
BAR_LENGTH = 6.2                        # ガイドバーの長さ（後端の円の中心→先端の円の中心）
BAR_RADIUS = 0.62                       # ガイドバー先端の半径（太さの半分）
TOOTH_PITCH = 0.42                      # 刃の間隔
TOOTH_HEIGHT = 0.42                     # 刃の高さ
SAW_ANGLE = 58.0                        # 床の上での向き（度）
FLOOR_COLOR = (0.62, 0.66, 0.72, 1.0)   # 床・背景の色
FSTOP = 5.6                             # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)               # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                       # True で120フレームの回転アニメ

# 寸法（1ユニット = 10cm）
BAR_X0 = 0.7          # ガイドバー後端の円の中心X
BAR_HALF = 0.035      # ガイドバーの半分の厚み
BODY_HALF = 0.42      # 本体の半分の厚み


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


def arc(cx, cz, r, a0, a1, n=8):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cz + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def stadium(x0, x1, r, n=24):
    """直線＋半円の楕円トラック（XZ）。反時計回り"""
    return arc(x1, 0, r, -90, 90, n)[:-1] + arc(x0, 0, r, 90, 270, n)[:-1]


def add_prism(bm, pts, y0, y1, frame=None):
    """2D輪郭 pts を Y方向 y0→y1 に押し出して bmesh に追加。
    frame=(origin, u, v) なら pts=(u,v) を origin+u*U+v*V に写す"""
    def p3(p, y):
        if frame is None:
            return (p[0], y, p[1])
        o, U, V = frame
        q = o + U * p[0] + V * p[1]
        return (q.x, y, q.y)
    a = [bm.verts.new(p3(p, y0)) for p in pts]
    b = [bm.verts.new(p3(p, y1)) for p in pts]
    fs = [bm.faces.new(a), bm.faces.new(b[::-1])]
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        fs.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    bmesh.ops.recalc_face_normals(bm, faces=fs)


def add_cyl(bm, cx, cz, r, y0, y1, n=32):
    add_prism(bm, arc(cx, cz, r, 0, 360, n)[:-1], y0, y1)


def add_box(bm, x0, x1, y0, y1, z0, z1):
    add_prism(bm, [(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1)


def add_ring(bm, outer, inner, y0, y1):
    """外周 outer と内周 inner（同じ点数）の間を埋めた輪を Y方向に押し出す"""
    n = len(outer)
    o0 = [bm.verts.new((x, y0, z)) for x, z in outer]
    i0 = [bm.verts.new((x, y0, z)) for x, z in inner]
    o1 = [bm.verts.new((x, y1, z)) for x, z in outer]
    i1 = [bm.verts.new((x, y1, z)) for x, z in inner]
    fs = []
    for i in range(n):
        j = (i + 1) % n
        fs += [bm.faces.new((o0[i], o0[j], i0[j], i0[i])),
               bm.faces.new((o1[i], i1[i], i1[j], o1[j])),
               bm.faces.new((o0[i], o1[i], o1[j], o0[j])),
               bm.faces.new((i0[i], i0[j], i1[j], i1[i]))]
    bmesh.ops.recalc_face_normals(bm, faces=fs)


def add_cyl_axis(bm, p0, p1, r, n=24):
    """任意の向きの円柱（p0→p1）"""
    p0, p1 = Vector(p0), Vector(p1)
    ax = (p1 - p0).normalized()
    u = ax.orthogonal().normalized()
    v = ax.cross(u)
    ring = [(u * math.cos(t) + v * math.sin(t)) * r for t in [k / n * math.tau for k in range(n)]]
    a = [bm.verts.new(p0 + d) for d in ring]
    b = [bm.verts.new(p1 + d) for d in ring]
    fs = [bm.faces.new(a), bm.faces.new(b[::-1])]
    for i in range(n):
        j = (i + 1) % n
        fs.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    bmesh.ops.recalc_face_normals(bm, faces=fs)


def add_bolt(bm, x, z, y_face, r=0.04, h=0.03):
    """見せる面（-Y）に六角ボルト"""
    add_prism(bm, arc(x, z, r, 30, 390, 6)[:-1], y_face - h, y_face + 0.005)


def make_obj(name, bm, mat, parent, bevel=0.0, segments=2, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    me.materials.append(mat)
    ob = link_obj(bpy.data.objects.new(name, me))
    ob.parent = parent
    if bevel > 0:
        md = ob.modifiers.new("Bevel", "BEVEL")
        md.width = bevel
        md.segments = segments
        md.limit_method = "ANGLE"
        md.angle_limit = math.radians(30)
        md.harden_normals = True
    return ob


def rounded_path(pts, r, n=6):
    """折れ線の角を丸めた点列（3D）"""
    pts = [Vector(p) for p in pts]
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        d1 = min(r, (b - a).length / 2)
        d2 = min(r, (c - b).length / 2)
        p0 = b + (a - b).normalized() * d1
        p2 = b + (c - b).normalized() * d2
        for k in range(n + 1):
            t = k / n
            out.append(p0 * (1 - t) ** 2 + b * 2 * t * (1 - t) + p2 * t * t)
    out.append(pts[-1])
    return out


def tube(name, pts, radius, mat, parent):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, v in zip(sp.points, pts):
        p.co = (v.x, v.y, v.z, 1)
    cu.materials.append(mat)
    ob = link_obj(bpy.data.objects.new(name, cu))
    ob.parent = parent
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


def cavity_and_bevel(nt, b, color, bump_height=None, bump_strength=0.0):
    """溝の奥をAOで暗くし、角はBevelノードで丸めて光を拾わせる（Cycles）"""
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.only_local = True
    ao.inputs["Distance"].default_value = 0.08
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
    bev.inputs["Radius"].default_value = 0.008
    bev.samples = 4
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_strength
    nt.links.new(bev.outputs["Normal"], bump.inputs["Normal"])
    if bump_height is not None:
        nt.links.new(bump_height, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])


def steel_material(name, color, rough):
    """ヘアライン（X方向）＋粗さのムラ＋溝の汚れ＋角のハイライト"""
    m = principled(name, color, 1.0, rough)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.5
    set_input(noise, ["Detail"], 6.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = rough * 0.7
    mr.inputs["To Max"].default_value = rough * 1.4
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], b.inputs["Roughness"])
    # ヘアライン：X方向に引き伸ばしたノイズ
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (2.0, 120.0, 120.0)
    hair = nt.nodes.new("ShaderNodeTexNoise")
    hair.inputs["Scale"].default_value = 1.0
    set_input(hair, ["Detail"], 2.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], hair.inputs["Vector"])
    cavity_and_bevel(nt, b, color, hair.outputs["Fac"], BRUSH_STRENGTH)
    return m


def panel_material():
    """紺の外装：六角セルの細い溝（テックスキン）をバンプで"""
    m = principled("Panel", PANEL_COLOR, 0.0, 0.4, coat=0.3)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = HEX_SCALE
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 0.06
    nt.links.new(vor.outputs["Distance"], mr.inputs["Value"])
    cavity_and_bevel(nt, b, PANEL_COLOR, mr.outputs["Result"], 0.4)
    return m


def grip_material():
    """ゴムのハンドル：細かい縞のバンプ"""
    m = principled("Grip", GRIP_COLOR, 0.0, 0.6)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.inputs["Scale"].default_value = 18.0
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def glow_material():
    m = bpy.data.materials.new("Glow")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = GLOW_COLOR
    set_input(b, ["Emission Color", "Emission"], GLOW_COLOR)
    set_input(b, ["Emission Strength"], GLOW_STRENGTH)
    b.inputs["Roughness"].default_value = 0.3
    return m


def floor_material():
    m = principled("Floor", FLOOR_COLOR, 0.0, 0.55)
    return m


# ---------------------------------------------------------------
# チェーンソー（ローカル座標：+X が先端、+Z が上、-Y が左側面＝見せる面）
# ---------------------------------------------------------------
def track_point(s, x0, x1, r):
    """楕円トラック上の弧長 s の位置・接線・外向き法線（上辺を+X方向に進む）"""
    L = x1 - x0
    per = 2 * L + 2 * math.pi * r
    s %= per
    if s < L:                               # 上の直線
        return Vector((x0 + s, r)), Vector((1, 0)), Vector((0, 1))
    s -= L
    if s < math.pi * r:                     # 先端の半円
        a = math.pi / 2 - s / r
        n = Vector((math.cos(a), math.sin(a)))
        return Vector((x1, 0)) + n * r, Vector((n.y, -n.x)), n
    s -= math.pi * r
    if s < L:                               # 下の直線
        return Vector((x1 - s, -r)), Vector((-1, 0)), Vector((0, -1))
    s -= L
    a = -math.pi / 2 - s / r                # 後端の半円
    n = Vector((math.cos(a), math.sin(a)))
    return Vector((x0, 0)) + n * r, Vector((n.y, -n.x)), n


def build_bar(root, M):
    x0, x1, r = BAR_X0, BAR_X0 + BAR_LENGTH, BAR_RADIUS
    yp = BAR_HALF + 0.03          # センタープレートの表面
    yf = -yp                      # 見せる面（-Y）

    # ガイドバーの板
    bm = bmesh.new()
    add_prism(bm, stadium(x0, x1, r, 32), -BAR_HALF, BAR_HALF)
    make_obj("GuideBar", bm, M["steel"], root, bevel=0.012)

    # 縁のレール（チェーンの内側に一段高い輪、両面）
    for side in (-1, 1):
        bm = bmesh.new()
        ys = sorted((side * BAR_HALF, side * (BAR_HALF + 0.022)))
        add_ring(bm, stadium(x0, x1, r - 0.065, 32), stadium(x0, x1, r - 0.12, 32), *ys)
        make_obj("BarRail", bm, M["steel"], root, bevel=0.006)

    # 一段高いセンタープレート（両面）
    for side in (-1, 1):
        bm = bmesh.new()
        ys = sorted((side * BAR_HALF, side * yp))
        add_prism(bm, stadium(x0 + 0.9, x1 - 0.25, r - 0.17, 24), *ys)
        make_obj("BarPlate", bm, M["steel"], root, bevel=0.01)

    # プレートの継ぎ目（暗い溝）とその両端のボルト
    bm = bmesh.new()
    bolts = bmesh.new()
    for xs in (x0 + 1.35, x0 + 3.85, x1 - 1.05):
        add_box(bm, xs - 0.012, xs + 0.012, yf - 0.003, yf + 0.004, -(r - 0.24), r - 0.24)
        for zs in (r - 0.29, -(r - 0.29)):
            add_bolt(bolts, xs + 0.07, zs, yf, 0.035, 0.025)
    # 外周に沿った細い溝
    add_ring(bm, stadium(x0 + 0.9, x1 - 0.25, r - 0.215, 24),
             stadium(x0 + 0.9, x1 - 0.25, r - 0.23, 24), yf - 0.003, yf + 0.004)
    make_obj("BarSeams", bm, M["seam"], root)
    make_obj("BarBolts", bolts, M["steel"], root, bevel=0.006)

    # 紺のストライプと光るスリット
    bm = bmesh.new()
    add_prism(bm, [(x0 + 1.6, -0.16), (x1 - 1.6, -0.16), (x1 - 1.35, 0.06),
                   (x0 + 1.85, 0.06)], yf - 0.012, yf + 0.002)
    make_obj("BarStripe", bm, M["panel"], root, bevel=0.006)
    bm = bmesh.new()
    for k in range(5):  # 斜めのスリット
        xs = x0 + 2.0 + k * 0.32
        add_prism(bm, [(xs, 0.13), (xs + 0.12, 0.13), (xs + 0.28, 0.30), (xs + 0.16, 0.30)],
                  yf - 0.008, yf + 0.002)
    add_prism(bm, [(x1 - 2.6, -0.30), (x1 - 0.75, -0.30), (x1 - 0.75, -0.26),
                   (x1 - 2.6, -0.26)], yf - 0.008, yf + 0.002)
    # ストライプの中の目盛り
    for k in range(8):
        xs = x0 + 2.6 + k * 0.28
        add_box(bm, xs, xs + 0.05, yf - 0.016, yf - 0.008, -0.10, 0.0)
    make_obj("BarGlow", bm, M["glow"], root)

    # メカのクランプ（上側）：台座＋ブロック＋小さなシリンダー＋インジケーター
    bm = bmesh.new()
    xa, xb = x0 + 4.2, x0 + 5.35
    add_box(bm, xa, xb, yf - 0.05, yf + 0.002, 0.13, 0.37)
    add_box(bm, xa + 0.08, xa + 0.38, yf - 0.11, yf - 0.04, 0.17, 0.33)
    add_box(bm, xb - 0.32, xb - 0.08, yf - 0.10, yf - 0.04, 0.17, 0.33)
    add_cyl_axis(bm, (xa + 0.38, yf - 0.08, 0.25), (xb - 0.32, yf - 0.08, 0.25), 0.045, 20)
    make_obj("ClampTop", bm, M["dark"], root, bevel=0.008)
    bm = bmesh.new()
    for xs in (xa + 0.45, xb - 0.42):          # 台座の上下の固定ボルト
        for zs in (0.165, 0.335):
            add_bolt(bm, xs + 0.07, zs, yf - 0.05, 0.022, 0.02)
    add_cyl_axis(bm, (xa + 0.42, yf - 0.08, 0.25), (xa + 0.47, yf - 0.08, 0.25), 0.055, 20)
    add_cyl_axis(bm, (xb - 0.41, yf - 0.08, 0.25), (xb - 0.36, yf - 0.08, 0.25), 0.055, 20)
    make_obj("ClampTopParts", bm, M["steel"], root, bevel=0.005)
    bm = bmesh.new()
    add_box(bm, xa + 0.14, xa + 0.32, yf - 0.115, yf - 0.105, 0.20, 0.24)
    make_obj("ClampTopLED", bm, M["glow"], root)

    # 油圧ピストン（下側、バーの付け根から前へ）
    bm = bmesh.new()
    zp, yc = -0.32, yf - 0.07
    add_box(bm, x0 + 1.15, x0 + 1.4, yf - 0.06, yf + 0.002, zp - 0.1, zp + 0.1)
    add_box(bm, x0 + 3.15, x0 + 3.4, yf - 0.06, yf + 0.002, zp - 0.1, zp + 0.1)
    add_cyl_axis(bm, (x0 + 1.4, yc, zp), (x0 + 2.45, yc, zp), 0.065, 24)
    make_obj("PistonBody", bm, M["dark"], root, bevel=0.008)
    bm = bmesh.new()
    add_cyl_axis(bm, (x0 + 2.45, yc, zp), (x0 + 3.15, yc, zp), 0.035, 20)
    for xs in (x0 + 1.55, x0 + 2.3):
        add_cyl_axis(bm, (xs, yc, zp), (xs + 0.06, yc, zp), 0.075, 24)
    add_bolt(bm, x0 + 1.275, zp, yf - 0.06, 0.04, 0.02)
    add_bolt(bm, x0 + 3.275, zp, yf - 0.06, 0.04, 0.02)
    make_obj("PistonRod", bm, M["chrome"], root, bevel=0.004)
    bm = bmesh.new()
    add_cyl_axis(bm, (x0 + 1.9, yc, zp), (x0 + 1.96, yc, zp), 0.07, 24)
    make_obj("PistonGlow", bm, M["glow"], root)

    # 先端のスプロケット（リング＋光る芯＋小穴）
    bm = bmesh.new()
    add_cyl(bm, x1, 0, 0.30, yf - 0.03, -yf + 0.03, 40)
    make_obj("TipHub", bm, M["steel"], root, bevel=0.012)
    bm = bmesh.new()
    add_cyl(bm, x1, 0, 0.17, yf - 0.045, -yf + 0.045, 32)
    for k in range(6):
        a = k / 6 * math.tau
        add_cyl(bm, x1 + 0.235 * math.cos(a), 0.235 * math.sin(a), 0.03, yf - 0.04, -yf + 0.04, 10)
    make_obj("TipCore", bm, M["dark"], root, bevel=0.008)
    bm = bmesh.new()
    add_cyl(bm, x1, 0, 0.07, yf - 0.055, -yf + 0.055, 24)
    make_obj("TipGlow", bm, M["glow"], root)

    # リベット
    bm = bmesh.new()
    for xr in [x0 + 1.15 + 0.62 * i for i in range(int((BAR_LENGTH - 1.6) / 0.62))]:
        for zr in (0.36, -0.36):
            add_cyl(bm, xr, zr, 0.03, yf - 0.018, -yf + 0.018, 12)
    make_obj("Rivets", bm, M["steel"], root, bevel=0.008)


def build_chain(root, M):
    x0, x1 = BAR_X0, BAR_X0 + BAR_LENGTH
    r = BAR_RADIUS + 0.02
    per = 2 * (x1 - x0) + 2 * math.pi * r
    n = round(per / TOOTH_PITCH)
    pitch = per / n
    h = TOOTH_HEIGHT
    # サメのヒレ型の刃（u: 進行方向, v: 外向き）。刃先は後ろへ反らす
    fin = [(-0.19, -0.06), (0.17, -0.06), (0.15, 0.04), (0.04, h * 0.5),
           (-0.12, h), (-0.15, h * 0.72), (-0.11, h * 0.42), (-0.20, 0.06)]
    # 刃先側の研いだエッジ（少しだけ厚く、明るい金属）
    edge = [(0.10, 0.04), (0.15, 0.04), (0.04, h * 0.5), (-0.12, h),
            (-0.115, h * 0.86), (0.0, h * 0.46)]
    # 刃の根元の段（デプスゲージ風）
    step = [(-0.19, -0.06), (0.05, -0.06), (0.05, 0.10), (-0.19, 0.10)]
    bm_t, bm_e, bm_l, bm_r = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    for i in range(n):
        p, t, nrm = track_point(i * pitch, x0, x1, r)
        add_prism(bm_t, fin, -0.035, 0.035, frame=(p, t, nrm))
        add_prism(bm_e, edge, -0.04, 0.04, frame=(p, t, nrm))
        add_prism(bm_t, step, -0.045, 0.045, frame=(p, t, nrm))
        # 刃の左右のリンクプレート（つなぎ目）とリベット
        q, t2, n2 = track_point(i * pitch + pitch * 0.5, x0, x1, r)
        link = [(-pitch * 0.62, -0.075), (pitch * 0.62, -0.075),
                (pitch * 0.62, 0.035), (-pitch * 0.62, 0.035)]
        for side in (-1, 1):
            y = side * 0.055
            add_prism(bm_l, link, y - 0.016, y + 0.016, frame=(q, t2, n2))
        for off in (-0.4, 0.4):
            c = q + t2 * (pitch * off) - n2 * 0.02
            add_cyl_axis(bm_r, (c.x, -0.08, c.y), (c.x, 0.08, c.y), 0.022, 10)
    make_obj("Teeth", bm_t, M["teeth"], root, bevel=0.008)
    make_obj("TeethEdge", bm_e, M["chrome"], root, bevel=0.005)
    make_obj("ChainLinks", bm_l, M["links"], root, bevel=0.006)
    make_obj("ChainRivets", bm_r, M["steel"], root, bevel=0.004)


def build_body(root, M):
    hw = BODY_HALF
    prof = [(-2.75, -0.72), (0.95, -0.72), (1.35, -0.42), (1.35, 0.42),
            (0.95, 0.88), (-0.3, 0.98), (-2.3, 0.98), (-2.75, 0.62)]
    bm = bmesh.new()
    add_prism(bm, prof, -hw, hw)
    make_obj("Body", bm, M["steel"], root, bevel=0.05, segments=3)

    # 側面の紺パネル（両面、少し小さい輪郭）
    inner = [(-2.6, -0.58), (0.2, -0.58), (0.35, -0.4), (0.35, 0.8),
             (-2.2, 0.85), (-2.6, 0.5)]
    for side in (-1, 1):
        bm = bmesh.new()
        add_prism(bm, inner, *sorted((side * hw, side * (hw + 0.06))))
        make_obj("SidePanel", bm, M["panel"], root, bevel=0.025)

    yf = -(hw + 0.06)
    # パネルの継ぎ目（縦・横）
    bm = bmesh.new()
    add_box(bm, -1.235, -1.21, yf - 0.004, yf + 0.004, -0.56, 0.83)
    add_box(bm, -1.21, 0.33, yf - 0.004, yf + 0.004, 0.565, 0.59)
    make_obj("PanelSeams", bm, M["seam"], root)
    # 上の装甲プレート（継ぎ目の上に一段重ねる）
    bm = bmesh.new()
    add_prism(bm, [(-1.15, 0.62), (0.3, 0.62), (0.3, 0.78), (-1.0, 0.82), (-1.15, 0.75)],
              yf - 0.04, yf + 0.002)
    make_obj("ArmorPlate", bm, M["dark"], root, bevel=0.012)
    bm = bmesh.new()
    for xs in (-0.55, -0.4, -0.25):            # インジケーターLED
        add_box(bm, xs, xs + 0.09, yf - 0.048, yf - 0.035, 0.67, 0.73)
    make_obj("LEDs", bm, M["glow"], root)

    # 吸気グリル：フレーム＋暗い奥＋スリット
    bm = bmesh.new()
    gx0, gx1, gz0, gz1 = -2.5, -1.3, -0.42, 0.5
    add_ring(bm, [(gx0, gz0), (gx1, gz0), (gx1, gz1), (gx0, gz1)],
             [(gx0 + 0.05, gz0 + 0.05), (gx1 - 0.05, gz0 + 0.05),
              (gx1 - 0.05, gz1 - 0.05), (gx0 + 0.05, gz1 - 0.05)], yf - 0.045, yf + 0.002)
    make_obj("GrillFrame", bm, M["steel"], root, bevel=0.008)
    bm = bmesh.new()
    add_box(bm, gx0 + 0.04, gx1 - 0.04, yf - 0.006, yf + 0.002, gz0 + 0.04, gz1 - 0.04)
    make_obj("GrillBack", bm, M["seam"], root)
    bm = bmesh.new()
    for k in range(7):
        x = gx0 + 0.1 + k * 0.155
        add_box(bm, x, x + 0.065, yf - 0.035, yf, gz0 + 0.05, gz1 - 0.05)
    make_obj("Vents", bm, M["steel"], root, bevel=0.01)

    # パネルの四隅のボルト
    bm = bmesh.new()
    for x, z in [(-2.48, -0.47), (0.18, -0.47), (0.22, 0.48), (-2.12, 0.74), (-2.5, 0.42), (-1.22, -0.47)]:
        add_bolt(bm, x, z, yf, 0.04, 0.03)
    make_obj("PanelBolts", bm, M["steel"], root, bevel=0.006)

    # 光るライン（パネルの縁に沿った折れ線）
    bm = bmesh.new()
    line = [(-2.45, -0.52), (-1.0, -0.52), (-0.8, -0.34), (0.2, -0.34)]
    for a, b in zip(line, line[1:]):
        d = (Vector(b) - Vector(a)).normalized()
        nn = Vector((-d.y, d.x)) * 0.02
        add_prism(bm, [tuple(Vector(a) - nn), tuple(Vector(b) - nn),
                       tuple(Vector(b) + nn), tuple(Vector(a) + nn)], yf - 0.012, yf + 0.002)
    add_box(bm, -2.1, -1.35, yf - 0.012, yf + 0.002, 0.66, 0.70)
    make_obj("BodyGlow", bm, M["glow"], root)

    # サイバーコア（パネル上の円＋光るリング＋放射状のフィン）
    cx, cz = -0.62, 0.13
    bm = bmesh.new()
    add_cyl(bm, cx, cz, 0.36, yf - 0.06, yf + 0.01, 48)
    make_obj("CoreRim", bm, M["steel"], root, bevel=0.015)
    bm = bmesh.new()
    add_ring(bm, arc(cx, cz, 0.27, 0, 360, 48)[:-1], arc(cx, cz, 0.23, 0, 360, 48)[:-1],
             yf - 0.075, yf - 0.055)
    make_obj("CoreRing", bm, M["glow"], root)
    bm = bmesh.new()
    for k in range(12):
        a = k / 12 * math.tau
        c, s_ = math.cos(a), math.sin(a)
        add_prism(bm, [(cx + 0.29 * c - 0.012 * s_, cz + 0.29 * s_ + 0.012 * c),
                       (cx + 0.34 * c - 0.012 * s_, cz + 0.34 * s_ + 0.012 * c),
                       (cx + 0.34 * c + 0.012 * s_, cz + 0.34 * s_ - 0.012 * c),
                       (cx + 0.29 * c + 0.012 * s_, cz + 0.29 * s_ - 0.012 * c)],
                  yf - 0.085, yf - 0.06)
    add_cyl(bm, cx, cz, 0.15, yf - 0.09, yf, 32)
    make_obj("CoreCap", bm, M["dark"], root, bevel=0.01)
    bm = bmesh.new()
    add_cyl(bm, cx, cz, 0.05, yf - 0.1, yf, 16)
    make_obj("CoreDot", bm, M["glow"], root)

    # 上面の冷却フィン（横から見るとシルエットに効く）
    bm = bmesh.new()
    for k in range(11):
        x = -2.05 + k * 0.14
        for ya, yb in ((-0.38, -0.15), (0.15, 0.38)):
            add_box(bm, x, x + 0.05, ya, yb, 0.95, 1.12)
    make_obj("CoolingFins", bm, M["steel"], root, bevel=0.01)

    # 下面のバッテリーセル（光るバンド付き）とブラケット
    bm = bmesh.new()
    yb_, zb = -0.18, -0.88
    add_cyl_axis(bm, (-2.45, yb_, zb), (-0.55, yb_, zb), 0.15, 32)
    make_obj("Battery", bm, M["dark"], root, bevel=0.01)
    bm = bmesh.new()
    for xs in (-2.3, -1.55, -0.8):
        add_box(bm, xs, xs + 0.12, yb_ - 0.12, yb_ + 0.12, zb, -0.68)
    add_cyl_axis(bm, (-2.55, yb_, zb), (-2.45, yb_, zb), 0.11, 24)
    add_cyl_axis(bm, (-0.55, yb_, zb), (-0.45, yb_, zb), 0.11, 24)
    make_obj("BatteryBrackets", bm, M["steel"], root, bevel=0.008)
    bm = bmesh.new()
    for xs in (-2.05, -1.25, -1.15, -1.05):
        add_cyl_axis(bm, (xs, yb_, zb), (xs + 0.04, yb_, zb), 0.155, 32)
    make_obj("BatteryGlow", bm, M["glow"], root)

    # 背面のエンドキャップ（ゴムのリブ）
    bm = bmesh.new()
    for k in range(5):
        z = -0.55 + k * 0.24
        add_box(bm, -2.85, -2.72, -0.34, 0.34, z, z + 0.12)
    make_obj("EndCap", bm, M["grip"], root, bevel=0.02)

    # クラッチカバー（バーの付け根）
    bm = bmesh.new()
    add_cyl(bm, 0.75, -0.05, 0.55, -hw - 0.14, hw + 0.14, 48)
    make_obj("ClutchCover", bm, M["steel"], root, bevel=0.03, segments=3)
    bm = bmesh.new()
    add_ring(bm, arc(0.75, -0.05, 0.5, 0, 360, 48)[:-1], arc(0.75, -0.05, 0.3, 0, 360, 48)[:-1],
             -hw - 0.17, -hw - 0.13)
    make_obj("ClutchFace", bm, M["dark"], root, bevel=0.01)
    bm = bmesh.new()
    for k in range(6):
        a = k / 6 * math.tau
        add_cyl(bm, 0.75 + 0.4 * math.cos(a), -0.05 + 0.4 * math.sin(a), 0.045,
                -hw - 0.2, hw + 0.2, 6)
    add_cyl(bm, 0.75, -0.05, 0.16, -hw - 0.22, hw + 0.22, 6)
    make_obj("Nuts", bm, M["steel"], root, bevel=0.01)
    bm = bmesh.new()
    add_ring(bm, arc(0.75, -0.05, 0.27, 0, 360, 40)[:-1], arc(0.75, -0.05, 0.22, 0, 360, 40)[:-1],
             -hw - 0.19, -hw - 0.16)
    make_obj("ClutchGlow", bm, M["glow"], root)
    # バーの上の小さなグリル
    bm = bmesh.new()
    add_box(bm, 0.45, 1.05, yf + 0.01, -hw + 0.005, 0.55, 0.78)
    make_obj("TopGrill", bm, M["dark"], root, bevel=0.01)
    bm = bmesh.new()
    for k in range(4):
        x = 0.52 + k * 0.13
        add_box(bm, x, x + 0.06, yf - 0.02, yf + 0.01, 0.59, 0.74)
    make_obj("TopGrillSlats", bm, M["steel"], root, bevel=0.006)

    # 上のリアハンドル（ループ）とトリガー
    top = rounded_path([(-2.35, 0, 0.9), (-2.35, 0, 1.6), (-0.55, 0, 1.6), (-0.2, 0, 0.95)], 0.25)
    tube("RearHandle", top, 0.1, M["grip"], root)
    bm = bmesh.new()
    add_prism(bm, [(-1.0, 1.25), (-0.75, 1.25), (-0.85, 1.48), (-1.05, 1.48)], -0.05, 0.05)
    make_obj("Trigger", bm, M["dark"], root, bevel=0.015)
    bm = bmesh.new()    # ハンドルの根元のカラー
    for p0, p1 in (((-2.35, 0, 0.98), (-2.35, 0, 1.12)), ((-0.24, 0, 1.0), (-0.3, 0, 1.12))):
        add_cyl_axis(bm, p0, p1, 0.13, 24)
    make_obj("HandleCollars", bm, M["steel"], root, bevel=0.01)

    # フロントハンドル（本体を跨ぐアーチ）
    xf = 0.05
    arch = rounded_path([(xf, -0.6, -0.5), (xf, -0.72, 1.35), (xf, 0.72, 1.35), (xf, 0.6, -0.5)], 0.35)
    tube("FrontHandle", arch, 0.085, M["grip"], root)

    # 背面のケーブル（光る管＋金属のカラー）
    cable = rounded_path([(-2.7, -0.2, 0.3), (-3.05, -0.25, 0.6), (-2.85, -0.15, 1.35), (-2.35, -0.1, 1.45)], 0.25)
    tube("Cable", cable, 0.04, M["glow"], root)
    cable2 = rounded_path([(-2.7, 0.15, 0.1), (-3.15, 0.2, 0.4), (-3.0, 0.2, 1.5), (-2.35, 0.1, 1.55)], 0.3)
    tube("Cable2", cable2, 0.05, M["panel"], root)
    bm = bmesh.new()
    for path, rr in ((cable, 0.06), (cable2, 0.07)):
        for k in range(1, len(path) - 1, 3):
            d = (path[k + 1] - path[k]).normalized()
            add_cyl_axis(bm, path[k] - d * 0.03, path[k] + d * 0.03, rr, 16)
    make_obj("CableCollars", bm, M["steel"], root, bevel=0.005)


def build_chainsaw():
    root = link_obj(bpy.data.objects.new("Chainsaw", None))
    M = {
        "steel": steel_material("Steel", STEEL_COLOR, STEEL_ROUGH),
        "teeth": steel_material("Teeth", tuple(c * 0.8 for c in STEEL_COLOR[:3]) + (1,), 0.3),
        "chrome": steel_material("Chrome", tuple(min(1, c * 1.3) for c in STEEL_COLOR[:3]) + (1,), 0.1),
        "links": steel_material("Links", tuple(c * 0.4 for c in STEEL_COLOR[:3]) + (1,), 0.35),
        "dark": steel_material("DarkMetal", (0.07, 0.08, 0.11, 1.0), 0.3),
        "panel": panel_material(),
        "grip": grip_material(),
        "seam": principled("Seam", (0.005, 0.006, 0.01, 1), 0.0, 0.6),
        "glow": glow_material(),
    }
    build_bar(root, M)
    build_chain(root, M)
    build_body(root, M)
    # 左側面（-Y）を上に向けて床に寝かせる。いちばん張り出した部分の分だけ浮かせる
    root.rotation_euler = (math.radians(-90), 0, math.radians(SAW_ANGLE))
    root.location = (0, 0, 0.81)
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
    area("Key", t + Vector((-7.0, -1.0, 5.0)), 1500, 3.0, (1.0, 0.98, 0.96))
    area("TopStrip", t + Vector((1.5, 3.0, 6.5)), 350, 12.0, (0.92, 0.96, 1.0), size_y=0.25)
    area("RimR", t + Vector((6.0, 3.0, 2.0)), 900, 0.4, (0.85, 0.92, 1.0), size_y=8.0)
    area("Fill", t + Vector((2.0, -7.0, 4.0)), 150, 6.0)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 70
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = t + Vector((0.0, -8.0, 19.8))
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
    saw = build_chainsaw()
    build_stage()
    bpy.context.view_layer.update()
    center = saw.matrix_world @ Vector((2.0, 0.0, 0.2))   # 見た目の中心
    build_lights_camera(tuple(center))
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
