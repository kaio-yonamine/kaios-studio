# アトリエ外観（Blender）

トップページの外観 `public/atelier/exterior.glb`（PC）と `exterior-sm.glb`（スマホ）を作るスクリプトです。
光と影は Cycles で画像に焼き込み、サイト側は照明の計算をせずに画像を貼るだけにしています。

## 必要なもの

- Blender 5.x の Python モジュール（`pip install bpy`、Python 3.13）
- Kaushan Script の TTF を `/tmp/kaushan.ttf` に置く（看板の文字。`public/fonts` の woff2 は TTF に変換して使う）
- `@gltf-transform/cli`（最終の圧縮）

作業フォルダは `/tmp/blend` 固定です。スクリプトをそこへコピーしてから実行します。

## 手順

```sh
cp scripts/atelier-blender/*.py /tmp/blend/ && cd /tmp/blend
python model.py                     # 形をつくる → exterior.blend
python preview.py                   # 確認用の静止画（任意）
python bake.py                      # 光と影を焼き込む（4コアで約12分。QUICK=1 で試し焼き）
OUT=out/full.glb python export.py
OUT=out/sm.glb TEXSCALE=0.5 python export.py
npx gltf-transform optimize out/full.glb exterior.glb --compress meshopt --texture-compress webp \
  --simplify false --join false --instance false --flatten false
npx gltf-transform optimize out/sm.glb exterior-sm.glb --compress meshopt --texture-compress webp \
  --simplify false --join false --instance false --flatten false
```

## 約束ごと

- 座標は three.js の (x, y, z) = Blender の (x, z, -y)。部屋の寸法は `src/scripts/atelier/exterior.ts` の `ROOM` と合わせる。
- 書き出すまとまりは `Front`（正面）、`Rest`（側面・屋根・植栽）、`Door`（扉。原点は蝶番）、`Ground`（地面）の4つ。サイト側は名前で扱う。
- 土台は室内の床にかからないよう、内側をくり抜いている（床と重なると黒くちらつく）。

## 写真風の外観と室内（Mac の Blender で描く）

外観は扉をくぐるところまでを写真の連番（`public/atelier/seq/`）で見せ、部屋の中は光を焼き込んだ
`public/atelier/interior.glb`（PC）と `interior-sm.glb`（スマホ）を 3D で見せます。
質感・空・家具などは [Poly Haven](https://polyhaven.com/)（CC0）の素材で、`~/開発/atelier-assets/ph` に置きます
（`hdri/`・`tex/<名前>/`・`models/<名前>/`。場所は環境変数 `ASSETS` で変えられます）。

Blender はアプリに入っているものをそのまま使います（`B=/Applications/Blender.app/Contents/MacOS/Blender`）。
Mac では Metal（GPU）で描きます。

```sh
cp scripts/atelier-blender/*.py /tmp/blend/ && cd /tmp/blend
$B -b --python model.py                # 形 → exterior.blend（上の手順と同じ）
$B -b --python photo.py                # 外観を写真風に → photo.blend
$B -b --python interior.py             # 室内 → atelier.blend
# 連番（外観 → 扉 → 室内、サイトの道順と同じ。72 枚で 30〜70 分）
MODE=path SRC=atelier.blend FRAMES=72 END=2.4 SAMPLES=96 OUT=seq $B -b --python render.py
# 縦長の画面（スマホ）用。道順と画角がちがう → public/atelier/seq-portrait/
ORIENT=portrait MODE=path SRC=atelier.blend FRAMES=72 END=2.4 SAMPLES=96 W=720 H=1440 FOV=52 OUT=seqp $B -b --python render.py
# 左の窓から見える外（サイトでは窓の外の板に貼る）
MODE=window SRC=atelier.blend W=1600 H=1000 OUT=out $B -b --python render.py
# 室内の止まる場所の静止画（確認用）
MODE=stops SRC=atelier.blend OUT=stops $B -b --python render.py
# 室内の光を焼き込む（約 15 分。QUICK=1 で試し焼き）→ glTF に書き出す
$B -b --python bake_interior.py
OUT=out/interior.glb $B -b --python export_interior.py
OUT=out/interior-sm.glb TEXSCALE=0.5 $B -b --python export_interior.py
npx gltf-transform optimize out/interior.glb ../../public/atelier/interior.glb --compress meshopt --texture-compress webp \
  --simplify false --join false --instance false --flatten false
```

連番の PNG は WebP（品質 80 前後）にして `public/atelier/seq/f000.webp`… に置き、枚数と終わりの位置（`END`）を
`src/components/Atelier.astro` の `SEQ` に合わせます。

- 室内の配置は `src/scripts/atelier/scene.ts` と同じ座標で書いています。壁の作品の紙・イーゼルの肖像・筆立てのガラスは
  焼き込まず、サイト側で描きます（作品が増えると紙も増えるため）。
- 焼き込みは写真と同じ見え方（AgX、露出 +0.4）で画像にするので、サイト側は画像を貼るだけです。
