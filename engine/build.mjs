// npm run build:engine
// Bundles engine/worker.ts (with the vendored POE2_HTC engine) into static/engine/worker.js, copies the
// client, and writes the shipped patch data to static/engine/data/ (minified; mods.json projected
// with upstream's own shipModsJson, exactly what POE2_HTC itself serves).

import { build } from 'esbuild';
import { copyFileSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const vendor = join(root, 'vendor', 'poe2htc');
const out = join(root, 'static', 'engine');
const patch = JSON.parse(readFileSync(join(vendor, 'data', 'shipped-patch.json'), 'utf8')).patch;
const patchDir = join(vendor, 'data', 'patches', patch);

mkdirSync(join(out, 'data'), { recursive: true });

// Upstream's Vite-only `@shipped/*.json?url` imports live in src/lib/engine.ts, which solve.ts imports
// for its compute functions. Only `loadEngine` reads those URLs and we never call it (worker.ts loads
// the data itself), so they become a URL that fails loudly if anything ever fetches it.
const noShipped = {
  name: 'no-shipped',
  setup(b) {
    b.onResolve({ filter: /^@shipped\// }, (a) => ({ path: a.path, namespace: 'no-shipped' }));
    b.onLoad({ filter: /.*/, namespace: 'no-shipped' }, (a) => ({
      contents: `export default ${JSON.stringify(`about:invalid#loadEngine-is-not-used:${a.path}`)};`,
      loader: 'js',
    }));
  },
};

await build({
  entryPoints: [join(root, 'engine', 'worker.ts')],
  outfile: join(out, 'worker.js'),
  bundle: true,
  format: 'esm',
  platform: 'browser',
  target: 'es2022',
  minify: true,
  legalComments: 'none',
  banner: {
    js: '/* PoE2 Stash Assistant crafting engine. AGPL-3.0. Bundles POE2_HTC (AGPL-3.0, '
      + 'https://github.com/Dboire9/POE2_HTC). Source: engine/ and vendor/poe2htc/. */',
  },
  plugins: [noShipped],
  logLevel: 'warning',
});

copyFileSync(join(root, 'engine', 'client.js'), join(out, 'client.js'));

const { shipModsJson } = await import('../vendor/poe2htc/packages/engine/src/shipMods.ts');
const read = (n) => JSON.parse(readFileSync(join(patchDir, n), 'utf8'));
writeFileSync(join(out, 'data', 'mods.json'), shipModsJson(read('mods.json')));
writeFileSync(join(out, 'data', 'base_items.json'), JSON.stringify(read('base_items.json')));
writeFileSync(join(out, 'data', 'prices.json'), JSON.stringify(read('prices.json')));

const kb = (p) => `${(statSync(p).size / 1024).toFixed(0)} KB`;
for (const f of ['worker.js', 'client.js', 'data/mods.json', 'data/base_items.json', 'data/prices.json']) {
  console.log(`${f.padEnd(22)} ${kb(join(out, f))}`);
}
console.log(`patch ${patch}`);
