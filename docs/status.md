# Status (2026-12-19)

## Focus
Phase 0 (foundation docs and licence) is in review. Next up, in parallel:
- Phase 1: POE2_HTC integration and validator. Built on `claude/phase-1-engine` and in review (PR to `claude/phase-0-foundation`). Its PR needs owner approval: CI workflow, new dev dependencies (esbuild, vitest) and CLAUDE.md. Follow-ups: desecration and perfect essences in the workstation UI, the optimiser (solve) in the UI, outcome labels with values instead of `#`.
- Phase 3: character and build setup, PoB / pobb.in import
- Phase 7a: poe.ninja build meta and recommender (needs Phase 3)

## Blockers
- AGPL-3.0 consent from the repo owner (SarthakSomPK). The user accepted it; the owner must also agree before Phase 0 merges. See ADR 0001.
- PR #2 (UI redesign, `claude/ui-redesign`) is not merged. All phase branches stack on it.

## Next steps
1. Owner confirms AGPL; merge the Phase 0 PR into `claude/ui-redesign`.
2. Start Phases 1, 3 and 7a on separate branches.
3. Phase 2 after Phase 1; Phase 4 after 1 and 3; Phase 5 after 1 and 2; Phase 6 after 2 and 5; Phase 7b after 3.

Full plan: `docs/plan.md`. Audit: `docs/audit-2026-12.md`.
