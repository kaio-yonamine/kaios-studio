// フロントエンド（ContactPanel.astro）と Worker（worker/index.ts）で共有するお問い合わせ入力の定義と検証。
// DOM や Cloudflare 固有 API に依存しない純粋な関数にしておき、項目を増やすときはここだけ編集すれば両方に反映される。

export const CONTACT_LIMITS = {
  name: 100,
  email: 254,
  phone: 30,
  message: 5000,
} as const;

/** 添付写真の制限（元画像のまま送信する前提で、受信側メール制限と回線負荷を考慮した上限） */
export const CONTACT_PHOTO_LIMITS = {
  maxCount: 5,
  maxFileBytes: 5 * 1024 * 1024, // 1枚 5MB
  maxTotalBytes: 10 * 1024 * 1024, // 合計 10MB
  allowedTypes: ['image/jpeg', 'image/png', 'image/webp', 'image/gif'] as readonly string[],
  accept: 'image/jpeg,image/png,image/webp,image/gif',
} as const;

/** multipart/form-data 全体の上限バイト数（写真合計 10MB + 本文・境界データ分の余裕） */
export const CONTACT_MAX_BODY_BYTES = 12 * 1024 * 1024;

export const EMAIL_RE = /^[^\s@<>()",;:]+@[^\s@<>()",;:]+\.[^\s@<>()",;:]+$/;
export const PHONE_RE = /^[0-9+\-() 　]{6,30}$/;

export interface ContactFields {
  name: string;
  email: string;
  phone: string;
  message: string;
}

export type ContactFieldName = keyof ContactFields;
export type ContactErrorKey = ContactFieldName | 'photos';
export type ContactFieldErrors = Partial<Record<ContactErrorKey, string>>;

export const CONTACT_FIELD_NAMES: readonly ContactFieldName[] = ['name', 'email', 'phone', 'message'] as const;

export interface PhotoMeta {
  name: string;
  size: number;
  type: string;
}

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

/** 単一テキストフィールドのエラー文言を返す（問題なければ空文字列） */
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

/** 添付写真の一覧を検証し、エラー文言を返す（問題なければ空文字列） */
export function validateContactPhotos(files: readonly PhotoMeta[]): string {
  if (!files.length) return '';
  if (files.length > CONTACT_PHOTO_LIMITS.maxCount) {
    return `写真は最大${CONTACT_PHOTO_LIMITS.maxCount}枚まで添付できます。`;
  }
  let total = 0;
  for (const f of files) {
    if (!CONTACT_PHOTO_LIMITS.allowedTypes.includes(f.type)) {
      return '写真は JPEG・PNG・WebP・GIF 形式で選択してください。';
    }
    if (f.size <= 0) {
      return '空のファイルは添付できません。';
    }
    if (f.size > CONTACT_PHOTO_LIMITS.maxFileBytes) {
      return '写真は1枚あたり 5MB 以内にしてください。';
    }
    total += f.size;
  }
  if (total > CONTACT_PHOTO_LIMITS.maxTotalBytes) {
    return '写真は合計 10MB 以内にしてください。';
  }
  return '';
}

const MIME_EXT: Record<string, string> = {
  'image/jpeg': 'jpg',
  'image/png': 'png',
  'image/webp': 'webp',
  'image/gif': 'gif',
};

/** 添付ファイル名から危険な文字を落とし、安全な名前に整える */
export function sanitizePhotoFilename(rawName: string, index: number, mime: string): string {
  const ext = MIME_EXT[mime] ?? 'bin';
  const cleaned = oneLine(rawName)
    .replace(/[/\\:*?"<>|]/g, '_')
    .replace(/^\.+/, '')
    .slice(0, 80);
  if (!cleaned) return `photo-${index + 1}.${ext}`;
  return /\.[a-z0-9]{2,5}$/i.test(cleaned) ? cleaned : `${cleaned}.${ext}`;
}

/** バイト数を読みやすい単位（KB / MB）に整形する */
export function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** 全テキストフィールドを正規化して一括検証する */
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
