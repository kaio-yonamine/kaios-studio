// アトリエの外観。Blender で作り込み、光と質感を画像に焼き込んだ glTF（public/atelier/exterior*.glb）を読み込む。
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
  EdgesGeometry,
  Group,
  LineSegments,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PlaneGeometry,
  ShaderMaterial,
  Texture,
  Vector3,
} from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { PALETTE } from './palette';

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
  /** 輪郭線を見せるか（写真の外観に切り替えたあとは消す） */
  setLines: (visible: boolean) => void;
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
  const occluders: { mesh: Mesh; start: number }[] = [];
  let door: Object3D | null = null;

  // 焼き込んだ地面の外側に広がる、平らな地面
  const farMat = track(
    new MeshBasicMaterial({ color: new Color(PALETTE.groundFar), transparent: true, opacity: 0, depthWrite: false }),
  );
  fills.push(farMat);
  const far = new Mesh(track(new PlaneGeometry(80, 80)), farMat);
  far.rotation.x = -Math.PI / 2;
  far.position.y = -0.02;
  far.renderOrder = -3;
  group.add(far);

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
      // 色が入りきったら、ふつうの不透明な面に戻す
      const done = fill >= 1;
      for (const m of fills) {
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
    setLines(visible: boolean) {
      lineMat.visible = visible;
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

      // 焼き込んだ画像をそのまま見せる（光は画像に入っているので、照明の計算はしない）
      for (const m of meshes) {
        const src = m.material as MeshBasicMaterial & { map: Texture | null };
        const mat = track(
          new MeshBasicMaterial({
            map: src.map,
            transparent: true,
            opacity: 0,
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
      const isGround = (m: Object3D) => m.name === 'Ground' || m.parent?.name === 'Ground';
      const lineTargets = meshes.filter((m) => !isGround(m));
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

      // 地面は室内の床と同じ高さにあり、建物の下は影で黒く焼けている。
      // 奥行きを書かずに最初に描くことで、床や建物が必ず上に重なるようにする
      root.traverse((o) => {
        if (!(o as Mesh).isMesh || !isGround(o)) return;
        o.renderOrder = -2;
        ((o as Mesh).material as MeshBasicMaterial).depthWrite = false;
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
