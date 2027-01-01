// Compresses WORKDIR/bake/room.glb into web/public/lab/room.glb: textures to webp, geometry quantised and meshopt coded.
//   cd WORKDIR && npm i @gltf-transform/core@4 @gltf-transform/extensions@4 @gltf-transform/functions@4 sharp meshoptimizer && node .../pack.mjs WORKDIR
import { createRequire } from 'node:module';
import path from 'node:path';
import { statSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

const work = path.resolve(process.argv[2]);
const require = createRequire(path.join(work, 'x.js'));
const load = (m) => import(pathToFileURL(require.resolve(m)).href);
const { NodeIO } = await load('@gltf-transform/core');
const { ALL_EXTENSIONS, EXTMeshoptCompression } = await load('@gltf-transform/extensions');
const { dedup, prune, quantize, reorder, textureCompress, weld } = await load('@gltf-transform/functions');
const { MeshoptEncoder, MeshoptDecoder } = await load('meshoptimizer');
const sharp = (await load('sharp')).default;
await MeshoptEncoder.ready;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });
const doc = await io.read(path.join(work, 'bake/room.glb'));
await doc.transform(
  dedup(),
  prune({ keepAttributes: true }),
  weld(),
  reorder({ encoder: MeshoptEncoder }),
  quantize({ quantizePosition: 16, quantizeTexcoord: 16, quantizeNormal: 10, quantizeColor: 8, quantizationVolume: 'mesh' }),
  textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [1024, 1024], quality: 84, slots: /^(?!normalTexture)/ }),
  textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [1024, 1024], quality: 88, slots: /normalTexture/ })
);
doc.createExtension(EXTMeshoptCompression).setRequired(true).setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.FILTER });
const out = path.join(path.dirname(fileURLToPath(import.meta.url)), '../../web/public/lab/room.glb');
await io.write(out, doc);
for (const t of doc.getRoot().listTextures()) console.log(t.getName() || t.getURI(), t.getSize()?.join('x'), Math.round(t.getImage().byteLength / 1024) + ' kB');
console.log('room.glb', Math.round(statSync(out).size / 1024), 'kB');
