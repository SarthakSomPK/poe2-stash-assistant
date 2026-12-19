# PoE2 Stash Assistant

A local, personal tool that scans the Path of Exile 2 stash tabs you've
made **Public**, prices every item, and recommends what to do with it
(sell, craft, disenchant, salvage, vendor, keep, hold, craft) — a working
implementation of the brief in `_Path_of_Exile_2__Intelligent_Sta.txt`,
scoped to what's actually possible against PoE2's real, currently
available data sources (see "What's real vs. out of scope" below).

## Running it

**Standalone executable (no Python needed):** download the build for your OS
from the "Build executables" GitHub Action (artifacts, or tag a `v*` release)
and run `poe2-stash-assistant` (`.exe` on Windows). It starts the server and
opens your browser. Cache is stored in your per-user data dir
(`%LOCALAPPDATA%`, `~/Library/Application Support`, or `~/.local/share`).
On macOS/Linux you may need `chmod +x` first.

**From source (Windows, macOS, Linux):**

```bash
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py                 # options: --port 5151 --no-browser --debug
```

**Build the executable yourself** (PyInstaller can't cross-compile, so run
on each target OS):

```bash
pip install pyinstaller
python build.py               # -> dist/poe2-stash-assistant
```

Then open http://127.0.0.1:5151 in a browser, enter your account name (as
shown on the trade site, e.g. `YourName#1234`) and league, and click
**Scan stash**. Stop the server with Ctrl+C in its terminal (or close the
terminal).

Run the tests:

```bash
python -m pytest -v
```

## Before you scan: mark stash tabs Public

In PoE2, go to each stash tab you want included and toggle it **Public**.
Only items in public tabs are visible to this tool — see "How stash
reading works" below for why.

## How stash reading works (and why it needs no login)

GGG's official developer API (the OAuth one you'd register an app for at
pathofexile.com/developer) **does not expose a PoE2 stash endpoint at
all** — only PoE1's. This is also why the community PoeStash Sync browser
extension (which you pointed me at) doesn't use that API either; its own
documentation says so outright: *"GGG's API serves no PoE 2 stash, so
PoeStash reads the tabs you make public on the official trade site
instead."*

That's exactly the mechanism this tool uses, but server-side instead of
through a browser extension: marking a stash tab Public lists its items
as for-sale listings on the official trade site under your account name.
The trade site's own search API — `https://www.pathofexile.com/api/trade2/...`
— is public, unauthenticated JSON, no login/cookie/session required. It's
the same endpoint the trade website's own front-end calls, and the one
essentially every third-party price-check tool (Awakened PoE Trade and
others) has used for years. I verified this live on 2026-12-19:
account-filtered search, full item fetch (mods, tiers, sockets, ilvl,
listing price), and the data/stats taxonomy all work with nothing but a
descriptive User-Agent header.

**Real limitations this implies (the spec asked these to be investigated,
not assumed away):**

- Only items in **Public** tabs are visible — there is no way to read
  private tabs without GGG's missing PoE2 OAuth stash scope.
- The trade search endpoint caps results at **100 ids per query**,
  regardless of how many you actually have listed. If you have more than
  100 items public at once, only the first 100 come back in one scan —
  the UI tells you when this happens (`trade_search_total` vs. the
  account's real total).
- Whether a truly unpriced (no price note) item in a public tab still
  shows up in trade search wasn't confirmed either way in research; this
  tool handles both cases (it also reads a stash **tab's own name** as a
  bulk price note, e.g. a tab named `~price 1 transmute`, which is a real
  pattern players use for unpriced tab contents) but you should verify
  with your own account whether genuinely-unpriced items appear at all.

## Pricing

- **Currency, essences, runes, omens, etc. and all unique gear**: priced
  from poe.ninja's official, documented PoE2 economy API
  (https://poe.ninja/docs/api) — free, no auth, explicitly allowed for
  this kind of use, hourly-ish refresh. Verified live.
- **An item's own trade listing price**: converted to a common unit via
  poe.ninja's currency rates. Always labelled as the seller's *asking*
  price, never presented as a confirmed sale.
- **Rare items with no listing price**: estimated from comparable trade
  listings, built from the item's *own* mod stat-ids (taken directly off
  the item, never invented) with the item's own rolled values as a floor.
  Confidence is always shown, and it's explicitly labelled as an estimate.
- Nothing is fabricated: when there's no evidence, you get
  `confidence: "uncertain"` and `chaos_value: null`, not a guessed number.

## Crafting advisor

`app/domain/crafting.py` and `app/data/crafting_reference.json`. Produces
Budget / Balanced / High-End strategies with real currency-cost estimates
(from poe.ninja). It deliberately does **not** invent a numeric "72%
chance to hit the mod you want" — GGG doesn't publish modifier weights, so
any such number would be fabricated. Risk is given as a qualitative
Low/Medium/High bucket with the reasoning spelled out instead.

`crafting_reference.json` is dated and documents its own uncertainty.
**Re-check it against the current patch/wiki before relying on it** —
crafting mechanics are exactly the kind of thing that changes between
leagues.

## Phase 2: currency selector, clearer labels, crafting workstation

Added on top of everything above (nothing in Phase 1 was rebuilt):

- **Global currency display** (`currency-select` in the header): Auto /
  Exalted / Divine / Chaos. Auto picks whichever unit gives a readable
  number; every value on the page (stash totals, item prices, crafting
  costs, the budget tracker) runs through one function
  (`fmtChaos`/`fmtCraftCost` in `static/app.js`) so the choice applies
  everywhere at once. Rates come from poe.ninja via `/api/rates`.
- **Clearer recommendation labels** (`app/domain/presentation.py`): the
  internal `Action` enum is unchanged (so existing tests/classifier logic
  didn't need touching) but the UI now shows a beginner-friendly label
  plus "what you'll get" and "why this, not an alternative" for every
  recommendation, e.g. `VENDOR` -> "Sell to NPC (Gold)".
- **The crafting workstation** (new tab): a from-scratch, character-aware,
  real-data crafting assistant, separate from the existing per-item
  crafting-plan teaser in the stash detail modal (which still uses the
  original `app/domain/crafting.py` and is unchanged).
  - **Character data**: GGG has no no-login PoE2 character API at all
    (confirmed live -- see `app/domain/character.py`'s docstring), so this
    is manual: pick your class/ascendancy from the real PoE2 1.0 roster,
    optionally paste an equipped item's in-game text (Ctrl+C) for
    before/after comparison.
  - **Real modifier data**: `scripts/build_mod_data.py` downloads and
    compiles the RePoE2 community datamine
    (github.com/repoe-fork/poe2) into `app/data/base_types.json` and
    `app/data/mod_pool.json` -- actual tags, tiers, required levels and
    mutually-exclusive modifier groups, not invented data. Re-run it if
    GGG patches the mod pool.
  - **Deterministic crafting engine** (`app/domain/crafting_engine.py`):
    computes real odds from the real eligible-mod pool for whatever
    currency you're considering, with an honesty split that's spelled out
    in that module's docstring:
    - *Exact*: which mods are eligible at all; Annulment Orb's removal
      odds (uniform over your item's actual current mod count).
    - *Estimated, clearly labelled*: odds of hitting one specific mod when
      adding a new one. **GGG does not publish real relative modifier
      spawn weights anywhere public**, and neither does the RePoE2
      datamine (its `spawn_weights` are flat 0/1 eligibility flags, not
      weights -- confirmed by inspecting the raw data). So "equally likely
      among eligible mods" is a documented modelling assumption, never
      presented as a measured drop rate.
    - *Qualitative*: Omens aren't modelled numerically (their exact bias
      isn't in any available dataset) -- mentioned in strategy text only.
    - *Untracked currency costs*: poe.ninja's PoE2 Currency overview only
      prices Chaos/Divine/Exalted right now -- Transmutation, Augmentation,
      Regal and Essence aren't tracked as priced currencies at all (they're
      low/negligible-value basics in the real economy). Rather than
      inventing a plausible-looking chaos price for them, the engine
      reports their cost as untracked/0 with an explicit note -- never a
      fabricated number.
  - **Interactive decision tree** (`static/app.js`'s tree renderer): pan by
    dragging, zoom with the scroll wheel or +/- buttons. Shows the current
    item state, every available currency action, and that action's real
    outcome branches (probability + description) computed live by the
    engine above. Click **"Target a specific mod"** to see exact odds for
    one specific modifier instead of the general split. Click **"This is
    what I got"** on whichever branch actually happened in-game (optionally
    matching the exact mod text) and the tree recalculates the *next* step
    from that real new state -- the dynamic recalculation the brief asked
    for, not a fixed script of steps.
  - **Strategy comparison** (`app/domain/crafting_strategies.py`): Budget /
    Balanced / High-End, built from the same real pool/cost data as the
    tree, with expected and worst-case (95th-percentile) total cost.
  - **Sessions are in-memory** (`app/crafting_session.py`) -- fine for a
    single-user local tool, but a dev-server restart loses any
    in-progress crafting session.
  - **"Use Claude Design"**: this is a local Flask app, not a claude.ai
    artifact, so there's no separate Claude Design tool to hand off to
    here -- the dark PoE2-themed, card-and-edge decision-tree UI in
    `static/style.css`/`static/app.js` was designed directly to the
    brief's visual requirements (pan/zoom, animated node entry, tier/risk
    colour coding, live budget tracker, guided vs. advanced mode toggle).
    Flagging this limitation explicitly, as the brief asked.

Implemented and tested end-to-end against live GGG/poe.ninja data:
stash reading, item parsing, currency/unique/rare pricing, the
SELL/CRAFT/DISENCHANT/VENDOR/KEEP/HOLD classifier, the crafting advisor,
and the dashboard (summary stats, colour-coded action list, filters,
per-item detail with crafting plan), plus everything in the Phase 2
section above (currency selector, clearer labels, the crafting
workstation's engine, tree and strategy comparison -- verified live
against a real base type and a real account's stash).

Not implemented (would need real further work, flagging rather than
silently skipping):
- **Scheduled/automatic scans** — the spec asks for this; right now it's
  manual-trigger only (click "Scan stash"). Adding a scheduler (e.g.
  `schedule` + a background thread, or Windows Task Scheduler calling the
  `/api/scan` endpoint) is a contained follow-up if you want it.
- **PoE2DB / Craft of Exile integration** for base-type/mod-tier reference
  data beyond what the trade site's own `data/stats` and the item's own
  mod hashes already provide.
- **Build/meta-awareness** (comparing items against popular builds) —
  the spec's section 6. Would need a build-data source; none of the ones
  named in the brief (ninja builds/profiles API) are allowed for
  third-party use per poe.ninja's own docs, so this needs a different
  source if you want it.
- Incremental sync bookkeeping (`app/storage/cache.py`) is implemented and
  tracks new/updated/removed items between scans, but the UI doesn't
  surface a "what changed since last scan" view yet.
- **Essence/Omen specifics**: the engine treats "Essence" and omens
  generically (a guaranteed-hit mechanic, and qualitative bias text,
  respectively) rather than modelling each of the many individual essence
  tiers and omen types with their own exact effects -- that would need a
  per-tier data source this app doesn't have.
- **Automated character sync** is impossible with no-login PoE2 APIs (see
  the Phase 2 section) -- it's manual entry by design, not a missing
  feature to add later.
- Crafting sessions don't persist across a dev-server restart (in-memory
  only -- see the Phase 2 section).

## Project layout

```
app/
  config.py              constants, your User-Agent string
  clients/
    trade_client.py      GGG trade2 API (search/fetch/stats), rate limiting
    ninja_client.py      poe.ninja economy API, PriceIndex
  domain/
    models.py            Item / PriceEstimate / Recommendation / CraftingPlan
    item_parser.py        raw trade JSON -> Item
    pricing.py            the three pricing tiers
    classifier.py          rules engine -> recommended action
    crafting.py            Phase 1 crafting plan builder (stash-tab teaser)
    presentation.py        Phase 2: clearer action labels + reasoning
    character.py           Phase 2: class roster, clipboard item parser
    mod_data.py            Phase 2: loads mod_pool.json/base_types.json
    crafting_engine.py     Phase 2: deterministic odds/cost engine
    crafting_strategies.py Phase 2: Budget/Balanced/High-End comparison
  data/
    crafting_reference.json  Phase 1: generic currency-mechanic notes
    base_types.json          Phase 2: compiled from RePoE2 (real data)
    mod_pool.json             Phase 2: compiled from RePoE2 (real data)
  storage/cache.py        sqlite cache + incremental-sync snapshots
  crafting_session.py     Phase 2: in-memory crafting-session state
  scanner.py              orchestrates one full scan
  main.py                 Flask routes
scripts/build_mod_data.py   one-off: rebuilds app/data/*.json from RePoE2
static/                     dashboard + crafting workstation (vanilla JS)
tests/                      48+ unit tests, plus a live-captured fixture
```

## A bug this testing process actually caught

While verifying the dashboard end-to-end against a real account, the
first live total came back wildly inflated (8.6 divine total value for a
stash whose individual items were all worth a few chaos each). Root cause:
poe.ninja's `core.rates` field is already expressed as "units of this
currency per 1 divine" (e.g. `{"chaos": 19.15}`), and the code was
inverting it when it shouldn't have been. Fixed in `ninja_client.py`, with
a regression test (`tests/test_ninja_client.py`) added so it can't
silently reappear. Re-verified against the same live account afterward:
totals now add up correctly (chaos-value sum matches the displayed
divine total within rounding).
