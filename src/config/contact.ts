// Turnstile のサイトキー（公開して問題ない値）。
// ビルド時に PUBLIC_TURNSTILE_SITE_KEY があればそちらを使う（ローカル確認ではテスト用キーを渡す）。
export const TURNSTILE_SITE_KEY: string =
  import.meta.env.PUBLIC_TURNSTILE_SITE_KEY ?? '1x00000000000000000000AA';
