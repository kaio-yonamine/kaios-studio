// 太い筆が上から下へ1回横切り、通った跡から画面写真が現れるシェーダー。
// - かすれ: 筆先の毛ごとに進み方が少しずつ遅れ、筆先の近くは毛の筋に沿って絵の具が途切れる
// - にじみ: 墨色から写真へ変わる境目を、細かい揺らぎでぼかす
// 筆の位置 uFront は「画面の高さ」を1とした単位で、上端0から下端1を越えて進む。

export const vert = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`;

export const frag = /* glsl */ `
precision highp float;
uniform sampler2D uTex;
uniform float uFront;
uniform vec3 uInk;
uniform vec2 uSize;   // 描画サイズ（デバイスピクセル）
uniform float uRadius; // 角の丸み（デバイスピクセル）
uniform float uSeed;
varying vec2 vUv;

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21) + uSeed);
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}
float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x),
             mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}

void main() {
  float x = vUv.x;
  float y = 1.0 - vUv.y; // 上端0 → 下端1

  // 筆先の形: ゆるい波と、毛ごとの遅れ
  float wobble = (noise(vec2(x * 2.2, 3.7)) - 0.5) * 0.05;
  float bristle = noise(vec2(x * 85.0, 0.5)) * 0.6 + noise(vec2(x * 21.0, 9.1)) * 0.4;
  float d = uFront + wobble - bristle * 0.09 - y; // 0より大きいところを筆が通った

  // かすれ: 筆先の近くでは、毛の筋に沿って絵の具がのっていないところがある
  float streak = noise(vec2(x * 150.0, y * 2.5));
  float dryZone = 1.0 - smoothstep(0.0, 0.14, d);
  float cover = smoothstep(0.0, 0.004, d) * (1.0 - dryZone * (1.0 - smoothstep(0.22, 0.42, streak)));

  // にじみ: 墨色から写真へ、揺らいだ境目で移り変わる
  float bleed = (noise(vec2(x * 7.0, y * 7.0)) - 0.5) * 0.07 + (noise(vec2(x * 38.0, y * 30.0)) - 0.5) * 0.025;
  float photo = smoothstep(0.09, 0.26, d + bleed);

  vec3 ink = uInk + (streak - 0.5) * 0.06;
  vec3 col = mix(ink, texture2D(uTex, vUv).rgb, photo);

  // 角の丸み
  vec2 p = (vUv - 0.5) * uSize;
  vec2 q = abs(p) - uSize * 0.5 + uRadius;
  float sdf = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - uRadius;
  float a = cover * clamp(0.5 - sdf, 0.0, 1.0);

  gl_FragColor = vec4(col * a, a);
}
`;

/** uFront の始まりと終わり。終わりでは画面全体が写真になっている */
export const FRONT_FROM = -0.02;
export const FRONT_TO = 1.48;
