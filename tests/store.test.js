// Phase 2 store tests (docs/plan.md): reducer apply/undo/redo/reset, actual-vs-simulated
// isolation, the validator gate and the persistence round-trip. The store is pure logic, so these
// run in Node with plain objects -- no engine, no DOM. Run with `npm test`.

import { describe, expect, it } from "vitest";
import {
  createStore, emptyStore, hasRedo, hasUndo, shapeErrors, stepCount, STORAGE_KEY, STORE_VERSION,
} from "../static/store.js";

const item = (over = {}) => ({
  baseId: "Body_Armours_dex",
  level: 82,
  rarity: "rare",
  prefixes: [{ modId: "Body_Armours_dex/IncreasedLife", tierName: "Prime" }],
  suffixes: [{ modId: "Body_Armours_dex/FireResistance", tierName: "of Tzteosh" }],
  ...over,
});

const priced = (amount) => ({ priced: true, amount, unit: "ex" });
const unpricedCost = { priced: false, note: "No price for this on the price sheet." };

const apply = (store, state, cost = priced(1), label = "Exalted Orb") =>
  store.dispatch({ type: "APPLY", state, cost, probability: 0.5, summary: "added a mod", label });

function fakeStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
    raw: (k) => map.get(k),
  };
}

describe("the store starts empty", () => {
  it("has no item, no history and nothing to undo or redo", () => {
    const s = createStore().state;
    expect(s).toEqual(emptyStore());
    expect(s.actual).toBeNull();
    expect(s.simulated).toBeNull();
    expect(hasUndo(s)).toBe(false);
    expect(hasRedo(s)).toBe(false);
    expect(stepCount(s)).toBe(0);
  });
});

describe("SET_ACTUAL", () => {
  it("sets the actual item and copies it into the simulated one", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item(), baseName: "Corsair Coat", notes: ["a note"] });
    const s = store.state;
    expect(s.actual).toEqual(item());
    expect(s.simulated).toEqual(item());
    expect(s.baseName).toBe("Corsair Coat");
    expect(s.notes).toEqual(["a note"]);
    expect(s.lastError).toBeNull();
  });

  it("does not share one object between actual and simulated", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    expect(store.state.actual).not.toBe(store.state.simulated);
  });

  it("refuses an item that fails the validator and keeps the reason", () => {
    const store = createStore({ validate: () => ["That tier needs item level 90."] });
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    expect(store.state.actual).toBeNull();
    expect(store.state.lastError).toBe("That tier needs item level 90.");
  });

  it("refuses a malformed item without a validator", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: { ...item(), level: 0 } });
    expect(store.state.actual).toBeNull();
    expect(store.state.lastError).toMatch(/Item level must be a whole number/);
  });
});

describe("APPLY", () => {
  it("changes only the simulated state and records the step", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    const before = JSON.parse(JSON.stringify(store.state.actual));

    const next = item({ prefixes: [...item().prefixes, { modId: "Body_Armours_dex/BaseSpirit", tierName: "Queen's" }] });
    apply(store, next, priced(2.5));

    const s = store.state;
    expect(s.actual).toEqual(before);
    expect(s.simulated).toEqual(next);
    expect(s.past).toHaveLength(1);
    expect(s.history).toHaveLength(1);
    expect(s.history[0]).toMatchObject({ label: "Exalted Orb", summary: "added a mod", probability: 0.5 });
    expect(s.spentEx).toBe(2.5);
    expect(s.unpriced).toBe(0);
    expect(hasUndo(s)).toBe(true);
  });

  it("counts an unpriced step separately from the exalted total", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    apply(store, item({ rarity: "magic" }), unpricedCost, "Orb of Transmutation");
    expect(store.state.spentEx).toBe(0);
    expect(store.state.unpriced).toBe(1);
  });

  it("refuses an edit with no item to craft", () => {
    const store = createStore();
    apply(store, item());
    expect(store.state.simulated).toBeNull();
    expect(store.state.lastError).toMatch(/no item to craft yet/i);
  });

  it("refuses a state that fails the validator and changes nothing", () => {
    const store = createStore({ validate: (s) => (s.rarity === "normal" ? ["A Normal item can't have modifiers."] : []) });
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    const before = JSON.parse(JSON.stringify(store.state));
    apply(store, item({ rarity: "normal", prefixes: [], suffixes: [] }));
    expect(store.state.simulated).toEqual(before.simulated);
    expect(store.state.past).toHaveLength(0);
    expect(store.state.lastError).toBe("A Normal item can't have modifiers.");
  });

  it("refuses a malformed state", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    apply(store, { baseId: "", level: 82, rarity: "rare", prefixes: [], suffixes: [] });
    expect(store.state.lastError).toMatch(/has no base/);
  });
});

describe("undo, redo and reset", () => {
  const twoSteps = () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    apply(store, item({ suffixes: [{ modId: "Body_Armours_dex/ColdResistance", tierName: "of Haast" }] }), priced(1));
    apply(store, item({ suffixes: [{ modId: "Body_Armours_dex/LightningResistance", tierName: "of Ephij" }] }), priced(2));
    return store;
  };

  it("undo restores the previous simulated state, cost and history", () => {
    const store = twoSteps();
    store.dispatch({ type: "UNDO" });
    const s = store.state;
    expect(s.simulated.suffixes[0].modId).toBe("Body_Armours_dex/ColdResistance");
    expect(s.spentEx).toBe(1);
    expect(s.history).toHaveLength(1);
    expect(hasUndo(s)).toBe(true);
    expect(hasRedo(s)).toBe(true);
  });

  it("redo re-applies the undone step", () => {
    const store = twoSteps();
    store.dispatch({ type: "UNDO" });
    store.dispatch({ type: "REDO" });
    const s = store.state;
    expect(s.simulated.suffixes[0].modId).toBe("Body_Armours_dex/LightningResistance");
    expect(s.spentEx).toBe(3);
    expect(s.history).toHaveLength(2);
    expect(hasRedo(s)).toBe(false);
  });

  it("a new edit after an undo drops the redo stack", () => {
    const store = twoSteps();
    store.dispatch({ type: "UNDO" });
    apply(store, item({ suffixes: [{ modId: "Body_Armours_dex/FireResistance", tierName: "of Tzteosh" }] }), priced(1));
    expect(hasRedo(store.state)).toBe(false);
  });

  it("reset restores the actual item and clears the simulation", () => {
    const store = twoSteps();
    store.dispatch({ type: "RESET" });
    const s = store.state;
    expect(s.simulated).toEqual(s.actual);
    expect(s.past).toHaveLength(0);
    expect(s.future).toHaveLength(0);
    expect(s.spentEx).toBe(0);
    expect(s.unpriced).toBe(0);
    expect(s.history).toHaveLength(0);
    expect(hasUndo(s)).toBe(false);
  });

  it("undo with nothing to undo and redo with nothing to redo are refused", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    store.dispatch({ type: "UNDO" });
    expect(store.state.lastError).toBe("Nothing to undo.");
    store.dispatch({ type: "REDO" });
    expect(store.state.lastError).toBe("Nothing to redo.");
  });

  it("reset with no actual item is refused", () => {
    const store = createStore();
    store.dispatch({ type: "RESET" });
    expect(store.state.lastError).toMatch(/no actual item to reset to/i);
  });

  it("an unknown action is refused and changes nothing", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    const before = JSON.parse(JSON.stringify(store.state));
    store.dispatch({ type: "TELEPORT" });
    expect(store.state.lastError).toMatch(/Unknown store action/);
    expect(store.state.simulated).toEqual(before.simulated);
  });
});

describe("actual is never changed by simulation", () => {
  it("survives apply, undo, redo and reset untouched", () => {
    const store = createStore();
    const actual = item();
    store.dispatch({ type: "SET_ACTUAL", actual });
    const frozen = JSON.parse(JSON.stringify(store.state.actual));

    apply(store, item({ rarity: "magic", prefixes: [], suffixes: [] }));
    store.dispatch({ type: "UNDO" });
    store.dispatch({ type: "REDO" });
    apply(store, item({ suffixes: [] }));
    store.dispatch({ type: "RESET" });

    expect(store.state.actual).toEqual(frozen);
    expect(store.state.actual).toEqual(actual);
  });
});

describe("persistence", () => {
  it("round-trips through local storage and a reload", () => {
    const storage = fakeStorage();
    const first = createStore({ storage });
    first.dispatch({ type: "SET_ACTUAL", actual: item(), baseName: "Corsair Coat", notes: ["a note"] });
    apply(first, item({ suffixes: [{ modId: "Body_Armours_dex/ColdResistance", tierName: "of Haast" }] }), priced(1.5));

    const reloaded = createStore({ storage });
    const s = reloaded.state;
    expect(s.actual).toEqual(item());
    expect(s.simulated).toEqual(item({ suffixes: [{ modId: "Body_Armours_dex/ColdResistance", tierName: "of Haast" }] }));
    expect(s.baseName).toBe("Corsair Coat");
    expect(s.notes).toEqual(["a note"]);
    expect(s.spentEx).toBe(1.5);
    expect(s.history).toHaveLength(1);
    expect(stepCount(s)).toBe(1);
    expect(s.lastError).toBeNull();
    // and the reloaded store still undoes
    reloaded.dispatch({ type: "UNDO" });
    expect(reloaded.state.simulated).toEqual(item());
    expect(reloaded.state.spentEx).toBe(0);
  });

  it("writes to the documented storage key", () => {
    const storage = fakeStorage();
    const store = createStore({ storage });
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    expect(storage.raw(STORAGE_KEY)).toBeTruthy();
    expect(JSON.parse(storage.raw(STORAGE_KEY)).version).toBe(STORE_VERSION);
  });

  it("falls back to a fresh store when the saved data is corrupt", () => {
    const storage = fakeStorage();
    storage.setItem(STORAGE_KEY, "{not json");
    expect(createStore({ storage }).state).toEqual(emptyStore());
  });

  it("falls back to a fresh store when the saved version is wrong", () => {
    const storage = fakeStorage();
    storage.setItem(STORAGE_KEY, JSON.stringify({ ...emptyStore(), version: 999 }));
    expect(createStore({ storage }).state).toEqual(emptyStore());
  });

  it("falls back to a fresh store when a saved item is malformed", () => {
    const storage = fakeStorage();
    storage.setItem(STORAGE_KEY, JSON.stringify({ ...emptyStore(), actual: { baseId: 5 } }));
    expect(createStore({ storage }).state).toEqual(emptyStore());
  });

  it("works without storage and simply does not persist", () => {
    const store = createStore();
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    expect(store.state.actual).toEqual(item());
  });
});

describe("subscribe", () => {
  it("notifies listeners on every change and can be unsubscribed", () => {
    const store = createStore();
    const seen = [];
    const stop = store.subscribe((s) => seen.push(s));
    store.dispatch({ type: "SET_ACTUAL", actual: item() });
    apply(store, item({ rarity: "magic", prefixes: [], suffixes: [] }));
    stop();
    store.dispatch({ type: "RESET" });
    expect(seen).toHaveLength(2);
    expect(seen[1].simulated.rarity).toBe("magic");
  });

  it("a listener that throws does not break the store or other listeners", () => {
    const store = createStore();
    const seen = [];
    store.subscribe(() => { throw new Error("boom"); });
    store.subscribe((s) => seen.push(s));
    expect(() => store.dispatch({ type: "SET_ACTUAL", actual: item() })).not.toThrow();
    expect(seen).toHaveLength(1);
    expect(store.state.actual).toEqual(item());
  });
});

describe("shapeErrors", () => {
  it("accepts a well-formed state and flags each kind of problem", () => {
    expect(shapeErrors(item())).toEqual([]);
    expect(shapeErrors(null)).toEqual(["The item state is missing."]);
    expect(shapeErrors({ ...item(), rarity: "unique" })).toHaveLength(1);
    expect(shapeErrors({ ...item(), prefixes: "no" })).toHaveLength(1);
    expect(shapeErrors({ ...item(), suffixes: [{ modId: "x" }] })).toHaveLength(1);
  });
});