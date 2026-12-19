# Phase plan

Route: local exception granted by the user. One PR per phase, stacked on PR #2 (`claude/ui-redesign`).
Branch names: `claude/phase-N-<topic>`.

## Principles
- No paid services, no guide-site scraping. Build import from PoB codes and pobb.in only.
- Explanations are templates filled from engine output. No LLM.
- Never show a number we cannot source. Label unsupported mechanics.
- One engine (POE2_HTC) in a Web Worker. Our validator layer adds legality checks and missing mechanics (corruption and others).
- One authoritative item-state store in the frontend, with separate actual and simulated states.

## Phases and dependencies

| # | Delivers | Depends on |
|---|---|---|
| 0 | Licence, notices, project docs, ADRs | none |
| 1 | HTC integration and validator | 0 |
| 2 | Item store, live inspector, undo/redo/reset | 1 |
| 3 | Character and build setup on Stash Scan (persisted), PoB/pobb.in import and analysis | 0 |
| 4 | Automatic target mods per slot, character-aware stash recommendations, craft-vs-buy | 1, 3 |
| 5 | Guided decision tree from the optimiser, confirm actual outcome and recalculate, stop/recover/restart advice | 1, 2 |
| 6 | Four-panel workstation (item, tree with pan/zoom, advisor, stats), Guided and Advanced modes, mod database | 2, 5 |
| 7a | poe.ninja build meta, build recommender (best, budget, balanced, high-end), gear roadmap | 3 |
| 7b | Optional PoB calculations via LuaJIT | 3 |

Parallel after Phase 0: 1, 3 and 7a (7a after 3's data model).

## Acceptance criteria

**Phase 0.** LICENSE is the official AGPL-3.0 text. Notices list all third-party code and data. CLAUDE.md, status, log, audit, plan and five ADRs exist. `python -m pytest -q` still passes. Owner consent to AGPL recorded.

**Phase 1.**
- HTC is a submodule pinned to a commit; a Node build step bundles engine and optimiser into `static/engine/`. The exe and `python run.py` need no Node at run time.
- The engine runs in a Web Worker with our own data loader (no Vite or `node:fs`). A solve returns results for a sample item and goal.
- The validator rejects illegal steps with a stated reason: wrong rarity, full slots, no eligible mods, fractured or desecrated mods, corrupted item (our flag), unmatched mod slot.
- Unsupported mechanics (Vaal, catalysts, sockets) are labelled, not simulated.
- The old Python engine, routes and tests are removed. No duplicate advisor remains.
- Bundle works offline; patch data version is shown in the UI.

**Phase 2.**
- One store holds actual and simulated item state. Inspector, tree, advisor and stats read only from it.
- Undo, redo and reset work on simulated state; actual state is never changed by simulation.
- Every edit passes the validator.
- Store state survives a page reload (local storage).

**Phase 3.**
- The user sets class, ascendancy, level and main stats on Stash Scan; the choice persists across restarts.
- PoB code and pobb.in link import: the backend decodes base64, zlib and XML and returns class, ascendancy, level, skills, items and tree. Bad input gives a clear error.
- Analysis shows what was read and what is unknown. The class list comes from data, not hardcoded.

**Phase 4.**
- Target mods per slot are tiered (Mandatory, High Priority, Desirable, Alternative, Unwanted), derived from the build, and editable.
- Stash recommendations use the character's class, attributes and targets.
- Craft-vs-buy compares engine cost against trade price. When the price is unknown or the rate failed, it says so (no silent default of 1.0).

**Phase 5.**
- The optimiser's plan is shown as a decision tree: next step, branches, probabilities, expected cost.
- The user confirms the real outcome of each step and the plan recalculates from the actual item.
- Stop, recover and restart advice is given with reasons.

**Phase 6.**
- Four panels: item, tree (pan and zoom), advisor, stats. Guided mode hides detail; Advanced mode exposes all controls.
- Mod database is searchable with tiers and weights from the pinned data.
- Keyboard accessible; WCAG AA in both themes.

**Phase 7a.**
- poe.ninja build data (popularity, skills, gear) is cached and shown with its date.
- Recommender offers best, budget, balanced and high-end picks with the rule for each stated.
- Gear roadmap lists upgrade steps with prices from poe.ninja or trade, unknown prices marked.

**Phase 7b.**
- Optional: if LuaJIT and PoB data are present, show PoB stats (DPS, life, resists) for the imported build. Off by default; app works without it.

## Test list
- Phase 1: validator unit tests (each illegal case, each legal case); engine smoke test through the loader; bundle build test (artefact exists, no `node:` imports); contract test between worker messages and UI.
- Phase 2: store reducer tests (apply, undo, redo, reset, actual vs simulated isolation); persistence round-trip.
- Phase 3: PoB decoding fixtures (valid, truncated, wrong base64, non-PoB XML); pobb.in URL parsing (mocked network); character persistence; route tests for each new endpoint.
- Phase 4: target-tier derivation from fixture builds; recommendation ranking; craft-vs-buy with known, unknown and failed prices.
- Phase 5: decision-tree builder from fixed optimiser output; recalculation from confirmed outcome; stop/restart rules.
- Phase 6: view-model tests for panels; accessibility checks (contrast of tokens, focus order); mode switching.
- Phase 7a: poe.ninja fixtures for meta; recommender selection per profile; roadmap ordering and unknown prices.
- Phase 7b: skipped cleanly when LuaJIT is missing; output parsing against a fixture.
- Cross-cutting: add Flask route tests (currently none), session and scanner tests, a pricing failure-path test (no default 1.0), and pin PyInstaller in CI with a smoke run of the built exe.
