// Phase 6 view-model tests (docs/plan.md): panel decisions and mode switching. Run with `npm test`.

import { describe, expect, it } from "vitest";
import {
  adviceCards, expectedCost, GUIDED_OUTCOMES, modeFromButton, modMeta, outcomeList, searchMods,
  slotTiers, unavailableSummary,
} from "../static/craft-view.js";

// Synthetic values in the engine's output shape; not real game data.
const outcome = (i) => ({
  label: `test mod ${i}`,
  kind: "exclusive",
  probability: 0.5,
  add: { modId: `m${i}`, text: `test mod ${i}` },
  tiers: [{ display: 1, values: "a", probability: 0.25 }, { display: 2, values: "b", probability: 0.25 }],
});
const res = { available: true, outcomes: Array.from({ length: GUIDED_OUTCOMES + 1 }, (_, i) => outcome(i)) };
const view = (mode, over = {}) => outcomeList(res, { advanced: mode === "advanced", showAll: false, targeted: false, ...over });

describe("mode switching", () => {
  it("maps the toggle button to a mode", () => {
    expect(modeFromButton("mode-advanced")).toBe("advanced");
    expect(modeFromButton("mode-guided")).toBe("guided");
  });

  it("changes which outcomes show and how they read, and back again", () => {
    const guided = view(modeFromButton("mode-guided"));
    expect(guided.outcomes).toHaveLength(GUIDED_OUTCOMES);
    expect(guided.moreTotal).toBe(res.outcomes.length);
    expect(guided.outcomes[0].desc).toBe("Tiers 1 to 2");

    const advanced = view(modeFromButton("mode-advanced"));
    expect(advanced.outcomes).toHaveLength(res.outcomes.length);
    expect(advanced.moreTotal).toBeNull();
    expect(advanced.outcomes[0].desc).toBe("T1 a 25.0% · T2 b 25.0%");

    expect(view(modeFromButton("mode-guided"))).toEqual(guided);
  });

  it("shows everything in guided mode after Show all", () => {
    expect(view("guided", { showAll: true }).outcomes).toHaveLength(res.outcomes.length);
  });

  it("opens the unavailable list in advanced mode only, with the reasons", () => {
    const rows = [{ available: false, label: "x", reason: "why" }];
    expect(unavailableSummary(rows, false).open).toBe(false);
    expect(unavailableSummary(rows, true)).toMatchObject({ open: true, items: [{ label: "x", reason: "why" }] });
    expect(unavailableSummary([{ available: true }], true)).toBeNull();
  });
});

describe("panels", () => {
  it("marks choice, marginal and removal outcomes", () => {
    const list = outcomeList({ available: true, outcomes: [
      { label: "c", kind: "choice" }, { label: "r", kind: "marginal", probability: 0.5, remove: { modId: "m" } },
    ] }, { advanced: false, showAll: false, targeted: false });
    expect(list.outcomes[0]).toMatchObject({ pct: "Your pick", clickable: false, desc: "" });
    expect(list.outcomes[1]).toMatchObject({ clickable: true, cls: "outcome-removed", note: " (chance it's among the 4)" });
  });

  it("searches the mod database, hiding blocked mods", () => {
    const mods = [{ text: "Test Life", tier: 1 }, { text: "test life two", blocked: "reason" }, { text: "other" }];
    expect(searchMods(mods, "LIFE")).toEqual([mods[0]]);
    expect(modMeta({ tier: 2, fractured: true })).toBe("tier 2, fractured");
  });

  it("builds advice cards only when an action is available", () => {
    const advice = [{ kind: "stop", reason: "why" }];
    expect(adviceCards(advice, 1)).toEqual([{ cls: "red", title: "Stop", reason: "why" }]);
    expect(adviceCards(advice, 0)).toEqual([]);
  });

  it("says unknown when there is no finite expected cost", () => {
    expect(expectedCost(null)).toEqual({ known: false, amount: "unknown", bound: null });
    expect(expectedCost({ root_expected_cost: null, root_bound: "lower" })).toMatchObject({ amount: "unknown", bound: "lower bound" });
    expect(expectedCost({ root_expected_cost: 2, root_bound: "exact" })).toEqual({ known: true, amount: "2.00 ex", bound: "exact" });
  });

  it("creates a real entry for a slot with no saved targets", () => {
    const targets = {};
    (slotTiers(targets, "Ring").Desirable ||= []).push({ id: "", text: "t" });
    expect(targets.Ring.tiers.Desirable).toHaveLength(1);
  });
});
