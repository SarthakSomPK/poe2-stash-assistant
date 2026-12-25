// Character card: the "Main stats" group (docs/plan.md, Phase 3). Run with `npm test`.

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { MAIN_STATS, mainStatsHint, tickedStats } from "../static/profile-view.js";

const read = (name) => readFileSync(new URL(`../static/${name}`, import.meta.url), "utf8");
const BASE = "Leave all unticked to use your class's attributes";

describe("main stats", () => {
  it("offers the three attributes of the profile contract", () => {
    expect(MAIN_STATS).toEqual(["Strength", "Dexterity", "Intelligence"]);
  });

  it("keeps only known, distinct values in a fixed order", () => {
    expect(tickedStats(["Intelligence", "Strength", "Strength", "Luck"])).toEqual(["Strength", "Intelligence"]);
    expect(tickedStats(undefined)).toEqual([]);
    expect(tickedStats("Strength")).toEqual([]);
  });

  it("names the class's attributes when the class list provides them", () => {
    expect(mainStatsHint({ attributes: ["Strength"] })).toBe(`${BASE} (Strength).`);
    expect(mainStatsHint({ attributes: ["Strength", "Dexterity"] })).toBe(`${BASE} (Strength and Dexterity).`);
  });

  it("leaves the names out when there is no class or no attributes", () => {
    expect(mainStatsHint(undefined)).toBe(`${BASE}.`);
    expect(mainStatsHint({})).toBe(`${BASE}.`);
    expect(mainStatsHint({ attributes: [] })).toBe(`${BASE}.`);
  });

  it("is a labelled checkbox group in the character card", () => {
    const card = read("index.html").split('id="profile-card"')[1].split("</section>")[0];
    const group = card.match(/<fieldset[^>]*id="pf-main-stats"[\s\S]*?<\/fieldset>/);
    expect(group).not.toBeNull();
    expect(group[0]).toContain("<legend>Main stats</legend>");
    for (const stat of MAIN_STATS) {
      expect(group[0]).toMatch(new RegExp(`<label><input type="checkbox" value="${stat}">\\s*${stat}</label>`));
    }
  });

  it("is saved through the card's profile, loaded like the other view modules", () => {
    const js = read("profile.js");
    expect(js).toContain('import("/profile-view.js")');
    expect(js).toMatch(/update\(\{ main_stats:/);
  });
});
