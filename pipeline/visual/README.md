# The lab room: model, light, reflections

Everything the app shows that is not an instrument, a vessel or a reagent is built here in Blender from the app's own layout
constants, lit once with path tracing, and shipped as files in `web/public/lab/`. Rebuild only when the room, the layout
(`web/src/bench/layout.ts`) or the outline of an instrument changes.

| Output | Content |
|---|---|
| `room.glb` | geometry and textures (webp, meshopt). Parts `roomA` / `roomB` carry a second uv set for the lightmaps, `roomV` light per vertex, `roomN` lamps and glass |
| `light_a.webp`, `light_b.webp` | irradiance of the room / of the benches, divided by `meta.json` `lightmapA` / `lightmapB`, sRGB coded |
| `reflect_wet.webp`, `reflect_isle.webp` | panoramas (equirectangular) seen from the wet bench and from the analytical bench, log2 coded over `meta.json` `log2` |
| `outside.webp` | the view through the windows, same coding |

Radiances are Cycles', irradiances are pi times its colourless diffuse bake, which is what three.js expects.

## Building

```bash
W=/path/to/workdir                                   # several hundred MB, never committed
python -m venv $W/venv && $W/venv/bin/pip install bpy numpy pillow scipy
$W/venv/bin/python pipeline/visual/fetch_assets.py $W      # CC0 textures, models, sky (Poly Haven, ambientCG)
(cd web && npx vite --port 3000 --host 127.0.0.1) &
node pipeline/visual/dump_instruments.mjs $W/instruments.json             # the instruments as the app builds them, as shadow casters
$W/venv/bin/python pipeline/visual/textures.py $W          # tiles, terrazzo, oak, signs ...
for s in scene lightA lightB vertex panowet panoisle export; do $W/venv/bin/python pipeline/visual/bake.py $W $s; done
(cd $W && npm i @gltf-transform/core@4 @gltf-transform/extensions@4 @gltf-transform/functions@4 sharp meshoptimizer)
node pipeline/visual/pack.mjs $W
```

`bake.py` takes a quality factor as its third argument (samples; 0.35 to 0.5 was used for the shipped files: 4 CPU cores, about
half an hour) and denoises with the Open Image Denoise command line tool unpacked in `$W/../oidn/`.

`room.py` holds the model (one class, one method per piece of furniture), `light.py` the sky, the ceiling panels and the render
settings. Units are centimetres in the app's axes; `P()` turns them into Blender's.
