# Third-party notices

PoE2 Stash Assistant is licensed under the GNU AGPL-3.0 (see `LICENSE`).
It uses or plans to use the following projects and data sources.

## Code

### POE2_HTC (planned, Phase 1)
- Source: https://github.com/Dboire9/POE2_HTC
- License: AGPL-3.0
- Use: crafting engine and optimiser (`packages/engine`, `packages/optimizer`),
  vendored as a git submodule pinned to a commit and bundled into `static/engine/`.
- Its game data is itself derived from RePoE, poe2db weights and poe.ninja prices.

### Path of Building PoE2 (planned, optional, Phases 3 and 7b)
- Source: https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2
- License: MIT. Copyright (c) 2016 David Gowor.
- Use: reading PoB export codes (Phase 3); optional offline calculations through
  LuaJIT (Phase 7b). The MIT notice is kept with any copied files.

## Data

- **RePoE2** game data: already used by `scripts/build_mod_data.py` to build `app/data/mod_pool.json`.
- **poe.ninja**: currency and item prices, and build popularity. Public data, used within their terms.
- **Grinding Gear Games trade API**: item search and price lookup. Public API, used within GGG's rate limits and terms.

## Trademarks and game content

Path of Exile and Path of Exile 2, their names, game data and artwork are
copyright Grinding Gear Games. This is a fan-made tool. It is not affiliated
with, endorsed by or sponsored by Grinding Gear Games.
