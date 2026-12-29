// アトリエの空間寸法・カメラの止まる場所（stop）・初期画面での看板枠の計算。
// Three.js に依存しない軽量モジュールとし、Astro テンプレートと Three.js 本体の双方で単一の定義を共有する。

import { LOGO } from '../../data/logo';
import { SIGN_BOARD, SIGN_W } from './sign';

// 建物は部屋を包む箱: 左の壁 x=-2.6、右の壁 x=2.7、奥の壁 z=-2、正面（扉のある面）z=2.6、壁の高さ 3.0m。
// 扉は正面の中央。Blender 側（scripts/atelier-blender/）の寸法もこれに合わせてある
export const ROOM = { x0: -2.6, x1: 2.7, z0: -2, z1: 2.6, h: 3.0 } as const;
export const DOOR = { w: 1.0, h: 2.15 } as const;

/** 看板の文字（ロゴ）の枠（中心と幅・高さ、m）。扉の右の看板（0.78×0.48m）の表面のすぐ前。cottage.py の SX・SZ・TEXT_W と揃える */
export const SIGN = {
  x: 1.33,
  y: 1.62,
  z: 2.7615,
  w: SIGN_W,
  h: (SIGN_W * LOGO.h) / LOGO.w,
} as const;

/** 筆でロゴと看板の枠を書くためのスクロール区間（画面の高さの何倍か） */
export const ATELIER_WRITE_SCREENS = 2.4;

/**
 * 場所から次の場所までのスクロール区間（画面の高さの何倍か）。
 * 区間が長いと、指やホイールを何度も動かさないと半分を越えられず、元の場所へ引き戻される。1 回の軽いスワイプで次へ進める長さにする。
 * 最初（看板→外観）だけは、筆で書いていた勢いのまま飛び出さないように少し長めに取る
 */
export const ATELIER_TRAVEL_SCREENS = [0.9, 0.6, 0.6, 0.6, 0.6] as const;

/**
 * カメラが止まる場所の定義。
 * index と id をここで一元管理し、HTML アンカー（/#about など）とカメラの道順（path.ts の shotsFor）を自動で揃える。
 */
export const ATELIER_STOPS = [
  { index: 0, id: 'sign', anchorId: undefined },
  { index: 1, id: 'outside', anchorId: undefined },
  { index: 2, id: 'room', anchorId: 'atelier' },
  { index: 3, id: 'works', anchorId: 'works' },
  { index: 4, id: 'about', anchorId: 'about' },
  { index: 5, id: 'contact', anchorId: 'atelier-contact' },
] as const;

/** 場所 i で止まるスクロール位置（道のりの先頭から、画面の高さの何倍か） */
export const stopScreens = (i: number): number =>
  ATELIER_TRAVEL_SCREENS.slice(0, i).reduce((sum, v) => sum + v, ATELIER_WRITE_SCREENS);

export interface ScreenRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** スマホなど、画像サイズと描画解像度を抑える端末か */
export function isLightDevice(): boolean {
  const coarse = window.matchMedia('(pointer: coarse)').matches;
  // メモリの少ない PC（Chrome 系だけが値を返す）も、画像の軽いほうを使う
  const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 8;
  return coarse || memory <= 4 || Math.min(window.innerWidth, window.innerHeight) < 600;
}

/** WebGL2 が利用可能か（Three.js を読み込む前に即座に判定できる） */
export function webglAvailable(): boolean {
  try {
    return !!document.createElement('canvas').getContext('webgl2');
  } catch {
    return false;
  }
}

export function isPortraitViewport(width: number, height: number): boolean {
  return width / Math.max(1, height) < 0.9;
}

export function cameraFovFor(width: number, height: number): number {
  return isPortraitViewport(width, height) ? 52 : 38;
}

/** 看板の文字（62%×55%）と板全体（88%×76%）が画面に収まるカメラ距離 */
export function signCameraDistance(fovDeg: number, aspect: number): number {
  const tanV = Math.tan(((fovDeg / 2) * Math.PI) / 180);
  const tanH = tanV * aspect;
  return Math.max(
    SIGN.w / (2 * 0.62 * tanH),
    SIGN.h / (2 * 0.55 * tanV),
    SIGN_BOARD.w / (2 * 0.88 * tanH),
    SIGN_BOARD.h / (2 * 0.76 * tanV),
  );
}

/**
 * 最初の場所（signStop, cur=0）での看板ロゴ枠の画面座標（CSS px）。
 * Three.js の PerspectiveCamera 投影と完全に一致するため、Three.js の読み込み完了を待たずにオープニングの筆描きを始められる。
 */
export function initialSignRect(width: number, height: number): ScreenRect {
  const aspect = width / Math.max(1, height);
  const fov = cameraFovFor(width, height);
  const tanV = Math.tan(((fov / 2) * Math.PI) / 180);
  const tanH = tanV * aspect;
  const d = signCameraDistance(fov, aspect);
  const w = (SIGN.w / (2 * d * tanH)) * width;
  const h = (SIGN.h / (2 * d * tanV)) * height;
  return {
    x: (width - w) / 2,
    y: (height - h) / 2,
    w,
    h,
  };
}
