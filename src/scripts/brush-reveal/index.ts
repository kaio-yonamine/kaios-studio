// 画面写真の登場（src/components/BrushShot.astro）。
// 画面に入ると、太い筆が1回だけ上から下へ一定の速さで横切り、通った跡から写真が現れる。
// オープニングの白い絵の具（左上から斜め、ゆっくり）とは、向き（上から下）・速さ（0.9秒）・色（墨）で差をつける。
//
// コマ落ちを出さないための作り:
// - WebGL のコンテキストとシェーダーはページで1つだけ。読み込み後の手の空いた時間に作っておく
// - 写真の GPU への転送も、近づいた時点の手の空いた時間に済ませる
// - 再生中はその写真の上に canvas を1枚重ねて描き、終わったら外して <img> に戻す
// - 同時に2枚が入ってきたら、前の1枚が終わってから次を描く
import {
  Color,
  LinearSRGBColorSpace,
  Mesh,
  NoColorSpace,
  OrthographicCamera,
  PlaneGeometry,
  Scene,
  ShaderMaterial,
  Texture,
  Vector2,
  WebGLRenderer,
} from 'three';
import { FRONT_FROM, FRONT_TO, frag, vert } from './shader';

const DURATION = 900; // ms
const INK = '#141414';
const RADIUS = 22 / 390; // 角の丸み（幅に対する割合）

// 筆の進み方: 入りと抜きを少しやわらかく、途中はほぼ一定の速さ
const ease = (t: number) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2) * 0.35 + t * 0.65;

const idle = (fn: () => void, timeout = 600) =>
  'requestIdleCallback' in window ? window.requestIdleCallback(fn, { timeout }) : window.setTimeout(fn, 1);

type Stage = {
  renderer: WebGLRenderer;
  scene: Scene;
  camera: OrthographicCamera;
  material: ShaderMaterial;
  geometry: PlaneGeometry;
  canvas: HTMLCanvasElement;
};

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
  // 動いている0.9秒だけの描画なので、解像度は1.5倍までに抑えて描く量を減らす（描き終えたら元の写真に戻る）
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.setSize(2, 2, false);
  const material = new ShaderMaterial({
    vertexShader: vert,
    fragmentShader: frag,
    transparent: true,
    uniforms: {
      uTex: { value: null },
      uFront: { value: FRONT_FROM },
      uInk: { value: new Color(INK) },
      uSize: { value: new Vector2(1, 1) },
      uRadius: { value: 1 },
      uSeed: { value: 0 },
    },
  });
  const geometry = new PlaneGeometry(2, 2);
  const scene = new Scene();
  scene.add(new Mesh(geometry, material));
  const camera = new OrthographicCamera(-1, 1, 1, -1, 0, 1);
  renderer.compile(scene, camera);
  return { renderer, scene, camera, material, geometry, canvas };
}

export function initBrushReveal(root: ParentNode = document) {
  const shots = Array.from(root.querySelectorAll<HTMLElement>('[data-brush-shot]'));
  if (!shots.length) return;

  const reveal = (el: HTMLElement) => el.classList.add('is-revealed');

  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) {
    shots.forEach(reveal);
    return;
  }

  const gl = webglAvailable();
  if (!gl) shots.forEach((el) => el.classList.add('is-fallback'));

  // --- WebGL の準備（ページで1回） ---
  let stage: Stage | null = null;
  let stageFailed = false;
  const getStage = () => {
    if (!stage && !stageFailed) {
      try {
        stage = createStage();
      } catch (err) {
        console.warn('[brush-reveal]', err);
        stageFailed = true;
      }
    }
    return stage;
  };

  // --- 写真ごとのテクスチャ（近づいたら手の空いた時間に GPU へ送る） ---
  const textures = new Map<HTMLElement, Promise<Texture | null>>();
  const loadTexture = (el: HTMLElement) => {
    let p = textures.get(el);
    if (!p) {
      const img = el.querySelector('img');
      p = !img
        ? Promise.resolve(null)
        : img
            .decode()
            .catch(() => undefined)
            .then(
              () =>
                new Promise<Texture | null>((resolve) =>
                  idle(() => {
                    const s = getStage();
                    if (!s) return resolve(null);
                    const t = new Texture(img);
                    t.colorSpace = NoColorSpace;
                    t.generateMipmaps = false;
                    t.needsUpdate = true;
                    s.renderer.initTexture(t);
                    resolve(t);
                  }),
                ),
            );
      textures.set(el, p);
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
        s.material.dispose();
        s.renderer.dispose();
      }, 3000);
    }
  };

  const nextFrame = () => new Promise<number>((r) => requestAnimationFrame(r));
  const nextTask = () => new Promise<void>((r) => setTimeout(r, 0));

  const run = (el: HTMLElement, i: number) =>
    new Promise<void>(async (done) => {
      // 準備（コンテキスト作成・写真の転送）は再生の最初のコマとは別の処理で済ませ、
      // 1コマ置いてから筆を走らせる
      await nextTask();
      getStage();
      const texture = await loadTexture(el);
      await nextFrame();
      const s = getStage();
      if (!texture || !s) {
        finished(el);
        return done();
      }
      const { renderer, scene, camera, material, canvas } = s;
      const dpr = renderer.getPixelRatio();
      const w = el.clientWidth;
      const h = el.clientHeight;
      renderer.setSize(w, h, false);
      const u = material.uniforms;
      u.uTex.value = texture;
      u.uSize.value.set(w * dpr, h * dpr);
      u.uRadius.value = w * dpr * RADIUS;
      u.uSeed.value = (i * 0.137) % 1;
      u.uFront.value = FRONT_FROM;
      renderer.render(scene, camera);
      el.append(canvas);
      await nextFrame();
      el.classList.add('is-painting');

      let start = 0;
      const frame = (now: number) => {
        if (!start) start = now;
        const t = Math.min(1, (now - start) / DURATION);
        u.uFront.value = FRONT_FROM + (FRONT_TO - FRONT_FROM) * ease(t);
        renderer.render(scene, camera);
        if (t < 1) {
          requestAnimationFrame(frame);
          return;
        }
        // 最後のコマは写真そのものと同じ見た目。<img> を出してから、次のコマで canvas を外す
        finished(el);
        requestAnimationFrame(() => {
          el.classList.remove('is-painting');
          canvas.remove();
          idle(() => texture.dispose());
          done();
        });
      };
      requestAnimationFrame(frame);
    });

  const play = (el: HTMLElement, i: number) => {
    if (!gl) return reveal(el);
    queue = queue.then(() => run(el, i));
  };

  const index = new Map(shots.map((el, i) => [el, i]));

  if (gl) {
    // 読み込みが終わって手が空いたら、WebGL を用意しておく
    const warm = () => idle(() => getStage(), 1500);
    if (document.readyState === 'complete') warm();
    else window.addEventListener('load', warm, { once: true });
  }

  // 近づいたら写真を GPU に送っておく
  const near = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        near.unobserve(e.target);
        if (gl) loadTexture(e.target as HTMLElement);
      }
    },
    { rootMargin: '60% 0px 60% 0px' },
  );
  // 3割ほど見えたら筆を走らせる。読み込み時点で通り過ぎている（上にある）ものはすぐに表示する
  const seen = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        const el = e.target as HTMLElement;
        if (e.isIntersecting) {
          seen.unobserve(el);
          play(el, index.get(el)!);
        } else if (e.boundingClientRect.bottom < 0) {
          seen.unobserve(el);
          finished(el);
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
