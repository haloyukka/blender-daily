"""
Blender制作日記 2026-12-03 : サイバネティック・ボール (Cybernetic Ball)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_ball.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 白い装甲パネルで覆われた球体。パネルの溝と光の通り道は、球面上の距離場の
    等値線でメッシュを切って作る（edge_split + face_split なので縁がなめらか）
  - 溝の奥に暗いコア球。チャンネルにはシアン／マゼンタの発光チューブを這わせる
  - 右側にオレンジに光るレンズ（黒いベゼル、金属リング、段々の発光アイリス、ガラスのドーム）
  - パネルに青い発光のマーキング、白いホリゾントに柔らかい影
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import random
import sys
from mathutils import Vector, Matrix, Quaternion, kdtree

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
CYAN = (0.0, 0.55, 1.0, 1.0)             # 発光チューブ1（シアン）
MAGENTA = (0.85, 0.0, 1.0, 1.0)          # 発光チューブ2（マゼンタ寄りの紫）
LENS_COLOR = (1.0, 0.32, 0.04, 1.0)      # レンズの発光（オレンジ）
DECAL_COLOR = (0.05, 0.4, 1.0, 1.0)      # パネルのマーキング（青）
GLOW_STRENGTH = 22.0                     # チューブの芯の発光の強さ
NEON_EDGE = 0.18                         # チューブの縁の明るさ（芯に対する比。低いほど色が濃い）
NEON_HOT = 0.1                           # 芯を白に寄せる量（0で色のまま）
BLOOM_STRENGTH = 1.0                     # ブルーム（光のにじみ）の強さ
BLOOM_SIZE = 0.45                        # ブルームの広がり
BLOOM_THRESHOLD = 6.0                    # これより明るい所だけにじませる（白いパネルは光らせない）
SATURATION = 1.25                        # 仕上げの彩度
LENS_STRENGTH = 7.0                      # レンズの発光の強さ
PANEL_COLOR = (0.6, 0.61, 0.64, 1.0)    # 白い装甲パネル
BLACK_COLOR = (0.012, 0.013, 0.016, 1.0) # 黒いパネル
CORE_COLOR = (0.02, 0.012, 0.04, 1.0)    # 溝の奥のコア
SHELL_THICKNESS = 0.045                  # 装甲の厚み
SEAM_WIDTH = 0.012                       # パネルの継ぎ目の半幅
BALL_TILT = (8.0, -6.0, 0.0)             # ボール全体の傾き（度）
ICO_LEVEL = 7                            # 球の細かさ（6で軽く、7で縁がきれい）
CORNER_SMOOTH = 2                        # 溝の角の丸め回数（大きいほど曲線的）
FLOOR_COLOR = (0.86, 0.87, 0.9, 1.0)     # 床・背景（白）
FSTOP = 5.6                              # ボケの強さ（小さいほどボケる）
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ

# 基板の回路パターン
CIRCUIT_SEED = 11                        # 配線のランダムの種（変えると模様が変わる）
CHIP_COUNT = 9                           # IC チップの数（両側からバスが伸びる）
SURFACE_BUSES = 1500                     # パネル上の配線バスの数（試行回数）
SMD_COUNT = 70                           # 小さなチップ部品の数
GROOVE_TRACES = 80                       # 発光する細い溝の配線の数（試行回数）
CORE_TRACES = 3000                       # 溝の奥のコアの回路の数（試行回数）
TRACE_WIDTH = 0.0042                     # 配線の半幅
TRACE_PITCH = 0.017                      # バスの配線の間隔
TRACE_GLOW_RATIO = 0.3                   # 白いパネル上で光る配線の割合
TRACE_METAL = (0.32, 0.34, 0.38, 1.0)    # 光らない配線の色（ガンメタル）
GROOVE_WIDTH = 0.011                     # 発光溝の半幅

R = 1.0                                 # 球の半径
CENTER_Z = 1.0                           # 球の中心の高さ（床に接地）
LENS_DIR = (58.0, 2.0)                   # レンズの向き（経度, 緯度：0,0 がカメラ側）
LENS_HOLE = 0.37                         # レンズ穴の半径

# 光の通り道（経度, 緯度）の折れ線。closed=True は一周つながる
CHANNELS = [
    # 名前, 点列, 半幅, 閉じる, チューブ [(横オフセット, 色)]
    ("main", [(-180, 10), (-80, 10), (-60, -12), (-15, -12), (0, -26), (30, -26),
              (45, -4), (58, 2), (90, 10), (180, 10)], 0.1, True,
     [(0.0, "cyan"), (0.046, "magenta"), (-0.046, "magenta")]),
    ("upper", [(-180, 38), (-100, 38), (-85, 27), (-35, 27), (-20, 42), (20, 42),
               (40, 26), (58, 2), (85, 34), (180, 38)], 0.042, True,
     [(0.0, "magenta")]),
    ("lower", [(-180, -42), (-65, -42), (-50, -54), (25, -54), (45, -32), (58, 2),
               (80, -38), (180, -42)], 0.042, True,
     [(0.0, "cyan")]),
    # 正面の角ばった枝（端は丸く閉じる）
    ("branch", [(-62, -4), (-48, 6), (-12, 6), (2, 17), (34, 17)], 0.032, False,
     [(0.0, "cyan")]),
    ("branch2", [(-170, -20), (-120, -20), (-105, -32), (-80, -32)], 0.032, False,
     [(0.0, "magenta")]),
]

# パネルの継ぎ目（チューブなし）：(経度1, 緯度1) → (経度2, 緯度2)
SEAMS = [
    # 上のキャップ
    ((-150, 44), (-150, 72)), ((-60, 44), (-60, 72)), ((25, 46), (25, 72)), ((120, 42), (120, 72)),
    # 下のキャップ
    ((-100, -58), (-100, -72)), ((-10, -58), (-10, -72)), ((100, -46), (100, -72)),
    # 中段
    ((-140, 6), (-140, 40)), ((-30, -18), (-30, 34)), ((120, 6), (120, 40)),
    ((-140, 14), (-140, -46)), ((-60, -6), (-60, -46)), ((10, -22), (10, -58)),
    ((150, -14), (150, -38)), ((-120, 40), (-80, 40)),
]
CAP_RINGS = [72, -72]                    # 極のまわりの丸い継ぎ目（緯度）

# 黒いパネルにする島（この点を含むパネルを黒くする：経度, 緯度）
BLACK_PANELS = [(-100, 19), (-25, -40)]

# 青いマーキング（経度, 緯度, 種類）
DECALS = [(-12, 33, "bars"), (8, -40, "slash"), (-45, -30, "bars"), (95, 22, "slash"),
          (-110, 25, "bars"), (70, 50, "bars"), (-25, 58, "slash"), (60, -55, "bars")]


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


def link_obj(name, data, parent=None):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    if parent:
        obj.parent = parent
    return obj


def bm_to_obj(name, bm, smooth=False, parent=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    return link_obj(name, me, parent)


def sph(lon, lat):
    """経度・緯度（度）→ 単位ベクトル。経度0・緯度0 がカメラ側（-Y）"""
    lo, la = math.radians(lon), math.radians(lat)
    return Vector((math.cos(la) * math.sin(lo), -math.cos(la) * math.cos(lo), math.sin(la)))


def to_lonlat(v):
    v = v.normalized()
    return math.degrees(math.atan2(v.x, -v.y)), math.degrees(math.asin(max(-1, min(1, v.z))))


def slerp_line(a, b, step=0.004):
    n = max(2, int((a - b).length / step) + 1)
    return [a.lerp(b, i / (n - 1)).normalized() for i in range(n)]


def path_points(pts, closed, step=0.004, smooth=CORNER_SMOOTH):
    """折れ線を球面上で細かく分割し、Chaikin法で角を丸める"""
    vs = [sph(*p) for p in pts]
    for _ in range(smooth):
        out = []
        n = len(vs)
        rng = range(n) if closed else range(n - 1)
        if not closed:
            out.append(vs[0])
        for i in rng:
            a, b = vs[i], vs[(i + 1) % n]
            out.append(a.lerp(b, 0.25).normalized())
            out.append(a.lerp(b, 0.75).normalized())
        if not closed:
            out.append(vs[-1])
        vs = out
    dense = []
    n = len(vs)
    for i in range(n if closed else n - 1):
        seg = slerp_line(vs[i], vs[(i + 1) % n], step)
        dense.extend(seg[:-1])
    if not closed:
        dense.append(vs[-1])
    return dense


def offset_path(pts, d, closed):
    """球面上で進行方向の横へ d だけずらす"""
    out = []
    n = len(pts)
    for i, p in enumerate(pts):
        a = pts[(i - 1) % n] if (closed or i > 0) else p
        b = pts[(i + 1) % n] if (closed or i < n - 1) else p
        t = (b - a).normalized()
        side = p.cross(t).normalized()
        out.append((p + side * d).normalized())
    return out


def make_kd(points):
    kd = kdtree.KDTree(len(points))
    for i, p in enumerate(points):
        kd.insert(p, i)
    kd.balance()
    return kd


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, metallic=0.0, coat=0.0, transmission=0.0, ior=1.45):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    set_input(b, ["Coat Weight", "Clearcoat"], coat)
    set_input(b, ["Coat Roughness", "Clearcoat Roughness"], 0.04)
    set_input(b, ["Transmission Weight", "Transmission"], transmission)
    set_input(b, ["IOR"], ior)
    return mat


def emission(name, color, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return mat


def neon(name, color, strength=None):
    """ネオン管：正面（芯）は白に近く明るく、縁は濃い色で暗め。
    AgX は明るい発光ほど色が抜けるので、縁の色を残して色の濃さを出す"""
    strength = GLOW_STRENGTH if strength is None else strength
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    # 正面ほど 1 になる係数
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], inv.inputs[1])
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    pw.inputs[1].default_value = 2.0
    nt.links.new(inv.outputs[0], pw.inputs[0])
    hot = tuple(c + (1 - c) * NEON_HOT for c in color[:3]) + (1.0,)
    col = nt.nodes.new("ShaderNodeMix")
    col.data_type = "RGBA"
    col.inputs[6].default_value = color
    col.inputs[7].default_value = hot
    nt.links.new(pw.outputs[0], col.inputs[0])
    st = nt.nodes.new("ShaderNodeMapRange")
    st.inputs["To Min"].default_value = strength * NEON_EDGE
    st.inputs["To Max"].default_value = strength
    nt.links.new(pw.outputs[0], st.inputs["Value"])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(col.outputs[2], em.inputs["Color"])
    nt.links.new(st.outputs[0], em.inputs["Strength"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return mat


def core_material():
    """溝の奥：暗い金属に、紫の回路っぽい光をうっすら"""
    mat = principled("Core", CORE_COLOR, 0.3, metallic=0.7)
    nt = mat.node_tree
    b = nt.nodes.get("Principled BSDF")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 9.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.55, 0.15, 1.0, 1)
    ramp.color_ramp.elements[1].position = 0.05
    ramp.color_ramp.elements[1].color = (0, 0, 0, 1)
    nt.links.new(vor.outputs["Distance"], ramp.inputs["Fac"])
    col = set_input(b, ["Emission Color", "Emission"], (0, 0, 0, 1))
    nt.links.new(ramp.outputs["Color"], col)
    set_input(b, ["Emission Strength"], 0.6)
    return mat


def iris_material():
    """レンズの奥：中心ほど明るいオレンジ"""
    mat = bpy.data.materials.new("Iris")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex.outputs["Object"], sep.inputs[0])
    # オブジェクト座標の xy 半径
    m1 = nt.nodes.new("ShaderNodeVectorMath")
    m1.operation = "LENGTH"
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(sep.outputs["X"], comb.inputs["X"])
    nt.links.new(sep.outputs["Y"], comb.inputs["Y"])
    nt.links.new(comb.outputs[0], m1.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.0, (1.0, 0.75, 0.3, 1)
    els[1].position, els[1].color = 0.22, (0.25, 0.04, 0.0, 1)
    e = els.new(0.08)
    e.color = LENS_COLOR
    nt.links.new(m1.outputs["Value"], ramp.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = LENS_STRENGTH
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    glossy = nt.nodes.new("ShaderNodeBsdfGlossy")
    glossy.inputs["Color"].default_value = (0.9, 0.5, 0.25, 1)
    glossy.inputs["Roughness"].default_value = 0.2
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(em.outputs[0], add.inputs[0])
    nt.links.new(glossy.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Surface"])
    _ = geo
    return mat


# ---------------------------------------------------------------
# 距離場（球面上の点 → 溝までの符号付き距離。負なら溝の中）
# ---------------------------------------------------------------
class ShellField:
    def __init__(self):
        self.groups = []    # (kd, half_width)
        self.paths = {}
        for name, pts, w, closed, _tubes in CHANNELS:
            dense = path_points(pts, closed)
            self.paths[name] = (dense, closed)
            self.groups.append((make_kd(dense), w))
        seam_pts = []
        for a, b in SEAMS:
            seam_pts += slerp_line(sph(*a), sph(*b), 0.003)
        for lat in CAP_RINGS:
            seam_pts += [sph(lon * 0.5, lat) for lon in range(-360, 360)]
        self.groups.append((make_kd(seam_pts), SEAM_WIDTH))
        self.lens = sph(*LENS_DIR)

    def add_group(self, points, w):
        if points:
            self.groups.append((make_kd(points), w))

    def sdf(self, p):
        p = p.normalized()
        d = (p - self.lens).length - LENS_HOLE
        for kd, w in self.groups:
            _co, _i, dist = kd.find(p)
            d = min(d, dist - w)
        return d


def iso_cut(bm, field):
    """距離場の0の線でメッシュを切り、溝の中の面を消す"""
    lay = bm.verts.layers.float.new("sdf")
    for v in bm.verts:
        s = field.sdf(v.co)
        if abs(s) < 1e-6:
            s = 1e-6
        v[lay] = s
    for e in [e for e in bm.edges if e.verts[0][lay] * e.verts[1][lay] < 0]:
        a, b = e.verts
        t = a[lay] / (a[lay] - b[lay])
        co = a.co.lerp(b.co, t).normalized() * R
        _ne, nv = bmesh.utils.edge_split(e, a, t)
        nv.co = co
        nv[lay] = 0.0
    for f in list(bm.faces):
        zs = [v for v in f.verts if v[lay] == 0.0]
        if len(zs) == 2:
            a, b = zs
            if not any(b in e.verts for e in a.link_edges if e in f.edges):
                bmesh.utils.face_split(f, a, b)
    kill = [f for f in bm.faces if sum(v[lay] for v in f.verts) < 0]
    bmesh.ops.delete(bm, geom=kill, context="FACES")


# ---------------------------------------------------------------
# モデル
# ---------------------------------------------------------------
def build_shell(field, parent, mats):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=ICO_LEVEL, radius=R)
    for v in bm.verts:
        v.co = v.co.normalized() * R
    iso_cut(bm, field)
    # 黒いパネル：溝で区切られた島ごとに塗る（縁が溝と一致してきれい）
    bm.faces.ensure_lookup_table()
    island = {}
    for f0 in bm.faces:
        if f0 in island:
            continue
        stack, island[f0] = [f0], f0.index
        while stack:
            f = stack.pop()
            for e in f.edges:
                for g in e.link_faces:
                    if g not in island:
                        island[g] = f0.index
                        stack.append(g)
    centers = [(f, f.calc_center_median()) for f in bm.faces]
    for lon, lat in BLACK_PANELS:
        d = sph(lon, lat) * R
        seed = min(centers, key=lambda fc: (fc[1] - d).length_squared)[0]
        members = [f for f in bm.faces if island[f] == island[seed]]
        print(f"black panel ({lon},{lat}): {len(members) / len(bm.faces):.1%} of shell")
        for f in members:
            f.material_index = 1
    obj = bm_to_obj("Shell", bm, smooth=True, parent=parent)
    for m in mats:
        obj.data.materials.append(m)
    sol = obj.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = SHELL_THICKNESS
    sol.offset = -1.0
    sol.use_even_offset = True
    sol.material_offset_rim = 2
    bev = obj.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.006
    bev.segments = 3
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(40)
    bev.harden_normals = True
    return obj


def build_core(parent):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=5, radius=R - SHELL_THICKNESS - 0.012)
    lens = sph(*LENS_DIR)
    # レンズの奥はコアに穴をあけて、アイリスを見せる
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.normalized().dot(lens) > 0.955], context="VERTS")
    obj = bm_to_obj("Core", bm, smooth=True, parent=parent)
    obj.data.materials.append(core_material())
    return obj


def build_tubes(field, parent):
    mats = {"cyan": neon("GlowCyan", CYAN),
            "magenta": neon("GlowMagenta", MAGENTA)}
    rad = R - SHELL_THICKNESS * 0.55
    for name, _pts, w, closed, tubes in CHANNELS:
        dense, closed = field.paths[name]
        for off, col in tubes:
            pts = offset_path(dense, off, closed) if off else dense
            pts = pts[::3]
            # レンズの穴の中を通る部分は切り捨てる
            lens = field.lens
            keep = [(p - lens).length > LENS_HOLE + 0.03 for p in pts]
            if closed and not all(keep):
                k0 = keep.index(False)
                pts, keep = pts[k0:] + pts[:k0], keep[k0:] + keep[:k0]
            runs, cur = [], []
            for p, k in zip(pts, keep):
                if k:
                    cur.append(p)
                elif cur:
                    runs.append(cur)
                    cur = []
            if cur:
                runs.append(cur)
            cyclic = closed and all(keep)
            cu = bpy.data.curves.new(f"Tube_{name}", "CURVE")
            cu.dimensions = "3D"
            cu.bevel_depth = min(0.02, w * 0.5) if len(tubes) == 1 else 0.02
            cu.bevel_resolution = 3
            for run in runs:
                if len(run) < 2:
                    continue
                sp = cu.splines.new("POLY")
                sp.points.add(len(run) - 1)
                for p, q in zip(sp.points, run):
                    c = q * rad
                    p.co = (c.x, c.y, c.z, 1.0)
                sp.use_cyclic_u = cyclic
            obj = link_obj(f"Tube_{name}_{col}", cu, parent)
            obj.data.materials.append(mats[col])


def lathe(name, prof, mats_idx=None, seg=96, parent=None, smooth=True):
    """(r, z) の断面を Z 軸まわりに回した回転体"""
    bm = bmesh.new()
    rings = []
    for r, z in prof:
        if r < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / seg),
                                        r * math.sin(2 * math.pi * i / seg), z)) for i in range(seg)])
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        for i in range(seg):
            j = (i + 1) % seg
            if len(a) == 1:
                f = bm.faces.new((a[0], b[i], b[j]))
            elif len(b) == 1:
                f = bm.faces.new((a[i], b[0], a[j]))
            else:
                f = bm.faces.new((a[i], b[i], b[j], a[j]))
            if mats_idx:
                f.material_index = mats_idx[k]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm_to_obj(name, bm, smooth=smooth, parent=parent)


def build_lens(parent, black, metal):
    axis = sph(*LENS_DIR)
    rot = Vector((0, 0, 1)).rotation_difference(axis).to_matrix().to_4x4()
    hole_z = math.sqrt(R * R - LENS_HOLE ** 2)
    # 黒いベゼル
    bez = lathe("LensBezel", [(LENS_HOLE + 0.03, hole_z - 0.03), (LENS_HOLE + 0.025, 1.005),
                              (LENS_HOLE + 0.005, 1.03), (0.27, 1.035), (0.25, 1.02),
                              (0.245, 0.93)], parent=parent)
    bez.data.materials.append(black)
    # 金属リング
    ring = lathe("LensRing", [(0.245, 1.0), (0.235, 1.012), (0.215, 1.012), (0.205, 0.995),
                              (0.205, 0.90)], parent=parent)
    ring.data.materials.append(metal)
    # 段々のアイリス（金属と発光を交互に）
    iris_mat = iris_material()
    prof = [(0.205, 0.92), (0.17, 0.92), (0.17, 0.895), (0.13, 0.895), (0.13, 0.87),
            (0.085, 0.87), (0.085, 0.85), (0.0, 0.85)]
    idx = [1, 0, 1, 0, 1, 0, 1]
    iris = lathe("LensIris", prof, mats_idx=idx, parent=parent, smooth=False)
    iris.data.materials.append(metal)
    iris.data.materials.append(iris_mat)
    # ガラスのドーム（オレンジがかった透明）
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=0.26)
    for v in list(bm.verts):
        if v.co.z < 0.13:
            bm.verts.remove(v)
    for v in bm.verts:
        v.co.z += 0.86 - 0.13
    dome = bm_to_obj("LensDome", bm, smooth=True, parent=parent)
    glass = principled("LensGlass", (1.0, 0.45, 0.15, 1), 0.03, transmission=1.0, ior=1.5)
    dome.data.materials.append(glass)
    # ベゼル上の小さな LED
    led = emission("LensLED", LENS_COLOR, LENS_STRENGTH * 1.5)
    for k, ang in enumerate((200, 220, 240)):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6, radius=0.012)
        a = math.radians(ang)
        r = LENS_HOLE - 0.02
        bmesh.ops.translate(bm, verts=bm.verts, vec=(r * math.cos(a), r * math.sin(a), 1.032))
        o = bm_to_obj(f"LensLED{k}", bm, smooth=True, parent=parent)
        o.data.materials.append(led)
    for o in (bez, ring, iris, dome) + tuple(c for c in parent.children if c.name.startswith("LensLED")):
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.data.transform(rot)


def tangent_frame(d):
    n = d.normalized()
    east = Vector((0, 0, 1)).cross(n)
    if east.length < 1e-4:
        east = Vector((1, 0, 0))
    east.normalize()
    north = n.cross(east)
    return n, east, north


def build_decals(field, parent):
    mat = emission("Decal", DECAL_COLOR, 6.0)
    bm = bmesh.new()

    def bar(center, n, u, v, length, width, height=0.008):
        hx, hy = length / 2, width / 2
        pts = []
        for sz in (-height, height):
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                pts.append(bm.verts.new(center + u * (sx * hx) + v * (sy * hy) + n * sz))
        f = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
        for idx in f:
            bm.faces.new([pts[i] for i in idx])

    for lon, lat, kind in DECALS:
        d = sph(lon, lat)
        if field.sdf(d) < 0.08:
            print("skip decal", lon, lat)
            continue
        n, east, north = tangent_frame(d)
        c = d * R
        if kind == "bars":
            for k in range(3):
                bar(c + north * (k - 1) * 0.03, n, east, north, 0.09 - k * 0.015, 0.012)
        else:
            sl = (east + north * 1.6).normalized()
            perp = n.cross(sl)
            for k in range(3):
                bar(c + east * (k - 1) * 0.035, n, sl, perp, 0.07, 0.011)
    obj = bm_to_obj("Decals", bm, parent=parent)
    obj.data.materials.append(mat)


# ---------------------------------------------------------------
# 基板の回路パターン
#   球面上を「直進 → 45°曲がる」で歩かせる配線を、並行のバスとして生やす。
#   進行方向は3Dの接ベクトルで持つので、極の近くでも歪まない。
# ---------------------------------------------------------------
class Avoid:
    """置いた配線との最小距離を調べる"""

    def __init__(self):
        self.pts, self.kd = [], None

    def add(self, pts):
        self.pts += pts
        self.kd = make_kd(self.pts) if self.pts else None

    def dist(self, p):
        return self.kd.find(p)[2] if self.kd else 9.0


def tangent(p, h):
    return (h - p * h.dot(p)).normalized()


def walk(rng, start, heading, ok, segs=(2, 5), seg_len=(0.05, 0.2), ds=0.004):
    """直進と45°の折れを繰り返す。ok(q) が False の点で止まる"""
    p = start.normalized()
    h = tangent(p, heading)
    pts = [p.copy()]
    cum = 0
    for _ in range(rng.randint(*segs)):
        for _ in range(max(1, int(rng.uniform(*seg_len) / ds))):
            q = (p + h * ds).normalized()
            if not ok(q):
                return pts
            h = tangent(q, h)
            p = q
            pts.append(p.copy())
        turn = rng.choice((-45, 45))
        if abs(cum + turn) > 90:   # 元の向きから90°以上は曲げない（基板らしく）
            turn = -turn
        cum += turn
        h = tangent(p, Quaternion(p, math.radians(turn)) @ h)
    return pts


def path_len(pts):
    return sum((pts[i + 1] - pts[i]).length for i in range(len(pts) - 1))


def ribbon(bm, pts, hw, r_top, r_bot):
    """球面に沿った平たい帯（配線）"""
    prev = None
    n = len(pts)
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        side = p.cross(t).normalized()
        a, b = (p + side * hw).normalized(), (p - side * hw).normalized()
        ring = [bm.verts.new(a * r_bot), bm.verts.new(a * r_top),
                bm.verts.new(b * r_top), bm.verts.new(b * r_bot)]
        if prev:
            for j in range(3):
                bm.faces.new((prev[j], ring[j], ring[j + 1], prev[j + 1]))
        prev = ring


def disc(bm, p, rad, r_top, r_bot, seg=16):
    """球面に沿った円盤（パッド）"""
    n, east, north = tangent_frame(p)
    top, bot = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        d = (n + (east * math.cos(a) + north * math.sin(a)) * rad).normalized()
        top.append(bm.verts.new(d * r_top))
        bot.append(bm.verts.new(d * r_bot))
    bm.faces.new(top)
    for i in range(seg):
        j = (i + 1) % seg
        bm.faces.new((bot[i], bot[j], top[j], top[i]))


def box_on_sphere(bm, c, n, u, v, hu, hv, h0, h1):
    """球面上 c に、接平面に沿った直方体（u, v 方向の半幅、法線方向 h0〜h1）"""
    pts = []
    for hz in (h0, h1):
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            pts.append(bm.verts.new(c + u * (su * hu) + v * (sv * hv) + n * hz))
    for idx in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        bm.faces.new([pts[i] for i in idx])


class Circuits:
    def __init__(self, field):
        self.field = field
        self.rng = random.Random(CIRCUIT_SEED)
        self.avoid = Avoid()
        self.grooves = []       # 発光溝の配線
        self.traces = []        # (点列, 種類) パネル上の配線
        self.pads = []          # (点, 種類)
        self.chips = []         # (中心, n, east, north)
        self.make_grooves()

    def rand_point(self, lat_max=0.93):
        while True:
            v = Vector([self.rng.gauss(0, 1) for _ in range(3)]).normalized()
            if abs(v.z) < lat_max:
                return v

    def rand_heading(self, p):
        n, east, north = tangent_frame(p)
        a = math.radians(self.rng.choice((0, 90, 180, 270, 45, 135)))
        return east * math.cos(a) + north * math.sin(a)

    # --- 発光する細い溝（装甲を切る前に作り、距離場に足す） ---
    def make_grooves(self):
        f = self.field
        av = Avoid()
        for _ in range(GROOVE_TRACES):
            p = self.rand_point(0.8)
            if f.sdf(p) < 0.06 or av.dist(p) < 0.12:
                continue
            pts = walk(self.rng, p, self.rand_heading(p),
                       lambda q: f.sdf(q) > 0.05 and av.dist(q) > 0.07,
                       segs=(2, 4), seg_len=(0.06, 0.18), ds=0.003)
            if path_len(pts) < 0.12:
                continue
            self.grooves.append(pts)
            av.add(pts)
        pads = [g[i] for g in self.grooves for i in (0, -1)]
        f.add_group([p for g in self.grooves for p in g], GROOVE_WIDTH)
        f.add_group(pads, GROOVE_WIDTH * 2.0)   # 端は丸いパッド状に広げる
        print("grooves:", len(self.grooves))

    # --- パネル上の配線 ---
    def bus(self, start, heading, count, kind_fn, start_pad=True, ok_center=None, segs=(2, 5),
            seg_len=(0.05, 0.22)):
        f = self.field
        half = (count - 1) / 2 * TRACE_PITCH
        margin = 0.02 + half
        gap = 0.021 + half
        ok = ok_center or (lambda q: f.sdf(q) > margin and self.avoid.dist(q) > gap)
        center = walk(self.rng, start, heading, ok, segs=segs, seg_len=seg_len)
        if path_len(center) < 0.06:
            return 0
        placed = []
        for k in range(count):
            off = (k - (count - 1) / 2) * TRACE_PITCH
            pts = offset_path(center, off, False) if off else list(center)
            # 隣どうしでパッドがぶつからないよう、1本おきに少し短くする
            if k % 2 and len(pts) > 12:
                pts = pts[:-6]
            good = []
            for q in pts:
                if f.sdf(q) < 0.018:
                    break
                good.append(q)
            if len(good) < 6:
                continue
            kind = kind_fn(good[0])
            self.traces.append((good[::2] + [good[-1]], kind))
            self.pads.append((good[-1], kind))
            if start_pad:
                self.pads.append((good[0], kind))
            placed += good
        self.avoid.add(placed)
        return 1

    def make_surface(self, is_black, extra_avoid):
        f = self.field
        rng = self.rng
        self.avoid.add(extra_avoid)

        def kind_fn(p):
            if is_black(p):
                return "cyan"
            return "glow" if rng.random() < TRACE_GLOW_RATIO else "metal"

        # IC チップ：両側からバスを伸ばす
        tries = 0
        while len(self.chips) < CHIP_COUNT and tries < 400:
            tries += 1
            c = self.rand_point(0.85)
            if f.sdf(c) < 0.14 or any((c - o[0]).length < 0.35 for o in self.chips):
                continue
            if self.avoid.dist(c) < 0.12:
                continue
            n, east, north = tangent_frame(c)
            ang = math.radians(rng.choice((0, 45, 90, 135)))
            u = east * math.cos(ang) + north * math.sin(ang)
            v = n.cross(u)
            count = rng.randint(3, 5)
            self.chips.append((c, n, u, v, count))
            for sgn in (1, -1):
                s = (c + v * sgn * 0.052).normalized()
                kind = "cyan" if is_black(c) else ("glow" if rng.random() < 0.5 else "metal")
                self.bus(s, v * sgn, count, lambda p, k=kind: k, start_pad=False,
                         ok_center=lambda q, c=c: f.sdf(q) > 0.022 + count * TRACE_PITCH / 2 and
                         (self.avoid.dist(q) > 0.03 + count * TRACE_PITCH / 2), segs=(2, 4))
            # チップの周りに配線を寄せない
            self.avoid.add([(c + u * a + v * b).normalized() for a in (-0.06, 0, 0.06) for b in (-0.04, 0, 0.04)])

        # 自由なバス
        for _ in range(SURFACE_BUSES):
            p = self.rand_point(0.97)
            if f.sdf(p) < 0.03 or self.avoid.dist(p) < 0.035:
                continue
            count = rng.choice((1, 1, 2, 2, 3, 3, 4, 5, 6))
            self.bus(p, self.rand_heading(p), count, kind_fn, seg_len=(0.04, 0.26))
        # 小さなチップ部品（すき間に置く）
        self.smds = []
        tries = 0
        while len(self.smds) < SMD_COUNT and tries < SMD_COUNT * 40:
            tries += 1
            p = self.rand_point(0.97)
            if f.sdf(p) < 0.03 or self.avoid.dist(p) < 0.018:
                continue
            if any((p - q[0]).length < 0.03 for q in self.smds):
                continue
            n, east, north = tangent_frame(p)
            a = math.radians(rng.choice((0, 45, 90, 135)))
            u = east * math.cos(a) + north * math.sin(a)
            self.smds.append((p, n, u, n.cross(u), rng.random() < 0.25))
        print("chips:", len(self.chips), "traces:", len(self.traces), "smd:", len(self.smds))

    # --- ジオメトリ ---
    def build_grooves(self, parent, mats):
        rad = R - SHELL_THICKNESS * 0.45
        for i, g in enumerate(self.grooves):
            col = "cyan" if i % 3 else "magenta"
            cu = bpy.data.curves.new(f"Groove{i}", "CURVE")
            cu.dimensions = "3D"
            cu.bevel_depth = 0.0055
            cu.bevel_resolution = 2
            pts = g[::2] + [g[-1]]
            sp = cu.splines.new("POLY")
            sp.points.add(len(pts) - 1)
            for pt, q in zip(sp.points, pts):
                c = q * rad
                pt.co = (c.x, c.y, c.z, 1.0)
            obj = link_obj(f"Groove{i}", cu, parent)
            obj.data.materials.append(mats[col])
        bm = bmesh.new()
        for g in self.grooves:
            for p in (g[0], g[-1]):
                disc(bm, p, 0.014, rad + 0.004, rad - 0.01)
        obj = bm_to_obj("GroovePads", bm, smooth=True, parent=parent)
        obj.data.materials.append(mats["cyan"])

    def build_surface(self, parent, mats):
        top, bot = R + 0.0022, R - 0.003
        groups = {k: bmesh.new() for k in ("metal", "glow", "cyan")}
        for pts, kind in self.traces:
            ribbon(groups[kind], pts, TRACE_WIDTH, top, bot)
        vias = bmesh.new()
        for p, kind in self.pads:
            disc(groups[kind], p, 0.0095, top + 0.0002, bot)
            disc(vias, p, 0.0038, top + 0.0007, bot)
        for kind, bm in groups.items():
            obj = bm_to_obj(f"Traces_{kind}", bm, parent=parent)
            obj.data.materials.append(mats[kind])
        obj = bm_to_obj("Vias", vias, parent=parent)
        obj.data.materials.append(mats["via"])
        # IC チップ（黒いパッケージ＋両側のピン＋1番ピンの印）
        body, pins, dots = bmesh.new(), bmesh.new(), bmesh.new()
        for c, n, u, v, count in self.chips:
            cc = c * R
            box_on_sphere(body, cc, n, u, v, 0.07, 0.038, -0.006, 0.014)
            for sgn in (1, -1):
                for k in range(count):
                    a = (k - (count - 1) / 2) * TRACE_PITCH
                    box_on_sphere(pins, cc + u * a + v * sgn * 0.044, n, u, v, 0.0045, 0.008, -0.004, 0.006)
            box_on_sphere(dots, cc + u * -0.05 + v * 0.02, n, u, v, 0.005, 0.005, 0.014, 0.0155)
        for p, n, u, v, lit in self.smds:
            cc = p * R
            box_on_sphere(dots if lit else body, cc, n, u, v, 0.0085, 0.0055, -0.003, 0.0065)
            for sgn in (1, -1):
                box_on_sphere(pins, cc + u * sgn * 0.011, n, u, v, 0.0028, 0.0055, -0.003, 0.006)
        for name, bm, key in (("ChipBody", body, "chip"), ("ChipPins", pins, "pin"), ("ChipDot", dots, "glow")):
            obj = bm_to_obj(name, bm, parent=parent)
            obj.data.materials.append(mats[key])


def build_core_circuits(field, parent):
    """溝の奥（コアの表面）に細かい回路を光らせる。溝の中から見える所だけに置く"""
    rng = random.Random(CIRCUIT_SEED + 1)
    rc = R - SHELL_THICKNESS - 0.012 + 0.0015
    av = Avoid()
    paths = []
    for _ in range(CORE_TRACES):
        p = Vector([rng.gauss(0, 1) for _ in range(3)]).normalized()
        if field.sdf(p) > -0.004 or av.dist(p) < 0.012:
            continue
        n, east, north = tangent_frame(p)
        a = math.radians(rng.choice((0, 90, 180, 270, 45, 135)))
        pts = walk(rng, p, east * math.cos(a) + north * math.sin(a),
                   lambda q: field.sdf(q) < 0.02 and av.dist(q) > 0.01,
                   segs=(2, 4), seg_len=(0.015, 0.07), ds=0.003)
        if len(pts) < 6:
            continue
        paths.append(pts)
        av.add(pts)
    mats = [emission("CoreTraceA", (0.5, 0.0, 1.0, 1), 4.0), emission("CoreTraceB", CYAN, 3.5)]
    bms = [bmesh.new(), bmesh.new()]
    for i, pts in enumerate(paths):
        bm = bms[0 if i % 3 else 1]
        ribbon(bm, pts, 0.0022, rc + 0.0008, rc - 0.001)
        disc(bm, pts[-1], 0.0055, rc + 0.001, rc - 0.001, seg=10)
    for i, bm in enumerate(bms):
        obj = bm_to_obj(f"CoreCircuit{i}", bm, parent=parent)
        obj.data.materials.append(mats[i])
    print("core traces:", len(paths))


def build_stage():
    """床から奥へ立ち上がる白いホリゾント"""
    bm = bmesh.new()
    prof = []
    for i in range(33):
        t = i / 32
        if t < 0.5:
            y, z = -8 + t * 2 * 10, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 2 + math.sin(a) * 3, 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((5, 10))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-12, 12)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    floor = bm_to_obj("Backdrop", bm, smooth=True)
    if floor.data.polygons[0].normal.z < 0:
        floor.data.flip_normals()
    floor.data.materials.append(principled("Backdrop", FLOOR_COLOR, 0.45))


def build_lights_camera():
    target_pt = Vector((0, 0, 0.95))

    def area(name, loc, energy, size, color=(1, 1, 1), size_y=None, aim=None, spread=None):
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
        d = (aim or Vector((0, 0, CENTER_Z))) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-3.2, -3.4, 4.6), 450, 3.0, (1.0, 0.98, 0.96))
    area("Fill", (4.0, -3.0, 2.2), 50, 3.0, (0.92, 0.95, 1.0))
    area("Top", (0.5, 0.5, 5.0), 150, 2.0)
    area("Rim", (2.6, 3.0, 2.6), 500, 1.0, (0.85, 0.9, 1.0))
    # 背景を白く飛ばす
    area("BgWash", (0, -2.0, 6.0), 1800, 6.0, aim=Vector((0, 4.5, 2.5)))

    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    target.location = target_pt

    cd = bpy.data.cameras.new("Camera")
    cd.lens = 85
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = bpy.data.objects.new("Camera", cd)
    bpy.context.collection.objects.link(cam)
    cam.location = (0.9, -7.6, 2.3)
    tc = cam.constraints.new("TRACK_TO")
    tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"
    tc.up_axis = "UP_Y"
    bpy.context.scene.camera = cam

    if TURNTABLE:
        pivot = bpy.data.objects.new("Pivot", None)
        bpy.context.collection.objects.link(pivot)
        cam.parent = pivot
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
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 12
    sc.cycles.caustics_refractive = False
    sc.cycles.caustics_reflective = False
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    sc.view_settings.exposure = 0.0
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.9, 0.92, 1.0, 1)
    bg.inputs["Strength"].default_value = 0.22


def setup_compositor():
    """色付きのブルーム（Glare）と彩度アップ。Blender 5.x はノードグループ、4.x は scene.node_tree"""
    sc = bpy.context.scene
    if hasattr(sc, "compositing_node_group"):
        nt = bpy.data.node_groups.new("Compositing", "CompositorNodeTree")
        nt.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        sc.compositing_node_group = nt
        out = nt.nodes.new("NodeGroupOutput")
        out_sock = out.inputs[0]
    else:
        sc.use_nodes = True
        nt = sc.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("CompositorNodeComposite")
        out_sock = out.inputs["Image"]
    rl = nt.nodes.new("CompositorNodeRLayers")
    glare = nt.nodes.new("CompositorNodeGlare")
    if "Type" in glare.inputs:          # 5.x：設定はソケット
        glare.inputs["Type"].default_value = "Bloom"
        glare.inputs["Quality"].default_value = "High"
        glare.inputs["Threshold"].default_value = BLOOM_THRESHOLD
        glare.inputs["Strength"].default_value = BLOOM_STRENGTH
        glare.inputs["Size"].default_value = BLOOM_SIZE
        if "Saturation" in glare.inputs:
            glare.inputs["Saturation"].default_value = 1.3
    else:                               # 4.x：設定はプロパティ
        glare.glare_type = "BLOOM" if "BLOOM" in [e.identifier for e in glare.bl_rna.properties["glare_type"].enum_items] else "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = BLOOM_THRESHOLD
        glare.size = 8
        if hasattr(glare, "strength"):
            glare.strength = BLOOM_STRENGTH
    hs = nt.nodes.new("CompositorNodeHueSat")
    hs.inputs["Saturation"].default_value = SATURATION
    nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
    nt.links.new(glare.outputs[0], hs.inputs["Image"])
    nt.links.new(hs.outputs[0], out_sock)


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
    ball = bpy.data.objects.new("Ball", None)
    bpy.context.collection.objects.link(ball)
    ball.location = (0, 0, CENTER_Z)
    ball.rotation_euler = [math.radians(a) for a in BALL_TILT]

    white = principled("PanelWhite", PANEL_COLOR, 0.25, coat=0.6)
    black = principled("PanelBlack", BLACK_COLOR, 0.25, coat=0.5)
    rim = principled("PanelRim", (0.012, 0.012, 0.016, 1), 0.2, coat=0.6)   # 溝の壁は黒（光を際立たせる）
    metal = principled("Metal", (0.75, 0.76, 0.8, 1), 0.22, metallic=1.0)

    field = ShellField()
    circuits = Circuits(field)          # 発光溝を距離場に足してから装甲を切る
    shell = build_shell(field, ball, [white, black, rim])
    build_core(ball)
    build_core_circuits(field, ball)
    build_tubes(field, ball)
    glow = {"cyan": neon("GlowCyan2", CYAN),
            "magenta": neon("GlowMagenta2", MAGENTA)}
    circuits.build_grooves(ball, glow)
    build_lens(ball, black, metal)

    # 黒いパネルの上かどうか（装甲の面の中心から最寄りを引く）
    me = shell.data
    kd = make_kd([p.center.normalized() for p in me.polygons])
    mat_idx = [p.material_index for p in me.polygons]

    def is_black(p):
        return mat_idx[kd.find(p.normalized())[1]] == 1

    decal_avoid = []
    for lon, lat, _k in DECALS:
        d = sph(lon, lat)
        n, east, north = tangent_frame(d)
        decal_avoid += [(d + east * a + north * b).normalized()
                        for a in (-0.06, 0, 0.06) for b in (-0.05, 0, 0.05)]
    circuits.make_surface(is_black, decal_avoid)
    circuits.build_surface(ball, {
        "metal": principled("TraceMetal", TRACE_METAL, 0.3, metallic=0.85),
        "glow": emission("TraceGlow", DECAL_COLOR, 3.0),
        "cyan": emission("TraceCyan", CYAN, 3.5),
        "via": principled("Via", (0.02, 0.02, 0.025, 1), 0.4),
        "chip": principled("ChipBody", (0.015, 0.016, 0.02, 1), 0.35, coat=0.4),
        "pin": principled("ChipPin", (0.8, 0.78, 0.72, 1), 0.25, metallic=1.0),
    })
    build_decals(field, ball)
    build_stage()
    build_lights_camera()
    setup_render(res, samples)
    setup_compositor()

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = os.path.abspath(out)
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
