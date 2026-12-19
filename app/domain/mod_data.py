"""Loads the compiled RePoE2 mod-pool / base-type data (see
scripts/build_mod_data.py) and answers eligibility questions: which prefix
and suffix mods can currently appear on a given item.

Honesty note (repeated from the build script because it matters every time
this is used): spawn_weights in the source data are flat 0/1 eligibility
flags, not GGG's real relative weights, which aren't published anywhere
public. So "eligible" here is accurate (real game data: tags, required
level, mutually-exclusive mod groups); "equally likely among eligible
mods" is a documented modelling assumption, not a confirmed drop rate.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import RESOURCE_DIR

DATA_DIR = RESOURCE_DIR / "app" / "data"


@dataclass
class PoolMod:
    id: str
    name: str | None
    text: str
    generation_type: str  # "prefix" | "suffix"
    groups: list[str]
    required_level: int
    stats: list[dict]


@lru_cache(maxsize=1)
def _load_mod_pool() -> dict:
    return json.loads((DATA_DIR / "mod_pool.json").read_text(encoding="utf-8"))["by_tag"]


@lru_cache(maxsize=1)
def _load_base_types() -> dict:
    return json.loads((DATA_DIR / "base_types.json").read_text(encoding="utf-8"))["base_types"]


def get_base_type(name: str) -> dict | None:
    return _load_base_types().get(name)


def list_base_type_names() -> list[str]:
    return list(_load_base_types().keys())


def _dedupe(entries: list[dict]) -> list[PoolMod]:
    seen = set()
    out = []
    for e in entries:
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        out.append(
            PoolMod(
                id=e["id"], name=e.get("name"), text=e.get("text", ""),
                generation_type=e["generation_type"], groups=e.get("groups", []),
                required_level=e.get("required_level", 1), stats=e.get("stats", []),
            )
        )
    return out


def eligible_mods(tags: list[str], ilvl: int, generation_type: str, occupied_groups: set[str]) -> list[PoolMod]:
    """Every mod of the given type (prefix/suffix) that could currently
    roll on an item with these base tags at this item level, excluding any
    whose group is already present on the item (PoE's modifier-group
    exclusivity -- e.g. only one mod from the "life" group at a time).
    """
    pool = _load_mod_pool()
    raw: list[dict] = []
    for tag in tags:
        bucket = pool.get(tag)
        if not bucket:
            continue
        raw.extend(bucket.get(generation_type, []))

    candidates = _dedupe(raw)
    return [
        m for m in candidates
        if m.required_level <= ilvl and not (set(m.groups) & occupied_groups)
    ]


def find_mod_by_text(tags: list[str], ilvl: int, query: str) -> PoolMod | None:
    """Best-effort lookup of a specific mod by (partial, case-insensitive)
    text match, for essence targeting / manual "I want this mod" input.
    """
    query_lower = query.strip().lower()
    for generation_type in ("prefix", "suffix"):
        for mod in eligible_mods(tags, ilvl, generation_type, set()):
            if query_lower in mod.text.lower():
                return mod
    return None


_BRACKET_RE = re.compile(r"\[([^\]|]+)(?:\|([^\]]+))?\]")
_NUMERIC_RE = re.compile(r"[-+]?\(?\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?\)?%?")


def normalize_mod_text(text: str) -> str:
    """Strips a mod's resolved numbers and PoE's [Key|Display] rich-text
    tags down to a bare template, so a real item's resolved mod text (e.g.
    "12% increased [CriticalDamageBonus|Critical Damage Bonus]") can be
    compared against the datamine's range-templated text (e.g. "(8-15)%
    increased [CriticalDamageBonus|Critical Damage Bonus]") -- both
    normalize to "increased critical damage bonus".
    """
    def bracket_sub(m: re.Match) -> str:
        return (m.group(2) or m.group(1)).lower()
    t = _BRACKET_RE.sub(bracket_sub, text.lower())
    t = _NUMERIC_RE.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def _first_number(text: str) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", text)
    return float(m.group()) if m else None


def match_item_mod(tags: list[str], mod_text: str) -> PoolMod | None:
    """Matches an already-rolled mod on a real item (from a stash scan)
    back to its pool entry, regardless of item level -- the mod already
    exists on a real item, so there's no ilvl gate to apply here. Used to
    carry a scanned item's existing mods into the crafting workstation.

    Different tiers of the same mod (e.g. "+(16-27) to Armour" vs
    "+(57-77) to Armour") normalize to the same template, so an exact
    normalized-text match is ambiguous between tiers -- resolved by also
    checking the resolved item's actual rolled number against each
    candidate tier's documented range, and picking the tier it actually
    falls in. Returns None (never a guessed match) when nothing lines up
    at all, so the caller can fall back to recording it as an unmatched
    custom mod.
    """
    target = normalize_mod_text(mod_text)
    if not target:
        return None
    pool = _load_mod_pool()
    candidates: list[dict] = []
    for tag in tags:
        bucket = pool.get(tag)
        if not bucket:
            continue
        for generation_type in ("prefix", "suffix"):
            for entry in bucket.get(generation_type, []):
                if normalize_mod_text(entry.get("text", "")) == target:
                    candidates.append(entry)

    if not candidates:
        return None

    def to_pool_mod(entry: dict) -> PoolMod:
        return PoolMod(
            id=entry["id"], name=entry.get("name"), text=entry.get("text", ""),
            generation_type=entry["generation_type"], groups=entry.get("groups", []),
            required_level=entry.get("required_level", 1), stats=entry.get("stats", []),
        )

    if len(candidates) == 1:
        return to_pool_mod(candidates[0])

    resolved_value = _first_number(mod_text)
    if resolved_value is None:
        return to_pool_mod(candidates[0])

    best, best_distance = None, None
    for entry in candidates:
        numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", entry.get("text", ""))]
        if not numbers:
            continue
        low, high = min(numbers), max(numbers)
        if low <= resolved_value <= high:
            return to_pool_mod(entry)  # exact tier match
        distance = min(abs(resolved_value - low), abs(resolved_value - high))
        if best_distance is None or distance < best_distance:
            best, best_distance = entry, distance

    return to_pool_mod(best or candidates[0])
