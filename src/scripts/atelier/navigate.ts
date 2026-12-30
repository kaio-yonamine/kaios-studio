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
// - 外観（door）から先へは、スクロールでは進まない。扉を押したとき（enter）だけ中へ入る。室内から外へはスクロールで戻れる
// - 場所に着いたら、操作を続けていても少しの間（DWELL）は止まって見せる
import type { Rig } from './path';

export interface NavigatorOptions {
  rig: Rig;
  /** 最後の場所の番号 */
  last: number;
  /** 扉の前（小屋の全体）の場所の番号。ここから先へは enter でだけ進む */
  door: number;
  /** 扉の前で、先へ進む操作をされた（扉を押すよう知らせる） */
  onBlocked?: () => void;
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
/** 書き終えてからの引きを、操作で止めるのに要る戻す量（px） */
const REVERSE = 24;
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
  const rested = () => restStop >= 0 && performance.now() - restAt >= DWELL;
  /** 場所で止まっている間に始まった操作で、まだ動かせない */
  let locked = false;
  /**
   * 書き終えた後の、看板から外観への引き。
   * wait: まだ引いていない。書き終えて準備が済んだら（毎コマ確かめる）、操作の有無によらず引きはじめる
   * run: 引いている。先へ進む操作は受け取らない（受け取ると、終わりかけの惰性などで速さが乱れる）。はっきり戻す操作だけで止める
   * done: 引き終えた、または操作で止めた。看板へ戻ってきても勝手には引かない。文字を書く前まで戻ると wait に返る
   */
  let leave: 'wait' | 'run' | 'done' = rig.at > 0 ? 'done' : 'wait';
  /** run で向かっている場所。看板からの引きのほか、扉を押して中へ入る間も run として扱う */
  let runTo = 1;
  /** 引いている間に、戻す向きへ続けて操作された量（px） */
  let against = 0;
  const isHere = (k: number) => Math.abs(rig.at - k) < 0.01;
  /** 扉の前で止まっていて、先へ進む操作を受け付けない */
  const blocked = () => isHere(o.door) && rested();
  /**
   * 操作のはじめ。動ける範囲を、いる場所の両隣（途中ならその区間の両端）までにする。
   * 場所に着いて間もないときは動かさない
   */
  const begin = () => {
    const k = Math.round(rig.at);
    const here = isHere(k);
    locked = here && !rested();
    min = locked ? k : clamp(here ? k - 1 : Math.floor(rig.at), 0, last);
    max = locked ? k : clamp(here ? (k === o.door ? k : k + 1) : Math.ceil(rig.at), 0, last);
    origin = rig.at;
  };
  const drag = (delta: number) => {
    holding = true;
    // 指を置いたまま止まる時間が過ぎたら、そこから動かせるようにする
    if (locked && rested()) begin();
    rig.drag(delta, min, max);
    o.wake();
  };
  /** 手を離した。dir は離したときの向き（分からなければ 0） */
  const release = (dir: number) => {
    if (!holding) return;
    holding = false;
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
      // 書いていた勢いのまま看板の前を飛び出さないよう、この操作の残りは使わない
      wheelDir = dir;
      spent = true;
      peak = Math.max(gap > WHEEL_GAP ? 0 : peak, rate);
      low = Infinity;
      return;
    }
    if (e.cancelable) e.preventDefault();

    if (leave !== 'done') {
      // 書き終えてからの引きの間（と、その準備を待つ間）。はっきり戻したときだけ、操作に返す
      against = dir > 0 || gap > WHEEL_GAP ? 0 : against + size;
      if (leave === 'wait' || against < REVERSE) {
        wheelDir = 1;
        spent = true;
        peak = dir > 0 ? Math.max(gap > WHEEL_GAP ? 0 : peak, rate) : peak;
        low = Infinity;
        return;
      }
      leave = 'done';
    }

    const again = spent && rate > 0.3 && rate > low * 2.5;
    const sustained = spent && rested() && rate >= peak * WHEEL_SUSTAIN;
    if (gap > WHEEL_GAP || dir !== wheelDir || again || sustained) {
      wheelDir = dir;
      peak = 0;
      low = Infinity;
      spent = false;
      begin();
      if (dir > 0 && blocked()) o.onBlocked?.();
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
        return;
      }
      // 扉を押す指のわずかなずれは、押す操作として残す
      const onDoor = e.target instanceof Element && !!e.target.closest('[data-door]');
      if (e.cancelable && !(onDoor && Math.hypot(dx, dy) < 8)) e.preventDefault();
      // 書き終えてからの引きの間は、はっきり戻したときだけ操作に返す
      if (leave !== 'done') {
        if (leave === 'wait' || dy > -REVERSE) return;
        leave = 'done';
      }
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
      if (heading > 0 && blocked()) o.onBlocked?.();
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
    if (leave !== 'done') {
      if (leave === 'wait' || dir > 0) return;
      leave = 'done';
    }
    begin();
    if (locked) return;
    if (dir > 0 && blocked()) {
      o.onBlocked?.();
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
    /**
     * 毎コマ呼ぶ。
     * resting: カメラが場所に着いて止まっているか（文字を書き終えるまでの看板の前は、着いたとみなさない）
     * canLeave: 文字を書き終え、準備も済んで、看板の前から離れてよいか
     * written: 文字を書き終えているか
     */
    track(resting: boolean, canLeave: boolean, written: boolean) {
      const k = resting ? Math.round(rig.at) : -1;
      if (k !== restStop) {
        restStop = k;
        restAt = performance.now();
      }
      if (leave === 'run') {
        if (rig.settled && rig.at > runTo - 0.03) leave = 'done';
      } else if (rig.at > 0 || rig.goal > 0) leave = 'done';
      else if (!written) leave = 'wait';
      else if (leave === 'wait' && canLeave && o.isActive() && o.atSign()) {
        // 書いている間から続いている操作は、ここで終わりにする
        holding = false;
        touch = 'none';
        spent = true;
        against = 0;
        clearTimeout(idle);
        leave = 'run';
        runTo = 1;
        rig.glideTo(1);
        o.wake();
      }
    },
    /** 扉を押した。中へ入り終えるまで、先へ進む操作は受け取らない（はっきり戻せば外へ戻れる） */
    enter() {
      this.cancel();
      against = 0;
      leave = 'run';
      runTo = o.door + 1;
      rig.glideTo(runTo);
      o.wake();
    },
    /** 進行中の操作をやめる（リンクなどで別の場所へ移るとき） */
    cancel() {
      leave = 'done';
      holding = false;
      touch = 'none';
      spent = true;
      clearTimeout(idle);
    },
    dispose() {
      clearTimeout(idle);
      ac.abort();
    },
  };
}
