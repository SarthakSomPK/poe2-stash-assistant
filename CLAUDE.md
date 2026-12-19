# PoE2 Stash Assistant

Local tool: scans public PoE2 stash tabs, prices items, recommends actions, and
(in progress) guides crafting for your character and build.

## Stack
- Backend: Python 3, Flask (`app/`). Tests: pytest (`tests/`).
- Frontend: vanilla JS/HTML/CSS in `static/`. No framework, no CDN.
- Packaging: PyInstaller onefile (`build.py`), bundles `static/` and `app/data/`.
- Planned: POE2_HTC engine (submodule `vendor/poe2htc`, bundled by esbuild into `static/engine/`, run in a Web Worker). Node is a build-time tool only.

## Commands
- Run: `python run.py` (options: `--port`, `--no-browser`, `--debug`)
- Test: `python -m pytest -q`
- Build exe: `python build.py`
- Rebuild mod data: `python scripts/build_mod_data.py`

## Layout
- `app/main.py` Flask routes; `app/scanner.py` stash scan
- `app/clients/` poe.ninja and trade API clients; `app/storage/` cache
- `app/domain/` classifier, pricing, item parser, character, crafting (legacy, to be removed)
- `app/data/` bundled data; `static/` UI; `docs/` status, log, plan, ADRs

## Conventions
- Vanilla JS only. No CDN or runtime network fetches for UI assets: the exe must work offline (data calls go through the backend).
- Design tokens live in `static/style.css`, with light and dark themes. Meet WCAG AA contrast. Do not hardcode colours.
- Never fabricate probabilities, weights, prices or stats. If data is missing, show "unknown" or label the figure as unsupported or estimated.
- Free data sources only (poe.ninja, GGG trade API, RePoE2, PoB export codes, pobb.in). No paid services. No scraping of guide sites.
- One crafting engine: POE2_HTC. Do not add new logic to the legacy Python engine; Phase 1 replaces it.
- Explanations are templates filled from engine output. No LLM calls.
- poe.ninja: economy endpoints only. Its builds/profiles API is closed to third parties (ADR 0007); do not call it or get past its bot protection.
- Tests for logic you add; a failing test first for each bug.
- Git: one branch per phase (`claude/phase-N-...`), PRs stack on `claude/ui-redesign` until PR #2 merges. Never push to `main`.

## Status
See `docs/status.md` (now), `docs/log.md` (history), `docs/plan.md` (phases), `docs/decisions/` (ADRs).
