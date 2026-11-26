"""Farm planner: routes, daily checklist, activities, goals and cooldowns."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, NotFound
from app.models import (
    Cooldown,
    CooldownUsage,
    FarmActivity,
    FarmActivityItem,
    FarmRoute,
    FarmRouteMaterial,
    FarmTask,
    FarmTaskLog,
    Goal,
    GoalProgress,
    Item,
    Recipe,
)
from app.schemas.common import page_of
from app.services import profitability_service
from app.services.pricing_context import load_context

router = APIRouter(tags=["farm"])


def _require_items(db: Session, ids: set[int]) -> None:
    if not ids:
        return
    found = set(db.scalars(select(Item.id).where(Item.id.in_(ids))))
    if ids - found:
        raise AppError(f"itens inexistentes: {sorted(ids - found)}", 422, "invalid_reference")


# =================================================================== routes


class RouteIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    zone: str | None = Field(default=None, max_length=128)
    waypoints: list[str] = Field(default_factory=list, max_length=100)
    duration_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    profession: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=5000)
    is_active: bool = True
    material_ids: list[int] = Field(default_factory=list, max_length=100)


def route_dict(r: FarmRoute, stats: dict | None = None) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "zone": r.zone,
        "waypoints": r.waypoints or [],
        "duration_minutes": r.duration_minutes,
        "profession": r.profession,
        "description": r.description,
        "notes": r.notes,
        "is_active": r.is_active,
        "imported": r.import_key is not None,
        "materials": [{"item_id": m.item_id, "name": m.item.name, "icon_url": m.item.icon_url} for m in r.materials],
        "stats": stats,
    }


def route_stats(db: Session, route_id: int | None = None) -> dict[int, dict]:
    """Aggregate recorded activities per route: sessions, minutes, units and value per hour (at current prices)."""
    q = select(FarmActivity).where(FarmActivity.route_id.is_not(None))
    if route_id is not None:
        q = q.where(FarmActivity.route_id == route_id)
    acts = db.scalars(q).all()
    ids = {i.item_id for a in acts for i in a.items}
    ctx = load_context(db, ids) if ids else None
    out: dict[int, dict] = {}
    for a in acts:
        s = out.setdefault(a.route_id, {"sessions": 0, "minutes": 0, "value_now": 0, "value_unknown_units": 0, "units": {}})
        s["sessions"] += 1
        s["minutes"] += a.duration_minutes
        for i in a.items:
            s["units"][i.item_id] = s["units"].get(i.item_id, 0) + i.quantity
            q_ = ctx.material_value(i.item_id) if ctx else None
            if q_ and q_.net_unit is not None:
                s["value_now"] += int(q_.net_unit * i.quantity)
            else:
                s["value_unknown_units"] += i.quantity
    for s in out.values():
        hours = s["minutes"] / 60 if s["minutes"] else None
        s["value_per_hour"] = int(s["value_now"] / hours) if hours else None
        s["units_per_hour"] = {str(k): round(v / hours, 2) for k, v in s["units"].items()} if hours else {}
        s["units"] = {str(k): v for k, v in s["units"].items()}
    return out


@router.get("/farm/routes", summary="Farm routes with recorded performance")
def list_routes(db: Session = Depends(get_db)) -> dict:
    routes = db.scalars(select(FarmRoute).order_by(FarmRoute.is_active.desc(), FarmRoute.name)).all()
    stats = route_stats(db)
    return {"routes": [route_dict(r, stats.get(r.id)) for r in routes]}


@router.post("/farm/routes", status_code=201, summary="Create a route")
def create_route(body: RouteIn, db: Session = Depends(get_db)) -> dict:
    _require_items(db, set(body.material_ids))
    r = FarmRoute(**body.model_dump(exclude={"material_ids"}))
    r.materials = [FarmRouteMaterial(item_id=i) for i in dict.fromkeys(body.material_ids)]
    db.add(r)
    db.commit()
    return route_dict(r)


@router.put("/farm/routes/{route_id}", summary="Update a route")
def update_route(route_id: int, body: RouteIn, db: Session = Depends(get_db)) -> dict:
    r = db.get(FarmRoute, route_id)
    if r is None:
        raise NotFound("rota não encontrada")
    _require_items(db, set(body.material_ids))
    for k, v in body.model_dump(exclude={"material_ids"}).items():
        setattr(r, k, v)
    current = {m.item_id: m for m in r.materials}
    wanted = list(dict.fromkeys(body.material_ids))
    r.materials = [current.get(i) or FarmRouteMaterial(item_id=i) for i in wanted]
    db.commit()
    return route_dict(r, route_stats(db, r.id).get(r.id))


@router.delete("/farm/routes/{route_id}", status_code=204, response_model=None, summary="Delete a route (activities keep their history)")
def delete_route(route_id: int, db: Session = Depends(get_db)) -> None:
    r = db.get(FarmRoute, route_id)
    if r is None:
        raise NotFound("rota não encontrada")
    db.delete(r)
    db.commit()


# =================================================================== tasks / checklist


class TaskIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    location: str | None = Field(default=None, max_length=128)
    minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    instructions: str | None = Field(default=None, max_length=5000)
    kind: Literal["daily", "optional", "once"] = "daily"
    route_id: int | None = None
    cooldown_id: int | None = None
    sort_order: int = 0
    is_active: bool = True


def task_dict(t: FarmTask, status: str | None = None) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "location": t.location,
        "minutes": t.minutes,
        "instructions": t.instructions,
        "kind": t.kind,
        "route_id": t.route_id,
        "cooldown_id": t.cooldown_id,
        "sort_order": t.sort_order,
        "is_active": t.is_active,
        "imported": t.import_key is not None,
        "status": status or ("optional" if t.kind == "optional" else "pending"),
    }


def _check_task_refs(db: Session, body: TaskIn) -> None:
    if body.route_id and db.get(FarmRoute, body.route_id) is None:
        raise AppError("rota inexistente", 422, "invalid_reference")
    if body.cooldown_id and db.get(Cooldown, body.cooldown_id) is None:
        raise AppError("cooldown inexistente", 422, "invalid_reference")


@router.get("/farm/tasks", summary="All checklist tasks")
def list_tasks(db: Session = Depends(get_db)) -> dict:
    return {"tasks": [task_dict(t) for t in db.scalars(select(FarmTask).order_by(FarmTask.sort_order, FarmTask.id))]}


@router.post("/farm/tasks", status_code=201, summary="Create a task")
def create_task(body: TaskIn, db: Session = Depends(get_db)) -> dict:
    _check_task_refs(db, body)
    t = FarmTask(**body.model_dump())
    db.add(t)
    db.commit()
    return task_dict(t)


@router.put("/farm/tasks/{task_id}", summary="Update a task")
def update_task(task_id: int, body: TaskIn, db: Session = Depends(get_db)) -> dict:
    t = db.get(FarmTask, task_id)
    if t is None:
        raise NotFound("tarefa não encontrada")
    _check_task_refs(db, body)
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    db.commit()
    return task_dict(t)


@router.delete("/farm/tasks/{task_id}", status_code=204, response_model=None, summary="Delete a task")
def delete_task(task_id: int, db: Session = Depends(get_db)) -> None:
    t = db.get(FarmTask, task_id)
    if t is None:
        raise NotFound("tarefa não encontrada")
    db.delete(t)
    db.commit()


@router.get("/farm/checklist", summary="Checklist for a day (status resets daily)")
def checklist(day: date | None = None, db: Session = Depends(get_db)) -> dict:
    day = day or date.today()
    rows = db.execute(
        select(FarmTask, FarmTaskLog.status)
        .outerjoin(FarmTaskLog, and_(FarmTaskLog.task_id == FarmTask.id, FarmTaskLog.day == day))
        .where(FarmTask.is_active.is_(True))
        .order_by(FarmTask.sort_order, FarmTask.id)
    ).all()
    tasks = [task_dict(t, s) for t, s in rows]
    # Progress mirrors the spreadsheet: done / tasks not marked optional
    counted = [t for t in tasks if t["status"] != "optional"]
    done = [t for t in counted if t["status"] == "done"]
    return {
        "day": day.isoformat(),
        "tasks": tasks,
        "progress": {
            "done": len(done),
            "total": len(counted),
            "pct": round(len(done) / len(counted) * 100, 1) if counted else None,
            "planned_minutes": sum(t["minutes"] or 0 for t in tasks if t["status"] != "skipped"),
        },
    }


class StatusIn(BaseModel):
    status: Literal["pending", "done", "optional", "skipped"]
    day: date | None = None


@router.put("/farm/checklist/{task_id}", summary="Set the status of a task for a day")
def set_status(task_id: int, body: StatusIn, db: Session = Depends(get_db)) -> dict:
    t = db.get(FarmTask, task_id)
    if t is None:
        raise NotFound("tarefa não encontrada")
    day = body.day or date.today()
    log = db.scalar(select(FarmTaskLog).where(FarmTaskLog.task_id == task_id, FarmTaskLog.day == day))
    if log is None:
        db.add(FarmTaskLog(task_id=task_id, day=day, status=body.status))
    else:
        log.status = body.status
    db.commit()
    return task_dict(t, body.status)


@router.get("/farm/checklist/history", summary="Checklist completion per day")
def checklist_history(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)) -> dict:
    since = date.today() - timedelta(days=days - 1)
    rows = db.execute(
        select(FarmTaskLog.day, FarmTaskLog.status, func.count())
        .where(FarmTaskLog.day >= since)
        .group_by(FarmTaskLog.day, FarmTaskLog.status)
        .order_by(FarmTaskLog.day)
    ).all()
    per_day: dict[str, dict] = {}
    for d, s, n in rows:
        per_day.setdefault(d.isoformat(), {"day": d.isoformat(), "done": 0, "skipped": 0, "pending": 0, "optional": 0})[s] = n
    return {"days": list(per_day.values())}


# =================================================================== activities


class ActivityItemIn(BaseModel):
    item_id: int
    quantity: int = Field(gt=0, le=1_000_000)


class ActivityIn(BaseModel):
    route_id: int | None = None
    performed_at: datetime | None = None
    duration_minutes: int = Field(ge=0, le=24 * 60)
    is_optional: bool = False
    notes: str | None = Field(default=None, max_length=5000)
    items: list[ActivityItemIn] = Field(default_factory=list, max_length=100)


def activity_dict(a: FarmActivity, route_names: dict[int, str]) -> dict:
    total = sum((i.unit_value_copper or 0) * i.quantity for i in a.items)
    unknown = any(i.unit_value_copper is None for i in a.items)
    return {
        "id": a.id,
        "route_id": a.route_id,
        "route_name": route_names.get(a.route_id) if a.route_id else None,
        "performed_at": a.performed_at.isoformat(),
        "duration_minutes": a.duration_minutes,
        "is_optional": a.is_optional,
        "notes": a.notes,
        "items": [
            {"item_id": i.item_id, "name": i.item.name, "icon_url": i.item.icon_url, "quantity": i.quantity, "unit_value_copper": i.unit_value_copper}
            for i in a.items
        ],
        "value_at_record": total,
        "value_partial": unknown,
        "value_per_hour": int(total / (a.duration_minutes / 60)) if a.duration_minutes else None,
    }


@router.get("/farm/activities", summary="Recorded farm sessions")
def list_activities(
    route_id: int | None = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200), db: Session = Depends(get_db)
) -> dict:
    q = select(FarmActivity)
    if route_id:
        q = q.where(FarmActivity.route_id == route_id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    acts = db.scalars(q.order_by(FarmActivity.performed_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    names = {r.id: r.name for r in db.scalars(select(FarmRoute))}
    return page_of([activity_dict(a, names) for a in acts], total, page, page_size)


@router.post("/farm/activities", status_code=201, summary="Record a farm session (values materials at current market net price)")
def create_activity(body: ActivityIn, db: Session = Depends(get_db)) -> dict:
    if body.route_id and db.get(FarmRoute, body.route_id) is None:
        raise AppError("rota inexistente", 422, "invalid_reference")
    ids = [i.item_id for i in body.items]
    if len(set(ids)) != len(ids):
        raise AppError("item repetido na atividade", 422, "validation_error")
    _require_items(db, set(ids))
    ctx = load_context(db, set(ids)) if ids else None
    a = FarmActivity(
        route_id=body.route_id,
        performed_at=body.performed_at or datetime.now(timezone.utc),
        duration_minutes=body.duration_minutes,
        is_optional=body.is_optional,
        notes=body.notes,
    )
    for i in body.items:
        q = ctx.material_value(i.item_id) if ctx else None
        a.items.append(FarmActivityItem(item_id=i.item_id, quantity=i.quantity, unit_value_copper=int(q.net_unit) if q and q.net_unit is not None else None))
    db.add(a)
    db.commit()
    names = {r.id: r.name for r in db.scalars(select(FarmRoute))}
    return activity_dict(a, names)


@router.delete("/farm/activities/{activity_id}", status_code=204, response_model=None, summary="Delete a farm session")
def delete_activity(activity_id: int, db: Session = Depends(get_db)) -> None:
    a = db.get(FarmActivity, activity_id)
    if a is None:
        raise NotFound("atividade não encontrada")
    db.delete(a)
    db.commit()


# =================================================================== goals


class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    recipe_id: int | None = None
    item_id: int | None = None
    target_qty: Decimal = Field(ge=0, le=1_000_000)
    period: Literal["daily", "weekly", "once"] = "daily"
    notes: str | None = Field(default=None, max_length=5000)
    is_active: bool = True


class ProgressIn(BaseModel):
    quantity: Decimal = Field(gt=-1_000_000, le=1_000_000)
    day: date | None = None
    notes: str | None = Field(default=None, max_length=1000)


def _period_start(period: str, today: date) -> date | None:
    if period == "daily":
        return today
    if period == "weekly":
        return today - timedelta(days=today.weekday())
    return None


def goal_dict(db: Session, g: Goal, today: date) -> dict:
    start = _period_start(g.period, today)
    q = select(func.coalesce(func.sum(GoalProgress.quantity), 0)).where(GoalProgress.goal_id == g.id)
    if start is not None:
        q = q.where(GoalProgress.day >= start, GoalProgress.day <= today)
    progress = Decimal(db.scalar(q) or 0)
    target = Decimal(g.target_qty)
    recipe = db.get(Recipe, g.recipe_id) if g.recipe_id else None
    item = db.get(Item, g.item_id) if g.item_id else None
    return {
        "id": g.id,
        "name": g.name,
        "recipe_id": g.recipe_id,
        "recipe_name": recipe.name if recipe else None,
        "item_id": g.item_id,
        "item_name": item.name if item else None,
        "icon_url": (recipe.product.icon_url if recipe and recipe.product else None) or (item.icon_url if item else None),
        "target_qty": float(target),
        "period": g.period,
        "notes": g.notes,
        "is_active": g.is_active,
        "imported": g.import_key is not None,
        "progress": float(progress),
        "pct": round(float(progress / target * 100), 1) if target > 0 else None,
        "period_start": start.isoformat() if start else None,
    }


def _check_goal_refs(db: Session, body: GoalIn) -> None:
    if body.recipe_id and db.get(Recipe, body.recipe_id) is None:
        raise AppError("receita inexistente", 422, "invalid_reference")
    if body.item_id and db.get(Item, body.item_id) is None:
        raise AppError("item inexistente", 422, "invalid_reference")


@router.get("/farm/goals", summary="Goals with progress in the current period")
def list_goals(db: Session = Depends(get_db)) -> dict:
    today = date.today()
    return {"goals": [goal_dict(db, g, today) for g in db.scalars(select(Goal).order_by(Goal.is_active.desc(), Goal.id))]}


@router.post("/farm/goals", status_code=201, summary="Create a goal")
def create_goal(body: GoalIn, db: Session = Depends(get_db)) -> dict:
    _check_goal_refs(db, body)
    g = Goal(**body.model_dump())
    db.add(g)
    db.commit()
    return goal_dict(db, g, date.today())


@router.put("/farm/goals/{goal_id}", summary="Update a goal")
def update_goal(goal_id: int, body: GoalIn, db: Session = Depends(get_db)) -> dict:
    g = db.get(Goal, goal_id)
    if g is None:
        raise NotFound("meta não encontrada")
    _check_goal_refs(db, body)
    for k, v in body.model_dump().items():
        setattr(g, k, v)
    db.commit()
    return goal_dict(db, g, date.today())


@router.delete("/farm/goals/{goal_id}", status_code=204, response_model=None, summary="Delete a goal")
def delete_goal(goal_id: int, db: Session = Depends(get_db)) -> None:
    g = db.get(Goal, goal_id)
    if g is None:
        raise NotFound("meta não encontrada")
    db.delete(g)
    db.commit()


@router.post("/farm/goals/{goal_id}/progress", status_code=201, summary="Record progress for a goal")
def add_progress(goal_id: int, body: ProgressIn, db: Session = Depends(get_db)) -> dict:
    g = db.get(Goal, goal_id)
    if g is None:
        raise NotFound("meta não encontrada")
    db.add(GoalProgress(goal_id=goal_id, day=body.day or date.today(), quantity=body.quantity, notes=body.notes))
    db.commit()
    return goal_dict(db, g, date.today())


@router.get("/farm/goals/{goal_id}/progress", summary="Progress history of a goal")
def goal_history(goal_id: int, days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db)) -> dict:
    if db.get(Goal, goal_id) is None:
        raise NotFound("meta não encontrada")
    since = date.today() - timedelta(days=days - 1)
    rows = db.execute(
        select(GoalProgress.day, func.sum(GoalProgress.quantity))
        .where(GoalProgress.goal_id == goal_id, GoalProgress.day >= since)
        .group_by(GoalProgress.day)
        .order_by(GoalProgress.day)
    ).all()
    return {"days": [{"day": d.isoformat(), "quantity": float(q)} for d, q in rows]}


# =================================================================== cooldowns


class CooldownIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    duration_minutes: int = Field(gt=0, le=60 * 24 * 60)
    profession: str | None = Field(default=None, max_length=64)
    character: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=5000)
    recipe_ids: list[int] | None = Field(default=None, max_length=100, description="Receitas que compartilham este cooldown")


class UseIn(BaseModel):
    used_at: datetime | None = None
    recipe_id: int | None = None
    duration_minutes: int | None = Field(default=None, gt=0, le=60 * 24 * 60)
    notes: str | None = Field(default=None, max_length=1000)


def cooldown_dict(c: Cooldown, now: datetime, recipes: list[Recipe] | None = None) -> dict:
    next_at = None
    if c.last_used_at is not None:
        next_at = c.last_used_at + timedelta(minutes=c.last_duration_minutes or c.duration_minutes)
    remaining = max(0, int((next_at - now).total_seconds())) if next_at else 0
    out = {
        "id": c.id,
        "name": c.name,
        "duration_minutes": c.duration_minutes,
        "profession": c.profession,
        "character": c.character,
        "notes": c.notes,
        "last_used_at": c.last_used_at.isoformat() if c.last_used_at else None,
        "last_duration_minutes": c.last_duration_minutes,
        "next_available_at": next_at.isoformat() if next_at else None,
        "ready": remaining == 0,
        "remaining_seconds": remaining,
        "imported": c.import_key is not None,
    }
    if recipes is not None:
        out["recipes"] = [{"id": r.id, "name": r.name, "cooldown_minutes": r.cooldown_minutes} for r in recipes]
    return out


def _recipes_by_cooldown(db: Session) -> dict[int, list[Recipe]]:
    out: dict[int, list[Recipe]] = {}
    for r in db.scalars(select(Recipe).where(Recipe.cooldown_id.is_not(None)).order_by(Recipe.name)):
        out.setdefault(r.cooldown_id, []).append(r)
    return out


def _link_recipes(db: Session, c: Cooldown, recipe_ids: list[int] | None) -> None:
    if recipe_ids is None:
        return
    found = db.scalars(select(Recipe).where(Recipe.id.in_(recipe_ids))).all()
    if len(found) != len(set(recipe_ids)):
        raise AppError("receita inexistente", 422, "invalid_reference")
    for r in db.scalars(select(Recipe).where(Recipe.cooldown_id == c.id)):
        if r.id not in recipe_ids:
            r.cooldown_id = None
    for r in found:
        r.cooldown_id = c.id


@router.get("/cooldowns", summary="Cooldowns with next availability")
def list_cooldowns(db: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    by_cd = _recipes_by_cooldown(db)
    return {"cooldowns": [cooldown_dict(c, now, by_cd.get(c.id, [])) for c in db.scalars(select(Cooldown).order_by(Cooldown.name))], "server_time": now.isoformat()}


@router.post("/cooldowns", status_code=201, summary="Create a cooldown")
def create_cooldown(body: CooldownIn, db: Session = Depends(get_db)) -> dict:
    c = Cooldown(**body.model_dump(exclude={"recipe_ids"}))
    db.add(c)
    db.flush()
    _link_recipes(db, c, body.recipe_ids)
    db.flush()
    profitability_service.recompute(db)  # cooldowns cap the daily potential of linked recipes
    db.commit()
    return cooldown_dict(c, datetime.now(timezone.utc), _recipes_by_cooldown(db).get(c.id, []))


@router.put("/cooldowns/{cooldown_id}", summary="Update a cooldown")
def update_cooldown(cooldown_id: int, body: CooldownIn, db: Session = Depends(get_db)) -> dict:
    c = db.get(Cooldown, cooldown_id)
    if c is None:
        raise NotFound("cooldown não encontrado")
    for k, v in body.model_dump(exclude={"recipe_ids"}).items():
        setattr(c, k, v)
    _link_recipes(db, c, body.recipe_ids)
    db.flush()
    profitability_service.recompute(db)
    db.commit()
    return cooldown_dict(c, datetime.now(timezone.utc), _recipes_by_cooldown(db).get(c.id, []))


@router.delete("/cooldowns/{cooldown_id}", status_code=204, response_model=None, summary="Delete a cooldown")
def delete_cooldown(cooldown_id: int, db: Session = Depends(get_db)) -> None:
    c = db.get(Cooldown, cooldown_id)
    if c is None:
        raise NotFound("cooldown não encontrado")
    db.delete(c)
    db.commit()


@router.post("/cooldowns/{cooldown_id}/use", summary="Register a real use; availability is computed from it")
def use_cooldown(cooldown_id: int, body: UseIn, db: Session = Depends(get_db)) -> dict:
    c = db.get(Cooldown, cooldown_id)
    if c is None:
        raise NotFound("cooldown não encontrado")
    duration = body.duration_minutes
    if body.recipe_id is not None:
        r = db.get(Recipe, body.recipe_id)
        if r is None:
            raise AppError("receita inexistente", 422, "invalid_reference")
        duration = duration or r.cooldown_minutes
    duration = duration or c.duration_minutes
    used_at = body.used_at or datetime.now(timezone.utc)
    if used_at.tzinfo is None:
        used_at = used_at.replace(tzinfo=timezone.utc)
    if used_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise AppError("o uso não pode estar no futuro", 422, "validation_error")
    db.add(CooldownUsage(cooldown_id=c.id, used_at=used_at, duration_minutes=duration, recipe_id=body.recipe_id, notes=body.notes))
    if c.last_used_at is None or used_at >= c.last_used_at:
        c.last_used_at = used_at
        c.last_duration_minutes = duration
    db.commit()
    return cooldown_dict(c, datetime.now(timezone.utc), _recipes_by_cooldown(db).get(c.id, []))


@router.post("/cooldowns/{cooldown_id}/reset", summary="Mark a cooldown as available (clears the last use)")
def reset_cooldown(cooldown_id: int, db: Session = Depends(get_db)) -> dict:
    c = db.get(Cooldown, cooldown_id)
    if c is None:
        raise NotFound("cooldown não encontrado")
    c.last_used_at = None
    c.last_duration_minutes = None
    db.commit()
    return cooldown_dict(c, datetime.now(timezone.utc), _recipes_by_cooldown(db).get(c.id, []))


@router.get("/cooldowns/{cooldown_id}/usages", summary="Usage history of a cooldown")
def cooldown_usages(cooldown_id: int, db: Session = Depends(get_db)) -> dict:
    if db.get(Cooldown, cooldown_id) is None:
        raise NotFound("cooldown não encontrado")
    rows = db.scalars(select(CooldownUsage).where(CooldownUsage.cooldown_id == cooldown_id).order_by(CooldownUsage.used_at.desc()).limit(100)).all()
    return {
        "usages": [
            {"id": u.id, "used_at": u.used_at.isoformat(), "duration_minutes": u.duration_minutes, "recipe_id": u.recipe_id, "notes": u.notes}
            for u in rows
        ]
    }
