# 0005. Free data sources only

- Status: accepted (build meta from poe.ninja amended by 0007)
- Date: 2026-12-19

## Context
The app should be free to run and legally safe. Build advice sites (Maxroll, Mobalytics) have no public API, and scraping them breaks terms and is fragile.

## Options
1. Scrape guide sites for builds and gear.
2. Pay for a data service or an LLM.
3. Use only free, public or user-supplied sources.

## Decision
Option 3. Allowed: poe.ninja (prices, build meta and popularity), the GGG trade API, RePoE2 data, HTC's patch data, and builds the user supplies as PoB codes or pobb.in links. Explanations are templates filled from engine output; no LLM. Respect each source's rate limits and cache results. Show the data date and mark unknown values.

## Consequences
- No paid services or API keys to manage.
- Build recommendations rest on poe.ninja popularity, not editorial guides.
- A source going away means a feature degrades with a clear message, not a silent default.
