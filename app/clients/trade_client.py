"""Client for GGG's PoE2 trade search API.

This is the same JSON API (`/api/trade2/...` on www.pathofexile.com) that the
official trade website's own front-end calls, and that essentially every
third-party price-check tool has used for years. It is not part of GGG's
documented OAuth developer API (that one only covers PoE1 public stash tabs
and requires registering an application); this is the plain public website
API, reachable with no login, no session cookie and no developer
registration, the same way anyone's browser reaches it when they search
https://www.pathofexile.com/trade2.

How account items are found: in PoE2, items placed in a stash tab you've
marked "Public" are listed as sellable items on the official trade site
under your account (this is also how the community PoeStash Sync browser
extension works, since GGG's OAuth API does not expose a PoE2 stash
endpoint at all). So "scan my stash" here really means "search the trade
site for listings under my account name" -- which only sees items in
*public* tabs, and (per GGG's existing trade-search behaviour) most likely
only items that carry a price note. That's a real limitation, not a bug;
see README.md.
"""
import time
import logging
from dataclasses import dataclass, field
from typing import Optional

import requests

from app.config import (
    FETCH_BATCH_SIZE,
    MIN_SECONDS_BETWEEN_TRADE_CALLS,
    POE_LEAGUES_URL,
    POE_STATS_URL,
    POE_TRADE_BASE,
    STATS_CACHE_TTL_SECONDS,
    TRADE_SEARCH_RESULT_CAP,
    USER_AGENT,
)
from app.storage import cache

logger = logging.getLogger(__name__)


class TradeApiError(RuntimeError):
    def __init__(self, status_code: int, body: str):
        super().__init__(f"PoE trade API returned {status_code}: {body[:300]}")
        self.status_code = status_code
        self.body = body


@dataclass
class RateLimiter:
    """Paces requests conservatively and backs off hard on 429s.

    We don't try to be clever and parse GGG's X-Rate-Limit-Rules precisely;
    a manual, single-user "scan my stash" tool just needs to never trip
    their limiter, so a fixed minimum gap plus exponential backoff on 429 is
    simpler, safer and easier to verify correct.
    """

    min_gap_seconds: float = MIN_SECONDS_BETWEEN_TRADE_CALLS
    _last_call: float = field(default=0.0, init=False)

    def wait(self):
        elapsed = time.monotonic() - self._last_call
        remaining = self.min_gap_seconds - elapsed
        if remaining > 0:
            time.sleep(remaining)
        self._last_call = time.monotonic()


class TradeClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or requests.Session()
        self.session.headers.update(
            {"User-Agent": USER_AGENT, "Accept": "application/json"}
        )
        self._limiter = RateLimiter()

    def _request(self, method: str, url: str, **kwargs) -> dict:
        backoff = 5.0
        for attempt in range(5):
            self._limiter.wait()
            try:
                resp = self.session.request(method, url, timeout=20, **kwargs)
            except requests.RequestException as exc:
                raise TradeApiError(0, f"request failed: {exc}") from exc
            if resp.status_code == 429:
                try:
                    retry_after = float(resp.headers.get("Retry-After", backoff))
                except ValueError:
                    retry_after = backoff
                logger.warning("Rate limited by trade API, sleeping %.1fs", retry_after)
                time.sleep(retry_after)
                backoff *= 2
                continue
            if resp.status_code >= 400:
                raise TradeApiError(resp.status_code, resp.text)
            try:
                data = resp.json()
            except ValueError as exc:
                raise TradeApiError(resp.status_code, f"not JSON: {resp.text}") from exc
            if not isinstance(data, dict):
                raise TradeApiError(resp.status_code, f"unexpected reply: {resp.text}")
            return data
        raise TradeApiError(429, "Exceeded retry attempts after repeated 429s")

    def list_leagues(self) -> list[dict]:
        return self._request("GET", POE_LEAGUES_URL)["result"]

    def get_stats(self) -> list[dict]:
        """The trade stat taxonomy: every filterable stat id plus its display
        text template (with '#' placeholders for numeric values). Cached for
        a week since this barely changes between patches.
        """
        cached = cache.get("trade_stats", ttl_seconds=STATS_CACHE_TTL_SECONDS)
        if cached is not None:
            return cached
        data = self._request("GET", POE_STATS_URL)["result"]
        cache.put("trade_stats", data)
        return data

    def search_account_items(self, account_name: str, league: str) -> tuple[str, list[str]]:
        """Returns (query_id, item_ids) for every item currently listed under
        this account name in the given league. Capped at
        TRADE_SEARCH_RESULT_CAP ids by GGG's own API (not a choice we made).
        """
        body = {
            "query": {
                "status": {"option": "any"},
                "stats": [{"type": "and", "filters": []}],
                "filters": {
                    "trade_filters": {
                        "filters": {"account": {"input": account_name}}
                    }
                },
            }
        }
        url = f"{POE_TRADE_BASE}/search/poe2/{requests.utils.quote(league)}"
        data = self._request("POST", url, json=body)
        if "id" not in data:
            raise TradeApiError(200, f"search reply has no query id: {data}")
        ids = data.get("result", [])
        total = data.get("total", len(ids))
        if total > TRADE_SEARCH_RESULT_CAP:
            logger.warning(
                "Account %s has %d listed items but the trade API only returns "
                "the first %d; some items will be missing from this scan.",
                account_name, total, TRADE_SEARCH_RESULT_CAP,
            )
        return data["id"], ids

    def fetch_items(self, query_id: str, item_ids: list[str]) -> list[dict]:
        """Fetches full item + listing data for up to FETCH_BATCH_SIZE ids at
        a time (GGG's own limit), batching transparently for more.
        """
        results: list[dict] = []
        for i in range(0, len(item_ids), FETCH_BATCH_SIZE):
            batch = item_ids[i : i + FETCH_BATCH_SIZE]
            url = f"{POE_TRADE_BASE}/fetch/{','.join(batch)}?query={query_id}"
            data = self._request("GET", url)
            results.extend(r for r in data.get("result", []) if r is not None)
        return results

    def search_similar(
        self, league: str, rarity: Optional[str], base_type: Optional[str], stat_filters: list[dict]
    ) -> tuple[str, list[str], int]:
        """A generic comparable-item search: same base type / rarity plus a
        handful of stat filters (used by the pricing engine to find
        comparables for a rare item). Returns (query_id, item_ids, total).
        """
        filters: dict = {}
        if rarity:
            filters["type_filters"] = {"filters": {"rarity": {"option": rarity.lower()}}}
        query: dict = {
            "status": {"option": "online"},
            "stats": [{"type": "and", "filters": stat_filters}],
        }
        if base_type:
            query["type"] = base_type
        if filters:
            query["filters"] = filters
        body = {"query": query, "sort": {"price": "asc"}}
        url = f"{POE_TRADE_BASE}/search/poe2/{requests.utils.quote(league)}"
        data = self._request("POST", url, json=body)
        ids = data.get("result", [])
        return data["id"], ids, data.get("total", len(ids))
