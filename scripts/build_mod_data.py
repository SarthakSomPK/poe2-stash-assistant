"""One-off / occasional build step: downloads the community-maintained
RePoE2 data export (github.com/repoe-fork/poe2 -- a datamine of PoE2's own
game files, the same kind of source essentially every third-party PoE
crafting tool uses: LazyPoe2, poe2-craft-helper, CraftedExile, etc.) and
compiles it into the compact files the app actually loads at runtime:
app/data/mod_pool.json and app/data/base_types.json.

Why a separate build step instead of fetching live: the raw source files
are tens of MB combined, mods.json alone has ~18,700 entries covering
monsters, uniques, implicits and every league mechanic -- most of which
the crafting engine never needs. Filtering once and committing the small
derived files keeps the app fast, offline-capable, and independent of
GitHub's availability at runtime.

IMPORTANT, and documented again in app/data/mod_pool.json itself: this
source's own `spawn_weights` are flat 0/1 eligibility flags, not real
relative spawn weights -- GGG doesn't publish those, and neither does this
community export. The crafting engine therefore treats eligible mods as
*equally likely* within a tag's pool, which is a documented approximation,
not a confirmed drop rate. See README.md "Crafting probability model".

Re-run this whenever you want to refresh against a newer patch:
    .venv\\Scripts\\python.exe scripts\\build_mod_data.py
"""
import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / ".cache" / "repoe_raw"
OUT_DIR = ROOT / "app" / "data"
RAW_DIR.mkdir(parents=True, exist_ok=True)

SOURCE_REPO = "https://github.com/repoe-fork/poe2"
BASE_RAW_URL = "https://raw.githubusercontent.com/repoe-fork/poe2/master/data"
HEADERS = {"User-Agent": "PoE2StashAssistant-build-script/0.1"}

# Equipment item classes the crafting engine deals with (rare gear a player
# actually crafts). Flasks, gems, currency, maps etc. are out of scope.
EQUIPMENT_CLASSES = {
    "Amulet", "Belt", "Ring",
    "Body Armour", "Boots", "Gloves", "Helmet", "Buckler", "CrestShield", "TowerShield", "Targe", "Focus",
    "Bow", "Claw", "Crossbow", "Dagger", "FishingRod", "Flail", "Quiver", "Sceptre", "Spear", "Staff",
    "Wand", "Warstaff", "One Hand Axe", "One Hand Mace", "One Hand Sword",
    "Two Hand Axe", "Two Hand Mace", "Two Hand Sword", "Jewel", "Talisman",
}


def fetch_json(name: str) -> dict:
    cache_path = RAW_DIR / name
    if cache_path.exists():
        print(f"using cached {name}")
        return json.loads(cache_path.read_text(encoding="utf-8"))
    print(f"downloading {name} ...")
    resp = requests.get(f"{BASE_RAW_URL}/{name}", headers=HEADERS, timeout=120)
    resp.raise_for_status()
    cache_path.write_bytes(resp.content)
    return json.loads(resp.content)


def build_base_types(base_items: dict) -> dict:
    out = {}
    for internal_id, entry in base_items.items():
        if entry.get("release_state") != "released":
            continue
        item_class = entry.get("item_class")
        if item_class not in EQUIPMENT_CLASSES:
            continue
        name = entry.get("name")
        if not name or name in out:
            continue
        req = entry.get("requirements", {}) or {}
        out[name] = {
            "item_class": item_class,
            "tags": entry.get("tags", []),
            "required_level": req.get("level", 1),
            "implicits": entry.get("implicits", []),
        }
    return out


def build_mod_pool(mods: dict) -> dict:
    """tag -> {"prefix": [...], "suffix": [...]} eligible mod entries."""
    pool: dict[str, dict[str, list]] = {}
    essence_only_count = 0
    for mod_id, mod in mods.items():
        if mod.get("domain") != "item":
            continue
        gen_type = mod.get("generation_type")
        if gen_type not in ("prefix", "suffix"):
            continue
        if mod.get("is_essence_only"):
            essence_only_count += 1
            continue  # tracked separately; not part of the normal currency pool
        stats = mod.get("stats") or []
        entry = {
            "id": mod_id,
            "name": mod.get("name"),
            "text": mod.get("text"),
            "generation_type": gen_type,
            "groups": mod.get("groups", []),
            "required_level": mod.get("required_level", 1),
            "stats": [{"id": s.get("id"), "min": s.get("min"), "max": s.get("max")} for s in stats],
        }
        for sw in mod.get("spawn_weights", []):
            tag, weight = sw.get("tag"), sw.get("weight", 0)
            if not tag or not weight:
                continue
            bucket = pool.setdefault(tag, {"prefix": [], "suffix": []})
            bucket[gen_type].append(entry)
    print(f"skipped {essence_only_count} essence-only mods (not in the base currency pool)")
    return pool


def main():
    base_items = fetch_json("base_items.json")
    mods = fetch_json("mods.json")

    base_types = build_base_types(base_items)
    mod_pool = build_mod_pool(mods)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = {
        "_meta": {
            "source": SOURCE_REPO,
            "note": "Community datamine of PoE2's own game files. spawn_weights here are flat 0/1 eligibility flags, not true relative weights -- see this script's docstring and README.md.",
        }
    }
    (OUT_DIR / "base_types.json").write_text(
        json.dumps({**meta, "base_types": base_types}, indent=1), encoding="utf-8"
    )
    (OUT_DIR / "mod_pool.json").write_text(
        json.dumps({**meta, "by_tag": mod_pool}, indent=1), encoding="utf-8"
    )
    print(f"wrote {len(base_types)} base types, {len(mod_pool)} tags")


if __name__ == "__main__":
    sys.exit(main())
