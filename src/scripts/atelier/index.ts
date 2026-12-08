// アトリエの空間を描き、スクロール量に合わせてカメラを部屋の中で動かす。
// カメラは「止まる場所（stop）」を順にめぐる。stop の前後はスクロールしても少しの間とどまり、
// その間に説明の文字を読めるようにする。表示は目標へなめらかに追いつかせ、急に動かさない。
import {
  CatmullRomCurve3,
  Color,
  DirectionalLight,
  Fog,
  HemisphereLight,
  PCFShadowMap,
  PerspectiveCamera,
  Scene,
  SRGBColorSpace,
  Vector3,
  WebGLRenderer,
} from 'three';
import { buildAtelier, PAPER } from './scene';

type V3 = [number, number, number];
export interface Stop {
  id: string;
  pos: V3;
  look: V3;
}

/** PC（横長）と、スマホ（縦長）の止まる場所 */
function stopsFor(portrait: boolean): Stop[] {
  const top = PAPER.y;
  if (!portrait) {
    return [
      { id: 'hero', pos: [0, top + 0.46, PAPER.z + 0.004], look: [0, top, PAPER.z] },
      { id: 'room', pos: [1.25, 1.7, 1.35], look: [-0.15, 0.95, -1.35] },
      { id: 'works', pos: [-0.25, 1.52, -0.3], look: [0.12, 1.55, -2] },
      { id: 'about', pos: [0.6, 1.32, 0.95], look: [1.85, 1.2, -0.62] },
      { id: 'contact', pos: [-1.2, 1.45, 1.25], look: [-2.45, 0.95, 0.4] },
    ];
  }
  return [
    { id: 'hero', pos: [0, top + 0.45, PAPER.z + 0.004], look: [0, top, PAPER.z] },
    { id: 'room', pos: [1.0, 1.75, 1.9], look: [-0.1, 0.95, -1.35] },
    { id: 'works', pos: [-0.42, 1.5, -0.95], look: [-0.42, 1.56, -2] },
    { id: 'about', pos: [0.55, 1.35, 1.25], look: [1.72, 1.12, -0.5] },
    { id: 'contact', pos: [-0.95, 1.55, 1.15], look: [-2.4, 0.85, 0.5] },
  ];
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
  coverSrc: string;
  onStop?: (index: number, nearness: number[]) => void;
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
  const small = Math.min(window.innerWidth, window.innerHeight) < 600;
  const light = coarse || small; // スマホなど: 影と解像度を抑える

  const renderer = new WebGLRenderer({ canvas: opts.canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, light ? 1.5 : 2));
  renderer.shadowMap.enabled = !light;
  renderer.shadowMap.type = PCFShadowMap;

  const scene = new Scene();
  const bg = new Color(0xf6f5f2);
  scene.background = bg;
  scene.fog = new Fog(bg, 3.2, 8.5);

  const hemi = new HemisphereLight(0xffffff, 0xe4e1da, 2.9);
  scene.add(hemi);
  const sun = new DirectionalLight(0xffffff, 1.3);
  sun.position.set(-3.6, 3.4, 0.6);
  sun.target.position.set(0, 0.6, -1.2);
  scene.add(sun, sun.target);
  if (!light) {
    sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024);
    sun.shadow.camera.left = -3;
    sun.shadow.camera.right = 3;
    sun.shadow.camera.top = 3;
    sun.shadow.camera.bottom = -3;
    sun.shadow.camera.near = 0.5;
    sun.shadow.camera.far = 9;
    sun.shadow.bias = -0.0006;
    sun.shadow.normalBias = 0.01;
    sun.shadow.radius = 4;
  }

  const atelier = buildAtelier({
    shadows: !light,
    title: opts.title,
    coverSrc: opts.coverSrc,
    portrait: window.innerWidth / window.innerHeight < 0.9,
  });
  scene.add(atelier.root);

  const camera = new PerspectiveCamera(38, 1, 0.02, 20);
  let stops: Stop[] = [];
  let posCurve: CatmullRomCurve3;
  let lookCurve: CatmullRomCurve3;
  const resize = () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    const portrait = w / h < 0.9;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = portrait ? 52 : 38;
    camera.updateProjectionMatrix();
    stops = stopsFor(portrait);
    posCurve = new CatmullRomCurve3(stops.map((s) => new Vector3(...s.pos)), false, 'centripetal');
    lookCurve = new CatmullRomCurve3(stops.map((s) => new Vector3(...s.look)), false, 'centripetal');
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

  let cur = pathParam(opts.getProgress(), stopsFor(false).length);
  const pos = new Vector3();
  const look = new Vector3();
  const right = new Vector3();
  const up = new Vector3();
  let last = performance.now();
  let raf = 0;
  let quiet = 0;

  function frame() {
    const now = performance.now();
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const n = stops.length;
    const target = pathParam(opts.getProgress(), n);
    const k = 1 - Math.exp(-dt * FOLLOW);
    const prev = cur;
    cur += (target - cur) * k;
    if (Math.abs(target - cur) < 1e-4) cur = target;
    const sx = sway.x;
    const sy = sway.y;
    sway.x += (pointer.x - sway.x) * (1 - Math.exp(-dt * 2.5));
    sway.y += (pointer.y - sway.y) * (1 - Math.exp(-dt * 2.5));

    const moving = cur !== prev || Math.abs(sway.x - sx) > 1e-4 || Math.abs(sway.y - sy) > 1e-4 || dirty;
    quiet = moving ? 0 : quiet + dt;
    // 止まって 0.5 秒たったら描き直さない（電池と処理を節約）
    if (quiet < 0.5) {
      const u = cur / (n - 1);
      posCurve.getPoint(u, pos);
      lookCurve.getPoint(u, look);
      camera.position.copy(pos);
      camera.lookAt(look);
      // 見回しは、真上から紙を見ている間は効かせない
      const swayAmt = Math.min(1, cur) * 0.06;
      right.setFromMatrixColumn(camera.matrixWorld, 0);
      up.setFromMatrixColumn(camera.matrixWorld, 1);
      camera.position.addScaledVector(right, sway.x * swayAmt).addScaledVector(up, -sway.y * swayAmt * 0.6);
      camera.lookAt(look);
      atelier.update(now / 1000);
      renderer.render(scene, camera);
      dirty = false;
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
