# Status (2026-12-19)

## Focus
Phase 0 (foundation docs and licence) is in review. Next up, in parallel:
- Phase 1: POE2_HTC integration and validator. Built on `claude/phase-1-engine` and in review (PR to `claude/phase-0-foundation`). Its PR needs owner approval: CI workflow, new dev dependencies (esbuild, vitest) and CLAUDE.md. Follow-ups: desecration and perfect essences in the workstation UI, the optimiser (solve) in the UI, outcome labels with values instead of `#`.
- Phase 3: character and build setup, PoB / pobb.in import
- Phase 7a: poe.ninja build meta and recommender (needs Phase 3)

## Phase 3 (branch `claude/phase-3-builds`, PR open, stacked on Phase 0)
Done: profile store (`app/profile.py`), PoB/pobb.in import (`app/builds/`), routes `GET/PUT /api/profile` and `POST /api/builds/import`, the "Your character" card (`static/profile.js`), tests (`tests/test_builds.py`). `window.profileStore = {get(), onChange(fn)}` is available to later phases.
- Custom builds store target mods per slot in `build.targets` (`{helmet: [lines]}`); `items` stays empty. Phase 4 should read `targets`.
- Passive node names and recalculated stats are unsupported (needs tree data and Phase 7b LuaJIT).
- pobb.in raw endpoints (`/<id>/raw`, `/u/<name>/<id>/raw`) were checked in the pasteofexile source and against the live site (missing id gives a JSON 404). No real paste id was available, so a full live fetch was not run.

## Phase 7a (branch `claude/phase-7a-recommend`, PR stacked on Phase 3)
Done: `POST /api/builds/recommend`, local build library (`GET/POST /api/builds/library`, `DELETE /api/builds/library/<id>`), deterministic scoring with a visible breakdown, budget/balanced/high-end tiers, per-slot roadmap, Recommend UI with "Use this build". Tests in `tests/test_recommend.py`.
- poe.ninja build popularity is unsupported (ADR 0007): its builds API is closed to third parties and the search is bot-blocked. Candidates are builds the user adds as PoB codes or pobb.in links.
- Cost is a lower bound: unique prices from the poe.ninja economy index only. Rare items have no price source.
- Owned items come from `stash_item_names` sent by the UI from the last scan in memory. The cached scan snapshot stores only ids, notes and prices, not names.
- Live check: the recommend call worked against the poe.ninja economy API for the current league. No live build-meta call exists.

## Blockers
- AGPL-3.0 consent from the repo owner (SarthakSomPK). The user accepted it; the owner must also agree before Phase 0 merges. See ADR 0001.
- PR #2 (UI redesign, `claude/ui-redesign`) is not merged. All phase branches stack on it.

## Next steps
1. Owner confirms AGPL; merge the Phase 0 PR into `claude/ui-redesign`.
2. Start Phases 1, 3 and 7a on separate branches.
3. Phase 2 after Phase 1; Phase 4 after 1 and 3; Phase 5 after 1 and 2; Phase 6 after 2 and 5; Phase 7b after 3.

Full plan: `docs/plan.md`. Audit: `docs/audit-2026-12.md`.
