import * as THREE from 'three';

/**
 * What the render pipeline hands to the transparent materials (glass, liquids, bubbles): the finished opaque part of the frame
 * as a mipmapped HDR texture, its depth, and the buffer size. `uHasGrab` stays 0 where no pipeline runs (tests, other canvases):
 * the materials then fall back to the reflection panorama.
 */
export const FRAME = {
  uGrab: { value: null as THREE.Texture | null },
  uGrabDepth: { value: null as THREE.Texture | null },
  uGrabSize: { value: new THREE.Vector2(1, 1) },
  uNearFar: { value: new THREE.Vector2(1, 100) },
  uViewProj: { value: new THREE.Matrix4() },
  uHasGrab: { value: 0 },
};

/**
 * vec3 labSceneThrough(p, d, guess, blur, fallback): radiance arriving at world point p from direction d. Looks it up on the
 * screen (two refinement steps against the depth buffer) and returns the fallback where the ray leaves the screen or runs
 * behind something nearer.
 */
export const SCENE_THROUGH_GLSL = `
uniform sampler2D uGrab;
uniform sampler2D uGrabDepth;
uniform vec2 uGrabSize;
uniform vec2 uNearFar;
uniform mat4 uViewProj;
uniform float uHasGrab;
float labLinearDepth( float z ) { return uNearFar.x * uNearFar.y / ( uNearFar.y - z * ( uNearFar.y - uNearFar.x ) ); }
vec3 labSceneThrough( vec3 p, vec3 d, float guess, float blur, vec3 fallback ) {
  if ( uHasGrab < 0.5 ) return fallback;
  float t = guess;
  vec2 uv = vec2( 0.5 );
  float w = 1.0;
  for ( int i = 0; i < 3; i ++ ) {
    vec4 c = uViewProj * vec4( p + d * t, 1.0 );
    if ( c.w < uNearFar.x ) return fallback;
    uv = c.xy / c.w * 0.5 + 0.5;
    if ( i == 2 ) break;
    float s = labLinearDepth( texture2D( uGrabDepth, clamp( uv, 0.001, 0.999 ) ).r );
    // move along the ray to where its view depth matches the depth seen there
    vec4 c0 = uViewProj * vec4( p, 1.0 );
    float perT = ( c.w - c0.w ) / max( t, 1e-3 );
    if ( perT > 0.05 ) t = clamp( ( s - c0.w ) / perT, 1.5, 600.0 );
  }
  float seen = labLinearDepth( texture2D( uGrabDepth, clamp( uv, 0.001, 0.999 ) ).r );
  float own = ( uViewProj * vec4( p, 1.0 ) ).w;
  w *= smoothstep( -3.0, 0.0, seen - own );
  vec2 e = min( uv, 1.0 - uv );
  w *= smoothstep( -0.005, 0.05, min( e.x, e.y ) );
  if ( w <= 0.0 ) return fallback;
  return mix( fallback, textureLod( uGrab, clamp( uv, 0.001, 0.999 ), blur ).rgb, w );
}
`;
