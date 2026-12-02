"""
Blender制作日記 2026-12-02 : サイバネティック・ジェム・ペンダント (Cyber Gem Pendant)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cyber_gem_pendant.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 六角柱を先端へ絞った「宝石型」の外形を、黒いボディと半透明のレジンの2つに分けて作る
    （境目はノイズでギザギザに割れた線。レジン側はボディの中まで少しもぐらせる）
  - レジンの中の煙は、再帰的にドメインワープしたリッジノイズを Volume Scatter の密度にしたもの。
    色は Volume Absorption を高さ方向のグラデーション（先端シアン → 青 → 上端バイオレット）にし、
    煙のうねりに沿って色の境目も揺らしている
  - ボディは焦げた金属の質感。Voronoi（マンハッタン距離）の境目を光らせて回路の配線にした
  - 先端が床に触れるよう傾けて吊るし、紐は上へ抜ける
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import sys
from mathutils import Vector, Matrix, noise as mnoise

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
RESIN_TIP_COLOR = (0.0, 0.92, 1.0, 1.0)     # レジンの先端側の色（シアン）
RESIN_MID_COLOR = (0.06, 0.25, 1.0, 1.0)    # レジンの中ほどの色（青）
RESIN_TOP_COLOR = (0.55, 0.06, 1.0, 1.0)    # レジンのボディ側の色（バイオレット）
RESIN_DENSITY = 7.0                         # レジンの色の濃さ（Volume Absorption）
SMOKE_COLOR = (0.80, 0.95, 1.0, 1.0)        # 煙の色
SMOKE_DENSITY = 11.0                        # 煙の濃さ
SMOKE_EMIT = 0.55                           # 煙の自己発光（暗い場所でも煙が見えるように）
SMOKE_SCALE = 1.0                           # 煙の模様の細かさ（大きいほど細かい）
SMOKE_WARP = 1.9                            # 煙のうねりの強さ（ドメインワープ）
SMOKE_THICK = (0.93, 0.992)                 # 煙の筋の太さ（リッジ値の下限, 上限）
RESIN_GLOW = 0.45                           # レジン自体のうっすらした発光（宝石の内側から光る感じ）
GLOW_COLOR = (0.0, 0.85, 1.0, 1.0)          # 回路の発光色（シアン）
GLOW_STRENGTH = 2.4                         # 回路の発光の強さ
CIRCUIT_SCALE = 5.0                         # 回路の細かさ
BODY_COLOR = (0.012, 0.014, 0.020, 1.0)     # ボディの色（焦げた黒）
FLOOR_COLOR = (0.004, 0.006, 0.014, 1.0)    # 床・背景の色（黒に近い紺）
RIM_LEFT = (0.15, 0.75, 1.0)                # 左リムライト（シアン）
RIM_RIGHT = (1.0, 0.2, 0.7)                 # 右リムライト（マゼンタ）
DISPERSION_ABBE = 20.0                      # 分光の強さ（アッベ数：小さいほど虹色が強い）
LENGTH = 4.0                                # ペンダントの長さ
HALF_W = 0.72                               # 最も太いところの半径
THICKNESS = 0.52                            # 厚み（幅に対する比率）
BOUNDARY = 0.30                             # ボディとレジンの境目の位置（上端=0, 先端=1）
JAG = 0.075                                 # 境目のギザギザの大きさ
TILT_DEG = 20.0                             # 傾き（先端を床につけるため）
FSTOP = 3.2                                 # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)                   # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                           # True で120フレームの回転アニメ

FACETS = 6              # 断面の角数
SUB = 12                # 1辺の分割数（境目のギザギザ用）
SLANT = 0.55            # 上端の斜めカットの傾き
RING_Z = 0.19           # 金具の輪の中心高さ（ペンダントの上端から）
RING_R = 0.20           # 金具の輪の半径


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


def link_obj(name, data):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def bm_to_obj(name, bm, smooth=False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    return link_obj(name, me)


def feed(nt, sock, v):
    """ソケットなら接続、値なら default_value に設定"""
    if v is None:
        return
    if isinstance(v, bpy.types.NodeSocket):
        nt.links.new(v, sock)
    else:
        sock.default_value = v


def vmath(nt, op, a, b=None, scale=None):
    n = nt.nodes.new("ShaderNodeVectorMath")
    n.operation = op
    feed(nt, n.inputs[0], a)
    if b is not None:
        feed(nt, n.inputs[1], b)
    if scale is not None:
        feed(nt, n.inputs[3], scale)
    return n.outputs["Vector"]


def fmath(nt, op, a, b=None, c=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    feed(nt, n.inputs[0], a)
    if b is not None:
        feed(nt, n.inputs[1], b)
    if c is not None:
        feed(nt, n.inputs[2], c)
    return n.outputs["Value"]


def map_range(nt, v, a0, a1, b0, b1, smooth=False):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.clamp = True
    n.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
    feed(nt, n.inputs["Value"], v)
    n.inputs["From Min"].default_value = a0
    n.inputs["From Max"].default_value = a1
    n.inputs["To Min"].default_value = b0
    n.inputs["To Max"].default_value = b1
    return n.outputs["Result"]


def noise_tex(nt, vec, scale, detail=2.0, rough=0.5, distortion=0.0):
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.noise_dimensions = "3D"
    if hasattr(n, "normalize"):
        n.normalize = True
    feed(nt, n.inputs["Vector"], vec)
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = rough
    if "Distortion" in n.inputs:
        n.inputs["Distortion"].default_value = distortion
    return n


def voronoi(nt, vec, scale, feature, metric="EUCLIDEAN"):
    n = nt.nodes.new("ShaderNodeTexVoronoi")
    n.voronoi_dimensions = "3D"
    n.feature = feature
    n.distance = metric
    feed(nt, n.inputs["Vector"], vec)
    n.inputs["Scale"].default_value = scale
    if "Randomness" in n.inputs:
        n.inputs["Randomness"].default_value = 1.0
    return n


# ---------------------------------------------------------------
# 形の関数
# ---------------------------------------------------------------
CORNERS = [(math.cos(math.tau * i / FACETS), THICKNESS * math.sin(math.tau * i / FACETS))
           for i in range(FACETS)]
N_RING = FACETS * SUB
PROFILE = [(0.0, 0.80), (0.16, 1.0), (1.0, 0.0)]   # (t, 相対半径)：上端から先端へ絞る


def profile_r(t):
    t = min(max(t, 0.0), 1.0)
    for (t0, r0), (t1, r1) in zip(PROFILE[:-1], PROFILE[1:]):
        if t <= t1:
            return r0 + (r1 - r0) * (t - t0) / (t1 - t0)
    return 0.0


def unit_xy(k):
    """リング上の k 番目の頂点の単位断面上の座標（六角形の辺を直線補間）"""
    i, s = divmod(k, SUB)
    u = s / SUB
    c0, c1 = CORNERS[i % FACETS], CORNERS[(i + 1) % FACETS]
    return c0[0] * (1 - u) + c1[0] * u, c0[1] * (1 - u) + c1[1] * u


def pos(k, t, grow=1.0):
    x, y = unit_xy(k)
    r = profile_r(t) * HALF_W * grow
    return Vector((x * r, y * r, -LENGTH * t))


def boundary_t(k):
    """ボディとレジンの境目（ギザギザ）。座標で決めるので一周してつながる"""
    x, y = unit_xy(k)
    p = Vector((x * 1.7, y * 1.7, 3.1))
    n = 0.65 * mnoise.noise(p) + 0.35 * abs(mnoise.noise(p * 2.6 + Vector((5.0, 1.0, 2.0))))
    return BOUNDARY + JAG * (n * 1.6)


def build_body():
    """黒いボディ：上端（斜めカット）から、ギザギザの境目まで"""
    bm = bmesh.new()
    rings = []
    md = 4
    tbs = [boundary_t(k) for k in range(N_RING)]
    for j in range(md + 1):
        ring = []
        for k in range(N_RING):
            t = tbs[k] * j / md
            p = pos(k, t, grow=1.004)
            if j == 0:
                p.z += SLANT * p.x      # 上端を斜めにカット
            ring.append(bm.verts.new(p))
        rings.append(ring)
    for a, b in zip(rings[:-1], rings[1:]):
        for k in range(N_RING):
            bm.faces.new((a[k], a[(k + 1) % N_RING], b[(k + 1) % N_RING], b[k]))
    top_c = bm.verts.new((0, 0, 0))
    mean_tb = sum(tbs) / N_RING
    bot_c = bm.verts.new((0, 0, -LENGTH * mean_tb))
    for k in range(N_RING):
        bm.faces.new((rings[0][(k + 1) % N_RING], rings[0][k], top_c))
        bm.faces.new((rings[-1][k], rings[-1][(k + 1) % N_RING], bot_c))
    obj = bm_to_obj("Body", bm)
    add_bevel(obj, 0.014)
    obj.data.materials.append(body_material())
    return obj


def build_resin():
    """半透明のレジン：境目から先端まで。上端はボディの中へ少しもぐらせる"""
    bm = bmesh.new()
    mr = 14
    tbs = [boundary_t(k) - 0.045 for k in range(N_RING)]
    rings = []
    for j in range(mr):
        ring = []
        for k in range(N_RING):
            t = tbs[k] + (1.0 - tbs[k]) * j / mr
            ring.append(bm.verts.new(pos(k, t)))
        rings.append(ring)
    for a, b in zip(rings[:-1], rings[1:]):
        for k in range(N_RING):
            bm.faces.new((a[k], a[(k + 1) % N_RING], b[(k + 1) % N_RING], b[k]))
    top_c = bm.verts.new((0, 0, -LENGTH * (sum(tbs) / N_RING)))
    tip = bm.verts.new((0, 0, -LENGTH))
    for k in range(N_RING):
        bm.faces.new((rings[0][(k + 1) % N_RING], rings[0][k], top_c))
        bm.faces.new((rings[-1][k], rings[-1][(k + 1) % N_RING], tip))
    obj = bm_to_obj("Resin", bm)
    add_bevel(obj, 0.010)
    obj.data.materials.append(resin_material())
    return obj


def add_bevel(obj, width):
    m = obj.modifiers.new("Bevel", "BEVEL")
    m.width = width
    m.segments = 2
    m.limit_method = "ANGLE"
    m.angle_limit = math.radians(35)


def build_ring():
    """金具の輪（トーラス）：XZ平面に立てる"""
    bm = bmesh.new()
    nu, nv, minor = 40, 12, 0.042
    verts = []
    for i in range(nu):
        a = math.tau * i / nu
        row = []
        for j in range(nv):
            b = math.tau * j / nv
            rr = RING_R + minor * math.cos(b)
            row.append(bm.verts.new((rr * math.cos(a), minor * math.sin(b), rr * math.sin(a))))
        verts.append(row)
    for i in range(nu):
        for j in range(nv):
            bm.faces.new((verts[i][j], verts[(i + 1) % nu][j],
                          verts[(i + 1) % nu][(j + 1) % nv], verts[i][(j + 1) % nv]))
    obj = bm_to_obj("Ring", bm, smooth=True)
    obj.location = (0, 0, RING_Z)
    obj.data.materials.append(metal_material())
    return obj


def build_cord(mw):
    """紐：輪の上のふちにひと巻きして、上へ抜ける。mw はペンダントのワールド行列"""
    cd = bpy.data.curves.new("Cord", "CURVE")
    cd.dimensions = "3D"
    cd.bevel_depth = 0.036
    cd.bevel_resolution = 4
    top = RING_Z + RING_R          # 輪の上のふちの高さ（ペンダント座標）
    wrap = 0.045 + 0.036           # ふちの半径＋紐の半径
    loc = [
        (-1.05, -wrap, 8.0),
        (-0.55, -wrap, 4.2),
        (-0.12, -wrap, top + 0.9),
        (0.0, -wrap, top + 0.05),
        (0.0, 0.0, top - wrap),
        (0.0, wrap, top + 0.05),
        (0.12, wrap, top + 0.9),
        (0.55, wrap, 4.2),
        (1.05, wrap, 8.0),
    ]
    sp = cd.splines.new("BEZIER")
    sp.bezier_points.add(len(loc) - 1)
    pivot_w = mw.to_translation()
    for n, (bp, p) in enumerate(zip(sp.bezier_points, loc)):
        rel = Vector((p[0], p[1], p[2] - RING_Z))
        # 輪のまわりは傾きに合わせ、上へ抜ける両端は垂直のままにする
        bp.co = mw @ rel if 1 < n < len(loc) - 2 else pivot_w + rel
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    obj = link_obj("Cord", cd)
    mat = bpy.data.materials.new("Cord")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], (0.012, 0.012, 0.014, 1))
    set_input(bsdf, ["Roughness"], 0.75)
    set_input(bsdf, ["Specular IOR Level", "Specular"], 0.2)
    obj.data.materials.append(mat)
    return obj


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def body_material():
    mat = bpy.data.materials.new("Body")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, ["Base Color"], BODY_COLOR)
    set_input(bsdf, ["Metallic"], 0.2)
    set_input(bsdf, ["Roughness"], 0.38)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    co = tc.outputs["Object"]

    # 焦げた木のようなざらつき（細かい凹凸）
    rough = noise_tex(nt, co, 38.0, detail=8.0, rough=0.62)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.55
    bump.inputs["Distance"].default_value = 0.04
    nt.links.new(rough.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # 回路：Voronoi（マンハッタン距離）の F2-F1 が細い線になる。一部の線だけ光らせる
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 1.0, 1.0)
    nt.links.new(co, mp.inputs["Vector"])
    v1 = voronoi(nt, mp.outputs["Vector"], CIRCUIT_SCALE, "F1", "MANHATTAN")
    v2 = voronoi(nt, mp.outputs["Vector"], CIRCUIT_SCALE, "F2", "MANHATTAN")
    diff = fmath(nt, "SUBTRACT", v2.outputs["Distance"], v1.outputs["Distance"])
    lines = map_range(nt, diff, 0.0, 0.022, 1.0, 0.0, smooth=True)
    pick = noise_tex(nt, vmath(nt, "ADD", co, (3.1, 7.7, 1.3)), 1.8, detail=1.0)
    pick_m = map_range(nt, pick.outputs["Fac"], 0.50, 0.58, 0.0, 1.0, smooth=True)
    pads = map_range(nt, v1.outputs["Distance"], 0.0, 0.07, 1.0, 0.0, smooth=True)
    pads_pick = map_range(nt, pick.outputs["Fac"], 0.46, 0.50, 0.0, 1.0, smooth=True)
    glow = fmath(nt, "ADD", fmath(nt, "MULTIPLY", lines, pick_m),
                 fmath(nt, "MULTIPLY", pads, pads_pick))

    # 先端（下）へ向かうほど回路が消えるように、下端をフェード
    z = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(co, z.inputs["Vector"])
    fade = map_range(nt, z.outputs["Z"], -LENGTH * (BOUNDARY + 0.1), -LENGTH * 0.06, 0.0, 1.0)
    glow = fmath(nt, "MULTIPLY", glow, fade)

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = GLOW_COLOR
    feed(nt, em.inputs["Strength"], fmath(nt, "MULTIPLY", glow, GLOW_STRENGTH))
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(bsdf.outputs["BSDF"], add.inputs[0])
    nt.links.new(em.outputs["Emission"], add.inputs[1])
    nt.links.new(add.outputs["Shader"], out.inputs["Surface"])
    return mat


def resin_material():
    mat = bpy.data.materials.new("Resin")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, ["Base Color"], (0.85, 0.95, 1.0, 1))
    set_input(bsdf, ["Roughness"], 0.0)
    set_input(bsdf, ["Transmission Weight", "Transmission"], 1.0)
    set_input(bsdf, ["IOR"], 1.52)
    if set_input(bsdf, ["Transmission Dispersion Scale"], 1.0):
        set_input(bsdf, ["Transmission Dispersion Abbe Number"], DISPERSION_ABBE)
    else:
        set_input(bsdf, ["Dispersion"], 1.0 / DISPERSION_ABBE)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    co = tc.outputs["Object"]

    # --- 煙：再帰的ドメインワープ → リッジ（f=0.5 の等値面）で薄いたなびく層にする ---
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (SMOKE_SCALE, SMOKE_SCALE, SMOKE_SCALE * 0.55)
    nt.links.new(co, mp.inputs["Vector"])
    p = mp.outputs["Vector"]
    w1 = noise_tex(nt, p, 1.0, detail=3.0, rough=0.55).outputs["Color"]
    c1 = vmath(nt, "SCALE", vmath(nt, "SUBTRACT", w1, (0.5, 0.5, 0.5)), scale=2.0 * SMOKE_WARP)
    p2 = vmath(nt, "ADD", vmath(nt, "ADD", p, c1), (5.2, 1.3, 8.1))
    w2 = noise_tex(nt, p2, 1.7, detail=3.0, rough=0.55).outputs["Color"]
    c2 = vmath(nt, "SCALE", vmath(nt, "SUBTRACT", w2, (0.5, 0.5, 0.5)), scale=2.0 * SMOKE_WARP)
    p3 = vmath(nt, "ADD", vmath(nt, "ADD", p, c2), vmath(nt, "SCALE", c1, scale=0.5))
    f = noise_tex(nt, p3, 1.0, detail=2.0, rough=0.5).outputs["Fac"]
    ridge = fmath(nt, "SUBTRACT", 1.0, fmath(nt, "ABSOLUTE", fmath(nt, "MULTIPLY_ADD", f, 2.0, -1.0)))
    smoke = map_range(nt, ridge, SMOKE_THICK[0], SMOKE_THICK[1], 0.0, 1.0, smooth=True)
    dens = fmath(nt, "MULTIPLY", smoke, SMOKE_DENSITY)

    # --- 色：先端→ボディ側のグラデーション。煙のうねりに沿って境目を揺らす ---
    z = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(co, z.inputs["Vector"])
    u = map_range(nt, z.outputs["Z"], -LENGTH, -LENGTH * BOUNDARY, 0.0, 1.0)
    u = fmath(nt, "ADD", u, fmath(nt, "MULTIPLY", fmath(nt, "SUBTRACT", f, 0.5), 0.5), clamp=True)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = RESIN_TIP_COLOR
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = RESIN_TOP_COLOR
    tip2 = ramp.color_ramp.elements.new(0.22)
    tip2.color = RESIN_TIP_COLOR
    mid = ramp.color_ramp.elements.new(0.55)
    mid.color = RESIN_MID_COLOR
    nt.links.new(u, ramp.inputs["Fac"])

    absorb = nt.nodes.new("ShaderNodeVolumeAbsorption")
    nt.links.new(ramp.outputs["Color"], absorb.inputs["Color"])
    # 先端ほど薄いので、先端側の吸収を強めて色をそろえる
    tipboost = map_range(nt, u, 0.0, 1.0, 1.8, 1.0)
    feed(nt, absorb.inputs["Density"], fmath(nt, "MULTIPLY", tipboost, RESIN_DENSITY))
    scatter = nt.nodes.new("ShaderNodeVolumeScatter")
    scatter.inputs["Color"].default_value = SMOKE_COLOR
    scatter.inputs["Anisotropy"].default_value = 0.35
    feed(nt, scatter.inputs["Density"], dens)
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = SMOKE_COLOR
    feed(nt, emit.inputs["Strength"], fmath(nt, "MULTIPLY", dens, SMOKE_EMIT))
    a1 = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(absorb.outputs["Volume"], a1.inputs[0])
    nt.links.new(scatter.outputs["Volume"], a1.inputs[1])
    glow = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(ramp.outputs["Color"], glow.inputs["Color"])
    glow.inputs["Strength"].default_value = RESIN_GLOW
    a2 = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(a1.outputs["Shader"], a2.inputs[0])
    nt.links.new(emit.outputs["Emission"], a2.inputs[1])
    a3 = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(a2.outputs["Shader"], a3.inputs[0])
    nt.links.new(glow.outputs["Emission"], a3.inputs[1])
    nt.links.new(a3.outputs["Shader"], out.inputs["Volume"])

    # ボリュームの品質（4.x は cycles 側、5.x はマテリアル直下）
    for holder in (mat, getattr(mat, "cycles", None)):
        if holder is not None and hasattr(holder, "volume_sampling"):
            holder.volume_sampling = "MULTIPLE_IMPORTANCE"
        if holder is not None and hasattr(holder, "volume_interpolation"):
            holder.volume_interpolation = "LINEAR"
    return mat


def metal_material():
    mat = bpy.data.materials.new("Metal")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], (0.62, 0.66, 0.72, 1))
    set_input(bsdf, ["Metallic"], 1.0)
    set_input(bsdf, ["Roughness"], 0.22)
    return mat


# ---------------------------------------------------------------
# ステージ・ライト・カメラ
# ---------------------------------------------------------------
def build_stage(floor_z):
    """床から奥へ立ち上がる黒い鏡面のホリゾント"""
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -22 + t * 2 * 24, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 9 + math.sin(a) * 5, 5 - math.cos(a) * 5
        prof.append((y, z + floor_z))
    prof.append((14, 16 + floor_z))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-22, 22)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    floor = bm_to_obj("Backdrop", bm, smooth=True)
    if floor.data.polygons[0].normal.z < 0:
        floor.data.flip_normals()
    mat = bpy.data.materials.new("Backdrop")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], FLOOR_COLOR)
    set_input(bsdf, ["Roughness"], 0.28)
    set_input(bsdf, ["Specular IOR Level", "Specular"], 0.25)
    floor.data.materials.append(mat)


def build_lights_camera(mw, tip_w, center_w):
    def area(name, loc, energy, size, color=(1, 1, 1), size_y=None, aim=None, spread=None,
             diffuse=True, glossy=True, transmission=True):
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
        lo.location = loc
        lo.visible_camera = False  # ライト自体は写さない
        lo.visible_diffuse = diffuse
        lo.visible_glossy = glossy
        lo.visible_transmission = transmission
        d = (aim or center_w) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    c = center_w
    # 正面左上の細長いストリップ：カット面にすっと白い筋のハイライト
    area("Strip", (c.x - 3.0, -7.0, c.z + 4.5), 140, 0.22, (1, 1, 1), size_y=5.0, spread=40, diffuse=False)
    # 正面のやわらかい補助光（ボディの質感用。床は照らさない）
    area("Fill", (c.x + 2.0, -10.0, c.z + 1.0), 70, 4.0, (0.9, 0.95, 1.0), glossy=False)
    # 真後ろから当てて、レジンと煙を透かす（床には映り込ませない）
    back = area("Back", (c.x + 0.5, 4.5, c.z + 0.3), 1500, 2.5, (0.9, 0.97, 1.0), diffuse=False, glossy=False, transmission=False)
    # 背面左右のリム
    area("RimL", (c.x - 3.9, 3.6, c.z + 0.5), 650, 0.6, RIM_LEFT, size_y=6.0, spread=35, diffuse=False)
    area("RimR", (c.x + 3.9, 3.4, c.z + 0.5), 900, 0.6, RIM_RIGHT, size_y=6.0, spread=35, diffuse=False)
    # 背景の光だまり
    sp = bpy.data.lights.new("BgGlow", "SPOT")
    sp.energy = 5000
    sp.spot_size = math.radians(50)
    sp.spot_blend = 1.0
    sp.color = (0.35, 0.3, 1.0)
    spo = bpy.data.objects.new("BgGlow", sp)
    bpy.context.collection.objects.link(spo)
    spo.location = (c.x + 0.5, -2.0, c.z + 6.0)
    d = Vector((c.x + 0.8, 12.0, c.z + 1.0)) - spo.location
    spo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    spo.visible_camera = False

    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    target.location = center_w

    cd = bpy.data.cameras.new("Camera")
    cd.lens = 85
    cd.sensor_fit = "VERTICAL"
    cd.sensor_height = 36
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = bpy.data.objects.new("Camera", cd)
    bpy.context.collection.objects.link(cam)
    cam.location = (c.x + 0.4, -14.5, c.z - 0.3)
    tc = cam.constraints.new("TRACK_TO")
    tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"
    tc.up_axis = "UP_Y"
    bpy.context.scene.camera = cam

    if TURNTABLE:
        pivot = bpy.data.objects.new("Pivot", None)
        bpy.context.collection.objects.link(pivot)
        cam.parent = pivot
        pivot.location = (c.x, 0, 0)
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
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 20
    sc.cycles.transmission_bounces = 20
    sc.cycles.transparent_max_bounces = 16
    sc.cycles.volume_bounces = 2
    sc.cycles.volume_max_steps = 1024
    sc.cycles.caustics_refractive = False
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
    bg.inputs["Color"].default_value = (0.4, 0.45, 0.7, 1)
    bg.inputs["Strength"].default_value = 0.05


# ---------------------------------------------------------------
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    res, samples = RESOLUTION, SAMPLES
    if "--res" in argv:
        i = argv.index("--res")
        res = (int(argv[i + 1]), int(argv[i + 2]))
    if "--samples" in argv:
        samples = int(argv[argv.index("--samples") + 1])

    clear_scene()

    # ペンダントは輪の中心を支点にして傾け、先端が床（z=0）に触れるようにする
    theta = math.radians(TILT_DEG)
    drop = LENGTH + RING_Z                       # 輪の中心から先端までの距離
    pivot_w = Vector((0, 0, drop * math.cos(theta)))
    rot = Matrix.Rotation(theta, 4, "Y")
    mw = Matrix.Translation(pivot_w) @ rot
    pivot = bpy.data.objects.new("Pivot", None)
    bpy.context.collection.objects.link(pivot)
    pivot.location = pivot_w
    pivot.rotation_euler = (0, theta, 0)

    for obj in (build_body(), build_resin(), build_ring()):
        obj.parent = pivot
        obj.location.z -= RING_Z                 # 支点（輪の中心）が原点になるようにずらす
    build_cord(mw)
    build_stage(0.0)

    tip_w = mw @ Vector((0, 0, -drop))
    center_w = mw @ Vector((0, 0, -(LENGTH * 0.5 + 0.0)))
    center_w.z += 0.5                            # 紐が少し入るよう、見る位置を上げる
    build_lights_camera(mw, tip_w, center_w)
    setup_render(res, samples)

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = os.path.abspath(out)
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
