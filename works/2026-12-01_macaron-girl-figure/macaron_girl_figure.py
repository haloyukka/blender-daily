"""
Blender制作日記 2026-12-01 : マカロン少女のフィギュア (Macaron Girl Figure)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python macaron_girl_figure.py -- --render out.png
  試しレンダリング（540x675 / 24サンプル）:
    blender --background --python macaron_girl_figure.py -- --render out.png --preview

内容:
  - マカロンをモチーフにしたオリジナルの女の子の、ぺたん座りのフィギュア
  - 体・服・靴は「プリミティブを重ねる → ボクセルRemeshで一体化 → Smoothで継ぎ目をなじませる」
  - 頭部はRemesh後に頂点を数式で彫る（目元のくぼみ・鼻筋・口元・頬のふくらみ）
  - 目・まつげ・頬の赤みは、Pythonで描いたテクスチャを正面から投影（フィギュアのタンポ印刷の考え方）
  - 髪は毛束ごとにレンズ断面を掃引し、先端をとがらせる。根元から毛先へピンク→ラベンダーのグラデーション
  - 手にマカロン、髪にマカロンの髪飾り、台座にもマカロン
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import sys
from mathutils import Vector, Matrix, Euler

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
SKIN_COLOR = (1.0, 0.72, 0.58, 1.0)        # 肌
HAIR_ROOT = (0.96, 0.36, 0.55, 1.0)        # 髪の根元（ストロベリー）
HAIR_TIP = (0.62, 0.48, 0.95, 1.0)         # 髪の毛先（ラベンダー）
BLOUSE_COLOR = (0.97, 0.92, 0.84, 1.0)     # ブラウス（クリーム）
SKIRT_COLOR = (0.32, 0.80, 0.62, 1.0)      # スカート（ピスタチオ）
ACCENT_COLOR = (0.66, 0.52, 0.96, 1.0)     # 襟・リボン・ソックス（ラベンダー）
SHOE_COLOR = (0.96, 0.40, 0.58, 1.0)       # 靴（ピンク）
IRIS_TOP = (0.30, 0.06, 0.40)              # 瞳の上側
IRIS_BOTTOM = (1.0, 0.45, 0.62)            # 瞳の下側
BASE_COLOR = (0.96, 0.82, 0.88, 1.0)       # 台座
BACKDROP_COLOR = (0.90, 0.84, 0.88, 1.0)   # 背景のホリゾント
MACARON_COLORS = [                         # 手・髪飾り・台座のマカロン
    (0.96, 0.42, 0.58, 1.0),   # ストロベリー
    (0.45, 0.82, 0.55, 1.0),   # ピスタチオ
    (0.66, 0.50, 0.95, 1.0),   # カシス
    (1.0, 0.80, 0.35, 1.0),    # レモン
]
HEAD_TILT = -9.0     # 顔の上下（マイナスで見上げる）
HEAD_ROLL = 6.0      # 首のかしげ
HEAD_TURN = 0.0      # 顔の左右
EYE_SIZE = 1.2       # 目の大きさ（倍率）
EYE_DEPTH = 0.024    # 目のくぼみの深さ
LASH_RAISE = 0.014   # 上まつげの縁の盛り上がり
VOXEL = 0.0055       # Remeshの細かさ（小さいほど精細・重い）
RESOLUTION = (1080, 1350)                  # SNS向け 4:5
SAMPLES = 128
EXPOSURE = -0.55                           # 明るさ（パステルが白飛びしないよう控えめ）
TURNTABLE = False                          # True で120フレームの回転アニメ

HEAD_POS = (0.0, 0.03, 1.10)   # 頭の中心
HELD = (0.0, -0.345, 0.43)     # 手に持つマカロンの中心
TEX_SIZE = 1024                # 顔の印刷テクスチャ
FACE_SPAN = 0.25               # 顔テクスチャが覆う範囲（±m）
FACE_ZC = -0.06                # 顔テクスチャの中心の高さ
EYE_X, EYE_Z = 0.122, -0.045   # 目の中心（頭のローカル）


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


def eye_curves(lx, s, clip):
    """目の形（上の縁・下の縁・上まつげの太さ）。lx は目の中心からの距離で外側が +。
    テクスチャ（numpy）と顔の彫り（float）で同じ形を使う"""
    k = lx / (0.075 * s)
    top = EYE_Z + 0.058 * s - 0.018 * s * k * k
    bot = EYE_Z - 0.058 * s + 0.010 * s * k * k
    w = 0.0045 * s + 0.006 * s * clip((lx + 0.07 * s) / (0.15 * s), 0, 1) ** 1.5
    return top, bot, w


def clampf(v, a, b):
    return min(max(v, a), b)


def smoothstep(e0, e1, x):
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------
# プリミティブを重ねて Remesh で一体化する（粘土のような造形）
# ---------------------------------------------------------------
def add_ellipsoid(bm, center, radii, rot=(0, 0, 0), seg=32):
    m = (Matrix.Translation(center) @ Euler(rot).to_matrix().to_4x4()
         @ Matrix.Diagonal((radii[0], radii[1], radii[2], 1.0)))
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2,
                              radius=1.0, matrix=m)


def add_capsule(bm, p0, p1, r0, r1, seg=28):
    """p0→p1 の円すい台＋両端の球（太さの変わる手足に使う）"""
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
    rm.use_smooth_shade = True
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


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, sss=0.0, coat=0.0, spec=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    set_input(b, ["Base Color"], color)
    set_input(b, ["Roughness"], rough)
    set_input(b, ["Specular IOR Level", "Specular"], spec)
    if sss:
        set_input(b, ["Subsurface Weight", "Subsurface"], sss)
        set_input(b, ["Subsurface Radius"], (0.6, 0.25, 0.15))
        set_input(b, ["Subsurface Scale"], 0.05)
    if coat:
        set_input(b, ["Coat Weight", "Clearcoat"], coat)
        set_input(b, ["Coat Roughness", "Clearcoat Roughness"], 0.25)
    return m


def add_noise_bump(m, scale, strength, stretch=(1.0, 1.0, 1.0), coord="Object"):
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
    bp.inputs["Distance"].default_value = 0.01
    nt.links.new(tc.outputs[coord], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])


def hair_material():
    """根元→毛先のグラデーション（ワールドの高さで切り替え）＋毛流れのバンプ"""
    m = principled("Hair", HAIR_ROOT, 0.32, sss=0.15, coat=0.3)
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = HEAD_POS[2] - 0.38
    mr.inputs["From Max"].default_value = HEAD_POS[2] + 0.12
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = HAIR_TIP
    ramp.color_ramp.elements[1].color = HAIR_ROOT
    ramp.color_ramp.elements[0].position = 0.15
    ramp.color_ramp.elements[1].position = 0.75
    nt.links.new(mr.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    add_noise_bump(m, 60.0, 0.12, stretch=(1.0, 1.0, 0.08))
    return m


def face_material(img):
    """肌の上に、顔の印刷（目・まつげ・頬・口）をアルファで重ねる"""
    m = principled("Face", SKIN_COLOR, 0.42, sss=0.3)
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
    # 目の印刷はツヤを強く（クリア塗装のイメージ）
    r = math_node(nt, "MULTIPLY", tex.outputs["Alpha"], -0.28)
    r = math_node(nt, "ADD", r, 0.42)
    nt.links.new(r, b.inputs["Roughness"])
    # 印刷部分は表面下散乱を弱めて、にじまないように
    s = math_node(nt, "MULTIPLY", tex.outputs["Alpha"], -0.3)
    s = math_node(nt, "ADD", s, 0.3)
    sock = get_input(b, ["Subsurface Weight", "Subsurface"])
    if sock:
        nt.links.new(s, sock)
    # 印刷の上にクリア塗装（目にツヤの映り込みを出す）
    sock = get_input(b, ["Coat Weight", "Clearcoat"])
    if sock:
        nt.links.new(tex.outputs["Alpha"], sock)
        set_input(b, ["Coat Roughness", "Clearcoat Roughness"], 0.05)
    return m


def make_materials(face_img):
    mats = {
        "skin": principled("Skin", SKIN_COLOR, 0.42, sss=0.3),
        "face": face_material(face_img),
        "hair": hair_material(),
        "blouse": principled("Blouse", BLOUSE_COLOR, 0.55, sss=0.05),
        "skirt": principled("Skirt", SKIRT_COLOR, 0.5),
        "accent": principled("Accent", ACCENT_COLOR, 0.45),
        "white": principled("Trim", (0.99, 0.98, 0.97, 1.0), 0.5),
        "shoe": principled("Shoe", SHOE_COLOR, 0.25, coat=0.6),
        "sole": principled("Sole", (0.98, 0.96, 0.93, 1.0), 0.5),
        "cream": principled("Cream", (1.0, 0.97, 0.90, 1.0), 0.55, sss=0.2),
        "base": principled("Base", BASE_COLOR, 0.3, coat=0.4),
        "backdrop": principled("Backdrop", BACKDROP_COLOR, 0.9, spec=0.2),
    }
    mats["macaron"] = []
    for i, c in enumerate(MACARON_COLORS):
        mm = principled("Macaron%d" % i, c, 0.6, sss=0.1)
        add_noise_bump(mm, 300.0, 0.06)
        mats["macaron"].append(mm)
    add_noise_bump(mats["skirt"], 200.0, 0.03)
    add_noise_bump(mats["blouse"], 200.0, 0.03)
    return mats


# ---------------------------------------------------------------
# 顔の印刷テクスチャ（numpy で描く）
# ---------------------------------------------------------------
def make_face_image():
    import numpy as np
    N = TEX_SIZE
    ys, xs = np.mgrid[0:N, 0:N].astype(np.float32)
    # 画像座標 → 顔のローカル座標（x: 左右, z: 上下）
    X = (xs / (N - 1) - 0.5) * 2 * FACE_SPAN
    Z = (ys / (N - 1) - 0.5) * 2 * FACE_SPAN + FACE_ZC
    rgb = np.zeros((N, N, 3), np.float32)
    alpha = np.zeros((N, N), np.float32)
    px = 2 * FACE_SPAN / N   # 1ピクセルの大きさ（アンチエイリアス用）

    def paint(mask, color, a=1.0):
        mask = np.clip(mask, 0, 1) * a
        rgb[:] = rgb * (1 - mask[..., None]) + np.array(color, np.float32) * mask[..., None]
        alpha[:] = alpha * (1 - mask) + mask

    def ell(cx, cz, rx, rz, soft=1.5):
        d = np.sqrt(((X - cx) / rx) ** 2 + ((Z - cz) / rz) ** 2)
        return np.clip((1 - d) * min(rx, rz) / (px * soft), 0, 1)

    def band(f, width, soft=1.0):
        """f=0 の曲線に沿った帯（f は距離のつもりの関数）"""
        return np.clip((width - np.abs(f)) / (px * soft), 0, 1)

    s = EYE_SIZE
    for side in (-1, 1):
        ex, ez = side * EYE_X, EYE_Z
        lx = (X - ex) * side           # 目の外側が +
        # 白目：上が平ら気味のアーモンド
        top, bot, w = eye_curves(lx, s, np.clip)
        inside = np.clip((0.074 * s - np.abs(lx - 0.004)) / px, 0, 1)
        sclera = inside * np.clip((top - Z) / px, 0, 1) * np.clip((Z - bot) / px, 0, 1)
        paint(sclera, (0.99, 0.98, 1.0))
        # 瞳：上が濃く下が明るいグラデーション
        icx, icz, irx, irz = ex + side * 0.002, ez - 0.004 * s, 0.047 * s, 0.062 * s
        iris = ell(icx, icz, irx, irz) * sclera
        t = np.clip((Z - (icz - irz)) / (2 * irz), 0, 1)[..., None]
        col = np.array(IRIS_BOTTOM) * (1 - t) + np.array(IRIS_TOP) * t
        rgb[:] = rgb * (1 - iris[..., None]) + col * iris[..., None]
        alpha[:] = np.maximum(alpha, iris)
        # 瞳のふちと瞳孔
        ring = band(np.sqrt(((X - icx) / irx) ** 2 + ((Z - icz) / irz) ** 2) - 0.97, 0.035, 0.05) * sclera
        paint(ring, (0.25, 0.08, 0.28), 0.9)
        paint(ell(icx, icz + 0.004, 0.019 * s, 0.03 * s) * sclera, (0.22, 0.06, 0.26), 0.9)
        # 瞳の下側の明るい弧
        paint(ell(icx, icz - 0.03 * s, 0.03 * s, 0.018 * s) * iris, (1.0, 0.86, 0.88), 0.55)
        # まつげの影（上まぶた側を少し暗く）
        shade = np.clip((Z - (top - 0.018 * s)) / (0.018 * s), 0, 1) * sclera
        paint(shade, (0.55, 0.42, 0.62), 0.45)
        # ハイライト
        paint(ell(icx - side * 0.018 * s, icz + 0.026 * s, 0.014 * s, 0.017 * s) * sclera, (1, 1, 1))
        paint(ell(icx + side * 0.016 * s, icz - 0.022 * s, 0.007 * s, 0.008 * s) * sclera, (1, 1, 1))
        # 上まつげ：外側ほど太く、目尻でぴょんと跳ねる
        lash_in = np.clip((0.082 * s - np.abs(lx - 0.006)) / px, 0, 1)
        lash = band(Z - (top + w * 0.6), w) * lash_in
        paint(lash, (0.20, 0.07, 0.20))
        # 目尻のはね
        tipx = 0.078 * s
        flick = band((Z - (ez + 0.040 * s + 0.35 * (lx - tipx))), 0.006 * s * np.clip(1 - (lx - tipx) / (0.016 * s), 0, 1))
        flick *= np.clip((lx - tipx + 0.004) / px, 0, 1) * np.clip((tipx + 0.016 * s - lx) / px, 0, 1)
        paint(flick, (0.20, 0.07, 0.20))
        # 下まつげ（目尻寄りに短く）
        low = band(Z - (bot - 0.003), 0.0022 * s) * np.clip((lx - 0.025 * s) / (0.02 * s), 0, 1) \
            * np.clip((0.07 * s - lx) / px, 0, 1)
        paint(low, (0.45, 0.20, 0.35), 0.85)
        # 二重のライン
        crease = band(Z - (top + 0.026 * s - 0.004 * s * (lx / (0.07 * s)) ** 2), 0.0018) \
            * np.clip((0.05 * s - np.abs(lx - 0.012)) / (0.02 * s), 0, 1)
        paint(crease, (0.70, 0.42, 0.45), 0.6)
        # まゆげ（前髪から少し見える）
        brow = band(Z - (ez + 0.115 - 0.012 * ((lx - 0.01) / 0.05) ** 2), 0.0035) \
            * np.clip((0.055 - np.abs(lx - 0.01)) / (0.02), 0, 1)
        paint(brow, (0.78, 0.42, 0.52), 0.8)
        # 頬の赤み＋斜線
        bx, bz = side * 0.15, -0.14
        blush = np.exp(-(((X - bx) / 0.045) ** 2) - (((Z - bz) / 0.022) ** 2))
        paint(blush, (1.0, 0.55, 0.62), 0.55)
        for k in range(3):
            hx = bx + side * (k - 1) * 0.014
            hatch = band((X - hx) * side + (Z - bz) * 0.5, 0.0016) \
                * np.clip((0.012 - np.abs(Z - bz)) / 0.004, 0, 1)
            paint(hatch, (1.0, 0.45, 0.55), 0.6)
    # 口：小さく開いた笑顔
    mz = -0.198
    smile_top = mz + 0.004 + 0.012 * (X / 0.026) ** 2
    smile_bot = mz - 0.014 + 0.010 * (X / 0.026) ** 2
    mouth = np.clip((0.026 - np.abs(X)) / px, 0, 1) * np.clip((smile_top - Z) / px, 0, 1) \
        * np.clip((Z - smile_bot) / px, 0, 1)
    paint(mouth, (0.62, 0.20, 0.28))
    paint(ell(0, mz - 0.010, 0.014, 0.006) * mouth, (1.0, 0.52, 0.55))
    paint(band(Z - smile_top, 0.0012) * np.clip((0.029 - np.abs(X)) / px, 0, 1), (0.45, 0.15, 0.22))

    img = bpy.data.images.new("FacePrint", N, N, alpha=True)
    px_arr = np.concatenate([rgb, alpha[..., None]], axis=2).astype(np.float32)
    img.pixels.foreach_set(px_arr.ravel())
    img.pack()
    img.alpha_mode = "STRAIGHT"
    return img


# ---------------------------------------------------------------
# 頭（顔の造形）
# ---------------------------------------------------------------
def build_head(mats, head):
    prims = [
        ("ell", (0, 0.01, 0.03), (0.31, 0.33, 0.335)),          # 頭蓋
        ("ell", (0, -0.04, -0.115), (0.175, 0.215, 0.185)),     # あご
        ("ell", (0.095, -0.115, -0.085), (0.1, 0.1, 0.085)),   # 頬
        ("ell", (-0.095, -0.115, -0.085), (0.1, 0.1, 0.085)),
        ("cap", (0, 0.03, -0.12), (0, 0.04, -0.36), 0.068, 0.072),  # 首
    ]
    ob = blob("Head", prims, mats["face"], head, voxel=0.003, smooth=30, factor=0.9)
    me = ob.data
    for v in me.vertices:
        # あごのライン：下へ行くほど幅を絞って、とがったあご先にする
        x, y, z = v.co
        pinch = smoothstep(-0.1, -0.3, z) * smoothstep(0.08, -0.12, y)
        v.co.x = x * (1 - 0.5 * pinch)
        v.co.y = y + 0.025 * pinch * smoothstep(-0.15, -0.25, y)
        x, y, z = v.co
        if y > 0.02:
            continue
        front = smoothstep(0.02, -0.15, y)
        dy = 0.0
        s = EYE_SIZE
        for side in (-1, 1):
            lx = (x - side * EYE_X) * side
            top, bot, w = eye_curves(lx, s, clampf)
            # 目の面を一段奥へ（白目の形どおりにくぼませる）
            inside = min(0.074 * s - abs(lx - 0.004), top - z, z - bot)
            dy += EYE_DEPTH * smoothstep(-0.005, 0.009, inside)
            # 目のまわりのゆるいすり鉢（くぼみの壁をなじませる）
            dy += 0.006 * math.exp(-(lx / 0.09) ** 2 - ((z - EYE_Z) / 0.085) ** 2)
            # 上まつげの縁：印刷のまつげに合わせて盛り上げ、目に影を落とす
            lin = smoothstep(0.0, 0.012, 0.082 * s - abs(lx - 0.006))
            dl = abs(z - (top + w * 0.6))
            dy -= LASH_RAISE * lin * (1 - smoothstep(w * 0.7, w * 1.1 + 0.006, dl))
            # 下まぶた：目尻側に細い縁
            lo = smoothstep(0.0, 0.03 * s, lx) * smoothstep(0.0, 0.01, 0.072 * s - lx)
            dy -= 0.004 * lo * (1 - smoothstep(0.002, 0.007, abs(z - (bot - 0.003))))
            # 下まぶた〜頬の盛り上がり
            dy -= 0.006 * math.exp(-((x - side * 0.12) / 0.06) ** 2 - ((z + 0.12) / 0.04) ** 2)
        # 鼻：小さくとがらせる（下側をシャープに）
        nz = z + 0.135
        sig = 0.03 if nz > 0 else 0.012
        dy -= 0.016 * math.exp(-(x / 0.014) ** 2 - (nz / sig) ** 2)
        # 口元：わずかにへこませる
        dy += 0.007 * math.exp(-(x / 0.024) ** 2 - ((z + 0.205) / 0.011) ** 2)
        v.co.y += dy * front
    # 顔の印刷を正面から投影するUV（後ろ半分はテクスチャの外へ）
    uv = me.uv_layers.new(name="UVMap")
    for loop in me.loops:
        co = me.vertices[loop.vertex_index].co
        if co.y < -0.06:
            u = 0.5 + co.x / (2 * FACE_SPAN)
            w = 0.5 + (co.z - FACE_ZC) / (2 * FACE_SPAN)
        else:
            u, w = -1.0, -1.0
        uv.data[loop.index].uv = (u, w)
    return ob


# ---------------------------------------------------------------
# 髪（毛束を掃引）
# ---------------------------------------------------------------
HAIR_C = Vector((0, 0.01, 0.03))   # 毛束の基準の中心（頭のローカル）


def sph(az, el, r):
    """前（-Y）を 0°、右（+X）を +90° とする角度で、頭の中心からの点"""
    a, e = math.radians(az), math.radians(el)
    return HAIR_C + Vector((math.sin(a) * math.cos(e) * r,
                            -math.cos(a) * math.cos(e) * r,
                            math.sin(e) * r))


def lock(name, pts, width, thick, mat, parent, K=10, curl=0.25):
    """pts に沿ってレンズ断面を掃引。幅は根元→先端で細くなり、先は1点にとがる"""
    bm = bmesh.new()
    n = len(pts)
    rings = []
    for i, p in enumerate(pts):
        t = i / (n - 1)
        T = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        out = (p - HAIR_C).normalized()
        B = T.cross(out).normalized()
        N = B.cross(T).normalized()
        w = width * (1.0 - smoothstep(0.45, 1.0, t) ** 1.2)
        th = thick * (1.0 - 0.6 * t)
        if i == n - 1:
            rings.append([bm.verts.new(p)])
            continue
        ring = []
        for k in range(K):
            a = math.tau * k / K
            c, s = math.cos(a), math.sin(a)
            sx = c * w / 2
            sy = math.copysign(abs(s) ** 0.8, s) * th / 2
            sy += curl * th * (1 - c * c)   # 外側へふくらむ（内側はへこむ）
            ring.append(bm.verts.new(p + B * sx + N * sy))
        rings.append(ring)
    for ra, rb in zip(rings[:-1], rings[1:]):
        for k in range(K):
            j = (k + 1) % K
            if len(rb) == 1:
                bm.faces.new((ra[k], ra[j], rb[0]))
            else:
                bm.faces.new((ra[k], ra[j], rb[j], rb[k]))
    bm.faces.new(list(reversed(rings[0])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = mesh_from_bm(name, bm, mat, parent)
    subsurf(ob, 1, 2)
    return ob


def path(az0, el0, az1, el1, r0, r1, n=14, bulge=0.0, flick=0.0):
    """球面上の角度を補間した毛束の通り道。flick で毛先を外へはねさせる"""
    pts = []
    for i in range(n):
        t = i / (n - 1)
        az = az0 + (az1 - az0) * t
        el = el0 + (el1 - el0) * t
        r = r0 + (r1 - r0) * t + bulge * math.sin(t * math.pi) + flick * t ** 4
        pts.append(sph(az, el, r))
    return pts


def build_hair(mats, head):
    hm = mats["hair"]
    # 頭頂のキャップ（顔の窓をあけた楕円体）
    bm = bmesh.new()
    m = Matrix.Translation(HAIR_C) @ Matrix.Diagonal((0.36, 0.365, 0.37, 1.0))
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.0, matrix=m)
    kill = []
    for f in bm.faces:
        c = f.calc_center_median() - HAIR_C
        if (c.y < -0.12 and c.z < 0.16) or c.z < -0.24 or (c.z < -0.02 and c.y < 0.05):
            kill.append(f)
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    cap = mesh_from_bm("HairCap", bm, hm, head)
    sol = cap.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.02
    sol.offset = -1
    subsurf(cap, 1, 2)

    i = 0
    # 前髪：おでこを覆い、目の上で毛先がそろう。中央は少し長め
    for az, el_end, sweep, w in [(-56, 4, -8, 0.15), (-38, 2, -6, 0.15), (-21, -3, -4, 0.14),
                                 (-6, 0, -2, 0.13), (8, -4, 3, 0.13), (23, -1, 5, 0.14),
                                 (39, 3, 7, 0.15), (56, 5, 9, 0.15)]:
        pts = path(az * 0.6, 62, az + sweep, el_end, 0.372, 0.39, bulge=0.014)
        lock("Bang%d" % i, pts, w, 0.045, hm, head)
        i += 1
    # 細い差し毛で前髪に動きを
    for az, sweep in [(-14, -10), (15, 10), (-44, -12), (44, 12)]:
        pts = path(az * 0.5, 55, az + sweep, 8, 0.375, 0.394, bulge=0.01)
        lock("BangThin%d" % i, pts, 0.045, 0.022, hm, head)
        i += 1
    # 横の髪：顔の輪郭にそって、あごの高さまで。毛先は内へ
    for side in (-1, 1):
        for az0, az1, el1, w in [(66, 58, -64, 0.14), (78, 72, -60, 0.15), (90, 88, -55, 0.16)]:
            pts = path(side * az0 * 0.9, 40, side * az1, el1, 0.37, 0.36, bulge=0.06)
            lock("Side%d" % i, pts, w, 0.04, hm, head, curl=0.35)
            i += 1
    # 後ろ髪：首のあたりで外へはねるボブ
    for k in range(12):
        az = 105 + k * 150 / 11            # 右うしろ → 真うしろ → 左うしろ
        az = az if az <= 180 else az - 360
        pts = path(az * 0.9, 55, az * 1.02, -58, 0.37, 0.40, bulge=0.075, flick=0.06)
        lock("Back%d" % i, pts, 0.19, 0.06, hm, head, curl=0.3)
        i += 1
    # アホ毛
    pts = [sph(10, 80, 0.36), sph(5, 92, 0.42), sph(-12, 100, 0.47), sph(-30, 96, 0.49)]
    fine = []
    for k in range(10):   # 4点を滑らかに補間
        t = k / 9 * 3
        j = min(int(t), 2)
        f = t - j
        fine.append(pts[j].lerp(pts[j + 1], f))
    lock("Ahoge", fine, 0.04, 0.02, hm, head)


# ---------------------------------------------------------------
# マカロン
# ---------------------------------------------------------------
def build_macaron(name, mat, parent, loc, rot, radius):
    root = empty(name, loc, rot, parent)
    root.scale = (radius, radius, radius)
    shell = [(0, 0.62), (0.35, 0.60), (0.65, 0.54), (0.85, 0.45), (0.96, 0.36),
             (1.0, 0.30), (0.97, 0.26), (0.9, 0.245), (0.5, 0.24), (0, 0.24)]

    def frill(a, z):   # ピエ（ふちのフリル）のでこぼこ
        return 0.025 * (math.sin(a * 37 + z * 9) * 0.6 + math.sin(a * 83 + 1.7) * 0.4)

    foot = [(0.86, 0.25), (0.95, 0.25), (0.985, 0.215), (0.99, 0.18), (0.95, 0.15), (0.86, 0.15)]
    for sgn, tag in ((1, "Top"), (-1, "Bottom")):
        prof = [(r, z * sgn) for r, z in shell]
        if sgn < 0:
            prof = list(prof)
        lathe(name + tag, prof, mat, root, n=64)
        fp = [(r, z * sgn) for r, z in foot]
        lathe(name + tag + "Foot", fp, mat, root, n=96, closed=True, noise=frill)
    cream = [(0, 0.16), (0.82, 0.16), (0.86, 0.12), (0.875, 0.0), (0.86, -0.12), (0.82, -0.16), (0, -0.16)]
    lathe(name + "Cream", cream, MATS["cream"], root, n=64)
    return root


# ---------------------------------------------------------------
# 体・服
# ---------------------------------------------------------------
def build_body(mats):
    L, R = -1, 1
    skin = []
    for s in (L, R):
        sh = (s * 0.17, 0.02, 0.735)
        el = (s * 0.205, -0.07, 0.53)
        wr = (s * 0.11, -0.28, 0.415)
        skin += [
            ("cap", sh, el, 0.042, 0.036),                      # 上腕
            ("cap", el, wr, 0.036, 0.026),                      # 前腕
            ("ell", (s * 0.118, -0.33, 0.425), (0.026, 0.048, 0.052), (0.25, 0, 0)),   # 手のひら
            ("ell", (s * 0.098, -0.383, 0.455), (0.014, 0.022, 0.03), (0.6, 0, 0)),     # 親指
            ("cap", (s * 0.105, 0.0, 0.19), (s * 0.085, -0.5, 0.082), 0.10, 0.072),   # 太もも
            ("ell", (s * 0.085, -0.52, 0.08), (0.074, 0.075, 0.072)),                  # ひざ
            ("cap", (s * 0.1, -0.5, 0.072), (s * 0.30, -0.24, 0.058), 0.068, 0.058),   # すね（ふくらはぎ側）
            ("cap", (s * 0.30, -0.24, 0.058), (s * 0.39, -0.05, 0.042), 0.058, 0.036),  # 足首へ
        ]
    blob("Skin", skin, mats["skin"], smooth=10)

    # ブラウス（胴＋パフスリーブ）
    blouse = [
        ("ell", (0, 0.02, 0.62), (0.15, 0.115, 0.15)),
        ("ell", (0, 0.025, 0.47), (0.128, 0.1, 0.12)),
        ("ell", (0, 0.02, 0.72), (0.15, 0.1, 0.06)),
    ]
    for s in (L, R):
        blouse += [("ell", (s * 0.175, 0.02, 0.715), (0.075, 0.075, 0.07), (0, s * 0.4, 0))]
    blob("Blouse", blouse, mats["blouse"], smooth=10)
    # そで口のライン
    for s in (L, R):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=False, segments=32, radius1=0.047, radius2=0.047, depth=0.016)
        ob = mesh_from_bm("Cuff", bm, mats["accent"])
        d = (Vector((s * 0.205, -0.07, 0.53)) - Vector((s * 0.17, 0.02, 0.735))).normalized()
        ob.location = Vector((s * 0.17, 0.02, 0.735)) + d * 0.1
        ob.rotation_euler = Vector((0, 0, 1)).rotation_difference(d).to_euler()
        sol = ob.modifiers.new("Solidify", "SOLIDIFY")
        sol.thickness = 0.008
        subsurf(ob, 1, 2)

    # おしり・ペチコート（スカートの中）
    blob("Petticoat", [("ell", (0, 0.06, 0.16), (0.2, 0.17, 0.16)),
                       ("ell", (0, 0.0, 0.3), (0.15, 0.12, 0.14))], mats["white"], smooth=6)

    # 靴とソックス
    for s in (L, R):
        ank = Vector((s * 0.39, -0.05, 0.042))
        d = Vector((s * 0.55, 0.85, 0.0)).normalized()
        c = ank + d * 0.075 + Vector((0, 0, 0.012))
        rot = (0, 0, math.atan2(d.y, d.x) - math.pi / 2)
        blob("Shoe", [("ell", tuple(c), (0.046, 0.095, 0.05), rot),
                      ("ell", tuple(ank + Vector((0, 0, 0.01))), (0.048, 0.048, 0.048))],
             mats["shoe"], smooth=6)
        # 靴底（上を向いている）
        blob("Sole", [("ell", tuple(c + Vector((0, 0, 0.03)) + d * 0.005), (0.044, 0.093, 0.022), rot)],
             mats["sole"], smooth=4)
        # ソックス：すねにかぶせる
        p0 = Vector((s * 0.39, -0.05, 0.042))
        p1 = Vector((s * 0.30, -0.24, 0.058))
        p2 = Vector((s * 0.22, -0.34, 0.064))
        blob("Sock", [("cap", tuple(p0), tuple(p1), 0.042, 0.064),
                      ("cap", tuple(p1), tuple(p2), 0.064, 0.067)], mats["accent"], smooth=6)
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=False, segments=40, radius1=0.074, radius2=0.08, depth=0.02)
        fr = mesh_from_bm("SockFrill", bm, mats["white"])
        dd = (p2 - p1).normalized()
        fr.location = p2
        fr.rotation_euler = Vector((0, 0, 1)).rotation_difference(dd).to_euler()
        sol = fr.modifiers.new("Solidify", "SOLIDIFY")
        sol.thickness = 0.006
        subsurf(fr, 1, 2)


def build_skirt(mats):
    """腰から広がるスカート。前はひざの上にかかり、横と後ろは床に広がる。すそは波形"""
    nA, nT = 128, 24
    bm = bmesh.new()
    grid = []
    for j in range(nT + 1):
        t = j / nT
        row = []
        for i in range(nA):
            th = math.tau * i / nA
            f = math.cos(th)                       # 1=前, -1=後ろ
            rw_x, rw_y, zw = 0.138, 0.112, 0.53
            rh = 0.30 + 0.07 * max(f, 0) + 0.01 * max(-f, 0)
            zh = 0.12 + 0.12 * max(f, 0) ** 1.5 - 0.06 * max(-f, 0)
            scallop = 0.012 * abs(math.sin(th * 9)) if j == nT else 0.0
            e = t ** 0.75
            r_x = rw_x + (rh - rw_x) * e
            r_y = rw_y + (rh - rw_y) * e
            z = zw + (zh - zw) * t + 0.05 * math.sin(t * math.pi) * (1 - 0.5 * max(f, 0))
            z -= scallop
            # ゆるいドレープ（ひだ）
            fold = 0.012 * t * math.sin(th * 11 + 0.5)
            row.append(bm.verts.new(((r_x + fold) * math.sin(th),
                                     0.03 - (r_y + fold) * math.cos(th), z)))
        grid.append(row)
    for j in range(nT):
        for i in range(nA):
            k = (i + 1) % nA
            bm.faces.new((grid[j][i], grid[j][k], grid[j + 1][k], grid[j + 1][i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    row = [grid[nT][i].co.copy() for i in range(nA)]   # すその位置（縁取り用）
    sk = mesh_from_bm("Skirt", bm, mats["skirt"])
    sol = sk.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.014
    subsurf(sk, 1, 2)
    # すその縁取り（細い帯）
    bm2 = bmesh.new()
    top = [bm2.verts.new(v + Vector((0, 0, 0.018))) for v in row]
    bot = [bm2.verts.new(v + (v - Vector((0, 0.03, v.z))).normalized() * 0.002) for v in row]
    for i in range(nA):
        k = (i + 1) % nA
        bm2.faces.new((top[i], top[k], bot[k], bot[i]))
    trim = mesh_from_bm("SkirtTrim", bm2, mats["white"])
    sol = trim.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.017
    sol.offset = 0.2
    subsurf(trim, 1, 2)
    # ウエストのリボン帯
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=64, radius1=1.0, radius2=1.0, depth=0.04)
    band = mesh_from_bm("Waist", bm, mats["accent"])
    band.scale = (0.142, 0.116, 1.0)
    band.location = (0, 0.03, 0.525)
    sol = band.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.012
    subsurf(band, 1, 2)


def build_collar_bow(mats):
    # 丸襟：首のまわりの浅い円すい（後ろは髪に隠れる）
    prof = [(0.06, 0.785), (0.11, 0.765), (0.155, 0.73), (0.168, 0.715)]
    col = lathe("Collar", prof, mats["accent"], n=96)
    col.scale = (1.0, 0.78, 1.0)
    col.location = (0, 0.02, 0.0)
    sol = col.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.01
    subsurf(col, 1, 2)
    # 胸のリボン
    c = Vector((0, -0.118, 0.715))
    prims = [("ell", tuple(c), (0.016, 0.014, 0.016))]
    for s in (-1, 1):
        prims += [("ell", tuple(c + Vector((s * 0.035, 0.004, 0.006))), (0.033, 0.014, 0.022), (0, s * 0.35, 0)),
                  ("cap", tuple(c + Vector((s * 0.006, -0.002, -0.01))),
                   tuple(c + Vector((s * 0.03, 0.006, -0.06))), 0.011, 0.009)]
    blob("Bow", prims, mats["shoe"], voxel=0.003, smooth=6)


def build_stage(mats):
    # 台座（ふちを丸めた円盤）
    prof = [(0, 0.0), (0.92, 0.0), (0.95, -0.006), (0.965, -0.02), (0.965, -0.06),
            (0.95, -0.075), (0.92, -0.08), (0, -0.08)]
    lathe("Base", prof, mats["base"], n=128)
    # ホリゾント
    bm = bmesh.new()
    prof = []
    for i in range(33):
        t = i / 32
        if t < 0.5:
            y, z = -12 + t * 2 * 15, -0.08
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 3 + math.sin(a) * 3, -0.08 + 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((6, 14))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-14, 14)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    ob = mesh_from_bm("Backdrop", bm, mats["backdrop"])
    ob.rotation_euler = (0, 0, math.radians(-12))


def build_macarons(mats, head):
    mc = mats["macaron"]
    # 手に持つマカロン（こちらへ向ける）
    build_macaron("Held", mc[0], None, HELD, (math.radians(58), 0, math.radians(-8)), 0.098)
    # 髪飾り：左のこめかみに2つ
    build_macaron("ClipA", mc[2], head, tuple(sph(-72, 30, 0.37) + Vector((0, 0, 0))),
                  (math.radians(80), 0, math.radians(-60)), 0.085)
    build_macaron("ClipB", mc[1], head, tuple(sph(-85, 12, 0.375)),
                  (math.radians(70), math.radians(10), math.radians(-80)), 0.068)
    # 台座のマカロン
    build_macaron("BaseA", mc[3], None, (0.58, -0.42, 0.024), (0, 0, 0.3), 0.08)
    build_macaron("BaseB", mc[1], None, (-0.6, -0.28, 0.024), (0, 0, 1.0), 0.08)
    build_macaron("BaseC", mc[2], None, (-0.6, -0.28, 0.105), (0.12, 0.05, 2.0), 0.072)


# ---------------------------------------------------------------
# ライト・カメラ・レンダー
# ---------------------------------------------------------------
TARGET_LOC = (0.0, -0.05, 0.72)
CAM_LOC = (0.9, -5.4, 2.0)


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

    area("Key", (-3.0, -3.6, 3.6), 520, 3.5, (1.0, 0.97, 0.95))
    area("Fill", (3.2, -3.0, 1.2), 160, 4.0, (0.95, 0.95, 1.0))
    area("Rim", (2.0, 3.0, 2.8), 300, 1.2, (1.0, 0.92, 0.96), size_y=4.0)
    area("RimL", (-2.6, 2.6, 2.2), 220, 1.2, (0.92, 0.94, 1.0), size_y=4.0)
    area("Top", (0.0, -0.5, 4.5), 120, 2.0)

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = TARGET_LOC
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 82
    cd.dof.use_dof = True
    cd.dof.focus_object = empty("Focus", (0, -0.3, 1.05))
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
        pivot.location = (0, 0, 0)
        cam.parent = pivot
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
        sc.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    sc.view_settings.exposure = EXPOSURE
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.95, 0.92, 0.94, 1)
    bg.inputs["Strength"].default_value = 0.25


# ---------------------------------------------------------------
MATS = {}


def main():
    global SAMPLES, RESOLUTION
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--preview" in argv:   # 試しレンダリング用
        SAMPLES, RESOLUTION = 24, (540, 675)

    clear_scene()
    MATS.update(make_materials(make_face_image()))
    head = empty("HeadRoot", HEAD_POS, (math.radians(HEAD_TILT), math.radians(HEAD_ROLL),
                                         math.radians(HEAD_TURN)))
    build_head(MATS, head)
    build_hair(MATS, head)
    build_body(MATS)
    build_skirt(MATS)
    build_collar_bow(MATS)
    build_macarons(MATS, head)
    build_stage(MATS)
    build_lights_camera()
    setup_render()

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
