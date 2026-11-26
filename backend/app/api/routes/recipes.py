"""Professions and recipes (API-imported + manual), with computed profitability."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, Conflict, NotFound
from app.models import Cooldown, Favorite, Item, Profession, Recipe, RecipeIngredient, RecipeProfit
from app.schemas.common import page_of
from app.services import profitability_service, settings_service
from app.services.catalog_service import slugify
from app.services.pricing_context import load_context

router = APIRouter(tags=["professions-recipes"])


def _profit_join(market_key: str):
    return and_(RecipeProfit.recipe_id == Recipe.id, RecipeProfit.market_key == market_key)


def profit_dict(p: RecipeProfit | None) -> dict | None:
    if p is None:
        return None
    return {
        "cost_craft": p.cost_copper,
        "cost_unit": p.cost_unit,
        "cost_complete": p.cost_complete,
        "missing_prices": p.missing_prices,
        "sell_price_unit": p.sell_price_unit,
        "net_revenue_unit": p.net_revenue_unit,
        "sell_channel": p.sell_channel,
        "profit_unit": p.profit_unit,
        "margin_pct": float(p.margin_pct) if p.margin_pct is not None else None,
        "roi_pct": float(p.roi_pct) if p.roi_pct is not None else None,
        "vol24": p.vol24,
        "sure24": p.sure24,
        "listed": p.listed,
        "depth5": p.depth5,
        "last_sold_t": p.last_sold_t,
        "is_commodity": p.is_commodity,
        "liquidity": p.liquidity,
        "max_daily_units": float(p.max_daily_units) if p.max_daily_units is not None else None,
        "opportunity": p.opportunity,
        "computed_at": p.computed_at.isoformat() if p.computed_at else None,
    }


def recipe_row(r: Recipe, p: RecipeProfit | None, fav: bool) -> dict:
    return {
        "id": r.id,
        "external_id": r.external_id,
        "name": r.name,
        "profession": {"id": r.profession.id, "name": r.profession.name},
        "category": r.category,
        "product": {"id": r.product.id, "name": r.product.name, "icon_url": r.product.icon_url, "quality": r.product.quality}
        if r.product
        else None,
        "yield_qty": float(r.yield_qty),
        "source": r.source,
        "is_active": r.is_active,
        "cooldown_id": r.cooldown_id,
        "cooldown_minutes": r.cooldown_minutes,
        "ingredient_count": len(r.ingredients),
        "favorite": fav,
        "profit": profit_dict(p),
    }


# ------------------------------------------------------------------ professions


@router.get("/professions", summary="Professions found in the recipe source, with profitability stats")
def list_professions(db: Session = Depends(get_db)) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    min_margin = float(settings_service.get(db, "pricing.min_margin_pct"))
    rows = db.execute(
        select(
            Profession.id,
            Profession.name,
            Profession.slug,
            func.count(Recipe.id).label("recipes"),
            func.count(case((and_(RecipeProfit.cost_complete, RecipeProfit.profit_unit > 0), 1))).label("profitable"),
            func.count(case((and_(RecipeProfit.cost_complete, RecipeProfit.profit_unit <= 0), 1))).label("losing"),
            func.count(case((RecipeProfit.margin_pct >= min_margin, 1))).label("above_min_margin"),
            func.avg(case((RecipeProfit.cost_complete, RecipeProfit.margin_pct))).label("avg_margin"),
            func.count(func.distinct(Recipe.category)).label("categories"),
        )
        .join(Recipe, and_(Recipe.profession_id == Profession.id, Recipe.is_active.is_(True)), isouter=True)
        .join(RecipeProfit, _profit_join(cfg.market_key), isouter=True)
        .group_by(Profession.id)
        .order_by(func.count(Recipe.id).desc())
    ).all()
    out = []
    for r in rows:
        top = db.execute(
            select(Recipe.id, Recipe.name, RecipeProfit.profit_unit, RecipeProfit.margin_pct, Item.icon_url)
            .join(RecipeProfit, _profit_join(cfg.market_key))
            .outerjoin(Item, Item.id == Recipe.product_item_id)
            .where(Recipe.profession_id == r.id, Recipe.is_active.is_(True), RecipeProfit.cost_complete, RecipeProfit.profit_unit > 0)
            .order_by(RecipeProfit.opportunity.desc().nulls_last())
            .limit(3)
        ).all()
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "slug": r.slug,
                "recipes": r.recipes,
                "profitable": r.profitable,
                "losing": r.losing,
                "above_min_margin": r.above_min_margin,
                "avg_margin_pct": round(float(r.avg_margin), 2) if r.avg_margin is not None else None,
                "categories": r.categories,
                "top": [
                    {"recipe_id": t.id, "name": t.name, "profit_unit": t.profit_unit, "margin_pct": float(t.margin_pct) if t.margin_pct is not None else None, "icon_url": t.icon_url}
                    for t in top
                ],
            }
        )
    return {"professions": out, "market_key": cfg.market_key}


@router.get("/professions/{profession_id}", summary="Profession detail with categories")
def profession_detail(profession_id: int, db: Session = Depends(get_db)) -> dict:
    prof = db.get(Profession, profession_id)
    if prof is None:
        raise NotFound("profissão não encontrada")
    cfg = settings_service.ensure_market_configuration(db)
    cats = db.execute(
        select(
            Recipe.category,
            func.count(Recipe.id),
            func.count(case((and_(RecipeProfit.cost_complete, RecipeProfit.profit_unit > 0), 1))),
            func.avg(case((RecipeProfit.cost_complete, RecipeProfit.margin_pct))),
        )
        .join(RecipeProfit, _profit_join(cfg.market_key), isouter=True)
        .where(Recipe.profession_id == profession_id, Recipe.is_active.is_(True))
        .group_by(Recipe.category)
        .order_by(func.count(Recipe.id).desc())
    ).all()
    return {
        "id": prof.id,
        "name": prof.name,
        "categories": [
            {"name": c or "—", "recipes": n, "profitable": pft, "avg_margin_pct": round(float(avg), 2) if avg is not None else None}
            for c, n, pft, avg in cats
        ],
    }


@router.get("/professions/{profession_id}/recipes", summary="Recipes of one profession")
def profession_recipes(profession_id: int, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)) -> dict:
    return list_recipes(profession_id=profession_id, page=page, page_size=page_size, db=db)


# ------------------------------------------------------------------ recipes

RECIPE_SORTS = {
    "name": Recipe.name,
    "profit": RecipeProfit.profit_unit,
    "margin": RecipeProfit.margin_pct,
    "roi": RecipeProfit.roi_pct,
    "cost": RecipeProfit.cost_unit,
    "price": RecipeProfit.sell_price_unit,
    "liquidity": RecipeProfit.liquidity,
    "volume": RecipeProfit.vol24,
    "opportunity": RecipeProfit.opportunity,
}


@router.get("/recipes", summary="Search recipes with profitability (server-side filters and pagination)")
def list_recipes(
    search: str | None = Query(None, max_length=100),
    profession_id: int | None = None,
    category: str | None = None,
    favorites: bool = False,
    status: Literal["all", "profitable", "losing", "incomplete", "no_product"] = "all",
    source: Literal["all", "api", "manual"] = "all",
    include_inactive: bool = False,
    sort: Literal[tuple(RECIPE_SORTS.keys())] = "name",  # type: ignore[valid-type]
    order: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    q = (
        select(Recipe, RecipeProfit, Favorite.id.label("fav"))
        .outerjoin(RecipeProfit, _profit_join(cfg.market_key))
        .outerjoin(Favorite, Favorite.recipe_id == Recipe.id)
    )
    if not include_inactive:
        q = q.where(Recipe.is_active.is_(True))
    if search:
        s = search.strip()
        product_match = select(Item.id).where(Item.name.ilike(f"%{s}%"))
        q = q.where(or_(Recipe.name.ilike(f"%{s}%"), Recipe.product_item_id.in_(product_match)))
    if profession_id:
        q = q.where(Recipe.profession_id == profession_id)
    if category:
        q = q.where(Recipe.category == category)
    if favorites:
        q = q.where(Favorite.id.is_not(None))
    if source != "all":
        q = q.where(Recipe.source == source)
    if status == "profitable":
        q = q.where(RecipeProfit.cost_complete, RecipeProfit.profit_unit > 0)
    elif status == "losing":
        q = q.where(RecipeProfit.cost_complete, RecipeProfit.profit_unit <= 0)
    elif status == "incomplete":
        q = q.where(or_(RecipeProfit.recipe_id.is_(None), RecipeProfit.profit_unit.is_(None)))
    elif status == "no_product":
        q = q.where(Recipe.product_item_id.is_(None))
    total = db.scalar(select(func.count()).select_from(q.with_only_columns(Recipe.id).subquery())) or 0
    col = RECIPE_SORTS[sort]
    col = col.asc().nulls_last() if order == "asc" else col.desc().nulls_last()
    rows = db.execute(q.order_by(col, Recipe.id).offset((page - 1) * page_size).limit(page_size)).unique().all()
    items = [recipe_row(r, p, fav is not None) for r, p, fav in rows]
    return {**page_of(items, total, page, page_size), "market_key": cfg.market_key}


@router.get("/recipes/categories", summary="Distinct recipe categories (optionally per profession)")
def recipe_categories(profession_id: int | None = None, db: Session = Depends(get_db)) -> dict:
    q = select(Recipe.category, func.count()).where(Recipe.is_active.is_(True), Recipe.category.is_not(None))
    if profession_id:
        q = q.where(Recipe.profession_id == profession_id)
    rows = db.execute(q.group_by(Recipe.category).order_by(Recipe.category)).all()
    return {"categories": [{"name": c, "count": n} for c, n in rows]}


@router.get("/recipes/{recipe_id}", summary="Recipe detail with priced ingredients")
def recipe_detail(recipe_id: int, db: Session = Depends(get_db)) -> dict:
    r = db.get(Recipe, recipe_id)
    if r is None:
        raise NotFound("receita não encontrada")
    ids = {i.item_id for i in r.ingredients} | ({r.product_item_id} if r.product_item_id else set())
    ctx = load_context(db, ids)
    p = db.get(RecipeProfit, (ctx.market_key, r.id))
    fav = db.scalar(select(Favorite.id).where(Favorite.recipe_id == r.id))
    cd = db.get(Cooldown, r.cooldown_id) if r.cooldown_id else None
    ings = []
    for i in r.ingredients:
        q = ctx.buy(i.item_id)
        st = ctx.stats.get(i.item_id)
        ings.append(
            {
                "item_id": i.item_id,
                "name": i.item.name,
                "icon_url": i.item.icon_url,
                "quality": i.item.quality,
                "quantity": float(i.quantity),
                "unit_price": q.unit,
                "price_source": q.source,
                "ah_price": q.ah_unit,
                "vendor_price": q.vendor_unit,
                "line_cost": int(Decimal(i.quantity) * q.unit) if q.unit is not None else None,
                "listed": st.listed if st else None,
            }
        )
    return {
        **recipe_row(r, p, fav is not None),
        "notes": r.notes,
        "ingredients": ings,
        "cooldown": {"id": cd.id, "name": cd.name, "duration_minutes": cd.duration_minutes} if cd else None,
        "pricing": {"buy_strategy": ctx.buy_strategy, "sell_strategy": ctx.sell_strategy, "fee_pct": float(ctx.fee_pct)},
    }


class IngredientIn(BaseModel):
    item_id: int
    quantity: Decimal = Field(gt=0, le=100000)


class RecipeIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    profession: str = Field(min_length=1, max_length=64)
    category: str | None = Field(default=None, max_length=128)
    product_item_id: int | None = None
    yield_qty: Decimal = Field(default=Decimal(1), gt=0, le=100000)
    ingredients: list[IngredientIn] = Field(min_length=1, max_length=50)
    cooldown_id: int | None = None
    cooldown_minutes: int | None = Field(default=None, gt=0, le=60 * 24 * 60)
    notes: str | None = Field(default=None, max_length=5000)

    @field_validator("ingredients")
    @classmethod
    def unique_items(cls, v: list[IngredientIn]) -> list[IngredientIn]:
        if len({i.item_id for i in v}) != len(v):
            raise ValueError("ingrediente repetido")
        return v


class RecipePatch(BaseModel):
    """Fields editable on API recipes (the rest is owned by the source)."""

    cooldown_id: int | None = None
    cooldown_minutes: int | None = Field(default=None, gt=0, le=60 * 24 * 60)
    notes: str | None = Field(default=None, max_length=5000)
    is_active: bool | None = None


def _validate_refs(db: Session, body: RecipeIn) -> int:
    ids = {i.item_id for i in body.ingredients} | ({body.product_item_id} if body.product_item_id else set())
    found = set(db.scalars(select(Item.id).where(Item.id.in_(ids))))
    missing = ids - found
    if missing:
        raise AppError(f"itens inexistentes: {sorted(missing)}", 422, "invalid_reference")
    if body.cooldown_id and db.get(Cooldown, body.cooldown_id) is None:
        raise AppError("cooldown inexistente", 422, "invalid_reference")
    prof = db.scalar(select(Profession).where(func.lower(Profession.name) == body.profession.strip().lower()))
    if prof is None:
        prof = Profession(name=body.profession.strip(), slug=slugify(body.profession))
        db.add(prof)
        db.flush()
    return prof.id


@router.post("/recipes", status_code=201, summary="Create a manual recipe")
def create_recipe(body: RecipeIn, db: Session = Depends(get_db)) -> dict:
    prof_id = _validate_refs(db, body)
    r = Recipe(
        name=body.name.strip(),
        profession_id=prof_id,
        category=body.category,
        product_item_id=body.product_item_id,
        yield_qty=body.yield_qty,
        source="manual",
        cooldown_id=body.cooldown_id,
        cooldown_minutes=body.cooldown_minutes,
        notes=body.notes,
    )
    r.ingredients = [RecipeIngredient(item_id=i.item_id, quantity=i.quantity) for i in body.ingredients]
    db.add(r)
    db.flush()
    profitability_service.recompute(db)
    db.commit()
    return recipe_detail(r.id, db)


@router.put("/recipes/{recipe_id}", summary="Update a recipe (API recipes: only cooldown/notes/active)")
def update_recipe(recipe_id: int, body: dict, db: Session = Depends(get_db)) -> dict:
    r = db.get(Recipe, recipe_id)
    if r is None:
        raise NotFound("receita não encontrada")
    if r.source == "api":
        patch = RecipePatch.model_validate(body)
        if patch.cooldown_id is not None and db.get(Cooldown, patch.cooldown_id) is None:
            raise AppError("cooldown inexistente", 422, "invalid_reference")
        data = patch.model_dump(exclude_unset=True)
        for k, v in data.items():
            setattr(r, k, v)
    else:
        full = RecipeIn.model_validate(body)
        r.profession_id = _validate_refs(db, full)
        r.name = full.name.strip()
        r.category = full.category
        r.product_item_id = full.product_item_id
        r.yield_qty = full.yield_qty
        r.cooldown_id = full.cooldown_id
        r.cooldown_minutes = full.cooldown_minutes
        r.notes = full.notes
        r.ingredients.clear()
        db.flush()
        r.ingredients.extend(RecipeIngredient(item_id=i.item_id, quantity=i.quantity) for i in full.ingredients)
    db.flush()
    profitability_service.recompute(db)
    db.commit()
    return recipe_detail(r.id, db)


@router.delete("/recipes/{recipe_id}", status_code=204, response_model=None, summary="Delete a manual recipe")
def delete_recipe(recipe_id: int, db: Session = Depends(get_db)) -> None:
    r = db.get(Recipe, recipe_id)
    if r is None:
        raise NotFound("receita não encontrada")
    if r.source == "api":
        raise Conflict("receitas importadas da fonte não podem ser excluídas; desative-as (is_active=false)")
    db.delete(r)
    db.commit()


# ------------------------------------------------------------------ favorites


class FavoriteIn(BaseModel):
    item_id: int | None = None
    recipe_id: int | None = None


@router.get("/favorites", summary="Favorite items and recipes")
def list_favorites(db: Session = Depends(get_db)) -> dict:
    favs = db.scalars(select(Favorite).order_by(Favorite.created_at.desc())).all()
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_([f.item_id for f in favs if f.item_id])))}
    recipes = {r.id: r for r in db.scalars(select(Recipe).where(Recipe.id.in_([f.recipe_id for f in favs if f.recipe_id])))}
    return {
        "items": [{"id": f.id, "item_id": f.item_id, "name": items[f.item_id].name, "icon_url": items[f.item_id].icon_url} for f in favs if f.item_id in items],
        "recipes": [{"id": f.id, "recipe_id": f.recipe_id, "name": recipes[f.recipe_id].name} for f in favs if f.recipe_id in recipes],
    }


@router.post("/favorites", status_code=201, summary="Add a favorite (idempotent)")
def add_favorite(body: FavoriteIn, db: Session = Depends(get_db)) -> dict:
    if (body.item_id is None) == (body.recipe_id is None):
        raise AppError("informe exatamente um de item_id ou recipe_id", 422, "validation_error")
    if body.item_id is not None:
        if db.get(Item, body.item_id) is None:
            raise NotFound("item não encontrado")
        existing = db.scalar(select(Favorite).where(Favorite.item_id == body.item_id))
    else:
        if db.get(Recipe, body.recipe_id) is None:
            raise NotFound("receita não encontrada")
        existing = db.scalar(select(Favorite).where(Favorite.recipe_id == body.recipe_id))
    if existing is None:
        existing = Favorite(item_id=body.item_id, recipe_id=body.recipe_id)
        db.add(existing)
        db.commit()
    return {"id": existing.id, "item_id": existing.item_id, "recipe_id": existing.recipe_id}


@router.delete("/favorites", status_code=204, response_model=None, summary="Remove a favorite")
def remove_favorite(item_id: int | None = None, recipe_id: int | None = None, db: Session = Depends(get_db)) -> None:
    if item_id is not None:
        fav = db.scalar(select(Favorite).where(Favorite.item_id == item_id))
    elif recipe_id is not None:
        fav = db.scalar(select(Favorite).where(Favorite.recipe_id == recipe_id))
    else:
        raise AppError("informe item_id ou recipe_id", 422, "validation_error")
    if fav is not None:
        db.delete(fav)
        db.commit()
