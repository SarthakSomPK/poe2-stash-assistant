// The one place we import POE2_HTC (AGPL-3.0, vendored unmodified at vendor/poe2htc).
// Everything else in engine/ imports from here, so the upstream surface we depend on is listed once.

export { indexPatch } from '../vendor/poe2htc/packages/engine/src/indexPatch.ts';
export type { BasesFile, ModsFile } from '../vendor/poe2htc/packages/engine/src/indexPatch.ts';
export type {
  AffixType, CurrencyTier, ItemBase, ItemLimits, ItemState, Mod, PatchData, PlacedMod, Rarity, Tier,
} from '../vendor/poe2htc/packages/engine/src/types.ts';
export { stepProbability } from '../vendor/poe2htc/packages/engine/src/plan.ts';
export type { PlanStep } from '../vendor/poe2htc/packages/engine/src/plan.ts';
export { limitsOf, withAffix } from '../vendor/poe2htc/packages/engine/src/item.ts';
export { familiesOf, familyAvailable, resolveMod } from '../vendor/poe2htc/packages/engine/src/pool.ts';
export { ALCHEMY_MOD_COUNT } from '../vendor/poe2htc/packages/engine/src/probability.ts';
export type { AnnulOmen, ChaosOmen } from '../vendor/poe2htc/packages/engine/src/probability.ts';
export { parseItemText } from '../vendor/poe2htc/packages/engine/src/parseItem.ts';
export { tierDisplay } from '../vendor/poe2htc/packages/engine/src/tierFit.ts';
export {
  essenceLevelOf, indexPrices, pricesForBase, stepCost, stepIsPriced,
} from '../vendor/poe2htc/packages/optimizer/src/cost.ts';
export type { PricedStep, Prices, PricesFile } from '../vendor/poe2htc/packages/optimizer/src/cost.ts';
export { readPastedItem } from '../vendor/poe2htc/src/lib/pasteItem.ts';
export { rollLabel } from '../vendor/poe2htc/src/lib/engineMap.ts';
