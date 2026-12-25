"""Flask route tests for the routes defined in app/main.py. No network."""
import pytest

from app import main
from app.builds.targets import TargetStore
from app.clients.ninja_client import PriceIndex
from app.clients.trade_client import TradeApiError

ITEM = """Item Class: Rings
Rarity: Rare
Doom Loop
Iron Ring
--------
Item Level: 80
--------
+40 to maximum Life
"""


class FakeNinja:
    def current_league(self):
        return "Test League"

    def build_price_index(self, league):
        return PriceIndex()


class FakeTrade:
    def list_leagues(self):
        return [{"id": "Test League"}]

    def __getattr__(self, name):
        raise TradeApiError(503, "offline")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "target_store", TargetStore(path=tmp_path / "targets.json"))
    monkeypatch.setattr(main, "NinjaClient", FakeNinja)
    monkeypatch.setattr(main, "TradeClient", FakeTrade)
    monkeypatch.setattr(main, "run_scan", lambda a, lg: {"account": a, "league": lg})
    return main.app.test_client()


def test_index_and_static(client):
    assert client.get("/").status_code == 200
    js = client.get("/app.js")
    assert js.status_code == 200 and "javascript" in js.content_type
    assert client.get("/nope.js").status_code == 404
    for path in ("/../app/main.py", "/%2e%2e/app/main.py", "/..%5capp%5cmain.py"):
        assert client.get(path).status_code == 404


def test_leagues(client, monkeypatch):
    assert client.get("/api/leagues").get_json() == [{"id": "Test League"}]
    assert client.get("/api/current-league").get_json() == {"league": "Test League"}

    def boom(*a):
        raise TradeApiError(503, "down")
    monkeypatch.setattr(FakeTrade, "list_leagues", boom)
    monkeypatch.setattr(FakeNinja, "current_league", boom)
    assert client.get("/api/leagues").status_code == 502
    assert client.get("/api/current-league").status_code == 502


def test_scan(client):
    ok = client.post("/api/scan", json={"account_name": "A#1", "league": "L"})
    assert ok.get_json() == {"account": "A#1", "league": "L"}
    assert client.post("/api/scan", json={"league": "L"}).status_code == 400
    assert client.post("/api/scan", json={"account_name": "A#1"}).status_code == 400


def test_rates_and_classes(client):
    assert client.get("/api/rates?league=L").status_code == 200
    assert client.get("/api/rates").status_code == 400
    assert client.get("/api/classes").status_code == 200
    assert client.post("/api/classes").status_code == 405


def test_parse_item(client):
    data = client.post("/api/character/parse-item", json={"raw_text": ITEM}).get_json()
    assert data["base_type"] == "Iron Ring"
    assert data["type_line"] == "Iron Ring"  # read by the craft-vs-buy handler
    assert client.post("/api/character/parse-item", json={"raw_text": ""}).status_code == 400


def test_compare(client):
    ok = client.post("/api/character/compare", json={"current_item_text": ITEM, "candidate_stats": {}})
    assert ok.status_code == 200
    assert client.post("/api/character/compare", json={}).status_code == 400


def test_targets(client):
    url = "/api/targets/Ring"
    assert client.get("/api/targets").status_code == 200
    assert client.get(url).status_code == 200
    body = {"tier": "Mandatory", "mod": {"text": "+40 to maximum Life"}}
    assert client.post(url, json=body).status_code == 201
    assert client.post(url, json={"tier": "x"}).status_code == 400
    assert client.put(url, json={}).status_code == 400
    # regression: PUT with a tier list once called a method that did not exist
    put = client.put(url, json={"tiers": {"Desirable": [{"id": "", "text": "+10 to Strength"}]}})
    assert put.status_code == 200
    assert "+10 to Strength" in put.get_data(as_text=True)
    assert "maximum Life" not in put.get_data(as_text=True)
    assert client.delete(url).get_json() == {"cleared": "Ring"}
    assert client.delete("/api/targets").status_code == 405


def test_recommendations_and_craft_vs_buy(client):
    ok = client.post("/api/stash-recommendations", json={"items": [{"name": "x", "slot": "Ring"}]})
    assert len(ok.get_json()["recommendations"]) == 1
    assert client.post("/api/stash-recommendations", json={}).status_code == 400
    ok = client.post("/api/craft-vs-buy", json={"item": {"name": "x"}, "target_mods": []})
    assert ok.status_code == 200
    assert client.post("/api/craft-vs-buy", json={}).status_code == 400


@pytest.mark.parametrize("method,url,body", [
    ("post", "/api/scan", [1]),
    ("post", "/api/scan", {"account_name": 5, "league": "L"}),
    ("post", "/api/character/parse-item", [1]),
    ("post", "/api/character/parse-item", {"raw_text": 5}),
    ("post", "/api/character/compare", [1]),
    ("post", "/api/character/compare", {"current_item_text": ITEM, "candidate_stats": [1]}),
    ("post", "/api/targets/Ring", [1]),
    ("post", "/api/targets/Ring", {"tier": "Mandatory", "mod": "x"}),
    ("put", "/api/targets/Ring", [1]),
    ("put", "/api/targets/Ring", {"tiers": {"Desirable": ["x"]}}),
    ("put", "/api/targets/Ring", {"tiers": {"Desirable": "x"}}),
    ("post", "/api/stash-recommendations", [1]),
    ("post", "/api/craft-vs-buy", [1]),
    ("post", "/api/craft-vs-buy", {"item": {}, "target_mods": ["x"]}),
    ("post", "/api/craft-vs-buy", {"item": {"ilvl": "x"}, "target_mods": []}),
    ("post", "/api/craft-vs-buy", {"item": {"explicit_mods": ["x"]}, "target_mods": []}),
])
def test_malformed_input_is_400(client, method, url, body):
    assert getattr(client, method)(url, json=body).status_code == 400


def test_bad_stash_item_is_skipped(client):
    resp = client.post("/api/stash-recommendations", json={"items": ["x"]})
    assert resp.get_json() == {"recommendations": []}
