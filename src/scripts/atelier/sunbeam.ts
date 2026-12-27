// 左の窓から差し込む光の筋。窓の縦の線から日差しの向きへ伸ばした薄い膜を何枚か重ね、ほこりに光が当たって見えるようにする。
// 膜は奥行きを確かめて描くので、机や像の後ろへ自然に回り込む。動かないので、描き直しの回数は増えない。

import { AdditiveBlending, BufferAttribute, BufferGeometry, DoubleSide, Mesh, ShaderMaterial } from 'three';
import { ROOM } from './config';

/** 窓の開口（interior.py の WY・WZ・WWd・WHt と揃える） */
export const WINDOW = { y: 1.62, z: -0.6, w: 1.2, h: 1.55 } as const;
/** 日差しの向き（焼き込んだ日だまりの位置と合わせる） */
const SUN = { x: 1, y: -0.62, z: -0.72 } as const;
/** 筋の長さ（x 方向、m） */
const REACH = 2.3;

export function buildSunbeam(light: boolean): Mesh<BufferGeometry, ShaderMaterial> {
  const sheets = light ? 10 : 18;
  const pos = new Float32Array(sheets * 4 * 3);
  const uvw = new Float32Array(sheets * 4 * 3);
  const index: number[] = [];
  for (let i = 0; i < sheets; i++) {
    const s = (i + 0.5) / sheets;
    const z = WINDOW.z + (s - 0.5) * WINDOW.w;
    for (let k = 0; k < 4; k++) {
      const far = k >> 1;
      const top = k & 1;
      const o = (i * 4 + k) * 3;
      pos[o] = ROOM.x0 + far * REACH * SUN.x;
      pos[o + 1] = WINDOW.y + (top - 0.5) * WINDOW.h + far * REACH * SUN.y;
      pos[o + 2] = z + far * REACH * SUN.z;
      uvw[o] = far;
      uvw[o + 1] = top;
      uvw[o + 2] = s;
    }
    const a = i * 4;
    index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
  }
  const geo = new BufferGeometry();
  geo.setAttribute('position', new BufferAttribute(pos, 3));
  geo.setAttribute('uvw', new BufferAttribute(uvw, 3));
  geo.setIndex(index);

  const mat = new ShaderMaterial({
    uniforms: { uGain: { value: 0.3 / sheets } },
    vertexShader: /* glsl */ `
      attribute vec3 uvw;
      varying vec3 vP;
      varying vec3 vWorld;
      void main() {
        vP = uvw;
        vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
        gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vP;
      varying vec3 vWorld;
      uniform float uGain;
      // 窓の桟の影。窓から離れるほどぼける
      float bars(float t, float n, float blur) {
        float d = abs(fract(t * n + 0.5) - 0.5);
        return smoothstep(0.02, 0.07 + blur, d);
      }
      void main() {
        float blur = vP.x * 0.35;
        float a = mix(bars(vP.y, 4.0, blur), 0.8, vP.x * 0.6) * mix(bars(vP.z, 4.0, blur), 0.8, vP.x * 0.6);
        float edge = smoothstep(0.0, 0.10 + blur * 0.4, vP.y) * smoothstep(1.0, 0.90 - blur * 0.4, vP.y);
        edge *= smoothstep(0.0, 0.08, vP.z) * smoothstep(1.0, 0.92, vP.z);
        float fade = smoothstep(0.0, 0.08, vP.x) * pow(1.0 - vP.x, 1.3);
        // 近づきすぎた膜は、面が見えないように消す
        float nearFade = smoothstep(0.25, 0.9, distance(vWorld, cameraPosition));
        gl_FragColor = vec4(vec3(1.0, 0.86, 0.64) * (a * edge * fade * nearFade * uGain), 1.0);
      }
    `,
    transparent: true,
    depthWrite: false,
    side: DoubleSide,
    blending: AdditiveBlending,
  });
  const mesh = new Mesh(geo, mat);
  mesh.renderOrder = 3;
  return mesh;
}
