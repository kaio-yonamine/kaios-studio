// サイト全体の Worker。静的アセット（Astro のビルド結果）はそのまま配信し、
// /api/contact だけをここで処理して、お問い合わせ内容をメールで届ける。
//
// 必要な設定（Cloudflare 側で行い、リポジトリには書かない）:
// - CONTACT_TO: 受信先アドレス（Email Routing で認証済みの宛先）。Worker のシークレット。
// - TURNSTILE_SECRET: Turnstile のシークレットキー。Worker のシークレット。

interface Env {
  ASSETS: Fetcher;
  EMAIL: SendEmail;
  CONTACT_TO: string;
  CONTACT_FROM?: string;
  TURNSTILE_SECRET: string;
}

const LIMITS = { name: 100, email: 254, phone: 30, message: 5000 } as const;
const EMAIL_RE = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[^\s@<>()",;:]+$/;
const PHONE_RE = /^[0-9+\-() 　]{6,30}$/;

type Fields = { name: string; email: string; phone: string; message: string };
type FieldErrors = Partial<Record<keyof Fields, string>>;

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });

// 改行や制御文字を落として1行の値にする（ヘッダー注入の防止も兼ねる）
const oneLine = (v: unknown) =>
  String(v ?? '')
    .replace(/[\u0000-\u001f\u007f]+/g, ' ')
    .trim();

const multiLine = (v: unknown) =>
  String(v ?? '')
    .replace(/\r\n?/g, '\n')
    .replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, '')
    .trim();

export function validate(form: FormData): { fields: Fields; errors: FieldErrors } {
  const fields: Fields = {
    name: oneLine(form.get('name')),
    email: oneLine(form.get('email')),
    phone: oneLine(form.get('phone')),
    message: multiLine(form.get('message')),
  };
  const errors: FieldErrors = {};

  if (!fields.name) errors.name = 'お名前を入力してください。';
  else if (fields.name.length > LIMITS.name) errors.name = `${LIMITS.name}文字以内で入力してください。`;

  if (!fields.email) errors.email = 'メールアドレスを入力してください。';
  else if (fields.email.length > LIMITS.email || !EMAIL_RE.test(fields.email))
    errors.email = 'メールアドレスの形式をご確認ください。';

  if (fields.phone && !PHONE_RE.test(fields.phone)) errors.phone = '電話番号の形式をご確認ください。';

  if (!fields.message) errors.message = 'お問い合わせ内容を入力してください。';
  else if (fields.message.length > LIMITS.message)
    errors.message = `${LIMITS.message}文字以内で入力してください。`;

  return { fields, errors };
}

// Cloudflare 公式のテスト用シークレット（常に成功）。ローカル確認用で、本番では使わない
const TEST_SECRET = '1x0000000000000000000000000000000AA';

async function verifyTurnstile(token: string, secret: string, ip: string | null) {
  if (!token || !secret) return false;
  // テスト用キーで発行されるダミートークンは、外部へ問い合わせずに通す
  if (secret === TEST_SECRET && token === 'XXXX.DUMMY.TOKEN.XXXX') return true;
  const body = new FormData();
  body.append('secret', secret);
  body.append('response', token);
  if (ip) body.append('remoteip', ip);
  try {
    const res = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body });
    if (!res.ok) return false;
    const data = (await res.json()) as { success: boolean };
    return data.success === true;
  } catch (err) {
    console.error('contact: turnstile verify failed', String(err));
    return false;
  }
}

function buildText(f: Fields, meta: { ip: string | null; ua: string | null }) {
  return [
    'kaios.studio のお問い合わせフォームから送信がありました。',
    '',
    `お名前: ${f.name}`,
    `メールアドレス: ${f.email}`,
    `電話番号: ${f.phone || '（未入力）'}`,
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

async function handleContact(request: Request, env: Env) {
  if (request.method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);

  // 他サイトからの送信を拒否する
  const origin = request.headers.get('origin');
  if (origin && new URL(origin).host !== new URL(request.url).host) {
    return json({ ok: false, error: 'forbidden' }, 403);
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
  if (Object.keys(errors).length) return json({ ok: false, error: 'invalid', fields: errors }, 422);

  const ip = request.headers.get('cf-connecting-ip');
  const human = await verifyTurnstile(oneLine(form.get('cf-turnstile-response')), env.TURNSTILE_SECRET, ip);
  if (!human) return json({ ok: false, error: 'turnstile' }, 400);

  try {
    await env.EMAIL.send({
      from: { email: env.CONTACT_FROM || 'contact@kaios.studio', name: "Kaio's studio" },
      to: env.CONTACT_TO,
      replyTo: { email: fields.email, name: fields.name },
      subject: `【お問い合わせ】${fields.name} 様`,
      text: buildText(fields, { ip, ua: request.headers.get('user-agent') }),
    });
  } catch (err) {
    console.error('contact: send failed', (err as { code?: string }).code, String(err));
    return json({ ok: false, error: 'send_failed' }, 502);
  }

  return json({ ok: true });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === '/api/contact') return handleContact(request, env);
    return env.ASSETS.fetch(request);
  },
} satisfies ExportedHandler<Env>;
