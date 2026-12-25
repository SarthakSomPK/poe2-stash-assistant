// "Your character" card on the Stash scan tab: class, level, budget and build.
// Loaded after app.js and uses its globals (state, el, escapeHtml, fmtChaos,
// renderItemList). Exposes window.profileStore for later phases.
(function () {
  "use strict";

  const SAVE_DELAY_MS = 600;
  const SLOTS = [
    ["helmet", "Helmet"], ["body", "Body armour"], ["gloves", "Gloves"], ["boots", "Boots"],
    ["belt", "Belt"], ["amulet", "Amulet"], ["ring1", "Ring 1"], ["ring2", "Ring 2"],
    ["weapon", "Weapon"], ["offhand", "Off-hand"],
  ];
  const SOURCE_LABELS = { import: "Imported", recommended: "Recommended", custom: "Custom" };
  const STAT_LABELS = [
    ["Life", "Life", ""], ["EnergyShield", "Energy shield", ""], ["Mana", "Mana", ""], ["Spirit", "Spirit", ""],
    ["Armour", "Armour", ""], ["Evasion", "Evasion", ""],
    ["FireResist", "Fire res", "%"], ["ColdResist", "Cold res", "%"], ["LightningResist", "Lightning res", "%"],
    ["ChaosResist", "Chaos res", "%"], ["Str", "Str", ""], ["Dex", "Dex", ""], ["Int", "Int", ""],
    ["TotalDPS", "Hit DPS", ""], ["CombinedDPS", "Combined DPS", ""], ["FullDPS", "Full DPS", ""],
  ];
  const RECOMMEND_LATER = "Build recommendations are coming in a later update.";

  let profile = { account: "", league: "", class: "", ascendancy: "", level: 1, budget_chaos: 0, build: null };
  let classes = {};
  let mode = "import";
  let loaded = false;
  let saveTimer = null;
  let customTimer = null;
  const listeners = [];

  // ------------------------------------------------------------ store

  window.profileStore = {
    get() { return JSON.parse(JSON.stringify(profile)); },
    onChange(fn) {
      listeners.push(fn);
      return () => { const i = listeners.indexOf(fn); if (i >= 0) listeners.splice(i, 1); };
    },
  };

  function setMessage(text, isError) {
    const node = el("pf-message");
    node.textContent = text || "";
    node.classList.toggle("is-error", Boolean(isError));
  }

  function changed() {
    listeners.slice().forEach((fn) => { try { fn(window.profileStore.get()); } catch (e) { /* listener bug must not break saving */ } });
    // Re-render recommendations from the last scan; no rescan.
    if (state.recommendations && state.recommendations.length) renderItemList();
    scheduleSave();
  }

  function scheduleSave() {
    if (!loaded) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, SAVE_DELAY_MS);
  }

  async function save() {
    try {
      const resp = await fetch("/api/profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(profile),
      });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        setMessage("Could not save your character: " + (data.error || "the server refused it."), true);
      }
    } catch (e) {
      setMessage("Could not save your character: the app's server is not reachable.", true);
    }
  }

  function update(patch) {
    profile = Object.assign({}, profile, patch);
    changed();
  }

  // ------------------------------------------------------------ budget (display currency)

  function budgetUnit() {
    const { chaos_per_divine: div, chaos_per_exalted: ex } = state.rates;
    if (state.currencyPref === "divine" && div) return { name: "divine", rate: div };
    if (state.currencyPref === "exalted" && ex) return { name: "exalted", rate: ex };
    return { name: "chaos", rate: 1 };
  }

  function syncBudget() {
    const unit = budgetUnit();
    el("pf-budget-label").textContent = `Crafting budget (${unit.name})`;
    const input = el("pf-budget");
    if (document.activeElement !== input) {
      input.value = String(Number((profile.budget_chaos / unit.rate).toFixed(2)));
    }
    el("pf-budget-hint").textContent = profile.budget_chaos > 0 ? `About ${fmtChaos(profile.budget_chaos)}` : "No limit set";
  }

  function onBudgetInput() {
    const value = parseFloat(el("pf-budget").value);
    if (!Number.isFinite(value) || value < 0) {
      setMessage("The budget must be 0 or more.", true);
      return;
    }
    setMessage("");
    update({ budget_chaos: Math.round(value * budgetUnit().rate * 100) / 100 });
    syncBudget();
  }

  // ------------------------------------------------------------ class / level

  function fillAscendancies() {
    const info = classes[profile.class];
    const select = el("pf-ascendancy");
    select.innerHTML = '<option value="">None yet</option>' +
      (info ? info.ascendancies.map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`).join("") : "");
    select.value = info && info.ascendancies.includes(profile.ascendancy) ? profile.ascendancy : "";
    select.disabled = !info;
  }

  function fillClasses() {
    const select = el("pf-class");
    select.innerHTML = '<option value="">Not set</option>' +
      Object.keys(classes).map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
    select.value = classes[profile.class] ? profile.class : "";
    fillAscendancies();
  }

  function onLevelInput() {
    const value = Number(el("pf-level").value);
    if (!Number.isInteger(value) || value < 1 || value > 100) {
      setMessage("Level must be a whole number from 1 to 100.", true);
      return;
    }
    setMessage("");
    update({ level: value });
  }

  // ------------------------------------------------------------ build summary

  function fmtNumber(n) {
    return Number(n).toLocaleString(undefined, { maximumFractionDigits: 0 });
  }

  function renderBuild() {
    const box = el("pf-summary");
    const b = profile.build;
    if (!b) { box.innerHTML = ""; return; }

    const sourceLabel = SOURCE_LABELS[(b.source || {}).type] || "Build";
    const headMeta = [b.class, b.ascendancy, b.level ? `level ${b.level}` : ""].filter(Boolean).join(" · ");
    let html = `<div class="pf-build"><div class="pf-build-head">
      <span class="pf-build-name">${escapeHtml(b.name || "Unnamed build")}</span>
      <span class="badge blue">${escapeHtml(sourceLabel)}</span>
      <span class="pf-build-meta">${escapeHtml(headMeta)}</span></div>`;
    html += `<p class="pf-build-meta">Main skill: ${b.main_skill ? escapeHtml(b.main_skill) : "not set"}</p>`;

    const stats = b.stats || {};
    const statChips = STAT_LABELS.filter(([key]) => stats[key] != null)
      .map(([key, label, suffix]) => `<span class="pf-stat">${escapeHtml(label)}<b class="num">${fmtNumber(stats[key])}${suffix}</b></span>`);
    if (statChips.length) {
      html += `<h4 class="pf-section-title">Key stats from the export</h4><div class="pf-stats">${statChips.join("")}</div>`;
    }

    const groups = (b.skills || []).filter((g) => (g.gems || []).length);
    if (groups.length) {
      html += '<h4 class="pf-section-title">Skills</h4>';
      html += groups.map((g) => {
        const gems = g.gems.map((gem) => `<span class="tag">${escapeHtml(gem.name)}${gem.level ? " " + gem.level : ""}</span>`).join("");
        return `<p class="pf-skill">${escapeHtml(g.label || g.slot || "Skill group")}${g.enabled === false ? " (disabled)" : ""}${gems}</p>`;
      }).join("");
    }

    if ((b.items || []).length) {
      html += '<h4 class="pf-section-title">Items by slot</h4><dl class="pf-slot-list">';
      html += b.items.map((it) => {
        const desc = [it.name, it.base && it.base !== it.name ? it.base : ""].filter(Boolean).join(", ");
        return `<dt>${escapeHtml(it.slot)}</dt><dd>${escapeHtml(desc || "Unnamed item")}${it.rarity ? ` <span class="tag">${escapeHtml(it.rarity)}</span>` : ""}</dd>`;
      }).join("");
      html += "</dl>";
    }

    const targets = b.targets || {};
    const targetSlots = SLOTS.filter(([key]) => (targets[key] || []).length);
    if (targetSlots.length) {
      html += '<h4 class="pf-section-title">Target mods by slot</h4><dl class="pf-slot-list">';
      html += targetSlots.map(([key, label]) => `<dt>${escapeHtml(label)}</dt><dd>${targets[key].map(escapeHtml).join("<br>")}</dd>`).join("");
      html += "</dl>";
    }

    if ((b.unsupported || []).length) {
      html += '<h4 class="pf-section-title pf-unsupported-title">Not supported for this build</h4><ul class="pf-unsupported">';
      html += b.unsupported.map((u) => `<li>${escapeHtml(u)}</li>`).join("") + "</ul>";
    }
    box.innerHTML = html + "</div>";
  }

  // ------------------------------------------------------------ build choice

  function setMode(next) {
    mode = next;
    document.querySelectorAll(".pf-mode button").forEach((btn) => {
      const on = btn.dataset.mode === next;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    el("pf-panel-import").hidden = next !== "import";
    el("pf-panel-recommend").hidden = next !== "recommend";
    el("pf-panel-custom").hidden = next !== "custom";
    setMessage("");
  }

  function applyBuild(build, sourceType) {
    build.source = Object.assign({}, build.source, { type: sourceType });
    const patch = { build };
    let note = "";
    if (classes[build.class]) {
      patch.class = build.class;
      patch.ascendancy = (classes[build.class].ascendancies || []).includes(build.ascendancy) ? build.ascendancy : "";
      if (Number.isInteger(build.level) && build.level >= 1 && build.level <= 100) patch.level = build.level;
      note = " Class, ascendancy and level were taken from the build.";
    }
    update(patch);
    fillClasses();
    el("pf-level").value = profile.level;
    renderBuild();
    return note;
  }

  async function importBuild() {
    const input = el("pf-import-input").value.trim();
    if (!input) { setMessage("Paste a Path of Building code or a pobb.in link first.", true); return; }
    const btn = el("pf-import-btn");
    btn.disabled = true;
    btn.textContent = "Importing...";
    setMessage("");
    try {
      const resp = await fetch("/api/builds/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) { setMessage(data.error || "The build could not be imported.", true); return; }
      renderCalcs(null);  // stale results from a previous build
      const note = applyBuild(data, "import");
      setMessage("Build imported." + note);
    } catch (e) {
      setMessage("Could not reach the app's server to import the build.", true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Import build";
    }
  }

  // ------------------------------------------------------------ recommend

  const TIER_TITLES = { budget: "Budget", balanced: "Balanced", high_end: "High-end" };
  const STAGE_TITLES = { starter: "Starter", mid: "Mid", endgame: "Endgame", bis: "Best in slot" };
  const COMPONENT_TITLES = {
    budget_fit: "Budget fit", ascendancy_match: "Ascendancy match", owned_items: "Owned items",
    unique_cost: "Required-unique cost", popularity: "Popularity",
  };
  let lastRecommendation = null;

  function stashItemNames() {
    const recs = state.recommendations || [];
    const names = recs.map((r) => (r.item && (r.item.name || r.item.type_line)) || "").filter(Boolean);
    return recs.length ? Array.from(new Set(names)) : null;
  }

  function bulletList(items, className) {
    return items.length ? `<ul class="${className}">${items.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}</ul>` : "";
  }

  function scoreBreakdown(score) {
    const total = score.total == null ? "No score" : `${score.total} out of 100`;
    const rows = Object.keys(COMPONENT_TITLES).filter((k) => score.components[k]).map((k) => {
      const c = score.components[k];
      const value = c.available
        ? `<progress class="rc-meter" max="1" value="${c.value}" aria-label="${escapeHtml(COMPONENT_TITLES[k])}"></progress><span class="num">${Math.round(c.value * 100)}%</span>`
        : '<span class="tag">Not available</span>';
      return `<dt>${escapeHtml(COMPONENT_TITLES[k])} <span class="tag">weight ${c.weight}</span></dt><dd>${value}<span class="rc-reason">${escapeHtml(c.reason)}</span></dd>`;
    }).join("");
    return `<details class="rc-details"><summary>Score breakdown: ${escapeHtml(total)}</summary><dl class="rc-score">${rows}</dl>
      <p class="card-hint">Components without data are left out and the rest are rescaled, not counted as zero.</p></details>`;
  }

  function stageHtml(stage) {
    if (!stage.available) return `<span class="rc-missing">${escapeHtml(stage.note || "No data.")}</span>`;
    const cost = stage.cost_chaos != null ? fmtChaos(stage.cost_chaos) : `Cost unknown. ${stage.cost_note || ""}`;
    let html;
    if (stage.item) {
      html = `<b>${escapeHtml(stage.item)}</b>${stage.base ? ` <span class="tag">${escapeHtml(stage.base)}</span>` : ""}`;
    } else {
      const base = stage.base ? `<span class="tag">${escapeHtml(stage.base)}</span> ` : "";
      const mods = (stage.mods || []).map((m) => `<li>${escapeHtml(m)}</li>`).join("");
      html = `${base}any ${stage.mods_required} of these mods<ul class="rc-mods">${mods}</ul>`;
    }
    return `${html}<div class="rc-cost">${escapeHtml(cost)}${stage.note ? " " + escapeHtml(stage.note) : ""}</div>`;
  }

  function roadmapHtml(roadmap) {
    if (!roadmap.slots.length) return `<p class="card-hint">${escapeHtml(roadmap.notes.join(" "))}</p>`;
    const totals = Object.keys(STAGE_TITLES).map((k) => {
      const t = roadmap.stage_totals[k];
      return `<span class="tag">${escapeHtml(STAGE_TITLES[k])}: ${t.priced_items ? escapeHtml(fmtChaos(t.priced_chaos)) : "no priced items"}${t.unpriced_items ? `, ${t.unpriced_items} unpriced` : ""}</span>`;
    }).join("");
    const rows = roadmap.slots.map((sl) => `<tr><th scope="row">${escapeHtml(sl.slot)}</th>${Object.keys(STAGE_TITLES).map((k) => `<td>${stageHtml(sl.stages[k])}</td>`).join("")}</tr>`).join("");
    return `<div class="tags rc-totals">${totals}</div>
      <div class="rc-table-wrap"><table class="rc-table"><thead><tr><th scope="col">Slot</th>${Object.values(STAGE_TITLES).map((t) => `<th scope="col">${t}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>
      ${roadmap.notes.map((n) => `<p class="card-hint">${escapeHtml(n)}</p>`).join("")}`;
  }

  function cardHtml(card, key, title) {
    const cost = card.est_cost;
    const uniques = card.required_uniques.map((u) => `<li>${escapeHtml(u.name)} <span class="tag">${u.price_chaos != null ? escapeHtml(fmtChaos(u.price_chaos)) : "no price"}</span></li>`).join("");
    const pop = card.popularity.supported ? `${card.popularity.share_pct}% of the ladder (${card.popularity.sample_size} builds)` : "Popularity not available";
    return `<article class="rc-card${key === "best" ? " rc-card--best" : ""}" aria-labelledby="rc-t-${key}">
      <header class="rc-head">
        <h4 class="rc-title" id="rc-t-${key}">${escapeHtml(title)}: ${escapeHtml(card.name)}</h4>
        <div class="tags">
          ${card.ascendancy ? `<span class="badge blue">${escapeHtml(card.ascendancy)}</span>` : ""}
          ${card.main_skill ? `<span class="tag">${escapeHtml(card.main_skill)}</span>` : ""}
          ${card.level ? `<span class="tag">Level ${card.level}</span>` : ""}
          <span class="tag">${escapeHtml(pop)}</span>
        </div>
        <p class="card-hint">${escapeHtml(card.rule || "")}</p>
      </header>
      <p class="rc-cost-line"><b class="num">${escapeHtml(fmtChaos(card.est_cost_chaos))}</b> <span class="badge gold">Estimate</span>
        ${cost.complete ? "" : '<span class="badge orange">Lower bound</span>'}</p>
      <p class="card-hint">${escapeHtml(cost.method)}</p>
      ${uniques ? `<h5 class="pf-section-title">Required uniques</h5><ul class="rc-list">${uniques}</ul>` : '<p class="card-hint">No unique items required.</p>'}
      ${card.strengths.length ? `<h5 class="pf-section-title">Strengths</h5>${bulletList(card.strengths, "rc-list rc-good")}` : ""}
      ${card.weaknesses.length ? `<h5 class="pf-section-title">Weaknesses</h5>${bulletList(card.weaknesses, "rc-list rc-bad")}` : ""}
      <h5 class="pf-section-title">Why it fits you</h5>${bulletList(card.why_for_you, "rc-list")}
      ${scoreBreakdown(card.score)}
      <details class="rc-details"><summary>Gear roadmap</summary>${roadmapHtml(card.roadmap)}</details>
      <button type="button" class="btn btn--primary rc-use" data-card="${key}">Use this build</button>
    </article>`;
  }

  function renderRecommendation(data) {
    const box = el("pf-rec-results");
    lastRecommendation = { cards: {} };
    if (!data.best) {
      box.innerHTML = bulletList(data.unsupported || [], "pf-unsupported");
      return;
    }
    const src = data.data_source || {};
    lastRecommendation.cards.best = data.best;
    let html = `<p class="card-hint">Source: ${escapeHtml(src.name || "unknown")}${src.league ? `, league ${escapeHtml(src.league)}` : ""}. Prices: ${escapeHtml((src.prices || {}).name || "unavailable")}.</p>`;
    html += `<div class="rc-best">${cardHtml(data.best, "best", "Best match")}</div>`;
    const alts = Object.keys(TIER_TITLES).filter((k) => data.alternatives[k]);
    if (alts.length) {
      html += '<h4 class="pf-section-title">Alternatives</h4><div class="rc-grid">';
      html += alts.map((k) => { lastRecommendation.cards[k] = data.alternatives[k]; return cardHtml(data.alternatives[k], k, TIER_TITLES[k]); }).join("");
      html += "</div>";
    }
    if ((data.unsupported || []).length) {
      html += '<h4 class="pf-section-title pf-unsupported-title">Not supported</h4>' + bulletList(data.unsupported, "pf-unsupported");
    }
    box.innerHTML = html;
  }

  async function useRecommended(key, btn) {
    const card = lastRecommendation && lastRecommendation.cards[key];
    if (!card) return;
    btn.disabled = true;
    setMessage("");
    try {
      let build = card.build;
      if (card.pob_code) {
        const resp = await fetch("/api/builds/import", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ input: card.pob_code }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) { setMessage(data.error || "The build could not be imported.", true); return; }
        build = data;
      }
      setMessage("Recommended build loaded." + applyBuild(build, "recommended"));
    } catch (e) {
      setMessage("Could not reach the app's server.", true);
    } finally {
      btn.disabled = false;
    }
  }

  async function recommendBuild() {
    const btn = el("pf-recommend-btn");
    btn.disabled = true;
    setMessage("");
    try {
      const body = {
        class: profile.class, ascendancy: profile.ascendancy, level: profile.level,
        budget_chaos: profile.budget_chaos, league: profile.league || el("league").value || "",
      };
      const names = stashItemNames();
      if (names) body.stash_item_names = names;
      const resp = await fetch("/api/builds/recommend", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      // The static-file catch-all answers an unknown POST route with 405.
      if ([404, 405, 501].includes(resp.status)) { setMessage(RECOMMEND_LATER); return; }
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) { setMessage(data.error || "No build could be recommended.", true); return; }
      renderRecommendation(data);
      setMessage(data.best ? "Recommendations ready." : "Your library has no builds to recommend yet.");
    } catch (e) {
      setMessage("Could not reach the app's server.", true);
    } finally {
      btn.disabled = false;
    }
  }

  async function loadLibrary() {
    const list = el("pf-lib-list");
    try {
      const resp = await fetch("/api/builds/library");
      if (!resp.ok) return;
      const builds = (await resp.json()).builds || [];
      list.innerHTML = builds.map((b) => `<li><span class="rc-lib-name">${escapeHtml(b.name || "Unnamed build")}</span>
        ${b.ascendancy ? `<span class="tag">${escapeHtml(b.ascendancy)}</span>` : ""}${b.main_skill ? `<span class="tag">${escapeHtml(b.main_skill)}</span>` : ""}
        <button type="button" class="btn btn--small btn--ghost" data-remove="${escapeHtml(b.id)}" aria-label="Remove ${escapeHtml(b.name || "build")} from the library">Remove</button></li>`).join("");
    } catch (e) { /* the list stays as it was */ }
  }

  async function addToLibrary() {
    const input = el("pf-lib-input").value.trim();
    if (!input) { setMessage("Paste a Path of Building code or a pobb.in link first.", true); return; }
    const btn = el("pf-lib-add");
    btn.disabled = true;
    setMessage("");
    try {
      const resp = await fetch("/api/builds/library", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) { setMessage(data.error || "The build could not be added.", true); return; }
      el("pf-lib-input").value = "";
      setMessage("Build added to your library.");
      loadLibrary();
    } catch (e) {
      setMessage("Could not reach the app's server.", true);
    } finally {
      btn.disabled = false;
    }
  }

  async function removeFromLibrary(id) {
    try {
      await fetch("/api/builds/library/" + encodeURIComponent(id), { method: "DELETE" });
    } catch (e) { setMessage("Could not reach the app's server.", true); }
    loadLibrary();
  }

  // ------------------------------------------------------------ custom build

  function buildSlotFields() {
    el("pf-custom-slots").innerHTML = SLOTS.map(([key, label]) => `
      <div class="field">
        <label for="pf-slot-${key}">${escapeHtml(label)}</label>
        <textarea class="input" id="pf-slot-${key}" data-slot="${key}" spellcheck="false" placeholder="+# to maximum Life"></textarea>
      </div>`).join("");
  }

  function fillCustomFields() {
    const b = profile.build;
    const custom = b && b.source && b.source.type === "custom" ? b : null;
    el("pf-custom-skill").value = custom ? custom.main_skill || "" : "";
    SLOTS.forEach(([key]) => {
      el("pf-slot-" + key).value = custom && custom.targets ? (custom.targets[key] || []).join("\n") : "";
    });
  }

  function readCustomBuild() {
    const mainSkill = el("pf-custom-skill").value.trim();
    const targets = {};
    SLOTS.forEach(([key]) => {
      const lines = el("pf-slot-" + key).value.split("\n").map((l) => l.trim()).filter(Boolean);
      if (lines.length) targets[key] = lines;
    });
    if (!mainSkill && !Object.keys(targets).length) return null;
    return {
      name: mainSkill ? `Custom ${mainSkill} build` : "Custom build",
      class: profile.class, ascendancy: profile.ascendancy, level: profile.level,
      main_skill: mainSkill, skills: [], items: [], tree: {}, stats: {}, requirements: {},
      targets,
      unsupported: ["Custom builds have no skills, tree or stats, so damage and defence calculations are not available."],
      source: { type: "custom", ref: "" },
    };
  }

  function onCustomInput() {
    clearTimeout(customTimer);
    customTimer = setTimeout(() => {
      const custom = readCustomBuild();
      const current = profile.build;
      const currentIsCustom = current && current.source && current.source.type === "custom";
      if (!custom && !currentIsCustom) return;
      update({ build: custom });
      renderBuild();
    }, 300);
  }

  // ------------------------------------------------------------ PoB calculations (optional, Phase 7b)
  // Shown only when the server reports LuaJIT + PoB available; the app is
  // fully usable without them. Stats come from the server's recalculation;
  // anything PoB did not return is left out rather than guessed.

  function renderCalcs(calcs) {
    const box = el("pf-calcs");
    if (!box) return;
    if (!calcs) { box.innerHTML = ""; return; }
    const chips = [];
    const add = (label, value, suffix) => {
      if (value != null) chips.push(`<span class="pf-stat">${escapeHtml(label)}<b class="num">${fmtNumber(value)}${suffix}</b></span>`);
    };
    add("Recalc DPS", calcs.dps, "");
    add("Combined DPS", calcs.combined_dps, "");
    add("Full DPS", calcs.full_dps, "");
    add("Life", calcs.life, "");
    const r = calcs.resists || {};
    add("Fire res", r.fire, "%");
    add("Cold res", r.cold, "%");
    add("Lightning res", r.lightning, "%");
    add("Chaos res", r.chaos, "%");
    box.innerHTML = chips.length
      ? `<h4 class="pf-section-title">Path of Building recalculation</h4><div class="pf-stats">${chips.join("")}</div>`
      : `<p class="pf-build-meta">Path of Building ran but returned no usable stats.</p>`;
  }

  async function calculateBuild() {
    const input = el("pf-import-input").value.trim();
    if (!input) { setMessage("Paste a Path of Building code or a pobb.in link first.", true); return; }
    const btn = el("pf-calc-btn");
    btn.disabled = true;
    btn.textContent = "Calculating...";
    setMessage("");
    try {
      const resp = await fetch("/api/builds/calcs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) { setMessage(data.error || "The build could not be calculated.", true); renderCalcs(null); return; }
      renderCalcs(data);
      setMessage("Path of Building recalculation finished.");
    } catch (e) {
      setMessage("Could not reach the app's server to calculate.", true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Recalculate with Path of Building";
    }
  }

  // ------------------------------------------------------------ startup

  function applyAccountAndLeague() {
    if (profile.account && !el("account-name").value) el("account-name").value = profile.account;
    if (!profile.league) return;
    // The league list and the current league load asynchronously in app.js;
    // apply the saved league once they have, so a restart keeps your choice.
    let tries = 0;
    const timer = setInterval(() => {
      tries += 1;
      const select = el("league");
      const ready = select.options.length && (state.craft.currentLeague || tries > 20);
      if (!ready && tries <= 50) return;
      clearInterval(timer);
      if ([...select.options].some((o) => o.value === profile.league)) select.value = profile.league;
    }, 300);
  }

  async function init() {
    buildSlotFields();
    try {
      const resp = await fetch("/api/classes");
      classes = await resp.json();
    } catch (e) { classes = {}; }
    try {
      const resp = await fetch("/api/profile");
      if (resp.ok) profile = Object.assign(profile, await resp.json());
    } catch (e) { setMessage("Could not load your saved character.", true); }
    try {
      // Optional Phase 7b feature: the recalculate button appears only when
      // the server has LuaJIT and a Path of Building checkout available.
      const resp = await fetch("/api/builds/calcs-status");
      const info = await resp.json();
      el("pf-calc-btn").hidden = !(info && info.available);
    } catch (e) { /* optional feature: the button stays hidden */ }

    fillClasses();
    el("pf-level").value = profile.level;
    syncBudget();
    fillCustomFields();
    renderBuild();
    const sourceType = profile.build && profile.build.source && profile.build.source.type;
    setMode(sourceType === "custom" ? "custom" : sourceType === "recommended" ? "recommend" : "import");
    applyAccountAndLeague();
    loadLibrary();
    loaded = true;
  }

  function persistScanFields() {
    update({ account: el("account-name").value.trim(), league: el("league").value });
  }

  el("pf-class").addEventListener("change", () => {
    update({ class: el("pf-class").value, ascendancy: "" });
    fillAscendancies();
  });
  el("pf-ascendancy").addEventListener("change", () => update({ ascendancy: el("pf-ascendancy").value }));
  el("pf-level").addEventListener("input", onLevelInput);
  el("pf-budget").addEventListener("input", onBudgetInput);
  el("pf-budget").addEventListener("blur", syncBudget);
  document.querySelectorAll(".pf-mode button").forEach((btn) => btn.addEventListener("click", () => setMode(btn.dataset.mode)));
  el("pf-import-btn").addEventListener("click", importBuild);
  el("pf-calc-btn").addEventListener("click", calculateBuild);
  el("pf-recommend-btn").addEventListener("click", recommendBuild);
  el("pf-lib-add").addEventListener("click", addToLibrary);
  el("pf-lib-list").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-remove]");
    if (btn) removeFromLibrary(btn.dataset.remove);
  });
  el("pf-rec-results").addEventListener("click", (e) => {
    const btn = e.target.closest(".rc-use");
    if (btn) useRecommended(btn.dataset.card, btn);
  });
  el("pf-custom-skill").addEventListener("input", onCustomInput);
  el("pf-custom-slots").addEventListener("input", onCustomInput);
  el("account-name").addEventListener("change", persistScanFields);
  el("league").addEventListener("change", persistScanFields);
  el("scan-form").addEventListener("submit", persistScanFields);

  // Budget display follows the currency selector and late-arriving rates.
  el("currency-select").addEventListener("change", syncBudget);
  const originalSetRates = window.setRates;
  window.setRates = function (rates) {
    originalSetRates(rates);
    syncBudget();
  };

  init();
})();
