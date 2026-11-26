"""Item / profession / recipe catalog and computed profitability."""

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
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Item(TimestampMixin, Base):
    """A WoW item. ``id`` is the Blizzard item id; custom (manual) items use negative ids."""

    __tablename__ = "item"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    quality: Mapped[str | None] = mapped_column(String(16))
    icon_url: Mapped[str | None] = mapped_column(String(512))
    item_class: Mapped[str | None] = mapped_column(String(64), index=True)
    item_subclass: Mapped[str | None] = mapped_column(String(64))
    level: Mapped[int | None] = mapped_column(Integer)
    vendor_sell: Mapped[int | None] = mapped_column(BigInteger)  # what a vendor pays you (API "sell")
    vendor_buy_listed: Mapped[int | None] = mapped_column(BigInteger)  # Blizzard "buy" field (not proof a vendor sells it)
    vendor_price: Mapped[int | None] = mapped_column(BigInteger)  # sold by a vendor at this price (API recipes.vendor)
    is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


Index("ix_item_name_lower", func.lower(Item.name))


class Profession(Base):
    __tablename__ = "profession"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)


class Recipe(TimestampMixin, Base):
    __tablename__ = "recipe"
    __table_args__ = (
        CheckConstraint("yield_qty > 0", name="yield_positive"),
        CheckConstraint("source IN ('api','manual')", name="source_valid"),
        CheckConstraint("cooldown_minutes IS NULL OR cooldown_minutes > 0", name="cooldown_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_id: Mapped[int | None] = mapped_column(Integer, unique=True)  # Blizzard recipe id
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    profession_id: Mapped[int] = mapped_column(ForeignKey("profession.id", ondelete="RESTRICT"), nullable=False, index=True)
    category: Mapped[str | None] = mapped_column(String(128))
    product_item_id: Mapped[int | None] = mapped_column(ForeignKey("item.id", ondelete="RESTRICT"), index=True)
    yield_qty: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal(1))
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="api")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    cooldown_id: Mapped[int | None] = mapped_column(ForeignKey("cooldown.id", ondelete="SET NULL"), index=True)
    cooldown_minutes: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)

    profession: Mapped[Profession] = relationship(lazy="joined")
    product: Mapped[Item | None] = relationship(lazy="joined")
    ingredients: Mapped[list["RecipeIngredient"]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan", lazy="selectin", order_by="RecipeIngredient.id"
    )


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredient"
    __table_args__ = (
        UniqueConstraint("recipe_id", "item_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id", ondelete="CASCADE"), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)

    recipe: Mapped[Recipe] = relationship(back_populates="ingredients")
    item: Mapped[Item] = relationship(lazy="joined")


class RecipeProfit(Base):
    """Latest computed profitability of a recipe in a market (recomputed each snapshot/setting change)."""

    __tablename__ = "recipe_profit"
    __table_args__ = (
        Index("ix_recipe_profit_market_profit", "market_key", "profit_unit"),
        Index("ix_recipe_profit_market_margin", "market_key", "margin_pct"),
    )

    market_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id", ondelete="CASCADE"), primary_key=True)
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("market_snapshot.id", ondelete="SET NULL"))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    cost_copper: Mapped[int | None] = mapped_column(BigInteger)  # per craft
    cost_unit: Mapped[int | None] = mapped_column(BigInteger)  # per produced item
    cost_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    missing_prices: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sell_price_unit: Mapped[int | None] = mapped_column(BigInteger)  # gross per item
    net_revenue_unit: Mapped[int | None] = mapped_column(BigInteger)
    sell_channel: Mapped[str | None] = mapped_column(String(16))  # ah | vendor
    profit_unit: Mapped[int | None] = mapped_column(BigInteger)
    margin_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    roi_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    vol24: Mapped[int | None] = mapped_column(BigInteger)
    sure24: Mapped[int | None] = mapped_column(BigInteger)
    listed: Mapped[int | None] = mapped_column(BigInteger)
    depth5: Mapped[int | None] = mapped_column(BigInteger)
    last_sold_t: Mapped[int | None] = mapped_column(BigInteger)
    is_commodity: Mapped[bool | None] = mapped_column(Boolean)
    liquidity: Mapped[int | None] = mapped_column(Integer)
    max_daily_units: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # cap from the recipe cooldown, if any
    opportunity: Mapped[int | None] = mapped_column(BigInteger)  # ranking key: profit_unit weighted by liquidity


class RecipeProfitDaily(Base):
    __tablename__ = "recipe_profit_daily"

    market_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipe.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    cost_unit: Mapped[int | None] = mapped_column(BigInteger)
    sell_price_unit: Mapped[int | None] = mapped_column(BigInteger)
    profit_unit: Mapped[int | None] = mapped_column(BigInteger)
    margin_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
