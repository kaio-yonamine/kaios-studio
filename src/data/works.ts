// Works に載せるプロダクト。増やすときは works 配列に1件足し、画面写真を public/works/<slug>/ に置く。
// スマホ画面（既定: 780×1328、角丸 22px）だけでなく、PC / タブレット向けの横長画面も width・height・radius の指定でそのまま扱える。

import {
  DEFAULT_SHOT_HEIGHT,
  DEFAULT_SHOT_RADIUS_RATIO,
  DEFAULT_SHOT_WIDTH,
  getShotMetrics,
  type Shot,
} from '../shared/shot';

export { DEFAULT_SHOT_HEIGHT, DEFAULT_SHOT_RADIUS_RATIO, DEFAULT_SHOT_WIDTH, getShotMetrics, type Shot };

export interface WorkUsage {
  title: string;
  body: string;
  shot: Shot;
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
  /** 主な使い方 */
  usages: WorkUsage[];
  /** 一覧のカードと詳細ページの先頭、およびアトリエの壁に出す画面 */
  cover: Shot;
  /** CTA ボタンの下に添える補足 */
  note: string;
  /** CTA ボタンのラベル（省略時は「今すぐ使う」） */
  ctaLabel?: string;
  /** 分類タグ（今後の絞り込み・一覧拡張用） */
  tags?: string[];
  /** 公開日（YYYY-MM-DD、任意） */
  releasedAt?: string;
  /** false にすると下書き扱いで一覧や静的ページに出さない（省略時は true） */
  published?: boolean;
}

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
        shot: { src: '/works/taskmemo/move.webp', alt: 'タスクのカードを「未完了」から「進行中」の列へ動かしている画面' },
      },
      {
        title: 'タップして、時刻とメモを書く',
        body: 'カードをタップすると編集画面が開き、日付・時刻・メモを書き込めます。「進行中」と時刻はタスクに保存されるので、どの端末から開いても同じボードが表示されます。',
        shot: { src: '/works/taskmemo/edit.webp', alt: 'タスクの日付・時刻・メモを編集する画面' },
      },
      {
        title: '「追加」から、数秒でタスクを入れる',
        body: '画面下の「追加」を押して名前を入れるだけで、Google ToDo にタスクが追加されます。追加先のリストもここで選べます。',
        shot: { src: '/works/taskmemo/add.webp', alt: '新しいタスクを追加する画面' },
      },
    ],
    cover: {
      src: '/works/taskmemo/board.webp',
      alt: 'TASKmemo のボード。タスクが未完了・進行中・完了の3列に並んでいる',
    },
    note: 'Google アカウントでログインして使います。スマホではブラウザの「ホーム画面に追加」で、アプリとして起動できます。',
  },
];

/** 公開中のプロダクト一覧を返す */
export function getPublishedWorks(): Work[] {
  return works.filter((w) => w.published !== false);
}

/** 新しい順に最大 limit 件の公開プロダクトを返す */
export function getRecentWorks(limit = 3): Work[] {
  return [...getPublishedWorks()].reverse().slice(0, limit);
}
