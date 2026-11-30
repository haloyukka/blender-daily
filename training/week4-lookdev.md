# 4 週目：ルック開発と自動化

**テーマ**：マテリアル・ライティング・カメラ・アニメーション、そして Python での再現
**週末のクリア条件**：自作モデルを照明・質感つきでレンダリングし、Python スクリプトで再現できる

この週の成果物は、そのまま [`works/`](../works/) に作品として置ける形を目指す。

---

## Day 1：素材見本の 3 球

**目標**：Principled BSDF の主要パラメータを理解する
**使うキー**：Shading タブ、Shift+A（ノード）、Z → Material Preview、Ctrl+L → Link Materials

1. UV Sphere を 3 つ並べ、Shade Smooth
2. 金属：Metallic 1.0 / Roughness 0.2〜0.4
3. ガラス：Transmission Weight 1.0 / Roughness 0 / IOR 1.45
4. プラスチック：Metallic 0 / Roughness 0.4 / Base Color 鮮やかな色
5. 各素材の Roughness を 0 → 1 に動かし、反射のぼけ方の違いを確認

**クリア条件**：3 球が見た目で素材を言い当てられる

**Python 版チャレンジ**：`mat.use_nodes = True` → `bsdf = mat.node_tree.nodes["Principled BSDF"]` → `bsdf.inputs["Metallic"].default_value`。入力名はバージョンで変わる（例：`Transmission` → `Transmission Weight`）ので、作品スクリプトのように存在チェックを挟む。

---

## Day 2：プロシージャルな木目と大理石

**目標**：テクスチャノードと Node Wrangler
**使うキー**：Ctrl+T、Ctrl+Shift+クリック、Shift+A、M、Ctrl+G、Ctrl+右ドラッグ

1. Preferences → Add-ons で Node Wrangler を有効化
2. 木目：Wave Texture（Rings）→ ColorRamp（濃い茶・明るい茶）→ Base Color。Wave を選んで Ctrl+T で座標を追加し、Mapping の Scale で年輪を伸ばす
3. Noise Texture を Wave の Distortion に入れて揺らぎを出す。Ctrl+Shift+クリックで各ノードを単体プレビュー
4. 大理石：Noise → ColorRamp（白・灰）を Base Color、同じ値を Bump に入れて凹凸
5. 木目のノード群を選んで Ctrl+G でグループ化し、Scale と色を入力に出す

**クリア条件**：画像テクスチャを使わず 2 素材を作った / ノードグループ化した

**Python 版チャレンジ**：`nodes.new("ShaderNodeTexWave")` と `links.new(a.outputs["Fac"], b.inputs["Fac"])`。ノードの配置は `node.location = (x, y)` で整えると、GUI で開いたときに読みやすい。

---

## Day 3：ホリゾントと 3 点照明

**目標**：製品ショットのライティング
**使うキー**：Shift+A → Light、G、R、テンキー 0、Z → Rendered

1. Plane の奥側の辺を E で上へ押し出し、Ctrl+B でカーブを付けてホリゾント（背景の曲面）にする
2. キーライト：Area Light（Size 2、Power 300W〜）を斜め前上に
3. フィルライト：反対側に弱め（キーの 1/3 程度）
4. リムライト：被写体の後ろ上から当て、輪郭を光らせる
5. World に HDRI（Environment Texture）を入れて Strength 0.3 程度の環境光を足す

**クリア条件**：被写体の形（明・中間・暗の 3 段階）と輪郭がはっきり見える

**Python 版チャレンジ**：`bpy.data.lights.new(name, 'AREA')` と `light.size` `light.energy`。ライトの向きは被写体を向く `Track To` コンストレイントを付けると調整が楽。

---

## Day 4：カメラと構図

**目標**：SNS 向けの画角とピント
**使うキー**：テンキー 0、Ctrl+Alt+テンキー 0、N → View → Lock Camera to View、Shift+F（ウォーク）

1. Output プロパティで解像度を 1080×1350（4:5）にする
2. 好きな視点で Ctrl+Alt+テンキー 0 でカメラを合わせ、N → View → **Lock Camera to View** で微調整してからオフ
3. 焦点距離を 35mm / 50mm / 85mm で撮り比べる（製品は 85mm 前後が歪みが少ない）
4. Depth of Field をオンにし、Focus Object に被写体を指定、F-Stop 2.8 で背景をぼかす
5. カメラのビューポート表示で Composition Guides → Thirds を出し、三分割線上に被写体を置く

**クリア条件**：同じ被写体で焦点距離違いの 3 枚を保存し、1 枚を選んだ理由をメモした

**Python 版チャレンジ**：`cam.data.lens = 85`、`cam.data.dof.use_dof = True`、`cam.data.dof.focus_object = obj`。`--preview` オプションで低解像度レンダーに切り替える仕組みは既存の作品スクリプトを流用できる。

---

## Day 5：ターンテーブル動画

**目標**：キーフレームとループ、動画の書き出し
**使うキー**：I、Space、↑↓、T、Ctrl+F12

1. フレーム範囲を 1〜120、フレームレート 30fps に
2. 被写体の親に Empty を置き、フレーム 1 で Rotation Z = 0 → I、フレーム 121 で 360° → I
3. グラフエディタで全キーを選んで T → **Linear**（等速回転でループが途切れない）
4. Output：File Format を FFmpeg Video、Container MPEG-4、Codec H.264
5. EEVEE でプレビュー確認後、Ctrl+F12 で書き出し

**クリア条件**：4 秒のループ動画が書き出せた（最後と最初がつながる）

**Python 版チャレンジ**：`empty.rotation_euler.z = 0; empty.keyframe_insert("rotation_euler", index=2, frame=1)`。補間は `fcurve.keyframe_points[i].interpolation = 'LINEAR'`。既存作品の `TURNTABLE` フラグと同じ仕組みになる。

---

## Day 6：GUI 作品を Python に起こす

**目標**：Info ログから bpy コードを作り、`bpy.data` 中心に書き直す
**使うキー**：Scripting タブ、Info エディタ、Ctrl+C、Alt+P、右クリック → Copy Data Path

1. Day 1〜5 のどれかを題材に、新規ファイルで GUI 操作をやり直しながら Info エディタを見る
2. Info のログを選んで Ctrl+C → テキストエディタに貼る。`bpy.ops` の羅列ができる
3. 「シーンを空にする → メッシュ作成 → モディファイア → マテリアル → ライト → カメラ → レンダー設定」の関数に分ける
4. `bpy.ops` を `bpy.data` / `bmesh` に置き換えられるところは置き換える（バックグラウンド実行で安定する）
5. 先頭にパラメータ（色・サイズ・解像度）をまとめ、`-- --render out.png` 引数でレンダーまで走るようにする

**クリア条件**：`blender --background --python xxx.py -- --render render.png` で同じ画像が出る

**ひな形**：既存の作品スクリプト（例：[cyber_cat_ear_headphones.py](../works/2026-11-30_cyber-cat-ear-headphones/cyber_cat_ear_headphones.py)）の「パラメータ → 生成関数 → レンダー引数」の構成をそのまま使う。

---

## Day 7：卒業制作

**制限**：90 分（GUI 60 分＋Python 化 30 分）

**作るもの**：4 週間で使った技術を組み合わせたオリジナル作品 1 点

**手順**

1. GUI でブロックアウト → モディファイアでディテール → マテリアル・ライト・カメラ
2. Day 6 の手順で Python スクリプト化
3. `works/YYYY-MM-DD_作品名/` に `.py`・`render.png`・`README.md` を置いて push（一覧は Actions が自動更新）

**チェック項目**

- [ ] モディファイアを 3 種類以上使った
- [ ] プロシージャルか PBR のマテリアルを 2 種類以上使った
- [ ] 3 点照明かそれに準じるライティング
- [ ] 4:5 の構図で、焦点距離を意図して選んだ
- [ ] スクリプト 1 本で画像まで再現できる
- [ ] `works/` に作品として追加した

## 4 週目チェックリスト

- [ ] Day 1 素材見本の 3 球
- [ ] Day 2 プロシージャルな木目と大理石
- [ ] Day 3 ホリゾントと 3 点照明
- [ ] Day 4 カメラと構図
- [ ] Day 5 ターンテーブル動画
- [ ] Day 6 GUI 作品を Python に起こす
- [ ] Day 7 卒業制作

## 4 週間のあと

- [drills.md](drills.md) のタイム目標を半分にして再挑戦する
- 苦手だった週を 1 週だけやり直す
- Geometry Nodes（散布・配置）とスカルプト（Ctrl+Tab → Sculpt）を次のテーマにする
