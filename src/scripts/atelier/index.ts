// アトリエの空間を描き、スクロール量に合わせてカメラを部屋の中で動かす。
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
import { EXTERIOR_SRC, ROOM, preloadExterior } from './exterior';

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
 * カメラの道順。stop: true の点で止まり（文字を出す）、その間の点は通り過ぎるだけ。
 * 外観 → 扉へ近づく → 扉をくぐる → 部屋全体 → 壁の作品 → イーゼル → 棚の封筒。
 */
interface Key extends Stop {
  stop?: boolean;
}
function keysFor(portrait: boolean, works: Stop): Key[] {
  const door = ROOM.z1;
  if (!portrait) {
    return [
      { id: 'outside', stop: true, pos: [0.05, 2.05, door + 7.6], look: [0.05, 1.95, door] },
      { id: 'approach', pos: [0.05, 1.6, door + 3.0], look: [0.05, 1.3, door] },
      { id: 'threshold', pos: [0.05, 1.5, door + 0.35], look: [0.05, 1.2, door - 3] },
      { id: 'inside', pos: [0.4, 1.58, door - 0.7], look: [0, 1.05, -1.35] },
      { id: 'room', stop: true, pos: [1.25, 1.7, 1.35], look: [-0.15, 0.95, -1.35] },
      { ...works, stop: true },
      { id: 'about', stop: true, pos: [0.45, 1.38, 1.15], look: [1.5, 1.22, -0.62] },
      { id: 'contact', stop: true, pos: [-1.2, 1.45, 1.25], look: [-2.45, 0.95, 0.4] },
    ];
  }
  return [
    { id: 'outside', stop: true, pos: [0.05, 2.0, door + 10], look: [0.05, 1.75, door] },
    { id: 'approach', pos: [0.05, 1.6, door + 3.4], look: [0.05, 1.35, door] },
    { id: 'threshold', pos: [0.05, 1.5, door + 0.35], look: [0.05, 1.2, door - 3] },
    { id: 'inside', pos: [0.35, 1.6, door - 0.4], look: [0, 1.05, -1.35] },
    { id: 'room', stop: true, pos: [1.0, 1.75, 1.9], look: [-0.1, 0.95, -1.35] },
    { ...works, stop: true },
    { id: 'about', stop: true, pos: [0.3, 1.5, 1.75], look: [1.72, 0.98, -0.5] },
    { id: 'contact', stop: true, pos: [-0.95, 1.55, 1.15], look: [-2.4, 0.85, 0.5] },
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

/**
 * 外観から扉をくぐるまでを、Blender で描いた写真の連番で見せる。横長と縦長で道順と画角が違うので、別の連番を使う。
 * 連番は道順の点の番号 kp = 0 → kpEnd を等間隔に count 枚。kpEnd の手前で 3D の部屋へ切り替える。
 */
export interface PhotoSequence {
  canvas: HTMLCanvasElement;
  count: number;
  kpEnd: number;
  src: (i: number, portrait: boolean) => string;
}

/** 連番の画像を読み込みながら、2D キャンバスに今のコマを描く */
function sequencePlayer(seq: PhotoSequence, portrait: boolean, onLoad: () => void) {
  const imgs: (HTMLImageElement | null)[] = new Array(seq.count).fill(null);
  const ctx = seq.canvas.getContext('2d');
  let drawn = -1;
  let next = 0;
  const loadNext = () => {
    if (next >= seq.count) return;
    const i = next++;
    const im = new Image();
    im.decoding = 'async';
    im.src = seq.src(i, portrait);
    im.decode()
      .then(() => {
        imgs[i] = im;
        drawn = -1; // 近いコマで代えていたかもしれないので描き直す
        onLoad();
      })
      .catch(() => undefined)
      .finally(loadNext);
  };
  // 先頭から順に、6 本ずつ並べて読み込む
  for (let k = 0; k < 6; k++) loadNext();
  const resize = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    seq.canvas.width = Math.round(window.innerWidth * dpr);
    seq.canvas.height = Math.round(window.innerHeight * dpr);
    drawn = -1;
  };
  resize();
  return {
    resize,
    /** kp のコマを描く。まだ読めていなければ、読めている近くのコマで代える */
    draw(kp: number) {
      if (!ctx) return;
      const want = Math.round(clamp01(kp / seq.kpEnd) * (seq.count - 1));
      let i = -1;
      for (let d = 0; d < seq.count; d++) {
        if (want - d >= 0 && imgs[want - d]) {
          i = want - d;
          break;
        }
        if (want + d < seq.count && imgs[want + d]) {
          i = want + d;
          break;
        }
      }
      const im = imgs[i];
      if (!im || drawn === i) return;
      drawn = i;
      // 画面いっぱいに（はみ出す側を切る）
      const cw = seq.canvas.width;
      const ch = seq.canvas.height;
      const s = Math.max(cw / im.naturalWidth, ch / im.naturalHeight);
      const w = im.naturalWidth * s;
      const h = im.naturalHeight * s;
      ctx.drawImage(im, (cw - w) / 2, (ch - h) / 2, w, h);
    },
  };
}

export interface AtelierOptions {
  canvas: HTMLCanvasElement;
  getProgress: () => number;
  title: string;
  works: PinnedWork[];
  onStop?: (index: number, nearness: number[]) => void;
  /** 外観が描き終わったとき（スクロールの案内を出す） */
  onIntroDone?: () => void;
  /** 最初のコマを描いたとき（キャンバスを見せてよい） */
  onReady?: () => void;
  /** 動きを抑える設定: カメラは移動させず、いちばん近い場所へ切り替えるだけにする */
  reduceMotion?: boolean;
  /** 外観を写真の連番で見せる（横長と縦長で別の連番） */
  sequence?: PhotoSequence;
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
  // 外は白い紙の上に描いた絵として見せる（オープニングの白からそのまま続く）
  const bg = new Color(0xffffff);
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
  let portraitNow = window.innerWidth / window.innerHeight < 0.9;
  // 写真の連番は、いまの向き（横長・縦長）のものを必要になってから読み込む
  const players: Partial<Record<'land' | 'port', ReturnType<typeof sequencePlayer>>> = {};
  const playerNow = () => {
    if (!opts.sequence) return null;
    const k = portraitNow ? 'port' : 'land';
    return (players[k] ??= sequencePlayer(opts.sequence, portraitNow, () => (dirty = true)));
  };
  const usePhoto = () => !!opts.sequence;
  // 外観が読み込めるまでは白い紙のまま待ち、そろってから描きはじめる
  let exteriorReady = false;
  atelier.ready.then(() => {
    exteriorReady = true;
    dirty = true;
  });
  scene.add(atelier.root);

  const camera = new PerspectiveCamera(38, 1, 0.02, 80);
  let keys: Key[] = [];
  let stops: Stop[] = [];
  let toKey: (s: number) => number = (s) => s;
  let doorKey = 1;
  let posCurve: CatmullRomCurve3;
  let lookCurve: CatmullRomCurve3;
  const resize = () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    const portrait = w / h < 0.9;
    portraitNow = portrait;
    players.land?.resize();
    players.port?.resize();
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = portrait ? 52 : 38;
    camera.updateProjectionMatrix();
    keys = keysFor(portrait, worksStop(opts.works.length, camera.fov, camera.aspect, portrait));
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
    if (Math.abs(cur - 2) > 0.3) return null;
    ndc.set((e.clientX / window.innerWidth) * 2 - 1, -(e.clientY / window.innerHeight) * 2 + 1);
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
  let introT = 0;
  let introDone = false;
  let fillNow = 0;
  let drawNow = 0;
  let photoAlpha = -1;
  let ready = false;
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

    // 外観は、白い紙の上に輪郭線がささっと描かれ（1.3秒）、続いて色が入る（0.7秒）
    const tPrev = introT;
    if (exteriorReady) introT = opts.reduceMotion ? 3 : Math.min(3, introT + dt);
    if (introT !== tPrev) {
      const draw = clamp01((introT - 0.15) / 1.3);
      const fill = clamp01((introT - 1.25) / 0.7);
      drawNow = draw < 1 ? draw * (2 - draw) : 1;
      fillNow = smooth(fill);
      atelier.setIntro(drawNow, fillNow, usePhoto());
      if (introT >= 2 && !introDone) {
        introDone = true;
        opts.onIntroDone?.();
      }
    }
    const moving = introT !== tPrev || cur !== prev || Math.abs(sway.x - sx) > 1e-4 || Math.abs(sway.y - sy) > 1e-4 || dirty;
    quiet = moving ? 0 : quiet + dt;
    // 止まって 0.5 秒たったら描き直さない（電池と処理を節約）
    if (quiet < 0.5) {
      const kp = toKey(cur);
      const u = kp / (keys.length - 1);
      posCurve.getPoint(u, pos);
      lookCurve.getPoint(u, look);
      // 扉へ近づいていく途中から扉が内側へ開きはじめ、くぐる手前で開ききる
      atelier.setDoor(smooth(clamp01((kp - doorKey + 0.45) / 0.95)));
      // 写真の連番: 塗りの段で浮かび上がり、扉をくぐったところで 3D の部屋へ溶けて切り替わる
      let handoff = 1;
      const player = playerNow();
      if (player && opts.sequence) {
        const end = opts.sequence.kpEnd;
        handoff = smooth(clamp01((kp - (end - 0.3)) / 0.3));
        atelier.setIntro(drawNow, fillNow, true);
        atelier.setHandoff(handoff);
        player.draw(kp);
      }
      const alpha = usePhoto() ? fillNow * (1 - handoff) : 0;
      if (alpha !== photoAlpha) {
        photoAlpha = alpha;
        if (opts.sequence) opts.sequence.canvas.style.opacity = String(alpha);
      }
      // 部屋に入ったら外観（3D）は隠す（窓の外は写真の板が見せる）
      atelier.setOutside(kp < doorKey + 1.5);
      camera.position.copy(pos);
      camera.lookAt(look);
      // 写真の間は見回さない（写真は動かせないので、切り替わってから少しずつ効かせる）
      const swayAmt = opts.reduceMotion ? 0 : 0.06 * (usePhoto() ? handoff : 1);
      right.setFromMatrixColumn(camera.matrixWorld, 0);
      up.setFromMatrixColumn(camera.matrixWorld, 1);
      camera.position.addScaledVector(right, sway.x * swayAmt).addScaledVector(up, -sway.y * swayAmt * 0.6);
      camera.lookAt(look);
      atelier.update(now / 1000);
      // 写真で画面が覆われている間は、3D を描かない
      if (photoAlpha < 1 || !ready) renderer.render(scene, camera);
      dirty = false;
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
