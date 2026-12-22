// 家のまわりの芝生。1 本ずつの葉を、GPU のインスタンス描画でまとめて生やす。
// 葉の色は根もとの地面の画像（焼き込んだ木の影を含む）から取るので、影の中の葉は暗く、日なたの葉は明るくなる。
// 石畳・砂利・建物の下には生やさない（grass-mask.png の白い所だけ。scripts/atelier-blender/grass_mask.py で作る）。

import {
  BufferAttribute,
  DoubleSide,
  InstancedBufferAttribute,
  InstancedBufferGeometry,
  Mesh,
  ShaderMaterial,
  Sphere,
  Vector3,
  type Texture,
} from 'three';
import { GRASS_GLSL } from './surface';

export const GRASS_MASK_SRC = '/atelier/grass-mask.png';

/** 地面の画像が覆う範囲（exterior*.glb の Ground と同じ） */
const GROUND = { x0: -13, z0: -11, w: 26, d: 24, y: -0.42 } as const;
/** 芝を生やす範囲。外観を見る場所と、扉までの道から見える所 */
const AREA = { x0: -11.5, x1: 9.5, z0: -4, z1: 12.4 } as const;

async function loadMask(): Promise<(x: number, z: number) => boolean> {
  const img = new Image();
  img.src = GRASS_MASK_SRC;
  await img.decode();
  const c = document.createElement('canvas');
  c.width = img.width;
  c.height = img.height;
  const ctx = c.getContext('2d', { willReadFrequently: true })!;
  ctx.drawImage(img, 0, 0);
  const { data } = ctx.getImageData(0, 0, c.width, c.height);
  return (x, z) => {
    const u = Math.floor(((x - GROUND.x0) / GROUND.w) * c.width);
    const v = Math.floor(((z - GROUND.z0) / GROUND.d) * c.height);
    if (u < 0 || v < 0 || u >= c.width || v >= c.height) return false;
    return data[(v * c.width + u) * 4] > 127;
  };
}

/** 毎回同じ並びになる乱数 */
function seeded(seed: number) {
  let s = seed;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** 葉 1 本: 根もとが広く、先でとがる。高さ 0→1、幅 -0.5→0.5 */
const BLADE = new Float32Array([-0.5, 0, 0, 0.5, 0, 0, -0.36, 0.5, 0, 0.36, 0.5, 0, 0, 1, 0]);
const BLADE_INDEX = [0, 1, 2, 2, 1, 3, 2, 3, 4];

export async function buildGrass(opts: { ground: Texture; surface: Texture; light: boolean }): Promise<Mesh> {
  const allowed = await loadMask();
  const count = opts.light ? 26000 : 90000;
  const r = seeded(20261222);
  const at = new Float32Array(count * 4); // x, z, 向き, 高さ
  let n = 0;
  for (let tries = 0; n < count && tries < count * 3; tries++) {
    const x = AREA.x0 + r() * (AREA.x1 - AREA.x0);
    const z = AREA.z0 + r() * (AREA.z1 - AREA.z0);
    const turn = r();
    const tall = r();
    if (!allowed(x, z)) continue;
    at.set([x, z, turn * Math.PI * 2, 0.035 + 0.055 * tall * tall + 0.02 * turn], n * 4);
    n++;
  }

  const geo = new InstancedBufferGeometry();
  geo.setAttribute('position', new BufferAttribute(BLADE, 3));
  geo.setIndex(BLADE_INDEX);
  geo.setAttribute('aAt', new InstancedBufferAttribute(at, 4));
  geo.instanceCount = n;
  geo.boundingSphere = new Sphere(new Vector3(-1, GROUND.y, 4), 15);

  const mat = new ShaderMaterial({
    side: DoubleSide,
    uniforms: {
      uGround: { value: opts.ground },
      uSurface: { value: opts.surface },
      uWidth: { value: opts.light ? 0.017 : 0.011 },
    },
    vertexShader: /* glsl */ `
      attribute vec4 aAt;
      uniform sampler2D uGround;
      uniform sampler2D uSurface;
      uniform float uWidth;
      varying vec3 vColor;
      ${GRASS_GLSL}
      void main() {
        vec2 root = aAt.xy;
        float t = position.y;
        vec2 dir = vec2(cos(aAt.z), sin(aAt.z));
        // 遠くの葉は細くなりすぎてちらつくので、少し太くして背を低くする
        float dist = distance(cameraPosition, vec3(root.x, ${GROUND.y.toFixed(2)}, root.y));
        float wide = uWidth * (1.0 + smoothstep(5.0, 18.0, dist) * 0.9);
        float h = aAt.w * mix(1.0, 0.75, smoothstep(9.0, 20.0, dist));
        vec2 lean = vec2(-dir.y, dir.x) * t * t * h * (0.35 + 0.5 * fract(aAt.z * 7.31));
        vec3 p = vec3(root.x, ${GROUND.y.toFixed(2)}, root.y);
        p.xz += dir * position.x * wide + lean;
        p.y += t * h - 0.004;
        gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.0);

        vec2 uv = (root - vec2(${GROUND.x0.toFixed(1)}, ${GROUND.z0.toFixed(1)})) / vec2(${GROUND.w.toFixed(1)}, ${GROUND.d.toFixed(1)});
        vec3 g = textureLod(uGround, uv, 1.5).rgb;
        float n = textureLod(uSurface, root * 0.045, 1.0).b * 2.0 - 1.0 + (textureLod(uSurface, root * 0.21, 1.0).b * 2.0 - 1.0) * 0.5;
        // 根もとは暗く、先は日が透けて明るい。1 本ごとに少し色を変える
        float vary = fract(sin(aAt.z * 91.7) * 437.5);
        vColor = grassTone(g, n + (vary - 0.5) * 0.7) * mix(0.62, 1.42, t) * (0.86 + 0.28 * vary) + vec3(0.003, 0.005, 0.002);
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vColor;
      void main() {
        gl_FragColor = vec4(vColor, 1.0);
        #include <colorspace_fragment>
      }
    `,
  });
  const mesh = new Mesh(geo, mat);
  mesh.name = 'Grass';
  return mesh;
}
