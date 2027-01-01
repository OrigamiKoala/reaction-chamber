import * as THREE from 'three';
import './shading';
import { FRAME, SCENE_THROUGH_GLSL } from './shared';

/**
 * Thin-walled glass without three's transmission pass (which would hide the liquids inside).
 *
 * The shell (outer and inner wall, both sides) is drawn in two halves split by a plane through the vessel axis facing the camera:
 *   - FAR half  (renderOrder base+1): drawn before the liquid,
 *   - NEAR half (renderOrder base+5): drawn after the liquid / bubbles.
 * Every wall reflects the room's panorama by Fresnel's law. Looked through squarely it only takes away what it reflects; toward
 * the silhouette, where the line of sight stays inside the glass, it acts as a rod lens: the scene behind is looked up in the
 * bent direction (`labSceneThrough`), tinted by the long way through the glass. That gives the bright and dark rims of real
 * borosilicate. Output is premultiplied (ONE, ONE_MINUS_SRC_ALPHA).
 */
export interface GlassOptions {
  /** Colour and strength of light scattered by the wall itself (dust, translucent plastic, coloured glass). */
  tint: THREE.ColorRepresentation;
  baseAlpha: number;
  /** Transmittance (linear rgb) of the long path through the wall at the silhouette. */
  edgeTint: [number, number, number];
  /** 0 = no lens rim (translucent plastic). */
  rim: number;
  roughness: number;
}

const DEFAULT_GLASS: GlassOptions = {
  tint: 0xf2f8f5,
  baseAlpha: 0.006,
  edgeTint: [0.8, 0.9, 0.86],
  rim: 0.92,
  roughness: 0.02,
};

/** `far` true / false = one half of the shell, null = the whole object (thin tubes, rods, panes). */
export function makeGlassMaterial(far: boolean | null, o: Partial<GlassOptions> = {}): THREE.MeshPhysicalMaterial {
  const opt = { ...DEFAULT_GLASS, ...o };
  const m = new THREE.MeshPhysicalMaterial({
    color: opt.tint,
    metalness: 0,
    roughness: opt.roughness,
    ior: 1.47,
    transparent: true,
    opacity: opt.baseAlpha,
    depthWrite: false,
    side: THREE.DoubleSide,
    // (the two halves are split in the shader; drawing both sides in one call is what gives the inner wall its reflections)
    forceSinglePass: true,
  });
  m.blending = THREE.CustomBlending;
  m.blendEquation = THREE.AddEquation;
  m.blendSrc = THREE.OneFactor;
  m.blendDst = THREE.OneMinusSrcAlphaFactor;
  m.blendSrcAlpha = THREE.OneFactor;
  m.blendDstAlpha = THREE.OneMinusSrcAlphaFactor;
  m.defines = { ...(m.defines || {}), ...(far === null ? {} : far ? { GLASS_FAR: '' } : { GLASS_NEAR: '' }) };
  const edge = new THREE.Vector3(...opt.edgeTint);
  m.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, FRAME);
    shader.uniforms.uRim = { value: opt.rim };
    shader.uniforms.uEdgeTint = { value: edge };
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vGW;\nvarying vec3 vGC;\nvarying float vGY;')
      .replace(
        '#include <project_vertex>',
        `#include <project_vertex>
        vec4 gwp = vec4( transformed, 1.0 );
        #ifdef USE_INSTANCING
          gwp = instanceMatrix * gwp;
          vGC = ( modelMatrix * instanceMatrix * vec4( 0.0, 0.0, 0.0, 1.0 ) ).xyz;
        #else
          vGC = ( modelMatrix * vec4( 0.0, 0.0, 0.0, 1.0 ) ).xyz;
        #endif
        vGW = ( modelMatrix * gwp ).xyz;
        vGY = gwp.y;`
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>\nvarying vec3 vGW;\nvarying vec3 vGC;\nvarying float vGY;\nuniform float uRim;\nuniform vec3 uEdgeTint;\n${SCENE_THROUGH_GLSL}`
      )
      .replace(
        'void main() {',
        `void main() {
        {
          vec2 toFrag = vGW.xz - vGC.xz;
          vec2 toCam = cameraPosition.xz - vGC.xz;
          float sideTest = dot( toFrag, toCam );
          // the floor of the glass lies behind the liquid whichever side it is on (seen from above its near half would
          // otherwise be drawn over the liquid, which then has nothing to tint there and reads as empty)
          if ( vGY < 0.5 ) sideTest = -1.0;
          #if defined( GLASS_FAR )
            if ( sideTest > 0.0 ) discard;
          #elif defined( GLASS_NEAR )
            if ( sideTest <= 0.0 ) discard;
          #endif
        }`
      )
      .replace(
        '#include <opaque_fragment>',
        `{
          vec3 glN = inverseTransformDirection( normalize( normal ), viewMatrix );
          vec3 glD = normalize( vGW - cameraPosition );
          float glNV = clamp( -dot( glN, glD ), 0.02, 1.0 );
          float glF = 0.036 + 0.964 * pow( 1.0 - glNV, 5.0 );
          // share of the line of sight that runs inside the wall
          float glRim = uRim * ( 1.0 - smoothstep( 0.1, 0.52, glNV ) );
          vec3 glThrough = vec3( 0.0 );
          if ( glRim > 0.003 ) {
            float ti = acos( glNV );
            float dev = 1.5 * ( ti - asin( sin( ti ) / 1.47 ) );
            vec3 glM = normalize( -glN - dot( -glN, glD ) * glD + 1e-5 );
            vec3 glB = glD * cos( dev ) + glM * sin( dev );
            vec3 glE = vec3( 0.0 );
            #ifdef USE_ENVMAP
              glE = textureCubeUV( envMap, envMapRotation * labBoxDir( vGW, glB ), 0.06 ).rgb * envMapIntensity;
            #endif
            glThrough = labSceneThrough( vGW, glB, 40.0, 1.0, glE ) * uEdgeTint;
          }
          float glA = clamp( max( diffuseColor.a, glF ) + glRim, 0.0, 1.0 );
          vec3 glSpec = max( outgoingLight - totalDiffuse, vec3( 0.0 ) );
          vec3 col = totalDiffuse * diffuseColor.a + glSpec + glThrough * glRim * ( 1.0 - glF );
          gl_FragColor = vec4( col, glA );
        }`
      );
  };
  // Same source for every glass material -> one program per define set.
  m.customProgramCacheKey = () => (far === null ? 'glass_whole' : far ? 'glass_far' : 'glass_near');
  return m;
}

let clearPair: [THREE.MeshPhysicalMaterial, THREE.MeshPhysicalMaterial] | null = null;
let whole: THREE.MeshPhysicalMaterial | null = null;

/** Shared clear borosilicate [far, near]. */
export function clearGlass(): [THREE.MeshPhysicalMaterial, THREE.MeshPhysicalMaterial] {
  if (!clearPair) clearPair = [makeGlassMaterial(true), makeGlassMaterial(false)];
  return clearPair;
}

/** Shared clear glass for thin tubes, rods and panes that are not split into halves. */
export function wholeGlass(): THREE.MeshPhysicalMaterial {
  return (whole ??= makeGlassMaterial(null));
}

const tints = new Map<string, THREE.ShaderMaterial>();
/**
 * Coloured glass = the clear shell plus this pass over the same geometry: it multiplies what lies behind by the transmittance of
 * both walls (longer toward the silhouette), so the contents stay visible through an amber bottle.
 */
export function glassTint(transmittance: [number, number, number]): THREE.ShaderMaterial {
  const key = transmittance.join();
  let m = tints.get(key);
  if (!m) {
    m = new THREE.ShaderMaterial({
      uniforms: { uT: { value: new THREE.Vector3(...transmittance) } },
      vertexShader: `varying vec3 vN; varying vec3 vV;
        void main() { vec4 mv = modelViewMatrix * vec4( position, 1.0 ); vN = normalMatrix * normal; vV = -mv.xyz; gl_Position = projectionMatrix * mv; }`,
      fragmentShader: `uniform vec3 uT; varying vec3 vN; varying vec3 vV;
        void main() { float nv = abs( dot( normalize( vN ), normalize( vV ) ) ); gl_FragColor = vec4( pow( uT, vec3( min( 1.0 / max( nv, 0.25 ), 2.6 ) ) ), 1.0 ); }`,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
      forceSinglePass: true,
      blending: THREE.CustomBlending,
      blendEquation: THREE.AddEquation,
      blendSrc: THREE.ZeroFactor,
      blendDst: THREE.SrcColorFactor,
      blendSrcAlpha: THREE.ZeroFactor,
      blendDstAlpha: THREE.OneFactor,
    });
    tints.set(key, m);
  }
  return m;
}

/** Sets the apparent colour (that of the full chord) of a `clearLiquid`; water itself takes a trace of red. */
export function tintLiquid(m: THREE.Material, c: THREE.Color) {
  const { k, R } = m.userData.absorb as { k: THREE.Vector3; R: number };
  const at = (v: number, w: number) => (-Math.log(THREE.MathUtils.clamp(v, 0.01, 0.995)) + w * Math.min(1, R)) / (2 * R);
  k.set(at(c.r, 0.05), at(c.g, 0.02), at(c.b, 0.012));
}

/**
 * A clear body of liquid of radius `R` with no chemistry of its own (a full bottle, a pour stream, a drop): refracts the scene
 * and filters it with the apparent colour `hex` over the chord. `walled` = it stands behind glass, which does the reflecting.
 */
export function clearLiquid(hex: string, R: number, walled: boolean, ior = 1.333): THREE.MeshPhysicalMaterial {
  const m = new THREE.MeshPhysicalMaterial({ color: 0x000000, roughness: 0.02, metalness: 0, ior, transparent: true, depthWrite: false });
  const k = new THREE.Vector3();
  m.userData.absorb = { k, R };
  tintLiquid(m, new THREE.Color(hex));
  m.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, FRAME);
    shader.uniforms.uK = { value: k };
    shader.uniforms.uR = { value: R };
    shader.uniforms.uIorL = { value: ior };
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vGW;')
      .replace('#include <project_vertex>', '#include <project_vertex>\nvGW = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\nvarying vec3 vGW;\nuniform vec3 uK;\nuniform float uR;\nuniform float uIorL;\n${SCENE_THROUGH_GLSL}`)
      .replace(
        '#include <opaque_fragment>',
        `{
          vec3 glN = inverseTransformDirection( normalize( normal ), viewMatrix );
          vec3 glD = normalize( vGW - cameraPosition );
          float nv = clamp( -dot( glN, glD ), 0.02, 1.0 );
          float ti = acos( nv );
          float tr = asin( sin( ti ) / uIorL );
          float chord = 2.0 * uR * cos( tr );
          vec3 glM = normalize( -glN - dot( -glN, glD ) * glD + 1e-5 );
          float dev = 2.0 * ( ti - tr );
          vec3 glB = glD * cos( dev ) + glM * sin( dev );
          vec3 glE = vec3( 0.0 );
          #ifdef USE_ENVMAP
            glE = textureCubeUV( envMap, envMapRotation * labBoxDir( vGW, glB ), 0.05 ).rgb * envMapIntensity;
          #endif
          vec3 seen = labSceneThrough( vGW + glB * chord, glB, 20.0, 0.7, glE ) * exp( -uK * chord );
          vec3 glSpec = max( outgoingLight - totalDiffuse, vec3( 0.0 ) ) * ${walled ? '( glN.y > 0.7 ? 1.0 : 0.15 )' : '1.0'};
          gl_FragColor = vec4( seen + glSpec, 1.0 );
        }`
      );
  };
  m.customProgramCacheKey = () => (walled ? 'clear_liquid_walled' : 'clear_liquid');
  return m;
}

/**
 * Create the far/near glass meshes for a geometry. Returns the near mesh (with the far mesh as a child so that
 * toggling visibility of the returned mesh hides both).
 */
export function createGlassMesh(
  geo: THREE.BufferGeometry,
  pair: [THREE.Material, THREE.Material] = clearGlass()
): { near: THREE.Mesh; far: THREE.Mesh } {
  const near = new THREE.Mesh(geo, pair[1]);
  const far = new THREE.Mesh(geo, pair[0]);
  near.renderOrder = 5;
  far.renderOrder = 1;
  near.add(far);
  return { near, far };
}

let polyPair: [THREE.MeshPhysicalMaterial, THREE.MeshPhysicalMaterial] | null = null;
/** Shared translucent polypropylene [far, near] (centrifuge tubes): milky, soft reflections. */
export function polyGlass(): [THREE.MeshPhysicalMaterial, THREE.MeshPhysicalMaterial] {
  if (!polyPair) {
    const o: Partial<GlassOptions> = {
      tint: 0xeef1f2,
      baseAlpha: 0.2,
      edgeTint: [0.8, 0.84, 0.86],
      rim: 0.35,
      roughness: 0.34,
    };
    polyPair = [makeGlassMaterial(true, o), makeGlassMaterial(false, o)];
  }
  return polyPair;
}

const solidMats = new Map<string, THREE.MeshStandardMaterial>();
/** Shared opaque glaze / plastic for porcelain dishes, Büchner funnels, weigh boats. */
export function solidShellMaterial(kind: 'porcelain' | 'plastic'): THREE.MeshStandardMaterial {
  let m = solidMats.get(kind);
  if (!m) {
    m =
      kind === 'porcelain'
        ? new THREE.MeshStandardMaterial({ color: 0xf1efe8, roughness: 0.22, metalness: 0, side: THREE.DoubleSide })
        : new THREE.MeshStandardMaterial({ color: 0xeeeeea, roughness: 0.55, metalness: 0, side: THREE.DoubleSide });
    solidMats.set(kind, m);
  }
  return m;
}

/**
 * Same shape as `createGlassMesh` for opaque shells: the returned "far" half is an invisible child so that code that
 * toggles / re-orders `near` and `near.children[0]` keeps working.
 */
export function createSolidMesh(geo: THREE.BufferGeometry, kind: 'porcelain' | 'plastic'): { near: THREE.Mesh; far: THREE.Mesh } {
  const near = new THREE.Mesh(geo, solidShellMaterial(kind));
  near.castShadow = true;
  near.receiveShadow = true;
  const far = new THREE.Mesh(geo, solidShellMaterial(kind));
  far.visible = false;
  far.raycast = () => {};
  near.add(far);
  return { near, far };
}
