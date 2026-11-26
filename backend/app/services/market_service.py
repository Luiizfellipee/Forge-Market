"""Market discovery and snapshot ingestion."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.integrations.tkgg.parse import Overview, as_int
from app.models import Market, MarketConfiguration, MarketItemStat, MarketSnapshot
from app.services import catalog_service, settings_service

log = logging.getLogger(__name__)

GROUP_LABELS = {
    1: {"name": "PvP", "confirmed": True},
    2: {"name": "Normal", "confirmed": True},
    3: {"name": "Hardcore", "confirmed": True},
    4: {"name": "Roleplay", "confirmed": False},
    5: {"name": "Roleplay PvP", "confirmed": False},
}
FACTION_LABELS = {"alliance": "Alliance", "horde": "Horde", "neutral": "Blackwater"}


def group_label(grp: int | None) -> dict:
    if grp is None:
        return {"name": "Desconhecido", "confirmed": False}
    return GROUP_LABELS.get(grp, {"name": f"Grupo {grp}", "confirmed": False})


def upsert_markets(session: Session, payload: dict) -> list[Market]:
    rows = []
    for h in payload.get("houses", []):
        if not isinstance(h, dict) or not isinstance(h.get("key"), str):
            continue
        rows.append(
            {
                "key": h["key"],
                "region": str(h.get("region") or h["key"].split("-")[0]),
                "ruleset": as_int(h.get("ruleset")),
                "grp": as_int(h.get("grp")),
                "faction": h.get("faction") if isinstance(h.get("faction"), str) else None,
                "house": as_int(h.get("house")),
                "name": h.get("name") if isinstance(h.get("name"), str) else None,
                "snapshot_t": as_int(h.get("snapshot")),
                "processed_t": as_int(h.get("processed")),
                "listings": as_int(h.get("listings")),
                "units": as_int(h.get("units")),
                "items": as_int(h.get("items")),
                "value": as_int(h.get("value")),
                "traded": as_int(h.get("traded")),
                "sold": as_int(h.get("sold")),
                "hours": as_int(h.get("hours")),
                "fetched_at": datetime.now(timezone.utc),
            }
        )
    if rows:
        stmt = pg_insert(Market).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Market.key], set_={c: stmt.excluded[c] for c in rows[0] if c != "key"}
        )
        session.execute(stmt)
    session.flush()
    revalidate_active_market(session)
    return list(session.scalars(select(Market).order_by(Market.region, Market.grp, Market.house)))


def resolve_market_key(session: Session, region: str, grp: int, faction: str) -> str | None:
    return session.scalar(
        select(Market.key).where(Market.region == region, Market.grp == grp, Market.faction == faction).limit(1)
    )


def revalidate_active_market(session: Session) -> None:
    """The default key (us-2-113) is only trusted after matching region/grp/faction in the real market list."""
    cfg = settings_service.ensure_market_configuration(session)
    key = resolve_market_key(session, cfg.region, cfg.grp, cfg.faction)
    if key and key != cfg.market_key:
        log.warning("active market key %s does not match API (%s); updating", cfg.market_key, key)
        cfg.market_key = key
        session.flush()


def latest_snapshot(session: Session, market_key: str) -> MarketSnapshot | None:
    return session.scalar(
        select(MarketSnapshot).where(MarketSnapshot.market_key == market_key).order_by(MarketSnapshot.snapshot_t.desc()).limit(1)
    )


def ingest_overview(session: Session, market_key: str, overview: Overview) -> MarketSnapshot | None:
    """Store a parsed overview as a new snapshot. Returns None when it is not newer than what we have."""
    if overview.t is None:
        return None
    current = latest_snapshot(session, market_key)
    if current is not None and overview.t <= current.snapshot_t:
        return None

    catalog_service.upsert_items(session, [it.meta for it in overview.items])

    house = overview.house or {}
    snap = MarketSnapshot(
        market_key=market_key,
        snapshot_t=overview.t,
        hours=overview.hours,
        item_count=len(overview.items),
        listings=as_int(house.get("listings")),
        units=as_int(house.get("units")),
        value=as_int(house.get("value")),
        traded=as_int(house.get("traded")),
        sold=as_int(house.get("sold")),
        fields=overview.fields,
    )
    session.add(snap)
    session.flush()

    rows: list[dict[str, Any]] = []
    for it in overview.items:
        row = dict(it.stats)
        row.update(
            snapshot_id=snap.id,
            item_id=it.meta.id,
            is_commodity=it.is_commodity,
            spark_ask=it.spark_ask,
            spark_vol=it.spark_vol,
            extra=it.extra or None,
        )
        rows.append(row)
    for start in range(0, len(rows), 2000):
        session.execute(pg_insert(MarketItemStat), rows[start : start + 2000])

    _rollup_daily(session, market_key, snap)

    mk = session.get(Market, market_key)
    if mk is not None and (mk.snapshot_t is None or mk.snapshot_t < overview.t):
        mk.snapshot_t = overview.t
    session.flush()
    return snap


def _rollup_daily(session: Session, market_key: str, snap: MarketSnapshot) -> None:
    session.execute(
        text(
            """
            INSERT INTO item_daily_stat AS d
                (market_key, item_id, day, open_ask, close_ask, min_ask, max_ask, close_median, close_listed, vol24, sure24, samples)
            SELECT :mk, s.item_id, (to_timestamp(:t / 1000.0) AT TIME ZONE 'UTC')::date,
                   s.ask, s.ask, s.ask, s.ask, s.median, s.listed, s.vol24, s.sure24, 1
            FROM market_item_stat s WHERE s.snapshot_id = :sid
            ON CONFLICT (market_key, item_id, day) DO UPDATE SET
                open_ask = COALESCE(d.open_ask, EXCLUDED.open_ask),
                close_ask = COALESCE(EXCLUDED.close_ask, d.close_ask),
                min_ask = LEAST(d.min_ask, EXCLUDED.min_ask),
                max_ask = GREATEST(d.max_ask, EXCLUDED.max_ask),
                close_median = COALESCE(EXCLUDED.close_median, d.close_median),
                close_listed = COALESCE(EXCLUDED.close_listed, d.close_listed),
                vol24 = COALESCE(EXCLUDED.vol24, d.vol24),
                sure24 = COALESCE(EXCLUDED.sure24, d.sure24),
                samples = d.samples + 1
            """
        ),
        {"mk": market_key, "t": snap.snapshot_t, "sid": snap.id},
    )


def prune_snapshots(session: Session, market_key: str, retention_days: int) -> int:
    """Remove full snapshots older than the retention window, always keeping the newest one."""
    latest = latest_snapshot(session, market_key)
    if latest is None:
        return 0
    cutoff_ms = int((datetime.now(timezone.utc) - timedelta(days=retention_days)).timestamp() * 1000)
    res = session.execute(
        delete(MarketSnapshot).where(
            MarketSnapshot.market_key == market_key,
            MarketSnapshot.snapshot_t < cutoff_ms,
            MarketSnapshot.id != latest.id,
        )
    )
    return res.rowcount or 0


def set_active_market(session: Session, region: str, grp: int, faction: str, ah_fee_pct=None) -> MarketConfiguration:
    key = resolve_market_key(session, region, grp, faction)
    if key is None:
        raise ValueError("mercado não encontrado para a combinação região/ruleset/facção – atualize a lista de mercados")
    cfg = settings_service.ensure_market_configuration(session)
    cfg.region, cfg.grp, cfg.faction, cfg.market_key = region, grp, faction, key
    if ah_fee_pct is not None:
        cfg.ah_fee_pct = ah_fee_pct
    session.flush()
    return cfg


def market_counts(session: Session) -> dict[str, int]:
    return {
        "markets": session.scalar(select(func.count()).select_from(Market)) or 0,
        "snapshots": session.scalar(select(func.count()).select_from(MarketSnapshot)) or 0,
    }
