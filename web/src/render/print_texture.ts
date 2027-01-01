import * as THREE from 'three';

/**
 * Sharp printed text (bottle labels, graduations, legends, displays).
 *
 * Two things blur a printed texture. Close up, it has fewer texels than the screen has pixels: draw it on a canvas with
 * enough pixels per cm (`scaledCanvas`, and the bottles' `setLabelDetail`). From further away it is minified, and the
 * trilinear filter mixes in a mip level that is too coarse: `sharpPrint` samples one mip level finer at four rotated-grid
 * points inside the pixel, which keeps the strokes crisp without shimmering when the camera moves.
 */

/** The renderer clamps this to what the GPU supports. */
export const PRINT_ANISOTROPY = 16;

export const SHARP_MAP_FRAGMENT = /* glsl */ `
#ifdef USE_MAP
  vec2 printDx = dFdx( vMapUv );
  vec2 printDy = dFdy( vMapUv );
  vec4 sampledDiffuseColor = 0.25 * (
    texture2D( map, vMapUv + 0.125 * printDx + 0.375 * printDy, -1.0 ) +
    texture2D( map, vMapUv - 0.125 * printDx - 0.375 * printDy, -1.0 ) +
    texture2D( map, vMapUv + 0.375 * printDx - 0.125 * printDy, -1.0 ) +
    texture2D( map, vMapUv - 0.375 * printDx + 0.125 * printDy, -1.0 ) );
  diffuseColor *= sampledDiffuseColor;
#endif
`;

/** Make a material's `map` a sharp print (see above). Returns the same material. */
export function sharpPrint<M extends THREE.MeshBasicMaterial | THREE.MeshStandardMaterial>(mat: M): M {
  if (mat.map) mat.map.anisotropy = PRINT_ANISOTROPY;
  mat.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', SHARP_MAP_FRAGMENT);
  };
  mat.customProgramCacheKey = () => 'sharp_print_v1';
  return mat;
}

/** Canvas with `scale` pixels per drawing unit: the drawing code keeps its w x h coordinates, the print gets finer. */
export function scaledCanvas(w: number, h: number, scale: number): { canvas: HTMLCanvasElement; ctx: CanvasRenderingContext2D | null } {
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext('2d');
  ctx?.setTransform(scale, 0, 0, scale, 0, 0);
  return { canvas, ctx };
}
