// サイト全体の Worker。静的アセット（Astro のビルド結果）はそのまま配信し、
// /api/* のエンドポイントをここで処理する。
//
// 必要な設定（Cloudflare 側で行い、リポジトリには書かない）:
// - CONTACT_TO: 受信先アドレス（Email Routing で認証済みの宛先）。Worker のシークレット。
// - TURNSTILE_SECRET: Turnstile のシークレットキー。Worker のシークレット。

import { SITE } from '../src/config/site';
import {
  CONTACT_MAX_BODY_BYTES,
  oneLine,
  sanitizePhotoFilename,
  validateContactPhotos,
  validateContactValues,
  type ContactApiResponse,
  type ContactFieldErrors,
  type ContactFields,
} from '../src/shared/contact';

const json = (body: ContactApiResponse, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'no-store',
    },
  });

const logError = (event: string, detail: Record<string, unknown>) => {
  console.error(JSON.stringify({ level: 'error', event, ...detail }));
};

export function validate(form: FormData): { fields: ContactFields; errors: ContactFieldErrors } {
  return validateContactValues({
    name: form.get('name'),
    email: form.get('email'),
    phone: form.get('phone'),
    message: form.get('message'),
  });
}

/** バイナリ先頭（マジックバイト）から実際の画像形式を判定する（拡張子・MIME 偽装を防ぐ） */
function detectImageMime(bytes: Uint8Array): string | null {
  if (bytes.length < 12) return null;
  // JPEG: FF D8 FF
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return 'image/jpeg';
  // PNG: 89 50 4E 47 0D 0A 1A 0A
  if (
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47 &&
    bytes[4] === 0x0d &&
    bytes[5] === 0x0a &&
    bytes[6] === 0x1a &&
    bytes[7] === 0x0a
  ) {
    return 'image/png';
  }
  // GIF: GIF87a / GIF89a
  if (
    bytes[0] === 0x47 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x38 &&
    (bytes[4] === 0x37 || bytes[4] === 0x39) &&
    bytes[5] === 0x61
  ) {
    return 'image/gif';
  }
  // WebP: RIFF....WEBP
  if (
    bytes[0] === 0x52 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x46 &&
    bytes[8] === 0x57 &&
    bytes[9] === 0x45 &&
    bytes[10] === 0x42 &&
    bytes[11] === 0x50
  ) {
    return 'image/webp';
  }
  return null;
}

/** FormData から添付写真を抽出・検証し、SendEmail 用の添付配列を組み立てる */
async function extractPhotoAttachments(
  form: FormData,
): Promise<{ attachments: EmailAttachment[]; error?: string }> {
  // 未選択の <input type="file"> が送る空の File（name === '' && size === 0）は除外する
  const files = form
    .getAll('photos')
    .filter((v): v is File => v instanceof File && (v.size > 0 || v.name !== ''));

  const metaError = validateContactPhotos(files);
  if (metaError) return { attachments: [], error: metaError };

  const attachments: EmailAttachment[] = [];
  for (let i = 0; i < files.length; i++) {
    const file = files[i];
    const buf = await file.arrayBuffer();
    const detectedMime = detectImageMime(new Uint8Array(buf, 0, Math.min(buf.byteLength, 16)));
    if (!detectedMime) {
      return {
        attachments: [],
        error: '画像ファイルの内容を確認できませんでした。JPEG・PNG・WebP・GIF 形式の画像を選択してください。',
      };
    }
    attachments.push({
      disposition: 'attachment',
      filename: sanitizePhotoFilename(file.name, i, detectedMime),
      type: detectedMime,
      content: buf,
    });
  }
  return { attachments };
}

// Cloudflare 公式のテスト用シークレット（常に成功）。ローカル確認用で、本番では使わない
const TEST_SECRET = '1x0000000000000000000000000000000AA';
const TURNSTILE_VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify';
const TURNSTILE_TIMEOUT_MS = 5000;

async function verifyTurnstile(token: string, secret: string, ip: string | null): Promise<boolean> {
  if (!token || !secret) return false;
  // テスト用キーで発行されるダミートークンは、外部へ問い合わせずに通す
  if (secret === TEST_SECRET && token === 'XXXX.DUMMY.TOKEN.XXXX') return true;
  const body = new FormData();
  body.append('secret', secret);
  body.append('response', token);
  if (ip) body.append('remoteip', ip);
  try {
    const res = await fetch(TURNSTILE_VERIFY_URL, {
      method: 'POST',
      body,
      signal: AbortSignal.timeout(TURNSTILE_TIMEOUT_MS),
    });
    if (!res.ok) return false;
    const data = (await res.json()) as { success?: boolean };
    return data.success === true;
  } catch (err) {
    logError('contact.turnstile_verify_failed', { error: err instanceof Error ? err.message : String(err) });
    return false;
  }
}

/** 同一オリジンからのリクエストか検査する（Origin: null などの不正 URL で例外を投げないよう安全に判定） */
function isSameOriginRequest(request: Request, requestHost: string): boolean {
  const secFetchSite = request.headers.get('sec-fetch-site');
  if (secFetchSite && secFetchSite !== 'same-origin' && secFetchSite !== 'none') {
    return false;
  }
  const origin = request.headers.get('origin');
  if (!origin) return true;
  try {
    return new URL(origin).host === requestHost;
  } catch {
    return false;
  }
}

function buildText(
  f: ContactFields,
  meta: { ip: string | null; ua: string | null },
  attachmentNames: readonly string[],
) {
  const photoLine = attachmentNames.length
    ? `添付写真: ${attachmentNames.length}枚（${attachmentNames.join(', ')}）`
    : '添付写真: なし';
  return [
    'kaios.studio のお問い合わせフォームから送信がありました。',
    '',
    `お名前: ${f.name}`,
    `メールアドレス: ${f.email}`,
    `電話番号: ${f.phone || '（未入力）'}`,
    photoLine,
    '',
    'お問い合わせ内容:',
    f.message,
    '',
    '---',
    `受信日時: ${new Date().toLocaleString('ja-JP', { timeZone: 'Asia/Tokyo' })}`,
    `送信元IP: ${meta.ip ?? '-'}`,
    `User-Agent: ${meta.ua ?? '-'}`,
    '',
    'このメールに返信すると、送信者のメールアドレス宛てに届きます。',
  ].join('\n');
}

type RouteHandler = (request: Request, env: Env, ctx: ExecutionContext) => Promise<Response> | Response;

async function handleContact(request: Request, env: Env): Promise<Response> {
  if (request.method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);

  const reqUrl = new URL(request.url);
  // 他サイトからの送信を拒否する
  if (!isSameOriginRequest(request, reqUrl.host)) {
    return json({ ok: false, error: 'forbidden' }, 403);
  }

  // 過大な multipart ボディによるメモリ枯渇を防ぐ
  const contentLength = Number(request.headers.get('content-length') ?? 0);
  if (Number.isFinite(contentLength) && contentLength > CONTACT_MAX_BODY_BYTES) {
    return json({ ok: false, error: 'payload_too_large' }, 413);
  }

  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return json({ ok: false, error: 'bad_request' }, 400);
  }

  // ボット向けの見えない入力欄。入っていたら成功したふりをして捨てる
  if (oneLine(form.get('website'))) return json({ ok: true });

  const { fields, errors } = validate(form);
  const { attachments, error: photoError } = await extractPhotoAttachments(form);
  if (photoError) errors.photos = photoError;
  if (Object.keys(errors).length > 0) return json({ ok: false, error: 'invalid', fields: errors }, 422);

  const ip = request.headers.get('cf-connecting-ip');
  const human = await verifyTurnstile(oneLine(form.get('cf-turnstile-response')), env.TURNSTILE_SECRET, ip);
  if (!human) return json({ ok: false, error: 'turnstile' }, 400);

  try {
    await env.EMAIL.send({
      from: { email: env.CONTACT_FROM || SITE.emailFrom, name: SITE.name },
      to: env.CONTACT_TO,
      replyTo: { email: fields.email, name: fields.name },
      subject: `【お問い合わせ】${fields.name} 様`,
      text: buildText(
        fields,
        { ip, ua: request.headers.get('user-agent') },
        attachments.map((a) => a.filename),
      ),
      attachments: attachments.length > 0 ? attachments : undefined,
    });
  } catch (err) {
    logError('contact.send_failed', {
      code: (err as { code?: string }).code,
      error: err instanceof Error ? err.message : String(err),
    });
    return json({ ok: false, error: 'send_failed' }, 502);
  }

  return json({ ok: true });
}

/** API ルート表。今後の API 追加時はここにパスとハンドラを登録する */
const API_ROUTES: Record<string, RouteHandler> = {
  '/api/contact': handleContact,
};

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname.startsWith('/api/')) {
      const handler = API_ROUTES[url.pathname];
      if (!handler) return json({ ok: false, error: 'not_found' }, 404);
      return handler(request, env, ctx);
    }
    return env.ASSETS.fetch(request);
  },
} satisfies ExportedHandler<Env>;
