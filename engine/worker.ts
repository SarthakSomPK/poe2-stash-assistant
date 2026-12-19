/// <reference lib="webworker" />
// The crafting engine's Web Worker. It loads the patch data once (from ./data/, next to this file),
// then answers `{id, type, args}` requests with `{id, ok, result}` or `{id, ok: false, error}`.
// `solve` also posts `{id, progress}` messages; the client cancels a solve by terminating the worker.

import { runSolve, type SolveRequest } from '../vendor/poe2htc/src/lib/solve.ts';
import {
  actions, apply, describe, eligibleMods, getBase, info, makeEngine, outcomes, parseItem, searchBases,
  toExistingItem, whiteState, type Engine,
} from './core.ts';
import { validateState } from './validate.ts';

const dataUrl = (name: string): string => new URL(`./data/${name}`, import.meta.url).href;

async function fetchJson<T>(name: string): Promise<T> {
  const res = await fetch(dataUrl(name));
  if (!res.ok) throw new Error(`Couldn't load engine data ${name}: HTTP ${res.status}.`);
  return (await res.json()) as T;
}

let loading: Promise<Engine> | null = null;
function load(): Promise<Engine> {
  loading ??= Promise.all([fetchJson('mods.json'), fetchJson('base_items.json'), fetchJson('prices.json')])
    .then(([m, b, p]) => makeEngine(m as never, b as never, p as never))
    .catch((err: unknown) => { loading = null; throw err; });
  return loading;
}
void load().catch(() => undefined);

type Handler = (eng: Engine, args: any, id: number) => unknown;

const handlers: Record<string, Handler> = {
  init: (eng) => info(eng),
  searchBases: (eng, a) => searchBases(eng, a.q ?? '', a.limit),
  getBase: (eng, a) => getBase(eng, a.id),
  whiteState: (eng, a) => whiteState(eng, a.baseId, a.level),
  describe: (eng, a) => describe(eng, a.state),
  validate: (eng, a) => validateState(eng.data, a.state),
  parseItem: (eng, a) => parseItem(eng, a),
  eligibleMods: (eng, a) => eligibleMods(eng, a.state, a.filter),
  actions: (eng, a) => actions(eng, a.state),
  outcomes: (eng, a) => outcomes(eng, a.state, a.action, a.targets),
  apply: (eng, a) => apply(eng, a.state, a.action, a.chosen),
  solve: (eng, a, id) => {
    const req: SolveRequest = a.state && !a.req?.from
      ? { ...a.req, from: { item: toExistingItem(eng, a.state) } }
      : a.req;
    return runSolve(eng, req, (progress) => postMessage({ id, progress }));
  },
};

self.onmessage = async (e: MessageEvent<{ id: number; type: string; args?: unknown }>): Promise<void> => {
  const { id, type, args } = e.data;
  try {
    const h = handlers[type];
    if (!h) throw new Error(`Unknown engine request "${type}".`);
    const eng = await load();
    postMessage({ id, ok: true, result: h(eng, args ?? {}, id) });
  } catch (err) {
    postMessage({ id, ok: false, error: err instanceof Error ? err.message : String(err) });
  }
};
