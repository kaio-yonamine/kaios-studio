// サイト全体の基本情報とナビゲーション設定。
// ページの追加やメニュー項目の変更はここを編集するだけで全体に反映される。

export interface NavLink {
  href: string;
  label: string;
}

export const SITE = {
  name: "Kaio's studio",
  url: 'https://kaios.studio',
  description: "Kaio's studio official website.",
  locale: 'ja_JP',
  lang: 'ja',
  themeColor: {
    default: '#0e0e0e',
    painted: '#ffffff',
  },
  emailFrom: 'contact@kaios.studio',
  navLinks: [
    { href: '/works/', label: 'Works' },
    { href: '/#about', label: 'About' },
    { href: '#contact', label: 'Contact' },
  ] satisfies NavLink[],
} as const;
