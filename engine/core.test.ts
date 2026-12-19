import { readFileSync } from 'node:fs';
import { beforeAll, describe, expect, it } from 'vitest';
import {
  actions, apply, eligibleMods, getBase, makeEngine, outcomes, parseItem, searchBases, tradeItemText, whiteState,
  type Engine,
} from './core.ts';
import { stepProbability } from './upstream.ts';
import { toItemState, validateState, type WMod, type WState } from './validate.ts';

// The data we ship (static/engine/data), so the tests cover the bytes the browser loads.
const data = (n: string) => JSON.parse(readFileSync(new URL(`../static/engine/data/${n}`, import.meta.url), 'utf8'));

const B = 'Body_Armours_dex';
const id = (s: string) => `${B}/${s}`;
const mod = (name: string, tierName: string, extra: Partial<WMod> = {}): WMod => ({ modId: id(name), tierName, ...extra });
const LIFE = mod('IncreasedLife', 'Prime');
const EVA = mod('LocalEvasionRating', 'Fugitive');
const SPIRIT = mod('BaseSpirit', "Queen's");
const FIRE = mod('FireResistance', 'of Tzteosh');
const COLD = mod('ColdResistance', 'of Haast');
const LIGHT = mod('LightningResistance', 'of Ephij');
const BLEED = mod('ReducedBleedDuration', 'of Staunching');

let eng: Engine;
beforeAll(() => { eng = makeEngine(data('mods.json'), data('base_items.json'), data('prices.json')); });

const rare = (prefixes: WMod[], suffixes: WMod[], extra: Partial<WState> = {}): WState =>
  ({ baseId: B, level: 82, rarity: 'rare', prefixes, suffixes, ...extra });
const row = (s: WState, aid: string) => actions(eng, s).find((r) => r.id === aid)!;

describe('bases', () => {
  it('finds body armours by name and reports their limits', () => {
    expect(searchBases(eng, 'corsair coat').map((h) => h.id)).toContain(B);
    expect(searchBases(eng, 'tablet').every((h) => h.category !== 'Tablets')).toBe(true);
    const b = getBase(eng, B)!;
    expect(b.limits).toEqual({ prefixes: 3, suffixes: 3, crafted: 1 });
    expect(b.magicLimits).toEqual({ prefixes: 1, suffixes: 1 });
    expect(getBase(eng, 'nope')).toBeNull();
  });
});

describe('validator', () => {
  it('accepts a legal rare and rejects impossible states', () => {
    expect(validateState(eng.data, rare([LIFE, EVA], [FIRE]))).toEqual([]);
    expect(validateState(eng.data, { ...rare([LIFE], []), rarity: 'normal' })[0]).toMatch(/Normal item can't have modifiers/);
    expect(validateState(eng.data, { ...rare([LIFE, EVA], [FIRE]), rarity: 'magic' })[0]).toMatch(/Magic item holds at most 1 prefix/);
    expect(validateState(eng.data, rare([LIFE, EVA, SPIRIT, mod('ThornsPhysicalDamage', 'Jagged')], []))[0]).toMatch(/at most 3 prefixes/);
    expect(validateState(eng.data, rare([], [BLEED, mod('ReducedPoisonDuration', 'of the Antidote')])).join(' ')).toMatch(/share the modifier family/);
    expect(validateState(eng.data, rare([LIFE], [], { level: 50 })).join(' ')).toMatch(/needs item level 80; this item is level 50/);
    expect(validateState(eng.data, rare([FIRE], [])).join(' ')).toMatch(/is a suffix, but it was placed as a prefix/);
  });
});

describe('action availability', () => {
  it('a white item offers transmute and alchemy only, each other action says why', () => {
    const w = whiteState(eng, B, 82);
    const avail = actions(eng, w).filter((r) => r.available).map((r) => r.id);
    expect(avail).toEqual(['transmute', 'transmute_greater', 'transmute_perfect', 'alchemy']);
    expect(row(w, 'exalt').reason).toBe('Exalted Orb only works on a Rare item; this one is Normal.');
    for (const r of actions(eng, w)) if (!r.available) expect(r.reason).toBeTruthy();
  });

  it('full suffixes block a suffix-only exalt but leave annul and a prefix exalt available', () => {
    const s = rare([LIFE], [FIRE, COLD, LIGHT]);
    expect(row(s, 'exalt_dextral')).toMatchObject({
      available: false, reason: 'All 3 suffix slots are full. Use an Annulment first or choose a prefix-only action.',
    });
    expect(row(s, 'annul').available).toBe(true);
    expect(row(s, 'exalt_sinistral').available).toBe(true);
    expect(row(s, 'exalt').available).toBe(true);
  });

  it('a full rare blocks every exalt', () => {
    const s = rare([LIFE, EVA, SPIRIT], [FIRE, COLD, LIGHT]);
    expect(row(s, 'exalt').reason).toMatch(/All 3 prefix and 3 suffix slots are full/);
    expect(row(s, 'chaos').available).toBe(true);
  });

  it('a magic item caps at 1 prefix + 1 suffix', () => {
    const s: WState = { baseId: B, level: 82, rarity: 'magic', prefixes: [LIFE], suffixes: [FIRE] };
    expect(row(s, 'augment').reason).toMatch(/already has 1 prefix and 1 suffix/);
    expect(row(s, 'regal').available).toBe(true);
    const one: WState = { ...s, suffixes: [] };
    const o = outcomes(eng, one, 'augment');
    expect(o.available).toBe(true);
    expect(o.outcomes.every((x) => x.add!.side === 'suffix')).toBe(true);
  });

  it('a corrupted item blocks everything', () => {
    const s = rare([LIFE], [FIRE], { corrupted: true });
    expect(actions(eng, s).some((r) => r.available)).toBe(false);
    expect(row(s, 'exalt').reason).toBe('This item is corrupted, so no currency can change it.');
    expect(apply(eng, s, 'annul', { remove: LIFE.modId })).toMatchObject({ ok: false });
  });

  it('fractured mods are never removed', () => {
    const s = rare([{ ...LIFE, fractured: true }], [FIRE]);
    const ann = outcomes(eng, s, 'annul');
    expect(ann.outcomes.map((o) => o.remove!.modId)).toEqual([FIRE.modId]);
    expect(ann.outcomes[0]!.probability).toBe(1);
    expect(apply(eng, s, 'annul', { remove: LIFE.modId })).toEqual({
      ok: false, error: 'That modifier is fractured, and fractured modifiers can\'t be removed.',
    });
    const all = rare([{ ...LIFE, fractured: true }], []);
    expect(row(all, 'annul').reason).toMatch(/Every modifier on this item is fractured/);
    expect(row(all, 'chaos').reason).toMatch(/Every modifier on this item is fractured/);
  });

  it('omens need a mod on their side', () => {
    const s = rare([], [FIRE]);
    expect(row(s, 'annul_sinistral').reason).toBe('Omen of Sinistral Annulment needs a prefix that can be removed, and this item has none.');
    expect(row(s, 'chaos_sinistral').reason).toBe('Omen of Sinistral Erasure needs a prefix the Chaos Orb can remove, and this item has none.');
    expect(row(s, 'annul_dextral').available).toBe(true);
  });

  it('unsupported mechanics are listed and disabled', () => {
    const w = whiteState(eng, B, 82);
    for (const aid of ['vaal', 'divine', 'fracture']) {
      expect(row(w, aid)).toMatchObject({ available: false, reason: 'Not supported by the crafting engine yet' });
    }
  });
});

describe('probabilities come from the engine', () => {
  it('transmute outcomes match stepProbability and sum to 1', () => {
    const w = whiteState(eng, B, 82);
    const o = outcomes(eng, w, 'transmute');
    const st = toItemState(eng.data, w);
    expect(o.total).toBeCloseTo(1, 9);
    for (const x of o.outcomes) {
      expect(x.probability).toBe(stepProbability(eng.data, st, { currency: 'transmute', add: x.add!.modId }));
      expect(x.tiers!.reduce((a, t) => a + t.probability!, 0)).toBeCloseTo(x.probability, 12);
    }
    const life = o.outcomes.find((x) => x.add!.modId === LIFE.modId)!;
    const prime = life.tiers!.find((t) => t.tierName === 'Prime')!;
    expect(prime.probability).toBe(stepProbability(eng.data, st, { currency: 'transmute', add: LIFE.modId, minTierIndex: 12 }));
  });

  it('exalt and annul match stepProbability', () => {
    const s = rare([LIFE], [FIRE, COLD]);
    const st = toItemState(eng.data, s);
    for (const x of outcomes(eng, s, 'exalt').outcomes) {
      expect(x.probability).toBe(stepProbability(eng.data, st, { currency: 'exalt', add: x.add!.modId }));
    }
    for (const x of outcomes(eng, s, 'annul').outcomes) {
      expect(x.probability).toBe(stepProbability(eng.data, st, { currency: 'annul', remove: x.remove!.modId }));
    }
    expect(outcomes(eng, s, 'annul').total).toBeCloseTo(1, 12);
  });

  it('an item level gates tiers', () => {
    const low = whiteState(eng, B, 10);
    const life = outcomes(eng, low, 'transmute').outcomes.find((x) => x.add!.modId === LIFE.modId)!;
    expect(life.tiers!.map((t) => t.tierName)).toEqual(['Healthy', 'Hale']);
    expect(outcomes(eng, low, 'transmute').outcomes.some((x) => x.add!.modId === id('ChaosResistance'))).toBe(false);
    const em = eligibleMods(eng, low).mods.find((m) => m.id === id('ChaosResistance'))!;
    expect(em.probability).toBe(0);
    expect(em.blocked).toBe('That tier needs item level 16; this item is level 10.');
  });

  it('a family already on the item blocks its siblings', () => {
    const s = rare([LIFE], [BLEED]);
    const ex = outcomes(eng, s, 'exalt');
    expect(ex.outcomes.some((x) => x.add!.modId === id('ReducedPoisonDuration'))).toBe(false);
    const em = eligibleMods(eng, s).mods.find((m) => m.id === id('ReducedPoisonDuration'))!;
    expect(em.blocked).toMatch(/is already on the item, and it's in the same modifier family/);
  });

  it('chaos pairs a removal with an add and filters by target', () => {
    const s = rare([LIFE], [FIRE]);
    const o = outcomes(eng, s, 'chaos', [COLD.modId]);
    expect(o.outcomes.length).toBe(2);
    const st = toItemState(eng.data, s);
    for (const x of o.outcomes) {
      expect(x.probability).toBe(stepProbability(eng.data, st, { currency: 'chaos', remove: x.remove!.modId, add: COLD.modId }));
    }
    expect(o.total).toBeLessThan(1);
  });

  it('prices come from the sheet, in exalt-equivalents', () => {
    const r = row(whiteState(eng, B, 82), 'transmute');
    expect(r.cost).toMatchObject({ priced: true, unit: 'exalt-equivalent' });
    expect(r.cost!.amount).toBeGreaterThan(0);
  });
});

describe('apply', () => {
  it('walks normal → magic → rare with the documented rarity changes', () => {
    let s = whiteState(eng, B, 82);
    const t = apply(eng, s, 'transmute', { add: { modId: LIFE.modId, tierName: 'Rotund' } });
    expect(t.ok).toBe(true);
    if (!t.ok) return;
    expect(t.state.rarity).toBe('magic');
    s = t.state;
    const a = apply(eng, s, 'augment', { add: { modId: FIRE.modId, tierName: 'of the Kiln' } });
    if (!a.ok) throw new Error(a.error);
    expect(a.state.suffixes).toHaveLength(1);
    const r = apply(eng, a.state, 'regal', { add: { modId: COLD.modId, tierName: 'of the Yeti' } });
    if (!r.ok) throw new Error(r.error);
    expect(r.state.rarity).toBe('rare');
    const e = apply(eng, r.state, 'exalt', { add: { modId: EVA.modId, tierName: 'Phased' } });
    if (!e.ok) throw new Error(e.error);
    expect(e.state.prefixes.map((m) => m.modId)).toEqual([LIFE.modId, EVA.modId]);
    const n = apply(eng, e.state, 'annul', { remove: COLD.modId });
    if (!n.ok) throw new Error(n.error);
    expect(n.state.suffixes.map((m) => m.modId)).toEqual([FIRE.modId]);
    expect(n.probability).toBeCloseTo(1 / 4, 12);
    const c = apply(eng, n.state, 'chaos', { remove: FIRE.modId, add: { modId: LIGHT.modId, tierName: 'of the Storm' } });
    if (!c.ok) throw new Error(c.error);
    expect(c.state.suffixes.map((m) => m.modId)).toEqual([LIGHT.modId]);
    expect(c.probability).toBeGreaterThan(0);
  });

  it('alchemy needs all four mods and makes the item rare', () => {
    const w = whiteState(eng, B, 82);
    expect(apply(eng, w, 'alchemy', { adds: [{ modId: LIFE.modId, tierName: 'Prime' }] })).toMatchObject({ ok: false });
    const res = apply(eng, w, 'alchemy', {
      adds: [
        { modId: LIFE.modId, tierName: 'Rotund' }, { modId: EVA.modId, tierName: 'Phased' },
        { modId: FIRE.modId, tierName: 'of the Kiln' }, { modId: COLD.modId, tierName: 'of the Yeti' },
      ],
    });
    if (!res.ok) throw new Error(res.error);
    expect(res.state.rarity).toBe('rare');
    expect(res.state.prefixes).toHaveLength(2);
    expect(res.state.suffixes).toHaveLength(2);
  });

  it('essence adds its mod for certain on a magic item', () => {
    const s: WState = { baseId: B, level: 82, rarity: 'magic', prefixes: [], suffixes: [FIRE] };
    const o = outcomes(eng, s, 'essence');
    expect(o.kind).toBe('choice');
    const body = o.outcomes.find((x) => x.add!.modId === id('Essence_IncreasedLife'))!;
    expect(body.tiers!.map((t) => t.probability)).toEqual([1, 1, 1]);
    const res = apply(eng, s, 'essence', { add: { modId: id('Essence_IncreasedLife'), tierName: 'Greater Essence of the Body' } });
    if (!res.ok) throw new Error(res.error);
    expect(res.state.rarity).toBe('rare');
  });

  it('rejects impossible results', () => {
    const w = whiteState(eng, B, 10);
    expect(apply(eng, w, 'transmute', { add: { modId: LIFE.modId, tierName: 'Prime' } })).toMatchObject({
      ok: false, error: expect.stringMatching(/needs item level 80; this item is level 10/),
    });
    expect(apply(eng, w, 'exalt', { add: { modId: LIFE.modId, tierName: 'Hale' } })).toEqual({
      ok: false, error: 'Exalted Orb only works on a Rare item; this one is Normal.',
    });
    const s = rare([LIFE], [BLEED]);
    expect(apply(eng, s, 'exalt', { add: { modId: id('ReducedPoisonDuration'), tierName: 'of the Antidote' } })).toMatchObject({
      ok: false, error: expect.stringMatching(/same modifier family/),
    });
    expect(apply(eng, s, 'exalt', { add: { modId: LIFE.modId, tierName: 'Nope' } })).toMatchObject({ ok: false });
    expect(apply(eng, s, 'annul', { remove: FIRE.modId })).toEqual({ ok: false, error: 'That modifier isn\'t on the item.' });
    expect(apply(eng, s, 'exalt_greater', { add: { modId: EVA.modId, tierName: 'Agile' } })).toMatchObject({ ok: false });
  });
});

describe('parseItem', () => {
  const coat = [
    'Item Class: Body Armours', 'Rarity: Rare', 'Doom Shell', 'Corsair Coat', '--------',
    'Item Level: 82', '--------', '+230 to maximum Life', '+45% to Fire Resistance', 'Totally made up line',
  ].join('\n');

  it('reads a pasted rare and lists what it could not match', () => {
    const r = parseItem(eng, { text: coat });
    expect(r.state).toMatchObject({ baseId: B, level: 82, rarity: 'rare' });
    expect(r.state!.prefixes.map((m) => m.modId)).toEqual([LIFE.modId]);
    expect(r.state!.suffixes.map((m) => m.modId)).toEqual([FIRE.modId]);
    expect(r.unmatched.map((u) => u.text)).toContain('Totally made up line');
  });

  it('reads a scanned stash item, including the corrupted flag', () => {
    const r = parseItem(eng, {
      tradeItem: {
        name: 'Doom Shell', base_type: 'Corsair Coat', rarity: 'Rare', ilvl: 82, corrupted: true,
        explicit_mods: [{ text: '+230 to maximum Life' }],
      },
    });
    expect(r.state).toMatchObject({ baseId: B, corrupted: true });
    expect(actions(eng, r.state!).some((a) => a.available)).toBe(false);
    expect(tradeItemText({ rarity: 'Normal', base_type: 'Corsair Coat', ilvl: 5 })).toBe('Rarity: Normal\nCorsair Coat\n--------\nItem Level: 5\n--------');
  });

  it('reads a white item as Normal', () => {
    const r = parseItem(eng, { tradeItem: { rarity: 'Normal', base_type: 'Corsair Coat', ilvl: 70 } });
    expect(r.state).toMatchObject({ rarity: 'normal', prefixes: [], suffixes: [] });
    expect(r.problems).toEqual([]);
  });

  it('refuses text it cannot read', () => {
    expect(parseItem(eng, { text: 'hello' }).state).toBeNull();
  });
});
