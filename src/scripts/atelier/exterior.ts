// アトリエの外観。Blender で作った写真風の小屋（杉板の外壁・グレーの屋根・塔と風見鶏・白い扉・看板）から、
// 光と質感を画像に焼き込んだ glTF（public/atelier/exterior*.glb）を読み込む。
// 建物・扉・植え込み・柵・看板は焼き込んだ形、地面は真上から描いた画像、遠くの空と森はぐるりと撮った背景、
// 近くの木は立てた板。作り方は scripts/atelier-blender/ を参照。
//
// 看板の文字は焼き込まず、ここでロゴ（LOGO。オープニングで筆で書くロゴと同じ形）から描いて板の上に重ねる。
// スクロールで扉へ近づくと扉が内側へ開く（setDoor）。
//
// 建物は部屋（scene.ts）を包む箱: 左の壁 x=-2.6、右の壁 x=2.7、奥の壁 z=-2、正面（扉のある面）z=2.6、
// 壁の高さ 3.0m。扉は正面の中央（幅 1.0m、高さ 2.15m）。Blender 側の寸法もこれに合わせてある（寸法は config.ts）。

import {
  CanvasTexture,
  CustomBlending,
  DoubleSide,
  FrontSide,
  Group,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  OneFactor,
  Shape,
  ShapeGeometry,
  ShaderMaterial,
  SRGBColorSpace,
  Texture,
  TextureLoader,
  Vector2,
  Vector3,
  ZeroFactor,
  type Scene,
  type WebGLRenderer,
} from 'three';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { LOGO, LOGO_INK } from '../../data/logo';
import { DOOR, ROOM, SIGN } from './config';
import { SIGN_BOARD, boardHalfPath, boardOutline } from './sign';
import { buildGrass, GRASS_MASK_SRC } from './grass';
import { EnvProbe, glassMaterial } from './reflection';
import { buildForest } from './forest';
import { enrich, type SurfaceKind } from './surface';

export { DOOR, ROOM, SIGN };

/** PC 用（正面 4096px）と、スマホ用（正面 2048px） */
export const EXTERIOR_SRC = { full: '/atelier/exterior.glb', light: '/atelier/exterior-sm.glb' } as const;

const cache = new Map<string, Promise<GLTF>>();

/** glTF の読み込みを先に始めておく（失敗した Promise はキャッシュに残さない） */
export function preloadExterior(src: string): Promise<GLTF> {
  let p = cache.get(src);
  if (!p) {
    const loader = new GLTFLoader();
    loader.setMeshoptDecoder(MeshoptDecoder);
    p = loader.loadAsync(src).catch((err) => {
      cache.delete(src);
      throw err;
    });
    cache.set(src, p);
  }
  return p;
}

export function evictCachedGltf(src: string) {
  cache.delete(src);
}

export interface Exterior {
  group: Group;
  /** 外観を置き終えたら解決する（読み込みに失敗しても解決する。そのときは外観なしで進む） */
  ready: Promise<void>;
  /** 扉の開き具合（0→1） */
  setDoor: (open: number) => void;
  /** 扉をくぐったら、部屋の中からは見えない側（奥と横の壁・屋根・木）を隠す */
  setInside: (inside: boolean) => void;
  /** 窓ガラスに映る空と森を写し取る（一度だけ）。interior は写さない */
  updateReflections: (renderer: WebGLRenderer, scene: Scene, interior: Object3D) => void;
  dispose: () => void;
}

/** 看板の板の表の色（焼き込んだ板の平均の色） */
const SIGN_FACE = 'rgb(247, 238, 222)';

/** 看板の板の表（板の色・縁の内側の線・ロゴ）を描いた画像（端末に応じて解像度を調整し、モバイルの VRAM 消費を抑える） */
// 焼き込んだ板の表は、線の途中に段差があり、カメラが動くと面の継ぎ目に細い筋がちらつく。
// オープニングの筆の文字と入れ替わる所でいちばん大きく映るので、同じ形をここで描いて上に重ねる
function signTexture(light: boolean) {
  const boardW = (SIGN_BOARD.w / SIGN.w) * LOGO.w;
  const boardH = (SIGN_BOARD.h / SIGN.w) * LOGO.w;
  const W = light ? 1248 : 2496;
  const k = W / boardW;
  const c = document.createElement('canvas');
  c.width = W;
  c.height = Math.round(boardH * k);
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = SIGN_FACE;
  ctx.fillRect(0, 0, c.width, c.height);
  // ここから先は、ロゴの枠の左上を原点とする LOGO の座標で描く
  ctx.scale(k, k);
  ctx.translate((boardW - LOGO.w) / 2, (boardH - LOGO.h) / 2);
  const m = LOGO.w / SIGN.w;
  ctx.strokeStyle = LOGO_INK;
  ctx.globalAlpha = 0.85;
  ctx.lineWidth = SIGN_BOARD.lineWidth * m;
  ctx.lineJoin = 'round';
  const line = new Path2D();
  for (const side of [1, -1] as const) line.addPath(new Path2D(boardHalfPath(LOGO.w / 2, LOGO.h / 2, m, SIGN_BOARD.lineInset, side)));
  ctx.stroke(line);
  ctx.globalAlpha = 1;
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
  t.anisotropy = light ? 4 : 8;
  return t;
}

export function buildExterior(opts: {
  src: string;
  light?: boolean;
  /** 質感の画像（surface.ts） */
  surface: Texture;
  /** 芝生が生えたとき（描き直しを頼む） */
  onInvalidate?: () => void;
}): Exterior {
  const group = new Group();
  const disposables: { dispose: () => void }[] = [];
  const track = <T extends { dispose: () => void }>(o: T) => {
    disposables.push(o);
    return o;
  };
  let disposed = false;
  let door: Object3D | null = null;
  let lastDoorOpen = -1;

  // 看板の文字（外観の読み込みを待たずに置く。オープニングの筆の文字はこの位置に重ねて描かれる）
  {
    const tex = track(signTexture(!!opts.light));
    const geo = track(new ShapeGeometry(new Shape(boardOutline().map(([x, y]) => new Vector2(x, y)))));
    const p = geo.attributes.position;
    const uv = geo.attributes.uv;
    for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / SIGN_BOARD.w + 0.5, p.getY(i) / SIGN_BOARD.h + 0.5);
    const face = new Mesh(
      geo,
      track(new MeshBasicMaterial({ map: tex, fog: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -2 })),
    );
    face.position.set(SIGN.x, SIGN.y, SIGN.z);
    // 看板の真正面では、真横を向いた壁板の側面が奥行きの誤差で板の上に細い筋として出ることがある。
    // ここでは看板の手前に何も無いので、奥行きを比べずに最後に描く
    face.renderOrder = 1;
    face.onBeforeRender = (_r, _s, camera) => {
      const { x, y, z } = camera.position;
      const dz = z - SIGN.z;
      face.material.depthTest = !(dz > 0 && Math.abs(x - SIGN.x) < dz * 0.6 && Math.hypot(x - SIGN.x, y - SIGN.y, dz) < 2.5);
    };
    group.add(face);
  }

  // 窓ガラスに映る景色。建物は写さず、家の前に立って見た空と森だけを写す
  const probe = track(
    new EnvProbe(new Vector3(0, 1.8, 5), new Vector3(-25, -1, -25), new Vector3(25, 40, 30), opts.light ? 128 : 256),
  );
  const buildings: Object3D[] = [];
  let probeDirty = false;
  const hiddenInside: Object3D[] = [];

  const api: Exterior = {
    group,
    ready: Promise.resolve(),
    setDoor(open: number) {
      if (!door || open === lastDoorOpen) return;
      lastDoorOpen = open;
      // 内側へ開く（蝶番は左）
      door.rotation.y = open * 1.75;
    },
    setInside(inside: boolean) {
      for (const o of hiddenInside) o.visible = !inside;
    },
    updateReflections(renderer, scene, interior) {
      if (!probeDirty || !group.visible) return;
      probeDirty = false;
      probe.capture(renderer, scene, [interior, ...buildings]);
    },
    dispose() {
      disposed = true;
      evictCachedGltf(opts.src);
      for (const d of disposables) d.dispose();
    },
  };

  // 芝生は飾りなので、読み込みを待たせない（生えなくても地面の画像だけで成り立つ）
  const growGrass = (ground: Texture) => {
    buildGrass({ ground, surface: opts.surface, light: !!opts.light })
      .then((grass) => {
        track(grass.geometry);
        track(grass.material as ShaderMaterial);
        if (disposed) {
          grass.geometry.dispose();
          (grass.material as ShaderMaterial).dispose();
          return;
        }
        group.add(grass);
        opts.onInvalidate?.();
      })
      .catch((err) => console.warn('[atelier] grass failed to load', err));
  };

  api.ready = preloadExterior(opts.src)
    .then((gltf) => {
      const root = gltf.scene;
      root.updateMatrixWorld(true);
      const named = (m: Object3D, re: RegExp) => re.test(m.name) || re.test(m.parent?.name ?? '');
      const meshes: Mesh[] = [];
      const treeMaps = new Map<string, Texture>();
      root.traverse((o) => {
        if ((o as Mesh).isMesh) meshes.push(o as Mesh);
      });

      // 焼き込んだ画像をそのまま見せる（光は画像に入っているので、照明の計算はしない）。
      // 木の板と植え込み・花は、画像の透けたところを切り抜く
      for (const m of meshes) {
        const src = m.material as MeshBasicMaterial & { map: Texture | null };
        if (named(m, /^Glass/)) {
          src.dispose();
          m.material = track(glassMaterial(probe.uniforms, 0.6));
          m.renderOrder = 2;
          track(m.geometry);
          buildings.push(m);
          probeDirty = true;
          continue;
        }
        const cutout = named(m, /^(Tree|Plants)/);
        const tree = named(m, /^Tree/);
        const ground = named(m, /^(Ground|Backdrop)/);
        const back = named(m, /^Backdrop/);
        const mat = track(
          new MeshBasicMaterial({
            map: src.map,
            // 花びらなど細い部分がやせないよう、草花は低めの値で切り抜く
            alphaTest: tree ? 0.45 : cutout ? 0.28 : 0,
            // 葉の縁を、切り抜きのぎざぎざでなく滑らかに見せる（マルチサンプルを使うので描く量は増えない）
            alphaToCoverage: cutout,
            // 縁の透け具合を画面の透明度へ書き込まない（ページの白が透けて、葉の縁に白い点が出るのを防ぐ）
            ...(cutout && {
              blending: CustomBlending,
              blendSrc: OneFactor,
              blendDst: ZeroFactor,
              blendSrcAlpha: ZeroFactor,
              blendDstAlpha: OneFactor,
            }),
            side: cutout ? DoubleSide : FrontSide,
            fog: false,
          }),
        );
        const kind: SurfaceKind = back ? 'backdrop' : ground ? 'ground' : tree ? 'tree' : cutout ? 'plants' : 'outdoor';
        enrich(mat, kind, opts.surface, {
          grassMask: kind === 'ground' ? track(new TextureLoader().load(GRASS_MASK_SRC, opts.onInvalidate)) : undefined,
        });
        if (src.map) {
          // 杉シングル・スレート屋根・石畳など斜めから見る面がぼやけないよう異方性フィルタを有効化
          src.map.anisotropy = opts.light ? 4 : 8;
          track(src.map);
        }
        if (tree && src.map) treeMaps.set(src.name, src.map);
        src.dispose();
        m.material = mat;
        track(m.geometry);
        if (!ground && !cutout) buildings.push(m);
        if (named(m, /^(Rest|Roof|Tree)/)) hiddenInside.push(m);
        // 背景（空と遠くの森）と地面は奥行きを書かずに先に描く。地面の縁は透けて背景になじむ
        if (ground) {
          m.renderOrder = back ? -3 : -2;
          mat.depthWrite = false;
          if (!back) {
            mat.transparent = true;
            if (src.map) growGrass(src.map);
          }
        }
      }
      // 家の奥の森と、庭の外へ続く草地
      const forest = buildForest({ maps: treeMaps, surface: opts.surface, light: !!opts.light });
      forest.traverse((o) => {
        if (!(o as Mesh).isMesh) return;
        track((o as Mesh).geometry);
        track((o as Mesh).material as ShaderMaterial);
      });
      hiddenInside.push(forest);
      group.add(forest);
      door = root.getObjectByName('Door') ?? null;
      if (door && lastDoorOpen >= 0) door.rotation.y = lastDoorOpen * 1.75;
      group.add(root);
    })
    .catch((err) => {
      console.warn('[atelier] exterior failed to load', err);
    });

  return api;
}
