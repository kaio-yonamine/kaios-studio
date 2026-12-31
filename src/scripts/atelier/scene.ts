// アトリエの空間。部屋の中は Blender で作り込み、光と質感を画像に焼き込んだ glTF（public/atelier/interior*.glb）を読み込む。
// 作り方は scripts/atelier-blender/ を参照。単位はメートル。床 y=0、奥の壁 z=-2、左の壁 x=-2.6。机は奥の壁に付けて置く。
//
// 壁に貼る作品の紙とイーゼルの肖像だけは、ここで描く（作品が増えると壁の紙も自動で増え、段数に応じて収まりを調整する）。

import {
  Color,
  DoubleSide,
  Group,
  Mesh,
  MeshBasicMaterial,
  MultiplyBlending,
  Object3D,
  PlaneGeometry,
  SRGBColorSpace,
  Texture,
  TextureLoader,
  Vector3,
  type Scene,
  type WebGLRenderer,
} from 'three';
import { DEFAULT_SHOT_HEIGHT, DEFAULT_SHOT_WIDTH } from '../../shared/shot';
import { buildExterior, evictCachedGltf, preloadExterior } from './exterior';
import { ROOM } from './config';
import { PALETTE } from './palette';
import { drawAppSketch, makeShadowTexture, makeTapeTexture, sheetGeometry } from './paper';
import { EnvProbe, glassMaterial } from './reflection';
import { buildSunbeam, WINDOW } from './sunbeam';
import { enrich, loadSurface, type SurfaceKind } from './surface';

/** PC 用と、スマホ用（画像を半分の大きさにしたもの） */
export const INTERIOR_SRC = { full: '/atelier/interior.glb', light: '/atelier/interior-sm.glb' } as const;

/** 読み込みを先に始めておく（オープニングの間に呼ぶ） */
export const preloadInterior = (src: string) => preloadExterior(src);

/** イーゼルに掛ける肖像デッサン（public/atelier/portraits/portrait-01〜11.webp、4:5）。ページを開くたびに 1 枚を選んで読み込む（再読み込みでは直前と同じもの） */
const PORTRAIT_COUNT = 11;
const pickPortrait = () =>
  `/atelier/portraits/portrait-${String(1 + Math.floor(Math.random() * PORTRAIT_COUNT)).padStart(2, '0')}.webp`;

/** 左の窓から見える外（Blender で窓の位置から描いた写真。水平の画角 110°、縦横 1600×1000） */
const WINDOW_VIEW = {
  src: '/atelier/window-view.webp',
  hfov: 110,
  aspect: 1000 / 1600,
  eye: [-2.75, 1.65, -0.6] as const,
};

export { PALETTE };

/** 焼き込んだ部屋の中で、壁の紙やイーゼルの絵に当たっている光の色（画像にかけて部屋になじませる） */
const LIT = new Color(0xe9e6e0);
/** 何も貼っていない紙の色（LIT と同じ光の下の白い紙） */
const SHEET_COLOR = new Color(0xe4e1db);

export interface AtelierScene {
  root: Group;
  /** 壁に貼った作品（userData.href に詳細ページ） */
  pinned: Object3D[];
  /** 外観と室内の glTF 読み込みが済んだら解決する */
  ready: Promise<void>;
  /** 壁の作品・肖像・窓の外の画像が届いたら（失敗も含む）解決する */
  picturesReady: Promise<void>;
  /** イーゼルに掛けた絵の URL */
  portrait: string;
  /** 扉の開き具合（0→1） */
  setDoor: (open: number) => void;
  /** 外観を見せるか。部屋に入ったら隠し、窓の外は写真の板で見せる */
  setOutside: (visible: boolean) => void;
  /** 窓の外の写真板を見せるか（外にいる間は隠して描画を省く） */
  setWindowView: (visible: boolean) => void;
  /** 映り込み用に、まわりの景色を写し取る（中身が変わったときだけ）。描く前に毎回呼ぶ */
  updateReflections: (renderer: WebGLRenderer, scene: Scene) => void;
  dispose: () => void;
}

export interface PinnedWork {
  cover: string;
  href: string;
  /** 画面写真の横÷縦（省略時はスマホ縦画面 780/1328。横長の PC アプリ画面なども自動で紙の枠に収める） */
  aspect?: number;
}

/** 壁に貼る紙の基準サイズ */
const SHEET = { w: 0.36, h: 0.5 } as const;
const COLS = 4;
const GAP_X = 0.48;
const GAP_Y = 0.6;
const ROW0_Y = 1.58;

export interface WorkSlot {
  x: number;
  y: number;
  rot: number;
  scale: number;
}

/**
 * 作品 count 件＋下描き1枚を、机の上の壁に下の段から左右中央揃えで並べる。
 * 作品が増えて3段以上になる場合も、机や天井（高さ 3.0m）に干渉しないよう自動で縮小・位置調整する。
 */
export function layoutWorks(count: number) {
  const n = count + 1;
  const rows = Math.ceil(n / COLS);
  // 2段まで（作品7件まで）は等倍。3段以上になったら壁の有効高さ（約1.4m）に収まるよう縮小する
  const scale = rows <= 2 ? 1 : Math.min(1, 1.32 / ((rows - 1) * GAP_Y + SHEET.h * 0.3));
  const gx = GAP_X * scale;
  const gy = GAP_Y * scale;
  const baseY = rows <= 2 ? ROW0_Y : Math.max(1.42, ROW0_Y - (rows - 2) * 0.14);

  const slots: WorkSlot[] = [];
  for (let i = 0; i < n; i++) {
    const row = Math.floor(i / COLS);
    const inRow = Math.min(COLS, n - row * COLS);
    const col = i % COLS;
    // 手で貼ったように、少しずつ傾きと高さを揃えない
    const jitter = Math.sin(i * 12.9898) * 0.5;
    slots.push({
      x: (col - (inRow - 1) / 2) * gx,
      y: baseY + row * gy + jitter * 0.06 * scale,
      rot: jitter * 0.05,
      scale,
    });
  }
  const halfW = (SHEET.w * scale) / 2;
  const halfH = (SHEET.h * scale) / 2;
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const s of slots) {
    if (s.x - halfW < minX) minX = s.x - halfW;
    if (s.x + halfW > maxX) maxX = s.x + halfW;
    if (s.y - halfH < minY) minY = s.y - halfH;
    if (s.y + halfH > maxY) maxY = s.y + halfH;
  }
  const bounds = { x0: minX, x1: maxX, y0: minY, y1: maxY };
  return Object.assign(slots, { bounds });
}

export function buildAtelier(opts: {
  works: PinnedWork[];
  exteriorSrc: string;
  interiorSrc: string;
  light?: boolean;
  /** URL ハッシュ（/#about など）で最初から室内を表示するときは室内テクスチャも即座に読み込む */
  prioritizeRoom?: boolean;
  /** イーゼルに掛ける絵（省略時は選ぶ） */
  portrait?: string;
  /** 非同期テクスチャの読み込み完了時に再描画を要求するコールバック */
  onInvalidate?: () => void;
}): AtelierScene {
  const root = new Group();
  const disposables: { dispose: () => void }[] = [];
  let disposed = false;
  const track = <T extends { dispose: () => void }>(o: T) => {
    disposables.push(o);
    return o;
  };
  const place = (o: Object3D, x: number, y: number, z: number, parent: Object3D = root) => {
    o.position.set(x, y, z);
    parent.add(o);
    return o;
  };

  const anisotropy = opts.light ? 4 : 8;
  const interior = new Group();
  // 部屋は外観の箱の中にあり、外からは扉と左の窓ごしに見える
  root.add(interior);

  // 壁・木・芝に重ねる質感の画像
  const surface = track(loadSurface(() => opts.onInvalidate?.()));

  // 部屋の中の映り込み。中身（部屋・窓の外・作品の画像）が届くたびに写し直す
  const probe = track(
    new EnvProbe(
      new Vector3(0.2, 1.35, 0.3),
      new Vector3(ROOM.x0, 0, ROOM.z0),
      new Vector3(ROOM.x1, ROOM.h, ROOM.z1),
      opts.light ? 128 : 256,
    ),
  );
  let roomReady = false;
  let probeDirty = false;
  const roomChanged = () => {
    probeDirty = true;
    opts.onInvalidate?.();
  };

  // ---- 外観 ----
  const exterior = buildExterior({
    src: opts.exteriorSrc,
    light: opts.light,
    surface,
    onInvalidate: opts.onInvalidate,
  });
  root.add(exterior.group);
  disposables.push(exterior);

  // ---- 部屋（焼き込んだ glTF） ----
  const interiorReady = preloadInterior(opts.interiorSrc)
    .then((gltf) => {
      if (disposed) return;
      gltf.scene.traverse((o) => {
        const m = o as Mesh;
        if (!m.isMesh) return;
        const src = m.material as MeshBasicMaterial & {
          map: Texture | null;
          normalMap?: Texture | null;
          roughnessMap?: Texture | null;
        };
        const normal = src.normalMap ?? null;
        const orm = src.roughnessMap ?? null;
        // 光は画像に入っているので、照明の計算はしない
        const name = `${m.name} ${m.parent?.name ?? ''}`;
        const kind: SurfaceKind = /In_(Shell|Floor|Walls)/.test(name)
          ? 'plaster'
          : /In_(Wainscot|Table|Chair)/.test(name)
            ? 'wood'
            : normal && orm
              ? 'gloss'
              : 'indoor';
        const mat = track(
          enrich(new MeshBasicMaterial({ map: src.map, fog: false }), kind, surface, { env: probe.uniforms, normal, orm }),
        );
        if (/In_Easel/.test(name)) {
          // 画板の裏の脚を真横に近い向きから見ると、奥行きの計算の誤差で手前へ突き抜け、絵の上に点線が出る。
          // 視線に対して急な面ほど奥へずらして防ぐ
          mat.polygonOffset = true;
          mat.polygonOffsetFactor = 1;
        }
        m.material = mat;
        for (const t of [src.map, normal, orm]) {
          if (!t) continue;
          t.anisotropy = anisotropy;
          track(t);
        }
        src.dispose();
        track(m.geometry);
      });
      interior.add(gltf.scene);
      roomReady = true;
      roomChanged();
    })
    .catch((err) => {
      console.warn('[atelier] interior failed to load', err);
    });

  // 室内の追加画像（作品カバー・肖像画・窓の外の景色）は、オープニング中は外観 glTF の帯域を妨げないよう外観完了後に読み込む
  const loader = new TextureLoader();
  const deferredLoads: Array<() => void> = [];
  const pictures: Promise<void>[] = [];
  const scheduleTexture = (url: string, apply: (tex: Texture) => void) => {
    let settle = () => {};
    pictures.push(new Promise((r) => (settle = r)));
    const start = () => {
      if (disposed) return;
      const tex = loader.load(
        url,
        () => {
          settle();
          if (disposed) {
            tex.dispose();
            return;
          }
          roomChanged();
        },
        undefined,
        settle,
      );
      tex.colorSpace = SRGBColorSpace;
      tex.anisotropy = anisotropy;
      disposables.push(tex);
      apply(tex);
    };
    if (opts.prioritizeRoom) start();
    else deferredLoads.push(start);
  };

  if (!opts.prioritizeRoom) {
    exterior.ready.then(() => {
      if (disposed) return;
      for (const fn of deferredLoads) fn();
      deferredLoads.length = 0;
    });
  }

  // ---- 壁に貼った作品（Works） ----
  // src/data/works.ts の作品が1件ずつ、紙に貼った画面写真として壁に並ぶ（作品が増えると壁の紙も増える）。
  // 最後に、まだ何も描いていない下描きの紙を1枚貼っておく（次につくるもの）。
  const worksGroup = new Group();
  const pinned: Object3D[] = [];
  const sheetMat = track(
    enrich(new MeshBasicMaterial({ color: SHEET_COLOR, vertexColors: true, fog: false }), 'paper', surface),
  );
  const sheetGeo = track(sheetGeometry(SHEET, SHEET.w, SHEET.h));
  const tapeGeo = track(new PlaneGeometry(0.1, 0.03));
  const tapeTex = track(makeTapeTexture());
  const tapeMats = [PALETTE.tapeSage, PALETTE.tapeTerra].map((c) =>
    track(new MeshBasicMaterial({ map: tapeTex, color: new Color(c).multiply(LIT), transparent: true, fog: false })),
  );
  // 紙の下にうっすら落ちる影（下の角が壁から少し浮いて見えるように、下ほど濃い）
  const shadowTex = track(makeShadowTexture());
  const shadowMat = track(new MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false, fog: false }));
  const shadowGeo = track(new PlaneGeometry(SHEET.w * 1.3, SHEET.h * 1.22));
  const defaultAspect = DEFAULT_SHOT_WIDTH / DEFAULT_SHOT_HEIGHT;

  layoutWorks(opts.works.length).forEach((slot, i) => {
    const work = opts.works[i];
    const g = new Group();
    const sh = new Mesh(shadowGeo, shadowMat);
    sh.position.set(0.008, -0.012, -0.0008);
    g.add(sh);
    g.add(new Mesh(sheetGeo, sheetMat));

    if (work) {
      // 縦長（スマホ）でも横長（PC・タブレット）でも紙の内側余白にきれいに収める
      const aspect = work.aspect && work.aspect > 0 ? work.aspect : defaultAspect;
      // 画面写真は紙に余白を残して貼る（既定はスマホ画面の縦横比 390:664）
      const maxW = SHEET.w * 0.82;
      const maxH = SHEET.h * 0.84;
      const ih = maxW / maxH > aspect ? maxH : maxW / aspect;
      const iw = ih * aspect;
      const mat = track(
        enrich(new MeshBasicMaterial({ color: SHEET_COLOR, vertexColors: true, fog: false }), 'paper', surface),
      );
      const im = new Mesh(track(sheetGeometry(SHEET, iw, ih, SHEET.h * 0.02)), mat);
      im.position.z = 0.0006;
      g.add(im);
      scheduleTexture(work.cover, (tex) => {
        mat.map = tex;
        mat.color.copy(LIT);
        mat.needsUpdate = true;
      });
      g.userData.href = work.href;
      pinned.push(g);
    } else {
      const sk = track(drawAppSketch());
      const mat = track(new MeshBasicMaterial({ map: sk, color: LIT, transparent: true, fog: false }));
      const im = new Mesh(track(sheetGeometry(SHEET, SHEET.w * 0.92, SHEET.h * 0.92)), mat);
      im.position.z = 0.0006;
      g.add(im);
    }

    // マスキングテープ
    const tape = new Mesh(tapeGeo, tapeMats[i % 2]);
    tape.position.set(0, SHEET.h / 2 - 0.004, 0.0012);
    tape.rotation.z = 0.08;
    g.add(tape);
    g.rotation.z = slot.rot;
    if (slot.scale !== 1) g.scale.setScalar(slot.scale);
    place(g, slot.x, slot.y, -1.99, worksGroup);
  });
  interior.add(worksGroup);

  const portrait = opts.portrait ?? pickPortrait();
  // ---- イーゼルの肖像（About）。イーゼルとキャンバスは焼き込み済み ----
  {
    const easel = new Group();
    const board = new Group();
    board.position.set(0, 1.25, 0.05);
    board.rotation.x = -0.06;
    // 絵は焼き込んだ画用紙の上に「掛け合わせ」で重ねる。紙の白いところは紙の陰影と凹凸がそのまま見え、鉛筆の線だけが乗る。
    // 絵の画像が届くまでは face を隠しておく（届いたら onInvalidate で描き直す）
    const drawing = track(
      new MeshBasicMaterial({
        color: new Color(1.06, 1.06, 1.06),
        blending: MultiplyBlending,
        transparent: true,
        premultipliedAlpha: true,
        depthWrite: false,
        fog: false,
      }),
    );
    const face = new Mesh(track(new PlaneGeometry(0.64, 0.8)), drawing);
    face.visible = false;
    face.position.set(0, 0.04, 0.014);
    face.renderOrder = 1;
    board.add(face);
    easel.add(board);
    easel.rotation.y = -0.55;
    place(easel, 1.75, 0, -0.55, interior);

    scheduleTexture(portrait, (port) => {
      drawing.map = port;
      drawing.needsUpdate = true;
      face.visible = true;
    });
  }

  // ---- 窓ガラス ----（interior.py の窓の寸法 WY・WZ・WWd・WHt と揃える）
  const windowGlass = new Mesh(track(new PlaneGeometry(WINDOW.w, WINDOW.h)), track(glassMaterial(probe.uniforms, 0.65, 0.6)));
  // 部屋の中からも外からも見える
  windowGlass.material.side = DoubleSide;
  windowGlass.rotation.y = Math.PI / 2;
  windowGlass.position.set(ROOM.x0 - 0.0825, WINDOW.y, WINDOW.z);
  windowGlass.renderOrder = 2;
  interior.add(windowGlass);

  // ---- 窓から差し込む光の筋 ----
  const sunbeam = buildSunbeam(!!opts.light);
  track(sunbeam.geometry);
  track(sunbeam.material);
  interior.add(sunbeam);

  // ---- 窓の外 ----
  // 窓の位置から外を写した写真を、窓の外 D m に立てた板に貼る（写真の画角と同じ大きさにすると、窓からの見え方が合う）
  let windowViewMesh: Mesh;
  {
    const D = 6;
    const w = 2 * D * Math.tan(((WINDOW_VIEW.hfov / 2) * Math.PI) / 180);
    const h = w * WINDOW_VIEW.aspect;
    const mat = track(enrich(new MeshBasicMaterial({ color: 0xdbe7f0, fog: false }), 'window', surface));
    windowViewMesh = new Mesh(track(new PlaneGeometry(w, h)), mat);
    // 板は +x（部屋の側）を向ける
    windowViewMesh.rotation.y = Math.PI / 2;
    windowViewMesh.visible = false;
    place(windowViewMesh, WINDOW_VIEW.eye[0] - D, WINDOW_VIEW.eye[1], WINDOW_VIEW.eye[2], interior);

    scheduleTexture(WINDOW_VIEW.src, (tex) => {
      mat.map = tex;
      mat.color.setHex(0xffffff);
      mat.needsUpdate = true;
    });
  }

  return {
    root,
    pinned,
    ready: Promise.all([exterior.ready, interiorReady]).then(() => undefined),
    picturesReady: Promise.all(pictures).then(() => undefined),
    portrait,
    setDoor: exterior.setDoor,
    setOutside(visible: boolean) {
      if (exterior.group.visible !== visible) exterior.group.visible = visible;
    },
    setWindowView(visible: boolean) {
      if (windowViewMesh.visible !== visible) windowViewMesh.visible = visible;
      exterior.setInside(visible);
    },
    updateReflections(renderer: WebGLRenderer, scene: Scene) {
      exterior.updateReflections(renderer, scene, interior);
      if (!roomReady || !probeDirty) return;
      probeDirty = false;
      // 部屋の中から見た状態（外観は隠し、窓の外の写真を見せる）で写す
      const wasView = windowViewMesh.visible;
      windowViewMesh.visible = true;
      probe.capture(renderer, scene, [exterior.group, windowGlass, sunbeam]);
      windowViewMesh.visible = wasView;
    },
    dispose() {
      disposed = true;
      deferredLoads.length = 0;
      evictCachedGltf(opts.interiorSrc);
      for (const d of disposables) d.dispose();
    },
  };
}
