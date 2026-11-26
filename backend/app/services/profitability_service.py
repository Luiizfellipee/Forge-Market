"""Recompute recipe profitability for the active market and keep a permanent daily rollup."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.domain.crafting import cost_per_craft, unit_economics
from app.domain.liquidity import LiquidityInput, liquidity_score
from app.models import Cooldown, Recipe, RecipeProfit
from app.services.pricing_context import PricingContext, load_context


def potential_units(vol24: int | None, share_pct: float, cap: Decimal | float | None = None) -> float | None:
    """Units/day we might sell: ``share_pct`` of the last 24h volume, capped by the recipe cooldown."""
    if vol24 is None:
        return None
    units = vol24 * share_pct / 100
    if cap is not None:
        units = min(units, float(cap))
    return units


def daily_potential(profit_unit: int | None, vol24: int | None, share_pct: float, cap: Decimal | float | None = None) -> int | None:
    """Estimated daily profit (an estimate, not a forecast)."""
    units = potential_units(vol24, share_pct, cap)
    if profit_unit is None or units is None:
        return None
    return int(round(profit_unit * units))


def cooldown_cap(yield_qty: Decimal, cooldown_minutes: int | None) -> Decimal | None:
    if not cooldown_minutes:
        return None
    return (Decimal(1440) / Decimal(cooldown_minutes) * Decimal(yield_qty)).quantize(Decimal("0.01"))


def opportunity_key(profit_unit: int | None, vol24: int | None, liquidity: int | None, share_pct: float, cap: Decimal | None = None) -> int | None:
    """Balanced ranking key = estimated daily profit × liquidity/100.

    A high unit profit on an item that does not sell ranks low; losses keep their (negative) unit profit
    so they always sort after every profitable recipe.
    """
    if profit_unit is None:
        return None
    if profit_unit <= 0:
        return profit_unit - 1  # strictly below any profitable recipe (whose key is >= 0)
    potential = daily_potential(profit_unit, vol24, share_pct, cap) or 0
    return int(potential * (liquidity or 0) / 100)


def evaluate_recipe(ctx: PricingContext, recipe: Recipe, now_ms: int, cooldowns: dict[int, int] | None = None) -> dict:
    ings = [(Decimal(i.quantity), ctx.buy(i.item_id).unit) for i in recipe.ingredients]
    cost, missing = cost_per_craft(ings, ctx.additional_cost)
    sell = ctx.sell(recipe.product_item_id)
    econ = unit_economics(cost, Decimal(recipe.yield_qty), sell, complete=missing == 0)
    st = ctx.stats.get(recipe.product_item_id) if recipe.product_item_id else None
    cd_minutes = recipe.cooldown_minutes or ((cooldowns or {}).get(recipe.cooldown_id) if recipe.cooldown_id else None)
    cap = cooldown_cap(Decimal(recipe.yield_qty), cd_minutes)
    liq = None
    if st is not None:
        liq = liquidity_score(LiquidityInput(st.vol24, st.listed, st.last_sold_t, st.flow_hours, st.is_commodity, now_ms))
    return {
        "market_key": ctx.market_key,
        "recipe_id": recipe.id,
        "snapshot_id": ctx.snapshot_id,
        "computed_at": datetime.now(timezone.utc),
        "cost_copper": int(cost.to_integral_value()) if cost is not None else None,
        "cost_unit": econ.cost_unit,
        "cost_complete": econ.complete,
        "missing_prices": missing,
        "sell_price_unit": econ.sell_gross_unit,
        "net_revenue_unit": econ.net_unit,
        "sell_channel": econ.channel if econ.channel != "none" else None,
        "profit_unit": econ.profit_unit,
        "margin_pct": econ.margin_pct,
        "roi_pct": econ.roi_pct,
        "vol24": st.vol24 if st else None,
        "sure24": st.sure24 if st else None,
        "listed": st.listed if st else None,
        "depth5": st.depth5 if st else None,
        "last_sold_t": st.last_sold_t if st else None,
        "is_commodity": st.is_commodity if st else None,
        "liquidity": liq,
        "max_daily_units": cap,
        "opportunity": opportunity_key(econ.profit_unit, st.vol24 if st else None, liq, ctx.market_share_pct, cap),
    }


def recompute(session: Session) -> dict:
    started = time.monotonic()
    ctx = load_context(session)
    recipes = session.scalars(select(Recipe).where(Recipe.is_active.is_(True)).options(selectinload(Recipe.ingredients))).all()
    now_ms = int(time.time() * 1000)
    cooldowns = dict(session.execute(select(Cooldown.id, Cooldown.duration_minutes)).all())
    rows = [evaluate_recipe(ctx, r, now_ms, cooldowns) for r in recipes]
    session.execute(delete(RecipeProfit).where(RecipeProfit.market_key == ctx.market_key))
    for start in range(0, len(rows), 1000):
        if rows[start : start + 1000]:
            session.execute(pg_insert(RecipeProfit), rows[start : start + 1000])
    if ctx.snapshot_t is not None:
        session.execute(
            text(
                """
                INSERT INTO recipe_profit_daily (market_key, recipe_id, day, cost_unit, sell_price_unit, profit_unit, margin_pct)
                SELECT market_key, recipe_id, (to_timestamp(:t / 1000.0) AT TIME ZONE 'UTC')::date,
                       cost_unit, sell_price_unit, profit_unit, margin_pct
                FROM recipe_profit WHERE market_key = :mk
                ON CONFLICT (market_key, recipe_id, day) DO UPDATE SET
                    cost_unit = EXCLUDED.cost_unit, sell_price_unit = EXCLUDED.sell_price_unit,
                    profit_unit = EXCLUDED.profit_unit, margin_pct = EXCLUDED.margin_pct
                """
            ),
            {"t": ctx.snapshot_t, "mk": ctx.market_key},
        )
    session.flush()
    return {"recipes": len(rows), "market_key": ctx.market_key, "seconds": round(time.monotonic() - started, 2)}
