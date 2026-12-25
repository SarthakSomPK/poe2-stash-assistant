import json
from pathlib import Path

import pytest

import app.scanner as scanner
from app.clients.ninja_client import PriceIndex
from app.clients.trade_client import TradeApiError

FIXTURE = Path(__file__).parent / "fixtures" / "sample_fetch_raw.json"
RAW = json.loads(FIXTURE.read_text(encoding="utf-8-sig"))["result"]


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setattr(scanner.cache, "CACHE_DB_PATH", tmp_path / "cache.sqlite")
    monkeypatch.setattr(scanner.NinjaClient, "build_price_index", lambda self, league: PriceIndex())
    monkeypatch.setattr(scanner.TradeClient, "search_similar", lambda self, *a, **k: ("q", [], 0))


def stash(monkeypatch, entries=(), error=None):
    def search(self, account, league):
        if error:
            raise error
        return "q", [e["id"] for e in entries]

    monkeypatch.setattr(scanner.TradeClient, "search_account_items", search)
    monkeypatch.setattr(scanner.TradeClient, "fetch_items", lambda self, q, ids: list(entries))


def test_normal_scan_then_rescan(monkeypatch):
    stash(monkeypatch, RAW)
    first = scanner.run_scan("me", "L")
    assert first["item_count"] == len(first["recommendations"]) == len(RAW) > 0
    assert len(first["sync"]["new_ids"]) == len(RAW)
    json.dumps(first)
    assert scanner.run_scan("me", "L")["sync"]["new_ids"] == []


def test_empty_stash(monkeypatch):
    stash(monkeypatch)
    out = scanner.run_scan("me", "L")
    assert out["item_count"] == 0 and out["recommendations"] == []
    assert out["total_estimated_chaos_value"] == 0


@pytest.mark.parametrize("error", [TradeApiError(429, "limited"), TradeApiError(502, "bad reply")])
def test_failure_keeps_last_snapshot(monkeypatch, error):
    stash(monkeypatch, RAW)
    scanner.run_scan("me", "L")
    stash(monkeypatch, error=error)
    with pytest.raises(TradeApiError):
        scanner.run_scan("me", "L")
    stash(monkeypatch, RAW)
    assert scanner.run_scan("me", "L")["sync"]["new_ids"] == []
