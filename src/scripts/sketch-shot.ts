// 「スケッチから完成へ」の動き（src/components/SketchShot.astro）。
// 画面写真が画面に入ってきたら鉛筆のラフを描き、もう少しスクロールして
// 画面の下から3分の1あたりまで来たら、細めの筆4本で色を塗って完成させる。
import { gsap } from 'gsap';

const SKETCH = 0.45; // ラフを描き終えるまで（秒）
const STROKE = 0.27; // 筆1本の長さ
const GAP = 0.19; // 次の筆が走りはじめるまで（4本で約0.85秒）
const SETTLE = 0.16; // くっきりした写真に切り替わるまで

type State = { sketched?: Promise<void>; painted?: boolean };

export function initSketchShots(root: ParentNode = document) {
  const shots = Array.from(root.querySelectorAll<HTMLElement>('[data-sketch-shot]'));
  if (!shots.length) return;

  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce || !('IntersectionObserver' in window)) {
    shots.forEach((el) => el.classList.add('is-done'));
    return;
  }

  const states = new WeakMap<HTMLElement, State>();
  const get = (el: HTMLElement) => states.get(el) ?? (states.set(el, {}), states.get(el)!);

  const sketch = (el: HTMLElement) => {
    const s = get(el);
    if (s.sketched) return s.sketched;
    const lines = el.querySelectorAll<SVGElement>('.sketch-shot__line');
    s.sketched = new Promise<void>((resolve) => {
      gsap.to(lines, {
        strokeDashoffset: 0,
        duration: 0.22,
        ease: 'power1.out',
        stagger: { amount: SKETCH - 0.22 },
        onComplete: resolve,
      });
    });
    return s.sketched;
  };

  const paint = async (el: HTMLElement) => {
    const s = get(el);
    if (s.painted) return;
    s.painted = true;
    await sketch(el);
    const paintBrushes = el.querySelectorAll<SVGElement>('.sketch-shot__paint .sketch-shot__brush');
    const maskBrushes = el.querySelectorAll<SVGElement>('mask .sketch-shot__brush');
    const final = el.querySelector<SVGElement>('.sketch-shot__final');
    const tl = gsap.timeline({
      onComplete: () => {
        el.classList.add('is-done');
        gsap.set([final, ...paintBrushes, ...maskBrushes, ...el.querySelectorAll('.sketch-shot__line')], {
          clearProps: 'all',
        });
      },
    });
    paintBrushes.forEach((brush, i) => {
      tl.to([brush, maskBrushes[i]], { strokeDashoffset: 0, duration: STROKE, ease: 'power1.inOut' }, i * GAP);
    });
    tl.to(final, { opacity: 1, duration: SETTLE, ease: 'none' });
  };

  // 入ってきたらラフを描く
  const enter = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting && e.boundingClientRect.top > 0) continue;
        enter.unobserve(e.target);
        sketch(e.target as HTMLElement);
      }
    },
    { rootMargin: '0px 0px -6% 0px' },
  );
  // 画面の下から3分の1まで来たら塗る
  const reach = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        // 読み込み時点ですでに通り過ぎている（上にある）ものも塗る
        if (!e.isIntersecting && e.boundingClientRect.top > 0) continue;
        reach.unobserve(e.target);
        paint(e.target as HTMLElement);
      }
    },
    { rootMargin: '0px 0px -33% 0px' },
  );
  shots.forEach((el) => {
    enter.observe(el);
    reach.observe(el);
  });
}
