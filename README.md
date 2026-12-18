# kaios-studio

Kaio's studio のオフィシャルサイト。

- フレームワーク: [Astro](https://astro.build/)（静的サイト生成）
- ホスティング: Cloudflare Workers（静的アセット配信 + `/api/*` API 処理）
- 公開URL: https://kaios.studio （workers.dev: https://kaios-studio.kaioyonamine66.workers.dev）

## ディレクトリ構成

```
src/
  components/  UI コンポーネント（Atelier, WorksList, PencilShot, SiteHeader, ContactPanel など）
  config/      サイト基本設定・ナビゲーション定義（site.ts, contact.ts）
  data/        コンテンツデータ（works.ts, about.ts, logo*.ts）
  layouts/     共通レイアウト（BaseLayout.astro）
  pages/       ルーティング対象ページ（/, /works/, /works/[slug]/, /404）
  scripts/     3D アトリエ（atelier/）・鉛筆デッサン描画（pencil-reveal/）
  shared/      フロントエンドと Worker で共有するバリデーション・型定義（contact.ts）
  styles/      共通スタイル（global.css）
worker/        Cloudflare Workers エントリポイント（/api/contact などの API ルーター）
public/        そのまま配信する静的ファイル（3D glTF、画像、フォント、_headers など）
scripts/       ロゴ・Blender 3D アセット生成用オフラインスクリプト
wrangler.jsonc Cloudflare Workers の設定
```

## コマンド

| コマンド | 内容 |
| --- | --- |
| `npm install` | 依存関係のインストール |
| `npm run dev` | 開発サーバー起動（http://localhost:4321） |
| `npm run build` | `dist/` に静的ファイルを出力 |
| `npm run preview` | ビルドして Workers ランタイムでローカル確認 |
| `npm run deploy` | ビルドして Cloudflare にデプロイ |
