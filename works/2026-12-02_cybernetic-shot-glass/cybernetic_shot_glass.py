"""
Blender制作日記 2026-12-02 : サイバネティック・ショットグラス (Cybernetic Shot Glass)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_shot_glass.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 段ごとに半ピッチずらした多角形リングを三角形でつなぎ、カットクリスタルの外形を作る
  - 上面の平らなリムから U 字のカップを掘り込んだ「1枚の閉じたメッシュ」
  - 底に光るデータクリスタル（ターコイズの破片）を封入、そこから回路パターンの光る配線を
    ガラスの肉厚の中に這わせる
  - 中身はアンバーのウイスキー（カップの断面を内側へオフセット、Volume Absorption で着色）
  - ガンメタルの台座と LED、黒い鏡面のホリゾント、シアン／マゼンタのリムライト
  - ガラスは Principled BSDF の分光（Dispersion）で虹色のきらめき
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import random
import sys
from mathutils import Vector

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
GLOW_COLOR = (0.0, 0.85, 1.0, 1.0)       # 回路・コア・LED の発光色（シアン）
GLOW_STRENGTH = 3.5                      # コア・LED の発光の強さ
TRACE_STRENGTH = 1.0                     # 配線の発光（ガラスの中で何重にも映るので控えめに）
CORE_COLOR = (0.05, 0.75, 0.62, 1.0)     # データクリスタル（ターコイズ）
LIQUID_COLOR = (1.0, 0.55, 0.16, 1.0)    # 中身（アンバーのウイスキー）
LIQUID_DENSITY = 2.2                     # 液体の濃さ
FILL_RATIO = 0.55                        # 液体の量（カップの深さに対する割合、0で空）
DISPERSION_ABBE = 18.0                   # 分光の強さ（アッベ数：小さいほど虹色が強い）
FACET_SIDES = 16                         # 外周のカット面の数
FACET_ROWS = 10                          # 縦のカット段数
TRACE_COUNT = 8                          # 光る配線の本数
METAL_COLOR = (0.10, 0.11, 0.13, 1.0)    # 台座のガンメタル
FLOOR_COLOR = (0.006, 0.008, 0.016, 1.0) # 床・背景（黒に近い紺）
RIM_LEFT = (0.2, 0.8, 1.0)               # 左リムライト（シアン）
RIM_RIGHT = (1.0, 0.25, 0.75)            # 右リムライト（マゼンタ）
FSTOP = 4.0                              # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ
SEED = 7

# 形の固定寸法
Z0 = 0.10            # ガラスの底
H = 2.0              # ガラスの高さ
Z_TOP = Z0 + H
CUP_R = 0.54         # カップ上端の内半径
CUP_DEPTH = 1.18     # カップの深さ
CUP_SEG = 64         # カップの分割数
TRACE_R = 0.60       # 配線を通す半径（カップと外面の間）
CORE_Z = 0.46        # データクリスタルの中心高さ
CORE_R = 0.24        # データクリスタルの大きさ

random.seed(SEED)


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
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


def get_input(node, names):
    for n in names:
        if n in node.inputs:
            return node.inputs[n]
    return None


def link_obj(name, mesh):
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def bm_to_obj(name, bm, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    return link_obj(name, me)


# ---------------------------------------------------------------
# 形の関数
# ---------------------------------------------------------------
def outer_r(z):
    """外形の半径：中央がふくらんだ樽型"""
    u = (z - Z0) / H
    return 0.62 + 0.20 * math.sin(math.pi * (u * 0.85 + 0.08))


def cup_profile(n=48):
    """カップの断面 (r, z) を上端から底へ。U字（指数4の超楕円）"""
    pts = []
    for i in range(n + 1):
        t = i / n
        s = math.sin(t * math.pi / 2)          # 底の近くを細かく
        r = CUP_R * (1 - 0.10 * s) * math.sqrt(max(0.0, 1 - s ** 4))
        pts.append((r, Z_TOP - CUP_DEPTH * s))
    return pts


def cup_r(z):
    """高さ z でのカップの半径（配線がぶつからないかの確認用）"""
    s = (Z_TOP - z) / CUP_DEPTH
    if s >= 1:
        return 0.0
    s = max(s, 0.0)
    return CUP_R * (1 - 0.10 * s) * math.sqrt(1 - s ** 4)


def zip_rings(bm, a, b):
    """角度順に並んだ2つのリング（頂点リスト）を三角形でつなぐ。頂点数が違ってもよい"""
    def ang(v):
        return math.atan2(v.co.y, v.co.x) % math.tau

    def ordered(ring):
        k = min(range(len(ring)), key=lambda i: ang(ring[i]))
        r = ring[k:] + ring[:k]
        angs = [ang(v) for v in r]
        return r, angs

    ra, aa = ordered(a)
    rb, ab = ordered(b)
    na, nb = len(ra), len(rb)
    aa = aa + [aa[0] + math.tau]
    ab = ab + [ab[0] + math.tau]
    i = j = 0
    # 開始位置をそろえるため、最初の辺 (a0,b0) から始める
    while i < na or j < nb:
        if j >= nb or (i < na and aa[i + 1] <= ab[j + 1]):
            bm.faces.new((ra[i % na], ra[(i + 1) % na], rb[j % nb]))
            i += 1
        else:
            bm.faces.new((ra[i % na], rb[(j + 1) % nb], rb[j % nb]))
            j += 1


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, metallic=0.0, transmission=0.0, ior=1.45):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], color)
    set_input(bsdf, ["Roughness"], rough)
    set_input(bsdf, ["Metallic"], metallic)
    set_input(bsdf, ["Transmission Weight", "Transmission"], transmission)
    set_input(bsdf, ["IOR"], ior)
    return mat


def crystal_material():
    mat = principled("Crystal", (1, 1, 1, 1), 0.0, transmission=1.0, ior=1.54)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    # 5.x: Scale + Abbe Number / 4.2〜4.x: Dispersion（アッベ数の逆数相当）
    if set_input(bsdf, ["Transmission Dispersion Scale"], 1.0):
        set_input(bsdf, ["Transmission Dispersion Abbe Number"], DISPERSION_ABBE)
    else:
        set_input(bsdf, ["Dispersion"], 1.0 / DISPERSION_ABBE)
    return mat


def liquid_material():
    mat = principled("Whisky", (1, 1, 1, 1), 0.0, transmission=1.0, ior=1.36)
    nt = mat.node_tree
    vol = nt.nodes.new("ShaderNodeVolumeAbsorption")
    vol.inputs["Color"].default_value = LIQUID_COLOR
    vol.inputs["Density"].default_value = LIQUID_DENSITY
    nt.links.new(vol.outputs["Volume"], nt.nodes.get("Material Output").inputs["Volume"])
    return mat


def glow_material(name="Glow", strength=GLOW_STRENGTH, color=GLOW_COLOR):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], (0.02, 0.02, 0.02, 1))
    set_input(bsdf, ["Emission Color", "Emission"], color)
    set_input(bsdf, ["Emission Strength"], strength)
    return mat


def core_material():
    """ターコイズの石：Voronoi の境目を暗い筋にし、セルの一部を発光させる"""
    mat = principled("DataCrystal", CORE_COLOR, 0.35)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 14.0
    try:
        vor.feature = "DISTANCE_TO_EDGE"
    except TypeError:
        pass
    nt.links.new(tex.outputs["Object"], vor.inputs["Vector"])
    vein = nt.nodes.new("ShaderNodeMapRange")
    vein.inputs["From Min"].default_value = 0.0
    vein.inputs["From Max"].default_value = 0.06
    nt.links.new(vor.outputs["Distance"], vein.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (0.01, 0.05, 0.05, 1)   # A: 筋の色
    mix.inputs[7].default_value = CORE_COLOR               # B: 石の色
    nt.links.new(vein.outputs["Result"], mix.inputs["Factor"])
    nt.links.new(mix.outputs[2], get_input(bsdf, ["Base Color"]))
    # 発光は石の色に合わせ、筋の部分は光らせない
    set_input(bsdf, ["Emission Color", "Emission"], GLOW_COLOR)
    em = nt.nodes.new("ShaderNodeMath")
    em.operation = "MULTIPLY"
    em.inputs[1].default_value = GLOW_STRENGTH * 0.25
    nt.links.new(vein.outputs["Result"], em.inputs[0])
    nt.links.new(em.outputs[0], get_input(bsdf, ["Emission Strength"]))
    return mat


def metal_material():
    mat = principled("Gunmetal", METAL_COLOR, 0.28, metallic=1.0)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    # 細かいヘアラインで反射に表情をつける
    tex = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 60.0
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 40.0)
    nt.links.new(tex.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["To Min"].default_value = 0.2
    rng.inputs["To Max"].default_value = 0.36
    nt.links.new(noise.outputs["Fac"], rng.inputs["Value"])
    nt.links.new(rng.outputs["Result"], get_input(bsdf, ["Roughness"]))
    return mat


# ---------------------------------------------------------------
# パーツ生成
# ---------------------------------------------------------------
def outer_dr(z):
    """外形の半径の傾き dr/dz"""
    u = (z - Z0) / H
    return 0.20 * math.cos(math.pi * (u * 0.85 + 0.08)) * math.pi * 0.85 / H


def facet_planes():
    """カット面＝外形の接平面。段ごとに半ピッチずらすとダイヤ／六角形の面になる"""
    n = FACET_SIDES
    step = math.tau / n
    planes = []
    for k in range(FACET_ROWS + 1):
        z = Z0 + 0.10 + (H - 0.12) * (k / FACET_ROWS)
        phase = (step / 2) * (k % 2)
        for j in range(n):
            a = j * step + phase
            nrm = Vector((math.cos(a), math.sin(a), -outer_dr(z))).normalized()
            pt = Vector((outer_r(z) * math.cos(a), outer_r(z) * math.sin(a), z))
            planes.append((pt, nrm))
    # 底の面取り（45°）
    for j in range(n):
        a = j * step + step / 4
        nrm = Vector((math.cos(a), math.sin(a), -1.0)).normalized()
        r = outer_r(Z0) * 0.88
        planes.append((Vector((r * math.cos(a), r * math.sin(a), Z0)), nrm))
    planes.append((Vector((0, 0, Z0)), Vector((0, 0, -1))))
    planes.append((Vector((0, 0, Z_TOP)), Vector((0, 0, 1))))
    return planes


def build_glass():
    # 1) 大きな立方体を、カット面の平面で次々に切り落とす（凸多面体なので面は正確に平ら）
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=4.0)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, Z0 + H / 2))
    for pt, nrm in facet_planes():
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        res = bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-6, plane_co=pt, plane_no=nrm,
                                     clear_outer=True)
        cut = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if cut:
            bmesh.ops.holes_fill(bm, edges=cut)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(0.5), verts=bm.verts, edges=bm.edges)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    glass = bm_to_obj("CrystalShotGlass", bm)

    # 2) カップの空洞（なめらかな回転体）をブーリアンで掘る
    prof = cup_profile()
    cb = bmesh.new()
    seg = CUP_SEG
    rings = []
    for r, z in [(prof[0][0], Z_TOP + 0.3)] + prof[:-1]:
        rings.append([cb.verts.new((r * math.cos(i * math.tau / seg), r * math.sin(i * math.tau / seg), z))
                      for i in range(seg)])
    for x, y in zip(rings[:-1], rings[1:]):
        zip_rings(cb, x, y)
    apex = cb.verts.new((0, 0, prof[-1][1]))
    topc = cb.verts.new((0, 0, Z_TOP + 0.3))
    for i in range(seg):
        cb.faces.new((rings[-1][i], rings[-1][(i + 1) % seg], apex))
        cb.faces.new((topc, rings[0][(i + 1) % seg], rings[0][i]))
    bmesh.ops.recalc_face_normals(cb, faces=cb.faces)
    cutter = bm_to_obj("CupCutter", cb, smooth=True)
    mod = glass.modifiers.new("Cup", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.object = cutter
    try:
        mod.solver = "EXACT"
    except TypeError:
        pass
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(glass.evaluated_get(dg))
    glass.modifiers.clear()
    old = glass.data
    glass.data = me
    bpy.data.meshes.remove(old)
    bpy.data.objects.remove(cutter)

    # カップの内側だけなめらか（平らな面との境目は自動でシャープになる）
    for p in me.polygons:
        c = p.center
        inside = math.hypot(c.x, c.y) < cup_r(c.z) + 0.01 and c.z < Z_TOP - 1e-4
        p.use_smooth = inside
    me.materials.clear()  # ブーリアンで空の枠が残るので消してから付ける
    me.materials.append(crystal_material())
    return glass


def build_liquid():
    if FILL_RATIO <= 0:
        return None
    inset = 0.012
    prof = cup_profile(96)
    fill_z = Z_TOP - CUP_DEPTH + CUP_DEPTH * FILL_RATIO
    # 断面を2Dで内側（カップの中心側）へオフセット
    off = []
    for i in range(len(prof) - 1):
        (r0, z0), (r1, z1) = prof[i], prof[i + 1]
        tx, tz = r1 - r0, z1 - z0
        ln = math.hypot(tx, tz)
        # 上から下へ進むので、左手側（中心・上向き）が内側
        nx, nz = tz / ln, -tx / ln
        if nx > 0:
            nx, nz = -nx, -nz
        r, z = r0 + nx * inset, z0 + nz * inset
        if r > 0.004 and z < fill_z:
            off.append((r, z))
    off.sort(key=lambda p: p[1])
    z_bottom = Z_TOP - CUP_DEPTH + inset
    bm = bmesh.new()
    seg = CUP_SEG

    def ring(r, z):
        return [bm.verts.new((r * math.cos(i * math.tau / seg), r * math.sin(i * math.tau / seg), z))
                for i in range(seg)]

    # 液面の高さでの半径（補間）
    r_fill = None
    for (ra, za), (rb, zb) in zip(off[:-1], off[1:]):
        if za <= fill_z <= zb:
            r_fill = ra + (rb - ra) * (fill_z - za) / (zb - za)
    if r_fill is None:
        r_fill = off[-1][0]
    rings = [ring(r, z) for r, z in off] + [ring(r_fill, fill_z)]
    bot = bm.verts.new((0, 0, z_bottom))
    topc = bm.verts.new((0, 0, fill_z))
    for i in range(seg):
        bm.faces.new((bot, rings[0][(i + 1) % seg], rings[0][i]))
        bm.faces.new((topc, rings[-1][i], rings[-1][(i + 1) % seg]))
    for a, b in zip(rings[:-1], rings[1:]):
        zip_rings(bm, a, b)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    liq = bm_to_obj("Whisky", bm, smooth=True)
    for p in liq.data.polygons:
        if p.center.z > fill_z - 1e-4 and abs(p.normal.z) > 0.9:
            p.use_smooth = False  # 液面はフラット
    liq.data.materials.append(liquid_material())
    return liq


def build_core():
    """底に封入したデータクリスタル（ターコイズの破片の集まり）"""
    mat = core_material()
    bm = bmesh.new()
    for k in range(26):
        # 半球状のドームの中に積もった破片
        a = random.uniform(0, math.tau)
        rr = CORE_R * math.sqrt(random.random()) * 0.85
        z = CORE_Z - CORE_R * 0.45 + random.uniform(0, CORE_R * 0.9) * (1 - rr / CORE_R)
        size = random.uniform(0.045, 0.085)
        res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=size)
        vs = res["verts"]
        for v in vs:
            v.co.x *= random.uniform(0.7, 1.3)
            v.co.y *= random.uniform(0.7, 1.3)
            v.co.z *= random.uniform(0.6, 1.0)
            v.co += Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-1, 1))) * size * 0.18
        rot = Vector((random.uniform(0, 3), random.uniform(0, 3), random.uniform(0, 3)))
        from mathutils import Euler
        m = Euler(rot).to_matrix()
        for v in vs:
            v.co = m @ v.co + Vector((rr * math.cos(a), rr * math.sin(a), z))
    core = bm_to_obj("DataCrystal", bm)
    core.data.materials.append(mat)

    # ドームの輪郭：光る細いリングと、金属のフレーム
    glow = glow_material("CoreRing", GLOW_STRENGTH * 1.2)
    for z, r, mat_ in ((CORE_Z - CORE_R * 0.55, CORE_R * 1.18, glow),):
        bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=0.008,
                                         major_segments=96, minor_segments=8, location=(0, 0, z))
        t = bpy.context.object
        t.name = "CoreRing"
        t.data.materials.append(mat_)
    # ドーム（ガラス内の空洞の代わりに、うっすら光るシェル）
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=CORE_R * 1.15)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -0.02], context="VERTS")
    for v in bm.verts:
        v.co.z = v.co.z * 1.1 + CORE_Z - CORE_R * 0.55
    shell = bm_to_obj("CoreDome", bm, smooth=True)
    mod = shell.modifiers.new("Thick", "SOLIDIFY")
    mod.thickness = 0.006
    dome = principled("DomeTint", (0.6, 0.95, 1.0, 1), 0.05, transmission=1.0, ior=1.2)
    shell.data.materials.append(dome)


def build_traces():
    """ガラスの肉厚の中を通る回路パターンの配線。コアから外へ出て、壁の中を上る"""
    mat = glow_material("Trace", TRACE_STRENGTH)
    pad_mat = glow_material("TracePad", TRACE_STRENGTH * 2.0)
    z_floor = CORE_Z - CORE_R * 0.5
    for k in range(TRACE_COUNT):
        th = k * math.tau / TRACE_COUNT + 0.12
        jog = random.choice((-1, 1)) * random.uniform(0.10, 0.22)   # 斜めに曲がる角度
        z_jog = random.uniform(0.95, 1.35)
        z_end = random.uniform(1.45, 1.95) if k % 3 else random.uniform(1.1, 1.3)
        # 円柱座標 (r, θ, z) の折れ線
        path = [
            (CORE_R * 1.25, th, z_floor),
            (TRACE_R - 0.08, th, z_floor),
            (TRACE_R, th, z_floor + 0.08),
            (TRACE_R, th, z_jog),
            (TRACE_R, th + jog, z_jog + abs(jog) * TRACE_R),
            (TRACE_R, th + jog, z_end),
        ]
        if z_end < z_jog + abs(jog) * TRACE_R + 0.05:
            path = path[:4]
            path[-1] = (TRACE_R, th, z_end)
        pts = []
        for r, a, z in path:
            pts.append(Vector((r * math.cos(a), r * math.sin(a), z)))
        # 縦の区間はカップの外側を通ることを確認
        for p in pts:
            assert math.hypot(p.x, p.y) > cup_r(p.z) + 0.03 or p.z < Z_TOP - CUP_DEPTH, "配線がカップに当たる"
        # 斜めの区間は円周に沿うよう細かく割る
        dense = [pts[0]]
        for i in range(len(path) - 1):
            (r0, a0, z0), (r1, a1, z1) = path[i], path[i + 1]
            steps = 12 if abs(a1 - a0) > 1e-6 else 1
            for s in range(1, steps + 1):
                t = s / steps
                r, a, z = r0 + (r1 - r0) * t, a0 + (a1 - a0) * t, z0 + (z1 - z0) * t
                dense.append(Vector((r * math.cos(a), r * math.sin(a), z)))
        cu = bpy.data.curves.new(f"Trace{k}", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = 0.0065
        cu.bevel_resolution = 2
        sp = cu.splines.new("POLY")
        sp.points.add(len(dense) - 1)
        for p, v in zip(sp.points, dense):
            p.co = (v.x, v.y, v.z, 1)
        ob = bpy.data.objects.new(f"Trace{k}", cu)
        bpy.context.collection.objects.link(ob)
        ob.data.materials.append(mat)
        # 端のパッド（はんだ付けの丸）
        end = dense[-1]
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.02, segments=16, ring_count=8, location=end)
        pad = bpy.context.object
        pad.name = f"Pad{k}"
        pad.data.materials.append(pad_mat)
    # リムの少し下に埋め込んだ光るリング
    bpy.ops.mesh.primitive_torus_add(major_radius=TRACE_R, minor_radius=0.006,
                                     major_segments=128, minor_segments=8, location=(0, 0, Z_TOP - 0.06))
    t = bpy.context.object
    t.name = "RimInlay"
    t.data.materials.append(mat)


def build_base():
    """ガンメタルの台座：16角の皿と、壁に並ぶ LED"""
    metal = metal_material()
    led = glow_material("LED", GLOW_STRENGTH * 1.3)
    n = FACET_SIDES
    r_in = outer_r(Z0) * 0.98          # ガラスの下端（面取りの外側）よりわずかに外
    bm = bmesh.new()
    # 断面 (r, z) を回転させる：皿＋低い壁（内側に段）
    prof = [(0.0, Z0 - 0.004), (r_in, Z0 - 0.004), (r_in, Z0 + 0.06), (r_in + 0.03, Z0 + 0.075),
            (r_in + 0.09, Z0 + 0.075), (r_in + 0.12, Z0 + 0.05), (r_in + 0.12, 0.012),
            (r_in + 0.105, 0.0), (0.0, 0.0)]
    rings = []
    for r, z in prof:
        rings.append([bm.verts.new((r * math.cos(i * math.tau / n + math.pi / n),
                                    r * math.sin(i * math.tau / n + math.pi / n), z)) for i in range(n)])
    for a, b in zip(rings[:-1], rings[1:]):
        for i in range(n):
            j = (i + 1) % n
            f = (a[i], a[j], b[j], b[i])
            if len(set(f)) == 4:
                bm.faces.new(f)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    base = bm_to_obj("Base", bm)
    bev = base.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.006
    bev.segments = 2
    bev.limit_method = "ANGLE"
    base.data.materials.append(metal)
    # 各面の中央に横長の LED
    apo = (r_in + 0.12) * math.cos(math.pi / n)
    side = 2 * (r_in + 0.12) * math.sin(math.pi / n)
    for i in range(n):
        a = i * math.tau / n + math.pi / n + math.pi / n
        bpy.ops.mesh.primitive_cube_add(size=1, location=(apo * math.cos(a), apo * math.sin(a), 0.035))
        c = bpy.context.object
        c.name = f"LED{i}"
        c.scale = (0.012, side * 0.55, 0.008)
        c.rotation_euler = (0, 0, a)
        c.data.materials.append(led)


def build_stage():
    """床から奥へ立ち上がる黒い鏡面のホリゾント"""
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -6 + t * 2 * 8, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 2 + math.sin(a) * 3, 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((5, 9))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-9, 9)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    floor = bm_to_obj("Backdrop", bm, smooth=True)
    if floor.data.polygons[0].normal.z < 0:
        floor.data.flip_normals()
    mat = principled("Backdrop", FLOOR_COLOR, 0.24)
    # ライトが奥の壁に白く映り込まないよう、反射を少し弱める
    set_input(mat.node_tree.nodes.get("Principled BSDF"), ["Specular IOR Level", "Specular"], 0.18)
    floor.data.materials.append(mat)


def build_lights_camera():
    target_pt = Vector((0, 0, 1.1))

    def area(name, loc, energy, size, color=(1, 1, 1), size_y=None, aim=None, spread=None, diffuse=True):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        if size_y:
            ld.shape = "RECTANGLE"
            ld.size, ld.size_y = size, size_y
        else:
            ld.size = size
        ld.color = color
        if spread:
            ld.spread = math.radians(spread)
        lo = bpy.data.objects.new(name, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        lo.visible_camera = False  # ライト自体は写さない
        lo.visible_diffuse = diffuse
        d = (aim or target_pt) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-2.8, -3.0, 4.2), 220, 1.4, (0.92, 0.95, 1.0), spread=45)
    area("Top", (0.3, 0.2, 4.6), 120, 1.2, (1, 1, 1), size_y=0.3, diffuse=False)
    # 正面左上の大きなソフトボックス：カット面のきらめき用（床は照らさない）
    area("Softbox", (-2.6, -2.4, 3.2), 260, 2.2, (1, 1, 1), diffuse=False)
    # 真後ろから当てて、ウイスキーとカット面を透かす
    back = area("Back", (0.2, 2.2, 1.3), 380, 1.2, (1.0, 0.92, 0.85), diffuse=False)
    back.visible_glossy = False  # 床に映り込まないように（ガラスの透過だけに効く）
    # 背面左右のストリップでカット面の輪郭を出す
    area("RimL", (-2.2, 1.6, 1.6), 900, 0.3, RIM_LEFT, size_y=3.2, spread=30, diffuse=False)
    area("RimR", (2.2, 1.4, 1.4), 900, 0.3, RIM_RIGHT, size_y=3.2, spread=30, diffuse=False)
    # 背景の光だまり（ガラスの後ろに青紫のグラデーション）
    sp = bpy.data.lights.new("BgGlow", "SPOT")
    sp.energy = 900
    sp.spot_size = math.radians(45)
    sp.spot_blend = 1.0
    sp.color = (0.35, 0.3, 1.0)
    spo = bpy.data.objects.new("BgGlow", sp)
    bpy.context.collection.objects.link(spo)
    spo.location = (0, -1.0, 4.5)
    d = Vector((0.6, 4.4, 2.0)) - spo.location
    spo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    spo.visible_camera = False

    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    target.location = target_pt

    cd = bpy.data.cameras.new("Camera")
    cd.lens = 70
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = bpy.data.objects.new("Camera", cd)
    bpy.context.collection.objects.link(cam)
    cam.location = (1.2, -6.6, 2.55)
    tc = cam.constraints.new("TRACK_TO")
    tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"
    tc.up_axis = "UP_Y"
    bpy.context.scene.camera = cam

    if TURNTABLE:
        pivot = bpy.data.objects.new("Pivot", None)
        bpy.context.collection.objects.link(pivot)
        cam.parent = pivot
        sc = bpy.context.scene
        sc.frame_start, sc.frame_end = 1, 120
        pivot.keyframe_insert("rotation_euler", frame=1)
        pivot.rotation_euler = (0, 0, math.tau)
        pivot.keyframe_insert("rotation_euler", frame=121)
        for fc in getattr(pivot.animation_data.action, "fcurves", []):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def setup_render(res, samples):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 24
    sc.cycles.transmission_bounces = 24
    sc.cycles.transparent_max_bounces = 16
    sc.cycles.volume_bounces = 2
    sc.cycles.caustics_refractive = False
    sc.render.resolution_x, sc.render.resolution_y = res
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
    bg.inputs["Color"].default_value = (0.4, 0.45, 0.7, 1)
    bg.inputs["Strength"].default_value = 0.08


# ---------------------------------------------------------------
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    res, samples = RESOLUTION, SAMPLES
    if "--res" in argv:
        i = argv.index("--res")
        res = (int(argv[i + 1]), int(argv[i + 2]))
    if "--samples" in argv:
        samples = int(argv[argv.index("--samples") + 1])

    clear_scene()
    build_glass()
    build_liquid()
    build_core()
    build_traces()
    build_base()
    build_stage()
    build_lights_camera()
    setup_render(res, samples)

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = os.path.abspath(out)
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
