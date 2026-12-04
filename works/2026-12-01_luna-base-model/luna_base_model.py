"""
Blender制作日記 2026-12-01 : ルナのベースモデル (Luna Base Model)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python luna_base_model.py -- --render out.png
  試しレンダリング（540x675 / 24サンプル）:
    blender --background --python luna_base_model.py -- --render out.png --preview
  スカルプト用 .blend（パーツごとに分けてモディファイア適用済み）:
    blender --background --python luna_base_model.py -- --export-blend luna_sculpt_base.blend
  三面図（正面・横・後ろを横に並べた1枚）:
    blender --background --python luna_base_model.py -- --turnaround turnaround.png

内容:
  - オリジナルキャラクター「ルナ」の設定資料（三面図・カラーパレット）をもとにした、
    6頭身・気をつけポーズのベースモデル。今後ポーズや表情を付けるための土台
  - 体・服・靴は「プリミティブを重ねる → ボクセルRemeshで一体化 → Smoothでなじませる」
  - 顔は輪郭・鼻・口だけを彫り、目は平らな面への印刷（スケールフィギュアの作り方）
  - 目はルーン・アイ（瞳のふちに記号の輪）。瞳はほんのり発光
  - 髪：お団子2つ、ぱっつん前髪、あごまでのボブ。毛束ごとにレンズ断面を掃引
  - 服：オーバーサイズの黒パーカー（ティールの発光ライン）、黒Tシャツのプリント、
    緑のチェックのプリーツスカート、黒ソックス、厚底ブーツ、チョーカー、フープピアス
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import random
import sys
from mathutils import Vector, Matrix, Euler

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
def hex_rgba(h, a=1.0):
    """#RRGGBB（sRGB）→ Blender のリニアRGBA"""
    h = h.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], a)


# 設定資料のカラーパレット
TEAL = hex_rgba("#38D1C7")      # 発光ライン・瞳
INK = hex_rgba("#071F24")       # パーカー・Tシャツ
YELLOW = hex_rgba("#F6E668")    # チェックの細線
PINK = hex_rgba("#FC8A9F")      # プリント・頬
GREEN = hex_rgba("#406040")     # スカート
RED = hex_rgba("#803030")       # チェックの線

SKIN_COLOR = hex_rgba("#F6C9B4")
HAIR_ROOT = hex_rgba("#1E4A52")   # 髪（根元・影）
HAIR_TIP = hex_rgba("#4C9096")    # 髪（毛先・明るいところ）
BOOT_COLOR = hex_rgba("#1A1D22")
BACKDROP_COLOR = hex_rgba("#DDE3EC")
GLOW = 2.0                 # 発光ラインの強さ
EYE_GLOW = 0.6             # 瞳の発光
EYE_SIZE = 1.0             # 目の大きさ（倍率）
SHOW_BACKPACK = True       # リュックを背負わせる（三面図の横・後ろにある）
EXPOSURE = -0.3
RESOLUTION = (1080, 1350)  # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False

HEIGHT = 1.55              # 身長（m）
HEAD_S = 0.345             # 頭のローカル単位 → m の倍率
HEAD_POS = (0.0, 0.005, 1.44)
VOXEL = 0.004              # Remeshの細かさ（m）
TEX_SIZE = 1024
FACE_SPAN = 0.25
FACE_ZC = -0.06
HAIR_GROOVE = 0.35         # 毛束の溝の深さ（0で溝なし）
HAIR_AO = 0.15             # すき間の暗さ（小さいほど暗い）
HAIR_FLYAWAY = True        # 遊び毛を付ける
FACE_PINCH = 0.2          # あごの絞り（小さいほど丸顔）
EYE_X, EYE_Z = 0.13, -0.09     # 目の中心（頭のローカル）


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.curves,
                 bpy.data.lights, bpy.data.cameras, bpy.data.images):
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


def empty(name, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    e = link_obj(bpy.data.objects.new(name, None), parent)
    e.location = loc
    e.rotation_euler = rot
    return e


def mesh_from_bm(name, bm, mat, parent=None, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    if mat:
        me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me), parent)


def apply_modifiers(ob):
    """モディファイアを適用した形でメッシュを置き換える（背景実行でも動く）"""
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    old = ob.data
    ob.modifiers.clear()
    ob.data = me
    bpy.data.meshes.remove(old)
    for p in me.polygons:
        p.use_smooth = True


def subsurf(ob, levels=1, render=2):
    m = ob.modifiers.new("Subsurf", "SUBSURF")
    m.levels = levels
    m.render_levels = render
    return m


def solidify(ob, t, offset=-1.0):
    m = ob.modifiers.new("Solidify", "SOLIDIFY")
    m.thickness = t
    m.offset = offset
    return m


def math_node(nt, op, a, b=None):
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


def smoothstep(e0, e1, x):
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def clampf(v, a, b):
    return min(max(v, a), b)


# ---------------------------------------------------------------
# プリミティブを重ねて Remesh で一体化する
# ---------------------------------------------------------------
def add_ellipsoid(bm, center, radii, rot=(0, 0, 0), seg=32):
    m = (Matrix.Translation(center) @ Euler(rot).to_matrix().to_4x4()
         @ Matrix.Diagonal((radii[0], radii[1], radii[2], 1.0)))
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2,
                              radius=1.0, matrix=m)


def add_capsule(bm, p0, p1, r0, r1, seg=28):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
    m = Matrix.Translation((p0 + p1) / 2) @ rot
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r0,
                          radius2=r1, depth=d.length, matrix=m)
    add_ellipsoid(bm, p0, (r0, r0, r0), seg=seg)
    add_ellipsoid(bm, p1, (r1, r1, r1), seg=seg)


def blob(name, prims, mat, parent=None, voxel=None, smooth=8, factor=0.8):
    """prims: ('ell', center, radii[, rot]) / ('cap', p0, p1, r0, r1)"""
    bm = bmesh.new()
    for p in prims:
        if p[0] == "ell":
            add_ellipsoid(bm, *p[1:])
        else:
            add_capsule(bm, *p[1:])
    ob = mesh_from_bm(name, bm, mat, parent)
    rm = ob.modifiers.new("Remesh", "REMESH")
    rm.mode = "VOXEL"
    rm.voxel_size = voxel or VOXEL
    if smooth:
        sm = ob.modifiers.new("Smooth", "SMOOTH")
        sm.factor = factor
        sm.iterations = smooth
    apply_modifiers(ob)
    return ob


def lathe(name, profile, mat, parent=None, n=64, closed=False, noise=None):
    """(r, z) の断面を z 軸まわりに回す。r=0 の点は軸上の1点にまとめる"""
    bm = bmesh.new()
    rings = []
    for (r, z) in profile:
        if r < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
            continue
        ring = []
        for i in range(n):
            a = math.tau * i / n
            rr = r + (noise(a, z) if noise else 0.0)
            ring.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), z)))
        rings.append(ring)
    pairs = list(zip(rings[:-1], rings[1:]))
    if closed:
        pairs.append((rings[-1], rings[0]))
    for ra, rb in pairs:
        for i in range(n):
            j = (i + 1) % n
            if len(ra) == 1:
                bm.faces.new((ra[0], rb[j], rb[i]))
            elif len(rb) == 1:
                bm.faces.new((ra[i], ra[j], rb[0]))
            else:
                bm.faces.new((ra[i], ra[j], rb[j], rb[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_from_bm(name, bm, mat, parent)


def tube(name, pts, radius, mat, parent=None, K=16, caps=True, rfunc=None):
    """点列に沿った丸パイプ（袖・発光ライン・ひも）。rfunc(t) で太さを変えられる"""
    bm = bmesh.new()
    rings = []
    n = len(pts)
    # 平行移動フレーム：向きが変わってもリングがねじれないようにする
    T_prev = (pts[1] - pts[0]).normalized()
    ref = Vector((0, 0, 1)) if abs(T_prev.z) < 0.9 else Vector((1, 0, 0))
    B = T_prev.cross(ref).normalized()
    for i, p in enumerate(pts):
        T = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        B = T_prev.rotation_difference(T) @ B
        B = (B - T * B.dot(T)).normalized()
        N = B.cross(T)
        T_prev = T
        r = radius * (rfunc(i / (n - 1)) if rfunc else 1.0)
        rings.append([bm.verts.new(p + (B * math.cos(math.tau * k / K) +
                                        N * math.sin(math.tau * k / K)) * r) for k in range(K)])
    for ra, rb in zip(rings[:-1], rings[1:]):
        for k in range(K):
            j = (k + 1) % K
            bm.faces.new((ra[k], ra[j], rb[j], rb[k]))
    if caps:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_from_bm(name, bm, mat, parent)


def polyline(points, n=24):
    """折れ線を Catmull-Rom で滑らかな点列にする"""
    P = [Vector(p) for p in points]
    P = [P[0]] + P + [P[-1]]
    out = []
    seg = len(P) - 3
    for s in range(seg):
        p0, p1, p2, p3 = P[s], P[s + 1], P[s + 2], P[s + 3]
        steps = max(2, n // seg)
        for k in range(steps):
            t = k / steps
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return out


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, sss=0.0, coat=0.0, spec=0.5, metallic=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    set_input(b, ["Base Color"], color)
    set_input(b, ["Roughness"], rough)
    set_input(b, ["Metallic"], metallic)
    set_input(b, ["Specular IOR Level", "Specular"], spec)
    if sss:
        set_input(b, ["Subsurface Weight", "Subsurface"], sss)
        set_input(b, ["Subsurface Radius"], (0.6, 0.25, 0.15))
        set_input(b, ["Subsurface Scale"], 0.01)
    if coat:
        set_input(b, ["Coat Weight", "Clearcoat"], coat)
        set_input(b, ["Coat Roughness", "Clearcoat Roughness"], 0.2)
    return m


def glow_material(name, color, strength):
    m = principled(name, color, 0.4)
    b = m.node_tree.nodes.get("Principled BSDF")
    set_input(b, ["Emission Color", "Emission"], color)
    set_input(b, ["Emission Strength"], strength)
    return m


def image_material(name, img, rough, sss=0.0):
    m = principled(name, (1, 1, 1, 1), rough, sss=sss)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    return m


def add_noise_bump(m, scale, strength, stretch=(1.0, 1.0, 1.0)):
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = stretch
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    set_input(nz, ["Detail"], 6.0)
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = strength
    bp.inputs["Distance"].default_value = 0.002
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])


def hair_material():
    """根元（上）を暗く、毛先へ明るく。毛流れのバンプ"""
    m = principled("Hair", HAIR_ROOT, 0.35, sss=0.1, coat=0.25)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = HEAD_POS[2] - 0.32 * HEAD_S
    mr.inputs["From Max"].default_value = HEAD_POS[2] + 0.4 * HEAD_S
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = HAIR_TIP
    ramp.color_ramp.elements[1].color = HAIR_ROOT
    nt.links.new(mr.outputs[0], ramp.inputs["Fac"])
    # 毛束のすき間・溝を暗くして立体感を出す（AO）
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = 0.06
    ao.samples = 8
    shade = nt.nodes.new("ShaderNodeMapRange")
    shade.inputs["To Min"].default_value = HAIR_AO
    nt.links.new(ao.outputs["AO"], shade.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    nt.links.new(ramp.outputs["Color"], mix.inputs[6])
    nt.links.new(shade.outputs[0], mix.inputs[7])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    add_noise_bump(m, 300.0, 0.1, stretch=(1.0, 1.0, 0.06))
    return m


def face_material(img, glow_img):
    """肌の上に顔の印刷をアルファで重ねる。瞳は発光マスクでほんのり光らせる"""
    m = principled("Face", SKIN_COLOR, 0.45, sss=0.25)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Cubic"
    tex.extension = "CLIP"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = SKIN_COLOR
    nt.links.new(tex.outputs["Alpha"], mix.inputs["Factor"])
    nt.links.new(tex.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
    r = math_node(nt, "MULTIPLY", tex.outputs["Alpha"], -0.3)
    r = math_node(nt, "ADD", r, 0.45)
    nt.links.new(r, b.inputs["Roughness"])
    s = math_node(nt, "MULTIPLY", tex.outputs["Alpha"], -0.25)
    s = math_node(nt, "ADD", s, 0.25)
    sock = get_input(b, ["Subsurface Weight", "Subsurface"])
    if sock:
        nt.links.new(s, sock)
    g = nt.nodes.new("ShaderNodeTexImage")
    g.image = glow_img
    g.interpolation = "Cubic"
    g.extension = "CLIP"
    sock = get_input(b, ["Emission Color", "Emission"])
    nt.links.new(g.outputs["Color"], sock)
    set_input(b, ["Emission Strength"], EYE_GLOW)
    return m


# ---------------------------------------------------------------
# テクスチャ（numpy で描く）
# ---------------------------------------------------------------
def to_image(name, rgb, alpha=None, repeat=False):
    import numpy as np
    N, M = rgb.shape[0], rgb.shape[1]
    img = bpy.data.images.new(name, M, N, alpha=alpha is not None)
    a = alpha if alpha is not None else np.ones((N, M), np.float32)
    img.pixels.foreach_set(np.concatenate([rgb, a[..., None]], axis=2).astype(np.float32).ravel())
    img.pack()
    if alpha is not None:
        img.alpha_mode = "STRAIGHT"
    return img


def eye_curves(lx, s, clip):
    """目の形（上の縁・下の縁・上まつげの太さ）。lx は目の中心からの距離で外側が +"""
    k = lx / (0.088 * s)
    top = EYE_Z + 0.09 * s - 0.026 * s * k * k
    bot = EYE_Z - 0.084 * s + 0.024 * s * k * k
    w = 0.006 * s + 0.007 * s * clip((lx + 0.07 * s) / (0.15 * s), 0, 1) ** 1.5
    return top, bot, w


def make_face_images():
    import numpy as np
    N = TEX_SIZE
    ys, xs = np.mgrid[0:N, 0:N].astype(np.float32)
    X = (xs / (N - 1) - 0.5) * 2 * FACE_SPAN
    Z = (ys / (N - 1) - 0.5) * 2 * FACE_SPAN + FACE_ZC
    rgb = np.zeros((N, N, 3), np.float32)
    alpha = np.zeros((N, N), np.float32)
    glow = np.zeros((N, N, 3), np.float32)
    px = 2 * FACE_SPAN / N
    teal = np.array(TEAL[:3], np.float32)

    def paint(mask, color, a=1.0):
        mask = np.clip(mask, 0, 1) * a
        rgb[:] = rgb * (1 - mask[..., None]) + np.array(color[:3], np.float32) * mask[..., None]
        alpha[:] = alpha * (1 - mask) + mask

    def ell(cx, cz, rx, rz, soft=1.5):
        d = np.sqrt(((X - cx) / rx) ** 2 + ((Z - cz) / rz) ** 2)
        return np.clip((1 - d) * min(rx, rz) / (px * soft), 0, 1)

    def band(f, width, soft=1.0):
        return np.clip((width - np.abs(f)) / (px * soft), 0, 1)

    lash_col = (0.012, 0.015, 0.02)
    s = EYE_SIZE
    for side in (-1, 1):
        ex, ez = side * EYE_X, EYE_Z
        lx = (X - ex) * side
        top, bot, w = eye_curves(lx, s, np.clip)
        inside = np.clip((0.088 * s - np.abs(lx - 0.003)) / px, 0, 1)
        sclera = inside * np.clip((top - Z) / px, 0, 1) * np.clip((Z - bot) / px, 0, 1)
        paint(sclera, (0.97, 0.97, 0.98))
        # 瞳：上が深いティール、下が明るいミント
        icx, icz, irx, irz = ex + side * 0.002, ez - 0.004 * s, 0.076 * s, 0.088 * s
        iris = ell(icx, icz, irx, irz) * sclera
        t = np.clip((Z - (icz - irz)) / (2 * irz), 0, 1)[..., None]
        deep = np.array((0.004, 0.06, 0.07), np.float32)
        light = np.array((0.42, 0.92, 0.84), np.float32)
        col = light * (1 - t) + deep * t
        rgb[:] = rgb * (1 - iris[..., None]) + col * iris[..., None]
        alpha[:] = np.maximum(alpha, iris)
        glow[:] += (teal * 0.6) * (iris * (1 - t[..., 0]) * 0.8)[..., None]
        rr = np.sqrt(((X - icx) / irx) ** 2 + ((Z - icz) / irz) ** 2)
        paint(band(rr - 0.97, 0.04, 0.05) * sclera, (0.0, 0.05, 0.06))
        # ルーンの輪：瞳のふちの内側に記号を並べる
        ang = np.arctan2(Z - icz, (X - icx) * irz / irx)
        ring = band(rr - 0.74, 0.07, 0.05) * sclera
        k = 14
        cell = (ang / math.tau * k) % 1.0
        idx = np.floor((ang / math.tau + 0.5) * k).astype(np.int32)
        glyph = np.zeros_like(cell)
        for g in range(k):   # 記号ごとに「縦線」「横線」「点」の組み合わせを変える
            sel = (idx % k) == g
            a1 = band(cell - 0.35, 0.05, 0.04) if g % 3 != 1 else 0
            a2 = band(rr - (0.74 + (0.03 if g % 2 else -0.03)), 0.012, 0.03) * \
                np.clip((0.75 - np.abs(cell - 0.5) * 2) * 4, 0, 1)
            a3 = band(cell - 0.7, 0.04, 0.04) * band(rr - 0.78, 0.03, 0.03) if g % 4 == 0 else 0
            glyph = np.where(sel, np.maximum(np.maximum(a1, a2), a3), glyph)
        runes = ring * glyph
        paint(runes, (0.55, 1.0, 0.95), 0.6)
        glow[:] += teal * runes[..., None] * 0.8
        # 瞳孔
        paint(ell(icx, icz + 0.004, 0.024 * s, 0.034 * s) * sclera, (0.0, 0.02, 0.025))
        # 上まつげの影
        shade = np.clip((Z - (top - 0.016 * s)) / (0.016 * s), 0, 1) * sclera
        paint(shade, (0.25, 0.35, 0.40), 0.5)
        # ハイライト
        paint(ell(icx - side * 0.026 * s, icz + 0.036 * s, 0.027 * s, 0.031 * s) * sclera, (1, 1, 1))
        paint(ell(icx + side * 0.028 * s, icz - 0.045 * s, 0.011 * s, 0.011 * s) * sclera, (1, 1, 1))
        # 上まつげ：太く、目尻で2本はねる
        lash_in = np.clip((0.097 * s - np.abs(lx - 0.005)) / px, 0, 1)
        paint(band(Z - (top + w * 0.55), w) * lash_in, lash_col)
        for j, (dz, slope, ln) in enumerate(((0.035, 0.55, 0.022), (0.012, 0.25, 0.024))):
            x0 = 0.087 * s
            rel = lx - x0
            thick = 0.004 * s * np.clip(1 - rel / (ln * s), 0, 1)
            fl = band(Z - (ez + dz * s + slope * rel), thick)
            fl *= np.clip((rel + 0.004) / px, 0, 1) * np.clip((ln * s - rel) / px, 0, 1)
            paint(fl, lash_col)
        # 下まぶた：目尻に短い線だけ
        paint(band(Z - (bot - 0.002), 0.0018 * s) * np.clip((lx - 0.045 * s) / (0.02 * s), 0, 1)
              * np.clip((0.084 * s - lx) / px, 0, 1), (0.25, 0.18, 0.18), 0.7)
        # まゆげ（前髪の下から少し見える）
        brow = band(Z - (ez + 0.135 - 0.01 * ((lx - 0.005) / 0.05) ** 2), 0.003) \
            * np.clip((0.05 - np.abs(lx - 0.005)) / 0.02, 0, 1)
        paint(brow, HAIR_ROOT, 0.85)
        # 頬の赤み
        bx, bz = side * 0.165, -0.175
        paint(np.exp(-(((X - bx) / 0.055) ** 2) - (((Z - bz) / 0.03) ** 2)), PINK, 0.55)
    # 口：小さな閉じた笑み
    mz = -0.225
    curve = mz + 0.008 * (X / 0.03) ** 2
    paint(band(Z - curve, 0.0026) * np.clip((0.03 - np.abs(X)) / 0.006, 0, 1), (0.45, 0.12, 0.14))
    face = to_image("FacePrint", rgb, alpha)
    glow_img = to_image("FaceGlow", np.clip(glow, 0, 2))
    return face, glow_img


def make_plaid_image():
    """緑のチェック。濃い帯＋赤と黄色の細線"""
    import numpy as np
    N = 256
    u = np.arange(N, dtype=np.float32) / N

    def stripes(v):
        dark = ((v % 0.5) < 0.2).astype(np.float32) * 0.7
        red = (np.abs((v % 0.5) - 0.3) < 0.01).astype(np.float32)
        yel = (np.abs((v % 0.5) - 0.4) < 0.004).astype(np.float32)
        return dark, red, yel

    dx, rx, yx = stripes(u)
    dz, rz, yz = stripes(u)
    D = dx[None, :] * 0.5 + dz[:, None] * 0.5 + dx[None, :] * dz[:, None] * 0.3
    R = np.maximum(rx[None, :], rz[:, None])
    Y = np.maximum(yx[None, :], yz[:, None])
    base = np.array(GREEN[:3], np.float32)
    rgb = base[None, None, :] * (1 - D[..., None] * 0.8)
    rgb = rgb * (1 - R[..., None] * 0.85) + np.array(RED[:3]) * R[..., None] * 0.85
    rgb = rgb * (1 - Y[..., None] * 0.45) + np.array(YELLOW[:3]) * Y[..., None] * 0.45
    return to_image("Plaid", rgb.astype(np.float32))


def make_cat_image():
    """シャツの猫グラフィック：ピンク〜紫の背景に、白黒ぶちの猫が寝そべる"""
    import numpy as np
    H, W = 192, 282
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    x, y = xx / W, yy / H                      # y は上向き（行0が下）

    def ell(cx, cy, rx, ry, rot=0.0):
        c, s_ = math.cos(rot), math.sin(rot)
        dx, dy = (x - cx) * 1.47, (y - cy)
        u, v = dx * c + dy * s_, -dx * s_ + dy * c
        return np.clip((1 - (u / rx) ** 2 - (v / ry) ** 2) * 14, 0, 1)

    def tri(p0, p1, p2):
        def e(a, b, px, py):
            return (px - a[0]) * (b[1] - a[1]) - (py - a[1]) * (b[0] - a[0])
        d0, d1, d2 = e(p0, p1, x, y), e(p1, p2, x, y), e(p2, p0, x, y)
        return ((d0 >= 0) & (d1 >= 0) & (d2 >= 0) | (d0 <= 0) & (d1 <= 0) & (d2 <= 0)).astype(np.float32)

    top = np.array([0.33, 0.16, 0.50], np.float32)
    bot = np.array([0.99, 0.54, 0.62], np.float32)
    rgb = top[None, None, :] * y[..., None] + bot[None, None, :] * (1 - y[..., None])
    rgb = rgb * (1 - 0.12 * ((yy % 6) < 1)[..., None])           # 走査線
    ink = np.array([0.03, 0.04, 0.05], np.float32)
    white = np.array([0.93, 0.93, 0.95], np.float32)

    def paint(mask, col):
        nonlocal rgb
        rgb = rgb * (1 - mask[..., None]) + np.array(col, np.float32) * mask[..., None]

    body = ell(0.44, 0.42, 0.30, 0.15, 0.08)
    head = ell(0.76, 0.5, 0.11, 0.10)
    tail = ell(0.15, 0.34, 0.13, 0.04, -0.7)
    ears = np.maximum(tri((0.70, 0.56), (0.72, 0.72), (0.78, 0.59)), tri((0.80, 0.58), (0.86, 0.72), (0.86, 0.52)))
    paws = np.maximum(ell(0.60, 0.26, 0.07, 0.035, 0.3), ell(0.30, 0.27, 0.07, 0.035, -0.2))
    paint(np.maximum(np.maximum(body, head), np.maximum(np.maximum(tail, paws), ears)), white)
    paint(ell(0.38, 0.47, 0.13, 0.08, 0.2) * body, ink)               # 背中のぶち
    paint(ell(0.80, 0.56, 0.05, 0.06) * head, ink)                    # 顔のぶち
    paint(tail * (x < 0.14), ink)
    paint(ell(0.83, 0.50, 0.012, 0.012), (0.2, 1.0, 0.9))             # 目
    paint(ell(0.74, 0.50, 0.012, 0.012), (0.2, 1.0, 0.9))
    return to_image("PrintCat", rgb.astype(np.float32))


def make_materials():
    face, glow = make_face_images()
    mats = {
        "skin": principled("Skin", SKIN_COLOR, 0.45, sss=0.25),
        "face": face_material(face, glow),
        "hair": hair_material(),
        "hoodie": principled("Hoodie", INK, 0.75, spec=0.3),
        "shirt": principled("Shirt", (0.012, 0.014, 0.016, 1), 0.8, spec=0.3),
        "skirt": image_material("Skirt", make_plaid_image(), 0.7),
        "rib": principled("Rib", (0.006, 0.02, 0.024, 1), 0.85, spec=0.3),
        "sock": principled("Sock", (0.01, 0.011, 0.012, 1), 0.85, spec=0.3),
        "boot": principled("Boot", BOOT_COLOR, 0.4, coat=0.3),
        "sole": principled("Sole", (0.05, 0.055, 0.06, 1), 0.7),
        "glow": glow_material("Glow", TEAL, GLOW),
        "metal": principled("Metal", (0.8, 0.82, 0.85, 1), 0.25, metallic=1.0),
        "choker": principled("Choker", (0.01, 0.01, 0.012, 1), 0.35, coat=0.4),
        "print": principled("Print", PINK, 0.6),
        "printbg": image_material("PrintBG", make_cat_image(), 0.6),
        "printcat": principled("PrintCat", (0.85, 0.85, 0.88, 1), 0.7),
        "base": principled("Base", (0.92, 0.92, 0.94, 1), 0.3, coat=0.3),
        "backdrop": principled("Backdrop", BACKDROP_COLOR, 0.9, spec=0.2),
        "pack": principled("Pack", (0.025, 0.032, 0.036, 1), 0.6),
    }
    add_noise_bump(mats["hoodie"], 800.0, 0.05)
    add_noise_bump(mats["rib"], 900.0, 0.1, stretch=(1, 1, 0.05))
    return mats


# ---------------------------------------------------------------
# 頭（顔の造形）：頭のローカル単位で作り、HeadRoot の拡大で m に合わせる
# ---------------------------------------------------------------
def build_head(mats, head):
    prims = [
        ("ell", (0, 0.01, 0.03), (0.30, 0.325, 0.335)),         # 頭蓋
        ("ell", (0, -0.03, -0.11), (0.215, 0.22, 0.17)),       # あご（幅広く・短く）
        ("ell", (0.125, -0.09, -0.135), (0.15, 0.15, 0.125)),   # 頬（大きくふっくら）
        ("ell", (-0.125, -0.09, -0.135), (0.15, 0.15, 0.125)),
        ("cap", (0, 0.03, -0.12), (0, 0.06, -0.42), 0.085, 0.09),  # 首の付け根
        ("ell", (0.285, 0.02, -0.05), (0.03, 0.06, 0.08)),      # 耳
        ("ell", (-0.285, 0.02, -0.05), (0.03, 0.06, 0.08)),
    ]
    ob = blob("Head", prims, mats["face"], head, voxel=0.004, smooth=30, factor=0.9)
    me = ob.data
    s = EYE_SIZE
    for v in me.vertices:
        x, y, z = v.co
        # あごのライン：下へ行くほど幅を絞る
        pinch = smoothstep(-0.16, -0.31, z) * smoothstep(0.08, -0.12, y)
        v.co.x = x * (1 - FACE_PINCH * pinch)
        v.co.y = y + 0.015 * pinch * smoothstep(-0.15, -0.25, y)
        x, y, z = v.co
        if y > 0.02:
            continue
        front = smoothstep(0.02, -0.15, y)
        dy = 0.0
        for side in (-1, 1):
            lx = (x - side * EYE_X) * side
            # 目のまわりはほんの少しだけ平らに（くぼませない）
            dy += 0.005 * math.exp(-(lx / 0.08) ** 2 - ((z - EYE_Z) / 0.07) ** 2)
            # 頬のふくらみ
            dy -= 0.012 * math.exp(-((x - side * 0.14) / 0.07) ** 2 - ((z + 0.17) / 0.05) ** 2)
        # 鼻：小さくとがらせる
        nz = z + 0.165
        sig = 0.03 if nz > 0 else 0.012
        dy -= 0.014 * math.exp(-(x / 0.013) ** 2 - (nz / sig) ** 2)
        # 口元
        dy += 0.004 * math.exp(-(x / 0.03) ** 2 - ((z + 0.225) / 0.012) ** 2)
        v.co.y += dy * front
    uv = me.uv_layers.new(name="UVMap")
    for loop in me.loops:
        co = me.vertices[loop.vertex_index].co
        if co.y < -0.06:
            u = 0.5 + co.x / (2 * FACE_SPAN)
            w = 0.5 + (co.z - FACE_ZC) / (2 * FACE_SPAN)
        else:
            u, w = -1.0, -1.0
        uv.data[loop.index].uv = (u, w)
    # ピアス（フープ）
    for side in (-1, 1):
        c0 = Vector((side * 0.29, 0.0, -0.2))
        hoop = [c0 + Vector((0, 0.05 * math.sin(math.tau * k / 32), 0.05 * math.cos(math.tau * k / 32)))
                for k in range(33)]
        tube("Earring", hoop, 0.007, mats["metal"], head, K=8, caps=False)
        tube("EarPost", [Vector((side * 0.29, 0.0, -0.11)), Vector((side * 0.29, 0.0, -0.15))],
             0.006, mats["metal"], head, K=8)
    return ob


# ---------------------------------------------------------------
# 髪
# ---------------------------------------------------------------
HAIR_C = Vector((0, 0.01, 0.03))


def sph(az, el, r):
    """前（-Y）を 0°、右（+X）を +90° とする角度で、頭の中心からの点"""
    a, e = math.radians(az), math.radians(el)
    return HAIR_C + Vector((math.sin(a) * math.cos(e) * r,
                            -math.cos(a) * math.cos(e) * r,
                            math.sin(e) * r))


def lock(name, pts, width, thick, mat, parent, K=32, bend=0.22, taper=0.45, tip=0.0,
         grooves=2, curl=None):
    """毛束：薄い三日月形の断面を pts に沿って掃引する。
    外側の面に grooves 本の V 溝を入れ、両端は薄く尖らせる。tip=0 で毛先が尖る"""
    bm = bmesh.new()
    n = len(pts)
    gpos = [(-0.55 + 1.1 * (g + 0.5) / grooves) if grooves > 0 else 9 for g in range(max(grooves, 1))]
    rings = []
    for i, p in enumerate(pts):
        t = i / (n - 1)
        T = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        out = (p - HAIR_C).normalized()
        B = T.cross(out).normalized()
        N = B.cross(T).normalized()
        f = 1.0 - (1.0 - tip) * smoothstep(taper, 1.0, t) ** 1.1
        w = width * f
        th = thick * (1.0 - 0.45 * t) * (0.35 + 0.65 * f)
        if i == n - 1 and tip <= 0:
            rings.append([bm.verts.new(p)])
            continue
        ring = []
        for k in range(K):
            a = math.tau * k / K
            u, s_ = math.cos(a), math.sin(a)
            sy = math.copysign(abs(s_) ** 0.75, s_) * th / 2
            if s_ > 0 and grooves > 0:     # 外側の面だけに溝
                g = sum(math.exp(-((u - gp) / 0.09) ** 2) for gp in gpos)
                sy -= HAIR_GROOVE * th * g * s_
            sy -= bend * w * u * u            # 両端を頭側へ反らせて三日月形に
            ring.append(bm.verts.new(p + B * (u * w / 2) + N * sy))
        rings.append(ring)
    for ra, rb in zip(rings[:-1], rings[1:]):
        for k in range(K):
            j = (k + 1) % K
            if len(rb) == 1:
                bm.faces.new((ra[k], ra[j], rb[0]))
            else:
                bm.faces.new((ra[k], ra[j], rb[j], rb[k]))
    bm.faces.new(list(reversed(rings[0])))
    if len(rings[-1]) > 1:
        bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = mesh_from_bm(name, bm, mat, parent)
    subsurf(ob, 1, 2)
    return ob


def path(az0, el0, az1, el1, r0, r1, n=18, bulge=0.0, flick=0.0, swing=0.0, flick_az=0.0):
    """球面上の毛の通り道。bulge でふくらみ、flick で毛先を内(-)/外(+)へ、
    swing で左右にS字、flick_az で毛先だけ横へはねる"""
    pts = []
    for i in range(n):
        t = i / (n - 1)
        az = az0 + (az1 - az0) * t + swing * math.sin(math.tau * 0.75 * t) + flick_az * t ** 3
        el = el0 + (el1 - el0) * t
        r = r0 + (r1 - r0) * t + bulge * math.sin(t * math.pi) + flick * t ** 4
        pts.append(sph(az, el, r))
    return pts


def build_hair(mats, head):
    hm = mats["hair"]
    rnd = random.Random(7)
    # 頭頂のキャップ（毛束のすき間から見える下地）
    bm = bmesh.new()
    m = Matrix.Translation(HAIR_C) @ Matrix.Diagonal((0.345, 0.36, 0.37, 1.0))
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0, matrix=m)
    kill = []
    for f in bm.faces:
        c = f.calc_center_median() - HAIR_C
        if (c.y < -0.12 and c.z < 0.16) or c.z < -0.2 or (c.z < -0.0 and c.y < 0.05):
            kill.append(f)
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    cap = mesh_from_bm("HairCap", bm, hm, head)
    solidify(cap, 0.02)
    subsurf(cap, 1, 2)

    i = 0
    # 前髪：ぱっつん。毛先は丸く切りそろえ、房の間に細い溝を入れる
    for layer, (n_b, span, r0, wid) in enumerate(((11, 62, 0.362, 0.125), (8, 54, 0.376, 0.10))):
        for k in range(n_b):
            az = -span + k * 2 * span / (n_b - 1)
            el_end = 6 - 5 * (abs(az) / 62) ** 2 + rnd.uniform(-0.8, 0.8) + (2.5 if layer else 0)
            pts = path(az * 0.55, 68, az * 1.02, el_end, r0, r0 + 0.022, bulge=0.014, flick=-0.006)
            lock("Bang%d" % i, pts, wid * rnd.uniform(0.95, 1.05), 0.036, hm, head,
                 taper=0.88, tip=0.55, grooves=2, bend=0.15)
            i += 1
    # 触角のような細い毛：前髪の上から目の横へS字に流す
    if HAIR_FLYAWAY:
        for side in (-1, 1):
            pts = path(side * 22, 62, side * 58, -6, 0.39, 0.40, bulge=0.03, swing=side * 6)
            lock("Fly%d" % i, pts, 0.035, 0.016, hm, head, taper=0.35, grooves=0, bend=0.1)
            i += 1
    # 横の髪：耳の前をあごの高さまで。毛先は内へ巻いて尖る
    for side in (-1, 1):
        for az0, az1, el1, w, sw in [(68, 62, -46, 0.10, 3), (78, 74, -56, 0.12, -2),
                                      (90, 88, -50, 0.13, 3), (102, 102, -54, 0.15, -3)]:
            pts = path(side * az0 * 0.85, 45, side * az1, el1, 0.36, 0.38, bulge=0.085,
                       flick=-0.025, swing=side * sw, flick_az=-side * 6)
            lock("Side%d" % i, pts, w, 0.042, hm, head, taper=0.65, tip=0.0, grooves=2)
            i += 1
        if HAIR_FLYAWAY:   # 頬にかかる遊び毛
            pts = path(side * 50, 30, side * 60, -40, 0.37, 0.37, bulge=0.06, swing=side * 9,
                       flick_az=-side * 10)
            lock("FlySide%d" % i, pts, 0.04, 0.018, hm, head, taper=0.3, grooves=0, bend=0.1)
            i += 1
    # 後ろ髪：あごの高さのボブ。内側の層と外側の層、毛先は尖らせて内へ巻く
    for layer, (n_k, r0, wid, el_lo) in enumerate(((10, 0.35, 0.22, -50), (15, 0.365, 0.17, -56))):
        for k in range(n_k):
            az = 105 + k * 150 / (n_k - 1)
            root = 180 + (az - 180) * 0.88
            el1 = el_lo + (4 if k % 2 else -2) + rnd.uniform(-2, 2)
            pts = path(root, 58, az, el1, r0, r0 + 0.02, bulge=0.075, flick=-0.03,
                       swing=rnd.uniform(-3, 3), flick_az=(az - 180) * 0.08)
            lock("Back%d" % i, pts, wid * rnd.uniform(0.9, 1.1), 0.06 if layer == 0 else 0.048,
                 hm, head, taper=0.55, tip=0.0, grooves=3 if layer == 0 else 2)
            i += 1
    # 頭頂のつむじから広がる毛：上から見た毛流れを作る
    for k in range(12):
        az = 100 + k * 160 / 11
        pts = path(180, 82, az, 50, 0.365, 0.38, n=12, bulge=0.012)
        lock("Crown%d" % i, pts, 0.15, 0.03, hm, head, taper=0.7, tip=0.3, grooves=2)
        i += 1
    # お団子：球に、らせんの毛束を巻く
    for side in (-1, 1):
        c = sph(side * 40, 58, 0.45)
        bun = blob("Bun", [("ell", tuple(c), (0.12, 0.12, 0.11))], hm, head, voxel=0.006, smooth=4)
        outv = (c - HAIR_C).normalized()
        e1 = outv.cross(Vector((0, 1, 0))).normalized()
        e2 = outv.cross(e1).normalized()
        for j in range(3):
            pts = []
            for q in range(24):
                t = q / 23
                a = math.tau * (1.2 * t) + j * math.tau / 3
                rr = 0.12 * (0.98 - 0.6 * t)
                h = 0.015 + 0.075 * t
                pts.append(c + (e1 * math.cos(a) + e2 * math.sin(a)) * rr + outv * h)
            lock("BunSwirl%d" % i, pts, 0.075, 0.032, hm, head, taper=0.6, grooves=2, bend=0.3)
            i += 1
        # 団子の付け根
        pts = [sph(side * 30, 45, 0.36), sph(side * 36, 52, 0.40), c - outv * 0.03]
        lock("BunRoot%d" % i, polyline(pts, 10), 0.12, 0.04, hm, head, taper=0.7, tip=0.3)
        i += 1


# ---------------------------------------------------------------
# 体（6頭身の気をつけポーズ）
# ---------------------------------------------------------------
SH = 0.15                       # 肩の関節の横位置
def arm_points(s):
    sh = Vector((s * SH, 0.005, 1.255))
    el = Vector((s * 0.205, 0.02, 1.03))
    wr = Vector((s * 0.24, 0.0, 0.815))
    return sh, el, wr


def build_body(mats):
    skin = [("cap", (0, 0.0, 1.22), (0, 0.006, 1.38), 0.03, 0.028)]   # 首
    for s in (-1, 1):
        sh, el, wr = arm_points(s)
        d = (wr - el).normalized()
        hand = wr + d * 0.055
        side = Vector((s, 0, 0)).cross(d).normalized()
        skin += [
            ("cap", tuple(sh), tuple(el), 0.032, 0.026),
            ("cap", tuple(el), tuple(wr), 0.026, 0.019),
            ("ell", tuple(hand), (0.014, 0.028, 0.052), tuple(Vector((0, 0, 1)).rotation_difference(d).to_euler())),
            ("cap", tuple(wr + d * 0.02 - Vector((0, 0.02, 0))), tuple(wr + d * 0.06 - Vector((0, 0.03, 0))), 0.01, 0.008),  # 親指
            # 脚
            ("cap", (s * 0.075, 0.01, 0.86), (s * 0.08, 0.0, 0.46), 0.072, 0.045),
            ("cap", (s * 0.08, 0.0, 0.46), (s * 0.08, 0.012, 0.1), 0.044, 0.03),
            ("ell", (s * 0.08, 0.022, 0.33), (0.044, 0.048, 0.085)),   # ふくらはぎ
            ("ell", (s * 0.08, -0.01, 0.47), (0.046, 0.046, 0.05)),    # ひざ
        ]
    blob("Skin", skin, mats["skin"], smooth=10)
    # ペチコート（スカートの中の腰まわり）
    blob("Hips", [("ell", (0, 0.015, 0.88), (0.14, 0.1, 0.1))], mats["shirt"], smooth=6)


def build_shirt(mats):
    shirt = [
        ("ell", (0, 0.005, 1.15), (0.118, 0.085, 0.1)),    # 胸
        ("ell", (0, 0.01, 1.0), (0.098, 0.072, 0.1)),      # 腰
        ("ell", (0, 0.0, 1.235), (0.12, 0.072, 0.05)),     # 肩の上
        ("ell", (0, 0.012, 0.93), (0.125, 0.09, 0.06)),    # 骨盤
    ]
    for s in (-1, 1):
        shirt += [("ell", (s * 0.125, 0.0, 1.235), (0.05, 0.05, 0.05))]
    blob("Shirt", shirt, mats["shirt"], smooth=10)
    # 胸のプリント（パネル＋文字）
    pr = empty("ShirtPrint", (0, -0.089, 1.13), (math.radians(90) - 0.08, 0, 0))
    def plate(name, w, h, mat, z=0.0, dz=0.0):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for l in f.loops:
                l[uv].uv = (l.vert.co.x + 0.5, l.vert.co.y + 0.5)
        for v in bm.verts:
            v.co.x *= w
            v.co.y *= h
            v.co.y += z
            v.co.z += dz
        return mesh_from_bm(name, bm, mat, pr)
    plate("PrintFrame", 0.1, 0.1, mats["print"], 0.0, 0.0005)
    plate("PrintImage", 0.088, 0.06, mats["printbg"], 0.0, 0.0016)
    for txt, y, size in (("CYBER CAT", 0.039, 0.013), ("CYBER CAT 21", -0.04, 0.009)):
        cu = bpy.data.curves.new("PrintText", "FONT")
        cu.body = txt
        cu.size = size
        cu.align_x = "CENTER"
        cu.align_y = "CENTER"
        cu.extrude = 0.0002
        ob = link_obj(bpy.data.objects.new("PrintText", cu), pr)
        ob.location = (0, y, 0.0015)
        cu.materials.append(mats["print"] if y > 0 else mats["printcat"])
    # プリントの裏は黒パネル（文字の背景）
    plate("PrintBand", 0.1, 0.022, mats["shirt"], 0.039, 0.001)
    plate("PrintBand2", 0.1, 0.016, mats["shirt"], -0.04, 0.001)


def ring_shape(z):
    """パーカーの胴の断面（半径x, 半径y, 前のあきの角度）"""
    keys = [  # z, rx, ry, 前あき(度)
        (0.84, 0.19, 0.165, 24), (0.95, 0.175, 0.148, 25), (1.05, 0.162, 0.128, 27),
        (1.15, 0.165, 0.122, 30), (1.22, 0.17, 0.11, 36), (1.27, 0.15, 0.095, 42),
        (1.3, 0.1, 0.075, 50), (1.315, 0.06, 0.06, 60)]
    for a, b in zip(keys[:-1], keys[1:]):
        if a[0] <= z <= b[0]:
            t = (z - a[0]) / (b[0] - a[0])
            t = t * t * (3 - 2 * t)
            return [a[i] + (b[i] - a[i]) * t for i in range(1, 4)]
    return keys[-1][1:] if z > keys[-1][0] else keys[0][1:]


def hoodie_point(z, th):
    rx, ry, _ = ring_shape(z)
    return Vector((rx * math.sin(th), 0.005 - ry * math.cos(th), z))


def build_hoodie(mats):
    """前あきの胴（パラメトリック面）＋袖（パイプ）＋リブ＋フード＋発光ライン"""
    nz, na = 40, 72
    z0, z1 = 0.86, 1.315
    bm = bmesh.new()
    grid = []
    for j in range(nz + 1):
        z = z0 + (z1 - z0) * j / nz
        gap = math.radians(ring_shape(z)[2])
        row = []
        for i in range(na + 1):
            th = gap + (math.tau - 2 * gap) * i / na
            p = hoodie_point(z, th)
            # ゆったりしたしわ
            p += Vector((math.sin(th), -math.cos(th), 0)) * 0.004 * math.sin(th * 7 + z * 40)
            row.append(bm.verts.new(p))
        grid.append(row)
    for j in range(nz):
        for i in range(na):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    body = mesh_from_bm("Hoodie", bm, mats["hoodie"])
    solidify(body, 0.008, 0.0)
    subsurf(body, 1, 2)

    # すそのリブ
    for side in (-1, 1):
        gap = math.radians(ring_shape(z0)[2])
        pts = [hoodie_point(z0 - 0.015, gap + (math.pi - gap) * k / 24) for k in range(25)] if side > 0 else \
              [hoodie_point(z0 - 0.015, -gap - (math.pi - gap) * k / 24) for k in range(25)]
        tube("HemRib", pts, 0.02, mats["rib"], rfunc=lambda t: 1.0)
    # 前の縁の発光ライン
    for side in (-1, 1):
        pts = []
        for k in range(30):
            z = z0 + (z1 - 0.01 - z0) * k / 29
            gap = math.radians(ring_shape(z)[2])
            p = hoodie_point(z, side * gap)
            pts.append(p + Vector((0, -0.006, 0)))
        tube("FrontGlow", pts, 0.003, mats["glow"], K=8)
        # ひも
        top = hoodie_point(1.27, side * math.radians(40)) + Vector((-side * 0.01, -0.01, 0))
        cord = [top, top + Vector((side * 0.002, -0.004, -0.06)), top + Vector((side * 0.004, -0.006, -0.13))]
        tube("Cord", polyline(cord, 10), 0.003, mats["rib"], K=8)
        tube("CordTip", [cord[-1], cord[-1] + Vector((0, 0, -0.022))], 0.0045, mats["metal"], K=8)
        # ポケットのライン
        pk = [hoodie_point(0.92, side * math.radians(55)), hoodie_point(1.0, side * math.radians(48))]
        tube("Pocket", [p + Vector((0, -0.004, 0)) for p in pk], 0.0025, mats["rib"], K=8)

    # 袖：太めのパイプ。ひじにしわ、手首にリブ
    for s in (-1, 1):
        sh, el, wr = arm_points(s)
        d = (wr - el).normalized()
        start = sh + Vector((-s * 0.065, 0, 0.0))
        cuff0 = wr - d * 0.055
        pts = polyline([start, sh + Vector((s * 0.02, 0, -0.02)), el, cuff0], 28)
        tube("Sleeve", pts, 0.052, mats["hoodie"], caps=True,
             rfunc=lambda t: 0.95 + 0.12 * math.sin(t * math.pi) + 0.03 * math.sin(t * 40))
        cuff = [cuff0 - d * 0.01, wr - d * 0.005]
        tube("Cuff", cuff, 0.033, mats["rib"], K=24)
        # 袖の発光ライン（外側）
        outv = Vector((s, 0.0, 0.0))
        line = [p + outv.normalized() * 0.055 for p in pts[3:-2]]
        tube("SleeveGlow", line, 0.0028, mats["glow"], K=8)
    # フード：首の後ろに折りたたまれたかたまり
    blob("Hood", [("ell", (0, 0.085, 1.3), (0.11, 0.06, 0.07)),
                  ("ell", (0, 0.1, 1.26), (0.09, 0.05, 0.06)),
                  ("ell", (0.08, 0.04, 1.31), (0.04, 0.05, 0.04)),
                  ("ell", (-0.08, 0.04, 1.31), (0.04, 0.05, 0.04))], mats["hoodie"], smooth=8)


def build_skirt(mats):
    """チェックのプリーツスカート。UVを角度と高さで直接作る"""
    nA, nT = 192, 16
    pleats = 24
    bm = bmesh.new()
    uv_rows = []
    grid = []
    for j in range(nT + 1):
        t = j / nT
        row = []
        for i in range(nA):
            th = math.tau * i / nA
            rx = 0.112 + (0.215 - 0.112) * t ** 0.85
            ry = 0.085 + (0.18 - 0.085) * t ** 0.85
            tri = abs(((th / math.tau * pleats) % 1.0) - 0.5) * 2   # 0〜1 のジグザグ
            k = 0.004 + 0.02 * t
            z = 0.985 - 0.285 * t
            row.append(bm.verts.new(((rx + k * tri) * math.sin(th), 0.012 - (ry + k * tri) * math.cos(th), z)))
        grid.append(row)
    faces = []
    for j in range(nT):
        for i in range(nA):
            k = (i + 1) % nA
            f = bm.faces.new((grid[j][i], grid[j][k], grid[j + 1][k], grid[j + 1][i]))
            faces.append((f, i, j))
    uvl = bm.loops.layers.uv.new("UVMap")
    for f, i, j in faces:
        for loop, (ii, jj) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
            loop[uvl].uv = (ii / nA * 11.0, -jj / nT * 1.8)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    sk = mesh_from_bm("Skirt", bm, mats["skirt"])
    solidify(sk, 0.005, 0.0)
    subsurf(sk, 1, 1)
    # ウエストのベルト部分
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=64, radius1=1.0, radius2=1.0, depth=0.03)
    wb = mesh_from_bm("Waistband", bm, mats["skirt"])
    wb.scale = (0.113, 0.087, 1.0)
    wb.location = (0, 0.012, 0.985)
    solidify(wb, 0.006, 0.0)


def build_legwear(mats):
    for s in (-1, 1):
        x = s * 0.08
        # ソックス
        blob("Sock", [("cap", (x, 0.012, 0.1), (x, 0.012, 0.27), 0.034, 0.042)], mats["sock"], smooth=4)
        # 厚底ブーツ
        boot = [
            ("cap", (x, 0.012, 0.07), (x, 0.012, 0.19), 0.05, 0.048),       # 筒
            ("ell", (x, -0.045, 0.06), (0.05, 0.105, 0.05)),                 # 甲
            ("ell", (x, -0.11, 0.055), (0.045, 0.045, 0.04)),                # つま先
        ]
        blob("Boot", boot, mats["boot"], smooth=6)
        blob("Sole", [("ell", (x, -0.035, 0.024), (0.058, 0.124, 0.024)), ("ell", (x, -0.035, 0.012), (0.056, 0.12, 0.012))], mats["sole"], smooth=4,
             voxel=0.004)
        # ソールの発光ライン
        pts = []
        for k in range(49):
            a = math.tau * k / 48
            pts.append(Vector((x + 0.057 * math.sin(a), -0.035 - 0.12 * math.cos(a), 0.028)))
        tube("SoleGlow", pts, 0.0025, mats["glow"], K=8, caps=False)
        # 筒の前のパネル
        blob("BootPanel", [("ell", (x, -0.044, 0.15), (0.016, 0.006, 0.012))], mats["glow"], smooth=1,
             voxel=0.002)
        # 靴ひも（横線）
        for k in range(4):
            z = 0.085 + k * 0.024
            pts = [Vector((x - 0.025, -0.04 - 0.012 * (3 - k) / 3, z)),
                   Vector((x + 0.025, -0.04 - 0.012 * (3 - k) / 3, z + 0.004))]
            tube("Lace", pts, 0.003, mats["sole"], K=6)


def build_accessories(mats):
    # チョーカー
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=48, radius1=0.032, radius2=0.031, depth=0.014)
    ch = mesh_from_bm("Choker", bm, mats["choker"])
    ch.location = (0, 0.004, 1.315)
    solidify(ch, 0.003, 1.0)
    subsurf(ch, 1, 2)
    # ペンダント
    tube("Bail", [Vector((0, -0.03, 1.31)), Vector((0, -0.032, 1.298))], 0.0025, mats["metal"], K=8)
    blob("Pendant", [("ell", (0, -0.033, 1.287), (0.009, 0.004, 0.012), (0, 0.3, 0))],
         mats["metal"], voxel=0.0012, smooth=2)
    if SHOW_BACKPACK:
        pm = mats["pack"]

        def rbox(name, c, size, rot=0.0, r=0.02):
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            for v in bm.verts:
                v.co.x *= size[0]
                v.co.y *= size[1]
                v.co.z *= size[2]
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=r, segments=3, affect="EDGES")
            bmesh.ops.transform(bm, matrix=Matrix.Translation(c) @ Matrix.Rotation(rot, 4, "X"), verts=bm.verts)
            ob = mesh_from_bm(name, bm, pm)
            subsurf(ob, 1, 2)
            return ob

        rbox("Backpack", Vector((0, 0.165, 1.085)), (0.2, 0.1, 0.27), r=0.03)
        rbox("BackpackLid", Vector((0, 0.172, 1.2)), (0.205, 0.105, 0.075), r=0.025)
        rbox("BackpackPocket", Vector((0, 0.228, 1.0)), (0.15, 0.045, 0.13), r=0.015)
        for sx in (-1, 1):                  # 肩ひも
            pts = polyline([(sx * 0.07, 0.17, 1.2), (sx * 0.085, 0.085, 1.29), (sx * 0.1, -0.02, 1.272),
                            (sx * 0.1, -0.078, 1.17), (sx * 0.095, -0.082, 1.06)], 30)
            tube("Strap", pts, 0.011, pm, K=12)
        # アンテナ：リュックの上から、頭より高くのびる
        pts = polyline([(0.06, 0.19, 1.235), (0.065, 0.205, 1.4), (0.07, 0.2, 1.62)], 24)
        tube("Antenna", pts, 0.0035, pm, K=8)
        blob("AntennaTip", [("ell", (0.07, 0.2, 1.625), (0.007, 0.007, 0.007))], pm, voxel=0.0015, smooth=1)


def build_stage(mats):
    prof = [(0, 0.0), (0.33, 0.0), (0.345, -0.004), (0.35, -0.012), (0.35, -0.026),
            (0.345, -0.03), (0, -0.03)]
    lathe("Base", prof, mats["base"], n=128)
    bm = bmesh.new()
    prof = []
    for i in range(33):
        t = i / 32
        if t < 0.5:
            y, z = -10 + t * 2 * 12, -0.03
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 2 + math.sin(a) * 2.5, -0.03 + 2.5 - math.cos(a) * 2.5
        prof.append((y, z))
    prof.append((4.5, 10))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-12, 12)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    ob = mesh_from_bm("Backdrop", bm, mats["backdrop"])
    ob.rotation_euler = (0, 0, math.radians(-10))


# ---------------------------------------------------------------
# ライト・カメラ・レンダー
# ---------------------------------------------------------------
TARGET_LOC = (0.0, 0.0, 0.8)
CAM_LOC = (0.9, -3.4, 1.2)


def build_lights_camera():
    def area(name, loc, energy, size, color=(1, 1, 1), aim=(0, 0, 0.9), size_y=None):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.shape = "RECTANGLE"
        ld.size = size
        ld.size_y = size_y or size
        ld.color = color
        lo = link_obj(bpy.data.objects.new(name, ld))
        lo.location = loc
        lo.visible_camera = False
        d = Vector(aim) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-2.2, -2.6, 2.6), 260, 2.5, (1.0, 0.97, 0.95))
    area("Fill", (2.6, -2.2, 1.0), 90, 3.0, (0.95, 0.97, 1.0))
    area("Rim", (1.6, 2.2, 2.0), 160, 0.8, (0.85, 1.0, 0.98), size_y=3.0)
    area("RimL", (-1.8, 2.0, 1.6), 120, 0.8, (1.0, 0.95, 0.97), size_y=3.0)
    area("Top", (0.0, -0.3, 3.2), 60, 1.5)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = TARGET_LOC
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 60
    cd.dof.use_dof = True
    cd.dof.focus_object = empty("Focus", (0, -0.1, 1.35))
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
        cam.parent = pivot
        sc = bpy.context.scene
        sc.frame_start, sc.frame_end = 1, 120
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
    sc.view_settings.exposure = EXPOSURE
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.9, 0.92, 0.95, 1)
    bg.inputs["Strength"].default_value = 0.3


def render_turnaround(out, size=(600, 1100), samples=48):
    """正面・横・後ろを正投影で撮って、横に並べた1枚にする"""
    import numpy as np
    sc = bpy.context.scene
    cam = sc.camera
    cam.constraints.clear()
    cam.parent = None
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 1.75
    for ob in bpy.data.objects:   # 後ろからも撮れるようにホリゾントを隠す
        if ob.name.startswith("Backdrop"):
            ob.hide_render = True
    cam.data.dof.use_dof = False
    sc.render.resolution_x, sc.render.resolution_y = size
    sc.cycles.samples = samples
    views = [((0, -6, 0.82), (math.radians(90), 0, 0)),
             ((6, 0, 0.82), (math.radians(90), 0, math.radians(90))),
             ((0, 6, 0.82), (math.radians(90), 0, math.radians(180)))]
    tiles = []
    for k, (loc, rot) in enumerate(views):
        cam.location = loc
        cam.rotation_euler = rot
        tmp = out + ".view%d.png" % k
        sc.render.filepath = tmp
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(tmp)
        a = np.array(img.pixels[:], np.float32).reshape(size[1], size[0], 4)
        tiles.append(a)
        bpy.data.images.remove(img)
        import os
        os.remove(tmp)
    full = np.concatenate(tiles, axis=1)
    res = bpy.data.images.new("Turnaround", size[0] * 3, size[1], alpha=True)
    res.pixels.foreach_set(full.ravel())
    res.filepath_raw = out
    res.file_format = "PNG"
    res.save()
    print("Rendered:", out)


# ---------------------------------------------------------------
# ---------------------------------------------------------------
# スカルプト用 .blend の書き出し
# ---------------------------------------------------------------
SCULPT_GROUPS = [
    ("Skin", ("Skin", "Head", "Hips")),
    ("Hair_Front", ("Bang", "Fly")),
    ("Hair_Side", ("Side", "FlySide")),
    ("Hair_Back", ("Back", "Crown", "HairCap")),
    ("Hair_Buns", ("Bun", "BunRoot", "BunSwirl")),
    ("Hoodie", ("Hoodie", "Hood", "Cord", "CordTip", "Cuff", "HemRib", "Pocket", "Sleeve",
                "SleeveGlow", "FrontGlow")),
    ("Shirt", ("Shirt", "PrintBand", "PrintCat", "PrintFrame", "PrintImage")),
    ("Skirt", ("Skirt", "Waistband")),
    ("Legwear", ("Sock",)),
    ("Boots", ("Boot", "BootPanel", "Sole", "SoleGlow", "Lace")),
    ("Accessories", ("Choker", "Pendant", "Bail", "Earring", "EarPost", "Backpack", "BackpackLid", "BackpackPocket", "Strap", "Antenna", "AntennaTip")),
]


def export_sculpt_blend(path):
    """パーツごとに1オブジェクトにまとめ、変形・モディファイアを適用して .blend に保存する。
    スカルプトモードでそのまま触れるように、親子関係とスケールを解消しておく"""
    import re
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    groups = {}
    for ob in meshes:
        base = re.sub(r"[\d\.]+$", "", ob.name)
        for gname, prefixes in SCULPT_GROUPS:
            if base in prefixes:
                groups.setdefault(gname, []).append(ob)
                break
        else:
            print("  (対象外)", ob.name)     # 台座など
            ob.hide_set(True)
    for ob in meshes:
        if ob.modifiers:
            apply_modifiers(ob)
    for ob in meshes:                   # ワールド位置に焼き込み、親を外す
        mw = ob.matrix_world.copy()
        ob.data.transform(mw)
        ob.parent = None
        ob.matrix_world = Matrix.Identity(4)
    sculpt = bpy.data.collections.new("Sculpt")
    bpy.context.scene.collection.children.link(sculpt)
    for gname, obs in groups.items():
        with bpy.context.temp_override(active_object=obs[0], selected_editable_objects=obs,
                                       selected_objects=obs, object=obs[0]):
            bpy.ops.object.join()
        joined = obs[0]
        joined.name = gname
        joined.data.name = gname
        for c in list(joined.users_collection):
            c.objects.unlink(joined)
        sculpt.objects.link(joined)
        for p_ in joined.data.polygons:
            p_.use_smooth = True
    for img in bpy.data.images:
        if img.type == "IMAGE" and img.size[0] and not img.filepath and not img.packed_file:
            img.pack()
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
    for gname, obs in groups.items():
        o = bpy.data.objects[gname]
        print("  %-12s %7d verts" % (gname, len(o.data.vertices)))
    print("Saved:", path)


def main():
    global SAMPLES, RESOLUTION
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--preview" in argv:
        SAMPLES, RESOLUTION = 24, (540, 675)

    clear_scene()
    mats = make_materials()
    head = empty("HeadRoot", HEAD_POS)
    head.scale = (HEAD_S, HEAD_S, HEAD_S)
    build_head(mats, head)
    build_hair(mats, head)
    build_body(mats)
    build_shirt(mats)
    build_hoodie(mats)
    build_skirt(mats)
    build_legwear(mats)
    build_accessories(mats)
    build_stage(mats)
    build_lights_camera()
    setup_render()

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)
    if "--turnaround" in argv:
        render_turnaround(argv[argv.index("--turnaround") + 1],
                          samples=16 if "--preview" in argv else 48)
    if "--export-blend" in argv:      # 最後に実行する（モデルを加工するため）
        export_sculpt_blend(argv[argv.index("--export-blend") + 1])


if __name__ == "__main__":
    main()
