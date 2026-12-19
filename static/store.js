// The crafting workstation's item store (ADR 0003): one place holds the actual item -- what the
// player really has -- and the simulated one, plus undo/redo/reset over the simulation only.
// Panels read from the store and send actions to it; simulation never touches the actual item.
//
// Pure logic, no DOM and no engine import, so app.js wires it to the engine worker and the page
// and the tests (tests/store.test.js) can drive it with plain objects. The deep crafting rules
// (families, tiers, item level, base pools) stay in the engine (engine/validate.ts); this file
// only checks the shape of what it is given and records why an edit was rejected.

export const STORAGE_KEY = "poe2-stash-assistant:craft-store:v1";
export const STORE_VERSION = 1;

const RARITIES = new Set(["normal", "magic", "rare"]);
const SIDES = ["prefixes", "suffixes"];

/**
 * A fresh, empty store. `actual` and `simulated` hold item states as the engine reads them
 * (engine/validate.ts WState): { baseId, level, rarity, prefixes, suffixes, corrupted? }.
 */
export function emptyStore() {
  return {
    version: STORE_VERSION,
    actual: null,
    simulated: null,
    past: [],
    future: [],
    spentEx: 0,
    unpriced: 0,
    history: [],
    notes: [],
    baseName: null,
    lastError: null,
  };
}

const cloneState = (s) =>
  typeof structuredClone === "function" ? structuredClone(s) : JSON.parse(JSON.stringify(s));

/**
 * Structural sanity only: is this shaped like an item state at all? The crafting rules are the
 * engine's job (and `apply` runs them); this catches malformed or half-loaded data so a bad
 * object can never enter the store or local storage.
 */
export function shapeErrors(s) {
  if (!s || typeof s !== "object") return ["The item state is missing."];
  const errors = [];
  if (typeof s.baseId !== "string" || !s.baseId) errors.push("The item state has no base.");
  if (!Number.isInteger(s.level) || s.level < 1 || s.level > 100) {
    errors.push(`Item level must be a whole number from 1 to 100; got ${s.level}.`);
  }
  if (!RARITIES.has(s.rarity)) errors.push(`Item rarity must be normal, magic or rare; got ${s.rarity}.`);
  for (const side of SIDES) {
    const list = s[side];
    if (!Array.isArray(list)) {
      errors.push(`The item's ${side} are missing.`);
      continue;
    }
    for (const m of list) {
      if (!m || typeof m !== "object" || typeof m.modId !== "string" || !m.modId
        || typeof m.tierName !== "string" || !m.tierName) {
        errors.push(`A ${side === "prefixes" ? "prefix" : "suffix"} on the item is malformed.`);
      }
    }
  }
  return errors;
}

export const hasUndo = (s) => s.past.length > 0;
export const hasRedo = (s) => s.future.length > 0;
export const stepCount = (s) => s.past.length;

const snapshot = (s) => ({ simulated: s.simulated, spentEx: s.spentEx, unpriced: s.unpriced, history: s.history });
const restore = (snap) => ({
  simulated: cloneState(snap.simulated),
  spentEx: snap.spentEx,
  unpriced: snap.unpriced,
  history: snap.history,
});

/**
 * `storage` is anything with getItem/setItem (the page passes window.localStorage); omit it to
 * run without persistence. `validate`, when given, is a synchronous (state) => string[] gate run
 * on every edit: any returned sentence rejects the edit and is kept as `lastError`. The page
 * leaves it unset because the deep validation is the engine's async `apply`; the tests inject it
 * to prove an illegal edit is refused. `key` overrides the storage key.
 */
export function createStore({ storage = null, validate = null, key = STORAGE_KEY } = {}) {
  let store = hydrate(storage, key) ?? emptyStore();
  const listeners = new Set();

  function persist() {
    if (!storage) return;
    try {
      storage.setItem(key, JSON.stringify(serialize(store)));
    } catch (e) {
      /* private mode or a full quota: the store simply won't survive a reload. */
    }
  }

  function emit() {
    for (const fn of listeners) {
      try {
        fn(store);
      } catch (e) {
        /* one broken listener must not stop the others or corrupt the store. */
      }
    }
  }

  function reject(errors) {
    store = { ...store, lastError: errors.length ? errors.join(" ") : "That edit was rejected." };
    emit();
    return store;
  }

  function dispatch(action) {
    switch (action && action.type) {
      case "SET_ACTUAL": {
        const errors = shapeErrors(action.actual);
        if (!errors.length && validate) errors.push(...validate(action.actual));
        if (errors.length) return reject(errors);
        store = {
          ...store,
          actual: cloneState(action.actual),
          simulated: cloneState(action.actual),
          past: [],
          future: [],
          spentEx: 0,
          unpriced: 0,
          history: [],
          notes: Array.isArray(action.notes) ? [...action.notes] : [],
          baseName: action.baseName ?? null,
          lastError: null,
        };
        break;
      }
      case "APPLY": {
        if (!store.simulated) {
          return reject(["There is no item to craft yet. Start a session or paste an item first."]);
        }
        const errors = shapeErrors(action.state);
        if (!errors.length && validate) errors.push(...validate(action.state));
        if (errors.length) return reject(errors);
        const cost = action.cost && typeof action.cost === "object" ? action.cost : { priced: false };
        store = {
          ...store,
          past: [...store.past, snapshot(store)],
          future: [],
          simulated: cloneState(action.state),
          spentEx: cost.priced ? store.spentEx + (cost.amount ?? 0) : store.spentEx,
          unpriced: cost.priced ? store.unpriced : store.unpriced + 1,
          history: [...store.history, {
            label: action.label ?? "",
            summary: action.summary ?? "",
            cost,
            probability: action.probability ?? null,
          }],
          lastError: null,
        };
        break;
      }
      case "UNDO": {
        if (!store.past.length) return reject(["Nothing to undo."]);
        const past = store.past.slice(0, -1);
        const prev = store.past[store.past.length - 1];
        store = { ...store, ...restore(prev), past, future: [...store.future, snapshot(store)] };
        break;
      }
      case "REDO": {
        if (!store.future.length) return reject(["Nothing to redo."]);
        const future = store.future.slice(0, -1);
        const next = store.future[store.future.length - 1];
        store = { ...store, ...restore(next), past: [...store.past, snapshot(store)], future };
        break;
      }
      case "RESET": {
        if (!store.actual) return reject(["There is no actual item to reset to. Start a session first."]);
        store = {
          ...store,
          simulated: cloneState(store.actual),
          past: [],
          future: [],
          spentEx: 0,
          unpriced: 0,
          history: [],
          lastError: null,
        };
        break;
      }
      case "CLEAR_ERROR": {
        if (!store.lastError) return store;
        store = { ...store, lastError: null };
        break;
      }
      default:
        return reject([`Unknown store action "${action && action.type}".`]);
    }
    persist();
    emit();
    return store;
  }

  return {
    dispatch,
    get state() {
      return store;
    },
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}

/** What survives a reload: the item states, the undo stacks and the recorded steps. */
function serialize(s) {
  return {
    version: STORE_VERSION,
    actual: s.actual,
    simulated: s.simulated,
    past: s.past,
    future: s.future,
    spentEx: s.spentEx,
    unpriced: s.unpriced,
    history: s.history,
    notes: s.notes,
    baseName: s.baseName,
  };
}

/** Read a persisted store back, or null when there is none, it is the wrong version, or it is corrupt. */
function hydrate(storage, key) {
  if (!storage) return null;
  try {
    const raw = storage.getItem(key);
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (!data || data.version !== STORE_VERSION) return null;
    for (const s of [data.actual, data.simulated]) {
      if (s != null && shapeErrors(s).length) return null;
    }
    if (!Array.isArray(data.past) || !Array.isArray(data.future)
      || !Array.isArray(data.history) || !Array.isArray(data.notes)) return null;
    if (typeof data.spentEx !== "number" || typeof data.unpriced !== "number") return null;
    return { ...emptyStore(), ...data, lastError: null };
  } catch (e) {
    return null;
  }
}