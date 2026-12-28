// 書き出した glTF（exterior*.glb・interior*.glb）を仕上げる。Blender で焼き直さずに、画像の荒れを直して軽くする。
//   node polish.mjs <書き出した glb のフォルダ> <出力フォルダ> [名前...]（一度通した glb は通さない）
// やること:
//  1. 焼き込み画像の使っていない所（黒）を、隣の色で埋める。縮小表示のとき黒がにじんで縁が暗くなるのを防ぐ
//     法線（nrm_*）と粗さ・金属度（orm_*）の画像にも、この穴埋めだけを行う（ぼかしは掛けない）
//  2. 室内の漆喰壁と天井（in_Walls）は、圧縮で出たむら（四角い模様）をならす。漆喰の細かい凹凸はサイト側（surface.ts）で足す
//  3. 葉の画像の透けた所を隣の色で埋めて縁の筋をなくし、透け（アルファ）を軽く圧縮し直す
//  4. 草花と庭の細かい形を間引く（スマホ用 -sm は多めに）
// 必要なもの: npm i @gltf-transform/core@4 @gltf-transform/extensions@4 @gltf-transform/functions@4 meshoptimizer sharp
import fs from 'node:fs';
import path from 'node:path';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshoptCompression, EXTTextureWebP, KHRMeshQuantization } from '@gltf-transform/extensions';
import { prune, reorder, simplifyPrimitive, weldPrimitive } from '@gltf-transform/functions';
import { MeshoptDecoder, MeshoptEncoder, MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';

const [inDir, outDir, ...only] = process.argv.slice(2);
if (!inDir || !outDir) throw new Error('usage: node polish.mjs <in> <out> [name...]');
await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready, MeshoptSimplifier.ready]);
const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ 'meshopt.decoder': MeshoptDecoder, 'meshopt.encoder': MeshoptEncoder });

/** 画像の質（既定 84）。面の広い背景と、近くで見るものは高めにする */
const QUALITY = { backdrop: 77, ground_a: 72, ext_Front: 89, ext_Plants_Border_rgba: 66, ext_Plants_Hero_rgba: 58, ext_Plants_Shrubs_rgba: 74, in_Walls: 95, in_Floor: 85, in_Rug: 82, in_Window: 88, in_Mail: 88, in_Statue: 82, in_Wainscot: 87 };
/** 縮める画像の大きさ。表示メモリ（幅×高さ×4×1.33）の合計を PC 1,100MB・スマホ 300MB に収める。
 * 4096px は、床・壁・机・腰板・建物の正面・屋根・背景だけに使う。スマホ用はこの半分 */
const MAX_SIZE = {
  ext_Plants_Border_rgba: 2048, ext_Plants_Shrubs_rgba: 1536, ext_Plants_Hero_rgba: 2560, ground_a: 2560,
  ext_Yard: 2560, ext_Rest: 2048, ext_Door: 1536, ext_Sign: 1024,
  bb_src_tree_small_02_0: 1024, bb_src_pine_tree_01_1: 768, bb_src_pine_tree_01_2: 684, bb_src_fir_tree_01_1: 628, bb_src_fir_tree_01_2: 684,
  in_Walls: 3072, in_Wainscot: 3072, in_Rug: 2048, in_Chair: 2048, in_Easel: 2048, in_Furniture: 2048, in_Mail: 2048, in_Pens: 2560, in_Statue: 2560, in_Window: 2048,
  in_Lamp: 1536, in_Tray: 1024, in_Props: 1024,
  nrm_Floor: 2048, orm_Floor: 1024, nrm_Table: 1024, orm_Table: 1024, nrm_Wainscot: 1024, orm_Wainscot: 1024,
  nrm_Mail: 1024, orm_Mail: 1024, nrm_Pens: 512, orm_Pens: 512, nrm_Lamp: 512, orm_Lamp: 512,
};
/** スマホ縦の画面では、下の 1/3 が石の小道と芝になる。ここだけ半分より大きく残す */
const MAX_SIZE_SM = { ext_Yard: 2048, ground_a: 1792 };
/** 残す三角形の割合（PC 用・スマホ用） */
const KEEP = { In_Statue: 0.80, In_Pens: 0.62, Plants_Border: 0.42, Plants_Shrubs: 0.75, Plants_Hero: 0.76, Yard: 0.41 };
const KEEP_SM = { Plants_Border: 0.27, Plants_Shrubs: 0.42, Plants_Hero: 0.52, Yard: 0.42, In_Statue: 0.55, In_Pens: 0.45 };
/** 座標を丸める目盛り（m）。全部品で共通の目盛りなので、部品どうしの継ぎ目はずれない */
const GRID = (name) => (name === 'In_Statue' ? 2 ** -14 : name.startsWith('In_') ? 2 ** -15 : name.startsWith('Plants_') ? 2 ** -11 : 2 ** -13);
const ROOM = { x0: -2.6, x1: 2.7, z0: -2, z1: 2.6, h: 3.0 };

/** 三角形を UV の上に塗って、画像の使っている所を調べる */
function rasterize(cover, N, tris) {
  for (const [ax, ay, bx, by, cx, cy] of tris) {
    const area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
    if (!area) continue;
    const s = Math.sign(area);
    const x0 = Math.max(0, Math.floor(Math.min(ax, bx, cx) - 0.5));
    const x1 = Math.min(N - 1, Math.ceil(Math.max(ax, bx, cx)));
    const y0 = Math.max(0, Math.floor(Math.min(ay, by, cy) - 0.5));
    const y1 = Math.min(N - 1, Math.ceil(Math.max(ay, by, cy)));
    // 画素に少しでも掛かれば塗る（細い部分を取りこぼさない）
    const slack = (dx, dy) => (Math.abs(dx) + Math.abs(dy)) * 0.5;
    const e = [slack(bx - ax, by - ay), slack(cx - bx, cy - by), slack(ax - cx, ay - cy)];
    for (let y = y0; y <= y1; y++) {
      const py = y + 0.5;
      for (let x = x0; x <= x1; x++) {
        const px = x + 0.5;
        if (((bx - ax) * (py - ay) - (by - ay) * (px - ax)) * s < -e[0]) continue;
        if (((cx - bx) * (py - by) - (cy - by) * (px - bx)) * s < -e[1]) continue;
        if (((ax - cx) * (py - cy) - (ay - cy) * (px - cx)) * s < -e[2]) continue;
        cover[y * N + x] = 1;
      }
    }
  }
}

/** 使っていない所を、縮小した画像から順に埋める */
function fillEmpty(rgb, cover, N) {
  const levels = [];
  let n = N;
  let prev = null;
  while (n > 1) {
    const h = n >> 1;
    const c = new Float32Array(h * h * 3);
    const w = new Float32Array(h * h);
    for (let y = 0; y < h; y++)
      for (let x = 0; x < h; x++) {
        let r = 0, g = 0, b = 0, k = 0;
        for (let j = 0; j < 2; j++)
          for (let i = 0; i < 2; i++) {
            const p = (y * 2 + j) * n + x * 2 + i;
            const wt = prev ? prev.w[p] : cover[p];
            if (!wt) continue;
            const s = prev ? prev.c : rgb;
            r += s[p * 3] * wt; g += s[p * 3 + 1] * wt; b += s[p * 3 + 2] * wt; k += wt;
          }
        const q = y * h + x;
        if (k) { c[q * 3] = r / k; c[q * 3 + 1] = g / k; c[q * 3 + 2] = b / k; w[q] = Math.min(1, k); }
      }
    prev = { c, w, n: h };
    levels.push(prev);
    n = h;
  }
  for (let l = levels.length - 2; l >= 0; l--) {
    const { c, w, n: h } = levels[l];
    const up = levels[l + 1];
    for (let y = 0; y < h; y++)
      for (let x = 0; x < h; x++) {
        const q = y * h + x;
        if (w[q]) continue;
        const u = (y >> 1) * up.n + (x >> 1);
        for (let k = 0; k < 3; k++) c[q * 3 + k] = up.c[u * 3 + k];
      }
  }
  const l0 = levels[0];
  for (let p = 0; p < N * N; p++) {
    if (cover[p]) continue;
    const u = ((p / N) >> 1) * l0.n + ((p % N) >> 1);
    for (let k = 0; k < 3; k++) rgb[p * 3 + k] = l0.c[u * 3 + k];
  }
}

/** mask の中だけをぼかす（外の色は混ぜない） */
function blurInside(rgb, mask, N, sigma) {
  const R = Math.ceil(sigma * 2.5);
  const k = Array.from({ length: R * 2 + 1 }, (_, i) => Math.exp(-((i - R) ** 2) / (2 * sigma * sigma)));
  const src = new Float32Array(N * N * 4);
  for (let p = 0; p < N * N; p++)
    if (mask[p]) { src[p * 4] = rgb[p * 3]; src[p * 4 + 1] = rgb[p * 3 + 1]; src[p * 4 + 2] = rgb[p * 3 + 2]; src[p * 4 + 3] = 1; }
  const pass = (a, step) => {
    const o = new Float32Array(a.length);
    for (let y = 0; y < N; y++)
      for (let x = 0; x < N; x++) {
        const p = y * N + x;
        if (!mask[p]) continue;
        const at = step === 1 ? x : y;
        let r = 0, g = 0, b = 0, w = 0;
        for (let i = -R; i <= R; i++) {
          if (at + i < 0 || at + i >= N) continue;
          const q = (p + i * step) * 4;
          const kk = k[i + R];
          r += a[q] * kk; g += a[q + 1] * kk; b += a[q + 2] * kk; w += a[q + 3] * kk;
        }
        o[p * 4] = r; o[p * 4 + 1] = g; o[p * 4 + 2] = b; o[p * 4 + 3] = w;
      }
    return o;
  };
  const out = pass(pass(src, 1), N);
  for (let p = 0; p < N * N; p++) {
    if (!mask[p]) continue;
    const w = out[p * 4 + 3];
    // 8bit の段差が帯に見えないよう、丸める前に細かいばらつきを足す
    for (let i = 0; i < 3; i++) rgb[p * 3 + i] = out[p * 4 + i] / w + Math.random();
  }
}

function erode(mask, N) {
  const o = new Uint8Array(mask.length);
  for (let y = 1; y < N - 1; y++)
    for (let x = 1; x < N - 1; x++) {
      const p = y * N + x;
      o[p] = mask[p] & mask[p - 1] & mask[p + 1] & mask[p - N] & mask[p + N];
    }
  return o;
}

/** 三角形ごとの UV（画素）と、漆喰の壁・天井の面かどうか */
function triangles(node, N) {
  const all = [];
  const plaster = [];
  const m = node.getWorldMatrix();
  for (const prim of node.getMesh().listPrimitives()) {
    const pos = prim.getAttribute('POSITION');
    const uv = prim.getAttribute('TEXCOORD_0');
    const idx = prim.getIndices().getArray();
    const world = (i) => {
      const [x, y, z] = pos.getElement(i, []);
      return [0, 1, 2].map((r) => m[r] * x + m[4 + r] * y + m[8 + r] * z + m[12 + r]);
    };
    for (let i = 0; i < idx.length; i += 3) {
      const t = [];
      for (let j = 0; j < 3; j++) {
        const e = uv.getElement(idx[i + j], []);
        t.push(e[0] * N, e[1] * N);
      }
      all.push(t);
      const w = [0, 1, 2].map((j) => world(idx[i + j]));
      const on = (axis, v) => w.every((q) => Math.abs(q[axis] - v) < 0.012);
      if (on(0, ROOM.x0) || on(0, ROOM.x1) || on(2, ROOM.z0) || on(2, ROOM.z1) || on(1, ROOM.h)) plaster.push(t);
    }
  }
  return { all, plaster };
}

for (const f of only.length ? only : ['exterior', 'exterior-sm', 'interior', 'interior-sm']) {
  const doc = await io.read(path.join(inDir, `${f}.glb`));
  const small = f.endsWith('-sm');
  const root = doc.getRoot();

  for (const tex of root.listTextures()) {
    const name = tex.getName();
    const before = tex.getImage();
    const { data, info } = await sharp(before).raw().toBuffer({ resolveWithObject: true });
    const N = info.width;
    const isData = /^(nrm|orm)_/.test(name);
    const quality = isData ? 88 : (QUALITY[name] ?? 84) - (small && name !== 'in_Walls' ? 6 : 0); // 白い漆喰は、圧縮の四角いむらが目立つので下げない
    let out;
    if (info.channels === 4) {
      // 葉の透けた所の色も隣の葉の色で埋める（縁に白や黒の筋が出ないように）
      const H = info.height;
      const size = Math.max(2 ** Math.ceil(Math.log2(Math.max(N, H))), 2);
      const rgb = new Uint8Array(size * size * 3);
      const solid = new Uint8Array(size * size);
      const alpha = Buffer.alloc(N * H);
      for (let y = 0; y < H; y++)
        for (let x = 0; x < N; x++) {
          const [p, q] = [(y * N + x) * 4, y * size + x];
          rgb.set(data.subarray(p, p + 3), q * 3);
          alpha[y * N + x] = data[p + 3];
          // 地面は縁がなだらかに透けるので、完全に透けた所だけ埋める
          solid[q] = data[p + 3] > (name === 'ground_a' ? 8 : 200) ? 1 : 0;
        }
      fillEmpty(rgb, solid, size);
      const w = Math.min(N, small ? (MAX_SIZE_SM[name] ?? (MAX_SIZE[name] ?? N * 2) / 2) : (MAX_SIZE[name] ?? N));
      const color = await sharp(rgb, { raw: { width: size, height: size, channels: 3 } })
        .extract({ left: 0, top: 0, width: N, height: H }).png({ compressionLevel: 1 }).toBuffer();
      const a = await sharp(alpha, { raw: { width: N, height: H, channels: 1 } }).resize({ width: w }).toColourspace('b-w').raw().toBuffer();
      const c = await sharp(color).resize({ width: w }).raw().toBuffer({ resolveWithObject: true });
      out = await sharp(c.data, { raw: c.info })
        .joinChannel(a, { raw: { width: c.info.width, height: c.info.height, channels: 1 } })
        .webp({ quality: small ? 69 : quality, alphaQuality: small ? 50 : 60, effort: 5, exact: true }).toBuffer();
    } else if (name === 'backdrop') {
      // 書き出しを PNG（劣化なし）にしたときは、ここで初めて WebP にする
      out = tex.getMimeType() === 'image/webp' ? before : await sharp(before).webp({ quality: small ? 74 : quality, effort: 6 }).toBuffer();
    } else {
      const nodes = root.listNodes().filter((n) =>
        n.getMesh()?.listPrimitives().some((p) => {
          const m = p.getMaterial();
          return m && [m.getBaseColorTexture(), m.getNormalTexture(), m.getMetallicRoughnessTexture()].includes(tex);
        }));
      const cover = new Uint8Array(N * N);
      const wall = new Uint8Array(N * N);
      for (const n of nodes) {
        const t = triangles(n, N);
        rasterize(cover, N, t.all);
        if (name === 'in_Walls') rasterize(wall, N, t.plaster);
      }
      // ぼかすのは、圧縮済みの画像のむらを消すときだけ。劣化なしの PNG では、こて跡が消えてしまうので掛けない
      if (name === 'in_Walls' && tex.getMimeType() === 'image/webp') {
        // 壁の縁の画素には、圧縮で隣の黒が混ざっている。縁を除いてぼかし、縁は内側の色で埋め直す
        // 腰板や郵便受けの裏に隠れた真っ暗な画素も除く（ぼかすと、まわりの壁へ黒くにじむため）
        const lit = new Uint8Array(N * N);
        for (let p = 0; p < N * N; p++) lit[p] = wall[p] && data[p * 3] + data[p * 3 + 1] + data[p * 3 + 2] > 135 ? 1 : 0;
        const core = erode(erode(lit, N), N);
        blurInside(data, core, N, N / 640);
        // 縁は壁の内側の色だけから埋める（隣にある真っ暗な部品の色を混ぜない）
        const inner = new Uint8Array(data);
        fillEmpty(inner, core, N);
        for (let p = 0; p < N * N; p++)
          if (wall[p] && !core[p]) for (let k = 0; k < 3; k++) data[p * 3 + k] = inner[p * 3 + k];
      }
      fillEmpty(data, cover, N);
      const w = Math.min(N, small ? (MAX_SIZE_SM[name] ?? (MAX_SIZE[name] ?? N * 2) / 2) : (MAX_SIZE[name] ?? N));
      out = await sharp(data, { raw: info }).resize({ width: w }).webp({ quality, smartSubsample: true, effort: 6 }).toBuffer();
    }
    if (info.channels === 4 || out.length < before.length || isData || name.startsWith('in_')) tex.setImage(out).setMimeType('image/webp');
    console.log(f, name, `${before.length >> 10}KB → ${tex.getImage().length >> 10}KB`);
  }

  for (const n of root.listNodes()) {
    const ratio = (small ? KEEP_SM : KEEP)[n.getName()];
    if (!ratio) continue;
    for (const p of n.getMesh().listPrimitives()) {
      const a = p.getIndices().getCount() / 3;
      weldPrimitive(p);
      simplifyPrimitive(p, { simplifier: MeshoptSimplifier, ratio, error: small ? 0.002 : 0.001 });
      console.log(f, n.getName(), `${a} → ${p.getIndices().getCount() / 3} tris`);
    }
  }

  // 座標は小数のまま、共通の目盛りへ 1 回だけ丸める（部品ごとの整数化は、細い部品が崩れたり継ぎ目に筋が出たりする）。
  // UV は 16bit の整数にする（4096px の画像で 1/16 画素の細かさ）
  let short = false;
  for (const n of root.listNodes()) {
    if (!n.getMesh()) continue;
    const grid = 2 ** Math.round(Math.log2(GRID(n.getName()) / Math.max(...n.getWorldScale())));
    for (const p of n.getMesh().listPrimitives()) {
      const pos = p.getAttribute('POSITION');
      const a = pos.getArray();
      if (a instanceof Float32Array) pos.setArray(a.map((v) => Math.round(v / grid) * grid));
      const uv = p.getAttribute('TEXCOORD_0');
      const u = uv?.getArray();
      if (u instanceof Float32Array && u.every((v) => v >= -1e-4 && v <= 1.0001)) {
        uv.setArray(Uint16Array.from(u, (v) => Math.round(Math.min(1, Math.max(0, v)) * 65535))).setNormalized(true);
        short = true;
      }
    }
  }
  if (short) doc.createExtension(KHRMeshQuantization).setRequired(true);
  doc.createExtension(EXTTextureWebP).setRequired(true);
  await doc.transform(prune(), reorder({ encoder: MeshoptEncoder, target: 'size' }));
  doc.createExtension(EXTMeshoptCompression).setRequired(true)
    .setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.QUANTIZE });
  fs.mkdirSync(outDir, { recursive: true });
  const dst = path.join(outDir, `${f}.glb`);
  await io.write(dst, doc);
  console.log(f, `${fs.statSync(path.join(inDir, `${f}.glb`)).size >> 10}KB → ${fs.statSync(dst).size >> 10}KB`);
}
