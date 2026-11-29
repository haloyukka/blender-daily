"""
Blender制作日記 2026-11-29 : サイバティックな天使のリング (Cybertic Angel Halo)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cyber_angel_halo.py -- --render out.png
  背景を透過したイラスト素材用の PNG を出す場合:
    blender --background --python cyber_angel_halo.py -- --render halo_alpha.png --alpha

内容:
  - かわいい女の子のイラストに重ねて使える、サイバティックな天使の輪
  - 本体は角の丸い帯の断面を円周に掃引した「パネル」を並べたリング。すき間から発光コアがのぞく
  - パネルの上面に発光バー、内周に光のライン、外周にピンクのアクセントライン
  - 外側に少し傾いたホログラムのリング（点線の目盛り）と、ハートのノード
  - 両脇に小さなメカの羽（3枚の羽根、ふちが発光）
  - 背景はナイトブルーのホリゾントとネオングリッド。--alpha で背景透過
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
BODY_COLOR = (0.95, 0.93, 1.0, 1.0)     # リング本体（パールホワイト）
CORE_COLOR = (0.15, 0.85, 1.0, 1.0)     # すき間からのぞく発光コア・上面バー（シアン）
ACCENT_COLOR = (1.0, 0.18, 0.62, 1.0)   # 外周ライン・ハートノード（ピンク）
HOLO_COLOR = (0.75, 0.55, 1.0, 1.0)     # ホログラムリングの目盛り（ラベンダー）
TRIM_COLOR = (1.0, 0.80, 0.45, 1.0)     # 羽の付け根の金具（シャンパンゴールド）
SPARKLE_COLOR = (0.85, 0.95, 1.0, 1.0)  # キラキラの発光
GRID_COLOR = (0.35, 0.55, 1.0, 1.0)     # 床グリッドの発光
GLOW = 1.0                              # 発光の強さ（全体倍率）
IRIDESCENCE = 300.0                     # パールの薄膜干渉の膜厚(nm)。0で虹色なし
HALO_RADIUS = 1.0                       # リングの半径（帯の中心）
BAND_WIDTH = 0.19                       # 帯の幅（半径方向）
BAND_HEIGHT = 0.09                      # 帯の厚み（上下方向）
PANELS = 10                             # パネルの枚数
GAP_DEG = 6.0                           # パネルのすき間（度）
HALO_TILT = 8.0                         # リングの左右の傾き（度）
HOLO_RADIUS = 1.32                      # ホログラムリングの半径
HEART_NODES = 3                         # ホログラムリング上のハートの数
WINGS = True                            # 両脇のメカの羽を付ける
WING_SCALE = 0.8                        # 羽の大きさ
SPARKLE_COUNT = 7                       # キラキラの数
SEED = 29                               # キラキラ配置の乱数シード
BLOOM = True                            # コンポジットでブルームをかける
TRANSPARENT = False                     # True で背景透過（コマンドラインの --alpha でも可）
ALPHA_GLOW = 0.3                        # 透過時の発光の倍率（下げると色が白く飛ばない）
RESOLUTION = (1080, 1350)               # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                       # True で120フレームの回転アニメ

HALO_Z = 1.95            # リング中心の高さ
PIPE_R = 0.008           # 発光バーの太さ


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


def get_input(node, names):
    for n in names:
        if n in node.inputs:
            return node.inputs[n]
    return None


def link_obj(ob, parent=None):
    bpy.context.collection.objects.link(ob)
    if parent:
        ob.parent = parent
    return ob


def mesh_from_bm(name, bm, mat, parent=None, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            # 端の大きな面（フタ）はフラットのまま
            p.use_smooth = len(p.vertices) <= 4
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me), parent)


def math_node(nt, op, a, b=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    if isinstance(a, (int, float)):
        n.inputs[0].default_value = a
    else:
        nt.links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, (int, float)):
            n.inputs[1].default_value = b
        else:
            nt.links.new(b, n.inputs[1])
    return n.outputs[0]


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, metallic=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    set_input(b, ["Coat Weight", "Clearcoat"], coat)
    set_input(b, ["Coat Roughness", "Clearcoat Roughness"], 0.05)
    return m


def emissive(name, color, strength):
    m = principled(name, (0.0, 0.0, 0.0, 1.0), 0.4)
    b = m.node_tree.nodes["Principled BSDF"]
    set_input(b, ["Emission Color", "Emission"], color)
    set_input(b, ["Emission Strength"], strength * GLOW)
    return m


def pearl_material():
    m = principled("Pearl", BODY_COLOR, 0.2, metallic=0.1, coat=1.0)
    b = m.node_tree.nodes["Principled BSDF"]
    set_input(b, ["Thin Film Thickness"], IRIDESCENCE)
    set_input(b, ["Thin Film IOR"], 1.45)
    set_input(b, ["Sheen Weight", "Sheen"], 0.2)
    set_input(b, ["Sheen Tint"], (0.8, 0.85, 1.0, 1.0))
    return m


def holo_material():
    """ホログラムの目盛り：角度で点線を作り、それ以外は透明"""
    m = bpy.data.materials.new("Holo")
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        nt.nodes.remove(nd)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = HOLO_COLOR
    em.inputs["Strength"].default_value = 6.0 * GLOW
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    ang = math_node(nt, "ARCTAN2", sep.outputs["Y"], sep.outputs["X"])
    a01 = math_node(nt, "DIVIDE", math_node(nt, "ADD", ang, math.pi), math.tau)  # 0..1
    rad = math_node(nt, "SQRT",
                    math_node(nt, "ADD",
                              math_node(nt, "MULTIPLY", sep.outputs["X"], sep.outputs["X"]),
                              math_node(nt, "MULTIPLY", sep.outputs["Y"], sep.outputs["Y"])))
    # 細かい目盛り（外側半分だけ）
    tick = math_node(nt, "LESS_THAN", math_node(nt, "FRACT", math_node(nt, "MULTIPLY", a01, 120.0)), 0.35)
    outer = math_node(nt, "GREATER_THAN", rad, HOLO_RADIUS)
    ticks = math_node(nt, "MULTIPLY", tick, outer)
    # 内側の細い連続ライン
    inner = math_node(nt, "LESS_THAN", rad, HOLO_RADIUS - 0.03)
    # ところどころ途切れさせる（HUDっぽさ）
    seg = math_node(nt, "FRACT", math_node(nt, "MULTIPLY", a01, 6.0))
    gap = math_node(nt, "LESS_THAN", seg, 0.86)
    mask = math_node(nt, "MULTIPLY", math_node(nt, "MAXIMUM", ticks, inner), gap)
    nt.links.new(mask, mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(m, "blend_method"):
        m.blend_method = "BLEND"
    return m


def backdrop_material():
    """ナイトブルーのホリゾント + 細いネオングリッド"""
    m = principled("Backdrop", (0.03, 0.035, 0.08, 1), 0.3)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    set_input(b, ["Emission Color", "Emission"], GRID_COLOR)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])

    def line(sock, density, width):
        fr = math_node(nt, "FRACT", math_node(nt, "MULTIPLY", sock, density))
        ab = math_node(nt, "ABSOLUTE", math_node(nt, "SUBTRACT", fr, 0.5))
        return math_node(nt, "GREATER_THAN", ab, 0.5 - width)

    yz = math_node(nt, "ADD", sep.outputs["Y"], sep.outputs["Z"])
    g = math_node(nt, "MAXIMUM", line(sep.outputs["X"], 1.0, 0.006),
                  line(yz, 1.0, 0.006))
    fade = math_node(nt, "MULTIPLY",
                     math_node(nt, "SUBTRACT", 1.0,
                               math_node(nt, "MINIMUM",
                                         math_node(nt, "DIVIDE",
                                                   math_node(nt, "ABSOLUTE", sep.outputs["X"]), 6.0), 1.0)),
                     0.35 * GLOW)
    nt.links.new(math_node(nt, "MULTIPLY", g, fade), get_input(b, ["Emission Strength"]))
    return m


def make_materials():
    return {
        "pearl": pearl_material(),
        "core": emissive("Core", CORE_COLOR, 18.0),
        "bar": emissive("Bar", CORE_COLOR, 7.0),
        "inner": emissive("InnerGlow", CORE_COLOR, 5.0),
        "accent": emissive("Accent", ACCENT_COLOR, 6.0),
        "heart": emissive("Heart", ACCENT_COLOR, 8.0),
        "holo": holo_material(),
        "trim": principled("Trim", TRIM_COLOR, 0.25, metallic=1.0),
        "sparkle": emissive("Sparkle", SPARKLE_COLOR, 12.0),
    }


# ---------------------------------------------------------------
# パーツ
# ---------------------------------------------------------------
def rounded_rect(w, h, r, seg=5):
    """(半径方向, 上下) の角丸長方形。反時計回り"""
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def ring_point(radius, ang, z=0.0):
    return Vector((radius * math.cos(ang), radius * math.sin(ang), z))


def arc_pipe(name, radius, a0, a1, z, mat, parent, bevel=PIPE_R, n=48, closed=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    cu.bevel_resolution = 3
    sp = cu.splines.new("POLY")
    sp.points.add(n)
    for i, p in enumerate(sp.points):
        q = ring_point(radius, a0 + (a1 - a0) * i / n, z)
        p.co = (q.x, q.y, q.z, 1.0)
    sp.use_cyclic_u = closed
    cu.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, cu), parent)


def poly_pipe(name, pts, mat, parent, bevel=PIPE_R, closed=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    cu.bevel_resolution = 3
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, q in zip(sp.points, pts):
        p.co = (q.x, q.y, q.z, 1.0)
    sp.use_cyclic_u = closed
    cu.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, cu), parent)


def build_panel(idx, a0, a1, mats, parent):
    """角丸の帯の断面を円弧に沿って掃引したパネル1枚（両端はフタ）"""
    prof = rounded_rect(BAND_WIDTH, BAND_HEIGHT, 0.03)
    n = max(8, int(math.degrees(a1 - a0) / 1.5))
    bm = bmesh.new()
    rows = []
    for i in range(n + 1):
        a = a0 + (a1 - a0) * i / n
        c, s = math.cos(a), math.sin(a)
        rows.append([bm.verts.new(((HALO_RADIUS + dr) * c, (HALO_RADIUS + dr) * s, dz))
                     for dr, dz in prof])
    m = len(prof)
    for i in range(n):
        for k in range(m):
            bm.faces.new((rows[i][k], rows[i][(k + 1) % m],
                          rows[i + 1][(k + 1) % m], rows[i + 1][k]))
    bm.faces.new(list(reversed(rows[0])))
    bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    mesh_from_bm(f"Panel{idx:02d}", bm, mats["pearl"], parent)

    # 上面の発光バー（両端を少し短く）
    pad = math.radians(2.0)
    arc_pipe(f"Bar{idx:02d}", HALO_RADIUS, a0 + pad, a1 - pad,
             BAND_HEIGHT / 2 + 0.002, mats["bar"], parent)
    # 外周のピンクのアクセント（1枚おき）
    if idx % 2 == 0:
        arc_pipe(f"Accent{idx:02d}", HALO_RADIUS + BAND_WIDTH / 2 + 0.002,
                 a0 + pad * 2, a1 - pad * 2, 0.0, mats["accent"], parent, bevel=0.006)


def build_halo(mats, parent):
    halo = link_obj(bpy.data.objects.new("Halo", None), parent)
    step = math.tau / PANELS
    gap = math.radians(GAP_DEG)
    # パネルのすき間がちょうど正面に来ないよう半分ずらす
    off = -math.pi / 2 + step / 2
    for i in range(PANELS):
        a0 = off + i * step + gap / 2
        build_panel(i, a0, a0 + step - gap, mats, halo)
    # 発光コア（パネルの中に通る芯。すき間からだけ見える）
    arc_pipe("Core", HALO_RADIUS, 0, math.tau, 0.0, mats["core"], halo,
             bevel=BAND_HEIGHT * 0.36, n=180, closed=True)
    # 内周の光のライン
    arc_pipe("InnerGlow", HALO_RADIUS - BAND_WIDTH / 2 - 0.018, 0, math.tau, 0.0,
             mats["inner"], halo, bevel=0.006, n=180, closed=True)
    return halo


def heart_pts(scale, seg=64):
    pts = []
    for i in range(seg):
        t = math.tau * i / seg
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((x * scale, y * scale + 0.1 * scale))
    return pts


def extrude_outline(bm, pts2d, depth):
    """xz 平面の輪郭を y 方向に押し出す"""
    bot = [bm.verts.new((x, depth / 2, z)) for x, z in pts2d]
    top = [bm.verts.new((x, -depth / 2, z)) for x, z in pts2d]
    bm.faces.new(bot)
    bm.faces.new(list(reversed(top)))
    for i in range(len(pts2d)):
        j = (i + 1) % len(pts2d)
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def build_holo_ring(mats, parent, cam_loc):
    holo = link_obj(bpy.data.objects.new("HoloRing", None), parent)
    holo.rotation_euler = (math.radians(5), math.radians(-6), 0)
    # 平たい輪（ドーナツ板）
    bm = bmesh.new()
    n = 240
    r_in, r_out = HOLO_RADIUS - 0.05, HOLO_RADIUS + 0.06
    inner = [bm.verts.new(ring_point(r_in, math.tau * i / n)) for i in range(n)]
    outer = [bm.verts.new(ring_point(r_out, math.tau * i / n)) for i in range(n)]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((inner[i], inner[j], outer[j], outer[i]))
    ob = mesh_from_bm("HoloDisc", bm, mats["holo"], holo, smooth=False)
    ob.visible_shadow = False

    # ハートのノード（カメラのほうを向ける）
    for k in range(HEART_NODES):
        ang = math.radians(-60 + 360 * k / HEART_NODES + 25)
        bm = bmesh.new()
        extrude_outline(bm, heart_pts(0.0062), 0.022)
        hob = mesh_from_bm(f"HeartNode{k}", bm, mats["heart"], holo, smooth=False)
        hob.location = ring_point(HOLO_RADIUS, ang, 0.0)
        world = holo.matrix_world @ hob.location
        d = (Vector(cam_loc) - world).normalized()
        hob.rotation_euler = d.to_track_quat("-Y", "Z").to_euler()
        hob.rotation_mode = "XYZ"
    return holo


def feather_outline(length, width, seg=24):
    """羽根1枚の輪郭（付け根が細く、先が丸い木の葉形）。+x 方向に伸びる"""
    upper, lower = [], []
    for i in range(seg + 1):
        t = i / seg
        x = length * t
        # 先寄りが太い木の葉形
        w = width * (math.sin(math.pi * t ** 0.75) ** 0.8) * (0.35 + 0.65 * t ** 0.4)
        upper.append((x, w * 0.65))
        lower.append((x, -w * 0.35))
    return upper + list(reversed(lower[1:-1]))


def build_wing(side, mats, parent):
    wing = link_obj(bpy.data.objects.new(f"Wing{'R' if side > 0 else 'L'}", None), parent)
    wing.location = (side * (HALO_RADIUS + BAND_WIDTH / 2 + 0.02), 0, 0.0)
    wing.scale = (WING_SCALE,) * 3
    # 付け根の金具
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.055)
    for v in bm.verts:
        v.co.y *= 0.7
    mesh_from_bm("WingJoint", bm, mats["trim"], wing)
    for i, (ang, ln, wd) in enumerate(((28, 0.80, 0.18), (52, 0.66, 0.16), (76, 0.50, 0.14))):
        outline = feather_outline(ln, wd)
        bm = bmesh.new()
        extrude_outline(bm, outline, 0.018)
        f = mesh_from_bm(f"Feather{i}", bm, mats["pearl"], wing)
        bev = f.modifiers.new("Bevel", "BEVEL")
        bev.width = 0.006
        bev.segments = 2
        # xz 平面で上へ振る（左は x を反転）
        f.rotation_euler = (0, math.radians(-ang * side), 0)
        if side < 0:
            f.scale = (-1, 1, 1)
        f.location = (side * 0.02, 0.01 * i, 0.0)
        # ふちの発光ライン
        pts = [Vector((x, -0.012, z)) for x, z in outline]
        pp = poly_pipe(f"FeatherEdge{i}", pts, mats["bar"], wing, bevel=0.0045, closed=True)
        pp.rotation_euler = f.rotation_euler
        pp.scale = f.scale
        pp.location = f.location
    return wing


def build_sparkles(mats, rng):
    """4方向に光るキラキラ（カメラ向き）"""
    for i in range(SPARKLE_COUNT):
        bm = bmesh.new()
        size = rng.uniform(0.05, 0.12)
        pts = []
        for k in range(16):
            a = math.tau * k / 16
            rr = size if k % 4 == 0 else (size * 0.22 if k % 2 == 0 else size * 0.12)
            pts.append((rr * math.cos(a), rr * math.sin(a)))
        c = bm.verts.new((0, 0, 0))
        vs = [bm.verts.new((x, 0, z)) for x, z in pts]
        for k in range(16):
            bm.faces.new((c, vs[(k + 1) % 16], vs[k]))
        ob = mesh_from_bm(f"Sparkle{i}", bm, mats["sparkle"], smooth=False)
        ang = rng.uniform(0, math.tau)
        rad = rng.uniform(1.25, 1.65)
        ob.location = (rad * math.cos(ang) * 1.1, rng.uniform(-0.6, 0.4),
                       HALO_Z + 0.1 + rad * math.sin(ang) * 0.75)
        ob.rotation_euler = (math.radians(-20), rng.uniform(-0.3, 0.3), 0)


def build_model(mats, cam_loc):
    root = link_obj(bpy.data.objects.new("AngelHalo", None))
    root.location = (0, 0, HALO_Z)
    root.rotation_euler = (0, math.radians(HALO_TILT), 0)
    build_halo(mats, root)
    if WINGS:
        for side in (-1, 1):
            build_wing(side, mats, root)
    bpy.context.view_layer.update()
    build_holo_ring(mats, root, cam_loc)
    return root


# ---------------------------------------------------------------
# 床・ライト・カメラ
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -8 + t * 2 * 11, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 3 + math.sin(a) * 3, 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((6, 10))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-10, 10)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    return mesh_from_bm("Backdrop", bm, backdrop_material())


CAM_LOC = (0.6, -8.8, 4.6)
TARGET_LOC = (0.0, 0.0, HALO_Z - 0.05)


def build_lights_camera():
    def area(name, loc, energy, size, color, aim=TARGET_LOC):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = link_obj(bpy.data.objects.new(name, ld))
        lo.location = loc
        lo.visible_camera = False  # ライト自体は写さない
        d = Vector(aim) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-2.0, -5.5, 5.5), 220, 4.0, (1.0, 0.96, 0.98))
    area("RimMagenta", (-3.0, 2.5, 3.8), 450, 1.5, (1.0, 0.3, 0.75))
    area("RimCyan", (3.2, 2.5, 3.5), 500, 1.5, (0.25, 0.8, 1.0))
    area("Fill", (3.5, -4.0, 1.5), 80, 4.0, (0.8, 0.75, 1.0))
    # リングの光が床に落ちる感じ
    pd = bpy.data.lights.new("HaloGlow", "POINT")
    pd.energy = 60
    pd.color = CORE_COLOR[:3]
    pd.shadow_soft_size = 0.8
    pl = link_obj(bpy.data.objects.new("HaloGlow", pd))
    pl.location = (0, 0, HALO_Z)
    pl.visible_camera = False

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = TARGET_LOC
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 74
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 5.6
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = CAM_LOC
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
        set_input(gl, ["Strength"], 0.55)
        set_input(gl, ["Size"], 0.6)
    else:
        gl.glare_type = "BLOOM" if "BLOOM" in [i.identifier for i in
                                               gl.bl_rna.properties["glare_type"].enum_items] else "FOG_GLOW"
        gl.threshold = 1.2
        gl.size = 8
        try:
            gl.mix = -0.4
        except AttributeError:
            pass
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs[0])


def setup_render(transparent):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 8
    sc.cycles.transparent_max_bounces = 16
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
    bg.inputs["Color"].default_value = (0.03, 0.035, 0.08, 1)
    bg.inputs["Strength"].default_value = 0.5
    sc.render.film_transparent = transparent
    if transparent:
        sc.render.image_settings.color_mode = "RGBA"
    if BLOOM and not transparent:
        # 透過時はブルームのにじみがアルファで消えるのでかけない
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    transparent = TRANSPARENT or ("--alpha" in argv)
    if transparent:
        # ブルームがないぶん、発光を弱めて色を残す
        global GLOW
        GLOW *= ALPHA_GLOW

    clear_scene()
    mats = make_materials()
    build_model(mats, CAM_LOC)
    if not transparent:
        build_sparkles(mats, random.Random(SEED))
        build_stage()
    build_lights_camera()
    setup_render(transparent)

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
