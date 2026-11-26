"""Market discovery and the active market configuration."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError
from app.models import Market
from app.services import market_service, settings_service
from app.services.sync_service import get_sync_service

router = APIRouter(tags=["markets"])


def market_dict(m: Market) -> dict:
    grp = market_service.group_label(m.grp)
    return {
        "key": m.key,
        "region": m.region,
        "grp": m.grp,
        "group_name": grp["name"],
        "group_confirmed": grp["confirmed"],
        "faction": m.faction,
        "faction_name": market_service.FACTION_LABELS.get(m.faction or "", m.faction),
        "house": m.house,
        "name": m.name,
        "snapshot_t": m.snapshot_t,
        "listings": m.listings,
        "units": m.units,
        "items": m.items,
        "value": m.value,
        "traded": m.traded,
        "sold": m.sold,
        "hours": m.hours,
        "has_data": bool(m.listings),
    }


@router.get("/markets", summary="All auction houses discovered from /api/markets")
def list_markets(db: Session = Depends(get_db)) -> dict:
    markets = db.scalars(select(Market).order_by(Market.region, Market.grp, Market.house)).all()
    return {
        "markets": [market_dict(m) for m in markets],
        "groups": [{"grp": g, **v} for g, v in market_service.GROUP_LABELS.items()],
    }


@router.post("/markets/refresh", summary="Refresh the market list from the source")
async def refresh_markets() -> dict:
    return await get_sync_service().refresh_markets(reason="manual")


class MarketConfigIn(BaseModel):
    region: str = Field(pattern="^(us|eu|kr|tw)$")
    grp: int = Field(ge=1, le=20)
    faction: str = Field(pattern="^(alliance|horde|neutral)$")
    ah_fee_pct: Decimal | None = Field(default=None, ge=0, le=100)


def config_dict(db: Session) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    grp = market_service.group_label(cfg.grp)
    return {
        "region": cfg.region,
        "grp": cfg.grp,
        "group_name": grp["name"],
        "group_confirmed": grp["confirmed"],
        "faction": cfg.faction,
        "market_key": cfg.market_key,
        "ah_fee_pct": float(cfg.ah_fee_pct),
        "validated": db.get(Market, cfg.market_key) is not None,
    }


@router.get("/market/config", summary="Active market configuration")
def get_config(db: Session = Depends(get_db)) -> dict:
    out = config_dict(db)
    db.commit()
    return out


@router.put("/market/config", summary="Change the active market (validated against the discovered markets)")
async def put_config(body: MarketConfigIn, db: Session = Depends(get_db)) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    changed_market = (cfg.region, cfg.grp, cfg.faction) != (body.region, body.grp, body.faction)
    fee_changed = body.ah_fee_pct is not None and Decimal(cfg.ah_fee_pct) != body.ah_fee_pct
    try:
        market_service.set_active_market(db, body.region, body.grp, body.faction, body.ah_fee_pct)
    except ValueError as exc:
        raise AppError(str(exc), 422, "invalid_market") from exc
    db.commit()
    out = config_dict(db)
    svc = get_sync_service()
    if changed_market:
        out["sync"] = await svc.on_market_changed()
    elif fee_changed:
        await svc.recompute()
    return out
