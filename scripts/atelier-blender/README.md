# アトリエ外観（Blender）

トップページのアトリエ（外観と室内）を作るスクリプトです。
光と影は Cycles で画像に焼き込み、サイト側は照明の計算をせずに画像を貼るだけにしています。
いまの外観・室内は下の「写真風の外観と室内」の手順で作ります。すぐ下の手順は、その土台になる形（`model.py`）と、
以前の絵のような外観（`bake.py`・`export.py`）の作り方です。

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
- 外観で書き出すまとまりは `Front`（正面）、`Rest`（側面・屋根）、`Door`（扉。原点は蝶番）、`Ground`（地面）。
  写真風の外観ではさらに `Plants`（鉢植えと花）、`Backdrop`（背景）、`Tree00`…（木の板）。サイト側は名前で扱う。
- 土台は室内の床にかからないよう、内側をくり抜いている（床と重なると黒くちらつく）。

## 写真風の外観と室内（Mac の Blender で描く）

外観も部屋の中も、光を焼き込んだ glTF をサイトの 3D でその場に描きます（外 `public/atelier/exterior*.glb`、
中 `public/atelier/interior*.glb`。どちらも PC 用とスマホ用 `-sm`）。外から扉をくぐって部屋まで、同じ 3D の中を歩きます。
外観は `exterior_web.py` が写真風の外観から作ります。建物・扉・鉢植えと花は形のまま焼き込み、地面は真上から描いた画像、
遠くの空と森は家の手前からぐるりと撮った背景（円筒と地面に貼る）、建物の近くの木は正面から描いた立て板にします（木や草をそのまま入れると重いため）。
質感・空・家具などは [Poly Haven](https://polyhaven.com/)（CC0）の素材で、`~/開発/atelier-assets/ph` に置きます
（`hdri/`・`tex/<名前>/`・`models/<名前>/`。場所は環境変数 `ASSETS` で変えられます）。

Blender はアプリに入っているものをそのまま使います（`B=/Applications/Blender.app/Contents/MacOS/Blender`）。
Mac では Metal（GPU）で描きます。

作業フォルダは環境変数 `WORK`（既定は `/tmp/blend`）で変えられます。`/tmp` は再起動で消えるので、別の場所をすすめます。
スクリプトはコピーせず、そのまま実行できます。室内と外観を並行して作るときは `WORK` を分けてください。

```sh
export WORK=~/開発/atelier-work/blend SC=$PWD/scripts/atelier-blender && mkdir -p $WORK/out
$B -b --python $SC/cottage.py           # 外観（小屋・植え込み・石畳・木）→ photo.blend
$B -b --python $SC/interior.py          # 室内 → atelier.blend
# 外観（地面・背景・木の板 → 建物と草花の焼き込み → 書き出し。M5 の Mac で約 40 分）
STEP=renders $B -b --python $SC/exterior_web.py   # QUICK=1 で試し
STEP=bake $B -b --python $SC/exterior_web.py      # ONLY_GROUPS=Yard,Door で一部だけ、SPP=40 で試し
STEP=export IMGFMT=AUTO OUT=$WORK/out/exterior.glb $B -b --python $SC/exterior_web.py
STEP=export IMGFMT=AUTO OUT=$WORK/out/exterior-sm.glb TEXSCALE=0.5 $B -b --python $SC/exterior_web.py
# 室内（512 サンプルで約 3 時間。SAMPLES=32 QUICK=1 で試し）
$B -b --python $SC/bake_interior.py
IMGFMT=AUTO OUT=$WORK/out/interior.glb $B -b --python $SC/export_interior.py
IMGFMT=AUTO OUT=$WORK/out/interior-sm.glb TEXSCALE=0.5 $B -b --python $SC/export_interior.py
# 左の窓から見える外（サイトでは窓の外の板に貼る）
MODE=window SRC=$WORK/atelier.blend W=1600 H=1000 OUT=$WORK/out $B -b --python $SC/render.py
```

- `IMGFMT=AUTO` は画像を PNG のまま書き出します。圧縮は下の `polish.mjs` で 1 回だけ掛けます（`gltf-transform optimize` は通しません）。
- 室内は `In_Floor`・`In_Walls`・`In_Window`・`In_Rug`・`In_Wainscot`・`In_Table`・`In_Furniture`・`In_Pens`・`In_Easel`・`In_Mail`・`In_Statue`・`In_Chair`・`In_Lamp`・`In_Tray` に分けて焼きます。
- 床・郵便受け・ランプ・筆立て・机・腰板には、光の画像のほかに法線と粗さ・金属の画像が付きます。
  `normalTexture` は接空間ではなくワールド法線（three.js の Y 上向き、`xyz * 0.5 + 0.5`）、`metallicRoughnessTexture` は G が粗さ、B が金属です。
  床・机・腰板の光の画像にはつやが入っていないので、サイト側で足します。
- 外観の `Glass` は窓ガラスだけの形です（素材なし、外向きの法線）。ガラスの奥は暗い室内を焼いてあります。
- 花壇に潜る面を作ると真っ黒に焼けて抜けに見えます。庭の形を変えるときは `cottage.py` の `buried()` で外してください。

- 看板の文字（ロゴ）は焼き込まず、`scripts/logo/build.py` が作る `src/data/logo.ts`・`logo-strokes.ts`
  （ロゴの形と、Kaio's を筆で書く順）をサイトで描きます。オープニングでは同じ形を白い画面に一画ずつ書き、カメラが引くと看板の文字に重なります。
- 室内の配置は `src/scripts/atelier/scene.ts` と同じ座標で書いています。壁の作品の紙・イーゼルの肖像・筆立てのガラスは
  焼き込まず、サイト側で描きます（作品が増えると紙も増えるため）。
- 室内の雰囲気は `interior.py` の `STYLE` で切り替えます。既定の `antique` は生成りの漆喰・くすんだ緑の壁・濃い古材の床・腰板・えんじのラグ・真鍮・暖かい灯り、`STYLE=nordic` は以前の北欧風（白と明るい木）です。腰板は `bake_interior.py` の `Wainscot` グループで焼きます。
- 焼き込みは写真と同じ見え方（AgX、露出 +0.4）で画像にするので、サイト側は画像を貼るだけです。

## 仕上げ（焼き直しなしの画像の手直しと軽量化）

書き出して圧縮した glTF は、最後に `polish.mjs` を通してから `public/atelier/` へ置きます。
使っていない画素を埋め、画像を WebP に、草花と庭の細かい形を間引き、座標を全部品で共通の目盛りへ 1 回だけ丸めます
（PC 用: 外観 140MB → 13.9MB・室内 156MB → 9.0MB、スマホ用: 外観 6.5MB・室内 3.6MB）。
法線と粗さの画像（`nrm_*`・`orm_*`）は色を変えず、弱めに圧縮します。
**一度通した glb をもう一度通さないでください**（画像が二重に圧縮されて荒れます）。元の glb は Blender から書き出したものを使います。

```sh
mkdir -p ~/開発/atelier-work/polish && cp scripts/atelier-blender/polish.mjs $_ && cd $_ && npm init -y
npm i @gltf-transform/core@4 @gltf-transform/extensions@4 @gltf-transform/functions@4 meshoptimizer sharp
node polish.mjs <書き出した glb のフォルダ> <出力先>
```

- 近くで見たときの細かい質感（漆喰のこて跡・木目・芝のむら）は `src/scripts/atelier/surface.ts` が画面上で足します。
  使う画像 `public/atelier/surface.webp` は `python surface_tile.py <出力>` で作ります（numpy と Pillow）。
- 芝生は `src/scripts/atelier/grass.ts` が 1 本ずつ生やします。生やす場所 `public/atelier/grass-mask.png` は、
  地面の画像 `ground_a` から `python grass_mask.py <ground_a> <出力>` で作ります。庭の形を変えたら作り直してください。
- 仕上げの最後に `python3 scripts/atelier-blender/fill_hidden.py` を実行します。壁と窓枠の画像で、ほかの部品に隠れて黒く焼けた所を近くの色で塗り、部屋の角に出る黒い点線を防ぎます（glb の画像だけを入れ替え、頂点は再圧縮しません）。
- `In_Furniture`・`In_Easel`・`Rest` の画像は、PC の表示メモリを抑えるため 2048px にしています。
