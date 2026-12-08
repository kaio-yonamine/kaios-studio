// 白い絵の具オープニングのシェーダー群。
// 状態テクスチャ (RGBA):
//   R = 絵の具の被覆率 / G = 湿り具合 / B = 絵の具の厚み / A = 乾き具合（0=塗りたて, 1=乾いて白に馴染んだ）

export const MAX_SEGMENTS = 12;

const noise = /* glsl */ `
  float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }
  float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash12(i);
    float b = hash12(i + vec2(1.0, 0.0));
    float c = hash12(i + vec2(0.0, 1.0));
    float d = hash12(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
  }
  float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; i++) {
      v += a * vnoise(p);
      p = p * 2.03 + 17.1;
      a *= 0.5;
    }
    return v;
  }
  // 紙の繊維: 異方性ノイズを数方向に重ねる
  float paperFiber(vec2 p) {
    float f = 0.0;
    f += vnoise(vec2(p.x * 3.0, p.y * 38.0));
    f += vnoise(mat2(0.8, -0.6, 0.6, 0.8) * p * vec2(4.0, 31.0) + 5.3);
    f += vnoise(mat2(0.5, 0.86, -0.86, 0.5) * p * vec2(3.5, 34.0) + 11.7);
    return f / 3.0;
  }
`;

export const fullscreenVert = /* glsl */ `
  out vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`;

// 1ステップ分のシミュレーション: 筆のスタンプ → 毛細管現象によるにじみ → 乾燥
export const simFrag = /* glsl */ `
  precision highp float;
  in vec2 vUv;
  layout(location = 0) out highp vec4 fragColor;

  uniform sampler2D uState;
  uniform vec2 uTexel;
  uniform float uAspect;
  uniform float uDt;
  uniform float uDryRate; // 1秒あたりの乾きの進み
  uniform int uCount;
  uniform vec4 uSegA[${MAX_SEGMENTS}]; // a.xy, b.xy（画面座標: x∈[0,aspect], y∈[0,1] 下向き）
  uniform vec4 uSegB[${MAX_SEGMENTS}]; // 始点の半幅, 始点の絵の具の残量, 開始時の筆の移動距離, シード
  uniform vec4 uSegC[${MAX_SEGMENTS}]; // 終点の半幅, 終点の残量（補間して段差を出さない）, 始点/終点を丸くつなぐか

  ${noise}

  void main() {
    vec4 s = texture(uState, vUv);
    vec2 p = vec2(vUv.x * uAspect, 1.0 - vUv.y);

    // ---- にじみ（湿った絵の具が紙の繊維に沿って広がる）----
    vec4 n0 = texture(uState, vUv + vec2(uTexel.x, 0.0));
    vec4 n1 = texture(uState, vUv - vec2(uTexel.x, 0.0));
    vec4 n2 = texture(uState, vUv + vec2(0.0, uTexel.y));
    vec4 n3 = texture(uState, vUv - vec2(0.0, uTexel.y));
    vec4 avg = (n0 + n1 + n2 + n3) * 0.25;

    float fiber = paperFiber(p * 9.0);
    float absorb = smoothstep(0.38, 0.62, fiber);
    // 隣が湿っているほど、また繊維が通っているほど流れ込む
    float flow = max(max(n0.g * n0.r, n1.g * n1.r), max(n2.g * n2.r, n3.g * n3.r));
    float bleed = flow * (0.15 + 0.85 * absorb) * 0.55;
    s.r = max(s.r, mix(s.r, max(max(n0.r, n1.r), max(n2.r, n3.r)), bleed) * 0.985);
    s.g = max(s.g * exp(-uDt * 0.9), avg.g * bleed * 0.92);
    // 湿っている間は厚みがならされ、表面が流れる
    s.b = mix(s.b, avg.b, clamp(s.g * 0.35, 0.0, 0.35));

    // 塗られたところは時間とともに乾いていく（筆を止めても、塗った分だけ白に馴染む）
    if (s.r > 0.02) s.a = min(1.0, s.a + uDt * uDryRate);

    // ---- 筆のスタンプ ----
    for (int i = 0; i < ${MAX_SEGMENTS}; i++) {
      if (i >= uCount) break;
      vec2 a = uSegA[i].xy;
      vec2 b = uSegA[i].zw;
      float hw = uSegB[i].x;
      float load = uSegB[i].y;
      float along0 = uSegB[i].z;
      float seed = uSegB[i].w;

      vec2 ba = b - a;
      float len = length(ba);
      if (len < 1e-4) continue; // 向きが決まらない長さ0のセグメントは描かない
      vec2 dir = ba / len;
      vec2 nrm = vec2(-dir.y, dir.x);
      float tRaw = dot(p - a, dir);
      float t = clamp(tRaw, 0.0, len);
      float k = t / len;
      hw = mix(hw, uSegC[i].x, k);
      load = mix(load, uSegC[i].y, k);
      float perp = dot(p - a, nrm);
      float along = along0 + t;

      // 毛先の輪郭は少し揺らぐ
      float hwe = hw * (1.0 + 0.10 * (vnoise(vec2(along * 6.0, seed)) - 0.5)
                             + 0.05 * (vnoise(vec2(along * 31.0, seed + 3.0)) - 0.5));
      float u = perp / hwe;
      if (abs(u) > 1.05) continue;
      // 筆先・筆尻は丸ではなく平筆の形: 毛ごとに長さが揃わないギザギザの直線
      // つなぎ目（曲線の折れ目）だけは丸く埋めて、外側に欠けが出ないようにする
      float over = max(tRaw - len, -tRaw); // セグメント外へのはみ出し量
      float joint = tRaw > len ? uSegC[i].w : (tRaw < 0.0 ? uSegC[i].z : 0.0);
      float tipLen = hwe * 0.22 * (1.0 - pow(abs(u), 4.0))
                   * (0.35 + 0.65 * vnoise(vec2(u * 48.0 + seed, seed)));
      tipLen = max(tipLen, joint * hwe * sqrt(max(0.0, 1.0 - u * u)));
      if (over > tipLen) continue;
      float r = abs(u);

      // 毛の束: 筆幅方向の1Dノイズを進行方向に引き伸ばす
      float bristle = 0.55 * vnoise(vec2(u * 26.0 + seed * 7.0, along * 0.8))
                    + 0.30 * vnoise(vec2(u * 90.0 + seed * 3.0, along * 2.5))
                    + 0.15 * vnoise(vec2(u * 260.0, along * 9.0 + seed));
      // かすれ: 残量が減るほど、また筆の端ほど途切れる
      float dry = (1.0 - load);
      float edge = smoothstep(0.55, 1.0, abs(u));
      float skip = vnoise(vec2(along * 4.0, u * 3.0 + seed)) * 0.35;
      float thr = clamp(dry * 0.75 + edge * 0.35 + skip * dry - 0.12, 0.0, 0.95);
      float shape = 1.0 - smoothstep(0.82, 1.0, r);
      float cov = smoothstep(thr, thr + 0.12, bristle) * shape;

      // 厚み: 筆跡の両端に絵の具が溜まって盛り上がる
      float ridge = smoothstep(0.55, 0.92, abs(u)) * (1.0 - smoothstep(0.92, 1.0, abs(u)));
      float h = cov * (0.2 + 0.8 * load) * (0.45 + 0.35 * bristle + 0.6 * ridge);

      s.r = max(s.r, cov);
      s.a = mix(s.a, 0.0, cov); // 上から塗り重ねたところは、また塗りたてに戻る
      s.g = max(s.g, cov * (0.4 + 0.6 * load));
      s.b = max(s.b, h);
    }

    // 一部のGPUで NaN が出ると、その画素が黒い点として残り続けるため除去する
    if (any(isnan(s)) || any(isinf(s))) s = vec4(avg.rgb, 0.0);
    fragColor = clamp(s, 0.0, 1.0);
  }
`;

// 画面への合成: 厚みから法線を作り、ライティングと濡れたつやを付ける
export const displayFrag = /* glsl */ `
  precision highp float;
  in vec2 vUv;
  layout(location = 0) out highp vec4 fragColor;

  uniform sampler2D uState;
  uniform vec2 uTexel;
  uniform vec2 uResolution;
  uniform float uAspect;
  uniform float uFlood;   // 0→1: 最後に全面を白で覆う
  uniform float uFlatten; // 0→1: 塗り終わりに、まだ濡れている部分も含めて全体を白に馴染ませる

  ${noise}

  void main() {
    vec4 s = texture(uState, vUv);
    vec2 p = vec2(vUv.x * uAspect, 1.0 - vUv.y);

    float hL = texture(uState, vUv - vec2(uTexel.x, 0.0)).b;
    float hR = texture(uState, vUv + vec2(uTexel.x, 0.0)).b;
    float hD = texture(uState, vUv - vec2(0.0, uTexel.y)).b;
    float hU = texture(uState, vUv + vec2(0.0, uTexel.y)).b;

    // 表示解像度の細かい筆目を足して、低解像度シミュレーションのぼけを隠す
    vec2 fp = gl_FragCoord.xy / uResolution.y;
    // 落ち着き方を場所ごとにずらす: 左上（先に塗った側）から、ムラを伴って白に馴染む
    float diag = (p.x / uAspect + p.y) * 0.5;
    float lag = clamp(diag * 0.6 + fbm(p * 2.2 + 3.1) * 0.5 - 0.1, 0.0, 1.0) * 0.3;
    float settle = clamp((uFlatten - lag) / 0.7, 0.0, 1.0);
    // 乾いた部分は、塗った順に場所ごとのムラを伴って白に馴染む
    float dryLag = fbm(p * 2.2 + 3.1) * 0.21;
    float dried = clamp((s.a - dryLag) / (1.0 - 0.21), 0.0, 1.0);
    settle = max(settle, dried);
    settle = 1.0 - (1.0 - settle) * (1.0 - settle); // 最初は素早く、白に近づくほどゆっくり
    float relief = 1.0 - settle;
    // 筆の進行方向（画面上で右上がり45°）に沿って引き伸ばした筆目
    vec2 sp = mat2(0.7071, -0.7071, 0.7071, 0.7071) * fp;
    // 画素より細かい模様はちらつき（エイリアシング）になるため、
    // 最も細かい成分でも数ピクセル幅に収まる周波数に抑える
    float pxPerUnit = uResolution.y;
    float fine = min(1.0, pxPerUnit / 1400.0);
    float grain = vnoise(sp * vec2(10.0, 150.0)) * 0.6
                + vnoise(sp * vec2(18.0, 150.0 + 170.0 * fine) + 7.3) * 0.4 - 0.5;
    float strength = 7.0 * relief;
    vec3 n = normalize(vec3((hL - hR) * strength + grain * 0.6 * s.r * relief,
                            (hD - hU) * strength + grain * 0.6 * s.r * relief,
                            1.0));
    vec3 l = normalize(vec3(-0.55, 0.6, 0.75));
    float diff = clamp(dot(n, l), 0.0, 1.0);
    vec3 h = normalize(l + vec3(0.0, 0.0, 1.0));
    float spec = pow(max(dot(n, h), 0.0), 60.0) * (0.15 + 0.85 * s.g);

    vec3 paint = mix(vec3(1.0, 0.994, 0.986), vec3(1.0), settle);
    // 平らな面がちょうど白(1.0)になるよう、陰影は平面との差分だけで付ける。
    // こうすると凹凸が沈むにつれて、明るさが段差なく純白へ収束する。
    float diffFlat = l.z;
    float shade = 0.965 + 0.35 * (diff - diffFlat) * relief - 0.035 * relief;
    vec3 col = paint * shade + spec * 0.35 * relief * relief;

    float edgeNoise = (vnoise(sp * vec2(24.0, 160.0 + 160.0 * fine)) - 0.5) * 0.45;
    float alpha = smoothstep(0.22, 0.5, s.r + edgeNoise * (1.0 - s.r));
    // 絵の具は不透明に保つ（半透明だと黒い下地が透け、仕上げで灰色のまだらが出る）

    // 仕上げのひと塗り: 残った隙間を、なめらかなムラで広がる白で埋める。
    // 細かい繊維ノイズでマスクすると、埋まる途中がざらついた黒い点々に見えるため使わない。
    float floodLag = fbm(p * 1.6 + 9.7) * 0.5 + diag * 0.3;
    float flood = smoothstep(floodLag, floodLag + 0.35, uFlood * 1.15);
    alpha = max(alpha, flood);
    col = mix(col, vec3(1.0), max(flood * (1.0 - s.r) * 0.6, settle * settle));
    col = mix(col, vec3(1.0), uFlatten * uFlatten * uFlatten); // 最後の数%だけ全体で純白に揃える
    col = min(col, vec3(1.0));

    fragColor = vec4(col * alpha, alpha);
  }
`;
