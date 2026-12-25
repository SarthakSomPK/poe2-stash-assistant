"""Blueprint route paths not covered elsewhere."""
from unittest import mock

import pytest

from app import profile as profile_store
from app.builds import calcs, library
from tests.test_recommend import encode_code, make_xml


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(profile_store, "CACHE_DIR", tmp_path)
    monkeypatch.delenv(calcs.FLAG_ENV, raising=False)
    from app.main import app
    return app.test_client()


def test_library_list_carries_build_and_items(client):
    code = encode_code(make_xml("Warrior", "Titan", "Boneshatter"))
    assert client.post("/api/builds/library", json={"input": code}).status_code == 200
    entry = client.get("/api/builds/library").get_json()["builds"][0]
    assert isinstance(entry["build"]["items"], list)
    assert "pob_code" not in entry


@pytest.mark.parametrize("url", [
    "/api/builds/import", "/api/builds/library", "/api/builds/calcs",
    "/api/crafting/decision-tree", "/api/crafting/confirm",
])
@pytest.mark.parametrize("body", [[1], "text", 5])
def test_non_object_body_is_400(client, url, body):
    resp = client.post(url, json=body)
    assert resp.status_code == 400 and resp.get_json()["error"]


@pytest.mark.parametrize("url", ["/api/crafting/decision-tree", "/api/crafting/confirm"])
@pytest.mark.parametrize("over", [
    {"state": None}, {"state": "x"}, {"actions": 5}, {"outcomes": 5},
    {"targets": 5}, {"base_cost": "x"}, {"item_value": "x"}, {"last_outcome": "x"},
    {"actions": [{"id": "a", "available": True}],
     "outcomes": {"a": {"available": True, "outcomes": [{"probability": "x"}]}}},
])
def test_crafting_bad_input_is_400(client, url, over):
    if url.endswith("decision-tree") and "last_outcome" in over:
        pytest.skip("decision-tree ignores last_outcome")
    resp = client.post(url, json={"state": {}, **over})
    assert resp.status_code == 400 and resp.get_json()["error"]


@pytest.mark.parametrize("url", ["/api/crafting/decision-tree", "/api/crafting/confirm"])
def test_crafting_empty_tree(client, url):
    body = client.post(url, json={"state": {}}).get_json()
    assert body["tree"]["branches"] == [] and body["advice"][0]["kind"] == "stop"


def test_calcs_gate_precedes_decode(client):
    with mock.patch("app.builds.routes.xml_for_input") as decode, mock.patch("subprocess.run") as run:
        assert client.post("/api/builds/calcs", json={"input": "garbage!!"}).status_code == 501
    decode.assert_not_called()
    run.assert_not_called()
