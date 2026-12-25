// The pure, DOM-free decisions behind the four crafting panels. app.js renders (and escapes) what
// these return; tests/craft-view.test.js drives them with plain objects.

export const GUIDED_OUTCOMES = 12;

export const fmtEx = (n) => `${n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1) : n.toFixed(2)} ex`;
export const fmtPct = (p) => (p >= 0.1 ? `${(p * 100).toFixed(1)}%` : p >= 0.001 ? `${(p * 100).toFixed(2)}%` : p > 0 ? "<0.1%" : "0%");
export const capitalise = (s) => s.charAt(0).toUpperCase() + s.slice(1);

export const modeFromButton = (id) => (id === "mode-advanced" ? "advanced" : "guided");

const tierRange = (o) => {
  if (!o.tiers || !o.tiers.length) return "";
  const best = o.tiers[0].display;
  const worst = o.tiers[o.tiers.length - 1].display;
  return best === worst ? `Tier ${best}` : `Tiers ${best} to ${worst}`;
};

export function outcomeDesc(o, advanced) {
  if (!o.tiers || !o.tiers.length) return "";
  if (!advanced) return tierRange(o);
  return o.tiers.map((t) => `T${t.display} ${t.values}${t.probability != null && o.kind === "exclusive" ? ` ${fmtPct(t.probability)}` : ""}`).join(" · ");
}

export function outcomeClass(o, targeted) {
  if (targeted) return "outcome-ideal";
  if (o.remove && !o.add) return "outcome-removed";
  return "outcome-other";
}

// Which outcomes of one action are listed, and how each reads. moreTotal is null when all are shown.
export function outcomeList(res, { advanced, showAll, targeted }) {
  const shown = advanced || showAll ? res.outcomes : res.outcomes.slice(0, GUIDED_OUTCOMES);
  return {
    outcomes: shown.map((o) => ({
      label: o.label,
      clickable: !!(o.add || o.remove),
      pct: o.kind === "choice" ? "Your pick" : fmtPct(o.probability),
      desc: outcomeDesc(o, advanced),
      note: o.kind === "marginal" ? " (chance it's among the 4)" : "",
      cls: outcomeClass(o, targeted),
    })),
    moreTotal: res.available && shown.length < res.outcomes.length ? res.outcomes.length : null,
  };
}

export const modMeta = (m) => `tier ${m.tier}${m.fractured ? ", fractured" : ""}${m.desecrated ? ", desecrated" : ""}`;

// Mod database search: blocked mods are never listed; at most 20 hits.
export function searchMods(mods, q) {
  const needle = q.toLowerCase();
  return mods.filter((m) => !m.blocked && m.text.toLowerCase().includes(needle)).slice(0, 20);
}

export function unavailableSummary(rows, advanced) {
  const list = rows.filter((r) => !r.available);
  if (!list.length) return null;
  return {
    summary: `${list.length} ${list.length === 1 ? "action isn't" : "actions aren't"} available on this item`,
    open: advanced,
    items: list.map((r) => ({ label: r.label, reason: r.reason })),
  };
}

const ADVICE_COLORS = { stop: "red", recover: "orange", restart: "gold", continue: "green" };

export function adviceCards(adviceList, availableCount) {
  if (!availableCount) return [];
  return adviceList.map((a) => ({ cls: ADVICE_COLORS[a.kind] || "blue", title: capitalise(a.kind), reason: a.reason }));
}

const BOUNDS = { exact: "exact", upper: "upper bound", lower: "lower bound" };

// amount is "unknown" whenever the tree has no finite expected cost.
export function expectedCost(tree) {
  const cost = tree ? tree.root_expected_cost : null;
  const bound = tree && tree.root_bound ? BOUNDS[tree.root_bound] || tree.root_bound : null;
  const known = cost != null && Number.isFinite(cost);
  return { known, amount: known ? fmtEx(cost) : "unknown", bound };
}

// The live tiers object for a slot: callers add to it, so an unsaved slot gets a real entry.
export function slotTiers(targets, slot) {
  const entry = targets[slot] || (targets[slot] = {});
  return entry.tiers || (entry.tiers = {});
}
