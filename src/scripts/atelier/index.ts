// アトリエの空間を描き、スクロール量に合わせてカメラを動かす。
// 最初は扉の右の看板の文字に寄った場所（sign）。オープニングで白い画面に筆で書いた文字が、実はこの看板の文字で、
// カメラが引くと小屋が現れ、扉をくぐって部屋の中へ入っていく。
// カメラは「止まる場所（stop）」を順にめぐる。stop の前後はスクロールしても少しの間とどまり、
// その間に説明の文字を読めるようにする。表示は目標へなめらかに追いつかせ、急に動かさない。
import {
  CatmullRomCurve3,
  Color,
  Fog,
  Object3D,
  PerspectiveCamera,
  Raycaster,
  Scene,
  SRGBColorSpace,
  Vector2,
  Vector3,
  WebGLRenderer,
} from 'three';
import { buildAtelier, INTERIOR_SRC, layoutWorks, preloadInterior, type PinnedWork } from './scene';
import { EXTERIOR_SRC, ROOM, SIGN, preloadExterior } from './exterior';
import { SIGN_BOARD } from './sign';

/** スマホなど、影と解像度を抑える端末か */
function isLight() {
  const coarse = window.matchMedia('(pointer: coarse)').matches;
  return coarse || Math.min(window.innerWidth, window.innerHeight) < 600;
}

/** 外観と室内の glTF の読み込みを先に始める（オープニングの間に呼ぶ） */
export function preloadAtelier() {
  const light = isLight();
  return Promise.all([
    preloadExterior(light ? EXTERIOR_SRC.light : EXTERIOR_SRC.full),
    preloadInterior(light ? INTERIOR_SRC.light : INTERIOR_SRC.full),
  ]).catch(() => undefined);
}

type V3 = [number, number, number];
export interface Stop {
  id: string;
  pos: V3;
  look: V3;
}

/**
 * 壁の作品をすべて収めるカメラの位置。作品が増えて壁の紙が増えると、そのぶん引いて見る。
 * 下に文字の枠が重なるので、紙の並びは画面の上寄りに置く。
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
  const fitH = (b.y1 - b.y0 + margin * 2) / 2 / (tanV * (portrait ? 0.55 : 0.7));
  const dist = Math.min(3.4, Math.max(1.3, fitW, fitH));
  const lookY = cy - tanV * dist * (portrait ? 0.38 : 0.12);
  // PC は左下に文字の枠があるので、紙の並びを画面の右寄りに置く
  const lookX = portrait ? cx : cx - tanH * dist * 0.28;
  return { id: 'works', pos: [lookX - (portrait ? 0 : 0.12), lookY + 0.02, -2 + dist], look: [lookX, lookY, -2] };
}

/**
 * 看板の文字が画面に大きく収まる場所。文字の枠が横は画面の 62%、縦は 55% に収まる近さ。
 * オープニングで看板の枠まで描くので、板の全体も横 88%・縦 76% に収まるようにする
 */
function signStop(fov: number, aspect: number): Stop {
  const tanV = Math.tan(((fov / 2) * Math.PI) / 180);
  const tanH = tanV * aspect;
  const d = Math.max(
    SIGN.w / (2 * 0.62 * tanH),
    SIGN.h / (2 * 0.55 * tanV),
    SIGN_BOARD.w / (2 * 0.88 * tanH),
    SIGN_BOARD.h / (2 * 0.76 * tanV),
  );
  return { id: 'sign', pos: [SIGN.x, SIGN.y, SIGN.z + d], look: [SIGN.x, SIGN.y, SIGN.z] };
}

/**
 * カメラの道順。stop: true の点で止まり（文字を出す）、その間の点は通り過ぎるだけ。
 * 看板の文字 → 引いて小屋の全体（左手前から） → 扉へ近づく → 扉をくぐる → 部屋全体 → 壁の作品 → イーゼル → 棚の封筒。
 */
interface Key extends Stop {
  stop?: boolean;
}
function keysFor(portrait: boolean, works: Stop, sign: Stop): Key[] {
  const door = ROOM.z1;
  if (!portrait) {
    return [
      { ...sign, stop: true },
      { id: 'pull', pos: [1.1, 1.75, door + 4.2], look: [0.9, 1.9, door] },
      { id: 'outside', stop: true, pos: [-8.6, 1.6, 13.0], look: [0.4, 2.85, 0.6] },
      { id: 'approach', pos: [0.05, 1.6, door + 3.0], look: [0.05, 1.3, door] },
      { id: 'threshold', pos: [0.05, 1.5, door + 0.35], look: [0.05, 1.2, door - 3] },
      { id: 'inside', pos: [0.4, 1.58, door - 0.7], look: [0, 1.05, -1.35] },
      { id: 'room', stop: true, pos: [1.25, 1.7, 1.35], look: [-0.15, 0.95, -1.35] },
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
    { id: 'threshold', pos: [0.05, 1.5, door + 0.35], look: [0.05, 1.2, door - 3] },
    { id: 'inside', pos: [0.35, 1.6, door - 0.4], look: [0, 1.05, -1.35] },
    { id: 'room', stop: true, pos: [1.0, 1.75, 1.9], look: [-0.1, 0.95, -1.35] },
    { ...works, stop: true },
    { id: 'about', stop: true, pos: [0.3, 1.5, 1.75], look: [1.72, 0.98, -0.5] },
    { id: 'contact', stop: true, pos: [0.8, 1.45, 1.6], look: [1.33, 0.92, 2.6] },
  ];
}

/**
 * 止まる場所の番号（0→stops-1、小数）を、道順の点の番号（0→keys-1、小数）へ。
 * 止まる場所の間に通過点があるときは、移動距離に比例して割り振り、速さが揃うようにする。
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
          d.push(d[d.length - 1] + Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]));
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

/** stop の前後でとどまる幅（スクロール量の割合） */
const HOLD = 0.04;
/** 表示が目標に追いつく速さ */
const FOLLOW = 5.5;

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
  title: string;
  /**
   * 毎コマ、看板の文字の枠が画面のどこに見えるか（CSS の px）と、道順の位置（0 が看板の前）を知らせる。
   * オープニングの筆の文字を、この枠にぴったり重ねて描くのに使う
   */
  onSign?: (rect: { x: number; y: number; w: number; h: number }, param: number, ready: boolean) => void;
  works: PinnedWork[];
  onStop?: (index: number, nearness: number[]) => void;
  /** 外観と室内が読み込めたとき */
  onIntroDone?: () => void;
  /** 最初のコマを描いたとき（キャンバスを見せてよい） */
  onReady?: () => void;
  /** 動きを抑える設定: カメラは移動させず、いちばん近い場所へ切り替えるだけにする */
  reduceMotion?: boolean;
}

export function webglAvailable() {
  try {
    return !!document.createElement('canvas').getContext('webgl2');
  } catch {
    return false;
  }
}

export function startAtelier(opts: AtelierOptions) {
  const coarse = window.matchMedia('(pointer: coarse)').matches;
  const light = isLight(); // スマホなど: 画像と解像度を抑える

  const renderer = new WebGLRenderer({ canvas: opts.canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, light ? 1.5 : 2));

  const scene = new Scene();
  // 背景の写真の上の端より上（真上の空）は、空の色で埋める
  const bg = new Color(0xb9d3ef);
  scene.background = bg;
  const fog = new Fog(bg, 40, 90);
  scene.fog = fog;

  // 外観も室内も光と影を画像に焼き込んであるので、照明は置かない

  const atelier = buildAtelier({
    title: opts.title,
    works: opts.works,
    exteriorSrc: light ? EXTERIOR_SRC.light : EXTERIOR_SRC.full,
    interiorSrc: light ? INTERIOR_SRC.light : INTERIOR_SRC.full,
  });
  // 外観が読み込めるまでは、オープニングの白い画面を外さない
  let exteriorReady = false;
  atelier.ready.then(() => {
    exteriorReady = true;
    dirty = true;
    opts.onIntroDone?.();
  });
  scene.add(atelier.root);

  const camera = new PerspectiveCamera(38, 1, 0.02, 80);
  let keys: Key[] = [];
  let stops: Stop[] = [];
  let toKey: (s: number) => number = (s) => s;
  let doorKey = 1;
  let posCurve: CatmullRomCurve3;
  let lookCurve: CatmullRomCurve3;
  // 大きさはキャンバスの見た目の大きさ（CSS で画面のいちばん大きい高さ 100lvh に固定）から取る。
  // スマホのブラウザは、スクロールで下のバーが出入りするたびに window の高さが変わるが、
  // それに合わせると縦横比が変わって家や部屋が伸び縮みして見えるため
  let sizeW = 0;
  let sizeH = 0;
  const resize = () => {
    const w = opts.canvas.clientWidth || window.innerWidth;
    const h = opts.canvas.clientHeight || window.innerHeight;
    if (w === sizeW && h === sizeH) return;
    sizeW = w;
    sizeH = h;
    const portrait = w / h < 0.9;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = portrait ? 52 : 38;
    camera.updateProjectionMatrix();
    keys = keysFor(portrait, worksStop(opts.works.length, camera.fov, camera.aspect, portrait), signStop(camera.fov, camera.aspect));
    stops = keys.filter((k) => k.stop);
    toKey = keyParamTable(keys);
    doorKey = keys.findIndex((k) => k.id === 'approach');
    posCurve = new CatmullRomCurve3(keys.map((s) => new Vector3(...s.pos)), false, 'centripetal');
    lookCurve = new CatmullRomCurve3(keys.map((s) => new Vector3(...s.look)), false, 'centripetal');
    dirty = true;
  };
  let dirty = true;
  resize();
  window.addEventListener('resize', resize, { passive: true });

  // マウスの位置で、ほんの少しだけ見回す（PC のみ）
  const pointer = { x: 0, y: 0 };
  const sway = { x: 0, y: 0 };
  if (!coarse) {
    window.addEventListener(
      'pointermove',
      (e) => {
        pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
        pointer.y = (e.clientY / window.innerHeight) * 2 - 1;
      },
      { passive: true },
    );
  }

  // 壁に貼った作品は、押すとその作品のページへ（作品の前に来ているときだけ）
  const ray = new Raycaster();
  const ndc = new Vector2();
  const hitWork = (e: PointerEvent | MouseEvent): string | null => {
    if (Math.abs(cur - stops.findIndex((s) => s.id === 'works')) > 0.3) return null;
    const r = opts.canvas.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(atelier.pinned, true)[0];
    let o: Object3D | null = hit?.object ?? null;
    while (o && !o.userData.href) o = o.parent;
    return (o?.userData.href as string | undefined) ?? null;
  };
  opts.canvas.addEventListener('click', (e) => {
    const href = hitWork(e);
    if (href) location.href = href;
  });
  if (!coarse) {
    window.addEventListener(
      'pointermove',
      (e) => {
        if (e.target === opts.canvas) opts.canvas.style.cursor = hitWork(e) ? 'pointer' : '';
      },
      { passive: true },
    );
  }

  let cur = pathParam(opts.getProgress(), stops.length);
  const pos = new Vector3();
  const look = new Vector3();
  const right = new Vector3();
  const up = new Vector3();
  let last = performance.now();
  let raf = 0;
  let quiet = 0;
  let ready = false;
  let wasReady = false;
  const corner = new Vector3();
  const signRect = { x: 0, y: 0, w: 0, h: 0 };
  if (opts.reduceMotion) cur = Math.round(cur);

  function frame() {
    const now = performance.now();
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const n = stops.length;
    const target = pathParam(opts.getProgress(), n);
    const k = 1 - Math.exp(-dt * FOLLOW);
    const prev = cur;
    if (opts.reduceMotion) cur = Math.round(target);
    else cur += (target - cur) * k;
    if (Math.abs(target - cur) < 1e-4) cur = target;
    const sx = sway.x;
    const sy = sway.y;
    sway.x += (pointer.x - sway.x) * (1 - Math.exp(-dt * 2.5));
    sway.y += (pointer.y - sway.y) * (1 - Math.exp(-dt * 2.5));

    const readyNow = exteriorReady && ready;
    const moving = readyNow !== wasReady || cur !== prev || Math.abs(sway.x - sx) > 1e-4 || Math.abs(sway.y - sy) > 1e-4 || dirty;
    quiet = moving ? 0 : quiet + dt;
    // 止まって 0.5 秒たったら描き直さない（電池と処理を節約）
    if (quiet < 0.5) {
      const kp = toKey(cur);
      const u = kp / (keys.length - 1);
      posCurve.getPoint(u, pos);
      lookCurve.getPoint(u, look);
      // 扉へ近づいていく途中から扉が内側へ開きはじめ、くぐる手前で開ききる
      atelier.setDoor(smooth(clamp01((kp - doorKey + 0.45) / 0.95)));
      // 部屋の全体が見える場所（room）まで来たら外観は隠す（窓の外は写真の板が見せる）。
      // それより手前では、足もとに扉の敷居や外の床が見えるので残しておく
      atelier.setOutside(kp < doorKey + 2.9);
      camera.position.copy(pos);
      camera.lookAt(look);
      // 看板の前（筆で文字を書いている間）は揺らさない。文字を画面の文字にぴったり重ねるため
      const swayAmt = opts.reduceMotion ? 0 : 0.06 * smooth(clamp01((cur - 0.15) / 0.5));
      right.setFromMatrixColumn(camera.matrixWorld, 0);
      up.setFromMatrixColumn(camera.matrixWorld, 1);
      camera.position.addScaledVector(right, sway.x * swayAmt).addScaledVector(up, -sway.y * swayAmt * 0.6);
      camera.lookAt(look);
      atelier.update(now / 1000);
      renderer.render(scene, camera);
      dirty = false;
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
      wasReady = readyNow;
      opts.onSign?.(signRect, cur, readyNow);
      if (!ready) {
        ready = true;
        opts.onReady?.();
      }
    }
    // どの stop の近くにいるか（文字の出し入れに使う）
    if (opts.onStop) {
      const near = stops.map((_, i) => clamp01(1 - Math.abs(cur - i) / 0.35));
      opts.onStop(Math.round(cur), near);
    }
    raf = requestAnimationFrame(frame);
  }
  raf = requestAnimationFrame(frame);

  const api = {
    renderNow() {
      dirty = true;
    },
    get param() {
      return cur;
    },
    dispose() {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
      atelier.dispose();
      renderer.dispose();
    },
  };
  if (new URLSearchParams(location.search).has('atelier-debug')) {
    (window as unknown as { __atelier: unknown }).__atelier = api;
  }
  return api;
}
