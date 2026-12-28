// 家の奥の森。背景の写真（家から約 28m の円筒）に森まで写すと壁に貼った絵に見えるため、
// 実際に離れた場所へ木を 1 本ずつ立て、遠いほど朝もやに溶かす。カメラが動くと、手前の木と奥の木がずれて動く。
// 木の絵は近くの木の板（外観の glb の Tree…）と同じものを使い回すので、画像は増えない。

import {
  AddEquation,
  BufferAttribute,
  CustomBlending,
  DoubleSide,
  Group,
  InstancedBufferAttribute,
  InstancedBufferGeometry,
  Mesh,
  OneFactor,
  OneMinusSrcAlphaFactor,
  PlaneGeometry,
  ShaderMaterial,
  SrcAlphaFactor,
  type Texture,
  ZeroFactor,
} from 'three';
import { SURFACE_HEAD } from './surface';

/** 草地の高さ。庭の地面の画像（-0.418）のすぐ下 */
const Y = -0.44;
/** 日差しの反対へ伸びる影。cottage.py の SUN_DIR と SUN_EL（26 度）に合わせる */
const SHADOW = { x: 0.584, z: -0.811, len: 2.05 } as const;
/** 家を眺める場所（index.ts の outside）。手前の木から順に描くために使う */
const VIEW = { x: -8.6, z: 13 } as const;

interface Kind {
  /** 幹の根もとの横位置（画像の幅に対する割合） */
  foot: number;
  /** 葉だけを切り出して茂みにするときの、画像の上からの割合（0 なら使わない） */
  bush: number;
  tall: [number, number];
  weight: number;
}

/** 画像ごとの使い方。名前は外観の glb の材質名の末尾 */
const KINDS: Record<string, Kind> = {
  fir_tree_01_0: { foot: 0.47, bush: 0.62, tall: [12, 17], weight: 3 },
  fir_tree_01_1: { foot: 0.45, bush: 0, tall: [11, 15], weight: 2 },
  fir_tree_01_2: { foot: 0.43, bush: 0, tall: [10, 14], weight: 1 },
  pine_tree_01_0: { foot: 0.46, bush: 0, tall: [12, 17], weight: 3 },
  pine_tree_01_1: { foot: 0.49, bush: 0, tall: [11, 15], weight: 2 },
  pine_tree_01_2: { foot: 0.44, bush: 0, tall: [11, 15], weight: 2 },
  tree_small_02_0: { foot: 0.46, bush: 0.5, tall: [7, 11], weight: 4 },
};

function seeded(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface Plant {
  x: number;
  z: number;
  h: number;
  /** 画像の上から何割を使うか（木は 1、茂みは葉の所だけ） */
  crop: number;
  /** 明るさと左右の向き（負なら裏返す） */
  tone: number;
}

/** 木を立てる場所を決める。庭と、カメラの通る家の手前は空ける */
function plant(light: boolean): Map<string, Plant[]> {
  const r = seeded(20261228);
  const out = new Map<string, Plant[]>(Object.keys(KINDS).map((k) => [k, []]));
  const names = Object.entries(KINDS).flatMap(([k, v]) => Array<string>(v.weight).fill(k));
  const bushes = Object.keys(KINDS).filter((k) => KINDS[k].bush > 0);
  const placed: { x: number; z: number }[] = [];
  const free = (x: number, z: number, gap: number) => placed.every((p) => (p.x - x) ** 2 + (p.z - z) ** 2 > gap * gap);
  const spot = (r0: number, r1: number) => {
    // 遠いほど広いので、面積あたりの本数がそろうように選ぶ
    const d = Math.sqrt(r0 * r0 + r() * (r1 * r1 - r0 * r0));
    const a = r() * Math.PI * 2;
    return { x: Math.cos(a) * d, z: -2 + Math.sin(a) * d };
  };
  const scatter = (count: number, r0: number, r1: number, gap: number, add: (x: number, z: number) => void) => {
    let n = 0;
    for (let t = 0; n < count && t < count * 12; t++) {
      const { x, z } = spot(r0, r1);
      if (z > 5 || !free(x, z, gap)) continue;
      placed.push({ x, z });
      add(x, z);
      n++;
    }
  };
  scatter(light ? 150 : 300, 16, 62, 2.4, (x, z) => {
    const k = names[Math.floor(r() * names.length)];
    const [a, b] = KINDS[k].tall;
    out.get(k)!.push({ x, z, h: a + r() * (b - a), crop: 1, tone: (0.72 + r() * 0.4) * (r() < 0.5 ? -1 : 1) });
  });
  scatter(light ? 90 : 190, 15, 52, 1.2, (x, z) => {
    const k = bushes[r() < 0.75 ? bushes.length - 1 : 0];
    out.get(k)!.push({ x, z, h: 0.9 + r() * r() * 2.4, crop: KINDS[k].bush, tone: (0.55 + r() * 0.35) * (r() < 0.5 ? -1 : 1) });
  });
  for (const list of out.values()) list.sort((a, b) => Math.hypot(a.x - VIEW.x, a.z - VIEW.z) - Math.hypot(b.x - VIEW.x, b.z - VIEW.z));
  return out;
}

/** 草地。庭の画像の外側から森の奥まで、本物の平面として続く */
function meadow(surface: Texture): Mesh {
  const geo = new PlaneGeometry(180, 180);
  geo.rotateX(-Math.PI / 2);
  const mat = new ShaderMaterial({
    depthWrite: false,
    uniforms: { uSurface: { value: surface } },
    vertexShader: /* glsl */ `
      varying vec3 vWorld;
      void main() {
        vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
        gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      ${SURFACE_HEAD}
      void main() {
        vec2 uv = vWorld.xz;
        float n = surf(uv * 0.045).z + surf(uv * 0.21).z * 0.5;
        float grit = surf(uv * 1.6).z * 0.6 + surf(uv * 5.0).z * 0.5;
        // 森の中ほど日が届かず暗い。木もれ日のむらを、影の伸びる向きに引き伸ばして足す
        float deep = smoothstep(13.0, 26.0, length(uv - vec2(0.0, 2.0)));
        vec2 s = vec2(dot(uv, vec2(${SHADOW.x}, ${SHADOW.z})), dot(uv, vec2(${-SHADOW.z}, ${SHADOW.x})));
        float sun = smoothstep(-0.05, 0.45, surf(s * vec2(0.018, 0.06)).z + surf(s * vec2(0.05, 0.17) + 0.3).z * 0.6);
        float l = mix(0.20, mix(0.085, 0.30, sun), deep);
        vec3 c = grassTone(vec3(l), n) * (1.0 + grit * 0.28);
        // 木の下は落ち葉で少し茶色い
        c = mix(c, l * vec3(1.25, 0.92, 0.45), deep * 0.35 * smoothstep(-0.2, 0.5, n));
        gl_FragColor = vec4(mist(c, vWorld), 1.0);
        #include <colorspace_fragment>
      }
    `,
  });
  const m = new Mesh(geo, mat);
  m.position.set(0, Y, -10);
  m.name = 'Meadow';
  m.renderOrder = -2.8;
  return m;
}

const CARD = new Float32Array([-0.5, 0, 0, 0.5, 0, 0, 0.5, 1, 0, -0.5, 1, 0]);

function cards(map: Texture, kind: Kind, list: Plant[], surface: Texture): Mesh[] {
  const at = new Float32Array(list.length * 4);
  const crop = new Float32Array(list.length);
  list.forEach((p, i) => {
    at.set([p.x, p.z, p.h, p.tone], i * 4);
    crop[i] = p.crop;
  });
  const img = map.image as { width: number; height: number };
  const geo = new InstancedBufferGeometry();
  geo.setAttribute('position', new BufferAttribute(CARD, 3));
  geo.setIndex([0, 1, 2, 0, 2, 3]);
  geo.setAttribute('aAt', new InstancedBufferAttribute(at, 4));
  geo.setAttribute('aCrop', new InstancedBufferAttribute(crop, 1));
  geo.instanceCount = list.length;
  const uniforms = { uMap: { value: map }, uSurface: { value: surface } };
  const head = /* glsl */ `
    attribute vec4 aAt;
    attribute float aCrop;
    varying vec3 vWorld;
    varying vec2 vUv2;
    varying vec2 vKind; // 明るさ、茂みかどうか
    const float ASPECT = ${(img.width / img.height).toFixed(4)};
    const float FOOT = ${kind.foot.toFixed(3)};
    // 根もとを中心にした横位置（m）。裏返した木は左右を入れ替える
    float across() {
      float side = sign(aAt.w);
      vUv2 = vec2(position.x + 0.5, (1.0 - position.y) * aCrop);
      vKind = vec2(abs(aAt.w), step(aCrop, 0.99));
      return (vUv2.x - FOOT) * side * aAt.z / aCrop * ASPECT;
    }
  `;

  const tree = new Mesh(
    geo,
    new ShaderMaterial({
      side: DoubleSide,
      uniforms,
      // 葉の縁を滑らかにする。縁の透け具合は画面の透明度へ書き込まない（ページの白が透けるため）
      alphaToCoverage: true,
      blending: CustomBlending,
      blendEquation: AddEquation,
      blendSrc: OneFactor,
      blendDst: ZeroFactor,
      blendSrcAlpha: ZeroFactor,
      blendDstAlpha: OneFactor,
      vertexShader: /* glsl */ `
        ${head}
        void main() {
          vec3 p = vec3(aAt.x, ${Y.toFixed(2)}, aAt.y);
          // 縦の軸のまわりだけ、いつもカメラへ向ける
          vec2 to = normalize(cameraPosition.xz - p.xz);
          float w = across();
          p.xz += vec2(to.y, -to.x) * w;
          p.y += position.y * aAt.z - 0.03;
          vWorld = p;
          gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uMap;
        varying vec2 vUv2;
        varying vec2 vKind;
        ${SURFACE_HEAD}
        void main() {
          vec4 t = texture2D(uMap, vUv2);
          float up = vWorld.y - ${Y.toFixed(2)};
          // 茂みの下の端は、切り口が見えないよう草の丈でぼかす
          float a = t.a * mix(1.0, smoothstep(0.0, 0.35, up + surf(vWorld.xz * 2.0 + vWorld.y).z * 0.25), vKind.y);
          a = (a - 0.36) / max(fwidth(a), 1e-4) + 0.5;
          if (a <= 0.0) discard;
          vec3 c = t.rgb / max(t.a, 0.5);
          // 森の中の幹と下枝は、上の葉にさえぎられて暗い
          c *= vKind.x * mix(0.62, 1.0, smoothstep(0.5, 8.0, up));
          c = grade(lift(c, 0.011, vec3(0.75, 1.0, 0.8)) * vec3(1.02, 1.08, 0.94), 0.92);
          gl_FragColor = vec4(mist(c, vWorld), min(a, 1.0));
          #include <colorspace_fragment>
        }
      `,
    }),
  );
  tree.name = 'Forest';

  const shade = new Mesh(
    geo,
    new ShaderMaterial({
      side: DoubleSide,
      uniforms,
      transparent: true,
      depthWrite: false,
      blending: CustomBlending,
      blendEquation: AddEquation,
      blendSrc: SrcAlphaFactor,
      blendDst: OneMinusSrcAlphaFactor,
      blendSrcAlpha: ZeroFactor,
      blendDstAlpha: OneFactor,
      vertexShader: /* glsl */ `
        ${head}
        void main() {
          vec3 p = vec3(aAt.x, ${(Y + 0.004).toFixed(3)}, aAt.y);
          float w = across();
          p.xz += vec2(${-SHADOW.z}, ${SHADOW.x}) * w + vec2(${SHADOW.x}, ${SHADOW.z}) * position.y * aAt.z * ${SHADOW.len};
          vWorld = p;
          gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uMap;
        varying vec2 vUv2;
        varying vec2 vKind;
        ${SURFACE_HEAD}
        void main() {
          // 遠い影ほど縁がぼける
          float a = texture2D(uMap, vUv2, 2.0).a * 0.5 * (1.0 - mistAmount(vWorld));
          gl_FragColor = vec4(0.010, 0.018, 0.010, a);
          #include <colorspace_fragment>
        }
      `,
    }),
  );
  shade.name = 'ForestShade';
  shade.renderOrder = -2.6;
  for (const m of [tree, shade]) m.frustumCulled = false;
  return [tree, shade];
}

/** maps: 外観の glb の材質名 → 木の画像 */
export function buildForest(opts: { maps: Map<string, Texture>; surface: Texture; light: boolean }): Group {
  const g = new Group();
  g.name = 'ForestGroup';
  g.add(meadow(opts.surface));
  for (const [name, list] of plant(opts.light)) {
    const map = [...opts.maps].find(([k]) => k.endsWith(name))?.[1];
    if (map && list.length) g.add(...cards(map, KINDS[name], list, opts.surface));
  }
  return g;
}
