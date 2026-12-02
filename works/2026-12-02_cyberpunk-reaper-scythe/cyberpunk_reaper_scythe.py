"""
Blender制作日記 2026-12-02 : サイバーパンクな死神の鎌 (Cyberpunk Reaper Scythe)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cyberpunk_reaper_scythe.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 長い柄と大きな三日月形の刃を持つ、架空のSF風の死神の鎌（既存キャラ・製品の再現ではない）
  - 刃は「曲率が先端ほど強くなる中心線」を数値積分で作り、幅（先細り）と断面（背のベベル＋刃先へ向かう楔）を
    格子状に並べたメッシュ。刃先に沿ってマゼンタに光るライン、面にシアンの点線
  - ハブ（円盤）・ブレース（支え棒）・反応炉セル・ケーブルを巻いた柄・槍状の石突きでメカっぽく
  - 暗いホリゾントの床にうっすらネオンのグリッド。刃先からデータの欠片（キューブ）が散る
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
STEEL_COLOR = (0.34, 0.37, 0.46, 1.0)    # 刃・金具の金属色（青みの銀）
STEEL_ROUGH = 0.2                        # 金属の粗さ
DARK_COLOR = (0.035, 0.04, 0.058, 1.0)   # 暗い金属（柄の芯など）
PANEL_COLOR = (0.03, 0.02, 0.07, 1.0)    # 外装パネル（深い紺紫）
GRIP_COLOR = (0.012, 0.014, 0.022, 1)    # グリップ（ゴム）
GLOW_A = (1.0, 0.03, 0.26, 1.0)          # 発光色A（赤みのマゼンタ：刃先・ハブ）
GLOW_B = (0.03, 0.75, 1.0, 1.0)          # 発光色B（シアン：柄・点線）
GLOW_STRENGTH = 6.5                      # 発光の強さ（上げすぎると白く飛ぶ）
CAVITY = 0.65                            # 溝の奥の汚れの濃さ
BRUSH_STRENGTH = 0.08                    # ヘアラインの凹凸の強さ
HEX_SCALE = 10.0                         # 外装の六角セルの細かさ
BLADE_LEN = 12.5                         # 刃の長さ（中心線の弧長）
BLADE_W = 3.2                            # 刃の根元の幅
CURL_START = 0.04                        # 刃の曲がり（根元の曲率）
CURL_END = 0.46                          # 刃の曲がり（先端の曲率。大きいほど先端が内側へ巻く）
SERRATION = 0.30                         # 刃先のギザギザの深さ（刃幅に対する割合。0で滑らか）
TEETH = 9                                # ギザギザの数
SPIKE_LEN = 1.4                          # 背のトゲの長さ
BLADE_SIDE = -1                          # 刃が伸びる側（-1: 左, 1: 右）
FRAGMENTS = 34                           # 刃先から散るキューブの数
ANGLE = -24.0                            # 床の上での向き（度）
FLOOR_COLOR = (0.012, 0.014, 0.03, 1.0)  # 床・背景の色（暗い紺）
GRID_STRENGTH = 0.3                      # 床のネオングリッドの強さ（0で消す）
FSTOP = 5.6                              # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ

# 寸法（1ユニット = 10cm）。ローカル座標：+Z が柄の上、-Y が見せる面
R0 = 0.26                                # 柄の基本半径
HZ = 8.0                                 # ハブ（刃の付け根の円盤）の中心Z
BLADE_X0 = 0.3                           # 刃の根元のX（柄の軸からの距離）
BLADE_Z0 = HZ + 0.1                      # 刃の根元のZ
BLADE_A = 0.30                           # 刃幅のうち背（外側）が占める割合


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
    m = principled("Floor", FLOOR_COLOR, 0.0, 0.4)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    set_input(b, ["Specular IOR Level", "Specular"], 0.7)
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
# 刃（曲率が先端ほど強くなる中心線＋先細りの幅＋楔の断面）
# ---------------------------------------------------------------
def make_curve(n=240):
    """中心線（XZ平面）。ローカル座標で根元から先端へ。(x, z, 向きの角度) のリスト"""
    out = []
    th = 0.0
    x, z = BLADE_SIDE * BLADE_X0, BLADE_Z0
    ds = BLADE_LEN / n
    for i in range(n + 1):
        t = i / n
        k = CURL_START + (CURL_END - CURL_START) * t * t
        out.append((x, z, th))
        mid = th + k * ds * 0.5
        x += BLADE_SIDE * math.cos(mid) * ds
        z -= math.sin(mid) * ds
        th += k * ds
    return out


CURVE = []

# 断面：u=0 が背（外側）、u=1 が刃先（内側）。背は厚く、刃先へ楔状に薄く
U_TAB = [0.0, 0.05, 0.19, 0.23, 0.45, 0.72, 1.0]
H_TAB = [0.060, 0.105, 0.112, 0.070, 0.050, 0.026, 0.0]
SPINE_J = 3          # u が U_TAB[0..3]（背のアーマー部）の面は別マテリアル


def hprof(u):
    for i in range(len(U_TAB) - 1):
        if u <= U_TAB[i + 1]:
            a = (u - U_TAB[i]) / (U_TAB[i + 1] - U_TAB[i])
            return H_TAB[i] + (H_TAB[i + 1] - H_TAB[i]) * a
    return 0.0


def hscale(t):
    return 0.45 + 0.55 * (1.0 - t)


def blade_width(t):
    heel = 0.55 + 0.45 * min(1.0, t / 0.2) ** 0.7        # 根元は細く、すぐ広がる
    return BLADE_W * heel * max(0.0, 1.0 - t ** 1.5) ** 0.85


def serr(t):
    """刃先のギザギザ：ゆっくり引っ込んで、先端側でストンと戻る（歯が先端向きに尖る）"""
    if t < 0.14 or t > 0.97:
        return 0.0
    return SERRATION * (1.0 - (t * TEETH) % 1.0) * (1.0 - t) ** 0.4


def frame(t):
    f = min(max(t, 0.0), 1.0) * (len(CURVE) - 1)
    i = min(int(f), len(CURVE) - 2)
    a = f - i
    x0, z0, t0 = CURVE[i]
    x1, z1, t1 = CURVE[i + 1]
    th = t0 + (t1 - t0) * a
    return (x0 + (x1 - x0) * a, z0 + (z1 - z0) * a,
            (BLADE_SIDE * math.sin(th), math.cos(th)), blade_width(t), th)


def bpos(t, u, lift=0.0, top=True):
    """刃の表面上の点。top=True が見せる面（-Y）"""
    x, z, n, W, _ = frame(t)
    lat = W * (BLADE_A - u)
    if u > 0.7:
        lat += W * serr(t) * ((u - 0.7) / 0.3) ** 2
    h = hprof(u) * hscale(t) + lift
    return (x + n[0] * lat, -h if top else h, z + n[1] * lat)


def build_blade(root, M):
    N = 420
    bm = bmesh.new()
    mcount = len(U_TAB)
    top = [[bm.verts.new(bpos(i / N, u)) for u in U_TAB] for i in range(N + 1)]
    bot = []
    for i in range(N + 1):
        row = [bm.verts.new(bpos(i / N, u, top=False)) for u in U_TAB[:-1]]
        row.append(top[i][-1])           # 刃先は上下で同じ頂点
        bot.append(row)
    for i in range(N):
        for j in range(mcount - 1):
            f = bm.faces.new((top[i][j], top[i][j + 1], top[i + 1][j + 1], top[i + 1][j]))
            f.material_index = 1 if j < SPINE_J else 0
            f = bm.faces.new((bot[i][j], bot[i + 1][j], bot[i + 1][j + 1], bot[i][j + 1]))
            f.material_index = 1 if j < SPINE_J else 0
        bm.faces.new((top[i][0], bot[i][0], bot[i + 1][0], top[i + 1][0])).material_index = 1
    for i in (0, N):    # 根元と先端のふた
        bm.faces.new(list(top[i]) + list(reversed(bot[i][:-1])))
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    ob = make_obj("Blade", bm, [M["steel"], M["panel"]], root)
    md = ob.modifiers.new("Split", "EDGE_SPLIT")
    md.split_angle = math.radians(28)

    # 背のリベット
    bm = bmesh.new()
    t = 0.07
    while t < 0.88:
        x, y, z = bpos(t, 0.115, 0.0)
        add_cyl_axis(bm, (x, y + 0.01, z), (x, y - 0.045, z), 0.05 * (1.0 - t * 0.5), 16)
        t += 0.062
    make_obj("Rivets", bm, M["chrome"], root, bevel=0.006)


def strip(root, name, mat, t0, t1, u_a=None, u_b=None, uc=None, hw=0.03, lift=0.006, step=0.06):
    """刃の表面に貼る細い発光帯。u_a〜u_b（刃幅に比例）か、uc を中心に絶対幅 hw"""
    n = max(2, int((t1 - t0) * BLADE_LEN / step))
    bm = bmesh.new()
    ra, rb = [], []
    for i in range(n + 1):
        t = t0 + (t1 - t0) * i / n
        if u_a is not None:
            ua, ub = u_a, u_b
        else:
            du = hw / max(blade_width(t), 1e-3)
            ua, ub = max(0.0, uc - du), min(1.0, uc + du)
        ra.append(bm.verts.new(bpos(t, ua, lift)))
        rb.append(bm.verts.new(bpos(t, ub, lift)))
    for i in range(n):
        bm.faces.new((ra[i], rb[i], rb[i + 1], ra[i + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    return make_obj(name, bm, mat, root, smooth=False)


def build_spikes(root, M):
    """背に並ぶ反ったトゲと、根元の内側に突き出る大きなかぎ爪"""
    bm = bmesh.new()
    t = 0.09
    while t < 0.82:
        x, z, n, W, th = frame(t)
        tang = (BLADE_SIDE * math.cos(th), -math.sin(th))
        bx, bz = x + n[0] * W * BLADE_A, z + n[1] * W * BLADE_A
        s = SPIKE_LEN * (0.2 + 0.8 * (1.0 - t) ** 0.9)
        a = (bx - n[0] * 0.08 - tang[0] * 0.3 * s, bz - n[1] * 0.08 - tang[1] * 0.3 * s)
        b = (bx - n[0] * 0.08 + tang[0] * 0.3 * s, bz - n[1] * 0.08 + tang[1] * 0.3 * s)
        apex = (bx + n[0] * 1.0 * s + tang[0] * 0.95 * s, bz + n[1] * 1.0 * s + tang[1] * 0.95 * s)
        add_prism(bm, [a, b, apex], -0.085, 0.085)
        t += 0.95 * s / BLADE_LEN + 0.01
    make_obj("Spikes", bm, M["chrome"], root, bevel=0.012)
    # かぎ爪（内側の根元）
    p1 = bpos(0.10, 1.0)
    p2 = bpos(0.27, 1.0)
    x, z, n, W, th = frame(0.18)
    tang = (BLADE_SIDE * math.cos(th), -math.sin(th))
    mx, mz = (p1[0] + p2[0]) / 2, (p1[2] + p2[2]) / 2
    apex = (mx - n[0] * 2.4 + tang[0] * 0.9, mz - n[1] * 2.4 + tang[1] * 0.9)
    bm = bmesh.new()
    add_prism(bm, [(p1[0] - n[0] * 0.05, p1[2] - n[1] * 0.05), (p2[0] - n[0] * 0.05, p2[2] - n[1] * 0.05), apex], -0.11, 0.11)
    make_obj("Claw", bm, M["chrome"], root, bevel=0.015)
    strip_claw = bmesh.new()
    q1 = (p1[0] * 0.55 + apex[0] * 0.45, p1[2] * 0.55 + apex[1] * 0.45)
    q2 = (p2[0] * 0.55 + apex[0] * 0.45, p2[2] * 0.55 + apex[1] * 0.45)
    add_prism(strip_claw, [(p1[0], p1[2]), apex, (p1[0] + (p2[0] - p1[0]) * 0.07, p1[2] + (p2[2] - p1[2]) * 0.07)], -0.125, -0.10)
    make_obj("ClawGlow", strip_claw, M["glowA"], root, smooth=False)


def build_blade_lights(root, M):
    # 刃先に沿ったマゼンタの光
    strip(root, "EdgeGlow", M["glowA"], 0.04, 0.97, u_a=0.855, u_b=0.935)
    # 面のシアンの点線と細い実線
    t = 0.12
    k = 0
    while t < 0.70:
        ln = 0.050 if k % 3 != 2 else 0.018
        strip(root, "Dash%d" % k, M["glowB"], t, t + ln, uc=0.56, hw=0.026, step=0.03)
        t += ln + 0.026
        k += 1
    strip(root, "Line", M["glowB"], 0.10, 0.80, uc=0.40, hw=0.012)
    # 赤い亀裂のような光（途切れ途切れ）
    for k, (a, b) in enumerate(((0.18, 0.26), (0.30, 0.335), (0.40, 0.53), (0.58, 0.615), (0.66, 0.73))):
        strip(root, "Crack%d" % k, M["glowA"], a, b, uc=0.285, hw=0.02, lift=0.01)
    strip(root, "Line2", M["glowB"], 0.16, 0.46, uc=0.69, hw=0.010)
    # 刃先寄りの目盛り（定規のようなティック）
    t = 0.14
    k = 0
    while t < 0.78:
        strip(root, "Tick%d" % k, M["glowB"], t, t + 0.006, u_a=0.735, u_b=0.80, step=0.02)
        t += 0.026
        k += 1
    # 背のアーマーに沿ったマゼンタの細線
    strip(root, "SpineGlow", M["glowA"], 0.10, 0.72, uc=0.065, hw=0.016, lift=0.012)


# ---------------------------------------------------------------
# 柄・ハブ・ブレース
# ---------------------------------------------------------------
def build_hub(root, M):
    # ハブ（刃の付け根の大きな円盤）
    bm = bmesh.new()
    add_cyl(bm, 0, HZ, 0.82, -0.30, 0.30, 56)
    make_obj("HubDisc", bm, M["panel"], root, bevel=0.025)
    bm = bmesh.new()
    add_ring(bm, arc(0, HZ, 1.0, 0, 360, 56)[:-1], arc(0, HZ, 0.80, 0, 360, 56)[:-1], -0.35, 0.35)
    make_obj("HubRim", bm, M["steel"], root, bevel=0.02)
    bm = bmesh.new()
    add_ring(bm, arc(0, HZ, 0.70, 0, 360, 56)[:-1], arc(0, HZ, 0.62, 0, 360, 56)[:-1], -0.318, -0.30)
    make_obj("HubGlow", bm, M["glowA"], root)
    bm = bmesh.new()
    add_cyl(bm, 0, HZ, 0.50, -0.36, -0.30, 40)
    make_obj("HubInner", bm, M["dark"], root, bevel=0.015)
    bm = bmesh.new()
    add_prism(bm, arc(0, HZ, 0.24, 0, 360, 6)[:-1], -0.42, -0.36)
    make_obj("HubHex", bm, M["chrome"], root, bevel=0.012)
    bm = bmesh.new()
    add_cyl(bm, 0, HZ, 0.1, -0.43, -0.415, 24)
    make_obj("HubCore", bm, M["glowB"], root)
    bm = bmesh.new()
    for k in range(8):
        a = math.radians(22.5 + k * 45)
        add_bolt(bm, 0.9 * math.cos(a), HZ + 0.9 * math.sin(a), -0.35)
    make_obj("HubBolts", bm, M["chrome"], root, bevel=0.005)
    # ハブの上下のカラーと、槍状の頭
    bm = bmesh.new()
    add_frustum(bm, (0, 0, HZ - 1.25), (0, 0, HZ - 0.85), R0 * 1.7, R0 * 1.7, 32)
    add_frustum(bm, (0, 0, HZ + 0.85), (0, 0, HZ + 1.2), R0 * 1.7, R0 * 1.7, 32)
    make_obj("HubCollars", bm, M["steel"], root, bevel=0.015)
    bm = bmesh.new()
    add_frustum(bm, (0, 0, HZ + 1.2), (0, 0, HZ + 1.75), R0 * 1.25, R0 * 1.0, 32)
    add_frustum(bm, (0, 0, HZ + 1.75), (0, 0, HZ + 3.5), R0 * 1.0, 0.0, 32)
    make_obj("SpearHead", bm, M["chrome"], root, bevel=0.01)
    bm = bmesh.new()
    add_frustum(bm, (0, 0, HZ + 1.55), (0, 0, HZ + 1.62), R0 * 1.18, R0 * 1.18, 32)
    make_obj("SpearGlow", bm, M["glowB"], root)


def build_brace(root, M):
    """柄から刃の内側へ渡す支え棒"""
    sx, sz = 0.0, HZ - 1.5
    x, z, n, W, th = frame(0.40)
    lat = W * (BLADE_A - 0.86)
    ex, ez = x + n[0] * lat, z + n[1] * lat
    bm = bmesh.new()
    add_frustum(bm, (sx, 0, sz), (ex, 0, ez), 0.075, 0.075, 16)
    make_obj("Brace", bm, M["chrome"], root, bevel=0.005)
    d = Vector((ex - sx, ez - sz)).normalized()
    bm = bmesh.new()
    # 刃側のクランプと柄側のカラー
    add_prism(bm, [(ex - 0.2 * d.x - 0.14 * d.y, ez - 0.2 * d.y + 0.14 * d.x),
                   (ex - 0.2 * d.x + 0.14 * d.y, ez - 0.2 * d.y - 0.14 * d.x),
                   (ex + 0.1 * d.x + 0.14 * d.y, ez + 0.1 * d.y - 0.14 * d.x),
                   (ex + 0.1 * d.x - 0.14 * d.y, ez + 0.1 * d.y + 0.14 * d.x)], -0.16, 0.16)
    add_frustum(bm, (sx - 0.0, 0, sz - 0.12), (sx, 0, sz + 0.12), R0 * 1.55, R0 * 1.55, 24)
    make_obj("BraceClamps", bm, M["dark"], root, bevel=0.012)
    # 棒の途中の光る輪
    bm = bmesh.new()
    for f in (0.35, 0.55, 0.75):
        px, pz = sx + (ex - sx) * f, sz + (ez - sz) * f
        add_frustum(bm, (px - d.x * 0.03, 0, pz - d.y * 0.03), (px + d.x * 0.03, 0, pz + d.y * 0.03), 0.1, 0.1, 20)
    make_obj("BraceGlow", bm, M["glowB"], root)


def build_shaft(root, M):
    def zc(z0, z1, r, mat, bevel=0.01, name="Seg", n=32):
        bm = bmesh.new()
        add_frustum(bm, (0, 0, z0), (0, 0, z1), r, r, n)
        make_obj(name, bm, M[mat], root, bevel=bevel)

    ztop = HZ - 1.0
    zc(-5.6, ztop, R0 * 0.75, "dark", 0.0, "Core")
    # 石突き（槍状）
    bm = bmesh.new()
    add_frustum(bm, (0, 0, -7.4), (0, 0, -5.9), 0.0, R0 * 1.1, 24)
    add_frustum(bm, (0, 0, -5.9), (0, 0, -5.55), R0 * 1.5, R0 * 1.5, 32)
    make_obj("Butt", bm, M["chrome"], root, bevel=0.01)
    zc(-5.9, -5.82, R0 * 1.58, "glowB", 0.0, "ButtGlow")
    # グリップ A / B
    zc(-5.5, -3.4, R0 * 1.25, "grip", 0.008, "GripA")
    zc(-0.1, 1.5, R0 * 1.25, "grip", 0.008, "GripB")
    # カラー
    bm = bmesh.new()
    for z in (-3.4, -0.4, 1.5, 5.8):
        add_frustum(bm, (0, 0, z), (0, 0, z + 0.2), R0 * 1.55, R0 * 1.55, 32)
    make_obj("Collars", bm, M["steel"], root, bevel=0.015)
    # 光る輪
    bm = bmesh.new()
    for z in (-3.0, 1.85, 5.5):
        add_frustum(bm, (0, 0, z), (0, 0, z + 0.06), R0 * 1.3, R0 * 1.3, 32)
    make_obj("GlowRings", bm, M["glowB"], root)
    # 金属の区間
    zc(-2.8, -0.4, R0 * 0.95, "steel", 0.008, "SteelA")
    zc(1.7, 2.0, R0 * 0.95, "steel", 0.008, "SteelB")
    zc(4.1, 5.8, R0 * 0.95, "steel", 0.008, "SteelC")
    # 反応炉セル（光る芯＋プレート＋リブ）
    bm = bmesh.new()
    add_frustum(bm, (0, 0, 2.0), (0, 0, 2.14), R0 * 2.1, R0 * 2.1, 32)
    add_frustum(bm, (0, 0, 3.86), (0, 0, 4.0), R0 * 2.1, R0 * 2.1, 32)
    make_obj("CellPlates", bm, M["steel"], root, bevel=0.015)
    bm = bmesh.new()
    for k in range(6):
        a = math.tau * (k + 0.5) / 6
        px, py = R0 * 1.55 * math.cos(a), R0 * 1.55 * math.sin(a)
        add_frustum(bm, (px, py, 2.1), (px, py, 3.9), 0.055, 0.055, 12)
    make_obj("CellRibs", bm, M["dark"], root, bevel=0.005)
    bm = bmesh.new()
    add_frustum(bm, (0, 0, 2.14), (0, 0, 3.86), R0 * 1.05, R0 * 1.05, 32)
    make_obj("CellCore", bm, M["glowB"], root)
    # 柄に巻いたシアンのケーブル
    pts = []
    n = 320
    for k in range(n + 1):
        f = k / n
        a = f * 6.0 * math.tau
        z = -2.7 + f * 2.2
        pts.append(Vector((R0 * 1.12 * math.cos(a), R0 * 1.12 * math.sin(a), z)))
    tube("Cable", pts, 0.032, M["glowB"], root)
    # 柄の見せる面のインジケーターLED
    bm = bmesh.new()
    for k in range(4):
        add_box(bm, -0.05, 0.05, -R0 * 1.0 - 0.05, -R0 * 1.0 + 0.02, 4.35 + k * 0.32, 4.35 + k * 0.32 + 0.14)
    make_obj("Leds", bm, M["glowA"], root, bevel=0.006)


def build_fragments(root, M):
    """刃先から散るデータの欠片（キューブ）。先端の接線方向に向かうほど小さく、まばらに"""
    rng = random.Random(7)
    x, z, n, W, th = frame(1.0)
    heading = Vector((BLADE_SIDE * math.cos(th), -math.sin(th)))
    side = Vector((n[0], n[1]))
    bmA, bmB = bmesh.new(), bmesh.new()
    for i in range(FRAGMENTS):
        f = rng.random() ** 1.6
        dist = 0.3 + f * 4.0
        off = rng.uniform(-0.5, 0.5) * (0.3 + dist * 0.35)
        p = Vector((x, z)) + heading * dist + side * off
        y = -rng.uniform(0.0, 0.8) * (0.4 + f)
        size = max(0.03, rng.uniform(0.06, 0.2) * (1.0 - f * 0.65))
        rot = Matrix.Rotation(rng.uniform(0, 3), 4, "X") @ Matrix.Rotation(rng.uniform(0, 3), 4, "Y") \
            @ Matrix.Rotation(rng.uniform(0, 3), 4, "Z")
        bm = bmA if rng.random() < 0.7 else bmB
        bmesh.ops.create_cube(bm, size=size, matrix=Matrix.Translation((p.x, y, p.y)) @ rot)
    make_obj("FragmentsA", bmA, M["glowA"], root, smooth=False)
    make_obj("FragmentsB", bmB, M["glowB"], root, smooth=False)


def build_scythe():
    global CURVE
    CURVE = make_curve()
    root = link_obj(bpy.data.objects.new("Scythe", None))
    M = {
        "steel": steel_material("Steel", STEEL_COLOR, STEEL_ROUGH),
        "chrome": steel_material("Chrome", tuple(min(1, c * 1.3) for c in STEEL_COLOR[:3]) + (1,), 0.1),
        "dark": steel_material("DarkMetal", DARK_COLOR, 0.3),
        "panel": panel_material(),
        "grip": grip_material(),
        "glowA": glow_material("GlowA", GLOW_A),
        "glowB": glow_material("GlowB", GLOW_B),
    }
    build_blade(root, M)
    build_blade_lights(root, M)
    build_spikes(root, M)
    build_hub(root, M)
    build_brace(root, M)
    build_shaft(root, M)
    build_fragments(root, M)
    # 見せる面（-Y）を上にして床に寝かせる。いちばん張り出した部分の分だけ浮かせる
    root.rotation_euler = (math.radians(-90), 0, math.radians(ANGLE))
    root.location = (0, 0, 0.58)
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
    cam.location = t + Vector((0.0, -0.38, 0.925)) * (span * 1.9)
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
    bg.inputs["Strength"].default_value = 0.6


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
    scythe = build_scythe()
    build_stage()
    bpy.context.view_layer.update()
    mn, mx = world_bounds(scythe)
    center = (mn + mx) / 2
    center.z = 0.0
    span = max(mx.x - mn.x, mx.y - mn.y) * 1.0
    print("bounds:", tuple(round(v, 2) for v in mn), tuple(round(v, 2) for v in mx), "span", round(span, 2))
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
