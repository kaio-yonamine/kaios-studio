// 鉛筆のデッサンで画面写真を描き出すシェーダー（2段階）。
// 1) bakeFrag（再生前に1回だけ）: 実際の画面写真から、輪郭（明るさの差が大きいところ）を鉛筆の線に、
//    暗いところを斜線の陰影にし、描く順番と一緒に1枚のテクスチャへ書き出す。重い計算はここだけ。
// 2) drawFrag（毎コマ）: 書き出したテクスチャを読み、
//    - uDraw: 0→1 で、上から順に（少し左から右へ）輪郭が先に引かれ、追って陰影が重なる
//    - uColor: 0→1 で、デッサンの上に実際の画面の色が上から入り、最後は写真そのものになる
//    毎コマの計算はテクスチャ2枚の読み出しと少しの比較だけなので、スマホでも軽い。

export const vert = /* glsl */ `
attribute vec2 position;
varying vec2 vUv;
void main() {
  vUv = position * 0.5 + 0.5;
  gl_Position = vec4(position, 0.0, 1.0);
}
`;

export const bakeFrag = /* glsl */ `
precision highp float;
uniform sampler2D uTex;
uniform vec2 uSize;    // 描画サイズ（デバイスピクセル）
uniform float uDpr;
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
float lum(vec2 uv) {
  return dot(texture2D(uTex, uv).rgb, vec3(0.299, 0.587, 0.114));
}

void main() {
  vec2 px = vUv * uSize;
  float x = vUv.x;
  float y = 1.0 - vUv.y; // 上端0 → 下端1

  // 手で引いた線の揺れ（1ピクセルに満たない、ゆるい揺らぎ）
  vec2 wob = (vec2(noise(px * 0.015 / uDpr + 3.1), noise(px * 0.015 / uDpr + 7.7)) - 0.5) * 1.6 * uDpr / uSize;
  vec2 uv = vUv + wob;

  // 輪郭: 明るさの差（ソーベル）
  vec2 t = 0.75 / uSize * uDpr;
  float tl = lum(uv + vec2(-t.x,  t.y)), tc = lum(uv + vec2(0.0,  t.y)), tr = lum(uv + vec2(t.x,  t.y));
  float ml = lum(uv + vec2(-t.x, 0.0)),                                   mr = lum(uv + vec2(t.x, 0.0));
  float bl = lum(uv + vec2(-t.x, -t.y)), bc = lum(uv + vec2(0.0, -t.y)), br = lum(uv + vec2(t.x, -t.y));
  float gx = (tr + 2.0 * mr + br) - (tl + 2.0 * ml + bl);
  float gy = (tl + 2.0 * tc + tr) - (bl + 2.0 * bc + br);
  float line = smoothstep(0.1, 0.5, length(vec2(gx, gy))) * 0.85;

  // 陰影: 暗さに応じて、斜線 → 交差する斜線 → 塗りつぶし
  float dark = 1.0 - lum(uv);
  vec2 q = px / uDpr;
  float h1 = 1.0 - smoothstep(0.2, 0.65, abs(fract((q.x + q.y) / 3.6) - 0.5) * 2.0);
  float h2 = 1.0 - smoothstep(0.2, 0.65, abs(fract((q.x - q.y) / 4.2) - 0.5) * 2.0);
  float shade = h1 * smoothstep(0.12, 0.35, dark) * 0.32
              + h2 * smoothstep(0.45, 0.7, dark) * 0.26
              + smoothstep(0.8, 0.95, dark) * 0.15;

  // 紙と鉛筆の粒
  float grain = noise(q * 1.3) * 0.6 + noise(q * 0.45 + 11.0) * 0.4;
  line *= 0.7 + 0.45 * grain;
  shade *= 0.55 + 0.6 * grain;

  // 描く順番: 上の段から、少し左から右へ（0〜1）。色が入る順番は上から（0〜0.85）
  float order = y * 0.72 + x * 0.12 + noise(vUv * vec2(5.0, 9.0) + uSeed * 10.0) * 0.16;
  float cOrder = y * 0.6 + noise(vUv * vec2(4.0, 6.0) + 2.0) * 0.25;

  gl_FragColor = vec4(clamp(line, 0.0, 1.0), clamp(shade, 0.0, 1.0), order, cOrder);
}
`;

export const drawFrag = /* glsl */ `
precision highp float;
uniform sampler2D uTex;
uniform sampler2D uSketch;
uniform float uDraw;
uniform float uColor;
uniform vec2 uSize;    // 描画サイズ（デバイスピクセル）
uniform float uRadius; // 角の丸み（デバイスピクセル）
varying vec2 vUv;

void main() {
  vec4 k = texture2D(uSketch, vUv);
  float line = k.r, shade = k.g, order = k.b, cOrder = k.a;

  // 輪郭が先、陰影が後
  float p = uDraw * 1.35;
  float lineOn = smoothstep(order, order + 0.05, p);
  float shadeOn = smoothstep(order + 0.2, order + 0.3, p);
  float graphite = clamp(line * lineOn + shade * shadeOn, 0.0, 1.0);

  vec3 paper = vec3(0.985, 0.982, 0.975);
  vec3 pencil = vec3(0.22, 0.22, 0.24);
  vec3 sketch = mix(paper, pencil, graphite * 0.85);

  // 色入れ: 上から、ゆらいだ境目で写真に変わる
  float colorOn = smoothstep(cOrder, cOrder + 0.15, uColor);
  vec3 col = mix(sketch, texture2D(uTex, vUv).rgb, colorOn);

  // 角の丸み
  vec2 c = (vUv - 0.5) * uSize;
  vec2 d = abs(c) - uSize * 0.5 + uRadius;
  float sdf = length(max(d, 0.0)) + min(max(d.x, d.y), 0.0) - uRadius;
  float a = clamp(0.5 - sdf, 0.0, 1.0);

  gl_FragColor = vec4(col * a, a);
}
`;
