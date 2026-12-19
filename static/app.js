const state = {
  recommendations: [],
  summary: null,
  rates: { chaos_per_divine: null, chaos_per_exalted: null },
  currencyPref: "auto",
  craft: {
    sessionId: null,
    character: null,
    totalCostChaos: 0,
    currentLeague: null,
    pendingSimulation: null, // { action, result } awaiting commit
    mode: "guided",
    targets: {}, // action name -> chosen target_mod_id, for "Target a specific mod"
  },
};

const el = (id) => document.getElementById(id);

// ---------------------------------------------------------------------
// Currency formatting -- the one place every displayed value runs through,
// so the global selector affects stash values, crafting costs and the
// budget tracker consistently.
// ---------------------------------------------------------------------

function fmtCraftCost(chaosValue) {
  // Crafting-specific: null here means poe.ninja doesn't track that
  // currency at all (basics like Transmutation/Augmentation/Essence),
  // not "price unknown" -- say so rather than reusing the stash tab's
  // generic "? value" wording.
  return chaosValue == null ? "untracked (low-value)" : fmtChaos(chaosValue);
}

function setRates(rates) {
  if (rates && rates.chaos_per_divine) state.rates.chaos_per_divine = rates.chaos_per_divine;
  if (rates && rates.chaos_per_exalted) state.rates.chaos_per_exalted = rates.chaos_per_exalted;
}

function fmtChaos(chaosValue) {
  if (chaosValue == null) return "? value";
  const { chaos_per_divine, chaos_per_exalted } = state.rates;
  const pref = state.currencyPref;

  const asDivine = () => chaos_per_divine ? `${(chaosValue / chaos_per_divine).toFixed(2)} div` : null;
  const asExalted = () => chaos_per_exalted ? `${(chaosValue / chaos_per_exalted).toFixed(1)} ex` : null;
  const asChaos = () => `${chaosValue.toFixed(1)}c`;

  if (pref === "divine") return asDivine() || asChaos();
  if (pref === "exalted") return asExalted() || asChaos();
  if (pref === "chaos") return asChaos();

  // Auto: pick whichever currency gives a readable (roughly 1-1000) number.
  if (chaos_per_divine && chaosValue / chaos_per_divine >= 1) return asDivine();
  if (chaos_per_exalted && chaosValue / chaos_per_exalted >= 1) return asExalted();
  return asChaos();
}

async function loadRates(league) {
  try {
    const resp = await fetch(`/api/rates?league=${encodeURIComponent(league)}`);
    const data = await resp.json();
    if (resp.ok) setRates(data);
  } catch (e) { /* non-fatal -- fmtChaos falls back to raw chaos */ }
}

el("currency-select").addEventListener("change", (e) => {
  state.currencyPref = e.target.value;
  renderItemList();
  if (state.summary) renderSummary(state.summary);
});

// ---------------------------------------------------------------------
// Tabs
// ---------------------------------------------------------------------

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => { b.classList.remove("active"); b.setAttribute("aria-selected", "false"); });
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    btn.setAttribute("aria-selected", "true");
    el(btn.dataset.tab).classList.add("active");
  });
});

// ---------------------------------------------------------------------
// Theme (initial value is set by the inline script in index.html)
// ---------------------------------------------------------------------

function syncThemeToggle() {
  const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
  el("theme-toggle").setAttribute("aria-label", `Switch to ${next} theme`);
}

el("theme-toggle").addEventListener("click", () => {
  const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("theme", next); } catch (e) { /* private mode: theme just won't persist */ }
  syncThemeToggle();
});
syncThemeToggle();

// ---------------------------------------------------------------------
// Modals: one shell so every dialog gets the same header, close button
// and Escape handling.
// ---------------------------------------------------------------------

function closeModal() {
  el("modal-root").innerHTML = "";
}

function openModal(headerHtml, bodyHtml) {
  el("modal-root").innerHTML = `
    <div class="modal-backdrop" id="modal-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <div class="modal-header">
          <div>${headerHtml}</div>
          <button type="button" class="btn btn--ghost btn--icon" id="modal-close" aria-label="Close">&#10005;</button>
        </div>
        <div class="modal-body">${bodyHtml}</div>
      </div>
    </div>
  `;
  el("modal-close").addEventListener("click", closeModal);
  el("modal-backdrop").addEventListener("click", (e) => { if (e.target.id === "modal-backdrop") closeModal(); });
  const firstInput = el("modal-root").querySelector(".modal-body input");
  (firstInput || el("modal-close")).focus();
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && el("modal-root").innerHTML) closeModal();
});

const ACTION_COLORS = {
  SELL: "green", SELL_IMMEDIATELY: "green", CRAFT: "purple", DISENCHANT: "red",
  SALVAGE: "red", VENDOR: "red", KEEP: "blue", USE: "blue",
  HOLD_FOR_PRICE_INCREASE: "gold", HOLD: "gold", UPGRADE: "gold", REFORGE: "orange",
};
const colorForAction = (action) => ACTION_COLORS[action] || "blue";

// ---------------------------------------------------------------------
// Stash scan (existing functionality, extended with currency + labels)
// ---------------------------------------------------------------------

async function loadLeagues() {
  try {
    const resp = await fetch("/api/leagues");
    const leagues = await resp.json();
    const select = el("league");
    select.innerHTML = "";
    for (const l of leagues) {
      const opt = document.createElement("option");
      opt.value = l.id;
      opt.textContent = l.text || l.id;
      select.appendChild(opt);
    }
    try {
      const curResp = await fetch("/api/current-league");
      const cur = await curResp.json();
      if (cur.league) {
        select.value = cur.league;
        state.craft.currentLeague = cur.league;
        loadRates(cur.league);
      }
    } catch (e) { /* non-fatal */ }
  } catch (e) {
    showError("Couldn't load league list from the trade API: " + e);
  }
}

function showError(msg) {
  el("error-container").innerHTML = `<div class="error-banner">${escapeHtml(msg)}</div>`;
}
function clearError() {
  el("error-container").innerHTML = "";
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function fmtValue(price) {
  return fmtChaos(price.chaos_value);
}

function renderSummary(data) {
  const actionFilter = el("filter-action");
  const selectedAction = actionFilter.value;
  el("summary-container").innerHTML = `
    <div class="summary">
      <div class="stat stat--hero"><div class="label">Estimated stash value</div><div class="value">${fmtChaos(data.total_estimated_chaos_value)}</div></div>
      <div class="stat"><div class="label">Items scanned</div><div class="value">${data.item_count}</div></div>
      <div class="stat"><div class="label">Trade listings found</div><div class="value">${data.trade_search_total}</div></div>
    </div>
    <div class="action-chips" role="group" aria-label="Filter by recommended action">
      ${Object.entries(data.counts_by_action).map(([action, count]) => `
        <button type="button" class="chip ${colorForAction(action)}" data-action="${escapeHtml(action)}" aria-pressed="${action === selectedAction}">
          ${escapeHtml(labelForAction(action))}<span class="count">${count}</span>
        </button>
      `).join("")}
    </div>
  `;
  el("summary-container").querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      // Clicking the active chip again clears the filter.
      actionFilter.value = actionFilter.value === chip.dataset.action ? "" : chip.dataset.action;
      syncActionChips();
      renderItemList();
    });
  });

  const limitations = el("limitations");
  limitations.hidden = false;
  limitations.innerHTML = "<summary>What this scan can't see</summary><ul>" +
    data.limitations.map((l) => `<li>${escapeHtml(l)}</li>`).join("") + "</ul>";

  actionFilter.innerHTML = '<option value="">All actions</option>' +
    Object.keys(data.counts_by_action).map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(labelForAction(a))}</option>`).join("");
  actionFilter.value = selectedAction;
}

function syncActionChips() {
  const current = el("filter-action").value;
  el("summary-container").querySelectorAll(".chip").forEach((chip) => {
    chip.setAttribute("aria-pressed", String(chip.dataset.action === current));
  });
}

function labelForAction(actionKey) {
  const found = state.recommendations.find((r) => r.primary_action === actionKey);
  if (found && found.display && found.display.label) return found.display.label;
  return actionKey.replace(/_/g, " ");
}

function currentFilters() {
  return {
    action: el("filter-action").value,
    rarity: el("filter-rarity").value,
    search: el("filter-search").value.trim().toLowerCase(),
    sortBy: el("sort-by").value,
  };
}

function renderItemList() {
  const { action, rarity, search, sortBy } = currentFilters();
  let items = state.recommendations.filter((r) => {
    if (action && r.primary_action !== action) return false;
    if (rarity && r.item.rarity !== rarity) return false;
    if (search) {
      const hay = `${r.item.name} ${r.item.type_line} ${r.item.base_type}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });

  items = items.slice().sort((a, b) => {
    if (sortBy === "name") return (a.item.name || a.item.type_line).localeCompare(b.item.name || b.item.type_line);
    const av = a.price.chaos_value ?? -1, bv = b.price.chaos_value ?? -1;
    return sortBy === "value_asc" ? av - bv : bv - av;
  });

  const list = el("item-list");
  if (state.recommendations.length === 0) return;
  if (items.length === 0) {
    list.innerHTML = '<div class="empty-state"><p class="empty-title">No items match these filters</p><p>Clear the search or pick a different action or rarity.</p></div>';
    return;
  }

  list.innerHTML = items.map((r) => {
    const color = colorForAction(r.primary_action);
    const displayName = r.item.name || r.item.type_line;
    const label = (r.display && r.display.label) || r.primary_action.replace(/_/g, " ");
    return `
      <button type="button" class="item-row ${color}" data-source-idx="${state.recommendations.indexOf(r)}">
        <span class="bar"></span>
        <span class="item-main">
          <span class="item-head">
            <span class="item-name rarity-${escapeHtml(r.item.rarity)}">${escapeHtml(displayName)}</span>
            ${r.item.type_line && r.item.type_line !== displayName ? `<span class="item-base">${escapeHtml(r.item.type_line)}</span>` : ""}
          </span>
          <span class="tags">
            <span class="badge ${color}">${escapeHtml(label)}</span>
            ${itemTags(r.item)}
          </span>
        </span>
        <span class="item-price">${fmtValue(r.price)}<span class="conf">${escapeHtml(r.price.confidence)} confidence</span></span>
      </button>
    `;
  }).join("");

  list.querySelectorAll(".item-row").forEach((rowEl) => {
    rowEl.addEventListener("click", () => {
      const rec = state.recommendations[parseInt(rowEl.dataset.sourceIdx, 10)];
      openDetailModal(rec);
    });
  });
}

function itemTags(item, extra = []) {
  const tags = [
    item.rarity,
    `Item level ${item.ilvl}`,
    ...extra,
    item.corrupted ? "Corrupted" : null,
    item.stash_tab_name ? `Tab: ${item.stash_tab_name}` : null,
  ].filter(Boolean);
  return tags.map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join("");
}

function openDetailModal(rec) {
  const displayName = rec.item.name || rec.item.type_line;
  const modsHtml = (mods) => mods.map((m) => `<div class="mod-line">${escapeHtml(m.text)}</div>`).join("") || '<div class="mod-line none">None</div>';

  const display = rec.display || {};
  const secondary = rec.secondary_display || [];

  let craftingHtml = "";
  if (rec.crafting_plan && rec.crafting_plan.worth_crafting) {
    craftingHtml = `<h3>Crafting plan</h3>` + rec.crafting_plan.strategies.map((s) => `
      <div class="strategy">
        <div class="strategy-card-head">
          <h4>${escapeHtml(s.name)}</h4>
          <span class="badge risk-${escapeHtml(s.risk_level)}">${escapeHtml(s.risk_level)} risk</span>
        </div>
        <div class="meta">About ${fmtChaos(s.currency_cost_chaos)}</div>
        <ol>${s.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>
        <div class="meta">${escapeHtml(s.success_probability)}</div>
        ${s.notes.map((n) => `<div class="meta">${escapeHtml(n)}</div>`).join("")}
      </div>
    `).join("") + `<div class="modal-actions"><button type="button" class="btn btn--primary" id="open-in-workstation">Open in crafting workstation</button></div>`;
  } else if (rec.crafting_plan) {
    craftingHtml = `<h3>Crafting</h3><div class="reasoning-list">${rec.crafting_plan.reasoning.map(escapeHtml).join("<br>")}</div>`;
  }

  const color = colorForAction(rec.primary_action);
  const extraTags = [`Sockets ${rec.item.sockets}`, rec.item.quality ? `Quality ${rec.item.quality}%` : null];
  openModal(`
      <h2 id="modal-title" class="rarity-${escapeHtml(rec.item.rarity)}">${escapeHtml(displayName)}</h2>
      ${rec.item.type_line !== displayName ? `<div class="item-base">${escapeHtml(rec.item.type_line)}</div>` : ""}
      <div class="tags">${itemTags(rec.item, extraTags)}</div>
    `, `
      <div class="verdict ${color}">
        <div class="verdict-title">${escapeHtml(display.label || rec.primary_action)}</div>
        <div class="verdict-value">Worth about <b>${fmtValue(rec.price)}</b> <span class="what-why">(${escapeHtml(rec.price.confidence)} confidence, from ${escapeHtml(rec.price.source)})</span></div>
        ${secondary.length ? `<div class="what-why">Also worth considering: ${secondary.map((s) => escapeHtml(s.label)).join(", ")}</div>` : ""}
      </div>
      <div class="what-why">
        ${display.what_you_get ? `<p><b>What you get:</b> ${escapeHtml(display.what_you_get)}</p>` : ""}
        ${display.why ? `<p><b>Why this:</b> ${escapeHtml(display.why)}</p>` : ""}
      </div>
      <div class="reasoning-list">
        ${[...rec.reasoning, ...rec.price.notes].map(escapeHtml).join("<br>")}
      </div>
      <h3>Implicit mods</h3>${modsHtml(rec.item.implicit_mods)}
      <h3>Explicit mods</h3>${modsHtml(rec.item.explicit_mods)}
      ${craftingHtml}
    `);
  const openBtn = el("open-in-workstation");
  if (openBtn) openBtn.addEventListener("click", () => openItemInWorkstation(rec.item));
}

async function openItemInWorkstation(item) {
  el("modal-root").innerHTML = "";
  document.querySelector('.tab-btn[data-tab="craft-tab"]').click();
  el("base-type-search").value = item.base_type || item.type_line;
  el("craft-ilvl").value = item.ilvl;
  el("craft-rarity").value = item.rarity === "Magic" ? "Magic" : "Rare";

  try {
    const resp = await fetch("/api/crafting/session/from-item", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item, character: state.craft.character }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      alert(data.error || "Couldn't bring that item into the workstation -- starting from scratch instead.");
      return;
    }
    state.craft.sessionId = data.session_id;
    state.craft.state = data.state;
    state.craft.availableActions = data.available_actions;
    state.craft.history = [];
    state.craft.targets = {};
    flowOpen.clear();
    state.craft.totalCostChaos = 0;
    if (!state.rates.chaos_per_divine && state.craft.currentLeague) await loadRates(state.craft.currentLeague);
    updateBudgetDisplay();
    el("history-list").innerHTML = "";

    const unmatched = data.match_report.filter((m) => !m.matched);
    if (unmatched.length) {
      el("history-list").innerHTML = `<div class="step">${unmatched.length} of ${data.match_report.length} existing mod(s) carried over as unmatched/custom (still occupy a slot, but won't block their own modifier group from re-rolling): ${unmatched.map((m) => escapeHtml(m.text)).join("; ")}</div>`;
    }
    await renderTree();
  } catch (err) {
    alert("Network error bringing the item into the workstation: " + err);
  }
}

async function runScan(e) {
  e.preventDefault();
  clearError();
  const accountName = el("account-name").value.trim();
  const league = el("league").value;
  if (!accountName || !league) return;

  const btn = el("scan-btn");
  btn.disabled = true;
  btn.textContent = "Scanning...";
  el("item-list").innerHTML = '<div class="empty-state" role="status"><div class="spinner"></div><p class="empty-title">Scanning your public stash tabs</p><p>This goes through the official trade site, so large stashes can take a minute.</p></div>';

  try {
    const resp = await fetch("/api/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ account_name: accountName, league }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      showError(data.error || "Scan failed.");
      el("item-list").innerHTML = '<div class="empty-state"><p class="empty-title">The scan didn\'t finish</p><p>Check the message above, then scan again.</p></div>';
      return;
    }
    state.recommendations = data.recommendations;
    state.summary = data;
    state.craft.currentLeague = league;
    if (data.rates) setRates(data.rates);
    renderSummary(data);
    el("filters").hidden = false;
    renderItemList();
  } catch (err) {
    showError("Couldn't reach the app's server: " + err);
    el("item-list").innerHTML = '<div class="empty-state"><p class="empty-title">The scan didn\'t finish</p><p>Check the message above, then scan again.</p></div>';
  } finally {
    btn.disabled = false;
    btn.textContent = "Scan stash";
  }
}

el("scan-form").addEventListener("submit", runScan);
["filter-action", "filter-rarity", "sort-by"].forEach((id) => el(id).addEventListener("change", renderItemList));
el("filter-action").addEventListener("change", syncActionChips);
el("filter-search").addEventListener("input", renderItemList);

loadLeagues();

// =======================================================================
// Crafting workstation
// =======================================================================

async function loadClasses() {
  try {
    const resp = await fetch("/api/classes");
    const classes = await resp.json();
    const select = el("char-class");
    select.innerHTML = '<option value="">(none / generic)</option>' +
      Object.keys(classes).map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
    select.dataset.classes = JSON.stringify(classes);
    select.addEventListener("change", () => updateAscendancyOptions(classes));
    updateAscendancyOptions(classes);
  } catch (e) { /* non-fatal */ }
}

function updateAscendancyOptions(classes) {
  const className = el("char-class").value;
  const ascSelect = el("char-ascendancy");
  const info = classes[className];
  ascSelect.innerHTML = '<option value="">(none yet)</option>' +
    (info ? info.ascendancies.map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`).join("") : "");
}

let baseTypeSearchTimer = null;
el("base-type-search").addEventListener("input", () => {
  clearTimeout(baseTypeSearchTimer);
  baseTypeSearchTimer = setTimeout(async () => {
    const q = el("base-type-search").value.trim();
    if (q.length < 2) return;
    try {
      const resp = await fetch(`/api/base-types?q=${encodeURIComponent(q)}`);
      const names = await resp.json();
      el("base-type-list").innerHTML = names.map((n) => `<option value="${escapeHtml(n)}">`).join("");
    } catch (e) { /* non-fatal */ }
  }, 250);
});

document.querySelectorAll(".mode-toggle button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".mode-toggle button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.craft.mode = btn.id === "mode-advanced" ? "advanced" : "guided";
    renderTree();
  });
});

el("start-session-btn").addEventListener("click", startCraftingSession);

async function startCraftingSession() {
  const baseType = el("base-type-search").value.trim();
  const ilvl = parseInt(el("craft-ilvl").value, 10) || 1;
  const rarity = el("craft-rarity").value;
  const className = el("char-class").value;
  const ascendancy = el("char-ascendancy").value;

  if (!baseType) { alert("Pick a base type first (start typing in the Base type field)."); return; }

  const character = className ? { class_name: className, ascendancy: ascendancy || null } : null;
  state.craft.character = character;

  try {
    const resp = await fetch("/api/crafting/session", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ base_type: baseType, ilvl, rarity, prefixes: [], suffixes: [], character }),
    });
    const data = await resp.json();
    if (!resp.ok) { alert(data.error || "Couldn't start a crafting session."); return; }
    state.craft.sessionId = data.session_id;
    state.craft.totalCostChaos = 0;
    state.craft.state = data.state;
    state.craft.availableActions = data.available_actions;
    state.craft.history = [];
    state.craft.targets = {};
    flowOpen.clear();
    if (!state.rates.chaos_per_divine && state.craft.currentLeague) await loadRates(state.craft.currentLeague);
    updateBudgetDisplay();
    el("history-list").innerHTML = "";
    await renderTree();
  } catch (err) {
    alert("Network error starting session: " + err);
  }
}

function updateBudgetDisplay() {
  el("budget-amount").textContent = fmtChaos(state.craft.totalCostChaos);
}

async function fetchStrategies() {
  if (!state.craft.sessionId) return [];
  const league = state.craft.currentLeague || "";
  const resp = await fetch(`/api/crafting/session/${state.craft.sessionId}/strategies?league=${encodeURIComponent(league)}`);
  if (!resp.ok) return [];
  return resp.json();
}

function renderStrategies(strategies) {
  const container = el("strategy-container");
  if (!strategies.length) { container.innerHTML = ""; return; }
  container.innerHTML = `
    <div class="card">
      <h2 class="card-title">Ways to finish this item</h2>
      <div class="strategy-row">
        ${strategies.map((s) => `
          <div class="strategy-card">
            <div class="strategy-card-head">
              <h4>${escapeHtml(s.name)}</h4>
              <span class="badge risk-${escapeHtml(s.risk_level)}">${escapeHtml(s.risk_level)} risk</span>
            </div>
            <div class="cost-line">Expected ${fmtChaos(s.expected_cost_chaos)}</div>
            ${s.worst_case_cost_chaos !== s.expected_cost_chaos ? `<div class="meta">Worst case ${fmtChaos(s.worst_case_cost_chaos)}</div>` : ""}
            <ol>${s.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>
            ${s.notes.map((n) => `<div class="meta">${escapeHtml(n)}</div>`).join("")}
          </div>
        `).join("")}
      </div>
    </div>
  `;
}

function stateTags(s) {
  const modCount = s.prefixes.length + s.suffixes.length;
  return [
    s.rarity,
    `Item level ${s.ilvl}`,
    `${modCount} ${modCount === 1 ? "mod" : "mods"}`,
    `${s.open_prefix_slots} prefix ${s.open_prefix_slots === 1 ? "slot" : "slots"} open`,
    `${s.open_suffix_slots} suffix ${s.open_suffix_slots === 1 ? "slot" : "slots"} open`,
  ].map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join("");
}

// ---- Next-step flow: current item -> each action -> its outcomes ----

// Which action rows the player has opened or closed (action name -> bool).
// Rows not in the map fall back to "recommended row open, others closed".
const flowOpen = new Map();

function branchClass(label) {
  const l = label.toLowerCase();
  if (l.includes("ideal") || l.includes("guaranteed")) return "outcome-ideal";
  if (l.includes("acceptable")) return "outcome-acceptable";
  if (l.includes("filler") || l.includes("eligible")) return "outcome-filler";
  if (l.includes("impossible")) return "outcome-impossible";
  if (l.startsWith("removes")) return "outcome-removed";
  return "outcome-other";
}

const fmtPct = (p) => `${(p * 100).toFixed(1)}%`;

async function renderTree() {
  const canvas = el("tree-canvas");
  if (!state.craft.sessionId) {
    canvas.innerHTML = '<div class="empty-state"><p class="empty-title">No crafting session yet</p><p>Choose a base type and press Start crafting to see your options and their odds.</p></div>';
    return;
  }

  canvas.innerHTML = '<div class="empty-state" role="status"><div class="spinner"></div><p>Working out the odds</p></div>';

  const strategies = await fetchStrategies();
  renderStrategies(strategies);

  const s = state.craft.state;
  const actions = state.craft.availableActions;

  const currentHtml = `
    <div class="flow-current">
      <div>
        <div class="flow-here">You are here</div>
        <div class="flow-current-name">${escapeHtml(s.base_type)}</div>
      </div>
      <div class="tags">${stateTags(s)}</div>
    </div>`;

  if (!actions.length) {
    canvas.innerHTML = currentHtml + `
      <div class="verdict green flow-done">
        <div class="verdict-title">Craft finished</div>
        <div class="what-why">No more currency can change this item: it's corrupted or every slot is full.</div>
      </div>`;
    return;
  }

  // Fetch a preview simulation for each action, in parallel. If the player
  // picked a specific target mod for an action, simulate against that
  // target (exact pool odds for that one mod); otherwise show the general
  // Acceptable/Filler split.
  const league = state.craft.currentLeague || "";
  const simResults = await Promise.all(actions.map((action) =>
    fetch(`/api/crafting/session/${state.craft.sessionId}/simulate`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, league, target_mod_id: state.craft.targets[action] || null }),
    }).then((r) => r.json()).catch(() => null)
  ));

  const recommendedIdx = 0; // first available action is the cheapest/simplest -- the one we highlight

  const rowsHtml = actions.map((action, i) => {
    const isRecommended = i === recommendedIdx;
    const isOpen = flowOpen.has(action) ? flowOpen.get(action) : isRecommended;
    const result = simResults[i];
    const branches = (result && result.branches) || [];
    const cost = result ? fmtCraftCost(result.currency_cost_chaos) : "unknown";
    const targetId = state.craft.targets[action];
    const bodyId = `flow-body-${i}`;

    const oddsHtml = branches.length
      ? `<div class="odds" role="img" aria-label="${escapeHtml(branches.map((b) => `${b.label} ${fmtPct(b.probability)}`).join(", "))}">
          ${branches.filter((b) => b.probability > 0).map((b) => `
            <span class="odds-seg ${branchClass(b.label)}" style="flex-grow:${b.probability}" title="${escapeHtml(b.label)}: ${fmtPct(b.probability)}"></span>
          `).join("")}
        </div>`
      : `<div class="odds-missing">Couldn't load the odds for this action.</div>`;

    const outcomesHtml = branches.map((b) => `
      <button type="button" class="outcome ${branchClass(b.label)}" data-commit-action="${escapeHtml(action)}" data-commit-label="${escapeHtml(b.label)}" data-cost="${result.currency_cost_chaos ?? 0}">
        <span class="outcome-pct">${fmtPct(b.probability)}</span>
        <span class="outcome-label">${escapeHtml(b.label)}</span>
        <span class="outcome-desc">${escapeHtml(b.description)}</span>
        <span class="outcome-cta">I got this</span>
      </button>
    `).join("");

    return `
      <section class="flow-action${isRecommended ? " is-recommended" : ""}${isOpen ? " is-open" : ""}" data-action="${escapeHtml(action)}">
        <button type="button" class="flow-head" aria-expanded="${isOpen}" aria-controls="${bodyId}">
          <span class="flow-name">${escapeHtml(action)}${isRecommended ? '<span class="badge gold">Recommended</span>' : ""}</span>
          <span class="flow-cost">Costs <b>${escapeHtml(cost)}</b></span>
          <span class="chevron" aria-hidden="true"></span>
        </button>
        ${oddsHtml}
        <div class="flow-body" id="${bodyId}">
          <div class="flow-target">
            <span>${targetId ? "Odds shown for the mod you're aiming for." : "Odds shown by outcome type."}</span>
            <button type="button" class="btn btn--small" data-target-action="${escapeHtml(action)}">${targetId ? "Change target mod" : "Aim for a specific mod"}</button>
          </div>
          <div class="outcomes">${outcomesHtml}</div>
        </div>
      </section>`;
  }).join("");

  canvas.innerHTML = currentHtml + `<div class="flow-actions">${rowsHtml}</div>`;

  canvas.querySelectorAll(".flow-head").forEach((head) => {
    head.addEventListener("click", () => {
      const row = head.closest(".flow-action");
      const open = !row.classList.contains("is-open");
      row.classList.toggle("is-open", open);
      head.setAttribute("aria-expanded", String(open));
      flowOpen.set(row.dataset.action, open);
    });
  });

  canvas.querySelectorAll("button[data-commit-action]").forEach((btn) => {
    btn.addEventListener("click", () => promptCommit(btn.dataset.commitAction, btn.dataset.commitLabel, parseFloat(btn.dataset.cost)));
  });
  canvas.querySelectorAll("button[data-target-action]").forEach((btn) => {
    btn.addEventListener("click", () => openTargetPickerModal(btn.dataset.targetAction));
  });
}

async function openTargetPickerModal(action) {
  let pool = { prefixes: [], suffixes: [] };
  try {
    const resp = await fetch(`/api/crafting/session/${state.craft.sessionId}/eligible-mods`);
    pool = await resp.json();
  } catch (e) { /* non-fatal -- picker just shows no options */ }
  const all = [...pool.prefixes, ...pool.suffixes];

  openModal(`<h2 id="modal-title">Aim for a specific mod with ${escapeHtml(action)}</h2>`, `
      <p class="what-why">Pick the mod you want. The odds will show your real chance of hitting it from the ${all.length} ${all.length === 1 ? "mod" : "mods"} that can roll right now, instead of the general outcome types.</p>
      <div class="field">
        <label for="target-input">Mod</label>
        <input class="input" type="text" id="target-input" list="target-list" placeholder="For example: to maximum Life">
        <datalist id="target-list">${all.map((m) => `<option value="${escapeHtml(m.text)}">`).join("")}</datalist>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn--primary" id="target-confirm">Aim for this mod</button>
        <button type="button" class="btn" id="target-clear">Clear target</button>
      </div>
    `);
  const close = closeModal;
  el("target-clear").addEventListener("click", async () => { delete state.craft.targets[action]; close(); await renderTree(); });
  el("target-confirm").addEventListener("click", async () => {
    const text = el("target-input").value.trim().toLowerCase();
    // Substring match (not exact-equals): real mod text has baked-in
    // numeric-range placeholders like "+(16-27) to maximum Life", so
    // typing the stat name alone should still find it.
    const match = all.find((m) => m.text.toLowerCase().includes(text));
    close();
    if (match) {
      state.craft.targets[action] = match.id;
      await renderTree();
    } else {
      alert("Couldn't find a mod matching that text in the current eligible pool -- pick one from the list.");
    }
  });
}

async function promptCommit(action, branchLabel, costChaos) {
  // Removal and Divine outcomes need no "what mod did you get" input --
  // go straight to committing. Everything else that adds a mod asks the
  // player which specific mod landed, via an in-page picker (never a
  // blocking native prompt(), which some embedding contexts disallow).
  if (branchLabel.toLowerCase().startsWith("removes:")) {
    const resultingText = branchLabel.slice("removes:".length).trim();
    const s = state.craft.state;
    const match = [...s.prefixes, ...s.suffixes].find((m) => m.text === resultingText);
    return sendCommit(action, match ? `remove:${match.mod_id}` : null, resultingText, costChaos);
  }
  if (action === "Divine Orb") {
    return sendCommit(action, null, null, costChaos);
  }
  await openMatchPickerModal(action, branchLabel, costChaos);
}

async function openMatchPickerModal(action, branchLabel, costChaos) {
  let pool = { prefixes: [], suffixes: [] };
  try {
    const resp = await fetch(`/api/crafting/session/${state.craft.sessionId}/eligible-mods`);
    pool = await resp.json();
  } catch (e) { /* fall back to free-text only */ }
  const all = [...pool.prefixes, ...pool.suffixes];

  openModal(`<h2 id="modal-title">Which mod did you get?</h2>`, `
      <p class="what-why">You used <b>${escapeHtml(action)}</b> and got <b>${escapeHtml(branchLabel)}</b>. Pick the exact mod so the next odds start from your real item, or skip to record only the outcome type.</p>
      <div class="field">
        <label for="match-input">Mod (type to search what can roll)</label>
        <input class="input" type="text" id="match-input" list="match-list" placeholder="For example: to maximum Life">
        <datalist id="match-list">${all.map((m) => `<option value="${escapeHtml(m.text)}">`).join("")}</datalist>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn--primary" id="match-confirm">Record this mod</button>
        <button type="button" class="btn" id="match-skip">Skip, record outcome only</button>
      </div>
    `);
  const close = closeModal;
  el("match-skip").addEventListener("click", () => { close(); sendCommit(action, null, null, costChaos); });
  el("match-confirm").addEventListener("click", () => {
    const text = el("match-input").value.trim();
    close();
    if (!text) { sendCommit(action, null, null, costChaos); return; }
    const match = all.find((m) => m.text.toLowerCase().includes(text.toLowerCase()));
    sendCommit(action, match ? match.id : null, match ? match.text : text, costChaos);
  });
}

async function sendCommit(action, resultingModId, resultingText, costChaos) {
  try {
    const resp = await fetch(`/api/crafting/session/${state.craft.sessionId}/commit`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, resulting_mod_id: resultingModId, resulting_text: resultingText, cost_chaos: costChaos }),
    });
    const data = await resp.json();
    if (!resp.ok) { alert(data.error || "Couldn't commit that step."); return; }
    state.craft.state = data.state;
    state.craft.availableActions = data.available_actions;
    state.craft.history = data.history;
    state.craft.totalCostChaos += costChaos;
    updateBudgetDisplay();
    renderHistory();
    await renderTree();
  } catch (err) {
    alert("Network error committing step: " + err);
  }
}

function renderHistory() {
  el("history-list").innerHTML = state.craft.history.map((h) => `
    <div class="step"><b>${escapeHtml(h.action)}</b>: ${escapeHtml(h.result_label)} &mdash; ${fmtChaos(h.cost_chaos)}</div>
  `).join("");
}

el("current-item-text").addEventListener("change", async () => {
  const raw = el("current-item-text").value.trim();
  if (!raw) return;
  try {
    const resp = await fetch("/api/character/parse-item", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw_text: raw }),
    });
    const data = await resp.json();
    if (!resp.ok) { alert(data.error || "Couldn't parse that item text."); return; }
    state.craft.currentItemStats = data.numeric_stats;
  } catch (e) { /* non-fatal */ }
});

loadClasses();
