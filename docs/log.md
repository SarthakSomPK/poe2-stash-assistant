# Log

## 2026-12-19
- UI redesign opened as PR #2 (`claude/ui-redesign`).
- Researched POE2_HTC (engine, optimiser, data, licence) and Path of Building PoE2 (export format, headless mode). Audited the existing app (`docs/audit-2026-12.md`). The plan was approved and split into phases (`docs/plan.md`). The user granted a local exception to the GitHub-worker rule for this work: build locally, one PR per phase, stacked on PR #2.
- Phase 0: added LICENSE (AGPL-3.0), THIRD_PARTY_NOTICES.md, CLAUDE.md, status, log, audit, plan and ADRs 0001 to 0005. Docs only.
- Phase 3: added the profile store and PoB/pobb.in build import (backend, routes, tests) and the "Your character" card on Stash scan. Screenshots in `docs/screenshots/phase3-character-*.png`.
