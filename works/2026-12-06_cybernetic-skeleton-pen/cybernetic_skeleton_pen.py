"""
Blender制作日記 2026-12-06 : サイバネティック・スケルトンペン (Cybernetic Skeleton Pen)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_skeleton_pen.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 透明な軸のノック式ボールペン。中のリフィル（光るシアンのインク）、バネ、
    3本のフレームの棒と光るリング、ラチェットの歯車が透けて見える
  - スモークの透明グリップ、ガンメタルの口金、角ばったワイヤークリップ、
    フィン付きのノックボタン（てっぺんがシアンに光る）
  - 暗いホリゾントにうっすら光るグリッド、ペンは斜めに浮かせて床に影を落とす
  Blender 4.x / 5.x 対応（単位は 1 = 1cm）
"""

import bpy
import bmesh
import math
import sys
from mathutils import Vector, Matrix

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
CYAN = (0.0, 0.6, 1.0, 1.0)              # インク・リング・ボタンの発光
MAGENTA = (0.9, 0.0, 0.8, 1.0)           # フレームの棒の光る節
GLOW_STRENGTH = 10.0                     # 発光の強さ
INK_STRENGTH = 4.0                       # インクの発光の強さ
INK_LEVEL = 0.72                         # インクの残量（0〜1）
BARREL_TINT = (0.92, 0.96, 1.0, 1.0)     # 透明な軸の色
GRIP_TINT = (0.5, 0.58, 0.68, 1.0)       # スモークのグリップの色
METAL_COLOR = (0.22, 0.23, 0.26, 1.0)    # ガンメタル
CLIP_COLOR = (0.9, 0.91, 0.95, 1.0)      # クリップ（サテンの銀）
CLIP_ROUGH = 0.3                         # クリップの粗さ（低いほど鏡面で暗い背景を映す）
CLIP_WIRE = 0.055                        # クリップのワイヤーの太さ（半径）
FLOOR_COLOR = (0.018, 0.02, 0.028, 1.0)  # 床・背景
GRID_STRENGTH = 0.12                     # 床のグリッドの光（0で消す）
GRID_SIZE = 2.0                          # グリッドの間隔（cm）
GRID_FADE = (3.0, 14.0)                  # グリッドが消え始める／消えきる距離（cm）
PEN_ANGLE = 52.0                         # 床の上でのペンの向き（度）
PEN_ROLL = 10.0                          # 軸まわりの回転（クリップの向き、度）
PEN_HEIGHT = 1.6                         # 床からの浮き（cm）
FRAME_RODS = 3                           # 中のフレームの棒の本数
CAMERA_LENS = 95                         # 焦点距離（mm）
FSTOP = 4.0                              # ボケの強さ（小さいほどボケる）
BLOOM = True
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ

# ペンの寸法（軸方向 z、cm）
TIP_TOP = 1.3        # 口金の上端
GRIP_TOP = 3.42      # グリップの上端
JOINT_TOP = 3.78     # つなぎリングの上端
BARREL_TOP = 11.9    # 透明な軸の上端
CAP_TOP = 12.62      # 天冠の上端
BUTTON_TOP = 13.7    # ノックボタンの上端
BARREL_R = 0.56      # 軸の外半径
WALL = 0.06          # 軸の肉厚
PEN_LEN = BUTTON_TOP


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


def link_obj(ob, parent=None):
    bpy.context.collection.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    return ob


PEN = None  # 部品の親（Empty）


def mesh_from_bm(name, bm, mat, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    if hasattr(me, "use_auto_smooth"):
        me.use_auto_smooth = True
        me.auto_smooth_angle = math.radians(180)
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me), PEN)


def lathe(name, prof, mat, segs=96, closed=True, sharp_deg=35):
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
            uniq = []
            for v in (a[j], a[k], b[k], b[j]):
                if v not in uniq:
                    uniq.append(v)
            if len(uniq) >= 3:
                try:
                    bm.faces.new(uniq)
                except ValueError:
                    pass
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    for e in bm.edges:
        if len(e.link_faces) == 2:
            ang = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
            e.smooth = math.degrees(ang) < sharp_deg
    return mesh_from_bm(name, bm, mat)


def tube_prof(r_out, r_in, z0, z1):
    """肉厚のある筒（ワッシャー）の閉じたプロファイル"""
    return [(r_in, z0), (r_out, z0), (r_out, z1), (r_in, z1)]


def toothed_ring(name, r_in, r_root, r_tip, teeth, z0, z1, mat):
    """歯車：外周に台形の歯を持つ穴あき円盤"""
    bm = bmesh.new()
    segs = teeth * 4
    outer, inner = [], []
    for i in range(segs):
        a = math.tau * i / segs
        r = r_tip if (i % 4) in (1, 2) else r_root
        outer.append((r * math.cos(a), r * math.sin(a)))
        inner.append((r_in * math.cos(a), r_in * math.sin(a)))
    ob = [bm.verts.new((x, y, z0)) for x, y in outer]
    ot = [bm.verts.new((x, y, z1)) for x, y in outer]
    ib = [bm.verts.new((x, y, z0)) for x, y in inner]
    it = [bm.verts.new((x, y, z1)) for x, y in inner]
    for i in range(segs):
        k = (i + 1) % segs
        bm.faces.new((ob[i], ob[k], ot[k], ot[i]))
        bm.faces.new((ib[k], ib[i], it[i], it[k]))
        bm.faces.new((ot[i], ot[k], it[k], it[i]))
        bm.faces.new((ob[k], ob[i], ib[i], ib[k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return mesh_from_bm(name, bm, mat, smooth=False)


def poly_curve(name, pts, bevel, mat, res=4):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    cu.bevel_resolution = res
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, c in zip(sp.points, pts):
        p.co = (c[0], c[1], c[2], 1.0)
    cu.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, cu), PEN)


def rounded_poly(pts, radius, steps=6):
    """折れ線の角を円弧で丸める（ワイヤーの曲げ）"""
    out = [Vector(pts[0])]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = Vector(pts[i - 1]), Vector(pts[i]), Vector(pts[i + 1])
        d0, d1 = (p0 - p1), (p2 - p1)
        r = min(radius, d0.length * 0.45, d1.length * 0.45)
        a = p1 + d0.normalized() * r
        b = p1 + d1.normalized() * r
        for s in range(steps + 1):  # 二次ベジェで近似
            t = s / steps
            out.append(a * (1 - t) ** 2 + p1 * 2 * t * (1 - t) + b * t * t)
    out.append(Vector(pts[-1]))
    return out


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
def principled(name, color, metal=0.0, rough=0.3, transmission=0.0, ior=1.45):
    m, nt, out = new_material(name)
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = color
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    set_input(b, ["IOR"], ior)
    set_input(b, ["Transmission Weight", "Transmission"], transmission)
    nt.links.new(b.outputs[0], out.inputs["Surface"])
    return m


def emission(name, color, strength):
    m, nt, out = new_material(name)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def floor_material():
    """暗い床にうっすら光るグリッド線"""
    m, nt, out = new_material("Floor")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = FLOOR_COLOR
    b.inputs["Roughness"].default_value = 0.42
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])

    def line(axis_out):
        # |fract(v / size) - 0.5| が 0.5 に近い所（線の上）を1にする
        d = nt.nodes.new("ShaderNodeMath"); d.operation = "DIVIDE"
        nt.links.new(axis_out, d.inputs[0]); d.inputs[1].default_value = GRID_SIZE
        f = nt.nodes.new("ShaderNodeMath"); f.operation = "FRACT"
        nt.links.new(d.outputs[0], f.inputs[0])
        s = nt.nodes.new("ShaderNodeMath"); s.operation = "SUBTRACT"
        nt.links.new(f.outputs[0], s.inputs[0]); s.inputs[1].default_value = 0.5
        a = nt.nodes.new("ShaderNodeMath"); a.operation = "ABSOLUTE"
        nt.links.new(s.outputs[0], a.inputs[0])
        g = nt.nodes.new("ShaderNodeMath"); g.operation = "GREATER_THAN"
        nt.links.new(a.outputs[0], g.inputs[0]); g.inputs[1].default_value = 0.493
        return g.outputs[0]

    mx = nt.nodes.new("ShaderNodeMath"); mx.operation = "MAXIMUM"
    nt.links.new(line(sep.outputs["X"]), mx.inputs[0])
    nt.links.new(line(sep.outputs["Y"]), mx.inputs[1])
    # ペンから離れるほどフェードさせる
    ln = nt.nodes.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], ln.inputs[0])
    fade = nt.nodes.new("ShaderNodeMapRange")
    nt.links.new(ln.outputs["Value"], fade.inputs["Value"])
    fade.inputs["From Min"].default_value = GRID_FADE[0]
    fade.inputs["From Max"].default_value = GRID_FADE[1]
    fade.inputs["To Min"].default_value = 1.0
    fade.inputs["To Max"].default_value = 0.0
    mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
    nt.links.new(mx.outputs[0], mul.inputs[0])
    nt.links.new(fade.outputs["Result"], mul.inputs[1])
    mul2 = nt.nodes.new("ShaderNodeMath"); mul2.operation = "MULTIPLY"
    nt.links.new(mul.outputs[0], mul2.inputs[0]); mul2.inputs[1].default_value = GRID_STRENGTH
    set_input(b, ["Emission Color", "Emission"], CYAN)
    nt.links.new(mul2.outputs[0], b.inputs["Emission Strength"])
    nt.links.new(b.outputs[0], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------
# ペン本体（ローカル Z が軸、+X がクリップ側）
# ---------------------------------------------------------------
def build_pen(mats):
    metal, clip_m, glass, smoke = mats["metal"], mats["clip"], mats["glass"], mats["smoke"]
    cyan, magenta, ink, silver = mats["cyan"], mats["magenta"], mats["ink"], mats["silver"]

    # 口金（ペン先）とボール
    lathe("Tip", [(0, 0.035), (0.05, 0.05), (0.07, 0.16), (0.31, 1.12),
                  (0.36, 1.18), (0.36, TIP_TOP), (0, TIP_TOP)], metal)
    lathe("Ball", [(0, -0.005)] + [(0.04 * math.sin(a), 0.035 - 0.04 * math.cos(a))
                                   for a in [math.pi * i / 10 for i in range(1, 10)]]
          + [(0, 0.075)], silver, segs=32)
    # 口金の発光リング（溝に埋め込む）
    lathe("TipGlow", tube_prof(0.352, 0.30, 1.21, 1.25), cyan)

    # スモークのグリップ：外側に溝、内側は空洞
    outer = [(0.38, TIP_TOP + 0.01), (0.5, 2.1)]
    z = 2.2
    while z < GRIP_TOP - 0.15:
        outer += [(0.5, z), (0.47, z + 0.03), (0.47, z + 0.09), (0.5, z + 0.12)]
        z += 0.2
    outer += [(0.5, GRIP_TOP)]
    inner = [(0.44, GRIP_TOP), (0.44, 2.1), (0.32, TIP_TOP + 0.01)]
    lathe("Grip", outer + inner, smoke, segs=128)

    # グリップと軸のつなぎリング（中央の溝に発光バンド）
    jz0, jz1 = GRIP_TOP + 0.005, JOINT_TOP
    lathe("Joint", [(0.36, jz0), (0.58, jz0), (0.58, 3.54), (0.55, 3.54), (0.55, 3.66),
                    (0.58, 3.66), (0.58, jz1), (0.36, jz1)], metal)
    lathe("JointGlow", tube_prof(0.568, 0.54, 3.545, 3.655), cyan)

    # 透明な軸
    b0, b1 = JOINT_TOP + 0.01, BARREL_TOP
    lathe("Barrel", [(BARREL_R - WALL, b0), (BARREL_R, b0), (BARREL_R, b1),
                     (BARREL_R - WALL, b1)], glass, segs=128)

    # 天冠（クリップの付け根）とノックボタン
    c0 = BARREL_TOP + 0.02
    lathe("Cap", [(0, c0), (0.6, c0), (0.6, 12.2), (0.57, 12.2), (0.57, 12.3),
                  (0.6, 12.3), (0.6, CAP_TOP - 0.04), (0.56, CAP_TOP), (0, CAP_TOP)], metal)
    lathe("CapGlow", tube_prof(0.588, 0.56, 12.205, 12.295), cyan)
    prof = [(0, CAP_TOP + 0.005), (0.4, CAP_TOP + 0.005)]
    z = CAP_TOP + 0.08
    while z < BUTTON_TOP - 0.3:
        prof += [(0.4, z), (0.34, z + 0.02), (0.34, z + 0.08), (0.4, z + 0.1)]
        z += 0.14
    prof += [(0.4, BUTTON_TOP - 0.12), (0.34, BUTTON_TOP), (0.18, BUTTON_TOP),
             (0.18, BUTTON_TOP - 0.03), (0, BUTTON_TOP - 0.03)]
    lathe("Button", prof, metal)
    lathe("ButtonGlow", [(0, BUTTON_TOP - 0.035), (0.175, BUTTON_TOP - 0.035),
                         (0.175, BUTTON_TOP - 0.01), (0, BUTTON_TOP - 0.01)], cyan)

    # リフィル：金属の先端 + 透明な管 + 光るインク
    lathe("RefillTip", [(0, TIP_TOP + 0.02), (0.08, TIP_TOP + 0.02), (0.1, 2.5),
                        (0.15, 2.6), (0.15, 2.88), (0, 2.88)], silver)
    r0, r1 = 2.9, BARREL_TOP - 0.02
    lathe("RefillTube", [(0.12, r0), (0.15, r0), (0.15, r1), (0.12, r1)], glass, segs=48)
    ink_top = r0 + 0.05 + (r1 - r0 - 0.1) * INK_LEVEL
    lathe("Ink", [(0, r0 + 0.04), (0.112, r0 + 0.04), (0.112, ink_top), (0, ink_top)],
          ink, segs=48)

    # バネ（リフィルの先端に巻く）
    pts = []
    turns, zs, ze, rr = 9, 1.75, 3.3, 0.24
    n = turns * 24
    for i in range(n + 1):
        t = i / n
        a = t * turns * math.tau
        pts.append((rr * math.cos(a), rr * math.sin(a), zs + (ze - zs) * t))
    poly_curve("Spring", pts, 0.022, silver)

    # フレーム：棒と光るリング、棒の節
    rod_r = 0.36
    for k in range(FRAME_RODS):
        a = math.tau * k / FRAME_RODS + math.radians(60)
        x, y = rod_r * math.cos(a), rod_r * math.sin(a)
        rod = lathe(f"Rod{k}", [(0, JOINT_TOP + 0.02), (0.028, JOINT_TOP + 0.02),
                                (0.028, BARREL_TOP - 0.02), (0, BARREL_TOP - 0.02)],
                    metal, segs=16)
        rod.location = (x, y, 0)
        z = 5.0 + 0.4 * k
        while z < 10.3:
            nd = lathe(f"Node{k}_{z:.1f}", [(0, z - 0.06), (0.045, z - 0.05),
                                            (0.045, z + 0.05), (0, z + 0.06)],
                       magenta, segs=16)
            nd.location = (x, y, 0)
            z += 1.3
    for i, z in enumerate((4.3, 7.8)):
        lathe(f"FrameRing{i}", [(0.18, z - 0.07), (0.42, z - 0.07), (0.42, z - 0.025),
                                (0.4, z - 0.025), (0.4, z + 0.025), (0.42, z + 0.025),
                                (0.42, z + 0.07), (0.18, z + 0.07)], metal)
        lathe(f"FrameGlow{i}", tube_prof(0.41, 0.39, z - 0.022, z + 0.022), cyan)

    # ラチェット機構：歯車2枚と発光スペーサー
    toothed_ring("Gear0", 0.17, 0.27, 0.32, 14, 10.55, 10.75, metal)
    lathe("GearGlow", tube_prof(0.25, 0.17, 10.77, 10.85), cyan)
    toothed_ring("Gear1", 0.17, 0.24, 0.3, 11, 10.87, 11.05, metal)
    lathe("FrameRing2", tube_prof(0.42, 0.18, 11.4, 11.55), metal)

    # 角ばったワイヤークリップ（ヘアピン型）
    w, top = 0.17, 12.38
    half = [(0.48, w, top), (0.82, w, top), (0.84, w, 11.85), (0.72, w, 10.9),
            (0.72, w, 8.9), (0.7, w * 0.6, 8.35)]
    path = half + [(0.7, -w * 0.6, 8.35)] + [(x, -y, z) for x, y, z in reversed(half[:-1])]
    poly_curve("Clip", rounded_poly(path, 0.12), CLIP_WIRE, clip_m)
    # クリップの付け根のブロックと発光スリット
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * 0.16 + 0.66, v.co.y * 0.5, v.co.z * 0.34 + 12.42))
    mesh_from_bm("ClipBlock", bm, metal, smooth=False)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * 0.02 + 0.745, v.co.y * 0.32, v.co.z * 0.05 + 12.42))
    mesh_from_bm("ClipSlit", bm, cyan, smooth=False)


def place_pen():
    """ペンを床の上で斜めに倒して浮かせる（ローカルZ→床に平行、+X→上）"""
    th = math.radians(PEN_ANGLE)
    d = Vector((math.cos(th), math.sin(th), 0.0))
    up = Vector((0, 0, 1))
    yv = d.cross(up)
    rot = Matrix((up, yv, d)).transposed().to_4x4()   # 列が X, Y, Z
    roll = Matrix.Rotation(math.radians(PEN_ROLL), 4, "Z")
    center = d * (-PEN_LEN / 2)
    PEN.matrix_world = Matrix.Translation(center + Vector((0, 0, PEN_HEIGHT))) @ rot @ roll


# ---------------------------------------------------------------
# 舞台・ライト・カメラ
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -40 + t * 2 * 55, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 15 + math.sin(a) * 10, 10 - math.cos(a) * 10
        prof.append((y, z))
    prof.append((25, 40))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-50, 50)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    me = bpy.data.meshes.new("Backdrop")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(floor_material())
    link_obj(bpy.data.objects.new("Backdrop", me))


def build_lights_camera():
    target_loc = (0.0, 0.0, PEN_HEIGHT)

    def area(name, loc, energy, size, color, shape=None, size_y=None, aim=target_loc,
             long_axis=None):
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
        zl = (Vector(loc) - Vector(aim)).normalized()       # ライトは -Z 方向を照らす
        yl = Vector(long_axis) if long_axis else Vector((0, 0, 1))
        yl = (yl - zl * yl.dot(zl)).normalized()
        xl = yl.cross(zl)
        lo.rotation_euler = Matrix((xl, yl, zl)).transposed().to_euler()
        return lo

    th = math.radians(PEN_ANGLE)
    d = (math.cos(th), math.sin(th), 0.0)
    # ペンと平行な細長いソフトボックス：透明な軸に縦のハイライト
    for name, side, e in (("StripA", 1, 1600), ("StripB", -1, 900)):
        off = Vector((-math.sin(th), math.cos(th), 0)) * 7 * side
        area(name, (off.x, off.y, 12), e, 1.2, (1, 1, 1), "RECTANGLE", 18, long_axis=d)
    area("Key", (-6, -10, 16), 2600, 8, (1.0, 0.98, 0.96))
    area("RimCyan", (-14, 12, 6), 2400, 5, (0.2, 0.7, 1.0))
    area("RimMagenta", (14, 10, 5), 2000, 5, (1.0, 0.2, 0.85))

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = CAMERA_LENS
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = (0.0, -30.0, 30.0)
    tcn = cam.constraints.new("TRACK_TO")
    tcn.target = target
    tcn.track_axis = "TRACK_NEGATIVE_Z"
    tcn.up_axis = "UP_Y"
    bpy.context.scene.camera = cam

    if TURNTABLE:
        sc = bpy.context.scene
        sc.frame_start, sc.frame_end = 1, 120
        PEN.rotation_mode = "XYZ"
        base = PEN.matrix_world.copy()
        for f, ang in ((1, 0.0), (121, math.tau)):
            PEN.matrix_world = Matrix.Rotation(ang, 4, "Z") @ base
            PEN.keyframe_insert("location", frame=f)
            PEN.keyframe_insert("rotation_euler", frame=f)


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
        set_input(gl, ["Threshold"], 2.0)
        set_input(gl, ["Strength"], 0.6)
        set_input(gl, ["Size"], 0.4)
    else:
        kinds = [i.identifier for i in gl.bl_rna.properties["glare_type"].enum_items]
        gl.glare_type = "BLOOM" if "BLOOM" in kinds else "FOG_GLOW"
        gl.threshold = 2.0
        gl.size = 7
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs[0])


def setup_render(res, samples):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 24
    sc.cycles.transmission_bounces = 24
    sc.cycles.transparent_max_bounces = 24
    sc.cycles.glossy_bounces = 8
    sc.cycles.caustics_refractive = False
    sc.cycles.caustics_reflective = False
    sc.render.resolution_x, sc.render.resolution_y = res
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
    bg.inputs["Color"].default_value = (0.01, 0.012, 0.02, 1)
    bg.inputs["Strength"].default_value = 1.0
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    global PEN
    clear_scene()
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    res, samples = RESOLUTION, SAMPLES
    if "--res" in argv:
        i = argv.index("--res")
        res = (int(argv[i + 1]), int(argv[i + 2]))
    if "--samples" in argv:
        samples = int(argv[argv.index("--samples") + 1])

    PEN = link_obj(bpy.data.objects.new("Pen", None))
    mats = {
        "metal": principled("Gunmetal", METAL_COLOR, metal=1.0, rough=0.28),
        "silver": principled("Silver", (0.8, 0.8, 0.82, 1), metal=1.0, rough=0.15),
        "clip": principled("Clip", CLIP_COLOR, metal=1.0, rough=CLIP_ROUGH),
        "glass": principled("ClearBarrel", BARREL_TINT, rough=0.02, transmission=1.0, ior=1.49),
        "smoke": principled("SmokeGrip", GRIP_TINT, rough=0.12, transmission=1.0, ior=1.49),
        "cyan": emission("GlowCyan", CYAN, GLOW_STRENGTH),
        "magenta": emission("GlowMagenta", MAGENTA, GLOW_STRENGTH),
        "ink": emission("Ink", CYAN, INK_STRENGTH),
    }
    build_pen(mats)
    place_pen()
    build_stage()
    build_lights_camera()
    setup_render(res, samples)

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
