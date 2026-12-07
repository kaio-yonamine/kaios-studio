// Works に載せるプロダクト。増やすときはこの配列に1件足し、画面写真を public/works/<slug>/ に置く。
// sketch は画面写真の手描き風ラフ（座標は写真を幅390×高さ664にしたとき）。
import type { SketchShape } from '../lib/sketch';

export interface Shot {
  src: string;
  alt: string;
  sketch: SketchShape[];
}

export interface Work {
  slug: string;
  name: string;
  /** 一覧のカードと詳細ページの見出し下に出す一言説明 */
  summary: string;
  kind: string;
  url: string;
  /** 解決できること */
  problem: string[];
  /** 主な使い方（3つ） */
  usages: { title: string; body: string; shot: Shot }[];
  /** 一覧のカードと詳細ページの先頭に出す画面 */
  cover: Shot;
  /** 「今すぐ使う」の下に添える補足 */
  note: string;
}

// --- TASKmemo の画面のラフ ---
const appBar: SketchShape[] = [
  { t: 'r', x: 16, y: 16, w: 32, h: 32, r: 7 },
  { t: 'l', x: 58, y: 32, w: 118 },
  { t: 'r', x: 186, y: 22, w: 50, h: 20, r: 10 },
  { t: 'c', cx: 306, cy: 32, r: 9 },
  { t: 'c', cx: 358, cy: 32, r: 16 },
];

const board: SketchShape[] = [
  ...appBar,
  { t: 'r', x: 16, y: 64, w: 75, h: 32, r: 8 },
  { t: 'r', x: 99, y: 64, w: 80, h: 32, r: 8 },
  { t: 'r', x: 187, y: 64, w: 62, h: 32, r: 8 },
  { t: 'r', x: 257, y: 64, w: 90, h: 32, r: 8 },
  { t: 'r', x: 16, y: 104, w: 122, h: 32, r: 8 },
  { t: 'r', x: 146, y: 104, w: 80, h: 32, r: 8 },
  { t: 'r', x: 234, y: 104, w: 94, h: 32, r: 8 },
  { t: 'r', x: 8, y: 145, w: 119, h: 430, r: 14 },
  { t: 'r', x: 135, y: 145, w: 119, h: 430, r: 14 },
  { t: 'r', x: 263, y: 145, w: 119, h: 430, r: 14 },
  { t: 'l', x: 22, y: 166, w: 52 },
  { t: 'l', x: 149, y: 166, w: 52 },
  { t: 'l', x: 277, y: 166, w: 40 },
  { t: 'c', cx: 105, cy: 166, r: 8 },
  { t: 'c', cx: 232, cy: 166, r: 8 },
  { t: 'c', cx: 360, cy: 166, r: 8 },
  { t: 'r', x: 14, y: 184, w: 107, h: 62, r: 10 },
  { t: 'l', x: 26, y: 204, w: 70 },
  { t: 'r', x: 26, y: 220, w: 48, h: 15, r: 7 },
  { t: 'r', x: 14, y: 254, w: 107, h: 82, r: 10 },
  { t: 'l', x: 26, y: 274, w: 50 },
  { t: 'l', x: 26, y: 296, w: 40 },
  { t: 'l', x: 26, y: 318, w: 66 },
  { t: 'r', x: 141, y: 184, w: 107, h: 102, r: 10 },
  { t: 'l', x: 153, y: 204, w: 70 },
  { t: 'l', x: 153, y: 224, w: 70 },
  { t: 'l', x: 153, y: 244, w: 40 },
  { t: 'l', x: 153, y: 268, w: 72 },
  { t: 'r', x: 141, y: 294, w: 107, h: 82, r: 10 },
  { t: 'l', x: 153, y: 314, w: 60 },
  { t: 'l', x: 153, y: 334, w: 60 },
  { t: 'l', x: 153, y: 356, w: 30 },
  { t: 'r', x: 269, y: 184, w: 107, h: 72, r: 10 },
  { t: 'l', x: 281, y: 204, w: 70 },
  { t: 'l', x: 281, y: 224, w: 50 },
  { t: 'l', x: 281, y: 246, w: 30 },
  { t: 'r', x: 269, y: 274, w: 107, h: 82, r: 10 },
  { t: 'l', x: 281, y: 294, w: 70 },
  { t: 'l', x: 281, y: 314, w: 50 },
  { t: 'l', x: 281, y: 336, w: 30 },
  { t: 'd', x1: 0, y1: 584, x2: 390, y2: 584 },
  { t: 'r', x: 12, y: 596, w: 178, h: 56, r: 16 },
  { t: 'l', x: 78, y: 624, w: 44 },
  { t: 'r', x: 200, y: 596, w: 178, h: 56, r: 16 },
  { t: 'l', x: 252, y: 624, w: 72 },
];

const move: SketchShape[] = [
  ...board.filter((s) => !(s.t === 'r' && s.x === 14 && s.y === 184)),
  { t: 'r', x: 14, y: 184, w: 107, h: 62, r: 10 },
  { t: 'r', x: 143, y: 222, w: 108, h: 64, r: 10 },
  { t: 'l', x: 156, y: 242, w: 66 },
];

const sheet = (withText: boolean): SketchShape[] => [
  ...appBar,
  { t: 'r', x: 0, y: 58, w: 390, h: 640, r: 26 },
  { t: 'd', x1: 180, y1: 79, x2: 210, y2: 79 },
  { t: 'l', x: 24, y: 113, w: 140 },
  { t: 'r', x: 24, y: 146, w: 342, h: 58, r: 5 },
  ...(withText ? ([{ t: 'l', x: 40, y: 175, w: 180 }] as SketchShape[]) : []),
  { t: 'r', x: 24, y: 220, w: 122, h: 32, r: 8 },
  { t: 'r', x: 154, y: 220, w: 82, h: 32, r: 8 },
  { t: 'r', x: 242, y: 220, w: 94, h: 32, r: 8 },
  { t: 'r', x: 24, y: 260, w: 108, h: 32, r: 8 },
  { t: 'r', x: 140, y: 260, w: 122, h: 32, r: 8 },
  { t: 'r', x: 24, y: 308, w: 342, h: 40, r: 20 },
  { t: 'd', x1: 138, y1: 308, x2: 138, y2: 348 },
  { t: 'd', x1: 252, y1: 308, x2: 252, y2: 348 },
  { t: 'r', x: 24, y: 364, w: 165, h: 60, r: 5 },
  { t: 'r', x: 201, y: 364, w: 165, h: 60, r: 5 },
  { t: 'l', x: 40, y: 394, w: 100 },
  ...(withText ? ([{ t: 'l', x: 218, y: 394, w: 80 }] as SketchShape[]) : []),
  { t: 'l', x: 28, y: 440, w: 330 },
  { t: 'l', x: 28, y: 456, w: 90 },
  { t: 'r', x: 24, y: 480, w: 342, h: 106, r: 5 },
  ...(withText ? ([{ t: 'l', x: 40, y: 508, w: 120 }] as SketchShape[]) : []),
  ...(withText ? ([{ t: 'l', x: 38, y: 630, w: 50 }] as SketchShape[]) : []),
  { t: 'l', x: 200, y: 630, w: 66 },
  { t: 'r', x: 290, y: 610, w: 76, h: 40, r: 20 },
];

export const works: Work[] = [
  {
    slug: 'taskmemo',
    name: 'TASKmemo',
    summary: 'Google ToDo のタスクを、未完了・進行中・完了の3列のボードで管理するアプリ。',
    kind: 'スマホ向け Web アプリ',
    url: 'https://taskmemo.kaios.studio',
    problem: [
      'Google ToDo のタスクは「未完了」と「完了」しかなく、いま手をつけているものが一覧の中に埋もれてしまいます。',
      'TASKmemo は同じタスクを「未完了・進行中・完了」の3列に並べ、どれに取りかかっているかをひと目で分かるようにします。ボードで動かした結果は Google ToDo と Google カレンダーにもそのまま反映されます。',
    ],
    usages: [
      {
        title: '長押しして、別の列へ動かす',
        body: 'カードを長押しして持ち上げ、別の列に置くと状態が変わります。「完了」に置いたタスクは、Google ToDo と Google カレンダーでも完了になります。',
        shot: { src: '/works/taskmemo/move.webp', alt: 'タスクのカードを「未完了」から「進行中」の列へ動かしている画面', sketch: move },
      },
      {
        title: 'タップして、時刻とメモを書く',
        body: 'カードをタップすると編集画面が開き、日付・時刻・メモを書き込めます。「進行中」と時刻はタスクに保存されるので、どの端末から開いても同じボードが表示されます。',
        shot: { src: '/works/taskmemo/edit.webp', alt: 'タスクの日付・時刻・メモを編集する画面', sketch: sheet(true) },
      },
      {
        title: '「追加」から、数秒でタスクを入れる',
        body: '画面下の「追加」を押して名前を入れるだけで、Google ToDo にタスクが追加されます。追加先のリストもここで選べます。',
        shot: { src: '/works/taskmemo/add.webp', alt: '新しいタスクを追加する画面', sketch: sheet(false) },
      },
    ],
    cover: {
      src: '/works/taskmemo/board.webp',
      alt: 'TASKmemo のボード。タスクが未完了・進行中・完了の3列に並んでいる',
      sketch: board,
    },
    note: 'Google アカウントでログインして使います。スマホではブラウザの「ホーム画面に追加」で、アプリとして起動できます。',
  },
];
