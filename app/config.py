"""Central configuration for the PoE2 stash assistant."""
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT_DIR / ".cache"
CACHE_DIR.mkdir(exist_ok=True)

CACHE_DB_PATH = CACHE_DIR / "cache.sqlite3"

# GGG's and poe.ninja's own usage guidelines ask every client to send a
# descriptive User-Agent identifying the app (not a real person). Set
# POE2_ASSISTANT_CONTACT yourself (e.g. a throwaway contact handle) if you
# want a specific contact string in it; otherwise a generic one is used.
CONTACT = os.environ.get("POE2_ASSISTANT_CONTACT", "github.com/local-user")
USER_AGENT = f"PoE2StashAssistant/0.1 (contact: {CONTACT}; personal use, manual runs only)"

POE_TRADE_BASE = "https://www.pathofexile.com/api/trade2"
POE_LEAGUES_URL = f"{POE_TRADE_BASE}/data/leagues"
POE_STATS_URL = f"{POE_TRADE_BASE}/data/stats"

NINJA_BASE = "https://poe.ninja/poe2/api/economy"
NINJA_LEAGUES_URL = f"{NINJA_BASE}/leagues"

# How long cached data stays fresh before we hit the network again.
STATS_CACHE_TTL_SECONDS = 7 * 24 * 3600  # trade stat taxonomy barely changes
NINJA_CACHE_TTL_SECONDS = 15 * 60        # poe.ninja PoE2 overviews refresh ~hourly; we poll faster but cache
TRADE_SEARCH_RESULT_CAP = 100            # GGG trade2 search returns at most this many ids per query
FETCH_BATCH_SIZE = 10                    # GGG trade2 fetch accepts at most this many ids per call

# Conservative pacing between individual trade API calls, independent of the
# live rate-limit headers (belt and braces so a manual scan never trips GGG's limits).
MIN_SECONDS_BETWEEN_TRADE_CALLS = 1.2

# poe.ninja PoE2 "stash item overview" categories we know about (unique gear).
# Currency/omens/essences/etc. are priced via the exchange overview instead.
NINJA_ITEM_OVERVIEW_TYPES = [
    "UniqueWeapons",
    "UniqueArmours",
    "UniqueAccessories",
    "UniqueFlasks",
    "UniqueCharms",
    "UniqueJewels",
    "UniqueSanctumRelics",
    "UniqueTablets",
    "PrecursorTablets",
]

NINJA_EXCHANGE_OVERVIEW_TYPES = [
    "Currency",
    "Fragments",
    "Abyss",
    "UncutGems",
    "LineageSupportGems",
    "Essences",
    "SoulCores",
    "Idols",
    "Runes",
    "Ritual",
    "Expedition",
    "Delirium",
    "Breach",
    "Verisium",
    "Forgemarks",
]
