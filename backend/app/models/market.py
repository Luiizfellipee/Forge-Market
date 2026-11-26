"""Market data: houses, configuration, snapshots and per-item stats."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Market(Base):
    """An auction house as discovered from /api/markets. Never hard-coded."""

    __tablename__ = "market"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    region: Mapped[str] = mapped_column(String(8), nullable=False)
    ruleset: Mapped[int | None] = mapped_column(Integer)
    grp: Mapped[int | None] = mapped_column(Integer, index=True)
    faction: Mapped[str | None] = mapped_column(String(16))
    house: Mapped[int | None] = mapped_column(Integer)
    name: Mapped[str | None] = mapped_column(String(128))
    snapshot_t: Mapped[int | None] = mapped_column(BigInteger)
    processed_t: Mapped[int | None] = mapped_column(BigInteger)
    listings: Mapped[int | None] = mapped_column(BigInteger)
    units: Mapped[int | None] = mapped_column(BigInteger)
    items: Mapped[int | None] = mapped_column(BigInteger)
    value: Mapped[int | None] = mapped_column(BigInteger)
    traded: Mapped[int | None] = mapped_column(BigInteger)
    sold: Mapped[int | None] = mapped_column(BigInteger)
    hours: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MarketConfiguration(TimestampMixin, Base):
    """User's selected market. Exactly one row may be active."""

    __tablename__ = "market_configuration"
    __table_args__ = (
        Index("uq_market_configuration_active", "is_active", unique=True, postgresql_where=text("is_active")),
        CheckConstraint("ah_fee_pct >= 0 AND ah_fee_pct <= 100", name="fee_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    region: Mapped[str] = mapped_column(String(8), nullable=False)
    grp: Mapped[int] = mapped_column(Integer, nullable=False)
    faction: Mapped[str] = mapped_column(String(16), nullable=False)
    market_key: Mapped[str] = mapped_column(String(32), nullable=False)
    ah_fee_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("5"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class MarketSnapshot(Base):
    __tablename__ = "market_snapshot"
    __table_args__ = (UniqueConstraint("market_key", "snapshot_t"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    market_key: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    snapshot_t: Mapped[int] = mapped_column(BigInteger, nullable=False)
    hours: Mapped[int | None] = mapped_column(Integer)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    listings: Mapped[int | None] = mapped_column(BigInteger)
    units: Mapped[int | None] = mapped_column(BigInteger)
    value: Mapped[int | None] = mapped_column(BigInteger)
    traded: Mapped[int | None] = mapped_column(BigInteger)
    sold: Mapped[int | None] = mapped_column(BigInteger)
    fields: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MarketItemStat(Base):
    """One overview row (``o`` array mapped by ``f``) for one item in one snapshot.

    Every numeric column is nullable: ``null`` from the API means "unknown", never zero.
    """

    __tablename__ = "market_item_stat"
    __table_args__ = (Index("ix_market_item_stat_item_snapshot", "item_id", "snapshot_id"),)

    snapshot_id: Mapped[int] = mapped_column(ForeignKey("market_snapshot.id", ondelete="CASCADE"), primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), primary_key=True)
    ask: Mapped[int | None] = mapped_column(BigInteger)
    ask2: Mapped[int | None] = mapped_column(BigInteger)
    listed: Mapped[int | None] = mapped_column(BigInteger)
    listings: Mapped[int | None] = mapped_column(BigInteger)
    depth5: Mapped[int | None] = mapped_column(BigInteger)
    median: Mapped[int | None] = mapped_column(BigInteger)
    open24: Mapped[int | None] = mapped_column(BigInteger)
    open7d: Mapped[int | None] = mapped_column(BigInteger)
    hi24: Mapped[int | None] = mapped_column(BigInteger)
    lo24: Mapped[int | None] = mapped_column(BigInteger)
    vol24: Mapped[int | None] = mapped_column(BigInteger)
    value24: Mapped[int | None] = mapped_column(BigInteger)
    added24: Mapped[int | None] = mapped_column(BigInteger)
    cancelled24: Mapped[int | None] = mapped_column(BigInteger)
    expired24: Mapped[int | None] = mapped_column(BigInteger)
    avg_listed24: Mapped[int | None] = mapped_column(BigInteger)
    flow_hours: Mapped[int | None] = mapped_column(Integer)
    sure24: Mapped[int | None] = mapped_column(BigInteger)
    last_sold_t: Mapped[int | None] = mapped_column(BigInteger)
    last_sold_p: Mapped[int | None] = mapped_column(BigInteger)
    is_commodity: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    spark_ask: Mapped[list | None] = mapped_column(JSONB)
    spark_vol: Mapped[list | None] = mapped_column(JSONB)
    extra: Mapped[dict | None] = mapped_column(JSONB)


class ItemDailyStat(Base):
    """Locally observed daily rollup per item (kept permanently)."""

    __tablename__ = "item_daily_stat"

    market_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    open_ask: Mapped[int | None] = mapped_column(BigInteger)
    close_ask: Mapped[int | None] = mapped_column(BigInteger)
    min_ask: Mapped[int | None] = mapped_column(BigInteger)
    max_ask: Mapped[int | None] = mapped_column(BigInteger)
    close_median: Mapped[int | None] = mapped_column(BigInteger)
    close_listed: Mapped[int | None] = mapped_column(BigInteger)
    vol24: Mapped[int | None] = mapped_column(BigInteger)
    sure24: Mapped[int | None] = mapped_column(BigInteger)
    samples: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ItemHistoryCache(Base):
    """Cached response of /api/m/{key}/item/{id}?hours=N keyed by the snapshot it reflects."""

    __tablename__ = "item_history_cache"

    market_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hours: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_t: Mapped[int | None] = mapped_column(BigInteger)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
