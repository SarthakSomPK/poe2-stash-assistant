"""Turns a raw trade2 `fetch` result entry into our own Item model.

Verified against live PoE2 trade API responses (December 2026): rarity,
ilvl, identified, note, properties, requirements, implicitMods/explicitMods
(each with a human-readable `description` and a `hash`/`stat_id`), sockets
(only present when the item has any), and a `listing` block with the
account name, stash tab name, price, and index timestamp.

Quirk worth knowing: a priced *stash tab* (not just a priced item) is a
real pattern players use -- the tab itself is named e.g. "~price 1
transmute" or "~b/o 2 chaos", meaning every unpriced item inside inherits
that price. We fall back to parsing the tab name when the item has no
`note` of its own.
"""
import re
from typing import Optional

from app.domain.models import Item, ModLine

_PRICE_NOTE_RE = re.compile(
    r"~(?:price|b/o)\s+(?P<amount>[\d.]+)\s+(?P<currency>[a-zA-Z0-9\-]+)"
)


def parse_price_note(note: Optional[str]) -> tuple[Optional[float], Optional[str]]:
    if not note:
        return None, None
    match = _PRICE_NOTE_RE.search(note)
    if not match:
        return None, None
    return float(match.group("amount")), match.group("currency")


def _parse_mod_lines(raw_mods: list[dict]) -> list[ModLine]:
    lines = []
    for mod in raw_mods or []:
        description = mod.get("description", "")
        stat_id = mod.get("hash", "")
        tier = None
        level = None
        inner_mods = mod.get("mods") or []
        if inner_mods:
            tier = inner_mods[0].get("tier")
            level = inner_mods[0].get("level")
        lines.append(ModLine(text=description, stat_ids=[stat_id] if stat_id else [], tier=tier, level=level))
    return lines


def _parse_quality(properties: list[dict]) -> Optional[int]:
    for prop in properties or []:
        name = (prop.get("name") or "").lower()
        if "quality" in name:
            values = prop.get("values") or []
            if values and values[0]:
                raw = str(values[0][0]).strip("+%")
                try:
                    return int(float(raw))
                except ValueError:
                    return None
    return None


def parse_fetch_entry(entry: dict) -> Item:
    raw_item = entry["item"]
    listing = entry.get("listing") or {}

    note = raw_item.get("note")
    note_amount, note_currency = parse_price_note(note)

    # Fall back to a priced stash-tab name when the item itself has no note.
    stash = listing.get("stash") or {}
    stash_name = stash.get("name")
    if note_amount is None and stash_name:
        tab_amount, tab_currency = parse_price_note(stash_name)
        if tab_amount is not None:
            note_amount, note_currency = tab_amount, tab_currency

    listing_price = listing.get("price") or {}
    price_amount = listing_price.get("amount", note_amount)
    price_currency = listing_price.get("currency", note_currency)

    sockets = raw_item.get("sockets") or []

    return Item(
        id=raw_item["id"],
        name=raw_item.get("name") or raw_item.get("typeLine", ""),
        type_line=raw_item.get("typeLine", ""),
        base_type=raw_item.get("baseType", raw_item.get("typeLine", "")),
        rarity=raw_item.get("rarity", "Normal"),
        identified=bool(raw_item.get("identified", True)),
        ilvl=int(raw_item.get("ilvl", 0)),
        corrupted=bool(raw_item.get("corrupted", False)),
        quality=_parse_quality(raw_item.get("properties", [])),
        sockets=len(sockets),
        stack_size=raw_item.get("stackSize"),
        implicit_mods=_parse_mod_lines(raw_item.get("implicitMods", [])),
        explicit_mods=_parse_mod_lines(raw_item.get("explicitMods", [])),
        note=note,
        icon=raw_item.get("icon"),
        stash_tab_name=stash_name,
        listed_price_amount=price_amount,
        listed_price_currency=price_currency,
        indexed_at=listing.get("indexed"),
    )


def parse_fetch_results(entries: list[dict]) -> list[Item]:
    return [parse_fetch_entry(e) for e in entries if e.get("item")]
