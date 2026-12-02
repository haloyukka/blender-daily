"""
Blender制作日記 2026-12-02 : ネオンピンクの巨大ハンマー (Neon Pink Giant Hammer)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python neon_pink_giant_hammer.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 黒いボディ × ネオンピンクの、かわいい女の子が振り回す巨大ハンマー
  - ヘッドは面取りした直方体。前後の面にピンクの枠と光る十字のエンブレム、左右に鋼の打撃面
  - ヘッドの上に猫耳（内側がピンク）、柄にはピンクのリボンと、らせん状に巻いたグリップテープ
  - ヘッドの端のリングから、鎖・金の鈴・ネームタグが重力どおりに垂れ下がる
  - 柄の先（ボール状の石突き）を床につけて、ななめに立てかけたポーズ
  - 暗い鏡面のホリゾントに、ピンク／シアンのリムライトと背景の光だまり
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import sys
from mathutils import Vector, Quaternion, Matrix

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
PINK = (1.0, 0.02, 0.30, 1.0)            # ネオンピンク（塗装の色）
NEON_COLOR = (1.0, 0.01, 0.30, 1.0)      # 光る部分の発光色
NEON_STRENGTH = 1.6                      # エンブレムなどの発光の強さ
BODY_COLOR = (0.012, 0.010, 0.016, 1.0)  # ボディの黒（ほんのり紫）
STEEL_COLOR = (0.36, 0.38, 0.43, 1.0)    # 鋼の打撃面・金具
GOLD_COLOR = (1.0, 0.68, 0.22, 1.0)      # 鈴の金色
FLOOR_COLOR = (0.012, 0.008, 0.026, 1.0) # 床・背景（黒に近い紫）
RIM_LEFT = (0.25, 0.85, 1.0)             # 左リムライト（シアン）
RIM_RIGHT = (1.0, 0.2, 0.65)             # 右リムライト（ピンク）
HEAD_LEN = 1.56                          # ヘッド本体の長さ（打撃面の金具は別）
HEAD_H = 0.95                            # ヘッドの高さ（柄の方向）
HEAD_D = 0.85                            # ヘッドの厚み（前後）
HANDLE_LEN = 5.2                         # 柄の長さ（石突きからヘッドの中心まで）
HEAD_SCALE = 1.8                         # ヘッド全体（金具・耳・エンブレム込み）の倍率
TILT_DEG = 20.0                          # 立てかけの傾き（右にたおす角度）
YAW_DEG = -16.0                          # 向き（マイナスで正面が少し左を向く）
EAR_TILT_DEG = 12.0                      # 猫耳の開き
CHAIN_LINKS = 6                          # 鎖の輪の数
CHAIN_SWAY_DEG = 5.0                     # 鎖のゆれ（右へ流れる角度）
FSTOP = 5.0                              # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ

# 形の固定寸法
POMMEL_R = 0.14      # 石突き（ボール）の半径
CAP_LEN = 0.30       # 打撃面の金具の長さ
K = HEAD_SCALE
LINK_HL = 0.085 * K  # 鎖の輪：中心線の半長
LINK_HW = 0.055 * K  # 鎖の輪：中心線の半幅
LINK_R = 0.022 * K   # 鎖の針金の太さ（半径）
SCENE_S = HANDLE_LEN / 3.4  # 舞台・カメラ・ライトの倍率（柄の長さに合わせる）

ROOT = None          # ハンマー全体の親（main で作る）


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


def make_obj(name, bm, mat=None, smooth=True, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), wn=True):
    """bmesh からオブジェクトを作る。ウェイテッドノーマルで平らな面を平らに保つ"""
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    if smooth and wn:
        m = obj.modifiers.new("WN", "WEIGHTED_NORMAL")
        m.keep_sharp = True
        m.weight = 50
    if mat is not None:
        obj.data.materials.append(mat)
    obj.location = loc
    obj.rotation_euler = rot
    if parent is not None:
        obj.parent = parent
    return obj


def bevel_all(bm, offset, seg=3):
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=offset, offset_type="OFFSET",
                    segments=seg, profile=0.5, affect="EDGES")


def rbox(name, size, loc, bevel=0.03, mat=None, parent=None, rot=(0, 0, 0), seg=3):
    """角を丸めた直方体"""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    if bevel > 0:
        bevel_all(bm, min(bevel, min(size) * 0.45), seg)
    return make_obj(name, bm, mat, parent=parent, loc=loc, rot=rot)


def _cone_op(bm, r1, r2, depth, segs):
    try:
        return bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                                     radius1=r1, radius2=r2, depth=depth)
    except TypeError:  # 古い版は diameter
        return bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                                     diameter1=r1 * 2, diameter2=r2 * 2, depth=depth)


def cyl(name, r, depth, loc, axis="Z", mat=None, parent=None, segs=32, bevel=0.0, r2=None, rot_extra=(0, 0, 0)):
    """円柱／円錐台。axis は 'X' 'Y' 'Z'（円柱の向き）"""
    bm = bmesh.new()
    _cone_op(bm, r, r if r2 is None else r2, depth, segs)
    if bevel > 0:
        bevel_all(bm, min(bevel, r * 0.45, depth * 0.45), 2)
    rot = {"Z": (0, 0, 0), "X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0)}[axis]
    mrot = Matrix.Rotation(rot[2], 4, "Z") @ Matrix.Rotation(rot[1], 4, "Y") @ Matrix.Rotation(rot[0], 4, "X")
    bmesh.ops.transform(bm, matrix=mrot, verts=bm.verts)
    return make_obj(name, bm, mat, parent=parent, loc=loc, rot=rot_extra)


def sphere(name, r, loc, mat=None, parent=None, scale=(1, 1, 1), rot=(0, 0, 0), seg=32, rings=16):
    bm = bmesh.new()
    try:
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=r)
    except TypeError:
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, diameter=r * 2)
    for v in bm.verts:
        v.co.x *= scale[0]
        v.co.y *= scale[1]
        v.co.z *= scale[2]
    return make_obj(name, bm, mat, parent=parent, loc=loc, rot=rot)


def sweep(points, r, seg=10, closed=False, ref=None):
    """点列に沿って半径 r の円を押し出したチューブを返す（bmesh）。
    ref(i, P) で断面の基準方向を指定（既定は Y 軸）"""
    bm = bmesh.new()
    n = len(points)
    rings = []
    for i, P in enumerate(points):
        if closed:
            T = (points[(i + 1) % n] - points[(i - 1) % n]).normalized()
        else:
            T = (points[min(i + 1, n - 1)] - points[max(i - 1, 0)]).normalized()
        rv = ref(i, P) if ref else Vector((0, 1, 0))
        N = (rv - T * rv.dot(T)).normalized()
        B = T.cross(N)
        ring = []
        for k in range(seg):
            t = k * math.tau / seg
            ring.append(bm.verts.new(P + (N * math.cos(t) + B * math.sin(t)) * r))
        rings.append(ring)
    for i in range(n if closed else n - 1):
        a, b = rings[i], rings[(i + 1) % n]
        for k in range(seg):
            bm.faces.new((a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]))
    if not closed:
        bm.faces.new(rings[0])
        bm.faces.new(list(reversed(rings[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def torus(name, R, r, loc, rot=(0, 0, 0), mat=None, parent=None, seg=40, rseg=12):
    """リング（軸は Z）"""
    pts = [Vector((R * math.cos(t), R * math.sin(t), 0)) for t in (k * math.tau / seg for k in range(seg))]
    bm = sweep(pts, r, rseg, closed=True, ref=lambda i, P: Vector((0, 0, 1)))
    return make_obj(name, bm, mat, parent=parent, loc=loc, rot=rot)


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, metallic=0.0, coat=0.0, emit=None, emit_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], color)
    set_input(bsdf, ["Roughness"], rough)
    set_input(bsdf, ["Metallic"], metallic)
    if coat:
        set_input(bsdf, ["Coat Weight", "Clearcoat"], coat)
        set_input(bsdf, ["Coat Roughness", "Clearcoat Roughness"], 0.08)
    if emit is not None:
        set_input(bsdf, ["Emission Color", "Emission"], emit)
        set_input(bsdf, ["Emission Strength"], emit_strength)
    return mat


def make_materials():
    M = {}
    M["body"] = principled("BodyBlack", BODY_COLOR, 0.36, coat=0.45)
    M["pink"] = principled("PinkPaint", PINK, 0.32, coat=0.4)
    M["neon"] = principled("NeonPink", PINK, 0.3, emit=NEON_COLOR, emit_strength=NEON_STRENGTH)
    M["steel"] = principled("Steel", STEEL_COLOR, 0.40, metallic=1.0)
    M["dark_steel"] = principled("DarkSteel", (0.09, 0.09, 0.11, 1), 0.32, metallic=1.0)
    M["pink_dark"] = principled("PinkDark", (0.55, 0.0, 0.14, 1), 0.4)
    M["inset"] = principled("InsetPanel", (0.006, 0.005, 0.009, 1), 0.5)
    set_input(M["inset"].node_tree.nodes.get("Principled BSDF"), ["Specular IOR Level", "Specular"], 0.12)
    M["rubber"] = principled("Rubber", (0.015, 0.014, 0.02, 1), 0.55)
    M["gold"] = principled("Gold", GOLD_COLOR, 0.26, metallic=1.0)
    M["black"] = principled("Black", (0.005, 0.005, 0.007, 1), 0.4)
    M["tape"] = principled("GripTape", PINK, 0.5)
    return M


# ---------------------------------------------------------------
# ハンマー本体（ローカル座標：石突きが原点、柄が +Z、ヘッドの長手が X、正面が -Y）
# ---------------------------------------------------------------
def build_head(M, P):
    hz = HANDLE_LEN
    hx = HEAD_LEN / 2
    # 本体（黒）
    rbox("HeadBody", (HEAD_LEN, HEAD_D, HEAD_H), (0, 0, hz), 0.06, M["body"], P)
    # ピンクの帯（両端寄りにぐるっと一周）
    for s in (-1, 1):
        rbox(f"Band{s}", (0.11, HEAD_D + 0.05, HEAD_H + 0.05), (s * (hx - 0.12), 0, hz), 0.025, M["pink"], P)
    # 打撃面の金具（鋼）と、ピンクの当て板
    for s in (-1, 1):
        cx = s * (hx + CAP_LEN / 2 - 0.02)
        rbox(f"Cap{s}", (CAP_LEN, HEAD_D + 0.09, HEAD_H + 0.12), (cx, 0, hz), 0.05, M["steel"], P)
        cyl(f"Strike{s}", 0.27, 0.05, (s * (hx + CAP_LEN - 0.03), 0, hz), "X", M["pink"], P, bevel=0.012)
        cyl(f"StrikeIn{s}", 0.14, 0.03, (s * (hx + CAP_LEN - 0.005), 0, hz), "X", M["dark_steel"], P)
        # 打撃面のまわりのボルト
        for k in range(6):
            a = k * math.tau / 6 + math.pi / 6
            cyl(f"CapBolt{s}{k}", 0.028, 0.03, (s * (hx + CAP_LEN - 0.015), 0.37 * math.cos(a) * 0.95, hz + 0.37 * math.sin(a)),
                "X", M["dark_steel"], P, segs=12)
    # 前後の面：ピンクの枠 → 黒の面 → 光る十字
    for s, ysign in (("F", -1), ("B", 1)):
        yf = ysign * HEAD_D / 2
        rbox(f"Frame{s}", (1.12, 0.05, 0.74), (0, yf + ysign * 0.012, hz), 0.02, M["pink"], P)
        rbox(f"Inset{s}", (0.98, 0.04, 0.60), (0, yf + ysign * 0.03, hz), 0.015, M["inset"], P)
        yc = yf + ysign * 0.05
        rbox(f"CrossV{s}", (0.115, 0.03, 0.48), (0, yc, hz - 0.0), 0.012, M["neon"], P)
        rbox(f"CrossH{s}", (0.36, 0.03, 0.115), (0, yc, hz + 0.09), 0.012, M["neon"], P)
        # 十字の先端の小さなフレア
        for dx, dz in ((-0.18, 0.09), (0.18, 0.09), (0, 0.24), (0, -0.24)):
            sz = (0.04, 0.03, 0.15) if dx else (0.15, 0.03, 0.04)
            rbox(f"CrossTip{s}{dx}{dz}", sz, (dx, yc, hz + dz), 0.008, M["neon"], P)
        # 枠の角のボルト
        for dx in (-0.5, 0.5):
            for dz in (-0.3, 0.3):
                cyl(f"FrameBolt{s}{dx}{dz}", 0.032, 0.03, (dx, yf + ysign * 0.04, hz + dz), "Y", M["steel"], P, segs=14)
    # 上面と下面の細い光のライン
    for dy in (-0.2, 0.2):
        rbox(f"TopLine{dy}", (1.0, 0.025, 0.012), (0, dy, hz + HEAD_H / 2 + 0.004), 0.004, M["neon"], P, seg=2)
    # 猫耳（ピンクの外側・濃いピンクの内側）
    for s in (-1, 1):
        ex = s * 0.44
        ez = hz + HEAD_H / 2 - 0.03
        tilt = math.radians(EAR_TILT_DEG) * s
        bm = bmesh.new()
        _cone_op(bm, 0.31, 0.02, 0.50, 3)
        bmesh.ops.transform(bm, matrix=Matrix.Rotation(math.pi / 2, 4, "Z") @ Matrix.Translation((0, 0, 0.25)), verts=bm.verts)
        bevel_all(bm, 0.012, 2)
        make_obj(f"EarOut{s}", bm, M["pink"], parent=P, loc=(ex, 0.03, ez), rot=(0, tilt, 0))
        bm = bmesh.new()
        _cone_op(bm, 0.19, 0.01, 0.34, 3)
        bmesh.ops.transform(bm, matrix=Matrix.Rotation(math.pi / 2, 4, "Z") @ Matrix.Translation((0, 0, 0.17)), verts=bm.verts)
        make_obj(f"EarIn{s}", bm, M["pink_dark"], parent=P, loc=(ex, -0.075, ez + 0.02), rot=(0, tilt, 0))
    # 鎖をつなぐ金具（+X 側の打撃面の下）
    lug_x = hx + CAP_LEN / 2 - 0.02
    lug_z = hz - (HEAD_H + 0.12) / 2
    rbox("Lug", (0.12, 0.10, 0.10), (lug_x, 0, lug_z - 0.03), 0.02, M["steel"], P)
    ring_R = 0.085
    torus("LugRing", ring_R, LINK_R, (lug_x, 0, lug_z - 0.06 - ring_R + 0.02), rot=(math.pi / 2, 0, 0), mat=M["steel"], parent=P)
    return Vector((lug_x, 0, lug_z - 0.06 - 2 * ring_R + 0.02))  # リングの一番下（ローカル）


def build_handle(M, P):
    r = 0.09
    z0 = POMMEL_R * 1.6
    cyl("Shaft", r, HANDLE_LEN - z0 + 0.1, (0, 0, (z0 + HANDLE_LEN + 0.1) / 2), "Z", M["body"], P, segs=40)
    # 石突き（ピンクのボール）と首の金具
    sphere("Pommel", POMMEL_R, (0, 0, POMMEL_R), M["pink"], P, seg=40, rings=20)
    cyl("PommelNeck", 0.105, 0.07, (0, 0, POMMEL_R * 1.75), "Z", M["steel"], P, bevel=0.015)
    torus("PommelRing", 0.065, 0.016, (0.115, 0, POMMEL_R * 1.75), rot=(0, math.pi / 2, 0), mat=M["steel"], parent=P, seg=28, rseg=8)
    # グリップ：黒いゴムの太め＋ピンクのらせんテープ
    g0, g1 = 0.42, HANDLE_LEN * 0.46
    cyl("Grip", 0.092, g1 - g0, (0, 0, (g0 + g1) / 2), "Z", M["rubber"], P, segs=40, bevel=0.02)
    turns = 8.0
    n = 160
    pts = []
    for i in range(n + 1):
        t = i / n
        a = t * turns * math.tau
        pts.append(Vector((0.098 * math.cos(a), 0.098 * math.sin(a), g0 + 0.05 + t * (g1 - g0 - 0.1))))
    bm = sweep(pts, 0.014, 8, closed=False, ref=lambda i, Pt: Vector((Pt.x, Pt.y, 0)))
    make_obj("GripTape", bm, M["tape"], parent=P)
    # 金具のリング（柄の途中）
    for z, rr, h in ((g0 - 0.03, 0.105, 0.07), (g1 + 0.03, 0.105, 0.07), (HANDLE_LEN * 0.68, 0.098, 0.06), (HANDLE_LEN * 0.68 + 0.08, 0.098, 0.03)):
        cyl(f"Collar{z:.2f}", rr, h, (0, 0, z), "Z", M["steel"], P, bevel=0.012)
    cyl("PinkRing", 0.101, 0.05, (0, 0, HANDLE_LEN * 0.68 + 0.04), "Z", M["pink"], P, bevel=0.01)
    # ヘッド直下のスリーブ
    sl_top = HANDLE_LEN - HEAD_H * K / 2
    cyl("Sleeve", 0.115, 0.2, (0, 0, sl_top - 0.08), "Z", M["steel"], P, bevel=0.02)
    cyl("SleevePink", 0.12, 0.045, (0, 0, sl_top - 0.2), "Z", M["pink"], P, bevel=0.01)


def build_bow(M, P):
    """柄に結んだピンクのリボン（くさび形の羽2枚＋結び目＋たれ）"""
    z = HANDLE_LEN - HEAD_H * K / 2 - 1.0
    cy = -0.09
    bs = 1.0 + (K - 1.0) * 0.8                          # ヘッドに合わせて大きく
    G = bpy.data.objects.new("BowGroup", None)
    bpy.context.collection.objects.link(G)
    G.parent = P
    G.scale = (bs, bs, bs)
    G.location = (0, 0, z * (1 - bs))
    P = G
    for s in (-1, 1):
        # 羽：横長にひしゃげた球を、外側が少し上がるように傾ける
        sphere(f"BowWing{s}", 0.21, (s * 0.22, cy, z + 0.03), M["pink"], P, scale=(1.0, 0.26, 0.62),
               rot=(0, s * math.radians(-16), 0), seg=32, rings=16)
        sphere(f"BowWingIn{s}", 0.12, (s * 0.24, cy - 0.04, z + 0.035), M["pink_dark"], P, scale=(1.0, 0.12, 0.5),
               rot=(0, s * math.radians(-16), 0), seg=24, rings=12)
        rbox(f"BowTail{s}", (0.10, 0.018, 0.55), (s * 0.085, cy + 0.01, z - 0.34), 0.008, M["pink"], P,
             rot=(0, s * math.radians(12), 0), seg=2)
    sphere("BowKnot", 0.075, (0, cy - 0.005, z), M["pink"], P, scale=(1.0, 0.85, 1.0))


# ---------------------------------------------------------------
# 鎖・鈴・タグ（ワールド座標。垂れ下がる）
# ---------------------------------------------------------------
def link_mesh():
    pts = []
    sl = LINK_HL - LINK_HW   # 直線部の半長
    arc = 14
    for i in range(arc + 1):    # 上の半円
        t = math.pi * i / arc
        pts.append(Vector((LINK_HW * math.cos(t), 0, sl + LINK_HW * math.sin(t))))
    for i in range(arc + 1):    # 下の半円
        t = math.pi + math.pi * i / arc
        pts.append(Vector((LINK_HW * math.cos(t), 0, -sl + LINK_HW * math.sin(t))))
    bm = sweep(pts, LINK_R, 10, closed=True, ref=lambda i, P: Vector((0, 1, 0)))
    me = bpy.data.meshes.new("ChainLink")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def build_chain(M, anchor_world, yaw):
    sway = math.radians(CHAIN_SWAY_DEG)
    d = Vector((math.sin(sway), 0, -math.cos(sway)))      # 垂れる向き
    qa = Vector((0, 0, 1)).rotation_difference(d)          # 輪の +Z を d に合わせる
    me = link_mesh()
    pitch = 2 * LINK_HL - 2 * LINK_R
    s = LINK_HL - 2 * LINK_R                               # 最初の輪の中心（リングの針金から）
    for i in range(CHAIN_LINKS):
        roll = yaw + math.pi / 2 + i * math.pi / 2
        q = qa @ Quaternion((0, 0, 1), roll)
        o = bpy.data.objects.new(f"Link{i}", me)
        bpy.context.collection.objects.link(o)
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = q
        o.location = anchor_world + d * (s + i * pitch)
        o.data.materials.append(M["steel"]) if i == 0 else None
    end_s = s + (CHAIN_LINKS - 1) * pitch + LINK_HL      # 最後の輪の下端（中心線）
    # 鈴を下げる小さなリング → 金の鈴
    ring_s = end_s - LINK_R
    roll_end = yaw + math.pi / 2 + CHAIN_LINKS * math.pi / 2
    qr = qa @ Quaternion((0, 0, 1), roll_end)
    # リングは xz 平面（垂直）の輪：軸 y をロール後の向きに
    ring_obj = torus("BellRing", 0.05 * K, 0.015 * K, anchor_world + d * (ring_s + 0.045 * K), mat=M["steel"], seg=28, rseg=8)
    ring_obj.rotation_mode = "QUATERNION"
    ring_obj.rotation_quaternion = qr @ Quaternion((1, 0, 0), math.pi / 2)
    bell_c = anchor_world + d * (ring_s + (0.045 + 0.05 + 0.12) * K)
    bell = sphere("Bell", 0.13 * K, bell_c, M["gold"], seg=36, rings=18, scale=(1, 1, 0.95))
    slit = rbox("BellSlit", (0.2 * K, 0.014 * K, 0.014 * K), bell_c + Vector((0, 0, -0.055 * K)), 0.004, M["black"], seg=2)
    slit.rotation_euler = (0, 0, yaw)
    slit.location += Vector((0, 0, 0))
    # 鈴の下のリング → タグ
    ring2_c = bell_c + d * (0.18 * K)
    ring2 = torus("TagRing", 0.045 * K, 0.014 * K, ring2_c, mat=M["steel"], seg=28, rseg=8)
    ring2.rotation_mode = "QUATERNION"
    ring2.rotation_quaternion = qr @ Quaternion((1, 0, 0), math.pi / 2)
    tag_c = ring2_c + d * (0.30 * K)
    tq = qa @ Quaternion((0, 0, 1), yaw)
    tag = rbox("Tag", (0.18 * K, 0.014 * K, 0.56 * K), (0, 0, 0), 0.012, M["steel"])
    tag.rotation_mode = "QUATERNION"
    tag.rotation_quaternion = tq
    tag.location = tag_c
    for k, zz in enumerate((0.14, 0.05, -0.04, -0.13)):
        ln = rbox(f"TagLine{k}", (0.10 * K, 0.004 * K, 0.016 * K), (0, -0.008 * K, zz * K), 0.003, M["black"], seg=1)
        ln.parent = tag
    band = rbox("TagBand", (0.18 * K, 0.018 * K, 0.07 * K), (0, 0, 0.22 * K), 0.006, M["pink"], seg=2)
    band.parent = tag


# ---------------------------------------------------------------
# 舞台・ライト・カメラ
# ---------------------------------------------------------------
def build_stage(M):
    """床から奥へ立ち上がる、暗い鏡面のホリゾント"""
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -8 * SCENE_S + t * 2 * 11 * SCENE_S, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 3 * SCENE_S + math.sin(a) * 3.5 * SCENE_S, 3.5 * SCENE_S - math.cos(a) * 3.5 * SCENE_S
        prof.append((y, z))
    prof.append((6.5 * SCENE_S, 11 * SCENE_S))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-12 * SCENE_S, 12 * SCENE_S)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    floor = make_obj("Backdrop", bm, None, smooth=True, wn=False)
    if floor.data.polygons[0].normal.z < 0:
        floor.data.flip_normals()
    mat = principled("Backdrop", FLOOR_COLOR, 0.2)
    set_input(mat.node_tree.nodes.get("Principled BSDF"), ["Specular IOR Level", "Specular"], 0.2)
    floor.data.materials.append(mat)


def build_lights_camera(target_pt):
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
        loc = tuple(c * SCENE_S for c in loc)
        lo.location = loc
        ld.energy = energy * SCENE_S ** 2
        lo.visible_camera = False  # ライト自体は写さない
        lo.visible_diffuse = diffuse
        d = (aim or target_pt) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-3.6, -4.2, 5.0), 120, 2.2, (1.0, 0.95, 0.97), spread=60)
    area("Top", (0.8, 0.0, 6.0), 80, 2.5, (1, 1, 1), size_y=0.6, diffuse=False)
    area("Fill", (4.0, -5.0, 2.0), 90, 3.0, (0.85, 0.8, 1.0), diffuse=False)
    # 背面左右のストリップで、黒いヘッドの輪郭を出す
    area("RimL", (-2.8, 2.2, 3.0), 1400, 0.4, RIM_LEFT, size_y=4.5, spread=30, diffuse=False)
    area("RimR", (3.6, 2.0, 3.0), 1500, 0.4, RIM_RIGHT, size_y=4.5, spread=30, diffuse=False)
    # 背景の光だまり（ハンマーの後ろにピンク紫のグラデーション）
    sp = bpy.data.lights.new("BgGlow", "SPOT")
    sp.energy = 1800 * SCENE_S ** 2
    sp.spot_size = math.radians(50)
    sp.spot_blend = 1.0
    sp.color = (0.8, 0.25, 1.0)
    spo = bpy.data.objects.new("BgGlow", sp)
    bpy.context.collection.objects.link(spo)
    spo.location = Vector((0.5, -1.5, 5.5)) * SCENE_S
    d = Vector((0.9, 5.5, 2.6)) * SCENE_S - spo.location
    spo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    spo.visible_camera = False

    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    target.location = target_pt

    cd = bpy.data.cameras.new("Camera")
    cd.lens = 62
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = bpy.data.objects.new("Camera", cd)
    bpy.context.collection.objects.link(cam)
    CS = SCENE_S * 1.04   # カメラはやや近めに
    cam.location = (target_pt.x + 1.2 * CS, -9.4 * CS, target_pt.z + 0.6 * CS)
    tc = cam.constraints.new("TRACK_TO")
    tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"
    tc.up_axis = "UP_Y"
    bpy.context.scene.camera = cam

    if TURNTABLE:
        pivot = bpy.data.objects.new("Pivot", None)
        bpy.context.collection.objects.link(pivot)
        pivot.location = (target_pt.x, 0, 0)
        cam.parent = pivot
        cam.matrix_parent_inverse = pivot.matrix_world.inverted()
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
    sc.cycles.max_bounces = 10
    sc.cycles.transmission_bounces = 4
    sc.cycles.transparent_max_bounces = 4
    sc.cycles.volume_bounces = 0
    sc.cycles.caustics_refractive = False
    sc.cycles.caustics_reflective = False
    sc.cycles.sample_clamp_indirect = 10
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
    bg.inputs["Color"].default_value = (0.35, 0.25, 0.6, 1)
    bg.inputs["Strength"].default_value = 0.06


# ---------------------------------------------------------------
def main():
    global ROOT
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    res, samples = RESOLUTION, SAMPLES
    if "--res" in argv:
        i = argv.index("--res")
        res = (int(argv[i + 1]), int(argv[i + 2]))
    if "--samples" in argv:
        samples = int(argv[argv.index("--samples") + 1])

    clear_scene()
    M = make_materials()

    ROOT = bpy.data.objects.new("Hammer", None)
    bpy.context.collection.objects.link(ROOT)
    tilt = math.radians(TILT_DEG)
    yaw = math.radians(YAW_DEG)
    ROOT.rotation_euler = (0, tilt, yaw)
    ROOT.location = (0, 0, POMMEL_R * (1 - math.cos(tilt)))   # ボールの最下点が床に触れるように

    HG = bpy.data.objects.new("HeadGroup", None)       # ヘッド全体を中心まわりに拡大する親
    bpy.context.collection.objects.link(HG)
    HG.parent = ROOT
    HG.scale = (K, K, K)
    HG.location = (0, 0, HANDLE_LEN * (1 - K))
    anchor_local = build_head(M, HG)
    anchor_local = Vector((0, 0, HANDLE_LEN * (1 - K))) + anchor_local * K
    build_handle(M, ROOT)
    build_bow(M, ROOT)
    bpy.context.view_layer.update()

    anchor_world = ROOT.matrix_world @ anchor_local
    build_chain(M, anchor_world, yaw)
    build_stage(M)

    head_world = ROOT.matrix_world @ Vector((0, 0, HANDLE_LEN))
    target_pt = Vector((head_world.x * 0.5 + 0.3 * SCENE_S, 0, 1.8 * SCENE_S))
    build_lights_camera(target_pt)
    setup_render(res, samples)

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = os.path.abspath(out)
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
