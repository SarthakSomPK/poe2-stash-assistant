const state = {
  recommendations: [],
  targets: {}, // slot -> {tiers: {tier: [{id, text}]}} from /api/targets
  summary: null,
  rates: { chaos_per_divine: null, chaos_per_exalted: null },
  currencyPref: "auto",
  craft: {
    // The item itself lives in the store (static/store.js), loaded lazily by craftStore():
    // actual + simulated state, undo/redo/reset, spent/unpriced, history and notes all live there.
    // Only UI concerns that aren't part of the item stay here.
    character: null,
    currentLeague: null,
    engineInfo: null,
    mode: "guided",
    targets: {}, // action id -> { modId, text }, for "Aim for a specific mod"
  },
};

const el = (id) => document.getElementById(id);

// ---------------------------------------------------------------------
// Currency formatting -- the one place every displayed value runs through,
// so the global selector affects stash values, crafting costs and the
// budget tracker consistently.
// ---------------------------------------------------------------------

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
    const options = Object.keys(classes).map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
    select.innerHTML = '<option value="">(none / generic)</option>' + options;
    el("sr-class").innerHTML = '<option value="">(none)</option>' + options;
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

// ---- Crafting engine: POE2_HTC in a Web Worker (static/engine/, built from engine/) ----
// app.js is a classic script, so the ES-module client is loaded with a dynamic import.

let enginePromise = null;
function craftEngine() {
  if (!enginePromise) {
    enginePromise = import("/engine/client.js").then(async (m) => {
      const client = m.createEngineClient();
      state.craft.engineInfo = await client.init();
      showEngineInfo();
      return client;
    });
    enginePromise.catch(() => { enginePromise = null; });
  }
  return enginePromise;
}

function showEngineInfo() {
  const i = state.craft.engineInfo;
  if (!i) return;
  el("engine-info").textContent = `Odds from POE2_HTC, patch ${i.patch}. Costs in exalted orbs from its price sheet`
    + `${i.pricesUpdated ? ` dated ${i.pricesUpdated}` : ""}${i.pricesLeague ? ` (${i.pricesLeague})` : ""}`
    + `${i.pricesEstimated ? "; the sheet marks its prices as estimates" : ""}.`;
}

// ---- Item store: actual + simulated state, undo/redo/reset, persistence (static/store.js) ----
// Like the engine client, this is an ES module loaded on demand. One store holds both the actual
// item and the simulation; the inspector, tree, budget and history below only ever read from it,
// and every edit goes through the store so it can be undone, redone or reset.

let storeModule = null;
let storeInstance = null;
let storeReady = null;

function craftStore() {
  if (!storeReady) {
    storeReady = import("/store.js").then((m) => {
      storeModule = m;
      storeInstance = m.createStore({ storage: window.localStorage });
      storeInstance.subscribe(onStoreChange);
      return m;
    });
  }
  return storeReady;
}

// Every store change re-renders the panels that read from it. Render functions are declared
// below; they guard on storeInstance so an early call is harmless.
function onStoreChange() {
  updateBudgetDisplay();
  renderHistory();
  renderInspector();
  renderTree();
}

// Hydrate from localStorage at load and paint whatever a previous session left behind.
async function initCraftStore() {
  try {
    await craftStore();
    onStoreChange();
  } catch (e) { /* the store won't load: panels keep their empty states */ }
}

const fmtEx = (n) => `${n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1) : n.toFixed(2)} ex`;
const costText = (cost) => (cost && cost.priced ? fmtEx(cost.amount) : "price unknown");
const fmtPct = (p) => (p >= 0.1 ? `${(p * 100).toFixed(1)}%` : p >= 0.001 ? `${(p * 100).toFixed(2)}%` : p > 0 ? "<0.1%" : "0%");
const capitalise = (s) => s.charAt(0).toUpperCase() + s.slice(1);

let baseTypeSearchTimer = null;
el("base-type-search").addEventListener("input", () => {
  clearTimeout(baseTypeSearchTimer);
  baseTypeSearchTimer = setTimeout(async () => {
    const q = el("base-type-search").value.trim();
    if (q.length < 2) return;
    try {
      const hits = await (await craftEngine()).searchBases(q);
      el("base-type-list").innerHTML = hits.map((h) => `<option value="${escapeHtml(h.name)}">`).join("");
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

const costInput = (id, key) => {
  const input = el(id);
  input.addEventListener("input", () => {
    state.craft[key] = input.value === "" ? null : Number(input.value) || null;
    renderTree();
  });
};
costInput("craft-base-cost", "baseCost");
costInput("craft-item-value", "itemValue");

el("start-session-btn").addEventListener("click", startCraftingSession);

async function startCraftingSession() {
  const className = el("char-class").value;
  const ascendancy = el("char-ascendancy").value;
  state.craft.character = className ? { class_name: className, ascendancy: ascendancy || null } : null;

  let engine;
  try { engine = await craftEngine(); } catch (err) { alert("The crafting engine didn't load: " + err.message); return; }

  const pasted = el("craft-paste").value.trim();
  if (pasted) { await loadParsed(await engine.parseItem(pasted)); return; }

  const baseType = el("base-type-search").value.trim();
  if (!baseType) { alert("Pick a base type first (start typing in the Base type field), or paste an item."); return; }
  const hit = (await engine.searchBases(baseType, 500)).find((h) => h.name.toLowerCase() === baseType.toLowerCase());
  if (!hit) { alert(`"${baseType}" isn't a base the crafting engine knows. Pick one from the list as you type.`); return; }
  const item = {
    baseId: hit.id, level: parseInt(el("craft-ilvl").value, 10) || 1,
    rarity: el("craft-rarity").value.toLowerCase(), prefixes: [], suffixes: [],
  };
  const errors = await engine.validate(item);
  if (errors.length) { alert(errors.join("\n")); return; }
  await resetCraft(item, hit.name, []);
}

async function openItemInWorkstation(item) {
  el("modal-root").innerHTML = "";
  document.querySelector('.tab-btn[data-tab="craft-tab"]').click();
  el("base-type-search").value = item.base_type || item.type_line;
  el("craft-ilvl").value = item.ilvl;
  try {
    await loadParsed(await (await craftEngine()).parseItem(item));
  } catch (err) {
    alert("Couldn't bring that item into the workstation: " + err.message);
  }
}

async function loadParsed(res) {
  if (!res.state) {
    alert([...res.problems, ...res.notes].join("\n") || "Couldn't read that item.");
    return;
  }
  const notes = [
    ...res.problems, ...res.notes,
    ...res.unmatched.map((u) => `Not matched: "${u.text}". ${u.reason}${u.candidates && u.candidates.length ? ` It could be: ${u.candidates.join("; ")}.` : ""}`),
  ];
  await resetCraft(res.state, res.baseName, notes);
}

async function resetCraft(item, baseName, notes) {
  await craftStore();
  state.craft.targets = {};
  flowOpen.clear();
  flowAll.clear();
  // SET_ACTUAL clones the item into both slots and clears the undo stacks; the subscription
  // re-renders the panels.
  storeInstance.dispatch({ type: "SET_ACTUAL", actual: item, baseName, notes });
}

function updateBudgetDisplay() {
  if (!storeInstance) return;
  const s = storeInstance.state;
  el("budget-amount").textContent = fmtEx(s.spentEx) + (s.unpriced ? ` + ${s.unpriced} unpriced` : "");
}

function stateTags(v) {
  const n = v.prefixes.length + v.suffixes.length;
  return [
    capitalise(v.rarity),
    `Item level ${v.level}`,
    `${n} ${n === 1 ? "mod" : "mods"}`,
    `${v.openPrefixes} prefix ${v.openPrefixes === 1 ? "slot" : "slots"} open`,
    `${v.openSuffixes} suffix ${v.openSuffixes === 1 ? "slot" : "slots"} open`,
    ...(v.corrupted ? ["Corrupted"] : []),
  ].map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join("");
}

// ---- Next-step flow: current item -> each action -> its outcomes ----

const flowOpen = new Map(); // action id -> open?
const flowAll = new Set(); // action ids showing every outcome in guided mode
let renderId = 0; // guards against a stale render overwriting a newer one
let solveRun = null; // the in-flight markov solve, if any
const solveCache = new Map(); // JSON item state -> markov result (bounded below)
let flowResults = new Map(); // action id -> { row, res } from the last render
const GUIDED_OUTCOMES = 12;

const tierRange = (o) => {
  if (!o.tiers || !o.tiers.length) return "";
  const best = o.tiers[0].display;
  const worst = o.tiers[o.tiers.length - 1].display;
  return best === worst ? `Tier ${best}` : `Tiers ${best} to ${worst}`;
};

function outcomeDesc(o, advanced) {
  if (!o.tiers || !o.tiers.length) return "";
  if (!advanced) return tierRange(o);
  return o.tiers.map((t) => `T${t.display} ${t.values}${t.probability != null && o.kind === "exclusive" ? ` ${fmtPct(t.probability)}` : ""}`).join(" · ");
}

function outcomeClass(o, targeted) {
  if (targeted) return "outcome-ideal";
  if (o.remove && !o.add) return "outcome-removed";
  return "outcome-other";
}

async function renderTree() {
  const canvas = el("tree-canvas");
  await craftStore();
  const item = storeInstance.state.simulated;
  if (!item) {
    canvas.innerHTML = '<div class="empty-state"><p class="empty-title">No crafting session yet</p><p>Choose a base type and press Start crafting to see your options and their odds.</p></div>';
    return;
  }
  canvas.innerHTML = '<div class="empty-state" role="status"><div class="spinner"></div><p>Working out the odds</p></div>';

  let view; let rows; let results;
  try {
    const engine = await craftEngine();
    [view, rows] = await Promise.all([engine.describe(item), engine.actions(item)]);
    results = await Promise.all(rows.map((r) => {
      if (!r.available) return null;
      const t = state.craft.targets[r.id];
      return engine.outcomes(item, r.id, t ? [t.modId] : undefined);
    }));
  } catch (err) {
    canvas.innerHTML = `<div class="empty-state"><p class="empty-title">The crafting engine failed</p><p>${escapeHtml(err.message)}</p></div>`;
    return;
  }
  flowResults = new Map(rows.map((r, i) => [r.id, { row: r, res: results[i] }]));
  const advanced = state.craft.mode === "advanced";

  const pending = state.craft.pendingConfirm;
  state.craft.pendingConfirm = null;

  // The player's aim-for targets, as the engine's target input expects them.
  const targetMods = [...new Set(Object.values(state.craft.targets).map((t) => t.modId))].map(
    (modId) => ({ modId, tierDisplay: 1 }),
  );

  // True expected cost from the engine's MDP (markov), capped so a slow solve
  // never blocks the panel: on timeout the odds still render, cost unknown.
  let markov = null;
  try {
    const stateKey = JSON.stringify(storeInstance.state.simulated);
    if (solveCache.has(stateKey)) markov = solveCache.get(stateKey);
    else {
      const engine = await craftEngine();
      solveRun?.cancel();
      const giveUp = new Promise((res) => setTimeout(res, 8000, null));
      solveRun = engine.solve({ req: { kind: "item", item: entryForSolve(storeInstance.state.simulated), targets: targetMods } });
      const solved = await Promise.race([solveRun.result.then((r) => r || null), giveUp]);
      if (solved === null) solveRun.cancel();
      else { markov = (solved && solved.markov) || null; solveRun = null; }
      solveCache.set(stateKey, markov);
      if (solveCache.size > 8) solveCache.clear();
    }
  } catch (e) { markov = null; solveRun = null; }

  const myId = ++renderId;
  let treeData = null;
  let adviceList = [];
  try {
    const body = {
      state: storeInstance.state.simulated,
      actions: rows,
      outcomes: results,
      solveResult: markov ? { markov } : {},
      targets: targetMods.map((t) => t.modId),
      base_cost: state.craft.baseCost,
      item_value: state.craft.itemValue,
    };
    if (pending) body.last_outcome = pending.outcome;
    const resp = await fetch(pending ? "/api/crafting/confirm" : "/api/crafting/decision-tree", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (myId !== renderId) return;
    if (!resp.ok) throw new Error(`server responded ${resp.status}`);
    const data = await resp.json();
    if (myId !== renderId) return;
    treeData = data.tree;
    adviceList = data.advice || [];
  } catch (e) { /* non-fatal: odds still render, expected cost shows unknown */ }

  const modLine = (m, side) => `<li>${escapeHtml(m.text)} <span class="meta">${side}, tier ${m.tier}${m.fractured ? ", fractured" : ""}${m.desecrated ? ", desecrated" : ""}</span></li>`;
  const currentHtml = `
    <div class="flow-current">
      <div>
        <div class="flow-here">You are here</div>
        <div class="flow-current-name">${escapeHtml(storeInstance.state.baseName || view.baseGroup)}</div>
      </div>
      <div class="tags">${stateTags(view)}</div>
    </div>
    ${view.prefixes.length + view.suffixes.length ? `<ul class="flow-mods">${view.prefixes.map((m) => modLine(m, "prefix")).join("")}${view.suffixes.map((m) => modLine(m, "suffix")).join("")}</ul>` : ""}`;

  const available = rows.filter((r) => r.available);
  const unavailable = rows.filter((r) => !r.available);

  const rowHtml = (r) => {
    const { res } = flowResults.get(r.id);
    const target = state.craft.targets[r.id];
    const isOpen = flowOpen.get(r.id) === true;
    const bodyId = `flow-body-${r.id}`;
    const canTarget = r.kind === "add" || r.kind === "chaos" || r.kind === "alchemy";
    const exclusive = res.available && res.kind === "exclusive";

    const oddsHtml = exclusive
      ? `<div class="odds" role="img" aria-label="${escapeHtml(res.outcomes.slice(0, 20).map((o) => `${o.label} ${fmtPct(o.probability)}`).join(", "))}">
          ${res.outcomes.map((o) => `<span class="odds-seg ${outcomeClass(o, !!target)}" style="flex-grow:${o.probability}" title="${escapeHtml(o.label)}: ${fmtPct(o.probability)}"></span>`).join("")}
          ${target && res.total < 1 ? `<span class="odds-seg outcome-filler" style="flex-grow:${1 - res.total}" title="Something else: ${fmtPct(1 - res.total)}"></span>` : ""}
        </div>`
      : res.available ? "" : `<div class="odds-missing">${escapeHtml(res.reason)}</div>`;

    const shown = advanced || flowAll.has(r.id) ? res.outcomes : res.outcomes.slice(0, GUIDED_OUTCOMES);
    const outcomesHtml = shown.map((o, i) => {
      const clickable = !!(o.add || o.remove);
      const pct = o.kind === "choice" ? "Your pick" : fmtPct(o.probability);
      const inner = `
        <span class="outcome-pct">${pct}</span>
        <span class="outcome-label">${escapeHtml(o.label)}</span>
        <span class="outcome-desc">${escapeHtml(outcomeDesc(o, advanced))}${o.kind === "marginal" ? " (chance it's among the 4)" : ""}</span>
        ${clickable ? '<span class="outcome-cta">I got this</span>' : ""}`;
      return clickable
        ? `<button type="button" class="outcome ${outcomeClass(o, !!target)}" data-outcome-action="${escapeHtml(r.id)}" data-outcome-idx="${i}">${inner}</button>`
        : `<div class="outcome ${outcomeClass(o, !!target)}">${inner}</div>`;
    }).join("");
    const more = res.available && shown.length < res.outcomes.length
      ? `<button type="button" class="btn btn--small" data-show-all="${escapeHtml(r.id)}">Show all ${res.outcomes.length} outcomes</button>` : "";

    const headline = target && res.available && res.kind === "exclusive"
      ? `Chance of ${escapeHtml(target.text)}: <b>${fmtPct(res.total)}</b>.`
      : target ? `Aiming for ${escapeHtml(target.text)}.` : (res.note ? escapeHtml(res.note) : "Every outcome, with the engine's odds.");

    return `
      <section class="flow-action${isOpen ? " is-open" : ""}" data-action="${escapeHtml(r.id)}">
        <button type="button" class="flow-head" aria-expanded="${isOpen}" aria-controls="${bodyId}">
          <span class="flow-name">${escapeHtml(r.label)}</span>
          <span class="flow-cost">Costs <b>${escapeHtml(costText(r.cost))}</b></span>
          <span class="chevron" aria-hidden="true"></span>
        </button>
        ${oddsHtml}
        <div class="flow-body" id="${bodyId}">
          <div class="flow-target">
            <span>${headline}</span>
            ${canTarget ? `<button type="button" class="btn btn--small" data-target-action="${escapeHtml(r.id)}">${target ? "Change target mod" : "Aim for a specific mod"}</button>` : ""}
          </div>
          <div class="outcomes">${outcomesHtml}</div>
          ${more}
        </div>
      </section>`;
  };

  const boundLabel = (b) => ({ exact: "exact", upper: "upper bound", lower: "lower bound" }[b] || b);
  const expectedCostLine = (tree) => {
    if (!tree) return '<span class="meta">unknown</span>';
    const cost = tree.root_expected_cost;
    const bound = tree.root_bound ? ` <span class="meta">(${boundLabel(tree.root_bound)})</span>` : "";
    return cost != null && Number.isFinite(cost) ? `<b>${fmtEx(cost)}</b>${bound}` : `<span class="meta">unknown</span>${bound}`;
  };
  const adviceKindClass = (k) => ({ stop: "red", recover: "orange", restart: "gold", continue: "green" }[k] || "blue");

  const adviceHtml = available.length && adviceList.length ? `
    <div class="flow-advice" role="region" aria-label="Crafting advice">
      ${adviceList.map((a) => `<div class="verdict ${adviceKindClass(a.kind)}">
        <div class="verdict-title">${capitalise(a.kind)}</div>
        <div class="what-why">${escapeHtml(a.reason)}</div>
      </div>`).join("")}
    </div>` : "";

  const unavailableHtml = unavailable.length ? `
    <details class="flow-unavailable"${advanced ? " open" : ""}>
      <summary>${unavailable.length} ${unavailable.length === 1 ? "action isn't" : "actions aren't"} available on this item</summary>
      <ul>${unavailable.map((r) => `<li><b>${escapeHtml(r.label)}</b>: ${escapeHtml(r.reason)}</li>`).join("")}</ul>
    </details>` : "";

  const doneHtml = available.length ? "" : `
    <div class="verdict green flow-done">
      <div class="verdict-title">Nothing more to do here</div>
      <div class="what-why">No supported currency can change this item now. The reasons are listed below.</div>
    </div>`;

  el("tree-canvas").innerHTML = currentHtml + doneHtml + `<div class="flow-actions">${available.map(rowHtml).join("")}</div>` + unavailableHtml;
  el("advisor-banner").innerHTML = adviceHtml;
  el("expected-cost").innerHTML = available.length
    ? `<div class="expected-cost">Expected cost to finish ${expectedCostLine(treeData)}</div>`
    : "";

  renderModDbResults();

  canvas.querySelectorAll(".flow-head").forEach((head) => {
    head.addEventListener("click", () => {
      const row = head.closest(".flow-action");
      const open = !row.classList.contains("is-open");
      row.classList.toggle("is-open", open);
      head.setAttribute("aria-expanded", String(open));
      flowOpen.set(row.dataset.action, open);
    });
  });
  canvas.querySelectorAll("button[data-outcome-action]").forEach((btn) => {
    btn.addEventListener("click", () => recordOutcome(btn.dataset.outcomeAction, parseInt(btn.dataset.outcomeIdx, 10)));
  });
  canvas.querySelectorAll("button[data-target-action]").forEach((btn) => {
    btn.addEventListener("click", () => openTargetPickerModal(btn.dataset.targetAction));
  });
  canvas.querySelectorAll("button[data-show-all]").forEach((btn) => {
    btn.addEventListener("click", () => { flowAll.add(btn.dataset.showAll); renderTree(); });
  });
}

async function renderModDbResults() {
  const q = el("mod-db-search").value.trim();
  const out = el("mod-db-results");
  if (!q) { out.innerHTML = ""; return; }
  try {
    const res = await (await craftEngine()).eligibleMods(storeInstance.state.simulated, {});
    const hits = res.mods
      .filter((m) => !m.blocked && m.text.toLowerCase().includes(q.toLowerCase()))
      .slice(0, 20);
    if (hits.length) {
      out.innerHTML = hits.map((m) => `
        <div class="mod-db-result">
          <span class="mod-db-text">${escapeHtml(m.text)}</span>
          <span class="mod-db-meta">tier ${m.tier}${m.fractured ? ", fractured" : ""}${m.desecrated ? ", desecrated" : ""}</span>
        </div>`).join("");
    } else {
      out.innerHTML = `<p class="mod-db-empty">No mods match “${escapeHtml(q)}”.</p>`;
    }
  } catch (e) {
    out.innerHTML = `<p class="mod-db-empty">Mod database unavailable.</p>`;
  }
}

// Pan / zoom on the tree viewport. The viewport element outlives each
// render (only tree-canvas is redrawn), so bind once.
(function bindTreePanZoom() {
  const viewport = el("tree-viewport");
  const surface = el("tree-surface");
  let panX = 0, panY = 0, scale = 1;

  function applyTransform() {
    surface.style.transform = `translate(${panX}px,${panY}px) scale(${scale})`;
  }

  let dragging = false, startX = 0, startY = 0, panStartX = 0, panStartY = 0;

  viewport.addEventListener("mousedown", (e) => {
    if (e.button !== 0 || e.target.closest("button, input, a")) return;
    dragging = true;
    startX = e.clientX;
    startY = e.clientY;
    panStartX = panX;
    panStartY = panY;
    viewport.style.cursor = "grabbing";
  });
  window.addEventListener("mousemove", (e) => {
    if (!dragging) return;
    panX = panStartX + (e.clientX - startX);
    panY = panStartY + (e.clientY - startY);
    applyTransform();
  });
  window.addEventListener("mouseup", () => {
    dragging = false;
    viewport.style.cursor = "";
  });
  viewport.addEventListener("wheel", (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    const rect = viewport.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const delta = -Math.sign(e.deltaY) * 0.1;
    const newScale = Math.min(2, Math.max(0.5, scale + delta));
    if (newScale === scale) return;
    panX = mx - (mx - panX) * (newScale / scale);
    panY = my - (my - panY) * (newScale / scale);
    scale = newScale;
    applyTransform();
  }, { passive: false });
  viewport.addEventListener("keydown", (e) => {
    const step = 20 / scale;
    if (e.key === "ArrowLeft") panX -= step;
    else if (e.key === "ArrowRight") panX += step;
    else if (e.key === "ArrowUp") panY -= step;
    else if (e.key === "ArrowDown") panY += step;
    else if (e.key === "0") { panX = 0; panY = 0; scale = 1; }
    else return;
    e.preventDefault();
    applyTransform();
  });

  el("tree-zoom-in").addEventListener("click", () => { scale = Math.min(2, scale + 0.25); applyTransform(); });
  el("tree-zoom-out").addEventListener("click", () => { scale = Math.max(0.5, scale - 0.25); applyTransform(); });
  el("tree-zoom-reset").addEventListener("click", () => { panX = 0; panY = 0; scale = 1; applyTransform(); });

  el("mod-db-search").addEventListener("input", renderModDbResults);
})();

// Engine item input for the markov solver: mods as it expects them, with
// tierDisplay 1-based from best (fractured/desecrated flags carried over).
function entryForSolve(item) {
  const mod = (m) => ({
    modId: m.modId,
    tierDisplay: m.tierDisplay ?? m.tier ?? 1,
    ...(m.fractured ? { fractured: true } : {}),
    ...(m.desecrated ? { desecrated: true } : {}),
  });
  return {
    baseId: item.baseId, level: item.level, rarity: item.rarity,
    prefixes: (item.prefixes || []).map(mod),
    suffixes: (item.suffixes || []).map(mod),
  };
}

async function openTargetPickerModal(actionId) {
  const { row } = flowResults.get(actionId);
  let mods = [];
  try {
    const res = await (await craftEngine()).eligibleMods(storeInstance.state.simulated, row.kind === "add" ? { action: actionId } : {});
    mods = res.mods.filter((m) => !m.blocked);
  } catch (e) { /* the picker just shows no options */ }

  openModal(`<h2 id="modal-title">Aim for a specific mod with ${escapeHtml(row.label)}</h2>`, `
      <p class="what-why">Pick the mod you want. The odds will show your chance of hitting it, out of the ${mods.length} ${mods.length === 1 ? "mod" : "mods"} this base can roll.</p>
      <div class="field">
        <label for="target-input">Mod</label>
        <input class="input" type="text" id="target-input" list="target-list" placeholder="For example: to maximum Life">
        <datalist id="target-list">${mods.map((m) => `<option value="${escapeHtml(m.text)}">`).join("")}</datalist>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn--primary" id="target-confirm">Aim for this mod</button>
        <button type="button" class="btn" id="target-clear">Clear target</button>
      </div>
    `);
  el("target-clear").addEventListener("click", () => { delete state.craft.targets[actionId]; closeModal(); renderTree(); });
  el("target-confirm").addEventListener("click", () => {
    const text = el("target-input").value.trim().toLowerCase();
    const match = mods.find((m) => m.text.toLowerCase() === text) || (text && mods.find((m) => m.text.toLowerCase().includes(text)));
    closeModal();
    if (!match) { alert("Couldn't find a mod matching that text. Pick one from the list."); return; }
    state.craft.targets[actionId] = { modId: match.id, text: match.text };
    flowOpen.set(actionId, true);
    renderTree();
  });
}

const tierOption = (t, withPct) => `T${t.display} ${t.tierName}${t.values ? `: ${t.values}` : ""}${withPct && t.probability != null ? ` (${fmtPct(t.probability)})` : ""}`;

function recordOutcome(actionId, idx) {
  const { row, res } = flowResults.get(actionId);
  const o = res.outcomes[idx];
  if (res.kind === "marginal") { openAlchemyModal(row, res, o); return; }
  // Remember the confirmed outcome so the next tree render asks the server to
  // re-apply stop/recover/restart advice from the real resulting item.
  const take = (applyChosen) => { state.craft.pendingConfirm = { outcome: o }; applyChosen(); };
  if (!o.add) { take(() => applyStep(row, { remove: o.remove.modId })); return; }
  const chosen = (t) => ({ add: { modId: o.add.modId, tierName: t.tierName }, ...(o.remove ? { remove: o.remove.modId } : {}) });
  if (o.tiers.length === 1) { take(() => applyStep(row, chosen(o.tiers[0]))); return; }

  openModal(`<h2 id="modal-title">Which tier did you get?</h2>`, `
      <p class="what-why">You used <b>${escapeHtml(row.label)}</b> and got <b>${escapeHtml(o.label)}</b>. Pick the tier on the item (Ctrl+Alt+C in game shows it).</p>
      <div class="field">
        <label for="tier-select">Tier</label>
        <select class="input" id="tier-select">${o.tiers.map((t, i) => `<option value="${i}">${escapeHtml(tierOption(t, o.kind === "exclusive"))}</option>`).join("")}</select>
      </div>
      <div class="modal-actions"><button type="button" class="btn btn--primary" id="tier-confirm">Record this</button></div>
    `);
  el("tier-confirm").addEventListener("click", () => {
    const t = o.tiers[parseInt(el("tier-select").value, 10)];
    closeModal();
    applyStep(row, chosen(t));
  });
}

function openAlchemyModal(row, res, first) {
  const options = res.outcomes.filter((o) => o.add).flatMap((o) => o.tiers.map((t) => ({
    value: `${o.add.modId}|${t.tierName}`, label: `${o.add.text}, ${tierOption(t, false)}`, modId: o.add.modId,
  })));
  const select = (i) => `
      <div class="field">
        <label for="alch-${i}">Modifier ${i + 1}</label>
        <select class="input" id="alch-${i}"><option value="">Choose</option>${options.map((op) => `<option value="${escapeHtml(op.value)}"${i === 0 && op.modId === first.add.modId && op === options.find((x) => x.modId === first.add.modId) ? " selected" : ""}>${escapeHtml(op.label)}</option>`).join("")}</select>
      </div>`;
  openModal(`<h2 id="modal-title">Which 4 modifiers did you get?</h2>`, `
      <p class="what-why">An Orb of Alchemy adds 4 modifiers. Record all 4 with their tiers so the next odds start from your real item.</p>
      ${[0, 1, 2, 3].map(select).join("")}
      <div class="modal-actions"><button type="button" class="btn btn--primary" id="alch-confirm">Record these</button></div>
    `);
  el("alch-confirm").addEventListener("click", () => {
    const adds = [0, 1, 2, 3].map((i) => el(`alch-${i}`).value).filter(Boolean).map((v) => {
      const [modId, tierName] = v.split("|");
      return { modId, tierName };
    });
    closeModal();
    state.craft.pendingConfirm = { outcome: {} }; // alchemy adds mods, never removes one
    applyStep(row, { adds });
  });
}

async function applyStep(row, chosen) {
  await craftStore();
  let res;
  try {
    // The engine's apply runs the deep validator on both the current and the resulting state,
    // so a step the engine can't prove legal never reaches the store.
    res = await (await craftEngine()).apply(storeInstance.state.simulated, row.id, chosen);
  } catch (err) { alert("The crafting engine failed: " + err.message); return; }
  if (!res.ok) { alert(res.error); return; }
  storeInstance.dispatch({
    type: "APPLY",
    state: res.state,
    cost: res.cost,
    label: row.label,
    summary: res.summary,
    probability: res.probability,
  });
}

function renderHistory() {
  if (!storeInstance) return;
  const s = storeInstance.state;
  el("history-list").innerHTML = (s.notes || []).map((n) => `<div class="step">${escapeHtml(n)}</div>`).join("")
    + (s.history || []).map((h) => `
    <div class="step"><b>${escapeHtml(h.label)}</b>: ${escapeHtml(h.summary)} &mdash; ${escapeHtml(costText(h.cost))} <span class="meta">(${fmtPct(h.probability)} chance)</span></div>
  `).join("");
}

// ---- Inspector: the current simulated item, with undo / redo / reset over the simulation ----

async function renderInspector() {
  if (!storeInstance) return;
  const s = storeInstance.state;
  const stateEl = el("inspector-state");
  const errorEl = el("inspector-error");

  errorEl.hidden = !s.lastError;
  errorEl.textContent = s.lastError || "";

  el("undo-btn").disabled = !storeModule.hasUndo(s);
  el("redo-btn").disabled = !storeModule.hasRedo(s);
  el("reset-btn").disabled = !s.actual;

  if (!s.simulated) {
    stateEl.innerHTML = '<div class="empty-state"><p class="empty-title">No item yet</p><p>Start a crafting session, or paste an item, and it will show up here.</p></div>';
    return;
  }

  let view;
  try {
    view = await (await craftEngine()).describe(s.simulated);
  } catch (e) {
    stateEl.innerHTML = `<div class="empty-state"><p class="empty-title">The crafting engine failed</p><p>${escapeHtml(e.message)}</p></div>`;
    return;
  }
  const modLine = (m, side) => `<li>${escapeHtml(m.text)} <span class="meta">${side}, tier ${m.tier}${m.fractured ? ", fractured" : ""}${m.desecrated ? ", desecrated" : ""}</span></li>`;
  const mods = view.prefixes.map((m) => modLine(m, "prefix")).concat(view.suffixes.map((m) => modLine(m, "suffix"))).join("");
  stateEl.innerHTML = `
    <div class="inspector-name rarity-${escapeHtml(capitalise(view.rarity))}">${escapeHtml(s.baseName || view.baseGroup)}</div>
    <div class="tags">${stateTags(view)}</div>
    ${mods ? `<ul class="flow-mods inspector-mods">${mods}</ul>` : '<div class="inspector-empty-mods">No modifiers yet.</div>'}
  `;
}

// Undo / redo / reset act on the simulation only; the actual item is never touched.
el("undo-btn").addEventListener("click", () => storeInstance && storeInstance.dispatch({ type: "UNDO" }));
el("redo-btn").addEventListener("click", () => storeInstance && storeInstance.dispatch({ type: "REDO" }));
el("reset-btn").addEventListener("click", () => storeInstance && storeInstance.dispatch({ type: "RESET" }));

// Ctrl/Cmd+Z undoes, Ctrl/Cmd+Y or Ctrl/Cmd+Shift+Z redoes, while the crafting tab is open and
// the focus isn't in a text field (so typing isn't hijacked).
document.addEventListener("keydown", (e) => {
  if (!storeInstance || !el("craft-tab").classList.contains("active")) return;
  const tag = (e.target && e.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (!(e.ctrlKey || e.metaKey)) return;
  const key = (e.key || "").toLowerCase();
  if (key === "z" && !e.shiftKey) { e.preventDefault(); storeInstance.dispatch({ type: "UNDO" }); }
  else if (key === "y" || (key === "z" && e.shiftKey)) { e.preventDefault(); storeInstance.dispatch({ type: "REDO" }); }
});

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
initCraftStore();

// =======================================================================
// Targets: per-slot tiered target mods, stash recommendations, craft vs buy
// =======================================================================

const SLOTS = ["Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring", "Belt", "Shield", "Weapon"];
const TIERS = ["Mandatory", "High Priority", "Desirable", "Alternative", "Unwanted"];

async function loadTargets() {
  try {
    const resp = await fetch("/api/targets");
    if (resp.ok) state.targets = await resp.json();
  } catch (e) { /* non-fatal -- target editor starts empty */ }
  renderTargetEditor();
}

// Returns the live tiers object: callers add to it, so an unsaved slot needs a real entry.
function slotTargets(slot) {
  const entry = state.targets[slot] || (state.targets[slot] = {});
  return entry.tiers || (entry.tiers = {});
}

function saveSlot(slot) {
  return fetch(`/api/targets/${encodeURIComponent(slot)}`, {
    method: "PUT",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({tiers: slotTargets(slot)}),
  }).then((r) => r.ok || r.json().then((e) => { throw new Error(e.error || "Save failed"); }));
}

function renderTargetEditor() {
  const container = el("te-target-slots");
  const slotSelect = el("te-slot");
  slotSelect.innerHTML = SLOTS.map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
  container.innerHTML = "";
  for (const slot of SLOTS) {
    const tiers = slotTargets(slot);
    let html = `<h3 class="card-subtitle">${escapeHtml(slot)}</h3>`;
    for (const tier of TIERS) {
      const mods = tiers[tier] || [];
      const chips = mods.map((m) => {
        const key = m.id || m.text;
        return `<span class="target-mod-chip">${escapeHtml(m.text)}`
          + `<button type="button" class="target-mod-remove" data-slot="${escapeHtml(slot)}" data-tier="${escapeHtml(tier)}" data-key="${escapeHtml(key)}">&times;</button></span>`;
      }).join("");
      html += `
        <div class="target-tier">
          <div class="target-tier-head"><span class="target-tier-label">${escapeHtml(tier)}</span></div>
          <div class="target-tier-mods">${chips}</div>
          <div class="field field--inline" style="margin-top:6px">
            <input class="input" type="text" placeholder="Add a mod..." data-slot="${escapeHtml(slot)}" data-tier="${escapeHtml(tier)}">
            <button type="button" class="btn btn--ghost target-mod-add" data-slot="${escapeHtml(slot)}" data-tier="${escapeHtml(tier)}">Add</button>
          </div>
        </div>`;
    }
    container.insertAdjacentHTML("beforeend", html);
  }
}

el("te-target-slots").addEventListener("click", async (e) => {
  const remove = e.target.closest(".target-mod-remove");
  if (remove) {
    const slot = remove.dataset.slot; const tier = remove.dataset.tier; const key = remove.dataset.key;
    const mods = (slotTargets(slot)[tier] || []).filter((m) => (m.id || m.text) !== key);
    slotTargets(slot)[tier] = mods;
    try { await saveSlot(slot); renderTargetEditor(); } catch (err) { showError(err); }
    return;
  }
  const add = e.target.closest(".target-mod-add");
  if (add) {
    const slot = add.dataset.slot; const tier = add.dataset.tier;
    const input = add.closest(".field").querySelector("input");
    const text = input.value.trim();
    if (!text) return;
    (slotTargets(slot)[tier] = slotTargets(slot)[tier] || []).push({id: "", text});
    input.value = "";
    try { await saveSlot(slot); renderTargetEditor(); } catch (err) { showError(err); }
  }
});

el("te-show-eligible").addEventListener("click", async () => {
  const slot = el("te-slot").value;
  const base = el("te-base").value.trim();
  const ilvl = parseInt(el("te-ilvl").value) || 82;
  if (!base) { alert("Enter a base type first."); return; }
  const list = el("te-eligible-items");
  list.textContent = "Loading eligible mods from the engine...";
  el("te-eligible-list").hidden = false;
  try {
    const eng = await craftEngine();
    const bases = await eng.searchBases(base, 5);
    if (!bases.length) { list.textContent = "No matching base type."; return; }
    const st = await eng.whiteState(bases[0].id, ilvl);
    const res = await eng.eligibleMods(st, {});
    list.innerHTML = res.mods.map((m) => `
      <div class="eligible-mod">
        <span class="eligible-mod-text">${escapeHtml(m.text)}</span>
        <button type="button" class="btn btn--ghost te-add-eligible"
          data-slot="${escapeHtml(slot)}" data-text="${escapeHtml(m.text)}">Add to Desirable</button>
      </div>`).join("");
  } catch (err) {
    list.textContent = "Engine unavailable: " + err;
  }
});

el("te-eligible-items").addEventListener("click", async (e) => {
  const btn = e.target.closest(".te-add-eligible");
  if (!btn) return;
  const slot = btn.dataset.slot; const text = btn.dataset.text;
  if (!(slotTargets(slot)["Desirable"] = slotTargets(slot)["Desirable"] || []).some((m) => m.text === text)) {
    slotTargets(slot)["Desirable"].push({id: "", text});
  }
  try { await saveSlot(slot); renderTargetEditor(); } catch (err) { showError(err); }
});

el("te-derive-from-build").addEventListener("click", async () => {
  try {
    const resp = await fetch("/api/builds/library");
    if (!resp.ok) throw new Error("Couldn't load your build library.");
    const data = await resp.json();
    const build = (data.builds || [])[0]?.build;
    if (!build || !build.items) { alert("No imported build with items found."); return; }
    for (const item of build.items) {
      if (!item.slot || !item.explicits || !SLOTS.includes(item.slot)) continue;
      const tier = "Desirable";
      slotTargets(item.slot)[tier] = slotTargets(item.slot)[tier] || [];
      for (const text of item.explicits) {
        if (!slotTargets(item.slot)[tier].some((m) => m.text === text)) {
          slotTargets(item.slot)[tier].push({id: "", text});
        }
      }
    }
    for (const slot of SLOTS) await saveSlot(slot);
    renderTargetEditor();
  } catch (err) { showError(err); }
});

// ---- stash recommendations ----
el("sr-score").addEventListener("click", async () => {
  const className = el("sr-class").value;
  const ascendancy = el("sr-ascendancy").value || null;
  if (!state.recommendations || !state.recommendations.length) {
    el("sr-hint").hidden = false; return;
  }
  const items = state.recommendations.map((r) => r.item);
  try {
    const resp = await fetch("/api/stash-recommendations", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({items, class: className, ascendancy}),
    });
    const data = await resp.json();
    renderStashRecommendations(data.recommendations || []);
  } catch (err) { showError("Couldn't score stash items: " + err); }
});

function renderStashRecommendations(recs) {
  const list = el("sr-list");
  if (!recs.length) {
    list.innerHTML = '<div class="empty-state"><p class="empty-title">No target matches</p><p>Set targets per slot, then score your scanned items.</p></div>';
    return;
  }
  list.innerHTML = recs.map((r) => {
    const color = colorForAction(r.verdict && r.verdict.includes("unwanted") ? "REFORGE" : "KEEP");
    const matched = r.matched.map((m) => `${escapeHtml(m.mod.text)} (${m.tier})`).join(", ");
    return `
      <div class="item-row ${color}">
        <span class="item-main">
          <span class="item-head">
            <span class="item-name">${escapeHtml(r.item_name)}</span>
            <span class="item-base">${escapeHtml(r.base_type)}</span>
          </span>
          <span class="tags"><span class="badge" style="background:var(--border);color:var(--text)">score ${r.score}</span>
          ${r.tier ? `<span class="badge tier-${r.tier.replace(/ /g,'-')}">${escapeHtml(r.tier)}</span>` : ""}</span>
        </span>
        <span class="item-price">${escapeHtml(r.verdict)}</span>
      </div>
      <div class="targets-reason">${escapeHtml(r.reason)}${matched ? ` <span class="meta">Matched: ${matched}</span>` : ""}</div>`;
  }).join("");
}

// ---- craft vs buy ----
el("cvb-compare").addEventListener("click", async () => {
  const raw = el("cvb-item").value.trim();
  const league = el("cvb-league").value;
  const craftCostRaw = el("cvb-craft-cost").value.trim();
  const craftCost = craftCostRaw ? parseFloat(craftCostRaw) : null;
  if (!raw) { alert("Paste an item to compare."); return; }
  try {
    const parsed = await (await fetch("/api/character/parse-item", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({raw_text: raw}),
    })).json();
    const item = {
      id: "compare-1", name: parsed.name, type_line: parsed.type_line, base_type: parsed.base_type,
      rarity: parsed.rarity, identified: true, ilvl: parsed.item_level || 82, corrupted: !!parsed.corrupted,
      quality: parsed.quality, sockets: 0, stack_size: null,
      implicit_mods: [], explicit_mods: (parsed.mod_lines || []).map((t) => ({text: t, stat_ids: []})),
      note: null, icon: null,
    };
    // Target mods for the item's guessed slot, if any.
    const slot = slot_for_item_ui(item);
    const target_mods = slot ? (slotTargets(slot)["Desirable"] || []).concat(slotTargets(slot)["Mandatory"] || []) : [];
    const resp = await fetch("/api/craft-vs-buy", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({item, target_mods, craft_cost_chaos: craftCost, league}),
    });
    const data = await resp.json();
    renderCraftVsBuy(data);
  } catch (err) { showError("Craft vs buy failed: " + err); }
});

function slot_for_item_ui(item) {
  const name = (item.base_type || item.type_line || "").toLowerCase();
  for (const slot of SLOTS) {
    const key = slot.toLowerCase();
    if (name.includes(key)) return slot;
  }
  if (name.includes("amulet")) return "Amulet";
  if (name.includes("ring")) return "Ring";
  if (name.includes("belt")) return "Belt";
  if (name.includes("boots") || name.includes("greaves")) return "Boots";
  if (name.includes("gloves") || name.includes("gauntlets")) return "Gloves";
  if (/helmet|hood|crown|cap|mask|greathelm/.test(name)) return "Helmet";
  if (/body armour|hauberk|robe|vest|tunic|coat|garb|wrappings/.test(name)) return "Body Armour";
  if (name.includes("shield")) return "Shield";
  if (/sword|axe|dagger|bow|staff|wand|sceptre|claw|spear|warstaff/.test(name)) return "Weapon";
  return null;
}

function renderCraftVsBuy(d) {
  const panel = el("cvb-result");
  const price = d.trade_price_chaos == null ? "not available" : fmtChaos(d.trade_price_chaos);
  const craft = d.craft_cost_chaos == null ? "not provided" : fmtChaos(d.craft_cost_chaos);
  let verdictColor = "blue";
  if (d.recommendation === "buy") verdictColor = "green";
  if (d.recommendation === "craft") verdictColor = "purple";
  panel.hidden = false;
  panel.innerHTML = `
    <div class="result-summary">
      <div class="result-line"><span class="result-label">Item</span><span class="result-value">${escapeHtml(d.item_name)} (${escapeHtml(d.base_type)})</span></div>
      <div class="result-line"><span class="result-label">Targets met</span><span class="result-value">${d.targets_met} / ${d.targets_total}</span></div>
      <div class="result-line"><span class="result-label">Engine craft cost</span><span class="result-value">${craft}</span></div>
      <div class="result-line"><span class="result-label">Best trade price</span><span class="result-value">${price}</span> <span class="meta">(${escapeHtml(d.price_source || "none")}, ${escapeHtml(d.price_confidence || "")} confidence)</span></div>
      <div class="result-line"><span class="result-label">Recommendation</span><span class="badge" style="border-color:var(--${verdictColor}); color:var(--text);">${d.recommendation}</span></div>
    </div>
    <div class="result-reason">${escapeHtml(d.reason)}${d.price_notes ? ` <span class="meta">${escapeHtml(d.price_notes)}</span>` : ""}</div>`;
}

// Load targets once the page is ready.
loadTargets();
