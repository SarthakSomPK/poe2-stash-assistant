// The workstation's engine API, pure (no Worker, no DOM) so vitest can call it directly.
// worker.ts is a thin message adapter over these functions.
//
// Every probability here is POE2_HTC's `stepProbability` (or the function it dispatches to); nothing
// is estimated locally. Where the engine has no answer, the result says so instead of guessing.

import {
  ALCHEMY_MOD_COUNT, essenceLevelOf, indexPatch, indexPrices, limitsOf, parseItemText, pricesForBase,
  readPastedItem, resolveMod, rollLabel, stepCost, stepIsPriced, stepProbability, tierDisplay, withAffix,
  type BasesFile, type ItemState, type Mod, type ModsFile, type PatchData, type PlanStep, type PricedStep,
  type Prices, type PricesFile, type Rarity,
} from './upstream.ts';
import {
  ACTIONS, actionById, addBlockedReason, blockedReason, fromItemState, modText, slotLimits, toItemState,
  validateState, type ActionDef, type WMod, type WState,
} from './validate.ts';

export interface Engine {
  readonly data: PatchData;
  readonly prices: Prices;
}

export function makeEngine(mods: ModsFile, bases: BasesFile, prices: PricesFile): Engine {
  return { data: indexPatch(mods, bases), prices: indexPrices(prices) };
}

export interface EngineInfo {
  readonly patch: string;
  readonly pricesUpdated?: string;
  readonly pricesUnit?: string;
  readonly pricesLeague?: string;
  readonly pricesEstimated?: boolean;
  readonly mods: number;
  readonly bases: number;
}

export function info(eng: Engine): EngineInfo {
  const m = eng.prices.meta;
  return {
    patch: eng.data.patch,
    ...(m?.updated ?? m?.generated ? { pricesUpdated: m?.updated ?? m?.generated } : {}),
    ...(m?.unit ? { pricesUnit: m.unit } : {}),
    ...(m?.league ? { pricesLeague: m.league } : {}),
    ...(m?.estimated !== undefined ? { pricesEstimated: m.estimated } : {}),
    mods: eng.data.mods.size,
    bases: eng.data.bases.size,
  };
}

// ── Bases ─────────────────────────────────────────────────────────────────────

export interface BaseHit { readonly id: string; readonly name: string; readonly category: string; }

/** Item base names matching `q` (case-insensitive substring), at most `limit`. Tablets excluded. */
export function searchBases(eng: Engine, q: string, limit = 50): BaseHit[] {
  const needle = q.trim().toLowerCase();
  const hits: BaseHit[] = [];
  for (const b of eng.data.bases.values()) {
    if (b.category === 'Tablets') continue;
    for (const name of b.bases ?? [b.name]) {
      if (!needle || name.toLowerCase().includes(needle)) hits.push({ id: b.id, name, category: b.category });
    }
  }
  hits.sort((x, y) => x.name.localeCompare(y.name));
  return hits.slice(0, limit);
}

/** The base group for an exact item base name ("Corsair Coat"), or undefined. */
export function baseIdForName(eng: Engine, name: string): string | undefined {
  const n = name.trim().toLowerCase();
  for (const b of eng.data.bases.values()) {
    if ((b.bases ?? [b.name]).some((x) => x.toLowerCase() === n)) return b.id;
  }
  return undefined;
}

export function getBase(eng: Engine, id: string) {
  const b = eng.data.bases.get(id);
  if (!b) return null;
  const lim = limitsOf(b);
  return {
    id: b.id, name: b.name, category: b.category, names: b.bases ?? [b.name],
    limits: { prefixes: lim.prefixes, suffixes: lim.suffixes, crafted: lim.crafted },
    magicLimits: slotLimits(b, 'magic'),
    pool: {
      prefixes: b.pools.normal.prefixes.length, suffixes: b.pools.normal.suffixes.length,
      essence: b.pools.essence.prefixes.length + b.pools.essence.suffixes.length,
      desecrated: b.pools.desecrated.prefixes.length + b.pools.desecrated.suffixes.length,
    },
  };
}

export function whiteState(eng: Engine, baseId: string, level: number): WState {
  if (!eng.data.bases.has(baseId)) throw new Error(`Unknown base "${baseId}".`);
  return { baseId, level, rarity: 'normal', prefixes: [], suffixes: [] };
}

// ── Mods and tiers ────────────────────────────────────────────────────────────

export interface TierView {
  readonly name: string;
  /** 1 = best, as the game shows it. */
  readonly display: number;
  readonly ilvl: number;
  readonly weight: number;
  readonly ranges: readonly (readonly number[])[];
  readonly values: string;
  readonly available: boolean;
  readonly probability?: number;
}

const tierViews = (mod: Mod, level: number): TierView[] =>
  mod.tiers.map((t, i) => ({
    name: t.name, display: mod.tiers.length - i, ilvl: t.ilvl, weight: t.weight, ranges: t.ranges,
    values: t.ranges.map(rollLabel).filter(Boolean).join(', '), available: t.ilvl <= level,
  }));

/** Mod text with a tier's roll ranges filled in, e.g. "+(80–89) to maximum Life". */
export function textAtTier(mod: Mod, tierName: string): string {
  const t = mod.tiers.find((x) => x.name === tierName);
  const text = modText(mod);
  if (!t) return text;
  let i = 0;
  return text.replace(/#/g, () => {
    const r = t.ranges[i++];
    if (!r) return '#';
    const v = rollLabel(r);
    return v.includes('–') ? `(${v})` : v;
  });
}

// ── Steps ─────────────────────────────────────────────────────────────────────

const RESULT_RARITY: Record<NonNullable<ActionDef['currency']>, Rarity | undefined> = {
  transmute: 'magic', augment: 'magic', regal: 'rare', exalt: undefined,
};

function addStep(a: ActionDef, add: string, minTierIndex?: number): PlanStep {
  const base = {
    add,
    ...(a.tier ? { tier: a.tier } : {}),
    ...(minTierIndex ? { minTierIndex } : {}),
  };
  switch (a.currency) {
    case 'transmute': return { currency: 'transmute', ...base };
    case 'augment': return { currency: 'augment', ...base };
    case 'regal': return { currency: 'regal', ...base };
    default: return { currency: 'exalt', ...base, ...(a.constrainTo ? { constrainTo: a.constrainTo } : {}) };
  }
}

function chaosStep(a: ActionDef, remove: string, add: string, minTierIndex?: number): PlanStep {
  return {
    currency: 'chaos', remove, add,
    ...(a.tier ? { tier: a.tier } : {}),
    ...(minTierIndex ? { minTierIndex } : {}),
    ...(a.chaosOmen ? { omen: a.chaosOmen } : {}),
  };
}

/** The step used to price an action (no target needed). */
function pricedStepOf(a: ActionDef): PricedStep | undefined {
  switch (a.kind) {
    case 'add': return { currency: a.currency!, ...(a.tier ? { tier: a.tier } : {}), ...(a.constrainTo ? { constrainTo: a.constrainTo } : {}) };
    case 'chaos': return { currency: 'chaos', ...(a.tier ? { tier: a.tier } : {}), ...(a.chaosOmen ? { omen: a.chaosOmen } : {}) };
    case 'annul': return { currency: 'annul', ...(a.annulOmen && a.annulOmen !== 'none' ? { omen: a.annulOmen } : {}) };
    case 'alchemy': return { currency: 'alchemy' };
    default: return undefined;
  }
}

export interface Cost {
  readonly priced: boolean;
  /** In the price sheet's unit (exalt-equivalents). Absent when the sheet has no price. */
  readonly amount?: number;
  readonly unit?: string;
  readonly note?: string;
}

function costOf(eng: Engine, st: ItemState, step: PricedStep | undefined, note?: string): Cost {
  if (!step) return { priced: false, note: note ?? 'Depends on which one you use.' };
  const sheet = pricesForBase(eng.prices, st.base);
  if (!stepIsPriced(sheet, step)) return { priced: false, note: 'No price for this on the price sheet.' };
  return { priced: true, amount: stepCost(sheet, step), unit: eng.prices.meta?.unit ?? 'exalt-equivalent' };
}

// ── Outcomes ──────────────────────────────────────────────────────────────────

export interface TierOutcome {
  readonly tierName: string;
  readonly display: number;
  readonly ilvl: number;
  readonly values: string;
  /** Absent for alchemy, where the engine models "this mod, any tier". */
  readonly probability?: number;
  readonly preview?: WState;
  readonly cost?: Cost;
}

export interface Outcome {
  readonly key: string;
  readonly label: string;
  /**
   * `exclusive` outcomes partition the result (they sum to the action's total). `marginal` ones are
   * "this mod is among the results" (alchemy) and overlap. `choice` means you pick it (essence: P=1).
   */
  readonly kind: 'exclusive' | 'marginal' | 'choice';
  readonly probability: number;
  readonly add?: { readonly modId: string; readonly side: 'prefix' | 'suffix'; readonly text: string };
  readonly remove?: { readonly modId: string; readonly text: string };
  readonly tiers?: readonly TierOutcome[];
  /** The resulting item, when the outcome fixes it completely (a removal). Add outcomes carry it per tier. */
  readonly preview?: WState;
}

export interface OutcomesResult {
  readonly action: string;
  readonly available: boolean;
  readonly reason?: string;
  readonly kind?: Outcome['kind'];
  readonly total: number;
  readonly outcomes: readonly Outcome[];
  readonly note?: string;
}

/** P(exactly tier i) for each tier, from the engine's "tier i or better" probabilities. */
function tierSplit(probAtLeast: (i: number) => number, n: number): number[] {
  const atLeast: number[] = [];
  for (let i = 0; i <= n; i++) atLeast.push(i === n ? 0 : probAtLeast(i));
  return atLeast.slice(0, n).map((p, i) => Math.max(0, p - atLeast[i + 1]!));
}

function addCandidates(st: ItemState, essence = false): string[] {
  const pool = essence ? st.base.pools.essence : st.base.pools.normal;
  return [...pool.prefixes, ...pool.suffixes];
}

function removeMod(s: WState, modId: string): WState {
  return {
    ...s,
    prefixes: s.prefixes.filter((m) => m.modId !== modId),
    suffixes: s.suffixes.filter((m) => m.modId !== modId),
  };
}

function addMod(data: PatchData, s: WState, add: WMod, rarity?: Rarity): WState {
  const mod = resolveMod(data, add.modId);
  const placed: WMod = { modId: add.modId, tierName: add.tierName };
  return {
    ...s,
    ...(rarity ? { rarity } : {}),
    prefixes: mod.type === 'prefix' ? [...s.prefixes, placed] : s.prefixes,
    suffixes: mod.type === 'suffix' ? [...s.suffixes, placed] : s.suffixes,
  };
}

const placedText = (data: PatchData, m: WMod): string => textAtTier(resolveMod(data, m.modId), m.tierName);

function addOutcomes(
  eng: Engine, st: ItemState, s: WState, ids: readonly string[],
  prob: (modId: string, minTierIndex?: number) => number, rarity: Rarity | undefined, from: WState,
  keyPrefix = '', tierCost?: (mod: Mod, tierName: string) => Cost | undefined,
): Outcome[] {
  const out: Outcome[] = [];
  for (const id of ids) {
    const mod = eng.data.mods.get(id);
    if (!mod) continue;
    const any = prob(id);
    if (!(any > 0)) continue;
    const split = tierSplit((i) => prob(id, i), mod.tiers.length);
    const tiers: TierOutcome[] = [];
    split.forEach((p, i) => {
      if (!(p > 0)) return;
      const t = mod.tiers[i]!;
      const c = tierCost?.(mod, t.name);
      tiers.push({
        tierName: t.name, display: mod.tiers.length - i, ilvl: t.ilvl,
        values: t.ranges.map(rollLabel).filter(Boolean).join(', '), probability: p,
        preview: addMod(eng.data, from, { modId: id, tierName: t.name }, rarity),
        ...(c ? { cost: c } : {}),
      });
    });
    tiers.sort((a, b) => a.display - b.display);
    out.push({
      key: `${keyPrefix}add:${id}`, label: modText(mod), kind: 'exclusive', probability: any,
      add: { modId: id, side: mod.type, text: modText(mod) }, tiers,
      ...(tiers.length === 1 ? { preview: tiers[0]!.preview! } : {}),
    });
  }
  void st; void s;
  return out;
}

function removableMods(s: WState): WMod[] {
  return [...s.prefixes, ...s.suffixes].filter((m) => !m.fractured);
}

/**
 * Every outcome of `actionId` on `s`, with the engine's probabilities. `targets` (mod ids) narrows the
 * added mod for add, chaos and alchemy; for alchemy it also adds one outcome "all targets at once".
 */
export function outcomes(eng: Engine, s: WState, actionId: string, targets?: readonly string[]): OutcomesResult {
  const a = actionById(actionId);
  if (!a) return { action: actionId, available: false, reason: `Unknown action "${actionId}".`, total: 0, outcomes: [] };
  const reason = blockedReason(eng.data, s, a);
  if (reason) return { action: a.id, available: false, reason, total: 0, outcomes: [] };
  const st = toItemState(eng.data, s);
  const want = targets && targets.length ? new Set(targets) : undefined;
  const pick = (ids: readonly string[]): string[] => (want ? ids.filter((id) => want.has(id)) : [...ids]);
  let list: Outcome[] = [];
  let kind: Outcome['kind'] = 'exclusive';
  let note: string | undefined;

  switch (a.kind) {
    case 'add': {
      const rarity = RESULT_RARITY[a.currency!];
      list = addOutcomes(eng, st, s, pick(addCandidates(st)),
        (id, i) => stepProbability(eng.data, st, addStep(a, id, i)), rarity, s);
      break;
    }
    case 'annul': {
      for (const m of removableMods(s)) {
        const p = stepProbability(eng.data, st, {
          currency: 'annul', remove: m.modId, ...(a.annulOmen && a.annulOmen !== 'none' ? { omen: a.annulOmen } : {}),
        });
        if (!(p > 0)) continue;
        list.push({
          key: `remove:${m.modId}`, label: `Removes ${placedText(eng.data, m)}`, kind: 'exclusive', probability: p,
          remove: { modId: m.modId, text: placedText(eng.data, m) }, preview: removeMod(s, m.modId),
        });
      }
      break;
    }
    case 'chaos': {
      for (const r of removableMods(s)) {
        const after = removeMod(s, r.modId);
        const adds = addOutcomes(eng, st, s, pick(addCandidates(st)),
          (id, i) => stepProbability(eng.data, st, chaosStep(a, r.modId, id, i)), undefined, after, `remove:${r.modId}:`);
        const removedText = placedText(eng.data, r);
        for (const o of adds) {
          list.push({ ...o, label: `${removedText} becomes ${o.label}`, remove: { modId: r.modId, text: removedText } });
        }
      }
      break;
    }
    case 'alchemy': {
      kind = 'marginal';
      note = 'Alchemy adds 4 modifiers at once. Each row is the chance that modifier is among them, so the rows overlap. After using it, record all 4 modifiers you got.';
      for (const id of pick(addCandidates(st))) {
        const mod = eng.data.mods.get(id);
        if (!mod) continue;
        const p = stepProbability(eng.data, st, { currency: 'alchemy', adds: [id] });
        if (!(p > 0)) continue;
        list.push({
          key: `alch:${id}`, label: modText(mod), kind: 'marginal', probability: p,
          add: { modId: id, side: mod.type, text: modText(mod) },
          tiers: mod.tiers.flatMap((t, i) => (t.ilvl <= s.level
            ? [{ tierName: t.name, display: mod.tiers.length - i, ilvl: t.ilvl, values: t.ranges.map(rollLabel).filter(Boolean).join(', ') }]
            : [])).sort((x, y) => x.display - y.display),
        });
      }
      if (want && want.size > 1 && want.size <= ALCHEMY_MOD_COUNT) {
        const ids = [...want];
        const p = stepProbability(eng.data, st, { currency: 'alchemy', adds: ids });
        list.unshift({
          key: `alch-all:${ids.join(',')}`, label: `All ${ids.length} chosen modifiers at once`, kind: 'marginal', probability: p,
        });
      }
      break;
    }
    case 'essence': {
      kind = 'choice';
      note = 'An Essence adds its modifier for certain and makes the item Rare. Pick the essence you will use.';
      const essenceTierCost = (mod: Mod, tierName: string): Cost => {
        const level = essenceLevelOf(tierName);
        return costOf(eng, st, { currency: 'essence', add: mod.id, ...(level ? { essenceLevel: level } : {}) });
      };
      for (const id of pick(addCandidates(st, true))) {
        const mod = eng.data.mods.get(id);
        if (!mod || mod.source !== 'essence') continue;
        const tiers: TierOutcome[] = [];
        mod.tiers.forEach((t, i) => {
          const p = stepProbability(eng.data, st, { currency: 'essence', add: id, essenceTier: i });
          if (!(p > 0)) return;
          tiers.push({
            tierName: t.name, display: mod.tiers.length - i, ilvl: t.ilvl,
            values: t.ranges.map(rollLabel).filter(Boolean).join(', '), probability: p,
            preview: addMod(eng.data, s, { modId: id, tierName: t.name }, 'rare'), cost: essenceTierCost(mod, t.name),
          });
        });
        if (!tiers.length) continue;
        tiers.sort((x, y) => x.display - y.display);
        list.push({
          key: `essence:${id}`, label: modText(mod), kind: 'choice', probability: 1,
          add: { modId: id, side: mod.type, text: modText(mod) }, tiers,
        });
      }
      break;
    }
  }

  list.sort((x, y) => y.probability - x.probability);
  const total = kind === 'exclusive' ? list.reduce((sum, o) => sum + o.probability, 0) : list.length ? 1 : 0;
  if (!list.length) {
    const why = want
      ? 'None of the chosen target modifiers can result from this action on this item.'
      : 'No modifier can result from this action on this item: every candidate is blocked by item level, a full side, or a modifier family already on the item.';
    return { action: a.id, available: false, reason: why, kind, total: 0, outcomes: [] };
  }
  return { action: a.id, available: true, kind, total, outcomes: list, ...(note ? { note } : {}) };
}

// ── Actions ───────────────────────────────────────────────────────────────────

export interface ActionRow {
  readonly id: string;
  readonly label: string;
  readonly kind: ActionDef['kind'];
  readonly available: boolean;
  readonly reason?: string;
  readonly cost?: Cost;
}

/** Every action the workstation knows, with whether it can be used now and, if not, exactly why. */
export function actions(eng: Engine, s: WState): ActionRow[] {
  const st = toItemState(eng.data, s);
  return ACTIONS.map((a) => {
    const row = { id: a.id, label: a.label, kind: a.kind };
    if (a.kind === 'unsupported') return { ...row, available: false, reason: a.why! };
    const cost = costOf(eng, st, pricedStepOf(a), a.kind === 'essence' ? 'Depends on which essence you use.' : undefined);
    const reason = blockedReason(eng.data, s, a);
    if (reason) return { ...row, available: false, reason, cost };
    const res = outcomes(eng, s, a.id);
    return res.available ? { ...row, available: true, cost } : { ...row, available: false, reason: res.reason!, cost };
  });
}

// ── Eligible mods ─────────────────────────────────────────────────────────────

export interface ModFilter {
  readonly side?: 'prefix' | 'suffix';
  readonly source?: 'normal' | 'essence' | 'desecrated';
  /** Odds are shown for this action; default: the natural add for the rarity. */
  readonly action?: string;
  readonly q?: string;
}

export interface EligibleMod {
  readonly id: string;
  readonly text: string;
  readonly side: 'prefix' | 'suffix';
  readonly source: Mod['source'];
  readonly family: string;
  readonly families: readonly string[];
  readonly tags: readonly string[];
  readonly tiers: readonly TierView[];
  readonly probability?: number;
  readonly blocked?: string;
}

const NATURAL_ADD: Record<Rarity, string> = { normal: 'transmute', magic: 'augment', rare: 'exalt' };

export function eligibleMods(eng: Engine, s: WState, filter: ModFilter = {}): { action?: string; mods: EligibleMod[] } {
  const st = toItemState(eng.data, s);
  const source = filter.source ?? 'normal';
  const pool = source === 'desecrated' ? st.base.pools.desecrated : source === 'essence' ? st.base.pools.essence : st.base.pools.normal;
  const ids = filter.side === 'prefix' ? pool.prefixes : filter.side === 'suffix' ? pool.suffixes : [...pool.prefixes, ...pool.suffixes];
  const aid = filter.action ?? (source === 'normal' ? NATURAL_ADD[s.rarity] : undefined);
  const a = aid ? actionById(aid) : undefined;
  const usable = a && a.kind === 'add' && !blockedReason(eng.data, s, a) ? a : undefined;
  const q = filter.q?.trim().toLowerCase();
  const mods: EligibleMod[] = [];
  for (const id of ids) {
    const mod = eng.data.mods.get(id);
    if (!mod) continue;
    if (q && !modText(mod).toLowerCase().includes(q)) continue;
    let tiers = tierViews(mod, s.level);
    let probability: number | undefined;
    let blocked: string | undefined;
    if (usable) {
      const prob = (i?: number): number => stepProbability(eng.data, st, addStep(usable, id, i));
      probability = prob();
      const split = tierSplit((i) => prob(i), mod.tiers.length);
      tiers = tiers.map((t, i) => ({ ...t, probability: split[i]! }));
      if (!(probability > 0)) blocked = addBlockedReason(eng.data, st, mod, RESULT_RARITY[usable.currency!] ?? s.rarity);
    }
    mods.push({
      id, text: modText(mod), side: mod.type, source: mod.source, family: mod.family,
      families: mod.families ?? [mod.family], tags: mod.tags,
      tiers: [...tiers].sort((x, y) => x.display - y.display),
      ...(probability !== undefined ? { probability } : {}),
      ...(blocked ? { blocked } : {}),
    });
  }
  return { ...(usable ? { action: usable.id } : {}), mods };
}

// ── Apply ─────────────────────────────────────────────────────────────────────

export interface Chosen {
  readonly add?: { readonly modId: string; readonly tierName: string };
  readonly remove?: string;
  readonly adds?: readonly { readonly modId: string; readonly tierName: string }[];
}

export type ApplyResult =
  | { readonly ok: true; readonly state: WState; readonly probability: number; readonly cost: Cost; readonly summary: string }
  | { readonly ok: false; readonly error: string };

const fail = (error: string): ApplyResult => ({ ok: false, error });

/** Apply what actually happened in game. Rejects anything the engine says can't happen. */
export function apply(eng: Engine, s: WState, actionId: string, chosen: Chosen): ApplyResult {
  const a = actionById(actionId);
  if (!a) return fail(`Unknown action "${actionId}".`);
  const pre = validateState(eng.data, s);
  if (pre.length) return fail(`The current item isn't valid: ${pre.join(' ')}`);
  const reason = blockedReason(eng.data, s, a);
  if (reason) return fail(reason);
  const st = toItemState(eng.data, s);
  const tierIndex = (mod: Mod, tierName: string): number => mod.tiers.findIndex((t) => t.name === tierName);
  const getMod = (id: string): Mod | undefined => eng.data.mods.get(id);
  let next: WState;
  let p: number;
  let cost: Cost = costOf(eng, st, pricedStepOf(a));
  let summary: string;

  switch (a.kind) {
    case 'add': case 'essence': {
      if (!chosen.add) return fail('Say which modifier was added.');
      const mod = getMod(chosen.add.modId);
      if (!mod) return fail(`Unknown modifier "${chosen.add.modId}".`);
      const i = tierIndex(mod, chosen.add.tierName);
      if (i < 0) return fail(`"${modText(mod)}" has no tier named "${chosen.add.tierName}".`);
      const rarity = a.kind === 'essence' ? 'rare' : RESULT_RARITY[a.currency!];
      if (a.kind === 'essence') {
        p = stepProbability(eng.data, st, { currency: 'essence', add: mod.id, essenceTier: i });
        const level = essenceLevelOf(chosen.add.tierName);
        cost = costOf(eng, st, { currency: 'essence', add: mod.id, ...(level ? { essenceLevel: level } : {}) });
      } else {
        p = tierSplit((k) => stepProbability(eng.data, st, addStep(a, mod.id, k)), mod.tiers.length)[i]!;
      }
      if (!(p > 0)) {
        return fail(`${a.label} can't add "${modText(mod)}" (${chosen.add.tierName}) to this item. ${addBlockedReason(eng.data, st, mod, rarity ?? s.rarity, i)}`);
      }
      next = addMod(eng.data, s, chosen.add, rarity);
      summary = `added ${textAtTier(mod, chosen.add.tierName)}`;
      break;
    }
    case 'annul': {
      if (!chosen.remove) return fail('Say which modifier was removed.');
      const placed = [...s.prefixes, ...s.suffixes].find((m) => m.modId === chosen.remove);
      if (!placed) return fail('That modifier isn\'t on the item.');
      if (placed.fractured) return fail('That modifier is fractured, and fractured modifiers can\'t be removed.');
      p = stepProbability(eng.data, st, {
        currency: 'annul', remove: placed.modId, ...(a.annulOmen && a.annulOmen !== 'none' ? { omen: a.annulOmen } : {}),
      });
      if (!(p > 0)) return fail(`${a.label} can't remove that modifier (the omen limits which side it removes from).`);
      next = removeMod(s, placed.modId);
      summary = `removed ${placedText(eng.data, placed)}`;
      break;
    }
    case 'chaos': {
      if (!chosen.remove || !chosen.add) return fail('Say which modifier was removed and which was added.');
      const placed = [...s.prefixes, ...s.suffixes].find((m) => m.modId === chosen.remove);
      if (!placed) return fail('The removed modifier isn\'t on the item.');
      if (placed.fractured) return fail('That modifier is fractured, and fractured modifiers can\'t be removed.');
      const mod = getMod(chosen.add.modId);
      if (!mod) return fail(`Unknown modifier "${chosen.add.modId}".`);
      const i = tierIndex(mod, chosen.add.tierName);
      if (i < 0) return fail(`"${modText(mod)}" has no tier named "${chosen.add.tierName}".`);
      p = tierSplit((k) => stepProbability(eng.data, st, chaosStep(a, placed.modId, mod.id, k)), mod.tiers.length)[i]!;
      if (!(p > 0)) {
        const after = toItemState(eng.data, removeMod(s, placed.modId));
        return fail(`${a.label} can't swap that modifier for "${modText(mod)}" (${chosen.add.tierName}). ${addBlockedReason(eng.data, after, mod, 'rare', i)}`);
      }
      next = addMod(eng.data, removeMod(s, placed.modId), chosen.add);
      summary = `${placedText(eng.data, placed)} became ${textAtTier(mod, chosen.add.tierName)}`;
      break;
    }
    case 'alchemy': {
      const adds = chosen.adds ?? [];
      if (adds.length !== ALCHEMY_MOD_COUNT) return fail(`An Orb of Alchemy adds exactly ${ALCHEMY_MOD_COUNT} modifiers; record all ${ALCHEMY_MOD_COUNT}.`);
      for (const ad of adds) {
        const mod = getMod(ad.modId);
        if (!mod) return fail(`Unknown modifier "${ad.modId}".`);
        const t = mod.tiers.find((x) => x.name === ad.tierName);
        if (!t) return fail(`"${modText(mod)}" has no tier named "${ad.tierName}".`);
        if (t.ilvl > s.level) return fail(`"${modText(mod)}" (${t.name}) needs item level ${t.ilvl}; this item is level ${s.level}.`);
      }
      p = stepProbability(eng.data, st, { currency: 'alchemy', adds: adds.map((x) => x.modId) });
      if (!(p > 0)) return fail('An Orb of Alchemy can\'t produce that set of modifiers on this item (check sides, families and the base).');
      next = adds.reduce((acc, ad) => addMod(eng.data, acc, ad, 'rare'), s);
      summary = `rolled ${adds.map((ad) => textAtTier(resolveMod(eng.data, ad.modId), ad.tierName)).join('; ')}`;
      break;
    }
    default:
      return fail(blockedReason(eng.data, s, a) ?? 'Not supported by the crafting engine yet');
  }
  const errors = validateState(eng.data, next);
  if (errors.length) return fail(`That result isn't a valid item: ${errors.join(' ')}`);
  return { ok: true, state: next, probability: p, cost, summary };
}

// ── Parse an item ─────────────────────────────────────────────────────────────

export interface Unmatched {
  readonly text: string;
  readonly reason: string;
  readonly candidates?: readonly string[];
}

export interface ParseResult {
  readonly state: WState | null;
  readonly baseName?: string;
  readonly unmatched: readonly Unmatched[];
  readonly problems: readonly string[];
  readonly notes: readonly string[];
}

/** The subset of a scanned stash item (app/domain/models.py Item) that parseItem reads. */
export interface TradeItem {
  readonly name?: string;
  readonly type_line?: string;
  readonly base_type?: string;
  readonly rarity?: string;
  readonly ilvl?: number;
  readonly corrupted?: boolean;
  readonly explicit_mods?: readonly ({ readonly text: string } | string)[];
}

/** Rebuild the in-game Ctrl+C text for a scanned item, so both inputs take the same parser. */
export function tradeItemText(item: TradeItem): string {
  const lines = [`Rarity: ${item.rarity ?? 'Rare'}`];
  const baseLine = item.base_type || item.type_line || '';
  if (item.name && item.name !== baseLine) lines.push(item.name);
  lines.push(baseLine, '--------');
  if (item.ilvl !== undefined) lines.push(`Item Level: ${item.ilvl}`, '--------');
  const mods = (item.explicit_mods ?? []).map((m) => (typeof m === 'string' ? m : m.text)).filter(Boolean);
  if (mods.length) lines.push(...mods, '--------');
  if (item.corrupted) lines.push('Corrupted');
  return lines.join('\n');
}

/**
 * Read a pasted item (or a scanned trade item) into a workstation state. Never guesses: a line that
 * matches no modifier, or matches several modifiers or tiers, is returned in `unmatched` and left off
 * the item, and the caller is told.
 */
export function parseItem(eng: Engine, input: { text?: string; tradeItem?: TradeItem }): ParseResult {
  const text = input.text ?? (input.tradeItem ? tradeItemText(input.tradeItem) : '');
  const parsed = parseItemText(text);
  if (!parsed) {
    return { state: null, unmatched: [], notes: [], problems: ['Couldn\'t read that item. Copy it in game with Ctrl+C (or Ctrl+Alt+C) and paste the whole text.'] };
  }
  const reading = readPastedItem(eng.data, text);
  if (!reading) return { state: null, unmatched: [], notes: [], problems: ['Couldn\'t read that item text.'] };
  const notes: string[] = [];
  const problems = reading.problems.filter((p) => !p.startsWith('This is a white item') && !p.startsWith('This item is Corrupted'));
  if (parsed.corrupted) notes.push('This item is corrupted, so every action is disabled.');
  if (parsed.rarity === 'unique') return { state: null, baseName: reading.baseName, unmatched: [], notes, problems };
  if (!reading.baseId) return { state: null, baseName: reading.baseName, unmatched: [], notes, problems };
  const level = reading.level;
  if (level === undefined) {
    problems.push('The item text has no "Item Level" line. Use Ctrl+C in game, or start from scratch with the item level set.');
    return { state: null, baseName: reading.baseName, unmatched: [], notes, problems };
  }
  for (const s of reading.skipped) notes.push(`${s.lines.length} ${s.kind} line(s) ignored: they don't affect crafting odds.`);

  const unmatched: Unmatched[] = reading.unresolved.map((line) => ({
    text: line, reason: 'No modifier that can roll on this base matches this line.',
  }));
  const prefixes: WMod[] = [];
  const suffixes: WMod[] = [];
  for (const row of reading.rows) {
    const lineText = row.lines.join(' / ');
    if (row.modId === undefined) {
      unmatched.push({
        text: lineText, reason: 'This line fits more than one modifier.',
        candidates: row.modIds.map((id) => modText(resolveMod(eng.data, id))),
      });
      continue;
    }
    if (row.tierDisplay === undefined) {
      unmatched.push({
        text: lineText, reason: 'The rolled values fit more than one tier, so the tier is unknown.',
        candidates: row.tiers.map((t) => `${t.name} (T${t.display})`),
      });
      continue;
    }
    const tier = row.tiers.find((t) => t.display === row.tierDisplay)!;
    const m: WMod = {
      modId: row.modId, tierName: tier.name,
      ...(row.fractured ? { fractured: true } : {}),
      ...(row.desecrated ? { desecrated: true } : {}),
    };
    (row.side === 'prefix' ? prefixes : suffixes).push(m);
  }
  const rarity: Rarity = parsed.rarity === 'normal' ? 'normal' : parsed.rarity === 'magic' ? 'magic' : 'rare';
  const state: WState = {
    baseId: reading.baseId, level, rarity, prefixes, suffixes, ...(parsed.corrupted ? { corrupted: true } : {}),
  };
  const errors = validateState(eng.data, state);
  if (unmatched.length) notes.push(`${unmatched.length} modifier line(s) couldn't be matched and were left off the item. The odds treat those slots as empty.`);
  return { state, baseName: reading.baseName, unmatched, notes, problems: [...problems, ...errors] };
}

/** Plain summary of the item (for the "you are here" header). */
export function describe(eng: Engine, s: WState) {
  const base = eng.data.bases.get(s.baseId);
  const lim = base ? slotLimits(base, s.rarity === 'normal' ? 'magic' : s.rarity) : { prefixes: 0, suffixes: 0 };
  const view = (m: WMod) => {
    const mod = resolveMod(eng.data, m.modId);
    return {
      modId: m.modId, tierName: m.tierName, tier: tierDisplay(mod, m.tierName), text: textAtTier(mod, m.tierName),
      ...(m.fractured ? { fractured: true } : {}), ...(m.desecrated ? { desecrated: true } : {}),
    };
  };
  return {
    baseId: s.baseId, baseGroup: base?.name ?? s.baseId, level: s.level, rarity: s.rarity, corrupted: !!s.corrupted,
    prefixes: s.prefixes.map(view), suffixes: s.suffixes.map(view),
    openPrefixes: Math.max(0, lim.prefixes - s.prefixes.length), openSuffixes: Math.max(0, lim.suffixes - s.suffixes.length),
  };
}

/** The upstream solver's view of an item (`ExistingItem`), for `solve` requests built from a workstation state. */
export function toExistingItem(eng: Engine, s: WState) {
  const inputs = (list: readonly WMod[]) => list.map((m) => ({
    modId: m.modId, tierDisplay: tierDisplay(resolveMod(eng.data, m.modId), m.tierName),
    ...(m.fractured ? { fractured: true } : {}), ...(m.desecrated ? { desecrated: true } : {}),
  }));
  return { baseId: s.baseId, level: s.level, rarity: s.rarity, prefixes: inputs(s.prefixes), suffixes: inputs(s.suffixes) };
}

export { fromItemState, toItemState, validateState, withAffix };
