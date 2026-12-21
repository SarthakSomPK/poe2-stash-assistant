# Status (2026-12-21)

## Focus
Resolving PR #7 so Phase 7b (optional PoB calculations via LuaJIT, off by default) merges onto `claude/ui-redesign`. This branch combines Phase 0 foundation, Phase 1 POE2_HTC browser engine, Phase 2 item store, Phase 3 profile store + PoB/pobb.in import, and Phase 7b PoB calcs.

## Phase 3 (stacked on Phase 0)
Done: profile store (`app/profile.py`), PoB/pobb.in import (`app/builds/`), routes `GET/PUT /api/profile` and `POST /api/builds/import`, the "Your character" card (`static/profile.js`), tests (`tests/test_builds.py`). `window.profileStore = {get(), onChange(fn)}` available to later phases.
- Custom builds store target mods per slot in `build.targets`; `items` stays empty. Phase 4 reads `targets`.
- `POST /api/builds/recommend` does not exist yet (Phase 7a).
- Passive node names unsupported (needs passive tree data). Recalculated offensive/defensive stats via optional Phase 7b LuaJIT calculations (off by default).

## Phase 1 / Phase 2 (on `claude/ui-redesign`)
Phase 1: POE2_HTC vendored at `vendor/poe2htc`; `engine/` facade/validator/worker bundled by esbuild into `static/engine/`; Python crafting engine removed; crafting tab runs on the worker.
Phase 2: item store with undo/redo/reset wired into the inspector, history and tree panels (`static/store.js`).

## Blockers
- AGPL-3.0 consent from the repo owner before Phase 0 merges (ADR 0001).
- PR #2 (UI redesign) not yet merged into `main`; all phase branches stack on `claude/ui-redesign`.

## Next steps
1. Finish PR #7 conflict resolution; `python -m pytest -q` green.
2. Push to `claude/phase-7b-pob-calcs` so PR #7 becomes mergeable.
3. Owner confirms AGPL; merge Phase 0 into `claude/ui-redesign`; then PR #7 into `claude/ui-redesign`.

Full plan: `docs/plan.md`. Audit: `docs/audit-2026-12.md`.
