"""
Blender制作日記 2026-11-30 : 鋼の大型ハンドガン (Steel Heavy Pistol)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python steel_heavy_pistol.py -- --render out.png

内容:
  - 架空の大型自動拳銃（実在モデルの再現ではないオリジナル造形、刻印・ロゴなし）
  - 側面プロファイル（XZ）を押し出し → ブーリアン（用心鉄の穴・セレーション・銃口）→ ベベル
  - スライドはヘアライン仕上げのステンレス、フレームはビーズブラスト風のつや消しステンレス
  - ハンマー・トリガー・レバー類は黒染めの鉄、グリップはチェッカリング入りの黒い樹脂
  - 暗いホリゾントの床に寝かせ、細長いストリップライトで金属のエッジを拾う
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
STEEL_COLOR = (0.58, 0.58, 0.59, 1.0)   # スライド（ステンレス）の色
FRAME_COLOR = (0.50, 0.50, 0.51, 1.0)   # フレームの色（少し暗め）
FLAT_ROUGH = 0.12                       # 平らな側面（ヘアライン磨き）の粗さ
ROUND_ROUGH = 0.30                      # 丸い面・上面（ビーズブラスト）の粗さ
CAVITY = 0.6                            # 溝の奥の汚れの濃さ
SCRATCH = 0.6                           # 擦り傷の量
BRUSH_STRENGTH = 0.15                   # ヘアラインの凹凸の強さ
BLUED_COLOR = (0.035, 0.035, 0.04, 1.0) # 黒染め部品の色
GRIP_COLOR = (0.03, 0.03, 0.032, 1.0)  # グリップ（樹脂）の色
GRIP_ROUGH = 0.42                       # グリップのつや（小さいほど光る）
CHECKER_SCALE = 40.0                    # グリップのチェッカリングの細かさ
GUN_ANGLE = 28.0                        # 床の上での向き（度、銃口が右上へ）
FLOOR_COLOR = (0.010, 0.010, 0.011, 1)   # 床・背景の色
FSTOP = 4.0                             # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)               # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                       # True で120フレームの回転アニメ

# 寸法（1ユニット = 10cm。全長およそ27cm）
SLIDE_HALF = 0.165    # スライドの半分の厚み
FRAME_HALF = 0.150    # フレームの半分の厚み
GRIP_HALF = 0.240     # グリップの半分の厚み（ふくらみの頂上）
GRIP_WALL = 0.165     # グリップの縁の半分の厚み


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


def arc(cx, cz, r, a0, a1, n=8):
    """中心(cx,cz)・半径rの円弧上の点（角度は度）"""
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cz + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def profile_bm(pts, y0, y1):
    """XZ平面の輪郭 pts を Y方向 y0→y1 に押し出した bmesh"""
    bm = bmesh.new()
    a = [bm.verts.new((x, y0, z)) for x, z in pts]
    b = [bm.verts.new((x, y1, z)) for x, z in pts]
    bm.faces.new(a)
    bm.faces.new(b[::-1])
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def box_bm(bm, x0, x1, y0, y1, z0, z1):
    """既存 bmesh に箱を追加"""
    v = [bm.verts.new((x, y, z)) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
        bm.faces.new([v[i] for i in f])
    return bm


def cyl_bm(bm, cx, cz, r, y0, y1, n=32, axis="Y", x0=None, x1=None):
    """Y軸方向（またはX軸方向）の円柱を bmesh に追加"""
    if axis == "Y":
        ring0 = [bm.verts.new((cx + r * math.cos(t), y0, cz + r * math.sin(t)))
                 for t in [i / n * math.tau for i in range(n)]]
        ring1 = [bm.verts.new((cx + r * math.cos(t), y1, cz + r * math.sin(t)))
                 for t in [i / n * math.tau for i in range(n)]]
    else:  # X軸方向：cx が y の中心、cz が z の中心
        ring0 = [bm.verts.new((x0, cx + r * math.cos(t), cz + r * math.sin(t)))
                 for t in [i / n * math.tau for i in range(n)]]
        ring1 = [bm.verts.new((x1, cx + r * math.cos(t), cz + r * math.sin(t)))
                 for t in [i / n * math.tau for i in range(n)]]
    bm.faces.new(ring0)
    bm.faces.new(ring1[::-1])
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[-(n + 2):])
    return bm


def make_obj(name, bm, mat, parent, bevel=0.008, segments=3):
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    ob = link_obj(bpy.data.objects.new(name, me))
    ob.parent = parent
    ob["bevel"] = (bevel, segments)
    return ob


def make_cutter(name, bm, parent):
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    ob = link_obj(bpy.data.objects.new(name, me))
    ob.parent = parent
    ob.display_type = "WIRE"
    ob.hide_render = True
    ob.visible_camera = False
    ob.visible_shadow = False
    return ob


def add_boolean(ob, cutter):
    md = ob.modifiers.new("Bool_" + cutter.name, "BOOLEAN")
    md.operation = "DIFFERENCE"
    md.object = cutter
    md.solver = "EXACT"
    return md


def finish_modifiers(ob):
    """ブーリアンの後にベベル（角を丸めて光を拾わせる）"""
    w, seg = ob["bevel"]
    if w <= 0:
        return
    md = ob.modifiers.new("Bevel", "BEVEL")
    md.width = w
    md.segments = int(seg)
    md.limit_method = "ANGLE"
    md.angle_limit = math.radians(30)
    md.harden_normals = True
    md.miter_outer = "MITER_ARC"


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def steel_material(name, color, front_strap=False):
    """ステンレス。実物の定番仕上げにならい、
    平らな側面（法線がほぼ±Y）＝ヘアライン磨き、丸い面・上面＝ビーズブラストのつや消しに塗り分ける。
    溝の奥は汚れで暗く、表面にはうっすら擦り傷。front_strap=True でグリップ前面にチェッカリング"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    bsdf = N.get("Principled BSDF")
    bsdf.inputs["Metallic"].default_value = 1.0
    tc = N.new("ShaderNodeTexCoord")

    def node(kind, **inputs):
        nd = N.new(kind)
        for k, v in inputs.items():
            nd.inputs[k].default_value = v
        return nd

    def math_node(op, a=None, b=None, clamp=False):
        nd = N.new("ShaderNodeMath")
        nd.operation = op
        nd.use_clamp = clamp
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                nd.inputs[i].default_value = v
            else:
                L.new(v, nd.inputs[i])
        return nd.outputs[0]

    def map_range(src, f0, f1, t0, t1):
        nd = node("ShaderNodeMapRange")
        nd.inputs["From Min"].default_value = f0
        nd.inputs["From Max"].default_value = f1
        nd.inputs["To Min"].default_value = t0
        nd.inputs["To Max"].default_value = t1
        L.new(src, nd.inputs["Value"])
        return nd.outputs["Result"]

    # --- 平らな側面のマスク（オブジェクト空間の法線のY成分）
    sep_n = N.new("ShaderNodeSeparateXYZ")
    L.new(tc.outputs["Normal"], sep_n.inputs[0])
    flat = map_range(math_node("ABSOLUTE", sep_n.outputs["Y"]), 0.90, 0.98, 0.0, 1.0)

    # --- ヘアライン（X方向に引き伸ばしたノイズ）とビーズブラスト（細かい粒）
    mp_b = N.new("ShaderNodeMapping")
    mp_b.inputs["Scale"].default_value = (1.0, 250.0, 250.0)
    L.new(tc.outputs["Object"], mp_b.inputs["Vector"])
    brush = node("ShaderNodeTexNoise", Scale=1.0)
    set_input(brush, ["Detail"], 4.0)
    L.new(mp_b.outputs["Vector"], brush.inputs["Vector"])
    blast = node("ShaderNodeTexNoise", Scale=300.0)
    set_input(blast, ["Detail"], 2.0)
    L.new(tc.outputs["Object"], blast.inputs["Vector"])

    # --- 擦り傷（ボロノイの境界線を細く拾い、別のノイズで間引く）
    vor = N.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 9.0
    L.new(tc.outputs["Object"], vor.inputs["Vector"])
    lines = map_range(vor.outputs["Distance"], 0.0, 0.012, 1.0, 0.0)
    sparse = node("ShaderNodeTexNoise", Scale=2.5)
    L.new(tc.outputs["Object"], sparse.inputs["Vector"])
    scratch = math_node("MULTIPLY", lines,
                        map_range(sparse.outputs["Fac"], 0.55, 0.65, 0.0, SCRATCH), clamp=True)

    # --- 溝の奥の汚れ（近距離のAO）
    ao = N.new("ShaderNodeAmbientOcclusion")
    ao.only_local = True
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.04
    grime = map_range(ao.outputs["AO"], 0.3, 0.9, CAVITY, 0.0)

    # --- 粗さ：ブラスト面 / 磨き面 を混ぜ、傷と汚れで少し上げる
    r_round = map_range(blast.outputs["Fac"], 0.3, 0.7, ROUND_ROUGH * 0.85, ROUND_ROUGH * 1.15)
    r_flat = map_range(brush.outputs["Fac"], 0.3, 0.7, FLAT_ROUGH * 0.7, FLAT_ROUGH * 1.3)
    mix_r = N.new("ShaderNodeMix")
    mix_r.data_type = "FLOAT"
    L.new(flat, mix_r.inputs[0])
    L.new(r_round, mix_r.inputs[2])
    L.new(r_flat, mix_r.inputs[3])
    rough = math_node("ADD", mix_r.outputs[0], math_node("MULTIPLY", scratch, 0.18))
    rough = math_node("ADD", rough, math_node("MULTIPLY", grime, 0.4), clamp=True)
    L.new(rough, bsdf.inputs["Roughness"])

    # --- 色：汚れで暗く、ブラスト面はわずかに暗め
    mix_c = N.new("ShaderNodeMix")
    mix_c.data_type = "RGBA"
    L.new(math_node("ADD", grime, math_node("MULTIPLY", math_node("SUBTRACT", 1.0, flat), 0.12)),
          mix_c.inputs[0])
    mix_c.inputs[6].default_value = color
    mix_c.inputs[7].default_value = (0.08, 0.075, 0.07, 1.0)
    L.new(mix_c.outputs[2], bsdf.inputs["Base Color"])

    # --- 凹凸：面の仕上げ → （必要なら）前面チェッカリング
    h_mix = N.new("ShaderNodeMix")
    h_mix.data_type = "FLOAT"
    L.new(flat, h_mix.inputs[0])
    L.new(blast.outputs["Fac"], h_mix.inputs[2])
    L.new(brush.outputs["Fac"], h_mix.inputs[3])
    bump = node("ShaderNodeBump", Strength=BRUSH_STRENGTH, Distance=0.002)
    L.new(math_node("SUBTRACT", h_mix.outputs[0], math_node("MULTIPLY", scratch, 0.5)),
          bump.inputs["Height"])
    normal_out = bump.outputs["Normal"]
    if front_strap:
        # 前面・背面（法線がXZ平面内）かつグリップの高さ（Z<0.3）だけに菱形の刻み
        sep_p = N.new("ShaderNodeSeparateXYZ")
        L.new(tc.outputs["Object"], sep_p.inputs[0])
        low = map_range(sep_p.outputs["Z"], 0.32, 0.25, 0.0, 1.0)
        side = map_range(math_node("ABSOLUTE", sep_n.outputs["Y"]), 0.5, 0.2, 0.0, 1.0)
        waves = []
        for ang in (45, -45):
            mp = N.new("ShaderNodeMapping")
            mp.inputs["Rotation"].default_value = (math.radians(ang), 0, math.radians(90))
            L.new(tc.outputs["Object"], mp.inputs["Vector"])
            wv = N.new("ShaderNodeTexWave")
            wv.wave_profile = "TRI"
            wv.inputs["Scale"].default_value = CHECKER_SCALE
            set_input(wv, ["Distortion"], 0.0)
            set_input(wv, ["Detail"], 0.0)
            L.new(mp.outputs["Vector"], wv.inputs["Vector"])
            waves.append(wv.outputs["Fac"])
        diamond = math_node("MINIMUM", waves[0], waves[1])
        mask = math_node("MULTIPLY", low, side)
        bump2 = node("ShaderNodeBump", Distance=0.01)
        L.new(mask, bump2.inputs["Strength"])
        L.new(diamond, bump2.inputs["Height"])
        L.new(normal_out, bump2.inputs["Normal"])
        normal_out = bump2.outputs["Normal"]
    L.new(normal_out, bsdf.inputs["Normal"])
    set_input(bsdf, ["Anisotropic"], 0.0)
    return m


def blued_material():
    m = bpy.data.materials.new("BluedSteel")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = BLUED_COLOR
    bsdf.inputs["Metallic"].default_value = 1.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 40.0
    set_input(noise, ["Detail"], 8.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 0.32
    mr.inputs["To Max"].default_value = 0.5
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    return m


def grip_material():
    """黒い樹脂。45度に傾けた2方向の波を掛け合わせてチェッカリングの凹凸にする"""
    m = bpy.data.materials.new("Grip")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = GRIP_COLOR
    bsdf.inputs["Roughness"].default_value = GRIP_ROUGH
    set_input(bsdf, ["Specular IOR Level", "Specular"], 0.5)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    waves = []
    for ang in (45, -45):
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (0, math.radians(ang), 0)  # 側面(XZ)内で±45度
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
        wv = nt.nodes.new("ShaderNodeTexWave")
        wv.wave_profile = "TRI"
        wv.inputs["Scale"].default_value = CHECKER_SCALE
        set_input(wv, ["Distortion"], 0.0)
        set_input(wv, ["Detail"], 0.0)
        nt.links.new(mp.outputs["Vector"], wv.inputs["Vector"])
        waves.append(wv)
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MINIMUM"
    nt.links.new(waves[0].outputs["Fac"], mul.inputs[0])
    nt.links.new(waves[1].outputs["Fac"], mul.inputs[1])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.9
    bump.inputs["Distance"].default_value = 0.01
    nt.links.new(mul.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def floor_material():
    m = bpy.data.materials.new("Floor")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = FLOOR_COLOR
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    set_input(noise, ["Detail"], 4.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 0.35
    mr.inputs["To Max"].default_value = 0.6
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    return m


# ---------------------------------------------------------------
# 拳銃（ローカル座標：+X が銃口、+Z が上、-Y が左側面）
# ---------------------------------------------------------------
SLIDE_BOTTOM, SLIDE_TOP = 0.93, 1.36
BORE_Z = 1.16


def build_slide(gun, mat):
    pts = [(-0.10, SLIDE_BOTTOM), (2.40, SLIDE_BOTTOM), (2.40, 1.29), (2.33, SLIDE_TOP),
           (0.06, SLIDE_TOP), (-0.10, 1.31)]
    bm = profile_bm(pts, -SLIDE_HALF, SLIDE_HALF)
    # 上面の長手方向の角を面取り
    top_edges = [e for e in bm.edges
                 if all(abs(v.co.z - SLIDE_TOP) < 1e-4 and abs(abs(v.co.y) - SLIDE_HALF) < 1e-4
                        for v in e.verts)]
    bmesh.ops.bevel(bm, geom=top_edges, offset=0.05, segments=1, affect="EDGES")
    slide = make_obj("Slide", bm, mat, gun, bevel=0.014, segments=4)

    # 後ろのセレーション（垂直の溝を左右に）
    cb = bmesh.new()
    for i in range(9):
        x = 0.06 + i * 0.048
        for s in (-1, 1):
            box_bm(cb, x, x + 0.022, s * (SLIDE_HALF - 0.02), s * (SLIDE_HALF + 0.05),
                   SLIDE_BOTTOM + 0.05, SLIDE_TOP - 0.035)
    add_boolean(slide, make_cutter("SerrationCut", cb, gun))

    # 側面の長いフラット溝（スライド前半の装飾ライン）
    gb = bmesh.new()
    for s in (-1, 1):
        box_bm(gb, 0.75, 1.85, s * (SLIDE_HALF - 0.012), s * (SLIDE_HALF + 0.05), 1.20, 1.235)
    add_boolean(slide, make_cutter("GrooveCut", gb, gun))

    # 前側のセレーション（後ろより短く少なめ）
    fb = bmesh.new()
    for i in range(6):
        x = 1.97 + i * 0.048
        for s in (-1, 1):
            box_bm(fb, x, x + 0.022, s * (SLIDE_HALF - 0.018), s * (SLIDE_HALF + 0.05),
                   SLIDE_BOTTOM + 0.07, SLIDE_TOP - 0.06)
    add_boolean(slide, make_cutter("FrontSerrationCut", fb, gun))

    # 銃口の穴（スライド前面のバレル用）
    hb = bmesh.new()
    cyl_bm(hb, 0.0, BORE_Z, 0.122, 0, 0, axis="X", x0=2.30, x1=2.50)
    add_boolean(slide, make_cutter("MuzzleCut", hb, gun))
    return slide


def build_barrel(gun, mat):
    bm = bmesh.new()
    cyl_bm(bm, 0.0, BORE_Z, 0.112, 0, 0, n=48, axis="X", x0=2.20, x1=2.43)
    barrel = make_obj("Barrel", bm, mat, gun, bevel=0.01, segments=3)
    cb = bmesh.new()
    cyl_bm(cb, 0.0, BORE_Z, 0.062, 0, 0, n=40, axis="X", x0=1.9, x1=2.6)
    add_boolean(barrel, make_cutter("BoreCut", cb, gun))
    return barrel


def build_frame(gun, mat):
    pts = [(2.30, 0.93), (2.30, 0.78), (2.24, 0.75), (1.70, 0.73)]
    pts += arc(1.33, 0.52, 0.28, 50, -90, 10)[0:]          # 用心鉄の前
    pts += [(0.82, 0.25), (0.70, 0.28), (0.62, 0.37)]       # 用心鉄の下→グリップ前
    pts += [(0.38, -0.37), (0.34, -0.42), (-0.36, -0.42), (-0.40, -0.37)]  # グリップ
    pts += [(-0.13, 0.42), (-0.12, 0.56)]                   # 後ろのストラップ
    pts += [(-0.22, 0.66), (-0.36, 0.72), (-0.48, 0.75), (-0.52, 0.80),
            (-0.44, 0.86), (-0.22, 0.90), (-0.10, 0.93)]    # ビーバーテイル
    bm = profile_bm(pts, -FRAME_HALF, FRAME_HALF)
    frame = make_obj("Frame", bm, mat, gun, bevel=0.04, segments=5)  # フレームの角は大きく丸める

    # ダストカバー下のレール（溝つき）
    rb = profile_bm([(1.72, 0.76), (2.28, 0.76), (2.28, 0.70), (2.24, 0.665),
                     (1.76, 0.665), (1.72, 0.70)], -0.11, 0.11)
    rail = make_obj("Rail", rb, mat, gun, bevel=0.006)
    sb = bmesh.new()
    for i in range(5):
        x = 1.80 + i * 0.095
        box_bm(sb, x, x + 0.04, -0.2, 0.2, 0.60, 0.70)
    add_boolean(rail, make_cutter("RailSlots", sb, gun))

    hole = [(0.74, 0.69), (1.30, 0.69)] + arc(1.30, 0.52, 0.17, 88, -90, 10)[1:]
    hole += [(0.86, 0.35), (0.77, 0.41), (0.73, 0.53)]
    hb = profile_bm(hole, -0.4, 0.4)
    add_boolean(frame, make_cutter("GuardHole", hb, gun))
    return frame


def pillow_bm(pts, wall, crown, rings=18):
    """クッションのようにふくらんだ板。
    輪郭を中心へ縮めた輪を重ね、高さは円弧＋放物線（縁は丸く、中央までなだらか）にする"""
    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cz = sum(p[1] for p in pts) / n
    prof = []
    for i in range(rings + 1):
        u = 0.97 * (i / rings) ** 1.6          # 縁ほど輪を細かく
        circ = math.sqrt(max(0.0, 2 * u - u * u))   # 縁を丸める
        para = 1.0 - (1.0 - u) ** 2                   # 中央までなだらかに盛り上げる
        prof.append((1.0 - u, wall + crown * (0.35 * circ + 0.65 * para)))
    seq = [(k, -y) for k, y in reversed(prof)] + prof
    bm = bmesh.new()
    loops = [[bm.verts.new((cx + (x - cx) * k, y, cz + (z - cz) * k)) for x, z in pts]
             for k, y in seq]
    for loop, y in ((loops[0], seq[0][1]), (loops[-1], seq[-1][1])):
        c = bm.verts.new((cx, y, cz))
        for i in range(n):
            bm.faces.new((loop[i], loop[(i + 1) % n], c))
    for a, b in zip(loops, loops[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def build_grip(gun, mat):
    # 輪郭を細かく分割（角は丸める）して、ふくらみが滑らかに出るようにする
    corners = [(0.55, 0.36), (0.20, 0.55), (-0.04, 0.50), (-0.08, 0.40),
               (-0.33, -0.30), (0.33, -0.30)]
    pts = []
    for i, c in enumerate(corners):
        p0, p1, p2 = Vector(corners[i - 1]), Vector(c), Vector(corners[(i + 1) % len(corners)])
        a = p1 + (p0 - p1).normalized() * 0.05
        b = p1 + (p2 - p1).normalized() * 0.05
        for k in range(4):  # 角を2次ベジェで丸める
            t = k / 3
            q = a * (1 - t) ** 2 + p1 * 2 * t * (1 - t) + b * t * t
            pts.append((q.x, q.y))
    bm = pillow_bm(pts, GRIP_WALL, GRIP_HALF - GRIP_WALL)
    return make_obj("Grip", bm, mat, gun, bevel=0)  # 曲面なのでベベル（法線の固定）はかけない


def build_small_parts(gun, mat_dark, mat_frame):
    # マガジンの底板
    bm = profile_bm([(0.36, -0.40), (0.38, -0.50), (-0.42, -0.50), (-0.40, -0.40)],
                    -0.165, 0.165)
    make_obj("MagBase", bm, mat_frame, gun, bevel=0.012)

    # ハンマー
    pts = [(-0.08, 1.04), (-0.20, 1.10), (-0.30, 1.26), (-0.34, 1.37), (-0.27, 1.40),
           (-0.18, 1.33), (-0.08, 1.20)]
    make_obj("Hammer", profile_bm(pts, -0.06, 0.06), mat_dark, gun, bevel=0.01)

    # トリガー（弓なりの板）
    front = arc(1.34, 0.56, 0.24, 140, 205, 8)
    back = arc(1.34, 0.56, 0.31, 205, 140, 8)
    make_obj("Trigger", profile_bm(front + back, -0.05, 0.05), mat_dark, gun, bevel=0.008)

    # 照準（フロント・リア）
    make_obj("FrontSight", profile_bm([(2.17, SLIDE_TOP - 0.01), (2.21, 1.45), (2.29, 1.45),
                                       (2.31, SLIDE_TOP - 0.01)], -0.03, 0.03),
             mat_dark, gun, bevel=0.006)
    bm = bmesh.new()
    box_bm(bm, 0.02, 0.22, -0.12, 0.12, SLIDE_TOP - 0.01, 1.40)
    box_bm(bm, 0.04, 0.20, -0.12, -0.035, 1.39, 1.45)
    box_bm(bm, 0.04, 0.20, 0.035, 0.12, 1.39, 1.45)
    make_obj("RearSight", bm, mat_dark, gun, bevel=0.006)

    # 左側面のレバー類（スライドストップ・セーフティ）
    side0, side1 = -FRAME_HALF - 0.03, -FRAME_HALF + 0.01
    make_obj("SlideStop", profile_bm([(1.00, 0.84), (1.38, 0.84), (1.46, 0.88),
                                      (1.44, 0.95), (1.30, 0.97), (1.06, 0.95)], side0, side1),
             mat_dark, gun, bevel=0.008)
    make_obj("Safety", profile_bm([(-0.06, 0.80), (0.16, 0.80), (0.30, 0.84),
                                   (0.30, 0.90), (0.18, 0.92), (-0.06, 0.91)], side0, side1),
             mat_dark, gun, bevel=0.008)
    # マガジンキャッチ・ピン
    bm = bmesh.new()
    cyl_bm(bm, 0.64, 0.58, 0.045, side0 + 0.005, side1)
    make_obj("MagRelease", bm, mat_dark, gun, bevel=0.008)
    bm = bmesh.new()
    for cx, cz, r in ((1.80, 0.84, 0.03), (0.33, 0.78, 0.028), (1.95, 0.82, 0.0)):
        if r > 0:
            cyl_bm(bm, cx, cz, r, -FRAME_HALF - 0.004, FRAME_HALF + 0.004, n=20)
    make_obj("Pins", bm, mat_frame, gun, bevel=0.004, segments=2)


def build_pistol():
    gun = link_obj(bpy.data.objects.new("Pistol", None))
    slide_m = steel_material("SlideSteel", STEEL_COLOR)
    frame_m = steel_material("FrameSteel", FRAME_COLOR, front_strap=True)
    dark_m = blued_material()
    grip_m = grip_material()
    build_slide(gun, slide_m)
    build_barrel(gun, slide_m)
    build_frame(gun, frame_m)
    build_grip(gun, grip_m)
    build_small_parts(gun, dark_m, frame_m)
    for ob in gun.children:
        if "bevel" in ob:
            finish_modifiers(ob)
    # 左側面を上にして床に寝かせる（一番厚いグリップが床に接する）
    gun.rotation_euler = (math.radians(-90), 0, math.radians(GUN_ANGLE))
    gun.location = (0, 0, GRIP_HALF)
    return gun


# ---------------------------------------------------------------
# ステージ・ライト・カメラ・レンダー
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -12 + t * 2 * 16, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 4 + math.sin(a) * 6, 6 - math.cos(a) * 6
        prof.append((y, z))
    prof.append((10, 16))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-16, 16)]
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
    def area(name, loc, energy, size, color=(1, 1, 1), aim=target_loc, size_y=None):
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
        d = Vector(aim) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    t = Vector(target_loc)
    # 上を向いた面に映り込む位置に横長のストリップ（金属に1本の帯状ハイライト）
    # 近くに置くと場所ごとに映り込みが変わり、平らな面にも帯とグラデーションが出る
    area("TopStrip", t + Vector((0.3, 1.4, 2.1)), 160, 8.0, (1.0, 0.98, 0.95), size_y=0.22)
    area("Soft", t + Vector((-2.8, 0.8, 2.6)), 120, 2.0, (0.95, 0.97, 1.0))   # なだらかなグラデーション
    area("StripL", t + Vector((-5.0, 0.0, 1.6)), 500, 0.3, (0.95, 0.97, 1.0), size_y=6.0)  # エッジ用
    area("StripR", t + Vector((5.0, 1.5, 1.8)), 400, 0.3, (1.0, 0.96, 0.9), size_y=6.0)
    area("Fill", t + Vector((0.0, -6.0, 3.0)), 40, 4.0)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 85
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = Vector(target_loc) + Vector((0.0, -6.1, 7.3)) * 1.2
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
    bg.inputs["Strength"].default_value = 0.15


# ---------------------------------------------------------------
def main():
    clear_scene()
    gun = build_pistol()
    build_stage()
    bpy.context.view_layer.update()
    center = gun.matrix_world @ Vector((0.75, 0.0, 0.45))   # 拳銃の見た目の中心
    build_lights_camera(tuple(center))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--res" in argv:  # 試し用: --res 540 675 --samples 24
        i = argv.index("--res")
        sc = bpy.context.scene
        sc.render.resolution_x, sc.render.resolution_y = int(argv[i + 1]), int(argv[i + 2])
    if "--samples" in argv:
        bpy.context.scene.cycles.samples = int(argv[argv.index("--samples") + 1])
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
