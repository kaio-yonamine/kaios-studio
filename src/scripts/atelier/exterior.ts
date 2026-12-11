// アトリエの外観。Blender で作った写真風の小屋（杉板の外壁・グレーの屋根・塔と風見鶏・白い扉・看板）から、
// 光と質感を画像に焼き込んだ glTF（public/atelier/exterior*.glb）を読み込む。
// 建物・扉・植え込み・柵・看板は焼き込んだ形、地面は真上から描いた画像、遠くの空と森はぐるりと撮った背景、
// 近くの木は立てた板。作り方は scripts/atelier-blender/ を参照。
//
// 看板の文字は焼き込まず、ここでロゴ（LOGO。オープニングで筆で書くロゴと同じ形）から描いて板の上に重ねる。
// スクロールで扉へ近づくと扉が内側へ開く（setDoor）。
//
// 建物は部屋（scene.ts）を包む箱: 左の壁 x=-2.6、右の壁 x=2.7、奥の壁 z=-2、正面（扉のある面）z=2.6、
// 壁の高さ 3.0m。扉は正面の中央（幅 1.0m、高さ 2.15m）。Blender 側の寸法もこれに合わせてある。
import {
  CanvasTexture,
  DoubleSide,
  FrontSide,
  Group,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PlaneGeometry,
  SRGBColorSpace,
  Texture,
} from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { LOGO, LOGO_INK } from '../../data/logo';
import { SIGN_W } from './sign';

export const ROOM = { x0: -2.6, x1: 2.7, z0: -2, z1: 2.6, h: 3.0 };
export const DOOR = { w: 1.0, h: 2.15 };
/** 看板の文字（ロゴ）の枠（中心と幅・高さ、m）。扉の右の看板（0.78×0.48m）の表面のすぐ前。cottage.py の SX・SZ・TEXT_W と揃える */
export const SIGN = {
  x: 1.33,
  y: 1.62,
  z: 2.7615,
  w: SIGN_W,
  h: (SIGN_W * LOGO.h) / LOGO.w,
};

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
  /** 扉の開き具合（0→1） */
  setDoor: (open: number) => void;
  dispose: () => void;
}

/** 看板のロゴを描いた画像（形は LOGO: Kaio's の塗り・細い線・STUDIO） */
function signTexture() {
  const W = 2048;
  const k = W / LOGO.w;
  const c = document.createElement('canvas');
  c.width = W;
  c.height = Math.round(LOGO.h * k);
  const ctx = c.getContext('2d')!;
  ctx.scale(k, k);
  ctx.fillStyle = LOGO_INK;
  ctx.fill(new Path2D(LOGO.script));
  for (const l of LOGO.letters) ctx.fill(new Path2D(l.d));
  // 細い線: 中央が一番濃く、両端へ消えていく
  const { x0, x1, y, h, peak } = LOGO.rule;
  const g = ctx.createLinearGradient(x0, 0, x1, 0);
  g.addColorStop(0, 'rgba(20, 17, 15, 0)');
  g.addColorStop(peak, LOGO_INK);
  g.addColorStop(1, 'rgba(20, 17, 15, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(x0, y - h / 2, x1 - x0, h);
  const t = new CanvasTexture(c);
  t.colorSpace = SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

export function buildExterior(opts: { src: string }): Exterior {
  const group = new Group();
  const disposables: { dispose: () => void }[] = [];
  const track = <T extends { dispose: () => void }>(o: T) => {
    disposables.push(o);
    return o;
  };
  let door: Object3D | null = null;

  // 看板の文字（外観の読み込みを待たずに置く。オープニングの筆の文字はこの位置に重ねて描かれる）
  {
    const tex = track(signTexture());
    const text = new Mesh(
      track(new PlaneGeometry(SIGN.w, SIGN.h)),
      track(new MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, fog: false })),
    );
    text.position.set(SIGN.x, SIGN.y, SIGN.z);
    text.renderOrder = 1;
    group.add(text);
  }

  const api: Exterior = {
    group,
    ready: Promise.resolve(),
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
      const named = (m: Object3D, re: RegExp) => re.test(m.name) || re.test(m.parent?.name ?? '');
      const meshes: Mesh[] = [];
      root.traverse((o) => {
        if ((o as Mesh).isMesh) meshes.push(o as Mesh);
      });

      // 焼き込んだ画像をそのまま見せる（光は画像に入っているので、照明の計算はしない）。
      // 木の板と植え込み・花は、画像の透けたところを切り抜く
      for (const m of meshes) {
        const src = m.material as MeshBasicMaterial & { map: Texture | null };
        const cutout = named(m, /^(Tree|Plants)/);
        const ground = named(m, /^(Ground|Backdrop)/);
        const mat = track(
          new MeshBasicMaterial({
            map: src.map,
            alphaTest: cutout ? 0.5 : 0,
            side: cutout ? DoubleSide : FrontSide,
            fog: false,
          }),
        );
        if (src.map) track(src.map);
        src.dispose();
        m.material = mat;
        track(m.geometry);
        // 背景（空と遠くの森）と地面は奥行きを書かずに先に描く。地面の縁は透けて背景になじむ
        if (ground) {
          const back = named(m, /^Backdrop/);
          m.renderOrder = back ? -3 : -2;
          mat.depthWrite = false;
          if (!back) mat.transparent = true;
        }
      }
      door = root.getObjectByName('Door') ?? null;
      group.add(root);
    })
    .catch((err) => {
      console.warn('[atelier] exterior failed to load', err);
    });

  return api;
}
