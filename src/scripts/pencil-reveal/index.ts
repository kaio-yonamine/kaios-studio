// 画面写真の登場（src/components/PencilShot.astro）。
// 画面に入ると、鉛筆でデッサンするように画面の輪郭と陰影を上から描き出し（1.4秒）、
// 描き終わりにかけて上から色が入って、実際の画面写真になる（全体で約1.7秒）。
//
// コマ落ちを出さないための作り:
// - WebGL のコンテキストとシェーダーはページで1つだけ。読み込み後の手の空いた時間に作っておく
// - 写真が近づいたら、手の空いた時間に GPU へ送り、デッサン（線・陰影・描く順番）を1回だけ計算して書き出しておく
// - 再生中の毎コマは、書き出したデッサンと写真を読んで重ねるだけ
// - 再生中はその写真の上に canvas を1枚重ねて描き、終わったら外して <img> に戻す
// - 同時に2枚が入ってきたら、前の1枚が終わってから次を描く
import {
  LinearMipmapLinearFilter,
  LinearSRGBColorSpace,
  Mesh,
  NoBlending,
  NoColorSpace,
  OrthographicCamera,
  PlaneGeometry,
  Scene,
  ShaderMaterial,
  Texture,
  Vector2,
  WebGLRenderer,
  WebGLRenderTarget,
} from 'three';
import { bakeFrag, drawFrag, vert } from './shader';

const DRAW = 1400; // デッサンを描き終えるまで（ms）
const COLOR_FROM = 1150; // 色が入りはじめる時刻
const COLOR = 550; // 色が入り終わるまで
const TOTAL = COLOR_FROM + COLOR;
const RADIUS = 22 / 390; // 角の丸み（幅に対する割合）

// 描く速さ: 描きはじめと描き終わりを少しやわらかく、途中はほぼ一定
const ease = (t: number) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2) * 0.35 + t * 0.65;
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

const idle = (fn: () => void, timeout = 600) =>
  'requestIdleCallback' in window ? window.requestIdleCallback(fn, { timeout }) : window.setTimeout(fn, 1);
const nextFrame = () => new Promise<number>((r) => requestAnimationFrame(r));
const nextTask = () => new Promise<void>((r) => setTimeout(r, 0));

type Stage = {
  renderer: WebGLRenderer;
  scene: Scene;
  camera: OrthographicCamera;
  mesh: Mesh;
  bake: ShaderMaterial;
  draw: ShaderMaterial;
  geometry: PlaneGeometry;
  canvas: HTMLCanvasElement;
  dpr: number;
};

// 写真1枚ぶんの準備（写真のテクスチャと、書き出したデッサン）
type Prepared = { texture: Texture; sketch: WebGLRenderTarget; w: number; h: number };

function webglAvailable() {
  try {
    const c = document.createElement('canvas');
    return !!(c.getContext('webgl2') || c.getContext('webgl'));
  } catch {
    return false;
  }
}

function createStage(): Stage {
  const canvas = document.createElement('canvas');
  canvas.setAttribute('aria-hidden', 'true');
  const renderer = new WebGLRenderer({ canvas, alpha: true, antialias: false, premultipliedAlpha: true, powerPreference: 'high-performance' });
  renderer.outputColorSpace = LinearSRGBColorSpace; // 写真の色をそのまま出す
  renderer.setClearColor(0x000000, 0);
  // 動いている間だけの描画なので、解像度は1.5倍までに抑える（描き終えたら元の写真に戻る）
  const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  renderer.setPixelRatio(dpr);
  renderer.setSize(2, 2, false);
  const common = { uTex: { value: null }, uSize: { value: new Vector2(1, 1) } };
  const bake = new ShaderMaterial({
    vertexShader: vert,
    fragmentShader: bakeFrag,
    blending: NoBlending,
    uniforms: { ...common, uDpr: { value: dpr }, uSeed: { value: 0 } },
  });
  const draw = new ShaderMaterial({
    vertexShader: vert,
    fragmentShader: drawFrag,
    transparent: true,
    uniforms: {
      uTex: { value: null },
      uSketch: { value: null },
      uSize: { value: new Vector2(1, 1) },
      uDraw: { value: 0 },
      uColor: { value: 0 },
      uRadius: { value: 1 },
    },
  });
  const geometry = new PlaneGeometry(2, 2);
  const mesh = new Mesh(geometry, draw);
  const scene = new Scene();
  scene.add(mesh);
  const camera = new OrthographicCamera(-1, 1, 1, -1, 0, 1);
  mesh.material = bake;
  renderer.compile(scene, camera);
  mesh.material = draw;
  renderer.compile(scene, camera);
  return { renderer, scene, camera, mesh, bake, draw, geometry, canvas, dpr };
}

// デッサン（線・陰影・描く順番）を1回だけ計算して書き出す
function bakeSketch(s: Stage, texture: Texture, w: number, h: number, seed: number, target?: WebGLRenderTarget) {
  const pw = Math.max(1, Math.round(w * s.dpr));
  const ph = Math.max(1, Math.round(h * s.dpr));
  const rt = target ?? new WebGLRenderTarget(pw, ph, { depthBuffer: false });
  rt.setSize(pw, ph);
  const u = s.bake.uniforms;
  u.uTex.value = texture;
  u.uSize.value.set(pw, ph);
  u.uSeed.value = seed;
  s.mesh.material = s.bake;
  s.renderer.setRenderTarget(rt);
  s.renderer.render(s.scene, s.camera);
  s.renderer.setRenderTarget(null);
  s.mesh.material = s.draw;
  return rt;
}

export function initPencilReveal(root: ParentNode = document) {
  const shots = Array.from(root.querySelectorAll<HTMLElement>('[data-pencil-shot]'));
  if (!shots.length) return;

  const reveal = (el: HTMLElement) => el.classList.add('is-revealed');

  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) {
    shots.forEach(reveal);
    return;
  }

  const gl = webglAvailable();
  if (!gl) shots.forEach((el) => el.classList.add('is-fallback'));

  const index = new Map(shots.map((el, i) => [el, i]));
  const seedOf = (el: HTMLElement) => ((index.get(el) ?? 0) * 0.137) % 1;

  // --- WebGL の準備（ページで1回） ---
  let stage: Stage | null = null;
  let stageFailed = false;
  const getStage = () => {
    if (!stage && !stageFailed) {
      try {
        stage = createStage();
      } catch (err) {
        console.warn('[pencil-reveal]', err);
        stageFailed = true;
      }
    }
    return stage;
  };

  // --- 写真ごとの準備（近づいたら、手の空いた時間に写真の転送とデッサンの書き出し） ---
  const prepared = new Map<HTMLElement, Promise<Prepared | null>>();
  const prepare = (el: HTMLElement) => {
    let p = prepared.get(el);
    if (!p) {
      const img = el.querySelector('img');
      p = !img
        ? Promise.resolve(null)
        : img
            .decode()
            .catch(() => undefined)
            .then(
              () =>
                new Promise<Prepared | null>((resolve) =>
                  idle(() => {
                    const s = getStage();
                    if (!s) return resolve(null);
                    const texture = new Texture(img);
                    texture.colorSpace = NoColorSpace;
                    // 縮小して描くので、ミップマップで細かい文字のちらつきを抑える
                    texture.generateMipmaps = true;
                    texture.minFilter = LinearMipmapLinearFilter;
                    texture.needsUpdate = true;
                    s.renderer.initTexture(texture);
                    // デッサンの書き出しは別の手の空いた時間に
                    idle(() => {
                      const w = el.clientWidth;
                      const h = el.clientHeight;
                      resolve({ texture, sketch: bakeSketch(s, texture, w, h, seedOf(el)), w, h });
                    });
                  }),
                ),
            );
      prepared.set(el, p);
    }
    return p;
  };

  // --- 再生（1枚ずつ） ---
  let queue = Promise.resolve();
  let remaining = shots.length;
  const finished = (el: HTMLElement) => {
    reveal(el);
    remaining -= 1;
    if (remaining === 0 && stage) {
      // すべて描き終えたら WebGL を片付ける
      const s = stage;
      idle(() => {
        s.geometry.dispose();
        s.bake.dispose();
        s.draw.dispose();
        s.renderer.dispose();
      }, 3000);
    }
  };

  const run = (el: HTMLElement) =>
    new Promise<void>(async (done) => {
      // 準備は再生の最初のコマとは別の処理で済ませ、1コマ置いてから描きはじめる
      await nextTask();
      getStage();
      const ready = await prepare(el);
      await nextFrame();
      const s = getStage();
      if (!ready || !s) {
        finished(el);
        return done();
      }
      const { renderer, scene, camera, draw, canvas, dpr } = s;
      const w = el.clientWidth;
      const h = el.clientHeight;
      // 準備した後に大きさが変わっていたら書き出し直す
      if (w !== ready.w || h !== ready.h) {
        bakeSketch(s, ready.texture, w, h, seedOf(el), ready.sketch);
        await nextFrame();
      }
      renderer.setSize(w, h, false);
      const u = draw.uniforms;
      u.uTex.value = ready.texture;
      u.uSketch.value = ready.sketch.texture;
      u.uSize.value.set(w * dpr, h * dpr);
      u.uRadius.value = w * dpr * RADIUS;
      u.uDraw.value = 0;
      u.uColor.value = 0;
      renderer.render(scene, camera);
      el.append(canvas);
      await nextFrame();
      el.classList.add('is-painting');

      let start = 0;
      const frame = (now: number) => {
        if (!start) start = now;
        const ms = now - start;
        u.uDraw.value = ease(clamp01(ms / DRAW));
        u.uColor.value = ease(clamp01((ms - COLOR_FROM) / COLOR));
        renderer.render(scene, camera);
        if (ms < TOTAL) {
          requestAnimationFrame(frame);
          return;
        }
        // 最後のコマは写真そのものと同じ見た目。<img> を出してから、次のコマで canvas を外す
        finished(el);
        requestAnimationFrame(() => {
          el.classList.remove('is-painting');
          canvas.remove();
          idle(() => {
            ready.texture.dispose();
            ready.sketch.dispose();
          });
          done();
        });
      };
      requestAnimationFrame(frame);
    });

  // --- 「見えて、落ち着いてから」描く ---
  // 勢いよくスクロールして通り過ぎる間に描き終わってしまわないよう、写真が画面内にあり、
  // スクロールがゆっくりになってから描きはじめる。速く通り過ぎた写真は描かずに残し、戻って見たときに描く。
  let lastY = window.scrollY;
  let lastAt = performance.now();
  let speed = 0; // px/ms
  window.addEventListener(
    'scroll',
    () => {
      const now = performance.now();
      const dt = Math.max(1, now - lastAt);
      const v = Math.abs(window.scrollY - lastY) / dt;
      speed = speed * 0.6 + v * 0.4;
      lastY = window.scrollY;
      lastAt = now;
    },
    { passive: true },
  );
  const scrollSpeed = () => (performance.now() - lastAt > 120 ? 0 : speed);
  // 画面の高さの 0.8 倍/秒より遅ければ「落ち着いた」とみなす
  const isCalm = () => scrollSpeed() < (window.innerHeight * 0.8) / 1000;
  // 写真の 3 割以上が画面に入っているか
  const isInView = (el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    if (!r.height) return false;
    const visible = Math.min(r.bottom, window.innerHeight) - Math.max(r.top, 0);
    return visible / r.height >= 0.3;
  };

  const state = new Map<HTMLElement, 'waiting' | 'queued' | 'done'>();
  const timers = new Map<HTMLElement, number>();
  const stopWatching = (el: HTMLElement) => {
    const t = timers.get(el);
    if (t) clearTimeout(t);
    timers.delete(el);
  };

  const play = (el: HTMLElement) => {
    if (!gl) {
      state.set(el, 'done');
      return reveal(el);
    }
    state.set(el, 'queued');
    queue = queue.then(() => {
      // 順番が来たときに画面から外れていたら描かずに待つ（また見えたら描く）
      if (!isInView(el)) {
        state.set(el, 'waiting');
        watch(el);
        return;
      }
      state.set(el, 'done');
      seen.unobserve(el);
      return run(el);
    });
  };

  // 見えている間、スクロールが落ち着くのを待つ
  const watch = (el: HTMLElement) => {
    if (timers.has(el) || state.get(el) !== 'waiting') return;
    const check = () => {
      timers.delete(el);
      if (state.get(el) !== 'waiting') return;
      if (!isInView(el)) return; // 外れた。次に見えたら seen が呼び直す
      if (isCalm()) play(el);
      else timers.set(el, window.setTimeout(check, 100));
    };
    timers.set(el, window.setTimeout(check, 150));
  };

  if (gl) {
    // 読み込みが終わって手が空いたら、WebGL を用意しておく
    const warm = () => idle(() => getStage(), 1500);
    if (document.readyState === 'complete') warm();
    else window.addEventListener('load', warm, { once: true });
  }

  // 近づいたら準備しておく
  const near = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        near.unobserve(e.target);
        if (gl) prepare(e.target as HTMLElement);
      }
    },
    { rootMargin: '60% 0px 60% 0px' },
  );
  // 3割ほど見えたら、落ち着くのを待って描きはじめる。
  // ページを開いた時点ですでに通り過ぎている（上にある）ものは、描かずにそのまま表示する
  const initial = new Set<HTMLElement>(shots);
  const seen = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        const el = e.target as HTMLElement;
        const first = initial.delete(el);
        if (!state.has(el)) state.set(el, 'waiting');
        if (e.isIntersecting) {
          watch(el);
        } else {
          stopWatching(el);
          if (first && e.boundingClientRect.bottom < 0 && state.get(el) === 'waiting') {
            state.set(el, 'done');
            seen.unobserve(el);
            finished(el);
          }
        }
      }
    },
    { threshold: 0.3 },
  );
  shots.forEach((el) => {
    near.observe(el);
    seen.observe(el);
  });
}
