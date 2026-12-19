"""Manual character profile + pasted-item parsing.

GGG's public APIs (the same no-login ones the stash scanner and trade
pricer use) don't expose PoE2 character data at all -- confirmed live on
2026-12-19: the legacy character-window endpoints only ever return PoE1
("pc" realm) characters regardless of the realm parameter, and the
official character endpoint is OAuth-only. So "character-aware crafting"
here works from what you tell it directly: your class/ascendancy, and the
item you're replacing (paste its in-game item text, Ctrl+C on the item).

Class/ascendancy roster confirmed live against Maxroll's PoE2 1.0 class
overview (maxroll.gg/poe2/resources/poe-2-class-overview, updated
2026-12-17, matching the "Conquerors of Wraeclast 1.0" league this app
already reads from the trade API) -- not guessed. Two more classes
(Marauder, Templar) are announced but not yet playable as of 1.0.
"""
import re
from dataclasses import dataclass, field

CLASSES: dict[str, dict] = {
    "Warrior": {"attributes": ["Strength"], "ascendancies": ["Warbringer", "Titan", "Smith of Kitava"]},
    "Huntress": {"attributes": ["Dexterity"], "ascendancies": ["Amazon", "Ritualist", "Spirit Walker"]},
    "Sorceress": {"attributes": ["Intelligence"], "ascendancies": ["Stormweaver", "Chronomancer", "Disciple of Varashta"]},
    "Mercenary": {"attributes": ["Strength", "Dexterity"], "ascendancies": ["Witchhunter", "Gemling Legionnaire", "Tactician"]},
    "Monk": {"attributes": ["Intelligence", "Dexterity"], "ascendancies": ["Invoker", "Acolyte of Chayula", "Martial Artist"]},
    "Druid": {"attributes": ["Strength", "Intelligence"], "ascendancies": ["Shaman", "Oracle"]},
    "Ranger": {"attributes": ["Dexterity"], "ascendancies": ["Deadeye", "Pathfinder"]},
    "Witch": {"attributes": ["Intelligence"], "ascendancies": ["Infernalist", "Blood Mage"]},
    "Duelist": {"attributes": ["Strength", "Dexterity"], "ascendancies": ["Master at Arms", "Knight"]},
    "Shadow": {"attributes": ["Intelligence", "Dexterity"], "ascendancies": ["Assassin", "Infiltrator"]},
}

# A transparent, documented heuristic -- NOT a claim about any specific
# build's actual priorities. Attribute -> stat keywords that are generally
# valuable for classes built around it. Used only to sort "which eligible
# mod is more likely to matter to you" higher in the crafting UI; every
# mod is still shown, nothing is hidden.
ATTRIBUTE_PRIORITY_KEYWORDS = {
    "Strength": ["life", "armour", "physical damage", "melee"],
    "Dexterity": ["evasion", "accuracy", "attack speed", "critical", "dexterity"],
    "Intelligence": ["energy shield", "spell damage", "mana", "cast speed", "intelligence"],
}
UNIVERSAL_PRIORITY_KEYWORDS = ["resistance", "life", "maximum life"]


@dataclass
class CharacterProfile:
    class_name: str
    ascendancy: str | None = None

    @property
    def priority_keywords(self) -> list[str]:
        attrs = CLASSES.get(self.class_name, {}).get("attributes", [])
        keywords = list(UNIVERSAL_PRIORITY_KEYWORDS)
        for attr in attrs:
            keywords.extend(ATTRIBUTE_PRIORITY_KEYWORDS.get(attr, []))
        return keywords


@dataclass
class ParsedClipboardItem:
    item_class: str | None
    rarity: str | None
    name: str | None
    base_type: str | None
    quality: int | None
    item_level: int | None
    requirements: dict
    sockets: str | None
    mod_lines: list[str]
    corrupted: bool

    def numeric_stats(self) -> dict[str, float]:
        """Very rough stat extraction for comparison purposes: scans mod
        lines for a handful of universally-relevant numbers (total life,
        total resistances, armour/evasion/ES). Good enough to say "this
        candidate has more life than what you're wearing", not a full mod
        parser.
        """
        totals: dict[str, float] = {}
        patterns = {
            "life": r"\+?(\d+)\s+to\s+(?:maximum\s+)?life",
            "fire_resistance": r"\+?(\d+)%?\s+to\s+fire resistance",
            "cold_resistance": r"\+?(\d+)%?\s+to\s+cold resistance",
            "lightning_resistance": r"\+?(\d+)%?\s+to\s+lightning resistance",
            "chaos_resistance": r"\+?(\d+)%?\s+to\s+chaos resistance",
            "armour": r"\+?(\d+)\s+to\s+armour",
            "evasion": r"\+?(\d+)\s+to\s+evasion",
            "energy_shield": r"\+?(\d+)\s+to\s+(?:maximum\s+)?energy shield",
        }
        joined = "\n".join(self.mod_lines).lower()
        for key, pattern in patterns.items():
            total = 0.0
            for match in re.finditer(pattern, joined):
                total += float(match.group(1))
            if total:
                totals[key] = total
        return totals


def parse_clipboard_item(raw_text: str) -> ParsedClipboardItem:
    """Parses PoE's Ctrl+C item-copy text format. Resilient to the common
    variants (rare with name+basetype, magic/normal with one type line,
    missing sockets/quality blocks) but this is not a full implementation
    of every edge case GGG's client can produce -- unparseable sections
    are simply left out rather than guessed at.
    """
    blocks = [b.strip() for b in raw_text.strip().split("--------") if b.strip()]
    if not blocks:
        raise ValueError("Empty or unrecognised item text.")

    header_lines = [l.strip() for l in blocks[0].splitlines() if l.strip()]
    item_class = rarity = name = base_type = None
    text_lines = []
    for line in header_lines:
        if line.startswith("Item Class:"):
            item_class = line.split(":", 1)[1].strip()
        elif line.startswith("Rarity:"):
            rarity = line.split(":", 1)[1].strip()
        else:
            text_lines.append(line)
    if len(text_lines) >= 2:
        name, base_type = text_lines[0], text_lines[1]
    elif len(text_lines) == 1:
        base_type = text_lines[0]

    quality = item_level = None
    requirements: dict = {}
    sockets = None
    mod_lines: list[str] = []
    corrupted = False

    for block in blocks[1:]:
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if not lines:
            continue
        if lines[0].startswith("Requirements"):
            for line in lines[1:]:
                if ":" not in line:
                    continue
                key, _, value = line.partition(":")
                num_match = re.search(r"\d+", value)
                if num_match:
                    requirements[key.strip().lower()] = int(num_match.group())
            continue
        if lines[0].startswith("Sockets:"):
            sockets = lines[0].split(":", 1)[1].strip()
            continue
        if lines[0].startswith("Item Level:"):
            m = re.search(r"\d+", lines[0])
            item_level = int(m.group()) if m else None
            continue
        if len(lines) == 1 and lines[0].strip().lower() == "corrupted":
            corrupted = True
            continue
        if len(lines) == 1 and lines[0].strip().lower() in ("unidentified",):
            continue

        matched_quality = False
        for line in lines:
            if line.startswith("Quality:"):
                m = re.search(r"\d+", line)
                if m:
                    quality = int(m.group())
                matched_quality = True
        if matched_quality:
            continue

        # Anything left (not Requirements/Sockets/Item Level/Quality/Corrupted)
        # is treated as implicit/explicit mod text.
        mod_lines.extend(lines)

    return ParsedClipboardItem(
        item_class=item_class, rarity=rarity, name=name, base_type=base_type,
        quality=quality, item_level=item_level, requirements=requirements,
        sockets=sockets, mod_lines=mod_lines, corrupted=corrupted,
    )


def compare_items(current: ParsedClipboardItem, candidate_stats: dict[str, float]) -> dict:
    """Side-by-side numeric comparison for the handful of stats
    numeric_stats() extracts. Returns per-stat deltas; anything not found
    on either side is omitted rather than assumed to be zero.
    """
    current_stats = current.numeric_stats()
    all_keys = set(current_stats) | set(candidate_stats)
    deltas = {}
    for key in all_keys:
        cur = current_stats.get(key)
        new = candidate_stats.get(key)
        if cur is None and new is None:
            continue
        deltas[key] = {"current": cur, "candidate": new, "delta": (new or 0) - (cur or 0)}
    return deltas
