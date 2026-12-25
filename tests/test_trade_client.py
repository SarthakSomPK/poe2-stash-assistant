import pytest
import requests

import app.clients.trade_client as tc


class Reply:
    def __init__(self, status=200, data=None, headers=None):
        self.status_code, self.data, self.headers = status, data, headers or {}
        self.text = str(data)

    def json(self):
        if isinstance(self.data, str):
            raise ValueError("not json")
        return self.data


@pytest.fixture
def sleeps(monkeypatch):
    calls = []
    monkeypatch.setattr(tc.time, "sleep", calls.append)
    return calls


def client(*replies):
    session = requests.Session()
    queue, seen = list(replies), []

    def request(method, url, **kwargs):
        seen.append((method, url, kwargs))
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    session.request = request
    return tc.TradeClient(session), seen


def test_search_request(sleeps):
    c, seen = client(Reply(data={"id": "q", "result": ["a"], "total": 1}))
    assert c.search_account_items("Me#1", "Dawn League") == ("q", ["a"])
    method, url, kwargs = seen[0]
    assert method == "POST" and url.endswith("/search/poe2/Dawn%20League")
    assert kwargs["json"]["query"]["filters"]["trade_filters"]["filters"]["account"] == {"input": "Me#1"}


def test_fetch_batches_and_drops_nulls(sleeps):
    ids = [str(i) for i in range(tc.FETCH_BATCH_SIZE + 1)]
    c, seen = client(Reply(data={"result": [{"id": "0"}, None]}), Reply(data={"result": []}))
    assert c.fetch_items("q", ids) == [{"id": "0"}]
    assert len(seen) == 2 and seen[0][1].endswith("?query=q")


def test_error_status(sleeps):
    c, _ = client(Reply(503, "down"))
    with pytest.raises(tc.TradeApiError) as e:
        c.list_leagues()
    assert e.value.status_code == 503


def test_rate_limit_retries(sleeps):
    c, _ = client(Reply(429, headers={"Retry-After": "7"}), Reply(data={"result": []}))
    assert c.list_leagues() == []
    assert 7.0 in sleeps


def test_rate_limit_gives_up(sleeps):
    c, _ = client(*[Reply(429) for _ in range(5)])
    with pytest.raises(tc.TradeApiError) as e:
        c.list_leagues()
    assert e.value.status_code == 429


def test_unreadable_retry_after_falls_back(sleeps):
    c, _ = client(Reply(429, headers={"Retry-After": "soon"}), Reply(data={"result": []}))
    assert c.list_leagues() == []
    assert 5.0 in sleeps


@pytest.mark.parametrize("data", ["<html>", {"error": "x"}, []])
def test_malformed_reply(sleeps, data):
    c, _ = client(Reply(data=data))
    with pytest.raises(tc.TradeApiError):
        c.search_account_items("me", "L")


def test_network_failure_is_a_trade_error(sleeps):
    c, _ = client(requests.ConnectionError("offline"))
    with pytest.raises(tc.TradeApiError, match="offline"):
        c.list_leagues()
