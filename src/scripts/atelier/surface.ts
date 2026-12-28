// 焼き込んだ画像に、近くで見たときの細かい質感と、場面全体の色の調整を足す。
//
// 焼き込み画像の細かさは壁で 1cm あたり 1 画素ほどなので、近づくとのっぺりして見える。
// そこで漆喰のこて跡・木目・芝のむらを、1 枚の小さな繰り返し画像（surface.webp）から計算して重ねる。
// 照明の計算はせず、焼き込んだ明るさに掛け合わせるだけなので、描く負荷はほとんど増えない。
//
// surface.webp: R・G = 凹凸の傾き、B = 色むら（scripts/atelier-blender/surface_tile.py で作る）

import {
  LinearMipmapLinearFilter,
  MeshBasicMaterial,
  NoColorSpace,
  RepeatWrapping,
  TextureLoader,
  type Texture,
} from 'three';
import { ROOM } from './config';
import { REFLECT_GLSL, type EnvUniforms } from './reflection';

export const SURFACE_SRC = '/atelier/surface.webp';

/**
 * plaster: 漆喰の壁と天井（部屋の殻。床には木目）
 * wood: 木の家具・腰板
 * paper: 壁に貼った紙（紙の目）
 * gloss: 艶のあるもの（真鍮・塗装・陶器）。粗さと金属度の画像がある前提
 * indoor: 室内のそのほか（質感は足さず、色だけそろえる）
 * outdoor: 建物
 * plants: 花壇の草花
 * tree: 近くの木の板
 * ground / backdrop: 地面と、空（森は forest.ts）
 * window: 室内の窓から見える外の写真
 */
export type SurfaceKind = 'plaster' | 'gloss' | 'wood' | 'paper' | 'indoor' | 'outdoor' | 'plants' | 'tree' | 'ground' | 'backdrop' | 'window';

export function loadSurface(onLoad: () => void): Texture {
  const t = new TextureLoader().load(SURFACE_SRC, onLoad);
  t.colorSpace = NoColorSpace;
  t.wrapS = RepeatWrapping;
  t.wrapT = RepeatWrapping;
  t.minFilter = LinearMipmapLinearFilter;
  t.anisotropy = 4;
  return t;
}

const f = (v: number) => v.toFixed(4);

/** 芝の色。元の画像は枯れた色と緑が格子状に繰り返して見えるため、明るさ（木の影）だけを使い、色は付け直す */
export const GRASS_GLSL = /* glsl */ `
  vec3 grassTone(vec3 c, float n) {
    float l = dot(c, vec3(0.30, 0.59, 0.11));
    vec3 tint = mix(vec3(0.80, 1.16, 0.33), vec3(1.13, 1.13, 0.42), smoothstep(-0.45, 0.6, n));
    return l * tint * 1.12;
  }
`;

/** 質感と色の調整に使う関数（森の木と草地も同じものを使う） */
export const SURFACE_HEAD = /* glsl */ `
  uniform sampler2D uSurface;
  varying vec3 vWorld;
  // 画像が届く前（中身が 0）は質感なしとして扱う
  vec3 surf(vec2 uv) {
    vec4 s = texture2D(uSurface, uv);
    return s.a > 0.5 && s.b > 0.0 ? s.rgb * 2.0 - 1.0 : vec3(0.0);
  }
  ${GRASS_GLSL}
  // 暗い所を少し持ち上げる（黒くつぶれた木陰や軒下に色を戻す）
  vec3 lift(vec3 c, float k, vec3 tint) {
    float l = dot(c, vec3(0.30, 0.59, 0.11));
    return c + tint * k * exp(-l * 14.0) + c * k * 5.0 * exp(-l * 7.0);
  }
  // 朝の光のめりはり: 影をわずかに締め、日なたを明るくする。sat は色の濃さ
  vec3 grade(vec3 c, float sat) {
    float l = dot(c, vec3(0.30, 0.59, 0.11));
    return max(vec3(0.0), mix(vec3(l), c, sat)) * mix(0.88, 1.10, smoothstep(0.04, 0.5, l));
  }
  // 朝もや: カメラから遠いほど、地面に近いほど濃い。森の奥行きはこの濃さの差で見える
  const vec3 MIST = vec3(0.55, 0.54, 0.36);
  float mistAmount(vec3 w) {
    float d = max(0.0, distance(w, cameraPosition) - 17.0) / 56.0;
    return (1.0 - exp(-pow(d, 1.25))) * mix(1.0, 0.6, smoothstep(1.0, 15.0, w.y));
  }
  vec3 mist(vec3 c, vec3 w) {
    // 木々の間から差す朝日の筋。日差しの向き（cottage.py の SUN_DIR・SUN_EL）に沿って同じ明るさになる
    vec2 across = vec2(dot(w, vec3(0.811, 0.0, 0.584)), dot(w, vec3(0.256, 0.899, -0.355)));
    float ray = surf(across * vec2(0.045, 0.012)).z + surf(across * vec2(0.11, 0.02) + 0.4).z * 0.5;
    return mix(c, MIST * (1.0 + 0.30 * clamp(ray, -0.6, 1.0)), mistAmount(w));
  }
`;

const BODY: Record<SurfaceKind, string> = {
  plaster: /* glsl */ `
    {
      vec3 w = vWorld;
      float onX = max(step(abs(w.x - ${f(ROOM.x0)}), 0.012), step(abs(w.x - ${f(ROOM.x1)}), 0.012));
      float onZ = max(step(abs(w.z - ${f(ROOM.z0)}), 0.012), step(abs(w.z - ${f(ROOM.z1)}), 0.012));
      float onTop = step(${f(ROOM.h - 0.015)}, w.y);
      float floorA = 1.0 - step(0.012, abs(w.y));
      vec2 uv = onX > 0.5 ? vec2(w.z, w.y) : (onZ > 0.5 ? vec2(w.x, w.y) : vec2(w.x, w.z));
      float wall = max(max(onX, onZ), onTop) * (1.0 - floorA);
      if (wall > 0.5) {
        // 日陰の漆喰が灰色に沈まないよう、わずかに暖かく明るくする
        diffuseColor.rgb *= vec3(1.07, 1.045, 1.01);
        vec3 a = surf(uv * 0.5);
        vec3 b = surf(uv.yx * 2.3 + 0.37);
        // 机のランプと左の窓の光が、壁のこて跡に斜めから当たる
        vec3 toLamp = vec3(-0.62, 1.25, -1.62) - w;
        vec3 toWin = vec3(-2.4, 1.7, -0.2) - w;
        vec3 l3 = normalize(toLamp) / (0.5 + dot(toLamp, toLamp)) + normalize(toWin) * 0.35;
        vec2 l = onX > 0.5 ? vec2(l3.z, l3.y) : (onZ > 0.5 ? vec2(l3.x, l3.y) : vec2(l3.x, l3.z));
        l /= max(0.35, length(l));
        float relief = dot(a.xy, l) * 0.042 + dot(b.yx, l) * 0.030;
        diffuseColor.rgb *= 1.0 - relief + a.z * 0.038 + b.z * 0.02;
        // ランプのまわりの明るさ
        float d = length(toLamp);
        diffuseColor.rgb *= 1.0 + vec3(0.20, 0.15, 0.08) * exp(-d * d * 1.1);
        // 腰板のすぐ上と、郵便受けのまわりに落ちる影（焼き込み画像では細かさが足りず消えている）
        float shade = 0.22 * exp(-max(0.0, w.y - 0.765) * 26.0);
        if (w.z > ${f(ROOM.z1 - 0.012)}) {
          vec2 q = max(abs(w.xy - vec2(1.33, 0.93)) - vec2(0.215, 0.19), 0.0);
          shade += 0.34 * exp(-length(q) * 30.0);
        }
        diffuseColor.rgb *= 1.0 - shade * vec3(0.85, 1.0, 1.12);
      } else if (floorA > 0.5) {
        float g = surf(vec2(w.z * 0.55, w.x * 5.0)).z * 0.6 + surf(vec2(w.z * 1.7, w.x * 17.0)).z * 0.4;
        diffuseColor.rgb *= 1.0 + g * 0.16;
      }
    }
  `,
  wood: /* glsl */ `
    {
      // 面の向きに合わせて、木目を縦（縦の板）か横（天板）に流す
      vec3 n = normalize(cross(dFdx(vWorld), dFdy(vWorld)));
      vec3 an = abs(n);
      vec2 uv = an.y > 0.6 ? vec2(vWorld.x, vWorld.z * 9.0) : vec2(vWorld.y, (an.x > an.z ? vWorld.z : vWorld.x) * 9.0);
      float g = surf(uv * vec2(0.8, 0.9)).z * 0.55 + surf(uv * vec2(2.1, 2.6) + 0.31).z * 0.45;
      diffuseColor.rgb *= 1.0 + g * 0.13;
    }
  `,
  paper: /* glsl */ `
    diffuseColor.rgb *= 1.0 + dot(surf(vWorld.xy * 7.0).xy, vec2(-0.5, 0.8)) * 0.030 + surf(vWorld.xy * 3.0).z * 0.012;
  `,
  gloss: '',
  indoor: '',
  outdoor: /* glsl */ `
    diffuseColor.rgb = grade(lift(diffuseColor.rgb, 0.012, vec3(0.8, 0.95, 1.15)) * vec3(1.08, 1.05, 1.01), 1.08);
    // 扉の上の明かり取り窓（cottage.py の transom_in）。日に焼けて桃色に見えるので、奥の灯りがほのかに透ける色にする
    if (abs(vWorld.z - 2.66) < 0.012 && abs(vWorld.x - 0.05) < 0.5 && vWorld.y > 2.17 && vWorld.y < 2.37) {
      float glow = exp(-pow((vWorld.x - 0.05) * 2.6, 2.0)) * smoothstep(2.40, 2.18, vWorld.y);
      diffuseColor.rgb = mix(vec3(0.050, 0.036, 0.026), vec3(0.46, 0.25, 0.09), glow);
    }
  `,
  plants: /* glsl */ `
    {
      vec3 c = diffuseColor.rgb;
      // 日の当たった葉が黄色く光りすぎるので、黄緑の所だけを落ち着いた緑へ寄せる（花の白・紫は変えない）
      float leaf = smoothstep(0.25, 0.7, (min(c.r, c.g) - c.b) / max(1e-3, max(c.r, c.g)));
      vec3 g = dot(c, vec3(0.30, 0.59, 0.11)) * vec3(0.80, 1.16, 0.34);
      c = mix(c, g, leaf * 0.62);
      // 花びらは葉より色を立てる
      diffuseColor.rgb = grade(lift(c, 0.012, vec3(0.8, 1.0, 0.9)) * vec3(1.06, 1.05, 1.01), mix(1.22, 1.05, leaf));
    }
  `,
  tree: /* glsl */ `
    diffuseColor.rgb = grade(lift(diffuseColor.rgb, 0.011, vec3(0.75, 1.0, 0.8)) * vec3(1.02, 1.08, 0.94), 1.0);
    diffuseColor.rgb = mist(diffuseColor.rgb, vWorld);
  `,
  ground: /* glsl */ `
    {
      vec2 uv = vWorld.xz;
      float n = surf(uv * 0.045).z + surf(uv * 0.21).z * 0.5;
      float grit = surf(uv * 1.6).z * 0.6 + surf(uv * 5.0).z * 0.5;
      float r2g = diffuseColor.r / max(1e-3, diffuseColor.g);
      // 砂利（橙が強い）と石畳のすき間はそのまま
      float grass = 1.0 - smoothstep(1.42, 1.62, r2g);
      // 芝の範囲の画像があれば、日なたの赤みがかった芝も芝として扱う
      #ifdef USE_GRASS_MASK
        grass = max(grass, texture2D(uGrassMask, vec2((uv.x + 13.0) / 26.0, 1.0 - (uv.y + 11.0) / 24.0)).r);
      #endif
      vec3 g3 = grassTone(diffuseColor.rgb, n) * (1.0 + grit * 0.28);
      diffuseColor.rgb = grade(lift(mix(diffuseColor.rgb * 1.08, g3, grass), 0.008, vec3(0.8, 1.0, 0.8)), 1.04);
    }
  `,
  window: /* glsl */ `
    {
      vec3 c = diffuseColor.rgb;
      // 足もとの平らな所に写り込んだ青い部分は、草地として扱う
      if (vWorld.y < -0.3) c = mix(c, vec3(0.20, 0.19, 0.10), smoothstep(0.62, 0.85, c.b / max(1e-3, c.g)));
      // 地平線より下の黄色い草地だけを、手前の芝と同じ色にする
      float yellow = smoothstep(0.18, 0.42, (min(c.r, c.g) - c.b) / max(1e-3, c.g));
      float low = 1.0 - smoothstep(3.0, 7.0, vWorld.y);
      float n = surf(vWorld.xz * 0.045).z;
      vec3 g3 = grassTone(c, n);
      c = mix(c, g3, yellow * low * smoothstep(0.02, 0.10, dot(c, vec3(0.333))));
      // 遠くの森は空気をはさんで少し淡く見える。建物との奥行きの差が出る
      float dark = exp(-dot(c, vec3(0.30, 0.59, 0.11)) * 9.0);
      c = lift(c, 0.006, vec3(0.75, 1.0, 0.85)) + vec3(0.010, 0.0155, 0.0145) * dark;
      diffuseColor.rgb = c * vec3(1.05, 1.03, 0.99);
    }
  `,
  backdrop: /* glsl */ `
    {
      // 写真の森は使わず、空だけを見せる（森は forest.ts が実際の奥行きに立てる）。
      // 画像は C から見た景色で、縦は仰角 66〜-24 度（exterior_web.py の LAT）
      vec3 d = vWorld - vec3(-5.5, 1.6, 10.5);
      float el = degrees(atan(d.y, length(d.xz)));
      vec3 c = diffuseColor.rgb;
      vec3 above = textureLod(map, vec2(vMapUv.x, (66.0 - max(el, 29.0)) / 90.0), 6.0).rgb;
      c = mix(above, c, smoothstep(23.5, 29.0, el));
      // 地平に近い空は朝もやに溶ける
      c = mix(MIST * 1.06, c * vec3(1.05, 1.03, 0.99), smoothstep(-1.0, 22.0, el));
      // いちばん奥の木立。写真の森を小さく縮めて、もやの中にうっすら見せる
      float far = clamp(el * 2.6, 0.5, 30.0);
      vec3 t = textureLod(map, vec2(fract(vMapUv.x * 2.6), (66.0 - far) / 90.0), 1.0).rgb;
      float dark = 1.0 - smoothstep(0.10, 0.42, dot(t, vec3(0.30, 0.59, 0.11)));
      c = mix(c, MIST * vec3(0.60, 0.66, 0.62), dark * 0.5 * (1.0 - smoothstep(8.0, 10.5, el)));
      diffuseColor.rgb = c;
    }
  `,
};

/** 室内に共通: 明暗の差をほんの少し強める（中間の明るさは変えない） */
const INDOOR_TAIL = /* glsl */ `
  {
    vec3 c = diffuseColor.rgb;
    float l = dot(c, vec3(0.30, 0.59, 0.11));
    diffuseColor.rgb = c * mix(0.93, 1.07, smoothstep(0.03, 0.55, l));
  }
`;

export interface EnrichOptions {
  /** 映り込みの元（無ければ映さない） */
  env?: EnvUniforms;
  /** 世界座標の法線（xyz を 0〜1 に写した画像） */
  normal?: Texture | null;
  /** 粗さ（G）と金属度（B） */
  orm?: Texture | null;
  /** 芝の範囲（ground だけ） */
  grassMask?: Texture;
}

/** 法線・粗さの画像がないときの、面の種類ごとの既定の艶（粗さ、正面の反射率） */
const SHEEN: Partial<Record<SurfaceKind, [number, number]>> = {
  plaster: [0.42, 0.03],
  wood: [0.55, 0.035],
  gloss: [0.3, 0.05],
};

/** 焼き込み画像を貼った材質に、質感・色の調整・映り込みを足す */
export function enrich(
  mat: MeshBasicMaterial,
  kind: SurfaceKind,
  surface: Texture,
  opts: EnrichOptions = {},
): MeshBasicMaterial {
  const indoor = kind === 'plaster' || kind === 'wood' || kind === 'indoor' || kind === 'gloss';
  const { env, normal, orm } = opts;
  const sheen = env ? SHEEN[kind] : undefined;
  let head = opts.grassMask ? `#define USE_GRASS_MASK\nuniform sampler2D uGrassMask;\n${SURFACE_HEAD}` : SURFACE_HEAD;
  let gloss = '';
  if (env && sheen) {
    head += `\n${REFLECT_GLSL}`;
    if (normal) head += '\nuniform sampler2D uNormalW;';
    if (orm) head += '\nuniform sampler2D uOrm;';
    gloss = /* glsl */ `
      {
        vec3 geo = normalize(cross(dFdx(vWorld), dFdy(vWorld)));
        ${normal ? 'vec3 nw = normalize(texture2D(uNormalW, vMapUv).xyz * 2.0 - 1.0);' : 'vec3 nw = geo;'}
        ${orm ? 'vec2 rm = texture2D(uOrm, vMapUv).gb;' : `vec2 rm = vec2(${f(sheen[0])}, 0.0);`}
        ${
          kind === 'plaster'
            ? // 映り込むのは床だけ（壁と天井はつや消し）。木目でわずかに揺らす
              /* glsl */ `
          if (abs(vWorld.y) < 0.012) {
            vec3 g = surf(vec2(vWorld.x * 9.0, vWorld.z * 0.8));
            vec3 fn = normalize(vec3(g.x * 0.02, 1.0, g.y * 0.02));
            diffuseColor.rgb = withReflection(diffuseColor.rgb, fn, clamp(rm.x + g.z * 0.08, 0.05, 1.0), 0.0, ${f(sheen[1])});
          }`
            : `diffuseColor.rgb = withReflection(diffuseColor.rgb, nw, rm.x, rm.y, ${f(sheen[1])});`
        }
      }`;
  }
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uSurface = { value: surface };
    if (opts.grassMask) shader.uniforms.uGrassMask = { value: opts.grassMask };
    if (gloss) Object.assign(shader.uniforms, env);
    if (gloss && normal) shader.uniforms.uNormalW = { value: normal };
    if (gloss && orm) shader.uniforms.uOrm = { value: orm };
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWorld;')
      .replace('#include <project_vertex>', '#include <project_vertex>\nvWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${head}`)
      .replace('#include <map_fragment>', `#include <map_fragment>\n${BODY[kind]}${indoor ? INDOOR_TAIL : ''}${gloss}`);
  };
  mat.customProgramCacheKey = () => `atelier-${kind}-${gloss ? 1 : 0}${normal ? 'n' : ''}${orm ? 'r' : ''}${opts.grassMask ? 'g' : ''}`;
  return mat;
}
