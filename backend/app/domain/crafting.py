"""Crafting economics. Pure functions – no I/O – so every rule is unit-tested.

Definitions (all money in copper):
* cost per craft      = Σ ingredient quantity × unit buy cost (+ additional cost per craft)
* cost per item       = cost per craft ÷ items produced per craft (yield can be fractional, e.g. 2.5)
* net revenue         = sale price × quantity − AH cut (vendor sales have no cut)
* profit              = net revenue − economic material cost − additional costs
* margin %            = profit ÷ net revenue × 100
* ROI %               = profit ÷ cost × 100

Material cost views (an owned material is never "free"):
* replacement cost    – every unit valued at today's buy price (economic cost; drives "profit")
* historical cost     – owned units at their recorded acquisition cost, the rest at buy price
* cash outlay         – only the units you still have to buy
* market value        – what the materials would net if sold instead of crafted (craft-vs-sell)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal

from app.domain.money import round_copper
from app.domain.pricing import BuyQuote, SellQuote

TWO = Decimal("0.01")


def pct(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    if denominator is None or denominator <= 0 or numerator is None:
        return None
    return (numerator / denominator * 100).quantize(TWO)


@dataclass(frozen=True)
class UnitEconomics:
    cost_unit: int | None
    sell_gross_unit: int | None
    net_unit: int | None
    fee_unit: int | None
    profit_unit: int | None
    margin_pct: Decimal | None
    roi_pct: Decimal | None
    channel: str
    complete: bool


def unit_economics(cost_per_craft: Decimal | None, yield_qty: Decimal, sell: SellQuote, complete: bool = True) -> UnitEconomics:
    """Per produced item economics for bulk ranking."""
    if yield_qty <= 0:
        raise ValueError("yield must be positive")
    cost_unit = cost_per_craft / yield_qty if cost_per_craft is not None else None
    net = sell.net_unit
    profit = (net - cost_unit) if (net is not None and cost_unit is not None) else None
    return UnitEconomics(
        cost_unit=round_copper(cost_unit) if cost_unit is not None else None,
        sell_gross_unit=sell.gross_unit,
        net_unit=round_copper(net) if net is not None else None,
        fee_unit=round_copper(sell.fee_unit) if sell.channel != "none" else None,
        profit_unit=round_copper(profit) if profit is not None else None,
        margin_pct=pct(profit, net) if profit is not None and net is not None else None,
        roi_pct=pct(profit, cost_unit) if profit is not None and cost_unit is not None else None,
        channel=sell.channel,
        complete=complete and cost_unit is not None,
    )


def cost_per_craft(ingredients: list[tuple[Decimal, int | None]], additional: int = 0) -> tuple[Decimal | None, int]:
    """Return (cost, missing_count). Cost is None when any ingredient lacks a price."""
    total = Decimal(additional)
    missing = 0
    for qty, unit in ingredients:
        if unit is None:
            missing += 1
        else:
            total += Decimal(qty) * unit
    return (None if missing else total), missing


# ---------------------------------------------------------------- calculator


@dataclass
class IngredientInput:
    item_id: int
    name: str
    qty_per_craft: Decimal
    buy: BuyQuote
    sell_value: SellQuote
    owned_qty: int = 0
    owned_unit_cost: int | None = None
    icon_url: str | None = None


@dataclass
class IngredientLine:
    item_id: int
    name: str
    icon_url: str | None
    qty_per_craft: Decimal
    total_qty: Decimal
    from_inventory: Decimal
    to_buy: Decimal
    unit_buy: int | None
    buy_source: str
    ah_unit: int | None
    vendor_unit: int | None
    replacement_cost: int | None
    cash_outlay: int | None
    historical_cost: int | None
    historical_estimated: bool
    market_value: int | None
    market_value_channel: str


@dataclass
class Scenario:
    key: str
    label: str
    available: bool
    sell_gross_unit: int | None = None
    channel: str = "none"
    gross_revenue: int | None = None
    fee: int | None = None
    net_revenue: int | None = None
    profit: int | None = None
    profit_unit: int | None = None
    margin_pct: Decimal | None = None
    roi_pct: Decimal | None = None
    profit_cash: int | None = None
    profit_historical: int | None = None


@dataclass
class CraftPlan:
    yield_qty: Decimal
    desired_qty: Decimal
    crafts: int
    expected_output: Decimal
    ingredients: list[IngredientLine]
    complete: bool
    missing_prices: list[str]
    replacement_cost: int | None
    cash_outlay: int | None
    historical_cost: int | None
    materials_market_value: int | None
    additional_costs: int
    cost_per_craft: int | None
    cost_unit: int | None
    scenarios: list[Scenario] = field(default_factory=list)
    primary: str = "ask"
    craft_vs_sell: dict = field(default_factory=dict)


SCENARIO_LABELS = {
    "ask": "Menor preço anunciado",
    "median": "Preço mediano",
    "manual": "Preço manual",
    "target": "Preço-alvo",
}


def crafts_needed(desired_qty: Decimal, yield_qty: Decimal) -> int:
    if yield_qty <= 0:
        raise ValueError("yield must be positive")
    if desired_qty <= 0:
        raise ValueError("quantity must be positive")
    return max(1, math.ceil(Decimal(desired_qty) / Decimal(yield_qty)))


def _mul(q: Decimal, unit: int | Decimal | None) -> Decimal | None:
    return None if unit is None else Decimal(q) * Decimal(unit)


def plan_craft(
    ingredients: list[IngredientInput],
    yield_qty: Decimal,
    desired_qty: Decimal,
    scenarios: dict[str, SellQuote],
    primary: str = "ask",
    additional_cost_per_craft: int = 0,
) -> CraftPlan:
    crafts = crafts_needed(desired_qty, yield_qty)
    output = Decimal(crafts) * Decimal(yield_qty)

    lines: list[IngredientLine] = []
    missing: list[str] = []
    rep_total = Decimal(0)
    cash_total = Decimal(0)
    hist_total = Decimal(0)
    mv_total = Decimal(0)
    mv_complete = True
    for ing in ingredients:
        total = Decimal(ing.qty_per_craft) * crafts
        from_inv = min(Decimal(max(ing.owned_qty, 0)), total)
        to_buy = total - from_inv
        unit = ing.buy.unit
        if unit is None:
            missing.append(ing.name)
        replacement = _mul(total, unit)
        cash = _mul(to_buy, unit) if to_buy > 0 else Decimal(0)
        if to_buy > 0 and unit is None:
            cash = None
        hist_unit = ing.owned_unit_cost if ing.owned_unit_cost is not None else unit
        hist_estimated = from_inv > 0 and ing.owned_unit_cost is None
        hist_parts = [_mul(from_inv, hist_unit) if from_inv > 0 else Decimal(0), _mul(to_buy, unit) if to_buy > 0 else Decimal(0)]
        historical = None if any(p is None for p in hist_parts) else sum(hist_parts, Decimal(0))
        mv = _mul(total, ing.sell_value.net_unit) if ing.sell_value.net_unit is not None else None
        if mv is None:
            mv_complete = False
        for acc_name, val in (("rep", replacement), ("cash", cash), ("hist", historical), ("mv", mv)):
            if val is not None:
                if acc_name == "rep":
                    rep_total += val
                elif acc_name == "cash":
                    cash_total += val
                elif acc_name == "hist":
                    hist_total += val
                else:
                    mv_total += val
        lines.append(
            IngredientLine(
                item_id=ing.item_id,
                name=ing.name,
                icon_url=ing.icon_url,
                qty_per_craft=Decimal(ing.qty_per_craft),
                total_qty=total,
                from_inventory=from_inv,
                to_buy=to_buy,
                unit_buy=unit,
                buy_source=ing.buy.source,
                ah_unit=ing.buy.ah_unit,
                vendor_unit=ing.buy.vendor_unit,
                replacement_cost=round_copper(replacement) if replacement is not None else None,
                cash_outlay=round_copper(cash) if cash is not None else None,
                historical_cost=round_copper(historical) if historical is not None else None,
                historical_estimated=hist_estimated,
                market_value=round_copper(mv) if mv is not None else None,
                market_value_channel=ing.sell_value.channel,
            )
        )

    complete = not missing
    additional = Decimal(additional_cost_per_craft) * crafts
    replacement_cost = rep_total + additional if complete else None
    cash_outlay = cash_total + additional if complete else None
    historical_cost = hist_total + additional if complete else None
    materials_mv = mv_total if mv_complete else None

    plan = CraftPlan(
        yield_qty=Decimal(yield_qty),
        desired_qty=Decimal(desired_qty),
        crafts=crafts,
        expected_output=output,
        ingredients=lines,
        complete=complete,
        missing_prices=missing,
        replacement_cost=round_copper(replacement_cost) if replacement_cost is not None else None,
        cash_outlay=round_copper(cash_outlay) if cash_outlay is not None else None,
        historical_cost=round_copper(historical_cost) if historical_cost is not None else None,
        materials_market_value=round_copper(materials_mv) if materials_mv is not None else None,
        additional_costs=round_copper(additional),
        cost_per_craft=round_copper(replacement_cost / crafts) if replacement_cost is not None else None,
        cost_unit=round_copper(replacement_cost / output) if replacement_cost is not None else None,
        primary=primary,
    )

    for key in ("ask", "median", "manual", "target"):
        quote = scenarios.get(key)
        sc = Scenario(key=key, label=SCENARIO_LABELS[key], available=bool(quote and quote.net_unit is not None))
        if quote and quote.net_unit is not None:
            gross = Decimal(quote.gross_unit or 0) * output
            net = quote.net_unit * output
            fee = quote.fee_unit * output
            sc.sell_gross_unit = quote.gross_unit
            sc.channel = quote.channel
            sc.gross_revenue = round_copper(gross)
            sc.fee = round_copper(fee)
            sc.net_revenue = round_copper(net)
            if replacement_cost is not None:
                profit = net - replacement_cost
                sc.profit = round_copper(profit)
                sc.profit_unit = round_copper(profit / output)
                sc.margin_pct = pct(profit, net)
                sc.roi_pct = pct(profit, replacement_cost)
                sc.profit_cash = round_copper(net - cash_outlay)
                sc.profit_historical = round_copper(net - historical_cost)
        plan.scenarios.append(sc)

    prim = next((s for s in plan.scenarios if s.key == primary and s.available), None)
    if prim is None or materials_mv is None:
        plan.craft_vs_sell = {
            "recommendation": "unknown",
            "craft_net": prim.net_revenue if prim else None,
            "materials_value": plan.materials_market_value,
            "difference": None,
        }
    else:
        diff = Decimal(prim.net_revenue) - additional - materials_mv
        plan.craft_vs_sell = {
            "recommendation": "craft" if diff > 0 else "sell_materials",
            "craft_net": prim.net_revenue,
            "materials_value": round_copper(materials_mv),
            "difference": round_copper(diff),
        }
    return plan
