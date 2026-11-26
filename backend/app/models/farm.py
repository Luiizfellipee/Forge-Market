"""Farm planner: routes, tasks (daily checklist), activities, goals and cooldowns."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.catalog import Item


class Cooldown(TimestampMixin, Base):
    """Generic cooldown. Recipes may share one cooldown (recipe.cooldown_id)."""

    __tablename__ = "cooldown"
    __table_args__ = (
        CheckConstraint("duration_minutes > 0", name="duration_positive"),
        CheckConstraint("last_duration_minutes IS NULL OR last_duration_minutes > 0", name="last_duration_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    profession: Mapped[str | None] = mapped_column(String(64))
    character: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(Text)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_duration_minutes: Mapped[int | None] = mapped_column(Integer)  # duration applied to the last use
    import_key: Mapped[str | None] = mapped_column(String(128), unique=True)


class CooldownUsage(Base):
    __tablename__ = "cooldown_usage"
    __table_args__ = (CheckConstraint("duration_minutes > 0", name="duration_positive"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cooldown_id: Mapped[int] = mapped_column(ForeignKey("cooldown.id", ondelete="CASCADE"), nullable=False, index=True)
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    recipe_id: Mapped[int | None] = mapped_column(ForeignKey("recipe.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)


class FarmRoute(TimestampMixin, Base):
    __tablename__ = "farm_route"
    __table_args__ = (CheckConstraint("duration_minutes IS NULL OR duration_minutes >= 0", name="duration_non_negative"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    zone: Mapped[str | None] = mapped_column(String(128))
    waypoints: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    profession: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    import_key: Mapped[str | None] = mapped_column(String(128), unique=True)

    materials: Mapped[list["FarmRouteMaterial"]] = relationship(
        back_populates="route", cascade="all, delete-orphan", lazy="selectin", order_by="FarmRouteMaterial.id"
    )


class FarmRouteMaterial(Base):
    __tablename__ = "farm_route_material"
    __table_args__ = (UniqueConstraint("route_id", "item_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("farm_route.id", ondelete="CASCADE"), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    route: Mapped[FarmRoute] = relationship(back_populates="materials")
    item: Mapped[Item] = relationship(lazy="joined")


class FarmTask(TimestampMixin, Base):
    """Checklist entry. Status is tracked per day in FarmTaskLog so the checklist resets daily."""

    __tablename__ = "farm_task"
    __table_args__ = (
        CheckConstraint("kind IN ('daily','optional','once')", name="kind_valid"),
        CheckConstraint("minutes IS NULL OR minutes >= 0", name="minutes_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    location: Mapped[str | None] = mapped_column(String(128))
    minutes: Mapped[int | None] = mapped_column(Integer)
    instructions: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    route_id: Mapped[int | None] = mapped_column(ForeignKey("farm_route.id", ondelete="SET NULL"))
    cooldown_id: Mapped[int | None] = mapped_column(ForeignKey("cooldown.id", ondelete="SET NULL"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    import_key: Mapped[str | None] = mapped_column(String(128), unique=True)


class FarmTaskLog(Base):
    __tablename__ = "farm_task_log"
    __table_args__ = (
        UniqueConstraint("task_id", "day"),
        CheckConstraint("status IN ('pending','done','optional','skipped')", name="status_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("farm_task.id", ondelete="CASCADE"), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class FarmActivity(TimestampMixin, Base):
    """A farm session actually performed (route, duration, materials obtained)."""

    __tablename__ = "farm_activity"
    __table_args__ = (CheckConstraint("duration_minutes >= 0", name="duration_non_negative"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    route_id: Mapped[int | None] = mapped_column(ForeignKey("farm_route.id", ondelete="SET NULL"), index=True)
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_optional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text)

    items: Mapped[list["FarmActivityItem"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan", lazy="selectin", order_by="FarmActivityItem.id"
    )


class FarmActivityItem(Base):
    __tablename__ = "farm_activity_item"
    __table_args__ = (
        UniqueConstraint("activity_id", "item_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("farm_activity.id", ondelete="CASCADE"), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_value_copper: Mapped[int | None] = mapped_column(BigInteger)  # market value when recorded (may be unknown)

    activity: Mapped[FarmActivity] = relationship(back_populates="items")
    item: Mapped[Item] = relationship(lazy="joined")


class Goal(TimestampMixin, Base):
    __tablename__ = "goal"
    __table_args__ = (
        CheckConstraint("period IN ('daily','weekly','once')", name="period_valid"),
        CheckConstraint("target_qty >= 0", name="target_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    recipe_id: Mapped[int | None] = mapped_column(ForeignKey("recipe.id", ondelete="SET NULL"))
    item_id: Mapped[int | None] = mapped_column(ForeignKey("item.id", ondelete="SET NULL"))
    target_qty: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    period: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    import_key: Mapped[str | None] = mapped_column(String(128), unique=True)


class GoalProgress(Base):
    __tablename__ = "goal_progress"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("goal.id", ondelete="CASCADE"), nullable=False, index=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
