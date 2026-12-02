"""
Blender制作日記 2026-12-02 : サイバネティックなナイフ (Cybernetic Knife)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_knife.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 金×銀のメカニカルなフォルダーナイフ（架空のSF風。既存の製品の再現ではない）
  - 刃は「先端ほど背の側へ反る中心線」に沿って、幅広の腹と研ぎの面を組んだメッシュ。刃先の研ぎ面は金メッキ、
    背には金のプレート（スリットとネオン入り）、研ぎ面にシアンの点線
  - ハンドルは「金のフレーム」＋「銀と紺のパネル」。真ん中は窓にして、金のコイルバネ・ギア・
    ネオンのラインが見える。ピボットは金のリングとシアンのネオンリング、柄尻は六角
  - 暗いホリゾントの床に、ナイフの設計図（アウトライン・側面図・寸法線）をネオンの細線で描く
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import random
import sys
from mathutils import Vector, Matrix

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
BLADE_COLOR = (0.74, 0.76, 0.82, 1.0)    # 刃の鏡面スチール（わずかに青い銀）
BLADE_ROUGH = 0.14                       # 刃の粗さ（小さいほど鏡）
SILVER_COLOR = (0.62, 0.64, 0.70, 1.0)   # パネル・金具の銀
GOLD_COLOR = (1.0, 0.7, 0.2, 1.0)       # 金（フレーム・バネ・刃先の象嵌）
GOLD_ROUGH = 0.16                        # 金の粗さ
DARK_COLOR = (0.02, 0.022, 0.03, 1.0)    # 暗い金属（ライナー・窓の奥）
PANEL_COLOR = (0.025, 0.03, 0.09, 1.0)   # 外装パネル（深い紺）
GLOW_A = (1.0, 0.03, 0.42, 1.0)          # 発光色A（ネオンマゼンタ）
GLOW_B = (0.03, 0.8, 1.0, 1.0)           # 発光色B（ネオンシアン）
GLOW_STRENGTH = 9.0                      # 発光の強さ（上げすぎると白く飛ぶ）
CAVITY = 0.6                             # 溝の奥の汚れの濃さ
BRUSH_STRENGTH = 0.06                    # ヘアラインの凹凸の強さ
HEX_SCALE = 9.0                          # 紺パネルの六角セルの細かさ
BLADE_LEN = 13.6                         # 刃の長さ（中心線の弧長。根元はハンドルの中）
BLADE_CURVE = 30.0                       # 刃の反り（度。先端が背の側へ曲がる角度）
BLADE_W0 = 4.4                           # 刃の根元の幅
BLADE_BELLY = 0.12                       # 刃のふくらみ（刃先の腹の張り出し）
SPRING_TURNS = 12                        # 窓の中のコイルバネの巻き数
GEAR_TEETH = 14                          # 窓の中のギアの歯数
BLUEPRINT_STRENGTH = 2.2                 # 床の設計図の光の強さ（0で消す）
SPARKLES = 34                            # 宙に浮かぶ光の粒の数（0で消す）
ANGLE = -50.0                            # 床の上での向き（度）
FLOOR_COLOR = (0.01, 0.012, 0.03, 1.0)   # 床・背景の色（暗い紺）
GRID_STRENGTH = 0.12                     # 床のネオングリッドの強さ（0で消す）
CAM_DIST = 2.05                          # カメラの距離（大きいほど引き）
FSTOP = 5.6                              # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ

# 寸法（1ユニット = 10cm）。ローカル座標：ナイフはXZ平面、+X が柄尻、-X が刃先、-Y が見せる面
BL_X0 = 1.4                              # 刃の茎（ハンドルの中に隠れる部分）のX
Y_FRONT = -0.46                          # ハンドル前面のY

CURVE = None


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


def add_prism(bm, pts, y0, y1):
    """XZ平面の2D輪郭 pts を Y方向 y0→y1 に押し出す"""
    a = [bm.verts.new((p[0], y0, p[1])) for p in pts]
    b = [bm.verts.new((p[0], y1, p[1])) for p in pts]
    fs = [bm.faces.new(a), bm.faces.new(b[::-1])]
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        fs.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    bmesh.ops.recalc_face_normals(bm, faces=fs)


def add_cyl(bm, cx, cz, r, y0, y1, n=32):
    """Y軸方向の円柱"""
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


def add_frustum(bm, p0, p1, r0, r1, n=24):
    """任意の向きの円柱／円錐台（p0→p1, 半径 r0→r1。r1=0 で円錐）"""
    p0, p1 = Vector(p0), Vector(p1)
    ax = (p1 - p0).normalized()
    u = ax.orthogonal().normalized()
    v = ax.cross(u)
    ring = [(u * math.cos(t) + v * math.sin(t)) for t in [k / n * math.tau for k in range(n)]]
    a = [bm.verts.new(p0 + d * r0) for d in ring]
    fs = [bm.faces.new(a)]
    if r1 > 1e-6:
        b = [bm.verts.new(p1 + d * r1) for d in ring]
        fs.append(bm.faces.new(b[::-1]))
        for i in range(n):
            j = (i + 1) % n
            fs.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    else:
        apex = bm.verts.new(p1)
        for i in range(n):
            j = (i + 1) % n
            fs.append(bm.faces.new((a[i], a[j], apex)))
    bmesh.ops.recalc_face_normals(bm, faces=fs)


def add_cyl_axis(bm, p0, p1, r, n=24):
    add_frustum(bm, p0, p1, r, r, n)


def add_bolt(bm, x, z, y_face, r=0.045, h=0.03):
    """見せる面（-Y）に六角ボルト"""
    add_prism(bm, arc(x, z, r, 30, 390, 6)[:-1], y_face - h, y_face + 0.005)


def make_obj(name, bm, mat, parent, bevel=0.0, segments=2, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    mats = mat if isinstance(mat, (list, tuple)) else [mat]
    for m in mats:
        me.materials.append(m)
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


def tube(name, pts, radius, mat, parent):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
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
    """深い紺紫の外装：六角セルの細い溝（テックスキン）をバンプで"""
    m = principled("Panel", PANEL_COLOR, 0.0, 0.35, coat=0.4)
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
    """ゴムのグリップ：細かい縞のバンプ"""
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


def glow_material(name, color, strength=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = color
    set_input(b, ["Emission Color", "Emission"], color)
    set_input(b, ["Emission Strength"], GLOW_STRENGTH if strength is None else strength)
    b.inputs["Roughness"].default_value = 0.3
    return m


def floor_material():
    """暗く艶のある床＋遠ざかるほど消える細いネオングリッド"""
    m = principled("Floor", FLOOR_COLOR, 0.0, 0.55)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    set_input(b, ["Specular IOR Level", "Specular"], 0.35)
    if GRID_STRENGTH <= 0:
        return m
    out = nt.nodes.get("Material Output")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs["Vector"])

    def line(axis):
        div = nt.nodes.new("ShaderNodeMath")
        div.operation = "DIVIDE"
        div.inputs[1].default_value = 2.0            # グリッドの間隔
        nt.links.new(sep.outputs[axis], div.inputs[0])
        fr = nt.nodes.new("ShaderNodeMath")
        fr.operation = "FRACT"
        nt.links.new(div.outputs[0], fr.inputs[0])
        sub = nt.nodes.new("ShaderNodeMath")
        sub.operation = "SUBTRACT"
        sub.inputs[1].default_value = 0.5
        nt.links.new(fr.outputs[0], sub.inputs[0])
        ab = nt.nodes.new("ShaderNodeMath")
        ab.operation = "ABSOLUTE"
        nt.links.new(sub.outputs[0], ab.inputs[0])
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 0.485
        mr.inputs["From Max"].default_value = 0.5
        nt.links.new(ab.outputs[0], mr.inputs["Value"])
        return mr.outputs["Result"]

    mx = nt.nodes.new("ShaderNodeMath")
    mx.operation = "MAXIMUM"
    nt.links.new(line("X"), mx.inputs[0])
    nt.links.new(line("Y"), mx.inputs[1])
    ln = nt.nodes.new("ShaderNodeVectorMath")
    ln.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], ln.inputs[0])
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.inputs["From Min"].default_value = 6.0
    fade.inputs["From Max"].default_value = 24.0
    fade.inputs["To Min"].default_value = 1.0
    fade.inputs["To Max"].default_value = 0.0
    nt.links.new(ln.outputs["Value"], fade.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(mx.outputs[0], mul.inputs[0])
    nt.links.new(fade.outputs["Result"], mul.inputs[1])
    mul2 = nt.nodes.new("ShaderNodeMath")
    mul2.operation = "MULTIPLY"
    mul2.inputs[1].default_value = GRID_STRENGTH
    nt.links.new(mul.outputs[0], mul2.inputs[0])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.45, 0.2, 1.0, 1.0)
    nt.links.new(mul2.outputs[0], em.inputs["Strength"])
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(b.outputs["BSDF"], add.inputs[0])
    nt.links.new(em.outputs["Emission"], add.inputs[1])
    nt.links.new(add.outputs["Shader"], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------
# 2Dジオメトリ（XZ平面の輪郭を作る道具）
# ---------------------------------------------------------------
def catmull(pts, n_per=10):
    """閉じたCatmull-Romスプラインで滑らかな輪郭にする"""
    out, m = [], len(pts)
    for i in range(m):
        p0, p1, p2, p3 = pts[(i - 1) % m], pts[i], pts[(i + 1) % m], pts[(i + 2) % m]
        for k in range(n_per):
            t = k / n_per
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t
                       + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                       + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3)
                for j in range(2)))
    return out


def resample(poly, n):
    """輪郭を弧長で等間隔に n 点へ取り直す（内側の輪郭と点数をそろえるため）"""
    m = len(poly)
    seg = [math.dist(poly[i], poly[(i + 1) % m]) for i in range(m)]
    total = sum(seg)
    out, acc, j = [], 0.0, 0
    for k in range(n):
        target = total * k / n
        while acc + seg[j] < target:
            acc += seg[j]
            j = (j + 1) % m
        f = (target - acc) / seg[j] if seg[j] > 0 else 0
        a, b = poly[j], poly[(j + 1) % m]
        out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    return out


def poly_area(p):
    n = len(p)
    return 0.5 * sum(p[i][0] * p[(i + 1) % n][1] - p[(i + 1) % n][0] * p[i][1] for i in range(n))


def offset_poly(p, d):
    """輪郭を内側へ d だけ寄せる（点の並び方向は自動で判定）"""
    n = len(p)
    s = 1 if poly_area(p) > 0 else -1
    out = []
    for i in range(n):
        a, b = p[i - 1], p[(i + 1) % n]
        tx, tz = b[0] - a[0], b[1] - a[1]
        L = math.hypot(tx, tz) or 1.0
        tx, tz = tx / L, tz / L
        out.append((p[i][0] + (-tz * s) * d, p[i][1] + (tx * s) * d))
    return out


def clip_poly(poly, a, b, c):
    """a*x + b*z + c >= 0 の側だけ残す（斜めに切ったパネルを作る）"""
    out, n = [], len(poly)
    for i in range(n):
        P, Q = poly[i], poly[(i + 1) % n]
        fp = a * P[0] + b * P[1] + c
        fq = a * Q[0] + b * Q[1] + c
        if fp >= 0:
            out.append(P)
        if (fp >= 0) != (fq >= 0):
            t = fp / (fp - fq)
            out.append((P[0] + (Q[0] - P[0]) * t, P[1] + (Q[1] - P[1]) * t))
    return out


def gear_poly(cx, cz, r_out, r_in, teeth):
    pts, pitch = [], math.tau / teeth
    for i in range(teeth):
        for f, r in ((0.0, r_in), (0.15, r_out), (0.45, r_out), (0.62, r_in)):
            a = (i + f) * pitch
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def hex_poly(cx, cz, r, rot=0.0):
    return [(cx + r * math.cos(math.radians(rot + 60 * i)), cz + r * math.sin(math.radians(rot + 60 * i)))
            for i in range(6)]


def add_bar(bm, p0, p1, hw, y0, y1):
    """XZ平面上の2点を結ぶ細い棒（ネオンのライン用）"""
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dz) or 1.0
    nx, nz = -dz / L * hw, dx / L * hw
    add_prism(bm, [(p0[0] + nx, p0[1] + nz), (p1[0] + nx, p1[1] + nz),
                   (p1[0] - nx, p1[1] - nz), (p0[0] - nx, p0[1] - nz)], y0, y1)


# ---------------------------------------------------------------
# 刃：背の厚み＋先細りの幅＋研ぎ面の断面を並べたメッシュ
# ---------------------------------------------------------------
def _make_centerline(n=400):
    """刃の中心線：根元はまっすぐ、先端ほど背の側（+Z）へ反る"""
    pts, x, z, dt = [], BL_X0, 0.0, 1.0 / n
    for i in range(n + 1):
        phi = math.radians(BLADE_CURVE) * (i * dt) ** 1.6
        pts.append((x, z, phi))
        x -= math.cos(phi) * BLADE_LEN * dt
        z += math.sin(phi) * BLADE_LEN * dt
    return pts


CENTER = None


def centerline(t):
    global CENTER
    if CENTER is None:
        CENTER = _make_centerline()
    f = min(max(t, 0.0), 1.0) * (len(CENTER) - 1)
    i = min(int(f), len(CENTER) - 2)
    a = f - i
    p, q = CENTER[i], CENTER[i + 1]
    return tuple(p[k] + (q[k] - p[k]) * a for k in range(3))


def blade_w(t):
    """刃の幅：根元から先端近くまで広いまま保ち、最後に一気に尖る"""
    return BLADE_W0 * (1 - t ** 3.2) ** 1.0 * (1 + BLADE_BELLY * math.sin(math.pi * t))


def spine_lat(t):
    """中心線から背までの距離。背側を少し詰めて、刃先側に腹を張り出させる"""
    return blade_w(t) * (0.5 - 0.2 * min(1.0, t / 0.8))


def pos(t, u):
    """刃の上の点（XZ）。t=根元→先端、u=背(0)→刃先(1)"""
    cx, cz, phi = centerline(t)
    lam = spine_lat(t) - u * blade_w(t)
    return (cx + math.sin(phi) * lam, cz + math.cos(phi) * lam)


def blade_h(t):
    """刃の半厚み。先端に向かって薄くなる"""
    return 0.14 * (1 - 0.92 * max(0.0, (t - 0.55) / 0.45) ** 1.6)


# 断面の点：(u, 厚みの係数)。u=0が背、u=1が刃先。+Yが奥、-Yが見せる面
PROFILE = [(0.0, -0.75), (0.04, -1.0), (0.42, -1.0), (0.92, -0.28), (1.0, 0.0),
           (0.92, 0.28), (0.42, 1.0), (0.04, 1.0), (0.0, 0.75)]


def front_y(t, u):
    """見せる面（-Y）の、位置 u での高さ"""
    h = blade_h(t)
    for (u0, k0), (u1, k1) in zip(PROFILE[:4], PROFILE[1:5]):
        if u0 <= u <= u1:
            f = (u - u0) / (u1 - u0) if u1 > u0 else 0
            return h * (k0 + (k1 - k0) * f)
    return 0.0


def build_blade(root, M):
    bm = bmesh.new()
    STEPS = 150
    rings = []
    for i in range(STEPS + 1):
        t = i / STEPS
        h = blade_h(t)
        ring = []
        for u, k in PROFILE:
            x, z = pos(t, u)
            ring.append(bm.verts.new((x, h * k, z)))
        rings.append(ring)
    n = len(PROFILE)
    for i in range(STEPS):
        for j in range(n):
            k = (j + 1) % n
            f = bm.faces.new((rings[i][j], rings[i + 1][j], rings[i + 1][k], rings[i][k]))
            f.material_index = 1 if j in (3, 4) else 0     # 刃先の研ぎ面だけ金
    bm.faces.new(rings[0][::-1])                            # 茎の端（隠れる）
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return make_obj("Blade", bm, [M["blade"], M["gold"]], root, smooth=False)


def _face_front(bm):
    """最初の面（見せる面）が -Y を向くよう、全体の向きをそろえる"""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.faces.ensure_lookup_table()
    if bm.faces[0].normal.y > 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)


def blade_strip(root, name, mat, t0, t1, u, hw, lift=0.004):
    """刃の見せる面に沿って貼る細い帯（象嵌・ネオン・スリット）"""
    bm = bmesh.new()
    steps = max(2, int((t1 - t0) * 120))
    L, R = [], []
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * i / steps
        du = hw / max(blade_w(t), 0.2)
        for uu, arr in ((u - du, L), (u + du, R)):
            x, z = pos(t, uu)
            arr.append(bm.verts.new((x, front_y(t, uu) - lift, z)))
    for i in range(steps):
        bm.faces.new((L[i], L[i + 1], R[i + 1], R[i]))
    _face_front(bm)
    return make_obj(name, bm, mat, root, smooth=False)


def blade_band(root, name, mat, t0, t1, u_out, u_in, lift=0.02, base=0.004):
    """刃の背側に載せる、厚みのある金のプレート（u_out〜u_in の帯）"""
    bm = bmesh.new()
    steps = int((t1 - t0) * 140)
    to, ti, bo, bi = [], [], [], []
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * i / steps
        for uu, tl, bl in ((u_out(t), to, bo), (u_in(t), ti, bi)):
            x, z = pos(t, uu)
            y = front_y(t, uu)
            tl.append(bm.verts.new((x, y - lift, z)))
            bl.append(bm.verts.new((x, y - base, z)))
    for i in range(steps):
        bm.faces.new((to[i], to[i + 1], ti[i + 1], ti[i]))
        bm.faces.new((to[i], bo[i], bo[i + 1], to[i + 1]))
        bm.faces.new((ti[i], ti[i + 1], bi[i + 1], bi[i]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    _face_front(bm)
    return make_obj(name, bm, mat, root, smooth=False)


def build_blade_inlays(root, M):
    def u_in(t):
        f = min(1.0, max(0.0, (t - 0.38) / 0.28))
        return 0.40 - 0.35 * f * f * (3 - 2 * f)
    blade_band(root, "SpinePlate", M["goldplate"], 0.03, 0.66, lambda t: 0.045, u_in)
    # プレートのスリット（黒）と、中のネオン
    blade_strip(root, "Slot1", M["black"], 0.10, 0.25, 0.20, 0.055, lift=0.03)
    blade_strip(root, "Slot2", M["black"], 0.29, 0.38, 0.20, 0.05, lift=0.03)
    blade_strip(root, "Slot3", M["black"], 0.42, 0.50, 0.12, 0.032, lift=0.03)
    blade_strip(root, "SlotNeon1", M["glowB"], 0.12, 0.23, 0.20, 0.02, lift=0.034)
    blade_strip(root, "SlotNeon2", M["glowA"], 0.31, 0.36, 0.20, 0.018, lift=0.034)
    blade_strip(root, "GoldBar", M["gold"], 0.20, 0.29, 0.64, 0.05, lift=0.006)
    for i in range(7):                               # 点線のネオン（研ぎ面の上）
        a = 0.31 + i * 0.07
        blade_strip(root, f"NeonDash{i}", M["glowB"], a, a + 0.04, 0.58, 0.035)
    blade_strip(root, "NeonTip", M["glowA"], 0.80, 0.93, 0.60, 0.026)


# ---------------------------------------------------------------
# ハンドル：金のフレーム＋銀と紺のパネル＋窓の中の機構
# ---------------------------------------------------------------
HANDLE_KEYS = [
    (-0.9, 1.8), (0.5, 2.15), (2.3, 2.1), (4.2, 1.75), (5.8, 1.55), (7.4, 1.75), (9.2, 1.95),
    (10.9, 1.75), (12.0, 1.2), (12.55, 0.3), (12.45, -0.7), (11.8, -1.45), (10.6, -1.95),
    (9.4, -1.55), (8.3, -1.95), (7.1, -1.6), (5.7, -1.65), (4.1, -1.85), (2.5, -2.4),
    (0.9, -2.45), (-0.5, -2.1), (-1.2, -1.0), (-1.3, 0.4),
]
N_OUT = 96


def handle_outline():
    return resample(catmull(HANDLE_KEYS, 12), N_OUT)


def build_handle(root, M):
    outer = handle_outline()
    frame_in = offset_poly(outer, 0.42)
    liner = offset_poly(outer, 0.30)
    panel_in = offset_poly(outer, 0.47)

    # 奥のプレート／ライナー
    bm = bmesh.new()
    add_prism(bm, outer, 0.18, 0.44)
    make_obj("BackPlate", bm, M["dark"], root, bevel=0.03)
    bm = bmesh.new()
    add_prism(bm, liner, -0.18, 0.18)
    make_obj("Liner", bm, M["dark"], root)

    # 金のフレーム（窓を囲む縁）
    bm = bmesh.new()
    add_ring(bm, outer, frame_in, Y_FRONT, -0.18)
    make_obj("Frame", bm, M["gold"], root, bevel=0.035, segments=3)

    # 窓の奥のくぼみ（さらに暗く）
    bm = bmesh.new()
    add_prism(bm, offset_poly(outer, 0.44), -0.215, -0.18)
    make_obj("Pocket", bm, M["black"], root)

    # パネルA（ピボット側・銀）／パネルB（柄尻側・紺）。斜めに切る
    pa = clip_poly(panel_in, -1.0, -0.18, 3.0)
    bm = bmesh.new()
    add_prism(bm, pa, -0.42, -0.18)
    make_obj("PanelA", bm, M["silver"], root, bevel=0.03, segments=2)
    pb = clip_poly(panel_in, 1.0, -0.12, -8.5)
    bm = bmesh.new()
    add_prism(bm, pb, -0.42, -0.18)
    make_obj("PanelB", bm, M["panel"], root, bevel=0.03, segments=2)

    # ネオンの帯
    bm = bmesh.new()
    zs = (-1.85, 1.65)
    add_bar(bm, (2.72 - 0.18 * zs[0], zs[0]), (2.72 - 0.18 * zs[1], zs[1]), 0.04, -0.445, -0.41)
    add_bar(bm, (1.4, 1.35), (2.05, 1.35), 0.025, -0.445, -0.41)
    add_bar(bm, (1.4, 1.1), (1.85, 1.1), 0.025, -0.445, -0.41)
    make_obj("NeonA", bm, M["glowB"], root)
    bm = bmesh.new()
    add_bar(bm, (8.78 + 0.12 * -1.75, -1.75), (8.78 + 0.12 * 1.55, 1.55), 0.04, -0.445, -0.41)
    make_obj("NeonB", bm, M["glowA"], root)

    # 柄尻パネルのリブ（金）
    bm = bmesh.new()
    for i in range(4):
        x = 9.0 + i * 0.28
        add_bar(bm, (x - 0.1, -1.0), (x + 0.1, 1.0), 0.05, -0.47, -0.41)
    make_obj("Ribs", bm, M["gold"], root, bevel=0.012)

    # フレームのボルト
    bm = bmesh.new()
    mid = offset_poly(outer, 0.21)
    for idx in (3, 8, 13, 19, 25, 34, 42, 52, 60, 70, 79, 88):
        add_bolt(bm, mid[idx][0], mid[idx][1], Y_FRONT, 0.075, 0.05)
    make_obj("FrameBolts", bm, M["silver"], root, bevel=0.01)


def build_pivot(root, M):
    """ピボット：金のリング・銀の円盤・シアンのネオンリング・金のキャップ"""
    ring_o = arc(0, 0, 1.05, 0, 360, 48)[:-1]
    ring_i = arc(0, 0, 0.80, 0, 360, 48)[:-1]
    bm = bmesh.new()
    add_ring(bm, ring_o, ring_i, -0.64, -0.42)
    make_obj("PivotRing", bm, M["gold"], root, bevel=0.03, segments=3)
    bm = bmesh.new()
    add_cyl(bm, 0, 0, 0.80, -0.56, -0.42, 48)
    make_obj("PivotDisc", bm, M["silver"], root, bevel=0.02)
    bm = bmesh.new()
    add_ring(bm, arc(0, 0, 0.64, 0, 360, 48)[:-1], arc(0, 0, 0.55, 0, 360, 48)[:-1], -0.585, -0.54)
    make_obj("PivotNeon", bm, M["glowB"], root)
    bm = bmesh.new()
    add_cyl(bm, 0, 0, 0.40, -0.72, -0.54, 36)
    make_obj("PivotCap", bm, M["gold"], root, bevel=0.025, segments=3)
    bm = bmesh.new()
    add_prism(bm, hex_poly(0, 0, 0.19, 0), -0.725, -0.69)
    make_obj("PivotSocket", bm, M["black"], root)
    # 目盛り（リングの外周に小さな刻み）
    bm = bmesh.new()
    for i in range(24):
        a = math.tau * i / 24
        c, s = math.cos(a), math.sin(a)
        add_bar(bm, (0.86 * c, 0.86 * s), (0.96 * c, 0.96 * s), 0.018, -0.655, -0.62)
    make_obj("PivotTicks", bm, M["black"], root)


def build_mechanism(root, M):
    """窓の中：金のコイルバネ・ガイドロッド・ギア・ロックバー・ネオンの発光バー"""
    cz, cy = -0.28, -0.31
    tube("Spring", helix(4.15, 7.55, cy, cz, 0.33, SPRING_TURNS), 0.065, M["gold"], root)
    bm = bmesh.new()
    add_cyl_axis(bm, Vector((3.7, cy, cz)), Vector((8.0, cy, cz)), 0.085, 16)
    add_cyl_axis(bm, Vector((3.95, cy, cz)), Vector((4.25, cy, cz)), 0.42, 24)
    add_cyl_axis(bm, Vector((7.45, cy, cz)), Vector((7.75, cy, cz)), 0.42, 24)
    make_obj("SpringHardware", bm, M["silver"], root, bevel=0.02)

    bm = bmesh.new()
    add_prism(bm, gear_poly(5.0, 0.62, 0.52, 0.42, GEAR_TEETH), -0.34, -0.22)
    add_prism(bm, gear_poly(6.15, 0.74, 0.32, 0.25, max(6, GEAR_TEETH // 2)), -0.34, -0.22)
    make_obj("Gears", bm, M["silver"], root, bevel=0.012)
    bm = bmesh.new()
    add_ring(bm, arc(5.0, 0.62, 0.30, 0, 360, 32)[:-1], arc(5.0, 0.62, 0.20, 0, 360, 32)[:-1], -0.355, -0.33)
    add_ring(bm, arc(6.15, 0.74, 0.17, 0, 360, 24)[:-1], arc(6.15, 0.74, 0.10, 0, 360, 24)[:-1], -0.355, -0.33)
    make_obj("GearNeon", bm, M["glowA"], root)
    bm = bmesh.new()
    add_cyl(bm, 5.0, 0.62, 0.10, -0.40, -0.33, 16)
    add_cyl(bm, 6.15, 0.74, 0.06, -0.38, -0.33, 12)
    make_obj("GearHubs", bm, M["gold"], root)

    bm = bmesh.new()
    add_box(bm, 4.1, 7.3, -0.34, -0.22, -1.08, -0.84)
    make_obj("LockBar", bm, M["dark"], root, bevel=0.025)
    bm = bmesh.new()
    for x in (4.4, 5.7, 7.0):
        add_bolt(bm, x, -0.96, -0.34, 0.06, 0.05)
    make_obj("LockBolts", bm, M["gold"], root)
    bm = bmesh.new()
    add_box(bm, 3.9, 8.0, -0.235, -0.205, 0.99, 1.08)
    add_box(bm, 3.9, 8.0, -0.235, -0.205, -1.17, -1.12)
    make_obj("WindowNeon", bm, M["glowB"], root)


def build_pommel(root, M):
    cx = 11.15
    bm = bmesh.new()
    add_ring(bm, hex_poly(cx, 0, 0.92), hex_poly(cx, 0, 0.74), -0.60, -0.40)
    make_obj("PommelFrame", bm, M["gold"], root, bevel=0.03, segments=2)
    bm = bmesh.new()
    add_prism(bm, hex_poly(cx, 0, 0.74), -0.54, -0.40)
    make_obj("PommelFace", bm, M["panel"], root, bevel=0.02)
    bm = bmesh.new()
    add_ring(bm, hex_poly(cx, 0, 0.55), hex_poly(cx, 0, 0.48), -0.565, -0.52)
    make_obj("PommelNeon", bm, M["glowA"], root)
    bm = bmesh.new()
    add_cyl(bm, cx, 0, 0.17, -0.62, -0.54, 24)
    make_obj("PommelHole", bm, M["gold"], root, bevel=0.015)


def build_thumb_stud(root, M):
    bm = bmesh.new()
    add_cyl(bm, -2.35, 1.0, 0.34, -0.5, -0.12, 32)
    make_obj("StudRing", bm, M["dark"], root, bevel=0.04, segments=3)
    bm = bmesh.new()
    add_cyl(bm, -2.35, 1.0, 0.2, -0.53, -0.45, 24)
    make_obj("StudTop", bm, M["gold"], root, bevel=0.02)
    bm = bmesh.new()
    add_ring(bm, arc(-2.35, 1.0, 0.27, 0, 360, 24)[:-1], arc(-2.35, 1.0, 0.23, 0, 360, 24)[:-1], -0.505, -0.47)
    make_obj("StudNeon", bm, M["glowB"], root)


def helix(x0, x1, cy, cz, r, turns, per=14):
    n = int(turns * per)
    return [Vector((x0 + (x1 - x0) * i / n,
                    cy + r * math.cos(i / n * turns * math.tau),
                    cz + r * math.sin(i / n * turns * math.tau))) for i in range(n + 1)]


def build_knife():
    root = link_obj(bpy.data.objects.new("Knife", None))
    gold = steel_material("Gold", GOLD_COLOR, GOLD_ROUGH)
    M = {
        "blade": steel_material("Blade", BLADE_COLOR, BLADE_ROUGH),
        "gold": gold,
        "goldplate": steel_material("GoldPlate", (1.0, 0.8, 0.32, 1.0), 0.3),
        "silver": steel_material("Silver", SILVER_COLOR, 0.22),
        "dark": steel_material("DarkMetal", DARK_COLOR, 0.35),
        "black": principled("Black", (0.004, 0.004, 0.006, 1.0), 0.0, 0.6),
        "panel": panel_material(),
        "glowA": glow_material("GlowA", GLOW_A),
        "glowB": glow_material("GlowB", GLOW_B),
    }
    build_blade(root, M)
    build_blade_inlays(root, M)
    build_handle(root, M)
    build_pivot(root, M)
    build_mechanism(root, M)
    build_pommel(root, M)
    build_thumb_stud(root, M)
    # 見せる面（-Y）を上にして床に寝かせる。奥のプレートの面が床に着く高さ
    root.rotation_euler = (math.radians(-90), 0, math.radians(ANGLE))
    root.location = (0, 0, 0.45)
    return root


def knife_outline():
    """設計図用：刃とハンドルの輪郭（XZ平面）"""
    blade = [pos(i / 60, 0.0) for i in range(61)]
    blade += [pos(i / 60, 1.0) for i in range(60, -1, -1)]
    return blade, handle_outline()


# ---------------------------------------------------------------
# 床の設計図・光の粒
# ---------------------------------------------------------------
def build_blueprint(center, span):
    if BLUEPRINT_STRENGTH <= 0:
        return
    mat = glow_material("Blueprint", (0.1, 0.55, 1.0, 1.0), BLUEPRINT_STRENGTH)
    blade, handle = knife_outline()
    z0 = 0.015
    r = 0.02 * max(1.0, span / 20.0)

    def draw(poly, ox, oy, ang, sc, sz=1.0, closed=True):
        c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        pts = []
        for x, z in poly:
            x, z = x * sc, z * sc * sz
            pts.append(Vector((ox + x * c - z * s, oy + x * s + z * c, z0)))
        if closed:
            pts.append(pts[0])
        tube("BP", pts, r, mat, None)

    def line(a, b):
        tube("BPline", [Vector((a[0], a[1], z0)), Vector((b[0], b[1], z0))], r * 0.7, mat, None)

    cx, cy = center.x, center.y
    u = span / 20.0
    # 大きな輪郭（左下）：ナイフと同じ向き
    for poly in (blade, handle):
        draw(poly, cx - 4.4 * u, cy - 3.8 * u, ANGLE, 0.52 * u)
    # 側面図（右上に2つ）：Zを薄くつぶした輪郭
    for k, oy in enumerate((6.6, 4.2)):
        for poly in (blade, handle):
            draw(poly, cx + 1.2 * u, cy + oy * u, 0, 0.34 * u, 0.55 if k == 0 else 0.3)
    # 寸法線
    ox = cx + 1.2 * u
    for oy, dy in ((6.6, 1.2), (4.2, 0.9)):
        y = cy + (oy - dy) * u
        x0, x1 = ox - 10.8 * 0.34 * u, ox + 12.55 * 0.34 * u
        line((x0, y), (x1, y))
        for x in (x0, x1):
            line((x, y - 0.18 * u), (x, y + 0.18 * u))
    # 縦の寸法線
    xv = cx + 6.6 * u
    line((xv, cy + 3.0 * u), (xv, cy + 7.2 * u))
    for y in (3.0, 7.2):
        line((xv - 0.2 * u, cy + y * u), (xv + 0.2 * u, cy + y * u))
    # ピボットの丸印
    for rr, ox2, oy2 in ((0.9, cx + 1.2 * u, cy + 6.6 * u), (0.7, cx + 1.2 * u, cy + 4.2 * u)):
        pts = [Vector((ox2 + rr * 0.34 * u * math.cos(a / 24 * math.tau), oy2 + rr * 0.34 * u * math.sin(a / 24 * math.tau), z0))
               for a in range(25)]
        tube("BPpivot", pts, r, mat, None)
    # 文字
    for txt, (tx, ty), size, rot in (("K-01  CYBERNETIC FOLDER", (cx - 5.6 * u, cy - 9.6 * u), 0.5 * u, 0),
                                     ("L = 235 mm", (cx + 2.0 * u, cy + 8.3 * u), 0.5 * u, 0),
                                     ("32K", (cx + 7.0 * u, cy + 5.0 * u), 0.6 * u, 0)):
        cu = bpy.data.curves.new("BPtext", "FONT")
        cu.body = txt
        cu.size = size
        cu.materials.append(mat)
        ob = link_obj(bpy.data.objects.new("BPtext", cu))
        ob.location = (tx, ty, z0)
        ob.rotation_euler = (0, 0, math.radians(rot))


def build_sparkles(center, span):
    if SPARKLES <= 0:
        return
    rnd = random.Random(7)
    mats = [glow_material("SparkGold", GOLD_COLOR, 9.0), glow_material("SparkCyan", GLOW_B, 7.0),
            glow_material("SparkMagenta", GLOW_A, 7.0)]
    for i in range(SPARKLES):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=rnd.uniform(0.05, 0.16) * span / 20.0)
        me = bpy.data.meshes.new("Spark")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mats[i % 3 if i % 3 else rnd.choice((0, 0, 1, 2))])
        ob = link_obj(bpy.data.objects.new("Spark", me))
        ob.location = (center.x + rnd.uniform(-0.55, 0.55) * span, center.y + rnd.uniform(-0.62, 0.62) * span,
                       rnd.uniform(1.0, 5.0) * span / 20.0)
        ob.visible_shadow = False


# ---------------------------------------------------------------
# ステージ・ライト・カメラ
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -90 + t * 2 * 120, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 30 + math.sin(a) * 14, 14 - math.cos(a) * 14
        prof.append((y, z))
    prof.append((44, 80))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-120, 120)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    me = bpy.data.meshes.new("Backdrop")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(floor_material())
    return link_obj(bpy.data.objects.new("Backdrop", me))


def build_lights_camera(target_loc, span):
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
    k = span / 20.0
    area("Key", t + Vector((-8.0, -6.0, 12.0)) * k, 5200 * k * k, 4.0 * k, (0.85, 0.9, 1.0))
    area("TopStrip", t + Vector((2.0, 7.0, 15.0)) * k, 1900 * k * k, 24.0 * k, (0.9, 0.94, 1.0), size_y=0.7 * k)
    area("RimMagenta", t + Vector((-13.0, 4.0, 5.0)) * k, 3600 * k * k, 1.0 * k, (1.0, 0.15, 0.6), size_y=14.0 * k)
    area("RimCyan", t + Vector((13.0, 2.0, 5.0)) * k, 3000 * k * k, 1.0 * k, (0.15, 0.8, 1.0), size_y=14.0 * k)
    area("Fill", t + Vector((3.0, -14.0, 8.0)) * k, 500 * k * k, 10.0 * k)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 70
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = t + Vector((0.0, -0.38, 0.925)) * (span * CAM_DIST)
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
    bg.inputs["Color"].default_value = (0.02, 0.015, 0.045, 1.0)
    bg.inputs["Strength"].default_value = 0.35


def world_bounds(root):
    """メッシュ全体のワールド座標のバウンディングボックス"""
    pts = []
    for ob in root.children:
        if ob.type == "MESH":
            pts += [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx



# ---------------------------------------------------------------
def main():
    clear_scene()
    knife = build_knife()
    build_stage()
    bpy.context.view_layer.update()
    mn, mx = world_bounds(knife)
    center = (mn + mx) / 2
    center.z = 0.0
    span = max(mx.x - mn.x, mx.y - mn.y) * 1.0
    print("bounds:", tuple(round(v, 2) for v in mn), tuple(round(v, 2) for v in mx), "span", round(span, 2))
    build_blueprint(center, span)
    build_sparkles(center, span)
    build_lights_camera(tuple(center), span)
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
