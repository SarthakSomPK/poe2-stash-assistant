// The character card's DOM-free decisions, loaded by profile.js.

export const MAIN_STATS = ["Strength", "Dexterity", "Intelligence"];

const HINT = "Leave all unticked to use your class's attributes";

// Saved or ticked values, reduced to the known attributes in a fixed order.
export function tickedStats(values) {
  return Array.isArray(values) ? MAIN_STATS.filter((s) => values.includes(s)) : [];
}

// classInfo is one entry of GET /api/classes, or undefined when no class is set.
export function mainStatsHint(classInfo) {
  const names = (classInfo && classInfo.attributes) || [];
  return names.length ? `${HINT} (${names.join(" and ")}).` : `${HINT}.`;
}
