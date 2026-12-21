"""Decode Path of Building export codes (and pobb.in links) into a Build.

Format: url-safe base64 -> zlib -> XML. Element and attribute names follow
PathOfBuilding-PoE2 (Modules/Build.lua, Classes/ItemsTab.lua, SkillsTab.lua,
PassiveSpec.lua). Only values present in the export are reported; passive
node names and any calculation PoB did not export are marked unsupported.
"""
import base64
import binascii
import re
import xml.etree.ElementTree as ET
import zlib
from urllib.parse import urlparse

import requests

from app.builds.model import Build, BuildItem, Gem, SkillGroup

USER_AGENT = "poe2-stash-assistant"
POBB_HOST = "pobb.in"
FETCH_TIMEOUT_SECONDS = 10
MAX_DECODED_BYTES = 20 * 1024 * 1024
POBB_PATH = re.compile(r"^/(?:u/[^/]+/)?[A-Za-z0-9_-]+/?(?:raw)?$")

GUIDE_SITE_MESSAGE = "Open the guide, copy its Path of Building code and paste it here."


class BuildImportError(ValueError):
    """Bad or unsupported import input; the message is shown to the user."""


# ---------------------------------------------------------------- decoding

def decode_code(code: str) -> str:
    """Return the XML text inside a PoB export code."""
    cleaned = re.sub(r"\s+", "", code or "")
    if not cleaned:
        raise BuildImportError("Paste a Path of Building code or a pobb.in link.")
    cleaned = cleaned.replace("-", "+").replace("_", "/")
    cleaned += "=" * (-len(cleaned) % 4)
    try:
        compressed = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError):
        raise BuildImportError("That is not a valid Path of Building code (it is not base64).") from None
    try:
        decompressor = zlib.decompressobj()
        xml_bytes = decompressor.decompress(compressed, MAX_DECODED_BYTES)
        too_big = bool(decompressor.unconsumed_tail)
    except zlib.error:
        raise BuildImportError("That code could not be decompressed. It may be truncated or not a Path of Building code.") from None
    if too_big:
        raise BuildImportError("The decoded build is too large to import.")
    return xml_bytes.decode("utf-8", errors="replace")


def encode_code(xml_text: str) -> str:
    """Inverse of decode_code; used by tests and tooling."""
    packed = base64.b64encode(zlib.compress(xml_text.encode("utf-8")))
    return packed.decode("ascii").replace("+", "-").replace("/", "_")


# ---------------------------------------------------------------- items

_MOD_PREFIX = re.compile(r"^(?:\{[^}]*\})+")
_HEADER_LINE = re.compile(r"^([A-Za-z][A-Za-z ]*?):\s*(.*)$")
_KNOWN_HEADERS = {
    "Unique ID", "Item Level", "Quality", "Sockets", "Rune", "LevelReq", "Requires Level",
    "Requires Class", "Implicits", "Variant", "Selected Variant", "Armour", "Evasion",
    "Energy Shield", "Ward", "Corrupted", "Mirrored", "Crafted", "Prefix", "Suffix",
    "Radius", "Limited to", "Catalyst", "CatalystQuality", "League", "Source",
    "Has Alt Variant", "Has Alt Variant Two", "Has Alt Variant Three", "Selected Alt Variant",
    "Selected Alt Variant Two", "Selected Alt Variant Three", "Talisman Tier", "Cluster Jewel Skill",
}


def _clean_mod(line: str) -> str:
    return _MOD_PREFIX.sub("", line).strip()


def _is_header(line: str) -> bool:
    m = _HEADER_LINE.match(line)
    return bool(m) and m.group(1) in _KNOWN_HEADERS and not line.startswith("{")


def parse_item_text(text: str, slot: str = "") -> BuildItem:
    """Parse PoB's item text (Rarity, name, base, header lines, implicits, explicits)."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    item = BuildItem(slot=slot, raw=text.strip())
    if not lines:
        return item
    idx = 0
    if lines[0].startswith("Rarity:"):
        item.rarity = lines[0].split(":", 1)[1].strip().title()
        idx = 1
    # Name and base lines: everything before the first header or mod line.
    heads = []
    while idx < len(lines) and len(heads) < 2:
        if _is_header(lines[idx]) or lines[idx].startswith("{"):
            break
        heads.append(lines[idx])
        idx += 1
    if len(heads) == 2:
        item.name, item.base = heads
    elif heads:
        item.name = heads[0]
        if item.rarity == "Normal":
            item.base = heads[0]

    implicit_count = 0
    mods: list[str] = []
    for line in lines[idx:]:
        if _is_header(line):
            key, value = _HEADER_LINE.match(line).groups()
            if key == "Item Level":
                digits = re.match(r"\d+", value)
                item.item_level = int(digits.group()) if digits else None
            elif key == "Implicits":
                implicit_count = int(value) if value.isdigit() else 0
            continue
        if re.match(r"^Requires\b", line):
            continue
        cleaned = _clean_mod(line)
        if cleaned:
            mods.append(cleaned)
    item.implicits, item.explicits = mods[:implicit_count], mods[implicit_count:]
    return item


# ---------------------------------------------------------------- XML parse

def _int(value, default=None):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _is_support(gem: ET.Element) -> bool:
    skill_id = gem.get("skillId") or ""
    name = gem.get("nameSpec") or ""
    return skill_id.startswith("Support") or bool(re.search(r"\bSupport\b", name))


def _parse_skills(root: ET.Element) -> list[SkillGroup]:
    skills_el = root.find("Skills")
    if skills_el is None:
        return []
    container = skills_el
    skill_sets = skills_el.findall("SkillSet")
    if skill_sets:
        active = skills_el.get("activeSkillSet")
        container = next((s for s in skill_sets if s.get("id") == active), skill_sets[0])
    groups = []
    for skill in container.findall("Skill"):
        group = SkillGroup(
            label=skill.get("label") or "",
            slot=skill.get("slot") or "",
            enabled=skill.get("enabled", "true") != "false",
        )
        for gem in skill.findall("Gem"):
            name = gem.get("nameSpec") or gem.get("skillId") or ""
            if name:
                group.gems.append(Gem(name=name, level=_int(gem.get("level")),
                                      quality=_int(gem.get("quality")), support=_is_support(gem)))
        groups.append(group)
    return groups


def _parse_items(root: ET.Element) -> list[BuildItem]:
    items_el = root.find("Items")
    if items_el is None:
        return []
    by_id = {el.get("id"): (el.text or "") for el in items_el.findall("Item")}
    item_sets = items_el.findall("ItemSet")
    if item_sets:
        active = items_el.get("activeItemSet")
        chosen = next((s for s in item_sets if s.get("id") == active), item_sets[0])
        slot_nodes = chosen.findall("Slot")
    else:
        slot_nodes = items_el.findall("Slot")
    items = []
    for node in slot_nodes:
        item_id = node.get("itemId") or ""
        if item_id and item_id != "0" and item_id in by_id:
            items.append(parse_item_text(by_id[item_id], node.get("name") or ""))
    return items


def _parse_tree(root: ET.Element) -> dict:
    tree_el = root.find("Tree")
    if tree_el is None:
        return {}
    specs = tree_el.findall("Spec")
    if not specs:
        return {}
    active = _int(tree_el.get("activeSpec"), 1)
    spec = specs[active - 1] if 1 <= active <= len(specs) else specs[0]
    return {
        "version": spec.get("treeVersion") or "",
        "title": spec.get("title") or "",
        "nodes": [int(n) for n in re.findall(r"\d+", spec.get("nodes") or "")],
        "mastery_effects": spec.get("masteryEffects") or "",
    }


def _parse_stats(build_el: ET.Element) -> dict:
    stats = {}
    for el in build_el.findall("PlayerStat"):
        name = el.get("stat")
        try:
            number = float(el.get("value"))
        except (TypeError, ValueError):
            continue
        if name:
            stats[name] = number
    return stats


def _requirements(stats: dict) -> dict:
    if not stats:
        return {}
    return {
        "str": stats.get("Str"), "dex": stats.get("Dex"), "int": stats.get("Int"),
        "resists": {
            "fire": stats.get("FireResist"), "cold": stats.get("ColdResist"),
            "lightning": stats.get("LightningResist"), "chaos": stats.get("ChaosResist"),
        },
    }


def _main_skill(groups: list[SkillGroup], index: int) -> str:
    candidates = [groups[index - 1]] if 1 <= index <= len(groups) else []
    candidates += [g for g in groups if g.enabled]
    for group in candidates:
        for gem in group.gems:
            if not gem.support:
                return gem.name
    return ""


def parse_xml(xml_text: str, source: dict | None = None) -> Build:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise BuildImportError("The code decoded, but its contents are not Path of Building XML.") from None
    if root.tag not in ("PathOfBuilding2", "PathOfBuilding"):
        raise BuildImportError("The code decoded, but it is not a Path of Building build.")
    build_el = root.find("Build")
    if build_el is None:
        raise BuildImportError("The Path of Building code has no build data.")

    groups = _parse_skills(root)
    tree = _parse_tree(root)
    stats = _parse_stats(build_el)
    build = Build(
        name=(tree.get("title") or "").strip(),
        class_name=build_el.get("className") or "",
        ascendancy=build_el.get("ascendClassName") or "",
        level=_int(build_el.get("level")),
        skills=groups,
        items=_parse_items(root),
        tree=tree,
        stats=stats,
        requirements=_requirements(stats),
        source=source or {"type": "code", "ref": ""},
    )
    build.main_skill = _main_skill(groups, _int(build_el.get("mainSocketGroup"), 0))
    if not build.name:
        build.name = f"{build.ascendancy or build.class_name} {build.main_skill}".strip() or "Imported build"

    unsupported = ["Passive node names are not resolved (needs the passive tree data); only allocated node ids are kept."]
    if stats:
        unsupported.append("Damage and defence figures are the values stored in the export, not recalculated here.")
    else:
        unsupported.append("Offensive and defensive calculations: this export has no stored stats. Open the build in Path of Building and re-export.")
    if not build.items:
        unsupported.append("No equipped items were found in this export.")
    build.unsupported = unsupported
    return build


def import_code(code: str, source: dict | None = None) -> Build:
    return parse_xml(decode_code(code), source or {"type": "code", "ref": ""})


# ---------------------------------------------------------------- pobb.in

def _pobb_raw_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in (POBB_HOST, "www." + POBB_HOST) and parsed.scheme in ("http", "https") and POBB_PATH.match(parsed.path):
        path = parsed.path.rstrip("/")
        if path.endswith("/raw"):
            path = path[: -len("/raw")]
        return f"https://{POBB_HOST}{path}/raw"
    raise BuildImportError(GUIDE_SITE_MESSAGE)


def fetch_pobbin(url: str) -> str:
    raw_url = _pobb_raw_url(url)
    try:
        resp = requests.get(raw_url, headers={"User-Agent": USER_AGENT}, timeout=FETCH_TIMEOUT_SECONDS)
    except requests.RequestException:
        raise BuildImportError("Could not reach pobb.in. Check your connection, or paste the Path of Building code instead.") from None
    if resp.status_code == 404:
        raise BuildImportError("pobb.in has no build at that link.")
    if resp.status_code != 200:
        raise BuildImportError(f"pobb.in answered with status {resp.status_code}. Paste the Path of Building code instead.")
    return resp.text


def _is_url(value: str) -> bool:
    return bool(re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I))


def xml_for_input(text: str) -> str:
    """Return the PoB XML for a code or a pobb.in link, without parsing.

    Used by the optional LuaJIT calculations (app/builds/calcs.py), which
    need the raw XML rather than a parsed Build. The pobb.in raw endpoint
    serves a base64 export code, so it is decoded here as well.
    """
    value = (text or "").strip()
    if _is_url(value):
        return decode_code(fetch_pobbin(value))
    return decode_code(value)


def import_input(text: str) -> Build:
    """Entry point: a PoB code or a pobb.in URL."""
    value = (text or "").strip()
    is_url = _is_url(value)
    return parse_xml(
        xml_for_input(value),
        {"type": "pobb.in" if is_url else "code", "ref": value if is_url else ""},
    )
