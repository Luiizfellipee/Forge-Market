"""Crafting calculator, opportunities ranking and the dashboard summary."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.api.routes.farm import cooldown_dict
from app.core.db import get_db
from app.core.errors import AppError, NotFound
from app.domain.crafting import IngredientInput, plan_craft
from app.domain.liquidity import liquidity_label
from app.models import (
    Cooldown,
    FarmTask,
    FarmTaskLog,
    InventoryItem,
    Item,
    MarketItemStat,
    PriceAlert,
    Profession,
    Recipe,
    RecipeIngredient,
    RecipeProfit,
)
from app.schemas.common import page_of
from app.services import market_service, settings_service
from app.services.pricing_context import load_context
from app.services.profitability_service import daily_potential, potential_units

router = APIRouter(tags=["crafting"])


class OwnedOverride(BaseModel):
    quantity: int = Field(ge=0)
    unit_cost_copper: int | None = Field(default=None, ge=0)


class CalculateIn(BaseModel):
    recipe_id: int
    quantity: Decimal = Field(gt=0, le=100000, description="Quantidade de itens que deseja produzir")
    use_inventory: bool = True
    character: str | None = Field(default=None, max_length=64, description="Limita o inventário a um personagem")
    buy_strategy: Literal["ask", "median"] | None = None
    primary: Literal["ask", "median", "manual", "target"] = "ask"
    manual_price_copper: int | None = Field(default=None, ge=0)
    target_price_copper: int | None = Field(default=None, ge=0)
    ingredient_prices: dict[int, int] = Field(default_factory=dict, description="Preço unitário manual por ingrediente (cobre)")
    owned: dict[int, OwnedOverride] = Field(default_factory=dict, description="Sobrescreve inventário por ingrediente")
    additional_cost_per_craft: int | None = Field(default=None, ge=0)


def _dec(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


@router.post("/crafting/calculate", summary="Full crafting plan: costs, revenue scenarios, profit, margin, ROI, craft-vs-sell")
def calculate(body: CalculateIn, db: Session = Depends(get_db)) -> dict:
    r = db.get(Recipe, body.recipe_id)
    if r is None:
        raise NotFound("receita não encontrada")
    ids = {i.item_id for i in r.ingredients} | ({r.product_item_id} if r.product_item_id else set())
    ctx = load_context(db, ids)

    inventory: dict[int, tuple[int, int | None]] = {}
    if body.use_inventory:
        q = select(InventoryItem).where(InventoryItem.item_id.in_(ids))
        if body.character:
            q = q.where(InventoryItem.character == body.character)
        for inv in db.scalars(q):
            qty, cost = inventory.get(inv.item_id, (0, None))
            # weighted average acquisition cost across characters (unknown costs stay unknown)
            if inv.acquisition_cost_copper is not None:
                known_qty = qty if cost is not None else 0
                total_cost = (cost or 0) * known_qty + inv.acquisition_cost_copper * inv.quantity
                denom = known_qty + inv.quantity
                cost = int(round(total_cost / denom)) if denom else inv.acquisition_cost_copper
            inventory[inv.item_id] = (qty + inv.quantity, cost)

    ingredients = []
    for i in r.ingredients:
        owned_qty, owned_cost = inventory.get(i.item_id, (0, None))
        if i.item_id in body.owned:
            owned_qty, owned_cost = body.owned[i.item_id].quantity, body.owned[i.item_id].unit_cost_copper
        ingredients.append(
            IngredientInput(
                item_id=i.item_id,
                name=i.item.name,
                icon_url=i.item.icon_url,
                qty_per_craft=Decimal(i.quantity),
                buy=ctx.buy(i.item_id, body.buy_strategy, body.ingredient_prices.get(i.item_id)),
                sell_value=ctx.material_value(i.item_id),
                owned_qty=owned_qty if body.use_inventory or i.item_id in body.owned else 0,
                owned_unit_cost=owned_cost,
            )
        )
    pid = r.product_item_id
    scenarios = {
        "ask": ctx.sell(pid, "ask") if pid else None,
        "median": ctx.sell(pid, "median") if pid else None,
        "manual": ctx.sell(pid, "manual", manual=body.manual_price_copper) if body.manual_price_copper is not None else None,
        "target": ctx.sell(pid, "target", target=body.target_price_copper) if body.target_price_copper is not None else None,
    }
    additional = body.additional_cost_per_craft if body.additional_cost_per_craft is not None else ctx.additional_cost
    try:
        plan = plan_craft(ingredients, Decimal(r.yield_qty), body.quantity, {k: v for k, v in scenarios.items() if v}, body.primary, additional)
    except ValueError as exc:
        raise AppError(str(exc), 422, "validation_error") from exc

    st = ctx.stats.get(pid) if pid else None
    cd = db.get(Cooldown, r.cooldown_id) if r.cooldown_id else None
    return {
        "recipe": {
            "id": r.id,
            "name": r.name,
            "profession": r.profession.name,
            "category": r.category,
            "yield_qty": float(r.yield_qty),
            "product": {"id": r.product.id, "name": r.product.name, "icon_url": r.product.icon_url, "quality": r.product.quality} if r.product else None,
            "cooldown": {"id": cd.id, "name": cd.name, "duration_minutes": r.cooldown_minutes or cd.duration_minutes} if cd else None,
        },
        "market_key": ctx.market_key,
        "snapshot_t": ctx.snapshot_t,
        "fee_pct": float(ctx.fee_pct),
        "buy_strategy": body.buy_strategy or ctx.buy_strategy,
        "crafts": plan.crafts,
        "desired_qty": _dec(plan.desired_qty),
        "expected_output": _dec(plan.expected_output),
        "yield_is_average": Decimal(r.yield_qty) != Decimal(r.yield_qty).to_integral_value(),
        "complete": plan.complete,
        "missing_prices": plan.missing_prices,
        "ingredients": [
            {
                "item_id": l.item_id,
                "name": l.name,
                "icon_url": l.icon_url,
                "qty_per_craft": _dec(l.qty_per_craft),
                "total_qty": _dec(l.total_qty),
                "from_inventory": _dec(l.from_inventory),
                "to_buy": _dec(l.to_buy),
                "unit_price": l.unit_buy,
                "price_source": l.buy_source,
                "ah_price": l.ah_unit,
                "vendor_price": l.vendor_unit,
                "replacement_cost": l.replacement_cost,
                "cash_outlay": l.cash_outlay,
                "historical_cost": l.historical_cost,
                "historical_estimated": l.historical_estimated,
                "market_value": l.market_value,
                "market_value_channel": l.market_value_channel,
            }
            for l in plan.ingredients
        ],
        "costs": {
            "replacement": plan.replacement_cost,
            "historical": plan.historical_cost,
            "cash_outlay": plan.cash_outlay,
            "materials_market_value": plan.materials_market_value,
            "additional": plan.additional_costs,
            "per_craft": plan.cost_per_craft,
            "per_unit": plan.cost_unit,
        },
        "scenarios": [
            {
                "key": s.key,
                "label": s.label,
                "available": s.available,
                "sell_price_unit": s.sell_gross_unit,
                "channel": s.channel,
                "gross_revenue": s.gross_revenue,
                "fee": s.fee,
                "net_revenue": s.net_revenue,
                "profit": s.profit,
                "profit_unit": s.profit_unit,
                "margin_pct": _dec(s.margin_pct),
                "roi_pct": _dec(s.roi_pct),
                "profit_cash": s.profit_cash,
                "profit_historical": s.profit_historical,
            }
            for s in plan.scenarios
        ],
        "primary": plan.primary,
        "craft_vs_sell": plan.craft_vs_sell,
        "market": {
            "vol24": st.vol24 if st else None,
            "sure24": st.sure24 if st else None,
            "listed": st.listed if st else None,
            "depth5": st.depth5 if st else None,
            "last_sold_t": st.last_sold_t if st else None,
            "is_commodity": st.is_commodity if st else None,
        },
    }


OPP_SORTS = {
    "balanced": RecipeProfit.opportunity,
    "profit": RecipeProfit.profit_unit,
    "margin": RecipeProfit.margin_pct,
    "liquidity": RecipeProfit.liquidity,
    "roi": RecipeProfit.roi_pct,
    "volume": RecipeProfit.vol24,
}


def opportunity_row(r: Recipe, p: RecipeProfit, share_pct: float) -> dict:
    units = potential_units(p.vol24, share_pct, p.max_daily_units)
    return {
        "recipe_id": r.id,
        "name": r.name,
        "profession": r.profession.name,
        "category": r.category,
        "product": {"id": r.product.id, "name": r.product.name, "icon_url": r.product.icon_url, "quality": r.product.quality} if r.product else None,
        "cost_unit": p.cost_unit,
        "sell_price_unit": p.sell_price_unit,
        "net_revenue_unit": p.net_revenue_unit,
        "sell_channel": p.sell_channel,
        "profit_unit": p.profit_unit,
        "margin_pct": float(p.margin_pct) if p.margin_pct is not None else None,
        "roi_pct": float(p.roi_pct) if p.roi_pct is not None else None,
        "vol24": p.vol24,
        "sure24": p.sure24,
        "listed": p.listed,
        "depth5": p.depth5,
        "last_sold_t": p.last_sold_t,
        "is_commodity": p.is_commodity,
        "liquidity": p.liquidity,
        "liquidity_label": liquidity_label(p.liquidity),
        "daily_potential_units": round(units, 2) if units is not None else None,
        "daily_potential_profit": daily_potential(p.profit_unit, p.vol24, share_pct, p.max_daily_units),
        "max_daily_units": float(p.max_daily_units) if p.max_daily_units is not None else None,
    }


@router.get("/crafting/opportunities", summary="Profitable recipes ranked by profit, margin, liquidity or a balanced score")
def opportunities(
    sort: Literal[tuple(OPP_SORTS.keys())] = "balanced",  # type: ignore[valid-type]
    profession_id: int | None = None,
    min_margin: float | None = None,
    min_liquidity: int | None = Query(None, ge=0, le=100),
    min_vol24: int | None = Query(None, ge=0),
    commodity_only: bool = False,
    include_losses: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    share = float(settings_service.get(db, "pricing.market_share_pct"))
    q = (
        select(Recipe, RecipeProfit)
        .join(RecipeProfit, and_(RecipeProfit.recipe_id == Recipe.id, RecipeProfit.market_key == cfg.market_key))
        .where(Recipe.is_active.is_(True), RecipeProfit.cost_complete, RecipeProfit.profit_unit.is_not(None))
    )
    if not include_losses:
        q = q.where(RecipeProfit.profit_unit > 0)
    if profession_id:
        q = q.where(Recipe.profession_id == profession_id)
    if min_margin is not None:
        q = q.where(RecipeProfit.margin_pct >= min_margin)
    if min_liquidity is not None:
        q = q.where(RecipeProfit.liquidity >= min_liquidity)
    if min_vol24 is not None:
        q = q.where(RecipeProfit.vol24 >= min_vol24)
    if commodity_only:
        q = q.where(RecipeProfit.is_commodity.is_(True))
    total = db.scalar(select(func.count()).select_from(q.with_only_columns(Recipe.id).subquery())) or 0
    rows = db.execute(q.order_by(OPP_SORTS[sort].desc().nulls_last(), Recipe.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {**page_of([opportunity_row(r, p, share) for r, p in rows], total, page, page_size), "market_share_pct": share}


@router.get("/dashboard", summary="Dashboard KPIs computed from real stored data")
def dashboard(db: Session = Depends(get_db)) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    db.commit()
    snap = market_service.latest_snapshot(db, cfg.market_key)
    share = float(settings_service.get(db, "pricing.market_share_pct"))
    min_margin = float(settings_service.get(db, "pricing.min_margin_pct"))
    mk = cfg.market_key
    agg = db.execute(
        select(
            func.count(Recipe.id),
            func.count(case((and_(RecipeProfit.cost_complete, RecipeProfit.profit_unit > 0), 1))),
            func.count(case((and_(RecipeProfit.cost_complete, RecipeProfit.profit_unit <= 0), 1))),
            func.count(case((RecipeProfit.profit_unit.is_(None), 1))),
            func.count(case((and_(RecipeProfit.profit_unit > 0, RecipeProfit.margin_pct >= min_margin), 1))),
        )
        .select_from(Recipe)
        .outerjoin(RecipeProfit, and_(RecipeProfit.recipe_id == Recipe.id, RecipeProfit.market_key == mk))
        .where(Recipe.is_active.is_(True))
    ).one()
    top_rows = db.execute(
        select(Recipe, RecipeProfit)
        .join(RecipeProfit, and_(RecipeProfit.recipe_id == Recipe.id, RecipeProfit.market_key == mk))
        .where(Recipe.is_active.is_(True), RecipeProfit.cost_complete, RecipeProfit.profit_unit > 0, RecipeProfit.margin_pct >= min_margin)
        .order_by(RecipeProfit.opportunity.desc().nulls_last())
        .limit(10)
    ).all()
    top = [opportunity_row(r, p, share) for r, p in top_rows]
    # "Lucro potencial estimado": sum of the daily potential of the top-10 opportunities (an estimate, not a forecast)
    potential = sum(o["daily_potential_profit"] or 0 for o in top)

    materials = []
    if snap is not None:
        reagent_ids = select(RecipeIngredient.item_id).distinct()
        mrows = db.execute(
            select(Item, MarketItemStat)
            .join(MarketItemStat, MarketItemStat.item_id == Item.id)
            .where(MarketItemStat.snapshot_id == snap.id, Item.id.in_(reagent_ids), MarketItemStat.value24.is_not(None))
            .order_by(MarketItemStat.value24.desc())
            .limit(8)
        ).all()
        for it, st in mrows:
            materials.append(
                {
                    "item_id": it.id,
                    "name": it.name,
                    "icon_url": it.icon_url,
                    "quality": it.quality,
                    "ask": st.ask,
                    "median": st.median,
                    "vol24": st.vol24,
                    "sure24": st.sure24,
                    "value24": st.value24,
                    "change24_pct": round((st.ask - st.open24) / st.open24 * 100, 2) if st.ask and st.open24 else None,
                }
            )
    # Farm/cooldown glance
    now = datetime.now(timezone.utc)
    cds = db.scalars(select(Cooldown).order_by(Cooldown.name)).all()
    ready = []
    for c in cds:
        ready.append(cooldown_dict(c, now))
    today = date.today()
    tasks = db.execute(
        select(FarmTask.id, FarmTask.kind, FarmTaskLog.status)
        .outerjoin(FarmTaskLog, and_(FarmTaskLog.task_id == FarmTask.id, FarmTaskLog.day == today))
        .where(FarmTask.is_active.is_(True))
    ).all()
    required = [t for t in tasks if t.kind != "optional" and (t.status or "pending") != "optional"]
    done = [t for t in required if t.status == "done"]
    alerts = db.scalars(select(PriceAlert).where(PriceAlert.is_active.is_(True), PriceAlert.triggered.is_(True))).all()
    profs = db.scalar(select(func.count()).select_from(Profession)) or 0
    return {
        "market_key": mk,
        "snapshot": {"t": snap.snapshot_t if snap else None, "item_count": snap.item_count if snap else 0, "listings": snap.listings if snap else None},
        "kpis": {
            "items_monitored": snap.item_count if snap else 0,
            "recipes_total": agg[0],
            "recipes_profitable": agg[1],
            "recipes_losing": agg[2],
            "recipes_unpriced": agg[3],
            "recipes_above_min_margin": agg[4],
            "professions": profs,
            "potential_daily_profit": potential,
            "market_share_pct": share,
            "min_margin_pct": min_margin,
        },
        "opportunities": top,
        "top_materials": materials,
        "cooldowns": ready,
        "checklist": {"required": len(required), "done": len(done)},
        "alerts": [
            {"id": a.id, "item_id": a.item_id, "name": a.item.name, "condition": a.condition, "threshold": a.threshold_copper, "value": a.last_value_copper}
            for a in alerts
        ],
    }
