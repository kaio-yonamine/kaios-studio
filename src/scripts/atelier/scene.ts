// アトリエの空間。部屋の中は Blender で作り込み、光と質感を画像に焼き込んだ glTF（public/atelier/interior*.glb）を読み込む。
// 作り方は scripts/atelier-blender/ を参照。単位はメートル。床 y=0、奥の壁 z=-2、左の壁 x=-2.6。机は奥の壁に付けて置く。
//
// 壁に貼る作品の紙・イーゼルの肖像・筆立てのガラスだけは、ここで描く（作品が増えると壁の紙も増えるため）。
import { PALETTE } from './palette';
import { buildExterior, preloadExterior } from './exterior';
import {
  CanvasTexture,
  Color,
  CylinderGeometry,
  DoubleSide,
  Group,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PlaneGeometry,
  SRGBColorSpace,
  Texture,
  TextureLoader,
} from 'three';

/** PC 用と、スマホ用（画像を半分の大きさにしたもの） */
export const INTERIOR_SRC = { full: '/atelier/interior.glb', light: '/atelier/interior-sm.glb' };
/** 読み込みを先に始めておく（オープニングの間に呼ぶ） */
export const preloadInterior = (src: string) => preloadExterior(src);

/** イーゼルに掛けた肖像デッサン */
const PORTRAIT_SRC = '/atelier/portrait.webp';
/** 左の窓から見える外（Blender で窓の位置から描いた写真。水平の画角 110°、縦横 1600×1000） */
const WINDOW_VIEW = { src: '/atelier/window-view.webp', hfov: 110, aspect: 1000 / 1600, eye: [-2.75, 1.65, -0.6] as const };

export { PALETTE };

/** 焼き込んだ部屋の中で、壁の紙やイーゼルの絵に当たっている光の色（画像にかけて部屋になじませる） */
const LIT = new Color(0xe9e6e0);
/** 何も貼っていない紙の色（LIT と同じ光の下の白い紙） */
const SHEET_COLOR = new Color(0xe4e1db);

export interface AtelierScene {
  root: Group;
  /** 壁に貼った作品（userData.href に詳細ページ） */
  pinned: Object3D[];
  /** 外観と室内の読み込みが済んだら解決する */
  ready: Promise<void>;
  /**
   * 外観の描かれ具合（線 0→1、色 0→1）。
   * photo が true のとき、外観の色は写真（連番）が受け持つので、3D の外観には色を入れない。
   */
  setIntro: (draw: number, fill: number, photo?: boolean) => void;
  /** 扉の開き具合（0→1） */
  setDoor: (open: number) => void;
  /** 写真の外観から 3D へ切り替える具合（0: 写真が前、1: 3D だけ）。写真を使わないときは呼ばない */
  setHandoff: (t: number) => void;
  /** 外観（3D）を見せるか。部屋に入ったら隠し、窓の外は写真の板で見せる */
  setOutside: (visible: boolean) => void;
  /** 動かすもの。毎コマ t 秒で呼ぶ */
  update: (t: number) => void;
  dispose: () => void;
}

export interface PinnedWork {
  cover: string;
  href: string;
}

/** 壁に貼る紙の大きさ */
const SHEET = { w: 0.36, h: 0.5 };
const COLS = 4;
const GAP_X = 0.48;
const GAP_Y = 0.6;
const ROW0_Y = 1.58;

/** 作品 count 件＋下描き1枚を、机の上の壁に下の段から左右中央揃えで並べる */
export function layoutWorks(count: number) {
  const n = count + 1;
  const slots: { x: number; y: number; rot: number }[] = [];
  for (let i = 0; i < n; i++) {
    const row = Math.floor(i / COLS);
    const inRow = Math.min(COLS, n - row * COLS);
    const col = i % COLS;
    // 手で貼ったように、少しずつ傾きと高さを揃えない
    const jitter = Math.sin(i * 12.9898) * 0.5;
    slots.push({
      x: (col - (inRow - 1) / 2) * GAP_X,
      y: ROW0_Y + row * GAP_Y + jitter * 0.06,
      rot: jitter * 0.05,
    });
  }
  const xs = slots.map((s) => s.x);
  const ys = slots.map((s) => s.y);
  const bounds = {
    x0: Math.min(...xs) - SHEET.w / 2,
    x1: Math.max(...xs) + SHEET.w / 2,
    y0: Math.min(...ys) - SHEET.h / 2,
    y1: Math.max(...ys) + SHEET.h / 2,
  };
  return Object.assign(slots, { bounds });
}

export function buildAtelier(opts: {
  title: string;
  works: PinnedWork[];
  exteriorSrc: string;
  interiorSrc: string;
}): AtelierScene {
  const root = new Group();
  const disposables: { dispose: () => void }[] = [];
  const track = <T extends { dispose: () => void }>(o: T) => {
    disposables.push(o);
    return o;
  };
  const place = (o: Object3D, x: number, y: number, z: number, parent: Object3D = root) => {
    o.position.set(x, y, z);
    parent.add(o);
    return o;
  };
  const interior = new Group();
  interior.visible = false;
  root.add(interior);

  // ---- 部屋（焼き込んだ glTF） ----
  const interiorReady = preloadInterior(opts.interiorSrc)
    .then((gltf) => {
      gltf.scene.traverse((o) => {
        const m = o as Mesh;
        if (!m.isMesh) return;
        const src = m.material as MeshBasicMaterial & { map: Texture | null };
        // 光は画像に入っているので、照明の計算はしない
        m.material = track(new MeshBasicMaterial({ map: src.map, fog: false }));
        if (src.map) track(src.map);
        src.dispose();
        track(m.geometry);
      });
      interior.add(gltf.scene);
    })
    .catch((err) => {
      console.warn('[atelier] interior failed to load', err);
    });

  const img = (map: Texture, transparent = false) =>
    track(new MeshBasicMaterial({ map, color: LIT, transparent, fog: false }));

  // ---- 壁に貼った作品（Works） ----
  // src/data/works.ts の作品が1件ずつ、紙に貼った画面写真として壁に並ぶ（作品が増えると壁の紙も増える）。
  // 最後に、まだ何も描いていない下描きの紙を1枚貼っておく（次につくるもの）。
  const loader = new TextureLoader();
  const works = new Group();
  const pinned: Object3D[] = [];
  const sheetMat = track(new MeshBasicMaterial({ color: SHEET_COLOR, fog: false }));
  const sheetGeo = track(new PlaneGeometry(SHEET.w, SHEET.h));
  const tapeGeo = track(new PlaneGeometry(0.09, 0.028));
  const tapeMats = [PALETTE.tapeSage, PALETTE.tapeTerra].map((c) =>
    track(new MeshBasicMaterial({ color: new Color(c).multiply(LIT), transparent: true, opacity: 0.92, fog: false })),
  );
  // 紙の下にうっすら落ちる影（壁から少し浮いて貼られて見えるように）
  const shadowTex = track(makeShadowTexture());
  const shadowMat = track(new MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false, fog: false }));
  const shadowGeo = track(new PlaneGeometry(SHEET.w * 1.18, SHEET.h * 1.14));
  layoutWorks(opts.works.length).forEach((slot, i) => {
    const work = opts.works[i];
    const g = new Group();
    const sh = new Mesh(shadowGeo, shadowMat);
    sh.position.set(0.006, -0.012, -0.0008);
    g.add(sh);
    g.add(new Mesh(sheetGeo, sheetMat));
    if (work) {
      const tex = loader.load(work.cover);
      tex.colorSpace = SRGBColorSpace;
      tex.anisotropy = 8;
      disposables.push(tex);
      // 画面写真は紙に余白を残して貼る（縦横比 390:664）
      const ih = SHEET.h * 0.84;
      const iw = (ih * 390) / 664;
      const im = new Mesh(track(new PlaneGeometry(iw, ih)), img(tex));
      im.position.set(0, SHEET.h * 0.02, 0.0005);
      g.add(im);
      g.userData.href = work.href;
      pinned.push(g);
    } else {
      const sk = track(makeSketchTexture());
      const im = new Mesh(track(new PlaneGeometry(SHEET.w * 0.86, SHEET.h * 0.86)), img(sk, true));
      im.position.z = 0.0005;
      g.add(im);
    }
    // マスキングテープ
    const tape = new Mesh(tapeGeo, tapeMats[i % 2]);
    tape.position.set(0, SHEET.h / 2 - 0.005, 0.001);
    tape.rotation.z = 0.08;
    g.add(tape);
    g.rotation.z = slot.rot;
    place(g, slot.x, slot.y, -1.99, works);
  });
  interior.add(works);

  // ---- イーゼルの肖像（About）。イーゼルとキャンバスは焼き込み済み ----
  {
    const easel = new Group();
    const port = loader.load(PORTRAIT_SRC);
    port.colorSpace = SRGBColorSpace;
    port.anisotropy = 8;
    disposables.push(port);
    const face = new Mesh(track(new PlaneGeometry(0.72, 0.9)), img(port));
    face.position.set(0, 1.252, 0.0635);
    face.rotation.x = -0.06;
    easel.add(face);
    easel.rotation.y = -0.55;
    place(easel, 1.75, 0, -0.55, interior);
  }

  // ---- 筆立てのガラス（筆は焼き込み済み） ----
  {
    const glass = new Mesh(
      track(new CylinderGeometry(0.055, 0.05, 0.13, 32, 1, true)),
      track(new MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.16, side: DoubleSide, depthWrite: false, fog: false })),
    );
    place(glass, 0.52, 0.825, -1.7, interior);
  }

  // ---- 窓の外 ----
  // 窓の位置から外を写した写真を、窓の外 D m に立てた板に貼る（写真の画角と同じ大きさにすると、窓からの見え方が合う）
  {
    const D = 6;
    const w = 2 * D * Math.tan(((WINDOW_VIEW.hfov / 2) * Math.PI) / 180);
    const h = w * WINDOW_VIEW.aspect;
    const tex = loader.load(WINDOW_VIEW.src);
    tex.colorSpace = SRGBColorSpace;
    disposables.push(tex);
    const view = new Mesh(track(new PlaneGeometry(w, h)), track(new MeshBasicMaterial({ map: tex, fog: false })));
    // 板は +x（部屋の側）を向ける
    view.rotation.y = Math.PI / 2;
    place(view, WINDOW_VIEW.eye[0] - D, WINDOW_VIEW.eye[1], WINDOW_VIEW.eye[2], interior);
  }

  // ---- 外観 ----
  const exterior = buildExterior({ src: opts.exteriorSrc });
  root.add(exterior.group);
  disposables.push(exterior);

  let fillNow = 0;
  let photoNow = false;
  let handoff = 0;
  const applyExterior = (draw: number) => {
    // 写真で見せている間は 3D の外観に色を入れず、線だけを描く。
    // 写真から 3D へ切り替わりはじめたら、外観は色の面だけにする（扉の枠などが線画で見えないように）
    if (photoNow) {
      exterior.setIntro(draw, handoff > 0 ? 1 : 0);
      exterior.setLines(handoff <= 0);
    } else {
      exterior.setIntro(draw, fillNow);
      exterior.setLines(true);
    }
  };
  let drawNow = 0;

  return {
    root,
    pinned,
    ready: Promise.all([exterior.ready, interiorReady]).then(() => undefined),
    setIntro(draw: number, fill: number, photo = false) {
      drawNow = draw;
      fillNow = fill;
      photoNow = photo;
      applyExterior(draw);
      // 外観の色が入りきるまでは、透けて中が見えないよう部屋を隠す
      interior.visible = fill >= 1;
    },
    setDoor: exterior.setDoor,
    setHandoff(t: number) {
      if (t === handoff) return;
      const crossed = (t > 0) !== (handoff > 0);
      handoff = t;
      if (crossed) applyExterior(drawNow);
    },
    setOutside(visible: boolean) {
      exterior.group.visible = visible;
    },
    update() {},
    dispose() {
      for (const d of disposables) d.dispose();
    },
  };
}

// ---- 紙に描くもの（Canvas 2D でテクスチャを作る） ----

function canvasTex(w: number, h: number, draw: (c: CanvasRenderingContext2D) => void) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d')!;
  draw(ctx);
  const t = new CanvasTexture(c);
  t.colorSpace = SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

function makeSketchTexture() {
  return canvasTex(256, 360, (ctx) => {
    ctx.strokeStyle = 'rgba(30,30,30,0.45)';
    ctx.lineWidth = 2;
    ctx.lineCap = 'round';
    const r = Math.random;
    for (let i = 0; i < 9; i++) {
      ctx.beginPath();
      const y = 60 + i * 28 + r() * 6;
      ctx.moveTo(40 + r() * 10, y);
      ctx.quadraticCurveTo(128, y + (r() - 0.5) * 16, 200 + r() * 20, y + (r() - 0.5) * 6);
      ctx.stroke();
    }
    ctx.strokeRect(40, 40, 176, 120);
  });
}

/** 紙の下に落ちる、ぼかした影 */
function makeShadowTexture() {
  return canvasTex(128, 160, (ctx) => {
    ctx.filter = 'blur(6px)';
    ctx.fillStyle = 'rgba(60,50,40,0.22)';
    ctx.fillRect(10, 10, 108, 140);
  });
}
