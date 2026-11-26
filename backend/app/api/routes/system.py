"""Health, status, live events (SSE), manual sync, sync logs and the About page data."""

from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.events import broker
from app.models import Item, Market, MarketSnapshot, Recipe, SyncLog
from app.schemas.common import page_of
from app.services import market_service, settings_service
from app.services.sync_service import get_sync_service

router = APIRouter(tags=["system"])


@router.get("/health", summary="Liveness and database check")
def health(db: Session = Depends(get_db)) -> dict:
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "version": get_settings().app_version}


def build_status(db: Session) -> dict:
    cfg = settings_service.ensure_market_configuration(db)
    db.commit()
    market = db.get(Market, cfg.market_key)
    snap = market_service.latest_snapshot(db, cfg.market_key)
    stale_after = int(settings_service.get(db, "sync.stale_after_minutes"))
    now_ms = int(time.time() * 1000)
    age_min = (now_ms - snap.snapshot_t) / 60000 if snap else None
    last_error = db.scalar(select(SyncLog).where(SyncLog.status == "error").order_by(SyncLog.started_at.desc()).limit(1))
    last_ok = db.scalar(select(SyncLog).where(SyncLog.kind == "overview", SyncLog.status == "success").order_by(SyncLog.started_at.desc()).limit(1))
    grp = market_service.group_label(cfg.grp)
    return {
        "market": {
            "key": cfg.market_key,
            "region": cfg.region,
            "grp": cfg.grp,
            "group_name": grp["name"],
            "group_confirmed": grp["confirmed"],
            "faction": cfg.faction,
            "faction_name": market_service.FACTION_LABELS.get(cfg.faction, cfg.faction),
            "ah_fee_pct": float(cfg.ah_fee_pct),
            "name": market.name if market else None,
            "remote_snapshot_t": market.snapshot_t if market else None,
        },
        "snapshot": {
            "id": snap.id if snap else None,
            "t": snap.snapshot_t if snap else None,
            "item_count": snap.item_count if snap else 0,
            "fetched_at": snap.fetched_at.isoformat() if snap else None,
            "age_minutes": round(age_min, 1) if age_min is not None else None,
            "stale": age_min is None or age_min > stale_after,
        },
        "counts": {
            "items": db.scalar(select(func.count()).select_from(Item)) or 0,
            "recipes": db.scalar(select(func.count()).select_from(Recipe).where(Recipe.is_active.is_(True))) or 0,
            "snapshots": db.scalar(select(func.count()).select_from(MarketSnapshot)) or 0,
        },
        "sync": get_sync_service().public_state(),
        "last_success_at": last_ok.finished_at.isoformat() if last_ok and last_ok.finished_at else None,
        "last_error": {
            "kind": last_error.kind,
            "message": last_error.message,
            "at": last_error.started_at.isoformat(),
        }
        if last_error
        else None,
        "server_time": now_ms,
    }


@router.get("/status", summary="Market, snapshot freshness and synchronisation state")
def status(db: Session = Depends(get_db)) -> dict:
    return build_status(db)


@router.get("/events", summary="Server-sent events stream (snapshot_ingested, sync_status, price_alert, ...)")
async def events(request: Request) -> StreamingResponse:
    queue = broker.subscribe()

    async def stream():
        try:
            yield f"event: hello\ndata: {json.dumps(get_sync_service().public_state(), default=str)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=20)
                    msg = json.loads(payload)
                    yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'], default=str)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            broker.unsubscribe(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@router.post("/market/sync", summary="Manual market update (downloads only if a newer snapshot exists)")
async def manual_sync() -> dict:
    svc = get_sync_service()
    markets = await svc.refresh_markets(reason="manual")
    result = await svc.sync_market(reason="manual")
    result["markets"] = markets
    return result


@router.post("/recipes/sync", summary="Re-import recipes from the source (weekly data; use sparingly)")
async def recipes_sync(force: bool = Query(False)) -> dict:
    return await get_sync_service().refresh_recipes(force=force, reason="manual")


@router.post("/crafting/recompute", summary="Recompute profitability for all recipes")
async def recompute() -> dict:
    return await get_sync_service().recompute()


@router.get("/sync/logs", summary="Synchronisation log")
def sync_logs(
    kind: str | None = None,
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    q = select(SyncLog)
    if kind:
        q = q.where(SyncLog.kind == kind)
    if status:
        q = q.where(SyncLog.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(SyncLog.started_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    items = [
        {
            "id": r.id,
            "kind": r.kind,
            "status": r.status,
            "message": r.message,
            "market_key": r.market_key,
            "items_count": r.items_count,
            "snapshot_t": r.snapshot_t,
            "details": r.details,
            "started_at": r.started_at.isoformat(),
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        }
        for r in rows
    ]
    return page_of(items, total, page, page_size)


@router.get("/about", summary="Data sources, attribution and limitations")
def about() -> dict:
    s = get_settings()
    return {
        "app": {"name": s.app_name, "version": s.app_version},
        "sources": [
            {
                "name": "Auction House Data API (auctionhouse.tk.gg)",
                "url": "https://auctionhouse.tk.gg",
                "docs": "https://auctionhouse.tk.gg/data/",
                "role": "Fonte principal: mercados, preços, volume, histórico, receitas e eventos ao vivo",
                "attribution": "Dados derivados da Battle.net API da Blizzard por auctionhouse.tk.gg, projeto comunitário gratuito, "
                "sem garantia de disponibilidade. Não afiliado nem endossado pela Blizzard Entertainment.",
            },
            {
                "name": "Blizzard Battle.net API",
                "url": "https://develop.battle.net/documentation",
                "role": "Fonte secundária opcional (validação de itens) – requer BLIZZARD_CLIENT_ID/SECRET",
                "configured": bool(s.blizzard_client_id and s.blizzard_client_secret),
            },
        ],
        "notes": [
            "Vendas são inferidas a partir de snapshots horários: 'confirmadas' (sure) são parte do volume; o restante é estimado.",
            "Itens não-commodity (equipamentos etc.) têm todas as vendas estimadas.",
            "Os rótulos dos grupos 4 (Roleplay) e 5 (Roleplay PvP) são inferidos pela comunidade, não confirmados pela Blizzard.",
            "World of Warcraft é marca registrada da Blizzard Entertainment.",
        ],
    }
