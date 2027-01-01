import * as THREE from 'three';
import { ROOM } from '../bench/layout';

/**
 * Lighting of the lab on top of three.js's physically based materials. Importing this module changes the shader chunks of
 * every lit material (it has to happen before the first program is compiled):
 *
 *   - reflections are parallax-corrected to the walls of the room (`ROOM`), so a glossy worktop mirrors the windows where they
 *     are; a material with the define LAB_NO_BOX (the molecule viewer) keeps the reflections of an infinitely far environment;
 *   - the shadow of the key light is a percentage-closer soft shadow: sharp where things touch, wide further away. The light
 *     belongs to the area its shadow map covers and fades out at the border, everything else is lit by the baked light;
 *   - the key light stands for one ceiling panel. The reflection maps already show the panel, so its own highlight is weak.
 *
 * `bakedMaterial` gives a material of the room its baked irradiance (pipeline/visual) in place of the environment's.
 */

/** Where the two reflection panoramas were taken (pipeline/visual/bake.py PANOS). */
export const PROBES = { wet: new THREE.Vector3(4, 24, 14), isle: new THREE.Vector3(52, 46, 292) };

const v3 = (v: THREE.Vector3) => `vec3( ${v.x.toFixed(2)}, ${v.y.toFixed(2)}, ${v.z.toFixed(2)} )`;

const BOX_GLSL = `
vec3 labWorldPos() { return cameraPosition + ( vec4( - vViewPosition, 0.0 ) * viewMatrix ).xyz; }
// direction in which the panorama shows what a ray from wp along d hits on the walls of the room
vec3 labBoxDir( vec3 wp, vec3 d ) {
  #ifdef LAB_NO_BOX
    return d;
  #else
    vec3 lo = vec3( ${ROOM.xMin.toFixed(1)}, ${ROOM.floorY.toFixed(1)}, ${ROOM.zBack.toFixed(1)} );
    vec3 hi = vec3( ${ROOM.xMax.toFixed(1)}, ${ROOM.ceilingY.toFixed(1)}, ${ROOM.zFront.toFixed(1)} );
    vec3 p = clamp( wp, lo + 0.5, hi - 0.5 );
    vec3 s = vec3( d.x >= 0.0 ? 1.0 : -1.0, d.y >= 0.0 ? 1.0 : -1.0, d.z >= 0.0 ? 1.0 : -1.0 );
    vec3 t = ( mix( lo, hi, 0.5 + 0.5 * s ) - p ) / ( s * max( abs( d ), vec3( 1e-4 ) ) );
    #ifdef LAB_PROBE_ISLE
      vec3 c = ${v3(PROBES.isle)};
    #else
      vec3 c = ${v3(PROBES.wet)};
    #endif
    return normalize( p + d * min( t.x, min( t.y, t.z ) ) - c );
  #endif
}
`;

const SHADOW_GLSL = `
float labNoise( vec2 p ) { return fract( 52.9829189 * fract( dot( p, vec2( 0.06711056, 0.00583715 ) ) ) ); }
// shadowRadius: penumbra half-width (in shadow map uv) per unit of depth between blocker and receiver
float getShadow( sampler2D shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord ) {
  vec3 c = shadowCoord.xyz / shadowCoord.w;
  vec2 e = abs( c.xy * 2.0 - 1.0 );
  float inside = 1.0 - smoothstep( 0.8, 0.98, max( e.x, e.y ) );
  if ( inside <= 0.0 || c.z > 1.0 ) return 0.0;
  c.z += shadowBias;
  float a0 = labNoise( gl_FragCoord.xy ) * 6.2831853;
  float texel = 1.0 / shadowMapSize.x;
  float search = max( shadowRadius * 0.11, 2.0 * texel );
  float zb = 0.0;
  float nb = 0.0;
  for ( int i = 0; i < 10; i ++ ) {
    float r = sqrt( ( float( i ) + 0.5 ) / 10.0 ) * search;
    float a = a0 + float( i ) * 2.3999632;
    float z = unpackRGBAToDepth( texture2D( shadowMap, c.xy + r * vec2( cos( a ), sin( a ) ) ) );
    // the wider the kernel, the larger the bias a sloping receiver needs
    if ( z < c.z - r * 0.35 ) { zb += z; nb += 1.0; }
  }
  if ( nb < 0.5 ) return inside;
  float pen = clamp( ( c.z - zb / nb ) * shadowRadius, 1.2 * texel, search );
  float lit = 0.0;
  for ( int i = 0; i < 18; i ++ ) {
    float r = sqrt( ( float( i ) + 0.5 ) / 18.0 ) * pen;
    float a = a0 + 1.0 + float( i ) * 2.3999632;
    lit += step( c.z - r * 0.35, unpackRGBAToDepth( texture2D( shadowMap, c.xy + r * vec2( cos( a ), sin( a ) ) ) ) );
  }
  return mix( 1.0, lit / 18.0, shadowIntensity ) * inside;
}
`;

function replaceOnce(src: string, a: string, b: string): string {
  if (!src.includes(a)) throw new Error(`shader chunk changed: ${a.slice(0, 60)}`);
  return src.replace(a, b);
}

/** Replaces the whole body of a GLSL function (from its signature to the brace that closes it). */
function replaceFunction(src: string, signature: string, by: string): string {
  const at = src.indexOf(signature);
  if (at < 0) throw new Error(`shader chunk changed: ${signature}`);
  let i = src.indexOf('{', at);
  let depth = 0;
  for (; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}' && --depth === 0) break;
  }
  return src.slice(0, at) + by + src.slice(i + 1);
}

(function patchChunks() {
  const C = THREE.ShaderChunk as Record<string, string>;
  let env = C.envmap_physical_pars_fragment;
  if (env.includes('labBoxDir')) return; // hot reload
  env = replaceOnce(env, 'vec3 getIBLIrradiance', `${BOX_GLSL}\n\tvec3 getIBLIrradiance`);
  env = replaceOnce(env, 'envMapRotation * reflectVec', 'envMapRotation * labBoxDir( labWorldPos(), reflectVec )');
  C.envmap_physical_pars_fragment = env;
  C.shadowmap_pars_fragment = replaceFunction(C.shadowmap_pars_fragment, 'float getShadow(', SHADOW_GLSL);
  const begin = C.lights_fragment_begin;
  const k = begin.indexOf('NUM_DIR_LIGHTS');
  const call = 'RE_Direct( directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );';
  C.lights_fragment_begin =
    begin.slice(0, k) +
    replaceOnce(begin.slice(k), call, `{ vec3 labSpec = reflectedLight.directSpecular; ${call} reflectedLight.directSpecular = mix( labSpec, reflectedLight.directSpecular, LAB_KEY_SPEC ); }`);
  C.common = `#ifndef LAB_KEY_SPEC\n#define LAB_KEY_SPEC 0.22\n#endif\n${C.common}`;
})();

/** Irradiance (W/m2-like, pi x radiance) under which a surface counts as fully open to the room for its reflections. */
const OPEN_IRRADIANCE = '3.2';

/**
 * Gives a material of the room its baked light: `map` = a lightmap on the second uv set, or null = the vertex colours.
 * The bake knows no relief, so the normal map tilts the surface against a light from above, the windows and its own front.
 */
export function bakedMaterial(src: THREE.MeshStandardMaterial, map: THREE.Texture | null, intensity: number): THREE.MeshStandardMaterial {
  const m = src.clone();
  m.vertexColors = !map;
  if (map) {
    m.lightMap = map;
    m.lightMapIntensity = intensity;
  }
  const k = { value: intensity };
  m.onBeforeCompile = (sh) => {
    sh.uniforms.uBaked = k;
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform float uBaked;')
      .replace('#include <color_fragment>', '')
      .replace(
        '#include <lights_fragment_maps>',
        `
        #ifdef USE_LIGHTMAP
          vec3 labE = texture2D( lightMap, vLightMapUv ).rgb * lightMapIntensity;
        #else
          vec3 labE = vColor.rgb * uBaked;
        #endif
        float labOpen = clamp( dot( labE, vec3( 0.3, 0.6, 0.1 ) ) / ${OPEN_IRRADIANCE}, 0.0, 1.0 );
        vec3 labL = normalize( ( viewMatrix * vec4( -0.45, 0.8, 0.35, 0.0 ) ).xyz + 1.1 * nonPerturbedNormal );
        labE *= max( dot( normal, labL ), 0.0 ) / max( dot( nonPerturbedNormal, labL ), 0.2 );
        irradiance += labE;
        #ifdef USE_ENVMAP
          radiance += getIBLRadiance( geometryViewDir, geometryNormal, material.roughness ) * mix( labOpen, 1.0, 0.12 );
        #endif`
      );
  };
  m.customProgramCacheKey = () => (map ? 'baked-map' : 'baked-vertex');
  return m;
}

/** Objects standing at the analytical island reflect the panorama taken there. */
export function useIsleReflections(root: THREE.Object3D, env: THREE.Texture) {
  const done = new Map<THREE.Material, THREE.Material>();
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const conv = (m: THREE.Material): THREE.Material => {
      const s = m as THREE.MeshStandardMaterial;
      if (!s.isMeshStandardMaterial) return m;
      const known = done.get(m);
      if (known) return known;
      s.envMap = env;
      s.envMapIntensity = 1;
      s.defines = { ...(s.defines || {}), LAB_PROBE_ISLE: '' };
      s.needsUpdate = true;
      done.set(m, s);
      return s;
    };
    mesh.material = Array.isArray(mesh.material) ? mesh.material.map(conv) : conv(mesh.material);
  });
}

// ------------------------------------------------------------------ surface detail of instruments

let detailTex: THREE.DataTexture | null = null;

/** Tiling noise: rg = slope of a fine orange-peel relief, b = fingerprints / wear (broad), a = fine grain. */
function surfaceDetail(): THREE.DataTexture {
  if (detailTex) return detailTex;
  const N = 256;
  let seed = 7;
  const rnd = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
  const noise = (cells: number): Float32Array => {
    const g = Float32Array.from({ length: cells * cells }, rnd);
    const out = new Float32Array(N * N);
    const s = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
    for (let y = 0; y < N; y++)
      for (let x = 0; x < N; x++) {
        const u = (x / N) * cells;
        const v = (y / N) * cells;
        const i = Math.floor(u);
        const j = Math.floor(v);
        const a = s(u - i);
        const b = s(v - j);
        const at = (p: number, q: number) => g[(q % cells) * cells + (p % cells)];
        out[y * N + x] = (at(i, j) * (1 - a) + at(i + 1, j) * a) * (1 - b) + (at(i, j + 1) * (1 - a) + at(i + 1, j + 1) * a) * b - 0.5;
      }
    return out;
  };
  const sum = (parts: [number, number][]) => {
    const o = new Float32Array(N * N);
    for (const [cells, w] of parts) noise(cells).forEach((v, i) => (o[i] += v * w));
    return o;
  };
  const peel = sum([[32, 1], [64, 0.5]]);
  const broad = sum([[4, 1], [9, 0.7], [23, 0.4]]);
  const fine = sum([[128, 1], [256, 0.8]]);
  const d = new Uint8Array(N * N * 4);
  const q = (v: number) => Math.max(0, Math.min(255, Math.round(128 + v * 127)));
  for (let y = 0; y < N; y++)
    for (let x = 0; x < N; x++) {
      const h = (i: number, j: number) => peel[((y + j + N) % N) * N + ((x + i + N) % N)];
      const o = (y * N + x) * 4;
      d[o] = q((h(1, 0) - h(-1, 0)) * 2.5);
      d[o + 1] = q((h(0, 1) - h(0, -1)) * 2.5);
      d[o + 2] = q(broad[y * N + x] * 1.1);
      d[o + 3] = q(fine[y * N + x]);
    }
  detailTex = new THREE.DataTexture(d, N, N, THREE.RGBAFormat);
  detailTex.wrapS = detailTex.wrapT = THREE.RepeatWrapping;
  detailTex.magFilter = THREE.LinearFilter;
  detailTex.minFilter = THREE.LinearMipmapLinearFilter;
  detailTex.generateMipmaps = true;
  detailTex.anisotropy = 4;
  detailTex.needsUpdate = true;
  return detailTex;
}

const detailed = new WeakSet<THREE.Material>();

/**
 * Nothing in a laboratory is perfectly smooth: gives the opaque materials below `root` the slight waviness of moulded plastic
 * and powder coat, uneven gloss from handling, and a grain on metal. Triplanar in object space, no texture coordinates needed.
 */
export function addSurfaceDetail(root: THREE.Object3D) {
  root.traverse((o) => {
    const mat = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
    for (const x of Array.isArray(mat) ? mat : mat ? [mat] : []) {
      const m = x as THREE.MeshStandardMaterial;
      if (!m.isMeshStandardMaterial || m.transparent || m.normalMap || detailed.has(m) || m.customProgramCacheKey !== THREE.Material.prototype.customProgramCacheKey) continue;
      detailed.add(m);
      const metal = m.metalness > 0.5;
      const amount = { value: new THREE.Vector3(m.roughness < 0.33 ? 0.004 : metal ? 0.012 : 0.02, metal ? 0.1 : 0.12, metal ? 0.09 : 0.03) };
      m.onBeforeCompile = (sh) => {
        sh.uniforms.uDetail = { value: surfaceDetail() };
        sh.uniforms.uDetailAmt = amount;
        sh.vertexShader = sh.vertexShader
          .replace('#include <common>', '#include <common>\nvarying vec3 vDetP;\nvarying vec3 vDetN;')
          .replace('#include <begin_vertex>', '#include <begin_vertex>\nvDetP = position;\nvDetN = normal;');
        sh.fragmentShader = sh.fragmentShader
          .replace(
            '#include <common>',
            `#include <common>
            varying vec3 vDetP;
            varying vec3 vDetN;
            uniform sampler2D uDetail;
            uniform vec3 uDetailAmt;
            uniform mat3 normalMatrix;
            vec4 detSum;
            vec3 detGrad;`
          )
          .replace(
            '#include <roughnessmap_fragment>',
            `#include <roughnessmap_fragment>
            {
              vec3 w = pow( abs( normalize( vDetN ) ), vec3( 4.0 ) );
              w /= w.x + w.y + w.z;
              vec3 q = vDetP / 7.0;
              vec4 a = texture2D( uDetail, q.zy ) * 2.0 - 1.0;
              vec4 b = texture2D( uDetail, q.xz + 0.31 ) * 2.0 - 1.0;
              vec4 c = texture2D( uDetail, q.xy + 0.67 ) * 2.0 - 1.0;
              detSum = a * w.x + b * w.y + c * w.z;
              detGrad = vec3( 0.0, a.g, a.r ) * w.x + vec3( b.r, 0.0, b.g ) * w.y + vec3( c.r, c.g, 0.0 ) * w.z;
              vec4 wide = texture2D( uDetail, ( abs( vDetN.y ) > 0.6 ? vDetP.xz : vec2( vDetP.x + vDetP.z, vDetP.y ) ) / 31.0 ) * 2.0 - 1.0;
              float worn = detSum.b * 0.4 + wide.b;
              roughnessFactor = clamp( roughnessFactor + worn * uDetailAmt.y + detSum.a * uDetailAmt.z, 0.04, 1.0 );
              diffuseColor.rgb *= 1.0 + worn * 0.035;
            }`
          )
          .replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\nnormal = normalize( normal + normalMatrix * detGrad * uDetailAmt.x * faceDirection );');
      };
      m.customProgramCacheKey = () => 'detail';
      m.needsUpdate = true;
    }
  });
}
