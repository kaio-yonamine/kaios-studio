// フロントエンド（ContactPanel.astro）と Worker（worker/index.ts）で共有するお問い合わせ入力の定義と検証。
// DOM や Cloudflare 固有 API に依存しない純粋な関数にしておき、項目を増やすときはここだけ編集すれば両方に反映される。

export const CONTACT_LIMITS = {
  name: 100,
  email: 254,
  phone: 30,
  message: 5000,
} as const;

/** multipart/form-data 全体の上限バイト数（過大なリクエストによるメモリ消費を防ぐ） */
export const CONTACT_MAX_BODY_BYTES = 64 * 1024;

export const EMAIL_RE = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[^\s@<>()",;:]+$/;
export const PHONE_RE = /^[0-9+\-() 　]{6,30}$/;

export interface ContactFields {
  name: string;
  email: string;
  phone: string;
  message: string;
}

export type ContactFieldName = keyof ContactFields;
export type ContactFieldErrors = Partial<Record<ContactFieldName, string>>;

export const CONTACT_FIELD_NAMES: readonly ContactFieldName[] = ['name', 'email', 'phone', 'message'] as const;

export type ContactApiResponse =
  | { ok: true }
  | {
      ok: false;
      error:
        | 'method_not_allowed'
        | 'forbidden'
        | 'payload_too_large'
        | 'bad_request'
        | 'invalid'
        | 'turnstile'
        | 'send_failed'
        | 'not_found';
      fields?: ContactFieldErrors;
    };

/** 改行や制御文字を落として1行の値にする（メールヘッダー注入の防止も兼ねる） */
export function oneLine(v: unknown): string {
  return String(v ?? '')
    .replace(/[\u0000-\u001f\u007f]+/g, ' ')
    .trim();
}

/** 改行コードを LF に統一し、改行・タブ以外の制御文字を除去する */
export function multiLine(v: unknown): string {
  return String(v ?? '')
    .replace(/\r\n?/g, '\n')
    .replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, '')
    .trim();
}

/** 単一フィールドのエラー文言を返す（問題なければ空文字列） */
export function validateContactField(name: ContactFieldName, rawValue: string): string {
  const v = name === 'message' ? multiLine(rawValue) : oneLine(rawValue);
  switch (name) {
    case 'name':
      if (!v) return 'お名前を入力してください。';
      if (v.length > CONTACT_LIMITS.name) return `${CONTACT_LIMITS.name}文字以内で入力してください。`;
      return '';
    case 'email':
      if (!v) return 'メールアドレスを入力してください。';
      if (v.length > CONTACT_LIMITS.email || !EMAIL_RE.test(v)) return 'メールアドレスの形式をご確認ください。';
      return '';
    case 'phone':
      if (v && !PHONE_RE.test(v)) return '電話番号の形式をご確認ください。';
      return '';
    case 'message':
      if (!v) return 'お問い合わせ内容を入力してください。';
      if (v.length > CONTACT_LIMITS.message) return `${CONTACT_LIMITS.message}文字以内で入力してください。`;
      return '';
  }
}

/** 全フィールドを正規化して一括検証する */
export function validateContactValues(raw: Record<ContactFieldName, unknown>): {
  fields: ContactFields;
  errors: ContactFieldErrors;
} {
  const fields: ContactFields = {
    name: oneLine(raw.name),
    email: oneLine(raw.email),
    phone: oneLine(raw.phone),
    message: multiLine(raw.message),
  };
  const errors: ContactFieldErrors = {};
  for (const key of CONTACT_FIELD_NAMES) {
    const err = validateContactField(key, fields[key]);
    if (err) errors[key] = err;
  }
  return { fields, errors };
}
