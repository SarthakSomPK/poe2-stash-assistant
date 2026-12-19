// Rules the workstation enforces before it asks the engine for odds, and the plain-English reason
// shown for every action that can't be used. The probabilities themselves always come from POE2_HTC;
// this file only decides "allowed or not, and why".

import {
  familiesOf, limitsOf, resolveMod,
  type AffixType, type AnnulOmen, type ChaosOmen, type CurrencyTier, type ItemBase, type ItemState, type Mod,
  type PatchData, type PlacedMod, type Rarity,
} from './upstream.ts';

/** One modifier on the item, as the workstation stores it (structured-clone safe). */
export interface WMod {
  readonly modId: string;
  readonly tierName: string;
  readonly fractured?: boolean;
  readonly desecrated?: boolean;
}

/** The workstation's item: the engine's ItemState by base id, plus the `corrupted` flag. */
export interface WState {
  readonly baseId: string;
  readonly level: number;
  readonly rarity: Rarity;
  readonly prefixes: readonly WMod[];
  readonly suffixes: readonly WMod[];
  readonly corrupted?: boolean;
}

export type ActionKind = 'add' | 'annul' | 'chaos' | 'alchemy' | 'essence' | 'unsupported';

export interface ActionDef {
  readonly id: string;
  readonly label: string;
  readonly kind: ActionKind;
  readonly currency?: 'transmute' | 'augment' | 'regal' | 'exalt';
  readonly tier?: CurrencyTier;
  readonly constrainTo?: AffixType;
  readonly annulOmen?: AnnulOmen;
  readonly chaosOmen?: ChaosOmen;
  readonly omenName?: string;
  /** For `unsupported` rows: why it is not offered. */
  readonly why?: string;
}

const NOT_SUPPORTED = 'Not supported by the crafting engine yet';
const NOT_IN_WORKSTATION = 'Not offered in the workstation yet (the engine models it; it will be added later)';

const strengths = (
  id: 'transmute' | 'augment' | 'regal' | 'exalt', name: string,
): ActionDef[] => [
  { id, label: name, kind: 'add', currency: id },
  { id: `${id}_greater`, label: `Greater ${name}`, kind: 'add', currency: id, tier: 'greater' },
  { id: `${id}_perfect`, label: `Perfect ${name}`, kind: 'add', currency: id, tier: 'perfect' },
];

export const ACTIONS: readonly ActionDef[] = [
  ...strengths('transmute', 'Orb of Transmutation'),
  ...strengths('augment', 'Orb of Augmentation'),
  ...strengths('regal', 'Regal Orb'),
  { id: 'alchemy', label: 'Orb of Alchemy', kind: 'alchemy' },
  { id: 'essence', label: 'Essence', kind: 'essence' },
  ...strengths('exalt', 'Exalted Orb'),
  { id: 'exalt_sinistral', label: 'Exalted Orb + Omen of Sinistral Exaltation', kind: 'add', currency: 'exalt', constrainTo: 'prefix', omenName: 'Omen of Sinistral Exaltation' },
  { id: 'exalt_dextral', label: 'Exalted Orb + Omen of Dextral Exaltation', kind: 'add', currency: 'exalt', constrainTo: 'suffix', omenName: 'Omen of Dextral Exaltation' },
  { id: 'chaos', label: 'Chaos Orb', kind: 'chaos' },
  { id: 'chaos_greater', label: 'Greater Chaos Orb', kind: 'chaos', tier: 'greater' },
  { id: 'chaos_perfect', label: 'Perfect Chaos Orb', kind: 'chaos', tier: 'perfect' },
  { id: 'chaos_whittling', label: 'Chaos Orb + Omen of Whittling', kind: 'chaos', chaosOmen: 'whittling', omenName: 'Omen of Whittling' },
  { id: 'chaos_sinistral', label: 'Chaos Orb + Omen of Sinistral Erasure', kind: 'chaos', chaosOmen: 'sinistral', omenName: 'Omen of Sinistral Erasure' },
  { id: 'chaos_dextral', label: 'Chaos Orb + Omen of Dextral Erasure', kind: 'chaos', chaosOmen: 'dextral', omenName: 'Omen of Dextral Erasure' },
  { id: 'annul', label: 'Orb of Annulment', kind: 'annul', annulOmen: 'none' },
  { id: 'annul_sinistral', label: 'Orb of Annulment + Omen of Sinistral Annulment', kind: 'annul', annulOmen: 'sinistral', omenName: 'Omen of Sinistral Annulment' },
  { id: 'annul_dextral', label: 'Orb of Annulment + Omen of Dextral Annulment', kind: 'annul', annulOmen: 'dextral', omenName: 'Omen of Dextral Annulment' },
  { id: 'desecrate', label: 'Desecration (bones)', kind: 'unsupported', why: NOT_IN_WORKSTATION },
  { id: 'perfect_essence', label: 'Perfect Essence', kind: 'unsupported', why: NOT_IN_WORKSTATION },
  { id: 'vaal', label: 'Vaal Orb (corruption)', kind: 'unsupported', why: NOT_SUPPORTED },
  { id: 'divine', label: 'Divine Orb (reroll values)', kind: 'unsupported', why: NOT_SUPPORTED },
  { id: 'fracture', label: 'Fracturing Orb', kind: 'unsupported', why: NOT_SUPPORTED },
  { id: 'catalyst', label: 'Catalysts and quality', kind: 'unsupported', why: NOT_SUPPORTED },
  { id: 'sockets', label: 'Sockets and runes', kind: 'unsupported', why: NOT_SUPPORTED },
  { id: 'league', label: 'League mechanics', kind: 'unsupported', why: NOT_SUPPORTED },
];

export const actionById = (id: string): ActionDef | undefined => ACTIONS.find((a) => a.id === id);

// ── State conversion ──────────────────────────────────────────────────────────

const strip = (m: WMod): PlacedMod => ({
  modId: m.modId, tierName: m.tierName,
  ...(m.fractured ? { fractured: true } : {}),
  ...(m.desecrated ? { desecrated: true } : {}),
});

export function toItemState(data: PatchData, s: WState): ItemState {
  const base = data.bases.get(s.baseId);
  if (!base) throw new Error(`Unknown base "${s.baseId}".`);
  const prefixes = s.prefixes.map(strip);
  const suffixes = s.suffixes.map(strip);
  const st: ItemState = { base, level: s.level, rarity: s.rarity, prefixes, suffixes };
  return [...prefixes, ...suffixes].some((m) => m.desecrated) ? { ...st, desecrated: true } : st;
}

export function fromItemState(st: ItemState, corrupted = false): WState {
  const keep = (m: PlacedMod): WMod => ({
    modId: m.modId, tierName: m.tierName,
    ...(m.fractured ? { fractured: true } : {}),
    ...(m.desecrated ? { desecrated: true } : {}),
  });
  return {
    baseId: st.base.id, level: st.level, rarity: st.rarity,
    prefixes: st.prefixes.map(keep), suffixes: st.suffixes.map(keep),
    ...(corrupted ? { corrupted: true } : {}),
  };
}

// ── Limits ────────────────────────────────────────────────────────────────────

/** How many prefixes and suffixes an item of this rarity can hold on this base. */
export function slotLimits(base: ItemBase, rarity: Rarity): { prefixes: number; suffixes: number } {
  if (rarity === 'normal') return { prefixes: 0, suffixes: 0 };
  const lim = limitsOf(base);
  if (rarity === 'magic') return { prefixes: Math.min(1, lim.prefixes), suffixes: Math.min(1, lim.suffixes) };
  return { prefixes: lim.prefixes, suffixes: lim.suffixes };
}

const RARITY_WORD: Record<Rarity, string> = { normal: 'Normal', magic: 'Magic', rare: 'Rare' };
const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;
export const modText = (mod: Mod): string => mod.text ?? mod.id;

/** The pool a modifier must belong to on this base, by its source. */
function inBasePool(base: ItemBase, mod: Mod): boolean {
  const pool = mod.source === 'desecrated' ? base.pools.desecrated
    : mod.source === 'normal' ? base.pools.normal : base.pools.essence;
  const list = mod.type === 'prefix' ? pool.prefixes : pool.suffixes;
  if (list.includes(mod.id)) return true;
  // Desecrated outcomes may also be ordinary mods drawn from the normal pool.
  if (mod.source === 'normal') {
    const d = mod.type === 'prefix' ? base.pools.desecrated.prefixes : base.pools.desecrated.suffixes;
    return d.includes(mod.id);
  }
  return false;
}

/**
 * Every rule the item breaks, as plain sentences. Empty means the state is valid.
 * Checks rarity limits, base limits, sides, tiers against item level, base pools, families,
 * the crafted-modifier limit and duplicates.
 */
export function validateState(data: PatchData, s: WState): string[] {
  const errors: string[] = [];
  const base = data.bases.get(s.baseId);
  if (!base) return [`Unknown base "${s.baseId}".`];
  if (!Number.isInteger(s.level) || s.level < 1 || s.level > 100) {
    errors.push(`Item level must be a whole number from 1 to 100; got ${s.level}.`);
  }
  const lim = slotLimits(base, s.rarity);
  const p = s.prefixes.length;
  const q = s.suffixes.length;
  if (s.rarity === 'normal' && p + q > 0) {
    errors.push(`A Normal item can't have modifiers; this one has ${p + q}.`);
  } else if (s.rarity === 'magic' && (p > lim.prefixes || q > lim.suffixes)) {
    errors.push(`A Magic item holds at most 1 prefix and 1 suffix; this one has ${count(p, 'prefix', 'prefixes')} and ${count(q, 'suffix', 'suffixes')}.`);
  } else if (s.rarity === 'rare' && (p > lim.prefixes || q > lim.suffixes)) {
    errors.push(`This base holds at most ${lim.prefixes} prefixes and ${lim.suffixes} suffixes; this item has ${p} and ${q}.`);
  }

  const seen = new Map<string, string>(); // family -> mod text
  const ids = new Set<string>();
  let crafted = 0;
  for (const [side, list] of [['prefix', s.prefixes], ['suffix', s.suffixes]] as const) {
    for (const m of list) {
      const mod = data.mods.get(m.modId);
      if (!mod) { errors.push(`Unknown modifier "${m.modId}".`); continue; }
      const text = modText(mod);
      if (ids.has(m.modId)) errors.push(`"${text}" appears twice.`);
      ids.add(m.modId);
      if (mod.type !== side) errors.push(`"${text}" is a ${mod.type}, but it was placed as a ${side}.`);
      const tier = mod.tiers.find((t) => t.name === m.tierName);
      if (!tier) errors.push(`"${text}" has no tier named "${m.tierName}".`);
      else if (tier.ilvl > s.level) {
        errors.push(`"${text}" (${tier.name}) needs item level ${tier.ilvl}; this item is level ${s.level}.`);
      }
      if (!inBasePool(base, mod)) errors.push(`"${text}" can't roll on this base.`);
      if (mod.source === 'essence' || mod.source === 'perfect_essence') crafted++;
      for (const f of familiesOf(mod)) {
        const other = seen.get(f);
        if (other !== undefined) {
          errors.push(`"${text}" and "${other}" share the modifier family ${f.replace(/^crafted:/, '')}, and an item can't have both.`);
        } else seen.set(f, text);
      }
    }
  }
  const craftedLimit = limitsOf(base).crafted;
  if (crafted > craftedLimit) {
    errors.push(`This base allows ${count(craftedLimit, 'crafted (essence) modifier', 'crafted (essence) modifiers')}; this item has ${crafted}.`);
  }
  return errors;
}

// ── Why an action can't be used ───────────────────────────────────────────────

const removable = (list: readonly WMod[]): number => list.filter((m) => !m.fractured).length;

/**
 * The reason this action can't be used on this item, or undefined if the static rules allow it.
 * The engine's odds are a second gate: core.ts reports an action with no possible outcome too.
 */
export function blockedReason(data: PatchData, s: WState, a: ActionDef): string | undefined {
  if (a.kind === 'unsupported') return a.why ?? NOT_SUPPORTED;
  if (s.corrupted) return 'This item is corrupted, so no currency can change it.';
  const base = data.bases.get(s.baseId);
  if (!base) return `Unknown base "${s.baseId}".`;
  const lim = slotLimits(base, 'rare');
  const p = s.prefixes.length;
  const q = s.suffixes.length;
  const is = RARITY_WORD[s.rarity];
  const needs = (r: Rarity): string | undefined =>
    s.rarity === r ? undefined : `${a.label} only works on a ${RARITY_WORD[r]} item; this one is ${is}.`;

  switch (a.kind) {
    case 'alchemy':
      return needs('normal');
    case 'essence':
      return needs('magic');
    case 'add': {
      if (a.currency === 'transmute') return needs('normal');
      if (a.currency === 'augment') {
        const r = needs('magic');
        if (r) return r;
        if (p >= 1 && q >= 1) {
          return 'This Magic item already has 1 prefix and 1 suffix, the most a Magic item can hold. Use a Regal Orb to make it Rare, or an Annulment to free a slot.';
        }
        return undefined;
      }
      if (a.currency === 'regal') return needs('magic');
      // exalt
      const r = needs('rare');
      if (r) return r;
      if (a.constrainTo === 'prefix' && p >= lim.prefixes) {
        return `All ${lim.prefixes} prefix slots are full. Use an Annulment first or choose a suffix-only action.`;
      }
      if (a.constrainTo === 'suffix' && q >= lim.suffixes) {
        return `All ${lim.suffixes} suffix slots are full. Use an Annulment first or choose a prefix-only action.`;
      }
      if (p >= lim.prefixes && q >= lim.suffixes) {
        return `All ${lim.prefixes} prefix and ${lim.suffixes} suffix slots are full. Use an Annulment or a Chaos Orb first.`;
      }
      return undefined;
    }
    case 'chaos': {
      const r = needs('rare');
      if (r) return r;
      if (p + q === 0) return 'This item has no modifiers for a Chaos Orb to replace.';
      if (removable(s.prefixes) + removable(s.suffixes) === 0) {
        return 'Every modifier on this item is fractured, and fractured modifiers can\'t be removed.';
      }
      if (a.chaosOmen === 'sinistral' && removable(s.prefixes) === 0) {
        return `${a.omenName} needs a prefix the Chaos Orb can remove, and this item has none.`;
      }
      if (a.chaosOmen === 'dextral' && removable(s.suffixes) === 0) {
        return `${a.omenName} needs a suffix the Chaos Orb can remove, and this item has none.`;
      }
      return undefined;
    }
    case 'annul': {
      if (s.rarity === 'normal') return `${a.label} needs a Magic or Rare item; this one is Normal.`;
      if (p + q === 0) return 'This item has no modifiers to remove.';
      if (removable(s.prefixes) + removable(s.suffixes) === 0) {
        return 'Every modifier on this item is fractured, and fractured modifiers can\'t be removed.';
      }
      if (a.annulOmen === 'sinistral' && removable(s.prefixes) === 0) {
        return `${a.omenName} needs a prefix that can be removed, and this item has none.`;
      }
      if (a.annulOmen === 'dextral' && removable(s.suffixes) === 0) {
        return `${a.omenName} needs a suffix that can be removed, and this item has none.`;
      }
      return undefined;
    }
  }
  return undefined;
}

/** Why `mod` can't be added to the item by an add-style action (for picker rows and apply errors). */
export function addBlockedReason(data: PatchData, st: ItemState, mod: Mod, resultRarity: Rarity, tierIdx?: number): string {
  const lim = slotLimits(st.base, resultRarity);
  const side = mod.type === 'prefix' ? st.prefixes.length : st.suffixes.length;
  const cap = mod.type === 'prefix' ? lim.prefixes : lim.suffixes;
  if (side >= cap) {
    return resultRarity === 'magic'
      ? `A Magic item holds only 1 ${mod.type}, and it is taken.`
      : `All ${cap} ${mod.type} slots are full.`;
  }
  const own = new Set(familiesOf(mod));
  for (const placed of [...st.prefixes, ...st.suffixes]) {
    const other = resolveMod(data, placed.modId);
    if (familiesOf(other).some((f) => own.has(f))) {
      return `"${modText(other)}" is already on the item, and it's in the same modifier family.`;
    }
  }
  if (!inBasePool(st.base, mod)) return 'It can\'t roll on this base.';
  const lowest = mod.tiers[tierIdx ?? 0];
  if (lowest && lowest.ilvl > st.level) return `That tier needs item level ${lowest.ilvl}; this item is level ${st.level}.`;
  return 'The engine gives this outcome no chance with this currency (for example, a Greater or Perfect orb can\'t roll its low tiers).';
}
