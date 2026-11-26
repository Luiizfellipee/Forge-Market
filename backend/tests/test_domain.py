"""Unit tests for the pure financial engine (money, pricing, crafting, liquidity)."""

from decimal import Decimal

import pytest

from app.domain.crafting import IngredientInput, cost_per_craft, crafts_needed, plan_craft, unit_economics
from app.domain.liquidity import LiquidityInput, liquidity_components, liquidity_label, liquidity_score
from app.domain.money import apply_fee, copper_to_gold, format_copper, gold_to_copper, gsc_to_copper, round_copper, split_copper
from app.domain.pricing import MarketPrice, buy_quote, fee_amount, sell_quote

pytestmark = pytest.mark.no_db


# ---------------------------------------------------------------- money
def test_currency_conversion():
    assert gsc_to_copper(1, 0, 0) == 10_000
    assert gsc_to_copper(0, 1, 0) == 100
    assert gsc_to_copper(12, 34, 56) == 123_456
    assert gold_to_copper("0.1234") == 1234
    assert gold_to_copper(0.1) == 1000  # float goes through str: no binary artefacts
    assert gold_to_copper(36.97) == 369_700
    assert copper_to_gold(123_456) == Decimal("12.3456")
    assert split_copper(123_456) == (12, 34, 56)
    assert split_copper(-250) == (0, -2, 50)


def test_rounding_half_up_and_format():
    assert round_copper(Decimal("10.5")) == 11
    assert round_copper(Decimal("10.49")) == 10
    assert round_copper(Decimal("-10.5")) == -11
    assert format_copper(123_456) == "12g 34s 56c"
    assert format_copper(5) == "5c"
    assert format_copper(None) == "—"
    assert format_copper(-10_050) == "-1g 0s 50c"


def test_fee():
    assert apply_fee(10_000, 5) == Decimal(9500)
    assert apply_fee(1200, Decimal("5")) == Decimal(1140)
    assert fee_amount(1200, 5) == 60
    assert apply_fee(100, 0) == 100


# ---------------------------------------------------------------- pricing
def test_buy_uses_cheapest_channel_ah_vs_vendor():
    # AH cheaper than vendor (Empty Vial on US PvP Horde: AH 7c vs vendor 20c)
    q = buy_quote(MarketPrice(ask=7, median=9), vendor_price=20)
    assert (q.unit, q.source) == (7, "ah_ask")
    # vendor cheaper than AH
    q = buy_quote(MarketPrice(ask=3000, median=3100), vendor_price=2500)
    assert (q.unit, q.source) == (2500, "vendor")
    # not on AH, vendor only
    q = buy_quote(None, vendor_price=200)
    assert (q.unit, q.source) == (200, "vendor")
    # nothing known -> None, never 0
    q = buy_quote(MarketPrice(ask=None, median=None), vendor_price=None)
    assert q.unit is None and q.source == "none"


def test_buy_strategy_median_and_manual():
    assert buy_quote(MarketPrice(ask=100, median=150), None, "median").unit == 150
    assert buy_quote(MarketPrice(ask=100, median=None), None, "median").source == "ah_ask"
    q = buy_quote(MarketPrice(ask=100, median=150), 90, "ask", manual_price=50)
    assert (q.unit, q.source) == (50, "manual")


def test_sell_rule_differs_from_buy_rule():
    # selling: best NET channel. AH 100c net of 5% = 95 vs vendor pays 96 -> vendor
    q = sell_quote(MarketPrice(ask=100), vendor_sell=96, fee_pct=5)
    assert q.channel == "vendor" and q.net_unit == 96 and q.fee_unit == 0
    q = sell_quote(MarketPrice(ask=100), vendor_sell=94, fee_pct=5)
    assert q.channel == "ah" and q.net_unit == Decimal(95) and q.fee_unit == Decimal(5)


def test_sell_strategies_and_undercut():
    mp = MarketPrice(ask=1000, median=1200)
    assert sell_quote(mp, None, 5, "median").gross_unit == 1200
    assert sell_quote(mp, None, 5, "ask", undercut=1).gross_unit == 999
    assert sell_quote(mp, None, 5, "manual", manual_price=2000).gross_unit == 2000
    assert sell_quote(mp, None, 5, "target", target_price=1500).net_unit == Decimal(1425)
    assert sell_quote(mp, None, 5, "manual").channel == "none"
    assert sell_quote(None, None, 5).net_unit is None


# ---------------------------------------------------------------- crafting
def test_cost_per_craft_and_missing():
    cost, missing = cost_per_craft([(Decimal(2), 475), (Decimal(1), 7)])
    assert cost == Decimal(957) and missing == 0
    cost, missing = cost_per_craft([(Decimal(2), 475), (Decimal(1), None)])
    assert cost is None and missing == 1
    cost, _ = cost_per_craft([(Decimal(1), 100)], additional=50)
    assert cost == Decimal(150)


def test_unit_economics_margin_roi():
    sell = sell_quote(MarketPrice(ask=1200), None, 5)
    e = unit_economics(Decimal(957), Decimal(1), sell)
    assert e.cost_unit == 957
    assert e.net_unit == 1140
    assert e.profit_unit == 183
    assert e.margin_pct == Decimal("16.05")  # 183 / 1140
    assert e.roi_pct == Decimal("19.12")  # 183 / 957


def test_fractional_yield():
    # Coarse Dynamite yields 2.5 on average: cost per item is cost / 2.5
    sell = sell_quote(MarketPrice(ask=100), None, 5)
    e = unit_economics(Decimal(200), Decimal("2.5"), sell)
    assert e.cost_unit == 80
    assert crafts_needed(Decimal(10), Decimal("2.5")) == 4
    assert crafts_needed(Decimal(11), Decimal("2.5")) == 5
    assert crafts_needed(Decimal(1), Decimal(5)) == 1
    with pytest.raises(ValueError):
        crafts_needed(Decimal(0), Decimal(1))


def _ing(item_id, qty, buy_unit, sell_net, owned=0, owned_cost=None, vendor=None):
    from app.domain.pricing import BuyQuote, SellQuote

    return IngredientInput(
        item_id=item_id,
        name=f"item{item_id}",
        qty_per_craft=Decimal(qty),
        buy=BuyQuote(unit=buy_unit, source="ah_ask" if buy_unit is not None else "none", ah_unit=buy_unit, vendor_unit=vendor),
        sell_value=SellQuote(gross_unit=None, net_unit=Decimal(sell_net) if sell_net is not None else None, fee_unit=Decimal(0), channel="ah" if sell_net else "none", source="ah_ask"),
        owned_qty=owned,
        owned_unit_cost=owned_cost,
    )


def test_plan_inventory_costs_are_separated():
    # 2x A (100c) + 1x B (50c) per craft, 10 crafts. Own 15 A bought at 60c.
    ings = [_ing(1, 2, 100, 95, owned=15, owned_cost=60), _ing(2, 1, 50, 47)]
    scen = {"ask": sell_quote(MarketPrice(ask=400), None, 5)}
    plan = plan_craft(ings, Decimal(1), Decimal(10), scen, "ask")
    assert plan.crafts == 10
    a, b = plan.ingredients
    assert a.total_qty == 20 and a.from_inventory == 15 and a.to_buy == 5
    assert plan.replacement_cost == 20 * 100 + 10 * 50  # 2500 – owned units are NOT free
    assert plan.cash_outlay == 5 * 100 + 10 * 50  # 1000
    assert plan.historical_cost == 15 * 60 + 5 * 100 + 10 * 50  # 1900
    assert plan.materials_market_value == 20 * 95 + 10 * 47  # 2370
    ask = plan.scenarios[0]
    assert ask.net_revenue == 3800 and ask.fee == 200 and ask.gross_revenue == 4000
    assert ask.profit == 3800 - 2500
    assert ask.profit_cash == 3800 - 1000
    assert ask.profit_historical == 3800 - 1900
    assert ask.margin_pct == Decimal("34.21")
    assert ask.roi_pct == Decimal("52.00")
    assert plan.craft_vs_sell["recommendation"] == "craft"
    assert plan.craft_vs_sell["difference"] == 3800 - 2370


def test_plan_owned_without_cost_is_flagged_estimated():
    plan = plan_craft([_ing(1, 1, 100, 95, owned=1)], Decimal(1), Decimal(1), {"ask": sell_quote(MarketPrice(ask=50), None, 5)})
    assert plan.ingredients[0].historical_estimated is True
    assert plan.historical_cost == 100


def test_plan_sell_materials_recommendation_and_missing_prices():
    plan = plan_craft([_ing(1, 1, 100, 99)], Decimal(1), Decimal(1), {"ask": sell_quote(MarketPrice(ask=100), None, 5)})
    assert plan.craft_vs_sell["recommendation"] == "sell_materials"
    plan = plan_craft([_ing(1, 1, None, None)], Decimal(1), Decimal(1), {"ask": sell_quote(MarketPrice(ask=100), None, 5)})
    assert plan.complete is False and plan.missing_prices == ["item1"]
    assert plan.replacement_cost is None and plan.scenarios[0].profit is None
    assert plan.craft_vs_sell["recommendation"] == "unknown"


def test_plan_scenarios_unavailable_without_prices():
    plan = plan_craft([_ing(1, 1, 10, 9)], Decimal(1), Decimal(1), {})
    assert all(not s.available for s in plan.scenarios)


def test_additional_costs():
    plan = plan_craft([_ing(1, 1, 100, 95)], Decimal(1), Decimal(4), {"ask": sell_quote(MarketPrice(ask=200), None, 0)}, additional_cost_per_craft=10)
    assert plan.additional_costs == 40
    assert plan.replacement_cost == 440
    assert plan.scenarios[0].profit == 800 - 440


# ---------------------------------------------------------------- liquidity
NOW = 1_795_710_375_000


def test_liquidity_bounds_and_nulls():
    assert liquidity_score(LiquidityInput(None, None, None, None, True, NOW)) == 0
    top = liquidity_score(LiquidityInput(10_000, 100, NOW, 24, True, NOW))
    assert 90 <= top <= 100
    comp = liquidity_components(LiquidityInput(0, 10, None, 24, False, NOW))
    assert comp["volume"] == 0 and comp["recency"] == 0 and comp["confidence"] == pytest.approx(0.6)


def test_liquidity_penalises_oversupply_and_stale_sales():
    fresh = liquidity_score(LiquidityInput(100, 50, NOW, 24, True, NOW))
    glut = liquidity_score(LiquidityInput(100, 5000, NOW, 24, True, NOW))
    stale = liquidity_score(LiquidityInput(100, 50, NOW - 7 * 24 * 3_600_000, 24, True, NOW))
    assert fresh > glut and fresh > stale
    assert liquidity_label(80) == "Alta" and liquidity_label(50) == "Média" and liquidity_label(20) == "Baixa" and liquidity_label(5) == "Muito baixa"
    assert liquidity_label(None) == "Sem dados"
