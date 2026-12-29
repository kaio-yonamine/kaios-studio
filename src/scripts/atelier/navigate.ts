// スクロールの操作を、場所から場所への移動に変える。
//
// 部屋をめぐる間は、ホイール・トラックパッド・キーの 1 回の操作で、隣の場所へ 1 つだけ進む。
// ブラウザのスナップに任せると、ホイールを 1 目盛り回しただけでは半分を越えられず、元の場所へ引き戻されるため。
// 指の操作はブラウザのスクロールとスナップのまま受け、カメラを指に付いてこさせる。
// 筆で書く区間（オープニング）では何もせず、いつものスクロールで書き進める。
//
// どれだけ速くスクロールしても、カメラが向かっている間の同じ向きの入力は捨てる（ためて後から追いつかせない）。
// 逆向き（戻る）の入力はいつでも受け付ける。

export interface NavigatorOptions {
  /** スクロールが道順のどこにあるか（0→last、小数。筆で書く区間では負の値） */
  getGoal: () => number;
  /** カメラが道順のどこにあるか */
  getCamera: () => number;
  /** 場所 i へスクロールを合わせる */
  goTo: (i: number) => void;
  /** いま操作を受け付けるか（お問い合わせやメニューが開いている間は false） */
  isActive: () => boolean;
  last: number;
  reduceMotion: boolean;
}

/** 目標までの残り（道順の割合）がこれを切ったら、次の入力を受け付ける */
const ARRIVED = 0.12;
/** ホイールの入力がこの時間（ms）途切れたら、別の操作とみなす */
const WHEEL_GAP = 160;
/** 触れただけの小さな動きでは進まないようにする量（px） */
const WHEEL_START = 16;
/** 回し続けているときに、次の場所へ進むまでの最短の間（ms） */
const WHEEL_REPEAT = 700;
/** 回し続けているとみなす速さ（その操作でいちばん速かった入力に対する割合）。指を離した後の惰性はこれより弱まっている */
const WHEEL_SUSTAIN = 0.6;

export function createNavigator(o: NavigatorOptions) {
  const ac = new AbortController();
  const { signal } = ac;

  /** カメラがまだ向かっている向き（+1 先へ／-1 戻る／0 ほぼ着いた） */
  const travelDir = () => {
    if (o.reduceMotion) return 0;
    const d = Math.max(0, o.getGoal()) - o.getCamera();
    return Math.abs(d) < ARRIVED ? 0 : Math.sign(d);
  };
  const shouldDrop = (dir: number) => travelDir() === dir;

  /** いま向かっている場所の隣（dir の向き）。端なら undefined */
  const neighbour = (dir: number) => {
    const g = o.getGoal();
    const i = dir > 0 ? Math.floor(g + 0.02) + 1 : Math.ceil(g - 0.02) - 1;
    return i < 0 || i > o.last ? undefined : i;
  };
  /** ブラウザの普通のスクロールに任せる所か（筆で書く区間と、看板の前から上へ戻るとき） */
  const isFree = (dir: number) => {
    const g = o.getGoal();
    return g < -0.01 || (g < 0.02 && dir < 0);
  };

  // ---- ホイール・トラックパッド ----
  let wheelAt = -Infinity;
  let wheelDir = 0;
  let wheelSum = 0;
  let wheelPeak = 0;
  /** この操作で最後に進んだ時刻。まだなら undefined */
  let steppedAt: number | undefined;
  /** 筆で書く区間から続いている操作で、まだ看板の前を離れていないか */
  let fromWriting = false;

  const onWheel = (e: WheelEvent) => {
    if (e.ctrlKey || Math.abs(e.deltaY) <= Math.abs(e.deltaX) || !o.isActive()) return;
    const now = performance.now();
    const dir = Math.sign(e.deltaY);
    const size = Math.abs(e.deltaY) * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
    if (now - wheelAt > WHEEL_GAP || dir !== wheelDir) {
      wheelDir = dir;
      wheelSum = 0;
      wheelPeak = 0;
      steppedAt = undefined;
      fromWriting = false;
    }
    // 重い画面では入力がまとめて届くので、1 件の大きさではなく時間あたりの量で比べる
    const rate = size / Math.min(WHEEL_GAP, Math.max(8, now - wheelAt));
    wheelAt = now;
    wheelPeak = Math.max(wheelPeak, rate);
    if (isFree(dir)) {
      // 書いていた勢いのまま看板の前を飛び出さないよう、この操作では一度進んだものとして数える
      steppedAt = now;
      fromWriting = true;
      return;
    }
    // 取り消せない入力（ブラウザがすでにスクロールを始めている）のぶんは、onScroll とスナップが元へ戻す
    if (e.cancelable) e.preventDefault();
    if (shouldDrop(dir)) return;
    wheelSum += size;
    if (steppedAt === undefined ? wheelSum < WHEEL_START : now - steppedAt < WHEEL_REPEAT || rate < wheelPeak * WHEEL_SUSTAIN) return;
    const to = neighbour(dir);
    if (to === undefined) return;
    steppedAt = now;
    fromWriting = false;
    o.goTo(to);
  };

  // ---- 指 ----
  let touchX = 0;
  let touchY = 0;
  const onTouchStart = (e: TouchEvent) => {
    if (e.touches.length !== 1) return;
    touchX = e.touches[0].clientX;
    touchY = e.touches[0].clientY;
  };
  const onTouchMove = (e: TouchEvent) => {
    if (e.touches.length !== 1 || !o.isActive()) return;
    const t = e.touches[0];
    const dx = touchX - t.clientX;
    const dy = touchY - t.clientY; // 指を上へ払う（+）と先へ進む
    touchX = t.clientX;
    touchY = t.clientY;
    if (Math.abs(dy) <= Math.abs(dx)) return;
    if (e.target instanceof Element && e.target.closest('.site-header, .contact')) return;
    if (e.cancelable && shouldDrop(Math.sign(dy))) e.preventDefault();
  };

  // ---- キー ----
  const onKey = (e: KeyboardEvent) => {
    if (e.altKey || e.ctrlKey || e.metaKey || !o.isActive()) return;
    const el = e.target instanceof Element ? e.target : null;
    if (el?.closest('input, textarea, select, [contenteditable]')) return;
    // 看板の前・最後の場所へは、間を飛ばして移る
    if (e.key === 'Home' || e.key === 'End') {
      if (e.key === 'Home' && o.getGoal() < 0) return;
      e.preventDefault();
      jumping = true;
      o.goTo(e.key === 'Home' ? 0 : o.last);
      return;
    }
    let dir = 0;
    if (e.key === ' ') {
      if (el?.closest('button, summary')) return;
      dir = e.shiftKey ? -1 : 1;
    } else if (e.key === 'ArrowDown' || e.key === 'PageDown') dir = 1;
    else if (e.key === 'ArrowUp' || e.key === 'PageUp') dir = -1;
    if (dir === 0 || isFree(dir)) return;
    e.preventDefault();
    // 押しっぱなしでは進めない
    if (e.repeat || shouldDrop(dir)) return;
    const to = neighbour(dir);
    if (to !== undefined) o.goTo(to);
  };

  // ---- 取り消せない入力の受け皿 ----
  // 慣性中のスワイプなど、取り消せない入力でカメラの隣の場所より先へ進んだら、隣の場所へ戻す。
  // ヘッダーのリンクや戻る／進むで離れた場所へ移るときは対象外
  let jumping = false;
  const allowJump = () => {
    jumping = true;
  };
  const onScroll = () => {
    const g = Math.max(0, o.getGoal());
    if (o.reduceMotion || !o.isActive()) return;
    const c = o.getCamera();
    if (jumping) {
      if (Math.abs(g - c) < ARRIVED) jumping = false;
      return;
    }
    // 書いていた勢いは、看板の前で止める
    const max = fromWriting && performance.now() - wheelAt < 500 ? 0 : Math.min(o.last, Math.floor(c + ARRIVED) + 1);
    const min = Math.max(0, Math.ceil(c - ARRIVED) - 1);
    if (g > max + 0.02) o.goTo(max);
    else if (g < min - 0.02) o.goTo(min);
  };

  window.addEventListener('wheel', onWheel, { passive: false, signal });
  window.addEventListener('touchstart', onTouchStart, { passive: true, signal });
  window.addEventListener('touchmove', onTouchMove, { passive: false, signal });
  window.addEventListener('keydown', onKey, { signal });
  document.addEventListener(
    'click',
    (e) => {
      if (e.target instanceof Element && e.target.closest('a[href*="#"]')) allowJump();
    },
    { capture: true, signal },
  );
  window.addEventListener('hashchange', allowJump, { signal });
  window.addEventListener('popstate', allowJump, { signal });

  return { onScroll, dispose: () => ac.abort() };
}
