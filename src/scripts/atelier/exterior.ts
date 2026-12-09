// アトリエの外観。Blender の写真風の外観から、光と質感を画像に焼き込んだ glTF（public/atelier/exterior*.glb）を読み込む。
// 建物・扉・鉢植えと花は焼き込んだ形、地面は真上から描いた画像、遠くの空と森は背景の1枚、近くの木は立てた板。
// 作り方は scripts/atelier-blender/ を参照。
//
// オープニングの白い紙の上に、まず輪郭線がささっと描かれ（setIntro の draw）、続いて色が入る（fill）。
// スクロールで扉へ近づくと扉が内側へ開く（setDoor）。
//
// 建物は部屋（scene.ts）を包む箱: 左の壁 x=-2.6、右の壁 x=2.7、奥の壁 z=-2、正面（扉のある面）z=2.6、
// 壁の高さ 3.0m。扉は正面の中央（幅 1.0m、高さ 2.15m）。Blender 側の寸法もこれに合わせてある。
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DoubleSide,
  EdgesGeometry,
  FrontSide,
  Group,
  LineSegments,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  ShaderMaterial,
  Texture,
  Vector3,
} from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';

export const ROOM = { x0: -2.6, x1: 2.7, z0: -2, z1: 2.6, h: 3.0 };
export const DOOR = { w: 1.0, h: 2.15 };

/** PC 用（正面 4096px）と、スマホ用（正面 2048px） */
export const EXTERIOR_SRC = { full: '/atelier/exterior.glb', light: '/atelier/exterior-sm.glb' };

const cache = new Map<string, Promise<GLTF>>();
/** 読み込みを先に始めておく（オープニングの間に呼ぶ） */
export function preloadExterior(src: string) {
  let p = cache.get(src);
  if (!p) {
    const loader = new GLTFLoader();
    loader.setMeshoptDecoder(MeshoptDecoder);
    p = loader.loadAsync(src);
    cache.set(src, p);
  }
  return p;
}

export interface Exterior {
  group: Group;
  /** 外観を置き終えたら解決する（読み込みに失敗しても解決する。そのときは外観なしで進む） */
  ready: Promise<void>;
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

/** 輪郭線として描く角度（度）。面取りの段も拾い、鉛筆で重ね描きしたような線になる */
const EDGE_ANGLE = 38;
/** 1本の線を引き終えるまで（全体の長さに対する割合） */
const STROKE = 0.1;

export function buildExterior(opts: { src: string }): Exterior {
  const group = new Group();
  const disposables: { dispose: () => void }[] = [];
  const track = <T extends { dispose: () => void }>(o: T) => {
    disposables.push(o);
    return o;
  };

  const lineMat = track(
    new ShaderMaterial({
      vertexShader: lineVert,
      fragmentShader: lineFrag,
      transparent: true,
      uniforms: { uDraw: { value: 0 }, uColor: { value: new Color(0x161616) }, uOpacity: { value: 0.75 } },
    }),
  );
  // 線を描いている間、奥に隠れる線まで透けて見えないよう、面の奥行きだけを先に書いておく
  const occluderMat = track(
    new MeshBasicMaterial({ colorWrite: false, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }),
  );

  const fills: MeshBasicMaterial[] = [];
  /** 色が入りきったあとも、透けたまま重ねる面（縁を透かした地面） */
  const alwaysBlend = new Set<MeshBasicMaterial>();
  const occluders: { mesh: Mesh; start: number }[] = [];
  let door: Object3D | null = null;

  let drawn = -1;
  let filled = -1;
  const api: Exterior = {
    group,
    ready: Promise.resolve(),
    setIntro(draw: number, fill: number) {
      if (draw !== drawn) {
        drawn = draw;
        lineMat.uniforms.uDraw.value = draw >= 1 ? 2 : draw;
      }
      for (const o of occluders) o.mesh.visible = fill < 1 && draw >= o.start;
      if (fill === filled) return;
      filled = fill;
      for (const m of fills) m.opacity = fill;
      // 色が入るにつれて輪郭線は消え、写真のような外観だけが残る
      lineMat.uniforms.uOpacity.value = 0.75 * (1 - fill);
      lineMat.visible = fill < 1;
      // 色が入りきったら、ふつうの不透明な面に戻す
      const done = fill >= 1;
      for (const m of fills) {
        if (alwaysBlend.has(m)) continue;
        if (m.transparent === done) {
          m.transparent = !done;
          m.needsUpdate = true;
        }
      }
    },
    setDoor(open: number) {
      // 内側へ開く（蝶番は左）
      if (door) door.rotation.y = open * 1.75;
    },
    dispose() {
      for (const d of disposables) d.dispose();
    },
  };

  api.ready = preloadExterior(opts.src)
    .then((gltf) => {
      const root = gltf.scene;
      root.updateMatrixWorld(true);
      const meshes: Mesh[] = [];
      root.traverse((o) => {
        if ((o as Mesh).isMesh) meshes.push(o as Mesh);
      });

      // 焼き込んだ画像をそのまま見せる（光は画像に入っているので、照明の計算はしない）。
      // 木の板と鉢植え・花は、画像の透けたところを切り抜く
      for (const m of meshes) {
        const src = m.material as MeshBasicMaterial & { map: Texture | null };
        const cutout = /^(Tree|Plants)/.test(m.name) || /^(Tree|Plants)/.test(m.parent?.name ?? '');
        const mat = track(
          new MeshBasicMaterial({
            map: src.map,
            transparent: true,
            opacity: 0,
            alphaTest: cutout ? 0.5 : 0,
            side: cutout ? DoubleSide : FrontSide,
            fog: false,
            polygonOffset: true,
            polygonOffsetFactor: 1,
            polygonOffsetUnits: 1,
          }),
        );
        if (src.map) track(src.map);
        src.dispose();
        m.material = mat;
        fills.push(mat);
        track(m.geometry);
      }

      // 輪郭線: 長い線（建物の骨格）から先に、上から下へ描いていく
      const named = (m: Object3D, re: RegExp) => re.test(m.name) || re.test(m.parent?.name ?? '');
      const isGround = (m: Object3D) => named(m, /^(Ground|Backdrop)/);
      // 線を描くのは建物と扉だけ（地面・背景・木・草花は色が入ってから見せる）
      const lineTargets = meshes.filter((m) => named(m, /^(Front|Rest|Door)/));
      type Seg = { mesh: Mesh; geo: BufferGeometry; i: number; len: number; y: number };
      const all: Seg[] = [];
      const a = new Vector3();
      const b = new Vector3();
      const edges = lineTargets.map((m) => {
        const geo = track(new EdgesGeometry(m.geometry, EDGE_ANGLE));
        const pos = geo.getAttribute('position');
        for (let i = 0; i < pos.count / 2; i++) {
          a.fromBufferAttribute(pos, i * 2).applyMatrix4(m.matrixWorld);
          b.fromBufferAttribute(pos, i * 2 + 1).applyMatrix4(m.matrixWorld);
          all.push({ mesh: m, geo, i, len: a.distanceTo(b), y: Math.max(a.y, b.y) });
        }
        return { m, geo };
      });
      let maxLen = 1e-3;
      let maxY = 1e-3;
      for (const s of all) {
        if (s.len > maxLen) maxLen = s.len;
        if (s.y > maxY) maxY = s.y;
      }
      // 並べる順: 長さ（長いほど先）と高さ（高いほど先）を混ぜ、少し揺らす
      const keyOf = new Map<Seg, number>();
      for (const s of all) keyOf.set(s, (1 - Math.sqrt(s.len / maxLen)) * 0.55 + (1 - s.y / maxY) * 0.45 + Math.random() * 0.12);
      all.sort((p, q) => keyOf.get(p)! - keyOf.get(q)!);
      const tAttr = new Map<BufferGeometry, Float32Array>();
      for (const e of edges) tAttr.set(e.geo, new Float32Array(e.geo.getAttribute('position').count));
      const firstStart = new Map<Mesh, number>();
      all.forEach((s, rank) => {
        const start = (rank / all.length) * (1 - STROKE);
        const t = tAttr.get(s.geo)!;
        t[s.i * 2] = start;
        t[s.i * 2 + 1] = start + STROKE;
        if (!firstStart.has(s.mesh)) firstStart.set(s.mesh, start);
      });
      for (const { m, geo } of edges) {
        geo.setAttribute('aT', new BufferAttribute(tAttr.get(geo)!, 1));
        m.add(new LineSegments(geo, lineMat));
        const occ = new Mesh(m.geometry, occluderMat);
        occ.renderOrder = -1;
        occ.visible = false;
        m.add(occ);
        occluders.push({ mesh: occ, start: firstStart.get(m) ?? 0 });
      }

      // 背景（空と遠くの森）と地面は、奥行きを書かない。地面の縁は透けて背景になじむ
      root.traverse((o) => {
        if (!(o as Mesh).isMesh || !isGround(o)) return;
        const back = named(o, /^Backdrop/);
        o.renderOrder = back ? -3 : -2;
        const mat = (o as Mesh).material as MeshBasicMaterial;
        mat.depthWrite = false;
        if (!back) {
          alwaysBlend.add(mat);
          // 縁を透かすため地面は透ける面として最後に描かれる。室内の床（高さ 0）より上にあると、
          // 床の上に建物の下の暗い影が重なって黒く見えるので、床の厚みより下へ少し下げる
          o.position.y -= 0.03;
        }
      });
      door = root.getObjectByName('Door') ?? null;
      group.add(root);
      // 読み込み前に受けていた進み具合を反映し直す
      const d = drawn;
      const f = filled;
      drawn = -1;
      filled = -1;
      api.setIntro(Math.max(0, d), Math.max(0, f));
    })
    .catch((err) => {
      console.warn('[atelier] exterior failed to load', err);
    });

  return api;
}
