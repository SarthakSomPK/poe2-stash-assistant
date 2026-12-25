import { existsSync, readFileSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import { describe, expect, it } from 'vitest';

const path = (p: string) => fileURLToPath(new URL(`../${p}`, import.meta.url));

/** Every import left in a built file, as esbuild parses it. */
async function importsOf(file: string): Promise<string[]> {
  const out = await build({
    entryPoints: [path(file)], bundle: true, write: false, metafile: true, format: 'esm', logLevel: 'silent',
    plugins: [{ name: 'keep', setup: (b) => b.onResolve({ filter: /.*/ }, (a) => (a.kind === 'entry-point' ? null : { path: a.path, external: true })) }],
  });
  return Object.values(out.metafile.inputs).flatMap((i) => i.imports.map((m) => m.path));
}

describe('built engine bundle', () => {
  it.each(['static/engine/worker.js', 'static/engine/client.js'])('%s exists and imports nothing a browser cannot resolve', async (file) => {
    expect(statSync(path(file)).size).toBeGreaterThan(0);
    const imports = await importsOf(file);
    expect(imports.filter((s) => !/^(\.{1,2}\/|\/)/.test(s))).toEqual([]);
    expect(readFileSync(path(file), 'utf8')).not.toMatch(/["'`]node:[a-z]/);
  });

  it('ships every data file the worker fetches', () => {
    const names = [...readFileSync(path('engine/worker.ts'), 'utf8').matchAll(/fetchJson\('([^']+)'\)/g)].map((m) => m[1]);
    expect(names.length).toBeGreaterThan(0);
    for (const n of names) expect(existsSync(path(`static/engine/data/${n}`)), n).toBe(true);
  });
});
