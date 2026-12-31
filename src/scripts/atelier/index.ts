// アトリエの空間を描き、カメラを動かす。
// 最初は扉の右の看板の文字に寄った場所（sign）。オープニングで白い画面に筆で書いた文字が、実はこの看板の文字で、
// カメラが引くと小屋が現れる。ここまでは操作なしで流れ、扉を押すと部屋の中へ入っていく。
// カメラは「止まる場所（stop）」を順にめぐる。操作に付いて動き、手を離すと隣の場所まで進んで止まり、文字を見せる。
// 道順・カメラの動きの速さは path.ts、指・ホイール・キーの操作の受け付けは navigate.ts にある。
//
// 軽さとなめらかさのための設計:
// - 完全オンデマンド描画ループ: カメラ・揺れが目標に収束したら requestAnimationFrame を完全停止（アイドル時 CPU/GPU 0%）
// - 操作・マウス移動・リサイズ・タブ復帰・非同期テクスチャ読込完了で即座にループを再開
// - オープニングの白い画面の下では描かず、筆が止まっている間に、シェーダーの準備と画像の転送を少しずつ済ませる（warm）
// - Contact パネルや非表示タブの間は 3D 描画を休止
// - ホバーの Raycaster 判定はフレームあたり最大1回・Works 付近のみに制限し、毎フレームの配列生成もゼロにする

import {
  Color,
  Fog,
  Mesh,
  Object3D,
  PerspectiveCamera,
  Raycaster,
  Scene,
  SRGBColorSpace,
  Vector2,
  Vector3,
  WebGLRenderer,
  WebGLRenderTarget,
  type Material,
  type MeshBasicMaterial,
  type Texture,
} from 'three';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import {
  ATELIER_STOPS,
  DOOR,
  ROOM,
  SIGN,
  cameraFovFor,
  isLightDevice,
  isPortraitViewport,
  webglAvailable,
  type ScreenRect,
} from './config';
import { EXTERIOR_SRC, preloadExterior } from './exterior';
import { createNavigator } from './navigate';
import { buildRoute, createRig, panelNearness, type Pose } from './path';
import { clearSnapshot, saveSnapshot } from './snapshot';
import { INTERIOR_SRC, buildAtelier, layoutWorks, preloadInterior, type PinnedWork } from './scene';

export { webglAvailable };

/** 外観と室内の glTF の読み込みを先に始める（オープニングの間に呼ぶ） */
export function preloadAtelier() {
  // 形のデータの展開は別スレッドで行い、筆の動きを止めない
  MeshoptDecoder.useWorkers(2);
  const light = isLightDevice();
  const extSrc = light ? EXTERIOR_SRC.light : EXTERIOR_SRC.full;
  const intSrc = light ? INTERIOR_SRC.light : INTERIOR_SRC.full;
  return Promise.all([preloadExterior(extSrc), preloadInterior(intSrc)]).catch(() => undefined);
}

const STOP_COUNT = ATELIER_STOPS.length;
const OUTSIDE = ATELIER_STOPS.findIndex((s) => s.id === 'outside');
const ROOM_STOP = ATELIER_STOPS.findIndex((s) => s.id === 'room');
const WORKS_STOP = ATELIER_STOPS.findIndex((s) => s.id === 'works');

/** 扉は、カメラがこの距離（扉の面からの m）に来たら開きはじめ、開ききる。扉の内側の先（約 1m）に当たる前に開き終える */
const DOOR_OPEN_FROM = 4.2;
const DOOR_OPEN_TO = 1.6;
/** 小屋の全体を見ている間の、扉の開き具合。少し開けておいて入れることを伝え、指し示すともう少し開く */
const DOOR_AJAR = 0.13;
const DOOR_AJAR_HOVER = 0.34;
/** その開け閉めの速さ（臨界減衰のばね。大きいほど速い）。押して中へ入るときは、歩みに合わせて開ききるまでゆっくり動かす */
const DOOR_AJAR_RATE = 7;
const DOOR_ENTER_RATE = 3.2;
/** 扉の枠の内側の左右（x）と、扉の表の面（z）。cottage.py の DL・DW・HY と揃える */
const DOOR_LEFT = -0.45;
const DOOR_FACE_Z = ROOM.z1 + 0.08;
/**
 * 画面の座標にして onDoor で知らせる点（x, y, z）。
 * 扉の四隅（左上・右上・右下・左下）、扉のすき間からの灯りが落ちる足もとの四隅（奥の左右・手前の右左）
 */
const DOOR_POINTS: readonly (readonly [number, number, number])[] = [
  [DOOR_LEFT, DOOR.h, DOOR_FACE_Z],
  [DOOR_LEFT + DOOR.w, DOOR.h, DOOR_FACE_Z],
  [DOOR_LEFT + DOOR.w, 0, DOOR_FACE_Z],
  [DOOR_LEFT, 0, DOOR_FACE_Z],
  [0.18, -0.025, DOOR_FACE_Z],
  [DOOR_LEFT + DOOR.w, -0.025, DOOR_FACE_Z],
  [1.15, -0.4, 4.1],
  [0.05, -0.4, 4.1],
];
/** 扉の正面のこの距離まで来たら、横の木などが画面に入らないので、中を見せる描き方に切り替える */
const INSIDE_VIEW_FROM = 2.6;

/**
 * これより離れた場所へ移るとき（ヘッダーのリンクなど）は、間の場所を早回しで通り抜けず、
 * いったん白く溶けて、着いた場所から見せる
 */
const CUT_DISTANCE = 1.5;
/** マウスで見回すとき、カメラが回り込む中心までの距離（m） */
const SWAY_PIVOT = 3;
/** 白へ溶ける時間と、戻る時間（秒） */
const CUT_OUT = 0.26;
const CUT_IN = 0.5;

const smooth = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

export interface AtelierOptions {
  canvas: HTMLCanvasElement;
  /** 最初にいる場所（0 が看板の前） */
  initial: number;
  /** 場所 i に止まったとき（戻ってきたときに同じ場所から見せるために覚えておく） */
  onRest?: (i: number) => void;
  /**
   * 看板の文字の枠が画面のどこに見えるか（CSS px）と、道順の位置（0 が看板の前）を知らせる。
   * オープニングの筆の文字を、この枠にぴったり重ねて描くのに使う（重なりが見える間だけ呼ぶ）
   */
  onSign?: (rect: ScreenRect, param: number, ready: boolean) => void;
  /**
   * 扉まわりの点（DOOR_POINTS の順に x, y。CSS px）と、扉の前にいる度合い（0→1）。扉の前にいる間、動くたびに知らせる。
   * 押せる範囲・灯りを、3D の扉に重ねるのに使う
   */
  onDoor?: (points: readonly number[], near: number) => void;
  /** 扉の前で、スクロールで先へ進もうとした */
  onDoorBlocked?: () => void;
  works: PinnedWork[];
  onStop?: (index: number, nearness: readonly number[]) => void;
  /** 外観と室内が読み込めたとき */
  onIntroDone?: () => void;
  /**
   * 筆が動いている最中か。この間は、画面が止まりうる 3D の準備を進めない。
   * light: 画面をほとんど止めない準備（シェーダーの用意）について尋ねるとき
   */
  isBusy?: (light: boolean) => boolean;
  /** カメラが看板の前から離れてよいか（文字を書き終えるまで false） */
  canLeaveSign?: () => boolean;
  /** 描く準備ができたとき（キャンバスを見せてよい） */
  onReady?: () => void;
  /** 最初の画面へ戻るとき、真っ白な間に呼ぶ（筆を書く前に戻す） */
  onRestart?: () => void;
  /** 離れた場所へ移るときの、白い画面の濃さ（0→1） */
  onCut?: (white: number) => void;
  /** 道順の場所 i で、ヘッダーと文字の枠に隠れない範囲（CSS px、上端と下端） */
  getClearArea?: (i: number, portrait: boolean) => { top: number; bottom: number };
  /** 動きを抑える設定: カメラは移動させず、いちばん近い場所へ切り替えるだけにする */
  reduceMotion?: boolean;
  /** URL ハッシュ指定などで最初から室内を優先するとき */
  prioritizeRoom?: boolean;
  /** 直前の画面の写真で隠れているか。白から溶かさず、準備ができたら写真と入れ替わる */
  covered?: boolean;
  /** イーゼルに掛ける絵（省略時は選ぶ） */
  portrait?: string;
}

export function startAtelier(opts: AtelierOptions) {
  const rootEl = document.documentElement;
  const coarse = window.matchMedia('(pointer: coarse)').matches;
  const light = isLightDevice();

  const renderer = new WebGLRenderer({
    canvas: opts.canvas,
    antialias: true,
    powerPreference: 'high-performance',
  });
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, light ? 1.5 : 2));

  const scene = new Scene();
  const bg = new Color(0xb9d3ef);
  // 背景の写真の上の端より上（真上の空）は、空の色で埋める
  scene.background = bg;
  scene.fog = new Fog(bg, 40, 90);

  // 外観も室内も光と影を画像に焼き込んであるので、照明は置かない

  let dirty = true;
  let raf = 0;
  let disposed = false;
  let last = performance.now();

  const isOverlayBlocking = () => rootEl.classList.contains('is-contact-open');

  const wake = () => {
    if (disposed || raf !== 0 || document.hidden || isOverlayBlocking()) return;
    last = performance.now();
    raf = requestAnimationFrame(frame);
  };

  const invalidate = () => {
    dirty = true;
    wake();
  };

  /** 3D の中身（形・画像）が変わり、準備のやり直しが要るか */
  let stale = true;
  /** 映り込みの写し直しが要るかもしれないか */
  let envStale = true;
  let contentChangedAt = 0;

  const atelier = buildAtelier({
    works: opts.works,
    exteriorSrc: light ? EXTERIOR_SRC.light : EXTERIOR_SRC.full,
    interiorSrc: light ? INTERIOR_SRC.light : INTERIOR_SRC.full,
    light,
    prioritizeRoom: opts.prioritizeRoom,
    portrait: opts.portrait,
    onInvalidate: () => {
      contentChangedAt = performance.now();
      stale = true;
      envStale = true;
      invalidate();
    },
  });

  // 外観と室内が読み込めるまでは、オープニングの白い画面を外さない
  let assetsReady = false;
  // 写真と入れ替わるときは、壁の作品や肖像が後から現れて見えないよう、その画像も待つ
  const pictures = opts.covered && opts.prioritizeRoom ? atelier.picturesReady : undefined;
  Promise.all([atelier.ready, pictures]).then(() => {
    if (disposed) return;
    assetsReady = true;
    // 書体が届いて文字の枠の高さが変わっていることがあるので、測り直す
    measureShift();
    opts.onIntroDone?.();
    stale = true;
    envStale = true;
    invalidate();
  });
  scene.add(atelier.root);

  const camera = new PerspectiveCamera(38, 1, 0.06, 80);
  const nearBuf: number[] = new Array(STOP_COUNT).fill(0);
  let route: ReturnType<typeof buildRoute>;
  // 大きさはキャンバスの見た目の大きさ（CSS で画面のいちばん大きい高さ 100lvh に固定）から取る。
  // スマホのブラウザは、スクロールで下のバーが出入りするたびに window の高さが変わるが、
  // それに合わせると縦横比が変わって家や部屋が伸び縮みして見えるため
  let sizeW = 0;
  let sizeH = 0;
  let signOverlaySettled = false;
  /**
   * 場所ごとの、画面の縦のずらし（CSS px、+ で下へ）。見せたいものが、ヘッダーと文字の枠に隠れない範囲の中央に来るようにする。
   */
  let viewShift: number[] = [];
  const measureShift = () => {
    const portrait = isPortraitViewport(sizeW, sizeH);
    viewShift = ATELIER_STOPS.map((_, i) => {
      if (!opts.getClearArea) return 0;
      const a = opts.getClearArea(i, portrait);
      return (a.top + a.bottom - sizeH) / 2;
    });
  };
  const shiftAt = (s: number) => {
    const i = Math.min(viewShift.length - 1, Math.floor(s));
    const a = viewShift[i] ?? 0;
    return a + ((viewShift[i + 1] ?? a) - a) * (s - i);
  };

  const resize = () => {
    const w = opts.canvas.clientWidth || window.innerWidth;
    const h = opts.canvas.clientHeight || window.innerHeight;
    if (w === sizeW && h === sizeH) return;
    sizeW = w;
    sizeH = h;
    const portrait = isPortraitViewport(w, h);
    renderer.setSize(w, h, false);
    camera.aspect = w / Math.max(1, h);
    camera.fov = cameraFovFor(w, h);
    camera.updateProjectionMatrix();
    route = buildRoute(portrait, camera.fov, camera.aspect, layoutWorks(opts.works.length).bounds);
    measureShift();
    signOverlaySettled = false;
    invalidate();
  };
  resize();

  // マウスの位置でわずかに見回す & Works の前のホバー当たり判定（PC のみ、フレームごとに最大1回）
  const pointer = { x: 0, y: 0, clientX: -1, clientY: -1, overCanvas: false };
  const sway = { x: 0, y: 0 };
  let pointerDirty = false;

  const ray = new Raycaster();
  const ndc = new Vector2();
  const hitWorkAt = (clientX: number, clientY: number): string | null => {
    if (Math.abs(cur - WORKS_STOP) > 0.3 || sizeW <= 0 || sizeH <= 0) return null;
    ndc.set((clientX / sizeW) * 2 - 1, -(clientY / sizeH) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(atelier.pinned, true)[0];
    let o: Object3D | null = hit?.object ?? null;
    while (o && !o.userData.href) o = o.parent;
    return (o?.userData.href as string | undefined) ?? null;
  };

  // 壁に貼った作品は、押すとその作品のページへ（作品の前に来ているときだけ。見回しドラッグ直後の誤タップは弾く）
  let suppressClickUntil = 0;
  const onCanvasClick = (e: MouseEvent) => {
    if (performance.now() < suppressClickUntil) return;
    const href = hitWorkAt(e.clientX, e.clientY);
    if (href) location.href = href;
  };
  opts.canvas.addEventListener('click', onCanvasClick);

  // ---- Atelier（部屋全体）での横スワイプ／ドラッグ見回し（左右 ±45° ＝ 正面 90°、離すとゆっくり正面へ戻る） ----
  const MAX_PAN_YAW = Math.PI / 4;
  const PAN_FOLLOW_DRAG = 14;
  const PAN_FOLLOW_RETURN = 3.6;
  const clampYaw = (v: number) => Math.max(-MAX_PAN_YAW, Math.min(MAX_PAN_YAW, v));
  const isAtAtelier = () => !opts.reduceMotion && Math.abs(cur - ROOM_STOP) <= 0.35;
  const canPanAtAtelier = () =>
    ready && isAtAtelier() && !isOverlayBlocking() && !rootEl.classList.contains('is-menu-open');

  let panTargetYaw = 0;
  let panYaw = 0;
  let panDragging = false;

  // タッチ操作: 最初の数 px で横移動が優勢なときだけ見回しに入り、縦スクロール（シーン移動）を邪魔しない
  let touchMode: 'none' | 'undecided' | 'pan' | 'scroll' = 'none';
  let touchStartX = 0;
  let touchStartY = 0;
  let touchBaseYaw = 0;

  const isInteractiveTarget = (el: EventTarget | null) =>
    el instanceof Element && !!el.closest('a, button, input, textarea, .site-header, .contact');

  const onTouchStart = (e: TouchEvent) => {
    if (e.touches.length !== 1 || !canPanAtAtelier() || isInteractiveTarget(e.target)) {
      touchMode = 'none';
      return;
    }
    const t = e.touches[0];
    // 画面の左右端 20px 以内はブラウザの「戻る／進む」スワイプに譲る
    if (t.clientX < 20 || t.clientX > sizeW - 20) {
      touchMode = 'none';
      return;
    }
    touchMode = 'undecided';
    touchStartX = t.clientX;
    touchStartY = t.clientY;
    touchBaseYaw = panYaw;
  };

  const onTouchMove = (e: TouchEvent) => {
    if (touchMode === 'none' || touchMode === 'scroll' || e.touches.length !== 1) return;
    const t = e.touches[0];
    const dx = t.clientX - touchStartX;
    const dy = t.clientY - touchStartY;
    if (touchMode === 'undecided') {
      if (Math.hypot(dx, dy) < 8) return;
      if (Math.abs(dx) > Math.abs(dy) * 1.15) {
        touchMode = 'pan';
        panDragging = true;
        touchStartX = t.clientX;
        touchBaseYaw = panYaw;
      } else {
        touchMode = 'scroll';
        return;
      }
    }
    if (touchMode === 'pan') {
      e.preventDefault();
      const panScale = Math.max(160, Math.min(sizeW, 560) * 0.45);
      panTargetYaw = clampYaw(touchBaseYaw + ((t.clientX - touchStartX) / panScale) * MAX_PAN_YAW);
      wake();
    }
  };

  const onTouchEnd = () => {
    if (touchMode === 'pan') {
      panDragging = false;
      panTargetYaw = 0;
      suppressClickUntil = performance.now() + 250;
      wake();
    }
    touchMode = 'none';
  };

  // PC マウスドラッグでも同様に室内を左右 ±45° 見回せるようにする
  let mouseDown = false;
  let mouseDragged = false;
  let mouseStartX = 0;
  let mouseBaseYaw = 0;

  const onMouseDown = (e: MouseEvent) => {
    if (e.button !== 0 || !canPanAtAtelier()) return;
    mouseDown = true;
    mouseDragged = false;
    mouseStartX = e.clientX;
    mouseBaseYaw = panYaw;
  };

  const onMouseMove = (e: MouseEvent) => {
    if (!mouseDown) return;
    const dx = e.clientX - mouseStartX;
    if (!mouseDragged && Math.abs(dx) >= 6) {
      mouseDragged = true;
      panDragging = true;
      lastCursor = 'grabbing';
      opts.canvas.style.cursor = 'grabbing';
    }
    if (mouseDragged) {
      const panScale = Math.max(240, Math.min(sizeW, 720) * 0.45);
      panTargetYaw = clampYaw(mouseBaseYaw + (dx / panScale) * MAX_PAN_YAW);
      wake();
    }
  };

  const onMouseUp = () => {
    if (!mouseDown) return;
    mouseDown = false;
    if (mouseDragged) {
      mouseDragged = false;
      panDragging = false;
      panTargetYaw = 0;
      suppressClickUntil = performance.now() + 250;
      lastCursor = '';
      opts.canvas.style.cursor = '';
      wake();
    }
  };

  window.addEventListener('touchstart', onTouchStart, { passive: true });
  window.addEventListener('touchmove', onTouchMove, { passive: false });
  window.addEventListener('touchend', onTouchEnd, { passive: true });
  window.addEventListener('touchcancel', onTouchEnd, { passive: true });
  if (!coarse) {
    opts.canvas.addEventListener('mousedown', onMouseDown);
    window.addEventListener('mousemove', onMouseMove, { passive: true });
    window.addEventListener('mouseup', onMouseUp, { passive: true });
    window.addEventListener('blur', onMouseUp);
  }

  const onPointerMove = (e: PointerEvent) => {
    if (isOverlayBlocking() || rootEl.classList.contains('is-menu-open')) return;
    pointer.x = (e.clientX / Math.max(1, sizeW)) * 2 - 1;
    pointer.y = (e.clientY / Math.max(1, sizeH)) * 2 - 1;
    pointer.clientX = e.clientX;
    pointer.clientY = e.clientY;
    pointer.overCanvas = e.target === opts.canvas;
    pointerDirty = true;
    // 看板の前（cur <= 0.15）では揺れ量が 0 のため、不要な WebGL 再描画を起こさない
    if (!opts.reduceMotion && cur > 0.15) {
      wake();
    } else {
      sway.x = pointer.x;
      sway.y = pointer.y;
    }
  };

  const onVisibilityChange = () => {
    if (!document.hidden) invalidate();
  };

  // Contact パネルやメニューが閉じたときに再開する（カメラが動いている途中で開かれても、そこで止まったままにしない）
  const classObserver = new MutationObserver(() => {
    if (!isOverlayBlocking()) wake();
  });
  classObserver.observe(rootEl, { attributes: true, attributeFilter: ['class'] });

  window.addEventListener('resize', resize, { passive: true });
  document.addEventListener('visibilitychange', onVisibilityChange);
  if (!coarse) {
    window.addEventListener('pointermove', onPointerMove, { passive: true });
  }

  /** カメラの位置（0 が看板の前→場所の数-1、小数） */
  let cur = opts.initial;
  const rig = createRig(cur);
  let restedAt = -1;
  /** 離れた場所へ移る途中の、白い画面の濃さ。向き +1 で溶け、-1 で戻る */
  let cut = 0;
  let cutDir = 0;
  let cutTo = 0;
  /** 切り替えた先で、オープニングを最初からやり直すか */
  let restart = false;
  // 途中の場所から始めるとき（再読み込みなど）は、準備ができるまで白い画面で待ち、そこから溶けて現れる
  if (opts.initial > 0 && !opts.reduceMotion && !opts.covered) {
    cut = 1;
    cutDir = -1;
  }

  /** 途中の場所から始めて、まだ準備ができていないか */
  const awaitingStart = () => !ready && cur >= COVER_END;
  const goTo = (i: number) => {
    if (i === 0) {
      goHome();
      return;
    }
    // 準備ができる前に、いまいる場所へのリンクを押したとき
    if (awaitingStart() && i === cur && cutDir <= 0) return;
    nav.cancel();
    restart = false;
    if (opts.reduceMotion) rig.jump(i);
    else if (cutDir > 0 || awaitingStart() || Math.abs(i - cur) > CUT_DISTANCE) {
      cutTo = i;
      cutDir = 1;
    } else rig.glideTo(i);
    // お問い合わせの画面を閉じるのを待っている間に押されても、閉じた後に動き出すよう、描き直しを予約しておく
    invalidate();
  };
  /** 最初の画面（何も書いていない白い画面）へ戻り、オープニングを流し直す */
  const goHome = () => {
    nav.cancel();
    if (opts.reduceMotion) {
      rig.jump(0);
      cur = 0;
      opts.onRestart?.();
    } else {
      restart = true;
      cutTo = 0;
      cutDir = 1;
    }
    invalidate();
  };
  const nav = createNavigator({
    rig,
    last: STOP_COUNT - 1,
    door: OUTSIDE,
    onBlocked: opts.onDoorBlocked,
    isActive: () =>
      !disposed &&
      cutDir <= 0 &&
      (ready || cur < COVER_END) &&
      !isOverlayBlocking() &&
      !rootEl.classList.contains('is-menu-open') &&
      rootEl.classList.contains('is-atelier'),
    goTo,
    wake,
  });

  const pose: Pose = { x: 0, y: 0, z: 0, yaw: 0, pitch: 0 };
  const pos = new Vector3();
  const look = new Vector3();
  const right = new Vector3();
  const up = new Vector3();
  const corner = new Vector3();
  const doorPoints: number[] = new Array(DOOR_POINTS.length * 2).fill(0);
  let doorNear = 0;
  let doorHover = false;
  let ajar = opts.initial > OUTSIDE ? 1 : opts.initial === OUTSIDE ? DOOR_AJAR : 0;
  /** 準備ができる前に扉が押されたか */
  let enterWanted = false;
  let ajarVel = 0;
  let doorOpen = 0;
  const signRect: ScreenRect = { x: 0, y: 0, w: 0, h: 0 };
  // ---- 描く前の準備（warm） ----
  // シェーダーの準備・画像の GPU への転送・映り込みの写し取りは、1 回ごとに画面が止まりうる。
  // 白い画面で隠れている間に、筆が止まっているすきを見て 1 つずつ済ませる
  /** 看板の前とみなす位置。ここまでは白い画面が 3D を完全に隠している */
  const COVER_END = 0.02;
  const WARM_LAYER = 31;
  /** 中身の変化がこの時間（ms）落ち着いたら、映り込みを写し直す */
  const ENV_SETTLE = 400;
  const warmCamera = new PerspectiveCamera(60, 1, 0.06, 80);
  warmCamera.layers.set(WARM_LAYER);
  const warmedAs = new WeakMap<Object3D, string>();
  let warming = false;
  /** 届いた形と画像を GPU へ送っている途中か */
  let sending = false;
  let ready = false;

  const hidden = () => !ready || cur < COVER_END;
  /** 途中の場所で、描く準備ができるのを白い画面のまま待っているか */
  const awaitingReady = () => cutDir < 0 && !ready && rig.at >= COVER_END;
  /** 準備を続けて進めてよい時間（ms）。これを超えたら画面を描く番を譲る */
  const WARM_SLICE = 6;
  /** 途中の場所から始めるときは、待っている間に動くものがないので、長めに続けて早く済ませる */
  const WARM_SLICE_STILL = 40;
  let sliceAt = 0;
  const mustWait = (light: boolean) => document.hidden || isOverlayBlocking() || !!opts.isBusy?.(light);
  /** 画面を描く番を譲り、筆が動いている間は待つ */
  const rest = async (light = false) => {
    do await new Promise((r) => setTimeout(r, 8));
    while (!disposed && mustWait(light));
    sliceAt = performance.now();
  };
  /** 続けて準備を進める途中のひと息。軽い処理は、毎回譲らずにまとめて進める */
  const breathe = async (light = false) => {
    if (mustWait(light) || performance.now() - sliceAt >= (awaitingStart() ? WARM_SLICE_STILL : WARM_SLICE)) await rest(light);
  };

  /** 1 つの形だけを 1 画素に描き、形と画像を GPU へ送り終える */
  const touch = (mesh: Object3D) => {
    const unhidden: Object3D[] = [];
    for (let o: Object3D | null = mesh; o; o = o.parent) {
      if (!o.visible) {
        o.visible = true;
        unhidden.push(o);
      }
    }
    const culled = mesh.frustumCulled;
    mesh.frustumCulled = false;
    mesh.layers.enable(WARM_LAYER);
    renderer.setViewport(0, 0, 1, 1);
    renderer.render(scene, warmCamera);
    renderer.setViewport(0, 0, sizeW, sizeH);
    mesh.layers.disable(WARM_LAYER);
    mesh.frustumCulled = culled;
    for (const o of unhidden) o.visible = false;
  };

  /** 材質が使う画像のうち、まだ送っていないもの */
  const sentTextures = new WeakMap<Texture, number>();
  const pendingTextures = (mat: Material) => {
    const uniforms = (renderer.properties.get(mat) as { uniforms?: Record<string, { value: unknown }> }).uniforms ?? {};
    const found = [(mat as MeshBasicMaterial).map, ...Object.values(uniforms).map((u) => u?.value)];
    return found.filter((v): v is Texture => {
      const t = v as Texture | null | undefined;
      return !!t?.isTexture && !t.isRenderTargetTexture && !!t.image && sentTextures.get(t) !== t.version;
    });
  };

  const warmOnce = async () => {
    const list: { mesh: Mesh; mat: Material; key: string }[] = [];
    scene.traverse((o) => {
      const mesh = o as Mesh;
      if (!mesh.isMesh) return;
      const mat = mesh.material as Material;
      const key = `${mat.uuid}:${mat.version}`;
      if (warmedAs.get(mesh) !== key) list.push({ mesh, mat, key });
    });
    // シェーダーは、画面用と映り込み用（描き込み先の色の扱いが違う）の両方を、並行して準備させる
    const compiling: Promise<unknown>[] = [];
    const probeLike = new WebGLRenderTarget(1, 1);
    for (const { mesh } of list) {
      for (const target of [probeLike, null]) {
        await breathe(true);
        if (disposed || !hidden()) return;
        renderer.setRenderTarget(target);
        compiling.push(renderer.compileAsync(mesh, camera, scene));
        renderer.setRenderTarget(null);
      }
    }
    await Promise.race([Promise.all(compiling), new Promise((r) => setTimeout(r, 4000))]);
    probeLike.dispose();
    for (const { mesh, mat, key } of list) {
      for (const t of new Set(pendingTextures(mat))) {
        await breathe();
        if (disposed || !hidden()) return;
        renderer.initTexture(t);
        sentTextures.set(t, t.version);
      }
      await breathe();
      if (disposed || !hidden()) return;
      touch(mesh);
      warmedAs.set(mesh, key);
    }
  };

  const warm = async () => {
    if (warming || disposed) return;
    warming = true;
    try {
      while (!disposed && hidden() && (stale || envStale)) {
        const full = assetsReady;
        if (stale) {
          stale = false;
          sending = true;
          await warmOnce();
          sending = false;
          if (!stale) invalidate();
        }
        await rest();
        if (disposed || !hidden()) break;
        // 画像は続けて届くので、2 回目からは落ち着くのを待ってまとめて写す
        if (envStale && full && !stale && (!ready || performance.now() - contentChangedAt > ENV_SETTLE)) {
          envStale = false;
          atelier.updateReflections(renderer, scene);
        }
        if (full && !ready) markReady();
      }
    } catch (err) {
      // 準備は速さのためだけのもの。失敗しても、描くときに改めて送られる
      console.warn('[atelier] warm-up failed', err);
      if (assetsReady && !ready) markReady();
    } finally {
      warming = sending = false;
    }
  };
  const markReady = () => {
    // 白い画面の裏で 1 度だけ全体を描いておく。引きはじめの最初の 1 コマで画面が止まるのを防ぐ
    renderer.render(scene, camera);
    ready = true;
    opts.onReady?.();
    if (enterWanted && cutDir === 0) nav.enter();
    invalidate();
  };

  /** 引きはじめる前に、届いたばかりの画像を送り終えるのを待つ時間の上限（ms） */
  const LEAVE_GRACE = 400;
  let writtenAt = -1;
  let quiet = 0;
  let wasReady = false;
  let lastCursor = '';

  /** いまの位置・見回し・扉の開き具合に、カメラと部屋を合わせる */
  const aim = (swayAmt: number) => {
    route(cur, pose);
    // 外の道のりでは、看板の前（扉のすぐ横）を通り過ぎるまで扉は閉じたまま
    const toDoor = cur < OUTSIDE ? Infinity : pose.z - ROOM.z1;
    doorOpen = Math.max(ajar, smooth(clamp01((DOOR_OPEN_FROM - toDoor) / (DOOR_OPEN_FROM - DOOR_OPEN_TO))));
    atelier.setDoor(doorOpen);
    // 部屋の全体が見える場所（room）まで来たら外観は隠す（窓の外は写真の板が見せる）。
    // それより手前では、足もとに扉の敷居や外の床が見えるので残しておく。
    // 逆に扉をくぐるまでは、窓の外の大きな写真の板（約 17m×11m）を隠して描く量を減らす
    atelier.setOutside(cur < ROOM_STOP - 0.01);
    atelier.setWindowView(toDoor < INSIDE_VIEW_FROM);

    camera.setViewOffset(sizeW, sizeH, 0, -shiftAt(cur), sizeW, sizeH);
    // 室内の横スワイプ見回し（panYaw）は左右の向きに足す。壁の垂直は傾かない
    const yaw = pose.yaw - panYaw;
    pos.set(pose.x, pose.y, pose.z);
    look.set(Math.sin(yaw) * Math.cos(pose.pitch), Math.sin(pose.pitch), -Math.cos(yaw) * Math.cos(pose.pitch));
    camera.position.copy(pos);
    camera.lookAt(look.add(pos));
    if (swayAmt > 1e-5) {
      right.set(1, 0, 0).applyQuaternion(camera.quaternion);
      up.set(0, 1, 0).applyQuaternion(camera.quaternion);
      // 見ている物を中心に回り込むように、向きも少し戻す
      camera.getWorldDirection(look).multiplyScalar(SWAY_PIVOT).add(pos);
      camera.position.addScaledVector(right, sway.x * swayAmt).addScaledVector(up, -sway.y * swayAmt * 0.6);
      camera.lookAt(look);
    }
  };

  /** 止まっている場所の、マウスでの揺れや見回しのない画面を撮る。次に開いたときの最初のコマと同じになる */
  const takeSnapshot = () => {
    if (disposed || renderer.getContext().isContextLost()) return;
    // 準備が済む前にもう一度離れるときは、前に撮ったものをそのまま使う
    if (!ready) return;
    if (restedAt < OUTSIDE) {
      clearSnapshot();
      return;
    }
    const kept = { cur, panYaw, ajar };
    cur = restedAt;
    panYaw = 0;
    ajar = cur > OUTSIDE ? 1 : DOOR_AJAR;
    aim(0);
    renderer.render(scene, camera);
    saveSnapshot(opts.canvas, { stop: restedAt, w: sizeW, h: sizeH, portrait: atelier.portrait });
    ({ cur, panYaw, ajar } = kept);
    // ブラウザがページを残しておき「戻る」でそのまま再開したときは、いまの位置で描き直す
    dirty = true;
  };
  window.addEventListener('pagehide', takeSnapshot);
  window.addEventListener('pageshow', invalidate);

  function frame(now: number) {
    raf = 0;
    if (disposed || document.hidden || isOverlayBlocking()) return;

    // 描画が重い端末でも動きが間延びしないよう、実際に経った時間で進める（長く止まった後だけは跳ばさない）
    const dt = Math.min(0.12, Math.max(0.001, (now - last) / 1000));
    last = now;

    // 文字を書き終え、3D の準備が済むまでは、看板の前で待つ
    const held = cur < COVER_END && (!ready || opts.canLeaveSign?.() === false);
    const prev = cur;
    if (opts.reduceMotion) {
      if (rig.target !== undefined && !held) rig.jump(rig.target);
    } else if (cutDir > 0) {
      cut = Math.min(1, cut + dt / CUT_OUT);
      if (cut === 1) {
        // 真っ白な間に、着く場所へカメラを移す
        rig.jump(cutTo);
        cutDir = -1;
        if (restart) {
          restart = false;
          cur = 0;
          opts.onRestart?.();
        }
      }
    } else {
      if (cutDir < 0 && !awaitingReady()) {
        cut = Math.max(0, cut - dt / CUT_IN);
        if (cut === 0) cutDir = 0;
      }
      if (!held) rig.step(dt);
    }
    cur = Math.min(STOP_COUNT - 1, Math.max(0, rig.at));
    opts.onCut?.(smooth(cut));
    const moving = rig.moving || (cutDir !== 0 && !awaitingReady());
    const written = opts.canLeaveSign?.() !== false;
    if (!written) writtenAt = -1;
    else if (writtenAt < 0) writtenAt = now;
    const sendingWait = hidden() && (stale || sending) && now - writtenAt < LEAVE_GRACE;
    nav.track(
      !held && cutDir === 0 && rig.settled && Math.abs(cur - Math.round(cur)) < 0.01,
      !held && cutDir === 0 && !sendingWait,
    );
    if (!moving && Number.isInteger(cur) && cur !== restedAt) {
      restedAt = cur;
      opts.onRest?.(cur);
    }
    // 看板の前（筆で文字を書いている間）は揺らさない。筆の文字を 3D の看板の文字にぴったり重ねるため
    const swayAmt = opts.reduceMotion || awaitingStart() ? 0 : 0.06 * smooth(clamp01((cur - 0.15) / 0.5));
    const sx = sway.x;
    const sy = sway.y;
    if (swayAmt > 0) {
      const sk = 1 - Math.exp(-dt * 2.5);
      sway.x += (pointer.x - sway.x) * sk;
      sway.y += (pointer.y - sway.y) * sk;
      if (Math.abs(pointer.x - sway.x) < 1e-4) sway.x = pointer.x;
      if (Math.abs(pointer.y - sway.y) < 1e-4) sway.y = pointer.y;
    } else {
      // 途中の場所から始めるときは、写真と同じ正面から見せて、そこから揺れはじめる
      sway.x = awaitingStart() ? 0 : pointer.x;
      sway.y = awaitingStart() ? 0 : pointer.y;
    }

    if (!isAtAtelier()) panTargetYaw = 0;
    const prevPan = panYaw;
    const panFollow = panDragging ? PAN_FOLLOW_DRAG : PAN_FOLLOW_RETURN;
    panYaw += (panTargetYaw - panYaw) * (1 - Math.exp(-dt * panFollow));
    if (Math.abs(panTargetYaw - panYaw) < 1e-4) panYaw = panTargetYaw;

    // 扉は、小屋の全体が見えたら少し開き、指し示すともう少し開く。押したら、そこから閉じずにそのまま開ききる
    const entering = rig.target === ROOM_STOP && cur < ROOM_STOP;
    const ajarTo = entering || cur >= ROOM_STOP ? 1 : cur < OUTSIDE - 0.15 ? 0 : doorHover ? DOOR_AJAR_HOVER : DOOR_AJAR;
    const prevAjar = ajar;
    if (opts.reduceMotion || cur >= ROOM_STOP) {
      ajar = ajarTo;
      ajarVel = 0;
    } else {
      const w = entering ? DOOR_ENTER_RATE : DOOR_AJAR_RATE;
      const e = ajar - ajarTo;
      const k = Math.exp(-w * dt);
      const c = ajarVel + w * e;
      ajar = ajarTo + (e + c * dt) * k;
      ajarVel = (ajarVel - w * c * dt) * k;
      if (Math.abs(ajarTo - ajar) < 1e-3 && Math.abs(ajarVel) < 1e-2) {
        ajar = ajarTo;
        ajarVel = 0;
      }
    }

    const readyNow = ready;
    const swayMoved = swayAmt > 0 && (Math.abs(sway.x - sx) > 1e-4 || Math.abs(sway.y - sy) > 1e-4);
    const panMoved = Math.abs(panYaw - prevPan) > 1e-4;
    // 映り込みの写し取りは一瞬画面が止まるので、カメラが止まっているときに行う
    const atRest = !moving;
    const reflect = envStale && atRest && !hidden() && now - contentChangedAt > ENV_SETTLE;
    const needRender = reflect || readyNow !== wasReady || cur !== prev || swayMoved || panMoved || ajar !== prevAjar || dirty;

    if (needRender) {
      aim(swayAmt);
      // 白い画面で隠れている間は描かず、代わりに準備を進める
      if (!hidden()) {
        if (reflect) {
          envStale = false;
          atelier.updateReflections(renderer, scene);
        }
        renderer.render(scene, camera);
      }
      dirty = false;

      // オープニングの看板オーバーレイが見えている範囲（cur <= 0.35）だけ画面座標への投影を行う
      if (opts.onSign && (!signOverlaySettled || cur <= 0.35 || readyNow !== wasReady)) {
        // 看板の文字の枠（左上と右下）を画面の座標へ
        camera.updateMatrixWorld();
        corner.set(SIGN.x - SIGN.w / 2, SIGN.y + SIGN.h / 2, SIGN.z).project(camera);
        const x0 = ((corner.x + 1) / 2) * sizeW;
        const y0 = ((1 - corner.y) / 2) * sizeH;
        corner.set(SIGN.x + SIGN.w / 2, SIGN.y - SIGN.h / 2, SIGN.z).project(camera);
        signRect.x = x0;
        signRect.y = y0;
        signRect.w = ((corner.x + 1) / 2) * sizeW - x0;
        signRect.h = ((1 - corner.y) / 2) * sizeH - y0;
        opts.onSign(signRect, cur, readyNow);
        signOverlaySettled = readyNow && cur > 0.35;
      }

      wasReady = readyNow;
    }
    if (opts.onDoor) {
      const near = ready || opts.covered ? panelNearness(cur, OUTSIDE) * (1 - cut) : 0;
      if ((near > 0 && needRender) || near !== doorNear) {
        doorNear = near;
        camera.updateMatrixWorld();
        for (let i = 0; i < DOOR_POINTS.length; i++) {
          const [x, y, z] = DOOR_POINTS[i];
          corner.set(x, y, z).project(camera);
          doorPoints[i * 2] = ((corner.x + 1) / 2) * sizeW;
          doorPoints[i * 2 + 1] = ((1 - corner.y) / 2) * sizeH;
        }
        opts.onDoor(doorPoints, near);
      }
    }
    if (hidden() && (stale || envStale)) void warm();

    // ホバー時のカーソル更新（PC のみ、フレームあたり最大1回）
    if (!coarse && !panDragging && (pointerDirty || cur !== prev)) {
      pointerDirty = false;
      const nextCursor = pointer.overCanvas && hitWorkAt(pointer.clientX, pointer.clientY) ? 'pointer' : '';
      if (nextCursor !== lastCursor) {
        lastCursor = nextCursor;
        opts.canvas.style.cursor = nextCursor;
      }
    }

    // どの stop の近くにいるか（再利用配列で GC 負荷ゼロ）
    if (opts.onStop) {
      for (let i = 0; i < STOP_COUNT; i++) nearBuf[i] = panelNearness(cur, i) * (1 - cut);
      opts.onStop(Math.round(cur), nearBuf);
    }

    const stillMoving =
      dirty ||
      (written && sendingWait) ||
      (envStale && !hidden()) ||
      moving ||
      ajar !== ajarTo ||
      Math.abs(panTargetYaw - panYaw) > 1e-4 ||
      (swayAmt > 0 && (Math.abs(pointer.x - sway.x) > 1e-3 || Math.abs(pointer.y - sway.y) > 1e-3));

    // 止まったら少し（0.12 秒）だけ回して止める。次は操作・マウス・リサイズ・画像の読み込み完了で wake() が起こす
    quiet = stillMoving ? 0 : quiet + dt;
    if (stillMoving || quiet < 0.12) {
      raf = requestAnimationFrame(frame);
    }
  }

  wake();

  const api = {
    /** 看板の文字を書き終えた。止まっている描画を起こす */
    wake() {
      invalidate();
    },
    /** 場所 i へ移る */
    goTo,
    goHome,
    /** 扉を押した。小屋の全体を見ているときだけ、中へ入る */
    enterDoor() {
      if (doorNear < 0.5 || cutDir > 0) return;
      if (!ready) {
        enterWanted = true;
        return;
      }
      nav.enter();
    },
    /** 扉を指し示している間、もう少し開ける */
    hoverDoor(on: boolean) {
      if (doorHover === on) return;
      doorHover = on;
      wake();
    },
    get param() {
      return cur;
    },
    /** 扉の開き具合（0→1。確認用） */
    get doorOpen() {
      return doorOpen;
    },
    dispose() {
      disposed = true;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      classObserver.disconnect();
      window.removeEventListener('pagehide', takeSnapshot);
      window.removeEventListener('pageshow', invalidate);
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('touchstart', onTouchStart);
      window.removeEventListener('touchmove', onTouchMove);
      window.removeEventListener('touchend', onTouchEnd);
      window.removeEventListener('touchcancel', onTouchEnd);
      nav.dispose();
      if (!coarse) {
        window.removeEventListener('pointermove', onPointerMove);
        opts.canvas.removeEventListener('mousedown', onMouseDown);
        window.removeEventListener('mousemove', onMouseMove);
        window.removeEventListener('mouseup', onMouseUp);
        window.removeEventListener('blur', onMouseUp);
      }
      opts.canvas.removeEventListener('click', onCanvasClick);
      atelier.dispose();
      renderer.dispose();
    },
  };

  if (new URLSearchParams(location.search).has('atelier-debug')) {
    (window as unknown as { __atelier: unknown }).__atelier = api;
  }
  return api;
}
