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
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    el(btn.dataset.tab).classList.add("active");
  });
});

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
  el("summary-container").innerHTML = `
    <div class="summary-grid">
      <div class="stat"><div class="label">Items scanned</div><div class="value">${data.item_count}</div></div>
      <div class="stat"><div class="label">Total estimated value</div><div class="value">${fmtChaos(data.total_estimated_chaos_value)}</div></div>
      <div class="stat"><div class="label">~ in chaos</div><div class="value">${data.total_estimated_chaos_value}</div></div>
      <div class="stat"><div class="label">Trade listings found</div><div class="value">${data.trade_search_total}</div></div>
    </div>
    <div class="action-counts">
      ${Object.entries(data.counts_by_action).map(([action, count]) => `
        <div class="stat"><div class="label">${escapeHtml(labelForAction(action))}</div><div class="value">${count}</div></div>
      `).join("")}
    </div>
  `;

  const limitations = el("limitations");
  limitations.style.display = "block";
  limitations.innerHTML = "<b>Limitations of this scan:</b><ul>" +
    data.limitations.map((l) => `<li>${escapeHtml(l)}</li>`).join("") + "</ul>";

  const actionFilter = el("filter-action");
  actionFilter.innerHTML = '<option value="">All actions</option>' +
    Object.keys(data.counts_by_action).map((a) => `<option value="${a}">${escapeHtml(labelForAction(a))}</option>`).join("");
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

  const colorFor = {
    SELL: "green", SELL_IMMEDIATELY: "green", CRAFT: "purple", DISENCHANT: "red",
    SALVAGE: "red", VENDOR: "red", KEEP: "blue", USE: "blue",
    HOLD_FOR_PRICE_INCREASE: "gold", HOLD: "gold", UPGRADE: "gold", REFORGE: "orange",
  };

  const list = el("item-list");
  if (state.recommendations.length === 0) return;
  if (items.length === 0) {
    list.innerHTML = '<div class="empty-state">No items match the current filters.</div>';
    return;
  }

  list.innerHTML = items.map((r) => {
    const color = colorFor[r.primary_action] || "blue";
    const displayName = r.item.name || r.item.type_line;
    const label = (r.display && r.display.label) || r.primary_action.replace(/_/g, " ");
    return `
      <div class="item-row" data-source-idx="${state.recommendations.indexOf(r)}">
        <div class="bar ${color}"></div>
        <div class="item-main">
          <div class="item-name">${escapeHtml(displayName)}${r.item.type_line && r.item.type_line !== displayName ? " — " + escapeHtml(r.item.type_line) : ""}</div>
          <div class="item-sub">${escapeHtml(r.item.rarity)} · ilvl ${r.item.ilvl}${r.item.corrupted ? " · corrupted" : ""}${r.item.stash_tab_name ? " · tab: " + escapeHtml(r.item.stash_tab_name) : ""}</div>
          <div class="item-action ${color}">${escapeHtml(label)}</div>
        </div>
        <div class="item-price">${fmtValue(r.price)}<span class="conf">${r.price.confidence} confidence</span></div>
      </div>
    `;
  }).join("");

  list.querySelectorAll(".item-row").forEach((rowEl) => {
    rowEl.addEventListener("click", () => {
      const rec = state.recommendations[parseInt(rowEl.dataset.sourceIdx, 10)];
      openDetailModal(rec);
    });
  });
}

function openDetailModal(rec) {
  const root = el("modal-root");
  const displayName = rec.item.name || rec.item.type_line;
  const modsHtml = (mods) => mods.map((m) => `<div class="mod-line">${escapeHtml(m.text)}</div>`).join("") || '<div class="mod-line">(none)</div>';

  const display = rec.display || {};
  const secondary = rec.secondary_display || [];

  let craftingHtml = "";
  if (rec.crafting_plan && rec.crafting_plan.worth_crafting) {
    craftingHtml = `<h3>Crafting plan</h3>` + rec.crafting_plan.strategies.map((s) => `
      <div class="strategy">
        <h4>${escapeHtml(s.name)} — ~${fmtChaos(s.currency_cost_chaos)}, risk: ${escapeHtml(s.risk_level)}</h4>
        <ol>${s.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>
        <div class="meta">${escapeHtml(s.success_probability)}</div>
        ${s.notes.map((n) => `<div class="meta">${escapeHtml(n)}</div>`).join("")}
      </div>
    `).join("") + `<p><button class="craft-btn" id="open-in-workstation">Open in Crafting Workstation &rarr;</button></p>`;
  } else if (rec.crafting_plan) {
    craftingHtml = `<h3>Crafting</h3><div class="reasoning-list">${rec.crafting_plan.reasoning.map(escapeHtml).join("<br>")}</div>`;
  }

  root.innerHTML = `
    <div class="modal-backdrop" id="modal-backdrop">
      <div class="modal">
        <span class="close" id="modal-close">close ✕</span>
        <h2>${escapeHtml(displayName)}</h2>
        <div class="item-sub">${escapeHtml(rec.item.type_line)} · ${escapeHtml(rec.item.rarity)} · ilvl ${rec.item.ilvl} · sockets ${rec.item.sockets}${rec.item.quality ? " · quality " + rec.item.quality + "%" : ""}</div>
        <p><b>Recommended: ${escapeHtml(display.label || rec.primary_action)}</b>${secondary.length ? " (also consider: " + secondary.map((s) => escapeHtml(s.label)).join(", ") + ")" : ""}</p>
        <p>Estimated value: <b>${fmtValue(rec.price)}</b> (${rec.price.confidence} confidence, source: ${rec.price.source})</p>
        <div class="what-why">
          <div><b>What you'll get:</b> ${escapeHtml(display.what_you_get || "")}</div>
          <div><b>Why this, not an alternative:</b> ${escapeHtml(display.why || "")}</div>
        </div>
        <div class="reasoning-list">
          ${rec.reasoning.map(escapeHtml).join("<br>")}
          ${rec.price.notes.map(escapeHtml).join("<br>")}
        </div>
        <h3>Implicit mods</h3>${modsHtml(rec.item.implicit_mods)}
        <h3>Explicit mods</h3>${modsHtml(rec.item.explicit_mods)}
        ${craftingHtml}
      </div>
    </div>
  `;
  el("modal-close").addEventListener("click", () => { root.innerHTML = ""; });
  el("modal-backdrop").addEventListener("click", (e) => { if (e.target.id === "modal-backdrop") root.innerHTML = ""; });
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
  el("item-list").innerHTML = '<div class="empty-state">Scanning your public stash tabs via the official trade site — this can take a little while for larger stashes.</div>';

  try {
    const resp = await fetch("/api/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ account_name: accountName, league }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      showError(data.error || "Scan failed.");
      el("item-list").innerHTML = '<div class="empty-state">Scan failed. See the error above.</div>';
      return;
    }
    state.recommendations = data.recommendations;
    state.summary = data;
    state.craft.currentLeague = league;
    if (data.rates) setRates(data.rates);
    renderSummary(data);
    el("filters").style.display = "flex";
    renderItemList();
  } catch (err) {
    showError("Network error: " + err);
  } finally {
    btn.disabled = false;
    btn.textContent = "Scan stash";
  }
}

el("scan-form").addEventListener("submit", runScan);
["filter-action", "filter-rarity", "sort-by"].forEach((id) => el(id).addEventListener("change", renderItemList));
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
    <div class="craft-panel">
      <h3>Strategy comparison</h3>
      <div class="strategy-row">
        ${strategies.map((s) => `
          <div class="strategy-card">
            <h4>${escapeHtml(s.name)} <span class="risk-${escapeHtml(s.risk_level)}">(${escapeHtml(s.risk_level)} risk)</span></h4>
            <ol>${s.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>
            <div class="cost-line">Expected: ${fmtChaos(s.expected_cost_chaos)}${s.worst_case_cost_chaos !== s.expected_cost_chaos ? ` &middot; worst-case: ${fmtChaos(s.worst_case_cost_chaos)}` : ""}</div>
            ${s.notes.map((n) => `<div class="meta" style="font-size:11px;color:var(--muted);margin-top:4px;">${escapeHtml(n)}</div>`).join("")}
          </div>
        `).join("")}
      </div>
    </div>
  `;
}

function stateSummaryText(s) {
  const modCount = s.prefixes.length + s.suffixes.length;
  return `${s.rarity} &middot; ilvl ${s.ilvl} &middot; ${modCount} mod(s) &middot; ${s.open_prefix_slots}P/${s.open_suffix_slots}S open`;
}

// ---- Decision tree rendering (pan/zoom HTML canvas) ----

const treeView = { x: 40, y: 40, scale: 1, dragging: false, lastX: 0, lastY: 0 };

function applyTreeTransform() {
  el("tree-canvas").style.transform = `translate(${treeView.x}px, ${treeView.y}px) scale(${treeView.scale})`;
}

(function setupTreePanZoom() {
  const viewport = el("tree-viewport");
  viewport.addEventListener("mousedown", (e) => {
    treeView.dragging = true;
    treeView.lastX = e.clientX; treeView.lastY = e.clientY;
    viewport.classList.add("grabbing");
  });
  window.addEventListener("mousemove", (e) => {
    if (!treeView.dragging) return;
    treeView.x += e.clientX - treeView.lastX;
    treeView.y += e.clientY - treeView.lastY;
    treeView.lastX = e.clientX; treeView.lastY = e.clientY;
    applyTreeTransform();
  });
  window.addEventListener("mouseup", () => { treeView.dragging = false; viewport.classList.remove("grabbing"); });
  viewport.addEventListener("wheel", (e) => {
    e.preventDefault();
    treeView.scale = Math.min(2, Math.max(0.4, treeView.scale - e.deltaY * 0.001));
    applyTreeTransform();
  });
  el("zoom-in").addEventListener("click", () => { treeView.scale = Math.min(2, treeView.scale + 0.15); applyTreeTransform(); });
  el("zoom-out").addEventListener("click", () => { treeView.scale = Math.max(0.4, treeView.scale - 0.15); applyTreeTransform(); });
  el("zoom-reset").addEventListener("click", () => { treeView.x = 40; treeView.y = 40; treeView.scale = 1; applyTreeTransform(); });
})();

function nodeDiv(x, y, extraClass, innerHtml) {
  return `<div class="tree-node ${extraClass}" style="left:${x}px; top:${y}px;">${innerHtml}</div>`;
}

function edgeDiv(x1, y1, x2, y2, extraClass) {
  const dx = x2 - x1, dy = y2 - y1;
  const length = Math.sqrt(dx * dx + dy * dy);
  const angle = Math.atan2(dy, dx) * 180 / Math.PI;
  return `<div class="tree-edge ${extraClass}" style="left:${x1}px; top:${y1}px; width:${length}px; transform: rotate(${angle}deg);"></div>`;
}

function branchClass(label) {
  const l = label.toLowerCase();
  if (l.includes("ideal") || l.includes("guaranteed")) return "outcome-ideal";
  if (l.includes("acceptable")) return "outcome-acceptable";
  if (l.includes("filler") || l.includes("eligible")) return "outcome-filler";
  if (l.includes("impossible")) return "outcome-impossible";
  if (l.startsWith("removes")) return "outcome-removed";
  return "";
}

async function renderTree() {
  const canvas = el("tree-canvas");
  if (!state.craft.sessionId) {
    canvas.innerHTML = '<div class="empty-state" style="position:absolute;width:400px;">Start a crafting session to see the decision tree.</div>';
    return;
  }

  const strategies = await fetchStrategies();
  renderStrategies(strategies);

  const s = state.craft.state;
  const actions = state.craft.availableActions;

  const currentX = 20, currentY = 220;
  let html = nodeDiv(currentX, currentY, "current", `
    <div class="node-title">${escapeHtml(s.base_type)}</div>
    <div class="node-sub">${stateSummaryText(s)}</div>
  `);

  if (!actions.length) {
    html += nodeDiv(currentX + 300, currentY, "outcome-ideal", `<div class="node-title">Craft completed</div><div class="node-sub">No further actions apply (corrupted, or slots full).</div>`);
    html += edgeDiv(currentX + 230, currentY + 30, currentX + 300, currentY + 30, "");
    canvas.innerHTML = html;
    applyTreeTransform();
    return;
  }

  const actionX = currentX + 300;
  const spacing = 220;
  const actionYs = actions.map((_, i) => currentY - ((actions.length - 1) * spacing) / 2 + i * spacing);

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

  const recommendedIdx = 0; // first available action is the cheapest/simplest -- the one we visually highlight

  actions.forEach((action, i) => {
    const y = actionYs[i];
    const isRecommended = i === recommendedIdx;
    html += edgeDiv(currentX + 230, currentY + 30, actionX, y + 30, isRecommended ? "recommended" : "");
    const result = simResults[i];
    const cost = result ? fmtCraftCost(result.currency_cost_chaos) : "?";
    const targetId = state.craft.targets[action];
    html += nodeDiv(actionX, y, isRecommended ? "recommended" : "", `
      <div class="node-title">${escapeHtml(action)}</div>
      <div class="node-cost">Cost: ${cost}</div>
      ${targetId ? `<div class="node-sub">Targeting a specific mod</div>` : ""}
      <button class="pick-btn" data-target-action="${escapeHtml(action)}">${targetId ? "Change target" : "Target a specific mod"} &rarr;</button>
    `);

    if (result && result.branches && result.branches.length) {
      const branchX = actionX + 300;
      const branchSpacing = 150;
      const branchYs = result.branches.map((_, bi) => y - ((result.branches.length - 1) * branchSpacing) / 2 + bi * branchSpacing);
      result.branches.forEach((branch, bi) => {
        const by = branchYs[bi];
        html += edgeDiv(actionX + 230, y + 30, branchX, by + 30, isRecommended ? "recommended" : "");
        html += nodeDiv(branchX, by, branchClass(branch.label), `
          <div class="node-title">${escapeHtml(branch.label)}</div>
          <div class="node-prob">${(branch.probability * 100).toFixed(1)}%</div>
          <div class="node-sub">${escapeHtml(branch.description)}</div>
          <button class="pick-btn" data-commit-action="${escapeHtml(action)}" data-commit-label="${escapeHtml(branch.label)}" data-cost="${result.currency_cost_chaos ?? 0}">This is what I got &rarr;</button>
        `);
      });
    }
  });

  canvas.innerHTML = html;
  applyTreeTransform();

  canvas.querySelectorAll("button[data-commit-action]").forEach((btn) => {
    btn.addEventListener("click", () => promptCommit(btn.dataset.commitAction, btn.dataset.commitLabel, parseFloat(btn.dataset.cost)));
  });
  canvas.querySelectorAll("button[data-target-action]").forEach((btn) => {
    btn.addEventListener("click", () => openTargetPickerModal(btn.dataset.targetAction));
  });
}

async function openTargetPickerModal(action) {
  const root = el("modal-root");
  let pool = { prefixes: [], suffixes: [] };
  try {
    const resp = await fetch(`/api/crafting/session/${state.craft.sessionId}/eligible-mods`);
    pool = await resp.json();
  } catch (e) { /* non-fatal -- picker just shows no options */ }
  const all = [...pool.prefixes, ...pool.suffixes];

  root.innerHTML = `
    <div class="modal-backdrop" id="modal-backdrop">
      <div class="modal">
        <span class="close" id="modal-close">close &#10005;</span>
        <h2>Target a specific mod with ${escapeHtml(action)}</h2>
        <p class="what-why">Pick the exact mod you're aiming for. The tree will show the real odds of hitting it from the current eligible pool (${all.length} mod(s) right now), instead of just the general Acceptable/Filler split.</p>
        <div class="craft-field">
          <label>Mod text</label>
          <input type="text" id="target-input" list="target-list" placeholder="e.g. to maximum Life">
          <datalist id="target-list">${all.map((m) => `<option value="${escapeHtml(m.text)}">`).join("")}</datalist>
        </div>
        <button class="craft-btn" id="target-confirm">Set target</button>
        <button class="craft-btn secondary" id="target-clear">Clear target</button>
      </div>
    </div>
  `;
  const close = () => { root.innerHTML = ""; };
  el("modal-close").addEventListener("click", close);
  el("modal-backdrop").addEventListener("click", (e) => { if (e.target.id === "modal-backdrop") close(); });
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
  const root = el("modal-root");
  let pool = { prefixes: [], suffixes: [] };
  try {
    const resp = await fetch(`/api/crafting/session/${state.craft.sessionId}/eligible-mods`);
    pool = await resp.json();
  } catch (e) { /* fall back to free-text only */ }
  const all = [...pool.prefixes, ...pool.suffixes];

  root.innerHTML = `
    <div class="modal-backdrop" id="modal-backdrop">
      <div class="modal">
        <span class="close" id="modal-close">close &#10005;</span>
        <h2>What did you actually get?</h2>
        <p class="what-why">You picked <b>${escapeHtml(branchLabel)}</b> for <b>${escapeHtml(action)}</b>. Match the exact mod so the tree recalculates from the real result, or skip to just record the category.</p>
        <div class="craft-field">
          <label>Mod text (start typing to search the real eligible pool)</label>
          <input type="text" id="match-input" list="match-list" placeholder="e.g. to maximum Life">
          <datalist id="match-list">${all.map((m) => `<option value="${escapeHtml(m.text)}">`).join("")}</datalist>
        </div>
        <button class="craft-btn" id="match-confirm">Confirm</button>
        <button class="craft-btn secondary" id="match-skip">Skip (record category only)</button>
      </div>
    </div>
  `;
  const close = () => { root.innerHTML = ""; };
  el("modal-close").addEventListener("click", close);
  el("modal-backdrop").addEventListener("click", (e) => { if (e.target.id === "modal-backdrop") close(); });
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
