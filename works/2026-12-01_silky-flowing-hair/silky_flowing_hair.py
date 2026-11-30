"""
Blender制作日記 2026-12-01 : さらさらなびくラベンダーの髪 (Silky Flowing Lavender Hair)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python silky_flowing_hair.py -- --render out.png

内容:
  - のっぺりしたマネキンの頭から、ロングのストレートヘアが風で横になびく
  - 髪は Hair Curves（新しいカーブ型の髪）に、1本ずつ座標を書き込んで作る
  - 1本ずつ「重力 → 風」へ向きを変えながら伸ばし、頭と首に当たったら外へ押し出す
  - 毛束（クランプ）ごとに波の位相をそろえ、毛先ほど大きくうねらせる
  - マテリアルは Principled Hair BSDF（色指定）。根元ラベンダー → 毛先ピンクのグラデーションを
    Hair Info の Intercept（根元0→毛先1）で付ける。逆光のリムライトでつやを出す
  Blender 4.x / 5.x 対応
"""

import bpy
import math
import random
import sys
from mathutils import Vector

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
HAIR_COLOR = (0.24, 0.12, 0.60, 1.0)  # 根元の色（ラベンダー）
TIP_COLOR = (0.78, 0.10, 0.45, 1.0)   # 毛先の色（ピンク）
TIP_START = 0.45             # 毛先の色へ変わり始める位置（0=根元, 1=毛先）
HAIR_ROUGHNESS = 0.18        # つや（小さいほどさらさら）
HEAD_COLOR = (0.92, 0.90, 0.96, 1.0)  # マネキンの色
BACK_COLOR = (0.60, 0.50, 0.72, 1.0)  # ホリゾントの色（パステルのラベンダー）
STRANDS = 20000              # 髪の本数
CLUMPS = 260                 # 毛束の数
HAIR_LENGTH = 3.5            # 髪の長さ
WIND_ANGLE = 82.0            # 風でなびく角度（度。0で真下、90で真横）
WIND_DIR = 0.0               # 風下の向き（度。0で右、90で真後ろ）
SWEEP_BACK = 0.7             # 根元を後ろへなでつける強さ
WAVE_AMP = 0.45              # うねりの大きさ
WAVE_FREQ = 1.1              # 長さあたりのうねりの回数
STRAND_RADIUS = 0.0022       # 毛の太さ（根元）
SEED = 1201
RESOLUTION = (1080, 1350)    # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False            # True で120フレームの回転アニメ

POINTS = 40                  # 1本あたりの点の数
HEAD_Z = 2.55                # 頭の中心の高さ
HEAD_R = (0.70, 0.80, 0.92)  # 頭（楕円体）の半径 x, y, z


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights,
                 bpy.data.cameras, bpy.data.hair_curves):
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


def link_obj(ob, parent=None):
    bpy.context.collection.objects.link(ob)
    if parent:
        ob.parent = parent
    return ob


def smoothstep(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def principled(name, color, rough, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    set_input(b, ["Coat Weight", "Clearcoat"], coat)
    return m


def hair_material():
    m = bpy.data.materials.new("Hair")
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        if nd.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(nd)
    out = nt.nodes["Material Output"]
    h = nt.nodes.new("ShaderNodeBsdfHairPrincipled")
    if hasattr(h, "model"):
        h.model = "CHIANG"
    h.parametrization = "COLOR"
    # 根元→毛先のグラデーション（Intercept は根元0・毛先1）
    info = nt.nodes.new("ShaderNodeHairInfo")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = TIP_START, HAIR_COLOR
    el[1].position, el[1].color = 1.0, TIP_COLOR
    nt.links.new(info.outputs["Intercept"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], h.inputs["Color"])
    set_input(h, ["Roughness"], HAIR_ROUGHNESS)
    set_input(h, ["Radial Roughness"], 0.30)
    set_input(h, ["Coat"], 0.1)
    set_input(h, ["Random Color"], 0.05)
    set_input(h, ["Random Roughness"], 0.15)
    nt.links.new(h.outputs[0], out.inputs["Surface"])
    return m


def backdrop_material():
    """中央が少し明るいホリゾント"""
    m = principled("Backdrop", BACK_COLOR, 0.8)
    return m


# ---------------------------------------------------------------
# 頭（マネキン）
# ---------------------------------------------------------------
def build_head(mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.0,
                                         location=(0, 0, HEAD_Z))
    head = bpy.context.active_object
    head.name = "Head"
    head.scale = HEAD_R
    # あごを少し前へ（下半分を前方向へ寄せる）
    for v in head.data.vertices:
        if v.co.z < 0:
            v.co.y -= 0.12 * (-v.co.z) ** 1.5
            v.co.x *= 1.0 - 0.18 * (-v.co.z) ** 2
    bpy.ops.object.shade_smooth()
    head.data.materials.append(mat)

    # 首 → 細い支柱 → 台座（マネキンスタンド）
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
    return head


def push_out(p, extra):
    """頭（楕円体）と首（円柱）の中に入った点を外へ押し出す"""
    a, b, c = HEAD_R[0] + extra, HEAD_R[1] + extra, HEAD_R[2] + extra
    d = p - Vector((0, 0, HEAD_Z))
    q = (d.x / a) ** 2 + (d.y / b) ** 2 + (d.z / c) ** 2
    if q < 1.0:
        d = d / math.sqrt(q)
        p = Vector((0, 0, HEAD_Z)) + d
    # 首
    nz_top, nz_bot = HEAD_Z - 0.45, HEAD_Z - 1.40
    if nz_bot < p.z < nz_top:
        r = 0.30 + extra
        dx, dy = p.x, p.y - 0.08
        rr = math.hypot(dx, dy)
        if rr < r:
            if rr < 1e-6:
                dx, dy, rr = 0.0, 1.0, 1.0
            p = Vector((dx / rr * r, 0.08 + dy / rr * r, p.z))
    return p


# ---------------------------------------------------------------
# 髪（Hair Curves）
# ---------------------------------------------------------------
def scalp_point(rng):
    """頭皮の上で、生え際より内側のランダムな点（球面座標）"""
    while True:
        theta = math.acos(rng.uniform(-0.25, 1.0))      # 天頂からの角
        phi = rng.uniform(0, math.tau)                   # 方位（-yが顔）
        dvec = Vector((math.sin(theta) * math.cos(phi),
                       math.sin(theta) * math.sin(phi),
                       math.cos(theta)))
        # 顔側は生え際を高くする（おでこを空ける）
        front = max(0.0, -dvec.y)
        if dvec.z < 0.12 + 0.6 * front ** 1.2:
            continue
        return dvec


def grow_strand(root_dir, clump, rng):
    """根元から1本ぶんの点列を作る"""
    pts = []
    p = Vector((root_dir.x * HEAD_R[0], root_dir.y * HEAD_R[1],
                root_dir.z * HEAD_R[2])) + Vector((0, 0, HEAD_Z))
    layer = 0.004 + 0.035 * rng.random() ** 1.5   # 頭からの浮き（重なりを作る）
    length = HAIR_LENGTH * rng.uniform(0.93, 1.02) * clump["len"]
    step = length / (POINTS - 1)
    wdir = Vector((math.cos(math.radians(WIND_DIR)), math.sin(math.radians(WIND_DIR)), 0.0))
    side = Vector((-wdir.y, wdir.x, 0.0))     # 風に対して横向き
    # 根元は風下へ寝かせる（おでこ側の毛も後ろへ流れる）
    front = max(0.0, -root_dir.y)
    v = wdir * 0.9 + Vector((0, 0.6 + 1.2 * front, -0.3))
    nrm = Vector((root_dir.x / HEAD_R[0], root_dir.y / HEAD_R[1], root_dir.z / HEAD_R[2])).normalized()
    d = (v - nrm * v.dot(nrm)).normalized()     # 頭皮に沿う向きから生やす
    pts.append(p.copy())
    for i in range(1, POINTS):
        s = i / (POINTS - 1)
        # 風：根元は重力、毛先ほど風下（+x）へ
        ang = math.radians(WIND_ANGLE) * smoothstep(0.0, 0.6, s) * clump["wind"]
        wave = (WAVE_AMP * s ** 1.3 * clump["amp"]
                * math.sin(math.tau * WAVE_FREQ * s * length / HAIR_LENGTH - clump["phase"]))
        up = Vector((0, 0, 1))
        target = (wdir * math.sin(ang) - up * math.cos(ang)
                  + (wdir * math.cos(ang) + up * math.sin(ang)) * wave
                  + side * (clump["ty"] + 0.35 * wave * clump["twist"])
                  + Vector((0, SWEEP_BACK, 0)) * (1 - smoothstep(0.0, 0.45, s)))
        target.normalize()
        # 前の向きから少しずつ曲げる（根元はなめらかに）
        k = 0.18 if i < 6 else 0.45
        d = (d * (1 - k) + target * k).normalized()
        p = p + d * step
        # 毛束の中心へ寄せる（毛先ほどまとまる）
        p = p + clump["pull"] * s ** 1.2 * 0.06
        p = push_out(p, layer)
        pts.append(p.copy())
    return pts


def build_hair(mat):
    rng = random.Random(SEED)
    clumps = []
    for _ in range(CLUMPS):
        clumps.append({
            "dir": scalp_point(rng),
            "phase": rng.gauss(0.0, 0.45),      # 全体でそろえて、旗のようにうねらせる
            "amp": rng.uniform(0.8, 1.2),
            "wind": rng.uniform(0.85, 1.12),
            "len": rng.uniform(0.92, 1.06),
            "ty": rng.uniform(-0.10, 0.10),
            "twist": rng.uniform(-1.0, 1.0),
        })

    all_pts, radii = [], []
    for n in range(STRANDS):
        root = scalp_point(rng)
        # いちばん近い毛束にくっつく
        c = max(clumps, key=lambda cl: cl["dir"].dot(root))
        # 毛束内のばらつき（同じ位相で、少しずつずれる）
        cl = dict(c)
        cl["phase"] = c["phase"] + rng.gauss(0, 0.06)
        cl["amp"] = c["amp"] * rng.uniform(0.9, 1.1)
        cl["wind"] = c["wind"] * rng.uniform(0.97, 1.03)
        offs = c["dir"] - root
        cl["pull"] = Vector((offs.x * HEAD_R[0], offs.y * HEAD_R[1], 0.0))
        pts = grow_strand(root, cl, rng)
        all_pts.extend(pts)
        r0 = STRAND_RADIUS * rng.uniform(0.8, 1.2)
        for i in range(POINTS):
            s = i / (POINTS - 1)
            radii.append(r0 * (1.0 - 0.7 * s ** 3))   # 毛先を細く

    curves = bpy.data.hair_curves.new("Hair")
    curves.add_curves([POINTS] * STRANDS)
    flat = [c for p in all_pts for c in p]
    curves.position_data.foreach_set("vector", flat)
    rad = curves.attributes.get("radius") or curves.attributes.new("radius", "FLOAT", "POINT")
    rad.data.foreach_set("value", radii)
    try:
        curves.set_types(type="CATMULL_ROM")
    except (AttributeError, TypeError):
        pass
    curves.materials.append(mat)
    ob = link_obj(bpy.data.objects.new("Hair", curves))
    return ob


# ---------------------------------------------------------------
# 床・ライト・カメラ
# ---------------------------------------------------------------
def build_stage(mat):
    import bmesh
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
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new("Backdrop", me))


def build_lights_camera(target_loc):
    def area(name, loc, energy, size, color, aim=target_loc):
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

    area("Key", (-3.0, -4.5, 5.0), 380, 4.0, (1.0, 0.97, 1.0))
    area("RimPink", (3.5, 3.5, 4.5), 320, 2.0, (1.0, 0.78, 0.92))
    area("RimCool", (-3.5, 3.0, 3.0), 320, 2.0, (0.72, 0.85, 1.0))
    area("Fill", (4.0, -4.0, 1.5), 110, 4.0, (0.95, 0.90, 1.0))

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc

    cd = bpy.data.cameras.new("Camera")
    cd.lens = 52
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 9.0
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = (-2.2, -9.0, 3.0)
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
    sc.cycles.max_bounces = 12
    try:
        sc.cycles.transparent_max_bounces = 16
    except AttributeError:
        pass
    # 髪は太さのある円柱として描く
    try:
        sc.cycles_curves.shape = "THICK"
        sc.cycles_curves.subdivisions = 2
    except AttributeError:
        pass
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
    bg.inputs["Color"].default_value = BACK_COLOR
    bg.inputs["Strength"].default_value = 0.25


# ---------------------------------------------------------------
def main():
    clear_scene()
    head_mat = principled("Mannequin", HEAD_COLOR, 0.45, coat=0.3)
    build_head(head_mat)
    build_hair(hair_material())
    build_stage(backdrop_material())
    build_lights_camera((1.25, 0.3, HEAD_Z - 0.6))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
