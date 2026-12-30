// オープニングの筆描きアニメーション（Canvas 2D レンダラー）。
// 旧実装では 367 個の SVG <path> と 12 枚の全面 <mask> を HTML に埋め込み、スクロールごとに DOM スタイルを書き換えていたが、
// Path2D と単一の 2D Canvas に置き換えることで以下を実現する:
// - index.html のサイズを約 90% 削減（165KB → 約 16KB）
// - 12 枚の巨大 SVG マスクバッファと数百個の DOM 要素更新を廃止
// - 書き終えた線は別の Canvas に取っておき、毎コマ描くのは「いま書いている途中の線」だけにする
//   （書き進むほど描く量が増えて重くなるのを防ぐ）
// - カメラが引く区間では Canvas を再確保・再描画せず、GPU 合成の CSS transform（translate3d + scale）だけで滑らかに縮小追従する

import { LOGO, LOGO_INK } from '../../data/logo';
import { LOGO_STROKES } from '../../data/logo-strokes';
import type { ScreenRect } from './config';
import { SIGN_BOARD, SIGN_W, boardHalfLength, boardHalfPath } from './sign';

const K = LOGO.w / SIGN_W;
// 看板の板（0.78×0.48m）はロゴ枠（0.64×0.291m = 670×305）より一回り大きいため、余白を含めた座標空間を Canvas に割り当てる
const PAD_X = 82;
const PAD_Y = 108;
const VIEW_W = LOGO.w + PAD_X * 2;
const VIEW_H = LOGO.h + PAD_Y * 2;

// 書く区間（0→1）の時間配分: Kaio's を筆で書く → 細い線を中央から左右へ引く → STUDIO を一文字ずつ浮かび上がらせる
// → 看板の枠（板の縁、続けて表の線）を上の中央から左右へ描く。描き終えたら、カメラが引いて看板だったとわかる
// ロゴができてから看板へ移るまでを空けないよう、枠は STUDIO の途中から描きはじめる
/** Kaio's を書き終えるところ。ここから先は動きが軽いので、3D の準備を並行して進めてよい */
export const SCRIPT_END = 0.69;
const RULE_RANGE = [0.68, 0.78] as const;
const LETTERS_TIMING = [0.73, 0.022, 0.06] as const; // 最初の字の開始・字ごとの遅延・1字の長さ
const BOARD_RANGES = [
  [0.8, 0.94], // 板の縁
  [0.84, 0.98], // 板の表の線
] as const;

/** Canvas の画素数の上限。大きな高精細モニターでも、毎コマの描画を軽く保つ */
const MAX_PIXELS = 8e6;
/** 上へ戻して線を消していくとき、描き直しをまとめる単位（かけらの数） */
const REWIND = 24;

const EMPTY_DASH: number[] = [];
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const smooth = (t: number) => t * t * (3 - 2 * t);
const easeOut = (t: number) => 1 - Math.pow(1 - t, 3);

interface CompiledChunk {
  path: Path2D;
  w: number;
  len: number;
  t: number;
  /** この線が現れる範囲（同じ線のかけらは同じものを指す） */
  region: Path2D;
  /** 書きはじめる時刻（重み t と gap の累計） */
  start: number;
}

interface CompiledBoardLine {
  range: readonly [number, number];
  path: Path2D;
  len: number;
  strokeWidth: number;
  opacity: number;
}

export interface InkRenderer {
  /** 基準となる初期看板サイズ（リサイズ時のみ Canvas 解像度を更新） */
  resize: (baseSignRect: ScreenRect) => void;
  /** 筆の進み具合（0→1）に応じて Canvas を描く（値が変わらなければ何もしない） */
  draw: (progress: number) => void;
  /** 3D の看板枠の画面座標に合わせて GPU transform で重ねる */
  place: (signRect: ScreenRect) => void;
}

export function createInkRenderer(canvas: HTMLCanvasElement): InkRenderer {
  const ctx = canvas.getContext('2d')!;

  // Path2D は初期化時に1度だけ構築してキャッシュする
  const scriptPath = new Path2D(LOGO.script);
  const letterPaths = LOGO.letters.map((l) => new Path2D(l.d));
  // 全部の線のかけらを、書く順に 1 列に並べる（gap は筆を持ち上げて次の線へ移る間）
  const chunks: CompiledChunk[] = [];
  let inkTotal = 0;
  for (const st of LOGO_STROKES) {
    const region = new Path2D(st.region);
    inkTotal += st.gap;
    for (const c of st.chunks) {
      chunks.push({ path: new Path2D(c.d), w: c.w, len: c.len, t: c.t, region, start: inkTotal });
      inkTotal += c.t;
    }
  }

  const boardLines: CompiledBoardLine[] = ([0, SIGN_BOARD.lineInset] as const).map((inset, idx) => {
    // 左右の半周は 1 本の線としてまとめて描く（別々に描くと、上下の中央の重なりだけ濃い点になる）
    const path = new Path2D();
    for (const side of [1, -1] as const) path.addPath(new Path2D(boardHalfPath(LOGO.w / 2, LOGO.h / 2, K, inset, side)));
    return {
      range: BOARD_RANGES[idx],
      path,
      len: boardHalfLength(K, inset),
      strokeWidth: idx === 1 ? SIGN_BOARD.lineWidth * K : 1.6,
      opacity: idx === 1 ? 0.85 : 0.55,
    };
  });

  const { x0, x1, y: ruleY, h: ruleH, peak } = LOGO.rule;
  const ruleOriginX = x0 + (x1 - x0) * peak;
  const ruleGrad = ctx.createLinearGradient(x0, 0, x1, 0);
  ruleGrad.addColorStop(0, 'rgba(20, 17, 15, 0)');
  ruleGrad.addColorStop(peak, LOGO_INK);
  ruleGrad.addColorStop(1, 'rgba(20, 17, 15, 0)');

  let baseBoxW = 0;
  let baseBoxH = 0;
  let dpr = 1;
  let drawnValue = -1;
  let lastPlaceKey = '';
  const dashBuf = [0, 0];

  // 書き終えたかけら（先頭から doneCount 個）を描いておく Canvas
  const done = document.createElement('canvas');
  const doneCtx = done.getContext('2d')!;
  let doneCount = 0;

  /** かけら from〜to を描く。rest は書いた時間の合計で、最後のかけらは途中まで伸ばす */
  const strokeChunks = (c2d: CanvasRenderingContext2D, from: number, to: number, rest: number) => {
    if (from >= to) return;
    c2d.save();
    c2d.clip(scriptPath);
    c2d.strokeStyle = LOGO_INK;
    c2d.lineCap = 'round';
    c2d.lineJoin = 'round';
    let region: Path2D | null = null;
    for (let i = from; i < to; i++) {
      const c = chunks[i];
      if (c.region !== region) {
        if (region) c2d.restore();
        region = c.region;
        c2d.save();
        c2d.clip(region);
      }
      const f = clamp01((rest - c.start) / c.t);
      c2d.lineWidth = c.w;
      if (f >= 1) {
        c2d.setLineDash(EMPTY_DASH);
      } else {
        dashBuf[0] = c.len * f;
        dashBuf[1] = c.len + 10;
        c2d.setLineDash(dashBuf);
      }
      c2d.stroke(c.path);
    }
    c2d.restore();
    c2d.restore();
  };

  /** 書き終えたかけらを count 個ぶんにそろえる。進むときは足りないぶんだけ描き足す */
  const bakeChunks = (count: number) => {
    if (count < doneCount) {
      doneCtx.clearRect(-PAD_X, -PAD_Y, VIEW_W, VIEW_H);
      doneCount = 0;
      count = Math.max(0, count - REWIND);
    }
    strokeChunks(doneCtx, doneCount, count, Infinity);
    doneCount = count;
  };

  const render = (v: number) => {
    if (baseBoxW <= 0 || baseBoxH <= 0) return;
    const sx = (dpr * baseBoxW) / VIEW_W;
    const sy = (dpr * baseBoxH) / VIEW_H;
    ctx.setTransform(sx, 0, 0, sy, sx * PAD_X, sy * PAD_Y);
    ctx.clearRect(-PAD_X, -PAD_Y, VIEW_W, VIEW_H);

    if (v <= 0) return;

    // 1. Kaio's の筆描き（書き終えて settle が1に達したら、単一パスの塗りに切り替えて線の描画を省略）
    const settleAlpha = clamp01((v - SCRIPT_END) / 0.03);
    if (settleAlpha >= 1) {
      ctx.fillStyle = LOGO_INK;
      ctx.fill(scriptPath);
    } else {
      const rest = clamp01(v / SCRIPT_END) * inkTotal;
      let full = Math.min(doneCount, chunks.length);
      while (full > 0 && chunks[full - 1].start + chunks[full - 1].t > rest) full--;
      while (full < chunks.length && chunks[full].start + chunks[full].t <= rest) full++;
      const drawing = full < chunks.length && chunks[full].start < rest ? full + 1 : full;
      bakeChunks(full);
      ctx.save();
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.drawImage(done, 0, 0);
      ctx.restore();
      strokeChunks(ctx, doneCount, drawing, rest);

      if (settleAlpha > 0) {
        ctx.save();
        ctx.globalAlpha = settleAlpha;
        ctx.fillStyle = LOGO_INK;
        ctx.fill(scriptPath);
        ctx.restore();
      }
    }

    // 2. 中央から左右へ伸びる細い線
    const ruleScale = easeOut(clamp01((v - RULE_RANGE[0]) / (RULE_RANGE[1] - RULE_RANGE[0])));
    if (ruleScale > 0) {
      ctx.save();
      ctx.translate(ruleOriginX, 0);
      ctx.scale(ruleScale, 1);
      ctx.translate(-ruleOriginX, 0);
      ctx.fillStyle = ruleGrad;
      ctx.fillRect(x0, ruleY - ruleH / 2, x1 - x0, ruleH);
      ctx.restore();
    }

    // 3. STUDIO の各文字
    ctx.fillStyle = LOGO_INK;
    for (let i = 0; i < letterPaths.length; i++) {
      const f = clamp01((v - LETTERS_TIMING[0] - i * LETTERS_TIMING[1]) / LETTERS_TIMING[2]);
      if (f <= 0) continue;
      const alpha = smooth(f);
      const ty = (1 - easeOut(f)) * 14;
      ctx.save();
      ctx.globalAlpha = alpha;
      if (ty > 0.01) ctx.translate(0, ty);
      ctx.fill(letterPaths[i]);
      ctx.restore();
    }

    // 4. 看板の板の縁と内側の飾り線
    ctx.strokeStyle = LOGO_INK;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (let i = 0; i < boardLines.length; i++) {
      const b = boardLines[i];
      const [start, end] = b.range;
      const bf = smooth(clamp01((v - start) / (end - start)));
      if (bf <= 0) continue;
      ctx.save();
      ctx.globalAlpha = b.opacity;
      ctx.lineWidth = b.strokeWidth;
      if (bf >= 1) {
        ctx.setLineDash(EMPTY_DASH);
      } else {
        dashBuf[0] = b.len * bf;
        dashBuf[1] = b.len + 10;
        ctx.setLineDash(dashBuf);
      }
      ctx.stroke(b.path);
      ctx.restore();
    }
  };

  return {
    resize(baseSignRect: ScreenRect) {
      const nextBoxW = Math.max(1, (VIEW_W / LOGO.w) * baseSignRect.w);
      const nextBoxH = Math.max(1, (VIEW_H / LOGO.h) * baseSignRect.h);
      const nextDpr = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(MAX_PIXELS / (nextBoxW * nextBoxH)));
      const pw = Math.max(1, Math.round(nextBoxW * nextDpr));
      const ph = Math.max(1, Math.round(nextBoxH * nextDpr));
      if (canvas.width === pw && canvas.height === ph && Math.abs(baseBoxW - nextBoxW) < 0.5) return;
      baseBoxW = nextBoxW;
      baseBoxH = nextBoxH;
      dpr = nextDpr;
      canvas.width = pw;
      canvas.height = ph;
      done.width = pw;
      done.height = ph;
      const sx = (dpr * baseBoxW) / VIEW_W;
      const sy = (dpr * baseBoxH) / VIEW_H;
      doneCtx.setTransform(sx, 0, 0, sy, sx * PAD_X, sy * PAD_Y);
      doneCount = 0;
      canvas.style.width = `${baseBoxW.toFixed(2)}px`;
      canvas.style.height = `${baseBoxH.toFixed(2)}px`;
      lastPlaceKey = '';
      if (drawnValue >= 0) render(drawnValue);
    },

    draw(progress: number) {
      const v = Math.round(clamp01(progress) * 20000) / 20000;
      if (v === drawnValue) return;
      drawnValue = v;
      render(v);
    },

    place(r: ScreenRect) {
      if (baseBoxW <= 0 || baseBoxH <= 0) this.resize(r);
      const boxX = r.x - (PAD_X / LOGO.w) * r.w;
      const boxY = r.y - (PAD_Y / LOGO.h) * r.h;
      const scaleX = ((VIEW_W / LOGO.w) * r.w) / baseBoxW;
      const scaleY = ((VIEW_H / LOGO.h) * r.h) / baseBoxH;
      const key = `${boxX.toFixed(2)},${boxY.toFixed(2)},${scaleX.toFixed(5)},${scaleY.toFixed(5)}`;
      if (key === lastPlaceKey) return;
      lastPlaceKey = key;
      canvas.style.transform = `translate3d(${boxX.toFixed(2)}px, ${boxY.toFixed(2)}px, 0) scale(${scaleX.toFixed(5)}, ${scaleY.toFixed(5)})`;
    },
  };
}
