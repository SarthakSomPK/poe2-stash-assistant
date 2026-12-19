# 0001. License the project under AGPL-3.0

- Status: accepted by the user (2026-12-19); repo owner consent pending
- Date: 2026-12-19

## Context
We want to reuse POE2_HTC, the best available PoE2 crafting engine and optimiser. It is AGPL-3.0. Combining it with our code makes the combined work AGPL-3.0. The repo had no licence.

## Options
1. License the whole project AGPL-3.0 and integrate HTC.
2. Keep our code proprietary and run HTC as a separate service. Awkward for an offline exe, and still arguably needs a source offer.
3. Write our own engine. Large effort; weights and optimiser logic would be re-derived.

## Decision
Option 1. Add the AGPL-3.0 `LICENSE`. List HTC and other sources in `THIRD_PARTY_NOTICES.md`. Source stays public on GitHub, which meets the source-offer duty for the exe.

## Consequences
- Anyone who gets the exe must be able to get the source. Releases link to the repo.
- Future dependencies must be AGPL-compatible (MIT is fine).
- The repo owner (SarthakSomPK) must agree before this merges.
