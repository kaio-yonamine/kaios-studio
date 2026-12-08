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
