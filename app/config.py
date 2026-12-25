"""Central configuration for the PoE2 stash assistant."""
import os
from pathlib import Path

import sys

FROZEN = getattr(sys, "frozen", False)

# RESOURCE_DIR holds read-only bundled files (static/, app/data/). In a
# PyInstaller build these are unpacked under sys._MEIPASS.
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
ROOT_DIR = RESOURCE_DIR


def _user_data_dir() -> Path:
    """Per-user writable directory, correct for Windows, macOS and Linux."""
    override = os.environ.get("POE2_ASSISTANT_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "poe2-stash-assistant"


# From source, keep the cache in the repo (.cache/) as before; when frozen
# the install dir may be read-only, so use the per-user data dir. An explicit
# POE2_ASSISTANT_DATA_DIR wins in both cases (tests and trial runs use it to
# stay away from the real profile, targets and build library).
_DATA_DIR_SET = bool(os.environ.get("POE2_ASSISTANT_DATA_DIR"))
CACHE_DIR = _user_data_dir() if FROZEN or _DATA_DIR_SET else ROOT_DIR / ".cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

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
