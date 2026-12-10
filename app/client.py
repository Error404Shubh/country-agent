"""REST Countries v5 client: lookup, match selection, retries, small TTL cache.

v5 differences from the old v3.1 API that matter here: it needs a Bearer key,
responses are wrapped as {"data": {"objects": [...]}}, and names/codes live
under `names.*` / `codes.*`.
"""
import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from urllib.parse import quote

import httpx

from .config import Settings

log = logging.getLogger("countries.client")

_VALID_NAME = re.compile(r"^[^\W\d_][\w .'’()\-]{0,78}$", re.UNICODE)
_RETRY_STATUS = {429, 500, 502, 503, 504}


@dataclass
class Lookup:
    status: str  # ok | not_found | ambiguous | invalid | upstream_error
    record: dict | None = None
    candidates: list[str] = field(default_factory=list)


class TTLCache:
    """Process-local, bounded. Not shared between workers, which is fine:
    a miss just costs one upstream call."""

    def __init__(self, ttl_s: int, max_items: int):
        self._ttl, self._max = ttl_s, max_items
        self._data: dict = {}

    def get(self, key):
        hit = self._data.get(key)
        if not hit:
            return None
        expires, value = hit
        if expires < time.monotonic():
            self._data.pop(key, None)
            return None
        return value

    def set(self, key, value):
        if len(self._data) >= self._max:
            self._data.pop(next(iter(self._data)))  # oldest insert
        self._data[key] = (time.monotonic() + self._ttl, value)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def pick_match(query: str, records: list[dict]) -> Lookup:
    """A substring search for 'India' also returns 'British Indian Ocean Territory'.
    Prefer an exact name/code match; otherwise a single hit is fine; several
    non-exact hits means we should ask rather than guess."""
    q = _norm(query)
    for r in records:
        n, c = r.get("names") or {}, r.get("codes") or {}
        known = {n.get("common"), n.get("official"), c.get("alpha_2"), c.get("alpha_3"),
                 *(n.get("alternates") or [])}
        if q in {_norm(x) for x in known if isinstance(x, str)}:
            return Lookup("ok", record=r)
    if len(records) == 1:
        return Lookup("ok", record=records[0])
    cands = sorted({r["names"]["common"] for r in records if (r.get("names") or {}).get("common")})[:5]
    return Lookup("ambiguous", candidates=cands)


class CountryClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self.s = settings
        headers = {"Accept": "application/json", "User-Agent": "country-agent/1.0"}
        if settings.countries_api_key:
            headers["Authorization"] = f"Bearer {settings.countries_api_key}"
        self._http = http or httpx.AsyncClient(timeout=settings.http_timeout_s, headers=headers)
        self._cache = TTLCache(settings.cache_ttl_s, settings.cache_max_items)

    async def aclose(self):
        await self._http.aclose()

    async def lookup(self, name: str, api_keys: list[str]) -> Lookup:
        name = re.sub(r"\s+", " ", name).strip()
        if not _VALID_NAME.match(name):
            return Lookup("invalid")

        cache_key = (_norm(name), tuple(api_keys))
        cached = self._cache.get(cache_key)
        if cached:
            return cached

        q = quote(name, safe="")
        shape = {"response_fields": ",".join(api_keys)}
        attempts = []
        if re.fullmatch(r"[A-Za-z]{2}", name):
            attempts.append((f"/codes.alpha_2/{q}", shape))
        elif re.fullmatch(r"[A-Za-z]{3}", name):
            attempts.append((f"/codes.alpha_3/{q}", shape))
        attempts.append((f"/names.common/{q}", shape))                 # exact, case-insensitive
        attempts.append(("/name", {**shape, "q": name, "limit": 10}))  # common/official/alternates/native

        result = Lookup("not_found")
        for path, params in attempts:
            status, records = await self._get(path, params)
            if status == "upstream_error":
                return Lookup("upstream_error")
            if not records:
                continue
            result = pick_match(name, records)
            break

        if result.status == "ok":
            self._cache.set(cache_key, result)
        return result

    async def _get(self, path: str, params: dict):
        """Returns ("ok", records) | ("not_found", []) | ("upstream_error", [])."""
        url = self.s.base_url + path
        for attempt in range(self.s.retries + 1):
            try:
                resp = await self._http.get(url, params=params)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                log.warning("upstream transport error path=%s attempt=%d err=%r", path, attempt, e)
            else:
                code = resp.status_code
                if code == 200:
                    try:
                        objs = resp.json()["data"]["objects"]
                        return "ok", [o for o in objs if isinstance(o, dict)]
                    except (ValueError, KeyError, TypeError):
                        log.error("upstream 200 with unexpected body=%r", resp.text[:200])
                        return "upstream_error", []
                if code in (400, 404):
                    return "not_found", []
                if code in _RETRY_STATUS:
                    log.warning("upstream status=%s path=%s attempt=%d", code, path, attempt)
                else:
                    # 401 bad key, 403 account frozen/quota, 410 version retired, ...
                    # Not retryable and not the user's fault: shout in the logs.
                    log.error("upstream refused status=%s url=%s body=%r", code, resp.url, resp.text[:200])
                    return "upstream_error", []
            if attempt < self.s.retries:
                await asyncio.sleep(0.3 * 2 ** attempt)
        return "upstream_error", []
