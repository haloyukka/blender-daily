"""
トレーニング用ドリル : 数値トランスフォーム（G / R / S ＋軸＋数値入力）

使い方:
  1. 新規ファイル（File → New → General）で Scripting タブを開き、このファイルを開いて「Run Script」（Alt+P）
  2. 練習用キューブ Drill_1〜N と、ワイヤー表示の目標 Target_1〜N が並ぶ
  3. 各 Drill_n を G / R / S と軸・数値入力だけで Target_n にぴったり重ねる
     （目標の値は Target_n を選んで N パネルの Item タブで読む。テキスト「Drill_Problems」にも一覧あり）
  4. 採点: 3D ビューの Object メニュー →「Drill: 採点」、または F3 で「Drill」と検索
     合格したキューブは緑、不合格は赤になる（ソリッド表示で見える）。結果はテキスト「Drill_Result」とコンソールに出る
  5. 新しい問題: Object メニュー →「Drill: 新しい問題」、または SEED を変えて再実行

コマンドラインからの問題生成（確認用）:
  blender --background --python drill_transform.py -- --level 2 --seed 7

レベル:
  1 … 位置だけ（0.5 刻み、1〜2 軸）
  2 … 位置＋回転（15° 刻み、1 軸）
  3 … 位置＋回転＋非一様スケール（0.25 刻み）

Blender 4.x / 5.x 対応
"""

import bpy
import math
import random
import sys
import time
from mathutils import Euler

# ---------------------------------------------------------------
# パラメータ
# ---------------------------------------------------------------
LEVEL = 1            # 1〜3
COUNT = 5            # 問題数
SEED = None          # None で毎回ランダム、数値で同じ問題を再現
SPACING = 4.0        # 問題どうしの間隔（m）

TOL_LOC = 0.001      # 位置の許容誤差（m）
TOL_ROT = 0.5        # 回転の許容誤差（度）
TOL_SCALE = 0.001    # スケールの許容誤差

COLL_NAME = "Drill"
PROBLEM_TEXT = "Drill_Problems"
RESULT_TEXT = "Drill_Result"

PASS_COLOR = (0.10, 0.75, 0.25, 1.0)
FAIL_COLOR = (0.85, 0.15, 0.12, 1.0)
DRILL_COLOR = (0.80, 0.80, 0.80, 1.0)
TARGET_COLOR = (0.0, 0.78, 1.0, 1.0)


# ---------------------------------------------------------------
# 問題づくり
# ---------------------------------------------------------------
def _step(rng, lo, hi, step):
    """lo〜hi の範囲で step 刻みの値（0 は除く）"""
    n_lo, n_hi = int(round(lo / step)), int(round(hi / step))
    choices = [i * step for i in range(n_lo, n_hi + 1) if i != 0]
    return rng.choice(choices)


def make_problem(rng, level):
    loc = [0.0, 0.0, 0.0]
    axes = rng.sample([0, 1, 2], rng.choice([1, 2]))
    for a in axes:
        loc[a] = _step(rng, -1.5, 1.5, 0.5)

    rot = [0.0, 0.0, 0.0]
    if level >= 2:
        rot[rng.choice([0, 1, 2])] = _step(rng, -90, 90, 15)

    scale = [1.0, 1.0, 1.0]
    if level >= 3:
        mode = rng.choice(["uniform", "one", "two"])
        if mode == "uniform":
            v = rng.choice([0.5, 0.75, 1.25, 1.5, 2.0])
            scale = [v, v, v]
        else:
            v = rng.choice([0.5, 0.75, 1.5, 2.0])
            picked = rng.sample([0, 1, 2], 1 if mode == "one" else 2)
            for a in picked:
                scale[a] = v
    return loc, rot, scale


# ---------------------------------------------------------------
# シーン
# ---------------------------------------------------------------
def get_material(name, color):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = color          # ソリッド表示の色
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
    return mat


def cube_mesh():
    mesh = bpy.data.meshes.get("Drill_Cube")
    if mesh:
        return mesh
    s = 0.5
    verts = [(x, y, z) for x in (-s, s) for y in (-s, s) for z in (-s, s)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh = bpy.data.meshes.new("Drill_Cube")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(None)  # 色はオブジェクト側のスロットで付ける
    return mesh


def clear_drill():
    coll = bpy.data.collections.get(COLL_NAME)
    if coll:
        for obj in list(coll.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
    else:
        coll = bpy.data.collections.new(COLL_NAME)
        bpy.context.scene.collection.children.link(coll)
    return coll


def setup(level=LEVEL, count=COUNT, seed=SEED):
    if seed is None:
        seed = random.randrange(10000)
    rng = random.Random(seed)
    coll = clear_drill()
    mesh = cube_mesh()
    mat_drill = get_material("Drill_Base", DRILL_COLOR)
    mat_target = get_material("Drill_Target", TARGET_COLOR)

    lines = [f"Drill レベル {level} / シード {seed} / {count} 問", "",
             "Drill_n を G/R/S と数値入力で Target_n に重ねる。", ""]
    for i in range(1, count + 1):
        base_x = (i - (count + 1) / 2) * SPACING
        loc, rot, scale = make_problem(rng, level)

        drill = bpy.data.objects.new(f"Drill_{i}", mesh)
        drill.location = (base_x, 0.0, 0.0)
        drill.material_slots[0].link = 'OBJECT'
        drill.material_slots[0].material = mat_drill
        coll.objects.link(drill)

        target = bpy.data.objects.new(f"Target_{i}", mesh)
        target.location = (base_x + loc[0], loc[1], loc[2])
        target.rotation_euler = Euler([math.radians(r) for r in rot])
        target.scale = scale
        target.display_type = 'WIRE'
        target.show_in_front = True
        target.color = TARGET_COLOR
        target.hide_render = True
        target.material_slots[0].link = 'OBJECT'
        target.material_slots[0].material = mat_target
        coll.objects.link(target)

        moves = []
        for axis, v in zip("XYZ", loc):
            if v:
                moves.append(f"位置{axis} {v:+g}")
        for axis, v in zip("XYZ", rot):
            if v:
                moves.append(f"回転{axis} {v:+g}°")
        if scale != [1.0, 1.0, 1.0]:
            moves.append("スケール " + " / ".join(f"{a}={s:g}" for a, s in zip("XYZ", scale)))
        lines.append(f"Drill_{i}: " + "、".join(moves) + "（Drill からの差分）")

    if level >= 3:
        lines += ["", "ヒント: スケールは回転より先にかける（回転後なら S X X のように軸を 2 回押してローカル軸で）。"]
    lines += ["", "採点: Object メニュー →「Drill: 採点」 / F3 →「Drill」"]
    text = bpy.data.texts.get(PROBLEM_TEXT) or bpy.data.texts.new(PROBLEM_TEXT)
    text.clear()
    text.write("\n".join(lines) + "\n")

    scene = bpy.context.scene
    scene["drill_start"] = time.time()
    scene["drill_level"] = level
    scene["drill_seed"] = seed
    scene["drill_count"] = count
    print("\n".join(lines))
    return seed


# ---------------------------------------------------------------
# 採点
# ---------------------------------------------------------------
def rot_error_deg(a, b):
    qa = a.to_quaternion()
    qb = b.to_quaternion()
    return math.degrees(qa.rotation_difference(qb).angle)


def check():
    scene = bpy.context.scene
    count = int(scene.get("drill_count", COUNT))
    mat_pass = get_material("Drill_PASS", PASS_COLOR)
    mat_fail = get_material("Drill_FAIL", FAIL_COLOR)

    rows, passed = [], 0
    for i in range(1, count + 1):
        drill = bpy.data.objects.get(f"Drill_{i}")
        target = bpy.data.objects.get(f"Target_{i}")
        if not drill or not target:
            rows.append(f"Drill_{i}: 見つからない")
            continue
        d_loc = (drill.matrix_world.translation - target.matrix_world.translation).length
        d_rot = rot_error_deg(drill.matrix_world, target.matrix_world)
        d_scale = max(abs(a - b) for a, b in zip(drill.matrix_world.to_scale(),
                                                 target.matrix_world.to_scale()))
        ok = d_loc <= TOL_LOC and d_rot <= TOL_ROT and d_scale <= TOL_SCALE
        passed += ok
        drill.material_slots[0].material = mat_pass if ok else mat_fail
        rows.append(f"Drill_{i}: {'PASS' if ok else 'FAIL'}  "
                    f"位置ずれ {d_loc:.4f}m / 回転ずれ {d_rot:.2f}° / スケールずれ {d_scale:.4f}")

    elapsed = time.time() - float(scene.get("drill_start", time.time()))
    m, s = divmod(int(elapsed), 60)
    head = (f"結果: {passed}/{count} PASS  タイム {m}:{s:02d}"
            f"（レベル {scene.get('drill_level', LEVEL)} / シード {scene.get('drill_seed', '-')}）")
    lines = [head, ""] + rows

    text = bpy.data.texts.get(RESULT_TEXT) or bpy.data.texts.new(RESULT_TEXT)
    text.clear()
    text.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return passed, count, elapsed


# ---------------------------------------------------------------
# メニュー（Object メニューと F3 検索から呼べるようにする）
# ---------------------------------------------------------------
class DRILL_OT_check(bpy.types.Operator):
    bl_idname = "drill.check"
    bl_label = "Drill: 採点"
    bl_description = "Drill_n と Target_n のずれを採点する"

    def execute(self, context):
        passed, count, _ = check()
        self.report({'INFO'}, f"Drill: {passed}/{count} PASS（詳細はテキスト {RESULT_TEXT}）")
        return {'FINISHED'}


class DRILL_OT_new(bpy.types.Operator):
    bl_idname = "drill.new"
    bl_label = "Drill: 新しい問題"
    bl_description = "同じレベルで新しい問題を作る"

    level: bpy.props.IntProperty(name="レベル", default=LEVEL, min=1, max=3)
    count: bpy.props.IntProperty(name="問題数", default=COUNT, min=1, max=20)

    def invoke(self, context, event):
        self.level = int(context.scene.get("drill_level", LEVEL))
        self.count = int(context.scene.get("drill_count", COUNT))
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        seed = setup(self.level, self.count, None)
        self.report({'INFO'}, f"Drill: レベル {self.level} / シード {seed} で作成")
        return {'FINISHED'}


def menu_func(self, context):
    self.layout.separator()
    self.layout.operator(DRILL_OT_new.bl_idname)
    self.layout.operator(DRILL_OT_check.bl_idname)


CLASSES = (DRILL_OT_check, DRILL_OT_new)


def register():
    ns = bpy.app.driver_namespace
    old = ns.get("_drill_menu_func")
    if old:  # 再実行時は前回の登録を外す
        try:
            bpy.types.VIEW3D_MT_object.remove(old)
        except Exception:
            pass
    for cls in CLASSES:
        existing = getattr(bpy.types, cls.__name__, None)
        if existing:
            try:
                bpy.utils.unregister_class(existing)
            except Exception:
                pass
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_MT_object.append(menu_func)
    ns["_drill_menu_func"] = menu_func


# ---------------------------------------------------------------
# 実行
# ---------------------------------------------------------------
def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"level": LEVEL, "count": COUNT, "seed": SEED, "check": False}
    it = iter(argv)
    for a in it:
        if a == "--level":
            opts["level"] = int(next(it))
        elif a == "--count":
            opts["count"] = int(next(it))
        elif a == "--seed":
            opts["seed"] = int(next(it))
        elif a == "--check":
            opts["check"] = True
    return opts


if __name__ == "__main__":
    opts = parse_args()
    register()
    if opts["check"]:
        check()
    else:
        setup(opts["level"], opts["count"], opts["seed"])
