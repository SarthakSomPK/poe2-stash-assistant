# 0004. Path of Building: parse in Python, calculate with optional LuaJIT

- Status: accepted
- Date: 2026-12-19

## Context
Users share builds as PoB export codes and pobb.in links. PoB-PoE2 is MIT. Its headless wrapper needs LuaJIT and lua-utf8, its stub `Inflate`/`Deflate` return "", and its data is about 57 MB plus a larger tree file. Export codes are urlsafe base64, then zlib, then XML.

## Options
1. Embed PoB and always run it. Heavy, needs native Lua.
2. Parse only, in Python. Light; gives class, ascendancy, level, skills, items and tree, but no DPS.
3. Parse in Python (Phase 3), and add optional LuaJIT calculation later (Phase 7b).

## Decision
Option 3. Python decodes and parses codes (and fetches pobb.in content), with no extra dependency. Calculations via `build.calcsTab.mainOutput` are an optional add-on, off by default, used only if LuaJIT and PoB data are present. Keep the MIT notice for any PoB files we copy.

## Consequences
- Core app stays small and works without Lua.
- Stats such as DPS are absent unless 7b is enabled, and the UI says so.
- The parser needs fixtures for bad input.
