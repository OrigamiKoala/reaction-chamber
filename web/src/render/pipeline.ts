import * as THREE from 'three';
import { FRAME } from './shared';

/**
 * The frame, in linear HDR:
 *   1. opaque objects into a multisampled half-float buffer with depth;
 *   2. ambient occlusion from the depth (half resolution), multiplied in -> `FRAME.uGrab`, mipmapped;
 *   3. a second multisampled buffer starts from that picture and its depth, the transparent objects are drawn on top; glass and
 *      liquids read the grab texture, so they refract the scene behind them;
 *   4. bloom, film curve (AgX), a slight vignette and grain -> canvas.
 * The quality steps down by itself on slow machines (`?quality=0..3` fixes it: 3 = everything).
 */

const QUAD_VS = `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4( position.xy, 0.0, 1.0 ); }`;

const AO_FS = `
varying vec2 vUv;
uniform sampler2D tDepth;
uniform vec2 uSize;      // full-resolution size
uniform vec2 uNF;
uniform vec2 uTan;       // tan of the half field of view (x, y)
uniform float uRadius;   // cm
float lin( vec2 uv ) { float z = texture2D( tDepth, uv ).r; return uNF.x * uNF.y / ( uNF.y - z * ( uNF.y - uNF.x ) ); }
vec3 pos( vec2 uv ) { return vec3( ( uv * 2.0 - 1.0 ) * uTan, -1.0 ) * lin( uv ); }
void main() {
  float d0 = lin( vUv );
  if ( d0 > uNF.y * 0.9 ) { gl_FragColor = vec4( 1.0, d0, 0.0, 1.0 ); return; }
  vec3 P = pos( vUv );
  vec2 px = 1.0 / uSize;
  vec3 r = pos( vUv + vec2( px.x, 0.0 ) ) - P, l = P - pos( vUv - vec2( px.x, 0.0 ) );
  vec3 u = pos( vUv + vec2( 0.0, px.y ) ) - P, b = P - pos( vUv - vec2( 0.0, px.y ) );
  vec3 N = normalize( cross( abs( r.z ) < abs( l.z ) ? r : l, abs( u.z ) < abs( b.z ) ? u : b ) );
  vec3 V = normalize( -P );
  vec2 cell = mod( floor( gl_FragCoord.xy ), 4.0 );
  float jitter = ( mod( cell.x * 4.0 + cell.y * 7.0 + cell.x * cell.y * 3.0, 16.0 ) + 0.5 ) / 16.0;
  float jr = fract( jitter * 7.13 + 0.37 );
  float scr = clamp( uRadius / ( d0 * uTan.y ) * 0.5, 2.0 * px.y, 0.18 );
  float vis = 0.0;
  for ( int s = 0; s < 3; s ++ ) {
    float a = ( float( s ) + jitter ) * 1.0471976;
    vec2 dir = vec2( cos( a ), sin( a ) );
    vec3 D = vec3( dir, 0.0 );
    vec3 oD = D - dot( D, V ) * V;
    vec3 ax = normalize( cross( D, V ) );
    vec3 pN = N - ax * dot( N, ax );
    float pl = length( pN );
    float n = sign( dot( oD, pN ) ) * acos( clamp( dot( pN, V ) / max( pl, 1e-4 ), -1.0, 1.0 ) );
    vec2 h = vec2( -1.0 );
    for ( int k = 0; k < 5; k ++ ) {
      float t = ( float( k ) + jr ) / 5.0;
      vec2 o = dir * t * t * scr * vec2( uTan.y / uTan.x, 1.0 ) + dir * px * 1.5;
      for ( int j = 0; j < 2; j ++ ) {
        vec3 w = pos( vUv + ( j == 0 ? -o : o ) ) - P;
        float len = length( w );
        float c = mix( dot( w / len, V ), -1.0, smoothstep( 0.4, 1.0, len / uRadius ) );
        if ( j == 0 ) h.x = max( h.x, c ); else h.y = max( h.y, c );
      }
    }
    float h0 = n + max( -acos( clamp( h.x, -1.0, 1.0 ) ) - n, -1.5707963 );
    float h1 = n + min( acos( clamp( h.y, -1.0, 1.0 ) ) - n, 1.5707963 );
    vis += pl * 0.25 * ( ( cos( n ) + 2.0 * h0 * sin( n ) - cos( 2.0 * h0 - n ) ) + ( cos( n ) + 2.0 * h1 * sin( n ) - cos( 2.0 * h1 - n ) ) );
  }
  gl_FragColor = vec4( clamp( vis / 3.0, 0.0, 1.0 ), d0, 0.0, 1.0 );
}`;

const APPLY_FS = `
varying vec2 vUv;
uniform sampler2D tColor;
uniform sampler2D tDepth;
uniform sampler2D tAO;
uniform vec2 uAOSize;
uniform vec2 uNF;
uniform float uAmount;
void main() {
  vec3 c = texture2D( tColor, vUv ).rgb;
  float ao = 1.0;
  if ( uAmount > 0.0 ) {
    float z = texture2D( tDepth, vUv ).r;
    float d = uNF.x * uNF.y / ( uNF.y - z * ( uNF.y - uNF.x ) );
    float s = 0.0, w = 0.0;
    vec2 px = 1.0 / uAOSize;
    vec2 base = ( floor( vUv * uAOSize - 0.5 ) + 0.5 ) * px;
    for ( int y = -1; y <= 2; y ++ ) for ( int x = -1; x <= 2; x ++ ) {
      vec2 t = texture2D( tAO, base + vec2( x, y ) * px ).rg;
      float k = exp( -abs( t.g - d ) / ( 0.02 * d ) ) + 1e-4;
      s += t.r * k; w += k;
    }
    ao = mix( 1.0, s / w, uAmount );
    // light bounces inside a crevice: a bright surface is darkened less, and toward its own colour
    vec3 al = clamp( c * 0.45, 0.0, 0.8 );
    vec3 a = 2.0404 * al - 0.3324, b = -4.7951 * al + 0.6417, e = 2.7552 * al + 0.6903;
    c *= max( vec3( ao ), ( ( ao * a + b ) * ao + e ) * ao );
  }
  gl_FragColor = vec4( min( c, vec3( 200.0 ) ), 1.0 );
}`;

const COPY_DEPTH_FS = `
varying vec2 vUv;
uniform sampler2D tColor;
uniform sampler2D tDepth;
void main() { gl_FragColor = vec4( texture2D( tColor, vUv ).rgb, 1.0 ); gl_FragDepth = texture2D( tDepth, vUv ).r; }`;

const DOWN_FS = `
varying vec2 vUv;
uniform sampler2D tColor;
uniform vec2 uPx;
uniform float uFirst;
vec3 s( float x, float y ) { return texture2D( tColor, vUv + vec2( x, y ) * uPx ).rgb; }
float k( vec3 c ) { return uFirst > 0.5 ? 1.0 / ( 1.0 + max( c.r, max( c.g, c.b ) ) ) : 1.0; }
void main() {
  vec3 a = ( s( -2.0, -2.0 ) + s( 0.0, -2.0 ) + s( -2.0, 0.0 ) + s( 0.0, 0.0 ) ) * 0.25;
  vec3 b = ( s( 2.0, -2.0 ) + s( 0.0, -2.0 ) + s( 2.0, 0.0 ) + s( 0.0, 0.0 ) ) * 0.25;
  vec3 c = ( s( -2.0, 2.0 ) + s( 0.0, 2.0 ) + s( -2.0, 0.0 ) + s( 0.0, 0.0 ) ) * 0.25;
  vec3 d = ( s( 2.0, 2.0 ) + s( 0.0, 2.0 ) + s( 2.0, 0.0 ) + s( 0.0, 0.0 ) ) * 0.25;
  vec3 e = ( s( -1.0, -1.0 ) + s( 1.0, -1.0 ) + s( -1.0, 1.0 ) + s( 1.0, 1.0 ) ) * 0.25;
  vec4 w = vec4( k( a ), k( b ), k( c ), k( d ) ) * 0.125;
  float we = k( e ) * 0.5;
  gl_FragColor = vec4( ( a * w.x + b * w.y + c * w.z + d * w.w + e * we ) / ( w.x + w.y + w.z + w.w + we ), 1.0 );
}`;

const UP_FS = `
varying vec2 vUv;
uniform sampler2D tColor;
uniform vec2 uPx;
uniform float uGain;
vec3 s( float x, float y ) { return texture2D( tColor, vUv + vec2( x, y ) * uPx ).rgb; }
void main() {
  vec3 c = s( 0.0, 0.0 ) * 4.0 + ( s( -1.0, 0.0 ) + s( 1.0, 0.0 ) + s( 0.0, -1.0 ) + s( 0.0, 1.0 ) ) * 2.0 + s( -1.0, -1.0 ) + s( 1.0, -1.0 ) + s( -1.0, 1.0 ) + s( 1.0, 1.0 );
  gl_FragColor = vec4( c / 16.0 * uGain, 1.0 );
}`;

/** AgX with a mild contrast look; expects linear sRGB, returns display-referred linear sRGB. */
export const FILM_GLSL = `
vec3 labFilm( vec3 color, float exposure ) {
  const mat3 IN = mat3( 0.842479062253094, 0.0423282422610123, 0.0423756549057051, 0.0784335999999992, 0.878468636469772, 0.0784336, 0.0792237451477643, 0.0791661274605434, 0.879142973793104 );
  const mat3 OUT = mat3( 1.19687900512017, -0.0528968517574562, -0.0529716355144438, -0.0980208811401368, 1.15190312990417, -0.0980434501171241, -0.0990297440797205, -0.0989611768448433, 1.15107367264116 );
  vec3 v = IN * max( color * exposure, vec3( 0.0 ) );
  v = clamp( ( log2( max( v, 1e-10 ) ) + 12.47393 ) / 16.5, 0.0, 1.0 );
  vec3 x2 = v * v, x4 = x2 * x2;
  v = 15.5 * x4 * x2 - 40.14 * x4 * v + 31.96 * x4 - 6.868 * x2 * v + 0.4298 * x2 + 0.1191 * v - 0.00232;
  float l = dot( v, vec3( 0.2126, 0.7152, 0.0722 ) );
  v = pow( max( v, 0.0 ), vec3( 1.18 ) );
  v = mix( vec3( pow( max( l, 0.0 ), 1.18 ) ), v, 1.16 );
  return pow( max( OUT * v, 0.0 ), vec3( 2.2 ) );
}
vec3 labEncode( vec3 c ) { c = clamp( c, 0.0, 1.0 ); return mix( 12.92 * c, 1.055 * pow( c, vec3( 1.0 / 2.4 ) ) - 0.055, step( 0.0031308, c ) ); }
`;

const FINAL_FS = `
varying vec2 vUv;
uniform sampler2D tColor;
uniform sampler2D tBloom;
uniform float uBloom;
uniform float uNorm;
uniform float uExposure;
uniform float uSeed;
${FILM_GLSL}
float h( vec2 p ) { vec3 q = fract( vec3( p.xyx ) * 0.1031 ); q += dot( q, q.yzx + 33.33 ); return fract( ( q.x + q.y ) * q.z ); }
void main() {
  vec3 c = mix( texture2D( tColor, vUv ).rgb, texture2D( tBloom, vUv ).rgb * uNorm, uBloom );
  vec2 q = vUv - 0.5;
  c *= 1.0 - 0.32 * dot( q, q ) * ( 1.0 + dot( q, q ) );
  vec3 o = labEncode( labFilm( c, uExposure ) );
  float n = h( gl_FragCoord.xy + uSeed ) + h( gl_FragCoord.xy + uSeed + 17.3 ) - 1.0;
  gl_FragColor = vec4( o + n * ( 1.2 / 255.0 + 0.006 * ( 1.0 - o ) * o * 4.0 * 0.5 ), 1.0 );
}`;

interface Tier {
  dpr: number;
  samples: number;
  ao: boolean;
  bloom: number;
  shadow: number;
}
const TIERS: Tier[] = [
  { dpr: 0.75, samples: 0, ao: false, bloom: 3, shadow: 1024 },
  { dpr: 1, samples: 2, ao: false, bloom: 4, shadow: 1024 },
  { dpr: 1.25, samples: 4, ao: true, bloom: 5, shadow: 2048 },
  { dpr: 2, samples: 4, ao: true, bloom: 5, shadow: 2048 },
];

export interface PipelineOptions {
  exposure?: number;
  /** Reach of the ambient occlusion, world units. */
  aoRadius?: number;
  /** Follows the quality the bench has settled on instead of measuring its own frame times. */
  follow?: boolean;
}

/** Quality of the bench's pipeline, which the smaller views follow. */
let benchTier = 3;

export class RenderPipeline {
  public exposure: number;
  private tier = 3;
  private fixed = false;
  private w = 1;
  private h = 1;
  private size = new THREE.Vector2();
  private opaque!: THREE.WebGLRenderTarget;
  private grab!: THREE.WebGLRenderTarget;
  private full!: THREE.WebGLRenderTarget;
  private ao: THREE.WebGLRenderTarget | null = null;
  private mips: THREE.WebGLRenderTarget[] = [];
  private quad: THREE.Mesh;
  private quadScene = new THREE.Scene();
  private quadCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private mAO = this.pass(AO_FS, { tDepth: null, uSize: new THREE.Vector2(), uNF: new THREE.Vector2(), uTan: new THREE.Vector2(), uRadius: 9 });
  private mApply = this.pass(APPLY_FS, { tColor: null, tDepth: null, tAO: null, uAOSize: new THREE.Vector2(), uNF: new THREE.Vector2(), uAmount: 0.85 });
  private mCopy = this.pass(COPY_DEPTH_FS, { tColor: null, tDepth: null }, true);
  private mDown = this.pass(DOWN_FS, { tColor: null, uPx: new THREE.Vector2(), uFirst: 0 });
  private mUp = this.pass(UP_FS, { tColor: null, uPx: new THREE.Vector2(), uGain: 1 });
  private mFinal = this.pass(FINAL_FS, { tColor: null, tBloom: null, uBloom: 0.05, uNorm: 1, uExposure: 1, uSeed: 0 });
  private moved: THREE.Object3D[] = [];
  private slow = { n: 0, sum: 0, wait: 40 };

  /** `onResolution(height, shadowMapSize)` runs whenever the internal buffer size or the quality changes. */
  constructor(private renderer: THREE.WebGLRenderer, private onResolution: (heightPx: number, shadowMap: number) => void, private opts: PipelineOptions = {}) {
    this.exposure = opts.exposure ?? 0.76;
    this.mAO.uniforms.uRadius.value = opts.aoRadius ?? 9;
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.autoClear = false;
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.mCopy);
    this.quad.frustumCulled = false;
    this.quadScene.add(this.quad);
    const asked = new URLSearchParams(location.search).get('quality');
    if (asked !== null && asked !== '' && TIERS[Number(asked)]) {
      this.tier = Number(asked);
      this.fixed = true;
    }
    if (opts.follow) this.tier = benchTier;
    else benchTier = this.tier;
  }

  private pass(fs: string, u: Record<string, unknown>, depth = false): THREE.ShaderMaterial {
    const uniforms: Record<string, THREE.IUniform> = {};
    for (const [k, v] of Object.entries(u)) uniforms[k] = { value: v };
    const m = new THREE.ShaderMaterial({ vertexShader: QUAD_VS, fragmentShader: fs, uniforms, depthTest: depth, depthWrite: depth, toneMapped: false });
    if (depth) m.depthFunc = THREE.AlwaysDepth;
    return m;
  }

  /** CSS pixels. */
  public setSize(w: number, h: number) {
    this.w = w;
    this.h = h;
    if (this.opts.follow) this.tier = benchTier;
    const t = TIERS[this.tier];
    const r = this.renderer;
    // at most ~3.7 Mpixel in the HDR buffers, whatever the screen
    const ratio = Math.min(window.devicePixelRatio || 1, t.dpr, Math.sqrt(3.7e6 / Math.max(1, w * h)));
    r.setPixelRatio(ratio);
    r.setSize(w, h, !this.opts.follow);
    r.getDrawingBufferSize(this.size);
    const W = Math.max(2, this.size.x);
    const H = Math.max(2, this.size.y);
    this.disposeTargets();
    const hdr = { type: THREE.HalfFloatType, format: THREE.RGBAFormat, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter };
    const depthTex = new THREE.DepthTexture(W, H, THREE.UnsignedIntType);
    depthTex.minFilter = depthTex.magFilter = THREE.NearestFilter;
    this.opaque = new THREE.WebGLRenderTarget(W, H, { ...hdr, samples: t.samples, depthTexture: depthTex });
    this.grab = new THREE.WebGLRenderTarget(W, H, { ...hdr, depthBuffer: false, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter });
    this.full = new THREE.WebGLRenderTarget(W, H, { ...hdr, samples: t.samples, resolveDepthBuffer: false });
    if (t.ao) this.ao = new THREE.WebGLRenderTarget(W >> 1, H >> 1, { type: THREE.HalfFloatType, format: THREE.RGFormat, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false });
    for (let i = 1; i <= t.bloom; i++) this.mips.push(new THREE.WebGLRenderTarget(Math.max(2, W >> i), Math.max(2, H >> i), { ...hdr, depthBuffer: false }));
    this.onResolution(H, t.shadow);
  }

  private disposeTargets() {
    this.opaque?.depthTexture?.dispose();
    for (const t of [this.opaque, this.grab, this.full, this.ao, ...this.mips]) t?.dispose();
    this.ao = null;
    this.mips = [];
  }

  private draw(m: THREE.ShaderMaterial, to: THREE.WebGLRenderTarget | null) {
    this.quad.material = m;
    this.renderer.setRenderTarget(to);
    this.renderer.render(this.quadScene, this.quadCam);
  }

  /** Frame times decide the quality: three slow second-long windows in a row are needed to lose a step, steps are never regained. */
  public measure(dt: number) {
    if (this.fixed || this.opts.follow || this.tier === 0 || document.hidden || dt > 0.6) return;
    const s = this.slow;
    if (s.wait > 0) {
      s.wait--;
      return;
    }
    s.n++;
    s.sum += dt;
    if (s.sum < 1.5) return;
    const fps = s.n / s.sum;
    s.n = s.sum = 0;
    if (fps < 27) {
      benchTier = --this.tier;
      s.wait = 20;
      this.setSize(this.w, this.h);
    }
  }

  public render(scene: THREE.Scene, camera: THREE.PerspectiveCamera, time: number) {
    const r = this.renderer;
    // transparent things move to layer 1 for the duration of the frame (raycasters keep seeing everything on layer 0)
    const moved = this.moved;
    moved.length = 0;
    scene.traverseVisible((o) => {
      const mat = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
      if (!mat) return;
      if (Array.isArray(mat) ? mat.some((m) => m.transparent) : mat.transparent) {
        o.layers.set(1);
        moved.push(o);
      }
    });
    FRAME.uGrab.value = this.grab.texture;
    FRAME.uGrabDepth.value = this.opaque.depthTexture;
    FRAME.uGrabSize.value.copy(this.size);
    const nf = FRAME.uNearFar.value.set(camera.near, camera.far);

    camera.layers.set(0);
    r.setRenderTarget(this.opaque);
    r.clear();
    r.render(scene, camera);
    FRAME.uViewProj.value.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);

    const depth = this.opaque.depthTexture;
    if (this.ao) {
      const u = this.mAO.uniforms;
      u.tDepth.value = depth;
      u.uSize.value.copy(this.size);
      u.uNF.value.copy(nf);
      const ty = Math.tan((camera.fov * Math.PI) / 360);
      u.uTan.value.set(ty * camera.aspect, ty);
      this.draw(this.mAO, this.ao);
    }
    const a = this.mApply.uniforms;
    a.tColor.value = this.opaque.texture;
    a.tDepth.value = depth;
    a.tAO.value = this.ao?.texture ?? null;
    a.uNF.value.copy(nf);
    if (this.ao) a.uAOSize.value.set(this.ao.width, this.ao.height);
    a.uAmount.value = this.ao ? 0.85 : 0;
    this.draw(this.mApply, this.grab);

    this.mCopy.uniforms.tColor.value = this.grab.texture;
    this.mCopy.uniforms.tDepth.value = depth;
    this.draw(this.mCopy, this.full);

    FRAME.uHasGrab.value = 1;
    camera.layers.set(1);
    const auto = scene.matrixWorldAutoUpdate;
    const shadows = r.shadowMap.needsUpdate;
    const bg = scene.background;
    scene.matrixWorldAutoUpdate = false;
    scene.background = null;
    r.shadowMap.needsUpdate = false;
    for (const l of this.lights(scene)) l.layers.enable(1);
    r.render(scene, camera);
    scene.matrixWorldAutoUpdate = auto;
    scene.background = bg;
    r.shadowMap.needsUpdate = shadows;
    FRAME.uHasGrab.value = 0;
    camera.layers.set(0);
    for (const o of moved) o.layers.set(0);

    // bloom pyramid
    const d = this.mDown.uniforms;
    let src = this.full;
    for (let i = 0; i < this.mips.length; i++) {
      d.tColor.value = src.texture;
      d.uPx.value.set(1 / src.width, 1 / src.height);
      d.uFirst.value = i === 0 ? 1 : 0;
      this.draw(this.mDown, this.mips[i]);
      src = this.mips[i];
    }
    const u = this.mUp;
    u.blending = THREE.CustomBlending;
    u.blendEquation = THREE.AddEquation;
    u.blendSrc = THREE.OneFactor;
    u.blendDst = THREE.SrcAlphaFactor;
    u.transparent = true;
    for (let i = this.mips.length - 1; i > 0; i--) {
      u.uniforms.tColor.value = this.mips[i].texture;
      u.uniforms.uPx.value.set(1 / this.mips[i].width, 1 / this.mips[i].height);
      u.uniforms.uGain.value = 0.9;
      this.draw(u, this.mips[i - 1]);
    }
    const f = this.mFinal.uniforms;
    f.tColor.value = this.full.texture;
    f.tBloom.value = this.mips[0].texture;
    let total = 0;
    for (let i = 0; i < this.mips.length; i++) total += 0.9 ** i;
    f.uBloom.value = 0.05;
    f.uNorm.value = 1 / total;
    f.uExposure.value = this.exposure;
    f.uSeed.value = (time * 60) % 97;
    this.draw(this.mFinal, null);
  }

  private lightList: THREE.Light[] = [];
  private lights(scene: THREE.Scene): THREE.Light[] {
    this.lightList.length = 0;
    scene.traverse((o) => {
      if ((o as THREE.Light).isLight) this.lightList.push(o as THREE.Light);
    });
    return this.lightList;
  }

  public dispose() {
    this.disposeTargets();
    for (const m of [this.mAO, this.mApply, this.mCopy, this.mDown, this.mUp, this.mFinal]) m.dispose();
    this.quad.geometry.dispose();
  }
}
