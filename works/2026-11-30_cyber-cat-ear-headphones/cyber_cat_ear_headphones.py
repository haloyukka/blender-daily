"""
Blender制作日記 2026-11-30 : サイバティックな猫耳ヘッドフォン (Cybertic Cat-Ear Headphones)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cyber_cat_ear_headphones.py -- --render out.png
  試しレンダリング（540x675 / 24サンプル）:
    blender --background --python cyber_cat_ear_headphones.py -- --render out.png --preview

内容:
  - キャラクターに装備させる想定の、猫耳付きヘッドフォンの製品ショット
  - ヘッドバンド：幅広の角丸断面を楕円弧に沿って掃引
  - スライダーの筐体（ビス付き）→ 折りたたみヒンジ → U字のヨーク → イヤーカップ
  - イヤーカップ：断面を回転させた旋盤形状。外側の面に発光ディスク
  - イヤーパッド：角の丸い断面（スーパー楕円）のトーラス。合皮のしわをバンプで表現
  - 猫耳：黒いフチ → シアンの発光帯 → 内側の黒いヒレ の3層。先に向かって薄く、前面を少しくぼませる
  - 背景はライトグレーのホリゾント
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import sys
from mathutils import Vector, Matrix

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
BODY_COLOR = (0.018, 0.018, 0.021, 1.0)   # 本体（マットブラック）
GLOW_COLOR = (0.0, 0.78, 1.0, 1.0)       # 猫耳・カップの発光（シアン）
CUSHION_COLOR = (0.022, 0.022, 0.025, 1.0)  # イヤーパッド（黒の合皮）
SCREW_COLOR = (0.30, 0.30, 0.32, 1.0)     # ビス
BACKDROP_COLOR = (0.72, 0.74, 0.77, 1.0)  # 背景のホリゾント
GLOW = 1.0                                # 発光の強さ
BAND_WIDTH = 0.42                         # ヘッドバンドの幅
BAND_THICK = 0.088                        # ヘッドバンドの厚み
EAR_HEIGHT = 0.86                         # 猫耳の高さ
EAR_WIDTH = 0.62                          # 猫耳の付け根の幅
EAR_ANGLE = 42.0                          # 猫耳を付ける位置（頭頂からの角度）
EAR_YAW = 10.0                            # 猫耳の前面を外へ向ける角度
EAR_CUP = 0.09                            # 猫耳の前面のくぼみ
RIM = 0.065                               # 猫耳の黒いフチの幅
GLOW_BAND = 0.075                         # 猫耳のシアンの帯の幅
CUP_RADIUS = 0.52                         # イヤーカップの半径
DISC_RADIUS = 0.34                        # カップの発光ディスクの半径
BLOOM = True                              # コンポジットでブルームをかける
VIEW_TRANSFORM = "Standard"               # "AgX" にすると発光のシアンが白っぽくなる
RESOLUTION = (1080, 1350)                 # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                         # True で120フレームの回転アニメ

HP_Z = 1.75              # ヘッドフォン全体の高さ（ルートの位置）
BAND_A = 1.03            # ヘッドバンドの楕円（横）
BAND_B = 1.15            # ヘッドバンドの楕円（縦）
BAND_END = 80.0          # ヘッドバンドの端の角度（筐体の中に入る）
CUP_X0 = 0.92            # カップのシェルの頭側のふち（x）
CUP_Z = -0.62            # カップの中心の高さ
CUP_ZSCALE = 1.06        # カップを少し縦長に
FORK_R = 0.585           # ヨークの半径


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
    for p in me.polygons:
        p.use_smooth = smooth
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me), parent)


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


def add_noise_bump(m, scale, strength, stretch=(1.0, 1.0, 1.0), detail=4.0):
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = stretch
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = detail
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.01
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])


def plastic_material():
    """マットブラックの樹脂：粗めの下地に薄いコート、ごく細かいシボ"""
    m = principled("BlackPlastic", BODY_COLOR, 0.42, coat=0.35, coat_rough=0.22)
    set_input(m.node_tree.nodes["Principled BSDF"], ["Specular IOR Level", "Specular"], 0.5)
    add_noise_bump(m, 900.0, 0.06, detail=2.0)
    return m


def leather_material():
    """合皮：つやを少し、しわは円周方向に伸ばしたノイズのバンプ"""
    m = principled("Leather", CUSHION_COLOR, 0.5, coat=0.15, coat_rough=0.3)
    b = m.node_tree.nodes["Principled BSDF"]
    set_input(b, ["Sheen Weight", "Sheen"], 0.3)
    add_noise_bump(m, 9.0, 0.35, stretch=(6.0, 1.0, 1.0), detail=6.0)
    return m


def glow_material(name, strength):
    """中から光る乳白の樹脂。ベースは暗くして発光の色を濁らせない"""
    m = principled(name, (0.0, 0.05, 0.06, 1.0), 0.5)
    b = m.node_tree.nodes["Principled BSDF"]
    # 明るい背景の映り込みで発光が白っぽく濁るので、反射はほぼ切る
    set_input(b, ["Specular IOR Level", "Specular"], 0.08)
    set_input(b, ["Emission Color", "Emission"], GLOW_COLOR)
    set_input(b, ["Emission Strength"], strength)
    return m


def make_materials():
    return {
        "body": plastic_material(),
        "leather": leather_material(),
        "fabric": principled("Fabric", (0.012, 0.012, 0.014, 1.0), 0.9),
        "glow": glow_material("Glow", GLOW),
        "disc": glow_material("Disc", GLOW * 0.9),
        "screw": principled("Screw", SCREW_COLOR, 0.3, metallic=1.0),
        "backdrop": principled("Backdrop", BACKDROP_COLOR, 0.65),
    }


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
    """多角形の角を半径 r で丸めた輪郭（2D, 反時計回り）。頂点数は len*(seg+1)"""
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


def cap_rings(bm, loop, rings=3):
    """輪の内側を同心の輪＋中心の扇で埋める（大きな多角形を作らない）"""
    cen = sum((v.co for v in loop), Vector()) / len(loop)
    prev = loop
    n = len(loop)
    for k in range(1, rings + 1):
        s = 1 - k / (rings + 1)
        cur = [bm.verts.new(cen + (v.co - cen) * s) for v in loop]
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((prev[i], prev[j], cur[j], cur[i]))
        prev = cur
    c = bm.verts.new(cen)
    for i in range(n):
        bm.faces.new((prev[i], prev[(i + 1) % n], c))


def finish(bm):
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def sweep(name, frames, prof, mat, parent, caps=True):
    """frames: [(中心, 軸a, 軸b)], prof: [(a, b)] の断面を掃引"""
    bm = bmesh.new()
    rows = [[bm.verts.new(c + ax * pa + bx * pb) for pa, pb in prof] for c, ax, bx in frames]
    m = len(prof)
    for i in range(len(rows) - 1):
        for k in range(m):
            bm.faces.new((rows[i][k], rows[i][(k + 1) % m],
                          rows[i + 1][(k + 1) % m], rows[i + 1][k]))
    if caps:
        cap_rings(bm, rows[0])
        cap_rings(bm, rows[-1])
    finish(bm)
    return mesh_from_bm(name, bm, mat, parent)


def lathe_x(name, profile, side, mat, parent, n=128):
    """(半径, x) の断面を、カップの軸（X）のまわりに回転"""
    bm = bmesh.new()
    rows = []
    for i in range(n):
        a = math.tau * i / n
        c, s = math.cos(a), math.sin(a)
        rows.append([bm.verts.new((side * x, r * c, CUP_Z + r * s * CUP_ZSCALE)) for r, x in profile])
    m = len(profile)
    for i in range(n):
        j = (i + 1) % n
        for k in range(m - 1):
            bm.faces.new((rows[i][k], rows[j][k], rows[j][k + 1], rows[i][k + 1]))
    finish(bm)
    return mesh_from_bm(name, bm, mat, parent)


def cap_rings_uv(bm, loop, outline, w, to_world, rings):
    """輪郭の内側を (u, v) 空間で同心の輪にしてから曲面に写す（くぼみに沿ったフタ）"""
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


def cylinder(name, radius, depth, mat, parent, loc, rot, bevel=None, seg=48):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=radius, radius2=radius, depth=depth)
    ob = mesh_from_bm(name, bm, mat, parent)
    ob.location = loc
    ob.rotation_euler = rot
    if bevel:
        add_bevel(ob, bevel, 3)
    return ob


def box(name, size, mat, parent, loc, rot=(0, 0, 0), bevel=None, segments=4):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    ob = mesh_from_bm(name, bm, mat, parent)
    ob.location = loc
    ob.rotation_euler = rot
    if bevel:
        add_bevel(ob, bevel, segments)
    return ob


# ---------------------------------------------------------------
# ヘッドフォン
# ---------------------------------------------------------------
def band_frame(phi, extra=0.0):
    """ヘッドバンドの楕円上の点（phi=0 が頭頂、+ が右）、外向き法線、接線"""
    p = Vector((BAND_A * math.sin(phi), 0.0, BAND_B * math.cos(phi)))
    nrm = Vector((math.sin(phi) / BAND_A, 0.0, math.cos(phi) / BAND_B)).normalized()
    tan = Vector((BAND_A * math.cos(phi), 0.0, -BAND_B * math.sin(phi))).normalized()
    return p + nrm * extra, nrm, tan


def build_headband(mats, root):
    a_end = math.radians(BAND_END)
    prof = rounded_rect(BAND_THICK, BAND_WIDTH, 0.032)
    frames = []
    for i in range(161):
        phi = -a_end + 2 * a_end * i / 160
        p, nrm, _ = band_frame(phi)
        frames.append((p, nrm, Vector((0, 1, 0))))
    sweep("Headband", frames, prof, mats["body"], root)
    # 内側の合皮パッド（頭頂のまわりだけ）
    a_pad = math.radians(42)
    prof = rounded_rect(0.03, BAND_WIDTH * 0.72, 0.014)
    frames = []
    for i in range(81):
        phi = -a_pad + 2 * a_pad * i / 80
        p, nrm, _ = band_frame(phi, -BAND_THICK / 2 - 0.012)
        frames.append((p, nrm, Vector((0, 1, 0))))
    sweep("BandPad", frames, prof, mats["leather"], root)


def build_slider(side, mats, root):
    """スライダーの筐体（ヘッドバンドの端が入る）＋ ビス ＋ ヒンジ"""
    hw = BAND_WIDTH + 0.05
    house = box(f"SliderHousing{'R' if side > 0 else 'L'}", (0.19, hw, 0.36), mats["body"], root,
                (side * 1.0, 0, 0.25), (0, -side * math.radians(14), 0), bevel=0.045, segments=5)
    # 外側の面にビス2本
    for yy, zz in ((0.11, 0.10), (-0.11, -0.08)):
        cylinder("Screw", 0.016, 0.02, mats["screw"], house,
                 (side * 0.096, yy, zz), (0, math.radians(90), 0), seg=24)
    # 横の分割線（細い溝）
    box("Groove", (0.006, hw - 0.04, 0.008), mats["fabric"], house, (side * 0.095, 0, 0.01))

    # 折りたたみヒンジ（前後方向の円筒）
    xp = CUP_X0 + 0.13
    cylinder("Hinge", 0.062, 0.30, mats["body"], root, (side * xp, 0, 0.035),
             (math.radians(90), 0, 0), bevel=0.015)
    for yy in (-0.155, 0.155):
        cylinder("HingeCap", 0.045, 0.012, mats["screw"], root, (side * xp, yy, 0.035),
                 (math.radians(90), 0, 0))
    box("HingeNeck", (0.12, 0.20, 0.10), mats["body"], root, (side * (xp - 0.01), 0, 0.09),
        bevel=0.025, segments=3)


def build_fork(side, mats, root):
    """カップを前後から挟む U字のヨーク"""
    xp = CUP_X0 + 0.13
    prof = rounded_rect(0.065, 0.08, 0.025)    # (半径方向, x)
    frames = []
    for i in range(97):
        a = math.radians(-96 + 192 * i / 96)
        c = Vector((side * xp, FORK_R * math.sin(a), CUP_Z + FORK_R * math.cos(a) * CUP_ZSCALE))
        radial = Vector((0, math.sin(a), math.cos(a)))
        frames.append((c, radial, Vector((1, 0, 0))))
    sweep(f"Fork{'R' if side > 0 else 'L'}", frames, prof, mats["body"], root)
    # 回転軸のボタン（前後）
    for sy in (-1, 1):
        cylinder("Pivot", 0.05, 0.10, mats["body"], root,
                 (side * xp, sy * (CUP_RADIUS + 0.02), CUP_Z), (math.radians(90), 0, 0), bevel=0.012)


def build_cup(side, mats, root):
    R = CUP_RADIUS
    x0 = CUP_X0
    # シェル：頭側のふち → 丸い肩 → 外側の平らな面 → 発光ディスクのふちで一段下がる
    prof = [(R * 0.80, x0 - 0.005), (R * 0.84, x0)]
    for i in range(25):
        th = math.radians(-60 + 150 * i / 24)
        prof.append((R * 0.69 + 0.16 * math.cos(th), x0 + 0.13 + 0.16 * math.sin(th)))
    prof += [(DISC_RADIUS + 0.012, x0 + 0.29), (DISC_RADIUS + 0.002, x0 + 0.284)]
    lathe_x("CupShell", prof, side, mats["body"], root)
    # 発光ディスク（ほんの少しドーム）
    disc = [(DISC_RADIUS * (1 - t), x0 + 0.284 + 0.012 * math.sin(t * math.pi / 2))
            for t in [k / 10 for k in range(11)]]
    lathe_x("GlowDisc", disc, side, mats["disc"], root)
    # 頭側のふた（布）
    lathe_x("CupInner", [(R * 0.80, x0 - 0.005), (0.0, x0 - 0.06)], side, mats["fabric"], root)

    # イヤーパッド：スーパー楕円の断面のトーラス。頭側をふっくら
    n, m = 160, 40
    rc, xc = 0.375, x0 - 0.085
    a_r, b_x, pw = 0.115, 0.088, 2.6
    bm = bmesh.new()
    rows = []
    for i in range(n):
        al = math.tau * i / n
        row = []
        for k in range(m):
            t = math.tau * k / m
            ct, st = math.cos(t), math.sin(t)
            dr = a_r * math.copysign(abs(ct) ** (2 / pw), ct)
            dx = b_x * math.copysign(abs(st) ** (2 / pw), st)
            if dx < 0:
                dr *= 1.0 + 0.10 * (-dx / b_x)     # 頭側がふくらむ
            dx += 0.004 * math.sin(al * 22) * max(0.0, -st)   # 合皮のゆるい波
            r = rc + dr
            row.append(bm.verts.new((side * (xc + dx), r * math.cos(al),
                                     CUP_Z + r * math.sin(al) * CUP_ZSCALE)))
        rows.append(row)
    for i in range(n):
        j = (i + 1) % n
        for k in range(m):
            kk = (k + 1) % m
            bm.faces.new((rows[i][k], rows[i][kk], rows[j][kk], rows[j][k]))
    finish(bm)
    mesh_from_bm("EarPad", bm, mats["leather"], root)


def build_cat_ear(side, mats, root):
    """黒いフチ → シアンの発光帯 → 内側の黒いヒレ。先へ向かって薄く、前面がくぼむ"""
    phi = math.radians(EAR_ANGLE) * side
    base, nrm, tan = band_frame(phi, BAND_THICK / 2 - 0.045)
    rot = Matrix.Rotation(math.radians(EAR_YAW) * side, 3, "Z")
    U = rot @ (tan * side)        # 頭頂から離れる向き
    N = rot @ nrm
    Wv = rot @ Vector((0, 1, 0))  # 奥行き（-が前）
    base = base + Vector((0, -0.01, 0))
    H, w2 = EAR_HEIGHT, EAR_WIDTH / 2
    depth = 0.26

    def to_world(u, v, w):
        t = max(0.0, min(1.0, v / H))
        taper = 1.0 - 0.55 * t                            # 先に向かって薄く
        cup = EAR_CUP * (u / w2) ** 2 * (1.0 - 0.5 * t)   # ふちを前へ出して前面をくぼませる
        lean = 0.10 * t * t                               # 先を少し後ろへ
        return base + U * u + N * v + Wv * (w * taper - cup + lean)

    corners = [(-w2, -0.05), (w2, -0.05), (-0.24, H)]
    outer = rounded_polygon(corners, 0.10)
    inner1 = rounded_polygon(inset_polygon(corners, RIM), 0.05)
    c2 = inset_polygon(corners, RIM + GLOW_BAND)
    # ヒレは付け根から立ち上がる三角（下はフチの奥へもぐらせる）
    fin = rounded_polygon([(c2[0][0], c2[0][1] - 0.06), (c2[1][0], c2[1][1] - 0.06),
                           (c2[2][0], c2[2][1] - 0.05)], 0.035)
    f0 = -depth / 2
    tag = "R" if side > 0 else "L"

    # 本体（前面はフチより少し奥）
    bm = bmesh.new()
    solid_from_outline(bm, outer, f0 + 0.035, depth / 2, to_world)
    finish(bm)
    add_bevel(mesh_from_bm(f"EarShell{tag}", bm, mats["body"], root), 0.03, 4)
    # 黒いフチ（額縁）
    bm = bmesh.new()
    frame_from_outlines(bm, outer, inner1, f0, f0 + 0.05, to_world)
    finish(bm)
    add_bevel(mesh_from_bm(f"EarRim{tag}", bm, mats["body"], root), 0.012, 3)
    # シアンの発光面（フチの内側いっぱい）
    bm = bmesh.new()
    solid_from_outline(bm, inner1, f0 + 0.028, f0 + 0.04, to_world)
    finish(bm)
    mesh_from_bm(f"EarGlow{tag}", bm, mats["glow"], root)
    # 内側の黒いヒレ
    bm = bmesh.new()
    solid_from_outline(bm, fin, f0 + 0.005, f0 + 0.035, to_world)
    finish(bm)
    add_bevel(mesh_from_bm(f"EarFin{tag}", bm, mats["body"], root), 0.012, 3)


def build_headphones(mats):
    root = link_obj(bpy.data.objects.new("CatEarHeadphones", None))
    root.location = (0, 0, HP_Z)
    build_headband(mats, root)
    for side in (-1, 1):
        build_slider(side, mats, root)
        build_fork(side, mats, root)
        build_cup(side, mats, root)
        build_cat_ear(side, mats, root)
    return root


# ---------------------------------------------------------------
# 床・ライト・カメラ
# ---------------------------------------------------------------
def build_stage(mats):
    bm = bmesh.new()
    prof = []
    for i in range(33):
        t = i / 32
        if t < 0.5:
            y, z = -10 + t * 2 * 13, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 3 + math.sin(a) * 3, 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((6, 12))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-14, 14)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    ob = mesh_from_bm("Backdrop", bm, mats["backdrop"])
    ob.rotation_euler = (0, 0, math.radians(-40))   # カメラの正面に向ける
    return ob


TARGET_LOC = (0.0, 0.0, HP_Z + 0.06)
CAM_LOC = (-6.6, -6.4, HP_Z + 2.2)


def build_lights_camera():
    def area(name, loc, energy, size, color=(1, 1, 1), aim=TARGET_LOC, size_y=None):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.shape = "RECTANGLE"
        ld.size = size
        ld.size_y = size_y or size
        ld.color = color
        lo = link_obj(bpy.data.objects.new(name, ld))
        lo.location = loc
        lo.visible_camera = False  # ライト自体は写さない
        d = Vector(aim) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    # 大きなソフトボックス（キー）と天トップ、背面の縦長ストリップで黒いふちを出す
    area("Key", (-5.0, -3.0, HP_Z + 4.0), 380, 5.0, (1.0, 0.98, 0.96))
    area("StripR", (4.0, 3.5, HP_Z + 1.0), 380, 0.8, (0.92, 0.97, 1.0), size_y=5.0)
    area("StripL", (-4.5, 3.0, HP_Z + 0.5), 300, 0.8, (1.0, 0.98, 0.96), size_y=5.0)
    area("Fill", (-2.0, -7.0, HP_Z - 0.5), 50, 5.0)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = TARGET_LOC
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 92
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 8.0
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
    sc.cycles.max_bounces = 8
    sc.render.resolution_x, sc.render.resolution_y = RESOLUTION
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = VIEW_TRANSFORM
    except TypeError:
        pass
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
    bg.inputs["Color"].default_value = (0.8, 0.82, 0.85, 1)
    bg.inputs["Strength"].default_value = 0.12
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    global SAMPLES, RESOLUTION
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--preview" in argv:   # 試しレンダリング用
        SAMPLES, RESOLUTION = 24, (540, 675)

    clear_scene()
    mats = make_materials()
    build_headphones(mats)
    build_stage(mats)
    build_lights_camera()
    setup_render()

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
