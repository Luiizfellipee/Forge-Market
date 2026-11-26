"""User settings stored as key/value JSON in user_setting, with typed defaults and validation."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MarketConfiguration, UserSetting

DEFAULT_SETTINGS: dict[str, Any] = {
    # pricing
    "pricing.buy_strategy": "ask",  # ask | median
    "pricing.sell_strategy": "ask",  # ask | median
    "pricing.undercut_copper": 0,
    "pricing.use_manual_prices": True,
    "pricing.min_margin_pct": 10,
    "pricing.min_liquidity": 0,
    "pricing.market_share_pct": 10,  # share of 24h volume assumed reachable for "daily potential"
    "pricing.additional_cost_per_craft": 0,
    # sync
    "sync.auto_update": True,
    "sync.retention_days": 7,
    "sync.stale_after_minutes": 120,
    # display
    "display.theme": "dark",
    "display.money_format": "gsc",  # gsc | gold
    "display.page_size": 50,
    "display.compact_tables": False,
    # profile
    "profile.name": "Jogador",
    "profile.characters": ["Principal"],
}

_VALIDATORS: dict[str, Any] = {
    "pricing.buy_strategy": lambda v: v in ("ask", "median"),
    "pricing.sell_strategy": lambda v: v in ("ask", "median"),
    "pricing.undercut_copper": lambda v: isinstance(v, int) and 0 <= v <= 10_000_000,
    "pricing.use_manual_prices": lambda v: isinstance(v, bool),
    "pricing.min_margin_pct": lambda v: isinstance(v, (int, float)) and -100 <= v <= 1000,
    "pricing.min_liquidity": lambda v: isinstance(v, int) and 0 <= v <= 100,
    "pricing.market_share_pct": lambda v: isinstance(v, (int, float)) and 0 < v <= 100,
    "pricing.additional_cost_per_craft": lambda v: isinstance(v, int) and 0 <= v <= 1_000_000_000,
    "sync.auto_update": lambda v: isinstance(v, bool),
    "sync.retention_days": lambda v: isinstance(v, int) and 1 <= v <= 30,
    "sync.stale_after_minutes": lambda v: isinstance(v, int) and 30 <= v <= 1440,
    "display.theme": lambda v: v in ("dark", "light", "system"),
    "display.money_format": lambda v: v in ("gsc", "gold"),
    "display.page_size": lambda v: isinstance(v, int) and 10 <= v <= 200,
    "display.compact_tables": lambda v: isinstance(v, bool),
    "profile.name": lambda v: isinstance(v, str) and 1 <= len(v) <= 64,
    "profile.characters": lambda v: isinstance(v, list) and 1 <= len(v) <= 50 and all(isinstance(x, str) and 0 < len(x) <= 64 for x in v),
}

# Keys whose change invalidates computed profitability.
PRICING_KEYS = {k for k in DEFAULT_SETTINGS if k.startswith("pricing.")}

DEFAULT_MARKET = {"region": "us", "grp": 1, "faction": "horde", "market_key": "us-2-113", "ah_fee_pct": Decimal("5")}


class SettingsError(ValueError):
    pass


def get_all(session: Session) -> dict[str, Any]:
    values = dict(DEFAULT_SETTINGS)
    for row in session.scalars(select(UserSetting)):
        if row.key in DEFAULT_SETTINGS:
            values[row.key] = row.value
    return values


def get(session: Session, key: str) -> Any:
    row = session.get(UserSetting, key)
    return row.value if row is not None else DEFAULT_SETTINGS.get(key)


def update(session: Session, changes: dict[str, Any]) -> set[str]:
    """Validate and persist changes. Returns the set of keys that actually changed."""
    changed: set[str] = set()
    current = get_all(session)
    for key, value in changes.items():
        if key not in DEFAULT_SETTINGS:
            raise SettingsError(f"configuração desconhecida: {key}")
        # JSON numbers may arrive as float for int settings (e.g. 10.0)
        if isinstance(DEFAULT_SETTINGS[key], int) and not isinstance(DEFAULT_SETTINGS[key], bool) and isinstance(value, float) and value.is_integer():
            value = int(value)
        if not _VALIDATORS[key](value):
            raise SettingsError(f"valor inválido para {key}: {value!r}")
        if current.get(key) == value:
            continue
        row = session.get(UserSetting, key)
        if row is None:
            session.add(UserSetting(key=key, value=value))
        else:
            row.value = value
        changed.add(key)
    session.flush()
    return changed


def get_active_market(session: Session) -> MarketConfiguration | None:
    return session.scalar(select(MarketConfiguration).where(MarketConfiguration.is_active.is_(True)))


def ensure_market_configuration(session: Session) -> MarketConfiguration:
    cfg = get_active_market(session)
    if cfg is None:
        cfg = MarketConfiguration(**DEFAULT_MARKET, is_active=True)
        session.add(cfg)
        session.flush()
    return cfg
