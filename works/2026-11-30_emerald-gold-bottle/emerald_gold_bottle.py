"""
Blender制作日記 2026-11-30 : エメラルドと金の角瓶 (Emerald & Gold Bottle)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python emerald_gold_bottle.py -- --render out.png

内容:
  - 断面を「角丸の四角（超楕円）→ 首の円」へ変化させながら積み上げて角瓶を成形
  - Solidify でガラスの肉厚、内側にオフセットした液体を Volume Absorption で着色
  - 金のローレット（ギザギザ）キャップ、首のフォイル、オリジナルの紋章ラベル
    （ラベルの地紋は numpy で描いた画像、文字はテキストオブジェクト、紋章はメッシュ）
  - ダークなホリゾント・ストリップライト・カメラ・Cycles設定まで自動構築
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import sys
from mathutils import Vector

import numpy as np

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
GLASS_COLOR = (0.08, 0.62, 0.22, 1.0)    # エメラルドのガラス
LIQUID_COLOR = (0.45, 0.80, 0.12, 1.0)   # 中身（黄緑がかったハーブリキュール）
LIQUID_DENSITY = 1.6                     # 液体の濃さ（大きいほど暗く）
GOLD_COLOR = (1.0, 0.72, 0.32, 1.0)      # 金（キャップ・ラベルの箔）
LABEL_RED = (0.42, 0.04, 0.06, 1.0)      # ラベルの帯（ボルドー）
BRAND_TEXT = "SMARAGD"                   # ラベルの名前（オリジナル）
FILL_RATIO = 0.93                        # 液体の量（胴の高さに対する割合）
BODY_W = 0.90                            # 胴の幅（X）
BODY_D = 0.72                            # 胴の奥行き（Y）
BODY_H = 1.75                            # 胴のまっすぐな部分の高さ
CORNER_SQUARENESS = 7.0                  # 角の四角さ（2で楕円、大きいほど角ばる）
GLASS_THICKNESS = 0.03                   # ガラスの肉厚
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ

# 形の固定寸法
SHOULDER_H = 0.42      # 肩の高さ
NECK_R = 0.155         # 首の半径
NECK_H = 0.46          # 首の長さ
CAP_H = 0.19           # キャップの高さ
RING_N = 128           # 断面の分割数


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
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


def link_obj(name, mesh):
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def smoothstep(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------
# 瓶の形（高さ z ごとの断面）
# ---------------------------------------------------------------
Z_SHOULDER = BODY_H
Z_NECK = BODY_H + SHOULDER_H
Z_TOP = Z_NECK + NECK_H


def section(z):
    """高さ z の断面: (X半径, Y半径, 超楕円の指数)"""
    a, b = BODY_W / 2, BODY_D / 2
    if z < 0.06:  # 底の角を丸める
        t = z / 0.06
        k = 0.93 + 0.07 * math.sqrt(1 - (1 - t) ** 2)
        return a * k, b * k, CORNER_SQUARENESS
    if z <= Z_SHOULDER:
        return a, b, CORNER_SQUARENESS
    if z <= Z_NECK:  # 肩: 胴の角丸四角 → 首の円
        t = (z - Z_SHOULDER) / SHOULDER_H
        s = smoothstep(t ** 0.8)
        p = CORNER_SQUARENESS + (2.0 - CORNER_SQUARENESS) * min(1.0, t * 1.4)
        return a + (NECK_R - a) * s, b + (NECK_R - b) * s, max(p, 2.0)
    return NECK_R, NECK_R, 2.0


def ring_points(ax, by, p, z, n=RING_N):
    pts = []
    for i in range(n):
        th = 2 * math.pi * i / n
        c, s = math.cos(th), math.sin(th)
        x = ax * math.copysign(abs(c) ** (2 / p), c)
        y = by * math.copysign(abs(s) ** (2 / p), s)
        pts.append((x, y, z))
    return pts


def z_samples(z0, z1):
    zs = [0.0, 0.005, 0.015, 0.03, 0.045, 0.06]
    z = 0.12
    while z < Z_SHOULDER:
        zs.append(z)
        z += 0.12
    zs += [Z_SHOULDER + SHOULDER_H * i / 24 for i in range(25)]
    zs += [Z_NECK + NECK_H * i / 6 for i in range(1, 7)]
    zs = sorted(set(round(v, 5) for v in zs))
    return [v for v in zs if z0 <= v <= z1]


def loft(name, rings, cap_bottom=None, cap_top=None):
    """rings: [[(x,y,z)...], ...] を順につないだメッシュ"""
    bm = bmesh.new()
    vrings = [[bm.verts.new(p) for p in r] for r in rings]
    n = len(rings[0])
    for r0, r1 in zip(vrings[:-1], vrings[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    if cap_bottom is not None:
        c = bm.verts.new(cap_bottom)
        for i in range(n):
            bm.faces.new((vrings[0][(i + 1) % n], vrings[0][i], c))
    if cap_top is not None:
        c = bm.verts.new(cap_top)
        for i in range(n):
            bm.faces.new((vrings[-1][i], vrings[-1][(i + 1) % n], c))
    bm.normal_update()
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    return link_obj(name, me)


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, metallic=0.0, transmission=0.0, ior=1.45):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], color)
    set_input(bsdf, ["Roughness"], rough)
    set_input(bsdf, ["Metallic"], metallic)
    set_input(bsdf, ["Transmission Weight", "Transmission"], transmission)
    set_input(bsdf, ["IOR"], ior)
    return mat


def glass_material():
    return principled("EmeraldGlass", GLASS_COLOR, 0.01, transmission=1.0, ior=1.52)


def liquid_material():
    mat = principled("Liquid", (1, 1, 1, 1), 0.0, transmission=1.0, ior=1.36)
    nt = mat.node_tree
    vol = nt.nodes.new("ShaderNodeVolumeAbsorption")
    vol.inputs["Color"].default_value = LIQUID_COLOR
    vol.inputs["Density"].default_value = LIQUID_DENSITY
    out = nt.nodes.get("Material Output")
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    return mat


def gold_material(name="Gold", rough=0.18):
    return principled(name, GOLD_COLOR, rough, metallic=1.0)


# ---------------------------------------------------------------
# パーツ生成
# ---------------------------------------------------------------
def build_glass():
    rings = [ring_points(*section(z), z) for z in z_samples(0.0, Z_TOP)]
    # 底は少し上げ底（パント）にする
    glass = loft("EmeraldBottle", rings, cap_bottom=(0, 0, 0.035))
    sol = glass.modifiers.new("Thickness", "SOLIDIFY")
    sol.thickness = GLASS_THICKNESS
    sol.offset = -1.0
    sol.use_even_offset = True
    sol.use_quality_normals = True
    glass.data.materials.append(glass_material())
    return glass


def build_liquid():
    """ガラスの内側へ（肉厚＋すき間）ぶん縮めた形。斜面は傾きの分だけ多めに縮める"""
    inset = GLASS_THICKNESS + 0.01
    fill_z = FILL_RATIO * (Z_SHOULDER + SHOULDER_H * 0.35)
    z_bottom = 0.035 + GLASS_THICKNESS + 0.03
    zs = [v for v in z_samples(0.0, fill_z) if v > z_bottom] + [fill_z]
    zs = [z_bottom] + sorted(set(zs))
    rings = []
    for z in zs:
        ax, by, p = section(z)
        ax2, _, _ = section(z + 0.01)
        slope = abs(ax2 - ax) / 0.01
        d = inset * math.sqrt(1 + slope * slope)
        rings.append(ring_points(ax - d, by - d, p, z))
    liq = loft("Liquid", rings, cap_bottom=(0, 0, z_bottom), cap_top=(0, 0, fill_z))
    for poly in liq.data.polygons:
        if poly.center.z > fill_z - 1e-4 and poly.normal.z > 0.9:
            poly.use_smooth = False  # 液面はフラット
    liq.data.materials.append(liquid_material())
    return liq


def build_neck_and_cap():
    # 首のフォイル（深い緑黒＋金のライン）
    foil_mat = principled("NeckFoil", (0.010, 0.030, 0.015, 1), 0.22, metallic=0.6)
    gold = gold_material()
    z0, z1 = Z_NECK + 0.10, Z_TOP + 0.005
    rings = [ring_points(NECK_R + 0.006, NECK_R + 0.006, 2.0, z, 96)
             for z in (z0, z1)]
    foil = loft("NeckFoil", rings)
    foil.data.materials.append(foil_mat)
    for zz in (z0 + 0.05, z0 + 0.075):  # 金の細帯
        rings = [ring_points(NECK_R + 0.009, NECK_R + 0.009, 2.0, z, 96)
                 for z in (zz, zz + 0.012)]
        band = loft("GoldBand", rings)
        band.data.materials.append(gold)
    rings = [ring_points(NECK_R + 0.009, NECK_R + 0.009, 2.0, z, 96)
             for z in (z0 + 0.12, z0 + 0.155)]
    red = loft("RedBand", rings)
    red.data.materials.append(principled("RedFoil", LABEL_RED, 0.3, metallic=0.4))

    # キャップ：ローレット（縦の細かいギザギザ）付きの金属キャップ
    n, r = 192, NECK_R + 0.022
    zc0, zc1 = Z_TOP - 0.01, Z_TOP - 0.01 + CAP_H
    bm = bmesh.new()
    rows = []
    for z in (zc0, zc0 + 0.012, zc1 - 0.025, zc1 - 0.006):
        row = []
        for i in range(n):
            th = 2 * math.pi * i / n
            rr = r * (0.975 if (i % 2 and zc0 + 0.02 < z < zc1 - 0.02) else 1.0)
            if z == zc1 - 0.006:
                rr = r * 0.985
            row.append(bm.verts.new((rr * math.cos(th), rr * math.sin(th), z)))
        rows.append(row)
    top = [bm.verts.new((r * 0.93 * math.cos(2 * math.pi * i / n),
                         r * 0.93 * math.sin(2 * math.pi * i / n), zc1)) for i in range(n)]
    rows.append(top)
    for r0, r1 in zip(rows[:-1], rows[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    c = bm.verts.new((0, 0, zc1))
    for i in range(n):
        bm.faces.new((top[i], top[(i + 1) % n], c))
    me = bpy.data.meshes.new("Cap")
    bm.to_mesh(me)
    bm.free()
    cap = link_obj("Cap", me)
    for poly in me.polygons:
        poly.use_smooth = True
    bev = cap.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.004
    bev.segments = 2
    bev.limit_method = "ANGLE"
    cap.data.materials.append(gold_material("CapGold", 0.22))


# ---------------------------------------------------------------
# ラベル（オリジナルデザイン）
# ---------------------------------------------------------------
LABEL_W, LABEL_H = 0.70, 1.19
LABEL_Z = 0.20 + LABEL_H / 2
TEX_W, TEX_H = 660, 1120


def draw_label_images():
    """numpy でラベルの地紋（色）と金箔マスクを描く"""
    h, w = TEX_H, TEX_W
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cream = np.array([0.93, 0.89, 0.78], np.float32)
    emer = np.array([0.02, 0.22, 0.09], np.float32)
    red = np.array(LABEL_RED[:3], np.float32)
    gold = np.array(GOLD_COLOR[:3], np.float32)

    rng = np.random.default_rng(7)
    paper = 1.0 - 0.035 * rng.random((h, w)).astype(np.float32)
    img = cream[None, None, :] * paper[..., None]
    mask = np.zeros((h, w), np.float32)

    def rect(m, x0, y0, x1, y1, r=0):
        """角丸の矩形マスク"""
        cx = np.clip(xx, x0 + r, x1 - r)
        cy = np.clip(yy, y0 + r, y1 - r)
        return ((xx - cx) ** 2 + (yy - cy) ** 2 <= r * r + 1e-3) & \
               (xx >= x0) & (xx <= x1) & (yy >= y0) & (yy <= y1)

    def paint(m, color):
        img[m] = color

    def frame(x0, y0, x1, y1, t, r, color, gold_mask=False):
        m = rect(None, x0, y0, x1, y1, r) & ~rect(None, x0 + t, y0 + t, x1 - t, y1 - t, max(r - t, 0))
        paint(m, color)
        if gold_mask:
            mask[m] = 1.0

    # 外枠: 深緑の太枠 → 金の細線 → クリーム → 金の細線
    frame(0, 0, w - 1, h - 1, 40, 36, emer)
    frame(14, 14, w - 15, h - 15, 5, 26, gold, True)
    frame(52, 52, w - 53, h - 53, 3, 14, gold, True)
    frame(62, 62, w - 63, h - 63, 1.5, 8, gold, True)

    # 深緑の枠に金のドット飾り
    for x in np.linspace(80, w - 80, 13):
        for y in (27, h - 28):
            m = (xx - x) ** 2 + (yy - y) ** 2 <= 16
            paint(m, gold); mask[m] = 1
    for y in np.linspace(80, h - 80, 21):
        for x in (27, w - 28):
            m = (xx - x) ** 2 + (yy - y) ** 2 <= 16
            paint(m, gold); mask[m] = 1

    # 紋章の背景: 深緑の円＋放射状の光
    cx, cy, R = w / 2, 330, 180
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    ang = np.arctan2(yy - cy, xx - cx)
    disc = d <= R
    rays = (np.cos(ang * 36) > 0.55) & disc
    grad = (1.0 - 0.45 * (d / R))[..., None]
    img[disc] = (emer[None, None, :] * 1.9 * grad)[disc]
    img[rays] = (emer * 3.2)[None, :]
    ring = (d > R) & (d <= R + 10)
    paint(ring, gold); mask[ring] = 1
    ring2 = (d > R + 16) & (d <= R + 19)
    paint(ring2, gold); mask[ring2] = 1

    # ボルドーの帯（名前を載せる）＋金の縁
    by0, by1 = 560, 680
    band = rect(None, 30, by0, w - 31, by1, 6)
    paint(band, red)
    for yb in (by0 + 7, by1 - 10):
        m = (yy >= yb) & (yy <= yb + 3) & (xx > 40) & (xx < w - 41)
        paint(m, gold); mask[m] = 1
    # 帯の端の切り込み（リボン風）
    for side in (0, 1):
        x_edge = 30 if side == 0 else w - 31
        tri = (np.abs(yy - (by0 + by1) / 2) < (34 - np.abs(xx - x_edge))) & \
              (np.abs(xx - x_edge) < 34)
        paint(tri & band, emer)

    # 下部の区切り線
    for yl in (800, 806, 1000):
        m = (yy >= yl) & (yy <= yl + 2) & (xx > 120) & (xx < w - 121)
        paint(m, gold); mask[m] = 1

    # 画像は下から上へ並ぶので上下反転して RGBA にする
    rgba = np.concatenate([img, np.ones((h, w, 1), np.float32)], axis=2)[::-1]
    m4 = np.repeat(mask[::-1, :, None], 4, axis=2)
    m4[..., 3] = 1
    return rgba, m4


def make_image(name, arr, non_color=False):
    h, w = arr.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=False, float_buffer=False)
    im.pixels.foreach_set(arr.astype(np.float32).ravel())
    im.pack()
    if non_color:
        im.colorspace_settings.name = "Non-Color"
    return im


def label_material():
    rgba, mask = draw_label_images()
    im_col = make_image("LabelColor", rgba)
    im_mask = make_image("LabelGoldMask", mask, non_color=True)

    mat = bpy.data.materials.new("Label")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tc = nt.nodes.new("ShaderNodeTexImage")
    tc.image = im_col
    tm = nt.nodes.new("ShaderNodeTexImage")
    tm.image = im_mask
    nt.links.new(tc.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tm.outputs["Color"], get_input(bsdf, ["Metallic"]))
    # 金箔部分はつやつや、紙部分はマット
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 0.55
    mr.inputs["To Max"].default_value = 0.16
    nt.links.new(tm.outputs["Color"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], get_input(bsdf, ["Roughness"]))
    # 紙の細かい凹凸
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 300.0
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.05
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def label_y(x, lift):
    """胴の正面（-Y側）の表面に沿う y 座標"""
    a, b = BODY_W / 2, BODY_D / 2
    u = min(abs(x) / a, 0.999)
    return -(b * (1 - u ** CORNER_SQUARENESS) ** (1 / CORNER_SQUARENESS) + lift)


def build_label():
    bm = bmesh.new()
    nx, nz = 24, 2
    uv_layer = bm.loops.layers.uv.new()
    grid = []
    for j in range(nz + 1):
        row = []
        for i in range(nx + 1):
            x = -LABEL_W / 2 + LABEL_W * i / nx
            z = LABEL_Z - LABEL_H / 2 + LABEL_H * j / nz
            row.append(bm.verts.new((x, label_y(x, 0.003), z)))
        grid.append(row)
    for j in range(nz):
        for i in range(nx):
            f = bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            for loop in f.loops:
                v = loop.vert.co
                loop[uv_layer].uv = ((v.x + LABEL_W / 2) / LABEL_W,
                                     (v.z - (LABEL_Z - LABEL_H / 2)) / LABEL_H)
    bm.normal_update()
    me = bpy.data.meshes.new("Label")
    bm.to_mesh(me)
    bm.free()
    lab = link_obj("Label", me)
    if me.polygons[0].normal.y > 0:
        me.flip_normals()
    lab.data.materials.append(label_material())
    return lab


def px_to_world(px, py):
    """ラベル画像のピクセル座標 → ワールド座標（正面）"""
    x = -LABEL_W / 2 + LABEL_W * px / TEX_W
    z = LABEL_Z + LABEL_H / 2 - LABEL_H * py / TEX_H
    return x, z


def load_serif_font():
    candidates = [
        "C:/Windows/Fonts/georgiab.ttf", "C:/Windows/Fonts/timesbd.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return bpy.data.fonts.load(path)
            except RuntimeError:
                pass
    return None  # 組み込みフォント


def add_text(body, px, py, size, mat, font, spacing=1.0, extrude=0.0012, lift=0.0045):
    cu = bpy.data.curves.new("Txt_" + body[:8], "FONT")
    cu.body = body
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.size = size
    cu.space_character = spacing
    cu.extrude = extrude
    if font:
        cu.font = font
    ob = link_obj("Txt_" + body[:8], cu)
    x, z = px_to_world(px, py)
    ob.location = (x, label_y(0, lift), z)
    ob.rotation_euler = (math.pi / 2, 0, 0)
    ob.data.materials.append(mat)
    return ob


def build_emblem(gold):
    """オリジナルの紋章: 月桂樹のリース＋八芒星（金の浮き彫り）"""
    cx, cy = TEX_W / 2, 330
    wx, wz = px_to_world(cx, cy)
    y = label_y(0, 0.0035)
    bm = bmesh.new()

    def leaf(center, angle, length, width):
        pts = []
        for k in range(12):
            t = k / 12 * 2 * math.pi
            lx = math.cos(t) * length / 2
            lz = math.sin(t) * width / 2 * (1 - 0.35 * math.cos(t))
            ca, sa = math.cos(angle), math.sin(angle)
            pts.append((center[0] + lx * ca - lz * sa, center[1] + lx * sa + lz * ca))
        return pts

    polys = []
    R = LABEL_W * 140 / TEX_W
    for side in (-1, 1):  # 左右のリース（下から上へ葉を並べる）
        for k in range(8):
            th = -math.pi / 2 + side * math.radians(14 + k * 19)
            px, pz = wx + R * math.cos(th), wz + R * math.sin(th)
            tx, tz = -math.sin(th) * side, math.cos(th) * side  # 上向きの接線
            base = math.atan2(tz, tx)
            for off in (-1, 1):
                ang = base + off * 0.55
                c = (px + math.cos(ang) * 0.022, pz + math.sin(ang) * 0.022)
                polys.append(leaf(c, ang, 0.040 - k * 0.0015, 0.015))
    # 八芒星
    star = []
    for k in range(16):
        r = 0.085 if k % 2 == 0 else 0.034
        t = k / 16 * 2 * math.pi + math.pi / 2
        star.append((wx + r * math.cos(t), wz + r * math.sin(t)))
    polys.append(star)
    # 星の中心の小円
    polys.append([(wx + 0.02 * math.cos(t), wz + 0.02 * math.sin(t))
                  for t in np.linspace(0, 2 * math.pi, 20, endpoint=False)])

    for poly in polys:
        vs = [bm.verts.new((px, y, pz)) for px, pz in poly]
        f = bm.faces.new(vs)
        f.normal_update()
        if f.normal.y > 0:
            f.normal_flip()
    bm.normal_update()
    me = bpy.data.meshes.new("Emblem")
    bm.to_mesh(me)
    bm.free()
    em = link_obj("Emblem", me)
    sol = em.modifiers.new("Raise", "SOLIDIFY")
    sol.thickness = 0.003
    sol.offset = 1.0
    bev = em.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.0012
    bev.segments = 2
    em.data.materials.append(gold)
    return em


def build_label_typography():
    gold = gold_material("LabelGold", 0.15)
    ink = principled("Ink", (0.03, 0.12, 0.05, 1), 0.4)
    font = load_serif_font()
    build_emblem(gold)
    add_text(BRAND_TEXT, TEX_W / 2, 622, 0.125, gold, font, spacing=1.12)
    add_text("GRAND  RESERVE", TEX_W / 2, 745, 0.040, ink, font, spacing=1.25)
    add_text("HERBAL  ELIXIR", TEX_W / 2, 860, 0.034, ink, font, spacing=1.2)
    add_text("AGED IN OAK", TEX_W / 2, 905, 0.026, ink, font, spacing=1.3)
    add_text("N\u00b0 7", TEX_W / 2, 955, 0.032, gold, font)
    add_text("EST. 2026", TEX_W / 2, 1045, 0.026, ink, font, spacing=1.4)


# ---------------------------------------------------------------
# ステージ・ライト・カメラ
# ---------------------------------------------------------------
def build_stage():
    """床から奥へ立ち上がるダークなホリゾント"""
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -6 + t * 2 * 8, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 2 + math.sin(a) * 3, 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((5, 9))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-9, 9)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    bm.normal_update()
    me = bpy.data.meshes.new("Backdrop")
    bm.to_mesh(me)
    bm.free()
    floor = link_obj("Backdrop", me)
    for p in me.polygons:
        p.use_smooth = True
    if me.polygons[0].normal.z < 0:
        me.flip_normals()
    mat = principled("Backdrop", (0.012, 0.020, 0.015, 1), 0.45)
    # 背面ライトが床に白く映り込まないよう、反射を弱める
    set_input(mat.node_tree.nodes.get("Principled BSDF"),
              ["Specular IOR Level", "Specular"], 0.12)
    floor.data.materials.append(mat)


def build_lights_camera():
    target_pt = Vector((0, 0, 1.25))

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
            ld.spread = math.radians(spread)  # 光の広がりを絞って床への漏れを減らす
        lo = bpy.data.objects.new(name, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        lo.visible_camera = False  # ライト自体は写さない
        lo.visible_diffuse = diffuse  # False で床を照らさず、ガラスの映り込みだけに効く
        d = (aim or target_pt) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-3.6, -2.6, 3.4), 260, 1.6, (1.0, 0.88, 0.72), spread=50)
    # 背面左右の細長いストリップでガラスの輪郭を出す
    area("StripL", (-2.4, 1.4, 2.6), 420, 0.35, (0.85, 1.0, 0.85), size_y=3.5, spread=22,
         diffuse=False, aim=Vector((0, 0, 1.9)))
    area("StripR", (2.3, 1.6, 1.9), 700, 0.35, (1.0, 0.90, 0.70), size_y=3.5, spread=45, diffuse=False)
    # 瓶の真後ろから当てて中身を光らせる
    area("Back", (0, 2.0, 1.0), 450, 1.0, (0.9, 1.0, 0.75), diffuse=False)
    # 背景を照らすスポット（瓶の後ろに緑の光だまり）
    sp = bpy.data.lights.new("BgGlow", "SPOT")
    sp.energy = 1500
    sp.spot_size = math.radians(40)
    sp.spot_blend = 1.0
    sp.color = (0.45, 1.0, 0.45)
    spo = bpy.data.objects.new("BgGlow", sp)
    bpy.context.collection.objects.link(spo)
    spo.location = (0, -1.0, 4.5)
    d = Vector((-1.6, 4.2, 2.3)) - spo.location
    spo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    spo.visible_camera = False

    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    target.location = target_pt

    cd = bpy.data.cameras.new("Camera")
    cd.lens = 66
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 5.6
    cam = bpy.data.objects.new("Camera", cd)
    bpy.context.collection.objects.link(cam)
    cam.location = (2.6, -6.4, 2.2)
    tc = cam.constraints.new("TRACK_TO")
    tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"
    tc.up_axis = "UP_Y"
    bpy.context.scene.camera = cam

    if TURNTABLE:
        pivot = bpy.data.objects.new("Pivot", None)
        bpy.context.collection.objects.link(pivot)
        pivot.location = (0, 0, 0)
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
    sc.cycles.max_bounces = 16
    sc.cycles.transmission_bounces = 16
    sc.cycles.transparent_max_bounces = 16
    sc.cycles.volume_bounces = 2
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
    bg.inputs["Color"].default_value = (0.6, 0.7, 0.62, 1)
    bg.inputs["Strength"].default_value = 0.08


# ---------------------------------------------------------------
def main():
    clear_scene()
    build_glass()
    build_liquid()
    build_neck_and_cap()
    build_label()
    build_label_typography()
    build_stage()
    build_lights_camera()
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = os.path.abspath(out)
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
