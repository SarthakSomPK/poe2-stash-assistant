"""Beginner-friendly presentation layer: maps the internal Action enum
(kept stable so nothing upstream has to change) to a clearer label, plus a
full explanation of what you get and why it beats the alternatives.
Internal code and tests keep using Action.VENDOR etc.; only the UI-facing
text changes here.
"""
from app.domain.models import Action

ACTION_DISPLAY = {
    Action.SELL: {
        "label": "Sell on the trade site",
        "what_you_get": "Currency, paid by another player once it sells.",
        "why": "This item is worth more to another player than any vendor, disenchant or salvage outcome would give you.",
    },
    Action.SELL_IMMEDIATELY: {
        "label": "Sell now, don't wait",
        "what_you_get": "Currency, likely at or near today's asking price.",
        "why": "High value and/or a market that can move -- listing it and waiting risks the price dropping before it sells.",
    },
    Action.CRAFT: {
        "label": "Worth crafting further",
        "what_you_get": "A more valuable finished item, for a currency cost. The crafting plan shows it, or says it is unknown.",
        "why": "It has an open modifier slot and existing rolls worth building on -- selling as-is would leave value on the table.",
    },
    Action.DISENCHANT: {
        "label": "Break down for crafting dust (Disenchant)",
        "what_you_get": "Crafting currency/essence dust, consistent with this item's rarity and mod count.",
        "why": "Not worth a trade listing, but its rarity/mods still convert to something -- better than a flat vendor sale.",
    },
    Action.SALVAGE: {
        "label": "Salvage for materials",
        "what_you_get": "Base crafting materials (e.g. scrap, currency shards) tied to the item's base type.",
        "why": "The specific materials this breaks down into are worth more to you than the item itself.",
    },
    Action.VENDOR: {
        "label": "Sell to NPC (Gold)",
        "what_you_get": "A small amount of gold from the in-game vendor, instantly, no listing required.",
        "why": "Below the threshold where listing, disenchanting or salvaging would be worth the effort -- a vendor sale clears inventory space for free.",
    },
    Action.KEEP: {
        "label": "Keep for now",
        "what_you_get": "Nothing yet -- it stays in your stash.",
        "why": "Could still be useful (a build-relevant base, an unpriced item worth checking manually) -- selling or destroying it now would be premature.",
    },
    Action.USE: {
        "label": "Use it",
        "what_you_get": "A direct upgrade or utility item for your character.",
        "why": "More valuable equipped than sold or broken down.",
    },
    Action.HOLD: {
        "label": "Hold for a better price",
        "what_you_get": "Potentially more currency later than selling right now.",
        "why": "High value but few current buyers -- a thin market means the first offer isn't necessarily a good one.",
    },
    Action.UPGRADE: {
        "label": "Upgrade candidate",
        "what_you_get": "A meaningful improvement if equipped.",
        "why": "Compares favourably to what's currently equipped in this slot.",
    },
    Action.REFORGE: {
        "label": "Reforge",
        "what_you_get": "A re-rolled version of this item via a reforging bench/currency.",
        "why": "The base is worth keeping but the current rolls aren't -- reforging is cheaper than starting over.",
    },
}


def describe_action(action: Action) -> dict:
    return ACTION_DISPLAY.get(action, {"label": action.value, "what_you_get": "", "why": ""})
