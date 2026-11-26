"""Item catalog upserts and recipe import from /api/recipes (idempotent)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.integrations.tkgg.parse import ItemMeta, RecipesPayload
from app.models import Item, Profession, Recipe, RecipeIngredient, SyncLog


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "profession"


def upsert_items(session: Session, metas: list[ItemMeta], vendor: dict[int, int] | None = None) -> int:
    """Insert or refresh items. Never overwrites a known value with null, never touches custom items."""
    if not metas:
        return 0
    count = 0
    for start in range(0, len(metas), 1000):
        chunk = metas[start : start + 1000]
        rows = []
        for m in chunk:
            row = {
                "id": m.id,
                "name": m.name or f"Item {m.id}",
                "quality": m.quality,
                "icon_url": m.icon_url,
                "item_class": m.item_class,
                "item_subclass": m.item_subclass,
                "level": m.level,
                "vendor_sell": m.vendor_sell,
                "vendor_buy_listed": m.vendor_buy_listed,
                "is_custom": False,
            }
            if vendor is not None:
                row["vendor_price"] = vendor.get(m.id)
            rows.append(row)
        stmt = pg_insert(Item).values(rows)
        ex = stmt.excluded
        set_ = {
            "name": ex.name,
            "quality": _coalesce(ex.quality, Item.quality),
            "icon_url": _coalesce(ex.icon_url, Item.icon_url),
            "item_class": _coalesce(ex.item_class, Item.item_class),
            "item_subclass": _coalesce(ex.item_subclass, Item.item_subclass),
            "level": _coalesce(ex.level, Item.level),
            "vendor_sell": _coalesce(ex.vendor_sell, Item.vendor_sell),
            "vendor_buy_listed": _coalesce(ex.vendor_buy_listed, Item.vendor_buy_listed),
            "updated_at": datetime.now(timezone.utc),
        }
        if vendor is not None:
            # the vendor map is authoritative for "sold by a vendor"; absence means not sold
            set_["vendor_price"] = ex.vendor_price
        stmt = stmt.on_conflict_do_update(index_elements=[Item.id], set_=set_, where=Item.is_custom.is_(False))
        session.execute(stmt)
        count += len(chunk)
    return count


def _coalesce(new, old):
    from sqlalchemy import func

    return func.coalesce(new, old)


def last_success(session: Session, kind: str, market_key: str | None = None) -> SyncLog | None:
    q = select(SyncLog).where(SyncLog.kind == kind, SyncLog.status == "success")
    if market_key is not None:
        q = q.where(SyncLog.market_key == market_key)
    return session.scalar(q.order_by(SyncLog.started_at.desc()).limit(1))


def recipes_due(session: Session, refresh_days: int) -> bool:
    has_recipes = session.scalar(select(Recipe.id).where(Recipe.source == "api").limit(1)) is not None
    if not has_recipes:
        return True
    last = last_success(session, "recipes")
    if last is None:
        return True
    return last.started_at < datetime.now(timezone.utc) - timedelta(days=refresh_days)


def import_recipes(session: Session, payload: RecipesPayload) -> dict[str, int]:
    """Idempotent import. Recipes are matched by Blizzard recipe id (external_id)."""
    # 1. items (products + reagents) with vendor prices
    metas = list(payload.items.values())
    known_ids = {m.id for m in metas}
    # reagents/products referenced but missing from the items map get a placeholder name
    for r in payload.recipes:
        ids = [iid for iid, _ in r.reagents] + ([r.product_item_id] if r.product_item_id else [])
        for iid in ids:
            if iid not in known_ids:
                metas.append(ItemMeta(iid, None, None, None, None, None, None, None, None))
                known_ids.add(iid)
    upsert_items(session, metas, vendor=payload.vendor)

    # 2. professions (dynamic – whatever the source contains)
    prof_ids: dict[str, int] = {p.name: p.id for p in session.scalars(select(Profession))}
    for name in sorted({r.profession for r in payload.recipes}):
        if name not in prof_ids:
            prof = Profession(name=name, slug=_unique_slug(session, slugify(name)))
            session.add(prof)
            session.flush()
            prof_ids[name] = prof.id

    # 3. recipes + ingredients
    existing: dict[int, Recipe] = {
        r.external_id: r for r in session.scalars(select(Recipe).where(Recipe.external_id.is_not(None)))
    }
    created = updated = unchanged = 0
    seen: set[int] = set()
    for row in payload.recipes:
        seen.add(row.external_id)
        rec = existing.get(row.external_id)
        new_ings = sorted((iid, Decimal(q)) for iid, q in row.reagents)
        if rec is None:
            rec = Recipe(
                external_id=row.external_id,
                name=row.name,
                profession_id=prof_ids[row.profession],
                category=row.category,
                product_item_id=row.product_item_id,
                yield_qty=row.yield_qty,
                source="api",
                is_active=True,
            )
            rec.ingredients = [RecipeIngredient(item_id=iid, quantity=q) for iid, q in new_ings]
            session.add(rec)
            created += 1
            continue
        old_ings = sorted((i.item_id, Decimal(i.quantity)) for i in rec.ingredients)
        changed = (
            rec.name != row.name
            or rec.profession_id != prof_ids[row.profession]
            or rec.category != row.category
            or rec.product_item_id != row.product_item_id
            or Decimal(rec.yield_qty) != row.yield_qty
            or not rec.is_active
            or old_ings != new_ings
        )
        if not changed:
            unchanged += 1
            continue
        rec.name = row.name
        rec.profession_id = prof_ids[row.profession]
        rec.category = row.category
        rec.product_item_id = row.product_item_id
        rec.yield_qty = row.yield_qty
        rec.is_active = True
        if old_ings != new_ings:
            rec.ingredients.clear()
            session.flush()
            rec.ingredients.extend(RecipeIngredient(item_id=iid, quantity=q) for iid, q in new_ings)
        updated += 1

    # recipes that vanished from the source are deactivated, never deleted (favorites/goals may reference them)
    deactivated = 0
    gone = [eid for eid in existing if eid not in seen and existing[eid].source == "api" and existing[eid].is_active]
    if gone:
        session.execute(update(Recipe).where(Recipe.external_id.in_(gone)).values(is_active=False))
        deactivated = len(gone)
    session.flush()
    return {
        "created": created,
        "updated": updated,
        "unchanged": unchanged,
        "deactivated": deactivated,
        "skipped": payload.skipped,
        "professions": len(prof_ids),
        "items": len(metas),
    }


def _unique_slug(session: Session, base: str) -> str:
    slug, n = base, 2
    while session.scalar(select(Profession.id).where(Profession.slug == slug)) is not None:
        slug = f"{base}-{n}"
        n += 1
    return slug


def next_custom_item_id(session: Session) -> int:
    from sqlalchemy import func

    lowest = session.scalar(select(func.min(Item.id)).where(Item.id < 0))
    return (lowest or 0) - 1
