// Promise-based client for the crafting engine worker (static/engine/worker.js).
// Copied verbatim to static/engine/client.js by engine/build.mjs.
//
//   const engine = createEngineClient();
//   const info = await engine.init();
//   const rows = await engine.actions(state);
//   const run = engine.solve(req, { onProgress }); await run.result; run.cancel();

export function createEngineClient(workerUrl = new URL('./worker.js', import.meta.url)) {
  let worker = null;
  let nextId = 1;
  const pending = new Map();

  function spawn() {
    worker = new Worker(workerUrl, { type: 'module' });
    worker.onmessage = (e) => {
      const msg = e.data;
      const p = pending.get(msg.id);
      if (!p) return;
      if ('progress' in msg) { p.onProgress?.(msg.progress); return; }
      pending.delete(msg.id);
      if (msg.ok) p.resolve(msg.result); else p.reject(new Error(msg.error));
    };
    worker.onerror = (e) => {
      const err = new Error(e.message || 'The crafting engine failed to start.');
      for (const p of pending.values()) p.reject(err);
      pending.clear();
    };
  }

  function call(type, args, onProgress) {
    if (!worker) spawn();
    const id = nextId++;
    const promise = new Promise((resolve, reject) => pending.set(id, { resolve, reject, onProgress }));
    worker.postMessage({ id, type, args });
    return { id, promise };
  }

  const req = (type) => (args) => call(type, args).promise;

  return {
    init: () => call('init').promise,
    searchBases: (q, limit) => call('searchBases', { q, limit }).promise,
    getBase: (id) => call('getBase', { id }).promise,
    whiteState: (baseId, level) => call('whiteState', { baseId, level }).promise,
    describe: (state) => call('describe', { state }).promise,
    validate: (state) => call('validate', { state }).promise,
    parseItem: (input) => req('parseItem')(typeof input === 'string' ? { text: input } : { tradeItem: input }),
    eligibleMods: (state, filter) => call('eligibleMods', { state, filter }).promise,
    actions: (state) => call('actions', { state }).promise,
    outcomes: (state, action, targets) => call('outcomes', { state, action, targets }).promise,
    apply: (state, action, chosen) => call('apply', { state, action, chosen }).promise,
    /** A long solve. `cancel()` terminates the worker (the next call starts a fresh one). */
    solve(reqArgs, { onProgress } = {}) {
      const { id, promise } = call('solve', reqArgs, onProgress);
      return {
        result: promise,
        cancel() {
          const p = pending.get(id);
          worker?.terminate();
          worker = null;
          for (const q of pending.values()) q.reject(new Error('Cancelled.'));
          pending.clear();
          void p;
        },
      };
    },
  };
}
