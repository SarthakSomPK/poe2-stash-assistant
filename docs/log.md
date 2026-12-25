# Log

## 2026-12-23
- Phase 6: four-panel crafting workstation (item / tree / advisor / stats) on branch `claude/phase-6-workstation` (from Phase 5 HEAD ebf9d83).
  - static/index.html: .craft-grid four-panel layout; tree toolbar, mod-db search, advisor banner, expected cost, budget tracker, history list.
  - static/style.css: .craft-grid, .tree-viewport/.tree-surface pan/zoom, .expected-cost, .mod-db-result / .mod-db-empty using design tokens only.
  - static/app.js: renderTree paints tree-canvas / advisor-banner / expected-cost; renderModDbResults() queries engine eligibleMods (pinned data only); bindTreePanZoom() drag pan, Ctrl+wheel zoom toward pointer, arrow keys, `0` reset, toolbar buttons.
  - Verified: python -m pytest -q 128 passed; node --check static/app.js clean; live python run.py smoke — /, /api/crafting/decision-tree, /api/crafting/confirm, /app.js, /index.html all 200.
- Not yet: commit, push to claude/phase-6-workstation, open PR stacked on claude/ui-redesign.

## 2026-12-20
- Phase 7b: optional PoB calculations via LuaJIT (DPS, life, resists), off by default; app works without LuaJIT.
  - app/builds/calcs.py: feature flag (POE2_ASSISTANT_POB_CALCS), LuaJIT/PoB discovery, calculate() over LuaJIT, marker-line output parsing.
  - app/data/pob_calcs.lua: wrapper over PoB's src/HeadlessWrapper.lua (loadBuildFromXML + one frame, reading build.calcsTab.mainOutput).
  - app/builds/pob.py: xml_for_input() helper. app/builds/routes.py: GET /api/builds/calcs-status and POST /api/builds/calcs.
  - static/index.html + static/profile.js: optional recalculate button and results panel, shown only when calcs are available.
  - tests/test_build_calcs.py + tests/fixtures/pob_calcs_output.txt: skip-when-missing, parsing against fixture, route gating. All 131 tests pass.
  - Verified live: server serves the app and gates calcs with 501 (no decode, no network) when LuaJIT/PoB/flag are absent.

## 2026-12-19
- UI redesign opened as PR #2 (`claude/ui-redesign`).
- Researched POE2_HTC (engine, optimiser, data, licence) and Path of Building PoE2 (export format, headless mode). Audited the existing app (`docs/audit-2026-12.md`). The plan was approved and split into phases (`docs/plan.md`). The user granted a local exception to the GitHub-worker rule for this work: build locally, one PR per phase, stacked on PR #2.
- Phase 0: added LICENSE (AGPL-3.0), THIRD_PARTY_NOTICES.md, CLAUDE.md, status, log, audit, plan and ADRs 0001 to 0005. Docs only.
- Phase 1 (per ADR 0002, no deviation): POE2_HTC vendored at `vendor/poe2htc` (pinned fffaac4); `engine/` facade, validator and worker bundled by esbuild into `static/engine/` (committed; CI checks it is current). The Python crafting engine, its routes and its mod data were removed; `.js` is served as JavaScript. The crafting tab now runs on the worker; the strategy panel is gone. Unsupported (shown with a reason, never guessed): Vaal, Divine, Fracturing, catalysts, sockets, league mechanics; desecration and perfect essences are modelled but not yet in the UI. Verified: 24 own tests, 1608 upstream tests (one timeout under parallel load that passes alone), 34 pytest, and the real app in headless Chrome (Corsair Coat: actions, odds, costs, a recorded transmute).
- Phase 3: added the profile store and PoB/pobb.in build import (backend, routes, tests) and the "Your character" card on Stash scan. Screenshots in `docs/screenshots/phase3-character-*.png`.
- Phase 7a: researched poe.ninja build data. Its docs call the builds/profiles API internal and closed to third parties, and the real build search is behind a Cloudflare challenge (403 for non-browser clients). Not used; see ADR 0007. Built the recommender on a local build library (PoB codes and pobb.in links), poe.ninja economy prices, and explainable scoring. Popularity is marked unsupported. Added `POST /api/builds/recommend`, library routes, the Recommend UI and tests. Screenshots in `docs/screenshots/phase7a-recommend-*.png` use four sample PoB exports, not real builds.
