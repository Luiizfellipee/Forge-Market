"""Item history: on-demand from the API (cached per snapshot version) with local fallback."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.integrations.tkgg.client import TkggClient, TkggError, TkggNotFound
from app.integrations.tkgg.parse import (
    OVERVIEW_FIELDS,
    parse_book,
    parse_daily,
    parse_series,
    parse_trades,
    row_by_name,
    as_int,
)
from app.models import ItemDailyStat, ItemHistoryCache, MarketItemStat, MarketSnapshot
from app.services import market_service
from app.services.sync_log import write_log

_compare_cache: dict[int, tuple[float, dict]] = {}
COMPARE_TTL = 600


def normalize_history(payload: dict) -> dict:
    fields = payload.get("f") or []
    siblings = []
    of = payload.get("of") or []
    for sib in payload.get("siblings") or []:
        house = sib.get("house") or {}
        o = row_by_name(of, sib.get("o")) if sib.get("o") is not None else None
        siblings.append(
            {
                "key": house.get("key"),
                "faction": house.get("faction"),
                "faction_name": market_service.FACTION_LABELS.get(house.get("faction") or "", house.get("faction")),
                "grp": house.get("grp"),
                "snapshot_t": house.get("snapshot"),
                "stats": {OVERVIEW_FIELDS.get(k, k): as_int(v) for k, v in o.items()} if o else None,
            }
        )
    method = payload.get("method")
    return {
        "item": payload.get("item"),
        "fields": fields,
        "hourly": parse_series(fields, payload.get("series") or {}),
        "daily": parse_daily(payload.get("daily")),
        "trades": parse_trades(payload.get("trades")),
        "book": parse_book(payload.get("book")),
        "book_more": as_int(payload.get("bookMore")),
        "book_t": as_int(payload.get("bookT")),
        "method": method if isinstance(method, dict) else None,
        "siblings": siblings,
    }


def get_item_history(
    session: Session, market_key: str, item_id: int, hours: int, client_factory: Callable[[], TkggClient] = TkggClient
) -> dict:
    hours = max(1, min(720, hours))
    snap = market_service.latest_snapshot(session, market_key)
    version = snap.snapshot_t if snap else None
    cached = session.get(ItemHistoryCache, (market_key, item_id, hours))
    if cached is not None and version is not None and cached.snapshot_t == version:
        return {"source": "cache", "stale": False, "fetched_at": cached.fetched_at.isoformat(), **normalize_history(cached.payload)}
    try:
        with client_factory() as client:
            payload = client.item_history(market_key, item_id, hours=hours, version=version)
    except TkggNotFound:
        if cached is not None:
            return {"source": "cache", "stale": True, "fetched_at": cached.fetched_at.isoformat(), **normalize_history(cached.payload)}
        return {"source": "none", "stale": False, "message": "sem histórico na fonte para este item/mercado", **_empty()}
    except TkggError as exc:
        write_log("history", "error", str(exc), market_key=market_key, details={"item_id": item_id})
        if cached is not None:
            return {"source": "cache", "stale": True, "error": str(exc), "fetched_at": cached.fetched_at.isoformat(), **normalize_history(cached.payload)}
        local = local_item_history(session, market_key, item_id)
        return {"source": "local", "stale": True, "error": str(exc), **_empty(), **local}
    stmt = pg_insert(ItemHistoryCache).values(
        market_key=market_key, item_id=item_id, hours=hours, snapshot_t=version, payload=payload, fetched_at=datetime.now(timezone.utc)
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["market_key", "item_id", "hours"],
        set_={"snapshot_t": stmt.excluded.snapshot_t, "payload": stmt.excluded.payload, "fetched_at": stmt.excluded.fetched_at},
    )
    session.execute(stmt)
    session.commit()
    return {"source": "api", "stale": False, "fetched_at": datetime.now(timezone.utc).isoformat(), **normalize_history(payload)}


def _empty() -> dict:
    return {"item": None, "fields": [], "hourly": [], "daily": [], "trades": [], "book": [], "book_more": None, "book_t": None, "method": None, "siblings": []}


def local_item_history(session: Session, market_key: str, item_id: int, days: int = 30) -> dict:
    """History reconstructed from locally stored snapshots (hourly, retention window) and daily rollups (permanent)."""
    hourly = [
        {
            "t": r.snapshot_t,
            "ask": r.ask,
            "median": r.median,
            "listed": r.listed,
            "vol24": r.vol24,
            "sure24": r.sure24,
            "depth5": r.depth5,
        }
        for r in session.execute(
            select(
                MarketSnapshot.snapshot_t,
                MarketItemStat.ask,
                MarketItemStat.median,
                MarketItemStat.listed,
                MarketItemStat.vol24,
                MarketItemStat.sure24,
                MarketItemStat.depth5,
            )
            .join(MarketSnapshot, MarketSnapshot.id == MarketItemStat.snapshot_id)
            .where(MarketSnapshot.market_key == market_key, MarketItemStat.item_id == item_id)
            .order_by(MarketSnapshot.snapshot_t)
        )
    ]
    daily = [
        {
            "d": int(datetime(r.day.year, r.day.month, r.day.day, tzinfo=timezone.utc).timestamp() * 1000),
            "open": r.open_ask,
            "close": r.close_ask,
            "low": r.min_ask,
            "high": r.max_ask,
            "median": r.close_median,
            "listed": r.close_listed,
            "vol": r.vol24,
            "sure": r.sure24,
            "samples": r.samples,
        }
        for r in session.scalars(
            select(ItemDailyStat)
            .where(ItemDailyStat.market_key == market_key, ItemDailyStat.item_id == item_id)
            .order_by(ItemDailyStat.day.desc())
            .limit(days)
        )
    ][::-1]
    return {"local_hourly": hourly, "local_daily": daily}


def compare_markets(item_id: int, client_factory: Callable[[], TkggClient] = TkggClient) -> dict:
    now = time.monotonic()
    hit = _compare_cache.get(item_id)
    if hit and now - hit[0] < COMPARE_TTL:
        return {**hit[1], "source": "cache"}
    with client_factory() as client:
        payload = client.item_cross_market(item_id)
    of = payload.get("of") or []
    markets = []
    for m in payload.get("markets") or []:
        o = row_by_name(of, m.get("o")) if m.get("o") is not None else None
        grp = market_service.group_label(as_int(m.get("grp")))
        markets.append(
            {
                "key": m.get("key"),
                "region": m.get("region"),
                "grp": m.get("grp"),
                "group_name": grp["name"],
                "group_confirmed": grp["confirmed"],
                "faction": m.get("faction"),
                "faction_name": market_service.FACTION_LABELS.get(m.get("faction") or "", m.get("faction")),
                "snapshot_t": as_int(m.get("snapshot")),
                "stats": {OVERVIEW_FIELDS.get(k, k): as_int(v) for k, v in o.items()} if o else None,
            }
        )
    out = {"item": payload.get("item"), "markets": markets}
    _compare_cache[item_id] = (now, out)
    return {**out, "source": "api"}
