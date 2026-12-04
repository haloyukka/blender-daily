"""
Blender制作日記 2026-12-01 : ラベンダーの水鉄砲ガール (Lavender Water-Gun Girl)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」（RENDER_IN_UI=True でレンダーも）。
  またはコマンドラインから:
    blender --background --python lavender_water_gun_girl.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png
  顔のアップも出す: -- --cuts main,face --render out.png（out_face.png も出力）

内容:
  - 自作イラスト（紫髪ツインテール・水鉄砲を構える女の子）をできる限り再現したトゥーンモデル
  - 2ボーンIKで組んだ膝立ちポーズを Skin ベースメッシュ → Subdivision Surface で肉付け
  - 頭身（HEAD_TO_BODY）から頭の大きさを逆算。元絵に合わせて 3.6 頭身
  - 顔は頭部メッシュに目・口・ほっぺを投影、髪は掃引メッシュの毛束（頭頂部・前髪・横髪・後ろ髪・ツインテール）
  - 毛束ごとのUVで境目に線を描き、天使の輪は毛束に沿ったギザギザのハイライト
  - トゥーン（Shader to RGB + ColorRamp）、輪郭線は反転 Solidify、ネオンの床は Fog Glow でにじませる
  Blender 4.x / 5.x 対応。外部アセット・アドオン不要
"""

import bpy
import bmesh
import colorsys
import math
import os
import random
import sys
from mathutils import Vector, Matrix, Quaternion

# =====================================================================
# 設定ブロック
# =====================================================================

# --- 寸法 ---
BODY_UNIT = 0.30            # 手足の長さの基準[m]（頭の大きさとは独立）
TORSO_LEN = 0.27            # 骨盤から首の付け根までの長さ[m]
HEAD_TO_BODY = 3.6          # 頭身（元絵に合わせて頭を大きく・胴を短く）
# 立ったときの身長 = 足首下0.07 + 脚 + 股0.03 + 胴 + 首0.035 + 頭 → 頭身から頭の高さを逆算
HEAD_SIZE = (0.07 + 1.8 * BODY_UNIT + 0.03 + TORSO_LEN + 0.035) / (HEAD_TO_BODY - 1.0)
HEAD_R = HEAD_SIZE / 2.0
U = BODY_UNIT               # 手足の長さの単位
S = HEAD_SIZE / 0.40        # 顔パーツ等のスケール係数
HS = HEAD_SIZE / 0.30       # 頭まわりの小物（ヘッドホン・髪留め等）のスケール
LIMB_THICK = 1.15           # 手足の太さ（元絵はむっちりめ）
HEAD_WIDTH = 1.04
HEAD_DEPTH = 0.95
CHIN_TAPER = 0.42
CHEEK_PUFF = 0.05
LOWER_FACE_SHORT = 0.10
UPPER_ARM = 0.66 * U
FOREARM = 0.60 * U
THIGH = 0.92 * U
SHIN = 0.88 * U

# --- ポーズ（すべてワールド座標[m]。キャラは-Y方向＝カメラを向く） ---
PELVIS = Vector((0.00, 0.03, 0.43))
TORSO_LEAN_DEG = 12.0       # 上体の前傾
TORSO_SIDE_DEG = -4.0       # 上体の左右傾き
HEAD_ROLL_DEG = 7.0         # 首かしげ
HEAD_PITCH_DEG = -2.0        # うつむき
GUN_GRIP = Vector((-0.17, -0.33, 0.74))     # 水鉄砲のグリップ位置（右手）
GUN_AIM_OFFSET = Vector((-0.45, 0.0, 0.32))  # 銃口をカメラから左上へずらす量
ANKLE_R = Vector((-0.16, -0.19, 0.075))     # 前に出した右足
ANKLE_L = Vector((0.18, 0.30, 0.19))        # 後ろに蹴り上げた左足
KNEE_POLE_R = Vector((-0.3, -1.0, 1.4))
KNEE_POLE_L = Vector((0.15, -0.7, -1.0))

# --- 顔 ---
EYE_AZ_DEG = 24.0
EYE_EL_DEG = -18.0
EYE_W = 0.18
EYE_H = 0.235
IRIS_SCALE = 0.86
MOUTH_EL_DEG = -42.0
GRIN_W = 0.21               # 口の横半幅（HEAD_R比）
GRIN_H = 0.10              # 口の開き
TEETH = 7                   # 上下それぞれの歯の数

# --- 髪 ---
HAIR_W = 0.024 * S
HAIR_T = 0.008 * S
PART_DEG = 32.0             # 分け目（キャラの左＝画面右寄り）
TWIN_LENGTH = 0.62          # ツインテールの長さ[m]
TWIN_SPREAD = 0.30          # ツインテールの横への広がり
TWIN_CURL = 1.7             # カールの強さ
HAIR_SEED = 5
HAIR_EDGE = 0.18            # 毛束の境目の暗い線の太さ（0で無し）
RING_ZIGZAG = 22            # 天使の輪のギザギザの数（1周あたり）
CROWN_STRANDS = 24          # 頭頂部の毛束の数
TWIN_STRANDS = 13           # ツインテール1本あたりの毛束の数

# --- 色（sRGB HEX） ---
COL = {
    "skin": "#FFE2D4", "skin_sh": "#F2A8A2",
    "hair": "#B6A0F2", "hair_sh": "#7C66C9",
    "hair_tip": "#F4B6EA", "hair_tip_sh": "#C47CC4", "hair_ring": "#DCD2FF", "hair_edge": "#7660C8",
    "eye_white": "#FFFFFF", "eye_shadow": "#D9CFF2",
    "iris_top": "#8E6BDB", "iris_mid": "#F2A3CC", "iris_low": "#FFE68C",
    "iris_ring": "#5B3389", "pupil": "#3C2366",
    "lash": "#2B1C2E", "lash_low": "#7D4A62",
    "mouth": "#7E2440", "teeth": "#FFFFFF", "lip_line": "#4A1A2A",
    "blush": "#FF9FB5", "blush_line": "#EF6F91", "nose": "#F2A39B",
    "blouse": "#FAFAFF", "blouse_sh": "#B9C3EA",
    "ribbon": "#D72A5E", "ribbon_sh": "#8F1844",
    "skirt": "#4FA7DC", "skirt_sh": "#2E6DB3", "skirt_line": "#FF6FBA",
    "black": "#2C2636", "black_sh": "#141019",
    "gold": "#E4B85E", "gold_sh": "#9B6D2B",
    "beret": "#F3F5FF", "beret_sh": "#B9C6EC",
    "phones": "#FF7EBE",
    "sock_w": "#FFFFFF", "sock_band": "#6CC9EE", "sock_line": "#FF6FBA",
    "shoe": "#F7F7FF", "shoe_sh": "#B9BFE0",
    "gun_pink": "#FFB2D3", "gun_pink_sh": "#E479AB", "gun_cyan": "#7FE6F2", "gun_cyan_sh": "#3BAFCB",
    "gun_hot": "#FF4F9C", "gun_white": "#FFFFFF", "duck": "#FFE45A", "bore": "#2A1F33",
    "outline": "#2A1A2C", "outline_hair": "#4B3790",
    "floor_a": "#FFF2FA", "floor_b": "#5EE4EF", "floor_line": "#FF4FB0",
    "wall": "#1B1530", "wall_high": "#2B1F4A", "neon_a": "#FF5FBF", "neon_b": "#FFFFFF",
}
SHADOW_THRESHOLD = 0.50
SKIN_SHADOW_THRESHOLD = 0.10
RIM_STRENGTH = 0.38
OUTLINE_W = 0.0032
NEON_GLOW = 2.6

# --- 品質・レンダー ---
SUBSURF_LEVEL = 2
RESOLUTION = (1080, 1350)   # SNS向けの4:5
SAMPLES = 128
RENDER_CUTS = ("main",)     # "face" を足すと顔のアップも出力
RENDER_IN_UI = False

# 派生：上体の向き
_lean = Matrix.Rotation(math.radians(-TORSO_LEAN_DEG), 3, 'X') @ Matrix.Rotation(math.radians(TORSO_SIDE_DEG), 3, 'Y')
UP = _lean @ Vector((0, 0, 1))
NECK = PELVIS + UP * TORSO_LEN
HEAD_C = NECK + UP * 0.03 + Vector((0, -0.015, HEAD_R * 0.93))


# =====================================================================
# 汎用ヘルパー
# =====================================================================

def hex2lin(h, a=1.0, mul=1.0):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return (lin[0] * mul, lin[1] * mul, lin[2] * mul, a)


def auto_shadow_hex(h):
    """影色を自動生成：色相を紫寄りにずらし、少し暗く鮮やかに"""
    h = h.lstrip("#")
    r, g, b = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    hh, ss, vv = colorsys.rgb_to_hsv(r, g, b)
    d = ((0.72 - hh + 0.5) % 1.0) - 0.5
    r, g, b = colorsys.hsv_to_rgb((hh + d * 0.25) % 1.0, min(1, ss + 0.15), vv * 0.8)
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


def obj_from_bm(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return link(bpy.data.objects.new(name, me))


def shade_smooth(ob):
    for p in ob.data.polygons:
        p.use_smooth = True


def add_subsurf(ob, level=SUBSURF_LEVEL):
    m = ob.modifiers.new("Subsurf", 'SUBSURF')
    m.levels = m.render_levels = level
    return m


def add_solidify(ob, thickness, offset=-1.0):
    m = ob.modifiers.new("Solidify", 'SOLIDIFY')
    m.thickness = thickness
    m.offset = offset
    return m


def add_bevel(ob, width, seg=3):
    m = ob.modifiers.new("Bevel", 'BEVEL')
    m.width = width
    m.segments = seg
    return m


def add_outline(ob, mat=None, width=OUTLINE_W):
    """反転Solidify法の輪郭線"""
    mat = mat or MATS["Outline"]
    ob.data.materials.append(mat)
    m = ob.modifiers.new("Outline", 'SOLIDIFY')
    m.thickness = width
    m.offset = 1.0
    m.use_flip_normals = True
    m.use_rim = False
    m.material_offset = len(ob.data.materials) - 1
    return m


def set_mat(ob, *mats):
    ob.data.materials.clear()
    for m in mats:
        ob.data.materials.append(MATS[m] if isinstance(m, str) else m)


def finish(ob, mat, sub=SUBSURF_LEVEL, outline=OUTLINE_W, smooth=True):
    """よく使う仕上げ：スムーズ＋マテリアル＋Subsurf＋輪郭線"""
    if smooth:
        shade_smooth(ob)
    set_mat(ob, mat)
    if sub:
        add_subsurf(ob, sub)
    if outline:
        add_outline(ob, width=outline)
    return ob


def frame_matrix(pos, fwd, up):
    """ローカル-Yをfwd、+Zをupに向ける変換行列"""
    y = -fwd.normalized()
    z = (up - y * up.dot(y)).normalized()
    x = y.cross(z).normalized()
    return Matrix.Translation(pos) @ Matrix((x, y, z)).transposed().to_4x4()


def ik2(root, target, l1, l2, pole):
    """2ボーンIK：根元・目標・長さ・曲げる向きから中間関節と先端の位置を返す"""
    d = target - root
    dist = min(d.length, (l1 + l2) * 0.995)
    dn = d.normalized()
    ca = max(-1.0, min(1.0, (l1 * l1 + dist * dist - l2 * l2) / (2 * l1 * dist)))
    a = math.acos(ca)
    p = (pole - dn * pole.dot(dn)).normalized()
    return root + dn * (math.cos(a) * l1) + p * (math.sin(a) * l1), root + dn * dist


def head_deform(co):
    t = max(0.0, -co.z / HEAD_R)
    taper = 1.0 - CHIN_TAPER * t ** 2.2
    cheek = 1.0 + CHEEK_PUFF * math.exp(-((t - 0.45) / 0.25) ** 2)
    z = co.z * (1.0 - LOWER_FACE_SHORT * t) if co.z < 0 else co.z
    return Vector((co.x * HEAD_WIDTH * taper * cheek, co.y * HEAD_DEPTH * (1 - 0.4 * CHIN_TAPER * t ** 2.2), z))


def hp(az_deg, el_deg, k=1.0):
    """頭の表面上の点（az=0が正面、度数）"""
    az, el = math.radians(az_deg), math.radians(el_deg)
    d = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))) * HEAD_R
    return HEAD_C + head_deform(d) * k


def skin_obj(name, nodes, edges, radii, root=0):
    """Skinモディファイアのベースメッシュ"""
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(n) for n in nodes], edges, [])
    ob = link(bpy.data.objects.new(name, me))
    sk = ob.modifiers.new("Skin", 'SKIN')
    sk.use_smooth_shade = True
    sk.branch_smoothing = 0.6
    sv = ob.data.skin_vertices[0].data
    for i, r in enumerate(radii):
        sv[i].radius = (r, r) if isinstance(r, (int, float)) else tuple(r)
        sv[i].use_root = (i == root)
    return ob


def catmull(points, n=8):
    pts = [points[0]] + list(points) + [points[-1]]
    out = []
    segs = len(points) - 1
    for i in range(segs):
        p0, p1, p2, p3 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
        for j in range(n):
            t = j / n
            out.append((0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                               + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3), (i + t) / segs))
    out.append((points[-1], 1.0))
    return out


def interp(vals, t):
    x = t * (len(vals) - 1)
    i = min(int(x), len(vals) - 2)
    return vals[i] * (1 - (x - i)) + vals[i + 1] * (x - i)


def sweep_into(bm, points, widths, thicks, center, segs=10, n=8):
    """
    点列に沿って楕円断面を掃引し、房などのメッシュをbmeshに追加する。
    centerは向きの基準（Vector1つ、または点ごとのリスト）。幅方向がcenterからの外向きに直交する。
    """
    samples = catmull(points, n)
    csamp = catmull(center, n) if isinstance(center, (list, tuple)) else None
    rings = []
    for i, (p, t) in enumerate(samples):
        a = samples[max(i - 1, 0)][0]
        b = samples[min(i + 1, len(samples) - 1)][0]
        tan = (b - a).normalized()
        c = csamp[i][0] if csamp else center
        radial = p - c
        radial = radial - tan * radial.dot(tan)
        if radial.length < 1e-7:
            radial = Vector((0, -1, 0)) - tan * tan.y
        radial.normalize()
        side = tan.cross(radial).normalized()
        w, th = interp(widths, t), interp(thicks, t)
        ring = []
        for k in range(segs):
            ang = 2 * math.pi * k / segs
            cc, ss = math.cos(ang), math.sin(ang)
            ring.append(bm.verts.new(p + side * (cc * w) + radial * (ss * th - 0.35 * th * cc * cc)))
        rings.append(ring)
    uvl = bm.loops.layers.uv.verify()        # 毛束UV：U=幅方向(-1..1を0..1へ)、V=根元→毛先
    ucol = [0.5 + 0.5 * math.cos(2 * math.pi * k / segs) for k in range(segs)]
    nt_ = len(rings) - 1
    for i, (r0, r1) in enumerate(zip(rings[:-1], rings[1:])):
        for k in range(segs):
            f = bm.faces.new((r1[k], r1[(k + 1) % segs], r0[(k + 1) % segs], r0[k]))
            for lp, (kk, ii) in zip(f.loops, ((k, i + 1), ((k + 1) % segs, i + 1), ((k + 1) % segs, i), (k, i))):
                lp[uvl].uv = (ucol[kk], ii / nt_)
    for ring, p, vv in ((rings[0], samples[0][0], 0.0), (rings[-1], samples[-1][0], 1.0)):
        cv = bm.verts.new(p)
        for k in range(segs):
            f = bm.faces.new((ring[k], ring[(k + 1) % segs], cv))
            for lp, uu in zip(f.loops, (ucol[k], ucol[(k + 1) % segs], 0.5)):
                lp[uvl].uv = (uu, vv)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)


def ellipsoid(name, radii, matrix, mat, sub=1, outline=OUTLINE_W, seg=(20, 14)):
    """楕円体のパーツ（手・ボタン・リボンの結び目など）"""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg[0], v_segments=seg[1], radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * radii[0], v.co.y * radii[1], v.co.z * radii[2]))
    ob = obj_from_bm(name, bm)
    ob.matrix_world = matrix
    return finish(ob, mat, sub, outline)


def box(name, size, matrix, mat, bevel=0.004, outline=OUTLINE_W):
    """面取りした箱（水鉄砲のパーツなど）"""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    ob = obj_from_bm(name, bm)
    ob.matrix_world = matrix
    set_mat(ob, mat)
    if bevel:
        add_bevel(ob, bevel)
    shade_smooth(ob)
    if outline:
        add_outline(ob, width=outline)
    return ob


def cylinder(name, r1, r2, depth, matrix, mat, bevel=0.003, outline=OUTLINE_W, seg=28):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r1, radius2=r2, depth=depth)
    ob = obj_from_bm(name, bm)
    ob.matrix_world = matrix
    set_mat(ob, mat)
    if bevel:
        add_bevel(ob, bevel)
    shade_smooth(ob)
    if outline:
        add_outline(ob, width=outline)
    return ob


def torus(name, R, r, matrix, mat, outline=OUTLINE_W, a0=0.0, a1=360.0, su=32, sv=10, wave=0.0, nwave=0):
    """トーラス（部分も可）。waveでフリル状に波打たせる"""
    bm = bmesh.new()
    closed = abs(a1 - a0) >= 360
    nu = su if closed else su + 1
    grid = []
    for i in range(nu):
        a = math.radians(a0 + (a1 - a0) * i / su)
        rr = R * (1 + wave * math.sin(nwave * a)) if nwave else R
        grid.append([bm.verts.new(((rr + r * math.cos(2 * math.pi * j / sv)) * math.cos(a),
                                   (rr + r * math.cos(2 * math.pi * j / sv)) * math.sin(a),
                                   r * math.sin(2 * math.pi * j / sv))) for j in range(sv)])
    for i in range(su if closed else su):
        g0, g1 = grid[i], grid[(i + 1) % nu]
        for j in range(sv):
            bm.faces.new((g0[j], g1[j], g1[(j + 1) % sv], g0[(j + 1) % sv]))
    ob = obj_from_bm(name, bm)
    ob.matrix_world = matrix
    return finish(ob, mat, 1, outline)


# --- 顔パーツの平面形状（XZ平面） ---

def disc_bm(rx, rz, cx=0.0, cz=0.0, rings=5, segs=32, flat_top=None, bm=None):
    bm = bm or bmesh.new()
    cv = bm.verts.new((cx, 0, cz))
    rl = []
    for r in range(1, rings + 1):
        f = r / rings
        ring = []
        for i in range(segs):
            a = 2 * math.pi * i / segs
            z = rz * f * math.sin(a)
            if flat_top is not None and z > 0:
                z *= flat_top
            ring.append(bm.verts.new((cx + rx * f * math.cos(a), 0, cz + z)))
        rl.append(ring)
    for i in range(segs):
        bm.faces.new((cv, rl[0][i], rl[0][(i + 1) % segs]))
    for a, b in zip(rl[:-1], rl[1:]):
        for i in range(segs):
            bm.faces.new((a[i], b[i], b[(i + 1) % segs], a[(i + 1) % segs]))
    return bm


def band_bm(rx, rz, a0, a1, width, cx=0.0, cz=0.0, segs=24, rows=2, tip=0.15, bm=None):
    bm = bm or bmesh.new()
    grid = []
    for i in range(segs + 1):
        t = i / segs
        a = math.radians(a0 + (a1 - a0) * t)
        w = width * (tip + (1 - tip) * math.sin(math.pi * t) ** 0.6) if tip < 1 else width
        p = Vector((cx + rx * math.cos(a), 0, cz + rz * math.sin(a)))
        nrm = Vector((math.cos(a) / rx, 0, math.sin(a) / rz)).normalized()
        grid.append([bm.verts.new(p + nrm * ((j / rows - 0.5) * w)) for j in range(rows + 1)])
    for i in range(segs):
        for j in range(rows):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    return bm


def strip_bm(pts2d, w0, w1, rows=2, bm=None):
    """2D折れ線に沿った帯（先細り）"""
    bm = bm or bmesh.new()
    pts = [Vector((p[0], 0, p[1])) for p in pts2d]
    grid = []
    for i, p in enumerate(pts):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, len(pts) - 1)]
        d = (b - a).normalized()
        nrm = Vector((-d.z, 0, d.x))
        t = i / (len(pts) - 1)
        w = w0 * (1 - t) + w1 * t
        grid.append([bm.verts.new(p + nrm * ((j / rows - 0.5) * w)) for j in range(rows + 1)])
    for i in range(len(pts) - 1):
        for j in range(rows):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    return bm


def star_bm(r, cx, cz, inner=0.32, points=4):
    bm = bmesh.new()
    c = bm.verts.new((cx, 0, cz))
    vs = [bm.verts.new((cx + (r if i % 2 == 0 else r * inner) * math.cos(math.pi / 2 + math.pi * i / points), 0,
                        cz + (r if i % 2 == 0 else r * inner) * math.sin(math.pi / 2 + math.pi * i / points)))
          for i in range(points * 2)]
    for i in range(len(vs)):
        bm.faces.new((c, vs[i], vs[(i + 1) % len(vs)]))
    return bm


def wrap_on(ob, target, offset):
    sw = ob.modifiers.new("Shrinkwrap", 'SHRINKWRAP')
    sw.target = target
    sw.wrap_method = 'PROJECT'
    sw.use_project_y = True
    sw.use_negative_direction = True
    sw.use_positive_direction = True
    sw.offset = offset
    return sw


# =====================================================================
# シーン初期化
# =====================================================================

def reset_scene():
    """シーンを空にして毎回同じ状態から作り直す"""
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.lights,
                 bpy.data.cameras, bpy.data.worlds, bpy.data.node_groups):
        for d in list(coll):
            try:
                coll.remove(d)
            except Exception:
                pass
    for c in list(bpy.context.scene.collection.children):
        bpy.data.collections.remove(c)


# =====================================================================
# マテリアル
# =====================================================================

MATS = {}


def _new_mat(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    MATS[name] = mat
    return mat, mat.node_tree


def _connect(nt, src, dst):
    if isinstance(src, (float, int, tuple)):
        dst.default_value = src
    else:
        nt.links.new(src, dst)


def _mix(nt, fac, a, b, blend='MIX'):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = 'RGBA'
    n.blend_type = blend
    n.clamp_result = False
    _connect(nt, fac, n.inputs[0])
    _connect(nt, a, [s for s in n.inputs if s.name == "A" and s.type == 'RGBA'][0])
    _connect(nt, b, [s for s in n.inputs if s.name == "B" and s.type == 'RGBA'][0])
    return [s for s in n.outputs if s.type == 'RGBA'][0]


def _ramp(nt, fac, stops, interp='CONSTANT'):
    r = nt.nodes.new("ShaderNodeValToRGB")
    cr = r.color_ramp
    cr.interpolation = interp
    cr.elements[0].position, cr.elements[0].color = stops[0]
    cr.elements[1].position, cr.elements[1].color = stops[-1]
    for pos, col in stops[1:-1]:
        cr.elements.new(pos).color = col
    _connect(nt, fac, r.inputs["Fac"])
    return r.outputs["Color"]


def _math(nt, op, a, b=0.0):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    _connect(nt, a, n.inputs[0])
    _connect(nt, b, n.inputs[1])
    return n.outputs["Value"]


def _xyz(nt):
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    return sep.outputs["X"], sep.outputs["Y"], sep.outputs["Z"]


def _map(nt, val, a, b):
    m = nt.nodes.new("ShaderNodeMapRange")
    m.clamp = True
    _connect(nt, val, m.inputs["Value"])
    m.inputs["From Min"].default_value = a
    m.inputs["From Max"].default_value = b
    return m.outputs["Result"]


def _emit_out(nt, col):
    emi = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    _connect(nt, col, emi.inputs["Color"])
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])


def toon(name, base, shadow=None, threshold=SHADOW_THRESHOLD, rim=RIM_STRENGTH, rim_hex="#FFE3F4",
         grad=None, ring=None, spec=0.0, edge=None):
    """
    トゥーン：Diffuse → Shader to RGB → ColorRamp(CONSTANT) で明暗を2値化し、影色/基本色を切替。
    rim=縁の明るさ、grad=(毛先色, 毛先影色, 開始Z, 終了Z)、ring=(色, 中心Z, 幅, ギザ数, ギザ高さ)、
    spec=金属っぽいハイライト、edge=(色, 幅)：面が横を向くところを暗くして毛束の境目に線を出す
    """
    mat, nt = _new_mat(name)
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    nt.links.new(dif.outputs["BSDF"], s2r.inputs["Shader"])
    lit = _ramp(nt, s2r.outputs["Color"], [(0.0, (0, 0, 0, 1)), (threshold, (1, 1, 1, 1))])
    b, sh = hex2lin(base), hex2lin(shadow or auto_shadow_hex(base))
    if grad:
        _, _, z = _xyz(nt)
        g = _ramp(nt, _map(nt, z, grad[2], grad[3]), [(0.0, (0, 0, 0, 1)), (1.0, (1, 1, 1, 1))], 'EASE')
        b = _mix(nt, g, b, hex2lin(grad[0]))
        sh = _mix(nt, g, sh, hex2lin(grad[1]))
    col = _mix(nt, lit, sh, b)
    if spec > 0:
        gl = nt.nodes.new("ShaderNodeBsdfGlossy")
        gl.inputs["Roughness"].default_value = 0.25
        s2 = nt.nodes.new("ShaderNodeShaderToRGB")
        nt.links.new(gl.outputs[0], s2.inputs["Shader"])
        hi = _ramp(nt, s2.outputs["Color"], [(0.0, (0, 0, 0, 1)), (0.6, (spec, spec, spec, 1))])
        col = _mix(nt, hi, col, (1, 1, 0.9, 1))
    if rim > 0:
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.35
        r = _ramp(nt, lw.outputs["Facing"], [(0.0, (0, 0, 0, 1)), (0.80, (rim, rim, rim, 1))])
        col = _mix(nt, r, col, hex2lin(rim_hex))
    if ring:
        # 天使の輪：頭のまわりの角度でギザギザ（下向きのV字が並ぶ）にした帯
        x, y, z = _xyz(nt)
        cx, cy = ring[5]
        az = _math(nt, 'ARCTAN2', _math(nt, 'SUBTRACT', x, cx), _math(nt, 'SUBTRACT', cy, y))
        saw = _math(nt, 'PINGPONG', _math(nt, 'MULTIPLY', az, ring[3] / (2 * math.pi)), 0.5)   # 0..0.5の三角波
        zz = _math(nt, 'ADD', z, _math(nt, 'MULTIPLY', _math(nt, 'POWER', _math(nt, 'MULTIPLY', saw, 2.0), 2.0), ring[4]))
        band = _math(nt, 'MULTIPLY', _math(nt, 'GREATER_THAN', zz, ring[1] - ring[2]),     # 下側だけギザギザ
                     _math(nt, 'LESS_THAN', z, ring[1] + ring[2]))
        lw2 = nt.nodes.new("ShaderNodeLayerWeight")
        lw2.inputs["Blend"].default_value = 0.4
        face = _ramp(nt, lw2.outputs["Facing"], [(0.0, (1, 1, 1, 1)), (0.6, (0, 0, 0, 1))])
        col = _mix(nt, _math(nt, 'MULTIPLY', band, face), col, hex2lin(ring[0]))
    if edge:
        # 毛束UVのU（幅方向）の両端に暗い線：重なった毛束の境目がイラストの線のように見える
        uvn = nt.nodes.new("ShaderNodeUVMap")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(uvn.outputs["UV"], sep.inputs[0])
        across = _math(nt, 'ABSOLUTE', _math(nt, 'SUBTRACT', _math(nt, 'MULTIPLY', sep.outputs["X"], 2.0), 1.0))
        e = _math(nt, 'GREATER_THAN', across, 1.0 - edge[1])
        col = _mix(nt, e, col, _mix(nt, 1.0, col, hex2lin(edge[0]), 'MULTIPLY'))
    _emit_out(nt, col)
    return mat


def flat(name, hex_col, mul=1.0):
    mat, nt = _new_mat(name)
    _emit_out(nt, hex2lin(hex_col, mul=mul))
    return mat


def gradient_flat(name, stops):
    """オブジェクトの下→上でグラデーション（虹彩）"""
    mat, nt = _new_mat(name)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    _emit_out(nt, _ramp(nt, sep.outputs["Z"], [(p, hex2lin(c)) for p, c in stops], 'LINEAR'))
    return mat


def outline_mat(name, hex_col):
    mat = flat(name, hex_col)
    mat.use_backface_culling = True
    if hasattr(mat, "use_backface_culling_shadow"):
        mat.use_backface_culling_shadow = True
    if hasattr(mat, "shadow_method"):
        try:
            mat.shadow_method = 'NONE'
        except Exception:
            pass
    return mat


def floor_mat():
    """ネオンタイルの床：白と水色の市松＋光るピンクの目地。キャラの影もトゥーンで落とす"""
    mat, nt = _new_mat("Floor")
    T = 0.44
    x, y, _ = _xyz(nt)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    chk = nt.nodes.new("ShaderNodeTexChecker")
    chk.inputs["Scale"].default_value = 1.0 / T
    chk.inputs["Color1"].default_value = hex2lin(COL["floor_a"])
    chk.inputs["Color2"].default_value = hex2lin(COL["floor_b"])
    nt.links.new(geo.outputs["Position"], chk.inputs["Vector"])
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    nt.links.new(dif.outputs["BSDF"], s2r.inputs["Shader"])
    lit = _ramp(nt, s2r.outputs["Color"], [(0.0, (0, 0, 0, 1)), (0.28, (1, 1, 1, 1))])
    col = _mix(nt, lit, _mix(nt, 1.0, chk.outputs["Color"], hex2lin("#B8A2E0"), 'MULTIPLY'), chk.outputs["Color"])
    dx = _math(nt, 'PINGPONG', _math(nt, 'DIVIDE', x, T), 0.5)
    dy = _math(nt, 'PINGPONG', _math(nt, 'DIVIDE', y, T), 0.5)
    d = _math(nt, 'MINIMUM', dx, dy)
    glow = _math(nt, 'MULTIPLY', _math(nt, 'LESS_THAN', d, 0.07), 0.45)      # 目地のにじみ
    col = _mix(nt, glow, col, hex2lin(COL["floor_line"]))
    col = _mix(nt, _math(nt, 'LESS_THAN', d, 0.022), col, hex2lin(COL["floor_line"], mul=NEON_GLOW))
    _emit_out(nt, col)
    return mat


def setup_materials():
    """全パーツのマテリアル"""
    toon("Skin", COL["skin"], COL["skin_sh"], threshold=SKIN_SHADOW_THRESHOLD, rim=RIM_STRENGTH * 0.7)
    hz = (COL["hair_tip"], COL["hair_tip_sh"], HEAD_C.z - HEAD_R * 0.4, PELVIS.z - 0.05)
    toon("Hair", COL["hair"], COL["hair_sh"], grad=hz, rim=RIM_STRENGTH * 0.5, edge=(COL["hair_edge"], HAIR_EDGE),
         ring=(COL["hair_ring"], HEAD_C.z + HEAD_R * 0.50, HEAD_R * 0.04, RING_ZIGZAG, HEAD_R * 0.13, (HEAD_C.x, HEAD_C.y)))
    toon("HairCap", COL["hair_sh"], "#5A4AA6", rim=0.0)
    toon("HairInner", COL["hair_sh"], "#5A4AA6", grad=(COL["hair_tip_sh"], "#9A5AA6", hz[2], hz[3]), rim=0.0)
    toon("Blouse", COL["blouse"], COL["blouse_sh"])
    toon("Ribbon", COL["ribbon"], COL["ribbon_sh"])
    toon("Skirt", COL["skirt"], COL["skirt_sh"])
    toon("SkirtLine", COL["skirt_line"])
    toon("Black", COL["black"], COL["black_sh"], rim=0.25, rim_hex="#9A86D8")
    toon("Gold", COL["gold"], COL["gold_sh"], spec=0.9)
    toon("Beret", COL["beret"], COL["beret_sh"])
    toon("Phones", COL["phones"])
    toon("SockW", COL["sock_w"], COL["shoe_sh"])
    toon("SockBand", COL["sock_band"])
    toon("SockLine", COL["sock_line"])
    toon("Shoe", COL["shoe"], COL["shoe_sh"])
    toon("GunPink", COL["gun_pink"], COL["gun_pink_sh"])
    toon("GunCyan", COL["gun_cyan"], COL["gun_cyan_sh"])
    toon("GunHot", COL["gun_hot"])
    toon("GunWhite", COL["gun_white"], COL["shoe_sh"])
    toon("Duck", COL["duck"])
    flat("Bore", COL["bore"])
    flat("EyeWhite", COL["eye_white"])
    flat("EyeShadow", COL["eye_shadow"])
    gradient_flat("Iris", [(0.0, COL["iris_low"]), (0.40, COL["iris_mid"]), (0.80, COL["iris_top"]), (1.0, COL["iris_top"])])
    flat("IrisRing", COL["iris_ring"])
    flat("Pupil", COL["pupil"])
    flat("Highlight", "#FFFFFF")
    flat("HeartHL", "#FFC2E2")
    flat("Lash", COL["lash"])
    flat("LashLow", COL["lash_low"])
    flat("Mouth", COL["mouth"])
    flat("Teeth", COL["teeth"])
    flat("LipLine", COL["lip_line"])
    flat("Nose", COL["nose"])
    flat("Blush", COL["blush"])
    flat("BlushLine", COL["blush_line"])
    flat("Wall", COL["wall"])
    flat("NeonA", COL["neon_a"], mul=NEON_GLOW)
    flat("NeonB", COL["neon_b"], mul=1.6)
    flat("Screen", "#3A2E66")
    floor_mat()
    outline_mat("Outline", COL["outline"])
    outline_mat("OutlineHair", COL["outline_hair"])


# =====================================================================
# 骨格（IKでポーズを組む）
# =====================================================================

def joints():
    """骨盤・上体の向きと手足の目標位置から全関節を計算する"""
    J = {"pelvis": PELVIS, "waist": PELVIS + UP * (TORSO_LEN * 0.34), "chest": PELVIS + UP * (TORSO_LEN * 0.64),
         "neck": NECK, "neck_top": HEAD_C - Vector((0, -0.01, HEAD_R * 0.55))}
    side_ax = _lean @ Vector((1, 0, 0))
    for tag, sd in (("R", -1), ("L", 1)):
        J[f"shoulder.{tag}"] = NECK - UP * 0.025 + side_ax * (sd * 0.085)
        J[f"hip.{tag}"] = PELVIS + side_ax * (sd * 0.058) - UP * 0.03
    # 腕：右手はグリップ、左手はその下から支える
    wr_R = GUN_GRIP + Vector((0.025, 0.05, -0.035))
    wr_L = GUN_GRIP + Vector((0.035, 0.045, -0.060))
    J["elbow.R"], J["wrist.R"] = ik2(J["shoulder.R"], wr_R, UPPER_ARM, FOREARM, Vector((-0.6, 0.3, -1.0)))
    J["elbow.L"], J["wrist.L"] = ik2(J["shoulder.L"], wr_L, UPPER_ARM, FOREARM, Vector((0.5, 0.2, -1.0)))
    J["knee.R"], J["ankle.R"] = ik2(J["hip.R"], ANKLE_R, THIGH, SHIN, KNEE_POLE_R)
    J["knee.L"], J["ankle.L"] = ik2(J["hip.L"], ANKLE_L, THIGH, SHIN, KNEE_POLE_L)
    return J


# =====================================================================
# 体
# =====================================================================

def create_body(J):
    """体のベースメッシュ（Skin → Subdivision Surface）"""
    R = {"neck_top": 0.020, "neck": 0.024, "chest": (0.064, 0.050), "waist": (0.052, 0.042),
         "pelvis": (0.066, 0.052), "shoulder": 0.026, "elbow": 0.020, "wrist": 0.016,
         "hip": 0.058, "knee": 0.043, "ankle": 0.026}
    for k in ("shoulder", "elbow", "wrist", "hip", "knee", "ankle"):   # 手足をむっちりめに
        R[k] *= LIMB_THICK
    names = ["neck_top", "neck", "chest", "waist", "pelvis"]
    edges = [(0, 1), (1, 2), (2, 3), (3, 4)]
    for tag in ("R", "L"):
        b = len(names)
        names += [f"shoulder.{tag}", f"elbow.{tag}", f"wrist.{tag}"]
        edges += [(1, b), (b, b + 1), (b + 1, b + 2)]
        b = len(names)
        names += [f"hip.{tag}", f"knee.{tag}", f"ankle.{tag}"]
        edges += [(4, b), (b, b + 1), (b + 1, b + 2)]
    body = skin_obj("Body", [J[n] for n in names], edges, [R[n.split(".")[0]] for n in names], root=4)
    return [finish(body, "Skin", smooth=False)]


def gun_frame():
    """水鉄砲の向き（ローカル-Yが銃口方向）。カメラから少し左上へずらして狙う"""
    cam_pos = CAM_MAIN["loc"]
    fwd = ((cam_pos - GUN_GRIP).normalized() + GUN_AIM_OFFSET).normalized()
    return frame_matrix(GUN_GRIP, fwd, Vector((0.15, 0.0, 1.0)))


def create_hands(J, gm):
    """右手：黒い指なし手袋＋フリルの袖口でグリップを握る。左手：素手で下から支える"""
    parts = []
    fwd = -(gm.to_3x3() @ Vector((0, 1, 0)))
    up = gm.to_3x3() @ Vector((0, 0, 1))
    grip_ax = (-up * 0.9 + (-fwd) * 0.3).normalized()      # グリップは少し後ろへ傾いた下向き
    # 右手の拳（手袋）
    m = frame_matrix(GUN_GRIP + up * -0.005, fwd, -grip_ax)
    parts.append(ellipsoid("Glove.R", (0.030, 0.036, 0.040), m, "Black"))
    # 指（グリップの前側に4本、指なし手袋なので肌色）
    side = fwd.cross(up).normalized()
    for i in range(4):
        p = GUN_GRIP + fwd * 0.026 + grip_ax * (-0.02 + i * 0.015) - side * 0.004
        parts.append(ellipsoid(f"Finger.R{i}", (0.010, 0.016, 0.0075), frame_matrix(p, side, -grip_ax), "Skin"))
    parts.append(ellipsoid("Thumb.R", (0.009, 0.020, 0.009),
                           frame_matrix(GUN_GRIP + up * 0.028 + side * 0.022, fwd, up), "Skin"))
    # 手袋の袖口フリル
    wr = J["wrist.R"]
    d = (J["wrist.R"] - J["elbow.R"]).normalized()
    fm = Matrix.Translation(wr + d * 0.004) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    parts.append(torus("GloveFrill.R", 0.024, 0.008, fm, "Black", wave=0.12, nwave=14))
    # 左手（拳）
    dl = (J["wrist.L"] - J["elbow.L"]).normalized()
    parts.append(ellipsoid("Hand.L", (0.030, 0.026, 0.038),
                           frame_matrix(J["wrist.L"] + dl * 0.032, Vector((0, -0.3, 1.0)), dl), "Skin"))
    return parts


# =====================================================================
# 頭・顔
# =====================================================================

def create_head():
    """頭部メッシュ＋目（白目・虹彩・瞳孔・ハイライト・まつ毛）・ギザ歯の口・ほっぺ"""
    parts = []
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=36, v_segments=22, radius=HEAD_R)
    for v in bm.verts:
        v.co = head_deform(v.co)
    head = obj_from_bm("Head", bm)
    head.location = HEAD_C
    parts.append(finish(head, "Skin"))

    def fp(name, bm_, az, el, layer, mat):
        ob = obj_from_bm(name, bm_)
        n = (hp(az, el) - HEAD_C).normalized()
        ob.location = hp(az, el) + n * 0.015
        ob.rotation_euler = (-math.radians(el), 0.0, math.radians(az))
        set_mat(ob, mat)
        wrap_on(ob, head, 0.0009 * layer)
        parts.append(ob)

    R = HEAD_R
    ew, eh = EYE_W * R, EYE_H * R
    iw, ih = ew * IRIS_SCALE, eh * IRIS_SCALE
    icz = -eh * 0.10
    for sd in (-1, 1):
        az = EYE_AZ_DEG * sd
        tag = "R" if sd < 0 else "L"
        el = EYE_EL_DEG
        # ジト目気味：上側を平らにして目尻を少し上げる
        fp(f"EyeWhite.{tag}", disc_bm(ew, eh, flat_top=0.70), az, el, 1, "EyeWhite")
        fp(f"EyeShadow.{tag}", band_bm(ew * 0.88, eh * 0.62, 15, 165, eh * 0.26, tip=0.4), az, el, 2, "EyeShadow")
        fp(f"Iris.{tag}", disc_bm(iw, ih, cz=icz), az, el, 3, "Iris")
        fp(f"IrisRing.{tag}", band_bm(iw, ih, 0, 360, iw * 0.09, cz=icz, segs=48, tip=1.0), az, el, 4, "IrisRing")
        fp(f"Pupil.{tag}", disc_bm(iw * 0.36, ih * 0.44, cz=icz + ih * 0.05), az, el, 4, "Pupil")
        # ハイライト：ピンクのハート風（丸2つ）＋白い丸＋星
        hb = disc_bm(iw * 0.16, ih * 0.13, cx=-iw * 0.12, cz=icz + ih * 0.02, rings=2)
        disc_bm(iw * 0.16, ih * 0.13, cx=iw * 0.10, cz=icz + ih * 0.02, rings=2, bm=hb)
        fp(f"HeartHL.{tag}", hb, az, el, 5, "HeartHL")
        fp(f"HighlightA.{tag}", disc_bm(iw * 0.28, ih * 0.22, cx=-iw * 0.36, cz=icz + ih * 0.38, rings=3),
           az, el, 6, "Highlight")
        fp(f"HighlightB.{tag}", disc_bm(iw * 0.12, ih * 0.10, cx=iw * 0.42, cz=icz - ih * 0.42, rings=2),
           az, el, 6, "Highlight")
        fp(f"Sparkle.{tag}", star_bm(iw * 0.20, iw * 0.34, icz + ih * 0.22), az, el, 6, "Highlight")
        # 上まつ毛：太く、目尻で跳ねる。毛先を数本
        lash = band_bm(ew * 1.06, eh * 0.78, 6, 174, 0.085 * R, cz=eh * 0.06, tip=0.3)
        o = 180 if sd < 0 else 0
        ox = -ew * 1.04 * (1 if sd < 0 else -1)
        ox = ew * 1.04 * sd
        band_bm(ew * 1.10, eh * 0.80, o - 12 * sd, o + 25 * sd, 0.06 * R, segs=8, tip=0.2, bm=lash)
        for k, (dx, dz, ex, ez) in enumerate(((0.0, 0.10, 0.40, 0.30), (-0.12, 0.40, 0.18, 0.62), (-0.32, 0.55, -0.10, 0.80))):
            strip_bm([(ox + sd * dx * ew, dz * eh), (ox + sd * (dx + ex) * ew * 0.9, (dz + ez * 0.5) * eh),
                      (ox + sd * ex * ew, ez * eh)], 0.040 * R, 0.002, bm=lash)
        fp(f"Lash.{tag}", lash, az, el, 7, "Lash")
        # 下まつ毛
        a0, a1 = (192, 250) if sd < 0 else (290, 348)
        fp(f"LashLow.{tag}", band_bm(ew * 1.0, eh * 0.98, a0, a1, 0.026 * R, segs=10, tip=0.2), az, el, 5, "LashLow")
        # ほっぺ（大きめ）＋斜線
        fp(f"Blush.{tag}", disc_bm(0.14 * R, 0.065 * R, rings=3), 36 * sd, -38, 1, "Blush")
        lines = bmesh.new()
        for i in range(-2, 3):
            x0 = i * 0.030 * R
            strip_bm([(x0 - 0.010 * R, -0.024 * R), (x0 + 0.012 * R, 0.026 * R)], 0.008 * R, 0.003 * R, bm=lines)
        fp(f"BlushLine.{tag}", lines, 36 * sd, -38, 2, "BlushLine")
    fp("BlushNose", disc_bm(0.08 * R, 0.03 * R, rings=3), 0, -36, 1, "Blush")
    fp("Nose", disc_bm(0.012 * R, 0.008 * R, rings=2), 0, -37, 2, "Nose")

    # --- ギザ歯のにやり口 ---
    w, h = GRIN_W * R, GRIN_H * R
    curve = 0.035 * R

    def top(x):
        return curve * (x / w) ** 2

    def bot(x):
        return top(x) - h * max(0.0, 1 - (x / w) ** 2) ** 0.8

    N = TEETH * 2
    xs = [-w + 2 * w * i / N for i in range(N + 1)]
    m = bmesh.new()
    cols = []
    for x in xs:
        cols.append([m.verts.new((x, 0, top(x) + (bot(x) - top(x)) * j / 4)) for j in range(5)])
    for i in range(N):
        for j in range(4):
            m.faces.new((cols[i][j], cols[i + 1][j], cols[i + 1][j + 1], cols[i][j + 1]))
    fp("Mouth", m, 0, MOUTH_EL_DEG, 2, "Mouth")
    teeth = bmesh.new()
    for upper in (True, False):
        cs = []
        for i, x in enumerate(xs):
            gap = top(x) - bot(x)
            tooth = min(h * (0.55 if i % 2 else 0.12), gap * 0.5)
            if upper:
                a, b = top(x), top(x) - tooth
            else:
                a, b = bot(x), bot(x) + tooth
            cs.append((teeth.verts.new((x, 0, a)), teeth.verts.new((x, 0, b))))
        for i in range(N):
            teeth.faces.new((cs[i][0], cs[i + 1][0], cs[i + 1][1], cs[i][1]))
    fp("Teeth", teeth, 0, MOUTH_EL_DEG, 3, "Teeth")
    lip = strip_bm([(x, top(x)) for x in xs], 0.010 * R, 0.010 * R)
    strip_bm([(x, bot(x)) for x in xs], 0.008 * R, 0.008 * R, bm=lip)
    fp("LipLine", lip, 0, MOUTH_EL_DEG, 4, "LipLine")
    return parts


# =====================================================================
# 髪
# =====================================================================

def create_hair():
    """キャップ＋前髪（片目を隠す）＋横髪＋後ろ髪＋カールするツインテール"""
    rnd = random.Random(HAIR_SEED)
    J_ = lambda a=1.0: rnd.uniform(-a, a)
    parts = []

    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=36, v_segments=22, radius=HEAD_R)
    kill = []
    for v in bm.verts:
        d = v.co.normalized()
        az = abs(math.degrees(math.atan2(d.x, -d.y)))
        el = math.degrees(math.asin(max(-1, min(1, d.z))))
        cut = 30 if az < 70 else (30 - (az - 70) / 40 * 50 if az < 110 else -20 - (az - 110) / 70 * 30)
        if el < cut:
            kill.append(v)
        else:
            v.co = head_deform(v.co) * 1.03
    bmesh.ops.delete(bm, geom=kill, context='VERTS')
    cap = obj_from_bm("Hair_Cap", bm)        # 土台（少し暗い色。毛束の隙間から見えて奥行きになる）
    cap.location = HEAD_C
    shade_smooth(cap)
    set_mat(cap, "HairCap")
    add_solidify(cap, 0.010, -1)
    add_subsurf(cap)
    add_outline(cap, MATS["OutlineHair"])
    parts.append(cap)

    W, T = HAIR_W, HAIR_T

    def layer(name, strands, mat="Hair", outline=True):
        b = bmesh.new()
        for s in strands:
            sweep_into(b, s[0], s[1], s[2], s[3] if len(s) > 3 else HEAD_C)
        ob = obj_from_bm(name, b)
        shade_smooth(ob)
        set_mat(ob, mat)
        add_subsurf(ob, 1)
        if outline:
            add_outline(ob, MATS["OutlineHair"], OUTLINE_W * 0.8)
        parts.append(ob)

    # --- 頭頂部の毛束：分け目のつむじから放射状に流れ、つるっとしたヘルメット感を消す ---
    crown = []
    whorl = hp(PART_DEG * 0.6, 84, 1.0)
    for i in range(CROWN_STRANDS):
        a = PART_DEG + 55 + (360 - 110) * i / (CROWN_STRANDS - 1) + J_(4)   # 前髪のある正面以外をぐるっと
        a = (a + 180) % 360 - 180
        el_end = (-35 if abs(a) > 100 else -5) + J_(6)
        k = rnd.uniform(1.06, 1.10)
        pts = [whorl, hp(a * 0.7 + PART_DEG * 0.3, 66, k - 0.04), hp(a, 42, k),
               hp(a + J_(3), 12, k + 0.01), hp(a + J_(4), el_end, k + 0.02)]
        w = W * rnd.uniform(1.8, 2.5)
        crown.append((pts, [w * 0.2, w * 0.8, w, w * 0.9, w * 0.05], [T * 0.6, T, T * 1.1, T, T * 0.3]))
    layer("Hair_Crown", crown)

    # --- 前髪：分け目（画面右寄り）から画面左へ流れ、画面左の目を覆う ---
    front = []
    n = 20
    for i in range(n):
        f = i / (n - 1)
        a_tip = 66 - 132 * f + J_(3)          # 画面右(+)→左(-)
        da = a_tip - PART_DEG
        if a_tip < -2:                          # 目を隠す側：長く重く
            tip_el = -30 - 6 * max(0.0, 1 - abs(a_tip + 24) / 24) + J_(2)
            k_tip = 1.09
        elif a_tip < 14:                        # 目の間：細く長い房
            tip_el = -20 + J_(3)
            k_tip = 1.08
        else:                                   # 見える目の上：短め
            tip_el = 0 + J_(3)
            k_tip = 1.07
        if a_tip > 52:
            tip_el = -30 + J_(3)
        sw = -1 if da < 0 else 1
        pts = [hp(PART_DEG + da * 0.12, 80, 0.98),
               hp(PART_DEG + da * 0.55, 56, 1.11),
               hp(a_tip - sw * 4, 30, 1.13),
               hp(a_tip + sw * 1, (30 + tip_el) / 2, 1.12),
               hp(a_tip + sw * 6 + J_(2), tip_el, k_tip)]
        w = W * rnd.uniform(0.8, 1.3) * (1.2 if a_tip < -2 else 1.0)
        front.append((pts, [w * 0.6, w * 1.1, w, w * 0.8, w * 0.06], [T, T * 1.1, T, T * 0.8, T * 0.3]))
    layer("Hair_Front", front)

    # --- 横髪：顔の横から胸元まで垂れる房 ---
    side = []
    for sd in (-1, 1):
        for j, a in enumerate((64, 76, 90)):
            az = a * sd
            end = NECK + Vector((sd * (0.06 + 0.02 * j), -0.06 + 0.02 * j, -0.10 - 0.03 * j + J_(0.02)))
            pts = [hp(az * 0.85, 60, 0.99), hp(az, 10, 1.12), hp(az * 0.95, -45, 1.13), hp(az * 0.9, -75, 1.12), end]
            w = W * rnd.uniform(1.0, 1.3)
            side.append((pts, [w * 0.6, w, w, w * 0.8, w * 0.06], [T, T, T, T * 0.8, T * 0.3]))
    layer("Hair_Side", side)

    # --- 後ろ髪：背中へ長く ---
    back = []
    n = 16
    back_dir = (UP * -1)
    for i in range(n):
        a = 110 + (360 - 220) * i / (n - 1) + J_(2)
        az = math.radians(a)
        outv = Vector((math.sin(az), -math.cos(az), 0))
        end = PELVIS + Vector((0, 0.10, 0.10)) + outv * 0.13 + Vector((0, 0, J_(0.04)))
        pts = [hp(a, 75, 0.98), hp(a, 25, 1.14), hp(a, -25, 1.18),
               (hp(a, -25, 1.18) + end) * 0.5 + outv * 0.04, end]
        w = W * rnd.uniform(1.4, 1.9)
        back.append((pts, [w * 0.6, w, w * 1.1, w, w * 0.1], [T, T * 1.1, T * 1.2, T, T * 0.4]))
    layer("Hair_Back", back)
    inner = []
    for i in range(12):
        a = 80 + 200 * i / 11
        az = math.radians(a)
        outv = Vector((math.sin(az), -math.cos(az), 0))
        end = PELVIS + Vector((0, 0.08, 0.16)) + outv * 0.09
        inner.append(([hp(a, 30, 1.0), hp(a, -20, 1.08), end], [W * 1.6, W * 1.6, W * 0.4], [T] * 3))
    layer("Hair_Inner", inner, "HairInner", outline=False)

    # --- ツインテール：結び目から外へ跳ね、カールしながら垂れる束 ---
    for sd in (-1, 1):
        root = hp(112 * sd, 32, 1.04)
        L, SP = TWIN_LENGTH, TWIN_SPREAD
        ctr = [root,
               root + Vector((sd * SP * 0.30, 0.03, 0.06)),
               root + Vector((sd * SP * 0.70, 0.05, 0.00)),
               root + Vector((sd * SP * 0.95, 0.04, -L * 0.25)),
               root + Vector((sd * SP * 0.78, 0.00, -L * 0.50)),
               root + Vector((sd * SP * 1.12, 0.03, -L * 0.72)),
               root + Vector((sd * SP * 0.90, 0.00, -L * 0.92)),
               root + Vector((sd * SP * 1.00, -0.01, -L * 1.00))]
        rad = [r * HS for r in (0.014, 0.04, 0.065, 0.085, 0.08, 0.075, 0.06, 0.02)]
        # 芯（暗い色の太い束。毛束の隙間から背景が抜けないように）
        core_r = [r * 0.75 for r in rad]
        layer(f"Hair_TwinCore.{'L' if sd > 0 else 'R'}", [(ctr, core_r, core_r, ctr[0] + Vector((0, -1, 0)))],
              "HairInner", outline=False)
        strands = []
        nn = TWIN_STRANDS
        for k in range(nn):
            ang0 = 2 * math.pi * k / nn + J_(0.2)
            frac = rnd.uniform(0.75, 1.0)
            pts = []
            for i, c in enumerate(ctr):
                a = ctr[max(i - 1, 0)]
                b = ctr[min(i + 1, len(ctr) - 1)]
                tan = (b - a).normalized()
                u = tan.cross(Vector((0, 1, 0))).normalized()
                v = tan.cross(u).normalized()
                ang = ang0 + i * 0.9 * TWIN_CURL * sd
                pts.append(c + (u * math.cos(ang) + v * math.sin(ang)) * rad[i] * frac)
            # 束ごとに揺らぎ・長さの差をつけ、毛先はくるんと内側へ
            for i in range(3, len(pts)):
                pts[i] = pts[i] + Vector((sd * J_(0.025), J_(0.02), J_(0.02))) * (i / len(pts))
            last = pts[-1]
            pts[-1] = last + (ctr[-2] - last) * 0.35 * TWIN_CURL + Vector((0, 0, 0.03 + J_(0.05)))
            w = W * HS * rnd.uniform(1.7, 2.4)
            strands.append((pts, [w * 0.35, w * 0.8, w * 1.1, w * 1.15, w * 1.05, w * 0.9, w * 0.55, w * 0.04],
                            [T * 0.8, T, T, T, T, T, T * 0.8, T * 0.3], ctr))
        # はみ出す細い毛（ふわっと広がる感じ）
        for k in range(4):
            i0 = rnd.randint(2, 4)
            base = ctr[i0]
            out = Vector((sd, rnd.uniform(-0.6, 0.6), rnd.uniform(-0.3, 0.3))).normalized()
            pts = [base, base + out * 0.06 + Vector((0, 0, -0.06)), base + out * 0.10 + Vector((sd * 0.02, 0, -0.16)),
                   base + out * 0.08 + Vector((sd * 0.05, 0, -0.24 - J_(0.06)))]
            strands.append((pts, [W * 0.4, W * 0.5, W * 0.4, W * 0.03], [T * 0.6] * 3 + [T * 0.2], base))
        layer(f"Hair_Twin.{'L' if sd > 0 else 'R'}", strands)
        # 結び目（黒いゴム）
        tw = (ctr[1] - ctr[0]).normalized()
        parts.append(torus(f"HairTie.{sd}", 0.020 * HS, 0.008 * HS,
                           Matrix.Translation(ctr[0] + tw * 0.01) @ tw.to_track_quat('Z', 'Y').to_matrix().to_4x4(),
                           "Black"))
    return parts


def create_headwear():
    """ベレー帽（白）＋黒いカチューシャ＋金とピンクのヘッドホン"""
    parts = []
    R = HEAD_R
    # ベレー：つぶした楕円体を頭頂のやや後ろに斜めに載せる
    m = Matrix.Translation(HEAD_C + Vector((0.01, 0.035, R * 0.90))) @ \
        (Matrix.Rotation(math.radians(-18), 4, 'X') @ Matrix.Rotation(math.radians(-8), 4, 'Y'))
    parts.append(ellipsoid("Beret", (R * 1.02, R * 1.00, R * 0.30), m, "Beret", sub=2, seg=(32, 16)))
    parts.append(ellipsoid("BeretNub", (0.010, 0.010, 0.012),
                           m @ Matrix.Translation((0, 0, R * 0.30)), "Beret"))
    # カチューシャ（黒い帯、頭の上を横切る）
    bm = bmesh.new()
    pts = [HEAD_C + Vector((math.sin(math.radians(t)) * R * 1.14 * HEAD_WIDTH, -0.01,
                            math.cos(math.radians(t)) * R * 1.13)) for t in range(-100, 101, 20)]
    sweep_into(bm, pts, [0.012 * HS] * 3, [0.006 * HS] * 3, HEAD_C)
    band = obj_from_bm("Headband", bm)
    parts.append(finish(band, "Black", 1))
    # ヘッドホン（頭の上の左右）：金の枠＋ピンクのカップ
    for sd in (-1, 1):
        p = hp(80 * sd, 30, 1.22)
        n = (p - HEAD_C).normalized()
        q = n.to_track_quat('Z', 'Y').to_matrix().to_4x4()
        parts.append(cylinder(f"PhoneCup.{sd}", 0.040 * HS, 0.036 * HS, 0.026 * HS, Matrix.Translation(p) @ q, "Phones"))
        parts.append(torus(f"PhoneRing.{sd}", 0.040 * HS, 0.008 * HS, Matrix.Translation(p + n * 0.006) @ q, "Gold"))
        parts.append(cylinder(f"PhoneArm.{sd}", 0.010 * HS, 0.010 * HS, 0.07 * HS,
                              Matrix.Translation(p - n * 0.02 + Vector((0, 0, 0.03))) @ q, "Gold"))
    return parts


# =====================================================================
# 服
# =====================================================================

def capsule_push(co, a, b, r):
    """点coが線分abの半径r以内なら外へ押し出す（スカートと脚の干渉よけ）"""
    ab = b - a
    t = max(0.0, min(1.0, (co - a).dot(ab) / ab.length_squared))
    c = a + ab * t
    d = co - c
    if d.length < r:
        if d.length < 1e-6:
            d = Vector((0, -1, 0))
        return c + d.normalized() * r
    return co


def create_outfit(J):
    """ブラウス・リボン・ボタン・ベルト・鍵・プリーツスカート・スパッツ・靴下・靴"""
    parts = []
    g = 0.007
    # --- ブラウス（半袖、袖口に黒いライン） ---
    pos = [J["neck"] - UP * 0.004, J["chest"], J["waist"], J["pelvis"] + UP * 0.06]
    rad = [(0.034, 0.031), (0.071, 0.057), (0.059, 0.048), (0.064, 0.050)]
    edges = [(0, 1), (1, 2), (2, 3)]
    for tag in ("R", "L"):
        sh, el = J[f"shoulder.{tag}"], J[f"elbow.{tag}"]
        b = len(pos)
        pos += [sh, sh.lerp(el, 0.30), sh.lerp(el, 0.46)]
        rad += [(r * LIMB_THICK, r * LIMB_THICK) for r in (0.034, 0.036, 0.030)]
        edges += [(0, b), (b, b + 1), (b + 1, b + 2)]
    blouse = skin_obj("Blouse", pos, edges, [(r[0] + g, r[1] + g) for r in rad], root=2)
    finish(blouse, "Blouse", smooth=False)
    add_solidify(blouse, 0.004, 1.0).name = "Thick"
    blouse.modifiers.move(len(blouse.modifiers) - 1, len(blouse.modifiers) - 2)
    parts.append(blouse)
    for tag in ("R", "L"):
        sh, el = J[f"shoulder.{tag}"], J[f"elbow.{tag}"]
        p = sh.lerp(el, 0.47)
        d = (el - sh).normalized()
        parts.append(torus(f"SleeveCuff.{tag}", 0.029 * LIMB_THICK + g, 0.0045,
                           Matrix.Translation(p) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4(), "Black"))
    # --- 襟（左右の三角） ---
    for sd in (-1, 1):
        bm = bmesh.new()
        c = J["neck"] + Vector((0, -0.044, -0.008))
        v = [bm.verts.new(c + Vector((sd * 0.004, 0, 0.004))),
             bm.verts.new(c + Vector((sd * 0.045, 0.012, 0.008))),
             bm.verts.new(c + Vector((sd * 0.030, -0.006, -0.040)))]
        bm.faces.new(v if sd > 0 else v[::-1])
        col = obj_from_bm(f"Collar.{sd}", bm)
        set_mat(col, "Blouse")
        add_solidify(col, 0.004, 0)
        add_outline(col, width=OUTLINE_W * 0.8)
        parts.append(col)
    # --- 赤いリボン（ループ2つ＋結び目＋たれ） ---
    c = J["neck"] + Vector((0, -0.060, -0.026))
    back = c + Vector((0, 0.15, 0))
    bm = bmesh.new()
    for sd in (-1, 1):
        loop = [c, c + Vector((sd * 0.030, -0.008, 0.022)), c + Vector((sd * 0.058, -0.004, 0.026)),
                c + Vector((sd * 0.060, -0.004, -0.010)), c + Vector((sd * 0.028, -0.008, -0.010)), c]
        sweep_into(bm, loop, [0.010, 0.020, 0.022, 0.020, 0.016, 0.010], [0.006] * 6, back)
        tail = [c, c + Vector((sd * 0.020, -0.008, -0.045)), c + Vector((sd * 0.045, -0.008, -0.090))]
        sweep_into(bm, tail, [0.008, 0.012, 0.013], [0.004] * 3, back)
    rib = obj_from_bm("Ribbon", bm)
    parts.append(finish(rib, "Ribbon", 1))
    parts.append(ellipsoid("RibbonKnot", (0.015, 0.010, 0.015), Matrix.Translation(c + Vector((0, -0.006, 0))), "Ribbon"))
    # --- 金ボタン（ブラウス表面にレイキャストして並べる） ---
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for row in range(3):
        for sd in (-1, 1):
            z = J["chest"].z - 0.025 - row * 0.042
            org = Vector((sd * 0.026, -0.5, z))
            hit, loc, nrm, _ = blouse.ray_cast(org, Vector((0, 1, 0)), depsgraph=dg)
            if hit:
                parts.append(ellipsoid(f"Button.{row}{sd}", (0.008, 0.004, 0.008),
                                       frame_matrix(loc - nrm * 0.0, -nrm, Vector((0, 0, 1))), "Gold",
                                       outline=OUTLINE_W * 0.6))
    # --- スパッツ（黒、スカートの中） ---
    pos = [J["pelvis"] + UP * 0.05, J["pelvis"]]
    rad = [(0.066 + g, 0.052 + g), (0.068 + g, 0.054 + g)]
    edges = [(0, 1)]
    for tag in ("R", "L"):
        b = len(pos)
        pos += [J[f"hip.{tag}"], J[f"hip.{tag}"].lerp(J[f"knee.{tag}"], 0.25)]
        rad += [0.060 * LIMB_THICK + g, 0.056 * LIMB_THICK + g]
        edges += [(1, b), (b, b + 1)]
    sp = skin_obj("Spats", pos, edges, rad, root=1)
    parts.append(finish(sp, "Black", smooth=False))

    # --- プリーツスカート（ひだをジグザグで作り、脚に当たる所は押し出す） ---
    N, ROWS = 56, 12
    top_c = J["pelvis"] + UP * 0.075
    bm = bmesh.new()
    grid = []
    caps = [(J[f"hip.{t}"], J[f"knee.{t}"], 0.075 * LIMB_THICK) for t in ("R", "L")]
    for r in range(ROWS + 1):
        t = r / ROWS
        z = top_c.z - 0.155 * t
        rx = 0.074 + (0.215 - 0.074) * t ** 0.85
        ry = 0.060 + (0.200 - 0.060) * t ** 0.85
        amp = 0.016 * t
        row = []
        for i in range(N):
            a = 2 * math.pi * i / N
            pr = 1 + (amp / rx) * (1 if i % 2 else -1)
            co = Vector((top_c.x + math.sin(a) * rx * pr, top_c.y - math.cos(a) * ry * pr - 0.03 * t, z))
            for a_, b_, rr in caps:
                co = capsule_push(co, a_, b_, rr)
            row.append(bm.verts.new(co))
        grid.append(row)
    for r in range(ROWS):
        for i in range(N):
            f = bm.faces.new((grid[r][i], grid[r][(i + 1) % N], grid[r + 1][(i + 1) % N], grid[r + 1][i]))
            f.material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    skirt = obj_from_bm("Skirt", bm)
    set_mat(skirt, "Skirt", "SkirtLine")
    for idx, poly in enumerate(skirt.data.polygons):       # 裾近くの1段をピンクのラインに
        poly.material_index = 1 if idx // N == ROWS - 2 else 0
    add_subsurf(skirt, 1)
    add_solidify(skirt, 0.004, 1.0)
    add_outline(skirt, width=OUTLINE_W)
    parts.append(skirt)

    # --- ベルト（黒）＋金の鋲＋鍵＋腰の赤いリボン ---
    bz = top_c - UP * 0.005
    bm = bmesh.new()
    loop = []
    for i in range(33):
        a = 2 * math.pi * i / 32
        loop.append(bz + Vector((math.sin(a) * 0.084, -math.cos(a) * 0.069, -0.010 * math.cos(a))))
    sweep_into(bm, loop, [0.010] * 3, [0.004] * 3, [bz] * len(loop))
    belt = obj_from_bm("Belt", bm)
    parts.append(finish(belt, "Black", 1))
    for i, a in enumerate((-50, -20, 20, 50)):
        ar = math.radians(a)
        p = bz + Vector((math.sin(ar) * 0.090, -math.cos(ar) * 0.075, -0.010 * math.cos(ar)))
        parts.append(ellipsoid(f"Rivet.{i}", (0.006, 0.004, 0.006),
                               frame_matrix(p, Vector((math.sin(ar), -math.cos(ar), 0)), Vector((0, 0, 1))), "Gold",
                               outline=OUTLINE_W * 0.5))
    # 鍵（画面左の腰）
    kp = bz + Vector((-0.080, -0.050, -0.015))
    parts.append(torus("KeyRing", 0.014, 0.003, Matrix.Translation(kp) @ Matrix.Rotation(math.radians(80), 4, 'Y'), "Gold"))
    bm = bmesh.new()
    sweep_into(bm, [kp + Vector((0, -0.003, -0.014)), kp + Vector((-0.004, -0.004, -0.045)),
                    kp + Vector((-0.006, -0.004, -0.070))], [0.003] * 3, [0.003] * 3, kp + Vector((0, 0.2, 0)), segs=8)
    key = obj_from_bm("Key", bm)
    parts.append(finish(key, "Gold", 1, OUTLINE_W * 0.6))
    parts.append(box("KeyBit", (0.010, 0.003, 0.012),
                     Matrix.Translation(kp + Vector((-0.012, -0.004, -0.064))), "Gold", 0.001, OUTLINE_W * 0.5))
    # 腰のリボン（画面右）
    rc = bz + Vector((0.085, -0.035, -0.02))
    bm = bmesh.new()
    for sd in (-1, 1):
        sweep_into(bm, [rc, rc + Vector((sd * 0.02, -0.01, 0.018)), rc + Vector((sd * 0.035, -0.008, 0.0)), rc],
                   [0.004, 0.009, 0.009, 0.004], [0.003] * 4, rc + Vector((0.1, 0.15, 0)))
        sweep_into(bm, [rc, rc + Vector((sd * 0.012, -0.012, -0.04)), rc + Vector((sd * 0.025, -0.014, -0.085))],
                   [0.005, 0.008, 0.010], [0.003] * 3, rc + Vector((0.1, 0.15, 0)))
    hr = obj_from_bm("HipRibbon", bm)
    parts.append(finish(hr, "Ribbon", 1))

    # --- 靴下：右（手前）は白＋水色ライン、左（奥）は黒＋ピンクライン ---
    for tag, mat, band in (("R", "SockW", "SockBand"), ("L", "Black", "SockLine")):
        an, kn = J[f"ankle.{tag}"], J[f"knee.{tag}"]
        top = an.lerp(kn, 0.35)
        sk = skin_obj(f"Sock.{tag}", [an, top], [(0, 1)], [0.030 * LIMB_THICK, 0.035 * LIMB_THICK])
        parts.append(finish(sk, mat, 1, smooth=False))
        d = (kn - an).normalized()
        for k in range(2):
            p = top - d * (0.010 + 0.012 * k)
            parts.append(torus(f"SockLine.{tag}{k}", 0.034 * LIMB_THICK, 0.0035,
                               Matrix.Translation(p) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4(), band, outline=0))

    # --- 靴：白いローファー＋黒い厚底 ---
    feet = {"R": (Vector((0.0, -1.0, -0.05)), Vector((0, 0, 1))),          # つま先前・床に平ら
            "L": ((J["ankle.L"] - J["knee.L"]).normalized() + Vector((0, 0.3, -0.6)), Vector((0, 1, 0.4)))}
    for tag, (toe, up) in feet.items():
        an = J[f"ankle.{tag}"]
        m = frame_matrix(an - up.normalized() * 0.035, toe, up)
        parts.append(ellipsoid(f"Shoe.{tag}", (0.040, 0.070, 0.036), m @ Matrix.Translation((0, -0.030, 0.012)), "Shoe", sub=2))
        parts.append(box(f"Sole.{tag}", (0.085, 0.150, 0.030), m @ Matrix.Translation((0, -0.028, -0.022)), "Black", 0.012))
        parts.append(ellipsoid(f"ShoeBuckle.{tag}", (0.014, 0.006, 0.010),
                               m @ Matrix.Translation((0, -0.065, 0.036)) @ Matrix.Rotation(math.radians(-35), 4, 'X'),
                               "Gold", outline=OUTLINE_W * 0.6))
    return parts


# =====================================================================
# 水鉄砲
# =====================================================================

def create_gun(gm):
    """ピンクと水色のおもちゃの水鉄砲（ローカル-Yが銃口方向、原点がグリップ）"""
    parts = []
    L = lambda x, y, z: gm @ Matrix.Translation((x, y, z))
    rx = lambda deg: Matrix.Rotation(math.radians(deg), 4, 'X')
    parts.append(box("Gun_Grip", (0.034, 0.048, 0.105), L(0, 0.010, -0.005) @ rx(-14), "GunPink", 0.010))
    parts.append(box("Gun_GripCap", (0.036, 0.050, 0.016), L(0, 0.020, -0.058) @ rx(-14), "GunHot", 0.006))
    parts.append(box("Gun_Body", (0.056, 0.170, 0.070), L(0, -0.030, 0.075), "GunPink", 0.014))
    parts.append(box("Gun_Rear", (0.060, 0.050, 0.060), L(0, 0.065, 0.080), "GunCyan", 0.012))
    parts.append(box("Gun_Tank", (0.050, 0.085, 0.045), L(0, -0.020, 0.130), "GunWhite", 0.014))
    parts.append(box("Gun_TankCap", (0.030, 0.030, 0.020), L(0, 0.010, 0.160), "GunHot", 0.006))
    up90 = rx(90)
    parts.append(cylinder("Gun_Barrel", 0.024, 0.024, 0.070, L(0, -0.145, 0.085) @ up90, "GunCyan"))
    parts.append(torus("Gun_Muzzle", 0.026, 0.008, L(0, -0.182, 0.085) @ up90, "GunCyan"))
    parts.append(cylinder("Gun_Bore", 0.014, 0.014, 0.004, L(0, -0.188, 0.085) @ up90, "Bore", 0, 0))
    parts.append(box("Gun_Pump", (0.050, 0.040, 0.030), L(0, -0.085, 0.030), "GunCyan", 0.010))
    parts.append(torus("Gun_Guard", 0.026, 0.006, L(0, -0.030, 0.012) @ Matrix.Rotation(math.radians(90), 4, 'Y'),
                       "GunCyan", a0=180, a1=360, su=16))
    parts.append(box("Gun_Trigger", (0.010, 0.012, 0.030), L(0, -0.026, 0.016), "GunHot", 0.004))
    # 側面の丸い窓（白に黒い点）×2＝顔みたいなステッカー
    for sd in (-1, 1):
        for k, y in enumerate((-0.06, -0.015)):
            parts.append(ellipsoid(f"Gun_Dot.{sd}{k}", (0.004, 0.014, 0.012),
                                   L(sd * 0.029, y, 0.080), "GunWhite", outline=OUTLINE_W * 0.5))
            parts.append(ellipsoid(f"Gun_DotEye.{sd}{k}", (0.003, 0.006, 0.008),
                                   L(sd * 0.032, y + 0.002, 0.078), "Black", outline=0))
        parts.append(box(f"Gun_Stripe.{sd}", (0.004, 0.120, 0.008), L(sd * 0.029, -0.030, 0.052), "GunHot", 0.002, 0))
    # 飾り：黄色いアヒル・ハート
    parts.append(ellipsoid("Gun_Duck", (0.020, 0.022, 0.018), L(0.008, 0.035, 0.168), "Duck"))
    parts.append(ellipsoid("Gun_DuckHead", (0.012, 0.012, 0.012), L(0.008, 0.022, 0.190), "Duck"))
    parts.append(ellipsoid("Gun_Heart", (0.014, 0.006, 0.012), L(-0.031, -0.100, 0.110), "GunHot"))
    return parts


# =====================================================================
# 背景・ライト・カメラ
# =====================================================================

CAM_MAIN = {"loc": Vector((0.10, -1.30, 1.10)), "target": Vector((-0.05, -0.05, 0.60)), "lens": 26, "roll": -6}
CAM_FACE = {"loc": HEAD_C + Vector((0.03, -0.95, 0.10)) * HS, "target": HEAD_C + Vector((-0.02, 0, -0.10)), "lens": 36, "roll": -5}


def create_background():
    """ネオンタイルの床＋暗い部屋の壁＋光る窓枠"""
    parts = []
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
    bmesh.ops.scale(bm, vec=(5.0, 4.0, 1.0), verts=bm.verts)
    fl = obj_from_bm("Floor", bm)
    fl.location = (0, 0.5, 0)
    set_mat(fl, "Floor")
    parts.append(fl)
    for name, loc, rot, size in (("WallBack", (0, 2.2, 1.5), (math.radians(90), 0, 0), (6, 3)),
                                 ("WallL", (-2.2, 0.5, 1.5), (math.radians(90), 0, math.radians(90)), (6, 3)),
                                 ("WallR", (2.2, 0.5, 1.5), (math.radians(90), 0, math.radians(-90)), (6, 3))):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
        bmesh.ops.scale(bm, vec=(size[0] / 2, size[1] / 2, 1), verts=bm.verts)
        w = obj_from_bm(name, bm)
        w.location, w.rotation_euler = loc, rot
        set_mat(w, "Wall")
        parts.append(w)
    # 光る窓枠（ピンクの枠＋白い光）
    for x, y, rz in ((-1.15, 2.15, 0), (1.15, 2.15, 0), (-2.15, 0.9, 90)):
        m = Matrix.Translation((x, y, 1.3)) @ Matrix.Rotation(math.radians(rz), 4, 'Z')
        for i, (dx, dz, sx, sz) in enumerate(((-0.45, 0, 0.03, 1.8), (0.45, 0, 0.03, 1.8), (0, 0.9, 0.93, 0.03), (0, -0.9, 0.93, 0.03))):
            parts.append(box(f"Neon.{x}{i}", (sx, 0.02, sz), m @ Matrix.Translation((dx, 0, dz)), "NeonA", 0, 0))
        parts.append(box(f"Window.{x}", (0.80, 0.01, 1.70), m @ Matrix.Translation((0, 0.02, 0)), "Screen", 0, 0))
        parts.append(box(f"WindowGlow.{x}", (0.70, 0.01, 0.20), m @ Matrix.Translation((0, 0.01, 0.6)), "NeonB", 0, 0))
    return parts


def setup_lighting():
    """3点照明（キー・フィル・リム）＋ネオン色のリム2灯"""
    def area(name, loc, energy, size, color):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.energy, ld.size, ld.color = energy, size, hex2lin(color)[:3]
        ob = link(bpy.data.objects.new(name, ld))
        ob.location = loc
        ob.rotation_euler = (Vector((0, 0, 0.65)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        if hasattr(ob, "visible_camera"):
            ob.visible_camera = False
    area("Key", (-0.9, -1.8, 2.3), 230, 0.5, "#FFF4F0")
    area("Fill", (1.6, -1.4, 1.2), 50, 2.0, "#E8F0FF")
    area("RimPink", (-1.3, 1.2, 1.4), 160, 0.8, "#FF7FCF")
    area("RimCyan", (1.3, 1.2, 1.2), 120, 0.8, "#7FEFFF")
    world = bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = hex2lin("#F4ECFF")
    bg.inputs["Strength"].default_value = 0.14


def make_camera(name, cfg):
    cd = bpy.data.cameras.new(name)
    cd.lens = cfg["lens"]
    cd.sensor_fit = 'VERTICAL'
    cd.sensor_height = 24.0
    cam = link(bpy.data.objects.new(name, cd))
    cam.location = cfg["loc"]
    view = (cfg["target"] - cfg["loc"]).normalized()
    cam.rotation_euler = (Quaternion(view, math.radians(cfg["roll"])) @ view.to_track_quat('-Z', 'Y')).to_euler()
    return cam


def setup_camera():
    """メイン（参考画像の構図：少し上から、広角で手前の銃と膝を大きく）＋顔アップ"""
    cams = {"main": make_camera("Cam_Main", CAM_MAIN), "face": make_camera("Cam_Face", CAM_FACE)}
    bpy.context.scene.camera = cams["main"]
    return cams


def tilt_head(objs):
    """頭まわりを首を軸に傾ける"""
    pivot = link(bpy.data.objects.new("HeadPivot", None))
    pivot.location = NECK + UP * 0.03
    bpy.context.view_layer.update()
    for ob in objs:
        mw = ob.matrix_world.copy()
        ob.parent = pivot
        ob.matrix_parent_inverse = pivot.matrix_world.inverted()
        ob.matrix_world = mw
    pivot.rotation_euler = (math.radians(HEAD_PITCH_DEG), math.radians(-HEAD_ROLL_DEG), 0)


# =====================================================================
# レンダー
# =====================================================================

def setup_compositor(sc):
    try:
        sc.use_nodes = True
        nt = sc.node_tree
        nt.nodes.clear()
        rl = nt.nodes.new("CompositorNodeRLayers")
        gl = nt.nodes.new("CompositorNodeGlare")
        gl.glare_type, gl.quality, gl.threshold, gl.size = 'FOG_GLOW', 'HIGH', 1.0, 7
        comp = nt.nodes.new("CompositorNodeComposite")
        nt.links.new(rl.outputs["Image"], gl.inputs["Image"])
        nt.links.new(gl.outputs["Image"], comp.inputs["Image"])
    except Exception as e:
        print("compositor skipped:", e)


def render(cams):
    """EEVEEでPNG出力"""
    sc = bpy.context.scene
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            continue
    for attr, val in (("taa_render_samples", SAMPLES), ("use_shadows", True), ("shadow_ray_count", 2)):
        if hasattr(sc.eevee, attr):
            try:
                setattr(sc.eevee, attr, val)
            except Exception:
                pass
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    res, samples, cuts = RESOLUTION, SAMPLES, RENDER_CUTS
    if "--res" in argv:
        i = argv.index("--res")
        res = (int(argv[i + 1]), int(argv[i + 2]))
    if "--samples" in argv:
        samples = int(argv[argv.index("--samples") + 1])
    if "--cuts" in argv:
        cuts = tuple(argv[argv.index("--cuts") + 1].split(","))
    if hasattr(sc.eevee, "taa_render_samples"):
        sc.eevee.taa_render_samples = samples
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    setup_compositor(sc)
    out = argv[argv.index("--render") + 1] if "--render" in argv else None
    if out is None:
        d = bpy.path.abspath("//") if bpy.data.filepath else (
            os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd())
        out = os.path.join(d, "render.png")
    base = os.path.splitext(os.path.abspath(out))[0]
    for key in cuts:
        sc.camera = cams[key]
        sc.render.filepath = base + ".png" if key == "main" else f"{base}_{key}.png"
        bpy.ops.render.render(write_still=True)
        print("Saved:", sc.render.filepath)


def main():
    reset_scene()
    setup_materials()
    J = joints()
    head = create_head() + create_hair() + create_headwear()
    for ob in head:
        if not ob.name.startswith(("Head", "Eye", "Iris", "Pupil", "High", "Heart", "Spark", "Lash", "Blush",
                                   "Nose", "Mouth", "Teeth", "Lip")) and hasattr(ob, "visible_shadow"):
            ob.visible_shadow = False       # 髪・帽子が顔に落とす影は消す
    gm = gun_frame()
    create_body(J)
    create_hands(J, gm)
    create_outfit(J)
    create_gun(gm)
    tilt_head(head)
    create_background()
    setup_lighting()
    cams = setup_camera()
    if bpy.app.background or RENDER_IN_UI:
        render(cams)


if __name__ == "__main__":
    main()
