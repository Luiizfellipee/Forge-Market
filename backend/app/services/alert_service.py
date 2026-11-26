from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MarketItemStat, PriceAlert


def evaluate_alerts(session: Session, snapshot_id: int) -> list[dict]:
    """Update alert state against a snapshot. Returns alerts that newly fired."""
    alerts = session.scalars(select(PriceAlert).where(PriceAlert.is_active.is_(True))).all()
    if not alerts:
        return []
    ids = {a.item_id for a in alerts}
    stats = {
        r.item_id: r
        for r in session.execute(
            select(MarketItemStat.item_id, MarketItemStat.ask, MarketItemStat.median).where(
                MarketItemStat.snapshot_id == snapshot_id, MarketItemStat.item_id.in_(ids)
            )
        )
    }
    fired = []
    for a in alerts:
        st = stats.get(a.item_id)
        value = getattr(st, a.price_field) if st is not None else None
        a.last_value_copper = value
        hit = value is not None and (value <= a.threshold_copper if a.condition == "below" else value >= a.threshold_copper)
        if hit and not a.triggered:
            a.triggered = True
            a.last_triggered_at = datetime.now(timezone.utc)
            fired.append({"alert_id": a.id, "item_id": a.item_id, "item": a.item.name, "value": value, "threshold": a.threshold_copper, "condition": a.condition})
        elif not hit and a.triggered:
            a.triggered = False
    session.flush()
    return fired
