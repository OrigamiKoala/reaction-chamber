import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { ANALYTICAL_Z_SHIFT as AZ } from './layout';
import { bakedMaterial } from '../render/shading';

/**
 * Static lab environment. 1 unit = 1 cm. Bench top surface is y = 0; the front edge of the worktop is at z = +32,
 * the back wall at z = -45. The reagent shelf stands at the back of the bench (3 tiers x 9 slots).
 *
 * The room itself (walls, windows, casework, shelf, fume hoods, NMR bay, gas supply, furniture) is modelled and lit offline by
 * pipeline/visual from these constants and `layout.ts`; this module loads the result (`public/lab/`): geometry with baked
 * irradiance, two reflection panoramas and the view outside. Change a constant here -> run the pipeline again.
 */
export const BENCH = { xMin: -120, xMax: 120, zMin: -45, zMax: 32, thickness: 3.2, floorY: -90 };
export const ANALYTICAL_BENCH = { xMin: -95, xMax: 108, zMin: 76 + AZ, zMax: 141 + AZ, thickness: 3.2, floorY: -90 };
export const SHELF = {
  tiers: [1.6, 21.6, 41.6], // standing heights of the tiers
  slots: 9,
  spacing: 12.6,
  z: -36.5,
  xCenter: 0,
};

export interface LabRoom {
  keyLight: THREE.DirectionalLight;
  fireLight: THREE.PointLight;
  /** Shelf slot positions [tier][slot] (world, bottle base). */
  shelfSlots: THREE.Vector3[][];
  /** Resolves when the room, its light and the reflections are in the scene (also when a file failed: the bench works without). */
  ready: Promise<void>;
  /** Reflections as seen from the analytical island (set once loaded). */
  isleEnv: THREE.Texture | null;
  /** Puts the key light (one ceiling panel, with soft shadows) over the area the camera looks at. Returns true when it moved. */
  aimKey(target: THREE.Vector3): boolean;
  setShadowMapSize(px: number): void;
  dispose(): void;
}

interface RoomMeta {
  log2: [number, number];
  lightmapA: number;
  lightmapB: number;
  vertexLight: number;
  outside: { az: number; elMin: number; elMax: number };
}

const KEY_DIR = new THREE.Vector3(-55, 170, 101).normalize();
const KEY_SPAN = 250; // width of the area the key light covers
const KEY_RANGE = 340;
const KEY_INTENSITY = 1.5;

/** Decodes a log2-coded panorama (bake.py `logcode`) to a half-float equirectangular texture. */
async function loadPanorama(url: string, range: [number, number]): Promise<THREE.DataTexture> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  const bmp = await createImageBitmap(await res.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
  const cv = document.createElement('canvas');
  cv.width = bmp.width;
  cv.height = bmp.height;
  const g = cv.getContext('2d', { willReadFrequently: true })!;
  g.drawImage(bmp, 0, 0);
  const px = g.getImageData(0, 0, cv.width, cv.height).data;
  const lut = new Uint16Array(256);
  for (let i = 0; i < 256; i++) lut[i] = THREE.DataUtils.toHalfFloat(i === 0 ? 0 : Math.pow(2, range[0] + (i / 255) * (range[1] - range[0])));
  const { width: W, height: H } = cv;
  const out = new Uint16Array(W * H * 4);
  const one = THREE.DataUtils.toHalfFloat(1);
  for (let y = 0; y < H; y++) {
    let o = (H - 1 - y) * W * 4;
    let i = y * W * 4;
    for (let x = 0; x < W; x++, i += 4, o += 4) {
      out[o] = lut[px[i]];
      out[o + 1] = lut[px[i + 1]];
      out[o + 2] = lut[px[i + 2]];
      out[o + 3] = one;
    }
  }
  const t = new THREE.DataTexture(out, W, H, THREE.RGBAFormat, THREE.HalfFloatType);
  t.minFilter = t.magFilter = THREE.LinearFilter;
  t.colorSpace = THREE.LinearSRGBColorSpace;
  t.needsUpdate = true;
  return t;
}

/** The view outside: the part of the sky sphere the windows look at, a few metres behind them. */
function outsideView(tex: THREE.Texture, meta: RoomMeta): THREE.Mesh {
  const { az, elMin, elMax } = meta.outside;
  const nx = 48;
  const ny = 24;
  const R = 1500;
  const pos: number[] = [];
  const uv: number[] = [];
  const idx: number[] = [];
  for (let j = 0; j <= ny; j++) {
    const el = THREE.MathUtils.degToRad(elMin + ((elMax - elMin) * j) / ny);
    for (let i = 0; i <= nx; i++) {
      const a = THREE.MathUtils.degToRad(-az + (2 * az * i) / nx);
      pos.push(-Math.cos(el) * Math.cos(a) * R - 160, Math.sin(el) * R + 30, Math.cos(el) * Math.sin(a) * R + 210);
      uv.push(i / nx, j / ny);
      if (i < nx && j < ny) {
        const k = j * (nx + 1) + i;
        idx.push(k, k + nx + 1, k + 1, k + 1, k + nx + 1, k + nx + 2);
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map: tex, side: THREE.DoubleSide, toneMapped: false }));
  m.raycast = () => {};
  return m;
}

export function buildLabRoom(scene: THREE.Scene, renderer: THREE.WebGLRenderer): LabRoom {
  scene.background = new THREE.Color(0x8a9299);

  const key = new THREE.DirectionalLight(0xfff6ea, KEY_INTENSITY);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  const sc = key.shadow.camera;
  sc.left = sc.bottom = -KEY_SPAN / 2;
  sc.right = sc.top = KEY_SPAN / 2;
  sc.near = 10;
  sc.far = 10 + KEY_RANGE;
  key.shadow.bias = -0.0006;
  key.shadow.normalBias = 0.12;
  // penumbra half-width per unit depth (see shading.ts): a 60 cm panel two metres up
  key.shadow.radius = (KEY_RANGE * 0.15) / KEY_SPAN;
  scene.add(key, key.target);

  const fireLight = new THREE.PointLight(0xff9a3c, 0, 160, 2);
  fireLight.position.set(0, 20, 0);
  scene.add(fireLight);

  const aim = new THREE.Vector3(1e9, 0, 0);
  const want = new THREE.Vector3();
  const aimKey = (t: THREE.Vector3): boolean => {
    // three resting places: the wet bench, the island, the NMR bay. The light never glides, it changes with the area in view.
    want.set(0, 0, 0);
    if (t.z > 130) want.set(t.x > 165 ? 235 : 10, 0, 238);
    if (want.distanceToSquared(aim) < 1) return false;
    aim.copy(want);
    key.target.position.copy(want);
    key.position.copy(want).addScaledVector(KEY_DIR, 190);
    key.target.updateMatrixWorld();
    key.updateMatrixWorld();
    return true;
  };
  aimKey(new THREE.Vector3());

  const shelfSlots: THREE.Vector3[][] = SHELF.tiers.map((y) =>
    Array.from({ length: SHELF.slots }, (_, i) => new THREE.Vector3(SHELF.xCenter + (i - (SHELF.slots - 1) / 2) * SHELF.spacing, y, SHELF.z))
  );

  const trash: { dispose(): void }[] = [];
  const room: LabRoom = {
    keyLight: key,
    fireLight,
    shelfSlots,
    isleEnv: null,
    aimKey,
    setShadowMapSize(px) {
      if (key.shadow.mapSize.x === px) return;
      key.shadow.mapSize.set(px, px);
      key.shadow.map?.dispose();
      key.shadow.map = null;
    },
    ready: Promise.resolve(),
    dispose() {
      for (const t of trash) t.dispose();
      trash.length = 0;
    },
  };

  const load = async () => {
    const base = 'lab/';
    const meta = (await (await fetch(base + 'meta.json')).json()) as RoomMeta;
    const texLoader = new THREE.TextureLoader();
    const lightmap = async (name: string) => {
      const t = await texLoader.loadAsync(base + name);
      t.colorSpace = THREE.SRGBColorSpace;
      t.channel = 1;
      t.flipY = false;
      t.minFilter = THREE.LinearFilter;
      t.generateMipmaps = false;
      trash.push(t);
      return t;
    };
    const [gltf, lmA, lmB, panoWet, panoIsle, outside] = await Promise.all([
      new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(base + 'room.glb'),
      lightmap('light_a.webp'),
      lightmap('light_b.webp'),
      loadPanorama(base + 'reflect_wet.webp', meta.log2),
      loadPanorama(base + 'reflect_isle.webp', meta.log2),
      loadPanorama(base + 'outside.webp', meta.log2),
    ]);

    const pmrem = new THREE.PMREMGenerator(renderer);
    const wet = pmrem.fromEquirectangular(panoWet);
    const isle = pmrem.fromEquirectangular(panoIsle);
    pmrem.dispose();
    panoWet.dispose();
    panoIsle.dispose();
    trash.push(wet, isle, outside);
    scene.environment = wet.texture;
    scene.environmentIntensity = 1;
    room.isleEnv = isle.texture;
    scene.add(outsideView(outside, meta));

    const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    const made = new Map<string, THREE.Material>();
    const glass = new THREE.MeshStandardMaterial({ color: 0x000000, roughness: 0.02, metalness: 0, transparent: true, opacity: 0.05, depthWrite: false });
    glass.blending = THREE.CustomBlending;
    glass.blendSrc = THREE.OneFactor;
    glass.blendDst = THREE.OneMinusSrcAlphaFactor;
    gltf.scene.updateMatrixWorld(true);
    gltf.scene.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      const src = mesh.material as THREE.MeshStandardMaterial;
      // roomA / roomB: lightmapped, roomV: light per vertex, roomN: lamps and glass
      let p: THREE.Object3D | null = mesh;
      while (p && !/^room[ABVN]/.test(p.name)) p = p.parent;
      const kind = p ? p.name[4] : 'N';
      const id = `${kind}:${src.name}`;
      let m = made.get(id);
      if (!m) {
        for (const t of [src.map, src.normalMap, src.roughnessMap]) if (t) t.anisotropy = maxAniso;
        if (src.name === 'glass') m = glass;
        else if (kind === 'N') m = src;
        else {
          m = bakedMaterial(src, kind === 'A' ? lmA : kind === 'B' ? lmB : null, kind === 'A' ? meta.lightmapA : kind === 'B' ? meta.lightmapB : meta.vertexLight);
          if (src.name === 'sign_exit') {
            const s = m as THREE.MeshStandardMaterial;
            s.emissive.set(0xffffff);
            s.emissiveMap = s.map;
            s.emissiveIntensity = 1.2;
          }
        }
        made.set(id, m);
        trash.push(m);
      }
      mesh.material = m;
      mesh.receiveShadow = kind !== 'N';
      mesh.castShadow = kind === 'B' || kind === 'V';
      mesh.raycast = () => {};
      mesh.matrixAutoUpdate = false;
      trash.push(mesh.geometry);
    });
    scene.add(gltf.scene);
  };
  room.ready = load().catch((e) => console.error('[lab] the room could not be loaded', e));
  return room;
}
