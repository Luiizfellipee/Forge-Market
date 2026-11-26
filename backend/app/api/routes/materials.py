"""Materials catalog, personal inventory, shopping lists and price alerts."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, Conflict, NotFound
from app.models import (
    Favorite,
    FarmActivity,
    FarmActivityItem,
    FarmRoute,
    FarmRouteMaterial,
    InventoryItem,
    Item,
    MarketItemStat,
    MaterialProfile,
    PriceAlert,
    Profession,
    Recipe,
    RecipeIngredient,
    ShoppingList,
    ShoppingListItem,
)
from app.schemas.common import page_of
from app.services import profitability_service
from app.services.catalog_service import next_custom_item_id
from app.services.pricing_context import PricingContext, load_context

router = APIRouter(tags=["materials"])


def _price_block(ctx: PricingContext, item_id: int) -> dict:
    buy = ctx.buy(item_id)
    sell = ctx.material_value(item_id)
    st = ctx.stats.get(item_id)
    info = ctx.items.get(item_id)
    return {
        "ah_ask": st.ask if st else None,
        "ah_median": st.median if st else None,
        "listed": st.listed if st else None,
        "vol24": st.vol24 if st else None,
        "sure24": st.sure24 if st else None,
        "is_commodity": st.is_commodity if st else None,
        "vendor_price": info.vendor_price if info else None,
        "vendor_sell": info.vendor_sell if info else None,
        "manual_price": ctx.manual.get(item_id),
        "effective_buy": buy.unit,
        "effective_buy_source": buy.source,
        "effective_sell_net": int(sell.net_unit) if sell.net_unit is not None else None,
        "effective_sell_channel": sell.channel,
    }


# =================================================================== materials


@router.get("/materials", summary="Materials (recipe reagents + tracked/custom items) with AH, vendor and effective prices")
def list_materials(
    search: str | None = Query(None, max_length=100),
    profession_id: int | None = None,
    scope: Literal["all", "tracked", "inventory", "favorites", "custom"] = "all",
    sort: Literal["name", "ask", "vol24", "recipes"] = "name",
    order: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    ctx_cfg = load_context(db, set())  # cheap: only settings/snapshot
    recipe_count = (
        select(RecipeIngredient.item_id, func.count(func.distinct(RecipeIngredient.recipe_id)).label("n"))
        .join(Recipe, Recipe.id == RecipeIngredient.recipe_id)
        .where(Recipe.is_active.is_(True))
        .group_by(RecipeIngredient.item_id)
        .subquery()
    )
    inv = select(InventoryItem.item_id, func.sum(InventoryItem.quantity).label("qty")).group_by(InventoryItem.item_id).subquery()
    stat = (
        select(MarketItemStat.item_id, MarketItemStat.ask, MarketItemStat.vol24).where(MarketItemStat.snapshot_id == ctx_cfg.snapshot_id).subquery()
        if ctx_cfg.snapshot_id
        else None
    )
    q = (
        select(Item, recipe_count.c.n, inv.c.qty, MaterialProfile, Favorite.id)
        .outerjoin(recipe_count, recipe_count.c.item_id == Item.id)
        .outerjoin(inv, inv.c.item_id == Item.id)
        .outerjoin(MaterialProfile, MaterialProfile.item_id == Item.id)
        .outerjoin(Favorite, Favorite.item_id == Item.id)
    )
    if stat is not None:
        q = q.outerjoin(stat, stat.c.item_id == Item.id)
    if scope == "tracked":
        q = q.where(MaterialProfile.item_id.is_not(None))
    elif scope == "inventory":
        q = q.where(inv.c.qty > 0)
    elif scope == "favorites":
        q = q.where(Favorite.id.is_not(None))
    elif scope == "custom":
        q = q.where(Item.is_custom.is_(True))
    else:
        q = q.where(or_(recipe_count.c.n.is_not(None), MaterialProfile.item_id.is_not(None), Item.is_custom.is_(True), inv.c.qty > 0))
    if search:
        s = search.strip()
        q = q.where(or_(Item.name.ilike(f"%{s}%"), Item.id == int(s)) if s.lstrip("-").isdigit() else Item.name.ilike(f"%{s}%"))
    if profession_id:
        q = q.where(
            Item.id.in_(
                select(RecipeIngredient.item_id).join(Recipe, Recipe.id == RecipeIngredient.recipe_id).where(Recipe.profession_id == profession_id)
            )
        )
    total = db.scalar(select(func.count()).select_from(q.with_only_columns(Item.id).subquery())) or 0
    sort_col = {
        "name": Item.name,
        "recipes": recipe_count.c.n,
        "ask": stat.c.ask if stat is not None else Item.name,
        "vol24": stat.c.vol24 if stat is not None else Item.name,
    }[sort]
    sort_col = sort_col.asc().nulls_last() if order == "asc" else sort_col.desc().nulls_last()
    rows = db.execute(q.order_by(sort_col, Item.id).offset((page - 1) * page_size).limit(page_size)).all()
    ctx = load_context(db, {r[0].id for r in rows})
    items = []
    for it, n, qty, mp, fav in rows:
        items.append(
            {
                "item_id": it.id,
                "name": it.name,
                "icon_url": it.icon_url,
                "quality": it.quality,
                "item_class": it.item_class,
                "item_subclass": it.item_subclass,
                "is_custom": it.is_custom,
                "recipes_using": n or 0,
                "inventory_qty": int(qty or 0),
                "favorite": fav is not None,
                "tracked": mp is not None,
                "origin": mp.origin if mp else None,
                "notes": mp.notes if mp else None,
                "reference_price": mp.reference_price_copper if mp else None,
                "reference_price_label": mp.reference_price_label if mp else None,
                "prices": _price_block(ctx, it.id),
            }
        )
    return {**page_of(items, total, page, page_size), "market_key": ctx.market_key, "buy_strategy": ctx.buy_strategy}


@router.get("/materials/{item_id}", summary="Material detail: prices, recipes using it, farm data and buy-vs-farm")
def material_detail(item_id: int, db: Session = Depends(get_db)) -> dict:
    it = db.get(Item, item_id)
    if it is None:
        raise NotFound("item não encontrado")
    ctx = load_context(db, {item_id})
    mp = db.get(MaterialProfile, item_id)
    profs = {p.id: p.name for p in db.scalars(select(Profession))}
    used = db.execute(
        select(Recipe.id, Recipe.name, Recipe.profession_id, RecipeIngredient.quantity)
        .join(RecipeIngredient, RecipeIngredient.recipe_id == Recipe.id)
        .where(RecipeIngredient.item_id == item_id, Recipe.is_active.is_(True))
        .order_by(Recipe.name)
    ).all()
    routes = db.execute(
        select(FarmRoute.id, FarmRoute.name).join(FarmRouteMaterial, FarmRouteMaterial.route_id == FarmRoute.id).where(FarmRouteMaterial.item_id == item_id)
    ).all()
    # farm yield from recorded activities: units per hour across all sessions that produced this item
    farm_rows = db.execute(
        select(FarmActivity.id, FarmActivity.duration_minutes, FarmActivityItem.quantity)
        .join(FarmActivityItem, FarmActivityItem.activity_id == FarmActivity.id)
        .where(FarmActivityItem.item_id == item_id)
    ).all()
    minutes = sum(r.duration_minutes for r in farm_rows)
    units = sum(r.quantity for r in farm_rows)
    prices = _price_block(ctx, item_id)
    farm = None
    if minutes > 0:
        uph = units / (minutes / 60)
        buy = prices["effective_buy"]
        sell = prices["effective_sell_net"]
        farm = {
            "sessions": len(farm_rows),
            "minutes": minutes,
            "units": units,
            "units_per_hour": round(uph, 2),
            # value of one hour of farming this material at today's prices
            "buy_cost_per_farm_hour": int(uph * buy) if buy is not None else None,
            "sell_value_per_farm_hour": int(uph * sell) if sell is not None else None,
            "note": "Atividades podem render vários materiais; o valor/hora considera só este item.",
        }
    inv_rows = db.scalars(select(InventoryItem).where(InventoryItem.item_id == item_id)).all()
    alerts = db.scalars(select(PriceAlert).where(PriceAlert.item_id == item_id)).all()
    return {
        "item": {"id": it.id, "name": it.name, "icon_url": it.icon_url, "quality": it.quality, "item_class": it.item_class, "item_subclass": it.item_subclass, "is_custom": it.is_custom},
        "prices": prices,
        "profile": {
            "manual_price_copper": mp.manual_price_copper,
            "reference_price_copper": mp.reference_price_copper,
            "reference_price_label": mp.reference_price_label,
            "origin": mp.origin,
            "notes": mp.notes,
            "tracked": mp.tracked,
        }
        if mp
        else None,
        "used_in": [{"recipe_id": r.id, "name": r.name, "profession": profs.get(r.profession_id), "quantity": float(r.quantity)} for r in used],
        "routes": [{"id": r.id, "name": r.name} for r in routes],
        "farm": farm,
        "inventory": [{"id": i.id, "character": i.character, "quantity": i.quantity, "acquisition_cost_copper": i.acquisition_cost_copper} for i in inv_rows],
        "alerts": [alert_dict(a) for a in alerts],
    }


class MaterialIn(BaseModel):
    item_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255, description="Para itens customizados (sem item_id)")
    item_class: str | None = Field(default=None, max_length=64)
    manual_price_copper: int | None = Field(default=None, ge=0)
    origin: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=5000)
    tracked: bool = True


class MaterialPatch(BaseModel):
    manual_price_copper: int | None = Field(default=None, ge=0)
    origin: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=5000)
    tracked: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)


@router.post("/materials", status_code=201, summary="Track a material (existing item) or create a custom one")
def create_material(body: MaterialIn, db: Session = Depends(get_db)) -> dict:
    if body.item_id is None and not body.name:
        raise AppError("informe item_id ou name", 422, "validation_error")
    if body.item_id is not None:
        it = db.get(Item, body.item_id)
        if it is None:
            raise NotFound("item não encontrado")
    else:
        dup = db.scalar(select(Item).where(func.lower(Item.name) == body.name.strip().lower()))
        if dup is not None:
            raise Conflict(f"já existe um item chamado '{dup.name}' (id {dup.id}); use item_id")
        it = Item(id=next_custom_item_id(db), name=body.name.strip(), item_class=body.item_class or "Custom", is_custom=True)
        db.add(it)
        db.flush()
    mp = db.get(MaterialProfile, it.id)
    if mp is None:
        mp = MaterialProfile(item_id=it.id)
        db.add(mp)
    mp.manual_price_copper = body.manual_price_copper
    mp.origin = body.origin
    mp.notes = body.notes
    mp.tracked = body.tracked
    db.flush()
    if body.manual_price_copper is not None:
        profitability_service.recompute(db)
    db.commit()
    return material_detail(it.id, db)


@router.put("/materials/{item_id}", summary="Update manual price, origin, notes")
def update_material(item_id: int, body: MaterialPatch, db: Session = Depends(get_db)) -> dict:
    it = db.get(Item, item_id)
    if it is None:
        raise NotFound("item não encontrado")
    mp = db.get(MaterialProfile, item_id)
    if mp is None:
        mp = MaterialProfile(item_id=item_id)
        db.add(mp)
    data = body.model_dump(exclude_unset=True)
    price_changed = "manual_price_copper" in data and data["manual_price_copper"] != mp.manual_price_copper
    if "name" in data:
        if not it.is_custom:
            raise AppError("só é possível renomear itens customizados", 422, "validation_error")
        it.name = data.pop("name")
    for k, v in data.items():
        if k == "tracked" and v is None:
            continue
        setattr(mp, k, v)
    db.flush()
    if price_changed:
        profitability_service.recompute(db)
    db.commit()
    return material_detail(item_id, db)


@router.delete("/materials/{item_id}", status_code=204, response_model=None, summary="Stop tracking (custom items are deleted if unused)")
def delete_material(item_id: int, db: Session = Depends(get_db)) -> None:
    it = db.get(Item, item_id)
    if it is None:
        raise NotFound("item não encontrado")
    mp = db.get(MaterialProfile, item_id)
    had_price = mp is not None and mp.manual_price_copper is not None
    if mp is not None:
        db.delete(mp)
    if it.is_custom:
        in_recipes = db.scalar(select(func.count()).select_from(RecipeIngredient).where(RecipeIngredient.item_id == item_id))
        in_products = db.scalar(select(func.count()).select_from(Recipe).where(Recipe.product_item_id == item_id))
        if in_recipes or in_products:
            raise Conflict("item customizado usado em receitas; remova-o das receitas antes")
        db.delete(it)
    db.flush()
    if had_price:
        profitability_service.recompute(db)
    db.commit()


@router.get("/items/search", summary="Quick item search (autocomplete)")
def search_items(q: str = Query(..., min_length=1, max_length=100), limit: int = Query(15, ge=1, le=50), db: Session = Depends(get_db)) -> dict:
    s = q.strip()
    cond = or_(Item.name.ilike(f"%{s}%"), Item.id == int(s)) if s.lstrip("-").isdigit() else Item.name.ilike(f"%{s}%")
    rows = db.scalars(select(Item).where(cond).order_by(func.length(Item.name), Item.name).limit(limit)).all()
    return {"items": [{"id": i.id, "name": i.name, "icon_url": i.icon_url, "quality": i.quality, "is_custom": i.is_custom} for i in rows]}


# =================================================================== inventory


class InventoryIn(BaseModel):
    item_id: int
    character: str = Field(default="Principal", min_length=1, max_length=64)
    quantity: int = Field(ge=0, le=10_000_000)
    acquisition_cost_copper: int | None = Field(default=None, ge=0, description="Custo médio histórico por unidade")
    notes: str | None = Field(default=None, max_length=2000)
    mode: Literal["set", "add"] = "set"


class InventoryPatch(BaseModel):
    quantity: int | None = Field(default=None, ge=0, le=10_000_000)
    acquisition_cost_copper: int | None = Field(default=None, ge=0)
    character: str | None = Field(default=None, min_length=1, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)


def inventory_dict(i: InventoryItem, ctx: PricingContext) -> dict:
    p = _price_block(ctx, i.item_id)
    return {
        "id": i.id,
        "item_id": i.item_id,
        "name": i.item.name,
        "icon_url": i.item.icon_url,
        "quality": i.item.quality,
        "character": i.character,
        "quantity": i.quantity,
        "acquisition_cost_copper": i.acquisition_cost_copper,
        "notes": i.notes,
        "historical_value": i.acquisition_cost_copper * i.quantity if i.acquisition_cost_copper is not None else None,
        "replacement_value": p["effective_buy"] * i.quantity if p["effective_buy"] is not None else None,
        "market_value": p["effective_sell_net"] * i.quantity if p["effective_sell_net"] is not None else None,
        "prices": p,
        "updated_at": i.updated_at.isoformat() if i.updated_at else None,
    }


@router.get("/inventory", summary="Personal inventory with historical, replacement and market values")
def list_inventory(character: str | None = None, search: str | None = None, db: Session = Depends(get_db)) -> dict:
    q = select(InventoryItem).join(Item, Item.id == InventoryItem.item_id)
    if character:
        q = q.where(InventoryItem.character == character)
    if search:
        q = q.where(Item.name.ilike(f"%{search.strip()}%"))
    rows = db.scalars(q.order_by(InventoryItem.character, Item.name)).all()
    ctx = load_context(db, {r.item_id for r in rows})
    items = [inventory_dict(r, ctx) for r in rows]
    totals = {
        k: (sum(i[k] for i in items if i[k] is not None), sum(1 for i in items if i[k] is None))
        for k in ("historical_value", "replacement_value", "market_value")
    }
    characters = sorted({r for (r,) in db.execute(select(InventoryItem.character).distinct())})
    return {
        "items": items,
        "totals": {k: {"value": v, "unknown_rows": n} for k, (v, n) in totals.items()},
        "characters": characters,
    }


@router.post("/inventory", status_code=201, summary="Add/set inventory for an item and character (upsert)")
def upsert_inventory(body: InventoryIn, db: Session = Depends(get_db)) -> dict:
    if db.get(Item, body.item_id) is None:
        raise NotFound("item não encontrado")
    row = db.scalar(select(InventoryItem).where(InventoryItem.item_id == body.item_id, InventoryItem.character == body.character))
    if row is None:
        row = InventoryItem(item_id=body.item_id, character=body.character, quantity=0)
        db.add(row)
    if body.mode == "add":
        # weighted average cost when adding units with a known cost
        if body.acquisition_cost_copper is not None:
            if row.acquisition_cost_copper is not None and row.quantity > 0:
                total = row.acquisition_cost_copper * row.quantity + body.acquisition_cost_copper * body.quantity
                denom = row.quantity + body.quantity
                row.acquisition_cost_copper = int(round(total / denom)) if denom else body.acquisition_cost_copper
            else:
                row.acquisition_cost_copper = body.acquisition_cost_copper
        row.quantity = (row.quantity or 0) + body.quantity
    else:
        row.quantity = body.quantity
        row.acquisition_cost_copper = body.acquisition_cost_copper
    if body.notes is not None:
        row.notes = body.notes
    db.commit()
    return inventory_dict(row, load_context(db, {row.item_id}))


@router.put("/inventory/{inventory_id}", summary="Update an inventory row")
def update_inventory(inventory_id: int, body: InventoryPatch, db: Session = Depends(get_db)) -> dict:
    row = db.get(InventoryItem, inventory_id)
    if row is None:
        raise NotFound("registro de inventário não encontrado")
    for k, v in body.model_dump(exclude_unset=True).items():
        if k in ("quantity", "character") and v is None:
            continue
        setattr(row, k, v)
    db.commit()
    return inventory_dict(row, load_context(db, {row.item_id}))


@router.delete("/inventory/{inventory_id}", status_code=204, response_model=None, summary="Delete an inventory row")
def delete_inventory(inventory_id: int, db: Session = Depends(get_db)) -> None:
    row = db.get(InventoryItem, inventory_id)
    if row is None:
        raise NotFound("registro de inventário não encontrado")
    db.delete(row)
    db.commit()


# =================================================================== shopping lists


class ShoppingListIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    notes: str | None = Field(default=None, max_length=2000)
    is_archived: bool = False


class ShoppingItemIn(BaseModel):
    item_id: int
    quantity: int = Field(gt=0, le=10_000_000)
    max_price_copper: int | None = Field(default=None, ge=0)
    purchased: bool = False
    notes: str | None = Field(default=None, max_length=1000)
    mode: Literal["set", "add"] = "add"


class ShoppingItemPatch(BaseModel):
    quantity: int | None = Field(default=None, gt=0, le=10_000_000)
    max_price_copper: int | None = Field(default=None, ge=0)
    purchased: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)


class FromRecipeIn(BaseModel):
    recipe_id: int
    quantity: Decimal = Field(gt=0, le=100000)
    list_id: int | None = None
    subtract_inventory: bool = True


def shopping_dict(sl: ShoppingList, db: Session) -> dict:
    ctx = load_context(db, {i.item_id for i in sl.items})
    items = []
    total = 0
    unknown = 0
    for i in sl.items:
        buy = ctx.buy(i.item_id)
        line = buy.unit * i.quantity if buy.unit is not None else None
        if not i.purchased:
            if line is None:
                unknown += 1
            else:
                total += line
        items.append(
            {
                "id": i.id,
                "item_id": i.item_id,
                "name": i.item.name,
                "icon_url": i.item.icon_url,
                "quality": i.item.quality,
                "quantity": i.quantity,
                "max_price_copper": i.max_price_copper,
                "purchased": i.purchased,
                "notes": i.notes,
                "unit_price": buy.unit,
                "price_source": buy.source,
                "line_cost": line,
                "above_max": buy.unit is not None and i.max_price_copper is not None and buy.unit > i.max_price_copper,
                "listed": ctx.stats[i.item_id].listed if i.item_id in ctx.stats else None,
            }
        )
    return {
        "id": sl.id,
        "name": sl.name,
        "notes": sl.notes,
        "is_archived": sl.is_archived,
        "items": items,
        "estimated_cost": total,
        "unpriced_items": unknown,
        "updated_at": sl.updated_at.isoformat() if sl.updated_at else None,
    }


def _get_list(db: Session, list_id: int) -> ShoppingList:
    sl = db.get(ShoppingList, list_id)
    if sl is None:
        raise NotFound("lista não encontrada")
    return sl


@router.get("/shopping-lists", summary="Shopping lists with estimated cost at current prices")
def list_shopping(include_archived: bool = False, db: Session = Depends(get_db)) -> dict:
    q = select(ShoppingList)
    if not include_archived:
        q = q.where(ShoppingList.is_archived.is_(False))
    return {"lists": [shopping_dict(sl, db) for sl in db.scalars(q.order_by(ShoppingList.updated_at.desc()))]}


@router.post("/shopping-lists", status_code=201, summary="Create a shopping list")
def create_shopping(body: ShoppingListIn, db: Session = Depends(get_db)) -> dict:
    sl = ShoppingList(**body.model_dump())
    db.add(sl)
    db.commit()
    return shopping_dict(sl, db)


@router.put("/shopping-lists/{list_id}", summary="Rename/archive a shopping list")
def update_shopping(list_id: int, body: ShoppingListIn, db: Session = Depends(get_db)) -> dict:
    sl = _get_list(db, list_id)
    for k, v in body.model_dump().items():
        setattr(sl, k, v)
    db.commit()
    return shopping_dict(sl, db)


@router.delete("/shopping-lists/{list_id}", status_code=204, response_model=None, summary="Delete a shopping list")
def delete_shopping(list_id: int, db: Session = Depends(get_db)) -> None:
    db.delete(_get_list(db, list_id))
    db.commit()


def _add_to_list(db: Session, sl: ShoppingList, item_id: int, qty: int, mode: str = "add", **extra) -> None:
    row = next((i for i in sl.items if i.item_id == item_id), None)
    if row is None:
        sl.items.append(ShoppingListItem(item_id=item_id, quantity=qty, **extra))
    else:
        row.quantity = row.quantity + qty if mode == "add" else qty
        for k, v in extra.items():
            setattr(row, k, v)


@router.post("/shopping-lists/{list_id}/items", status_code=201, summary="Add an item to a list")
def add_shopping_item(list_id: int, body: ShoppingItemIn, db: Session = Depends(get_db)) -> dict:
    sl = _get_list(db, list_id)
    if db.get(Item, body.item_id) is None:
        raise NotFound("item não encontrado")
    _add_to_list(db, sl, body.item_id, body.quantity, body.mode, max_price_copper=body.max_price_copper, purchased=body.purchased, notes=body.notes)
    sl.updated_at = func.now()
    db.commit()
    db.refresh(sl)
    return shopping_dict(sl, db)


@router.put("/shopping-lists/{list_id}/items/{row_id}", summary="Update a list row (quantity, purchased, max price)")
def update_shopping_item(list_id: int, row_id: int, body: ShoppingItemPatch, db: Session = Depends(get_db)) -> dict:
    sl = _get_list(db, list_id)
    row = next((i for i in sl.items if i.id == row_id), None)
    if row is None:
        raise NotFound("item da lista não encontrado")
    for k, v in body.model_dump(exclude_unset=True).items():
        if k in ("quantity", "purchased") and v is None:
            continue
        setattr(row, k, v)
    db.commit()
    return shopping_dict(sl, db)


@router.delete("/shopping-lists/{list_id}/items/{row_id}", status_code=204, response_model=None, summary="Remove a list row")
def delete_shopping_item(list_id: int, row_id: int, db: Session = Depends(get_db)) -> None:
    sl = _get_list(db, list_id)
    row = next((i for i in sl.items if i.id == row_id), None)
    if row is None:
        raise NotFound("item da lista não encontrado")
    sl.items.remove(row)
    db.commit()


@router.post("/shopping-lists/from-recipe", status_code=201, summary="Add the reagents for N crafted items to a list")
def shopping_from_recipe(body: FromRecipeIn, db: Session = Depends(get_db)) -> dict:
    r = db.get(Recipe, body.recipe_id)
    if r is None:
        raise NotFound("receita não encontrada")
    crafts = max(1, math.ceil(body.quantity / Decimal(r.yield_qty)))
    if body.list_id:
        sl = _get_list(db, body.list_id)
    else:
        sl = ShoppingList(name=f"{r.name} ×{body.quantity.normalize()}")
        db.add(sl)
        db.flush()
    owned = {}
    if body.subtract_inventory:
        owned = dict(
            db.execute(
                select(InventoryItem.item_id, func.sum(InventoryItem.quantity))
                .where(InventoryItem.item_id.in_([i.item_id for i in r.ingredients]))
                .group_by(InventoryItem.item_id)
            ).all()
        )
    added = 0
    for ing in r.ingredients:
        need = math.ceil(Decimal(ing.quantity) * crafts) - int(owned.get(ing.item_id, 0) or 0)
        if need > 0:
            _add_to_list(db, sl, ing.item_id, need)
            added += 1
    db.commit()
    db.refresh(sl)
    return {**shopping_dict(sl, db), "crafts": crafts, "added_items": added}


# =================================================================== alerts


class AlertIn(BaseModel):
    item_id: int
    condition: Literal["below", "above"]
    price_field: Literal["ask", "median"] = "ask"
    threshold_copper: int = Field(ge=0)
    is_active: bool = True


def alert_dict(a: PriceAlert) -> dict:
    return {
        "id": a.id,
        "item_id": a.item_id,
        "name": a.item.name,
        "icon_url": a.item.icon_url,
        "condition": a.condition,
        "price_field": a.price_field,
        "threshold_copper": a.threshold_copper,
        "is_active": a.is_active,
        "triggered": a.triggered,
        "last_value_copper": a.last_value_copper,
        "last_triggered_at": a.last_triggered_at.isoformat() if a.last_triggered_at else None,
    }


@router.get("/alerts", summary="Price alerts")
def list_alerts(db: Session = Depends(get_db)) -> dict:
    return {"alerts": [alert_dict(a) for a in db.scalars(select(PriceAlert).order_by(PriceAlert.triggered.desc(), PriceAlert.id))]}


def _evaluate_now(db: Session, a: PriceAlert) -> None:
    ctx = load_context(db, {a.item_id})
    st = ctx.stats.get(a.item_id)
    value = getattr(st, a.price_field) if st else None
    a.last_value_copper = value
    a.triggered = value is not None and (value <= a.threshold_copper if a.condition == "below" else value >= a.threshold_copper)


@router.post("/alerts", status_code=201, summary="Create a price alert (evaluated on every new snapshot)")
def create_alert(body: AlertIn, db: Session = Depends(get_db)) -> dict:
    if db.get(Item, body.item_id) is None:
        raise NotFound("item não encontrado")
    a = PriceAlert(**body.model_dump())
    db.add(a)
    db.flush()
    _evaluate_now(db, a)
    db.commit()
    return alert_dict(a)


@router.put("/alerts/{alert_id}", summary="Update a price alert")
def update_alert(alert_id: int, body: AlertIn, db: Session = Depends(get_db)) -> dict:
    a = db.get(PriceAlert, alert_id)
    if a is None:
        raise NotFound("alerta não encontrado")
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    _evaluate_now(db, a)
    db.commit()
    return alert_dict(a)


@router.delete("/alerts/{alert_id}", status_code=204, response_model=None, summary="Delete a price alert")
def delete_alert(alert_id: int, db: Session = Depends(get_db)) -> None:
    a = db.get(PriceAlert, alert_id)
    if a is None:
        raise NotFound("alerta não encontrado")
    db.delete(a)
    db.commit()
