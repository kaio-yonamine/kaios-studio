// 外観の看板の大きさ（m）。cottage.py の SIGN_W・SIGN_H・SIGN_R・TEXT_W と揃える。
// three を使わないので、オープニング描画（ink.ts）や設定（config.ts）からもそのまま読める。

/** 看板のロゴの枠の幅（m） */
export const SIGN_W = 0.64;

/** 看板の板（幅・高さ・四隅の欠けの半径）と、板の表の焦げ茶の線（縁から内側への寄り・太さ） */
export const SIGN_BOARD = { w: 0.78, h: 0.48, notch: 0.065, lineInset: 0.024, lineWidth: 0.0052 } as const;

/**
 * 板の形（四隅が内側に丸く欠けた長方形）の SVG パス文字列を、中心 (cx, cy)・1m あたり k の座標で返す。
 * inset > 0 なら板の表の線（縁から inset 内側。欠けは板の角を中心とする半径 notch + inset の弧）。
 * 上の辺の中央から始め、side=1 なら右回り（右→下）、-1 なら左回りで、下の辺の中央まで（半周）。
 */
export function boardHalfPath(cx: number, cy: number, k: number, inset: number, side: 1 | -1): string {
  const { w, h, notch } = SIGN_BOARD;
  const hw = w / 2;
  const hh = h / 2;
  const r = notch + inset;
  const a = Math.sqrt(r * r - inset * inset); // 角から、弧が辺に触れる所までの距離
  const X = (x: number) => (cx + side * x * k).toFixed(2);
  const Y = (y: number) => (cy + y * k).toFixed(2);
  const R = (r * k).toFixed(2);
  // 右半分（side=-1 は左右反転。反転すると弧の向きも逆になる）
  const sw = side === 1 ? 0 : 1;
  return [
    `M${X(0)} ${Y(-hh + inset)}`,
    `L${X(hw - a)} ${Y(-hh + inset)}`,
    `A${R} ${R} 0 0 ${sw} ${X(hw - inset)} ${Y(-hh + a)}`,
    `L${X(hw - inset)} ${Y(hh - a)}`,
    `A${R} ${R} 0 0 ${sw} ${X(hw - a)} ${Y(hh - inset)}`,
    `L${X(0)} ${Y(hh - inset)}`,
  ].join('');
}

/** 板の輪郭の点の並び（m。中心が原点、y は上が +。左回り） */
export function boardOutline(arcSteps = 24): [number, number][] {
  const { w, h, notch } = SIGN_BOARD;
  const out: [number, number][] = [];
  // 角を中心とする、内側へ欠けた弧を 4 つ（右上→左上→左下→右下）つなぐ
  const corners = [
    [1, 1, 1.5],
    [-1, 1, 0],
    [-1, -1, 0.5],
    [1, -1, 1],
  ] as const;
  for (const [sx, sy, from] of corners) {
    for (let i = 0; i <= arcSteps; i++) {
      const a = (from - (0.5 * i) / arcSteps) * Math.PI;
      out.push([(sx * w) / 2 + Math.cos(a) * notch, (sy * h) / 2 + Math.sin(a) * notch]);
    }
  }
  return out;
}

/** boardHalfPath の正確な道のり（1m あたり k の座標系での長さ）を幾何学的に求める */
export function boardHalfLength(k: number, inset: number): number {
  const { w, h, notch } = SIGN_BOARD;
  const hw = w / 2;
  const hh = h / 2;
  const r = notch + inset;
  const a = Math.sqrt(r * r - inset * inset);
  const arcAngle = Math.PI / 2 - 2 * Math.asin(inset / r);
  return k * (2 * (hw - a) + 2 * (hh - a) + 2 * r * arcAngle);
}
