import { readFileSync } from 'node:fs';
import { beforeAll, describe, expect, it, vi } from 'vitest';

const read = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');
const app = read('static/app.js');
const client = read('static/engine/client.js');

// solve.ts imports data through Vite aliases only the esbuild config defines; this test never solves.
vi.mock('../vendor/poe2htc/src/lib/solve.ts', () => ({ runSolve: () => null }));

// The worker talks to `self`, `postMessage` and `fetch`; stand them in so its real handler runs.
const replies: any[] = [];
const self: { onmessage?: (e: { data: unknown }) => Promise<void> } = {};
let nextId = 1;
async function send(type: string, args?: unknown): Promise<any> {
  const id = nextId++;
  await self.onmessage!({ data: { id, type, args } });
  return replies.find((r) => r.id === id && !('progress' in r));
}
async function ok(type: string, args?: unknown): Promise<any> {
  const r = await send(type, args);
  expect(r.error).toBeUndefined();
  return r.result;
}

beforeAll(async () => {
  vi.stubGlobal('self', self);
  vi.stubGlobal('postMessage', (m: unknown) => replies.push(structuredClone(m)));
  vi.stubGlobal('fetch', async (url: string) => {
    const name = url.split('/').pop()!;
    return { ok: true, status: 200, json: async () => JSON.parse(read(`static/engine/data/${name}`)) };
  });
  await import('./worker.ts');
});

/** Fields the UI reads: each must still appear in app.js and be present in the worker's reply. */
function has(reply: object, fields: string[]) {
  for (const f of fields) {
    expect(app, `app.js no longer reads .${f}`).toMatch(new RegExp(`\\.${f}\\b`));
    expect(reply, f).toHaveProperty(f);
  }
}

describe('worker / UI message contract', () => {
  it('handles every message type the client sends', async () => {
    const types = [...client.matchAll(/(?:\bcall|\breq)\('(\w+)'/g)].map((m) => m[1]);
    expect(types).toContain('solve');
    const source = read('engine/worker.ts');
    const table = source.slice(source.indexOf('const handlers'), source.indexOf('self.onmessage'));
    for (const t of types) expect(table, t).toMatch(new RegExp(`^  ${t}: `, 'm'));
    expect((await send('nope')).error).toMatch(/Unknown engine request/);
  });

  it('the client offers every method app.js calls', () => {
    const called = [...app.matchAll(/(?:\beng(?:ine)?\.|await craftEngine\(\)\)\.)(\w+)\(/g)].map((m) => m[1]);
    expect(called.length).toBeGreaterThan(0);
    for (const name of called) expect(client, name).toMatch(new RegExp(`^    (?:${name}: |${name}\\()`, 'm'));
  });

  it('produces the reply fields the UI reads', async () => {
    const info = await ok('init');
    has(info, [...app.matchAll(/\bi\.(prices\w+|patch)\b/g)].map((m) => m[1]));

    const [hit] = await ok('searchBases', { q: 'vest', limit: 5 });
    has(hit, ['id', 'name']);
    const state = await ok('whiteState', { baseId: hit.id, level: 80 });
    expect(await ok('validate', { state })).toEqual([]);
    has(await ok('describe', { state }), ['baseGroup', 'rarity', 'prefixes', 'suffixes']);

    const rows = await ok('actions', { state });
    const row = rows.find((r: any) => r.available);
    has(row, ['id', 'label', 'kind', 'available', 'cost']);
    const res = await ok('outcomes', { state, action: row.id });
    has(res, ['available', 'kind', 'total', 'outcomes']);
    has(res.outcomes[0], ['label', 'probability', 'kind']);
    const blocked = rows.find((r: any) => !r.available);
    has(await ok('outcomes', { state, action: blocked.id }), ['reason']);

    const { mods } = await ok('eligibleMods', { state, filter: {} });
    has(mods[0], ['id', 'text']);
    const applied = await ok('apply', { state, action: row.id, chosen: { add: res.outcomes[0].add } });
    has(applied, applied.ok ? ['ok', 'state', 'cost', 'summary', 'probability'] : ['ok', 'error']);
  });

  // Known bug: EligibleMod has `tiers`, not `tier`, so the mod search shows "tier undefined".
  // Drop `.fails` once static/app.js (or core.ts) is fixed.
  it.fails('eligibleMods replies carry the tier the mod search shows', async () => {
    const [hit] = await ok('searchBases', { q: 'vest', limit: 1 });
    const state = await ok('whiteState', { baseId: hit.id, level: 80 });
    has((await ok('eligibleMods', { state, filter: {} })).mods[0], ['tier']);
  });
});
