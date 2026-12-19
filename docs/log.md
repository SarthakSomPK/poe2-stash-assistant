# Log

## 2026-12-19
- UI redesign opened as PR #2 (`claude/ui-redesign`).
- Researched POE2_HTC (engine, optimiser, data, licence) and Path of Building PoE2 (export format, headless mode). Audited the existing app (`docs/audit-2026-12.md`). The plan was approved and split into phases (`docs/plan.md`). The user granted a local exception to the GitHub-worker rule for this work: build locally, one PR per phase, stacked on PR #2.
- Phase 0: added LICENSE (AGPL-3.0), THIRD_PARTY_NOTICES.md, CLAUDE.md, status, log, audit, plan and ADRs 0001 to 0005. Docs only.
- Phase 1 (per ADR 0002, no deviation): POE2_HTC vendored at `vendor/poe2htc` (pinned fffaac4); `engine/` facade, validator and worker bundled by esbuild into `static/engine/` (committed; CI checks it is current). The Python crafting engine, its routes and its mod data were removed; `.js` is served as JavaScript. The crafting tab now runs on the worker; the strategy panel is gone. Unsupported (shown with a reason, never guessed): Vaal, Divine, Fracturing, catalysts, sockets, league mechanics; desecration and perfect essences are modelled but not yet in the UI. Verified: 24 own tests, 1608 upstream tests (one timeout under parallel load that passes alone), 34 pytest, and the real app in headless Chrome (Corsair Coat: actions, odds, costs, a recorded transmute).
