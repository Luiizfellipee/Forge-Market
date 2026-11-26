"""Normalisation of auctionhouse.tk.gg payloads.

Rules (from the official docs at https://auctionhouse.tk.gg/data/):
* compact rows are arrays indexed by the field-name list ``f`` (or ``of``) – never by fixed position;
* new fields may be appended at any time – unknown fields are kept in ``extra``;
* ``null`` means "unknown" and is preserved as ``None`` (never coerced to 0).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

# API field name -> column name for overview rows (/api/m/{key}, /api/x/{id}, siblings).
OVERVIEW_FIELDS: dict[str, str] = {
    "ask": "ask",
    "ask2": "ask2",
    "listed": "listed",
    "listings": "listings",
    "depth5": "depth5",
    "median": "median",
    "open24": "open24",
    "open7d": "open7d",
    "hi24": "hi24",
    "lo24": "lo24",
    "vol24": "vol24",
    "value24": "value24",
    "added24": "added24",
    "cancelled24": "cancelled24",
    "expired24": "expired24",
    "avgListed24": "avg_listed24",
    "flowHours": "flow_hours",
    "sure24": "sure24",
    "lastSoldT": "last_sold_t",
    "lastSoldP": "last_sold_p",
}

ITEM_META_FIELDS = ("id", "name", "q", "icon", "cls", "sub", "sell", "buy", "lvl")


class IncompleteResponse(ValueError):
    """Raised when a payload lacks the structure we need to use it safely."""


def field_index(fields: list[str] | None) -> dict[str, int]:
    if not isinstance(fields, list) or not all(isinstance(x, str) for x in fields):
        raise IncompleteResponse("field list 'f' missing or invalid")
    return {name: i for i, name in enumerate(fields)}


def as_int(value: Any) -> int | None:
    """Coerce API numbers to int, keeping None. Booleans and garbage become None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value != value:  # NaN
            return None
        return int(round(value))
    if isinstance(value, str):
        try:
            return int(Decimal(value))
        except (InvalidOperation, ValueError):
            return None
    return None


def as_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def row_by_name(fields: list[str], row: list | None) -> dict[str, Any] | None:
    """Map a compact row to {field_name: value}. Missing trailing values become None."""
    if row is None:
        return None
    if not isinstance(row, list):
        raise IncompleteResponse("row is not an array")
    return {name: (row[i] if i < len(row) else None) for i, name in enumerate(fields)}


def split_overview_row(fields: list[str], row: list | None) -> tuple[dict[str, int | None], dict[str, Any]]:
    """Return (known columns, unknown extra fields) for an overview row."""
    named = row_by_name(fields, row) or {}
    known: dict[str, int | None] = {col: None for col in OVERVIEW_FIELDS.values()}
    extra: dict[str, Any] = {}
    for name, value in named.items():
        col = OVERVIEW_FIELDS.get(name)
        if col is not None:
            known[col] = as_int(value)
        else:
            extra[name] = value
    return known, extra


@dataclass
class ItemMeta:
    id: int
    name: str | None
    quality: str | None
    icon_url: str | None
    item_class: str | None
    item_subclass: str | None
    vendor_sell: int | None
    vendor_buy_listed: int | None
    level: int | None


def parse_item_meta(raw: dict) -> ItemMeta | None:
    if not isinstance(raw, dict):
        return None
    item_id = as_int(raw.get("id"))
    if item_id is None:
        return None
    icon = raw.get("icon")
    if not (isinstance(icon, str) and icon.startswith("https://")):
        icon = None  # never invent or accept non-https image URLs
    return ItemMeta(
        id=item_id,
        name=raw.get("name") if isinstance(raw.get("name"), str) else None,
        quality=raw.get("q") if isinstance(raw.get("q"), str) else None,
        icon_url=icon,
        item_class=raw.get("cls") if isinstance(raw.get("cls"), str) else None,
        item_subclass=raw.get("sub") if isinstance(raw.get("sub"), str) else None,
        vendor_sell=as_int(raw.get("sell")),
        vendor_buy_listed=as_int(raw.get("buy")),
        level=as_int(raw.get("lvl")),
    )


@dataclass
class OverviewItem:
    meta: ItemMeta
    stats: dict[str, int | None]
    extra: dict[str, Any]
    is_commodity: bool
    spark_ask: list | None
    spark_vol: list | None


@dataclass
class Overview:
    house: dict
    t: int | None
    hours: int | None
    fields: list[str]
    items: list[OverviewItem] = field(default_factory=list)
    skipped: int = 0


def _int_list(values: Any) -> list | None:
    if not isinstance(values, list):
        return None
    return [as_int(v) for v in values]


def parse_overview(payload: Any) -> Overview:
    if not isinstance(payload, dict):
        raise IncompleteResponse("overview payload is not an object")
    house = payload.get("house") if isinstance(payload.get("house"), dict) else {}
    t = as_int(payload.get("t"))
    items_raw = payload.get("items")
    if t is None:
        # Documented: t is null with items: [] before the first snapshot.
        return Overview(house=house, t=None, hours=as_int(payload.get("hours")), fields=payload.get("f") or [], items=[])
    fields = payload.get("f")
    field_index(fields)  # validates
    if not isinstance(items_raw, list):
        raise IncompleteResponse("overview 'items' missing")
    out = Overview(house=house, t=t, hours=as_int(payload.get("hours")), fields=list(fields))
    for raw in items_raw:
        meta = parse_item_meta(raw) if isinstance(raw, dict) else None
        if meta is None or not isinstance(raw.get("o"), list):
            out.skipped += 1
            continue
        stats, extra = split_overview_row(fields, raw["o"])
        out.items.append(
            OverviewItem(
                meta=meta,
                stats=stats,
                extra=extra,
                is_commodity=not bool(raw.get("nc")),
                spark_ask=_int_list(raw.get("s")),
                spark_vol=_int_list(raw.get("v")),
            )
        )
    return out


@dataclass
class RecipeRow:
    external_id: int
    name: str
    profession: str
    category: str | None
    product_item_id: int | None
    yield_qty: Decimal
    reagents: list[tuple[int, Decimal]]


@dataclass
class RecipesPayload:
    recipes: list[RecipeRow]
    items: dict[int, ItemMeta]
    vendor: dict[int, int]
    skipped: int = 0


def parse_recipes(payload: Any) -> RecipesPayload:
    if not isinstance(payload, dict) or not isinstance(payload.get("recipes"), list):
        raise IncompleteResponse("recipes payload missing 'recipes'")
    items: dict[int, ItemMeta] = {}
    for raw in (payload.get("items") or {}).values():
        meta = parse_item_meta(raw)
        if meta is not None:
            items[meta.id] = meta
    vendor: dict[int, int] = {}
    for k, v in (payload.get("vendor") or {}).items():
        item_id, price = as_int(k), as_int(v)
        if item_id is not None and price is not None and price >= 0:
            vendor[item_id] = price
    out = RecipesPayload(recipes=[], items=items, vendor=vendor)
    for raw in payload["recipes"]:
        try:
            rid = as_int(raw.get("id"))
            name = raw.get("name")
            prof = raw.get("prof")
            qty = as_decimal(raw.get("qty"))
            reagents_raw = raw.get("r")
            if rid is None or not isinstance(name, str) or not isinstance(prof, str) or not prof.strip():
                raise ValueError("missing id/name/prof")
            if qty is None or qty <= 0:
                qty = Decimal(1)
            if not isinstance(reagents_raw, list):
                raise ValueError("missing reagents")
            merged: dict[int, Decimal] = {}
            for pair in reagents_raw:
                iid, q = as_int(pair[0]), as_decimal(pair[1])
                if iid is None or q is None or q <= 0:
                    raise ValueError("bad reagent")
                merged[iid] = merged.get(iid, Decimal(0)) + q
            out.recipes.append(
                RecipeRow(
                    external_id=rid,
                    name=name.strip(),
                    profession=prof.strip(),
                    category=raw.get("cat") if isinstance(raw.get("cat"), str) else None,
                    product_item_id=as_int(raw.get("item")),  # None for enchants etc. – kept, never discarded
                    yield_qty=qty,
                    reagents=list(merged.items()),
                )
            )
        except (ValueError, TypeError, IndexError, AttributeError):
            out.skipped += 1
    return out


def parse_series(fields: list[str], series: dict) -> list[dict[str, Any]]:
    """Turn {t: [...], stat: [...]} into a list of hourly dicts aligned on t."""
    if not isinstance(series, dict) or not isinstance(series.get("t"), list):
        return []
    times = series["t"]
    rows = []
    for i, t in enumerate(times):
        row: dict[str, Any] = {"t": as_int(t)}
        for name in fields:
            arr = series.get(name)
            row[name] = as_int(arr[i]) if isinstance(arr, list) and i < len(arr) else None
        rows.append(row)
    return rows


def parse_daily(daily: Any) -> list[dict[str, Any]]:
    if not isinstance(daily, dict):
        return []
    fields = daily.get("f")
    rows = daily.get("rows")
    if not isinstance(fields, list) or not isinstance(rows, list):
        return []
    out = []
    for r in rows:
        named = row_by_name(fields, r) or {}
        out.append({k: as_int(v) for k, v in named.items()})
    return out


def parse_trades(trades: Any) -> list[dict[str, Any]]:
    out = []
    for tr in trades or []:
        if isinstance(tr, list) and len(tr) >= 3:
            out.append(
                {
                    "t": as_int(tr[0]),
                    "price": as_int(tr[1]),
                    "units": as_int(tr[2]),
                    "sure": as_int(tr[3]) if len(tr) > 3 else None,
                }
            )
    return out


def parse_book(book: Any) -> list[dict[str, Any]]:
    out = []
    for lvl in book or []:
        if isinstance(lvl, list) and len(lvl) >= 2:
            out.append({"price": as_int(lvl[0]), "units": as_int(lvl[1]), "auctions": as_int(lvl[2]) if len(lvl) > 2 else None})
    return out
