// カメラの道順と動き。Three.js に依存しない計算だけを置く（画面への反映は index.ts）。
//
// 考え方:
// - 場所（stop）と場所の間を、1 つの「ショット」として扱う。ショットごとに通る点と、かける時間（seconds）を決める
// - 位置は通る点をなめらかな曲線で結び、向きは角度（左右・上下）で補間する。
//   見る点を曲線で結ぶと、カメラのそばを見る点が通るときに視線が急に振れるため
// - ショットの中は「画面の景色が流れる速さ」が一定になるように割り振る（近くの物の前では小さく、遠くの物の前では大きく動く）。
//   動き出しと止まり際のなめらかさは、時間のほう（createRig）が受け持つ
import { ROOM, SIGN, signCameraDistance } from './config';

export type V3 = readonly [number, number, number];

/** カメラの位置と、見る点 */
export interface View {
  pos: V3;
  look: V3;
}

export interface Pose {
  x: number;
  y: number;
  z: number;
  /** 左右の向き（rad。0 が奥の壁 -z、+ が右） */
  yaw: number;
  /** 上下の向き（rad。+ が上） */
  pitch: number;
}

/** 壁の紙の並びの範囲（layoutWorks の bounds） */
export interface WallBounds {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}

/**
 * 場所 i から i+1 へ、手を離した後にカメラを走らせる時間（秒）。前後の加速と減速に、これとは別に合わせて 0.6 秒ほどかかる。
 * 操作している間の速さの上限も、これをもとに決める。
 * 速さの調整はここで行う。
 * [看板→外観, 外観→部屋（小道を歩いて扉をくぐる）, 部屋→Works, Works→About, About→Contact]
 */
export const SHOT_SECONDS = [2.6, 2.7, 1.1, 1.25, 1.6] as const;

/** 壁の作品をすべて収めるカメラの位置。作品が増えて壁の紙が増えると、そのぶん引いて見る */
function worksView(b: WallBounds, fov: number, aspect: number, portrait: boolean): View {
  const cx = (b.x0 + b.x1) / 2;
  const cy = (b.y0 + b.y1) / 2;
  const tanV = Math.tan(((fov / 2) * Math.PI) / 180);
  const tanH = tanV * aspect;
  const margin = 0.12;
  const fitW = (b.x1 - b.x0 + margin * 2) / 2 / (tanH * (portrait ? 1 : 0.68));
  // 縦は画面の上 6 割ほどに収める
  const fitH = (b.y1 - b.y0 + margin * 2) / 2 / (tanV * (portrait ? 0.5 : 0.7));
  const dist = Math.min(3.4, Math.max(1.3, fitW, fitH));
  const lookY = cy - (portrait ? 0 : tanV * dist * 0.06);
  // PC は左下に文字の枠があるので、紙の並びを画面の右寄りに置く
  const lookX = portrait ? cx : cx - tanH * dist * 0.28;
  return { pos: [lookX - (portrait ? 0 : 0.12), lookY + 0.02, ROOM.z0 + dist], look: [lookX, lookY, ROOM.z0] };
}

/**
 * ショットごとの、通る点の並び。各ショットの最後の点が、次のショットの最初の点になる。
 * 点の数は自由だが、ショットの数と順番は config.ts の ATELIER_STOPS に揃える
 */
function shotsFor(portrait: boolean, fov: number, aspect: number, wall: WallBounds): View[][] {
  const door = ROOM.z1;
  // 看板の文字が画面に大きく収まる場所。config.ts の initialSignRect も同じ式で、筆の文字をこの位置に重ねる
  const sign: View = { pos: [SIGN.x, SIGN.y, SIGN.z + signCameraDistance(fov, aspect)], look: [SIGN.x, SIGN.y, SIGN.z] };
  const works = worksView(wall, fov, aspect, portrait);

  const outside: View = portrait
    ? { pos: [-9.6, 1.6, 16.0], look: [0.3, 3.0, 0.4] }
    : { pos: [-8.6, 1.6, 13.0], look: [0.4, 2.85, 0.6] };
  // 扉をくぐってすぐの、部屋の全体（石膏像・机・壁の作品・イーゼル）が見渡せる場所。
  // 扉の近くに置き、入ってきた向きのまま着く（部屋の中で横や後ろへ動き直さない）
  const room: View = portrait
    ? { pos: [0.24, 1.67, 2.42], look: [-0.04, 1.12, -1.35] }
    : { pos: [0.3, 1.68, 2.5], look: [0.08, 1.1, -1.35] };
  const about: View = portrait
    ? { pos: [0.35, 1.45, 1.6], look: [1.75, 1.25, -0.5] }
    : { pos: [0.45, 1.38, 1.15], look: [1.5, 1.22, -0.62] };
  // 扉の側の壁の郵便受け（外の看板の下の投函口の裏）
  const contact: View = portrait
    ? { pos: [0.72, 1.4, 1.52], look: [1.33, 0.95, door] }
    : { pos: [0.6, 1.38, 1.95], look: [1.15, 1.0, door] };

  return [
    // 看板を見たまま、下がりながら左手前へ回り込んで小屋の全体へ（buildPullBack で一続きの弧にする）
    [sign, outside],
    // 庭の小道に沿って歩き、扉の正面へ出て、そのまま中へ
    [
      outside,
      { pos: [-3.7, 1.6, door + 6.1], look: [0.05, 1.6, door] },
      { pos: [-0.35, 1.58, door + 3.2], look: [0.05, 1.38, door] },
      { pos: [0.1, 1.58, door + 1.1], look: [0.08, 1.24, door - 2.4] },
      room,
    ],
    [room, works],
    [works, about],
    [about, contact],
  ];
}

/** 景色の流れる速さを見積もるときの、見ている物までの距離の下限と上限（m）。上限は、外では地面の近さが効くため */
const DEPTH_MIN = 0.8;
const DEPTH_MAX = 6;

/**
 * 1 本のなめらかな曲線（間隔が不揃いな 3 次エルミート）。a: 値、t: それぞれの点の時刻。
 * 傾きを抑え、点と点の間で行き過ぎない（手前で逆へ振れてから曲がることがない）ようにする
 */
function hermite(t: number[], a: number[]) {
  const n = t.length;
  const slope = (i: number) => (a[i + 1] - a[i]) / (t[i + 1] - t[i]);
  const m = a.map((_, i) => {
    if (n === 2) return slope(0);
    // 端は、となりの傾きから自然につなぐ
    if (i === 0) return limit((3 * slope(0) - mid(1)) / 2, slope(0), slope(0));
    if (i === n - 1) return limit((3 * slope(n - 2) - mid(n - 2)) / 2, slope(n - 2), slope(n - 2));
    return mid(i);
  });
  function mid(i: number) {
    const h0 = t[i] - t[i - 1];
    const h1 = t[i + 1] - t[i];
    return limit((slope(i - 1) * h1 + slope(i) * h0) / (h0 + h1), slope(i - 1), slope(i));
  }
  function limit(v: number, s0: number, s1: number) {
    if (s0 * s1 <= 0 || v * s0 <= 0) return 0;
    return Math.sign(v) * Math.min(Math.abs(v), 3 * Math.abs(s0), 3 * Math.abs(s1));
  }
  return (x: number) => {
    let i = 0;
    while (i < n - 2 && x > t[i + 1]) i++;
    const h = t[i + 1] - t[i];
    const u = (x - t[i]) / h;
    const u2 = u * u;
    const u3 = u2 * u;
    return (
      (2 * u3 - 3 * u2 + 1) * a[i] +
      (u3 - 2 * u2 + u) * h * m[i] +
      (3 * u2 - 2 * u3) * a[i + 1] +
      (u3 - u2) * h * m[i + 1]
    );
  };
}

/** 1 つのショット。進み具合（0→1）からカメラの姿勢を求める */
function buildShot(views: View[]) {
  let lastYaw = 0;
  const pts = views.map(({ pos, look }, i) => {
    const d = [look[0] - pos[0], look[1] - pos[1], look[2] - pos[2]];
    let yaw = Math.atan2(d[0], -d[2]);
    // 近いほうの回り方で振り向く
    if (i > 0) yaw -= Math.round((yaw - lastYaw) / (2 * Math.PI)) * 2 * Math.PI;
    lastYaw = yaw;
    const dist = Math.hypot(d[0], d[1], d[2]);
    return { pos, yaw, pitch: Math.atan2(d[1], Math.hypot(d[0], d[2])), depth: Math.min(DEPTH_MAX, Math.max(DEPTH_MIN, dist)) };
  });
  const cost = (dx: number, dy: number, dz: number, yaw: number, pitch: number, depth: number) =>
    Math.hypot(Math.hypot(dx, dy, dz) / depth, yaw, pitch);

  const t = [0];
  for (let i = 1; i < pts.length; i++) {
    const [a, b] = [pts[i - 1], pts[i]];
    const step = cost(b.pos[0] - a.pos[0], b.pos[1] - a.pos[1], b.pos[2] - a.pos[2], b.yaw - a.yaw, b.pitch - a.pitch, Math.sqrt(a.depth * b.depth));
    t.push(t[i - 1] + Math.max(1e-4, step));
  }
  const curves = [
    hermite(t, pts.map((p) => p.pos[0])),
    hermite(t, pts.map((p) => p.pos[1])),
    hermite(t, pts.map((p) => p.pos[2])),
    hermite(t, pts.map((p) => p.yaw)),
    hermite(t, pts.map((p) => p.pitch)),
  ];
  const depthAt = hermite(t, pts.map((p) => Math.log(p.depth)));

  // 曲線を細かく刻み、景色の流れる量が等しくなる刻みへ割り振り直す
  const N = 400;
  const end = t[t.length - 1];
  const flow = new Float64Array(N + 1);
  let prev = curves.map((c) => c(0));
  for (let i = 1; i <= N; i++) {
    const x = (end * i) / N;
    const v = curves.map((c) => c(x));
    flow[i] = flow[i - 1] + cost(v[0] - prev[0], v[1] - prev[1], v[2] - prev[2], v[3] - prev[3], v[4] - prev[4], Math.exp(depthAt(x)));
    prev = v;
  }
  return (f: number, out: Pose) => {
    const goal = flow[N] * Math.min(1, Math.max(0, f));
    let lo = 0;
    let hi = N;
    while (hi - lo > 1) {
      const m = (lo + hi) >> 1;
      if (flow[m] < goal) lo = m;
      else hi = m;
    }
    const span = flow[hi] - flow[lo];
    const x = (end * (lo + (span > 0 ? (goal - flow[lo]) / span : 0))) / N;
    out.x = curves[0](x);
    out.y = curves[1](x);
    out.z = curves[2](x);
    out.yaw = curves[3](x);
    out.pitch = curves[4](x);
    return out;
  };
}

/**
 * 看板の前から小屋の全体への引き。通る点を結ぶと、下がる動きと回り込む動きの切り替わりが目につくため、
 * 「見ている物・そこからの距離・回り込みの角度」の 3 つを、始めから終わりまで同時に、一定の割合で変えていく。
 * - 距離は同じ倍率で伸ばす（近くでは少し、遠くでは大きく下がり、小さくなっていく速さが揃う）
 * - 見ている物のずれは距離に合わせて広げる（看板が画面の中をまっすぐ滑り、行ったり来たりしない）
 */
function buildPullBack([from, to]: View[]) {
  const d = to.pos.map((v, i) => v - to.look[i]);
  const dist0 = from.pos[2] - from.look[2];
  const dist1 = Math.hypot(d[0], d[1], d[2]);
  const around = Math.atan2(d[0], d[2]);
  const rise = Math.asin(d[1] / dist1);
  return (f: number, out: Pose) => {
    const u = Math.min(1, Math.max(0, f));
    const dist = dist0 * (dist1 / dist0) ** u;
    const shift = (u * dist) / dist1;
    // 筆の文字（正面向きの平らな絵）が看板と入れ替わる間はほぼ正面のまま下がり、そこから徐々に回り込む
    const turn = (u < 0.5 ? u * u : u - 0.25) / 0.75;
    const a = around * turn;
    const e = rise * turn;
    out.x = from.look[0] + (to.look[0] - from.look[0]) * shift + dist * Math.sin(a) * Math.cos(e);
    out.y = from.look[1] + (to.look[1] - from.look[1]) * shift + dist * Math.sin(e);
    out.z = from.look[2] + (to.look[2] - from.look[2]) * shift + dist * Math.cos(a) * Math.cos(e);
    out.yaw = -a;
    out.pitch = -e;
    return out;
  };
}

/** 道順の位置（0→場所の数-1、小数）から、カメラの姿勢を求める */
export function buildRoute(portrait: boolean, fov: number, aspect: number, wall: WallBounds) {
  const shots = shotsFor(portrait, fov, aspect, wall).map((views, i) => (i === 0 ? buildPullBack(views) : buildShot(views)));
  return (s: number, out: Pose) => {
    const i = Math.min(shots.length - 1, Math.max(0, Math.floor(s)));
    return shots[i](s - i, out);
  };
}

// ---- 時間の動き ----

/** 操作への付いてきやすさ。大きいほど、指やホイールにぴったり付く（遅れは約 2 / 値 秒） */
const FOLLOW_OMEGA = 11;
/** 操作している間の速さの上限（手を離した後の速さの何倍か）。どんなに速く動かしても、これ以上は速くしない */
const DRAG_LIMIT = 1.1;
/** 止まり際。残りの道のりの何倍/秒で近づくか。小さいほど手前からゆっくり止まる */
const LAND_RATE = 5;

/**
 * カメラの位置（道順の割合）を動かす。操作は「行き先の点（goal）」を動かし、カメラはそれを臨界減衰のばねで追う。
 * - drag: 操作の量だけ goal を動かす。goal はカメラから一定以上離れないので、速すぎる操作のぶんは捨てられ、
 *   カメラが後から追いつこうと走り続けることも、逆へ戻したときに遅れることもない
 * - glideTo: 手を離した後、いまの速さから続けて場所まで進み、ゆっくり止まる
 */
export function createRig(start: number) {
  let at = start;
  let vel = 0;
  let goal = start;
  let target: number | undefined;
  let glide = 0;
  const speedFrom = (s: number, dir: number) => {
    const i = dir > 0 ? Math.floor(s + 1e-6) : Math.ceil(s - 1e-6) - 1;
    return 1 / SHOT_SECONDS[Math.min(SHOT_SECONDS.length - 1, Math.max(0, i))];
  };
  return {
    get at() {
      return at;
    },
    get goal() {
      return goal;
    },
    get velocity() {
      return vel;
    },
    /** 向かっている場所（操作している間は undefined） */
    get target() {
      return target;
    },
    get moving() {
      return vel !== 0 || at !== goal || (target !== undefined && goal !== target);
    },
    /** 場所にほぼ着いたか */
    get settled() {
      return Math.abs(at - goal) < 0.03 && (target === undefined || goal === target);
    },
    jump(to: number) {
      at = goal = to;
      vel = glide = 0;
      target = undefined;
    },
    drag(delta: number, min: number, max: number) {
      target = undefined;
      const reach = (2 * DRAG_LIMIT * speedFrom(at, Math.sign(delta))) / FOLLOW_OMEGA;
      const next = Math.min(at + reach, Math.max(at - reach, goal + delta));
      goal = Math.min(max, Math.max(min, next));
    },
    glideTo(to: number) {
      target = to;
      glide = Math.max(0, vel * Math.sign(to - goal));
    },
    step(dt: number) {
      if (target !== undefined && goal !== target) {
        const dir = Math.sign(target - goal);
        const cruise = speedFrom(goal, dir);
        const left = Math.abs(target - goal);
        glide += (cruise - glide) * (1 - Math.exp(-7 * dt));
        glide = Math.min(glide, LAND_RATE * left + 0.12 * cruise);
        goal = left <= glide * dt ? target : goal + dir * glide * dt;
      }
      // 臨界減衰のばね（その刻みの間は goal が動かないとして厳密に解く）
      const e = at - goal;
      const k = Math.exp(-FOLLOW_OMEGA * dt);
      const c = vel + FOLLOW_OMEGA * e;
      at = goal + (e + c * dt) * k;
      vel = (vel - FOLLOW_OMEGA * c * dt) * k;
      if (Math.abs(at - goal) < 1e-4 && Math.abs(vel) < 1e-3 && (target === undefined || goal === target)) {
        at = goal;
        vel = 0;
      }
      return at;
    },
  };
}
export type Rig = ReturnType<typeof createRig>;

// ---- 文字の枠 ----

/** 文字の枠は、カメラが場所を離れて（または着く前の）これだけの時間（秒）の道のりで出入りする。長いと、動いている景色に文字が重なる */
const PANEL_SECONDS = 0.35;
/** 場所 i の文字の枠の濃さ（0→1）。ショットの長さが違っても、出入りの間合いが揃うように時間で決める */
export function panelNearness(s: number, i: number) {
  const shot = s < i ? i - 1 : i;
  const seconds = SHOT_SECONDS[Math.min(SHOT_SECONDS.length - 1, Math.max(0, shot))];
  return Math.min(1, Math.max(0, 1 - (Math.abs(s - i) * seconds) / PANEL_SECONDS));
}
