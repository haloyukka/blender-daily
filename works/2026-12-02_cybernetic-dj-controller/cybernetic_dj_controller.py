"""
Blender制作日記 2026-12-02 : サイバネティック・DJコントローラー (Cybernetic DJ Controller)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python cybernetic_dj_controller.py -- --render out.png
  試し用: -- --res 540 675 --samples 24 --render test.png

内容:
  - 2デッキ + 2チャンネルミキサーのコントローラー（ロゴなしのオリジナル造形）
  - ジョグホイール：ローレット加工の側面、回路リング柄の天板、外周の LED リング
  - 8パッド×2、ノブ（インジケーター付き）、チャンネルフェーダー、クロスフェーダー、
    テンポフェーダー、レベルメーター、スペクトラム表示窓
  - 天板に45°で曲がる光る配線。左はシアン、右はマゼンタへ位置でグラデーション
  - 本体は浮かせて、下面のアンダーグロウを黒い鏡面の床に映す
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import os
import random
import sys
from mathutils import Vector

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
GLOW_A = (0.0, 0.85, 1.0, 1.0)           # 発光色A（シアン：左側）
GLOW_B = (1.0, 0.1, 0.65, 1.0)           # 発光色B（マゼンタ：右側）
GLOW_STRENGTH = 4.0                      # LED・リングの発光の強さ
PAD_STRENGTH = 2.2                       # パッドの発光の強さ
TRACE_STRENGTH = 3.0                     # 天板の配線の発光の強さ
UNDERGLOW_STRENGTH = 6.0                 # 下面アンダーグロウの強さ
JOG_LIT = 0.72                           # ジョグ外周 LED リングの点灯割合（0〜1）
PADS_LIT = 0.75                          # 点灯しているパッドの割合
BODY_COLOR = (0.012, 0.013, 0.018, 1.0)  # 天板・本体の黒
METAL_COLOR = (0.10, 0.11, 0.13, 1.0)    # ガンメタル
FLOOR_COLOR = (0.006, 0.008, 0.016, 1.0) # 床・背景（黒に近い紺）
CAM_AZIMUTH = -32.0                      # カメラの横位置（度、0で真正面）
CAM_ELEVATION = 38.0                     # カメラの高さ（度）
CAM_DISTANCE = 12.0                      # カメラ距離
FSTOP = 5.6                              # ボケの強さ（小さいほどボケる）
BLOOM = True                             # コンポジットのグレアで光をにじませる
RESOLUTION = (1080, 1350)                # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                        # True で120フレームの回転アニメ
SEED = 11

# 形の固定寸法（1.0 = 約10cm）
ZB = 0.14            # 本体の底
ZT = 0.52            # 天板の上面
BODY_W, BODY_D = 5.1, 2.9
JOG_X, JOG_Y, JOG_R = 1.62, 0.32, 0.66
MIX_X = 0.84         # ミキサーパネルの半幅
CH_X = 0.42          # チャンネルの x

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


def get_input(node, names):
    for n in names:
        if n in node.inputs:
            return node.inputs[n]
    return None


def smooth_by_angle(obj, deg=32):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(deg))
    except Exception:
        for p in obj.data.polygons:
            p.use_smooth = True


class Batch:
    """同じマテリアルのパーツを1つのメッシュにまとめる"""

    def __init__(self, name, mat, smooth=True):
        self.name, self.mat, self.smooth = name, mat, smooth
        self.bm = bmesh.new()

    def _bevel(self, verts, width, seg=2):
        if width <= 0:
            return
        vs = set(verts)
        edges = {e for v in vs for e in v.link_edges if e.verts[0] in vs and e.verts[1] in vs}
        bmesh.ops.bevel(self.bm, geom=list(edges), offset=width, segments=seg,
                        affect="EDGES", profile=0.6)

    def box(self, c, size, bevel=0.01, seg=2):
        res = bmesh.ops.create_cube(self.bm, size=1.0)
        vs = res["verts"]
        for v in vs:
            v.co = Vector((v.co.x * size[0] + c[0], v.co.y * size[1] + c[1], v.co.z * size[2] + c[2]))
        self._bevel(vs, bevel, seg)

    def prism(self, pts, z0, z1, bevel=0.0, seg=2):
        """2D の多角形 pts を z0〜z1 に押し出す"""
        bm = self.bm
        lo = [bm.verts.new((x, y, z0)) for x, y in pts]
        hi = [bm.verts.new((x, y, z1)) for x, y in pts]
        n = len(pts)
        bm.faces.new(lo[::-1])
        bm.faces.new(hi)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
        self._bevel(lo + hi, bevel, seg)

    def cyl(self, c, r, h, seg=40, bevel=0.0, teeth=0, depth=0.0, z_from_center=True):
        pts = circle_pts(c[0], c[1], r, seg, teeth, depth)
        z0 = c[2] - h / 2 if z_from_center else c[2]
        self.prism(pts, z0, z0 + h, bevel)

    def arc_ring(self, c, r_in, r_out, h, a0=0.0, a1=360.0, seg=48):
        """円環（または円弧）。c の z が下面"""
        full = abs(a1 - a0) >= 359.9
        n = seg if full else max(2, int(seg * abs(a1 - a0) / 360.0))
        bm = self.bm
        cnt = n if full else n + 1
        loops = []
        for r in (r_in, r_out):
            for z in (c[2], c[2] + h):
                row = []
                for i in range(cnt):
                    a = math.radians(a0 + (a1 - a0) * i / n)
                    row.append(bm.verts.new((c[0] + math.cos(a) * r, c[1] + math.sin(a) * r, z)))
                loops.append(row)
        in_lo, in_hi, out_lo, out_hi = loops
        m = cnt if full else cnt - 1
        for i in range(m):
            j = (i + 1) % cnt
            bm.faces.new((out_lo[i], out_lo[j], out_hi[j], out_hi[i]))   # 外壁
            bm.faces.new((in_lo[j], in_lo[i], in_hi[i], in_hi[j]))       # 内壁
            bm.faces.new((out_hi[i], out_hi[j], in_hi[j], in_hi[i]))     # 上面
            bm.faces.new((out_lo[j], out_lo[i], in_lo[i], in_lo[j]))     # 下面
        if not full:
            bm.faces.new((in_lo[0], out_lo[0], out_hi[0], in_hi[0]))
            bm.faces.new((out_lo[-1], in_lo[-1], in_hi[-1], out_hi[-1]))

    def strip(self, pts, width, z, h=0.004):
        """折れ線 pts に沿った細い帯（光る配線）"""
        hw = width / 2
        for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
            dx, dy = x1 - x0, y1 - y0
            L = math.hypot(dx, dy)
            if L < 1e-6:
                continue
            ux, uy = dx / L, dy / L
            # 端を半幅ぶん伸ばして角のすき間を埋める
            ax, ay = x0 - ux * hw, y0 - uy * hw
            bx, by = x1 + ux * hw, y1 + uy * hw
            nx, ny = -uy * hw, ux * hw
            self.prism([(ax + nx, ay + ny), (ax - nx, ay - ny), (bx - nx, by - ny), (bx + nx, by + ny)],
                       z, z + h)

    def build(self):
        bm = self.bm
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(self.mat)
        obj = bpy.data.objects.new(self.name, me)
        bpy.context.collection.objects.link(obj)
        if self.smooth:
            smooth_by_angle(obj)
        return obj


def circle_pts(cx, cy, r, seg=40, teeth=0, depth=0.0):
    """円（teeth > 0 ならローレットのぎざぎざ付き）"""
    pts = []
    n = seg if not teeth else teeth * 2
    for i in range(n):
        a = math.tau * i / n
        rr = r - (depth if (teeth and i % 2) else 0.0)
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    return pts


def chamfer(path, r=0.07):
    """折れ線の角を45°ぎみに面取りする（基板の配線っぽく）"""
    out = [path[0]]
    for i in range(1, len(path) - 1):
        p0, p1, p2 = Vector(path[i - 1]), Vector(path[i]), Vector(path[i + 1])
        d0, d1 = (p0 - p1), (p2 - p1)
        rr = min(r, d0.length / 2, d1.length / 2)
        out.append(tuple(p1 + d0.normalized() * rr))
        out.append(tuple(p1 + d1.normalized() * rr))
    out.append(path[-1])
    return out


def mirror(path):
    return [(-x, y) for x, y in path]


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, metallic=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], color)
    set_input(bsdf, ["Roughness"], rough)
    set_input(bsdf, ["Metallic"], metallic)
    return mat


def glow_color_mat(name, color, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], (0.01, 0.01, 0.01, 1))
    set_input(bsdf, ["Emission Color", "Emission"], color)
    set_input(bsdf, ["Emission Strength"], strength)
    return mat


def gradient_glow_mat(name, strength):
    """ワールドの x 位置でシアン→マゼンタに変わる発光"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_input(bsdf, ["Base Color"], (0.01, 0.01, 0.01, 1))
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["From Min"].default_value = -2.6
    rng.inputs["From Max"].default_value = 2.6
    nt.links.new(sep.outputs["X"], rng.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.38
    ramp.color_ramp.elements[0].color = GLOW_A
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = GLOW_B
    nt.links.new(rng.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], get_input(bsdf, ["Emission Color", "Emission"]))
    set_input(bsdf, ["Emission Strength"], strength)
    return mat


def plate_material():
    """天板：ごく細かい凹凸のあるマットな黒"""
    mat = principled("Plate", BODY_COLOR, 0.42)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 220.0
    nt.links.new(tex.outputs["Object"], noise.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def metal_material(name="Gunmetal", color=METAL_COLOR, rough=0.28):
    mat = principled(name, color, rough, metallic=1.0)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 60.0
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 40.0)
    nt.links.new(tex.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["To Min"].default_value = rough - 0.08
    rng.inputs["To Max"].default_value = rough + 0.08
    nt.links.new(noise.outputs["Fac"], rng.inputs["Value"])
    nt.links.new(rng.outputs["Result"], get_input(bsdf, ["Roughness"]))
    return mat


def platter_material(cx, cy, name="Platter"):
    """ジョグ天板：黒いガラス調の面に、途切れた同心円の光る回路リング"""
    mat = principled(name, (0.008, 0.009, 0.014, 1), 0.12)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    # メッシュはワールド座標で作っているので、ジョグの中心を引いて半径・角度を出す
    sub = nt.nodes.new("ShaderNodeVectorMath")
    sub.operation = "SUBTRACT"
    sub.inputs[1].default_value = (cx, cy, 0.0)
    nt.links.new(tex.outputs["Object"], sub.inputs[0])
    nt.links.new(sub.outputs["Vector"], sep.inputs["Vector"])

    def math_node(op, a=None, b=None, clamp=False):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        if a is not None:
            if isinstance(a, (int, float)):
                n.inputs[0].default_value = a
            else:
                nt.links.new(a, n.inputs[0])
        if b is not None:
            if isinstance(b, (int, float)):
                n.inputs[1].default_value = b
            else:
                nt.links.new(b, n.inputs[1])
        return n

    # 半径と角度
    x2 = math_node("MULTIPLY", sep.outputs["X"], sep.outputs["X"])
    y2 = math_node("MULTIPLY", sep.outputs["Y"], sep.outputs["Y"])
    r = math_node("SQRT", math_node("ADD", x2.outputs[0], y2.outputs[0]).outputs[0])
    ang = math_node("ARCTAN2", sep.outputs["Y"], sep.outputs["X"])
    # 同心円：sin(r*K) の上側だけ
    ring = math_node("SINE", math_node("MULTIPLY", r.outputs[0], 62.0).outputs[0])
    ring_m = math_node("GREATER_THAN", ring.outputs[0], 0.82)
    # 角度で途切れさせる（半径ごとに位相をずらす）
    ph = math_node("MULTIPLY", math_node("ROUND", math_node("MULTIPLY", r.outputs[0], 9.9).outputs[0]).outputs[0], 1.7)
    cut = math_node("SINE", math_node("ADD", math_node("MULTIPLY", ang.outputs[0], 3.0).outputs[0], ph.outputs[0]).outputs[0])
    cut_m = math_node("GREATER_THAN", cut.outputs[0], -0.15)
    mask = math_node("MULTIPLY", ring_m.outputs[0], cut_m.outputs[0])
    # 内側と外側は消す
    edge = math_node("LESS_THAN", r.outputs[0], 0.55)
    mask = math_node("MULTIPLY", mask.outputs[0], edge.outputs[0])
    inner = math_node("GREATER_THAN", r.outputs[0], 0.2)
    mask = math_node("MULTIPLY", mask.outputs[0], inner.outputs[0])
    # 角度でシアン→マゼンタ
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = GLOW_A
    ramp.color_ramp.elements[1].color = GLOW_B
    f = math_node("ADD", math_node("MULTIPLY", ang.outputs[0], 1.0 / math.tau).outputs[0], 0.5)
    nt.links.new(f.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], get_input(bsdf, ["Emission Color", "Emission"]))
    em = math_node("MULTIPLY", mask.outputs[0], GLOW_STRENGTH * 1.1)
    nt.links.new(em.outputs[0], get_input(bsdf, ["Emission Strength"]))
    return mat


# ---------------------------------------------------------------
# パーツ生成
# ---------------------------------------------------------------
def build_body(M):
    b = M["plate"]
    # 本体（浮かせた黒い板）
    b.box((0, 0, (ZB + ZT) / 2), (BODY_W, BODY_D, ZT - ZB), bevel=0.05, seg=3)
    # ミキサーパネル：一段高いガンメタル
    m = M["panel"]
    m.box((0, 0.02, ZT + 0.006), (MIX_X * 2, BODY_D - 0.16, 0.014), bevel=0.012)
    # 左右のサイドカバー（ガンメタル）と放熱スリット
    sd = M["gun"]
    for sx in (-1, 1):
        sd.box((sx * (BODY_W / 2 + 0.01), 0, (ZB + ZT) / 2 + 0.01), (0.1, BODY_D + 0.02, ZT - ZB + 0.04), bevel=0.03, seg=3)
    # 下面のアンダーグロウ帯
    M["under"].box((0, 0, ZB - 0.012), (BODY_W - 0.35, BODY_D - 0.35, 0.02), bevel=0.0)
    # 前面の細い光るライン
    M["trace"].box((0, -BODY_D / 2 - 0.002, ZB + 0.075), (BODY_W - 0.5, 0.012, 0.02), bevel=0.0)
    # 側面のスリット（光る）
    for sx in (-1, 1):
        for i in range(5):
            y = -0.95 + i * 0.22
            M["trace"].box((sx * (BODY_W / 2 + 0.062), y, ZT - 0.17), (0.012, 0.11, 0.05), bevel=0.0)


def build_jog(M, sx):
    cx, cy = sx * JOG_X, JOG_Y
    gun, black = M["gun"], M["black"]
    # 受けリング
    gun.arc_ring((cx, cy, ZT), JOG_R + 0.02, JOG_R + 0.12, 0.016, seg=96)
    # ホイール側面（ローレット）
    black.cyl((cx, cy, ZT + 0.016), JOG_R, 0.13, teeth=72, depth=0.012, z_from_center=False, bevel=0.0)
    # 天板（ガラス調 + 回路リング柄）
    M["platterL" if sx < 0 else "platterR"].cyl((cx, cy, ZT + 0.146), JOG_R - 0.03, 0.014, seg=96, z_from_center=False)
    # 外周の細いガンメタルのふち
    gun.arc_ring((cx, cy, ZT + 0.135), JOG_R - 0.045, JOG_R - 0.02, 0.026, seg=96)
    # センターキャップ
    gun.cyl((cx, cy, ZT + 0.16), 0.19, 0.035, seg=48, z_from_center=False, bevel=0.008)
    M["glow"].arc_ring((cx, cy, ZT + 0.19), 0.135, 0.15, 0.008, seg=64)
    M["glow"].cyl((cx, cy, ZT + 0.19), 0.045, 0.01, seg=24, z_from_center=False)
    # 外周の LED リング（点灯割合 JOG_LIT：グラデーション）
    n = 72
    lit_n = int(n * JOG_LIT)
    a_start = 90
    for i in range(n):
        a0 = a_start - i * 360 / n
        a1 = a0 - 360 / n * 0.62
        if i < lit_n:
            t = i / max(1, lit_n - 1)
            key = "ledA" if t < 0.55 else "ledB"
        else:
            key = "ledOff"
        M[key].arc_ring((cx, cy, ZT + 0.016), JOG_R + 0.045, JOG_R + 0.095, 0.006, a1, a0, seg=24)


def build_pads(M, sx, rng):
    cols = [-2.13, -1.79, -1.45, -1.11]
    rows = [-0.80, -1.14]
    idx = 0
    # 受けの枠
    M["gun"].box((sx * 1.62, -0.97, ZT + 0.004), (1.46, 0.74, 0.012), bevel=0.012)
    for r in rows:
        for c in cols:
            x = c if sx < 0 else -c
            lit = rng.random() < PADS_LIT
            if lit:
                t = (idx % 4) / 3.0
                key = f"pad{'L' if sx < 0 else 'R'}{int(t * 3)}"
            else:
                key = "padOff"
            M[key].box((x, r, ZT + 0.03), (0.28, 0.28, 0.034), bevel=0.014, seg=3)
            idx += 1


def build_knob(M, x, y, ring_key):
    gun, black = M["gun"], M["black"]
    # 土台のリング（光る円弧、下側が空いたインジケーター）
    M[ring_key].arc_ring((x, y, ZT + 0.0195), 0.125, 0.14, 0.006, -50, 230, seg=40)
    # ローレットの胴
    black.cyl((x, y, ZT + 0.02), 0.097, 0.1, teeth=28, depth=0.007, z_from_center=False, bevel=0.0)
    # 天面キャップ
    gun.cyl((x, y, ZT + 0.12), 0.07, 0.022, seg=32, z_from_center=False, bevel=0.006)
    # インジケーター
    M["trace"].box((x, y + 0.04, ZT + 0.143), (0.012, 0.045, 0.004), bevel=0.0)


def build_mixer(M):
    knob_ys = [1.00, 0.68, 0.36, 0.04, -0.28]
    ring_keys = ["ledA", "ledA", "ledA", "ledA", "ledB"]
    zt = ZT + 0.013
    for sx in (-1, 1):
        x = sx * CH_X
        for y, rk in zip(knob_ys, ring_keys):
            build_knob(M, x, y, "ledA" if sx < 0 else "ledB")
        # チャンネルフェーダー
        build_slot_fader(M, x, -0.84, 0.62, vertical=True, cap_key="gun")
        # ゲイン用の小さなボタン
        M["gun"].box((x, 1.22, zt + 0.01), (0.2, 0.09, 0.03), bevel=0.012)
        M["ledA" if sx < 0 else "ledB"].box((x, 1.22, zt + 0.027), (0.12, 0.012, 0.004), bevel=0.0)
    # クロスフェーダー
    build_slot_fader(M, 0.0, -1.30, 0.92, vertical=False, cap_key="gun")
    # レベルメーター（2列×10段）
    for col, sx in ((0, -1), (1, 1)):
        x = sx * 0.075
        for i in range(10):
            y = 0.2 + i * 0.066
            lit = i < (7 if sx < 0 else 8)
            if lit:
                key = "ledA" if i < 6 else "ledB"
            else:
                key = "ledOff"
            M[key].box((x, y, zt + 0.006), (0.075, 0.042, 0.012), bevel=0.004)
    # マスターノブ（中央上）
    build_knob(M, 0.0, 1.0, "ledB")


def build_slot_fader(M, x, y, length, vertical, cap_key="gun"):
    """溝・光るライン・キャップ"""
    zt = ZT + 0.013
    if vertical:
        sz = (0.06, length, 0.01)
        line = (0.008, length - 0.04, 0.004)
        cap = (0.16, 0.085, 0.07)
        cap_pos = (x, y + length * 0.18, zt + 0.04)
    else:
        sz = (length, 0.06, 0.01)
        line = (length - 0.04, 0.008, 0.004)
        cap = (0.085, 0.16, 0.07)
        cap_pos = (x - length * 0.15, y, zt + 0.04)
    M["slot"].box((x, y, zt + 0.002), sz, bevel=0.004)
    M["trace"].box((x, y, zt + 0.008), line, bevel=0.0)
    M[cap_key].box(cap_pos, cap, bevel=0.016, seg=3)
    # キャップの光る目盛り
    if vertical:
        M["ledA" if x < 0 else "ledB"].box((cap_pos[0], cap_pos[1], cap_pos[2] + 0.036), (0.13, 0.012, 0.004), bevel=0.0)
    else:
        M["ledA"].box((cap_pos[0], cap_pos[1], cap_pos[2] + 0.036), (0.012, 0.13, 0.004), bevel=0.0)


def build_tempo(M):
    for sx in (-1, 1):
        x = sx * 2.40
        zt = ZT
        M["slot"].box((x, -0.92, zt + 0.002), (0.06, 0.62, 0.01), bevel=0.004)
        M["trace"].box((x, -0.92, zt + 0.008), (0.008, 0.58, 0.004), bevel=0.0)
        M["gun"].box((x, -0.80, zt + 0.04), (0.15, 0.085, 0.07), bevel=0.016, seg=3)
        M["ledA" if sx < 0 else "ledB"].box((x, -0.80, zt + 0.076), (0.12, 0.012, 0.004), bevel=0.0)


def build_buttons(M):
    """デッキ上端の小さなボタン列と、再生・キューの丸ボタン"""
    for sx in (-1, 1):
        for i in range(5):
            x = sx * (1.0 + i * 0.28)
            M["gun"].box((x, 1.30, ZT + 0.014), (0.2, 0.09, 0.028), bevel=0.012)
            if i in (0, 3):
                M["ledA" if sx < 0 else "ledB"].box((x, 1.30, ZT + 0.03), (0.12, 0.014, 0.004), bevel=0.0)


def build_display(M):
    """中央上のスペクトラム表示窓：暗いガラスの下で光るバー"""
    zt = ZT + 0.013
    rng = random.Random(SEED + 5)
    M["slot"].box((0, 1.30, zt + 0.004), (1.5, 0.2, 0.012), bevel=0.01)
    n = 22
    for i in range(n):
        x = -0.66 + i * (1.32 / (n - 1))
        h = 0.03 + rng.random() * 0.1 + 0.07 * math.sin(i / n * math.pi)
        key = "ledA" if x < 0 else "ledB"
        M[key].box((x, 1.24 + h / 2, zt + 0.012), (0.03, h, 0.008), bevel=0.0)
    M["glass"].box((0, 1.30, zt + 0.026), (1.5, 0.2, 0.01), bevel=0.004)


def build_traces(M):
    tb = M["trace"]
    z = ZT + 0.0005
    zp = ZT + 0.0135
    deck = [
        [(-0.96, -0.55), (-2.28, -0.55), (-2.46, -0.37), (-2.46, 0.95), (-2.34, 1.07), (-2.34, 1.45 - 0.12)],
        [(-2.27, -1.34), (-0.98, -1.34), (-0.9, -1.26), (-0.9, -0.62)],
        [(-0.97, 1.12), (-1.5, 1.12), (-1.62, 1.2), (-2.1, 1.2)],
        [(-0.96, 0.30), (-0.92, 0.30), (-0.92, 0.6), (-0.97, 0.65)],
    ]
    for p in deck:
        for q in (chamfer(p, 0.09), mirror(chamfer(p, 0.09))):
            tb.strip(q, 0.012, z)
    # ミキサーパネル上
    mix = [
        [(-0.70, 1.12), (-0.70, -0.40), (-0.62, -0.48), (-0.62, -0.62)],
        [(-0.20, 1.12), (-0.20, 0.96), (-0.15, 0.91), (-0.15, 0.86)],
        [(-0.20, 0.12), (-0.20, -0.36), (-0.06, -0.50), (-0.06, -1.16)],
    ]
    for p in mix:
        for q in (chamfer(p, 0.06), mirror(chamfer(p, 0.06))):
            tb.strip(q, 0.010, zp)
    # 配線の終端のビア（小さな丸パッド）
    for p in deck:
        for q in (p, mirror(p)):
            for pt in (q[0], q[-1]):
                tb.cyl((pt[0], pt[1], z), 0.03, 0.004, seg=12, z_from_center=False)


def build_cable(M):
    """背面から伸びて奥へ消える太いケーブル（先端に光るコネクター）"""
    pts = [(-1.15, 1.46, 0.33), (-1.15, 1.9, 0.33), (-1.25, 2.5, 0.45), (-2.2, 3.4, 0.35), (-3.6, 3.9, 0.25)]
    cu = bpy.data.curves.new("Cable", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.055
    cu.bevel_resolution = 6
    sp = cu.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for p, co in zip(sp.points, pts):
        p.co = (co[0], co[1], co[2], 1)
    sp.order_u = 4
    sp.use_endpoint_u = True
    obj = bpy.data.objects.new("Cable", cu)
    bpy.context.collection.objects.link(obj)
    cu.materials.append(M["rubber"].mat)
    # コネクター（本体の背面）
    M["gun"].box((-1.15, BODY_D / 2 + 0.07, 0.33), (0.2, 0.16, 0.14), bevel=0.02)
    M["ledA"].box((-1.15, BODY_D / 2 + 0.155, 0.33), (0.1, 0.012, 0.02), bevel=0.0)


def build_stage():
    """床から奥へ立ち上がる黒い鏡面のホリゾント"""
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -7 + t * 2 * 10, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 3 + math.sin(a) * 3.2, 3.2 - math.cos(a) * 3.2
        prof.append((y, z))
    prof.append((6.2, 10))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-12, 12)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    me = bpy.data.meshes.new("Backdrop")
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new("Backdrop", me)
    bpy.context.collection.objects.link(obj)
    if me.polygons[0].normal.z < 0:
        me.flip_normals()
    mat = principled("Backdrop", FLOOR_COLOR, 0.42)
    set_input(mat.node_tree.nodes.get("Principled BSDF"), ["Specular IOR Level", "Specular"], 0.25)
    me.materials.append(mat)


def build_lights_camera():
    target_pt = Vector((0, -0.05, 0.42))

    def area(name, loc, energy, size, color=(1, 1, 1), size_y=None, aim=None, spread=None, diffuse=True, glossy=True):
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
        d = (aim or target_pt) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return lo

    area("Key", (-3.0, -3.2, 5.0), 90, 2.4, (0.9, 0.94, 1.0), spread=60)
    area("Top", (0.0, -0.4, 4.6), 30, 2.2, (1, 1, 1), size_y=1.0, diffuse=True)
    area("RimL", (-4.2, 2.2, 1.6), 620, 0.4, GLOW_A[:3], size_y=3.6, spread=40)
    area("RimR", (4.2, 2.0, 1.5), 300, 0.4, GLOW_B[:3], size_y=3.6, spread=40)
    area("FrontFill", (0.0, -4.5, 1.0), 60, 3.0, (0.7, 0.8, 1.0), size_y=0.5, spread=60)

    # 背景の光だまり
    sp = bpy.data.lights.new("BgGlow", "SPOT")
    sp.energy = 1400
    sp.spot_size = math.radians(55)
    sp.spot_blend = 1.0
    sp.color = (0.4, 0.3, 1.0)
    spo = bpy.data.objects.new("BgGlow", sp)
    bpy.context.collection.objects.link(spo)
    spo.location = (0, -1.0, 5.0)
    d = Vector((0.0, 5.0, 2.0)) - spo.location
    spo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    spo.visible_camera = False

    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    target.location = target_pt

    cd = bpy.data.cameras.new("Camera")
    cd.lens = 70
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = bpy.data.objects.new("Camera", cd)
    bpy.context.collection.objects.link(cam)
    az, el = math.radians(CAM_AZIMUTH), math.radians(CAM_ELEVATION)
    cam.location = (
        target_pt.x + CAM_DISTANCE * math.cos(el) * math.sin(az),
        target_pt.y - CAM_DISTANCE * math.cos(el) * math.cos(az),
        target_pt.z + CAM_DISTANCE * math.sin(el),
    )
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


def link_rim_lights():
    """リムライトは本体だけに当てる（背景の壁に光の楔形が出るのを防ぐ）。ライトリンキング非対応なら何もしない"""
    try:
        coll = bpy.data.collections.new("RimReceivers")
        bpy.context.scene.collection.children.link(coll)
        for o in bpy.context.scene.objects:
            if o.type in {"MESH", "CURVE"} and o.name != "Backdrop":
                coll.objects.link(o)
        for name in ("RimL", "RimR"):
            bpy.data.objects[name].light_linking.receiver_collection = coll
    except Exception as e:  # noqa: BLE001
        print("light linking skipped", e)


def setup_bloom():
    """コンポジットのグレアで発光をにじませる（失敗しても本体の描画には影響しない）"""
    sc = bpy.context.scene
    try:
        if hasattr(sc, "compositing_node_group"):          # 5.x
            ng = bpy.data.node_groups.new("Comp", "CompositorNodeTree")
            sc.compositing_node_group = ng
            ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            nodes, links = ng.nodes, ng.links
            rl = nodes.new("CompositorNodeRLayers")
            gl = nodes.new("CompositorNodeGlare")
            out = nodes.new("NodeGroupOutput")
            set_input(gl, ["Type"], "Fog Glow")
            set_input(gl, ["Threshold"], 1.2)
            set_input(gl, ["Strength"], 0.55)
            set_input(gl, ["Size"], 6)
            set_input(gl, ["Quality"], "Medium")
            links.new(rl.outputs["Image"], gl.inputs["Image"])
            links.new(gl.outputs["Image"], out.inputs[0])
        else:                                              # 4.x
            sc.use_nodes = True
            nt = sc.node_tree
            nt.nodes.clear()
            rl = nt.nodes.new("CompositorNodeRLayers")
            gl = nt.nodes.new("CompositorNodeGlare")
            gl.glare_type = "FOG_GLOW"
            gl.threshold = 1.2
            gl.mix = -0.5
            gl.size = 6
            gl.quality = "MEDIUM"
            cp = nt.nodes.new("CompositorNodeComposite")
            nt.links.new(rl.outputs["Image"], gl.inputs["Image"])
            nt.links.new(gl.outputs["Image"], cp.inputs["Image"])
        print("bloom: on")
    except Exception as e:  # noqa: BLE001
        print("bloom: skipped", e)


def setup_render(res, samples):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 12
    sc.cycles.transmission_bounces = 8
    sc.cycles.caustics_refractive = False
    sc.cycles.sample_clamp_indirect = 8.0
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
    bg.inputs["Color"].default_value = (0.35, 0.4, 0.7, 1)
    bg.inputs["Strength"].default_value = 0.05
    if BLOOM:
        setup_bloom()


def make_batches():
    plate = plate_material()
    gun = metal_material()
    M = {
        "plate": Batch("Body", plate),
        "panel": Batch("MixerPanel", metal_material("Panel", (0.05, 0.055, 0.07, 1), 0.34)),
        "gun": Batch("Gunmetal", gun),
        "black": Batch("BlackRubber", principled("Rubber", (0.014, 0.015, 0.02, 1), 0.5)),
        "rubber": Batch("CableRubber", principled("CableRubber", (0.02, 0.02, 0.025, 1), 0.45)),
        "slot": Batch("Slots", principled("Slot", (0.003, 0.003, 0.005, 1), 0.3)),
        "glass": Batch("DisplayGlass", principled("DisplayGlass", (0.0, 0.0, 0.0, 1), 0.04)),
        "platterL": Batch("PlatterL", platter_material(-JOG_X, JOG_Y, "PlatterL")),
        "platterR": Batch("PlatterR", platter_material(JOG_X, JOG_Y, "PlatterR")),
        "trace": Batch("Traces", gradient_glow_mat("Trace", TRACE_STRENGTH), smooth=False),
        "under": Batch("Underglow", gradient_glow_mat("Underglow", UNDERGLOW_STRENGTH), smooth=False),
        "glow": Batch("Glow", gradient_glow_mat("GlowGrad", GLOW_STRENGTH), smooth=False),
        "ledA": Batch("LED_A", glow_color_mat("LED_A", GLOW_A, GLOW_STRENGTH), smooth=False),
        "ledB": Batch("LED_B", glow_color_mat("LED_B", GLOW_B, GLOW_STRENGTH), smooth=False),
        "ledOff": Batch("LED_Off", glow_color_mat("LED_Off", (0.1, 0.25, 0.35, 1), 0.15), smooth=False),
        "padOff": Batch("Pad_Off", glow_color_mat("Pad_Off", (0.05, 0.12, 0.28, 1), 0.3), smooth=False),
    }
    # パッドの色（左：シアン〜青紫、右：青紫〜マゼンタ）
    cols_L = [(0.0, 0.85, 1.0, 1), (0.0, 0.6, 1.0, 1), (0.25, 0.35, 1.0, 1), (0.45, 0.2, 1.0, 1)]
    cols_R = [(0.55, 0.2, 1.0, 1), (0.8, 0.15, 1.0, 1), (1.0, 0.1, 0.8, 1), (1.0, 0.1, 0.6, 1)]
    for i, c in enumerate(cols_L):
        M[f"padL{i}"] = Batch(f"Pad_L{i}", glow_color_mat(f"Pad_L{i}", c, PAD_STRENGTH), smooth=False)
    for i, c in enumerate(cols_R):
        M[f"padR{i}"] = Batch(f"Pad_R{i}", glow_color_mat(f"Pad_R{i}", c, PAD_STRENGTH), smooth=False)
    return M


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
    rng = random.Random(SEED)
    M = make_batches()
    build_body(M)
    for sx in (-1, 1):
        build_jog(M, sx)
        build_pads(M, sx, rng)
    build_mixer(M)
    build_tempo(M)
    build_buttons(M)
    build_display(M)
    build_traces(M)
    build_cable(M)
    for b in M.values():
        if b.bm.is_valid and len(b.bm.verts) > 0 and b.name != "CableRubber":
            b.build()
        elif b.name == "CableRubber":
            b.bm.free()
    build_stage()
    build_lights_camera()
    link_rim_lights()
    setup_render(res, samples)

    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = os.path.abspath(out)
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
