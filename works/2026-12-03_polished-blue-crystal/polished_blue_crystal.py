"""
Blender制作日記 2026-12-03 : 磨きあげられた青いクリスタル (Polished Blue Crystal)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python polished_blue_crystal.py -- --render out.png
  試しレンダリング（540×675・24サンプル）は環境変数 PREVIEW=1 を付ける

内容:
  - 卵形のプロファイルを旋盤（レイズ）で回して、つるつるに磨いたガラスの卵を作る
  - 青いガラス（Volume Absorption）＋ 金脈の右側だけに青い霧（Volume Scatter）を帯状に入れる
  - 表面のすぐ内側に、ギザギザの金箔の筋（金継ぎ風）を斜めに1本走らせる
  - 内部に金のフレーク、表面にごく細い擦り傷（Voronoi のエッジ）
  - 暗い床に金粉を散らし、奥に青いボケ玉
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import random
import sys
from mathutils import Vector, Matrix

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
GLASS_COLOR = (0.0, 0.55, 1.0, 1.0)    # ガラスの青
ABSORB_DENSITY = 4.0                   # 青の濃さ（Volume Absorption）
CLOUD_COLOR = (0.05, 0.6, 1.0, 1.0)    # 金脈沿いの青い霧の色
CLOUD_DENSITY = 0.35                   # 青い霧の濃さ
CLOUD_WIDTH = 0.36                     # 青い霧の帯の幅
GOLD_COLOR = (1.0, 0.68, 0.24, 1.0)    # 金箔の色
VEIN_WIDTH = 0.05                      # 金脈の太さ（半幅）
FLAKES_INSIDE = 160                    # 内部の金フレークの数
DUST_ON_FLOOR = 260                    # 床の金粉の数
SCRATCHES = 0.18                       # 表面の擦り傷の強さ（0で無し）
EGG_HEIGHT = 2.4                       # 卵の高さ
EGG_RADIUS = 0.84                      # 卵の太さ（半径）
EGG_TAPER = 0.13                       # 上すぼまりの強さ
BOKEH = 14                             # 奥のボケ玉の数
SEED = 3                               # 乱数シード
BLOOM = True                           # コンポジットでブルーム
RESOLUTION = (1080, 1350)              # SNS向け 4:5
SAMPLES = 128
if os.environ.get("PREVIEW"):            # 試しレンダリング用
    RESOLUTION, SAMPLES = (540, 675), 24
TURNTABLE = False                      # True で120フレームの回転アニメ


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.curves,
                 bpy.data.lights, bpy.data.cameras, bpy.data.textures):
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


def link_obj(ob):
    bpy.context.collection.objects.link(ob)
    return ob


def mesh_from_bm(name, bm, mat, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me))


def math_node(nt, op, a=None, b=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


# ---------------------------------------------------------------
# 卵の形
# ---------------------------------------------------------------
def egg_radius(z):
    """高さ z (0..EGG_HEIGHT) での半径。下が太く上がすぼまる"""
    u = max(-1.0, min(1.0, 2.0 * z / EGG_HEIGHT - 1.0))
    return EGG_RADIUS * math.sqrt(max(0.0, 1.0 - u * u)) * (1.0 - EGG_TAPER * u)


def egg_point(z, phi, inset=0.0):
    """表面上の点（inset だけ内側）と、外向き法線"""
    eps = 1e-3
    r = egg_radius(z)
    dr = (egg_radius(min(EGG_HEIGHT, z + eps)) - egg_radius(max(0.0, z - eps))) / (2 * eps)
    radial = Vector((math.cos(phi), math.sin(phi), 0.0))
    n = (radial - Vector((0, 0, dr))).normalized()
    p = Vector((r * math.cos(phi), r * math.sin(phi), z))
    return p - n * inset, n


def build_egg(mat):
    rings, segs = 120, 128
    bm = bmesh.new()
    bottom = bm.verts.new((0, 0, 0))
    top = bm.verts.new((0, 0, EGG_HEIGHT))
    grid = []
    for i in range(1, rings):
        # 端ほど細かく（極付近の形を丸く保つ）
        t = 0.5 - 0.5 * math.cos(math.pi * i / rings)
        z = t * EGG_HEIGHT
        r = egg_radius(z)
        grid.append([bm.verts.new((r * math.cos(a), r * math.sin(a), z))
                     for a in (math.tau * j / segs for j in range(segs))])
    for j in range(segs):
        k = (j + 1) % segs
        bm.faces.new((bottom, grid[0][k], grid[0][j]))
        bm.faces.new((top, grid[-1][j], grid[-1][k]))
        for i in range(len(grid) - 1):
            bm.faces.new((grid[i][j], grid[i][k], grid[i + 1][k], grid[i + 1][j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return mesh_from_bm("Egg", bm, mat, smooth=True)


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def fit_vein_line(pts):
    """金脈の x を z/H の一次式で近似（霧の帯を金脈に沿わせる用）"""
    xs, zs = [], []
    for zn, ph in pts:
        p, _ = egg_point(zn * EGG_HEIGHT, ph)
        xs.append(p.x)
        zs.append(zn)
    n = len(xs)
    mz, mx = sum(zs) / n, sum(xs) / n
    a = sum((z - mz) * (x - mx) for z, x in zip(zs, xs)) / sum((z - mz) ** 2 for z in zs)
    return a, mx - a * mz


def glass_material(vein_line):
    m = bpy.data.materials.new("BlueGlass")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tint = tuple(0.4 + 0.6 * c for c in GLASS_COLOR[:3]) + (1.0,)
    bsdf.inputs["Base Color"].default_value = tint
    set_input(bsdf, ["Transmission Weight", "Transmission"], 1.0)
    bsdf.inputs["IOR"].default_value = 1.54
    tc = nt.nodes.new("ShaderNodeTexCoord")

    # 擦り傷：ノイズで歪ませた Voronoi のエッジを細い線にする
    rough = 0.015
    if SCRATCHES > 0:
        warp = nt.nodes.new("ShaderNodeTexNoise")
        warp.inputs["Scale"].default_value = 2.0
        mixv = nt.nodes.new("ShaderNodeMix")
        mixv.data_type = "VECTOR"
        mixv.inputs[0].default_value = 0.25
        nt.links.new(tc.outputs["Object"], mixv.inputs[4])
        nt.links.new(tc.outputs["Object"], warp.inputs["Vector"])
        nt.links.new(warp.outputs["Color"], mixv.inputs[5])
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.feature = "DISTANCE_TO_EDGE"
        vor.inputs["Scale"].default_value = 2.6
        nt.links.new(mixv.outputs[1], vor.inputs["Vector"])
        line = nt.nodes.new("ShaderNodeMapRange")
        line.inputs["From Min"].default_value = 0.0
        line.inputs["From Max"].default_value = 0.006
        line.inputs["To Min"].default_value = SCRATCHES
        line.inputs["To Max"].default_value = 0.0
        nt.links.new(vor.outputs["Distance"], line.inputs["Value"])
        r_add = math_node(nt, "ADD", line.outputs["Result"], rough)
        nt.links.new(r_add, bsdf.inputs["Roughness"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.08
        bump.inputs["Distance"].default_value = 0.01
        nt.links.new(line.outputs["Result"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        bsdf.inputs["Roughness"].default_value = rough
    # 影レイだけはガラスを素通し（中の金脈・霧に直接光を届ける）
    lp = nt.nodes.new("ShaderNodeLightPath")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (1, 1, 1, 1)
    mixs = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mixs.inputs[0])
    nt.links.new(bsdf.outputs[0], mixs.inputs[1])
    nt.links.new(tr.outputs[0], mixs.inputs[2])
    nt.links.new(mixs.outputs[0], out.inputs["Surface"])

    # 中身：全体を青く吸収 ＋ 金脈の右側に帯状の青い霧
    absorb = nt.nodes.new("ShaderNodeVolumeAbsorption")
    absorb.inputs["Color"].default_value = GLASS_COLOR
    absorb.inputs["Density"].default_value = ABSORB_DENSITY

    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    # 金脈の x ≒ a*(z/H) + b
    zn = math_node(nt, "DIVIDE", sep.outputs["Z"], EGG_HEIGHT)
    vx = math_node(nt, "MULTIPLY_ADD", zn, vein_line[0])
    vx.node.inputs[2].default_value = vein_line[1]
    # 金脈からの距離（右向き正）＋ノイズでもこもこさせる
    d = math_node(nt, "SUBTRACT", sep.outputs["X"], vx)
    cn = nt.nodes.new("ShaderNodeTexNoise")
    cn.inputs["Scale"].default_value = 2.2
    set_input(cn, ["Detail"], 10.0)
    set_input(cn, ["Roughness"], 0.65)
    nt.links.new(tc.outputs["Object"], cn.inputs["Vector"])
    cn_c = math_node(nt, "SUBTRACT", cn.outputs["Fac"], 0.5)
    d2 = math_node(nt, "MULTIPLY_ADD", cn_c, 0.6)
    d2.node.inputs[2].default_value = 0.0
    nt.links.new(d, d2.node.inputs[2])
    # 0 付近（金脈）で最大、CLOUD_WIDTH で 0。左側（負）はすぐ消える
    right = nt.nodes.new("ShaderNodeMapRange")
    right.inputs["From Min"].default_value = 0.0
    right.inputs["From Max"].default_value = CLOUD_WIDTH
    right.inputs["To Min"].default_value = 1.0
    right.inputs["To Max"].default_value = 0.0
    nt.links.new(d2, right.inputs["Value"])
    left = nt.nodes.new("ShaderNodeMapRange")
    left.inputs["From Min"].default_value = -0.06
    left.inputs["From Max"].default_value = 0.0
    left.inputs["To Min"].default_value = 0.0
    left.inputs["To Max"].default_value = 1.0
    nt.links.new(d2, left.inputs["Value"])
    band = math_node(nt, "MULTIPLY", right.outputs["Result"], left.outputs["Result"])
    # 細かい粒感（結晶の砂糖のようなきらめき）
    gn = nt.nodes.new("ShaderNodeTexNoise")
    gn.inputs["Scale"].default_value = 28.0
    set_input(gn, ["Detail"], 4.0)
    nt.links.new(tc.outputs["Object"], gn.inputs["Vector"])
    grain = nt.nodes.new("ShaderNodeMapRange")
    grain.inputs["From Min"].default_value = 0.42
    grain.inputs["From Max"].default_value = 0.68
    grain.inputs["To Min"].default_value = 0.0
    grain.inputs["To Max"].default_value = 2.0
    nt.links.new(gn.outputs["Fac"], grain.inputs["Value"])
    dens = math_node(nt, "MULTIPLY", band, grain.outputs["Result"])
    dens = math_node(nt, "MULTIPLY", dens, CLOUD_DENSITY)

    scat = nt.nodes.new("ShaderNodeVolumeScatter")
    scat.inputs["Color"].default_value = CLOUD_COLOR
    set_input(scat, ["Anisotropy"], 0.3)
    nt.links.new(dens, scat.inputs["Density"])
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(absorb.outputs[0], add.inputs[0])
    nt.links.new(scat.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Volume"])
    return m


def gold_material(name="Gold", rough=0.32, bump_strength=0.6, metallic=0.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    # 金属100%だと青い周囲を映して銀っぽく見えるので、半分は拡散で金色を出す
    bsdf.inputs["Metallic"].default_value = metallic
    tc = nt.nodes.new("ShaderNodeTexCoord")
    # 金箔のくしゃっとしたムラ
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 45.0
    set_input(noise, ["Detail"], 8.0)
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.3
    cr.color_ramp.elements[0].color = tuple(c * 0.55 for c in GOLD_COLOR[:3]) + (1,)
    cr.color_ramp.elements[1].position = 0.75
    cr.color_ramp.elements[1].color = GOLD_COLOR
    nt.links.new(noise.outputs["Fac"], cr.inputs["Fac"])
    nt.links.new(cr.outputs["Color"], bsdf.inputs["Base Color"])
    rr = nt.nodes.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value = rough * 1.6
    rr.inputs["To Max"].default_value = rough * 0.5
    nt.links.new(noise.outputs["Fac"], rr.inputs["Value"])
    nt.links.new(rr.outputs["Result"], bsdf.inputs["Roughness"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_strength
    bump.inputs["Distance"].default_value = 0.004
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return m


def floor_material():
    m = bpy.data.materials.new("Floor")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.008, 0.01, 0.014, 1)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 40.0
    set_input(noise, ["Detail"], 8.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 0.3
    mr.inputs["To Max"].default_value = 0.6
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def emission_material(name, color, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------
# 金脈（表面のすぐ内側を走るギザギザの金箔）
# ---------------------------------------------------------------
def vein_path(rng):
    """上（左寄り）から下（右寄り）へ、稲妻のように折れながら下りる"""
    keys = [(0.97, -1.62), (0.84, -1.76), (0.64, -1.95), (0.46, -1.84),
            (0.31, -1.56), (0.17, -1.27), (0.04, -1.10)]
    pts = []
    n = 150
    for i in range(n + 1):
        t = i / n
        f = t * (len(keys) - 1)
        k = min(int(f), len(keys) - 2)
        s = f - k
        s = s * s * (3 - 2 * s)
        zn = keys[k][0] + (keys[k + 1][0] - keys[k][0]) * s
        ph = keys[k][1] + (keys[k + 1][1] - keys[k][1]) * s
        pts.append([zn, ph])
    # ジグザグの揺らぎ（低周波＋高周波）
    lo = hi = 0.0
    for p in pts:
        lo = lo * 0.92 + rng.gauss(0, 0.018)
        hi = rng.gauss(0, 0.012)
        p[1] += lo + hi
    return pts


def build_vein(rng, mat):
    pts = vein_path(rng)
    bm = bmesh.new()
    # 表面よりわずかに外へ出す（金継ぎのように表面に乗る）。ガラスと面は重ねない
    outer, inner = -0.003, 0.025
    rows = []
    wnoise = 0.0
    for i, (zn, ph) in enumerate(pts):
        z = zn * EGG_HEIGHT
        p, n = egg_point(z, ph, 0.0)
        q, _ = egg_point(min(EGG_HEIGHT, z + 0.01), ph, 0.0)
        tang = (q - p).normalized()
        side = n.cross(tang).normalized()
        # 端は細く、途中で太ったり痩せたり
        t = i / (len(pts) - 1)
        taper = math.sin(math.pi * min(1.0, t * 1.15)) ** 0.5
        wnoise = wnoise * 0.85 + rng.gauss(0, 0.25)
        w = VEIN_WIDTH * max(0.25, taper * (1.0 + wnoise))
        row = []
        for s in (-1.0, -0.4, 0.4, 1.0):
            jag = rng.uniform(0.6, 1.25) if abs(s) == 1.0 else 1.0
            off = side * (s * w * jag)
            base = p + off
            row.append(base - n * outer)
        rows.append(row)
        # 内側の面（少し細め）
        rows[-1] = (row, [p + side * (s * w * 0.7) - n * inner for s in (-1.0, -0.4, 0.4, 1.0)])
    top = [[bm.verts.new(v) for v in r[0]] for r in rows]
    bot = [[bm.verts.new(v) for v in r[1]] for r in rows]
    for i in range(len(rows) - 1):
        for j in range(3):
            bm.faces.new((top[i][j], top[i][j + 1], top[i + 1][j + 1], top[i + 1][j]))
            bm.faces.new((bot[i][j + 1], bot[i][j], bot[i + 1][j], bot[i + 1][j + 1]))
        # 側面
        bm.faces.new((top[i][0], top[i + 1][0], bot[i + 1][0], bot[i][0]))
        bm.faces.new((top[i][3], bot[i][3], bot[i + 1][3], top[i + 1][3]))
    for r_top, r_bot in ((top[0], bot[0]), (top[-1], bot[-1])):
        bm.faces.new(r_top[::-1] + r_bot)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    ob = mesh_from_bm("GoldVein", bm, mat, smooth=True)

    # 脇の小さなしみ出し（金脈のそばに点々と）
    return ob, pts


def add_flake(bm, center, size, rng, flat=0.25):
    res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    vs = res["verts"]
    rot = Matrix.Rotation(rng.uniform(0, math.tau), 3, Vector(
        (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))).normalized())
    sx, sy = size * rng.uniform(0.6, 1.4), size * rng.uniform(0.6, 1.4)
    for v in vs:
        c = Vector((v.co.x * sx, v.co.y * sy, v.co.z * size * flat))
        v.co = rot @ c + center


def build_flakes(rng, mat, vein_pts):
    bm = bmesh.new()
    for k in range(FLAKES_INSIDE):
        if k < FLAKES_INSIDE * 0.55:
            # 金脈のまわり
            zn, ph = rng.choice(vein_pts)
            z = zn * EGG_HEIGHT
            depth = rng.uniform(0.04, 0.35)
            p, n = egg_point(z, ph + rng.gauss(0, 0.12), depth)
            p += Vector((rng.gauss(0, 0.03), rng.gauss(0, 0.03), rng.gauss(0, 0.05)))
        else:
            # 全体にまばら
            z = rng.uniform(0.15, 0.9) * EGG_HEIGHT
            ph = rng.uniform(0, math.tau)
            p, n = egg_point(z, ph, rng.uniform(0.05, 0.5))
        # 表面から必ず内側に（ガラスと重ねない）
        r_s = egg_radius(p.z)
        rr = math.hypot(p.x, p.y)
        if r_s - rr < 0.035 or p.z < 0.08 or p.z > EGG_HEIGHT - 0.08:
            continue
        add_flake(bm, p, rng.uniform(0.01, 0.03), rng)
    return mesh_from_bm("GoldFlakes", bm, mat)


def build_floor_dust(rng, mat):
    bm = bmesh.new()
    placed = 0
    while placed < DUST_ON_FLOOR:
        x = rng.uniform(-2.6, 2.6)
        y = rng.uniform(-3.5, 3.0)
        if math.hypot(x, y) < EGG_RADIUS * 0.75:
            continue
        # 卵の近くほど多め
        if rng.random() > 0.35 + 0.65 * math.exp(-math.hypot(x, y) / 1.8):
            continue
        size = rng.uniform(0.01, 0.03) * (1.0 if rng.random() > 0.1 else 1.8)
        res = bmesh.ops.create_circle(bm, cap_ends=True, segments=7, radius=size)
        a = rng.uniform(0, math.tau)
        tilt = Matrix.Rotation(rng.uniform(0, 0.35), 3, Vector((math.cos(a), math.sin(a), 0)))
        for v in res["verts"]:
            j = rng.uniform(0.75, 1.15)
            co = tilt @ (Matrix.Rotation(a, 3, "Z") @ (v.co * j))
            v.co = Vector((co.x + x, co.y + y, co.z + size * 0.4 + 0.001))
        placed += 1
    return mesh_from_bm("GoldDust", bm, mat)


# ---------------------------------------------------------------
# ステージ・ライト・カメラ・レンダー
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -10 + t * 2 * 15, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 5 + math.sin(a) * 3, 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((8, 12))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-12, 12)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    return mesh_from_bm("Backdrop", bm, floor_material(), smooth=True)


def build_bokeh(rng):
    cols = [(0.05, 0.35, 1.0, 1), (0.1, 0.55, 1.0, 1), (0.02, 0.2, 0.9, 1)]
    mats = [emission_material(f"Bokeh{i}", c, 6.0) for i, c in enumerate(cols)]
    for k in range(BOKEH):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6,
                                  radius=rng.uniform(0.06, 0.13))
        ob = mesh_from_bm(f"Bokeh{k:02d}", bm, rng.choice(mats), smooth=True)
        ob.location = (rng.uniform(-3.2, 3.2), rng.uniform(4.5, 6.5), rng.uniform(1.2, 4.6))
        for attr in ("visible_shadow", "visible_glossy", "visible_transmission",
                     "visible_diffuse"):
            setattr(ob, attr, False)


def build_lights_camera(target_loc):
    def area(name, loc, energy, size, color, aim=target_loc, shape=None, size_y=None):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.size = size
        ld.color = color
        if shape:
            ld.shape = shape
            ld.size_y = size_y
        lo = link_obj(bpy.data.objects.new(name, ld))
        lo.location = loc
        lo.visible_camera = False  # ライト自体は写さない
        d = Vector(aim) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    # 右上：縦長のソフトボックス（右側に白い大きなハイライトの帯）
    area("KeyStrip", (3.2, -3.4, 3.4), 520, 0.5, (1.0, 0.98, 0.96),
         shape="RECTANGLE", size_y=4.0)
    area("Top", (-0.3, 0.6, 6.0), 60, 0.8, (0.9, 0.95, 1.0))
    # 左奥下：ガラスを透けて左下を水色に光らせる
    bb = area("BackBlue", (-1.8, 2.6, 0.8), 560, 1.0, (0.15, 0.75, 1.0),
              aim=(0.0, 0.0, 0.7))
    bb.data.spread = math.radians(25)  # 床を照らしすぎない
    area("Rim", (2.6, 3.6, 3.2), 260, 1.5, (0.4, 0.65, 1.0))
    area("Fill", (-4.5, -6.0, 1.2), 12, 6.0, (0.8, 0.88, 1.0))

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 100
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 2.2
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = (0.0, -9.6, 2.0)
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
        pivot.rotation_euler = (0, 0, 0)
        pivot.keyframe_insert("rotation_euler", frame=1)
        pivot.rotation_euler = (0, 0, math.tau)
        pivot.keyframe_insert("rotation_euler", frame=121)
        for fc in getattr(pivot.animation_data.action, "fcurves", []):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def setup_bloom(sc):
    """コンポジットでブルーム（5.x はノードグループ方式、4.x は node_tree）"""
    if hasattr(sc, "compositing_node_group"):
        ng = bpy.data.node_groups.new("Compositor", "CompositorNodeTree")
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        out = ng.nodes.new("NodeGroupOutput")
        sc.compositing_node_group = ng
    else:
        sc.use_nodes = True
        ng = sc.node_tree
        for nd in list(ng.nodes):
            ng.nodes.remove(nd)
        out = ng.nodes.new("CompositorNodeComposite")
    rl = ng.nodes.new("CompositorNodeRLayers")
    gl = ng.nodes.new("CompositorNodeGlare")
    if "Type" in gl.inputs:
        gl.inputs["Type"].default_value = "Bloom"
        set_input(gl, ["Threshold"], 1.2)
        set_input(gl, ["Strength"], 0.3)
        set_input(gl, ["Size"], 0.5)
    else:
        gl.glare_type = "BLOOM" if "BLOOM" in [i.identifier for i in
                                               gl.bl_rna.properties["glare_type"].enum_items] else "FOG_GLOW"
        gl.threshold = 1.2
        gl.size = 7
        try:
            gl.mix = -0.4
        except AttributeError:
            pass
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs[0])


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 16
    sc.cycles.transmission_bounces = 16
    sc.cycles.volume_bounces = 2
    sc.cycles.caustics_refractive = True
    sc.render.resolution_x, sc.render.resolution_y = RESOLUTION
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.02, 0.04, 0.08, 1)
    bg.inputs["Strength"].default_value = 0.3
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    clear_scene()
    rng = random.Random(SEED)
    gold = gold_material("Gold", 0.3, 0.6)
    _, pts = build_vein(rng, gold)
    build_egg(glass_material(fit_vein_line(pts)))
    build_flakes(rng, gold_material("GoldFlake", 0.18, 0.2), pts)
    build_floor_dust(rng, gold_material("GoldDust", 0.3, 0.2))
    build_stage()
    build_bokeh(rng)
    build_lights_camera((0.0, 0.0, EGG_HEIGHT * 0.5))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
