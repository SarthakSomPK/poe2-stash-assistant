"""Phase 7a: build library, scoring, tiers, cost estimate, roadmap and routes.

There is no poe.ninja builds feed (ADR 0007), so candidates are PoB exports.
The XML here is modelled on the PoB-PoE2 export, like tests/test_builds.py.
"""
from unittest import mock

import pytest
import requests

from app import main
from app.builds import library, recommend as rec
from app.builds.pob import BuildImportError, encode_code, import_code
from app.clients.ninja_client import PriceIndex

STATS = """<PlayerStat stat="Life" value="1450"/><PlayerStat stat="EnergyShield" value="5120"/>
<PlayerStat stat="FireResist" value="75"/><PlayerStat stat="ColdResist" value="60"/>
<PlayerStat stat="LightningResist" value="75"/><PlayerStat stat="ChaosResist" value="-20"/>
<PlayerStat stat="TotalDPS" value="1250000"/>"""


def make_xml(cls, asc, skill, uniques=(), rares=(), stats=STATS):
    items, slots = [], []
    for i, (name, base) in enumerate(uniques, start=1):
        items.append(f'<Item id="{i}">Rarity: UNIQUE\n{name}\n{base}\nItem Level: 80\nImplicits: 0\n+10 to Strength</Item>')
        slots.append(f'<Slot name="Slot U{i}" itemId="{i}"/>')
    for j, (base, mods) in enumerate(rares, start=len(uniques) + 1):
        body = "\n".join(mods)
        items.append(f'<Item id="{j}">Rarity: RARE\nGlyph Mark\n{base}\nItem Level: 82\nImplicits: 0\n{body}</Item>')
        slots.append(f'<Slot name="Slot R{j}" itemId="{j}"/>')
    return f"""<?xml version="1.0"?><PathOfBuilding2>
<Build level="90" className="{cls}" ascendClassName="{asc}" mainSocketGroup="1">{stats}</Build>
<Skills activeSkillSet="1"><SkillSet id="1"><Skill enabled="true" label="Main" slot="Weapon 1">
<Gem nameSpec="{skill}" level="20" quality="0" enabled="true"/></Skill></SkillSet></Skills>
<Items activeItemSet="1">{''.join(items)}<ItemSet id="1">{''.join(slots)}</ItemSet></Items>
</PathOfBuilding2>"""


def entry(build_id, xml, added_at=1_700_000_000.0):
    code = encode_code(xml)
    return {"id": build_id, "added_at": added_at, "pob_code": code, "build": import_code(code).to_dict()}


@pytest.fixture
def entries():
    return [
        entry("cheap", make_xml("Warrior", "Titan", "Boneshatter", rares=[("Iron Hat", ["+90 to maximum Life", "+30% to Fire Resistance"])])),
        entry("mid", make_xml("Sorceress", "Stormweaver", "Spark", uniques=[("Atziri's Disfavour", "Vaal Cleaver")],
                              rares=[("Hunter Hood", ["+110 to maximum Energy Shield", "+12% to Fire Resistance", "10% increased Cast Speed",
                                                       "+5% to Chaos Resistance", "+20 to Dexterity"])])),
        entry("dear", make_xml("Sorceress", "Chronomancer", "Ice Nova",
                               uniques=[("Atziri's Disfavour", "Vaal Cleaver"), ("Headhunter", "Heavy Belt")], stats="")),
    ]


PRICES = {("atziri's disfavour", "vaal cleaver"): 40.0, ("headhunter", "heavy belt"): 300.0}


def lookup(name, base):
    return PRICES.get((name.lower(), base.lower()))


DATA_SOURCE = {"name": "Your build library (Path of Building imports)", "url": None, "fetched_at": "x", "league": "L"}


def run(req_overrides=None, entries_=None, owned=None, price=lookup):
    req = {"class": "Sorceress", "ascendancy": "Stormweaver", "level": 60, "budget_chaos": 100, "league": "L"}
    req.update(req_overrides or {})
    return rec.recommend(req, entries_, price, owned, DATA_SOURCE, [])


# ------------------------------------------------------------------ cost estimate

def test_cost_is_sum_of_unique_prices_and_marked_estimate(entries):
    card = run(entries_=entries)["best"]
    assert card["id"] == "mid"
    assert card["est_cost_chaos"] == 40.0
    cost = card["est_cost"]
    assert cost["is_estimate"] is True and cost["complete"] is True
    assert "poe.ninja prices" in cost["method"] and "lower bound" in cost["method"]
    assert card["required_uniques"][0]["price_chaos"] == 40.0


def no_headhunter(name, base):
    return None if name == "Headhunter" else lookup(name, base)


def cards_of(result):
    return [c for c in [result["best"], *result["alternatives"].values()] if c]


def test_unpriced_unique_makes_the_cost_unknown(entries):
    card = run(entries_=entries[2:], price=no_headhunter)["best"]
    assert card["est_cost_chaos"] is None and card["est_cost"]["value_chaos"] is None
    assert card["est_cost"]["unpriced"] == ["Headhunter"]
    assert card["est_cost"]["complete"] is False
    assert any("no poe.ninja price" in w for w in card["weaknesses"])
    assert "Cost unknown: no poe.ninja price for Headhunter." in card["why_for_you"]


def test_unknown_cost_is_never_scored():
    cost = rec.estimate_cost([{"name": "Headhunter", "price_chaos": None}])
    for comp in (rec.budget_component({"budget_chaos": 100}, cost), rec.unique_cost_component(cost, 40.0)):
        assert comp["available"] is False and comp["value"] is None
        assert "Cost unknown" in comp["reason"] and "Headhunter" in comp["reason"]


def test_unique_cost_needs_two_known_costs(entries):
    result = run(entries_=entries[1:], price=no_headhunter)  # only "mid" has a known cost
    mid = next(c for c in cards_of(result) if c["id"] == "mid")
    assert mid["score"]["components"]["unique_cost"]["available"] is False


@pytest.mark.parametrize("budget", [0, 100])
def test_cost_picks_skip_unknown_costs(entries, budget):
    result = run({"class": "", "ascendancy": "", "budget_chaos": budget}, entries_=entries, price=no_headhunter)
    alts = result["alternatives"]
    assert alts["budget"]["id"] == "cheap"
    assert alts["high_end"]["id"] == "mid"  # "dear" has no known cost
    assert alts["balanced"] is None
    assert all("known cost" in alts[t]["rule"] for t in ("budget", "high_end"))
    assert any("Cost unknown for" in u and "Headhunter" in u and "left out" in u for u in result["unsupported"])


def test_no_cost_picks_when_every_cost_is_unknown(entries):
    result = run(entries_=entries[1:], price=None)
    assert result["best"]["est_cost_chaos"] is None  # still eligible for best
    assert all(v is None for v in result["alternatives"].values())


def test_unknown_cost_does_not_win_best_on_the_missing_points():
    over = entry("over", make_xml("Sorceress", "Stormweaver", "Spark", uniques=[("Headhunter", "Heavy Belt")]))
    unknown = entry("a-unknown", make_xml("Sorceress", "Stormweaver", "Arc", uniques=[("Mystery", "Belt")]))
    result = run(entries_=[unknown, over])  # "over" is 300 chaos against a budget of 100
    assert result["best"]["id"] == "over"


def test_unknown_cost_can_win_best_on_other_points(entries):
    result = run(entries_=entries[:2], price=None, owned=["atziri's disfavour"])
    assert result["best"]["id"] == "mid"  # ascendancy match and owned item, not cost


# ------------------------------------------------------------------ scoring

def test_scoring_is_deterministic(entries):
    first, second = run(entries_=entries), run(entries_=list(reversed(entries)))
    assert first == second


def test_breakdown_has_every_component_and_popularity_unsupported(entries):
    comps = run(entries_=entries)["best"]["score"]["components"]
    assert set(comps) == {"budget_fit", "ascendancy_match", "owned_items", "unique_cost", "popularity"}
    assert comps["popularity"]["available"] is False and comps["popularity"]["value"] is None
    assert comps["ascendancy_match"]["value"] == 1.0
    assert comps["budget_fit"]["value"] == 1.0
    assert comps["owned_items"]["available"] is False  # no stash names given


def test_unavailable_components_are_dropped_not_zeroed(entries):
    best = run({"budget_chaos": 0, "class": "", "ascendancy": ""}, entries_=entries)["best"]
    comps = best["score"]["components"]
    assert not comps["budget_fit"]["available"] and not comps["ascendancy_match"]["available"]
    # Only unique_cost remains, so the total equals that component alone.
    assert best["score"]["total"] == round(100 * comps["unique_cost"]["value"], 1)


def test_ascendancy_and_class_matching(entries):
    req = {"class": "Sorceress", "ascendancy": "Stormweaver"}
    by_id = {e["id"]: rec.ascendancy_component(req, e["build"])["value"] for e in entries}
    assert by_id == {"cheap": 0.0, "mid": 1.0, "dear": 0.5}


def test_budget_fit_penalises_over_budget():
    cost = {"value_chaos": 150.0, "complete": True}
    assert rec.budget_component({"budget_chaos": 100}, cost)["value"] == 0.5
    assert rec.budget_component({"budget_chaos": 100}, {"value_chaos": 250.0, "complete": True})["value"] == 0.0
    assert rec.budget_component({"budget_chaos": 0}, cost)["available"] is False


def test_owned_items_raise_score_and_appear_in_why(entries):
    base = run({"class": "", "ascendancy": "", "budget_chaos": 0}, entries_=entries, owned=[])
    owned = run({"class": "", "ascendancy": "", "budget_chaos": 0}, entries_=entries, owned=["atziri's disfavour"])

    def score_of(result, build_id):
        return next(c for c in [result["best"], *result["alternatives"].values()] if c and c["id"] == build_id)["score"]["total"]

    assert score_of(owned, "mid") > score_of(base, "mid")
    card = next(c for c in [owned["best"], *owned["alternatives"].values()] if c["id"] == "mid")
    assert any("already own: Atziri's Disfavour" in line for line in card["why_for_you"])


def test_best_is_the_top_total_score_not_the_cheapest(entries):
    result = run({"budget_chaos": 1000}, entries_=entries)
    cards = [result["best"], *[c for c in result["alternatives"].values() if c]]
    assert result["best"]["id"] == "mid"  # the Stormweaver match, although "cheap" costs less
    assert result["best"]["score"]["total"] == max(c["score"]["total"] for c in cards)
    assert "cheap" not in [c["id"] for c in cards]  # a Warrior build is filtered out for a Sorceress


# ------------------------------------------------------------------ tiers

def test_tier_selection_rules(entries):
    alts = run({"class": "", "ascendancy": ""}, entries_=entries)["alternatives"]
    assert alts["budget"]["id"] == "cheap"          # 0 chaos
    assert alts["high_end"]["id"] == "dear"         # 340 chaos
    assert alts["balanced"]["id"] == "mid"          # what is left
    assert all(alts[t]["tier"] == t and alts[t]["rule"] for t in alts)


def test_tiers_never_repeat_a_build(entries):
    alts = run({"class": "", "ascendancy": ""}, entries_=entries[:2])["alternatives"]
    ids = [c["id"] for c in alts.values() if c]
    assert len(ids) == len(set(ids)) == 2 and alts["balanced"] is None


def test_class_filter_falls_back_when_no_build_matches(entries):
    result = run({"class": "Monk", "ascendancy": ""}, entries_=entries)
    assert result["best"] is not None
    assert any("No build in your library is a Monk build" in u for u in result["unsupported"])


# ------------------------------------------------------------------ text and roadmap

def test_strengths_and_weaknesses_come_from_export_fields(entries):
    card = run(entries_=entries)["best"]
    assert any("Cold resistance is 60%" in w for w in card["weaknesses"])
    assert any("Chaos resistance is -20%" in w for w in card["weaknesses"])
    assert any("energy shield 5,120" in s for s in card["strengths"])
    dear = run({"class": "", "ascendancy": ""}, entries_=entries)
    no_stats = next(c for c in [dear["best"], *dear["alternatives"].values()] if c["id"] == "dear")
    assert any("no stored stats" in w for w in no_stats["weaknesses"])
    assert not any("DPS" in s or "Defence" in s for s in no_stats["strengths"])


def test_popularity_is_unsupported_with_reason(entries):
    result = run(entries_=entries)
    pop = result["best"]["popularity"]
    assert pop["supported"] is False and pop["share_pct"] is None and pop["sample_size"] is None
    assert any("closed to third parties" in u for u in result["unsupported"])


def test_roadmap_stages_for_unique_and_rare(entries):
    roadmap = run(entries_=entries)["best"]["roadmap"]
    slots = {s["slot"]: s for s in roadmap["slots"]}
    unique = slots["Slot U1"]
    assert unique["kind"] == "unique"
    assert unique["stages"]["starter"]["available"] is False
    assert unique["stages"]["endgame"]["item"] == "Atziri's Disfavour"
    assert unique["stages"]["endgame"]["cost_chaos"] == 40.0
    rare = slots["Slot R2"]
    stages = rare["stages"]
    assert [stages[s]["mods_required"] for s in rec.STAGES] == [2, 4, 5, 5]
    assert stages["starter"]["cost_chaos"] is None and "No price source" in stages["starter"]["cost_note"]
    assert roadmap["stage_totals"]["endgame"] == {"priced_chaos": 40.0, "priced_items": 1, "unpriced_items": 1}
    assert roadmap["stage_totals"]["starter"]["priced_chaos"] is None  # nothing priced is not 0 chaos


def test_roadmap_marks_missing_mods():
    stages = rec._rare_stage({"base": "Iron Hat", "explicits": []}, "starter")
    assert stages == {"available": False, "note": "The export lists no mods for this item."}


# ------------------------------------------------------------------ unsupported paths

def test_empty_library_returns_no_build_and_says_why():
    result = run(entries_=[])
    assert result["best"] is None
    assert all(v is None for v in result["alternatives"].values())
    assert any("library is empty" in u for u in result["unsupported"])


def test_no_price_source_leaves_uniques_unpriced(entries):
    result = run(entries_=entries, price=None)
    mid = next(c for c in [result["best"], *result["alternatives"].values()] if c["id"] == "mid")
    assert mid["est_cost_chaos"] is None and mid["est_cost"]["unpriced"] == ["Atziri's Disfavour"]


# ------------------------------------------------------------------ library

@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "library_path", lambda: tmp_path / "build_library.json")
    return library


def test_library_add_list_remove_round_trip(lib):
    code = encode_code(make_xml("Sorceress", "Stormweaver", "Spark", uniques=[("Headhunter", "Heavy Belt")]))
    stored = lib.add_build(code, now=123.0)
    assert lib.add_build(code, now=456.0)["id"] == stored["id"]  # same code, one entry
    entries = lib.load_library()
    assert len(entries) == 1 and entries[0]["pob_code"] == code and entries[0]["build"]["class"] == "Sorceress"
    assert "pob_code" not in lib.summary(entries[0])
    assert lib.remove_build(stored["id"]) is True and lib.remove_build(stored["id"]) is False


def test_library_rejects_bad_input(lib):
    with pytest.raises(BuildImportError):
        lib.add_build("not a build")


def test_library_fetches_pobbin_link(lib):
    code = encode_code(make_xml("Warrior", "Titan", "Boneshatter"))
    with mock.patch.object(library, "fetch_pobbin", return_value=code + "\n"):
        stored = lib.add_build("https://pobb.in/abc123")
    assert stored["pob_code"] == code and stored["build"]["source"] == {"type": "pobb.in", "ref": "https://pobb.in/abc123"}


# ------------------------------------------------------------------ routes

@pytest.fixture
def client(lib):
    return main.app.test_client()


def fake_ninja(price_index=None, fail_prices=False, fail_league=False):
    ninja = mock.Mock()
    if fail_league:
        ninja.current_league.side_effect = requests.ConnectionError("down")
    else:
        ninja.current_league.return_value = "Test League"
    if fail_prices:
        ninja.build_price_index.side_effect = requests.ConnectionError("down")
    else:
        ninja.build_price_index.return_value = price_index
    return ninja


def index_with_prices():
    idx = PriceIndex()
    idx.chaos_per_primary = 20.0
    idx.add_item("Atziri's Disfavour", "Vaal Cleaver", None, 2.0, 10, "UniqueWeapons", False)  # 40 chaos
    return idx


def test_route_recommends_with_mocked_client(client, lib):
    lib.add_build(encode_code(make_xml("Sorceress", "Stormweaver", "Spark", uniques=[("Atziri's Disfavour", "Vaal Cleaver")])), now=1_700_000_000.0)
    lib.add_build(encode_code(make_xml("Warrior", "Titan", "Boneshatter")), now=1_700_000_100.0)
    with mock.patch("app.builds.routes.NinjaClient", return_value=fake_ninja(index_with_prices())):
        resp = client.post("/api/builds/recommend", json={
            "class": "Sorceress", "ascendancy": "Stormweaver", "level": 50, "budget_chaos": 100,
            "league": "Test League", "stash_item_names": ["Atziri's Disfavour"],
        })
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["best"]["main_skill"] == "Spark"
    assert data["best"]["est_cost_chaos"] == 40.0
    assert data["best"]["pob_code"]
    assert data["best"]["score"]["components"]["owned_items"]["value"] == 1.0
    assert data["data_source"]["league"] == "Test League" and data["data_source"]["fetched_at"].startswith("2023-11-1")
    assert set(data["alternatives"]) == {"budget", "balanced", "high_end"}
    assert any("closed to third parties" in u for u in data["unsupported"])


def test_route_network_failure_degrades_with_message(client, lib):
    lib.add_build(encode_code(make_xml("Sorceress", "Stormweaver", "Spark", uniques=[("Atziri's Disfavour", "Vaal Cleaver")])))
    with mock.patch("app.builds.routes.NinjaClient", return_value=fake_ninja(fail_prices=True)):
        resp = client.post("/api/builds/recommend", json={"class": "Sorceress", "level": 5, "league": "Test League"})
    data = resp.get_json()
    assert resp.status_code == 200
    assert data["best"]["est_cost"]["unpriced"] == ["Atziri's Disfavour"]
    assert data["best"]["est_cost_chaos"] is None
    assert any("prices could not be loaded" in u for u in data["unsupported"])


def test_route_empty_league_and_unreachable_current_league(client, lib):
    lib.add_build(encode_code(make_xml("Sorceress", "Stormweaver", "Spark", uniques=[("Atziri's Disfavour", "Vaal Cleaver")])))
    with mock.patch("app.builds.routes.NinjaClient", return_value=fake_ninja(fail_league=True)):
        resp = client.post("/api/builds/recommend", json={"class": "Sorceress", "level": 5, "league": ""})
    data = resp.get_json()
    assert resp.status_code == 200 and data["data_source"]["league"] == ""
    assert any("No league was given" in u for u in data["unsupported"])


def test_route_empty_library(client):
    with mock.patch("app.builds.routes.NinjaClient", return_value=fake_ninja(fail_league=True)):
        data = client.post("/api/builds/recommend", json={"class": "Sorceress", "level": 5}).get_json()
    assert data["best"] is None and data["data_source"]["fetched_at"] is None
    assert any("library is empty" in u for u in data["unsupported"])


@pytest.mark.parametrize("body", [
    {"level": 0}, {"level": "5"}, {"budget_chaos": -1}, {"class": 5}, {"stash_item_names": "x"}, {"stash_item_names": [1]}, [],
])
def test_route_rejects_bad_requests(client, body):
    resp = client.post("/api/builds/recommend", json=body)
    assert resp.status_code == 400 and resp.get_json()["error"]


def test_library_routes(client, lib):
    code = encode_code(make_xml("Warrior", "Titan", "Boneshatter"))
    added = client.post("/api/builds/library", json={"input": code})
    assert added.status_code == 200
    build_id = added.get_json()["id"]
    assert [b["id"] for b in client.get("/api/builds/library").get_json()["builds"]] == [build_id]
    assert client.post("/api/builds/library", json={"input": "junk"}).status_code == 400
    assert client.post("/api/builds/library", json={}).status_code == 400
    assert client.delete(f"/api/builds/library/{build_id}").status_code == 200
    assert client.delete(f"/api/builds/library/{build_id}").status_code == 404
