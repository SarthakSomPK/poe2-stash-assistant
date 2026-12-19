# 0002. Run POE2_HTC in a Web Worker as the single crafting engine

- Status: accepted
- Date: 2026-12-19

## Context
The Python engine has no weights, wrong mechanics and a duplicate advisor (see `docs/audit-2026-12.md`). POE2_HTC is pure TypeScript with real weighted data, an optimiser and about 100 tests. It has no versions and changes daily.

## Options
1. Port HTC to Python. Large, and drifts from upstream.
2. Run HTC in Node as a sidecar process. Adds a runtime dependency to the exe.
3. Bundle HTC with esbuild and run it in a browser Web Worker.

## Decision
Option 3. Add HTC as a git submodule at `vendor/poe2htc`, pinned to a commit. esbuild bundles `packages/engine`, `packages/optimizer` and a small facade into `static/engine/` at build time. We write our own data loader instead of upstream's Vite and `node:fs` code (`indexPatch()` is pure). Solves run in a Web Worker so the UI stays responsive. Node is needed at build time only. We add our own validator layer for legality and for mechanics HTC lacks (corruption, and labels for Vaal, catalysts, sockets). The Python crafting engine is deleted.

## Consequences
- The exe stays offline and Python-only at run time.
- Updating HTC is a deliberate bump of the pinned commit plus a test run.
- Unsupported mechanics are shown as unsupported, never guessed.
