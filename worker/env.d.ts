// wrangler types が生成する worker-configuration.d.ts の Cloudflare.Env に、
// Cloudflare 側で設定するシークレット・環境変数の型をマージする。
declare namespace Cloudflare {
  interface Env {
    CONTACT_TO: string;
    CONTACT_FROM?: string;
    TURNSTILE_SECRET: string;
  }
}
