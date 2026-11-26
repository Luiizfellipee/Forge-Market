"""Price selection rules.

Buying and selling deliberately use *different* rules (a single "lowest price" rule is wrong):

* BUY (reagent cost): cheapest acquisition channel → min(AH price, NPC vendor price).
  A manual price, when enabled and set, overrides the market.
* SELL (product revenue): best net channel → max(AH price after the AH cut, NPC vendor sell price).
  Selling to a vendor has no AH cut.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.domain.money import apply_fee, round_copper

BUY_STRATEGIES = ("ask", "median")
SELL_STRATEGIES = ("ask", "median", "manual", "target")


@dataclass(frozen=True)
class MarketPrice:
    """Subset of the overview row needed for pricing. ``None`` = unknown."""

    ask: int | None = None
    median: int | None = None
    listed: int | None = None


@dataclass(frozen=True)
class BuyQuote:
    unit: int | None
    source: str  # ah_ask | ah_median | vendor | manual | none
    ah_unit: int | None = None
    vendor_unit: int | None = None


@dataclass(frozen=True)
class SellQuote:
    gross_unit: int | None  # price per unit before the AH cut (or vendor price)
    net_unit: Decimal | None  # what you actually receive per unit
    fee_unit: Decimal  # AH cut per unit (0 for vendor)
    channel: str  # ah | vendor | none
    source: str  # ah_ask | ah_median | manual | target | vendor | none


def ah_price(mp: MarketPrice | None, strategy: str) -> tuple[int | None, str]:
    if mp is None:
        return None, "none"
    if strategy == "median":
        if mp.median is not None and mp.median > 0:
            return mp.median, "ah_median"
        if mp.ask is not None and mp.ask > 0:
            return mp.ask, "ah_ask"
        return None, "none"
    if mp.ask is not None and mp.ask > 0:
        return mp.ask, "ah_ask"
    return None, "none"


def buy_quote(
    mp: MarketPrice | None,
    vendor_price: int | None,
    strategy: str = "ask",
    manual_price: int | None = None,
) -> BuyQuote:
    if manual_price is not None:
        return BuyQuote(unit=manual_price, source="manual", ah_unit=ah_price(mp, strategy)[0], vendor_unit=vendor_price)
    ah, src = ah_price(mp, strategy)
    vendor = vendor_price if vendor_price is not None and vendor_price > 0 else None
    if ah is None and vendor is None:
        return BuyQuote(unit=None, source="none", ah_unit=None, vendor_unit=None)
    if ah is None or (vendor is not None and vendor <= ah):
        return BuyQuote(unit=vendor, source="vendor", ah_unit=ah, vendor_unit=vendor)
    return BuyQuote(unit=ah, source=src, ah_unit=ah, vendor_unit=vendor)


def sell_quote(
    mp: MarketPrice | None,
    vendor_sell: int | None,
    fee_pct: Decimal | float,
    strategy: str = "ask",
    undercut: int = 0,
    manual_price: int | None = None,
    target_price: int | None = None,
) -> SellQuote:
    gross: int | None
    if strategy == "manual":
        gross, src = manual_price, "manual"
    elif strategy == "target":
        gross, src = target_price, "target"
    else:
        gross, src = ah_price(mp, strategy)
        if gross is not None and src == "ah_ask" and undercut > 0:
            gross = max(1, gross - undercut)
    if gross is not None and gross <= 0:
        gross = None
    vendor = vendor_sell if vendor_sell is not None and vendor_sell > 0 else None
    net_ah = apply_fee(gross, fee_pct) if gross is not None else None
    if net_ah is None and vendor is None:
        return SellQuote(gross_unit=None, net_unit=None, fee_unit=Decimal(0), channel="none", source="none")
    if net_ah is None or (vendor is not None and Decimal(vendor) >= net_ah):
        return SellQuote(gross_unit=vendor, net_unit=Decimal(vendor), fee_unit=Decimal(0), channel="vendor", source="vendor")
    return SellQuote(gross_unit=gross, net_unit=net_ah, fee_unit=Decimal(gross) - net_ah, channel="ah", source=src)


def material_sell_value(mp: MarketPrice | None, vendor_sell: int | None, fee_pct: Decimal | float, strategy: str = "ask") -> SellQuote:
    """What you would receive selling a raw material instead of crafting (used for craft-vs-sell)."""
    return sell_quote(mp, vendor_sell, fee_pct, strategy=strategy if strategy in ("ask", "median") else "ask")


def fee_amount(gross_total: int | Decimal, fee_pct: Decimal | float) -> int:
    return round_copper(Decimal(gross_total) - apply_fee(gross_total, fee_pct))
