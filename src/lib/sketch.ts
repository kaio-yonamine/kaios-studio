// Works の「スケッチから完成へ」演出で使う、手描き風のラフ画（鉛筆の線）と筆の通り道をビルド時に作る。
// 画面写真と同じ座標（幅390×高さ664）で、画面の部品を大まかな形で指定する。

export type SketchShape =
  | { t: 'r'; x: number; y: number; w: number; h: number; r?: number } // 角丸の四角（ボタン・カード・入力欄）
  | { t: 'c'; cx: number; cy: number; r: number } // 丸（アイコン）
  | { t: 'l'; x: number; y: number; w: number } // 文字の行（手書きの波線）
  | { t: 'd'; x1: number; y1: number; x2: number; y2: number }; // 直線（区切り線）

export const SHOT_W = 390;
export const SHOT_H = 664;

// 毎回同じ線になるよう、乱数は図ごとに固定のシードで作る
function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const f = (n: number) => Math.round(n * 10) / 10;

function polyline(points: [number, number][]) {
  return points.map(([x, y], i) => `${i ? 'L' : 'M'}${f(x)} ${f(y)}`).join('');
}

// 角丸の四角の外周を一定間隔でたどる（左上の少し右から時計回り）
function roundedRectPoints(x: number, y: number, w: number, h: number, r: number, step = 10) {
  r = Math.min(r, w / 2, h / 2);
  const pts: [number, number][] = [];
  const seg = (x1: number, y1: number, x2: number, y2: number) => {
    const n = Math.max(1, Math.round(Math.hypot(x2 - x1, y2 - y1) / step));
    for (let i = 0; i < n; i++) pts.push([x1 + ((x2 - x1) * i) / n, y1 + ((y2 - y1) * i) / n]);
  };
  const arc = (cx: number, cy: number, a0: number) => {
    const n = Math.max(2, Math.round((r * Math.PI) / 2 / step));
    for (let i = 0; i < n; i++) {
      const a = a0 + ((Math.PI / 2) * i) / n;
      pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]);
    }
  };
  seg(x + r, y, x + w - r, y);
  arc(x + w - r, y + r, -Math.PI / 2);
  seg(x + w, y + r, x + w, y + h - r);
  arc(x + w - r, y + h - r, 0);
  seg(x + w - r, y + h, x + r, y + h);
  arc(x + r, y + h - r, Math.PI / 2);
  seg(x, y + h - r, x, y + r);
  arc(x + r, y + r, Math.PI);
  return pts;
}

// 鉛筆の線: 少し揺らし、描き終わりは描き始めを少し通り過ぎる。もう一度なぞった薄い線も重ねる
export function sketchPaths(shapes: SketchShape[], seed = 1): { d: string; light?: boolean }[] {
  const rand = rng(seed);
  const jitter = (amp: number) => (rand() - 0.5) * 2 * amp;
  const out: { d: string; light?: boolean }[] = [];

  const closed = (pts: [number, number][], amp: number) => {
    const start = Math.floor(rand() * pts.length);
    const loop = [...pts.slice(start), ...pts.slice(0, start)];
    const over = Math.max(2, Math.round(loop.length * 0.08));
    const main = [...loop, ...loop.slice(0, over)].map(([x, y]): [number, number] => [x + jitter(amp), y + jitter(amp)]);
    out.push({ d: polyline(main) });
    const dx = jitter(1.4);
    const dy = jitter(1.4);
    const second = loop
      .slice(0, Math.round(loop.length * (0.55 + rand() * 0.35)))
      .map(([x, y]): [number, number] => [x + dx + jitter(amp), y + dy + jitter(amp)]);
    out.push({ d: polyline(second), light: true });
  };

  for (const s of shapes) {
    if (s.t === 'r') {
      closed(roundedRectPoints(s.x, s.y, s.w, s.h, s.r ?? 6), 0.7);
    } else if (s.t === 'c') {
      const n = Math.max(10, Math.round(s.r * 1.4));
      const pts: [number, number][] = [];
      for (let i = 0; i < n; i++) {
        const a = (i / n) * Math.PI * 2;
        pts.push([s.cx + Math.cos(a) * s.r, s.cy + Math.sin(a) * s.r]);
      }
      closed(pts, 0.6);
    } else if (s.t === 'l') {
      // 文字の行は、細かく上下する手書きの波線で表す
      const pts: [number, number][] = [];
      const n = Math.max(3, Math.round(s.w / 5));
      const phase = rand() * 6;
      for (let i = 0; i <= n; i++) {
        const x = s.x + (s.w * i) / n;
        pts.push([x, s.y + Math.sin(phase + i * 1.9) * 2.2 + jitter(0.8)]);
      }
      out.push({ d: polyline(pts) });
    } else {
      const n = Math.max(2, Math.round(Math.hypot(s.x2 - s.x1, s.y2 - s.y1) / 12));
      const pts: [number, number][] = [];
      for (let i = 0; i <= n; i++) {
        pts.push([s.x1 + ((s.x2 - s.x1) * i) / n + jitter(0.6), s.y1 + ((s.y2 - s.y1) * i) / n + jitter(0.6)]);
      }
      out.push({ d: polyline(pts) });
    }
  }
  return out;
}

// 色を塗る筆の通り道。上から順に、左右交互に4本で画面全体を塗る。
// 端は画面の外まではみ出させ、その部分が塗り終わった後に縁の筆跡として残る。
export function brushStrokes(seed = 1) {
  const rand = rng(seed * 7919);
  const j = (amp: number) => f((rand() - 0.5) * 2 * amp);
  const rows = [92, 252, 412, 572];
  return rows.map((y, i) => {
    const ltr = i % 2 === 0;
    const x0 = ltr ? -18 + j(5) : SHOT_W + 18 + j(5);
    const x1 = ltr ? SHOT_W + 18 + j(5) : -18 + j(5);
    const tilt = j(8);
    return `M${x0} ${f(y - tilt)} C${f(x0 + (x1 - x0) * 0.35)} ${f(y - 10 + j(4))} ${f(x0 + (x1 - x0) * 0.65)} ${f(y + 10 + j(4))} ${x1} ${f(y + tilt)}`;
  });
}
