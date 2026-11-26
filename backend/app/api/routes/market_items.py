"""Auction House screener: server-side filtering, sorting and pagination."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Float, and_, cast, func, or_, select, union
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, NotFound
from app.domain.liquidity import LiquidityInput, liquidity_label, liquidity_score
from app.integrations.tkgg.client import TkggError
from app.models import (
    Favorite,
    InventoryItem,
    Item,
    MarketItemStat,
    MaterialProfile,
    Profession,
    Recipe,
    RecipeIngredient,
    RecipeProfit,
)
from app.schemas.common import page_of
from app.services import history_service, market_service, settings_service

router = APIRouter(prefix="/market", tags=["auction-house"])

SORTS = {
    "name": Item.name,
    "id": Item.id,
    "ask": MarketItemStat.ask,
    "median": MarketItemStat.median,
    "listed": MarketItemStat.listed,
    "vol24": MarketItemStat.vol24,
    "sure24": MarketItemStat.sure24,
    "value24": MarketItemStat.value24,
    "last_sold": MarketItemStat.last_sold_t,
    "change24": cast(MarketItemStat.ask - MarketItemStat.open24, Float) / func.nullif(MarketItemStat.open24, 0),
    "change7d": cast(MarketItemStat.ask - MarketItemStat.open7d, Float) / func.nullif(MarketItemStat.open7d, 0),
}


def pct_change(now: int | None, before: int | None) -> float | None:
    if now is None or before is None or before == 0:
        return None
    return round((now - before) / before * 100, 2)


def stat_dict(st: MarketItemStat, now_ms: int) -> dict:
    liq = liquidity_score(LiquidityInput(st.vol24, st.listed, st.last_sold_t, st.flow_hours, st.is_commodity, now_ms))
    return {
        "ask": st.ask,
        "ask2": st.ask2,
        "median": st.median,
        "listed": st.listed,
        "listings": st.listings,
        "depth5": st.depth5,
        "open24": st.open24,
        "open7d": st.open7d,
        "hi24": st.hi24,
        "lo24": st.lo24,
        "vol24": st.vol24,
        "sure24": st.sure24,
        "estimated24": (st.vol24 - st.sure24) if st.vol24 is not None and st.sure24 is not None else None,
        "value24": st.value24,
        "added24": st.added24,
        "cancelled24": st.cancelled24,
        "expired24": st.expired24,
        "avg_listed24": st.avg_listed24,
        "flow_hours": st.flow_hours,
        "last_sold_t": st.last_sold_t,
        "last_sold_p": st.last_sold_p,
        "is_commodity": st.is_commodity,
        "sales_confidence": "confirmed_partial" if st.is_commodity else "estimated_only",
        "change24_pct": pct_change(st.ask, st.open24),
        "change7d_pct": pct_change(st.ask, st.open7d),
        "spark_ask": st.spark_ask,
        "spark_vol": st.spark_vol,
        "liquidity": liq,
        "liquidity_label": liquidity_label(liq),
        "extra": st.extra,
    }


def item_dict(it: Item) -> dict:
    return {
        "id": it.id,
        "name": it.name,
        "quality": it.quality,
        "icon_url": it.icon_url,
        "item_class": it.item_class,
        "item_subclass": it.item_subclass,
        "level": it.level,
        "vendor_sell": it.vendor_sell,
        "vendor_price": it.vendor_price,
        "is_custom": it.is_custom,
    }


def profession_item_ids(profession_id: int):
    products = select(Recipe.product_item_id.label("item_id")).where(Recipe.profession_id == profession_id, Recipe.product_item_id.is_not(None))
    reagents = (
        select(RecipeIngredient.item_id.label("item_id"))
        .join(Recipe, Recipe.id == RecipeIngredient.recipe_id)
        .where(Recipe.profession_id == profession_id)
    )
    return union(products, reagents).subquery()


@router.get("/items", summary="Items listed in the latest snapshot of the active market")
def list_items(
    search: str | None = Query(None, max_length=100, description="Nome (parcial) ou ID exato"),
    item_class: str | None = None,
    item_subclass: str | None = None,
    quality: str | None = None,
    profession_id: int | None = None,
    favorites: bool = False,
    commodity: bool | None = None,
    min_vol24: int | None = Query(None, ge=0),
    sort: Literal[tuple(SORTS.keys())] = "vol24",  # type: ignore[valid-type]
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    snap = market_service.latest_snapshot(db, cfg.market_key)
    if snap is None:
        return {**page_of([], 0, page, page_size), "snapshot_t": None, "market_key": cfg.market_key}
    q = (
        select(MarketItemStat, Item, Favorite.id.label("fav_id"))
        .join(Item, Item.id == MarketItemStat.item_id)
        .outerjoin(Favorite, Favorite.item_id == Item.id)
        .where(MarketItemStat.snapshot_id == snap.id)
    )
    if search:
        s = search.strip()
        if s.isdigit():
            q = q.where(or_(Item.id == int(s), Item.name.ilike(f"%{s}%")))
        else:
            q = q.where(Item.name.ilike(f"%{s}%"))
    if item_class:
        q = q.where(Item.item_class == item_class)
    if item_subclass:
        q = q.where(Item.item_subclass == item_subclass)
    if quality:
        q = q.where(Item.quality == quality)
    if profession_id:
        sub = profession_item_ids(profession_id)
        q = q.where(Item.id.in_(select(sub.c.item_id)))
    if favorites:
        q = q.where(Favorite.id.is_not(None))
    if commodity is not None:
        q = q.where(MarketItemStat.is_commodity.is_(commodity))
    if min_vol24 is not None:
        q = q.where(MarketItemStat.vol24 >= min_vol24)
    total = db.scalar(select(func.count()).select_from(q.with_only_columns(MarketItemStat.item_id).subquery())) or 0
    col = SORTS[sort]
    col = col.asc().nulls_last() if order == "asc" else col.desc().nulls_last()
    rows = db.execute(q.order_by(col, Item.id).offset((page - 1) * page_size).limit(page_size)).all()
    now_ms = snap.snapshot_t
    items = [{**item_dict(it), "stats": stat_dict(st, now_ms), "favorite": fav is not None} for st, it, fav in rows]
    return {**page_of(items, total, page, page_size), "snapshot_t": snap.snapshot_t, "market_key": cfg.market_key}


@router.get("/categories", summary="Item classes/subclasses in the latest snapshot")
def categories(db: Session = Depends(get_db)) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    snap = market_service.latest_snapshot(db, cfg.market_key)
    if snap is None:
        return {"classes": []}
    rows = db.execute(
        select(Item.item_class, Item.item_subclass, func.count())
        .join(MarketItemStat, MarketItemStat.item_id == Item.id)
        .where(MarketItemStat.snapshot_id == snap.id)
        .group_by(Item.item_class, Item.item_subclass)
        .order_by(Item.item_class, Item.item_subclass)
    ).all()
    classes: dict[str, dict] = {}
    for cls, sub, n in rows:
        c = classes.setdefault(cls or "—", {"name": cls or "—", "count": 0, "subclasses": []})
        c["count"] += n
        c["subclasses"].append({"name": sub or "—", "count": n})
    return {"classes": sorted(classes.values(), key=lambda c: -c["count"])}


@router.get("/items/{item_id}", summary="Item detail with current stats and related recipes")
def item_detail(item_id: int, db: Session = Depends(get_db)) -> dict:
    it = db.get(Item, item_id)
    if it is None:
        raise NotFound("item não encontrado")
    cfg = settings_service.ensure_market_configuration(db)
    snap = market_service.latest_snapshot(db, cfg.market_key)
    st = db.get(MarketItemStat, (snap.id, item_id)) if snap else None
    used_in = db.execute(
        select(Recipe.id, Recipe.name, Recipe.profession_id, RecipeIngredient.quantity, RecipeProfit.profit_unit)
        .join(RecipeIngredient, RecipeIngredient.recipe_id == Recipe.id)
        .outerjoin(RecipeProfit, and_(RecipeProfit.recipe_id == Recipe.id, RecipeProfit.market_key == cfg.market_key))
        .where(RecipeIngredient.item_id == item_id, Recipe.is_active.is_(True))
        .order_by(Recipe.name)
    ).all()
    made_by = db.execute(
        select(Recipe.id, Recipe.name, Recipe.profession_id, RecipeProfit.cost_unit, RecipeProfit.profit_unit)
        .outerjoin(RecipeProfit, and_(RecipeProfit.recipe_id == Recipe.id, RecipeProfit.market_key == cfg.market_key))
        .where(Recipe.product_item_id == item_id, Recipe.is_active.is_(True))
    ).all()
    prof_names = {p.id: p.name for p in db.scalars(select(Profession))}
    fav = db.scalar(select(Favorite.id).where(Favorite.item_id == item_id))
    mp = db.get(MaterialProfile, item_id)
    inv = db.scalar(select(func.coalesce(func.sum(InventoryItem.quantity), 0)).where(InventoryItem.item_id == item_id))
    return {
        "item": item_dict(it),
        "market_key": cfg.market_key,
        "snapshot_t": snap.snapshot_t if snap else None,
        "listed_now": st is not None,
        "stats": stat_dict(st, snap.snapshot_t) if st and snap else None,
        "favorite": fav is not None,
        "inventory_qty": int(inv or 0),
        "material": {
            "manual_price_copper": mp.manual_price_copper,
            "reference_price_copper": mp.reference_price_copper,
            "reference_price_label": mp.reference_price_label,
            "origin": mp.origin,
            "notes": mp.notes,
        }
        if mp
        else None,
        "used_in": [
            {"recipe_id": r.id, "name": r.name, "profession": prof_names.get(r.profession_id), "quantity": float(r.quantity), "profit_unit": r.profit_unit}
            for r in used_in
        ],
        "made_by": [
            {"recipe_id": r.id, "name": r.name, "profession": prof_names.get(r.profession_id), "cost_unit": r.cost_unit, "profit_unit": r.profit_unit}
            for r in made_by
        ],
    }


@router.get("/items/{item_id}/history", summary="Hourly/daily history, trades and order book (API, cached per snapshot)")
def item_history(item_id: int, hours: int = Query(168, ge=1, le=720), db: Session = Depends(get_db)) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    return history_service.get_item_history(db, cfg.market_key, item_id, hours)


@router.get("/items/{item_id}/local-history", summary="History from locally stored snapshots")
def item_local_history(item_id: int, days: int = Query(30, ge=1, le=3650), db: Session = Depends(get_db)) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    return {"market_key": cfg.market_key, **history_service.local_item_history(db, cfg.market_key, item_id, days)}


@router.get("/items/{item_id}/compare", summary="Same item across every auction house (/api/x/{id})")
def item_compare(item_id: int) -> dict:
    try:
        return history_service.compare_markets(item_id)
    except TkggError as exc:
        raise AppError(f"comparação indisponível: {exc}", 503, "source_unavailable") from exc

