"""Zero-dependency client for the US Secretary of State New Business Filings API (Zyla API Hub listing 16138)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterator, Optional

from .models import (
    EntityResult,
    Filing,
    Health,
    SearchResult,
    StatesResult,
    StatsResult,
)

ZYLA_API_BASE = (
    "https://zylalabs.com/api/16138/us-secretary-of-state-new-business-filings-api"
)
ORIGIN_BASE = "https://new-us-filings-api.45-81-7-108.nip.io"
SUPPORTED_STATES = ("CO", "CT", "NY", "OR", "TX")
ENTITY_TYPES = ("LLC", "Corporation", "LP", "Nonprofit", "Other")
STATUSES = ("Active", "Inactive", "Unknown")
ENDPOINTS = {
    "search": "46437/search-new-business-filings",
    "entity": "46438/lookup-business-entity-by-state-and-id",
    "stats": "46439/get-state-filing-statistics",
    "states": "46440/list-supported-states-and-freshness",
}
DEFAULT_USER_AGENT = "us-business-filings-api-sdk-python/1.0"
BUYER_URL = (
    "https://zylalabs.com/api-marketplace/company+data/"
    "us+secretary+of+state+new+business+filings+api/16138"
)

_ERROR_HINTS = {
    400: "Use one of the supported states: CO, CT, NY, OR, TX. Check parameter ranges in the README.",
    401: "Check ZYLA_API_KEY. Get a key from the Free plan or 8-day trial on Zyla API Hub.",
    404: "Entity not found. Check state and entity_id, or retry with live=True.",
    422: "A parameter is outside its allowed range. See the README parameter tables.",
    429: "Plan rate limit reached. Wait and retry (60 to 240 requests per minute depending on plan).",
}


class UsBusinessFilingsError(Exception):
    """A user-facing API or network error. The message never includes the API key."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        detail: str = "",
        hint: str = "",
    ) -> None:
        text = message + (f" {hint}" if hint else "")
        super().__init__(text)
        self.message = message
        self.status = status
        self.detail = detail
        self.hint = hint


def _build_url(base: str, path: str, params: Optional[Dict[str, Any]] = None) -> str:
    url = f"{base.rstrip('/')}/{path.lstrip('/')}"
    clean: Dict[str, str] = {}
    for key, value in (params or {}).items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, str) and value == "":
            continue
        clean[str(key)] = str(value)
    return url + ("?" + urllib.parse.urlencode(clean) if clean else "")


def _error_detail(raw: str) -> str:
    try:
        payload = json.loads(raw)
    except ValueError:
        return raw.strip()
    if isinstance(payload, dict):
        found = payload.get("detail") or payload.get("message") or payload.get("error")
        if found is not None:
            return found if isinstance(found, str) else json.dumps(found, ensure_ascii=False)
    return json.dumps(payload, ensure_ascii=False)


class UsBusinessFilingsClient:
    """Query newly registered US businesses through the Zyla API Hub listing.

    Buyers pass a Zyla API key as ``api_key`` or through ``ZYLA_API_KEY``.
    ``base_url`` and ``health_base_url`` can be overridden for local test
    servers (``US_FILINGS_API_BASE`` and ``US_FILINGS_HEALTH_BASE`` are also read).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        health_base_url: Optional[str] = None,
        timeout: float = 30.0,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        env_key = api_key if api_key is not None else os.environ.get("ZYLA_API_KEY", "")
        self.api_key = env_key.strip()
        self.base_url = (
            base_url or os.environ.get("US_FILINGS_API_BASE") or ZYLA_API_BASE
        ).rstrip("/")
        self.health_base_url = (
            health_base_url
            or os.environ.get("US_FILINGS_HEALTH_BASE")
            or ORIGIN_BASE
        ).rstrip("/")
        self.timeout = timeout
        self.user_agent = user_agent

    def _request_json(self, url: str, *, auth: bool = True) -> Dict[str, Any]:
        headers = {"Accept": "application/json", "User-Agent": self.user_agent}
        if auth:
            if not self.api_key:
                raise UsBusinessFilingsError(
                    "ZYLA_API_KEY is not set. Subscribe to the Free plan (100 requests per month) "
                    "or start the 8-day trial at "
                    + BUYER_URL
                    + ", then pass api_key or export ZYLA_API_KEY."
                )
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            detail = _error_detail(raw)
            hint = _ERROR_HINTS.get(exc.code, "")
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                if retry_after:
                    hint = f"Plan rate limit reached ({retry_after}s retry-after). Wait and retry."
            message = f"HTTP {exc.code}: {detail or 'no response body'}"
            raise UsBusinessFilingsError(
                message, status=exc.code, detail=detail, hint=hint
            ) from None
        except urllib.error.URLError as exc:
            raise UsBusinessFilingsError(f"Network error: {exc.reason}") from None
        try:
            data = json.loads(body)
        except ValueError:
            raise UsBusinessFilingsError("API returned a non-JSON response.") from None
        if not isinstance(data, dict):
            raise UsBusinessFilingsError("API returned JSON that is not an object.")
        return data

    def search(
        self,
        *,
        state: Optional[str] = None,
        q: Optional[str] = None,
        entity_type: Optional[str] = None,
        status: Optional[str] = None,
        city: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        days: Optional[int] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> SearchResult:
        params = {
            "state": state.strip().upper() if state else None,
            "q": q,
            "entity_type": entity_type,
            "status": status,
            "city": city,
            "since": since,
            "until": until,
            "days": days,
            "limit": limit,
            "offset": offset,
        }
        url = _build_url(self.base_url, ENDPOINTS["search"], params)
        return SearchResult.from_dict(self._request_json(url))

    def get_entity(
        self, *, state: str, entity_id: str, live: bool = False
    ) -> EntityResult:
        if not state or not entity_id:
            raise UsBusinessFilingsError("get_entity requires state and entity_id")
        params = {
            "state": state.strip().upper(),
            "entity_id": entity_id,
            "live": True if live else None,
        }
        url = _build_url(self.base_url, ENDPOINTS["entity"], params)
        return EntityResult.from_dict(self._request_json(url))

    def stats(self, *, state: Optional[str] = None, days: int = 30) -> StatsResult:
        params = {
            "state": state.strip().upper() if state else None,
            "days": days,
        }
        url = _build_url(self.base_url, ENDPOINTS["stats"], params)
        return StatsResult.from_dict(self._request_json(url))

    def states(self) -> StatesResult:
        url = _build_url(self.base_url, ENDPOINTS["states"])
        return StatesResult.from_dict(self._request_json(url))

    def health(self) -> Health:
        url = _build_url(self.health_base_url, "/health")
        return Health.from_dict(self._request_json(url, auth=False))

    def iter_filings(
        self,
        *,
        state: Optional[str] = None,
        q: Optional[str] = None,
        entity_type: Optional[str] = None,
        status: Optional[str] = None,
        city: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        days: Optional[int] = None,
        page_size: int = 100,
        offset: int = 0,
        max_offset: int = 10000,
    ) -> Iterator[Filing]:
        if not 1 <= page_size <= 100:
            raise UsBusinessFilingsError("page_size must be between 1 and 100")
        cursor = max(0, offset)
        while True:
            page = self.search(
                state=state,
                q=q,
                entity_type=entity_type,
                status=status,
                city=city,
                since=since,
                until=until,
                days=days,
                limit=page_size,
                offset=cursor,
            )
            for filing in page.filings:
                yield filing
            if not page.filings or page.count == 0:
                break
            next_offset = page.offset + page.count
            if next_offset >= page.total or next_offset > max_offset or next_offset <= cursor:
                break
            cursor = next_offset
