"""
Blender制作日記 2026-11-29 : 青紫のクリスタルクラスター (Blue-Violet Crystal Cluster)

使い方:
  Blender の Scripting タブでこのファイルを開いて「Run Script」。
  またはコマンドラインから:
    blender --background --python crystal_cluster.py -- --render out.png

内容:
  - 六角柱＋錐面の点群を凸包にした結晶を、根元から放射状に並べたクラスター（ドゥルーズ）
  - 中央に大きな主役の結晶、まわりに角度と長さを変えた結晶
  - 結晶ごとに青〜紫の色を割り当て（Object Info の Color → Volume Absorption）
  - 足元に平たい三角形の破片を散らし、手前はボケで流す
  - 暗い紺のホリゾント＋つやのある床、シアンと紫のリムライト
  Blender 4.x / 5.x 対応
"""

import bpy
import bmesh
import math
import random
import sys
from mathutils import Vector, Matrix, Quaternion

# ---------------------------------------------------------------
# パラメータ（毎日いじる用）
# ---------------------------------------------------------------
COLOR_A = (0.10, 0.55, 1.00, 1.0)      # 結晶の色1（青）
COLOR_B = (0.55, 0.15, 1.00, 1.0)      # 結晶の色2（紫）
ABSORB_DENSITY = 0.9                   # 奥の色の濃さ（Volume Absorption）
CRYSTAL_COUNT = 16                     # 主役以外の結晶の数
HERO_HEIGHT = 3.2                      # 主役の結晶の長さ
HERO_RADIUS = 0.31                     # 主役の結晶の太さ
SPREAD = 68.0                          # 結晶が開く最大角度（度、真上から）
SHARD_COUNT = 55                       # 床に散らばる破片の数
SHARD_SIZE = (0.14, 0.50)              # 破片の大きさ（最小, 最大）
RIM_A = (0.20, 0.75, 1.00)             # リムライト1（シアン）
RIM_B = (0.65, 0.25, 1.00)             # リムライト2（紫）
FLOOR_COLOR = (0.012, 0.014, 0.035, 1) # 床・背景の色（紺）
FSTOP = 2.8                            # ボケの強さ（小さいほどボケる）
SEED = 11                              # 形・配置の乱数シード
BLOOM = True                           # コンポジットでブルーム
RESOLUTION = (1080, 1350)              # SNS向け 4:5
SAMPLES = 128
TURNTABLE = False                      # True で120フレームの回転アニメ


# ---------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------
def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.curves,
                 bpy.data.lights, bpy.data.cameras, bpy.data.textures):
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


def mesh_from_bm(name, bm, mat, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    me.materials.append(mat)
    return link_obj(bpy.data.objects.new(name, me))


def mix_color(t):
    return tuple(a + (b - a) * t for a, b in zip(COLOR_A, COLOR_B))


# ---------------------------------------------------------------
# マテリアル
# ---------------------------------------------------------------
def crystal_material():
    """色はオブジェクトカラー（Object Info）から取る。1つのマテリアルで全結晶を塗り分け"""
    m = bpy.data.materials.new("Crystal")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, ["Transmission Weight", "Transmission"], 1.0)
    bsdf.inputs["IOR"].default_value = 1.54           # 水晶
    # 表面はほぼ透明。色は薄く（濃さは中身の吸収で出す）
    tint = nt.nodes.new("ShaderNodeMix")
    tint.data_type = "RGBA"
    tint.inputs[0].default_value = 0.35
    tint.inputs[6].default_value = (1, 1, 1, 1)
    nt.links.new(info.outputs["Color"], tint.inputs[7])
    nt.links.new(tint.outputs[2], bsdf.inputs["Base Color"])
    # 面ごとに少し曇らせる
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 6.0
    set_input(noise, ["Detail"], 8.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.4
    mr.inputs["From Max"].default_value = 0.75
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 0.12
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])

    # 中身：Volume Absorption（色）＋ うすい Scatter（内側の光のにじみ）
    absorb = nt.nodes.new("ShaderNodeVolumeAbsorption")
    nt.links.new(info.outputs["Color"], absorb.inputs["Color"])
    absorb.inputs["Density"].default_value = ABSORB_DENSITY
    scat = nt.nodes.new("ShaderNodeVolumeScatter")
    nt.links.new(info.outputs["Color"], scat.inputs["Color"])
    scat.inputs["Density"].default_value = 0.12
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(absorb.outputs[0], add.inputs[0])
    nt.links.new(scat.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Volume"])
    return m


def floor_material():
    m = bpy.data.materials.new("Floor")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = FLOOR_COLOR
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    set_input(noise, ["Detail"], 4.0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["To Min"].default_value = 0.12
    mr.inputs["To Max"].default_value = 0.35
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    return m


# ---------------------------------------------------------------
# 結晶
# ---------------------------------------------------------------
def crystal_bmesh(rng, length, radius, chips=2):
    """+Z方向に伸びる六角柱＋錐面（ローカル座標、根元が原点）"""
    pts = []
    rot = rng.uniform(0, math.tau)
    radii = [radius * rng.uniform(0.8, 1.15) for _ in range(6)]
    tip_len = radius * rng.uniform(1.3, 2.0)
    body = length - tip_len
    for z, s in ((-0.4, 0.92), (body * 0.5, 1.0), (body, 1.0)):
        for i in range(6):
            a = rot + i * math.tau / 6 + rng.uniform(-0.06, 0.06)
            r = radii[i] * s
            pts.append(Vector((math.cos(a) * r, math.sin(a) * r,
                               z + rng.uniform(-0.04, 0.04) * radius)))
    # 先端は少し中心からずらして、錐面の大きさに差をつける
    pts.append(Vector((rng.uniform(-0.15, 0.15) * radius,
                       rng.uniform(-0.15, 0.15) * radius, length)))
    bm = bmesh.new()
    verts = [bm.verts.new(p) for p in pts]
    bmesh.ops.convex_hull(bm, input=verts)
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    # 欠け（平面カット）
    for _ in range(chips):
        d = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.0, 1.2))).normalized()
        c = Vector((0, 0, rng.uniform(body * 0.5, length * 0.9)))
        reach = max((v.co - c).dot(d) for v in bm.verts)
        co = c + d * reach * rng.uniform(0.85, 0.94)
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        res = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=d,
                                     clear_outer=True)
        edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if edges:
            bmesh.ops.holes_fill(bm, edges=edges, sides=0)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1.0),
                             verts=bm.verts[:], edges=bm.edges[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.006, segments=2,
                    affect="EDGES", profile=0.5)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    return bm


def place(ob, root, direction, spin):
    q = Vector(direction).normalized().to_track_quat("Z", "Y")
    q = q @ Quaternion((0, 0, 1), spin)
    ob.matrix_world = Matrix.Translation(root) @ q.to_matrix().to_4x4()


def build_cluster(rng, mat):
    obs = []
    # 主役：ほぼ真上、少しだけ右へ傾ける
    hero = mesh_from_bm("Hero", crystal_bmesh(rng, HERO_HEIGHT, HERO_RADIUS, chips=2), mat)
    place(hero, Vector((0.05, 0.1, 0.0)), (0.06, 0.03, 1.0), rng.uniform(0, math.tau))
    hero.color = mix_color(0.15)
    obs.append(hero)

    # まわり：方位を均等に割り、傾きが大きいものほど短く・細く
    n = CRYSTAL_COUNT
    for k in range(n):
        az = (k + rng.uniform(-0.3, 0.3)) / n * math.tau
        tilt = math.radians(rng.uniform(10, SPREAD))
        d = Vector((math.sin(tilt) * math.cos(az), math.sin(tilt) * math.sin(az),
                    math.cos(tilt)))
        f = 1.0 - (tilt / math.radians(SPREAD)) * 0.55
        length = HERO_HEIGHT * rng.uniform(0.45, 0.85) * f
        radius = HERO_RADIUS * rng.uniform(0.45, 0.85) * (0.6 + 0.4 * f)
        root = Vector((math.cos(az), math.sin(az), 0)) * rng.uniform(0.1, 0.35)
        root.z = -0.05
        ob = mesh_from_bm(f"Crystal{k:02d}",
                          crystal_bmesh(rng, length, radius, chips=rng.randint(0, 2)), mat)
        place(ob, root, d, rng.uniform(0, math.tau))
        # 交互に青寄り・紫寄りにして、色が片寄らないようにする
        t = rng.uniform(0.0, 0.45) if k % 2 else rng.uniform(0.6, 1.0)
        ob.color = mix_color(t)
        obs.append(ob)
    return obs


def build_shards(rng, mat):
    """床に散らばる平たい三角・四角の破片。重ならないよう簡単に間引く"""
    placed = []
    tries = 0
    while len(placed) < SHARD_COUNT and tries < SHARD_COUNT * 40:
        tries += 1
        r = rng.uniform(0.75, 5.2)
        # 手前（カメラ側 -Y）に多めに
        a = rng.gauss(-math.pi / 2, 1.1)
        p = Vector((math.cos(a) * r * 1.2, math.sin(a) * r, 0.0))
        s = rng.uniform(*SHARD_SIZE) * (1.0 + 0.3 * (r / 5.2))
        if any((p - q).length < (s + t) * 0.55 for q, t in placed):
            continue
        placed.append((p, s))

    for i, (p, s) in enumerate(placed):
        nside = 3 if rng.random() < 0.7 else 4
        th = s * rng.uniform(0.08, 0.16)
        bm = bmesh.new()
        base = []
        for j in range(nside):
            ang = j / nside * math.tau + rng.uniform(-0.35, 0.35)
            rr = s * rng.uniform(0.6, 1.0)
            base.append((math.cos(ang) * rr, math.sin(ang) * rr))
        bot = [bm.verts.new((x, y, 0)) for x, y in base]
        top = [bm.verts.new((x * 0.92, y * 0.92, th)) for x, y in base]
        bm.faces.new(bot[::-1])
        bm.faces.new(top)
        for j in range(nside):
            k = (j + 1) % nside
            bm.faces.new((bot[j], bot[k], top[k], top[j]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=th * 0.12, segments=1,
                        affect="EDGES")
        ob = mesh_from_bm(f"Shard{i:02d}", bm, mat)
        ob.location = p
        # 一部は他の破片や床に立てかけたように少し傾ける
        tilt = rng.uniform(0, 0.12) if rng.random() < 0.8 else rng.uniform(0.3, 0.6)
        ob.rotation_euler = (tilt * rng.choice((-1, 1)), 0, rng.uniform(0, math.tau))
        if tilt > 0.2:
            ob.location.z = s * math.sin(tilt) * 0.4
        ob.color = mix_color(rng.random())


# ---------------------------------------------------------------
# ステージ・ライト・カメラ・レンダー
# ---------------------------------------------------------------
def build_stage():
    bm = bmesh.new()
    prof = []
    for i in range(25):
        t = i / 24
        if t < 0.5:
            y, z = -10 + t * 2 * 14, 0.0
        else:
            a = (t - 0.5) * 2 * (math.pi / 2)
            y, z = 4 + math.sin(a) * 6, 6 - math.cos(a) * 6
        prof.append((y, z))
    prof.append((10, 16))
    rows = [[bm.verts.new((x, y, z)) for y, z in prof] for x in (-14, 14)]
    for i in range(len(prof) - 1):
        bm.faces.new((rows[0][i], rows[1][i], rows[1][i + 1], rows[0][i + 1]))
    return mesh_from_bm("Backdrop", bm, floor_material(), smooth=True)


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

    area("Key", (-1.0, -2.0, 6.0), 220, 1.5, (0.92, 0.95, 1.0))
    area("RimCyan", (-3.5, 3.0, 2.5), 700, 1.5, RIM_A, aim=(0, 0, 1.2))
    area("RimViolet", (3.5, 2.5, 2.0), 450, 1.5, RIM_B, aim=(0, 0, 1.0))
    area("Fill", (3.5, -4.0, 1.2), 60, 3.0, RIM_B)
    area("FloorKick", (0.0, -1.0, 4.0), 120, 5.0, RIM_A, aim=(0, -1.5, 0))

    target = link_obj(bpy.data.objects.new("CamTarget", None))
    target.location = target_loc
    cd = bpy.data.cameras.new("Camera")
    cd.lens = 70
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = FSTOP
    cam = link_obj(bpy.data.objects.new("Camera", cd))
    cam.location = (0.4, -8.2, 1.25)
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
        set_input(gl, ["Threshold"], 0.9)
        set_input(gl, ["Strength"], 0.6)
        set_input(gl, ["Size"], 0.5)
    else:
        gl.glare_type = "BLOOM" if "BLOOM" in [i.identifier for i in
                                               gl.bl_rna.properties["glare_type"].enum_items] else "FOG_GLOW"
        gl.threshold = 0.9
        gl.size = 7
        try:
            gl.mix = -0.4
        except AttributeError:
            pass
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs[0])


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 16
    sc.cycles.transmission_bounces = 16
    sc.cycles.volume_bounces = 2
    sc.cycles.caustics_refractive = True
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
    bg.inputs["Color"].default_value = FLOOR_COLOR
    bg.inputs["Strength"].default_value = 0.4
    if BLOOM:
        setup_bloom(sc)


# ---------------------------------------------------------------
def main():
    clear_scene()
    rng = random.Random(SEED)
    mat = crystal_material()
    build_cluster(rng, mat)
    build_shards(rng, mat)
    build_stage()
    build_lights_camera((0.0, 0.0, 1.35))
    setup_render()

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--render" in argv:
        out = argv[argv.index("--render") + 1]
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        print("Rendered:", out)


if __name__ == "__main__":
    main()
