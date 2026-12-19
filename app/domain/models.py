"""Core data shapes shared across the parser, classifier, crafting advisor
and the API layer. Deliberately plain dataclasses (no ORM, no pydantic) --
this is a small personal tool, not a service with a schema migration story.
"""
from dataclasses import dataclass, field
from enum import Enum


class Action(str, Enum):
    SELL = "SELL"
    SELL_IMMEDIATELY = "SELL_IMMEDIATELY"
    CRAFT = "CRAFT"
    DISENCHANT = "DISENCHANT"
    SALVAGE = "SALVAGE"
    VENDOR = "VENDOR"
    KEEP = "KEEP"
    USE = "USE"
    HOLD = "HOLD_FOR_PRICE_INCREASE"
    UPGRADE = "UPGRADE"
    REFORGE = "REFORGE"


# UI colour coding per the spec: green=sell, purple=craft, gold=high-value,
# blue=keep/use, red=disenchant/salvage/vendor, orange=high-risk opportunity.
ACTION_COLOR = {
    Action.SELL: "green",
    Action.SELL_IMMEDIATELY: "green",
    Action.CRAFT: "purple",
    Action.DISENCHANT: "red",
    Action.SALVAGE: "red",
    Action.VENDOR: "red",
    Action.KEEP: "blue",
    Action.USE: "blue",
    Action.HOLD: "gold",
    Action.UPGRADE: "gold",
    Action.REFORGE: "orange",
}


@dataclass
class ModLine:
    text: str
    stat_ids: list[str] = field(default_factory=list)
    tier: str | None = None
    level: int | None = None


@dataclass
class Item:
    id: str
    name: str
    type_line: str
    base_type: str
    rarity: str  # Normal | Magic | Rare | Unique | Currency | ...
    identified: bool
    ilvl: int
    corrupted: bool
    quality: int | None
    sockets: int
    stack_size: int | None
    implicit_mods: list[ModLine]
    explicit_mods: list[ModLine]
    note: str | None  # the raw "~price X currency" note, if any
    icon: str | None

    # listing / stash context (None for items not sourced from a trade listing)
    stash_tab_name: str | None = None
    listed_price_amount: float | None = None
    listed_price_currency: str | None = None
    indexed_at: str | None = None

    @property
    def total_explicit_count(self) -> int:
        return len(self.explicit_mods)


@dataclass
class PriceEstimate:
    chaos_value: float | None = None
    divine_value: float | None = None
    source: str = "unknown"  # "poe.ninja" | "trade_comparables" | "listed_price" | "none"
    confidence: str = "low"  # "high" | "medium" | "low" | "uncertain"
    listing_count: int | None = None
    comparable_ids: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class CraftingStrategy:
    name: str  # "Budget" | "Balanced" | "High-End"
    steps: list[str]
    currency_cost_chaos: float
    success_probability: str  # qualitative bucket, see crafting.py docstring
    expected_sell_price_chaos: float | None
    expected_profit_chaos: float | None
    risk_level: str  # "Low" | "Medium" | "High"
    notes: list[str] = field(default_factory=list)


@dataclass
class CraftingPlan:
    worth_crafting: bool
    reasoning: list[str]
    preserved_mods: list[str]
    target_mods: list[str]
    strategies: list[CraftingStrategy]


@dataclass
class Recommendation:
    item: Item
    primary_action: Action
    secondary_actions: list[Action]
    price: PriceEstimate
    reasoning: list[str]
    crafting_plan: CraftingPlan | None = None
