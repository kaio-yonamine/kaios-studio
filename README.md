# kaios-studio

Kaio's studio のオフィシャルサイト。

- フレームワーク: [Astro](https://astro.build/)（静的サイト生成）
- ホスティング: Cloudflare Workers（静的アセット配信）
- 公開URL: https://kaios.studio （workers.dev: https://kaios-studio.kaioyonamine66.workers.dev）

## ディレクトリ構成

```
src/
  layouts/   共通レイアウト（<head> など）
  pages/     ページ。ファイルがそのまま URL になる（例: src/pages/about.astro → /about）
  styles/    共通スタイル
public/      そのまま配信する静的ファイル（画像、favicon など）
wrangler.jsonc  Cloudflare Workers の設定
```

## コマンド

| コマンド | 内容 |
| --- | --- |
| `npm install` | 依存関係のインストール |
| `npm run dev` | 開発サーバー起動（http://localhost:4321） |
| `npm run build` | `dist/` に静的ファイルを出力 |
| `npm run preview` | ビルドして Workers ランタイムでローカル確認 |
| `npm run deploy` | ビルドして Cloudflare にデプロイ |
