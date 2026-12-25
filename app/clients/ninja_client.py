"""Client for poe.ninja's official, documented PoE2 economy API
(https://poe.ninja/docs/api). No auth, no registration -- GGG offers a
separate official data feed for people who want one (its own OAuth API),
but poe.ninja explicitly documents and allows this economy surface for
public use, with a handful of courtesy rules (identify yourself, cache
responses, don't poll faster than the data refreshes). We follow all of
them here.
"""
import logging
import time

import requests

from app.config import (
    NINJA_BASE,
    NINJA_CACHE_TTL_SECONDS,
    NINJA_EXCHANGE_OVERVIEW_TYPES,
    NINJA_ITEM_OVERVIEW_TYPES,
    NINJA_LEAGUES_URL,
    USER_AGENT,
)
from app.storage import cache

logger = logging.getLogger(__name__)

_MIN_GAP_SECONDS = 0.5


class NinjaClient:
    def __init__(self, session: requests.Session | None = None):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        self._last_call = 0.0

    def _get(self, url: str, params: dict | None = None) -> dict:
        elapsed = time.monotonic() - self._last_call
        if elapsed < _MIN_GAP_SECONDS:
            time.sleep(_MIN_GAP_SECONDS - elapsed)
        resp = self.session.get(url, params=params, timeout=20)
        self._last_call = time.monotonic()
        resp.raise_for_status()
        return resp.json()

    def current_league(self) -> str:
        """The current challenge league id (first entry), per poe.ninja's docs."""
        cached = cache.get("ninja_current_league", ttl_seconds=3600)
        if cached:
            return cached
        leagues = self._get(NINJA_LEAGUES_URL)
        league_id = leagues[0]["id"]
        cache.put("ninja_current_league", league_id)
        return league_id

    def currency_overview(self, league: str, item_type: str) -> dict:
        """Returns the raw exchange-overview response (core + lines) for one
        category, e.g. type_="Currency". primaryValue is quoted in the
        league's primary reference currency (currently 'divine').
        """
        cache_key = f"ninja_exchange::{league}::{item_type}"
        cached = cache.get(cache_key, ttl_seconds=NINJA_CACHE_TTL_SECONDS)
        if cached is not None:
            return cached
        data = self._get(
            f"{NINJA_BASE}/exchange/current/overview",
            params={"league": league, "type": item_type},
        )
        cache.put(cache_key, data)
        return data

    def item_overview(self, league: str, item_type: str) -> dict:
        cache_key = f"ninja_item::{league}::{item_type}"
        cached = cache.get(cache_key, ttl_seconds=NINJA_CACHE_TTL_SECONDS)
        if cached is not None:
            return cached
        data = self._get(
            f"{NINJA_BASE}/stash/current/item/overview",
            params={"league": league, "type": item_type},
        )
        cache.put(cache_key, data)
        return data

    def build_price_index(self, league: str) -> "PriceIndex":
        """Fetches every known PoE2 economy category and builds a single
        lookup structure, all prices normalised to the primary currency
        (divine) plus chaos-equivalent for readability.
        """
        index = PriceIndex()

        chaos_per_primary = None
        for item_type in NINJA_EXCHANGE_OVERVIEW_TYPES:
            try:
                data = self.currency_overview(league, item_type)
            except requests.HTTPError as exc:
                logger.info("poe.ninja exchange overview %s unavailable: %s", item_type, exc)
                continue
            core = data.get("core", {})
            primary = core.get("primary", "divine")
            if chaos_per_primary is None:
                rates = core.get("rates", {})
                # core.rates is already expressed as "units of this currency
                # per 1 primary (divine)", e.g. {"chaos": 19.15} meaning
                # 1 divine = 19.15 chaos -- use it directly, don't invert.
                chaos_per_primary = rates.get("chaos")
            for meta in core.get("items", []):
                index.name_to_id[meta["name"].strip().lower()] = meta["id"]
            for line in data.get("lines", []):
                index.add_currency(
                    currency_id=line["id"],
                    primary_value=line["primaryValue"],
                    primary_currency=primary,
                    category=item_type,
                )

        index.chaos_per_primary = chaos_per_primary or None  # None = rate unknown

        for item_type in NINJA_ITEM_OVERVIEW_TYPES:
            try:
                data = self.item_overview(league, item_type)
            except requests.HTTPError as exc:
                logger.info("poe.ninja item overview %s unavailable: %s", item_type, exc)
                continue
            for line in data.get("lines", []):
                index.add_item(
                    name=line.get("name", ""),
                    base_type=line.get("baseType", ""),
                    variant=line.get("variant"),
                    primary_value=line.get("primaryValue"),
                    listing_count=line.get("listingCount", 0),
                    category=item_type,
                    corrupted=bool(line.get("corrupted", False)),
                )
        return index


class PriceIndex:
    """In-memory lookup: currency id / unique item name -> price in the
    league's primary currency (divine), with a chaos-equivalent conversion
    available for display.
    """

    def __init__(self):
        self.currencies: dict[str, dict] = {}
        self.name_to_id: dict[str, str] = {}
        self.items: dict[tuple[str, str], list[dict]] = {}
        self.chaos_per_primary: float | None = None

    def add_currency(self, currency_id: str, primary_value: float, primary_currency: str, category: str):
        if not primary_value:
            return  # no price is unknown, never 0
        self.currencies[currency_id] = {
            "primary_value": primary_value,
            "primary_currency": primary_currency,
            "category": category,
        }

    def add_item(self, name: str, base_type: str, variant, primary_value: float, listing_count: int, category: str, corrupted: bool):
        if not primary_value:
            return
        key = (name.strip().lower(), base_type.strip().lower())
        self.items.setdefault(key, []).append(
            {
                "variant": variant,
                "primary_value": primary_value,
                "listing_count": listing_count,
                "category": category,
                "corrupted": corrupted,
            }
        )

    def lookup_currency(self, name_or_id: str) -> dict | None:
        if not self.chaos_per_primary:
            return None  # nothing converts, so callers never get a None value
        lowered = name_or_id.strip().lower()
        currency_id = self.name_to_id.get(lowered, lowered)
        return self.currencies.get(currency_id)

    def lookup_unique(self, name: str, base_type: str, corrupted: bool = False) -> dict | None:
        key = (name.strip().lower(), base_type.strip().lower())
        candidates = self.items.get(key)
        if not candidates:
            return None
        matching_corruption = [c for c in candidates if c["corrupted"] == corrupted]
        pool = matching_corruption or candidates
        return max(pool, key=lambda c: c["listing_count"])

    def to_chaos(self, primary_value: float) -> float | None:
        if not self.chaos_per_primary:
            return None
        return round(primary_value * self.chaos_per_primary, 2)

    def chaos_per_unit(self, currency_name: str) -> float | None:
        """How many chaos one unit of this currency is worth right now."""
        info = self.lookup_currency(currency_name)
        return self.to_chaos(info["primary_value"]) if info else None
