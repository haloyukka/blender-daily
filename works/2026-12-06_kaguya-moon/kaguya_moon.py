"""
Blender制作日記 2026-12-06 : かぐや姫の月 (Kaguya Moon)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python kaguya_moon.py -- --render out.png
  試しレンダリング（540×675・24サンプル）は環境変数 PREVIEW=1 を付ける

内容:
  - ムーンイエローに光る満月（ノイズで海の濃淡、Voronoi で淡いクレーター）
  - 月のまわりの光の暈（かさ）は、透明な殻に「月の縁からの距離」で減衰する発光を乗せて作る
  - 月の下側にかかるたなびく雲（メタボール、後ろから透ける光）
  - 左右に竹林のシルエット（節つきの稈・垂れる笹の葉）
  - 手前に、斜めに切られて中から金色に光る竹（かぐや姫の竹）と、舞い上がる光の粒
  - 夜の藍色のホリゾントと小さな星
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import random
import sys
from mathutils import Vector, Matrix

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
MOON_COLOR = (1.0, 0.86, 0.32, 1.0)    # ムーンイエロー
MOON_MARIA = (0.90, 0.64, 0.18, 1.0)   # 月の海（濃い部分）の色
MOON_STRENGTH = 2.0                    # 月の明るさ
MOON_RADIUS = 2.3                      # 月の半径
MOON_POS = (0.4, 10.0, 7.8)            # 月の位置
HALO_STRENGTH = 0.8                    # 暈（かさ）の明るさ
HALO_WIDTH = 0.9                       # 暈の広がり
CLOUD_COLOR = (0.62, 0.58, 0.72, 1.0)  # 雲の色（藤色がかった灰）
SKY_TOP = (0.004, 0.008, 0.035, 1.0)   # 空の上の色
SKY_HORIZON = (0.05, 0.07, 0.20, 1.0)  # 地平近くの色
BAMBOO_COLOR = (0.10, 0.30, 0.10, 1.0) # 竹の緑
BAMBOO_STALKS = 9                      # 竹林の本数
GLOW_COLOR = (1.0, 0.70, 0.22, 1.0)    # 光る竹の中の色
GLOW_STRENGTH = 12.0                   # 光る竹の明るさ
SPARKS = 46                            # 舞い上がる光の粒の数
STARS = 70                             # 星の数
SEED = 6                               # 乱数シード
BLOOM = True                           # コンポジットでブルーム
RESOLUTION = (1080, 1350)              # SNS向け 4:5
SAMPLES = 128
if os.environ.get("PREVIEW"):            # 試しレンダリング用
    RESOLUTION, SAMPLES = (540, 675), 24
TURNTABLE = False                      # True で120フレームのゆっくり首振り


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.metaballs,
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


def link_obj(ob):
    bpy.context.collection.objects.link(ob)
    return ob


def mesh_from_bm(name, bm, mats, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    for m in (mats if isinstance(mats, (list, tuple)) else [mats]):
        me.materials.append(m)
    return link_obj(bpy.data.objects.new(name, me))


def hide_from_rays(ob, shadow=True, others=False):
    if shadow:
        ob.visible_shadow = False
    if others:
        for attr in ("visible_glossy", "visible_transmission", "visible_diffuse"):
            setattr(ob, attr, False)


def math_node(nt, op, a=None, b=None):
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


def new_material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    return m, nt, nt.nodes.new("ShaderNodeOutputMaterial")


def emission_material(name, color, strength):
    m, nt, out = new_material(name)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def moon_material():
    m, nt, out = new_material("Moon")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    # 海（大きな濃淡）
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.1
    set_input(noise, ["Detail"], 6.0)
    set_input(noise, ["Roughness"], 0.55)
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.48
    ramp.color_ramp.elements[0].color = MOON_MARIA
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = MOON_COLOR
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    # 淡いクレーター（Voronoi の距離で縁を少し明るく・中を少し暗く）
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 2.2
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    crater = nt.nodes.new("ShaderNodeMapRange")
    crater.inputs["From Min"].default_value = 0.0
    crater.inputs["From Max"].default_value = 0.35
    crater.inputs["To Min"].default_value = 0.82
    crater.inputs["To Max"].default_value = 1.0
    nt.links.new(vor.outputs["Distance"], crater.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs[0].default_value = 1.0
    nt.links.new(ramp.outputs["Color"], mul.inputs[6])
    nt.links.new(crater.outputs["Result"], mul.inputs[7])
    # 縁をほんの少し暗く（球らしさ）
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.25
    edge = math_node(nt, "SUBTRACT", 1.0, lw.outputs["Facing"])
    edge_s = nt.nodes.new("ShaderNodeMapRange")
    edge_s.inputs["To Min"].default_value = 0.7
    edge_s.inputs["To Max"].default_value = 1.0
    nt.links.new(edge, edge_s.inputs["Value"])
    strength = math_node(nt, "MULTIPLY", edge_s.outputs["Result"], MOON_STRENGTH)
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(mul.outputs[2], em.inputs["Color"])
    nt.links.new(strength, em.inputs["Strength"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def halo_material(shell_r):
    """透明な殻。画面上で月の縁から離れるほど弱くなる発光を足す"""
    m, nt, out = new_material("Halo")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(geo.outputs["Incoming"], dot.inputs[1])
    f = math_node(nt, "ABSOLUTE", dot.outputs["Value"])
    # 視線から見た中心からの距離 d = R * sqrt(1 - f^2)
    d = math_node(nt, "MULTIPLY", math_node(nt, "SQRT",
                  math_node(nt, "SUBTRACT", 1.0, math_node(nt, "MULTIPLY", f, f))), shell_r)
    over = math_node(nt, "MAXIMUM", math_node(nt, "SUBTRACT", d, MOON_RADIUS * 0.97), 0.0)
    g = math_node(nt, "EXPONENT", math_node(nt, "DIVIDE", over, -HALO_WIDTH))
    g = math_node(nt, "MULTIPLY", g, HALO_STRENGTH)
    g = math_node(nt, "MULTIPLY", g, math_node(nt, "POWER", f, 1.5))  # 殻のふちで0にする
    g = math_node(nt, "MULTIPLY", g, math_node(nt, "GREATER_THAN", d, MOON_RADIUS * 0.97))  # 月面には重ねない
    # 裏面は足さない（表だけで暈を作る）
    g = math_node(nt, "MULTIPLY", g, math_node(nt, "SUBTRACT", 1.0, geo.outputs["Backfacing"]))
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = MOON_COLOR
    nt.links.new(g, em.inputs["Strength"])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(tr.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Surface"])
    return m


def cloud_material():
    m, nt, out = new_material("Cloud")
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    dif.inputs["Color"].default_value = CLOUD_COLOR
    trl = nt.nodes.new("ShaderNodeBsdfTranslucent")
    trl.inputs["Color"].default_value = (1.0, 0.85, 0.55, 1.0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.55
    nt.links.new(dif.outputs[0], mix.inputs[1])
    nt.links.new(trl.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return m


def bamboo_material(name="Bamboo", color=BAMBOO_COLOR):
    m, nt, out = new_material(name)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    # 縦方向のすじ
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (14.0, 14.0, 0.6)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    nt.links.new(mp.outputs[0], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = tuple(c * 0.55 for c in color[:3]) + (1,)
    ramp.color_ramp.elements[1].color = tuple(min(1, c * 1.35) for c in color[:3]) + (1,)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.32
    set_input(bsdf, ["Specular IOR Level", "Specular"], 0.6)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return m


def leaf_material():
    m, nt, out = new_material("Leaf")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.07, 0.22, 0.07, 1)
    bsdf.inputs["Roughness"].default_value = 0.45
    set_input(bsdf, ["Subsurface Weight", "Subsurface"], 0.0)
    trl = nt.nodes.new("ShaderNodeBsdfTranslucent")
    trl.inputs["Color"].default_value = (0.25, 0.45, 0.08, 1)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.3
    nt.links.new(bsdf.outputs[0], mix.inputs[1])
    nt.links.new(trl.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return m


def stage_material():
    """床は暗い藍、壁は高さで藍色のグラデーションに光る"""
    m, nt, out = new_material("Stage")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0, 0, 0, 1)
    cr.elements[1].position = 0.14
    cr.elements[1].color = SKY_HORIZON
    e = cr.elements.new(0.75)
    e.color = SKY_TOP
    zn = nt.nodes.new("ShaderNodeMapRange")
    zn.inputs["From Min"].default_value = 0.0
    zn.inputs["From Max"].default_value = 16.0
    nt.links.new(sep.outputs["Z"], zn.inputs["Value"])
    nt.links.new(zn.outputs["Result"], ramp.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.0
    dif = nt.nodes.new("ShaderNodeBsdfPrincipled")
    dif.inputs["Base Color"].default_value = (0.012, 0.014, 0.03, 1)
    dif.inputs["Roughness"].default_value = 0.6
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(dif.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------
# モデル
# ---------------------------------------------------------------
def build_moon():
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=MOON_RADIUS)
    moon = mesh_from_bm("Moon", bm, moon_material(), smooth=True)
    moon.location = MOON_POS
    moon.rotation_euler = (0.4, 0.2, 0.9)  # 海の模様の向き
    hide_from_rays(moon)

    shell_r = MOON_RADIUS * 3.2
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=shell_r)
    halo = mesh_from_bm("Halo", bm, halo_material(shell_r), smooth=True)
    halo.location = MOON_POS
    hide_from_rays(halo, others=True)
    return moon


def build_clouds(rng):
    """月の下をたなびく雲。メタボールの見た目の半径は影響半径の約0.575倍"""
    mb = bpy.data.metaballs.new("Clouds")
    mb.resolution = 0.06
    mb.render_resolution = 0.04
    mb.threshold = 0.6
    ob = link_obj(bpy.data.objects.new("Clouds", mb))
    k = 1.0 / 0.575
    # 帯ごとに (中心x, z, 長さ, 厚み)
    bands = [(-1.2, 6.0, 5.6, 0.28), (2.3, 6.75, 4.2, 0.22), (-2.9, 7.6, 2.8, 0.16)]
    for cx, cz, length, thick in bands:
        n = int(length / 0.22)
        for i in range(n):
            t = i / (n - 1)
            x = cx - length / 2 + t * length
            taper = math.sin(math.pi * t) ** 0.6
            r = thick * (0.45 + 0.75 * taper) * rng.uniform(0.8, 1.15)
            e = mb.elements.new()
            e.co = (x, rng.uniform(-0.1, 0.1), cz + rng.uniform(-0.05, 0.08) * taper)
            e.radius = r * k
            e.stiffness = 2.0
            if rng.random() < 0.5 and taper > 0.3:  # 上にもこっと
                e2 = mb.elements.new()
                e2.co = (x + rng.uniform(-0.1, 0.1), e.co[1], cz + r * 0.8)
                e2.radius = r * 0.75 * k
                e2.stiffness = 2.0
    ob.location = (MOON_POS[0], MOON_POS[1] - 5.6, 0.0)
    ob.scale = (1.0, 0.6, 0.85)
    mb.materials.append(cloud_material())
    return ob


def leaf_bm(bm, length, width, droop):
    """笹の葉1枚（根元が原点、+X方向に伸びて先が垂れる）"""
    n = 8
    left, right, mid = [], [], []
    for i in range(n + 1):
        t = i / n
        x = t * length
        z = -droop * t * t
        w = width * math.sin(math.pi * min(1.0, t * 1.08)) ** 0.7 * (1 - 0.15 * t)
        left.append(bm.verts.new((x, w, z)))
        right.append(bm.verts.new((x, -w, z)))
        mid.append(bm.verts.new((x, 0, z + 0.008)))
    verts = []
    for i in range(n):
        bm.faces.new((left[i], mid[i], mid[i + 1], left[i + 1]))
        bm.faces.new((mid[i], right[i], right[i + 1], mid[i + 1]))
    return left + right + mid


def build_bamboo_stalk(rng, name, x, y, radius, height, mat, lean=0.0):
    bm = bmesh.new()
    seg_len = rng.uniform(0.9, 1.25)
    z = -0.2
    while z < height:
        h = min(seg_len, height - z)
        ret = bmesh.ops.create_cone(bm, cap_ends=False, segments=20,
                                    radius1=radius, radius2=radius * 0.985, depth=h)
        bmesh.ops.translate(bm, verts=ret["verts"], vec=(0, 0, z + h / 2))
        # 節：少し太いリング
        ring = bmesh.ops.create_cone(bm, cap_ends=False, segments=20,
                                     radius1=radius * 1.07, radius2=radius * 1.07, depth=0.035)
        bmesh.ops.translate(bm, verts=ring["verts"], vec=(0, 0, z + h))
        z += h
    ob = mesh_from_bm(name, bm, mat, smooth=True)
    ob.location = (x, y, 0)
    ob.rotation_euler = (lean * 0.3, lean, 0)
    return ob


def build_leaf_sprig(rng, base, direction, mat, count):
    bm = bmesh.new()
    for i in range(count):
        L = rng.uniform(0.55, 0.95)
        vs = leaf_bm(bm, L, L * 0.11, rng.uniform(0.12, 0.35))
        spread = (i - (count - 1) / 2) * rng.uniform(0.28, 0.4)
        rot = (Matrix.Rotation(direction + spread, 4, "Z")
               @ Matrix.Rotation(rng.uniform(0.15, 0.6), 4, "Y")
               @ Matrix.Rotation(rng.uniform(-0.5, 0.5), 4, "X"))
        bmesh.ops.transform(bm, verts=vs, matrix=rot)
    ob = mesh_from_bm("Sprig", bm, mat, smooth=True)
    ob.location = base
    return ob


def build_bamboo_grove(rng):
    mat = bamboo_material()
    leaf = leaf_material()
    # 左右に分けて、中央（月と光る竹）を空ける
    spots = []
    for i in range(BAMBOO_STALKS):
        side = -1 if i % 2 == 0 else 1
        x = side * rng.uniform(2.3, 5.0) + (side * 0.6 if i < 2 else 0)
        y = rng.uniform(-3.0, 4.5)
        spots.append((side, x, y))
    for i, (side, x, y) in enumerate(spots):
        r = rng.uniform(0.11, 0.19) * (1.15 if y < 0 else 1.0)
        lean = -side * rng.uniform(0.0, 0.06)
        build_bamboo_stalk(rng, f"Bamboo{i:02d}", x, y, r, 14.0, mat, lean)
        # 上のほうに枝葉（画面の内側へ垂れる）
        for k in range(rng.randint(2, 4)):
            z = rng.uniform(5.5, 10.5)
            xx = x + math.sin(lean) * z
            inward = 0.0 if side < 0 else math.pi
            build_leaf_sprig(rng, (xx, y - r * 0.5, z),
                             inward + rng.uniform(-0.6, 0.6), leaf, rng.randint(3, 6))
    # 手前の地面の笹（足元の暗さに少し形を足す）
    for k in range(10):
        side = -1 if k % 2 == 0 else 1
        build_leaf_sprig(rng, (side * rng.uniform(1.6, 4.2), rng.uniform(-3.5, -1.0),
                               rng.uniform(0.15, 0.4)),
                         rng.uniform(0, math.tau), leaf, rng.randint(3, 5))


def build_glowing_bamboo():
    """斜めに切られ、中から光る竹（かぐや姫の竹）"""
    radius, height = 0.42, 1.9
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=40,
                          radius1=radius, radius2=radius * 0.99, depth=height + 0.4)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0, 0, (height + 0.4) / 2 - 0.4))
    # 斜めの切り口（ブーリアンではなく bisect）
    n = Vector((0.0, -math.sin(math.radians(38)), math.cos(math.radians(38))))
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    res = bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-5, plane_co=(0, 0, height),
                                 plane_no=n, clear_outer=True)
    edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
    fill = bmesh.ops.holes_fill(bm, edges=edges, sides=0)
    for f in bm.faces:
        f.material_index = 0
    cap = fill["faces"]
    # 切り口の縁を残して、中を少し下げて光らせる
    bmesh.ops.inset_region(bm, faces=cap, thickness=0.045, depth=0.0)
    ext = bmesh.ops.extrude_face_region(bm, geom=cap)
    new_v = [v for v in ext["geom"] if isinstance(v, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=new_v, vec=-n * 0.18)
    for f in ext["geom"]:
        if isinstance(f, bmesh.types.BMFace):
            f.material_index = 1 if f.normal.dot(n) > 0.9 else 2
    bmesh.ops.delete(bm, geom=cap, context="FACES")  # 押し下げる前の面は消す
    # 節のリング
    for zz in (0.35, 1.25):
        ring = bmesh.ops.create_cone(bm, cap_ends=False, segments=40, radius1=radius * 1.06,
                                     radius2=radius * 1.06, depth=0.045)
        bmesh.ops.translate(bm, verts=ring["verts"], vec=(0, 0, zz))
    glow = emission_material("BambooGlow", GLOW_COLOR, GLOW_STRENGTH)
    inner = emission_material("BambooInner", GLOW_COLOR, GLOW_STRENGTH * 0.4)
    ob = mesh_from_bm("GlowingBamboo", bm,
                      [bamboo_material("BambooFront", (0.16, 0.40, 0.12, 1)), glow, inner],
                      smooth=True)
    for p in ob.data.polygons:  # 平らな切り口はフラットに
        if p.material_index == 1:
            p.use_smooth = False
    ob.location = (0.0, -2.2, 0.0)
    ob.rotation_euler = (0, 0, math.radians(-12))
    # 節から小枝の笹を一房
    build_leaf_sprig(random.Random(SEED + 1), (radius * 0.9, -2.2, 1.27), -0.5,
                     leaf_material(), 4)
    # 中の光で周りを照らす
    ld = bpy.data.lights.new("BambooLight", "POINT")
    ld.energy = 120
    ld.color = GLOW_COLOR[:3]
    ld.shadow_soft_size = 0.2
    lo = link_obj(bpy.data.objects.new("BambooLight", ld))
    lo.location = (0.0, -2.2 - 0.12, height + 0.08)
    lo.visible_camera = False
    return ob


def build_sparks(rng):
    mats = [emission_material(f"Spark{i}", c, s) for i, (c, s) in
            enumerate([(GLOW_COLOR, 18.0), ((1.0, 0.88, 0.55, 1), 14.0)])]
    for k in range(SPARKS):
        t = rng.random()
        z = 2.1 + t ** 1.3 * 2.6
        spread = 0.12 + t * 1.1
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=5,
                                  radius=rng.uniform(0.012, 0.035) * (1.2 - 0.5 * t))
        ob = mesh_from_bm(f"Spark{k:02d}", bm, rng.choice(mats), smooth=True)
        ob.location = (rng.gauss(0, spread * 0.6) + t * 0.5,
                       -2.2 + rng.uniform(-0.6, 0.8), z)
        hide_from_rays(ob, others=True)


def build_stars(rng):
    mat = emission_material("Star", (0.9, 0.92, 1.0, 1), 6.0)
    mx, my, mz = MOON_POS
    placed = 0
    while placed < STARS:
        x, z = rng.uniform(-9, 9), rng.uniform(6.0, 17.0)
        if math.hypot(x - mx, z - mz) < MOON_RADIUS * 2.4:
            continue
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=6, v_segments=4,
                                  radius=rng.uniform(0.012, 0.04))
        ob = mesh_from_bm(f"Star{placed:02d}", bm, mat)
        ob.location = (x, 15.6, z)
        hide_from_rays(ob, others=True)
        placed += 1


def build_stage():
    """ホリゾント（床から壁へ滑らかに立ち上がる）"""
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -12 + t * 2 * 24, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 12 + math.sin(a) * 4, 4 - math.cos(a) * 4
        prof.append((y, z))
    prof.append((16, 40))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-20, 20)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    return mesh_from_bm("Horizont", bm, stage_material(), smooth=True)


def build_lights_camera(target_loc):
    def area(name, loc, energy, size, color, aim):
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

    # 月の光：月の位置から手前へ（竹のふちと雲を後ろから照らす）
    mx, my, mz = MOON_POS
    area("MoonLight", (mx, my - 2.8, mz), 1000, 3.0, MOON_COLOR[:3], (0, -4, 4.5))
    # 青い夜の環境光
    area("NightFill", (-3, -10, 6), 90, 8.0, (0.35, 0.45, 1.0), (0, 0, 2))

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 38
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 5.6
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = (0.0, -12.5, 1.0)
    tcn = cam.constraints.new("TRACK_TO")
    tcn.target = target
    tcn.track_axis = "TRACK_NEGATIVE_Z"
    tcn.up_axis = "UP_Y"
    bpy.context.scene.camera = cam
    # ピントは光る竹
    cd.dof.focus_object = None
    cd.dof.focus_distance = (Vector((0, -2.2, 1.4)) - cam.location).length

    if TURNTABLE:  # 竹林なので一周ではなく、ゆっくり左右に首振り
        pivot = link_obj(bpy.data.objects.new("Pivot", None))
        pivot.location = (0, -2.2, 0)
        cam.parent = pivot
        cam.location = Vector(cam.location) - Vector(pivot.location)
        sc = bpy.context.scene
        sc.frame_start, sc.frame_end = 1, 120
        for f, a in ((1, -0.12), (61, 0.12), (121, -0.12)):
            pivot.rotation_euler = (0, 0, a)
            pivot.keyframe_insert("rotation_euler", frame=f)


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
        set_input(gl, ["Threshold"], 1.0)
        set_input(gl, ["Strength"], 0.35)
        set_input(gl, ["Size"], 0.6)
    else:
        gl.glare_type = "BLOOM" if "BLOOM" in [i.identifier for i in
                                               gl.bl_rna.properties["glare_type"].enum_items] else "FOG_GLOW"
        gl.threshold = 1.0
        gl.size = 8
        try:
            gl.mix = -0.3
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
        sc.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.01, 0.015, 0.04, 1)
    bg.inputs["Strength"].default_value = 0.3
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    clear_scene()
    rng = random.Random(SEED)
    build_stage()
    build_moon()
    build_clouds(rng)
    build_bamboo_grove(rng)
    build_glowing_bamboo()
    build_sparks(rng)
    build_stars(rng)
    build_lights_camera((0.0, 0.0, 4.2))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
