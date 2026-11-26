"""Background synchronisation with auctionhouse.tk.gg.

Flow: WebSocket ``snapshot`` event for the configured market → verify it is newer than the stored
snapshot → download the overview (versioned URL ``?v=t``) → normalise → store → recompute
profitability/alerts → notify the browser (SSE).

Fallbacks: if the WebSocket is down, ``/api/markets`` (cheap, edge-cached 60 s) is checked every
``fallback_poll_minutes``; an overview is downloaded only when the snapshot time advanced, which keeps
us at ≤ 1 overview download per market per hour. If the API is unreachable the last stored data
keeps being served and the failure is written to ``sync_log``.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.events import broker
from app.integrations.tkgg.client import TkggClient, TkggError
from app.integrations.tkgg.live import LiveListener
from app.integrations.tkgg.parse import IncompleteResponse, parse_overview, parse_recipes
from app.services import alert_service, catalog_service, market_service, profitability_service, settings_service
from app.services.sync_log import write_log

log = logging.getLogger(__name__)


def _now_ms() -> int:
    return int(time.time() * 1000)


class SyncService:
    def __init__(self, client_factory: Callable[[], TkggClient] | None = None) -> None:
        self.settings = get_settings()
        self.client_factory = client_factory or TkggClient
        self.lock = asyncio.Lock()
        self.listener: LiveListener | None = None
        self.tasks: list[asyncio.Task] = []
        self._last_markets_check = 0.0
        self._last_overview_error: dict[str, float] = {}
        self.state: dict[str, Any] = {
            "ws": "disabled",
            "ws_error": None,
            "ws_reconnects": 0,
            "ws_last_message_at": None,
            "next_expected_t": None,
            "checking": [],
            "syncing": False,
            "last_sync_at": None,
            "last_result": None,
            "last_error": None,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self.tasks.append(asyncio.create_task(self._bootstrap(), name="sync-bootstrap"))
        if self.settings.ws_enabled:
            self.listener = LiveListener(
                self.settings.tkgg_ws_url,
                on_message=self._on_ws_message,
                on_state=self._on_ws_state,
                heartbeat_seconds=self.settings.ws_heartbeat_seconds,
                pong_timeout_seconds=self.settings.ws_pong_timeout_seconds,
            )
            await self.listener.subscribe(self.active_market_key())
            self.tasks.append(asyncio.create_task(self.listener.run(), name="sync-ws"))
        self.tasks.append(asyncio.create_task(self._fallback_loop(), name="sync-fallback"))

    async def stop(self) -> None:
        if self.listener:
            self.listener.stop()
        for t in self.tasks:
            t.cancel()
        for t in self.tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self.tasks.clear()

    # ------------------------------------------------------------------ helpers
    def active_market_key(self) -> str:
        with session_scope() as s:
            return settings_service.ensure_market_configuration(s).market_key

    def _auto_update_enabled(self) -> bool:
        with session_scope() as s:
            return bool(settings_service.get(s, "sync.auto_update"))

    def _publish_status(self) -> None:
        broker.publish("sync_status", self.public_state())

    def public_state(self) -> dict[str, Any]:
        st = dict(self.state)
        if self.listener:
            st["ws_reconnects"] = self.listener.reconnects
        return st

    # ------------------------------------------------------------------ websocket callbacks
    async def _on_ws_state(self, state: str, error: str | None) -> None:
        if state == "error":
            self.state["ws_error"] = error
        elif state == "connected":
            self.state["ws_error"] = None
        if state != "error":
            self.state["ws"] = state
        self._publish_status()

    async def _on_ws_message(self, msg: dict[str, Any]) -> None:
        self.state["ws_last_message_at"] = datetime.now(timezone.utc).isoformat()
        mtype = msg.get("type")
        if mtype == "status":
            self.state["next_expected_t"] = msg.get("nextAt")
            self.state["checking"] = msg.get("checking") or []
            self._publish_status()
        elif mtype == "snapshot":
            key = msg.get("key")
            t = msg.get("t")
            if key == self.active_market_key() and isinstance(t, int):
                if await asyncio.to_thread(self._auto_update_enabled):
                    asyncio.create_task(self.sync_market(expected_t=t, reason="websocket"))

    # ------------------------------------------------------------------ loops
    async def _bootstrap(self) -> None:
        """At startup: load what is missing or stale, without blocking the API if the source is down."""
        try:
            await self.refresh_markets(reason="startup")
        except Exception as exc:  # noqa: BLE001
            log.warning("startup markets refresh failed: %s", exc)
        try:
            await self.refresh_recipes(force=False, reason="startup")
        except Exception as exc:  # noqa: BLE001
            log.warning("startup recipes refresh failed: %s", exc)
        try:
            from app.services.startup import auto_import_spreadsheet

            report = await asyncio.to_thread(auto_import_spreadsheet)
            if report:
                broker.publish("spreadsheet_imported", report)
        except Exception as exc:  # noqa: BLE001
            log.warning("automatic spreadsheet import failed: %s", exc)
        try:
            await self.sync_market(reason="startup")
        except Exception as exc:  # noqa: BLE001
            log.warning("startup market sync failed: %s", exc)

    async def _fallback_loop(self) -> None:
        poll_s = self.settings.fallback_poll_minutes * 60
        last_poll = time.monotonic()
        last_recipes_check = time.monotonic()
        while True:
            await asyncio.sleep(60)
            try:
                now = time.monotonic()
                ws_ok = self.listener is not None and self.listener.connected
                if not ws_ok and now - last_poll >= poll_s and await asyncio.to_thread(self._auto_update_enabled):
                    last_poll = now
                    await self.sync_market(reason="fallback")
                # Even with the WS connected, a missed event is caught by a light hourly check.
                elif ws_ok and now - last_poll >= 3600:
                    last_poll = now
                    await self.sync_market(reason="hourly-check")
                if now - last_recipes_check >= 24 * 3600:
                    last_recipes_check = now
                    await self.refresh_recipes(force=False, reason="daily-check")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("fallback loop error: %s", exc)

    # ------------------------------------------------------------------ operations
    async def refresh_markets(self, reason: str = "manual") -> dict:
        return await asyncio.to_thread(self._refresh_markets_blocking, reason)

    async def refresh_recipes(self, force: bool = False, reason: str = "manual") -> dict:
        async with self.lock:
            self.state["syncing"] = True
            self._publish_status()
            try:
                result = await asyncio.to_thread(self._refresh_recipes_blocking, force, reason)
            finally:
                self.state["syncing"] = False
        if result.get("status") == "success":
            broker.publish("recipes_updated", result)
        self._publish_status()
        return result

    async def sync_market(self, expected_t: int | None = None, reason: str = "manual") -> dict:
        async with self.lock:
            self.state["syncing"] = True
            self._publish_status()
            try:
                result = await asyncio.to_thread(self._sync_market_blocking, expected_t, reason)
            finally:
                self.state["syncing"] = False
        self.state["last_result"] = result
        if result.get("status") == "success":
            self.state["last_sync_at"] = datetime.now(timezone.utc).isoformat()
            self.state["last_error"] = None
            broker.publish("snapshot_ingested", result)
            for alert in result.get("alerts", []):
                broker.publish("price_alert", alert)
        elif result.get("status") == "error":
            self.state["last_error"] = result.get("message")
        self._publish_status()
        return result

    async def on_market_changed(self) -> dict:
        key = self.active_market_key()
        if self.listener:
            await self.listener.subscribe(key)
        result = await self.sync_market(reason="market-changed")
        if result.get("status") != "success":
            # stored data for that market (if any) still needs prices recomputed for the new key
            await self.recompute()
        return result

    async def recompute(self) -> dict:
        async with self.lock:
            result = await asyncio.to_thread(self._recompute_blocking)
        broker.publish("profit_recomputed", result)
        return result

    # ------------------------------------------------------------------ blocking implementations (run in threads)
    def _refresh_markets_blocking(self, reason: str) -> dict:
        started = datetime.now(timezone.utc)
        try:
            with self.client_factory() as client:
                payload = client.markets()
            with session_scope() as s:
                markets = market_service.upsert_markets(s, payload)
            self._last_markets_check = time.monotonic()
            write_log("markets", "success", f"{len(markets)} mercados ({reason})", items_count=len(markets), started_at=started)
            return {"status": "success", "count": len(markets)}
        except (TkggError, IncompleteResponse) as exc:
            write_log("markets", "error", str(exc), started_at=started)
            return {"status": "error", "message": str(exc)}

    def _refresh_recipes_blocking(self, force: bool, reason: str) -> dict:
        started = datetime.now(timezone.utc)
        with session_scope() as s:
            if not force and not catalog_service.recipes_due(s, self.settings.recipes_refresh_days):
                return {"status": "skipped", "message": "receitas atualizadas recentemente"}
        try:
            with self.client_factory() as client:
                raw = client.recipes()
            payload = parse_recipes(raw)
            if not payload.recipes:
                raise IncompleteResponse("nenhuma receita na resposta")
            with session_scope() as s:
                stats = catalog_service.import_recipes(s, payload)
                profitability_service.recompute(s)
            write_log("recipes", "success", f"receitas importadas ({reason})", items_count=len(payload.recipes), details=stats, started_at=started)
            return {"status": "success", **stats}
        except (TkggError, IncompleteResponse) as exc:
            write_log("recipes", "error", str(exc), started_at=started)
            return {"status": "error", "message": str(exc)}

    def _sync_market_blocking(self, expected_t: int | None, reason: str) -> dict:
        started = datetime.now(timezone.utc)
        key = self.active_market_key()
        remote_t = expected_t
        try:
            with session_scope() as s:
                latest = market_service.latest_snapshot(s, key)
                latest_t = latest.snapshot_t if latest else None
            if remote_t is None:
                # cheap check: /api/markets is edge-cached for 60 s
                with self.client_factory() as client:
                    payload = client.markets()
                with session_scope() as s:
                    market_service.upsert_markets(s, payload)
                    key = settings_service.ensure_market_configuration(s).market_key
                    mk = s.get(market_service.Market, key)
                    remote_t = mk.snapshot_t if mk else None
                    latest = market_service.latest_snapshot(s, key)
                    latest_t = latest.snapshot_t if latest else None
            if remote_t is None:
                write_log("overview", "skipped", "mercado ainda sem snapshot", market_key=key, started_at=started)
                return {"status": "skipped", "message": "mercado ainda sem snapshot", "market_key": key}
            if latest_t is not None and remote_t <= latest_t:
                return {"status": "up_to_date", "market_key": key, "snapshot_t": latest_t}
            last_err = self._last_overview_error.get(f"{key}:{remote_t}")
            if reason != "manual" and last_err and time.monotonic() - last_err < 300:
                return {"status": "skipped", "message": "aguardando antes de nova tentativa", "market_key": key}

            with self.client_factory() as client:
                raw = client.market_overview(key, version=remote_t)
            overview = parse_overview(raw)
            if overview.t is None:
                write_log("overview", "skipped", "overview sem snapshot (t=null)", market_key=key, started_at=started)
                return {"status": "skipped", "message": "overview sem snapshot", "market_key": key}
            if not overview.items:
                raise IncompleteResponse("overview sem itens")
            with session_scope() as s:
                snap = market_service.ingest_overview(s, key, overview)
                if snap is None:
                    return {"status": "up_to_date", "market_key": key, "snapshot_t": overview.t}
                retention = int(settings_service.get(s, "sync.retention_days"))
                pruned = market_service.prune_snapshots(s, key, retention)
                profit = profitability_service.recompute(s)
                fired = alert_service.evaluate_alerts(s, snap.id)
                snap_id, snap_t = snap.id, snap.snapshot_t
            write_log(
                "overview",
                "success",
                f"snapshot ingerido ({reason})",
                market_key=key,
                items_count=len(overview.items),
                snapshot_t=snap_t,
                details={"skipped_rows": overview.skipped, "pruned": pruned, "recipes": profit["recipes"]},
                started_at=started,
            )
            return {
                "status": "success",
                "market_key": key,
                "snapshot_id": snap_id,
                "snapshot_t": snap_t,
                "items": len(overview.items),
                "alerts": fired,
                "reason": reason,
            }
        except (TkggError, IncompleteResponse) as exc:
            if remote_t:
                self._last_overview_error[f"{key}:{remote_t}"] = time.monotonic()
            write_log("overview", "error", str(exc), market_key=key, started_at=started)
            return {"status": "error", "message": str(exc), "market_key": key}

    def _recompute_blocking(self) -> dict:
        with session_scope() as s:
            return profitability_service.recompute(s)


_service: SyncService | None = None


def get_sync_service() -> SyncService:
    global _service
    if _service is None:
        _service = SyncService()
    return _service


def set_sync_service(service: SyncService | None) -> None:
    global _service
    _service = service
