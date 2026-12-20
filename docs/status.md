# Status (2026-12-19)

## Focus
Phase 0 review (AGPL consent pending). Phase 3 is complete on `claude/phase-3-builds` but unmerged.
Phase 7b is complete locally on `claude/phase-7b-pob-calcs` but unmerged: optional PoB stats (DPS, life, resists) via LuaJIT, off by default; app works without LuaJIT.
Next candidate to pick up: Phase 1.

## Phase 3 (branch `claude/phase-3-builds`, PR open, stacked on Phase 0)
Done: profile store (`app/profile.py`), PoB/pobb.in import (`app/builds/`), routes `GET/PUT /api/profile` and `POST /api/builds/import`, the "Your character" card (`static/profile.js`), tests (`tests/test_builds.py`). `window.profileStore = {get(), onChange(fn)}` is available to later phases.
- Custom builds store target mods per slot in `build.targets` (`{helmet: [lines]}`); `items` stays empty. Phase 4 should read `targets`.
- `POST /api/builds/recommend` does not exist yet (Phase 7a). The UI treats 404, 405 and 501 as "coming later".
- Passive node names are still unsupported (needs the passive tree data). Recalculated offensive/defensive stats are available via optional Phase 7b LuaJIT calculations (off by default).
- pobb.in raw endpoints (`/<id>/raw`, `/u/<name>/<id>/raw`) were checked in the pasteofexile source and against the live site (missing id gives a JSON 404). No real paste id was available, so a full live fetch was not run.

## Blockers
- AGPL-3.0 consent from the repo owner (SarthakSomPK). The user accepted it; the owner must also agree before Phase 0 merges. See ADR 0001.
- PR #2 (UI redesign, `claude/ui-redesign`) is not merged. All phase branches stack on it.

## Next steps
1. Owner confirms AGPL; merge the Phase 0 PR into `claude/ui-redesign`.
2. Start Phases 1, 3 and 7a on separate branches.
3. Phase 2 after Phase 1; Phase 4 after 1 and 3; Phase 5 after 1 and 2; Phase 6 after 2 and 5; Phase 7b after 3.

Full plan: `docs/plan.md`. Audit: `docs/audit-2026-12.md`.
