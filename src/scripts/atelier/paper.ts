// 壁に貼る紙まわり: 少し反った紙の形、下描きの絵、マスキングテープ、紙の影。
// 絵はすべて Canvas 2D でその場に描く（画像の読み込みは増えない）。

import { BufferAttribute, CanvasTexture, PlaneGeometry, SRGBColorSpace } from 'three';

/** 紙の反り: 上はテープで壁に付き、下の両角がわずかに手前へ浮く。u・v は紙の中の位置（-0.5〜0.5、上が +） */
function curl(u: number, v: number) {
  const down = Math.max(0, 0.42 - v);
  const side = Math.abs(u) * 2;
  return 0.011 * down * down * (0.35 + side * side) + 0.0035 * side ** 4 * Math.max(0, down - 0.45);
}

/** 紙 sheet の上の w×h の範囲（中心を y0 だけ上げる）を、紙の反りに沿わせた面 */
export function sheetGeometry(sheet: { w: number; h: number }, w: number, h: number, y0 = 0) {
  const geo = new PlaneGeometry(w, h, 10, 14);
  const pos = geo.getAttribute('position');
  const color = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i) + y0;
    const u = pos.getX(i) / sheet.w;
    const v = y / sheet.h;
    pos.setY(i, y);
    pos.setZ(i, curl(u, v));
    // 反った面の明るさ: 左の机のランプの側へ起きた所は明るく、下へ向いた所は少し暗い
    const e = 0.02;
    const du = (curl(u + e, v) - curl(u - e, v)) / (2 * e * sheet.w);
    const dv = (curl(u, v + e) - curl(u, v - e)) / (2 * e * sheet.h);
    const lit = 1 - du * 1.6 + dv * 1.4 + v * 0.025;
    color.fill(Math.min(1.06, Math.max(0.86, lit)), i * 3, i * 3 + 3);
  }
  geo.setAttribute('color', new BufferAttribute(color, 3));
  return geo;
}

function canvasTex(w: number, h: number, draw: (c: CanvasRenderingContext2D) => void) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  draw(c.getContext('2d')!);
  const t = new CanvasTexture(c);
  t.colorSpace = SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

/** 0〜1 の、毎回同じ並びの乱数 */
function seeded(seed: number) {
  let s = seed;
  return () => {
    s = (s * 16807) % 2147483647;
    return s / 2147483647;
  };
}

/** 次につくるアプリの下描き（鉛筆の画面スケッチ） */
export function drawAppSketch() {
  return canvasTex(660, 920, (ctx) => {
    const r = seeded(4021);
    const j = (a: number) => (r() - 0.5) * 2 * a;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    /** 鉛筆の線: 濃さと太さが揺れる線を、少しずらして重ねる */
    const line = (x0: number, y0: number, x1: number, y1: number, o: { a?: number; w?: number; n?: number } = {}) => {
      const { a = 0.5, w = 2.4, n = 2 } = o;
      const len = Math.hypot(x1 - x0, y1 - y0);
      const steps = Math.max(2, Math.ceil(len / 22));
      for (let k = 0; k < n; k++) {
        const over = Math.min(7, len * 0.05);
        const [dx, dy] = [(x1 - x0) / len, (y1 - y0) / len];
        const [ax, ay] = [x0 - dx * over * r() + j(1.2), y0 - dy * over * r() + j(1.2)];
        const [bx, by] = [x1 + dx * over * r() + j(1.2), y1 + dy * over * r() + j(1.2)];
        const bow = j(Math.min(3, len * 0.012));
        let [px, py] = [ax, ay];
        for (let i = 1; i <= steps; i++) {
          const t = i / steps;
          const b = Math.sin(t * Math.PI) * bow;
          const [x, y] = [ax + (bx - ax) * t - dy * b + j(0.4), ay + (by - ay) * t + dx * b + j(0.4)];
          ctx.strokeStyle = `rgba(52,49,46,${(a * (0.7 + r() * 0.45)).toFixed(3)})`;
          ctx.lineWidth = w * (0.75 + r() * 0.45);
          ctx.beginPath();
          ctx.moveTo(px, py);
          ctx.lineTo(x, y);
          ctx.stroke();
          [px, py] = [x, y];
        }
      }
    };
    const box = (x: number, y: number, w: number, h: number, o = {}) => {
      line(x, y, x + w, y, o);
      line(x + w, y, x + w, y + h, o);
      line(x + w, y + h, x, y + h, o);
      line(x, y + h, x, y, o);
    };
    const hatch = (x: number, y: number, w: number, h: number, gap: number, a = 0.22) => {
      for (let t = gap; t < w + h; t += gap) {
        const [x0, y0] = t < h ? [x, y + t] : [x + t - h, y + h];
        const [x1, y1] = t < w ? [x + t, y] : [x + w, y + t - w];
        line(x0, y0, x1, y1, { a, w: 1.8, n: 1 });
      }
    };
    const ring = (x: number, y: number, rad: number, a = 0.5) => {
      for (let k = 0; k < 2; k++) {
        const s = r() * 6;
        ctx.strokeStyle = `rgba(52,49,46,${a})`;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.ellipse(x + j(1), y + j(1), rad + j(1), rad + j(1), 0, s, s + Math.PI * 2.08);
        ctx.stroke();
      }
    };

    // 画面の枠（構図の補助線を少しはみ出して残す）
    line(96, 60, 96, 860, { a: 0.13, w: 1.5, n: 1 });
    line(504, 60, 504, 860, { a: 0.13, w: 1.5, n: 1 });
    box(110, 84, 380, 752, { a: 0.62, w: 3, n: 3 });
    // 上の帯と見出し
    line(110, 158, 490, 158, { a: 0.45 });
    ring(146, 121, 15);
    line(178, 113, 300, 113, { a: 0.6, w: 4 });
    line(178, 131, 256, 131, { a: 0.35 });
    ring(456, 121, 13, 0.35);
    // 大きな絵
    box(136, 184, 328, 206);
    line(136, 390, 252, 276, { a: 0.4 });
    line(252, 276, 326, 348, { a: 0.4 });
    line(326, 348, 372, 308, { a: 0.4 });
    line(372, 308, 464, 390, { a: 0.4 });
    ring(406, 236, 22, 0.4);
    hatch(196, 330, 116, 58, 11, 0.2);
    // 一覧
    for (let i = 0; i < 3; i++) {
      const y = 424 + i * 92;
      box(136, y, 62, 62, { a: 0.45 });
      if (i === 0) {
        line(148, y + 32, 162, y + 47, { a: 0.7, w: 3.6 });
        line(162, y + 47, 188, y + 14, { a: 0.7, w: 3.6 });
      }
      line(220, y + 17, 380 + j(30), y + 17, { a: 0.55, w: 3.4 });
      line(220, y + 42, 440 + j(18), y + 42, { a: 0.28 });
    }
    // ボタン
    box(136, 738, 328, 66, { a: 0.6, w: 2.8 });
    hatch(136, 738, 328, 66, 12, 0.3);
    // 横に書き込んだ矢印とメモ
    line(596, 452, 520, 452, { a: 0.5 });
    line(520, 452, 537, 440, { a: 0.5 });
    line(520, 452, 537, 465, { a: 0.5 });
    for (let i = 0; i < 3; i++) line(530, 492 + i * 20, 612 - i * 13, 490 + i * 20, { a: 0.3, w: 2 });
  });
}

/** 両端を手でちぎった、和紙のマスキングテープ（白で描き、色は材質で付ける） */
export function makeTapeTexture() {
  return canvasTex(256, 76, (ctx) => {
    const r = seeded(77);
    ctx.fillStyle = 'rgba(255,255,255,0.86)';
    ctx.beginPath();
    ctx.moveTo(10, 3);
    ctx.lineTo(246, 3);
    for (let y = 3; y <= 73; y += 5) ctx.lineTo(243 + r() * 11, y);
    ctx.lineTo(10, 73);
    for (let y = 73; y >= 3; y -= 5) ctx.lineTo(3 + r() * 11, y);
    ctx.closePath();
    ctx.fill();
    // 和紙の繊維
    ctx.globalCompositeOperation = 'source-atop';
    for (let i = 0; i < 90; i++) {
      const [x, y] = [r() * 256, r() * 76];
      ctx.strokeStyle = r() > 0.5 ? 'rgba(255,255,255,0.35)' : 'rgba(120,105,90,0.13)';
      ctx.lineWidth = 0.8 + r();
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.quadraticCurveTo(x + 14, y + (r() - 0.5) * 16, x + 20 + r() * 26, y + (r() - 0.5) * 14);
      ctx.stroke();
    }
  });
}

/**
 * 紙の下に落ちる、ぼかした影（紙の 1.3×1.22 倍の大きさ。下の両角ほど濃く広い）。
 * Safari は Canvas の filter: blur に対応していないので、ぼけた形を式で直接描く
 */
export function makeShadowTexture() {
  const [W, H] = [128, 168];
  return canvasTex(W, H, (ctx) => {
    const img = ctx.createImageData(W, H);
    const ss = (a: number, b: number, x: number) => {
      const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
      return t * t * (3 - 2 * t);
    };
    for (let y = 0; y < H; y++)
      for (let x = 0; x < W; x++) {
        const u = Math.abs((x + 0.5) / W - 0.5) * 1.3; // 紙の端が 0.5
        const v = ((y + 0.5) / H - 0.5) * 1.22; // 下が +
        const low = ss(-0.3, 0.5, v);
        const soft = 0.035 + 0.075 * low;
        const a =
          (1 - ss(0.5 - soft, 0.5 + soft, u)) * (1 - ss(0.5 - soft, 0.5 + soft * 0.9, Math.abs(v))) * (0.3 + 0.2 * low);
        const p = (y * W + x) * 4;
        img.data.set([58, 40, 24, Math.round(a * 255)], p);
      }
    ctx.putImageData(img, 0, 0);
  });
}
