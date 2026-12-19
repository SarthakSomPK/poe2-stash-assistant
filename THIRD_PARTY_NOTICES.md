# Third-party notices

PoE2 Stash Assistant is licensed under the GNU AGPL-3.0 (see `LICENSE`).
It uses or plans to use the following projects and data sources.

## Code

### POE2_HTC (Phase 1)
- Source: https://github.com/Dboire9/POE2_HTC
- License: AGPL-3.0
- Pinned commit: `fffaac45296396d7c5dfcd0fb8cd7239e2cbfd44` (2026-12-19), git submodule at `vendor/poe2htc`.
  Vendor files are not modified.
- Use: crafting engine and optimiser (`packages/engine`, `packages/optimizer`, and the solve
  wrapper `src/lib/solve.ts`), bundled into `static/engine/worker.js`. Its shipped patch data
  (`data/patches/<patch>/`) is copied to `static/engine/data/`.
- Its game data is itself derived from RePoE, poe2db weights and poe.ninja prices.

### Path of Building PoE2 (planned, optional, Phases 3 and 7b)
- Source: https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2
- License: MIT. Copyright (c) 2016 David Gowor.
- Use: reading PoB export codes (Phase 3); optional offline calculations through
  LuaJIT (Phase 7b). The MIT notice is kept with any copied files.

## Data

- **RePoE2** game data: reaches this app only through POE2_HTC's patch data (see above). The earlier
  `scripts/build_mod_data.py` and `app/data/mod_pool.json` were removed in Phase 1.
- **poe.ninja**: currency and item prices, and build popularity. Public data, used within their terms.
- **Grinding Gear Games trade API**: item search and price lookup. Public API, used within GGG's rate limits and terms.

## Trademarks and game content

Path of Exile and Path of Exile 2, their names, game data and artwork are
copyright Grinding Gear Games. This is a fan-made tool. It is not affiliated
with, endorsed by or sponsored by Grinding Gear Games.
