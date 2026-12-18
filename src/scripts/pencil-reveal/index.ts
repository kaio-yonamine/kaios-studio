// 画面写真の登場（src/components/PencilShot.astro）。
// 画面に入ると、鉛筆でデッサンするように画面の輪郭と陰影を上から描き出し（1.4秒）、
// 描き終わりにかけて上から色が入って、実際の画面写真になる（全体で約1.7秒）。
//
// 軽さとなめらかさのための設計:
// - Three.js（約575KB）に依存せず、2D 全面矩形だけの軽量なネイティブ WebGL で描画する
// - WebGL コンテキスト・シェーダー・GPU テクスチャ2枚・フレームバッファ1個だけをページ全体で使い回す（画像が増えても VRAM は一定）
// - 写真が近づいたら事前に画像の取得と非同期デコード（img.decode）を済ませておく
// - 再生中はその写真の上に canvas を1枚重ねて描き、終わったら外して <img> に戻す
// - 全画像を描き終えたら GPU リソース・WebGL コンテキスト・監視リスナーをすべて解放する

import { DEFAULT_SHOT_RADIUS_RATIO } from '../../shared/shot';
import { bakeFrag, drawFrag, vert } from './shader';

const DRAW = 1400; // デッサンを描き終えるまで（ms）
const COLOR_FROM = 1150; // 色が入りはじめる時刻
const COLOR = 550; // 色が入り終わるまで
const TOTAL = COLOR_FROM + COLOR;

// 描く速さ: 描きはじめと描き終わりを少しやわらかく、途中はほぼ一定
const ease = (t: number) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2) * 0.35 + t * 0.65;
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const isPowerOfTwo = (v: number) => (v & (v - 1)) === 0 && v > 0;

const idle = (fn: () => void, timeout = 600) =>
  'requestIdleCallback' in window ? window.requestIdleCallback(fn, { timeout }) : window.setTimeout(fn, 1);
const nextFrame = () => new Promise<number>((r) => requestAnimationFrame(r));
const nextTask = () => new Promise<void>((r) => setTimeout(r, 0));

type GL = WebGL2RenderingContext | WebGLRenderingContext;

interface Stage {
  gl: GL;
  isWebGL2: boolean;
  canvas: HTMLCanvasElement;
  dpr: number;
  quadBuf: WebGLBuffer;
  bakeProg: WebGLProgram;
  bakePosLoc: number;
  bakeUniforms: {
    uTex: WebGLUniformLocation | null;
    uSize: WebGLUniformLocation | null;
    uDpr: WebGLUniformLocation | null;
    uSeed: WebGLUniformLocation | null;
  };
  drawProg: WebGLProgram;
  drawPosLoc: number;
  drawUniforms: {
    uTex: WebGLUniformLocation | null;
    uSketch: WebGLUniformLocation | null;
    uSize: WebGLUniformLocation | null;
    uDraw: WebGLUniformLocation | null;
    uColor: WebGLUniformLocation | null;
    uRadius: WebGLUniformLocation | null;
  };
  photoTex: WebGLTexture;
  sketchTex: WebGLTexture;
  sketchFbo: WebGLFramebuffer;
  sketchW: number;
  sketchH: number;
}

function compileShader(gl: GL, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type);
  if (!shader) throw new Error('Failed to create shader');
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const info = gl.getShaderInfoLog(shader);
    gl.deleteShader(shader);
    throw new Error(`Shader compile error: ${info}`);
  }
  return shader;
}

function linkProgram(gl: GL, vsSource: string, fsSource: string): WebGLProgram {
  const vs = compileShader(gl, gl.VERTEX_SHADER, vsSource);
  const fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSource);
  const prog = gl.createProgram();
  if (!prog) {
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    throw new Error('Failed to create program');
  }
  gl.attachShader(prog, vs);
  gl.attachShader(prog, fs);
  gl.linkProgram(prog);
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
    const info = gl.getProgramInfoLog(prog);
    gl.deleteProgram(prog);
    throw new Error(`Program link error: ${info}`);
  }
  return prog;
}

function createStage(): Stage | null {
  const canvas = document.createElement('canvas');
  canvas.setAttribute('aria-hidden', 'true');
  const attrs: WebGLContextAttributes = {
    alpha: true,
    antialias: false,
    depth: false,
    stencil: false,
    premultipliedAlpha: true,
    powerPreference: 'high-performance',
  };
  const gl = (canvas.getContext('webgl2', attrs) || canvas.getContext('webgl', attrs)) as GL | null;
  if (!gl) return null;

  const isWebGL2 = typeof WebGL2RenderingContext !== 'undefined' && gl instanceof WebGL2RenderingContext;
  // 動いている間だけの描画なので、解像度は1.5倍までに抑える（描き終えたら元の <img> に戻る）
  const dpr = Math.min(window.devicePixelRatio || 1, 1.5);

  const quadBuf = gl.createBuffer();
  const photoTex = gl.createTexture();
  const sketchTex = gl.createTexture();
  const sketchFbo = gl.createFramebuffer();
  if (!quadBuf || !photoTex || !sketchTex || !sketchFbo) return null;

  gl.bindBuffer(gl.ARRAY_BUFFER, quadBuf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);

  const bakeProg = linkProgram(gl, vert, bakeFrag);
  const drawProg = linkProgram(gl, vert, drawFrag);

  gl.disable(gl.DEPTH_TEST);
  gl.disable(gl.BLEND);

  // 書き出し先（sketchTex）の初期設定
  gl.bindTexture(gl.TEXTURE_2D, sketchTex);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);

  return {
    gl,
    isWebGL2,
    canvas,
    dpr,
    quadBuf,
    bakeProg,
    bakePosLoc: gl.getAttribLocation(bakeProg, 'position'),
    bakeUniforms: {
      uTex: gl.getUniformLocation(bakeProg, 'uTex'),
      uSize: gl.getUniformLocation(bakeProg, 'uSize'),
      uDpr: gl.getUniformLocation(bakeProg, 'uDpr'),
      uSeed: gl.getUniformLocation(bakeProg, 'uSeed'),
    },
    drawProg,
    drawPosLoc: gl.getAttribLocation(drawProg, 'position'),
    drawUniforms: {
      uTex: gl.getUniformLocation(drawProg, 'uTex'),
      uSketch: gl.getUniformLocation(drawProg, 'uSketch'),
      uSize: gl.getUniformLocation(drawProg, 'uSize'),
      uDraw: gl.getUniformLocation(drawProg, 'uDraw'),
      uColor: gl.getUniformLocation(drawProg, 'uColor'),
      uRadius: gl.getUniformLocation(drawProg, 'uRadius'),
    },
    photoTex,
    sketchTex,
    sketchFbo,
    sketchW: 0,
    sketchH: 0,
  };
}

function disposeStage(s: Stage) {
  const { gl } = s;
  gl.deleteTexture(s.photoTex);
  gl.deleteTexture(s.sketchTex);
  gl.deleteFramebuffer(s.sketchFbo);
  gl.deleteBuffer(s.quadBuf);
  gl.deleteProgram(s.bakeProg);
  gl.deleteProgram(s.drawProg);
  gl.getExtension('WEBGL_lose_context')?.loseContext();
}

/** すでにデコード済みの画像を GPU に送り、デッサンを1回だけフレームバッファへ焼き込む */
function uploadAndBake(s: Stage, img: HTMLImageElement, pw: number, ph: number, seed: number) {
  const { gl } = s;

  // 1. 写真テクスチャの転送
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, s.photoTex);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, 1);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);

  // 縮小表示での細かい文字のちらつきをミップマップで抑える
  const canMipmap = s.isWebGL2 || (isPowerOfTwo(img.naturalWidth) && isPowerOfTwo(img.naturalHeight));
  if (canMipmap) {
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  } else {
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  }

  // 2. 書き出し先フレームバッファのサイズ調整（必要なときだけ再確保）
  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_2D, s.sketchTex);
  if (s.sketchW !== pw || s.sketchH !== ph) {
    s.sketchW = pw;
    s.sketchH = ph;
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, 0);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, pw, ph, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  }

  // 3. デッサン（線・陰影・描く順番）を1パスで書き出す
  gl.bindFramebuffer(gl.FRAMEBUFFER, s.sketchFbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, s.sketchTex, 0);
  gl.viewport(0, 0, pw, ph);

  gl.useProgram(s.bakeProg);
  gl.bindBuffer(gl.ARRAY_BUFFER, s.quadBuf);
  gl.enableVertexAttribArray(s.bakePosLoc);
  gl.vertexAttribPointer(s.bakePosLoc, 2, gl.FLOAT, false, 0, 0);

  gl.uniform1i(s.bakeUniforms.uTex, 0);
  gl.uniform2f(s.bakeUniforms.uSize, pw, ph);
  gl.uniform1f(s.bakeUniforms.uDpr, s.dpr);
  gl.uniform1f(s.bakeUniforms.uSeed, seed);

  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
}

/** lazy 指定の画像も含めて読み込み完了と非同期デコードを保証する */
async function ensureImageReady(img: HTMLImageElement): Promise<HTMLImageElement | null> {
  if (!img.complete) {
    // 近づいた時点で lazy を解除して先に取得を始める
    img.loading = 'eager';
    await new Promise<void>((resolve) => {
      const done = () => {
        img.removeEventListener('load', done);
        img.removeEventListener('error', done);
        resolve();
      };
      img.addEventListener('load', done, { once: true });
      img.addEventListener('error', done, { once: true });
      if (img.complete) done();
    });
  }
  if (!img.naturalWidth || !img.naturalHeight) return null;
  await img.decode().catch(() => undefined);
  return img.naturalWidth > 0 ? img : null;
}

function renderDrawFrame(s: Stage, pw: number, ph: number, radiusPx: number, drawVal: number, colorVal: number) {
  const { gl } = s;
  gl.viewport(0, 0, pw, ph);
  gl.useProgram(s.drawProg);
  gl.bindBuffer(gl.ARRAY_BUFFER, s.quadBuf);
  gl.enableVertexAttribArray(s.drawPosLoc);
  gl.vertexAttribPointer(s.drawPosLoc, 2, gl.FLOAT, false, 0, 0);

  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, s.photoTex);
  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_2D, s.sketchTex);

  gl.uniform1i(s.drawUniforms.uTex, 0);
  gl.uniform1i(s.drawUniforms.uSketch, 1);
  gl.uniform2f(s.drawUniforms.uSize, pw, ph);
  gl.uniform1f(s.drawUniforms.uRadius, radiusPx);
  gl.uniform1f(s.drawUniforms.uDraw, drawVal);
  gl.uniform1f(s.drawUniforms.uColor, colorVal);

  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
}

export function initPencilReveal(root: ParentNode = document) {
  const shots = Array.from(root.querySelectorAll<HTMLElement>('[data-pencil-shot]')).filter(
    (el) => !el.dataset.pencilBound,
  );
  if (!shots.length) return;
  shots.forEach((el) => (el.dataset.pencilBound = '1'));

  const reveal = (el: HTMLElement) => el.classList.add('is-revealed');

  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) {
    shots.forEach(reveal);
    return;
  }

  // --- WebGL の準備（ページで1回） ---
  let stage: Stage | null = null;
  let stageFailed = false;
  const getStage = () => {
    if (!stage && !stageFailed) {
      try {
        stage = createStage();
        if (!stage) stageFailed = true;
      } catch (err) {
        console.warn('[pencil-reveal]', err);
        stageFailed = true;
      }
    }
    return stage;
  };

  // WebGL が使えるか初期確認（使えなければ CSS のクリップ演出に切り替え）
  const probeOk = (() => {
    try {
      const c = document.createElement('canvas');
      return !!(c.getContext('webgl2') || c.getContext('webgl'));
    } catch {
      return false;
    }
  })();
  if (!probeOk) {
    shots.forEach((el) => el.classList.add('is-fallback'));
  }

  const index = new Map(shots.map((el, i) => [el, i]));
  const seedOf = (el: HTMLElement) => ((index.get(el) ?? 0) * 0.137) % 1;

  // --- 写真ごとの事前デコード（近づいたらネットワーク取得とデコードだけ済ませておく） ---
  const decoded = new Map<HTMLElement, Promise<HTMLImageElement | null>>();
  const prepareImage = (el: HTMLElement) => {
    let p = decoded.get(el);
    if (!p) {
      const img = el.querySelector('img');
      p = img ? ensureImageReady(img) : Promise.resolve(null);
      decoded.set(el, p);
    }
    return p;
  };

  // --- スクロール速度の計測（全画像を描き終えたら解除する） ---
  let lastY = window.scrollY;
  let lastAt = performance.now();
  let speed = 0; // px/ms
  const onScroll = () => {
    const now = performance.now();
    const dt = Math.max(1, now - lastAt);
    const v = Math.abs(window.scrollY - lastY) / dt;
    speed = speed * 0.6 + v * 0.4;
    lastY = window.scrollY;
    lastAt = now;
  };
  window.addEventListener('scroll', onScroll, { passive: true });

  const scrollSpeed = () => (performance.now() - lastAt > 120 ? 0 : speed);
  const isCalm = () => scrollSpeed() < (window.innerHeight * 0.8) / 1000;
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

  // --- 再生（1枚ずつ順番に） ---
  let queue = Promise.resolve();
  let remaining = shots.length;

  const cleanupAll = () => {
    window.removeEventListener('scroll', onScroll);
    near.disconnect();
    seen.disconnect();
    timers.forEach((t) => clearTimeout(t));
    timers.clear();
    decoded.clear();
    if (stage) {
      const s = stage;
      stage = null;
      idle(() => disposeStage(s), 1500);
    }
  };

  const finished = (el: HTMLElement) => {
    reveal(el);
    remaining -= 1;
    if (remaining <= 0) cleanupAll();
  };

  const run = (el: HTMLElement) =>
    new Promise<void>(async (done) => {
      await nextTask();
      const [img, s] = await Promise.all([prepareImage(el), Promise.resolve(getStage())]);
      const w = el.clientWidth;
      const h = el.clientHeight;
      if (!img || !s || w <= 0 || h <= 0) {
        if (!s) el.classList.add('is-fallback');
        finished(el);
        return done();
      }

      const pw = Math.max(1, Math.round(w * s.dpr));
      const ph = Math.max(1, Math.round(h * s.dpr));
      const radiusRatio = Number(el.dataset.radius) || DEFAULT_SHOT_RADIUS_RATIO;
      const radiusPx = pw * radiusRatio;

      // 最初の描画コマとはフレームを分けてテクスチャ転送とデッサン書き出しを済ませる
      uploadAndBake(s, img, pw, ph, seedOf(el));
      await nextFrame();

      const { canvas } = s;
      if (canvas.width !== pw || canvas.height !== ph) {
        canvas.width = pw;
        canvas.height = ph;
      }
      renderDrawFrame(s, pw, ph, radiusPx, 0, 0);
      el.append(canvas);
      await nextFrame();
      el.classList.add('is-painting');

      let start = 0;
      const frame = (now: number) => {
        if (!start) start = now;
        const ms = now - start;
        const drawVal = ease(clamp01(ms / DRAW));
        const colorVal = ease(clamp01((ms - COLOR_FROM) / COLOR));
        renderDrawFrame(s, pw, ph, radiusPx, drawVal, colorVal);
        if (ms < TOTAL) {
          requestAnimationFrame(frame);
          return;
        }
        // 最後のコマは写真そのものと同じ見た目。<img> を出してから次のコマで canvas を外す
        finished(el);
        requestAnimationFrame(() => {
          el.classList.remove('is-painting');
          canvas.remove();
          done();
        });
      };
      requestAnimationFrame(frame);
    });

  const play = (el: HTMLElement) => {
    if (!probeOk || stageFailed) {
      state.set(el, 'done');
      seen.unobserve(el);
      finished(el);
      return;
    }
    state.set(el, 'queued');
    queue = queue.then(() => {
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

  const watch = (el: HTMLElement) => {
    if (timers.has(el) || state.get(el) !== 'waiting') return;
    const check = () => {
      timers.delete(el);
      if (state.get(el) !== 'waiting') return;
      if (!isInView(el)) return;
      if (isCalm()) play(el);
      else timers.set(el, window.setTimeout(check, 100));
    };
    timers.set(el, window.setTimeout(check, 120));
  };

  if (probeOk) {
    const warm = () => idle(() => getStage(), 1200);
    if (document.readyState === 'complete') warm();
    else window.addEventListener('load', warm, { once: true });
  }

  const near = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        near.unobserve(e.target);
        if (probeOk) prepareImage(e.target as HTMLElement);
      }
    },
    { rootMargin: '60% 0px 60% 0px' },
  );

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
