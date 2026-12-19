# 0007. Build meta source for the recommender

- Status: accepted
- Date: 2026-12-19
- Amends: 0005 (which listed poe.ninja build meta as an allowed source)

## Context
Phase 7a needs build popularity, skills and gear. ADR 0005 expected poe.ninja to provide it. We checked what poe.ninja actually exposes (one-off research run, User-Agent `poe2-stash-assistant`, at most one request per second, no bypass attempts).

## Findings
- `robots.txt` only disallows `/dev/` (and one unrelated crawler). It does not cover the API.
- `https://poe.ninja/docs/api` is the authority. It says the economy overview endpoints are the supported public surface and that "the builds / profiles API, and every other non-economy endpoint (character, Path of Building, authentication), are internal. They are undocumented, unsupported, and not available for third-party use." It gives two reasons: server load, and players hiding their characters, which third-party access would bypass. Misbehaving clients are blocked.
- The builds page (`/poe2/builds`) is an Astro island app. Reading its frontend bundle shows:
  - `GET /poe2/api/data/build-index-state`: plain JSON, no auth. League totals and the share of the top ten ascendancies. It is part of the internal builds API, so we do not use it.
  - `GET /api/protected/poe2/builds/{version}/search`: the real build search. The response is protobuf plus custom dictionary blobs (`NDIC` and `NOVL`). `{version}` is a hash embedded in the league page HTML. The request returned a Cloudflare 403 challenge ("Attention Required") for a non-browser client. That is an explicit bot block, and getting past it would break the terms above, so we stopped.
  - `GET /api/lookup/poe2/builds/dictionary/{hash}` and `/{version}/tooltip`: dictionary and tooltip lookups for the same search.
- Economy endpoints (already used by `ninja_client.py`) are allowed and give unique prices.

## Options
1. Decode the protected search and defeat the Cloudflare challenge. Rejected: forbidden by poe.ninja, fragile, and a load risk.
2. Use `build-index-state` only. Rejected: internal API, and it only gives ascendancy shares, no builds, skills or gear.
3. Scrape guide sites. Rejected by ADR 0005.
4. Recommend from builds the user supplies as Path of Building codes or pobb.in links (a local build library), price them with the poe.ninja economy API, and mark popularity as unsupported.

## Decision
Option 4. The recommender ranks builds from a local library stored in the cache directory. Users add builds with the same import path as Phase 3 (`/api/builds/library`). Costs come from the poe.ninja economy price index (allowed). Popularity, share of ladder and sample size are reported as unsupported, with the reason. No poe.ninja builds endpoint is called by the app.

Scoring is a weighted average of components that have data: budget fit, required-unique cost, owned items, ascendancy match. A component without data is dropped and shown as unavailable, not scored as zero. Popularity stays in the breakdown as unavailable so the UI can say what is missing.

## Consequences
- The recommender is only as good as the library. With an empty library it returns no build and says how to add some.
- Cost is a lower bound: only unique items have prices. Rare items have no price source, so they are not priced and the response says so. There is no "median rare" figure because no data backs one.
- If poe.ninja ever publishes a supported builds API, add it as another source of library candidates; scoring, tiers and roadmap code stay unchanged, and popularity can be enabled.
- Cache and rate limit rules (6 hours, one request per second) are not needed for the builds feed, since none is called. Price data keeps the existing 15 minute cache.
