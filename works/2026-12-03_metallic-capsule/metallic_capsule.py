"""
Blender制作日記 2026-12-03 : メタリックなカプセル (Metallic Capsule)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python metallic_capsule.py -- --render out.png
  試しレンダリング（540×675・24サンプル）は環境変数 PREVIEW=1 を付ける

内容:
  - ヘアライン仕上げの金属キャップ（上下）で透明なガラス筒をはさんだ保存カプセル
  - 中の台座に、青紫に光るクリスタルの結晶（凸包で作った多面体を数本まとめる）
  - 台座のふちに発光リング、クリスタルの根元から台座を照らす光
  - 暗いグレーのホリゾントに置いて、金属の映り込みは細長いソフトボックスで作る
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
CRYSTAL_BLUE = (0.03, 0.10, 1.0, 1.0)     # クリスタルの青
CRYSTAL_VIOLET = (0.42, 0.06, 1.0, 1.0)   # クリスタルの紫（ふちの色）
CRYSTAL_GLOW = 1.0                        # クリスタル自体の発光の強さ
GLOW_COLOR = (0.25, 0.35, 1.0)            # 台座を照らす光の色
GLOW_POWER = 14.0                         # 台座を照らす光の強さ (W)
RING_COLOR = (0.35, 0.3, 1.0, 1.0)
ABSORB_DENSITY = 3.0                      # クリスタル内部の色の濃さ（Volume Absorption）        # 台座ふちの発光リングの色
RING_GLOW = 3.0                           # 発光リングの強さ（0で無し）
METAL_COLOR = (0.62, 0.64, 0.67, 1.0)     # 金属キャップの色
METAL_ROUGH = 0.28                        # 金属の粗さ
BRUSHED = 0.7                             # ヘアラインの強さ（異方性 0〜1）
TUBE_RADIUS = 0.62                        # ガラス筒の半径
TUBE_HEIGHT = 1.62                        # ガラス筒の見えている高さ
CRYSTAL_HEIGHT = 1.24                     # メインの結晶の高さ
SIDE_CRYSTALS = 4                         # 根元の小さな結晶の数
SEED = 7                                  # 結晶の形の乱数シード
BLOOM = True                              # コンポジットでブルーム
RESOLUTION = (1080, 1350)                 # SNS向け 4:5
SAMPLES = 128
if os.environ.get("PREVIEW"):               # 試しレンダリング用
    RESOLUTION, SAMPLES = (540, 675), 24
TURNTABLE = False                         # True で120フレームの回転アニメ

# 寸法（キャップの高さなど）
CAP_RADIUS = TUBE_RADIUS + 0.10
BASE_TOP = 0.46                           # 下キャップの上端（=台座の高さ）
TUBE_BOTTOM = BASE_TOP
TUBE_TOP = TUBE_BOTTOM + TUBE_HEIGHT
TOP_CAP_H = 0.44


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
    if hasattr(me, "use_auto_smooth"):      # 4.0 以前は鋭いエッジに必要
        me.use_auto_smooth = True
        me.auto_smooth_angle = math.radians(180)
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me))


def lathe(name, prof, mat, segs=160, closed=False, sharp_deg=35):
    """(r, z) のプロファイルを Z 軸まわりに回す。角は鋭いエッジにする"""
    bm = bmesh.new()
    rings = []
    for r, z in prof:
        if r <= 1e-6:
            rings.append([bm.verts.new((0, 0, z))] * segs)
        else:
            rings.append([bm.verts.new((r * math.cos(a), r * math.sin(a), z))
                          for a in (math.tau * j / segs for j in range(segs))])
    n = len(prof)
    pairs = [(i, i + 1) for i in range(n - 1)] + ([(n - 1, 0)] if closed else [])
    for i0, i1 in pairs:
        a, b = rings[i0], rings[i1]
        for j in range(segs):
            k = (j + 1) % segs
            vs = [a[j], a[k], b[k], b[j]]
            uniq = []
            for v in vs:
                if v not in uniq:
                    uniq.append(v)
            if len(uniq) >= 3:
                try:
                    bm.faces.new(uniq)
                except ValueError:
                    pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    for e in bm.edges:
        if len(e.link_faces) == 2:
            ang = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
            e.smooth = math.degrees(ang) < sharp_deg
    return mesh_from_bm(name, bm, mat, smooth=True)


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


def new_material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    return m, nt, out


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def metal_material(name="BrushedSteel", color=METAL_COLOR, rough=METAL_ROUGH):
    m, nt, out = new_material(name)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = 1.0
    # 異方性（タンジェントは既定で Z 軸まわり → 側面は横筋、上面は同心円）
    set_input(bsdf, ["Anisotropic"], BRUSHED)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    # ヘアライン：Z 方向にだけ細かいノイズ（旋盤で削った細い筋）
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (2.0, 2.0, 400.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 3.0
    set_input(nz, ["Detail"], 6.0)
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    rr = nt.nodes.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value = rough * 0.6
    rr.inputs["To Max"].default_value = rough * 1.4
    nt.links.new(nz.outputs["Fac"], rr.inputs["Value"])
    nt.links.new(rr.outputs["Result"], bsdf.inputs["Roughness"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.05
    bump.inputs["Distance"].default_value = 0.002
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return m


def dark_material(name="DarkRing", rough=0.35):
    """キャップの間の黒いリング・台座（つや消し寄りの黒い樹脂）"""
    m, nt, out = new_material(name)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.012, 0.012, 0.014, 1)
    bsdf.inputs["Roughness"].default_value = rough
    set_input(bsdf, ["Coat Weight", "Clearcoat"], 0.3)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return m


def tube_glass_material():
    m, nt, out = new_material("TubeGlass")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.97, 0.98, 1.0, 1)
    bsdf.inputs["Roughness"].default_value = 0.0
    set_input(bsdf, ["Transmission Weight", "Transmission"], 1.0)
    bsdf.inputs["IOR"].default_value = 1.5
    # 影レイだけはガラスを素通し（中のクリスタル・台座に直接光を届ける）
    lp = nt.nodes.new("ShaderNodeLightPath")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mix.inputs[0])
    nt.links.new(bsdf.outputs[0], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return m


def crystal_material():
    m, nt, out = new_material("Crystal")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["IOR"].default_value = 1.62
    bsdf.inputs["Roughness"].default_value = 0.04
    set_input(bsdf, ["Transmission Weight", "Transmission"], 1.0)
    # 薄膜干渉で面ごとに虹色のきらめき（4.2+ のみ）
    set_input(bsdf, ["Thin Film Thickness"], 420.0)
    set_input(bsdf, ["Thin Film IOR"], 1.45)
    # 正面を向く面は青、ふち（斜めの面）は紫
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.45
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = CRYSTAL_BLUE
    mix.inputs[7].default_value = CRYSTAL_VIOLET
    nt.links.new(lw.outputs["Facing"], mix.inputs[0])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    # 中の光のムラ：根元ほど明るく、ノイズで濃淡
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    hz = nt.nodes.new("ShaderNodeMapRange")
    hz.inputs["From Min"].default_value = BASE_TOP
    hz.inputs["From Max"].default_value = BASE_TOP + CRYSTAL_HEIGHT
    hz.inputs["To Min"].default_value = 1.0
    hz.inputs["To Max"].default_value = 0.35
    nt.links.new(sep.outputs["Z"], hz.inputs["Value"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 4.0
    set_input(nz, ["Detail"], 4.0)
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    nr = nt.nodes.new("ShaderNodeMapRange")
    nr.inputs["From Min"].default_value = 0.35
    nr.inputs["From Max"].default_value = 0.7
    nr.inputs["To Min"].default_value = 0.3
    nr.inputs["To Max"].default_value = 1.2
    nt.links.new(nz.outputs["Fac"], nr.inputs["Value"])
    strength = math_node(nt, "MULTIPLY", hz.outputs["Result"], nr.outputs["Result"])
    strength = math_node(nt, "MULTIPLY", strength, CRYSTAL_GLOW)
    em_col = get_input(bsdf, ["Emission Color", "Emission"])
    nt.links.new(mix.outputs[2], em_col)
    nt.links.new(strength, bsdf.inputs["Emission Strength"])
    # 影レイは素通し（台座の光をさえぎらない）
    lp = nt.nodes.new("ShaderNodeLightPath")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mixs = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mixs.inputs[0])
    nt.links.new(bsdf.outputs[0], mixs.inputs[1])
    nt.links.new(tr.outputs[0], mixs.inputs[2])
    nt.links.new(mixs.outputs[0], out.inputs["Surface"])
    # 中身を青紫に吸収して、厚いところほど色が深くなるように
    ab = nt.nodes.new("ShaderNodeVolumeAbsorption")
    ab.inputs["Color"].default_value = (0.25, 0.3, 1.0, 1.0)
    ab.inputs["Density"].default_value = ABSORB_DENSITY
    nt.links.new(ab.outputs[0], out.inputs["Volume"])
    return m


def emission_material(name, color, strength):
    m, nt, out = new_material(name)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def floor_material():
    m, nt, out = new_material("Floor")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.035, 0.036, 0.04, 1)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 30.0
    set_input(noise, ["Detail"], 8.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 0.45
    mr.inputs["To Max"].default_value = 0.7
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------
# カプセル本体
# ---------------------------------------------------------------
def build_capsule(metal, dark, glass, ring_mat):
    R, Rt = CAP_RADIUS, TUBE_RADIUS
    c = 0.025  # 角の面取り
    # 下キャップ：金属の胴 → 黒いリング → 台座
    bottom = [(0, 0.0), (R - c, 0.0), (R, c), (R, 0.30 - c), (R - c, 0.30),
              (R - 0.012, 0.30), (R - 0.012, 0.302)]
    lathe("CapBottom", bottom + [(R - 0.02, 0.302), (0, 0.302)], metal)
    lathe("RingBottom", [(0, 0.30), (R - 0.018, 0.30), (R - 0.018, BASE_TOP - 0.02),
                         (Rt + 0.02, BASE_TOP - 0.02), (Rt + 0.02, BASE_TOP + 0.03),
                         (Rt + 0.004, BASE_TOP + 0.03), (Rt + 0.004, BASE_TOP),
                         (0, BASE_TOP)], dark)
    # 台座の溝（細い同心円の段）
    lathe("Pedestal", [(0, BASE_TOP), (Rt - 0.06, BASE_TOP), (Rt - 0.06, BASE_TOP + 0.012),
                       (0.40, BASE_TOP + 0.012), (0.40, BASE_TOP + 0.02),
                       (0, BASE_TOP + 0.02)], dark_material("Pedestal", 0.22))
    if RING_GLOW > 0:
        lathe("GlowRing", [(Rt - 0.052, BASE_TOP + 0.0005), (Rt - 0.022, BASE_TOP + 0.0005),
                           (Rt - 0.022, BASE_TOP + 0.008), (Rt - 0.052, BASE_TOP + 0.008)],
              ring_mat, closed=True)

    # ガラス筒（厚み 0.025）。上下は黒いリングの中に差し込む
    t = 0.025
    z0, z1 = TUBE_BOTTOM - 0.015, TUBE_TOP + 0.015
    lathe("Tube", [(Rt, z0), (Rt, z1), (Rt - t, z1), (Rt - t, z0)], glass,
          segs=192, closed=True)

    # 上キャップ：黒いリング → 金属の胴（上面のふちに細い段）
    zt = TUBE_TOP
    lathe("RingTop", [(Rt - 0.03, zt - 0.03), (Rt + 0.02, zt - 0.03), (Rt + 0.02, zt + 0.02),
                      (R - 0.018, zt + 0.02), (R - 0.018, zt + 0.12),
                      (Rt - 0.03, zt + 0.12)], dark, closed=True)
    z2 = zt + 0.12
    z3 = zt + TOP_CAP_H
    lathe("CapTop", [(0, z2), (R - c, z2), (R, z2 + c), (R, z3 - 0.06),
                     (R - 0.006, z3 - 0.06), (R - 0.006, z3 - 0.05), (R, z3 - 0.05),
                     (R, z3 - c), (R - c, z3), (R - 0.05, z3), (R - 0.05, z3 - 0.004),
                     (0, z3 - 0.004)], metal)


# ---------------------------------------------------------------
# クリスタル（凸包で作るとがった多面体）
# ---------------------------------------------------------------
def crystal_points(rng, length, radius):
    """局所座標（+Z が伸びる向き）の点群。六角柱＋ずれた尖り"""
    pts = []
    sides = 6
    rot = rng.uniform(0, math.tau)
    # 根元・胴の中ほど・肩の3段 ＋ 頂点
    rings = [(0.0, 0.75), (0.45, 1.0), (0.70, 0.92)]
    for h, s in rings:
        for k in range(sides):
            a = rot + math.tau * k / sides + rng.uniform(-0.18, 0.18)
            rr = radius * s * rng.uniform(0.82, 1.12)
            pts.append(Vector((rr * math.cos(a), rr * math.sin(a),
                               length * (h + rng.uniform(-0.04, 0.04)))))
    # 尖りの面をいくつかに割るための点
    tip = Vector((rng.uniform(-0.15, 0.15) * radius, rng.uniform(-0.15, 0.15) * radius, length))
    pts.append(tip)
    for k in range(3):
        a = rng.uniform(0, math.tau)
        pts.append(tip.lerp(Vector((radius * 0.7 * math.cos(a), radius * 0.7 * math.sin(a),
                                    length * 0.78)), rng.uniform(0.35, 0.6)))
    return pts


def build_crystal(name, rng, mat, base, direction, length, radius, spin=0.0):
    pts = crystal_points(rng, length, radius)
    rot = Vector((0, 0, 1)).rotation_difference(direction.normalized()).to_matrix()
    rot = rot @ Matrix.Rotation(spin, 3, "Z")
    bm = bmesh.new()
    for p in pts:
        bm.verts.new(base + rot @ p)
    res = bmesh.ops.convex_hull(bm, input=bm.verts[:])
    # 凸包に使われなかった内側の点を消す
    bmesh.ops.delete(bm, geom=[g for g in res.get("geom_interior", [])
                               if isinstance(g, bmesh.types.BMVert)], context="VERTS")
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(2), verts=bm.verts[:],
                             edges=bm.edges[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return mesh_from_bm(name, bm, mat, smooth=False)


def build_crystals(rng, mat):
    z = BASE_TOP + 0.005
    h = CRYSTAL_HEIGHT
    # メインの結晶（根元を少し沈める）
    build_crystal("CrystalMain", rng, mat, Vector((0.0, 0.0, z - 0.06)),
                  Vector((0.02, 0.0, 1.0)), h, 0.23)
    # 背後に2本目の大きめの結晶
    build_crystal("CrystalBack", rng, mat, Vector((0.07, 0.10, z - 0.04)),
                  Vector((0.18, 0.15, 1.0)), h * 0.78, 0.15)
    # 根元に小さい結晶を外向きに散らす
    for i in range(SIDE_CRYSTALS):
        a = math.radians(-160 + 320 * i / max(1, SIDE_CRYSTALS - 1)) + rng.uniform(-0.2, 0.2)
        a -= math.pi / 2  # 正面（-Y）寄りから並べる
        off = rng.uniform(0.10, 0.17)
        base = Vector((off * math.cos(a), off * math.sin(a), z - 0.04))
        tilt = rng.uniform(0.45, 0.9)
        d = Vector((math.cos(a) * tilt, math.sin(a) * tilt, 1.0))
        build_crystal(f"CrystalSide{i}", rng, mat, base, d,
                      h * rng.uniform(0.28, 0.5), rng.uniform(0.06, 0.1), rng.uniform(0, 1))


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

    # 左右の縦長ソフトボックス：金属とガラスに縦の白いハイライト
    area("StripL", (-3.0, -2.6, 2.2), 260, 0.4, (1.0, 0.99, 0.97),
         shape="RECTANGLE", size_y=4.0)
    area("StripR", (3.4, -1.6, 2.0), 160, 0.4, (0.95, 0.97, 1.0),
         shape="RECTANGLE", size_y=4.0)
    # 真上：キャップ上面のヘアラインを光らせる
    area("Top", (0.0, -0.6, 5.5), 90, 2.2, (1.0, 1.0, 1.0))
    # 奥から：輪郭を立てる
    area("Rim", (0.0, 4.0, 3.0), 120, 3.0, (0.85, 0.9, 1.0))
    area("Fill", (-3.0, -7.0, 1.4), 40, 5.0, (0.9, 0.93, 1.0))

    # クリスタルの根元から台座とガラスを照らす青い光
    pl = bpy.data.lights.new("CrystalGlow", "POINT")
    pl.energy = GLOW_POWER
    pl.color = GLOW_COLOR
    pl.shadow_soft_size = 0.12
    po = link_obj(bpy.data.objects.new("CrystalGlow", pl))
    po.location = (0.0, -0.05, BASE_TOP + 0.18)
    po.visible_camera = False
    # 結晶やガラス越しに光源そのものが白い玉として写らないように
    for attr in ("visible_glossy", "visible_transmission", "visible_diffuse"):
        if hasattr(po, attr):
            setattr(po, attr, False)
    # 床にうっすら青い反射（カプセルの足元）
    fl = bpy.data.lights.new("FloorGlow", "POINT")
    fl.energy = 6.0
    fl.color = GLOW_COLOR
    fl.shadow_soft_size = 0.3
    fo = link_obj(bpy.data.objects.new("FloorGlow", fl))
    fo.location = (0.0, -1.2, 0.08)
    fo.visible_camera = False

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 85
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 5.6
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = (0.0, -9.2, 3.0)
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
        set_input(gl, ["Threshold"], 1.0)
        set_input(gl, ["Strength"], 0.35)
        set_input(gl, ["Size"], 0.5)
    else:
        gl.glare_type = "BLOOM" if "BLOOM" in [i.identifier for i in
                                               gl.bl_rna.properties["glare_type"].enum_items] else "FOG_GLOW"
        gl.threshold = 1.0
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
    sc.cycles.glossy_bounces = 8
    sc.cycles.caustics_refractive = False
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
    bg.inputs["Color"].default_value = (0.05, 0.05, 0.055, 1)
    bg.inputs["Strength"].default_value = 0.5
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    clear_scene()
    rng = random.Random(SEED)
    build_capsule(metal_material(), dark_material(), tube_glass_material(),
                  emission_material("GlowRing", RING_COLOR, RING_GLOW))
    build_crystals(rng, crystal_material())
    build_stage()
    build_lights_camera((0.0, 0.0, (TUBE_TOP + TOP_CAP_H) * 0.5))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
