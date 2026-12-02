"""
Blender制作日記 2026-12-02 : サイバネティックなキャットアイ・メガネ (Cybernetic Cat-Eye Glasses)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_cat_eye_glasses.py -- --render out.png
  試しレンダリング（540x675 / 24サンプル）:
    blender --background --python cybernetic_cat_eye_glasses.py -- --render out.png --preview
  pip の bpy でも動く:
    python cybernetic_cat_eye_glasses.py --render out.png --preview

内容:
  - かわいい女の子が掛ける想定の、キャットアイ型スマートグラスの製品ショット
  - フレーム：パールピンクの太めのリム＋黒い内リム＋下側だけ光るシアンのライン
  - 上に小さな猫耳（ふちはピンク、中はシアンに発光）。つるは2本とも少しトーイン
  - レンズ：薄いガラス（薄膜干渉）。奥に HUD（照準・ハート・イコライザ）を発光で配置
  - ブリッジ中央にカメラ／センサーのポッド、蝶番にビスとLED、つるの側面に流れるデータ光
  - 背景はラベンダーのホリゾント。台の上に浮かせ、まわりにきらめく粒を散らした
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
FRAME_COLOR = (0.92, 0.22, 0.48, 1.0)      # フレーム（パールピンク）
DARK_COLOR = (0.010, 0.010, 0.016, 1.0)    # 内リム・ポッドの黒
TIP_COLOR = (0.95, 0.72, 0.80, 1.0)        # つるの先（シリコン）
GLOW_COLOR = (0.0, 0.78, 1.0, 1.0)         # 発光（シアン）
ACCENT_COLOR = (1.0, 0.10, 0.42, 1.0)      # 発光（ピンク）アクセント
BACKDROP_COLOR = (0.78, 0.52, 0.92, 1.0)   # 背景のホリゾント（ラベンダー）
GLOW = 1.0                                 # 発光の強さ
HUD_GLOW = 6.0                             # レンズ奥のHUDの強さ
LENS_W = 0.80                              # レンズの半幅
LENS_H = 0.60                              # レンズの半高
LENS_CX = 1.02                             # レンズの中心（左右の x）
RIM = 0.12                                 # フレームの太さ
CAT_LIFT = 0.27                            # 外側の目じりを持ち上げる量（キャットアイ）
WRAP = 0.045                               # フレームの反り（左右が後ろへ回る量）
EAR_H = 0.50                               # 猫耳の高さ
EAR_W = 0.44                               # 猫耳の付け根の幅
EAR_TILT = 13.0                            # 猫耳を外へ倒す角度
TEMPLE_LEN = 3.3                           # つるの長さ
TOE_IN = 3.0                               # つるを内側へ向ける角度
PARTICLES = 16                             # まわりの粒の数
SEED = 7                                   # 粒の配置の乱数シード
VIEW_TRANSFORM = "AgX"                     # "Standard" は白飛びしやすい
EXPOSURE = 0.35                            # 露出補正
BLOOM = True                               # コンポジットでブルームをかける
RESOLUTION = (1080, 1350)                  # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                          # True で120フレームの回転アニメ

LENS_PLANE = 0.04      # HUDを置く奥行き（レンズ板の少し後ろ）
FLOOR_Z = -1.85        # 床の高さ
TARGET_LOC = (-0.35, 1.35, -0.25)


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
    if parent:
        ob.parent = parent
    return ob


def mesh_from_bm(name, bm, mat, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me))


def add_bevel(ob, width, segments=3, angle=35.0):
    """角を丸める。法線はハードにしてフラットな面をきれいに保つ"""
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = width
    bev.segments = segments
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(angle)
    bev.use_clamp_overlap = True
    try:
        bev.harden_normals = True
        if hasattr(ob.data, "use_auto_smooth"):   # 4.0 以前
            ob.data.use_auto_smooth = True
    except AttributeError:
        pass
    return bev


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, metallic=0.0, coat=0.0, coat_rough=0.1):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    set_input(b, ["Coat Weight", "Clearcoat"], coat)
    set_input(b, ["Coat Roughness", "Clearcoat Roughness"], coat_rough)
    return m


def glow_material(name, color, strength):
    """立体の発光パーツ。ベースは暗くして発光の色を濁らせない"""
    m = principled(name, (0.0, 0.03, 0.04, 1.0), 0.5)
    b = m.node_tree.nodes["Principled BSDF"]
    set_input(b, ["Specular IOR Level", "Specular"], 0.08)
    set_input(b, ["Emission Color", "Emission"], color)
    set_input(b, ["Emission Strength"], strength)
    return m


def emission_material(name, color, strength):
    """HUDの平らな板用。純粋な発光"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        nt.nodes.remove(nd)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return m


def lens_material():
    """薄いガラス。中心はほぼ透明、ふちにいくほどピンク寄りに。薄膜干渉でうっすら虹色"""
    m = principled("Lens", (1, 1, 1, 1), 0.02)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    set_input(b, ["Transmission Weight", "Transmission"], 1.0)
    set_input(b, ["IOR"], 1.45)
    set_input(b, ["Thin Film Thickness"], 380.0)
    set_input(b, ["Thin Film IOR"], 1.4)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.05
    ramp.color_ramp.elements[0].color = (0.45, 0.82, 1.0, 1)
    ramp.color_ramp.elements[1].position = 0.9
    ramp.color_ramp.elements[1].color = (1.0, 0.30, 0.72, 1)
    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m


def make_materials():
    pad = principled("Pad", (0.95, 0.80, 0.88, 1.0), 0.3)
    set_input(pad.node_tree.nodes["Principled BSDF"], ["Transmission Weight", "Transmission"], 0.7)
    mats = {
        "frame": principled("FramePink", FRAME_COLOR, 0.24, coat=1.0, coat_rough=0.04),
        "dark": principled("DarkGloss", DARK_COLOR, 0.2, coat=0.5, coat_rough=0.08),
        "tip": principled("Tip", TIP_COLOR, 0.55),
        "metal": principled("Metal", (0.85, 0.85, 0.9, 1.0), 0.22, metallic=1.0),
        "glow": glow_material("Glow", GLOW_COLOR, GLOW),
        "accent": glow_material("Accent", ACCENT_COLOR, GLOW),
        "hud": emission_material("HUD", GLOW_COLOR, HUD_GLOW),
        "hud_pink": emission_material("HUDPink", ACCENT_COLOR, HUD_GLOW),
        "lens": lens_material(),
        "pad": pad,
        "backdrop": principled("Backdrop", BACKDROP_COLOR, 0.65),
        "pedestal": principled("Pedestal", (0.93, 0.92, 0.96, 1.0), 0.3, coat=0.6, coat_rough=0.08),
    }
    return mats


# ---------------------------------------------------------------
# 形状ヘルパー
# ---------------------------------------------------------------
def rounded_rect(w, h, r, seg=6):
    """(a, b) の角丸長方形。反時計回り"""
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def inset_polygon(corners, d):
    """凸多角形（反時計回り）の各辺を内側に d ずらした角"""
    n = len(corners)
    lines = []
    for i in range(n):
        p, q = Vector(corners[i]), Vector(corners[(i + 1) % n])
        e = (q - p).normalized()
        nrm = Vector((-e.y, e.x))   # 左側＝内側
        lines.append((p + nrm * d, e))
    out = []
    for i in range(n):
        (p1, e1), (p2, e2) = lines[i - 1], lines[i]
        den = e1.x * e2.y - e1.y * e2.x
        t = ((p2.x - p1.x) * e2.y - (p2.y - p1.y) * e2.x) / den
        out.append(tuple(p1 + e1 * t))
    return out


def rounded_polygon(corners, r, seg=10):
    """多角形の角を半径 r で丸めた輪郭（2D, 反時計回り）"""
    out = []
    n = len(corners)
    for i in range(n):
        p0, p1, p2 = Vector(corners[i - 1]), Vector(corners[i]), Vector(corners[(i + 1) % n])
        d1 = (p0 - p1).normalized()
        d2 = (p2 - p1).normalized()
        ang = d1.angle(d2)
        c = p1 + (d1 + d2).normalized() * (r / math.sin(ang / 2))
        a = p1 + d1 * (r / math.tan(ang / 2))
        b = p1 + d2 * (r / math.tan(ang / 2))
        a0 = math.atan2(a.y - c.y, a.x - c.x)
        a1 = math.atan2(b.y - c.y, b.x - c.x)
        da = (a1 - a0 + math.pi) % math.tau - math.pi
        for k in range(seg + 1):
            t = a0 + da * k / seg
            out.append((c.x + r * math.cos(t), c.y + r * math.sin(t)))
    return out


def finish(bm):
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def cap_rings_uv(bm, loop, outline, w, to_world, rings):
    """輪郭の内側を (u, v) 空間で同心の輪＋中心の扇にしてから曲面に写す"""
    cu = sum(u for u, _ in outline) / len(outline)
    cv = sum(v for _, v in outline) / len(outline)
    prev = loop
    n = len(outline)
    for k in range(1, rings + 1):
        s = 1 - k / (rings + 1)
        cur = [bm.verts.new(to_world(cu + (u - cu) * s, cv + (v - cv) * s, w)) for u, v in outline]
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((prev[i], prev[j], cur[j], cur[i]))
        prev = cur
    c = bm.verts.new(to_world(cu, cv, w))
    for i in range(n):
        bm.faces.new((prev[i], prev[(i + 1) % n], c))


def solid_from_outline(bm, outline, w0, w1, to_world, rings=6):
    """2D 輪郭を w0..w1 に押し出した立体（前後のフタも曲面に沿わせる）"""
    front = [bm.verts.new(to_world(u, v, w0)) for u, v in outline]
    back = [bm.verts.new(to_world(u, v, w1)) for u, v in outline]
    n = len(outline)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((front[i], front[j], back[j], back[i]))
    cap_rings_uv(bm, front, outline, w0, to_world, rings)
    cap_rings_uv(bm, back, outline, w1, to_world, rings)


def frame_from_outlines(bm, outer, inner, w0, w1, to_world):
    """外側と内側の輪郭のあいだの額縁（同じ頂点数）"""
    n = len(outer)
    of = [bm.verts.new(to_world(u, v, w0)) for u, v in outer]
    ob = [bm.verts.new(to_world(u, v, w1)) for u, v in outer]
    inf = [bm.verts.new(to_world(u, v, w0)) for u, v in inner]
    inb = [bm.verts.new(to_world(u, v, w1)) for u, v in inner]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((of[i], of[j], inf[j], inf[i]))     # 前面
        bm.faces.new((ob[i], inb[i], inb[j], ob[j]))     # 背面
        bm.faces.new((of[i], ob[i], ob[j], of[j]))       # 外側の壁
        bm.faces.new((inf[i], inf[j], inb[j], inb[i]))   # 内側の壁


def partial_band(bm, outer, inner, i0, i1, w0, w1, to_world):
    """外側と内側の輪郭のあいだの、i0〜i1 の区間だけの帯（両端はフタをする）"""
    idx = list(range(i0, i1 + 1))
    n = len(outer)
    rows = []
    for i in idx:
        i %= n
        rows.append((bm.verts.new(to_world(*outer[i], w0)), bm.verts.new(to_world(*outer[i], w1)),
                     bm.verts.new(to_world(*inner[i], w0)), bm.verts.new(to_world(*inner[i], w1))))
    for k in range(len(rows) - 1):
        a, b = rows[k], rows[k + 1]
        bm.faces.new((a[0], b[0], b[2], a[2]))   # 前面
        bm.faces.new((a[1], a[3], b[3], b[1]))   # 背面
        bm.faces.new((a[0], a[1], b[1], b[0]))   # 外側の壁
        bm.faces.new((a[2], b[2], b[3], a[3]))   # 内側の壁
    for r in (rows[0], rows[-1]):
        bm.faces.new((r[0], r[2], r[3], r[1]))


def sweep(name, frames, prof, mat, caps=True):
    """frames: [(中心, 軸a, 軸b)], prof: [(a, b)] の断面を掃引"""
    bm = bmesh.new()
    rows = [[bm.verts.new(c + ax * pa + bx * pb) for pa, pb in prof] for c, ax, bx in frames]
    m = len(prof)
    for i in range(len(rows) - 1):
        for k in range(m):
            bm.faces.new((rows[i][k], rows[i][(k + 1) % m],
                          rows[i + 1][(k + 1) % m], rows[i + 1][k]))
    if caps:
        for loop in (rows[0], rows[-1]):
            cen = sum((v.co for v in loop), Vector()) / len(loop)
            c = bm.verts.new(cen)
            for i in range(m):
                bm.faces.new((loop[i], loop[(i + 1) % m], c))
    finish(bm)
    return mesh_from_bm(name, bm, mat)


def cylinder(name, radius, depth, mat, loc, rot, bevel=None, seg=40):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=radius, radius2=radius, depth=depth)
    ob = mesh_from_bm(name, bm, mat)
    ob.location = loc
    ob.rotation_euler = rot
    if bevel:
        add_bevel(ob, bevel, 3)
    return ob


def box(name, size, mat, loc, rot=(0, 0, 0), bevel=None, segments=4):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    ob = mesh_from_bm(name, bm, mat)
    ob.location = loc
    ob.rotation_euler = rot
    if bevel:
        add_bevel(ob, bevel, segments)
    return ob


def ellipsoid(name, radii, mat, loc, rot=(0, 0, 0), u=24, v=14):
    bm = bmesh.new()
    try:
        bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=1.0)
    except TypeError:
        bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, diameter=1.0)
    for vt in bm.verts:
        vt.co = Vector((vt.co.x * radii[0], vt.co.y * radii[1], vt.co.z * radii[2]))
    ob = mesh_from_bm(name, bm, mat)
    ob.location = loc
    ob.rotation_euler = rot
    return ob


def rod(name, p0, p1, radius, mat):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=radius, radius2=radius, depth=d.length)
    ob = mesh_from_bm(name, bm, mat)
    ob.location = (p0 + p1) / 2
    ob.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return ob


def arc_strip(bm, r1, r2, a0, a1, f, segs=10):
    """(u, v) 平面の円弧の帯。角度は度。f(u, v) でワールド座標へ"""
    rows = []
    for k in range(segs + 1):
        a = math.radians(a0 + (a1 - a0) * k / segs)
        c, s = math.cos(a), math.sin(a)
        rows.append((bm.verts.new(f(r1 * c, r1 * s)), bm.verts.new(f(r2 * c, r2 * s))))
    for k in range(segs):
        bm.faces.new((rows[k][0], rows[k + 1][0], rows[k + 1][1], rows[k][1]))


def quad(bm, u0, v0, u1, v1, f):
    vs = [bm.verts.new(f(u, v)) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
    bm.faces.new(vs)


def poly_fan(bm, pts, center, f):
    c = bm.verts.new(f(*center))
    vs = [bm.verts.new(f(u, v)) for u, v in pts]
    for i in range(len(vs)):
        bm.faces.new((c, vs[i], vs[(i + 1) % len(vs)]))


def flat_obj(name, bm, mat):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return mesh_from_bm(name, bm, mat, smooth=False)


# ---------------------------------------------------------------
# メガネ本体
# ---------------------------------------------------------------
def lens_outline(a, b, N=120, expo=2.35, lift=None):
    """キャットアイ型のレンズ輪郭（右レンズ用のローカル座標。+u が外側＝つる側）"""
    lift = CAT_LIFT if lift is None else lift
    pts = []
    for i in range(N):
        t = math.tau * i / N
        c, s = math.cos(t), math.sin(t)
        u = a * math.copysign(abs(c) ** (2 / expo), c)
        v = b * math.copysign(abs(s) ** (2 / expo), s)
        k = max(0.0, (u / a + 0.15) / 1.15)          # 外側ほど持ち上げる
        v += lift * (k ** 1.7) * (0.55 + 0.45 * max(0.0, s))
        pts.append((u, v))
    return pts


def wrap_y(x):
    return WRAP * x * x


def make_to_world(sx, mirror=True):
    """レンズ平面 (u, v, 奥行き w) → ワールド。sx=+1 が右レンズ、-1 が左レンズ"""
    def f(u, v, w):
        x = sx * LENS_CX + (sx * u if mirror else u)
        return (x, w + wrap_y(x), v)
    return f


def top_v(outline, u0, tol=0.06):
    return max(v for u, v in outline if abs(u - u0) < tol)


def build_front(mats):
    """リム・レンズ・猫耳・蝶番・ポッドなど、正面側のパーツ"""
    a, b = LENS_W, LENS_H
    outer = lens_outline(a + RIM, b + RIM)
    mid = lens_outline(a + RIM * 0.45, b + RIM * 0.45)
    inner = lens_outline(a, b)
    plate = lens_outline(a + 0.035, b + 0.035)
    thread_o = lens_outline(a + RIM * 0.80, b + RIM * 0.80)
    thread_i = lens_outline(a + RIM * 0.62, b + RIM * 0.62)
    N = len(outer)
    i0, i1 = int(N * 195 / 360), int(N * 345 / 360)   # 下側だけ光らせる

    for sx, tag in ((1, "R"), (-1, "L")):
        f = make_to_world(sx)

        bm = bmesh.new()
        frame_from_outlines(bm, outer, mid, -0.095, 0.095, f)
        ob = mesh_from_bm(f"Rim{tag}", bm, mats["frame"])
        add_bevel(ob, 0.032, 3)

        bm = bmesh.new()
        frame_from_outlines(bm, mid_scale(mid, 0.98), inner, -0.075, 0.085, f)
        ob = mesh_from_bm(f"RimDark{tag}", bm, mats["dark"])
        add_bevel(ob, 0.012, 2)

        bm = bmesh.new()
        partial_band(bm, thread_o, thread_i, i0, i1, -0.098, -0.07, f)
        finish(bm)
        mesh_from_bm(f"RimGlow{tag}", bm, mats["glow"], smooth=False)

        bm = bmesh.new()
        solid_from_outline(bm, plate, -0.018, 0.018, f, rings=6)
        finish(bm)
        mesh_from_bm(f"Lens{tag}", bm, mats["lens"])

        # --- 猫耳 ---
        u0 = 0.40
        ex = sx * (LENS_CX + u0)
        ez = top_v(outer, u0) - 0.06
        phi = math.radians(EAR_TILT)
        corners = [(-EAR_W / 2, 0.0), (EAR_W / 2, 0.0), (0.05, EAR_H)]

        def ear_f(p, q, w, ex=ex, ez=ez, sx=sx, phi=phi):
            x = ex + sx * (p * math.cos(phi) + q * math.sin(phi))
            z = ez + (-p * math.sin(phi) + q * math.cos(phi))
            return (x, w + wrap_y(x), z)

        bm = bmesh.new()
        solid_from_outline(bm, rounded_polygon(corners, 0.07), -0.045, 0.045, ear_f, rings=4)
        finish(bm)
        ob = mesh_from_bm(f"Ear{tag}", bm, mats["frame"])
        add_bevel(ob, 0.02, 3)
        inner_ear = rounded_polygon(inset_polygon(corners, 0.085), 0.03)
        inner_ear = [(p, q + 0.02) for p, q in inner_ear]
        bm = bmesh.new()
        solid_from_outline(bm, inner_ear, -0.052, -0.02, ear_f, rings=3)
        finish(bm)
        mesh_from_bm(f"EarGlow{tag}", bm, mats["glow"], smooth=False)

        # --- 蝶番のブロックとビス・LED ---
        ue, ve = max(outer, key=lambda p: p[0])
        hx = sx * (LENS_CX + ue)
        hz = ve
        box(f"Hinge{tag}", (0.16, 0.34, 0.24), mats["frame"],
            (hx + sx * 0.03, wrap_y(hx) + 0.07, hz), bevel=0.04)
        cylinder(f"HingePin{tag}", 0.05, 0.31, mats["metal"],
                 (hx + sx * 0.01, wrap_y(hx) + 0.215, hz), (0, 0, 0), bevel=0.01)
        cylinder(f"Screw{tag}", 0.04, 0.025, mats["metal"],
                 (hx + sx * 0.113, wrap_y(hx) + 0.06, hz), (0, math.pi / 2, 0), bevel=0.006, seg=24)
        ellipsoid(f"Led{tag}", (0.03, 0.03, 0.03), mats["glow"],
                  (hx + sx * 0.03, wrap_y(hx) - 0.10, hz + 0.065))
        ellipsoid(f"LedPink{tag}", (0.022, 0.022, 0.022), mats["accent"],
                  (hx + sx * 0.03, wrap_y(hx) - 0.10, hz - 0.04))

        # --- 鼻パッド ---
        px = sx * 0.155
        rod(f"PadArm{tag}", (sx * 0.14, wrap_y(0.14) + 0.05, -0.04),
            (px, wrap_y(px) + 0.19, -0.30), 0.013, mats["metal"])
        ellipsoid(f"Pad{tag}", (0.028, 0.07, 0.125), mats["pad"],
                  (px - sx * 0.01, wrap_y(px) + 0.20, -0.33), (0, 0, sx * math.radians(-12)))

    # --- ブリッジ（上にアーチ）---
    frames = []
    for i in range(21):
        x = -0.34 + 0.68 * i / 20
        z = 0.12 + 0.07 * (1 - (x / 0.34) ** 2)
        frames.append((Vector((x, wrap_y(x), z)), Vector((0, 1, 0)), Vector((0, 0, 1))))
    sweep("Bridge", frames, rounded_rect(0.10, 0.10, 0.035), mats["frame"])

    # --- センサーポッド（ブリッジの上）---
    pz = 0.31
    cylinder("PodBody", 0.095, 0.075, mats["dark"], (0, -0.015, pz), (math.pi / 2, 0, 0), bevel=0.014)
    cylinder("PodRing", 0.068, 0.02, mats["metal"], (0, -0.058, pz), (math.pi / 2, 0, 0), bevel=0.004, seg=40)
    cylinder("PodEye", 0.045, 0.02, mats["glow"], (0, -0.066, pz), (math.pi / 2, 0, 0), seg=40)
    ellipsoid("PodLed", (0.02, 0.02, 0.02), mats["accent"], (0, -0.012, pz + 0.12))
    box("PodStem", (0.07, 0.07, 0.1), mats["frame"], (0, 0.0, pz - 0.075), bevel=0.02)


def mid_scale(outline, k):
    return [(u * k, v * k) for u, v in outline]


# ---------------------------------------------------------------
# つる
# ---------------------------------------------------------------
def temple_path(sx, x0, y0, z0):
    toe = math.tan(math.radians(TOE_IN))

    def P(s):
        q = max(0.0, (s - 0.66) / 0.34)
        return Vector((x0 - sx * toe * TEMPLE_LEN * s,
                       y0 + TEMPLE_LEN * s,
                       z0 - 0.10 * s - 0.52 * q * q))
    return P


def build_temples(mats):
    outer = lens_outline(LENS_W + RIM, LENS_H + RIM)
    ue, ve = max(outer, key=lambda p: p[0])
    for sx, tag in ((1, "R"), (-1, "L")):
        hx = sx * (LENS_CX + ue) + sx * 0.01
        P = temple_path(sx, hx, wrap_y(hx) + 0.215, ve)

        def frame(s, scale=1.0, up_ofs=0.0):
            ds = 0.004
            T = (P(min(1.0, s + ds)) - P(max(0.0, s - ds))).normalized()
            side = T.cross(Vector((0, 0, 1))).normalized()
            up = side.cross(T).normalized()
            thick = 0.082 - 0.024 * s
            hgt = 0.235 - 0.12 * smoothstep(s / 0.9)
            return P(s), side * thick * scale, up * hgt * scale, side, up, thick, hgt

        prof = rounded_rect(1.0, 1.0, 0.30, seg=5)
        # 本体
        frames = []
        for i in range(41):
            s = 0.80 * i / 40
            c, ax, bx, *_ = frame(s)
            frames.append((c, ax, bx))
        sweep(f"Temple{tag}", frames, prof, mats["frame"])
        # 先（シリコン）。先端は丸くすぼめる
        frames = []
        for i in range(31):
            s = 0.785 + 0.215 * i / 30
            k = 1.0 if s < 0.94 else math.sqrt(max(0.02, 1 - ((s - 0.94) / 0.06) ** 2))
            c, ax, bx, *_ = frame(s, 1.13 * k)
            frames.append((c, ax, bx))
        sweep(f"TempleTip{tag}", frames, prof, mats["tip"])

        # 側面を流れるデータ光（内外の両面）
        dashes = [(0.07, 0.30), (0.33, 0.385), (0.415, 0.445), (0.475, 0.495), (0.53, 0.64), (0.67, 0.70)]
        dprof = rounded_rect(0.012, 0.042, 0.005, seg=3)
        for face in (1, -1):
            for di, (s0, s1) in enumerate(dashes):
                fr = []
                for i in range(7):
                    s = s0 + (s1 - s0) * i / 6
                    c, ax, bx, side, up, thick, hgt = frame(s)
                    off = side * (face * (thick / 2 + 0.002))
                    fr.append((c + off + up * 0.01, side, up))
                mat = mats["accent"] if di == 3 else mats["glow"]
                sweep(f"Data{tag}{face}_{di}", fr, dprof, mat)
        # つるの先の近くの小さなLED
        c, ax, bx, side, up, thick, hgt = frame(0.86, 1.13)
        for face in (1, -1):
            ellipsoid(f"TipLed{tag}{face}", (0.022, 0.022, 0.022), mats["accent"],
                      c + side * face * (thick * 1.13 / 2 + 0.002) + up * 0.0)


# ---------------------------------------------------------------
# レンズの奥のHUD
# ---------------------------------------------------------------
def heart_pts(scale, n=48):
    pts = []
    for i in range(n):
        t = math.tau * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((x * scale / 17, y * scale / 17))
    return pts


def build_hud(mats):
    def fn(sx):
        g = make_to_world(sx, mirror=False)
        return lambda u, v: g(u, v, LENS_PLANE)

    # 左レンズ：照準（リング・目盛り・中心）
    f = fn(-1)
    bm = bmesh.new()
    for a0 in (22, 112, 202, 292):
        arc_strip(bm, 0.40, 0.425, a0, a0 + 46, f, 12)
    for k in range(12):                       # 内側の点線リング
        arc_strip(bm, 0.255, 0.27, k * 30, k * 30 + 16, f, 3)
    quad(bm, -0.03, -0.004, 0.03, 0.004, f)   # 中心の十字
    quad(bm, -0.004, -0.03, 0.004, 0.03, f)
    for u0, u1, v in ((-0.62, -0.30, 0.43), (-0.62, -0.45, 0.39), (0.30, 0.60, -0.40), (0.42, 0.60, -0.44)):
        quad(bm, u0, v - 0.008, u1, v + 0.008, f)
    mesh_from_bm("HudL", bm, mats["hud"], smooth=False)
    bm = bmesh.new()
    arc_strip(bm, 0.50, 0.52, 300, 336, f, 8)
    poly_fan(bm, [(-0.64, 0.04), (-0.64, -0.04), (-0.56, 0.0)], (-0.61, 0.0), f)   # 再生マーク
    mesh_from_bm("HudLPink", bm, mats["hud_pink"], smooth=False)

    # 右レンズ：ハート・イコライザ・文字っぽい線
    f = fn(1)
    bm = bmesh.new()
    arc_strip(bm, 0.215, 0.23, 0, 360, lambda u, v: f(u + 0.30, v + 0.10), 40)
    heights = [0.10, 0.20, 0.14, 0.27, 0.17, 0.08]
    for i, h in enumerate(heights):
        u0 = -0.58 + i * 0.058
        quad(bm, u0, -0.40, u0 + 0.035, -0.40 + h, f)
    for u0, u1, v in ((-0.58, -0.10, 0.40), (-0.58, -0.28, 0.355), (0.12, 0.62, -0.40), (0.30, 0.62, -0.44)):
        quad(bm, u0, v - 0.008, u1, v + 0.008, f)
    mesh_from_bm("HudR", bm, mats["hud"], smooth=False)
    bm = bmesh.new()
    poly_fan(bm, heart_pts(0.105), (0.0, -0.01), lambda u, v: f(u + 0.30, v + 0.10))
    mesh_from_bm("HudRHeart", bm, mats["hud_pink"], smooth=False)


# ---------------------------------------------------------------
# 台・浮かぶ粒・床・ライト・カメラ
# ---------------------------------------------------------------
def build_stage(mats):
    # ホリゾント
    bm = bmesh.new()
    prof = []
    for i in range(33):
        t = i / 32
        if t < 0.5:
            y, z = -12 + t * 2 * 15, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 3 + math.sin(a) * 3.5, 3.5 - math.cos(a) * 3.5
        prof.append((y, z + FLOOR_Z))
    prof.append((6.5, 14 + FLOOR_Z))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-16, 16)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    ob = mesh_from_bm("Backdrop", bm, mats["backdrop"])
    ob.rotation_euler = (0, 0, math.radians(-38))
    ob.location = (TARGET_LOC[0], TARGET_LOC[1], 0)

    # 台
    cx, cy = TARGET_LOC[0], TARGET_LOC[1]
    cylinder("Pedestal", 2.45, 0.34, mats["pedestal"], (cx, cy, FLOOR_Z + 0.17), (0, 0, 0), bevel=0.07, seg=96)
    f = lambda u, v: (cx + u, cy + v, FLOOR_Z + 0.345)
    bm = bmesh.new()
    arc_strip(bm, 1.95, 1.99, 0, 360, f, 120)
    mesh_from_bm("PedestalRing", bm, mats["glow"], smooth=False)
    bm = bmesh.new()
    for k in range(18):
        arc_strip(bm, 1.62, 1.65, k * 20, k * 20 + 11, f, 4)
    mesh_from_bm("PedestalDashes", bm, mats["accent"], smooth=False)


def build_particles(mats):
    rnd = random.Random(SEED)
    placed = 0
    tries = 0
    while placed < PARTICLES and tries < 500:
        tries += 1
        x, y, z = rnd.uniform(-3.8, 3.8), rnd.uniform(-1.2, 4.2), rnd.uniform(-1.1, 2.2)
        if abs(x) < 2.6 and -0.5 < y < 3.8 and -1.0 < z < 1.2:
            continue                                  # メガネ本体の近くは空ける
        r = rnd.uniform(0.035, 0.085)
        bm = bmesh.new()
        try:
            bmesh.ops.create_uvsphere(bm, u_segments=4, v_segments=2, radius=r)
        except TypeError:
            bmesh.ops.create_uvsphere(bm, u_segments=4, v_segments=2, diameter=r * 2)
        for v in bm.verts:
            v.co.z *= 1.5
        ob = mesh_from_bm(f"Spark{placed}", bm, mats["glow"] if placed % 2 == 0 else mats["accent"], smooth=False)
        ob.location = (x, y, z)
        ob.rotation_euler = (rnd.uniform(0, 1), rnd.uniform(0, 1), rnd.uniform(0, 3))
        placed += 1


def build_lights_camera():
    T = Vector(TARGET_LOC)

    def area(name, off, energy, size, color=(1, 1, 1), size_y=None):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.shape = "RECTANGLE"
        ld.size = size
        ld.size_y = size_y or size
        ld.color = color
        lo = link_obj(bpy.data.objects.new(name, ld))
        lo.location = T + Vector(off)
        lo.visible_camera = False  # ライト自体は写さない
        d = T - lo.location
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-5.0, -3.0, 4.6), 420, 5.0, (1.0, 0.97, 0.97))
    area("StripR", (4.5, 2.5, 1.5), 380, 0.8, (0.88, 0.96, 1.0), size_y=5.0)
    area("StripL", (-4.5, 3.0, 1.0), 320, 0.8, (1.0, 0.90, 0.95), size_y=5.0)
    area("Top", (0.5, 1.0, 5.5), 160, 3.0, (1.0, 1.0, 1.0))
    area("Fill", (-1.0, -7.5, 0.0), 60, 5.0)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = TARGET_LOC
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 70
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 9.0
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    az, el, dist = math.radians(36), math.radians(15), 13.8
    cam.location = T + Vector((-math.sin(az) * math.cos(el) * dist,
                               -math.cos(az) * math.cos(el) * dist,
                               math.sin(el) * dist))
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
        set_input(gl, ["Threshold"], 1.5)
        set_input(gl, ["Strength"], 0.3)
        set_input(gl, ["Size"], 0.5)
    else:
        gl.glare_type = "BLOOM" if "BLOOM" in [i.identifier for i in
                                               gl.bl_rna.properties["glare_type"].enum_items] else "FOG_GLOW"
        gl.threshold = 1.5
        gl.size = 7
        try:
            gl.mix = -0.6
        except AttributeError:
            pass
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs[0])


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 10
    sc.cycles.transmission_bounces = 8
    sc.render.resolution_x, sc.render.resolution_y = RESOLUTION
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = VIEW_TRANSFORM
    except TypeError:
        pass
    sc.view_settings.exposure = EXPOSURE
    if VIEW_TRANSFORM == "AgX":
        for look in ("AgX - Punchy", "AgX - Medium High Contrast"):
            try:
                sc.view_settings.look = look
                break
            except TypeError:
                continue
    else:
        try:
            sc.view_settings.look = "Medium High Contrast"
        except TypeError:
            pass
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.85, 0.80, 0.92, 1)
    bg.inputs["Strength"].default_value = 0.25
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    global SAMPLES, RESOLUTION
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    global VIEW_TRANSFORM
    if "--view" in argv:      # 色の出方の比較用（Standard / AgX）
        VIEW_TRANSFORM = argv[argv.index("--view") + 1]
    if "--preview" in argv:   # 試しレンダリング用
        SAMPLES, RESOLUTION = 24, (540, 675)

    clear_scene()
    mats = make_materials()
    build_front(mats)
    build_temples(mats)
    build_hud(mats)
    build_stage(mats)
    build_particles(mats)
    build_lights_camera()
    setup_render()

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
