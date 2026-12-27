// 映り込み。部屋の中と家の前で、まわりの景色を小さな六面体の画像（キューブマップ）に一度だけ写し取り、
// 床・真鍮・陶器・ガラスなどに、見る角度に応じて重ねる。毎コマ描き直さないので、負荷はほとんど増えない。

import {
  AddEquation,
  CubeCamera,
  CustomBlending,
  HalfFloatType,
  LinearFilter,
  LinearMipmapLinearFilter,
  OneFactor,
  OneMinusSrcAlphaFactor,
  ShaderMaterial,
  Vector3,
  WebGLCubeRenderTarget,
  ZeroFactor,
  type Object3D,
  type Scene,
  type WebGLRenderer,
} from 'three';

/** 材質どうしで共有する値。写し取るまでは uEnvOn が 0 で、何も映らない */
export interface EnvUniforms {
  uEnv: { value: unknown };
  uEnvOn: { value: number };
  /** 写し取った位置 */
  uEnvPos: { value: Vector3 };
  /** 映り込みの位置を合わせる箱（部屋の内側、または家の前の空間） */
  uEnvMin: { value: Vector3 };
  uEnvMax: { value: Vector3 };
}

export class EnvProbe {
  readonly uniforms: EnvUniforms;
  private target: WebGLCubeRenderTarget;

  constructor(
    private at: Vector3,
    min: Vector3,
    max: Vector3,
    size: number,
  ) {
    this.target = new WebGLCubeRenderTarget(size, {
      type: HalfFloatType,
      generateMipmaps: true,
      minFilter: LinearMipmapLinearFilter,
      magFilter: LinearFilter,
    });
    this.uniforms = {
      uEnv: { value: this.target.texture },
      uEnvOn: { value: 0 },
      uEnvPos: { value: at },
      uEnvMin: { value: min },
      uEnvMax: { value: max },
    };
  }

  /** まわりを写し取る。hide は写さないもの（ガラスなど） */
  capture(renderer: WebGLRenderer, scene: Scene, hide: readonly Object3D[] = []) {
    const shown = hide.map((o) => o.visible);
    hide.forEach((o) => (o.visible = false));
    // 描き込み先の画像を同時に読まないよう、写し取る間は外しておく
    this.uniforms.uEnvOn.value = 0;
    this.uniforms.uEnv.value = null;
    const cam = new CubeCamera(0.05, 80, this.target);
    cam.position.copy(this.at);
    cam.update(renderer, scene);
    hide.forEach((o, i) => (o.visible = shown[i]));
    this.uniforms.uEnv.value = this.target.texture;
    this.uniforms.uEnvOn.value = 1;
  }

  dispose() {
    this.target.dispose();
  }
}

/** シェーダーに足す関数。vWorld（世界座標）と cameraPosition を使う */
export const REFLECT_GLSL = /* glsl */ `
  uniform samplerCube uEnv;
  uniform float uEnvOn;
  uniform vec3 uEnvPos;
  uniform vec3 uEnvMin;
  uniform vec3 uEnvMax;

  // 反射の向きを、部屋の箱に当たる点へ向け直す（床に映る窓が、実際の窓の位置とずれないように）
  vec3 envAt(vec3 p, vec3 r, float rough) {
    vec3 a = (uEnvMax - p) / r;
    vec3 b = (uEnvMin - p) / r;
    vec3 far = max(a, b);
    float t = max(0.0, min(min(far.x, far.y), far.z));
    vec3 d = p + r * t - uEnvPos;
    // 離れた所のものほど、ざらついた面ではぼけて映る
    float lod = rough * 6.5 * mix(0.55, 1.0, clamp(t * 0.6, 0.0, 1.0));
    vec3 c = min(textureLod(uEnv, d, lod).rgb, vec3(1.0));
    // 窓やランプは画像の白より明るいので、強めに戻す
    float l = dot(c, vec3(0.30, 0.59, 0.11));
    return c * (1.0 + 2.2 * l * l * l);
  }

  // 面に映り込みを重ねる。base は焼き込んだ明るさ、rough は粗さ（0 で鏡）、metal は金属度
  vec3 withReflection(vec3 base, vec3 n, float rough, float metal, float f0) {
    if (uEnvOn < 0.5) return base;
    // 焼き込みで真っ暗な所（机の下など）は、まわりの光も届かないので映り込みを弱める
    float open = mix(smoothstep(0.004, 0.06, dot(base, vec3(0.30, 0.59, 0.11))), 1.0, metal * 0.6);
    vec3 v = normalize(vWorld - cameraPosition);
    if (dot(n, v) > 0.0) n = normalize(n - v * dot(n, v) * 1.02);
    float c = clamp(-dot(v, n), 0.0, 1.0);
    float f = f0 + (max(1.0 - rough, f0) - f0) * pow(1.0 - c, 5.0);
    vec3 e = envAt(vWorld, reflect(v, n), rough);
    // 金属は、元の色で染まった景色を映す。黄みの金属は真鍮の色へ寄せる（ライトの緑の塗装はそのまま）
    vec3 hue = mix(base / max(0.02, max(base.r, max(base.g, base.b))), vec3(1.0, 0.76, 0.36), 0.7 * smoothstep(1.0, 1.25, base.r / max(1e-3, base.g)));
    float el = dot(e, vec3(0.30, 0.59, 0.11));
    // 映る明暗の差を強めて、平らな塗り色でなく金属に見せる
    // 塗装した金属（緑のランプなど）は、焼き込んだ深い色を保ち、映り込みを薄く乗せるだけにする
    float painted = 1.0 - smoothstep(0.95, 1.1, base.r / max(1e-3, base.g));
    vec3 asMetal = dot(base, vec3(0.45, 0.45, 0.10)) * hue * 0.75 + e * hue * smoothstep(0.0, 0.5, el) * 0.95;
    asMetal = mix(asMetal, base * 0.8 + e * 0.10, painted);
    return mix(base * (1.0 - f * 0.6 * open) + e * f * open, asMetal * mix(0.35, 1.0, open), metal);
  }
`;

/**
 * 窓ガラス。透けて見える奥の景色に、映り込みの光を足す。
 * outsideDim: 家の外（x の小さい側）から見たとき、奥の部屋をどれだけ暗くするか。昼の外からは、部屋の中は暗く見える
 */
export function glassMaterial(env: EnvUniforms, strength = 1, outsideDim = 0): ShaderMaterial {
  return new ShaderMaterial({
    uniforms: { ...env, uStrength: { value: strength }, uOutsideDim: { value: outsideDim } },
    vertexShader: /* glsl */ `
      varying vec3 vWorld;
      varying vec3 vN;
      void main() {
        vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
        vN = normalize(mat3(modelMatrix) * normal);
        gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vWorld;
      varying vec3 vN;
      uniform float uStrength;
      uniform float uOutsideDim;
      ${REFLECT_GLSL}
      void main() {
        vec3 v = normalize(vWorld - cameraPosition);
        vec3 n = normalize(vN);
        if (dot(n, v) > 0.0) n = -n;
        // 昔のガラスのように、面がわずかに波打つ
        n = normalize(n + 0.006 * vec3(sin(vWorld.y * 9.0 + vWorld.z * 4.0), sin(vWorld.x * 7.0 + vWorld.z * 8.0), sin(vWorld.y * 6.0 + vWorld.x * 5.0)));
        // 真横に近い窓が真っ白にならないよう、映り込みの強さに上限を付ける
        float f = min(0.3, 0.04 + 0.96 * pow(1.0 - clamp(-dot(v, n), 0.0, 1.0), 5.0));
        vec3 e = uEnvOn > 0.5 ? envAt(vWorld, reflect(v, n), 0.04) : vec3(0.0);
        gl_FragColor = vec4(e * f * uStrength, cameraPosition.x < vWorld.x ? uOutsideDim : 0.0);
        #include <colorspace_fragment>
      }
    `,
    transparent: true,
    depthWrite: false,
    // 色は「映り込み＋奥×(1−暗さ)」。画面の透明度は変えない
    blending: CustomBlending,
    blendEquation: AddEquation,
    blendSrc: OneFactor,
    blendDst: OneMinusSrcAlphaFactor,
    blendSrcAlpha: ZeroFactor,
    blendDstAlpha: OneFactor,
  });
}
