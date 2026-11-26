"""HTTP client for the Auction House Data API (https://auctionhouse.tk.gg/data/).

Free community API without uptime guarantees: every call has a timeout, bounded retries with
exponential backoff for transient errors (network, 429, 5xx), and never retries 4xx.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)


class TkggError(Exception):
    """Base error for the community API."""


class TkggNotFound(TkggError):
    pass


class TkggUnavailable(TkggError):
    pass


class TkggBadResponse(TkggError):
    pass


class TkggClient:
    def __init__(
        self,
        base_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
        max_retries: int | None = None,
        backoff_base: float = 1.0,
        timeout: float | None = None,
    ) -> None:
        s = get_settings()
        self.base_url = (base_url or s.tkgg_base_url).rstrip("/")
        self.max_retries = s.tkgg_max_retries if max_retries is None else max_retries
        self.backoff_base = backoff_base
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout or s.tkgg_timeout_seconds, connect=15.0),
            headers={"User-Agent": s.user_agent, "Accept": "application/json", "Accept-Encoding": "gzip"},
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "TkggClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---------------------------------------------------------------- core
    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        attempt = 0
        last_exc: Exception | None = None
        while attempt <= self.max_retries:
            try:
                resp = self._client.get(path, params=params)
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                log.warning("tkgg %s network error (attempt %s): %s", path, attempt + 1, exc)
            else:
                if resp.status_code == 404:
                    raise TkggNotFound(self._error_message(resp) or f"404 for {path}")
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_exc = TkggUnavailable(f"HTTP {resp.status_code} for {path}")
                    log.warning("tkgg %s HTTP %s (attempt %s)", path, resp.status_code, attempt + 1)
                elif resp.status_code >= 400:
                    raise TkggError(f"HTTP {resp.status_code} for {path}: {self._error_message(resp)}")
                else:
                    try:
                        return resp.json()
                    except ValueError as exc:
                        raise TkggBadResponse(f"invalid JSON from {path}") from exc
            attempt += 1
            if attempt <= self.max_retries:
                time.sleep(self.backoff_base * (2 ** (attempt - 1)))
        raise TkggUnavailable(f"{path} unavailable after {self.max_retries + 1} attempts: {last_exc}")

    @staticmethod
    def _error_message(resp: httpx.Response) -> str | None:
        try:
            data = resp.json()
            if isinstance(data, dict) and isinstance(data.get("error"), str):
                return data["error"]
        except ValueError:
            pass
        return None

    # ---------------------------------------------------------------- endpoints
    def markets(self) -> dict:
        data = self.get_json("/api/markets")
        if not isinstance(data, dict) or not isinstance(data.get("houses"), list):
            raise TkggBadResponse("/api/markets: missing 'houses'")
        return data

    def market_overview(self, key: str, version: int | None = None) -> dict:
        params = {"v": version} if version else None
        data = self.get_json(f"/api/m/{key}", params=params)
        if not isinstance(data, dict):
            raise TkggBadResponse("overview is not an object")
        return data

    def item_history(self, key: str, item_id: int, hours: int = 168, version: int | None = None) -> dict:
        hours = max(1, min(720, int(hours)))
        params: dict[str, Any] = {"hours": hours}
        if version:
            params["v"] = version
        data = self.get_json(f"/api/m/{key}/item/{item_id}", params=params)
        if not isinstance(data, dict):
            raise TkggBadResponse("item history is not an object")
        return data

    def item_cross_market(self, item_id: int) -> dict:
        data = self.get_json(f"/api/x/{item_id}")
        if not isinstance(data, dict) or not isinstance(data.get("markets"), list):
            raise TkggBadResponse("/api/x: missing 'markets'")
        return data

    def recipes(self) -> dict:
        data = self.get_json("/api/recipes")
        if not isinstance(data, dict) or not isinstance(data.get("recipes"), list):
            raise TkggBadResponse("/api/recipes: missing 'recipes'")
        return data
