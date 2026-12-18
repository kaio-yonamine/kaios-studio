// 画面写真（Shot）の既定寸法と計算ヘルパー。
// コンテンツ本文（src/data/works.ts）と分離しておくことで、クライアント JS バンドルに作品の説明文が混入するのを防ぐ。

export const DEFAULT_SHOT_WIDTH = 780;
export const DEFAULT_SHOT_HEIGHT = 1328;
/** 論理幅 390px に対する角の丸み（22px）。割合にすると 22 / 390 */
export const DEFAULT_SHOT_RADIUS_RATIO = 22 / 390;

export interface Shot {
  src: string;
  alt: string;
  /** 画像のピクセル幅（省略時はスマホ画面の 780） */
  width?: number;
  /** 画像のピクセル高さ（省略時はスマホ画面の 1328） */
  height?: number;
  /** 幅に対する角丸の割合（0〜0.2。省略時はスマホ画面向けの 22/390） */
  radiusRatio?: number;
}

export function getShotMetrics(shot: Shot) {
  const width = shot.width ?? DEFAULT_SHOT_WIDTH;
  const height = shot.height ?? DEFAULT_SHOT_HEIGHT;
  const radiusRatio = shot.radiusRatio ?? DEFAULT_SHOT_RADIUS_RATIO;
  const rxPct = +(radiusRatio * 100).toFixed(2);
  const ryPct = +((radiusRatio * width * 100) / height).toFixed(2);
  return {
    width,
    height,
    aspect: width / height,
    radiusRatio,
    borderRadiusCss: `${rxPct}% / ${ryPct}%`,
  };
}
