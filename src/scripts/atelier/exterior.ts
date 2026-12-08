// アトリエの外観（手続き生成）。オープニングの白い紙の上に、まず輪郭線がささっと描かれ（setIntro の draw）、
// 続いて色が入る（fill）。スクロールで扉へ近づくと扉が内側へ開く（setDoor）。
//
// 建物は部屋（scene.ts）を包む箱: 左の壁 x=-2.6、右の壁 x=2.7、奥の壁 z=-2、正面（扉のある面）z=2.6、
// 壁の高さ 3.0m、切妻屋根の棟は奥行き方向。扉は正面の中央（幅 1.0m、高さ 2.15m）。
import {
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  CanvasTexture,
  Color,
  ConeGeometry,
  CylinderGeometry,
  EdgesGeometry,
  ExtrudeGeometry,
  Group,
  IcosahedronGeometry,
  LineSegments,
  Material,
  Mesh,
  MeshBasicMaterial,
  MeshLambertMaterial,
  Object3D,
  PlaneGeometry,
  SRGBColorSpace,
  Shape,
  ShaderMaterial,
} from 'three';
import { PALETTE } from './palette';

export const ROOM = { x0: -2.6, x1: 2.7, z0: -2, z1: 2.6, h: 3.0 };
export const DOOR = { w: 1.0, h: 2.15 };
const WALL_T = 0.12;
const RIDGE_Y = 4.35;

export interface Exterior {
  group: Group;
  /** draw: 輪郭線の描かれ具合（0→1）、fill: 色の入り具合（0→1） */
  setIntro: (draw: number, fill: number) => void;
  /** 扉の開き具合（0→1） */
  setDoor: (open: number) => void;
  dispose: () => void;
}

const lineVert = /* glsl */ `
  attribute float aT;
  varying float vT;
  void main() {
    vT = aT;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;
const lineFrag = /* glsl */ `
  uniform float uDraw;
  uniform vec3 uColor;
  uniform float uOpacity;
  varying float vT;
  void main() {
    if (vT > uDraw) discard;
    gl_FragColor = vec4(uColor, uOpacity);
  }
`;

export function buildExterior(opts: { title: string }): Exterior {
  const group = new Group();
  const disposables: { dispose: () => void }[] = [];
  const track = <T extends { dispose: () => void }>(o: T) => {
    disposables.push(o);
    return o;
  };

  // 輪郭線は「描かれる順番」を頂点ごとに持たせ、uDraw までの部分だけを描く
  const lineMat = track(
    new ShaderMaterial({
      vertexShader: lineVert,
      fragmentShader: lineFrag,
      transparent: true,
      uniforms: { uDraw: { value: 0 }, uColor: { value: new Color(0x161616) }, uOpacity: { value: 0.85 } },
    }),
  );
  const lineSoftMat = track(
    new ShaderMaterial({
      vertexShader: lineVert,
      fragmentShader: lineFrag,
      transparent: true,
      uniforms: { uDraw: lineMat.uniforms.uDraw, uColor: lineMat.uniforms.uColor, uOpacity: { value: 0.3 } },
    }),
  );

  // 面の色は、線が描けたあとで透明から入れる
  const fills: (MeshLambertMaterial | MeshBasicMaterial)[] = [];
  const mat = (hex: number) => {
    const m = track(
      new MeshLambertMaterial({
        color: new Color(hex),
        transparent: true,
        opacity: 0,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
      }),
    );
    fills.push(m);
    return m;
  };
  const cladding = mat(PALETTE.exterior);
  const trim = mat(PALETTE.white);
  const roof = mat(PALETTE.roof);
  const door = mat(PALETTE.sageDeep);
  const wood = mat(PALETTE.wood);
  const glass = mat(PALETTE.glass);
  const ground = mat(PALETTE.ground);
  const stone = mat(PALETTE.stone);
  const terracotta = mat(PALETTE.terracotta);
  const sage = mat(PALETTE.sage);
  const sageDeep = mat(PALETTE.sageDeep);
  const brass = mat(PALETTE.brass);

  // 描く順番に並べた線のまとまり
  const lineObjects: LineSegments[] = [];
  // 線を描いている間、奥に隠れる線まで透けて見えないよう、面の奥行きだけを先に書いておく
  const occluderMat = track(
    new MeshBasicMaterial({ colorWrite: false, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }),
  );
  const occluders: Mesh[] = [];
  function solid(geo: BufferGeometry, m: Material, o: { edges?: 'ink' | 'soft' | false; angle?: number } = {}) {
    track(geo);
    const g = new Group();
    const mesh = new Mesh(geo, m);
    mesh.receiveShadow = false;
    mesh.castShadow = false;
    g.add(mesh);
    const occ = new Mesh(geo, occluderMat);
    occ.renderOrder = -1;
    occ.visible = false;
    occluders.push(occ);
    g.add(occ);
    const e = o.edges ?? 'ink';
    if (e) {
      const eg = track(new EdgesGeometry(geo, o.angle ?? 25));
      const l = new LineSegments(eg, e === 'ink' ? lineMat : lineSoftMat);
      // 自分の線を描きはじめるまでは、奥の線を隠さない
      l.userData.occluder = occ;
      lineObjects.push(l);
      g.add(l);
    }
    return g;
  }
  const place = (o: Object3D, x: number, y: number, z: number, parent: Object3D = group) => {
    o.position.set(x, y, z);
    parent.add(o);
    return o;
  };

  const { x0, x1, z0, z1, h } = ROOM;
  const cx = (x0 + x1) / 2;
  const W = x1 - x0;

  // ---- 地面と小道 ----
  const groundMesh = new Mesh(track(new PlaneGeometry(60, 60)), ground);
  groundMesh.rotation.x = -Math.PI / 2;
  groundMesh.position.y = -0.004;
  group.add(groundMesh);
  for (let i = 0; i < 6; i++) {
    const s = solid(new CylinderGeometry(0.26 - (i % 2) * 0.03, 0.26, 0.03, 16), stone, { edges: 'soft', angle: 60 });
    place(s, cx + Math.sin(i * 2.1) * 0.12, 0.01, z1 + 0.55 + i * 0.62);
  }

  // ---- 壁（外側） ----
  // 左右と奥
  place(solid(new BoxGeometry(WALL_T, h, z1 - z0 + WALL_T * 2), cladding), x0 - 0.01 - WALL_T / 2, h / 2, (z0 + z1) / 2);
  place(solid(new BoxGeometry(WALL_T, h, z1 - z0 + WALL_T * 2), cladding), x1 + WALL_T / 2, h / 2, (z0 + z1) / 2);
  place(solid(new BoxGeometry(W + WALL_T * 2, h, WALL_T), cladding), cx, h / 2, z0 - 0.01 - WALL_T / 2);
  // 正面（扉の穴を残して3枚で組む）
  const zf = z1 + WALL_T / 2;
  const dl = cx - DOOR.w / 2;
  const dr = cx + DOOR.w / 2;
  place(solid(new BoxGeometry(dl - x0 + WALL_T, h, WALL_T), cladding), (x0 - WALL_T + dl) / 2, h / 2, zf);
  place(solid(new BoxGeometry(x1 + WALL_T - dr, h, WALL_T), cladding), (dr + x1 + WALL_T) / 2, h / 2, zf);
  place(solid(new BoxGeometry(DOOR.w, h - DOOR.h, WALL_T), cladding), cx, (h + DOOR.h) / 2, zf);

  // 正面の破風（三角の壁）
  {
    const half = W / 2 + WALL_T;
    const sh = new Shape();
    sh.moveTo(-half, 0);
    sh.lineTo(half, 0);
    sh.lineTo(0, RIDGE_Y - h);
    sh.closePath();
    const geo = new ExtrudeGeometry(sh, { depth: WALL_T, bevelEnabled: false });
    const gable = solid(geo, cladding);
    place(gable, cx, h, z1);
    const back = solid(geo.clone(), cladding);
    place(back, cx, h, z0 - 0.01 - WALL_T);
    // 丸い小窓
    const oculus = solid(new CylinderGeometry(0.24, 0.24, 0.04, 28), trim, { angle: 60 });
    oculus.rotation.x = Math.PI / 2;
    place(oculus, cx, h + 0.55, z1 + WALL_T + 0.01);
    const oglass = solid(new CylinderGeometry(0.19, 0.19, 0.045, 28), glass, { edges: false });
    oglass.rotation.x = Math.PI / 2;
    place(oglass, cx, h + 0.55, z1 + WALL_T + 0.012);
  }

  // 正面の縦張りの板（うすい線）
  {
    const pts: number[] = [];
    const z = z1 + WALL_T + 0.002;
    const xs: number[] = [];
    for (let x = x0 - WALL_T + 0.2; x < x1 + WALL_T - 0.05; x += 0.2) xs.push(x);
    xs.forEach((x) => {
      if (x > dl - 0.08 && x < dr + 0.08) return; // 扉の上は短く
      const top = h + Math.max(0, (RIDGE_Y - h) * (1 - Math.abs(x - cx) / (W / 2 + WALL_T)));
      pts.push(x, 0.02, z, x, top - 0.02, z);
    });
    const g = track(new BufferGeometry());
    g.setAttribute('position', new BufferAttribute(new Float32Array(pts), 3));
    const l = new LineSegments(g, lineSoftMat);
    lineObjects.push(l);
    group.add(l);
  }

  // ---- 屋根 ----
  {
    const half = W / 2 + WALL_T + 0.3;
    const rise = RIDGE_Y - h + 0.1;
    const slope = Math.hypot(half, rise);
    const ang = Math.atan2(rise, half);
    const depth = z1 - z0 + WALL_T * 2 + 0.5;
    for (const side of [-1, 1]) {
      const r = solid(new BoxGeometry(slope, 0.09, depth), roof);
      r.rotation.z = side * -ang;
      place(r, cx + (side * half) / 2, h - 0.05 + rise / 2 + 0.045, (z0 + z1) / 2);
    }
    // 煙突
    place(solid(new BoxGeometry(0.32, 0.9, 0.32), cladding), cx + 1.2, RIDGE_Y - 0.1, z0 + 1.2);
  }

  // ---- 扉と枠 ----
  {
    const fz = z1 + WALL_T + 0.02;
    place(solid(new BoxGeometry(0.09, DOOR.h + 0.09, 0.05), trim), dl - 0.045, DOOR.h / 2, fz);
    place(solid(new BoxGeometry(0.09, DOOR.h + 0.09, 0.05), trim), dr + 0.045, DOOR.h / 2, fz);
    place(solid(new BoxGeometry(DOOR.w + 0.18, 0.09, 0.05), trim), cx, DOOR.h + 0.045, fz);
    // 庇
    const canopy = solid(new BoxGeometry(DOOR.w + 0.6, 0.06, 0.45), roof);
    canopy.rotation.x = 0.18;
    place(canopy, cx, DOOR.h + 0.32, z1 + WALL_T + 0.2);
  }
  const doorPivot = new Group();
  {
    const leaf = new Group();
    const dw = DOOR.w - 0.02;
    place(solid(new BoxGeometry(dw, DOOR.h - 0.01, 0.05), door), dw / 2, DOOR.h / 2, 0, leaf);
    // 鏡板（凹凸の線）
    for (const y of [0.55, 1.45]) {
      place(solid(new BoxGeometry(dw - 0.26, 0.62, 0.012), door, { edges: 'soft' }), dw / 2, y, 0.03, leaf);
    }
    const knob = solid(new CylinderGeometry(0.028, 0.028, 0.05, 14), brass, { angle: 60 });
    knob.rotation.x = Math.PI / 2;
    place(knob, dw - 0.1, 1.02, 0.05, leaf);
    doorPivot.add(leaf);
    place(doorPivot, dl + 0.01, 0.005, z1 + WALL_T / 2);
  }

  // ---- 窓と花台（扉の左右） ----
  for (const side of [-1, 1]) {
    const wx = cx + side * 1.55;
    const wz = z1 + WALL_T + 0.01;
    const wy = 1.55;
    const win = new Group();
    place(solid(new BoxGeometry(0.98, 1.18, 0.04), trim), 0, 0, 0, win);
    place(solid(new BoxGeometry(0.86, 1.06, 0.02), glass, { edges: false }), 0, 0, 0.012, win);
    place(solid(new BoxGeometry(0.035, 1.06, 0.03), trim), 0, 0, 0.02, win);
    place(solid(new BoxGeometry(0.86, 0.035, 0.03), trim), 0, 0.12, 0.02, win);
    // 花台
    place(solid(new BoxGeometry(0.9, 0.16, 0.2), terracotta), 0, -0.68, 0.1, win);
    for (let i = 0; i < 5; i++) {
      const b = solid(new IcosahedronGeometry(0.075, 1), i % 2 ? sage : sageDeep, { angle: 40 });
      b.scale.set(1, 1.2, 1);
      place(b, -0.34 + i * 0.17, -0.55, 0.1, win);
    }
    place(win, wx, wy, wz);
  }

  // ---- 看板（扉の上） ----
  let signMat: MeshBasicMaterial;
  {
    const tex = makeSignTexture(opts.title);
    track(tex);
    const board = solid(new BoxGeometry(1.5, 0.36, 0.04), wood);
    place(board, cx, DOOR.h + 0.68, z1 + WALL_T + 0.03);
    signMat = track(new MeshBasicMaterial({ map: tex, transparent: true, opacity: 0, depthWrite: false }));
    fills.push(signMat);
    const sign = new Mesh(track(new PlaneGeometry(1.44, 0.33)), signMat);
    place(sign, cx, DOOR.h + 0.68, z1 + WALL_T + 0.052);
  }

  // ---- 扉の脇の鉢植え ----
  for (const [x, s] of [
    [cx + 0.85, 1],
    [cx - 0.85, 0.8],
  ] as const) {
    const g = new Group();
    place(solid(new CylinderGeometry(0.17 * s, 0.13 * s, 0.34 * s, 18), terracotta, { angle: 60 }), 0, 0.17 * s, 0, g);
    const leaves: [number, number, number, number][] = [
      [0, 0.55, 0, 1.15],
      [0.11, 0.72, 0.04, 0.9],
      [-0.12, 0.68, -0.03, 0.95],
      [0.03, 0.9, -0.05, 0.8],
    ];
    leaves.forEach(([lx, ly, lz, sc], i) => {
      const l = solid(new IcosahedronGeometry(0.12, 1), i % 2 ? sageDeep : sage, { angle: 40 });
      l.scale.set(sc * s, sc * s * 1.3, sc * s);
      place(l, lx * s, ly * s, lz * s, g);
    });
    place(g, x, 0, z1 + WALL_T + 0.32);
  }

  // ---- 木 ----
  for (const [x, z, s] of [
    [x0 - 1.6, z1 + 1.2, 1.15],
    [x1 + 1.7, z1 + 0.3, 0.95],
    [x1 + 2.6, z0 + 0.4, 1.3],
    [x0 - 2.4, z0 + 0.8, 1.05],
  ] as const) {
    const g = new Group();
    place(solid(new CylinderGeometry(0.07 * s, 0.1 * s, 1.4 * s, 8), wood, { angle: 60 }), 0, 0.7 * s, 0, g);
    const crown = solid(new ConeGeometry(0.75 * s, 2.3 * s, 9), sage, { angle: 30 });
    place(crown, 0, 2.2 * s, 0, g);
    const crown2 = solid(new ConeGeometry(0.55 * s, 1.5 * s, 9), sageDeep, { angle: 30 });
    place(crown2, 0, 3.0 * s, 0, g);
    place(g, x, 0, z);
  }

  // ---- 描く順番を頂点に書き込む ----
  // まとまりごとに少しずつ重ねて描き、まとまりの中は線を1本ずつ順に引く（全体で 0→1）
  {
    const n = lineObjects.length;
    const span = 0.32;
    lineObjects.forEach((l, i) => {
      const geo = l.geometry as BufferGeometry;
      const count = geo.getAttribute('position').count;
      const segs = count / 2;
      const start = (i / Math.max(1, n - 1)) * (1 - span);
      const t = new Float32Array(count);
      for (let s = 0; s < segs; s++) {
        t[s * 2] = start + (span * s) / segs;
        t[s * 2 + 1] = start + (span * (s + 1)) / segs;
      }
      geo.setAttribute('aT', new BufferAttribute(t, 1));
      if (l.userData.occluder) (l.userData.occluder as Mesh).userData.start = start;
    });
  }

  let filled = -1;
  return {
    group,
    setIntro(draw: number, fill: number) {
      lineMat.uniforms.uDraw.value = draw >= 1 ? 2 : draw;
      for (const o of occluders) o.visible = fill < 1 && draw >= ((o.userData.start as number | undefined) ?? 0);
      if (fill === filled) return;
      filled = fill;
      for (const m of fills) m.opacity = fill;
      groundMesh.visible = fill > 0;
      // 色が入りきったら、ふつうの不透明な面に戻して奥行き用の面は外す
      const done = fill >= 1;
      for (const m of fills) {
        if (m === signMat) continue;
        if (m.transparent === done) {
          m.transparent = !done;
          m.needsUpdate = true;
        }
      }
    },
    setDoor(open: number) {
      // 内側へ開く（蝶番は左）
      doorPivot.rotation.y = open * 1.75;
    },
    dispose() {
      for (const d of disposables) d.dispose();
    },
  };
}

function makeSignTexture(title: string) {
  const c = document.createElement('canvas');
  c.width = 1024;
  c.height = 236;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#1b1b1b';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = "150px 'Kaushan Script', 'Brush Script MT', cursive";
  ctx.fillText(title, 512, 128);
  const t = new CanvasTexture(c);
  t.colorSpace = SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}
