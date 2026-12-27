// アトリエの空間を描き、スクロール量に合わせてカメラを動かす。
// 最初は扉の右の看板の文字に寄った場所（sign）。オープニングで白い画面に筆で書いた文字が、実はこの看板の文字で、
// カメラが引くと小屋が現れ、扉をくぐって部屋の中へ入っていく。
// カメラは「止まる場所（stop）」を順にめぐる。stop の前後はスクロールしても少しの間とどまり、
// その間に説明の文字を読めるようにする。表示は目標へなめらかに追いつかせ、急に動かさない。
//
// 軽さとなめらかさのための設計:
// - 完全オンデマンド描画ループ: カメラ・揺れが目標に収束したら requestAnimationFrame を完全停止（アイドル時 CPU/GPU 0%）
// - スクロール・マウス移動・リサイズ・タブ復帰・非同期テクスチャ読込完了で即座にループを再開
// - オープニングの白い画面の下では描かず、筆が止まっている間に、シェーダーの準備と画像の転送を少しずつ済ませる（warm）
// - Contact パネルや非表示タブの間は 3D 描画を休止
// - ホバーの Raycaster 判定はフレームあたり最大1回・Works 付近のみに制限し、毎フレームの配列生成もゼロにする

import {
  CatmullRomCurve3,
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
  ROOM,
  SIGN,
  cameraFovFor,
  isLightDevice,
  isPortraitViewport,
  signCameraDistance,
  webglAvailable,
  type ScreenRect,
} from './config';
import { EXTERIOR_SRC, preloadExterior } from './exterior';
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

type V3 = [number, number, number];
export interface Stop {
  id: string;
  pos: V3;
  look: V3;
}

/**
 * 壁の作品をすべて収めるカメラの位置。作品が増えて壁の紙が増えると、そのぶん引いて見る。
 * 縦長の画面で文字の枠を避けるのは viewShift（画面のずらし）が受け持つので、ここでは紙の並びの中央を見る。
 */
function worksStop(count: number, fov: number, aspect: number, portrait: boolean): Stop {
  const b = layoutWorks(count).bounds;
  const cx = (b.x0 + b.x1) / 2;
  const cy = (b.y0 + b.y1) / 2;
  const tanV = Math.tan(((fov / 2) * Math.PI) / 180);
  const tanH = tanV * aspect;
  const margin = 0.12;
  const fitW = (b.x1 - b.x0 + margin * 2) / 2 / (tanH * (portrait ? 1 : 0.68));
  // 縦は画面の上 6 割ほどに収める
  const fitH = (b.y1 - b.y0 + margin * 2) / 2 / (tanV * (portrait ? 0.5 : 0.7));
  const dist = Math.min(3.4, Math.max(1.3, fitW, fitH));
  const lookY = cy - (portrait ? 0 : tanV * dist * 0.06);
  // PC は左下に文字の枠があるので、紙の並びを画面の右寄りに置く
  const lookX = portrait ? cx : cx - tanH * dist * 0.28;
  return { id: 'works', pos: [lookX - (portrait ? 0 : 0.12), lookY + 0.02, -2 + dist], look: [lookX, lookY, -2] };
}

/**
 * 看板の文字が画面に大きく収まる場所。距離の決め方は config.ts の signCameraDistance（文字の枠が横 62%・縦 55%、
 * オープニングで看板の枠まで描くので板の全体も横 88%・縦 76% に収まる近さ）。
 * config.ts の initialSignRect も同じ式を使い、Three.js を読む前から筆の文字をこの位置に重ねる
 */
function signStop(fov: number, aspect: number): Stop {
  const d = signCameraDistance(fov, aspect);
  return { id: 'sign', pos: [SIGN.x, SIGN.y, SIGN.z + d], look: [SIGN.x, SIGN.y, SIGN.z] };
}

interface Key extends Stop {
  stop?: boolean;
  /**
   * この点へ向かう道のりを何倍の長さとして扱うか（既定 1）。大きいほどその間をゆっくり進む。
   * 扉をくぐる所は道のりが短く一瞬で過ぎてしまうため、ここで時間を多めに割り振る
   */
  slow?: number;
}

/**
 * カメラの道順。stop: true の点で止まり（文字を出す）、その間の点は通り過ぎるだけ。
 * 看板の文字 → 引いて小屋の全体（左手前から） → 扉へ近づく → 扉をくぐる → 部屋全体 → 壁の作品 → イーゼル → 棚の封筒。
 * stop の並びは config.ts の ATELIER_STOPS（HTML の目印 /#about など）と揃える
 */
function keysFor(portrait: boolean, works: Stop, sign: Stop): Key[] {
  const door = ROOM.z1;
  if (!portrait) {
    return [
      { ...sign, stop: true },
      { id: 'pull', pos: [1.1, 1.75, door + 4.2], look: [0.9, 1.9, door] },
      { id: 'outside', stop: true, pos: [-8.6, 1.6, 13.0], look: [0.4, 2.85, 0.6] },
      { id: 'approach', pos: [0.05, 1.6, door + 3.0], look: [0.05, 1.3, door] },
      { id: 'threshold', slow: 2, pos: [0.05, 1.5, door + 0.35], look: [0.05, 1.2, door - 3] },
      { id: 'inside', slow: 2, pos: [0.4, 1.58, door - 0.7], look: [0, 1.05, -1.35] },
      { id: 'room', stop: true, slow: 1.5, pos: [1.5, 1.66, 2.05], look: [-0.3, 1.12, -1.35] },
      { ...works, stop: true },
      { id: 'about', stop: true, pos: [0.45, 1.38, 1.15], look: [1.5, 1.22, -0.62] },
      // 扉の側の壁の郵便受け（外の看板の下の投函口の裏）
      { id: 'contact', stop: true, pos: [0.6, 1.38, 1.95], look: [1.15, 1.0, 2.6] },
    ];
  }
  return [
    { ...sign, stop: true },
    { id: 'pull', pos: [1.0, 1.8, door + 5.2], look: [0.8, 2.0, door] },
    { id: 'outside', stop: true, pos: [-9.6, 1.6, 16.0], look: [0.3, 3.0, 0.4] },
    { id: 'approach', pos: [0.05, 1.6, door + 3.4], look: [0.05, 1.35, door] },
    { id: 'threshold', slow: 2, pos: [0.05, 1.5, door + 0.35], look: [0.05, 1.2, door - 3] },
    { id: 'inside', slow: 2, pos: [0.35, 1.6, door - 0.4], look: [0, 1.05, -1.35] },
    { id: 'room', stop: true, slow: 1.5, pos: [1.0, 1.7, 2.1], look: [-0.12, 1.12, -1.35] },
    { ...works, stop: true },
    { id: 'about', stop: true, pos: [0.35, 1.45, 1.6], look: [1.75, 1.25, -0.5] },
    { id: 'contact', stop: true, pos: [0.72, 1.4, 1.52], look: [1.33, 0.95, 2.6] },
  ];
}

/**
 * 止まる場所の番号（0→stops-1、小数）を、道順の点の番号（0→keys-1、小数）へ。
 * 止まる場所の間に通過点があるときは、移動距離（slow の倍率をかけたもの）に比例して割り振り、速さが揃うようにする。
 */
function keyParamTable(keys: Key[]) {
  const at: number[] = [];
  let si = -1;
  let i = 0;
  while (i < keys.length) {
    if (keys[i].stop) {
      si++;
      at[i] = si;
      // 次の止まる場所までの通過点
      let j = i + 1;
      while (j < keys.length && !keys[j].stop) j++;
      if (j < keys.length) {
        const d: number[] = [0];
        for (let k = i + 1; k <= j; k++) {
          const [a, b] = [keys[k - 1].pos, keys[k].pos];
          d.push(d[d.length - 1] + Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) * (keys[k].slow ?? 1));
        }
        const total = d[d.length - 1] || 1;
        for (let k = i + 1; k < j; k++) at[k] = si + d[k - i] / total;
      }
      i = j;
    } else i++;
  }
  return (s: number) => {
    for (let k = 0; k < at.length - 1; k++) {
      if (s <= at[k + 1]) return k + (s - at[k]) / Math.max(1e-6, at[k + 1] - at[k]);
    }
    return at.length - 1;
  };
}

/**
 * 看板（stop 0）から外観（stop 1）までの区間で、カメラと看板の距離が一定の割合で増えていくように、
 * 進み具合（0→1）を道順の点の番号へ割り振る表を作る。
 * 近くでは少し下がるだけで看板が大きく縮んで見え、遠くでは大きく下がっても見た目はあまり変わらないため、
 * 道のりに比例して動かすと動き出しが一瞬で、終わりが間延びして見える。距離の対数で割り振ると、引きの速さが揃って見える
 */
function pullParamTable(curve: CatmullRomCurve3, keyCount: number, outsideKey: number) {
  const N = 240;
  const kps = new Float64Array(N + 1);
  const logD = new Float64Array(N + 1);
  const p = new Vector3();
  const center = new Vector3(SIGN.x, SIGN.y, SIGN.z);
  for (let i = 0; i <= N; i++) {
    const kp = (outsideKey * i) / N;
    curve.getPoint(kp / Math.max(1, keyCount - 1), p);
    kps[i] = kp;
    // 途中で距離が縮む所があっても逆戻りしないよう、それまでの最大値を使う
    logD[i] = Math.max(i > 0 ? logD[i - 1] : -Infinity, Math.log(Math.max(1e-3, p.distanceTo(center))));
  }
  const l0 = logD[0];
  const l1 = logD[N];
  return (s: number) => {
    const goal = l0 + (l1 - l0) * clamp01(s);
    let lo = 0;
    let hi = N;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (logD[mid] < goal) lo = mid;
      else hi = mid;
    }
    const span = logD[hi] - logD[lo];
    const f = span > 1e-9 ? clamp01((goal - logD[lo]) / span) : 0;
    return kps[lo] + (kps[hi] - kps[lo]) * f;
  };
}

/** stop の前後でとどまる幅（スクロール量の割合） */
const HOLD = 0.04;
/**
 * カメラは止まる場所の間を、ばねのように動かす（臨界減衰）。
 * 指数の追従は動き出しがいちばん速く、スクロールがスナップで一気に次の場所へ進むと一瞬で着いてしまうため、
 * 止まった状態からゆっくり動き出し、ゆっくり止まるようにする。値が小さいほどゆっくり。
 * 目安（95% まで進む時間）は約 4.7 / 値 秒。区間ごとに道のりの長さと見どころに合わせて変える。
 * [看板→外観, 外観→部屋全体（扉をくぐって入る）, 部屋全体→Works, Works→About, About→Contact]
 */
const SEGMENT_OMEGA = [1.9, 1.05, 1.55, 1.55, 1.55];
/** 道順の位置（0→stops-1、小数）での、ばねの速さ */
function omegaAt(s: number) {
  const i = Math.max(0, Math.min(SEGMENT_OMEGA.length - 1, Math.floor(s)));
  return SEGMENT_OMEGA[i];
}

/**
 * スクロールの速さの上限。カメラが次の場所へ向かっている間は、同じ向きへのスクロール入力
 * （ホイール・トラックパッド・スワイプ・キー）を捨てる。ためて後から追いつかせることはしない。
 * 残りの道のりがこの値（区間の割合）を切ったら、次の入力を受け付ける。逆向き（戻る）入力はいつでも受け付ける
 */
const SCROLL_GATE_REMAIN = 0.2;
/**
 * カメラの速さの上限（区間/秒）は、止まった状態から1区間だけ進むときの最高速（ω/e）。
 * 1区間ずつの移動（PR #44 の動き）はちょうどこの速さが最高なので見た目は変わらず、
 * 区間の終わり際に次の入力が重なったときだけ、これより速くならないよう抑える
 */
const maxSpeedAt = (s: number) => omegaAt(s) / Math.E;
/** これより遠い移動（ヘッダーのリンクで離れた場所へ移るときなど）はスクロールではないので、速さを抑えない */
const SPEED_CAP_RANGE = 1.5;

const smooth = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

/** スクロール量（0→1）→ 経路上の位置（0→stops-1） */
export function pathParam(p: number, n: number) {
  const seg = n - 1;
  const x = clamp01(p) * seg;
  const i = Math.min(seg - 1, Math.floor(x));
  const local = x - i;
  const h = HOLD * seg;
  // 区間の両端 h ぶんはとどまり、その間をなめらかに移る
  const t = clamp01((local - h) / (1 - 2 * h));
  return i + smooth(t);
}

export interface AtelierOptions {
  canvas: HTMLCanvasElement;
  getProgress: () => number;
  /**
   * 看板の文字の枠が画面のどこに見えるか（CSS px）と、道順の位置（0 が看板の前）を知らせる。
   * オープニングの筆の文字を、この枠にぴったり重ねて描くのに使う（重なりが見える間だけ呼ぶ）
   */
  onSign?: (rect: ScreenRect, param: number, ready: boolean) => void;
  works: PinnedWork[];
  onStop?: (index: number, nearness: readonly number[]) => void;
  /** 外観と室内が読み込めたとき */
  onIntroDone?: () => void;
  /** 筆が動いている最中か。この間は、画面が止まりうる 3D の準備を進めない */
  isBusy?: () => boolean;
  /** カメラが看板の前から離れてよいか（文字を書き終えるまで false） */
  canLeaveSign?: () => boolean;
  /** 描く準備ができたとき（キャンバスを見せてよい） */
  onReady?: () => void;
  /** 道順の場所 i（0 が看板の前）までスクロールを戻す（速さの上限を超えて進んだぶんを捨てるのに使う） */
  scrollToStop?: (i: number) => void;
  /** 道順の場所 i で、ヘッダーと文字の枠に隠れない範囲（CSS px、上端と下端） */
  getClearArea?: (i: number, portrait: boolean) => { top: number; bottom: number };
  /** 動きを抑える設定: カメラは移動させず、いちばん近い場所へ切り替えるだけにする */
  reduceMotion?: boolean;
  /** URL ハッシュ指定などで最初から室内を優先するとき */
  prioritizeRoom?: boolean;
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
    onInvalidate: () => {
      contentChangedAt = performance.now();
      stale = true;
      envStale = true;
      invalidate();
    },
  });

  // 外観と室内が読み込めるまでは、オープニングの白い画面を外さない
  let assetsReady = false;
  atelier.ready.then(() => {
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
  let keys: Key[] = [];
  let stops: Stop[] = [];
  let nearBuf: number[] = [];
  let toKey: (s: number) => number = (s) => s;
  let doorKey = 1;
  let roomStopIndex = 2;
  let worksStopIndex = 3;
  let posCurve: CatmullRomCurve3;
  let lookCurve: CatmullRomCurve3;
  // 大きさはキャンバスの見た目の大きさ（CSS で画面のいちばん大きい高さ 100lvh に固定）から取る。
  // スマホのブラウザは、スクロールで下のバーが出入りするたびに window の高さが変わるが、
  // それに合わせると縦横比が変わって家や部屋が伸び縮みして見えるため
  let sizeW = 0;
  let sizeH = 0;
  let signOverlaySettled = false;
  /**
   * 場所ごとの、画面の縦のずらし（CSS px、+ で下へ）。見せたいものが、ヘッダーと文字の枠に隠れない範囲の中央に来るようにする。
   * 看板の前（場所 0）はヘッダーを出さず、筆の文字と重ねるので 0 のまま
   */
  let viewShift: number[] = [];
  const measureShift = () => {
    const portrait = isPortraitViewport(sizeW, sizeH);
    viewShift = stops.map((_, i) => {
      if (i === 0 || !opts.getClearArea) return 0;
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
    keys = keysFor(
      portrait,
      worksStop(opts.works.length, camera.fov, camera.aspect, portrait),
      signStop(camera.fov, camera.aspect),
    );
    stops = keys.filter((k) => k.stop);
    nearBuf = new Array(stops.length).fill(0);
    doorKey = keys.findIndex((k) => k.id === 'approach');
    roomStopIndex = stops.findIndex((s) => s.id === 'room');
    worksStopIndex = stops.findIndex((s) => s.id === 'works');
    posCurve = new CatmullRomCurve3(keys.map((s) => new Vector3(...s.pos)), false, 'centripetal');
    lookCurve = new CatmullRomCurve3(keys.map((s) => new Vector3(...s.look)), false, 'centripetal');
    const toKeyByStop = keyParamTable(keys);
    const outsideKey = keys.findIndex((k) => k.id === 'outside');
    const toPullKey = pullParamTable(posCurve, keys.length, outsideKey);
    toKey = (s) => (s < 1 ? toPullKey(s) : toKeyByStop(s));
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
    if (Math.abs(cur - worksStopIndex) > 0.3 || sizeW <= 0 || sizeH <= 0) return null;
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
  const isAtAtelier = () => !opts.reduceMotion && Math.abs(cur - roomStopIndex) <= 0.35;
  const canPanAtAtelier = () =>
    isAtAtelier() && !isOverlayBlocking() && !rootEl.classList.contains('is-menu-open');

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

  // ---- スクロールの速さの上限（上限を超えた入力は捨てる） ----
  /** カメラがまだ向かっている向き（+1 先へ／-1 戻る／0 ほぼ着いた） */
  const travelDir = () => {
    if (opts.reduceMotion) return 0;
    const d = pathParam(opts.getProgress(), stops.length) - cur;
    return Math.abs(d) < SCROLL_GATE_REMAIN ? 0 : Math.sign(d);
  };
  const gateActive = () =>
    !disposed && !isOverlayBlocking() && !rootEl.classList.contains('is-menu-open') && rootEl.classList.contains('is-atelier');
  /** dir（+1 先へ／-1 戻る）の入力を捨てるべきか */
  const shouldDrop = (dir: number) => dir !== 0 && gateActive() && travelDir() === dir;

  const onGateWheel = (e: WheelEvent) => {
    if (e.ctrlKey || Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
    if (shouldDrop(Math.sign(e.deltaY)) && e.cancelable) e.preventDefault();
  };
  let gateTouchY = 0;
  let gateTouchX = 0;
  const onGateTouchStart = (e: TouchEvent) => {
    if (e.touches.length !== 1) return;
    gateTouchY = e.touches[0].clientY;
    gateTouchX = e.touches[0].clientX;
  };
  const onGateTouchMove = (e: TouchEvent) => {
    if (e.touches.length !== 1) return;
    const t = e.touches[0];
    const dy = gateTouchY - t.clientY; // 指を上へ払う（+）と先へ進む
    const dx = gateTouchX - t.clientX;
    gateTouchY = t.clientY;
    gateTouchX = t.clientX;
    if (Math.abs(dy) <= Math.abs(dx)) return;
    if (e.target instanceof Element && e.target.closest('.site-header, .contact')) return;
    if (shouldDrop(Math.sign(dy)) && e.cancelable) e.preventDefault();
  };
  const FORWARD_KEYS = new Set(['ArrowDown', 'PageDown', 'End']);
  const BACK_KEYS = new Set(['ArrowUp', 'PageUp', 'Home']);
  const onGateKey = (e: KeyboardEvent) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const el = e.target;
    if (el instanceof Element && el.closest('input, textarea, select, [contenteditable]')) return;
    let dir = 0;
    if (e.key === ' ') dir = e.shiftKey ? -1 : 1;
    else if (FORWARD_KEYS.has(e.key)) dir = 1;
    else if (BACK_KEYS.has(e.key)) dir = -1;
    if (shouldDrop(dir)) e.preventDefault();
  };
  window.addEventListener('wheel', onGateWheel, { passive: false });
  window.addEventListener('touchstart', onGateTouchStart, { passive: true });
  window.addEventListener('touchmove', onGateTouchMove, { passive: false });
  window.addEventListener('keydown', onGateKey);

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

  // 入力を捨てきれなかったとき（スクロールの慣性中のスワイプなど、取り消せない入力）の受け皿。
  // カメラの位置から許す範囲（向かっている場所の次の場所まで）より先へスクロールが進んだら、その場所へ戻す。
  // ヘッダーのリンクや戻る／進むで離れた場所へ移るときは、カメラが着くまで対象外にする
  let jumpBypass = false;
  const onAnchorClick = (e: MouseEvent) => {
    const a = e.target instanceof Element ? e.target.closest('a[href*="#"]') : null;
    if (a) jumpBypass = true;
  };
  const onHistoryJump = () => {
    jumpBypass = true;
  };
  const clampScroll = () => {
    if (opts.reduceMotion || jumpBypass || !opts.scrollToStop || !gateActive()) return;
    const t = pathParam(opts.getProgress(), stops.length);
    const maxStop = Math.min(stops.length - 1, Math.floor(cur + SCROLL_GATE_REMAIN) + 1);
    const minStop = Math.max(0, Math.ceil(cur - SCROLL_GATE_REMAIN) - 1);
    if (t > maxStop + 0.02) opts.scrollToStop(maxStop);
    else if (t < minStop - 0.02) opts.scrollToStop(minStop);
  };
  const onScroll = () => {
    clampScroll();
    wake();
  };
  document.addEventListener('click', onAnchorClick, true);
  window.addEventListener('hashchange', onHistoryJump);
  window.addEventListener('popstate', onHistoryJump);
  const onVisibilityChange = () => {
    if (!document.hidden) invalidate();
  };

  // Contact パネルが閉じたときに未反映の変更があれば再開する
  const classObserver = new MutationObserver(() => {
    if (!isOverlayBlocking() && dirty) wake();
  });
  classObserver.observe(rootEl, { attributes: true, attributeFilter: ['class'] });

  window.addEventListener('resize', resize, { passive: true });
  window.addEventListener('scroll', onScroll, { passive: true });
  document.addEventListener('visibilitychange', onVisibilityChange);
  if (!coarse) {
    window.addEventListener('pointermove', onPointerMove, { passive: true });
  }

  let cur = pathParam(opts.getProgress(), stops.length);
  if (opts.reduceMotion) cur = Math.round(cur);
  /** cur の速さ（ばねで使う） */
  let curVel = 0;

  const pos = new Vector3();
  const look = new Vector3();
  const right = new Vector3();
  const up = new Vector3();
  const panTarget = new Vector3();
  const WORLD_UP = new Vector3(0, 1, 0);
  const corner = new Vector3();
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
  let ready = false;

  const hidden = () => !ready || cur < COVER_END;
  /** 画面を描く番を譲り、筆が動いている間は待つ */
  const breathe = async () => {
    do await new Promise((r) => setTimeout(r, 8));
    while (!disposed && (document.hidden || isOverlayBlocking() || opts.isBusy?.()));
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
        await breathe();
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
          await warmOnce();
        }
        await breathe();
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
      warming = false;
    }
  };
  const markReady = () => {
    ready = true;
    opts.onReady?.();
    invalidate();
  };

  let quiet = 0;
  let wasReady = false;
  let lastCursor = '';

  function frame(now: number) {
    raf = 0;
    if (disposed || document.hidden || isOverlayBlocking()) return;

    const dt = Math.min(0.05, Math.max(0.001, (now - last) / 1000));
    last = now;

    const n = stops.length;
    const goal = opts.reduceMotion ? Math.round(pathParam(opts.getProgress(), n)) : pathParam(opts.getProgress(), n);
    // 文字を書き終え、3D の準備が済むまでは、看板の前で待つ
    const held = cur < COVER_END && (!ready || opts.canLeaveSign?.() === false);
    const target = held ? 0 : goal;
    const prev = cur;
    if (jumpBypass && Math.abs(target - cur) < SCROLL_GATE_REMAIN) jumpBypass = false;
    if (opts.reduceMotion) {
      cur = target;
      curVel = 0;
    } else {
      // 臨界減衰のばね（その刻みの間は目標が動かないとして厳密に解く）。
      // 区間の速さは、今いる位置と目標のうち手前側の区間で決める（入室の途中で戻っても同じ速さのまま）
      const e0 = cur - target;
      const w = omegaAt(Math.min(cur, target));
      const k = Math.exp(-w * dt);
      const c = curVel + w * e0;
      cur = target + (e0 + c * dt) * k;
      curVel = (curVel - w * c * dt) * k;
      // スクロールで進むときは、カメラの速さに上限を設ける（どんなに速くスクロールしても、この速さまで）
      if (Math.abs(e0) <= SPEED_CAP_RANGE) {
        const vMax = maxSpeedAt(Math.min(prev, target));
        const maxStep = vMax * dt;
        if (Math.abs(cur - prev) > maxStep) cur = prev + Math.sign(cur - prev) * maxStep;
        if (Math.abs(curVel) > vMax) curVel = Math.sign(curVel) * vMax;
      }
      cur = Math.min(n - 1, Math.max(0, cur));
      if (Math.abs(target - cur) < 1e-4 && Math.abs(curVel) < 1e-3) {
        cur = target;
        curVel = 0;
      }
    }

    // 看板の前（筆で文字を書いている間）は揺らさない。筆の文字を 3D の看板の文字にぴったり重ねるため
    const swayAmt = opts.reduceMotion ? 0 : 0.06 * smooth(clamp01((cur - 0.15) / 0.5));
    const sx = sway.x;
    const sy = sway.y;
    if (swayAmt > 0) {
      const sk = 1 - Math.exp(-dt * 2.5);
      sway.x += (pointer.x - sway.x) * sk;
      sway.y += (pointer.y - sway.y) * sk;
      if (Math.abs(pointer.x - sway.x) < 1e-4) sway.x = pointer.x;
      if (Math.abs(pointer.y - sway.y) < 1e-4) sway.y = pointer.y;
    } else {
      sway.x = pointer.x;
      sway.y = pointer.y;
    }

    if (!isAtAtelier()) panTargetYaw = 0;
    const prevPan = panYaw;
    const panFollow = panDragging ? PAN_FOLLOW_DRAG : PAN_FOLLOW_RETURN;
    panYaw += (panTargetYaw - panYaw) * (1 - Math.exp(-dt * panFollow));
    if (Math.abs(panTargetYaw - panYaw) < 1e-4) panYaw = panTargetYaw;

    const readyNow = ready;
    const swayMoved = swayAmt > 0 && (Math.abs(sway.x - sx) > 1e-4 || Math.abs(sway.y - sy) > 1e-4);
    const panMoved = Math.abs(panYaw - prevPan) > 1e-4;
    // 映り込みの写し取りは一瞬画面が止まるので、カメラが止まっているときに行う
    const atRest = cur === target && curVel === 0;
    const reflect = envStale && atRest && !hidden() && now - contentChangedAt > ENV_SETTLE;
    const needRender = reflect || readyNow !== wasReady || cur !== prev || swayMoved || panMoved || dirty;

    if (needRender) {
      const kp = toKey(cur);
      const u = kp / Math.max(1, keys.length - 1);
      posCurve.getPoint(u, pos);
      lookCurve.getPoint(u, look);

      // 扉へ近づく途中から内側へ開きはじめ、くぐる手前で開ききる
      atelier.setDoor(smooth(clamp01((kp - doorKey + 0.45) / 0.95)));
      // 部屋の全体が見える場所（room）まで来たら外観は隠す（窓の外は写真の板が見せる）。
      // それより手前では、足もとに扉の敷居や外の床が見えるので残しておく。
      // 逆に扉をくぐるまでは、窓の外の大きな写真の板（約 17m×11m）を隠して描く量を減らす
      atelier.setOutside(kp < doorKey + 2.9);
      atelier.setWindowView(kp > doorKey);

      camera.setViewOffset(sizeW, sizeH, 0, -shiftAt(cur), sizeW, sizeH);
      camera.position.copy(pos);
      camera.lookAt(look);
      if (swayAmt > 1e-5) {
        right.set(1, 0, 0).applyQuaternion(camera.quaternion);
        up.set(0, 1, 0).applyQuaternion(camera.quaternion);
        camera.position.addScaledVector(right, sway.x * swayAmt).addScaledVector(up, -sway.y * swayAmt * 0.6);
        camera.lookAt(look);
      }
      // 室内の横スワイプ見回し: ワールド上方向（Y軸）まわりに視線方向を回転させ、壁の垂直を傾けずに見渡す
      if (Math.abs(panYaw) > 1e-4) {
        panTarget.copy(look).sub(camera.position).applyAxisAngle(WORLD_UP, panYaw).add(camera.position);
        camera.lookAt(panTarget);
      }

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
      for (let i = 0; i < stops.length; i++) {
        nearBuf[i] = clamp01(1 - Math.abs(cur - i) / 0.35);
      }
      opts.onStop(Math.round(cur), nearBuf);
    }

    const stillMoving =
      dirty ||
      (envStale && !hidden()) ||
      Math.abs(target - cur) > 1e-4 ||
      Math.abs(curVel) > 1e-3 ||
      Math.abs(panTargetYaw - panYaw) > 1e-4 ||
      (swayAmt > 0 && (Math.abs(pointer.x - sway.x) > 1e-3 || Math.abs(pointer.y - sway.y) > 1e-3));

    // 止まったら少し（0.12 秒）だけ回して止める。次はスクロール・マウス・リサイズ・画像の読み込み完了で wake() が起こす
    quiet = stillMoving ? 0 : quiet + dt;
    if (stillMoving || quiet < 0.12) {
      raf = requestAnimationFrame(frame);
    }
  }

  wake();

  const api = {
    renderNow() {
      invalidate();
    },
    get param() {
      return cur;
    },
    dispose() {
      disposed = true;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      classObserver.disconnect();
      window.removeEventListener('resize', resize);
      window.removeEventListener('scroll', onScroll);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('touchstart', onTouchStart);
      window.removeEventListener('touchmove', onTouchMove);
      window.removeEventListener('touchend', onTouchEnd);
      window.removeEventListener('touchcancel', onTouchEnd);
      window.removeEventListener('wheel', onGateWheel);
      window.removeEventListener('touchstart', onGateTouchStart);
      window.removeEventListener('touchmove', onGateTouchMove);
      window.removeEventListener('keydown', onGateKey);
      document.removeEventListener('click', onAnchorClick, true);
      window.removeEventListener('hashchange', onHistoryJump);
      window.removeEventListener('popstate', onHistoryJump);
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
