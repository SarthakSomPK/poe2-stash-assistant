"""Build recommender: scores library builds for a player and picks best,
budget, balanced and high-end options. Deterministic, no network, no LLM.

Every figure comes from data (the build's PoB export, the poe.ninja price
index) or is labelled an estimate with its method, or is marked unsupported.
See docs/decisions/0007-build-meta-source.md for why popularity is unsupported.
"""
from typing import Callable

STAGES = ("starter", "mid", "endgame", "bis")
RARE_MODS_REQUIRED = {"starter": 2, "mid": 4}  # "any N of the listed mods"; other stages need all
TIERS = ("budget", "balanced", "high_end")

# Points per component; a component without data is dropped and the rest are
# renormalised, never scored as zero.
WEIGHTS = {
    "budget_fit": 35,
    "ascendancy_match": 25,
    "owned_items": 20,
    "unique_cost": 10,
    "popularity": 10,
}
COST_COMPONENTS = ("budget_fit", "unique_cost")  # unavailable when the build's cost is unknown

POPULARITY_UNSUPPORTED = (
    "poe.ninja's builds API is closed to third parties, so ladder share and sample size are not available."
)
COST_METHOD = (
    "Sum of the poe.ninja prices of the required unique items. Rare items are not priced because there is "
    "no price source for them, so this is a lower bound."
)
RARE_COST_NOTE = "No price source for rare items."
RESIST_CAP = 75
RESISTS = (("FireResist", "Fire"), ("ColdResist", "Cold"), ("LightningResist", "Lightning"))


def _fmt(n) -> str:
    return f"{n:,.0f}" if float(n) == int(n) or abs(n) >= 100 else f"{n:,.1f}"


# ------------------------------------------------------------------ cost

def price_uniques(build: dict, price_lookup: Callable[[str, str], float | None] | None) -> list[dict]:
    """Required uniques with poe.ninja prices where known."""
    out = []
    for item in build.get("items") or []:
        if (item.get("rarity") or "").lower() != "unique" or not item.get("name"):
            continue
        price = price_lookup(item["name"], item.get("base", "")) if price_lookup else None
        out.append({
            "name": item["name"],
            "base": item.get("base", ""),
            "slot": item.get("slot", ""),
            "price_chaos": price,
            "price_note": "poe.ninja price" if price is not None else "No poe.ninja price found",
        })
    return out


def estimate_cost(uniques: list[dict]) -> dict:
    """value_chaos is None (unknown) when any required unique has no price."""
    priced = [u for u in uniques if u["price_chaos"] is not None]
    complete = len(priced) == len(uniques)
    return {
        "value_chaos": round(sum(u["price_chaos"] for u in priced), 2) if complete else None,
        "is_estimate": True,
        "method": COST_METHOD,
        "priced": len(priced),
        "unpriced": [u["name"] for u in uniques if u["price_chaos"] is None],
        "complete": complete,
    }


def _unknown_cost(cost: dict) -> str:
    return f"Cost unknown: no poe.ninja price for {', '.join(cost['unpriced'])}."


# ------------------------------------------------------------------ scoring

def _component(key: str, value: float | None, reason: str) -> dict:
    return {"weight": WEIGHTS[key], "value": None if value is None else round(value, 3), "available": value is not None, "reason": reason}


def ascendancy_component(req: dict, build: dict) -> dict:
    if not req.get("class"):
        return _component("ascendancy_match", None, "No class set on your character.")
    if build.get("class") != req["class"]:
        return _component("ascendancy_match", 0.0, f"Build is a {build.get('class') or 'unknown class'} build; you play {req['class']}.")
    if req.get("ascendancy") and build.get("ascendancy") == req["ascendancy"]:
        return _component("ascendancy_match", 1.0, f"Same class and ascendancy ({req['ascendancy']}).")
    if not req.get("ascendancy"):
        return _component("ascendancy_match", 0.5, "Same class; you have not chosen an ascendancy.")
    return _component("ascendancy_match", 0.5, f"Same class; the build uses {build.get('ascendancy') or 'no ascendancy'}, you chose {req['ascendancy']}.")


def budget_component(req: dict, cost: dict) -> dict:
    budget = req.get("budget_chaos") or 0
    if budget <= 0:
        return _component("budget_fit", None, "No budget set.")
    value = cost["value_chaos"]
    if value is None:
        return _component("budget_fit", None, _unknown_cost(cost))
    if value <= budget:
        return _component("budget_fit", 1.0, f"Estimated cost {_fmt(value)} chaos is within your {_fmt(budget)} chaos budget.")
    fit = max(0.0, 1 - (value - budget) / budget)
    return _component("budget_fit", fit, f"Estimated cost {_fmt(value)} chaos is over your {_fmt(budget)} chaos budget.")


def owned_component(uniques: list[dict], owned: set[str] | None) -> dict:
    if owned is None:
        return _component("owned_items", None, "No stash scan available.")
    if not uniques:
        return _component("owned_items", None, "The build lists no unique items.")
    have = [u["name"] for u in uniques if u["name"].lower() in owned]
    return _component("owned_items", len(have) / len(uniques), f"You own {len(have)} of {len(uniques)} required uniques.")


def unique_cost_component(cost: dict, max_cost: float | None) -> dict:
    if cost["value_chaos"] is None:
        return _component("unique_cost", None, _unknown_cost(cost))
    if max_cost is None:
        return _component("unique_cost", None, "Needs at least two candidate builds with a known cost to compare.")
    value = 1.0 if max_cost == 0 else 1 - cost["value_chaos"] / max_cost
    return _component("unique_cost", value, f"{_fmt(cost['value_chaos'])} chaos against the dearest candidate with a known cost at {_fmt(max_cost)} chaos.")


def score(components: dict) -> float | None:
    usable = {k: c for k, c in components.items() if c["available"]}
    total_weight = sum(c["weight"] for c in usable.values())
    if not total_weight:
        return None
    return round(100 * sum(c["weight"] * c["value"] for c in usable.values()) / total_weight, 1)


# ------------------------------------------------------------------ text

def strengths_weaknesses(build: dict, uniques: list[dict], cost: dict, ascendancy_value: float | None) -> tuple[list[str], list[str]]:
    strengths: list[str] = []
    weaknesses: list[str] = []
    stats = build.get("stats") or {}

    if ascendancy_value == 1.0:
        strengths.append("Matches your class and ascendancy.")
    if uniques and cost["complete"]:
        strengths.append(f"All {len(uniques)} required uniques have a poe.ninja price.")
    elif uniques:
        weaknesses.append(f"{len(cost['unpriced'])} of {len(uniques)} required uniques have no poe.ninja price: {', '.join(cost['unpriced'])}.")
    if not uniques:
        strengths.append("Needs no unique items.")

    if stats:
        resists = [(label, stats.get(key)) for key, label in RESISTS]
        known = [(label, v) for label, v in resists if v is not None]
        if known and all(v >= RESIST_CAP for _, v in known):
            strengths.append(f"Elemental resistances are at the {RESIST_CAP}% cap in the export.")
        for label, v in known:
            if v < RESIST_CAP:
                weaknesses.append(f"{label} resistance is {_fmt(v)}% in the export, below the {RESIST_CAP}% cap.")
        chaos = stats.get("ChaosResist")
        if chaos is not None and chaos < 0:
            weaknesses.append(f"Chaos resistance is {_fmt(chaos)}% in the export.")
        parts = [f"{label} {_fmt(stats[key])}" for key, label in (("Life", "life"), ("EnergyShield", "energy shield")) if stats.get(key) is not None]
        if parts:
            strengths.append("Defence in the export: " + ", ".join(parts) + ".")
        if stats.get("TotalDPS") is not None:
            strengths.append(f"Path of Building reports {_fmt(stats['TotalDPS'])} hit DPS in the export (not recalculated here).")
    else:
        weaknesses.append("The export has no stored stats, so damage and defence are unverified.")
    return strengths, weaknesses


def why_for_you(req: dict, build: dict, uniques: list[dict], components: dict, owned: set[str] | None) -> list[str]:
    cost = estimate_cost(uniques)
    lines = [] if cost["complete"] else [_unknown_cost(cost)]
    for key in ("budget_fit", "ascendancy_match"):
        if components[key]["available"]:
            lines.append(components[key]["reason"])
    if owned is not None and uniques:
        have = [u["name"] for u in uniques if u["name"].lower() in owned]
        lines.append(f"You already own: {', '.join(have)}." if have else "You own none of the required uniques in your last scan.")
    elif owned is None:
        lines.append("Run a stash scan to see which required uniques you already own.")
    level, want = build.get("level"), req.get("level")
    if level and want and level > want:
        lines.append(f"The build is set up for level {level}; you are level {want}.")
    return lines


# ------------------------------------------------------------------ roadmap

def _unique_stage(item: dict, uniques_by_slot: dict, stage: str) -> dict:
    if stage in ("starter", "mid"):
        return {"available": False, "note": "No data on a cheaper stand-in for this unique."}
    u = uniques_by_slot.get(item.get("slot", ""))
    stage_entry = {
        "available": True,
        "item": item["name"],
        "base": item.get("base", ""),
        "cost_chaos": u["price_chaos"] if u else None,
        "cost_note": u["price_note"] if u else "No poe.ninja price found",
    }
    if stage == "bis":
        stage_entry["note"] = "The export has no higher-tier alternative."
    return stage_entry


def _rare_stage(item: dict, stage: str) -> dict:
    mods = item.get("explicits") or []
    if not mods:
        return {"available": False, "note": "The export lists no mods for this item."}
    needed = min(RARE_MODS_REQUIRED.get(stage, len(mods)), len(mods))
    entry = {
        "available": True,
        "base": item.get("base", ""),
        "mods": mods,
        "mods_required": needed,
        "cost_chaos": None,
        "cost_note": RARE_COST_NOTE,
    }
    if stage == "bis":
        entry["note"] = "Top tier of every mod. Mod tiers are not in the export."
    return entry


def build_roadmap(build: dict, uniques: list[dict]) -> dict:
    uniques_by_slot = {u["slot"]: u for u in uniques}
    slots = []
    for item in build.get("items") or []:
        unique = (item.get("rarity") or "").lower() == "unique"
        stages = {s: (_unique_stage(item, uniques_by_slot, s) if unique else _rare_stage(item, s)) for s in STAGES}
        slots.append({"slot": item.get("slot", ""), "kind": "unique" if unique else "rare", "stages": stages})
    totals = {}
    for s in STAGES:
        entries = [sl["stages"][s] for sl in slots if sl["stages"][s].get("available")]
        priced = [e["cost_chaos"] for e in entries if e.get("cost_chaos") is not None]
        totals[s] = {"priced_chaos": round(sum(priced), 2) if priced else None, "priced_items": len(priced), "unpriced_items": len(entries) - len(priced)}
    notes = ["Stages for rare items follow a fixed rule: any 2 listed mods, any 4, then all of them, then all at top tier."]
    if not slots:
        notes.append("The export lists no items, so there is no gear roadmap.")
    return {"slots": slots, "stage_totals": totals, "notes": notes}


# ------------------------------------------------------------------ selection

def _rank_key(c: dict):
    s = c["score"]["total"]
    return (0 if s is not None else 1, -(s or 0), c["name"], c["id"])


def select_best(cards: list[dict]) -> dict:
    """Highest total score. An unscored cost must not be an advantage, so a
    build with unknown cost has to beat every known-cost build without it."""
    def without_cost(c):
        s = score({k: v for k, v in c["score"]["components"].items() if k not in COST_COMPONENTS})
        return -1 if s is None else s

    known = [c for c in cards if c["est_cost_chaos"] is not None]
    rule = "The highest total score."
    if len(known) < len(cards):
        rule += " A build with unknown cost is picked only if it also beats every build with a known cost on the parts that do not depend on cost."
    bar = max((without_cost(c) for c in known), default=None)
    pool = known + [c for c in cards if c["est_cost_chaos"] is None and (bar is None or without_cost(c) > bar)]
    return dict(min(pool, key=_rank_key), tier="best", rule=rule)


def select_tiers(cards: list[dict], budget: float) -> dict:
    """Only builds with a known cost. budget: cheapest. high_end: dearest of the
    rest. balanced: best score of the rest, within budget when one is set."""
    picks: dict = {t: None for t in TIERS}
    pool = [c for c in cards if c["est_cost_chaos"] is not None]

    def take(tier, rule, ordered):
        if ordered:
            chosen = ordered[0]
            pool.remove(chosen)
            picks[tier] = dict(chosen, tier=tier, rule=rule)

    take("budget", "The lowest estimated cost among the candidates with a known cost.",
         sorted(pool, key=lambda c: (c["est_cost_chaos"], _rank_key(c))))
    take("high_end", "The highest estimated cost among the remaining candidates with a known cost.",
         sorted(pool, key=lambda c: (-c["est_cost_chaos"], _rank_key(c))))
    in_budget = [c for c in pool if budget > 0 and c["est_cost_chaos"] <= budget]
    balanced_pool = sorted(in_budget or pool, key=_rank_key)
    rule = "The best score among the remaining candidates with a known cost" + (", within your budget when one fits." if budget > 0 else ".")
    take("balanced", rule, balanced_pool)
    return picks


# ------------------------------------------------------------------ main

def recommend(req: dict, entries: list[dict], price_lookup, owned_names, data_source: dict, unsupported: list[str]) -> dict:
    """req: validated request. entries: library entries. owned_names: list or None."""
    owned = {n.strip().lower() for n in owned_names} if owned_names is not None else None
    unsupported = list(unsupported) + [POPULARITY_UNSUPPORTED]

    candidates = []
    for entry in entries:
        build = entry["build"]
        uniques = price_uniques(build, price_lookup)
        candidates.append({"entry": entry, "build": build, "uniques": uniques, "cost": estimate_cost(uniques)})

    if req.get("class") and any(c["build"].get("class") == req["class"] for c in candidates):
        eligible = [c for c in candidates if c["build"].get("class") == req["class"]]
    else:
        eligible = candidates
        if candidates and req.get("class"):
            unsupported.append(f"No build in your library is a {req['class']} build, so all library builds were scored.")

    known_costs = [c["cost"]["value_chaos"] for c in eligible if c["cost"]["value_chaos"] is not None]
    max_cost = max(known_costs) if len(known_costs) >= 2 else None

    cards = []
    for c in eligible:
        build, uniques, cost = c["build"], c["uniques"], c["cost"]
        components = {
            "budget_fit": budget_component(req, cost),
            "ascendancy_match": ascendancy_component(req, build),
            "owned_items": owned_component(uniques, owned),
            "unique_cost": unique_cost_component(cost, max_cost),
            "popularity": _component("popularity", None, POPULARITY_UNSUPPORTED),
        }
        strengths, weaknesses = strengths_weaknesses(build, uniques, cost, components["ascendancy_match"]["value"])
        cards.append({
            "id": c["entry"]["id"],
            "name": build.get("name") or "Unnamed build",
            "class": build.get("class", ""),
            "ascendancy": build.get("ascendancy", ""),
            "level": build.get("level"),
            "main_skill": build.get("main_skill", ""),
            "popularity": {"supported": False, "share_pct": None, "sample_size": None, "reason": POPULARITY_UNSUPPORTED},
            "required_uniques": uniques,
            "est_cost_chaos": cost["value_chaos"],
            "est_cost": cost,
            "strengths": strengths,
            "weaknesses": weaknesses,
            "why_for_you": why_for_you(req, build, uniques, components, owned),
            "score": {"total": score(components), "components": components},
            "roadmap": build_roadmap(build, uniques),
            "pob_code": c["entry"].get("pob_code") or None,
            "build": build,
        })

    cards.sort(key=_rank_key)
    if not cards:
        unsupported.append("Your build library is empty. Add Path of Building codes or pobb.in links to get recommendations.")
        return {"best": None, "alternatives": {t: None for t in TIERS}, "data_source": data_source, "unsupported": unsupported}

    for card in cards:  # a build that wins no pick would otherwise disappear silently
        if card["est_cost_chaos"] is None:
            unsupported.append(f"{_unknown_cost(card['est_cost'])[:-1]} ({card['name']}). It is left out of the budget, balanced and high-end picks.")

    return {
        "best": select_best(cards),
        "alternatives": select_tiers(cards, req.get("budget_chaos") or 0),
        "data_source": data_source,
        "unsupported": unsupported,
    }
