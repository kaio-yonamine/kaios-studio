// アトリエの空間（手続き生成）。白い紙・白い家具に、黒いインクの輪郭線を引いた「線画の部屋」。
// 単位はメートル。床 y=0、奥の壁 z=-2、左の壁 x=-2.6。机は奥の壁に付けて置く。
import {
  BoxGeometry,
  BufferGeometry,
  CanvasTexture,
  Color,
  ConeGeometry,
  CylinderGeometry,
  EdgesGeometry,
  IcosahedronGeometry,
  Group,
  LineBasicMaterial,
  LineSegments,
  Material,
  Mesh,
  MeshBasicMaterial,
  MeshLambertMaterial,
  Object3D,
  PlaneGeometry,
  SRGBColorSpace,
  TextureLoader,
} from 'three';

/** イーゼルに掛けた肖像デッサン */
const PORTRAIT_SRC = '/atelier/portrait.webp';

/** 部屋の色 */
export const PALETTE = {
  white: 0xfbfaf7,
  wall: 0xf8f7f4,
  sageWall: 0xd3d9cb,
  wood: 0xe6cfab,
  floor: 0xe3d0b4,
  sage: 0x93a389,
  sageDeep: 0x6f8466,
  terracotta: 0xc2714f,
  rug: 0xf0ebe2,
  tapeSage: 0xbcc7b2,
  tapeTerra: 0xe0b19b,
  /** 背景と霧（index.ts と Atelier.astro の背景もこの色） */
  background: 0xf5f2ed,
};

export const PAPER = { x: 0, y: 0.782, z: -1.25, w: 0.62, d: 0.44 };

const INK = 0x161616;

export interface AtelierScene {
  root: Group;
  /** 壁に貼った作品（userData.href に詳細ページ） */
  pinned: Object3D[];
  /** 紙に書いたタイトルの濃さ（0→1） */
  setTitle: (v: number) => void;
  /** 動かすもの（紙のめくれ等）。毎コマ t 秒で呼ぶ */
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

export function buildAtelier(opts: { shadows: boolean; title: string; works: PinnedWork[]; portrait: boolean }): AtelierScene {
  const root = new Group();
  const disposables: { dispose: () => void }[] = [];
  const track = <T extends { dispose: () => void }>(o: T) => {
    disposables.push(o);
    return o;
  };

  const lineMat = track(new LineBasicMaterial({ color: INK, transparent: true, opacity: 0.85 }));
  const lineSoft = track(new LineBasicMaterial({ color: INK, transparent: true, opacity: 0.35 }));
  // 輪郭線が面に埋もれて点線にならないよう、面を少し奥へずらして描く
  const mat = (hex: number) =>
    track(new MeshLambertMaterial({ color: new Color(hex), polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }));
  // 北欧風の配色: 明るい木と白を基調に、くすんだグリーンとテラコッタを家具や小物に少しだけ
  const white = mat(PALETTE.white);
  const paperMat = mat(0xffffff);
  const wood = mat(PALETTE.wood);
  const wall = mat(PALETTE.wall);
  const accentWall = mat(PALETTE.sageWall);
  const floor = mat(PALETTE.floor);
  const dark = mat(0x1f1f1f);
  const grey = mat(0xbdbab4);
  const sage = mat(PALETTE.sage);
  const sageDeep = mat(PALETTE.sageDeep);
  const terracotta = mat(PALETTE.terracotta);
  const rugMat = mat(PALETTE.rug);
  const tapeSage = mat(PALETTE.tapeSage);
  const tapeTerra = mat(PALETTE.tapeTerra);

  /** 面と輪郭線をひとまとめに置く */
  function solid(geo: BufferGeometry, m: Material, opts2: { edges?: 'ink' | 'soft' | false; angle?: number } = {}) {
    track(geo);
    const g = new Group();
    const mesh = new Mesh(geo, m);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    g.add(mesh);
    const e = opts2.edges ?? 'ink';
    if (e) {
      const eg = track(new EdgesGeometry(geo, opts2.angle ?? 25));
      g.add(new LineSegments(eg, e === 'ink' ? lineMat : lineSoft));
    }
    return g;
  }
  const place = (o: Object3D, x: number, y: number, z: number, parent: Object3D = root) => {
    o.position.set(x, y, z);
    parent.add(o);
    return o;
  };

  // ---- 部屋 ----
  const floorMesh = new Mesh(track(new PlaneGeometry(9, 9)), floor);
  floorMesh.rotation.x = -Math.PI / 2;
  floorMesh.receiveShadow = true;
  root.add(floorMesh);
  const back = new Mesh(track(new PlaneGeometry(9, 4)), wall);
  back.position.set(0, 2, -2);
  back.receiveShadow = true;
  root.add(back);
  const left = new Mesh(track(new PlaneGeometry(9, 4)), accentWall);
  left.rotation.y = Math.PI / 2;
  left.position.set(-2.6, 2, 0);
  left.receiveShadow = true;
  root.add(left);
  // 幅木
  place(solid(new BoxGeometry(9, 0.08, 0.015), white), 0, 0.04, -1.99);
  place(solid(new BoxGeometry(0.015, 0.08, 9), white), -2.59, 0.04, 0);

  // 窓（左の壁）
  {
    const win = new Group();
    const frame = solid(new BoxGeometry(0.04, 1.3, 1.1), white);
    win.add(frame);
    const glass = new Mesh(track(new PlaneGeometry(1.02, 1.22)), track(new MeshBasicMaterial({ color: 0xffffff })));
    glass.rotation.y = Math.PI / 2;
    glass.position.x = 0.025;
    win.add(glass);
    const bar1 = solid(new BoxGeometry(0.05, 1.22, 0.025), white);
    bar1.position.x = 0.02;
    win.add(bar1);
    const bar2 = solid(new BoxGeometry(0.05, 0.025, 1.02), white);
    bar2.position.x = 0.02;
    win.add(bar2);
    place(win, -2.58, 1.65, -0.6);
  }

  // ---- 机 ----
  const desk = new Group();
  desk.add(place(solid(new BoxGeometry(1.7, 0.045, 0.82), wood), 0, 0.7375, 0, desk));
  for (const [x, z] of [
    [-0.8, -0.36],
    [0.8, -0.36],
    [-0.8, 0.36],
    [0.8, 0.36],
  ])
    place(solid(new BoxGeometry(0.045, 0.715, 0.045), wood), x, 0.3575, z, desk);
  place(solid(new BoxGeometry(1.6, 0.06, 0.02), wood), 0, 0.68, 0.36, desk);
  place(desk, 0, 0, -1.55);

  // ---- 机の上 ----
  // 大きな紙（最初の画面はこの紙を真上から見る。オープニングの白い紙がそのまま机の上の紙になる）
  const titleTex = makeTitleTexture(opts.title, opts.portrait);
  disposables.push(titleTex);
  // 紙の表は光の当たり方に依らず真っ白にする（オープニングの白い画面と色の段差を出さない）
  const paperTop = track(new MeshBasicMaterial({ color: 0xffffff }));
  const paper = new Mesh(track(new BoxGeometry(PAPER.w, 0.002, PAPER.d)), [
    paperMat,
    paperMat,
    paperTop,
    paperMat,
    paperMat,
    paperMat,
  ]);
  paper.receiveShadow = true;
  paper.position.set(PAPER.x, PAPER.y - 0.001, PAPER.z);
  root.add(paper);
  // 紙に書いたタイトル（インクが染みるように現れる）
  const titleMat = track(new MeshBasicMaterial({ map: titleTex, transparent: true, opacity: 0, depthWrite: false }));
  const titleMesh = new Mesh(track(new PlaneGeometry(PAPER.w, PAPER.d)), titleMat);
  titleMesh.rotation.x = -Math.PI / 2;
  titleMesh.position.set(PAPER.x, PAPER.y + 0.0005, PAPER.z);
  root.add(titleMesh);
  {
    const eg = track(new EdgesGeometry(paper.geometry));
    const l = new LineSegments(eg, lineSoft);
    l.position.copy(paper.position);
    root.add(l);
  }
  // 紙の束
  for (let i = 0; i < 5; i++) {
    const s = solid(new BoxGeometry(0.3, 0.004, 0.42), paperMat, { edges: i === 4 ? 'ink' : 'soft' });
    s.rotation.y = 0.18 + i * 0.05;
    place(s, -0.56, 0.762 + i * 0.004, -1.48);
  }

  // 筆立て（ガラスの瓶）と筆
  const jar = new Group();
  jar.add(solid(new CylinderGeometry(0.055, 0.05, 0.13, 20, 1, true), white, { angle: 60 }));
  const jarBottom = solid(new CylinderGeometry(0.05, 0.05, 0.006, 20), white, { edges: false });
  jarBottom.position.y = -0.062;
  jar.add(jarBottom);
  const brushes: Group[] = [];
  const brushSpec = [
    { len: 0.3, r: 0.006, tilt: [0.12, 0.05], tip: 'flat' },
    { len: 0.26, r: 0.005, tilt: [-0.1, 0.12], tip: 'round' },
    { len: 0.32, r: 0.0045, tilt: [0.02, -0.14], tip: 'round' },
    { len: 0.22, r: 0.004, tilt: [-0.16, -0.06], tip: 'pencil' },
  ] as const;
  for (const b of brushSpec) {
    const g = new Group();
    const handle = solid(new CylinderGeometry(b.r, b.r * 0.8, b.len, 10), b.tip === 'pencil' ? white : dark, { edges: b.tip === 'pencil' ? 'ink' : false, angle: 70 });
    handle.position.y = b.len / 2;
    g.add(handle);
    const ferrule = solid(new CylinderGeometry(b.r * 1.15, b.r * 1.2, 0.035, 10), grey, { angle: 70 });
    ferrule.position.y = b.len + 0.017;
    g.add(ferrule);
    const tipGeo =
      b.tip === 'flat'
        ? new BoxGeometry(b.r * 3.2, 0.04, b.r * 1.2)
        : new ConeGeometry(b.r * (b.tip === 'pencil' ? 1 : 1.5), b.tip === 'pencil' ? 0.025 : 0.045, 10);
    const tip = solid(tipGeo, b.tip === 'pencil' ? wood : dark, { angle: 70 });
    tip.position.y = b.len + 0.035 + 0.02;
    g.add(tip);
    g.rotation.set(b.tilt[0], 0, b.tilt[1]);
    g.position.y = -0.055;
    jar.add(g);
    brushes.push(g);
  }
  place(jar, 0.52, 0.825, -1.7);

  // インク瓶
  {
    const g = new Group();
    g.add(solid(new BoxGeometry(0.07, 0.06, 0.07), dark, { edges: false }));
    const neck = solid(new CylinderGeometry(0.018, 0.018, 0.025, 14), grey, { angle: 70 });
    neck.position.y = 0.043;
    g.add(neck);
    place(g, 0.38, 0.79, -1.58);
  }
  // 机に置いた筆（紙の右）
  {
    const g = new Group();
    const h = solid(new CylinderGeometry(0.005, 0.004, 0.26, 10), dark, { edges: false });
    h.rotation.z = Math.PI / 2;
    g.add(h);
    const tip = solid(new ConeGeometry(0.008, 0.05, 10), dark, { edges: false });
    tip.rotation.z = Math.PI / 2;
    tip.position.x = 0.155;
    g.add(tip);
    g.rotation.y = -0.5;
    place(g, 0.43, 0.768, -1.18);
  }
  // デスクライト
  {
    const g = new Group();
    g.add(solid(new CylinderGeometry(0.07, 0.08, 0.02, 24), terracotta, { angle: 60 }));
    const arm1 = solid(new CylinderGeometry(0.008, 0.008, 0.42, 8), white, { angle: 80 });
    arm1.position.set(0.06, 0.2, 0);
    arm1.rotation.z = -0.3;
    g.add(arm1);
    const arm2 = solid(new CylinderGeometry(0.008, 0.008, 0.36, 8), white, { angle: 80 });
    arm2.position.set(0.0, 0.48, 0.0);
    arm2.rotation.z = 1.1;
    g.add(arm2);
    const shade = solid(new ConeGeometry(0.075, 0.12, 24, 1, true), terracotta, { angle: 60 });
    shade.position.set(-0.17, 0.52, 0);
    shade.rotation.z = 0.5;
    g.add(shade);
    place(g, -0.66, 0.76, -1.8);
  }

  // ---- 壁に貼った作品（Works） ----
  // src/data/works.ts の作品が1件ずつ、紙に貼った画面写真として壁に並ぶ（作品が増えると壁の紙も増える）。
  // 最後に、まだ何も描いていない下描きの紙を1枚貼っておく（次につくるもの）。
  const loader = new TextureLoader();
  const works = new Group();
  const pinned: Object3D[] = [];
  const slots = layoutWorks(opts.works.length);
  slots.forEach((slot, i) => {
    const work = opts.works[i];
    const g = new Group();
    const sheet = solid(new BoxGeometry(SHEET.w, SHEET.h, 0.002), paperMat, { edges: 'soft' });
    g.add(sheet);
    if (work) {
      const tex = loader.load(work.cover);
      tex.colorSpace = SRGBColorSpace;
      tex.anisotropy = 4;
      disposables.push(tex);
      // 画面写真は紙に余白を残して貼る（縦横比 390:664）
      const ih = SHEET.h * 0.84;
      const iw = (ih * 390) / 664;
      const img = new Mesh(track(new PlaneGeometry(iw, ih)), track(new MeshBasicMaterial({ map: tex })));
      img.position.set(0, SHEET.h * 0.02, 0.0015);
      g.add(img);
      g.userData.href = work.href;
      pinned.push(g);
    } else {
      const sk = makeSketchTexture();
      disposables.push(sk);
      const img = new Mesh(
        track(new PlaneGeometry(SHEET.w * 0.86, SHEET.h * 0.86)),
        track(new MeshBasicMaterial({ map: sk, transparent: true })),
      );
      img.position.z = 0.0015;
      g.add(img);
    }
    // マスキングテープ
    const tape = solid(new BoxGeometry(0.09, 0.028, 0.002), i % 2 ? tapeTerra : tapeSage, { edges: false });
    tape.position.set(0, SHEET.h / 2 - 0.005, 0.002);
    tape.rotation.z = 0.08;
    g.add(tape);
    g.rotation.z = slot.rot;
    place(g, slot.x, slot.y, -1.985, works);
  });
  root.add(works);

  // ---- イーゼル（About） ----
  const easel = new Group();
  {
    const legGeo = () => new BoxGeometry(0.035, 1.85, 0.025);
    const l1 = solid(legGeo(), wood);
    l1.position.set(-0.28, 0.9, 0);
    l1.rotation.z = -0.1;
    easel.add(l1);
    const l2 = solid(legGeo(), wood);
    l2.position.set(0.28, 0.9, 0);
    l2.rotation.z = 0.1;
    easel.add(l2);
    const l3 = solid(new BoxGeometry(0.03, 1.7, 0.025), wood);
    l3.position.set(0, 0.85, -0.32);
    l3.rotation.x = -0.2;
    easel.add(l3);
    const ledge = solid(new BoxGeometry(0.7, 0.025, 0.06), wood);
    ledge.position.set(0, 0.78, 0.04);
    easel.add(ledge);
    // キャンバスは肖像デッサン（縦横比 4:5）に合わせた大きさで、受け台の上に載せる
    const canvasBoard = solid(new BoxGeometry(0.74, 0.92, 0.025), white);
    canvasBoard.position.set(0, 1.252, 0.05);
    canvasBoard.rotation.x = -0.06;
    easel.add(canvasBoard);
    const port = new TextureLoader().load(PORTRAIT_SRC);
    port.colorSpace = SRGBColorSpace;
    port.anisotropy = 4;
    disposables.push(port);
    const face = new Mesh(track(new PlaneGeometry(0.72, 0.9)), track(new MeshBasicMaterial({ map: port })));
    face.position.set(0, 1.252, 0.064);
    face.rotation.x = -0.06;
    easel.add(face);
  }
  easel.rotation.y = -0.55;
  place(easel, 1.75, 0, -0.55);

  // ---- ラグ（机と椅子の下） ----
  {
    const rug = solid(new BoxGeometry(1.9, 0.008, 1.35), rugMat, { edges: 'soft' });
    place(rug, 0.05, 0.004, -0.95);
    // テラコッタの細い縁取り
    for (const z of [-0.5, 0.5]) place(solid(new BoxGeometry(1.7, 0.009, 0.035), terracotta, { edges: false }), 0.05, 0.005, -0.95 + z * 1.15);
  }

  // ---- 観葉植物（窓辺の角） ----
  {
    const g = new Group();
    const pot = solid(new CylinderGeometry(0.15, 0.115, 0.3, 20), terracotta, { angle: 60 });
    pot.position.y = 0.15;
    g.add(pot);
    const soil = solid(new CylinderGeometry(0.14, 0.14, 0.01, 20), dark, { edges: false });
    soil.position.y = 0.29;
    g.add(soil);
    const leaf = new IcosahedronGeometry(0.11, 0);
    track(leaf);
    const leaves: [number, number, number, number, number][] = [
      [0, 0.55, 0, 1.1, 0],
      [0.1, 0.72, 0.05, 0.9, 1],
      [-0.12, 0.68, -0.04, 0.95, 0],
      [0.04, 0.9, -0.06, 0.8, 1],
      [-0.06, 0.48, 0.1, 0.8, 1],
      [0.14, 0.5, -0.08, 0.75, 0],
    ];
    for (const [x, y, z, sc, m] of leaves) {
      const l = solid(leaf.clone(), m ? sageDeep : sage, { angle: 20 });
      l.scale.set(sc, sc * 1.35, sc);
      l.position.set(x, y, z);
      l.rotation.set(x * 3, y * 4, z * 5);
      g.add(l);
    }
    const stem = solid(new CylinderGeometry(0.008, 0.01, 0.45, 6), sageDeep, { edges: false });
    stem.position.y = 0.5;
    g.add(stem);
    place(g, -2.25, 0, -1.65);
  }

  // ---- 椅子 ----
  {
    const g = new Group();
    g.add(place(solid(new BoxGeometry(0.42, 0.035, 0.4), sage), 0, 0.46, 0, g));
    for (const [x, z] of [
      [-0.18, -0.17],
      [0.18, -0.17],
      [-0.18, 0.17],
      [0.18, 0.17],
    ])
      place(solid(new BoxGeometry(0.03, 0.46, 0.03), sage), x, 0.23, z, g);
    place(solid(new BoxGeometry(0.42, 0.34, 0.025), sage), 0, 0.8, 0.19, g);
    place(solid(new BoxGeometry(0.03, 0.36, 0.03), sage), -0.18, 0.63, 0.19, g);
    place(solid(new BoxGeometry(0.03, 0.36, 0.03), sage), 0.18, 0.63, 0.19, g);
    g.rotation.y = 0.25;
    place(g, -0.15, 0, -0.75);
  }

  // ---- 棚と封筒（Contact） ----
  const shelf = new Group();
  {
    place(solid(new BoxGeometry(0.42, 0.9, 0.32), wood), 0, 0.45, 0, shelf);
    for (const y of [0.3, 0.6]) place(solid(new BoxGeometry(0.4, 0.015, 0.3), wood), 0, y, 0.005, shelf);
    // 封筒
    const env = solid(new BoxGeometry(0.24, 0.004, 0.16), paperMat);
    env.rotation.y = 0.2;
    place(env, 0, 0.905, 0.02, shelf);
    const flap = makeEnvelopeTexture();
    disposables.push(flap);
    const f = new Mesh(track(new PlaneGeometry(0.24, 0.16)), track(new MeshBasicMaterial({ map: flap, transparent: true })));
    f.rotation.set(-Math.PI / 2, 0, 0.2);
    f.position.set(0, 0.9075, 0.02);
    shelf.add(f);
    // 本
    for (let i = 0; i < 6; i++) {
      const b = solid(new BoxGeometry(0.03 + (i % 3) * 0.006, 0.2 + (i % 2) * 0.04, 0.2), [white, terracotta, sage, dark, white, sageDeep][i], { edges: i === 3 ? false : 'ink' });
      place(b, -0.15 + i * 0.045, 0.42 + (0.2 + (i % 2) * 0.04) / 2 - 0.1, 0, shelf);
    }
  }
  shelf.rotation.y = Math.PI / 2;
  place(shelf, -2.38, 0, 0.55);

  let lastT = 0;
  return {
    root,
    pinned,
    setTitle(v: number) {
      titleMat.opacity = v;
      titleMesh.visible = v > 0;
    },
    update(t: number) {
      // 筆立ての筆が、空気でごくわずかに揺れる
      const dt = t - lastT;
      lastT = t;
      void dt;
      brushes.forEach((b, i) => {
        b.rotation.x = brushSpec[i].tilt[0] + Math.sin(t * 0.9 + i * 1.7) * 0.004;
      });
    },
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

function makeTitleTexture(title: string, portrait: boolean) {
  return canvasTex(2048, 1453, (ctx) => {
    ctx.fillStyle = '#111';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    if (portrait) {
      // 縦長の画面では紙の中央の細い範囲しか見えないので、2行に分けて書く
      const words = title.split(' ');
      ctx.font = "150px 'Kaushan Script', 'Brush Script MT', cursive";
      ctx.fillText(words[0], 1024, 640);
      ctx.fillText(words.slice(1).join(' '), 1024, 820);
    } else {
      ctx.font = "260px 'Kaushan Script', 'Brush Script MT', cursive";
      ctx.fillText(title, 1024, 726);
    }
  });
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

function makeEnvelopeTexture() {
  return canvasTex(480, 320, (ctx) => {
    ctx.strokeStyle = 'rgba(20,20,20,0.7)';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(4, 4);
    ctx.lineTo(240, 170);
    ctx.lineTo(476, 4);
    ctx.stroke();
  });
}
