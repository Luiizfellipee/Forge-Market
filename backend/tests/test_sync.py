"""Synchronisation pipeline against PostgreSQL with a fake community API."""

import httpx
from sqlalchemy import func, select

from app.models import Item, Market, MarketConfiguration, MarketItemStat, MarketSnapshot, Profession, Recipe, RecipeProfit, SyncLog
from app.services import history_service, market_service


def test_markets_discovered_and_default_key_validated(sync_service, db):
    assert sync_service._refresh_markets_blocking("t")["status"] == "success"
    assert db.scalar(select(func.count()).select_from(Market)) == 30
    cfg = db.scalar(select(MarketConfiguration).where(MarketConfiguration.is_active))
    assert cfg.market_key == "us-2-113"  # resolved from region=us, grp=1 (PvP), faction=horde
    m = db.get(Market, "us-2-113")
    assert m.grp == 1 and m.faction == "horde"


def test_active_key_is_corrected_from_api_data(sync_service, db):
    db.add(MarketConfiguration(region="us", grp=2, faction="horde", market_key="us-2-999", is_active=True))
    db.commit()
    sync_service._refresh_markets_blocking("t")
    db.expire_all()
    assert db.scalar(select(MarketConfiguration.market_key)) == "us-2-114"


def test_recipe_import_is_idempotent(sync_service, db):
    r1 = sync_service._refresh_recipes_blocking(True, "t")
    assert r1["created"] > 0 and r1["skipped"] == 0
    n = db.scalar(select(func.count()).select_from(Recipe))
    r2 = sync_service._refresh_recipes_blocking(True, "t")
    assert r2["created"] == 0 and r2["updated"] == 0 and r2["unchanged"] == n
    assert db.scalar(select(func.count()).select_from(Recipe)) == n
    # professions are discovered dynamically
    assert set(db.scalars(select(Profession.name))) >= {"Alchemy", "Mining"}
    # enchant recipes without a product are kept
    assert db.scalar(select(func.count()).select_from(Recipe).where(Recipe.product_item_id.is_(None))) >= 1
    # vendor prices from the recipes payload
    assert db.get(Item, 3371).vendor_price == 20


def test_recipe_removed_from_source_is_deactivated(sync_service, fake_api, db):
    sync_service._refresh_recipes_blocking(True, "t")
    removed = fake_api.recipes["recipes"].pop(0)
    sync_service._refresh_recipes_blocking(True, "t")
    rec = db.scalar(select(Recipe).where(Recipe.external_id == removed["id"]))
    assert rec is not None and rec.is_active is False


def test_recipes_not_refetched_when_recent(sync_service, fake_api):
    sync_service._refresh_recipes_blocking(True, "t")
    calls = len(fake_api.calls)
    assert sync_service._refresh_recipes_blocking(False, "t")["status"] == "skipped"
    assert len(fake_api.calls) == calls


def test_overview_ingest_and_up_to_date(seeded, fake_api, db):
    snap = db.scalar(select(MarketSnapshot))
    assert snap.snapshot_t == fake_api.overview["t"]
    assert db.scalar(select(func.count()).select_from(MarketItemStat)) == len(fake_api.overview["items"])
    # a second sync with the same snapshot must not download the overview again
    overview_calls = [c for c in fake_api.calls if "/api/m/us-2-113" in c and "/item/" not in c]
    res = seeded._sync_market_blocking(None, "t")
    assert res["status"] == "up_to_date"
    assert [c for c in fake_api.calls if "/api/m/us-2-113" in c and "/item/" not in c] == overview_calls
    # versioned URL was used
    assert f"v={fake_api.overview['t']}" in overview_calls[0]
    # profitability was computed
    assert db.scalar(select(func.count()).select_from(RecipeProfit)) > 0


def test_websocket_event_for_older_snapshot_is_ignored(seeded, fake_api, db):
    old_t = fake_api.overview["t"] - 3_600_000
    assert seeded._sync_market_blocking(old_t, "websocket")["status"] == "up_to_date"


def test_newer_snapshot_creates_new_rows_and_daily_rollup(seeded, fake_api, db):
    fake_api.overview = {**fake_api.overview, "t": fake_api.overview["t"] + 3_600_000}
    res = seeded._sync_market_blocking(fake_api.overview["t"], "websocket")
    assert res["status"] == "success"
    assert db.scalar(select(func.count()).select_from(MarketSnapshot)) == 2
    from app.models import ItemDailyStat

    assert db.scalar(select(func.max(ItemDailyStat.samples))) >= 1


def test_failure_preserves_last_valid_data_and_logs(seeded, fake_api, db):
    before = db.scalar(select(func.count()).select_from(MarketItemStat))
    fake_api.overrides["/api/m/us-2-113"] = lambda req: httpx.Response(503)
    res = seeded._sync_market_blocking(fake_api.overview["t"] + 3_600_000, "websocket")
    assert res["status"] == "error"
    assert db.scalar(select(func.count()).select_from(MarketItemStat)) == before
    err = db.scalar(select(SyncLog).where(SyncLog.status == "error", SyncLog.kind == "overview"))
    assert err is not None and "503" in err.message
    # incomplete payload is rejected too
    fake_api.overrides["/api/m/us-2-113"] = lambda req: httpx.Response(200, json={"t": 1, "items": []})
    assert seeded._sync_market_blocking(fake_api.overview["t"] + 7_200_000, "manual")["status"] == "error"


def test_prune_keeps_latest(seeded, db):
    snap = db.scalar(select(MarketSnapshot))
    snap.snapshot_t = 1_000  # ancient
    db.commit()
    assert market_service.prune_snapshots(db, "us-2-113", 1) == 0  # latest is always kept


def test_history_is_cached_per_snapshot_version(seeded, fake_api, db):
    first = history_service.get_item_history(db, "us-2-113", 2589, 168, fake_api.factory())
    assert first["source"] == "api" and first["hourly"]
    n = len(fake_api.calls)
    second = history_service.get_item_history(db, "us-2-113", 2589, 168, fake_api.factory())
    assert second["source"] == "cache" and len(fake_api.calls) == n
    # new snapshot -> cache is stale; source down -> stale cache served
    snap = db.scalar(select(MarketSnapshot))
    snap.snapshot_t += 1
    db.commit()
    fake_api.overrides["/api/m/us-2-113/item/2589"] = lambda req: httpx.Response(500)
    third = history_service.get_item_history(db, "us-2-113", 2589, 168, fake_api.factory())
    assert third["source"] == "cache" and third["stale"] is True


def test_history_falls_back_to_local_data(seeded, fake_api, db):
    fake_api.overrides["/api/m/us-2-113/item/3371"] = lambda req: httpx.Response(503)
    res = history_service.get_item_history(db, "us-2-113", 3371, 24, fake_api.factory())
    assert res["source"] == "local" and res["local_hourly"] and res["stale"] is True
