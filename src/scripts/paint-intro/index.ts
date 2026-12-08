import {
  Camera,
  GLSL3,
  HalfFloatType,
  LinearFilter,
  Mesh,
  NoBlending,
  PlaneGeometry,
  RGBAFormat,
  Scene,
  ShaderMaterial,
  UnsignedByteType,
  Vector2,
  Vector4,
  WebGLRenderTarget,
  WebGLRenderer,
} from 'three';
import { gsap } from 'gsap';
import { MAX_SEGMENTS, displayFrag, fullscreenVert, simFrag } from './shaders';

type Pt = { x: number; y: number };

interface Stroke {
  p0: Pt;
  p1: Pt;
  p2: Pt; // 2次ベジェ（p1 が制御点）
  halfWidth: number;
  seed: number;
  progress: number; // GSAP が 0→1 に動かす
  drawn: number; // 前フレームまでに描いた進捗
  length: number;
}

const SUBSTEPS = 3;
/** 塗ってから乾いて白に馴染むまでの秒数（筆を止めると、塗ったところはこの時間で白になる） */
const DRY_SECONDS = 2.4;
/** スクロールの位置に筆が追いつく速さ。大きいほど機敏、小さいほどなめらか */
const FOLLOW = 7;

function bezier(s: Stroke, t: number): Pt {
  const u = 1 - t;
  return {
    x: u * u * s.p0.x + 2 * u * t * s.p1.x + t * t * s.p2.x,
    y: u * u * s.p0.y + 2 * u * t * s.p1.y + t * t * s.p2.y,
  };
}

function rand(seed: number) {
  let t = seed >>> 0;
  return () => {
    t += 0x6d2b79f5;
    let r = Math.imul(t ^ (t >>> 15), 1 | t);
    r ^= r + Math.imul(r ^ (r >>> 7), 61 | r);
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * 左上から右下へ、x + y = c の斜め線に沿ったストロークを往復で並べる。
 * 座標は x∈[0,aspect], y∈[0,1]（下向き）。
 */
function planStrokes(aspect: number): Stroke[] {
  const rnd = rand(Math.floor(Math.random() * 1e9));
  const minSide = Math.min(aspect, 1);
  const width = Math.max(0.3, 0.42 * minSide + 0.12);
  const spacing = width * 0.62 * Math.SQRT2; // 隣と重ねて隙間を減らす
  const total = aspect + 1;
  const strokes: Stroke[] = [];
  let c = spacing * 0.45;
  let i = 0;
  while (c - spacing * 0.5 < total) {
    const xmin = Math.max(0, c - 1);
    const xmax = Math.min(aspect, c);
    const ext = width * 0.9;
    const d = { x: Math.SQRT1_2, y: -Math.SQRT1_2 };
    let a = { x: xmin - d.x * ext, y: c - xmin - d.y * ext };
    let b = { x: xmax + d.x * ext, y: c - xmax + d.y * ext };
    // 筆の角度と位置を少し揺らす
    const jitter = (rnd() - 0.5) * 0.08;
    a = { x: a.x + jitter, y: a.y - jitter * 0.5 };
    b = { x: b.x - jitter * 0.5, y: b.y + jitter };
    if (i % 2 === 1) [a, b] = [b, a];
    const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
    const bend = ((rnd() - 0.5) * 0.18 + (i % 2 ? 0.05 : -0.05)) * Math.min(1, width / 0.6);
    const p1 = { x: mid.x + bend * Math.SQRT1_2, y: mid.y + bend * Math.SQRT1_2 };
    const s: Stroke = {
      p0: a,
      p1,
      p2: b,
      halfWidth: (width * (0.92 + rnd() * 0.16)) / 2,
      seed: rnd() * 100,
      progress: 0,
      drawn: 0,
      length: 0,
    };
    let len = 0;
    let prev = bezier(s, 0);
    for (let k = 1; k <= 24; k++) {
      const q = bezier(s, k / 24);
      len += Math.hypot(q.x - prev.x, q.y - prev.y);
      prev = q;
    }
    s.length = len;
    strokes.push(s);
    c += spacing;
    i++;
  }
  return strokes;
}

export interface PaintIntroOptions {
  canvas: HTMLCanvasElement;
  /**
   * どこまで塗るか（0→1）。毎コマ呼ばれる。スクロール量などを返す。
   * 値が戻っても塗りは戻さない（一度塗ったところは残る）。
   */
  getProgress: () => number;
  /** 最初に筆が紙に触れたとき */
  onStart?: () => void;
  onComplete: () => void;
  /** 絵の具が白に馴染みはじめ、後続の要素を重ねて出してよい時点で呼ばれる（描画には影響しない） */
  onSettled?: () => void;
}

export function webglAvailable(): boolean {
  try {
    const c = document.createElement('canvas');
    return !!c.getContext('webgl2');
  } catch {
    return false;
  }
}

export function startPaintIntro({ canvas, getProgress, onStart, onComplete, onSettled }: PaintIntroOptions) {
  let settled = false;
  const settle = () => {
    if (settled) return;
    settled = true;
    onSettled?.();
  };
  const renderer = new WebGLRenderer({
    canvas,
    alpha: true,
    premultipliedAlpha: true,
    antialias: false,
    powerPreference: 'high-performance',
  });
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  renderer.setPixelRatio(dpr);
  renderer.setClearColor(0x000000, 0);

  const cssW = window.innerWidth;
  const cssH = window.innerHeight;
  renderer.setSize(cssW, cssH, false);
  const aspect = cssW / cssH;

  // シミュレーションは低解像度で回し、表示側で細部を足す
  const simScale = Math.min(1, 720 / Math.max(cssW, cssH));
  const simW = Math.max(64, Math.round(cssW * simScale));
  const simH = Math.max(64, Math.round(cssH * simScale));
  const canFloat =
    renderer.extensions.has('EXT_color_buffer_float') ||
    renderer.extensions.has('EXT_color_buffer_half_float');
  const rtOpts = {
    type: canFloat ? HalfFloatType : UnsignedByteType,
    format: RGBAFormat,
    minFilter: LinearFilter,
    magFilter: LinearFilter,
    depthBuffer: false,
    stencilBuffer: false,
  };
  let read = new WebGLRenderTarget(simW, simH, rtOpts);
  let write = new WebGLRenderTarget(simW, simH, rtOpts);
  for (const rt of [read, write]) {
    renderer.setRenderTarget(rt);
    renderer.clear();
  }
  renderer.setRenderTarget(null);

  const segA = Array.from({ length: MAX_SEGMENTS }, () => new Vector4());
  const segB = Array.from({ length: MAX_SEGMENTS }, () => new Vector4());
  const segC = Array.from({ length: MAX_SEGMENTS }, () => new Vector4());
  const texel = new Vector2(1 / simW, 1 / simH);

  const simMat = new ShaderMaterial({
    glslVersion: GLSL3,
    vertexShader: fullscreenVert,
    fragmentShader: simFrag,
    blending: NoBlending,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uState: { value: read.texture },
      uTexel: { value: texel },
      uAspect: { value: aspect },
      uDt: { value: 1 / 60 },
      uDryRate: { value: 1 / DRY_SECONDS },
      uCount: { value: 0 },
      uSegA: { value: segA },
      uSegB: { value: segB },
      uSegC: { value: segC },
    },
  });
  const displayMat = new ShaderMaterial({
    glslVersion: GLSL3,
    vertexShader: fullscreenVert,
    fragmentShader: displayFrag,
    blending: NoBlending,
    transparent: true,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uState: { value: read.texture },
      uTexel: { value: texel },
      uResolution: { value: new Vector2(cssW * dpr, cssH * dpr) },
      uAspect: { value: aspect },
      uFlood: { value: 0 },
      uFlatten: { value: 0 },
    },
  });

  const geo = new PlaneGeometry(2, 2);
  const quad = new Mesh(geo, simMat);
  quad.frustumCulled = false;
  const scene = new Scene();
  scene.add(quad);
  const camera = new Camera();

  // シェーダーのコンパイルに失敗したら例外にして、呼び出し側のフォールバックに任せる
  let shaderFailed = false;
  renderer.debug.onShaderError = () => {
    shaderFailed = true;
  };
  for (const m of [simMat, displayMat]) {
    quad.material = m;
    renderer.compile(scene, camera);
  }
  if (shaderFailed) {
    read.dispose();
    write.dispose();
    renderer.dispose();
    throw new Error('paint-intro: shader compile failed');
  }

  const strokes = planStrokes(aspect);
  const finish = { flood: 0, flatten: 0 };

  // ---- タイムライン（スクロール量で時間を動かす。自動では再生しない） ----
  const tl = gsap.timeline({ paused: true });
  const stagger = 0.2;
  strokes.forEach((s, i) => {
    const dur = 0.42 + s.length * 0.06;
    // 筆を置いた瞬間は遅く、すぐ加速して、抜きでまた緩む
    tl.to(s, { progress: 1, duration: dur, ease: 'power3.inOut' }, i * stagger);
  });
  const strokesEnd = tl.duration();

  // 塗り終わり（時間で進める）: 隙間を埋めつつ、まだ濡れている最後の筆跡も白に馴染ませる。
  // （高さをぼかしてならすと、細い筆目が幅の広い影に変わって一瞬暗く見えるため使わない）
  let finishing = false;
  function startFinish() {
    if (finishing) return;
    finishing = true;
    const ft = gsap.timeline({ onComplete: () => cleanup(true) });
    ft.to(finish, { flood: 1, duration: 1.1, ease: 'power2.inOut' }, 0);
    ft.to(finish, { flatten: 1, duration: 2.2, ease: 'sine.inOut' }, 0.05);
    // 凹凸がうっすら残る段階から、ヘッダーなどを重ねて出し始める
    ft.call(settle, [], 0.05 + 2.2 * 0.45);
    // flatten が 0.77 付近で白と見分けがつかなくなるので、残りの余韻を待たずに白い背景へ切り替える
    ft.call(() => cleanup(true), [], 0.05 + 2.2 * 0.7);
    finishTl = ft;
  }
  let finishTl: gsap.core.Timeline | null = null;

  // スクロール位置 → 筆の進み。目標は増える方向にだけ動き、表示はそこへなめらかに追いつく
  let target = 0;
  let painted = 0;
  let started = false;
  let lastStamp = -Infinity;

  let segCount = 0;
  function pushSegments() {
    segCount = 0;
    for (const s of strokes) {
      if (s.progress <= s.drawn || segCount >= MAX_SEGMENTS) continue;
      const from = s.drawn;
      const to = s.progress;
      // 動きがごく小さいフレームは次に持ち越す（長さ0のセグメントは向きが定まらない）
      if ((to - from) * s.length < 2e-3 && to < 1) continue;
      for (let k = 0; k < SUBSTEPS && segCount < MAX_SEGMENTS; k++) {
        const t0 = from + ((to - from) * k) / SUBSTEPS;
        const t1 = from + ((to - from) * (k + 1)) / SUBSTEPS;
        const a = bezier(s, t0);
        const b = bezier(s, t1);
        // 入りと抜きで筆圧を弱め、絵の具の残量はストロークの進行で減る
        const pressure = (t: number) => Math.min(1, 0.55 + t * 4.5) * (1 - Math.max(0, t - 0.85) * 1.6);
        const load = (t: number) => 1 - Math.pow(t, 1.6) * 0.62;
        segA[segCount].set(a.x, a.y, b.x, b.y);
        segB[segCount].set(s.halfWidth * pressure(t0), load(t0), t0 * s.length, s.seed);
        segC[segCount].set(
          s.halfWidth * pressure(t1),
          load(t1),
          t0 > 0 ? 1 : 0, // 前のセグメントとのつなぎ目は丸く埋める（後ろ側なので筆先の形は崩れない）
          0, // 進行方向側は常に平筆の筆先
        );
        segCount++;
      }
      s.drawn = to;
    }
  }

  function simStep(dt: number, withStamps: boolean) {
    simMat.uniforms.uState.value = read.texture;
    simMat.uniforms.uDt.value = dt;
    simMat.uniforms.uCount.value = withStamps ? segCount : 0;
    quad.material = simMat;
    renderer.setRenderTarget(write);
    renderer.render(scene, camera);
    [read, write] = [write, read];
  }

  let last = performance.now();
  let raf = 0;
  let disposed = false;
  function frame() {
    if (disposed) return;
    const now = performance.now();
    const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
    last = now;

    const raw = Math.min(1, Math.max(0, getProgress() || 0));
    if (raw > target) target = raw;
    if (painted < target) {
      painted += (target - painted) * (1 - Math.exp(-dt * FOLLOW));
      if (target - painted < 1e-4) painted = target;
      tl.time(painted * strokesEnd);
    }
    if (painted >= 0.999) startFinish();

    pushSegments();
    if (segCount > 0) {
      lastStamp = now;
      if (!started) {
        started = true;
        onStart?.();
      }
    }

    // 筆が止まって塗ったところが乾ききったら、描き直す必要はない（電池と処理を節約）
    const idle = !finishing && segCount === 0 && now - lastStamp > (DRY_SECONDS + 0.6) * 1000;
    if (!idle) {
      // フレームレートに依らずにじみと乾きの速さを揃える（60Hz 相当で回す）
      const steps = Math.max(1, Math.min(3, Math.round(dt * 60)));
      for (let i = 0; i < steps; i++) simStep(1 / 60, i === 0);

      displayMat.uniforms.uState.value = read.texture;
      displayMat.uniforms.uFlood.value = finish.flood;
      displayMat.uniforms.uFlatten.value = finish.flatten;
      quad.material = displayMat;
      renderer.setRenderTarget(null);
      renderer.render(scene, camera);
    }
    raf = requestAnimationFrame(frame);
  }

  function cleanup(completed: boolean) {
    if (disposed) return;
    disposed = true;
    cancelAnimationFrame(raf);
    tl.kill();
    finishTl?.kill();
    settle();
    onComplete();
    if (completed) {
      // 白い背景に切り替わったあとでキャンバスを外す
      requestAnimationFrame(() => {
        read.dispose();
        write.dispose();
        simMat.dispose();
        displayMat.dispose();
        geo.dispose();
        renderer.dispose();
        canvas.remove();
      });
    }
  }

  canvas.addEventListener('webglcontextlost', () => cleanup(true), { once: true });

  if (new URLSearchParams(location.search).has('intro-debug')) {
    (window as unknown as { __paintIntro: unknown }).__paintIntro = {
      tl,
      finish,
      strokes,
      state: () => ({ target, painted, finishing }),
    };
  }

  raf = requestAnimationFrame(frame);
  return tl;
}
