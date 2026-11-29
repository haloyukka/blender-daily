"""
Blender制作日記 2026-11-30 : サイバティックな猫耳ヘッドフォン (Cybertic Cat-Ear Headphones)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cyber_cat_ear_headphones.py -- --render out.png
  ヘッドフォンだけ（女の子なし）で出す場合:
    blender --background --python cyber_cat_ear_headphones.py -- --render out.png --no-girl

内容:
  - デフォルメした女の子のバストに装備させた、サイバティックな猫耳ヘッドフォン
  - ヘッドバンドは角丸の断面を楕円弧に沿って掃引。上面に発光ライン
  - 猫耳は角丸三角形を押し出したパールのフレーム＋ピンクに光る内側パネル
  - イヤーカップは断面を回転させた旋盤形状。外側に発光リングとハートのLED
  - カップの外側に音の波のホログラム
  - 女の子は球の頭＋ボブヘア＋大きな目＋ω口（猫っぽく）
  - 背景はナイトブルーのホリゾントとネオングリッド
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import random
import sys
from mathutils import Vector

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
BODY_COLOR = (0.95, 0.93, 1.0, 1.0)     # ヘッドフォン本体（パールホワイト）
CORE_COLOR = (0.15, 0.85, 1.0, 1.0)     # 発光ライン・カップのリング（シアン）
ACCENT_COLOR = (1.0, 0.18, 0.62, 1.0)   # 猫耳の内側パネル・ハートLED（ピンク）
HOLO_COLOR = (0.75, 0.55, 1.0, 1.0)     # 音の波のホログラム（ラベンダー）
TRIM_COLOR = (1.0, 0.80, 0.45, 1.0)     # スライダーの金具（シャンパンゴールド）
CUSHION_COLOR = (0.06, 0.06, 0.09, 1.0) # イヤーパッド
HAIR_COLOR = (0.30, 0.20, 0.66, 1.0)    # 髪（ライラック）
HAIR_STRANDS = 18                       # 髪の毛束の溝の数
EYE_COLOR = (0.10, 0.75, 0.95, 1.0)     # 瞳
SKIN_COLOR = (1.0, 0.86, 0.80, 1.0)     # 肌
CLOTH_COLOR = (0.05, 0.06, 0.12, 1.0)   # 服（ネイビー）
SPARKLE_COLOR = (0.85, 0.95, 1.0, 1.0)  # キラキラの発光
GRID_COLOR = (0.35, 0.55, 1.0, 1.0)     # 床グリッドの発光
GLOW = 1.0                              # 発光の強さ（全体倍率）
IRIDESCENCE = 300.0                     # パールの薄膜干渉の膜厚(nm)。0で虹色なし
EAR_HEIGHT = 0.58                       # 猫耳の高さ
EAR_WIDTH = 0.50                        # 猫耳の付け根の幅
EAR_ANGLE = 36.0                        # 猫耳を付ける位置（頭頂からの角度）
EAR_TILT = 0.10                         # 猫耳の先を外へ傾ける量
CUP_RADIUS = 0.37                       # イヤーカップの半径
BAND_WIDTH = 0.17                       # ヘッドバンドの幅
SOUND_WAVES = 3                         # 音の波の本数（0で非表示）
GIRL = True                             # 女の子を表示（--no-girl でヘッドフォンだけ）
SPARKLE_COUNT = 7                       # キラキラの数
SEED = 30                               # キラキラ配置の乱数シード
BLOOM = True                            # コンポジットでブルームをかける
RESOLUTION = (1080, 1350)               # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                       # True で120フレームの回転アニメ

HEAD_Z = 2.6             # 頭の中心の高さ
HEAD_R = 1.0             # 頭の半径
BAND_A = 1.27            # ヘッドバンドの楕円（横）
BAND_B = 1.21            # ヘッドバンドの楕円（縦）
BAND_END = 79.0          # ヘッドバンドの端の角度
CUP_X = 1.27             # イヤーカップの中心（横）
CUP_Z = -0.14            # イヤーカップの中心（頭の中心からの高さ）
PIPE_R = 0.008           # 発光ラインの太さ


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


def mesh_from_bm(name, bm, mat, parent=None, smooth=True, cap_flat=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            # 端の大きな面（フタ）はフラットのまま
            p.use_smooth = (len(p.vertices) <= 4) or not cap_flat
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


def poly_pipe(name, pts, mat, parent=None, bevel=PIPE_R, closed=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = bevel
    cu.bevel_resolution = 3
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, q in zip(sp.points, pts):
        p.co = (q[0], q[1], q[2], 1.0)
    sp.use_cyclic_u = closed
    cu.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, cu), parent)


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


def skin_material():
    m = principled("Skin", SKIN_COLOR, 0.55)
    b = m.node_tree.nodes["Principled BSDF"]
    set_input(b, ["Subsurface Weight", "Subsurface"], 0.25)
    set_input(b, ["Subsurface Radius"], (1.0, 0.45, 0.3))
    set_input(b, ["Subsurface Scale"], 0.05)
    return m


def iris_material():
    """瞳：上が濃く下が明るいグラデーション（オブジェクト座標のZ）"""
    m = principled("Iris", EYE_COLOR, 0.15, coat=1.0)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    t = math_node(nt, "MULTIPLY", math_node(nt, "ADD", sep.outputs["Z"], 1.0), 0.5)  # 0..1（下→上）
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(t, mix.inputs["Factor"])
    mix.inputs["A"].default_value = tuple(min(1.0, c * 1.3 + 0.15) for c in EYE_COLOR[:3]) + (1.0,)
    mix.inputs["B"].default_value = tuple(c * 0.12 for c in EYE_COLOR[:3]) + (1.0,)
    nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
    # 下側だけほんのり光らせる
    set_input(b, ["Emission Color", "Emission"], EYE_COLOR)
    nt.links.new(math_node(nt, "MULTIPLY", math_node(nt, "SUBTRACT", 1.0, t), 0.6 * GLOW),
                 get_input(b, ["Emission Strength"]))
    return m


def hair_material():
    """髪：頭頂から放射状の毛束の溝をバンプで入れる"""
    m = principled("Hair", HAIR_COLOR, 0.32, coat=0.4)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    ang = math_node(nt, "ARCTAN2", sep.outputs["Y"], sep.outputs["X"])
    wave = math_node(nt, "SINE", math_node(nt, "MULTIPLY", ang, float(HAIR_STRANDS)))
    stripe = math_node(nt, "POWER", math_node(nt, "ABSOLUTE", wave), 0.5)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(stripe, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def holo_material():
    """音の波：内側が透明で中心だけ光る"""
    m = bpy.data.materials.new("Holo")
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        nt.nodes.remove(nd)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeAddShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = HOLO_COLOR
    em.inputs["Strength"].default_value = 5.0 * GLOW
    nt.links.new(tr.outputs[0], mix.inputs[0])
    nt.links.new(em.outputs[0], mix.inputs[1])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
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
        "core": emissive("Core", CORE_COLOR, 8.0),
        "ring": emissive("Ring", CORE_COLOR, 14.0),
        "accent": emissive("Accent", ACCENT_COLOR, 3.0),
        "heart": emissive("Heart", ACCENT_COLOR, 10.0),
        "cushion": principled("Cushion", CUSHION_COLOR, 0.75),
        "glass": principled("DarkGlass", (0.01, 0.01, 0.02, 1.0), 0.05, coat=1.0),
        "trim": principled("Trim", TRIM_COLOR, 0.25, metallic=1.0),
        "holo": holo_material(),
        "sparkle": emissive("Sparkle", SPARKLE_COLOR, 12.0),
        "skin": skin_material(),
        "hair": hair_material(),
        "eye_dark": principled("EyeDark", (0.02, 0.015, 0.05, 1.0), 0.2, coat=1.0),
        "iris": iris_material(),
        "highlight": emissive("EyeHighlight", (1, 1, 1, 1), 3.0),
        "blush": principled("Blush", (1.0, 0.45, 0.55, 1.0), 0.6),
        "mouth": principled("Mouth", (0.45, 0.08, 0.12, 1.0), 0.5),
        "cloth": principled("Cloth", CLOTH_COLOR, 0.6),
    }


# ---------------------------------------------------------------
# 形状ヘルパー
# ---------------------------------------------------------------
def rounded_rect(w, h, r, seg=5):
    """(u, v) の角丸長方形。反時計回り"""
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def rounded_polygon(corners, r, seg=8):
    """多角形の角を半径 r で丸めた輪郭（2D, 反時計回り）"""
    out = []
    n = len(corners)
    for i in range(n):
        p0, p1, p2 = Vector(corners[i - 1]), Vector(corners[i]), Vector(corners[(i + 1) % n])
        d1 = (p0 - p1).normalized()
        d2 = (p2 - p1).normalized()
        ang = d1.angle(d2)
        dist = r / math.tan(ang / 2)
        bis = (d1 + d2).normalized()
        c = p1 + bis * (r / math.sin(ang / 2))
        a = p1 + d1 * dist
        b = p1 + d2 * dist
        a0 = math.atan2(a.y - c.y, a.x - c.x)
        a1 = math.atan2(b.y - c.y, b.x - c.x)
        da = (a1 - a0 + math.pi) % math.tau - math.pi
        for k in range(seg + 1):
            t = a0 + da * k / seg
            out.append((c.x + r * math.cos(t), c.y + r * math.sin(t)))
    return out


def lathe_x(name, profile, side, mat, parent=None, n=96):
    """(半径, x) の断面を X 軸のまわりに回転。side で左右を反転"""
    bm = bmesh.new()
    rows = []
    for i in range(n):
        a = math.tau * i / n
        c, s = math.cos(a), math.sin(a)
        row = []
        for r, x in profile:
            row.append(bm.verts.new((side * x, r * c, HEAD_Z + CUP_Z + r * s)))
        rows.append(row)
    m = len(profile)
    for i in range(n):
        j = (i + 1) % n
        for k in range(m - 1):
            bm.faces.new((rows[i][k], rows[j][k], rows[j][k + 1], rows[i][k + 1]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return mesh_from_bm(name, bm, mat, parent, cap_flat=False)


def extrude_world(bm, outline, to_world, depth):
    """2D 輪郭 (u, v) を w 方向に押し出す。to_world(u, v, w) -> Vector"""
    front = [bm.verts.new(to_world(u, v, -depth / 2)) for u, v in outline]
    back = [bm.verts.new(to_world(u, v, depth / 2)) for u, v in outline]
    bm.faces.new(front)
    bm.faces.new(list(reversed(back)))
    for i in range(len(outline)):
        j = (i + 1) % len(outline)
        bm.faces.new((front[i], front[j], back[j], back[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def heart_pts(scale, seg=48):
    pts = []
    for i in range(seg):
        t = math.tau * i / seg
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((x * scale, y * scale + 0.1 * scale))
    return pts


# ---------------------------------------------------------------
# ヘッドフォン
# ---------------------------------------------------------------
def band_point(phi, extra=0.0):
    """ヘッドバンドの楕円上の点（phi=0 が頭頂、+ が右）と外向き法線"""
    p = Vector((BAND_A * math.sin(phi), 0.0, BAND_B * math.cos(phi)))
    nrm = Vector((math.sin(phi) / BAND_A, 0.0, math.cos(phi) / BAND_B)).normalized()
    tan = Vector((BAND_A * math.cos(phi), 0.0, -BAND_B * math.sin(phi))).normalized()
    p += nrm * extra
    p.z += HEAD_Z
    return p, nrm, tan


def build_headband(mats, parent):
    prof = rounded_rect(0.085, BAND_WIDTH, 0.03)   # (法線方向, y)
    a_end = math.radians(BAND_END)
    n = 120
    bm = bmesh.new()
    rows = []
    for i in range(n + 1):
        phi = -a_end + 2 * a_end * i / n
        p, nrm, _ = band_point(phi)
        rows.append([bm.verts.new(p + nrm * dn + Vector((0, dy, 0))) for dn, dy in prof])
    m = len(prof)
    for i in range(n):
        for k in range(m):
            bm.faces.new((rows[i][k], rows[i][(k + 1) % m],
                          rows[i + 1][(k + 1) % m], rows[i + 1][k]))
    bm.faces.new(list(reversed(rows[0])))
    bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    mesh_from_bm("Headband", bm, mats["pearl"], parent)

    # 上面の発光ライン（2本）と内側のクッション
    for dy in (-0.035, 0.035):
        pts = []
        for i in range(81):
            phi = -a_end * 0.82 + 2 * a_end * 0.82 * i / 80
            p, nrm, _ = band_point(phi, 0.045)
            pts.append(p + Vector((0, dy, 0)))
        poly_pipe("BandLine", pts, mats["core"], parent, bevel=0.007)
    pts = [band_point(-a_end * 0.6 + 1.2 * a_end * i / 60, -0.055)[0] for i in range(61)]
    poly_pipe("BandPad", pts, mats["cushion"], parent, bevel=0.035)


def build_cat_ear(side, mats, parent):
    """角丸三角形のフレーム + 光る内側パネル + ふちのライン"""
    phi = math.radians(EAR_ANGLE) * side
    base, nrm, tan = band_point(phi, 0.02)
    U = tan * side      # 頭頂から離れる向き（左右対称）
    N = nrm
    Y = Vector((0, 1, 0))

    def to_world(u, v, w):
        return base + U * u + N * v + Y * w

    w2 = EAR_WIDTH / 2
    tip = (EAR_TILT, EAR_HEIGHT)
    outer = rounded_polygon([(-w2, -0.06), (w2, -0.06), tip], 0.06)
    bm = bmesh.new()
    extrude_world(bm, outer, to_world, 0.11)
    ob = mesh_from_bm(f"CatEar{'R' if side > 0 else 'L'}", bm, mats["pearl"], parent)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.025
    bev.segments = 4
    bev.limit_method = "ANGLE"

    # 内側パネル（前面に少し浮かせる）
    inset = [(-w2 * 0.58, 0.07), (w2 * 0.58, 0.07),
             (EAR_TILT * 0.8, EAR_HEIGHT * 0.78)]
    inner = rounded_polygon(inset, 0.035)
    bm = bmesh.new()
    extrude_world(bm, inner, lambda u, v, w: to_world(u, v, w - 0.06), 0.02)
    mesh_from_bm("EarPanel", bm, mats["accent"], parent, smooth=False)
    # パネルのまわりのシアンのライン
    pts = [to_world(u, v, -0.072) for u, v in rounded_polygon(
        [(-w2 * 0.74, 0.03), (w2 * 0.74, 0.03), (EAR_TILT * 0.86, EAR_HEIGHT * 0.88)], 0.045)]
    poly_pipe("EarLine", pts, mats["core"], parent, bevel=0.007, closed=True)
    # 先端の小さなLED
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=8, radius=0.022)
    led = mesh_from_bm("EarTipLED", bm, mats["ring"], parent)
    led.location = to_world(EAR_TILT * 0.9, EAR_HEIGHT * 0.93 - 0.02, -0.05)


def build_cup(side, mats, parent):
    R = CUP_RADIUS
    x0 = CUP_X - 0.10      # 頭側
    # シェル（断面：頭側のふち → 外周 → 外側の面）
    shell = [(R * 0.80, x0), (R * 0.97, x0 + 0.01), (R, x0 + 0.05), (R, x0 + 0.13),
             (R * 0.95, x0 + 0.19), (R * 0.82, x0 + 0.215), (R * 0.70, x0 + 0.22)]
    lathe_x("CupShell", shell, side, mats["pearl"], parent)
    # 外側の黒いガラス面（少しドーム）
    glass = [(R * 0.70, x0 + 0.215)] + [(R * 0.70 * (1 - t), x0 + 0.215 + 0.035 * math.sin(t * math.pi / 2))
                                        for t in (0.25, 0.5, 0.75, 1.0)]
    lathe_x("CupGlass", glass, side, mats["glass"], parent)
    # 内側のふち（頭側を閉じる）
    lathe_x("CupInner", [(R * 0.80, x0), (0.0, x0 + 0.02)], side, mats["cushion"], parent)
    # イヤーパッド（トーラス）
    pts = []
    for i in range(96):
        a = math.tau * i / 96
        pts.append((side * (x0 - 0.04), R * 0.78 * math.cos(a), HEAD_Z + CUP_Z + R * 0.78 * math.sin(a)))
    poly_pipe("EarPad", pts, mats["cushion"], parent, bevel=0.075, closed=True)
    # 発光リング（外周の溝 + ガラスのふち）
    for rr, xx, bv, mat in ((R * 1.005, x0 + 0.09, 0.012, "ring"),
                            (R * 0.73, x0 + 0.218, 0.010, "core")):
        pts = [(side * xx, rr * math.cos(math.tau * i / 96),
                HEAD_Z + CUP_Z + rr * math.sin(math.tau * i / 96)) for i in range(96)]
        poly_pipe("CupRing", pts, mats[mat], parent, bevel=bv, closed=True)
    # ガラスの中のハートLED（外向き）
    hx = side * (x0 + 0.245)
    bm = bmesh.new()
    extrude_world(bm, heart_pts(0.0068),
                  lambda u, v, w: Vector((hx + side * w, -u * side, HEAD_Z + CUP_Z + v)), 0.02)
    mesh_from_bm("HeartLED", bm, mats["heart"], parent, smooth=False)
    # ガラスの中の目盛り（イコライザ風の小さなバー）
    for k in range(-3, 4):
        if k == 0:
            continue
        h = 0.03 + 0.05 * abs(math.sin(k * 1.7))
        yy = 0.042 * k + (0.02 if k > 0 else -0.02)
        pts = [(hx, -yy * side, HEAD_Z + CUP_Z - h), (hx, -yy * side, HEAD_Z + CUP_Z + h)]
        poly_pipe("EqBar", pts, mats["core"], parent, bevel=0.006)

    # ヘッドバンドとカップをつなぐ金具（ヨーク）
    p_end, _, _ = band_point(math.radians(BAND_END) * side)
    top = Vector((side * (x0 + 0.11), 0, HEAD_Z + CUP_Z + R * 0.92))
    poly_pipe("Slider", [p_end, (p_end + top) / 2, top], mats["trim"], parent, bevel=0.03)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=0.055)
    j = mesh_from_bm("Joint", bm, mats["trim"], parent)
    j.location = top


def build_sound_waves(side, mats, parent):
    for k in range(SOUND_WAVES):
        r = 0.48 + 0.16 * k
        xx = side * (CUP_X + 0.28 + 0.12 * k)
        span = math.radians(48 - 6 * k)
        # 外側にふくらんだ弧（上下方向に伸びる）
        pts = []
        for i in range(33):
            a = -span + 2 * span * i / 32
            pts.append((xx + side * r * (math.cos(a) - 1) * 0.5, 0.0, HEAD_Z + CUP_Z + r * math.sin(a)))
        ob = poly_pipe("SoundWave", pts, mats["holo"], parent, bevel=0.009 - 0.002 * k)
        ob.visible_shadow = False


def build_headphones(mats):
    root = link_obj(bpy.data.objects.new("CatEarHeadphones", None))
    build_headband(mats, root)
    for side in (-1, 1):
        build_cat_ear(side, mats, root)
        build_cup(side, mats, root)
        if SOUND_WAVES:
            build_sound_waves(side, mats, root)
    return root


# ---------------------------------------------------------------
# 女の子（デフォルメのバスト）
# ---------------------------------------------------------------
def face_point(az, el, du=0.0, dv=0.0, lift=0.0):
    """顔の球面上の点。az: 左右(rad, +が右), el: 上下(rad)。du, dv は接平面のずれ"""
    d = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
    tu = Vector((math.cos(az), math.sin(az), 0.0))
    tv = d.cross(tu).normalized() * -1
    if tv.z < 0:
        tv = -tv
    q = (d + tu * du + tv * dv).normalized()
    return Vector((0, 0, HEAD_Z)) + q * (HEAD_R + lift), q


def ellipsoid(name, center_dir, radii, sink, mat, parent):
    """球面に半分埋めた楕円体（顔のパーツ用）。radii = (横, 奥行き, 縦)"""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * radii[0], v.co.y * radii[1], v.co.z * radii[2]))
    ob = mesh_from_bm(name, bm, mat, parent)
    ob.location = Vector((0, 0, HEAD_Z)) + center_dir * (HEAD_R - sink)
    ob.rotation_euler = center_dir.to_track_quat("-Y", "Z").to_euler()
    return ob


def build_eye(side, mats, parent):
    az, el = math.radians(20) * side, math.radians(-8)
    _, d = face_point(az, el)
    ellipsoid("EyeDark", d, (0.165, 0.05, 0.205), 0.036, mats["eye_dark"], parent)
    _, d2 = face_point(az, el, 0.0, -0.018)
    ellipsoid("Iris", d2, (0.125, 0.05, 0.165), 0.031, mats["iris"], parent)
    # ハイライト（大・小）
    for du, dv, r in ((-0.045 * side, 0.06, 0.042), (0.04 * side, -0.07, 0.022)):
        _, dh = face_point(az, el, du, dv)
        ellipsoid("Highlight", dh, (r, 0.03, r * 1.1), 0.026, mats["highlight"], parent)
    # 上まつげ（目尻を少し跳ね上げる）
    pts = []
    for i in range(25):
        t = -1.0 + 2.0 * i / 24
        a = t * math.radians(80)
        du = 0.175 * math.sin(a) * side
        dv = 0.205 * math.cos(a) * 0.95 + 0.012
        p, _ = face_point(az, el, du, dv, 0.012)
        pts.append(p)
    p_out, _ = face_point(az, el, 0.215 * side, 0.12, 0.012)
    if side > 0:
        pts.append(p_out)
    else:
        pts.insert(0, p_out)
    poly_pipe("Lash", pts, mats["eye_dark"], parent, bevel=0.016)
    # 眉（前髪の下にちょっと見える）
    pts = [face_point(az, el, (-0.10 + 0.20 * i / 10) * side,
                      0.34 + 0.02 * math.sin(math.pi * i / 10), 0.008)[0] for i in range(11)]
    poly_pipe("Brow", pts, mats["mouth"], parent, bevel=0.007)
    # ほっぺ
    _, db = face_point(math.radians(33) * side, math.radians(-27))
    ellipsoid("Blush", db, (0.12, 0.03, 0.06), 0.027, mats["blush"], parent)


def build_mouth(mats, parent):
    """ω の口（猫っぽく）"""
    pts = []
    for i in range(41):
        t = -1.0 + 2.0 * i / 40
        du = 0.09 * t
        dv = -0.03 * abs(math.sin(t * math.pi))
        p, _ = face_point(0.0, math.radians(-36), du, dv, 0.006)
        pts.append(p)
    poly_pipe("Mouth", pts, mats["mouth"], parent, bevel=0.011)


def build_hair(mats, parent):
    """球の殻から顔の窓を抜いたボブヘア。前髪のすそはギザギザ"""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=256, v_segments=96, radius=HEAD_R * 1.055)
    side_x = 0.64      # 顔の窓の横幅（サイドの髪の内側）
    bottom_z = -0.80   # すその高さ

    def zcut_bangs(x):
        # 前髪のすそ：毛束の先がとがるジグザグ。外側ほど少し長い
        f = abs((x * 6.5) % 1.0 - 0.5) * 2.0
        return 0.12 + 0.10 * (1 - f) - 0.06 * abs(x)

    def in_window(c):
        return c.y < -0.2 and abs(c.x) < side_x and c.z < zcut_bangs(c.x)

    kill = [f for f in bm.faces
            if f.calc_center_median().z < bottom_z or in_window(f.calc_center_median())]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    # 面単位で抜いた切り口はガタガタなので、ふちの頂点を切り口の線に吸着させる
    for v in bm.verts:
        if not any(e.is_boundary for e in v.link_edges):
            continue
        c = v.co
        if c.z < bottom_z + 0.1:
            c.z = bottom_z
        elif c.y < -0.1:
            if abs(c.x) < side_x - 0.04:
                c.z = zcut_bangs(c.x)
            else:
                c.x = math.copysign(side_x, c.x)
    # 吸着で重なった頂点をまとめる（潰れた面が残ると Solidify でトゲが出る）
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.006)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=0.002)
    # 下に向かってふくらむボブ
    for v in bm.verts:
        z = v.co.z
        if z < 0.2:
            s = 1.0 + 0.16 * min(1.0, (0.2 - z) / 0.9) ** 1.5
            v.co.x *= s
            v.co.y = v.co.y * s if v.co.y > -0.3 else v.co.y * (1 + (s - 1) * 0.4)
        # すそを内側に巻く
        if z < -0.6:
            t = (-0.6 - z) / 0.2
            v.co.x *= 1 - 0.05 * t
            v.co.y *= 1 - 0.05 * t
    for v in bm.verts:
        v.co.z += HEAD_Z
    ob = mesh_from_bm("Hair", bm, mats["hair"], parent, cap_flat=False)
    so = ob.modifiers.new("Solidify", "SOLIDIFY")
    so.thickness = 0.06
    so.offset = 1.0
    so.use_even_offset = False
    return ob


def build_girl(mats):
    root = link_obj(bpy.data.objects.new("Girl", None))
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=HEAD_R)
    # あごを少しだけ細く
    for v in bm.verts:
        if v.co.z < 0:
            t = -v.co.z
            v.co.x *= 1 - 0.06 * t * t
            v.co.y = v.co.y * (1 - 0.03 * t * t)
        v.co.z += HEAD_Z
    mesh_from_bm("Head", bm, mats["skin"], root)
    build_hair(mats, root)
    for side in (-1, 1):
        build_eye(side, mats, root)
    build_mouth(mats, root)
    # 首と肩
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=0.22, radius2=0.20, depth=0.7)
    neck = mesh_from_bm("Neck", bm, mats["skin"], root)
    neck.location = (0, 0.05, HEAD_Z - 1.05)
    # 肩：なで肩の楕円体。下は画面の外へ
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0)
    for v in bm.verts:
        x, y, z = v.co
        sl = 1.0 - 0.45 * max(0.0, z) ** 3       # 上をすぼめてなで肩に
        v.co = Vector((x * 1.5 * sl, y * 0.7 * sl, z * (0.95 if z > 0 else 1.8)))
    body = mesh_from_bm("Body", bm, mats["cloth"], root)
    body.location = (0, 0.15, HEAD_Z - 2.2)
    # 襟（ハイネック）とネオンライン
    pts = [(0.25 * math.cos(math.tau * i / 64), 0.05 + 0.25 * math.sin(math.tau * i / 64),
            HEAD_Z - 1.27) for i in range(64)]
    poly_pipe("Collar", pts, mats["cloth"], root, bevel=0.06, closed=True)
    pts = [(0.31 * math.cos(math.tau * i / 64), 0.05 + 0.31 * math.sin(math.tau * i / 64),
            HEAD_Z - 1.27) for i in range(64)]
    poly_pipe("CollarLine", pts, mats["core"], root, bevel=0.008, closed=True)
    return root


def build_sparkles(mats, rng):
    """4方向に光るキラキラ（カメラ向き）"""
    spots = [(-1.9, 1.3), (1.95, 1.0), (-1.75, -0.45), (2.2, -0.6), (-1.6, 2.0), (1.5, 2.1), (2.0, 0.3)]
    for i in range(min(SPARKLE_COUNT, len(spots))):
        bm = bmesh.new()
        size = rng.uniform(0.05, 0.11)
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
        sx, sz = spots[i]
        ob.location = (sx + rng.uniform(-0.15, 0.15), rng.uniform(-0.3, 0.6), HEAD_Z + sz)
        ob.rotation_euler = (0, rng.uniform(-0.3, 0.3), math.radians(-12))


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


CAM_LOC = (-4.6, -9.0, HEAD_Z + 1.5)
TARGET_LOC = (0.0, 0.0, HEAD_Z - 0.15)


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

    area("Key", (-3.0, -5.5, HEAD_Z + 3.0), 380, 4.0, (1.0, 0.96, 0.98))
    area("RimMagenta", (-3.2, 3.0, HEAD_Z + 1.5), 600, 1.8, (1.0, 0.3, 0.75))
    area("RimCyan", (3.4, 2.8, HEAD_Z + 1.2), 650, 1.8, (0.25, 0.8, 1.0))
    area("Fill", (3.5, -4.5, HEAD_Z - 0.5), 120, 4.0, (0.8, 0.75, 1.0))

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = TARGET_LOC
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 78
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
        set_input(gl, ["Strength"], 0.5)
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


def setup_render():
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
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    global SAMPLES, RESOLUTION, GIRL
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--no-girl" in argv:
        GIRL = False
    if "--preview" in argv:   # 試しレンダリング用
        SAMPLES, RESOLUTION = 24, (540, 675)

    clear_scene()
    mats = make_materials()
    build_headphones(mats)
    if GIRL:
        build_girl(mats)
    build_sparkles(mats, random.Random(SEED))
    build_stage()
    build_lights_camera()
    setup_render()

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
