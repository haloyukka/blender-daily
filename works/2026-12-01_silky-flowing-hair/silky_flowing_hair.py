"""
Blender制作日記 2026-12-01 : さらさらなびくアニメ髪 (Silky Flowing Anime Hair)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python silky_flowing_hair.py -- --render out.png

内容:
  - マネキンの頭に、アニメ調のツインテールをのせて風になびかせる
  - 髪は「毛束＝先のとがった平たいチューブ」をメッシュで1本ずつ組む
    （つむじから放射状に生やす前髪・横髪・後ろ髪、ツインテール、アホ毛）
  - 毛束の中心線は、重力と風へ少しずつ向きを変えながら伸ばし、頭に当たったら外へ押し出す
  - トゥーン調：光の向き×AO を2段のベタ影にし、天使の輪と毛先ピンクのグラデーションを付ける
  - 輪郭線はインバーテッドハル（法線方向にふくらませて裏返した殻。Cyclesでは
    Backfacing で手前側を透明にする）
  - 発光（Emission）だけで色を決めるので、ライトは置かない。色がそのまま出るよう Standard 表示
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
HAIR_COLOR = (0.56, 0.44, 0.96, 1.0)    # 髪の地色（ラベンダー）
TIP_COLOR = (1.0, 0.52, 0.84, 1.0)      # 毛先のピンク
SHADE1 = (0.70, 0.62, 0.95, 1.0)        # 1段目の影（地色に掛ける）
SHADE2 = (0.46, 0.38, 0.82, 1.0)        # 2段目の影
RING_COLOR = (0.96, 0.92, 1.0, 1.0)     # 天使の輪・ハイライト
LINE_COLOR = (0.30, 0.17, 0.48, 1.0)    # 輪郭線
SCRUNCHIE_COLOR = (1.0, 0.30, 0.62, 1.0)  # ツインテールのシュシュ
TIP_START = 0.55             # 毛先ピンクが始まる位置（0=根元, 1=毛先）
CAP_CLUMPS = 40              # 頭の毛束の数（前髪・横髪・後ろ髪）
BANG_CLUMPS = 9              # 前髪に足す毛束の数
TAIL_CLUMPS = 40             # ツインテール1本あたりの毛束の数
TAIL_FINE = 22               # ツインテールの外へ散る細い毛束の数
FINE_STRANDS = 70            # 頭の上に重ねる細い毛束の数
TAIL_LENGTH = 3.2            # ツインテールの長さ
BANG_LENGTH = 1.15           # 前髪の長さ
EYE_BANG = 0.40              # 片目にかかる前髪の追加の長さ
WIND_ANGLE = 70.0            # ツインテールがなびく角度（度。0で真下）
WAVE_AMP = 0.55              # ツインテールのうねりの大きさ
WAVE_FREQ = 1.6              # うねりの回数
OUTLINE = 0.006              # 輪郭線の太さ
AHOGE = True                 # アホ毛
SEED = 1201
RESOLUTION = (1080, 1350)    # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False            # True で120フレームの回転アニメ

POINTS = 40                  # 毛束1本の中心線の点の数
RING_SEG = 12                # 毛束の断面の頂点数
HEAD_Z = 2.55                # 頭の中心の高さ
HEAD_R = (0.70, 0.80, 0.92)  # 頭（楕円体）の半径 x, y, z
LIGHT_DIR = Vector((-0.55, -0.65, 0.75)).normalized()  # トゥーンの光の向き
RING_Z = 0.50                # 天使の輪の高さ（頭の中心から）


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights,
                 bpy.data.cameras):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)


def link_obj(ob, parent=None):
    bpy.context.collection.objects.link(ob)
    if parent:
        ob.parent = parent
    return ob


def smoothstep(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def head_point(d):
    """中心からの向き d の、頭（楕円体）の表面の点"""
    d = d.normalized()
    return Vector((d.x * HEAD_R[0], d.y * HEAD_R[1], d.z * HEAD_R[2] + HEAD_Z))


def head_normal(p):
    d = p - Vector((0, 0, HEAD_Z))
    return Vector((d.x / HEAD_R[0] ** 2, d.y / HEAD_R[1] ** 2, d.z / HEAD_R[2] ** 2)).normalized()


def push_out(p, extra):
    """頭（楕円体）と首（円柱）の中に入った点を外へ押し出す"""
    a, b, c = HEAD_R[0] + extra, HEAD_R[1] + extra, HEAD_R[2] + extra
    d = p - Vector((0, 0, HEAD_Z))
    q = (d.x / a) ** 2 + (d.y / b) ** 2 + (d.z / c) ** 2
    if q < 1.0:
        p = Vector((0, 0, HEAD_Z)) + d / math.sqrt(q)
    if HEAD_Z - 1.40 < p.z < HEAD_Z - 0.45:
        r = 0.30 + extra
        dx, dy = p.x, p.y - 0.08
        rr = math.hypot(dx, dy)
        if rr < r:
            if rr < 1e-6:
                dx, dy, rr = 0.0, 1.0, 1.0
            p = Vector((dx / rr * r, 0.08 + dy / rr * r, p.z))
    return p


# ---------------------------------------------------------------
# マテリアル（すべて Emission のトゥーン）
# ---------------------------------------------------------------
def new_nt(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        nt.nodes.remove(nd)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    return m, nt, out


def math_node(nt, op, a, b=None, c=None):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for i, x in enumerate((a, b, c)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[i].default_value = x
        else:
            nt.links.new(x, n.inputs[i])
    return n.outputs[0]


def mix_color(nt, blend, fac, a, b):
    """ShaderNodeMix(RGBA)。a, b はソケットか色のタプル"""
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    ins = [s for s in n.inputs if s.type == "RGBA"]
    fin = [s for s in n.inputs if s.type == "VALUE"][0]
    if isinstance(fac, (int, float)):
        fin.default_value = fac
    else:
        nt.links.new(fac, fin)
    for sock, x in zip(ins, (a, b)):
        if isinstance(x, tuple):
            sock.default_value = x
        else:
            nt.links.new(x, sock)
    return [s for s in n.outputs if s.type == "RGBA"][0]


def toon_tone(nt, shade1, shade2, local_ao, ao_dist=0.22):
    """光の向き×AO を 3段（明・影1・影2）の色にする"""
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    dot.inputs[1].default_value = LIGHT_DIR
    ndotl = dot.outputs["Value"]
    lam = math_node(nt, "MULTIPLY_ADD", ndotl, 0.5, 0.5)
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.only_local = local_ao
    ao.samples = 16
    ao.inputs["Distance"].default_value = ao_dist
    aof = math_node(nt, "MULTIPLY_ADD", ao.outputs["AO"], 0.6, 0.4)
    shade = math_node(nt, "MULTIPLY", lam, aof)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, shade2
    el[1].position, el[1].color = 0.36, shade1
    e = el.new(0.56)
    e.color = (1, 1, 1, 1)
    nt.links.new(shade, ramp.inputs["Fac"])
    return ramp.outputs["Color"], ndotl, geo


def emit(nt, out, color):
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(color, em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs[0], out.inputs["Surface"])


def hair_material():
    m, nt, out = new_nt("AnimeHair")
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs[0])
    u, v = sep.outputs["X"], sep.outputs["Y"]
    info = nt.nodes.new("ShaderNodeUVMap")
    info.uv_map = "Info"
    isep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(info.outputs["UV"], isep.inputs[0])
    group = isep.outputs["X"]   # 0=頭の毛束, 1=ツインテール, 2=アホ毛

    # 根元→毛先のグラデーション
    grad = nt.nodes.new("ShaderNodeValToRGB")
    el = grad.color_ramp.elements
    el[0].position, el[0].color = TIP_START, HAIR_COLOR
    el[1].position, el[1].color = 0.97, TIP_COLOR
    nt.links.new(u, grad.inputs["Fac"])

    tone, ndotl, geo = toon_tone(nt, SHADE1, SHADE2, True)
    col = mix_color(nt, "MULTIPLY", 1.0, grad.outputs["Color"], tone)

    # 天使の輪：頭のまわりのギザギザの帯（頭の毛束だけ）
    sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sp.inputs[0])
    az = math_node(nt, "ARCTAN2", sp.outputs["Y"], sp.outputs["X"])
    zig = math_node(nt, "MULTIPLY",
                    math_node(nt, "PINGPONG", math_node(nt, "MULTIPLY", az, 9.0), 1.0), 0.05)
    dz = math_node(nt, "ABSOLUTE",
                   math_node(nt, "SUBTRACT",
                             math_node(nt, "SUBTRACT", sp.outputs["Z"], HEAD_Z + RING_Z), zig))
    ring = math_node(nt, "LESS_THAN", dz, 0.022)
    ring = math_node(nt, "MULTIPLY", ring, math_node(nt, "LESS_THAN", group, 0.5))
    # ツインテール：長さ方向の2本のハイライト帯
    zig2 = math_node(nt, "MULTIPLY",
                     math_node(nt, "PINGPONG", math_node(nt, "MULTIPLY", v, 6.0), 1.0), 0.03)

    def band(center, width):
        return math_node(nt, "LESS_THAN",
                         math_node(nt, "ABSOLUTE",
                                   math_node(nt, "SUBTRACT",
                                             math_node(nt, "SUBTRACT", u, center), zig2)), width)
    bands = math_node(nt, "MAXIMUM", band(0.22, 0.022), band(0.56, 0.018))
    bands = math_node(nt, "MULTIPLY", bands, math_node(nt, "GREATER_THAN", group, 0.5))
    lit = math_node(nt, "GREATER_THAN", ndotl, 0.05)
    hl = math_node(nt, "MULTIPLY", math_node(nt, "MAXIMUM", ring, bands), lit)
    col = mix_color(nt, "MIX", hl, col, RING_COLOR)
    emit(nt, out, col)
    return m


def flat_toon(name, color, shade1, shade2, local_ao=False):
    m, nt, out = new_nt(name)
    tone, _, _ = toon_tone(nt, shade1, shade2, local_ao, ao_dist=0.10)
    emit(nt, out, mix_color(nt, "MULTIPLY", 1.0, color, tone))
    return m


def outline_material():
    """インバーテッドハル用：手前（Backfacing）は透明、奥側だけ線の色"""
    m, nt, out = new_nt("Outline")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = LINE_COLOR
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(geo.outputs["Backfacing"], mx.inputs["Fac"])
    nt.links.new(em.outputs[0], mx.inputs[1])
    nt.links.new(tr.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], out.inputs["Surface"])
    return m


def backdrop_material():
    """パステルのホリゾント：床はピンクと水色のタイル、壁は上へラベンダー"""
    m, nt, out = new_nt("Backdrop")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    x, y, z = sep.outputs["X"], sep.outputs["Y"], sep.outputs["Z"]
    s = 0.9
    fx = math_node(nt, "FLOOR", math_node(nt, "MULTIPLY", x, s))
    fy = math_node(nt, "FLOOR", math_node(nt, "MULTIPLY", y, s))
    checker = math_node(nt, "MODULO", math_node(nt, "ABSOLUTE", math_node(nt, "ADD", fx, fy)), 2.0)
    tile = mix_color(nt, "MIX", checker, (1.0, 0.86, 0.95, 1), (0.80, 0.96, 1.0, 1))

    def line(sock):
        fr = math_node(nt, "FRACT", math_node(nt, "MULTIPLY", sock, s))
        return math_node(nt, "GREATER_THAN",
                         math_node(nt, "ABSOLUTE", math_node(nt, "SUBTRACT", fr, 0.5)), 0.485)
    lines = math_node(nt, "MAXIMUM", line(x), line(y))
    floor = mix_color(nt, "MIX", lines, tile, (1.0, 0.62, 0.86, 1))
    wall_f = math_node(nt, "MINIMUM", math_node(nt, "DIVIDE", z, 9.0), 1.0)
    wall = mix_color(nt, "MIX", wall_f, (1.0, 0.92, 0.97, 1), (0.80, 0.74, 1.0, 1))
    mr = nt.nodes.new("ShaderNodeMapRange")
    nt.links.new(z, mr.inputs["Value"])
    mr.inputs["From Min"].default_value = 0.02
    mr.inputs["From Max"].default_value = 0.6
    col = mix_color(nt, "MIX", mr.outputs["Result"], floor, wall)
    emit(nt, out, col)
    return m


# ---------------------------------------------------------------
# 輪郭線（インバーテッドハル）
# ---------------------------------------------------------------
def shell_from_bm(name, bm, line_mat, thick=OUTLINE):
    """bmesh を法線方向にふくらませて裏返した殻を、別オブジェクトとして作る
    （同じオブジェクトにすると、髪の AO に殻が入って全体が暗くなる）"""
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * thick
    bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
        p.material_index = 0
    me.materials.append(line_mat)
    return link_obj(bpy.data.objects.new(name, me))


def add_outline(ob, line_mat):
    dg = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    bm.from_object(ob, dg)
    bm.transform(ob.matrix_world)
    return shell_from_bm(ob.name + "Outline", bm, line_mat)


# ---------------------------------------------------------------
# 毛束（先のとがった平たいチューブ）
# ---------------------------------------------------------------
def add_tube(bm, uvl, infl, path, r0, flat, group, rnd):
    """path: 中心線の点列。断面は外向き（頭から離れる向き）に平たい楕円"""
    n = len(path)
    rows = []
    for i, c in enumerate(path):
        s = i / (n - 1)
        if i == n - 1:
            rows.append([bm.verts.new(c)])
            continue
        t = (path[min(i + 1, n - 1)] - path[max(i - 1, 0)]).normalized()
        o = c - Vector((0, 0, HEAD_Z))
        o = o - t * o.dot(t)
        if o.length < 1e-5:
            o = Vector((0, 0, 1)) - t * t.z
        o.normalize()
        w = t.cross(o).normalized()
        # 根元から少しふくらんで、毛先へ向けて細くとがる
        r = r0 * (0.80 + 0.28 * math.sin(math.pi * min(s * 1.6, 1.0))) * (1 - s ** 2.4) ** 0.8
        row = []
        for k in range(RING_SEG):
            a = math.tau * k / RING_SEG
            ca, sa = math.cos(a), math.sin(a)
            th = flat * (abs(sa) ** 0.8) * (1 if sa >= 0 else -1)   # 少しレンズ形に
            row.append(bm.verts.new(c + w * (ca * r) + o * (th * r)))
        rows.append(row)

    def put_uv(f, coords):
        for lp, (uu, vv) in zip(f.loops, coords):
            lp[uvl].uv = (uu, vv)
            lp[infl].uv = (group, rnd)

    for i in range(n - 2):
        u0, u1 = i / (n - 1), (i + 1) / (n - 1)
        for k in range(RING_SEG):
            k2 = (k + 1) % RING_SEG
            v0, v1 = k / RING_SEG, (k + 1) / RING_SEG
            f = bm.faces.new((rows[i][k], rows[i][k2], rows[i + 1][k2], rows[i + 1][k]))
            put_uv(f, ((u0, v0), (u0, v1), (u1, v1), (u1, v0)))
    tip = rows[-1][0]
    ue = (n - 2) / (n - 1)
    for k in range(RING_SEG):
        k2 = (k + 1) % RING_SEG
        f = bm.faces.new((rows[n - 2][k], rows[n - 2][k2], tip))
        put_uv(f, ((ue, k / RING_SEG), (ue, (k + 1) / RING_SEG), (1.0, k / RING_SEG)))
    f = bm.faces.new(list(reversed(rows[0])))   # 根元のふた（頭に埋まる）
    put_uv(f, [(0.0, 0.0)] * RING_SEG)


def grow(root, d, length, r0, flat, wind, wave, phase, turn=0.10, lift=0.0, extra=0.0):
    """重力・風・うねりへ少しずつ向きを変えながら中心線を伸ばす"""
    step = length / (POINTS - 1)
    layer = r0 * flat * 0.9 + 0.012 + extra   # extra: 細い毛束を上に浮かせる
    p, pts = root.copy(), [root.copy()]
    wdir = Vector((1, 0, 0))
    up = Vector((0, 0, 1))
    for i in range(1, POINTS):
        s = i / (POINTS - 1)
        ang = math.radians(WIND_ANGLE) * wind * smoothstep(0.15, 0.8, s)
        tgt = wdir * math.sin(ang) - up * math.cos(ang) + up * lift * (1 - s)
        perp = wdir * math.cos(ang) + up * math.sin(ang)
        tgt = (tgt + perp * wave * s ** 1.4 * math.sin(math.tau * WAVE_FREQ * s - phase)).normalized()
        k = turn + 0.35 * s
        d = (d * (1 - k) + tgt * k).normalized()
        p = push_out(p + d * step, layer)
        pts.append(p.copy())
    return pts


def build_hair(hair_mat, line_mat, scrunchie_mat):
    rng = random.Random(SEED)
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    infl = bm.loops.layers.uv.new("Info")
    whorl = Vector((0.0, 0.30, 1.0)).normalized()   # つむじ（頭頂のやや後ろ）

    def cap_clump(phi, beta, lf, r0, flat, extra, wave):
        """つむじから向き phi へ1束。向きで長さを変えて前髪・横髪・後ろ髪にする"""
        hv = Vector((math.cos(phi), math.sin(phi), 0.0))
        rd = (whorl * math.cos(beta) + hv * math.sin(beta)).normalized()
        root = head_point(rd)
        nrm = head_normal(root)
        v = hv + Vector((0, 0, -0.3))
        d = (v - nrm * v.dot(nrm)).normalized()
        front = max(0.0, -math.sin(phi))
        side = abs(math.cos(phi))
        back = max(0.0, math.sin(phi))
        wsum = front ** 2 + side ** 2 + back ** 2
        length = (BANG_LENGTH * front ** 2 + 2.3 * side ** 2 + 1.9 * back ** 2) / wsum
        if front > 0.55 and math.cos(phi) < 0.1:
            length += EYE_BANG * smoothstep(0.55, 0.9, front)   # 片目にかかる前髪
        length *= lf * rng.uniform(0.94, 1.06)
        wind = 0.12 * front + 0.45 * side * (1.0 if math.cos(phi) > 0 else 0.4)
        pts = grow(root, d, length, r0, flat, wind, wave, rng.uniform(0, 3), turn=0.04, extra=extra)
        add_tube(bm, uvl, infl, pts, r0, flat, 0.0, rng.random())

    # --- 頭の毛束（つむじから放射状）。内側・外側の2層で地を埋める
    for layer_i, (count, beta, lf, rscale) in enumerate(((CAP_CLUMPS, 0.32, 1.0, 1.0),
                                                          (int(CAP_CLUMPS * 0.7), 0.18, 0.9, 1.1))):
        for j in range(count):
            phi = math.tau * (j + rng.uniform(-0.3, 0.3)) / count + layer_i * 0.08
            cap_clump(phi, beta, lf, rng.uniform(0.10, 0.13) * rscale, 0.32, 0.0, 0.08)
    # 上に重ねる細い毛束（毛の流れを細かく見せる）
    for j in range(FINE_STRANDS):
        phi = rng.uniform(0, math.tau)
        cap_clump(phi, rng.uniform(0.22, 0.42), rng.uniform(0.85, 1.05),
                  rng.uniform(0.030, 0.050), 0.5, 0.045, 0.15)

    # --- 前髪の追加の毛束（おでこ側を厚く）＋細い毛束
    for j in range(BANG_CLUMPS + BANG_CLUMPS * 2):
        fine = j >= BANG_CLUMPS
        if fine:
            phi = math.radians(-90 + rng.uniform(-62, 62))
        else:
            phi = math.radians(-90 + (j - (BANG_CLUMPS - 1) / 2) * 110 / BANG_CLUMPS
                               + rng.uniform(-4, 4))
        hv = Vector((math.cos(phi), math.sin(phi), 0.0))
        rd = (whorl * math.cos(0.55) + hv * math.sin(0.55)).normalized()
        root = head_point(rd)
        nrm = head_normal(root)
        v = hv + Vector((0, 0, -0.5))
        d = (v - nrm * v.dot(nrm)).normalized()
        length = BANG_LENGTH * 0.85 * rng.uniform(0.88, 1.10)
        if -0.55 < math.cos(phi) < -0.05:
            length += EYE_BANG * (rng.uniform(0.6, 1.0) if fine else 1.0)  # 片目にかかる前髪
        r0 = rng.uniform(0.030, 0.050) if fine else rng.uniform(0.11, 0.14)
        flat = 0.5 if fine else 0.32
        pts = grow(root, d, length, r0, flat, 0.10, 0.10 if fine else 0.05,
                   rng.uniform(0, 3), turn=0.05, extra=0.045 if fine else 0.0)
        add_tube(bm, uvl, infl, pts, r0, flat, 0.0, rng.random())

    # --- ツインテール（右は風に大きく、左は控えめに）。太めの束＋外へ散る細い束
    for side, wind in ((1, 0.95), (-1, 0.25)):
        tie_dir = Vector((side * 0.85, 0.30, 0.55)).normalized()
        tie = head_point(tie_dir) + head_normal(head_point(tie_dir)) * 0.06
        out_dir = Vector((side * 0.9, 0.15, 0.45)).normalized()
        q = out_dir.to_track_quat("Z", "Y")
        phase = rng.uniform(0.0, 0.4)
        for j in range(TAIL_CLUMPS + TAIL_FINE):
            fine = j >= TAIL_CLUMPS
            a = rng.uniform(0, math.tau)
            rr = (0.13 if fine else 0.09) * math.sqrt(rng.random())
            off = q @ Vector((rr * math.cos(a), rr * math.sin(a), 0))
            root = tie + off
            d = (out_dir + off * (4.5 if fine else 3.0)).normalized()
            length = TAIL_LENGTH * (rng.uniform(0.75, 1.08) if fine else rng.uniform(0.82, 1.04))
            r0 = rng.uniform(0.025, 0.042) if fine else rng.uniform(0.085, 0.115)
            pts = grow(root, d, length, r0, 0.55, wind * rng.uniform(0.9, 1.08),
                       WAVE_AMP * rng.uniform(0.85, 1.15) * (1.25 if fine else 1.0),
                       phase + rng.gauss(0, 0.45 if fine else 0.25),
                       turn=0.10, lift=0.15)
            add_tube(bm, uvl, infl, pts, r0, 0.55, 1.0, rng.random())
        # シュシュ
        bpy.ops.mesh.primitive_torus_add(major_radius=0.21, minor_radius=0.075,
                                         major_segments=48, minor_segments=16,
                                         location=tie + out_dir * 0.10)
        ob = bpy.context.active_object
        ob.name = f"Scrunchie{'R' if side > 0 else 'L'}"
        ob.rotation_euler = q.to_euler()
        bpy.ops.object.shade_smooth()
        ob.data.materials.append(scrunchie_mat)
        bpy.context.view_layer.update()
        add_outline(ob, line_mat)

    # --- アホ毛
    if AHOGE:
        root = head_point(Vector((0.05, -0.15, 1.0)))
        pts = [root + Vector((0.10 * t, -0.42 * t, 0.50 * math.sin(math.pi * t * 0.92)))
               for t in (i / (POINTS - 1) for i in range(POINTS))]
        add_tube(bm, uvl, infl, pts, 0.035, 0.6, 2.0, 0.5)

    # チューブは手で面を張ったので、法線を外向きにそろえる（輪郭線とトゥーンの向きに効く）
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new("Hair")
    bm.to_mesh(me)
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(hair_mat)
    hair = link_obj(bpy.data.objects.new("Hair", me))
    shell_from_bm("HairOutline", bm, line_mat)
    return hair


# ---------------------------------------------------------------
# 頭（マネキン）
# ---------------------------------------------------------------
def build_head(mat, line_mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.0,
                                         location=(0, 0, HEAD_Z))
    head = bpy.context.active_object
    head.name = "Head"
    for v in head.data.vertices:
        x, y, z = v.co
        if z < 0:
            y -= 0.12 * (-z) ** 1.5           # あごを少し前へ
            x *= 1.0 - 0.18 * (-z) ** 2
        v.co = (x * HEAD_R[0], y * HEAD_R[1], z * HEAD_R[2])
    bpy.ops.object.shade_smooth()
    head.data.materials.append(mat)
    objs = [head]
    neck_bot = HEAD_Z - 1.35
    parts = [("Neck", 0.30, HEAD_Z - 0.4, neck_bot, 0.05),
             ("Pole", 0.045, neck_bot + 0.05, 0.08, 0.01),
             ("Base", 0.55, 0.08, 0.0, 0.03)]
    for name, r, top, bot, bw in parts:
        bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=r, depth=top - bot,
                                            location=(0, 0.08, (top + bot) / 2))
        ob = bpy.context.active_object
        ob.name = name
        bpy.ops.object.shade_smooth()
        ob.data.materials.append(mat)
        bev = ob.modifiers.new("Bevel", "BEVEL")
        bev.width = bw
        bev.segments = 4
        objs.append(ob)
    bpy.context.view_layer.update()
    for ob in objs:
        add_outline(ob, line_mat)
    return head


# ---------------------------------------------------------------
# 床・カメラ（発光だけで描くのでライトは置かない）
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -8 + t * 2 * 11, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 3 + math.sin(a) * 3, 3 - math.cos(a) * 3
        prof.append((y, z))
    prof.append((6, 12))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-12, 12)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    me = bpy.data.meshes.new("Backdrop")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(backdrop_material())
    link_obj(bpy.data.objects.new("Backdrop", me))
    # 台座の下の、アニメ塗りの丸い影
    m, nt, out = new_nt("FloorShadow")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.92, 0.62, 0.86, 1)
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    bpy.ops.mesh.primitive_circle_add(vertices=64, radius=0.85, fill_type="NGON",
                                      location=(0.35, 0.2, 0.004))
    sh = bpy.context.active_object
    sh.name = "FloorShadow"
    sh.scale = (1.4, 0.8, 1)
    sh.data.materials.append(m)


def build_camera(target_loc):
    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 54
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = (-1.2, -9.2, 3.4)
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


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 4
    sc.cycles.transparent_max_bounces = 16
    sc.cycles.filter_width = 1.0       # 線をくっきり
    sc.render.resolution_x, sc.render.resolution_y = RESOLUTION
    sc.render.resolution_percentage = 100
    # トゥーンは色をそのまま出したいので Standard（AgX だとパステルが白っぽくなる）
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    world = sc.world or bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (1.0, 0.92, 0.97, 1)
    bg.inputs["Strength"].default_value = 1.0


# ---------------------------------------------------------------
def main():
    clear_scene()
    line_mat = outline_material()
    head_mat = flat_toon("Mannequin", (0.99, 0.98, 1.0, 1), (0.86, 0.84, 0.97, 1),
                         (0.72, 0.68, 0.92, 1))
    scrunchie_mat = flat_toon("Scrunchie", SCRUNCHIE_COLOR, (0.80, 0.70, 0.92, 1),
                              (0.62, 0.50, 0.85, 1))
    build_head(head_mat, line_mat)
    build_hair(hair_material(), line_mat, scrunchie_mat)
    build_stage()
    build_camera((0.55, 0.2, HEAD_Z - 0.75))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
