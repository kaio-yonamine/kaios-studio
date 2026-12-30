// 指・ホイール・トラックパッド・キーの操作を、カメラの道順に沿った動きに変える。
//
// ページのスクロールは、筆で書く区間（オープニング）だけで使う。看板の前がページの終わりで、
// そこから先はページを動かさず、操作の量をそのままカメラへ渡す（カメラが指やホイールに吸い付いてくる）。
// ブラウザのスクロールやスナップと取り合いにならないので、途中で手を離しても、勢いよく回しても、位置が跳ばない。
//
// - 動かしている間: カメラは操作の量だけ進み、戻せばすぐ戻る。速すぎるぶんは捨てる（path.ts の createRig）
// - 手を離したら: 動かしていた向きの場所まで、そのままの勢いからなめらかに進んで止まる
// - 1 回の操作で進めるのは隣の場所まで。勢いよく回しても、場所を飛ばさない
// - 看板の文字を書き終えたら、操作を待たずにそのまま外観まで引く（ロゴができた後に間を空けない）
// - 場所に着いたら、操作を続けていても少しの間（DWELL）は止まって見せる
import type { Rig } from './path';

export interface NavigatorOptions {
  rig: Rig;
  /** 最後の場所の番号 */
  last: number;
  /** 筆で書く区間のスクロールを終え、看板の前にいるか */
  atSign: () => boolean;
  /** いま操作を受け付けるか（お問い合わせやメニューが開いている間などは false） */
  isActive: () => boolean;
  /** 場所 i へ移る（離れていれば切り替える） */
  goTo: (i: number) => void;
  /** 動きが要るので描画を起こす */
  wake: () => void;
}

/** 場所に着いてから、次へ動かせるようになるまでの時間（ms） */
const DWELL = 700;
/** 手を離したとき、これだけ動いていれば、その向きの場所まで進む。それより小さければ元の場所へ戻る */
const COMMIT = 0.05;
/** 1 区間ぶんのホイールの量（px） */
const WHEEL_SPAN = 520;
/** 1 区間ぶんの指の動き（画面の高さに対する割合） */
const TOUCH_SPAN = 0.55;

/** ホイールの入力がこの時間（ms）途切れたら、手を離したとみなす */
const WHEEL_IDLE = 130;
/** この時間（ms）より間が空いた入力は、別の操作とみなす */
const WHEEL_GAP = 170;
/** その操作でいちばん速かったときに比べてここまで弱まったら、惰性の終わりとみなして手を離した扱いにする */
const WHEEL_FADE = 0.18;
/** 回し続けているとみなす速さ（その操作でいちばん速かったときに対する割合）。場所で止まった後、操作し直さなくても次へ進める */
const WHEEL_SUSTAIN = 0.6;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

export function createNavigator(o: NavigatorOptions) {
  const { rig, last } = o;
  const ac = new AbortController();
  const { signal } = ac;

  // ---- 1 回の操作 ----
  let min = 0;
  let max = 0;
  let origin = 0;
  let holding = false;
  /** 着いて止まっている場所と、着いた時刻 */
  let restStop = -1;
  let restAt = 0;
  /** 看板の文字を書き終えたところか。看板の前では止まらず、そのままカメラを引く */
  let written = false;
  const rested = () => restStop >= 0 && (written || performance.now() - restAt >= DWELL);
  /** 場所で止まっている間に始まった操作で、まだ動かせない */
  let locked = false;
  /** 動かせない間に操作された量 */
  let pushed = 0;
  /**
   * 看板の前では、文字を書き終えるのを待つ間の「先へ」の操作を 1 回だけ覚えておき、止まる時間が過ぎたら進む。
   * 待っていることが画面から分からず、操作が効かないように見えるため
   */
  let pending = 0;
  const forget = () => {
    clearTimeout(pending);
    pending = 0;
  };
  const queueStart = () => {
    forget();
    if (!o.atSign()) return;
    if (!o.isActive() || !rested()) {
      pending = window.setTimeout(queueStart, 60);
      return;
    }
    rig.glideTo(1);
    o.wake();
  };
  const isStart = (dir: number) => dir > 0 && min === 0 && max === 0;
  /**
   * 操作のはじめ。動ける範囲を、いる場所の両隣（途中ならその区間の両端）までにする。
   * 場所に着いて間もないときは動かさない
   */
  const begin = () => {
    const k = Math.round(rig.at);
    const here = Math.abs(rig.at - k) < 0.01;
    locked = here && !rested();
    min = locked ? k : clamp(here ? k - 1 : Math.floor(rig.at), 0, last);
    max = locked ? k : clamp(here ? k + 1 : Math.ceil(rig.at), 0, last);
    origin = rig.at;
    pushed = 0;
    forget();
  };
  const drag = (delta: number) => {
    holding = true;
    // 指を置いたまま止まる時間が過ぎたら、そこから動かせるようにする
    if (locked && rested()) begin();
    pushed += delta;
    rig.drag(delta, min, max);
    o.wake();
  };
  /** 手を離した。dir は離したときの向き（分からなければ 0） */
  const release = (dir: number) => {
    if (!holding) return;
    holding = false;
    if (locked && isStart(dir) && pushed > COMMIT) {
      queueStart();
      return;
    }
    const g = rig.goal;
    const d = dir || Math.sign(g - origin);
    const to = d > 0 ? Math.ceil(g - COMMIT) : d < 0 ? Math.floor(g + COMMIT) : Math.round(g);
    rig.glideTo(clamp(to, min, max));
    o.wake();
  };
  /** ページのスクロール（筆で書く区間）に任せる向きか */
  const isPage = (dir: number) => rig.goal <= 1e-3 && rig.at < 0.02 && (dir < 0 || !o.atSign());

  // ---- ホイール・トラックパッド ----
  let wheelAt = -Infinity;
  let wheelDir = 0;
  let peak = 0;
  let low = Infinity;
  /** この操作の残りの入力（惰性など）は使わない */
  let spent = false;
  let idle = 0;

  const onWheel = (e: WheelEvent) => {
    if (e.ctrlKey || !o.isActive()) return;
    if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
    const now = performance.now();
    const dir = Math.sign(e.deltaY);
    const size = Math.abs(e.deltaY) * (e.deltaMode === 1 ? 32 : e.deltaMode === 2 ? 400 : 1);
    const gap = now - wheelAt;
    // 重い画面では入力がまとめて届くので、1 件の大きさではなく時間あたりの量で比べる
    const rate = size / clamp(gap, 8, WHEEL_GAP);
    wheelAt = now;

    if (isPage(dir)) {
      forget();
      // 書いていた勢いのまま看板の前を飛び出さないよう、この操作の残りは使わない
      wheelDir = dir;
      spent = true;
      peak = Math.max(gap > WHEEL_GAP ? 0 : peak, rate);
      low = Infinity;
      return;
    }
    if (e.cancelable) e.preventDefault();

    const again = spent && rate > 0.3 && rate > low * 2.5;
    const sustained = spent && rested() && rate >= peak * WHEEL_SUSTAIN;
    if (gap > WHEEL_GAP || dir !== wheelDir || again || sustained) {
      wheelDir = dir;
      peak = 0;
      low = Infinity;
      spent = false;
      begin();
    }
    peak = Math.max(peak, rate);
    low = Math.min(low, rate);
    if (spent) return;

    clearTimeout(idle);
    drag((dir * size) / WHEEL_SPAN);
    const edge = dir > 0 ? max : min;
    if (rig.goal === edge || rate < peak * WHEEL_FADE) {
      spent = true;
      release(dir);
    } else {
      idle = window.setTimeout(() => {
        spent = true;
        release(dir);
      }, WHEEL_IDLE);
    }
  };

  // ---- 指 ----
  /** wait: 向きが決まるまで待つ／own: カメラを動かす／page: ページや見回しに任せる */
  let touch: 'none' | 'wait' | 'own' | 'page' = 'none';
  let startX = 0;
  let startY = 0;
  let lastY = 0;
  let lastT = 0;
  /** 指の速さ（px/ms、+ が先へ） */
  let speed = 0;
  /** 最後にはっきり動かした向きと、その向きを決めた位置 */
  let heading = 0;
  let turnY = 0;

  const onTouchStart = (e: TouchEvent) => {
    if (touch === 'own') release(0);
    touch = 'none';
    if (e.touches.length !== 1 || !o.isActive()) return;
    if (e.target instanceof Element && e.target.closest('.site-header, .contact')) return;
    touch = 'wait';
    startX = e.touches[0].clientX;
    startY = lastY = e.touches[0].clientY;
  };
  const onTouchMove = (e: TouchEvent) => {
    if ((touch !== 'wait' && touch !== 'own') || e.touches.length !== 1) return;
    const { clientX: x, clientY: y } = e.touches[0];
    if (touch === 'wait') {
      const dx = x - startX;
      const dy = startY - y; // 指を上へ払う（+）と先へ進む
      if (dy !== 0 && isPage(Math.sign(dy))) {
        touch = 'page';
        forget();
        return;
      }
      if (e.cancelable) e.preventDefault();
      if (Math.hypot(dx, dy) < 8) return;
      // 横の動きは部屋の見回し（index.ts）に譲る。比率はそちらと揃える
      if (Math.abs(dx) > Math.abs(dy) * 1.15) {
        touch = 'page';
        return;
      }
      touch = 'own';
      clearTimeout(idle);
      begin();
      lastY = y;
      lastT = performance.now();
      speed = dy / 100;
      heading = Math.sign(dy);
      turnY = y;
      return;
    }
    if (e.cancelable) e.preventDefault();
    const now = performance.now();
    const d = lastY - y;
    const dt = Math.max(1, now - lastT);
    speed += (d / dt - speed) * (1 - Math.exp(-dt / 40));
    lastY = y;
    lastT = now;
    // 同じ向きに動いている間は基準を進め、10px 戻したら向きが変わったとみなす
    if ((turnY - y) * heading > 0) turnY = y;
    else if (Math.abs(turnY - y) > 10) {
      heading = -heading;
      turnY = y;
    }
    drag(d / (window.innerHeight * TOUCH_SPAN));
  };
  const onTouchEnd = () => {
    if (touch === 'own') {
      // 止めてから離したときは、払ったとはみなさない
      const flick = performance.now() - lastT < 90 && Math.abs(speed) > 0.12;
      holding = true;
      // 短く払っただけでも、払った向きの場所まで進む
      if (flick) rig.drag(Math.sign(speed) * COMMIT * 1.5, min, max);
      release(flick ? Math.sign(speed) : heading);
    }
    touch = 'none';
  };

  // ---- キー ----
  const onKey = (e: KeyboardEvent) => {
    if (e.altKey || e.ctrlKey || e.metaKey || !o.isActive()) return;
    const el = e.target instanceof Element ? e.target : null;
    if (el?.closest('input, textarea, select, [contenteditable]')) return;
    let dir = 0;
    if (e.key === ' ') {
      if (el?.closest('button, summary')) return;
      dir = e.shiftKey ? -1 : 1;
    } else if (['ArrowDown', 'PageDown', 'End'].includes(e.key)) dir = 1;
    else if (['ArrowUp', 'PageUp', 'Home'].includes(e.key)) dir = -1;
    if (dir === 0 || isPage(dir)) return;
    e.preventDefault();
    if (e.repeat) return;
    if (e.key === 'Home' || e.key === 'End') {
      o.goTo(dir > 0 ? last : 0);
      return;
    }
    begin();
    if (locked) {
      if (isStart(dir)) queueStart();
      return;
    }
    rig.glideTo(dir > 0 ? max : min);
    o.wake();
  };

  window.addEventListener('wheel', onWheel, { passive: false, signal });
  window.addEventListener('touchstart', onTouchStart, { passive: true, signal });
  window.addEventListener('touchmove', onTouchMove, { passive: false, signal });
  window.addEventListener('touchend', onTouchEnd, { passive: true, signal });
  window.addEventListener('touchcancel', onTouchEnd, { passive: true, signal });
  window.addEventListener('keydown', onKey, { signal });

  return {
    /** 毎コマ呼ぶ。カメラが場所に着いて止まっているかを伝える（文字を書き終えるまでの看板の前は、着いたとみなさない） */
    track(resting: boolean) {
      const k = resting ? Math.round(rig.at) : -1;
      if (k === restStop) return;
      if (restStop === 0) written = false;
      restStop = k;
      restAt = performance.now();
    },
    /** 文字を書き終えた。準備が済みしだい、操作を待たずに看板の前から外観へ引く */
    leaveSign() {
      if (rig.at > 0 || rig.goal > 0) return;
      written = true;
      queueStart();
    },
    /** 進行中の操作をやめる（リンクなどで別の場所へ移るとき） */
    cancel() {
      forget();
      written = false;
      holding = false;
      touch = 'none';
      spent = true;
      clearTimeout(idle);
    },
    dispose() {
      forget();
      clearTimeout(idle);
      ac.abort();
    },
  };
}
