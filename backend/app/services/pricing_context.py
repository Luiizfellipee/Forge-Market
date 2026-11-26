"""Loads everything needed to price items for one market snapshot (one query per table, then in-memory)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.pricing import BuyQuote, MarketPrice, SellQuote, buy_quote, material_sell_value, sell_quote
from app.models import Item, MarketItemStat, MaterialProfile
from app.services import market_service, settings_service


@dataclass
class StatRow:
    ask: int | None
    median: int | None
    listed: int | None
    depth5: int | None
    vol24: int | None
    sure24: int | None
    last_sold_t: int | None
    flow_hours: int | None
    is_commodity: bool
    open24: int | None = None


@dataclass
class ItemInfo:
    name: str
    icon_url: str | None
    vendor_price: int | None
    vendor_sell: int | None
    quality: str | None


@dataclass
class PricingContext:
    market_key: str
    snapshot_id: int | None
    snapshot_t: int | None
    fee_pct: Decimal
    buy_strategy: str
    sell_strategy: str
    undercut: int
    use_manual: bool
    additional_cost: int
    market_share_pct: float
    min_margin_pct: float
    stats: dict[int, StatRow] = field(default_factory=dict)
    items: dict[int, ItemInfo] = field(default_factory=dict)
    manual: dict[int, int] = field(default_factory=dict)

    def market_price(self, item_id: int) -> MarketPrice | None:
        st = self.stats.get(item_id)
        return MarketPrice(ask=st.ask, median=st.median, listed=st.listed) if st else None

    def buy(self, item_id: int, strategy: str | None = None, manual_override: int | None = None) -> BuyQuote:
        info = self.items.get(item_id)
        manual = manual_override if manual_override is not None else (self.manual.get(item_id) if self.use_manual else None)
        return buy_quote(self.market_price(item_id), info.vendor_price if info else None, strategy or self.buy_strategy, manual)

    def sell(self, item_id: int | None, strategy: str | None = None, manual: int | None = None, target: int | None = None) -> SellQuote:
        if item_id is None:
            return sell_quote(None, None, self.fee_pct, strategy=strategy or self.sell_strategy, manual_price=manual, target_price=target)
        info = self.items.get(item_id)
        return sell_quote(
            self.market_price(item_id),
            info.vendor_sell if info else None,
            self.fee_pct,
            strategy=strategy or self.sell_strategy,
            undercut=self.undercut,
            manual_price=manual,
            target_price=target,
        )

    def material_value(self, item_id: int) -> SellQuote:
        info = self.items.get(item_id)
        return material_sell_value(self.market_price(item_id), info.vendor_sell if info else None, self.fee_pct, self.sell_strategy)


def load_context(session: Session, item_ids: set[int] | None = None) -> PricingContext:
    cfg = settings_service.ensure_market_configuration(session)
    settings = settings_service.get_all(session)
    snap = market_service.latest_snapshot(session, cfg.market_key)
    ctx = PricingContext(
        market_key=cfg.market_key,
        snapshot_id=snap.id if snap else None,
        snapshot_t=snap.snapshot_t if snap else None,
        fee_pct=Decimal(cfg.ah_fee_pct),
        buy_strategy=settings["pricing.buy_strategy"],
        sell_strategy=settings["pricing.sell_strategy"],
        undercut=int(settings["pricing.undercut_copper"]),
        use_manual=bool(settings["pricing.use_manual_prices"]),
        additional_cost=int(settings["pricing.additional_cost_per_craft"]),
        market_share_pct=float(settings["pricing.market_share_pct"]),
        min_margin_pct=float(settings["pricing.min_margin_pct"]),
    )
    if snap is not None:
        q = select(
            MarketItemStat.item_id,
            MarketItemStat.ask,
            MarketItemStat.median,
            MarketItemStat.listed,
            MarketItemStat.depth5,
            MarketItemStat.vol24,
            MarketItemStat.sure24,
            MarketItemStat.last_sold_t,
            MarketItemStat.flow_hours,
            MarketItemStat.is_commodity,
            MarketItemStat.open24,
        ).where(MarketItemStat.snapshot_id == snap.id)
        if item_ids is not None:
            q = q.where(MarketItemStat.item_id.in_(item_ids))
        for r in session.execute(q):
            ctx.stats[r.item_id] = StatRow(
                r.ask, r.median, r.listed, r.depth5, r.vol24, r.sure24, r.last_sold_t, r.flow_hours, r.is_commodity, r.open24
            )
    iq = select(Item.id, Item.name, Item.icon_url, Item.vendor_price, Item.vendor_sell, Item.quality)
    if item_ids is not None:
        iq = iq.where(Item.id.in_(item_ids))
    for r in session.execute(iq):
        ctx.items[r.id] = ItemInfo(r.name, r.icon_url, r.vendor_price, r.vendor_sell, r.quality)
    mq = select(MaterialProfile.item_id, MaterialProfile.manual_price_copper).where(MaterialProfile.manual_price_copper.is_not(None))
    if item_ids is not None:
        mq = mq.where(MaterialProfile.item_id.in_(item_ids))
    for r in session.execute(mq):
        ctx.manual[r.item_id] = r.manual_price_copper
    return ctx
