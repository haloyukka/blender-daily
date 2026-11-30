# 3 週目：モディファイアと非破壊ワークフロー

**テーマ**：メッシュを壊さず、後から調整できる形で作る
**週末のクリア条件**：非破壊のまま形を変えられるハードサーフェス小物を 1 つ作れる

モディファイアは**上から順に**計算される。この週は毎日「並び順を入れ替えて結果を見比べる」を必ず 1 回やる。

---

## Day 1：オリジナルの丸いマスコット

**目標**：Mirror ＋ Subdivision Surface でローポリから曲面を作る
**使うキー**：Ctrl+2、Tab、E、Ctrl+R、G、Alt+Z、モディファイアの Clipping

1. キューブを Tab → Ctrl+R で X 方向の中央にループカット → 左半分の頂点を選んで X → Vertices
2. Mirror モディファイアを追加し、**Clipping** をオン（中央の頂点が X=0 から離れない）
3. Ctrl+2 でサブディビジョン（Viewport 2）を追加。キューブが丸い頭になる
4. 上面の面を E で押し出して耳、前面を I → E で口元、などオリジナルの特徴を足す
5. Mirror と Subdivision の並び順を入れ替え、中央に溝ができるのを確認して元に戻す

**クリア条件**：左右対称で、中央に継ぎ目がない / 並び順の違いを確認した

**Python 版チャレンジ**：`obj.modifiers.new("Mirror", 'MIRROR')` と `mod.use_clip = True`。モディファイアはスクリプトでも追加順＝計算順になる。

---

## Day 2：角の立った曲面（支持エッジ）

**目標**：サブディビジョンでも角を残すテクニック
**使うキー**：Ctrl+R、Ctrl+B、Shift+E（クリース）、Ctrl+2

1. キューブに Ctrl+2。全体が丸くなりすぎるのを確認
2. 方法 A：Tab → Ctrl+R で各辺の近くにループカットを入れる（支持エッジ）。辺に近いほど角が鋭くなる
3. 方法 B：別のキューブで角の辺を選び **Shift+E → 1**（クリース）で角を立てる
4. 方法 C：もう 1 つのキューブで Ctrl+B（2 分割）を外周に入れる
5. 3 つを並べて F12 で比較。角丸スピーカーのような箱に仕上げる

**クリア条件**：3 つの方法の違いを説明できる（自分用に README にメモ）

**Python 版チャレンジ**：クリースは 4.x 以降は属性 `crease_edge`。`mesh.attributes.new("crease_edge", 'FLOAT', 'EDGE')` で値を入れる（バージョンで名前が違うので try で分岐）。

---

## Day 3：ハードサーフェスのガジェット

**目標**：Bevel ＋ Weighted Normal できれいな工業製品の陰影を作る
**使うキー**：Ctrl+A、右クリック → Shade Smooth、モディファイアパネル

1. 直方体を作り、**必ず Ctrl+A → Scale**
2. I と E でボタン・端子のくぼみを作る（カクカクのままで良い）
3. Bevel モディファイア：Limit Method = Angle、Segments 3、Amount 0.01〜0.02
4. Weighted Normal モディファイアを追加（Keep Sharp をオン）。右クリック → Shade Smooth
5. Bevel を一時的にオフ（ビューポートアイコン）にして、陰影の差を確認

**クリア条件**：大きな平面に変な陰影のゆがみがない / スケールが 1

**Python 版チャレンジ**：`mod.limit_method = 'ANGLE'`、`mod.segments = 3`、Weighted Normal は `'WEIGHTED_NORMAL'`。2026-11-30 の「猫耳ヘッドフォン」のメモにある陰影の工夫と比べる。

---

## Day 4：ネジ穴付きのプレート

**目標**：Boolean で穴あけ・切り欠きを非破壊で行う
**使うキー**：Ctrl+A、M（コレクション移動）、H、Alt+H、オブジェクトプロパティの Display As

1. 板（キューブ `S Z 0.05`）を作り Ctrl+A
2. 穴用の Cylinder（`S 0.1 Enter S Z 2`）を四隅に Shift+D で配置し、M で `Cutters` コレクションへ
3. カッターのオブジェクトプロパティ → Viewport Display → Display As を **Wire** に
4. 板に Boolean モディファイア：Operand Type = **Collection**、Collection = Cutters、Difference
5. カッターを G で動かすと穴が追従するのを確認。Bevel を Boolean の**下**に足して穴の縁を丸める

**クリア条件**：カッターを動かすだけで穴の位置を変えられる / 穴の縁が丸い

**Python 版チャレンジ**：`mod.operand_type = 'COLLECTION'`、`mod.collection = cutters`。カッターは `obj.hide_render = True` と `obj.display_type = 'WIRE'`。

---

## Day 5：歯車とチェーン

**目標**：Array（繰り返し）と Curve（変形）
**使うキー**：Shift+A → Empty、Shift+A → Curve、R、Ctrl+P

1. 歯 1 枚（細いキューブ）を作り、Array モディファイア：Relative Offset をオフ、**Object Offset** をオン
2. 原点に Empty を置き、Object Offset に指定。Empty を `R Z 30` で回すと、12 枚の歯が円形に並ぶ（Count 12）
3. チェーンのリンク 1 個（Torus を `S X 1.6`）を作り、Array（Count 30）
4. Shift+A → Curve → Bezier を追加して形を描き、リンクに **Curve** モディファイアを Array の下に追加
5. Array の Fit Type を **Fit Curve** にすると、カーブの長さに合わせて数が自動で決まる

**クリア条件**：歯車の歯数を Count だけで変えられる / チェーンがカーブに沿う

**Python 版チャレンジ**：`mod.use_relative_offset = False`、`mod.use_object_offset = True`、`mod.offset_object = empty`。歯数 N から Empty の回転を `2π / N` で計算。

---

## Day 6：ランプシェードと植木鉢

**目標**：Screw ＋ Solidify で、断面から厚みのある回転体を作る
**使うキー**：1、E、Ctrl+右クリック、Ctrl+2

1. 頂点 1 つから始め、テンキー 1 で正面を見ながら Ctrl+右クリックでシェードの断面線（片側の輪郭、線だけ）を描く
2. **Screw** モディファイア（Axis Z、Steps 32）で回転体に
3. **Solidify** を Screw の下に追加して厚み 0.01
4. Ctrl+2 で滑らかにし、Solidify と Subdivision の順番を入れ替えて違いを見る
5. Displace モディファイア＋Clouds テクスチャで植木鉢の表面を少し荒らす（別オブジェクトで）

**クリア条件**：断面の頂点を動かすと全体が変わる / 厚みがある

**Python 版チャレンジ**：断面の点列から `bpy.data.meshes.new` で線だけのメッシュ（`from_pydata(verts, edges, [])`）を作り、`'SCREW'` と `'SOLIDIFY'` を足す。

---

## Day 7：週末テスト「ハードサーフェス小物」

**制限**：40 分 / テーマは自由（ラジオ・懐中電灯・ドローンのパーツなど）

**ルール**

- メッシュは最低限のブロックアウトに留め、ディテールはモディファイアで作る
- 最後に「サイズ変更」「穴の位置変更」「ベベル量変更」を**それぞれ 1 分以内**で行えることを確認する

**チェック項目**

- [ ] Mirror / Bevel / Boolean / Array のうち 3 種類以上を使った
- [ ] すべてのモディファイアが未適用のまま残っている
- [ ] 3 つの変更テストをそれぞれ 1 分以内でできた
- [ ] Weighted Normal か Shade Auto Smooth で陰影が整っている
- [ ] F12 でレンダリングして画像を保存した

## 3 週目チェックリスト

- [ ] Day 1 オリジナルの丸いマスコット
- [ ] Day 2 角の立った曲面（支持エッジ）
- [ ] Day 3 ハードサーフェスのガジェット
- [ ] Day 4 ネジ穴付きのプレート
- [ ] Day 5 歯車とチェーン
- [ ] Day 6 ランプシェードと植木鉢
- [ ] Day 7 週末テスト
