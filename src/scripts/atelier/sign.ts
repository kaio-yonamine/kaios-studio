// 外観の看板の大きさ（m）。cottage.py の SIGN_W・SIGN_H・SIGN_R・TEXT_W と揃える。
// three を使わないので、オープニングの HTML（Atelier.astro）からも読める。

/** 看板のロゴの枠の幅 */
export const SIGN_W = 0.64;

/** 看板の板（幅・高さ・四隅の欠けの半径）と、板の表の焦げ茶の線（縁から内側への寄り・太さ） */
export const SIGN_BOARD = { w: 0.78, h: 0.48, notch: 0.065, lineInset: 0.024, lineWidth: 0.0052 };

/**
 * 板の形（四隅が内側に丸く欠けた長方形）の SVG パスを、中心 (cx, cy)・1m あたり k の座標で返す。
 * inset > 0 なら板の表の線（縁から inset 内側。欠けは板の角を中心とする半径 notch + inset の弧）。
 * 上の辺の中央から始め、side=1 なら右回り（右→下）、-1 なら左回りで、下の辺の中央まで（半周）
 */
export function boardHalfPath(cx: number, cy: number, k: number, inset: number, side: 1 | -1) {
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

/** 板の形（閉じた輪郭）の SVG パス。中心 (cx, cy)・1m あたり k、grow だけ外へ広げる（座標の単位） */
export function boardPath(cx: number, cy: number, k: number, grow = 0) {
  const { w, h, notch } = SIGN_BOARD;
  const hw = (w / 2) * k + grow;
  const hh = (h / 2) * k + grow;
  const r = notch * k - grow;
  const f = (v: number) => v.toFixed(2);
  return [
    `M${f(cx - hw + r)} ${f(cy - hh)}`,
    `L${f(cx + hw - r)} ${f(cy - hh)}`,
    `A${f(r)} ${f(r)} 0 0 0 ${f(cx + hw)} ${f(cy - hh + r)}`,
    `L${f(cx + hw)} ${f(cy + hh - r)}`,
    `A${f(r)} ${f(r)} 0 0 0 ${f(cx + hw - r)} ${f(cy + hh)}`,
    `L${f(cx - hw + r)} ${f(cy + hh)}`,
    `A${f(r)} ${f(r)} 0 0 0 ${f(cx - hw)} ${f(cy + hh - r)}`,
    `L${f(cx - hw)} ${f(cy - hh + r)}`,
    `A${f(r)} ${f(r)} 0 0 0 ${f(cx - hw + r)} ${f(cy - hh)}Z`,
  ].join('');
}
