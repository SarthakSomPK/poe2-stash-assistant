"""In-memory crafting sessions: one per "crafting workstation" conversation
with a single item. Kept in a process-wide dict rather than a database --
this is a personal, single-user local tool and a dev-server restart losing
in-progress sessions is an acceptable tradeoff for the simplicity (see
README). Each session holds the item's current state plus the history of
steps taken, so the UI can render the path through the decision tree so
far and recompute the *remaining* tree fresh from wherever the item
actually ended up -- exactly the "tell it what really happened, it
replans" behaviour the brief asked for.
"""
import uuid
from dataclasses import dataclass, field
from typing import Optional

from app.clients.ninja_client import PriceIndex
from app.domain.character import CharacterProfile
from app.domain.crafting_engine import (
    ActionResult,
    CraftItemState,
    RolledMod,
    simulate_add_mod,
    simulate_annulment,
    simulate_divine,
)
from app.domain.mod_data import eligible_mods, get_base_type, match_item_mod

ADD_MOD_CURRENCIES = {
    "Normal": ["Orb of Transmutation"],
    "Magic": ["Orb of Augmentation", "Regal Orb"],
    "Rare": ["Exalted Orb"],
}


@dataclass
class CraftingStep:
    action: str
    target_mod_id: Optional[str]
    result_label: str
    cost_chaos: float


@dataclass
class CraftingSession:
    id: str
    state: CraftItemState
    priority_keywords: list[str]
    history: list[CraftingStep] = field(default_factory=list)


_SESSIONS: dict[str, CraftingSession] = {}


def create_session(
    base_type: str, ilvl: int, rarity: str,
    prefixes: list[dict], suffixes: list[dict],
    character: Optional[CharacterProfile] = None,
) -> CraftingSession:
    base_info = get_base_type(base_type)
    tags = base_info["tags"] if base_info else []
    state = CraftItemState(
        base_type=base_type, tags=tags, ilvl=ilvl, rarity=rarity,
        prefixes=[RolledMod(**p) for p in prefixes],
        suffixes=[RolledMod(**s) for s in suffixes],
    )
    session = CraftingSession(
        id=str(uuid.uuid4()),
        state=state,
        priority_keywords=character.priority_keywords if character else [],
    )
    _SESSIONS[session.id] = session
    return session


def get_session(session_id: str) -> Optional[CraftingSession]:
    return _SESSIONS.get(session_id)


def create_session_from_item(
    base_type: str, ilvl: int, rarity: str, corrupted: bool,
    explicit_mods: list[dict], character: Optional[CharacterProfile] = None,
) -> tuple[CraftingSession, list[dict]]:
    """Carries a scanned stash item's real existing mods into a new
    crafting session, instead of starting from a blank base. Each mod's
    affix type comes from the trade API's own tier code (e.g. "P6" / "S4"
    -- first letter is Prefix/Suffix, straight from GGG's data, not a
    guess); its mod-pool id/groups come from best-effort text matching
    (mod_data.match_item_mod) so future rolls correctly respect its
    modifier group. A mod that can't be matched to the pool (different
    patch, or a stat this app's datamine doesn't cover) is still carried
    over as an unmatched/custom mod -- it still occupies a slot, it just
    can't block its own group from re-rolling. The match report lets the
    caller tell the player which mods carried over exactly.
    """
    base_info = get_base_type(base_type)
    tags = base_info["tags"] if base_info else []

    prefixes: list[RolledMod] = []
    suffixes: list[RolledMod] = []
    match_report: list[dict] = []

    for mod in explicit_mods:
        text = mod.get("text", "")
        tier = mod.get("tier") or ""
        matched = match_item_mod(tags, text) if tags else None

        if tier[:1] == "P":
            generation_type = "prefix"
        elif tier[:1] == "S":
            generation_type = "suffix"
        elif matched:
            generation_type = matched.generation_type
        else:
            generation_type = "prefix"  # unknown -- a documented best-effort default, not a real signal

        rolled = RolledMod(
            mod_id=matched.id if matched else f"custom:{text}",
            text=text, generation_type=generation_type,
            groups=matched.groups if matched else [],
        )
        (prefixes if generation_type == "prefix" else suffixes).append(rolled)
        match_report.append({"text": text, "matched": matched is not None, "mod_id": rolled.mod_id})

    state = CraftItemState(
        base_type=base_type, tags=tags, ilvl=ilvl, rarity=rarity,
        prefixes=prefixes, suffixes=suffixes, corrupted=corrupted,
    )
    session = CraftingSession(
        id=str(uuid.uuid4()), state=state,
        priority_keywords=character.priority_keywords if character else [],
    )
    _SESSIONS[session.id] = session
    return session, match_report


def available_actions(state: CraftItemState) -> list[str]:
    actions = []
    if state.corrupted:
        return []
    if state.rarity == "Normal":
        actions.append("Orb of Transmutation")
    elif state.rarity == "Magic":
        if state.open_prefix_slots + state.open_suffix_slots > 0:
            actions.append("Orb of Augmentation")
        actions.append("Regal Orb")
    elif state.rarity == "Rare":
        if state.open_prefix_slots + state.open_suffix_slots > 0:
            actions.append("Exalted Orb")
        if state.prefixes or state.suffixes:
            actions.append("Chaos Orb")
            actions.append("Orb of Annulment")
            actions.append("Divine Orb")
            actions.append("Essence")
    return actions


def simulate_session_action(
    session: CraftingSession, action: str, price_index: PriceIndex, target_mod_id: Optional[str] = None
) -> ActionResult:
    state = session.state
    if action == "Orb of Annulment":
        return simulate_annulment(state, price_index)
    if action == "Divine Orb":
        return simulate_divine(state, price_index)
    if action == "Chaos Orb":
        # A Chaos Orb on a rare re-rolls one random existing mod. We model
        # this as "remove one at random" (exact odds, same as Annulment)
        # composed with "add one back" (estimated pool odds) -- shown as
        # two linked steps rather than collapsed into one number, so the
        # real/estimated split stays visible.
        return simulate_annulment(state, price_index)
    if action == "Essence":
        if not target_mod_id:
            return ActionResult("Essence", 0, [], None, None, notes=["Pick a target mod for the Essence to guarantee -- otherwise it's just an Augment/Regal-equivalent without targeting."])
        pool = eligible_mods(state.tags, state.ilvl, "prefix", state.occupied_groups) + eligible_mods(state.tags, state.ilvl, "suffix", state.occupied_groups)
        hit = next((m for m in pool if m.id == target_mod_id), None)
        cost = price_index.chaos_per_unit("Essence")
        cost_note = [] if cost is not None else ["poe.ninja prices essences per-tier, not as one generic 'Essence' -- cost shown as untracked here; check the specific essence's price yourself."]
        cost = round(cost, 2) if cost is not None else None
        if not hit:
            return ActionResult("Essence", cost, [], None, None, notes=["That mod isn't eligible on this item right now -- an Essence can't guarantee something outside the real eligible pool."] + cost_note)
        from app.domain.crafting_engine import OutcomeBranch
        return ActionResult(
            "Essence", cost,
            [OutcomeBranch("Guaranteed", 1.0, f"Guarantees: {hit.text}", is_target_hit=True)],
            expected_attempts_for_target=1.0, worst_case_attempts_for_target=1,
            notes=["Essences guarantee their matched mod by their own mechanic -- this is exact, not pool-based."] + cost_note,
        )
    # Transmutation / Augmentation / Regal / Exalted all share the same
    # "add one random mod from the eligible pool" primitive.
    return simulate_add_mod(state, action, price_index, target_mod_id=target_mod_id, priority_keywords=session.priority_keywords)


def commit_step(session: CraftingSession, action: str, resulting_mod_id: Optional[str], resulting_text: Optional[str], cost_chaos: float) -> None:
    """Record what actually happened in-game and mutate the session's item
    state to match, so the next call's available actions/tree reflect
    reality rather than a prediction.
    """
    state = session.state

    if action == "Orb of Annulment" or (action == "Chaos Orb" and resulting_mod_id and resulting_mod_id.startswith("remove:")):
        real_id = resulting_mod_id.split("remove:", 1)[-1] if resulting_mod_id else None
        state.prefixes = [m for m in state.prefixes if m.mod_id != real_id]
        state.suffixes = [m for m in state.suffixes if m.mod_id != real_id]
        session.history.append(CraftingStep(action, real_id, f"Removed {resulting_text or real_id}", cost_chaos))
        return

    if action == "Divine Orb":
        session.history.append(CraftingStep(action, None, "Re-rolled numeric values", cost_chaos))
        return

    if action == "Regal Orb" and state.rarity == "Magic":
        state.rarity = "Rare"
    elif action == "Orb of Transmutation" and state.rarity == "Normal":
        state.rarity = "Magic"

    if resulting_mod_id or resulting_text:
        pool = eligible_mods(state.tags, state.ilvl, "prefix", state.occupied_groups) + eligible_mods(state.tags, state.ilvl, "suffix", state.occupied_groups)
        matched = next((m for m in pool if m.id == resulting_mod_id), None)
        if matched:
            new_mod = RolledMod(mod_id=matched.id, text=matched.text, groups=matched.groups, generation_type=matched.generation_type)
        else:
            new_mod = RolledMod(mod_id=resulting_mod_id or "custom", text=resulting_text or "(unmatched mod)", groups=[], generation_type="prefix")
        if new_mod.generation_type == "suffix":
            state.suffixes.append(new_mod)
        else:
            state.prefixes.append(new_mod)
        session.history.append(CraftingStep(action, new_mod.mod_id, f"Added {new_mod.text}", cost_chaos))
    else:
        session.history.append(CraftingStep(action, None, "Applied with no specific mod recorded", cost_chaos))
