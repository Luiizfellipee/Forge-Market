from __future__ import annotations

from fastapi import APIRouter, Query

from app.core.errors import AppError
from app.integrations.blizzard.client import BlizzardClient, BlizzardError, BlizzardNotConfigured

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get("/blizzard/status", summary="Whether the optional Blizzard API is configured (credentials never exposed)")
def blizzard_status() -> dict:
    with BlizzardClient() as c:
        return {"configured": c.configured, "region": c.region, "namespace": c.namespace, "locale": c.locale}


@router.post("/blizzard/test", summary="Request an OAuth token to validate the credentials")
def blizzard_test() -> dict:
    with BlizzardClient() as c:
        try:
            c.token()
        except BlizzardNotConfigured as exc:
            raise AppError(str(exc), 400, "not_configured") from exc
        except BlizzardError as exc:
            raise AppError(str(exc), 502, "blizzard_error") from exc
    return {"ok": True}


@router.get("/blizzard/item/{item_id}", summary="Validate an item against the official Game Data API")
def blizzard_item(item_id: int, namespace: str | None = Query(None, max_length=64, pattern=r"^[a-z0-9\-]+$")) -> dict:
    with BlizzardClient() as c:
        try:
            data = c.item(item_id, namespace)
        except BlizzardNotConfigured as exc:
            raise AppError(str(exc), 400, "not_configured") from exc
        except BlizzardError as exc:
            raise AppError(str(exc), 502, "blizzard_error") from exc
    return {
        "id": data.get("id"),
        "name": data.get("name"),
        "quality": (data.get("quality") or {}).get("type"),
        "level": data.get("level"),
        "item_class": (data.get("item_class") or {}).get("name"),
        "item_subclass": (data.get("item_subclass") or {}).get("name"),
        "sell_price": data.get("sell_price"),
        "purchase_price": data.get("purchase_price"),
    }
