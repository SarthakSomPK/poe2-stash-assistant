"""Blueprint route paths not covered elsewhere."""
import json
from types import SimpleNamespace
from unittest import mock

import pytest

from app import profile as profile_store
from app.builds import advice, calcs, library, routes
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


def test_incomplete_library_entries_are_skipped_and_kept(client):
    good = client.post("/api/builds/library", json={"input": encode_code(make_xml("Warrior", "Titan", "Boneshatter"))})
    assert good.status_code == 200
    bad = [{"id": "nobuild", "added_at": 1}, {"id": "notime", "build": {}},
           {"id": "badbuild", "added_at": 1, "build": "x"}, {"id": "badtime", "added_at": "x", "build": {}}, "junk"]
    path = library.library_path()
    path.write_text(json.dumps(bad + json.loads(path.read_text(encoding="utf-8"))), encoding="utf-8")

    resp = client.get("/api/builds/library")
    assert resp.status_code == 200
    assert [b["id"] for b in resp.get_json()["builds"]] == [good.get_json()["id"]]

    # Saving for another reason must not drop them from the file.
    second = client.post("/api/builds/library", json={"input": encode_code(make_xml("Witch", "Infernalist", "Spark"))})
    assert client.delete(f"/api/builds/library/{good.get_json()['id']}").status_code == 200
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored[:len(bad)] == bad
    assert [b["id"] for b in stored[len(bad):]] == [second.get_json()["id"]]


def test_tree_payload_carries_solve_available():
    tree = SimpleNamespace(root_state={}, root_expected_cost=None, root_feasible=False,
                           root_bound=None, solve_available=True, branches=[])
    assert routes._tree_payload(tree)["solve_available"] is True


@pytest.mark.parametrize("extra,expected", [
    ({}, False),
    ({"solveResult": {"markov": {"expectedCost": 1, "feasible": True}}}, True),
])
def test_decision_tree_reports_solve_available(client, extra, expected):
    body = client.post("/api/crafting/decision-tree", json={"state": {}, **extra}).get_json()
    assert body["tree"]["solve_available"] is expected


def test_unknown_advice_passes_through(client):
    text = "The optimiser returned no result for this item, so the expected cost is unknown."
    with mock.patch.object(advice, "advise", return_value=[advice.Advice("unknown", text)]):
        body = client.post("/api/crafting/decision-tree", json={"state": {}}).get_json()
    assert body["advice"] == [{"kind": "unknown", "reason": text}]


def test_unknown_cost_reaches_json_as_null(client):
    with mock.patch("app.builds.routes.recommender.recommend", return_value={"est_cost_chaos": None}):
        resp = client.post("/api/builds/recommend", json={"league": "L", "level": 1})
    assert resp.get_json() == {"est_cost_chaos": None}
