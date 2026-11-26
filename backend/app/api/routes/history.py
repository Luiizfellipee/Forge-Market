"""History: recipe profitability evolution, material cost evolution, market overview over time."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import NotFound
from app.domain.crafting import cost_per_craft, unit_economics
from app.domain.pricing import MarketPrice, buy_quote, sell_quote
from app.models import Item, MarketItemStat, MarketSnapshot, Recipe, RecipeProfitDaily
from app.services import settings_service
from app.services.pricing_context import load_context

router = APIRouter(prefix="/history", tags=["history"])


def _day_ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)


@router.get("/recipes/{recipe_id}", summary="Profitability of a recipe over time (hourly from local snapshots, daily rollup)")
def recipe_history(recipe_id: int, days: int = Query(30, ge=1, le=3650), db: Session = Depends(get_db)) -> dict:
    r = db.get(Recipe, recipe_id)
    if r is None:
        raise NotFound("receita não encontrada")
    ctx = load_context(db, set())
    ids = [i.item_id for i in r.ingredients] + ([r.product_item_id] if r.product_item_id else [])
    vendor = {i.id: (i.vendor_price, i.vendor_sell) for i in db.scalars(select(Item).where(Item.id.in_(ids)))}
    rows = db.execute(
        select(MarketSnapshot.snapshot_t, MarketItemStat.item_id, MarketItemStat.ask, MarketItemStat.median)
        .join(MarketSnapshot, MarketSnapshot.id == MarketItemStat.snapshot_id)
        .where(MarketSnapshot.market_key == ctx.market_key, MarketItemStat.item_id.in_(ids))
        .order_by(MarketSnapshot.snapshot_t)
    ).all()
    per_t: dict[int, dict[int, MarketPrice]] = {}
    for t, iid, ask, median in rows:
        per_t.setdefault(t, {})[iid] = MarketPrice(ask=ask, median=median)
    hourly = []
    for t, prices in per_t.items():
        ings = [
            (Decimal(i.quantity), buy_quote(prices.get(i.item_id), vendor.get(i.item_id, (None, None))[0], ctx.buy_strategy, ctx.manual.get(i.item_id) if ctx.use_manual else None).unit)
            for i in r.ingredients
        ]
        cost, missing = cost_per_craft(ings, ctx.additional_cost)
        sell = sell_quote(prices.get(r.product_item_id) if r.product_item_id else None, vendor.get(r.product_item_id, (None, None))[1], ctx.fee_pct, ctx.sell_strategy, ctx.undercut)
        econ = unit_economics(cost, Decimal(r.yield_qty), sell, complete=missing == 0)
        hourly.append({"t": t, "cost_unit": econ.cost_unit, "sell_price_unit": econ.sell_gross_unit, "net_unit": econ.net_unit, "profit_unit": econ.profit_unit, "margin_pct": float(econ.margin_pct) if econ.margin_pct is not None else None})
    since = date.today() - timedelta(days=days - 1)
    daily = [
        {"d": _day_ms(d.day), "cost_unit": d.cost_unit, "sell_price_unit": d.sell_price_unit, "profit_unit": d.profit_unit, "margin_pct": float(d.margin_pct) if d.margin_pct is not None else None}
        for d in db.scalars(
            select(RecipeProfitDaily)
            .where(RecipeProfitDaily.market_key == ctx.market_key, RecipeProfitDaily.recipe_id == recipe_id, RecipeProfitDaily.day >= since)
            .order_by(RecipeProfitDaily.day)
        )
    ]
    return {
        "recipe": {"id": r.id, "name": r.name, "product_item_id": r.product_item_id},
        "market_key": ctx.market_key,
        "pricing": {"buy_strategy": ctx.buy_strategy, "sell_strategy": ctx.sell_strategy, "fee_pct": float(ctx.fee_pct)},
        "hourly": hourly,
        "daily": daily,
        "note": "Série horária recalculada com as configurações atuais sobre os snapshots locais; série diária guarda o valor calculado em cada dia.",
    }


@router.get("/overview", summary="Market activity and profitable-recipe counts per day (local data)")
def overview(days: int = Query(30, ge=1, le=3650), db: Session = Depends(get_db)) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    since = date.today() - timedelta(days=days - 1)
    prof = db.execute(
        select(
            RecipeProfitDaily.day,
            func.count(case((RecipeProfitDaily.profit_unit > 0, 1))),
            func.count(case((RecipeProfitDaily.profit_unit <= 0, 1))),
            func.avg(case((RecipeProfitDaily.profit_unit > 0, RecipeProfitDaily.margin_pct))),
        )
        .where(RecipeProfitDaily.market_key == cfg.market_key, RecipeProfitDaily.day >= since)
        .group_by(RecipeProfitDaily.day)
        .order_by(RecipeProfitDaily.day)
    ).all()
    since_ms = _day_ms(since)
    snaps = db.execute(
        select(MarketSnapshot.snapshot_t, MarketSnapshot.listings, MarketSnapshot.units, MarketSnapshot.sold, MarketSnapshot.traded, MarketSnapshot.item_count)
        .where(MarketSnapshot.market_key == cfg.market_key, MarketSnapshot.snapshot_t >= since_ms)
        .order_by(MarketSnapshot.snapshot_t)
    ).all()
    return {
        "market_key": cfg.market_key,
        "profitability": [
            {"d": _day_ms(d), "profitable": p, "losing": l, "avg_margin_pct": round(float(m), 2) if m is not None else None} for d, p, l, m in prof
        ],
        "snapshots": [{"t": s.snapshot_t, "listings": s.listings, "units": s.units, "sold": s.sold, "traded": s.traded, "items": s.item_count} for s in snaps],
    }


@router.get("/materials", summary="Daily cost evolution of selected materials (local rollup)")
def materials_history(item_ids: str = Query(..., max_length=500, description="IDs separados por vírgula"), days: int = Query(30, ge=1, le=3650), db: Session = Depends(get_db)) -> dict:
    from app.models import ItemDailyStat

    ids = [int(x) for x in item_ids.split(",") if x.strip().lstrip("-").isdigit()][:20]
    cfg = settings_service.ensure_market_configuration(db)
    since = date.today() - timedelta(days=days - 1)
    rows = db.scalars(
        select(ItemDailyStat)
        .where(and_(ItemDailyStat.market_key == cfg.market_key, ItemDailyStat.item_id.in_(ids), ItemDailyStat.day >= since))
        .order_by(ItemDailyStat.day)
    ).all()
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.id.in_(ids)))}
    series: dict[int, list] = {i: [] for i in ids}
    for r in rows:
        series[r.item_id].append({"d": _day_ms(r.day), "close": r.close_ask, "low": r.min_ask, "high": r.max_ask, "median": r.close_median, "vol": r.vol24})
    return {"market_key": cfg.market_key, "series": [{"item_id": i, "name": names.get(i), "points": series[i]} for i in ids]}
