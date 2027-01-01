// Dumps the layout constants and the bench instruments (plain triangle soups) of the running app (npm run dev). room.py places
// the room by the constants and uses the instruments as occluders of the bake, so the lightmaps carry their contact shadows.
// Usage: node pipeline/visual/dump_instruments.mjs OUT.json [http://localhost:3000/]
import { createRequire } from 'node:module';
import { writeFileSync } from 'node:fs';
const require = createRequire(import.meta.url);
let pw;
try { pw = require('playwright'); } catch { pw = require('/opt/node22/lib/node_modules/playwright'); }
const [, , out, url = 'http://localhost:3000/'] = process.argv;
const b = await pw.chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const p = await b.newPage({ viewport: { width: 320, height: 200 } });
await p.goto(url);
await p.waitForFunction(() => window.__rc && !document.getElementById('loading'), null, { timeout: 240000 });
const data = await p.evaluate(async () => {
  const L = await import('/src/bench/layout.ts');
  const R = await import('/src/bench/lab_room.ts');
  const layout = JSON.parse(JSON.stringify({ ...L, BENCH: R.BENCH, ANALYTICAL_BENCH: R.ANALYTICAL_BENCH, SHELF: R.SHELF }));
  const s = window.__rc.bench;
  const I = s.instruments;
  const r = (v) => Math.round(v * 1000) / 1000;
  const groups = {
    hotplate: I.hotPlate.group, phmeter: I.phMeter.group, balance: I.balance.group, burner: I.burner.group,
    electrochem: I.electrochem.group, spectro: I.spectrophotometer.group, nmr: I.nmr.group, magnet: I.nmr.cryoMagnet,
    ms: I.massSpec.group, titration: s.titration.group ?? s.titration.root,
  };
  s.workstations.forEach((w, i) => (groups['monitor' + i] = w.group));
  const res = [];
  for (const [name, g] of Object.entries(groups)) {
    if (!g) continue;
    g.updateWorldMatrix(true, true);
    g.traverseVisible((o) => {
      if (!o.isMesh || o.isInstancedMesh || !o.geometry?.attributes?.position) return;
      const m = Array.isArray(o.material) ? o.material[0] : o.material;
      if (!m || m.visible === false || m.transparent) return;
      const a = o.geometry.attributes.position;
      const v = o.position.clone();
      const pos = [];
      for (let i = 0; i < a.count; i++) { v.fromBufferAttribute(a, i).applyMatrix4(o.matrixWorld); pos.push(r(v.x), r(v.y), r(v.z)); }
      const idx = o.geometry.index ? Array.from(o.geometry.index.array) : Array.from({ length: a.count }, (_, i) => i);
      res.push({ group: name, pos, idx, color: m.color ? m.color.toArray().map(r) : [0.5, 0.5, 0.5], metal: m.metalness ?? 0, rough: m.roughness ?? 0.6 });
    });
  }
  return { layout, meshes: res };
});
writeFileSync(out, JSON.stringify(data));
console.log(data.meshes.length, 'meshes', [...new Set(data.meshes.map((d) => d.group))].join(' '));
await b.close();
