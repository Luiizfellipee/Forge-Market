"""User-owned data: settings, favorites, inventory, shopping lists, materials, alerts."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.catalog import Item


class UserSetting(Base):
    __tablename__ = "user_setting"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[object] = mapped_column(JSONB, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Favorite(Base):
    """A favorited item or recipe. Exactly one of item_id / recipe_id is set (enforced by a check constraint)."""

    __tablename__ = "favorite"
    __table_args__ = (
        CheckConstraint("(item_id IS NULL) <> (recipe_id IS NULL)", name="exactly_one_target"),
        Index("uq_favorite_item", "item_id", unique=True, postgresql_where=text("item_id IS NOT NULL")),
        Index("uq_favorite_recipe", "recipe_id", unique=True, postgresql_where=text("recipe_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"))
    recipe_id: Mapped[int | None] = mapped_column(ForeignKey("recipe.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class MaterialProfile(TimestampMixin, Base):
    """Per-item user data for the materials catalog (manual price, origin, reference price)."""

    __tablename__ = "material_profile"
    __table_args__ = (
        CheckConstraint("manual_price_copper IS NULL OR manual_price_copper >= 0", name="manual_price_non_negative"),
    )

    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), primary_key=True)
    manual_price_copper: Mapped[int | None] = mapped_column(BigInteger)
    reference_price_copper: Mapped[int | None] = mapped_column(BigInteger)  # historical (e.g. spreadsheet), never "current"
    reference_price_label: Mapped[str | None] = mapped_column(String(128))
    origin: Mapped[str | None] = mapped_column(String(128))
    notes: Mapped[str | None] = mapped_column(Text)
    tracked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    item: Mapped[Item] = relationship(lazy="joined")


class InventoryItem(TimestampMixin, Base):
    __tablename__ = "inventory_item"
    __table_args__ = (
        UniqueConstraint("item_id", "character"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        CheckConstraint("acquisition_cost_copper IS NULL OR acquisition_cost_copper >= 0", name="cost_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), nullable=False, index=True)
    character: Mapped[str] = mapped_column(String(64), nullable=False, default="Principal")
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    acquisition_cost_copper: Mapped[int | None] = mapped_column(BigInteger)  # average historical unit cost
    notes: Mapped[str | None] = mapped_column(Text)

    item: Mapped[Item] = relationship(lazy="joined")


class ShoppingList(TimestampMixin, Base):
    __tablename__ = "shopping_list"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    items: Mapped[list["ShoppingListItem"]] = relationship(
        back_populates="shopping_list", cascade="all, delete-orphan", lazy="selectin", order_by="ShoppingListItem.id"
    )


class ShoppingListItem(Base):
    __tablename__ = "shopping_list_item"
    __table_args__ = (
        UniqueConstraint("list_id", "item_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("shopping_list.id", ondelete="CASCADE"), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    max_price_copper: Mapped[int | None] = mapped_column(BigInteger)
    purchased: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text)

    shopping_list: Mapped[ShoppingList] = relationship(back_populates="items")
    item: Mapped[Item] = relationship(lazy="joined")


class PriceAlert(TimestampMixin, Base):
    __tablename__ = "price_alert"
    __table_args__ = (
        CheckConstraint("condition IN ('below','above')", name="condition_valid"),
        CheckConstraint("price_field IN ('ask','median')", name="field_valid"),
        CheckConstraint("threshold_copper >= 0", name="threshold_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), nullable=False, index=True)
    condition: Mapped[str] = mapped_column(String(8), nullable=False)
    price_field: Mapped[str] = mapped_column(String(8), nullable=False, default="ask")
    threshold_copper: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_value_copper: Mapped[int | None] = mapped_column(BigInteger)
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    item: Mapped[Item] = relationship(lazy="joined")
