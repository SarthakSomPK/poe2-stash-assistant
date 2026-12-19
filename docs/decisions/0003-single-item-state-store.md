# 0003. One authoritative item-state store in the frontend

- Status: accepted
- Date: 2026-12-19

## Context
Today the item lives in several places (server session, form fields, rendered panels), which causes drift and a wrong "expired" message when server sessions are lost.

## Options
1. Keep server sessions.
2. Keep state per panel and sync.
3. One frontend store, with panels reading from it.

## Decision
Option 3. A single store holds two states: actual (what the player really has) and simulated (what-if steps). It has undo, redo and reset. The inspector, tree, advisor and stats only read from it and send actions to it. Every action passes the validator (ADR 0002). State is persisted locally so a reload does not lose it. The server holds no crafting session state.

## Consequences
- Simulation can never change the actual item.
- Panels are simple views and easy to test with plain objects.
- The store needs a clear action and state schema, written in Phase 2.
