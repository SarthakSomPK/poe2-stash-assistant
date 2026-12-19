import json
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_entries():
    data = json.loads((FIXTURES_DIR / "sample_items.json").read_text(encoding="utf-8"))
    return data["result"]


@pytest.fixture
def price_index():
    from app.clients.ninja_client import PriceIndex

    idx = PriceIndex()
    idx.chaos_per_primary = 20.0  # 1 divine = 20 chaos, matches live-ish ratios
    idx.name_to_id = {
        "exalted orb": "exalted",
        "chaos orb": "chaos",
        "divine orb": "divine",
        "orb of transmutation": "transmute",
    }
    idx.add_currency("exalted", primary_value=0.05, primary_currency="divine", category="Currency")
    idx.add_currency("chaos", primary_value=0.05, primary_currency="divine", category="Currency")
    idx.add_currency("divine", primary_value=1.0, primary_currency="divine", category="Currency")
    idx.add_currency("transmute", primary_value=0.001, primary_currency="divine", category="Currency")
    idx.add_item(
        name="Belmund's Bane", base_type="Winged Dagger", variant=None,
        primary_value=0.8, listing_count=12, category="UniqueWeapons", corrupted=False,
    )
    return idx
