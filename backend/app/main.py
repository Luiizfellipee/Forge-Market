"""FORGE MARKET – FastAPI application."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import crafting, farm, history, integrations, market_items, markets, materials, recipes, settings_backup, system
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import register_error_handlers
from app.core.events import broker
from app.core.security import ALLOWED_HOSTS, OriginGuardMiddleware
from app.services import settings_service
from app.services.sync_service import get_sync_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("forge-market")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    broker.bind_loop(asyncio.get_running_loop())
    try:
        with session_scope() as s:
            settings_service.ensure_market_configuration(s)
    except Exception as exc:  # noqa: BLE001
        log.error("database not ready at startup: %s", exc)
    svc = get_sync_service()
    if settings.sync_enabled:
        await svc.start()
    yield
    await svc.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Forge Market API",
        version=settings.app_version,
        description=(
            "WoW Forever Profession & Auction House Intelligence. "
            "Dados de mercado: [auctionhouse.tk.gg](https://auctionhouse.tk.gg/data/) (comunitário, sem garantia). "
            "Valores monetários sempre em cobre (inteiros)."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.add_middleware(OriginGuardMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    register_error_handlers(app)

    api = APIRouter(prefix="/api")
    for module in (system, markets, market_items, recipes, crafting, materials, farm, history, settings_backup, integrations):
        api.include_router(module.router)
    app.include_router(api)
    return app


app = create_app()
