# メタリックなカプセル / Metallic Capsule

![render](render.png)

| 項目 | 内容 |
|---|---|
| 日付 | 2026-12-03 |
| Blender | 5.3（4.x でも動作する想定） |
| エンジン | Cycles / 128 samples / 1080×1350 |
| タグ | capsule, metal, brushed, glass, crystal, glow, procedural |

## 概要

ヘアライン仕上げの金属キャップで透明なガラス筒をはさんだ保存カプセル。中の黒い台座には、青紫に光るクリスタルの結晶が封じ込められている。

- キャップ・黒いリング・台座・ガラス筒は、すべて (r, z) プロファイルを旋盤のように回して作成。角のエッジだけシャープにして面取りのハイライトを出した
- 金属は Metallic 1.0 ＋ 異方性 0.7。Z 方向だけ細かくしたノイズで粗さに筋を入れ、側面は横の筋、上面は同心円のヘアラインに見える
- クリスタルは六角柱＋ずれた尖りの点群を凸包にした多面体を7本まとめた。フラットシェーディングで面を立て、薄膜干渉で面ごとにわずかに色が変わる
- 正面を向く面は青、斜めの面は紫（Layer Weight の Facing で混ぜる）。根元ほど強く光り、中は Volume Absorption で深い青に
- 台座のふちに発光リング、結晶の根元に青い点光源、足元の床にもうっすら青い反射

## 再現方法

Blender の Scripting タブで `metallic_capsule.py` を開いて「Run Script」。
コマンドラインから画像まで出す場合:

```
blender --background --python metallic_capsule.py -- --render render.png
```

環境変数 `PREVIEW=1` を付けると 540×675・24サンプルの試しレンダリングになる。

## 調整できるパラメータ

| 変数 | 意味 | 既定値 |
|---|---|---|
| `CRYSTAL_BLUE` | クリスタルの青（正面の面） | 濃い青 |
| `CRYSTAL_VIOLET` | クリスタルの紫（斜めの面） | 青紫 |
| `CRYSTAL_GLOW` | クリスタル自体の発光の強さ | 1.0 |
| `ABSORB_DENSITY` | クリスタル内部の色の濃さ | 3.0 |
| `GLOW_COLOR` / `GLOW_POWER` | 台座を照らす光の色 / 強さ (W) | 青 / 14 |
| `RING_COLOR` / `RING_GLOW` | 台座ふちの発光リングの色 / 強さ（0で無し） | 青紫 / 3.0 |
| `METAL_COLOR` | 金属キャップの色 | 明るいグレー |
| `METAL_ROUGH` | 金属の粗さ | 0.28 |
| `BRUSHED` | ヘアラインの強さ（異方性 0〜1） | 0.7 |
| `TUBE_RADIUS` / `TUBE_HEIGHT` | ガラス筒の半径 / 高さ | 0.62 / 1.62 |
| `CRYSTAL_HEIGHT` | メインの結晶の高さ | 1.24 |
| `SIDE_CRYSTALS` | 根元の小さな結晶の数 | 4 |
| `SEED` | 結晶の形の乱数シード | 7 |
| `BLOOM` | コンポジットでブルームをかける | True |
| `TURNTABLE` | 120フレームの回転アニメにする | False |

## メモ

- 最初は結晶の発光 3.0・点光源 40W で、AgX で真っ白に飛んで青が消えた。発光を 1.0 に下げ、Volume Absorption を足して厚い部分の色を深くした
- 結晶の根元に置いた点光源が、結晶の屈折越しに白い玉として写り込んだ。ライトの visible_glossy / visible_transmission / visible_diffuse を False にして消した
- ガラス筒・結晶ともに影レイだけ Transparent BSDF にして、中まで直接光を届けた（前回の卵と同じ手）
- 回転体の角をスムーズシェーディングのままにすると面が丸く鈍って見えたので、角度35°以上のエッジだけ `edge.smooth = False` でシャープにした
- 結晶は凸包なので形は単純。内側に使われなかった点は削除し、`dissolve_limit` で同一平面の三角形をまとめて面をすっきりさせた
- 本番（1080×1350・128サンプル）は CPU 2コアで約5分半
