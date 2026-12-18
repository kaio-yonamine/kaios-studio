// @ts-check
import { defineConfig } from 'astro/config';

// 静的サイトとしてビルドし、dist/ を Cloudflare Workers の静的アセットとして配信する。
export default defineConfig({
  site: 'https://kaios.studio',
  output: 'static',
  compressHTML: true,
});
