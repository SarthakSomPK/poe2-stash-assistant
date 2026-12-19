from app.domain.item_parser import parse_fetch_entry, parse_fetch_results, parse_price_note


def test_parse_price_note_price_style():
    amount, currency = parse_price_note("~price 5 exalted")
    assert amount == 5.0
    assert currency == "exalted"


def test_parse_price_note_bo_style():
    amount, currency = parse_price_note("~b/o 2.5 divine")
    assert amount == 2.5
    assert currency == "divine"


def test_parse_price_note_none():
    assert parse_price_note(None) == (None, None)
    assert parse_price_note("not a price note") == (None, None)


def test_parse_rare_item(sample_entries):
    item = parse_fetch_entry(sample_entries[0])
    assert item.rarity == "Rare"
    assert item.base_type == "Gilded Hauberk"
    assert item.ilvl == 82
    assert len(item.explicit_mods) == 3
    assert item.explicit_mods[0].stat_ids == ["stat.explicit.stat_3299347043"]
    assert item.listed_price_amount == 5
    assert item.listed_price_currency == "exalted"


def test_parse_currency_stack(sample_entries):
    item = parse_fetch_entry(sample_entries[1])
    assert item.rarity == "Currency"
    assert item.stack_size == 12
    assert item.name == "Exalted Orb"


def test_parse_normal_item_with_no_note_falls_back_to_tab_price(sample_entries):
    item = parse_fetch_entry(sample_entries[3])
    assert item.note is None
    assert item.listed_price_amount == 1
    assert item.listed_price_currency == "transmute"
    assert item.stash_tab_name == "~price 1 transmute"


def test_parse_item_with_no_price_at_all(sample_entries):
    item = parse_fetch_entry(sample_entries[4])
    assert item.listed_price_amount is None
    assert item.listed_price_currency is None
    assert len(item.explicit_mods) == 6


def test_parse_fetch_results_filters_missing_items():
    assert parse_fetch_results([{"id": "x"}]) == []
