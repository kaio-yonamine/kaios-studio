// 再読み込みや、別のページから戻ったときに、3D の準備が済むまで見せておく「直前の画面」の写真。
// ページを離れる瞬間に撮って sessionStorage（そのタブだけ）に置き、次に開いたとき Atelier.astro の先頭のスクリプトが最初のコマから見せる。

/** Atelier.astro の is:inline スクリプトと揃える */
export const SNAPSHOT_KEY = 'atelier-snapshot';

export interface Snapshot {
  /** 撮った場所（ATELIER_STOPS の番号） */
  stop: number;
  /** キャンバスの見た目の大きさ（CSS px） */
  w: number;
  h: number;
  /** イーゼルに掛かっていた絵。写真と 3D が入れ替わるときに別の絵にならないよう、同じものを掛ける */
  portrait: string;
  image: string;
}

/** 写真の長い辺の上限（px）。sessionStorage に収まり、撮るのに時間がかからない大きさにする */
const MAX_SIDE = 1920;

export function saveSnapshot(source: HTMLCanvasElement, info: Omit<Snapshot, 'image'>) {
  try {
    const k = Math.min(1, MAX_SIDE / Math.max(source.width, source.height));
    const copy = document.createElement('canvas');
    copy.width = Math.round(source.width * k);
    copy.height = Math.round(source.height * k);
    copy.getContext('2d')?.drawImage(source, 0, 0, copy.width, copy.height);
    sessionStorage.setItem(SNAPSHOT_KEY, JSON.stringify({ ...info, image: copy.toDataURL('image/jpeg', 0.86) }));
  } catch {
    // 置けないときは、次は白い画面で待つだけなので何もしない
    clearSnapshot();
  }
}

export function clearSnapshot() {
  try {
    sessionStorage.removeItem(SNAPSHOT_KEY);
  } catch {
    // 使えない環境では、もともと何も置かれていない
  }
}
