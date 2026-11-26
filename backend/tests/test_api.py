"""REST API tests (FastAPI TestClient + PostgreSQL)."""

from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture
def api(seeded, client):
    return client


def recipe_id(api, name):
    items = api.get("/api/recipes", params={"search": name}).json()["items"]
    return next(r["id"] for r in items if r["name"] == name)


def test_health_and_status(api):
    assert api.get("/api/health").json()["database"] is True
    st = api.get("/api/status").json()
    assert st["market"]["key"] == "us-2-113" and st["market"]["group_name"] == "PvP"
    assert st["snapshot"]["item_count"] > 0
    assert api.get("/api/about").json()["sources"][0]["url"] == "https://auctionhouse.tk.gg"


def test_markets_and_config_validation(api):
    data = api.get("/api/markets").json()
    assert len(data["markets"]) == 30
    g4 = next(g for g in data["groups"] if g["grp"] == 4)
    assert g4["confirmed"] is False  # community-inferred label
    r = api.put("/api/market/config", json={"region": "us", "grp": 3, "faction": "horde"})
    assert r.status_code == 200 and r.json()["market_key"] == "us-2-115"
    r = api.put("/api/market/config", json={"region": "us", "grp": 99, "faction": "horde"})
    assert r.status_code == 422
    r = api.put("/api/market/config", json={"region": "us", "grp": 1, "faction": "horde", "ah_fee_pct": 15})
    assert r.json()["ah_fee_pct"] == 15.0


def test_market_items_pagination_filters_sort(api):
    page = api.get("/api/market/items", params={"page_size": 10, "sort": "ask", "order": "desc"}).json()
    assert page["page_size"] == 10 and len(page["items"]) == 10 and page["total"] > 10
    asks = [i["stats"]["ask"] for i in page["items"] if i["stats"]["ask"] is not None]
    assert asks == sorted(asks, reverse=True)
    by_id = api.get("/api/market/items", params={"search": "3371"}).json()
    assert any(i["id"] == 3371 for i in by_id["items"])
    by_name = api.get("/api/market/items", params={"search": "vial"}).json()
    assert all("vial" in i["name"].lower() for i in by_name["items"])
    nc = api.get("/api/market/items", params={"commodity": False}).json()
    assert nc["items"] and all(i["stats"]["sales_confidence"] == "estimated_only" for i in nc["items"])
    prof = api.get("/api/professions").json()["professions"]
    alch = next(p for p in prof if p["name"] == "Alchemy")
    assert api.get("/api/market/items", params={"profession_id": alch["id"]}).json()["total"] > 0
    assert api.get("/api/market/categories").json()["classes"]


def test_item_detail_shows_confirmed_vs_estimated(api):
    d = api.get("/api/market/items/249391").json()  # Pyrite
    st = d["stats"]
    assert st["vol24"] is None or st["sure24"] is None or st["estimated24"] == st["vol24"] - st["sure24"]
    assert any(u["name"] == "Sulfuric Acid" for u in d["used_in"])
    assert api.get("/api/market/items/999999999").status_code == 404


def test_item_history_and_compare(api):
    h = api.get("/api/market/items/2589/history", params={"hours": 48}).json()
    assert h["source"] in ("api", "cache") and h["hourly"] and h["daily"] and h["book"]
    c = api.get("/api/market/items/2589/compare").json()
    assert len(c["markets"]) == 30


def test_professions_and_recipes(api):
    profs = api.get("/api/professions").json()["professions"]
    assert {"Alchemy", "Mining"} <= {p["name"] for p in profs}
    alch = next(p for p in profs if p["name"] == "Alchemy")
    assert alch["recipes"] > 0 and alch["profitable"] + alch["losing"] <= alch["recipes"]
    detail = api.get(f"/api/professions/{alch['id']}").json()
    assert detail["categories"]
    rid = recipe_id(api, "Sulfuric Acid")
    r = api.get(f"/api/recipes/{rid}").json()
    assert {i["name"] for i in r["ingredients"]} == {"Pyrite", "Empty Vial"}
    vial = next(i for i in r["ingredients"] if i["name"] == "Empty Vial")
    assert vial["vendor_price"] == 20 and vial["unit_price"] <= 20  # cheapest buy channel
    prof_list = api.get("/api/recipes", params={"status": "profitable", "sort": "profit", "order": "desc"}).json()
    profits = [x["profit"]["profit_unit"] for x in prof_list["items"]]
    assert all(p > 0 for p in profits) and profits == sorted(profits, reverse=True)
    assert api.get("/api/recipes", params={"status": "no_product"}).json()["total"] >= 1


def test_manual_recipe_crud(api):
    body = {"name": "Teste Manual", "profession": "Alchemy", "yield_qty": 2, "product_item_id": 249410, "ingredients": [{"item_id": 249391, "quantity": 3}]}
    r = api.post("/api/recipes", json=body)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["source"] == "manual" and r.json()["profit"] is not None
    body["ingredients"].append({"item_id": 249391, "quantity": 1})
    assert api.post("/api/recipes", json=body).status_code == 422  # duplicated ingredient
    body["ingredients"] = [{"item_id": 3371, "quantity": 1}]
    assert api.put(f"/api/recipes/{rid}", json=body).json()["ingredients"][0]["item_id"] == 3371
    assert api.delete(f"/api/recipes/{rid}").status_code == 204
    api_rid = recipe_id(api, "Sulfuric Acid")
    assert api.delete(f"/api/recipes/{api_rid}").status_code == 409
    assert api.put(f"/api/recipes/{api_rid}", json={"notes": "minha nota"}).json()["notes"] == "minha nota"


def test_crafting_calculator(api):
    rid = recipe_id(api, "Sulfuric Acid")
    r = api.post("/api/crafting/calculate", json={"recipe_id": rid, "quantity": 20, "manual_price_copper": 2000, "target_price_copper": 1500})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["crafts"] == 20 and d["complete"]
    ask = next(s for s in d["scenarios"] if s["key"] == "ask")
    manual = next(s for s in d["scenarios"] if s["key"] == "manual")
    assert manual["net_revenue"] == 38000 and manual["fee"] == 2000
    assert manual["profit"] == 38000 - d["costs"]["replacement"]
    assert next(s for s in d["scenarios"] if s["key"] == "target")["available"]
    assert ask["margin_pct"] is not None and d["craft_vs_sell"]["recommendation"] in ("craft", "sell_materials")
    # inventory reduces cash outlay but not the economic (replacement) cost
    api.post("/api/inventory", json={"item_id": 249391, "quantity": 40, "acquisition_cost_copper": 100})
    d2 = api.post("/api/crafting/calculate", json={"recipe_id": rid, "quantity": 20}).json()
    assert d2["costs"]["replacement"] == d["costs"]["replacement"]
    assert d2["costs"]["cash_outlay"] < d["costs"]["cash_outlay"]
    assert d2["costs"]["historical"] != d2["costs"]["replacement"]
    # manual ingredient price override
    d3 = api.post("/api/crafting/calculate", json={"recipe_id": rid, "quantity": 1, "use_inventory": False, "ingredient_prices": {"249391": 1, "3371": 1}}).json()
    assert d3["costs"]["replacement"] == 3
    assert api.post("/api/crafting/calculate", json={"recipe_id": rid, "quantity": 0}).status_code == 422


def test_opportunities_and_dashboard(api):
    opp = api.get("/api/crafting/opportunities", params={"sort": "profit"}).json()
    assert all(o["profit_unit"] > 0 for o in opp["items"])
    vals = [o["profit_unit"] for o in opp["items"]]
    assert vals == sorted(vals, reverse=True)
    d = api.get("/api/dashboard").json()
    k = d["kpis"]
    assert k["items_monitored"] > 0 and k["recipes_total"] >= k["recipes_profitable"] + k["recipes_losing"]


def test_favorites(api):
    assert api.post("/api/favorites", json={"item_id": 3371}).status_code == 201
    assert api.post("/api/favorites", json={"item_id": 3371}).status_code == 201  # idempotent
    assert api.post("/api/favorites", json={"item_id": 3371, "recipe_id": 1}).status_code == 422
    favs = api.get("/api/favorites").json()
    assert len(favs["items"]) == 1
    assert api.get("/api/market/items", params={"favorites": True}).json()["total"] == 1
    assert api.delete("/api/favorites", params={"item_id": 3371}).status_code == 204
    assert api.get("/api/favorites").json()["items"] == []


def test_materials_inventory_shopping_alerts(api):
    mats = api.get("/api/materials", params={"search": "Pyrite"}).json()
    p = mats["items"][0]["prices"]
    assert p["effective_buy"] is not None
    custom = api.post("/api/materials", json={"name": "Item Customizado X", "manual_price_copper": 1234}).json()
    assert custom["item"]["id"] < 0 and custom["item"]["is_custom"]
    assert api.post("/api/materials", json={"name": "Pyrite"}).status_code == 409
    upd = api.put("/api/materials/249391", json={"manual_price_copper": 999, "origin": "Hyjal"}).json()
    assert upd["profile"]["manual_price_copper"] == 999 and upd["prices"]["effective_buy"] == 999
    # inventory add mode keeps a weighted average cost
    api.post("/api/inventory", json={"item_id": 3371, "quantity": 10, "acquisition_cost_copper": 10, "mode": "set"})
    inv = api.post("/api/inventory", json={"item_id": 3371, "quantity": 10, "acquisition_cost_copper": 30, "mode": "add"}).json()
    assert inv["quantity"] == 20 and inv["acquisition_cost_copper"] == 20
    assert api.post("/api/inventory", json={"item_id": 3371, "quantity": -1}).status_code == 422
    listing = api.get("/api/inventory").json()
    assert listing["totals"]["historical_value"]["value"] == 400
    # shopping list from a recipe subtracts inventory
    rid = recipe_id(api, "Sulfuric Acid")
    sl = api.post("/api/shopping-lists/from-recipe", json={"recipe_id": rid, "quantity": 20}).json()
    lines = {i["name"]: i["quantity"] for i in sl["items"]}
    assert lines["Pyrite"] == 40 and "Empty Vial" not in lines  # 20 vials already owned
    row = sl["items"][0]
    assert api.put(f"/api/shopping-lists/{sl['id']}/items/{row['id']}", json={"purchased": True}).json()["items"][0]["purchased"]
    # alerts
    a = api.post("/api/alerts", json={"item_id": 249391, "condition": "above", "threshold_copper": 1}).json()
    assert a["triggered"] is True
    assert api.post("/api/alerts", json={"item_id": 249391, "condition": "sideways", "threshold_copper": 1}).status_code == 422


def test_farm_routes_tasks_checklist_activities_goals(api):
    route = api.post("/api/farm/routes", json={"name": "Rota Teste", "waypoints": ["A", "B"], "duration_minutes": 30, "material_ids": [10620]}).json()
    assert route["materials"][0]["item_id"] == 10620
    assert api.post("/api/farm/routes", json={"name": "Rota Teste"}).status_code == 409  # unique name
    t = api.post("/api/farm/tasks", json={"name": "Farm", "minutes": 30, "route_id": route["id"]}).json()
    api.post("/api/farm/tasks", json={"name": "Opcional", "kind": "optional"})
    ck = api.get("/api/farm/checklist").json()
    assert ck["progress"] == {"done": 0, "total": 1, "pct": 0.0, "planned_minutes": 30}
    api.put(f"/api/farm/checklist/{t['id']}", json={"status": "done"})
    assert api.get("/api/farm/checklist").json()["progress"]["pct"] == 100.0
    # yesterday is independent (daily reset)
    yesterday = (datetime.now().date() - timedelta(days=1)).isoformat()
    assert api.get("/api/farm/checklist", params={"day": yesterday}).json()["progress"]["done"] == 0
    act = api.post("/api/farm/activities", json={"route_id": route["id"], "duration_minutes": 60, "items": [{"item_id": 10620, "quantity": 30}]}).json()
    assert act["items"][0]["quantity"] == 30
    stats = api.get("/api/farm/routes").json()["routes"][0]["stats"]
    assert stats["sessions"] == 1 and stats["units_per_hour"]["10620"] == 30.0
    m = api.get("/api/materials/10620").json()
    assert m["farm"]["units_per_hour"] == 30.0
    g = api.post("/api/farm/goals", json={"name": "Meta", "target_qty": 20}).json()
    g = api.post(f"/api/farm/goals/{g['id']}/progress", json={"quantity": 5}).json()
    assert g["progress"] == 5 and g["pct"] == 25.0


def test_cooldowns_shared_and_recipe_duration(api):
    arc = recipe_id(api, "Transmute: Arcanite")
    utw = recipe_id(api, "Transmute: Undeath to Water")
    api.put(f"/api/recipes/{utw}", json={"cooldown_minutes": 23 * 60})
    cd = api.post("/api/cooldowns", json={"name": "Transmute", "duration_minutes": 47 * 60, "profession": "Alchemy", "recipe_ids": [arc, utw]}).json()
    assert {r["id"] for r in cd["recipes"]} == {arc, utw} and cd["ready"]
    used_at = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    after = api.post(f"/api/cooldowns/{cd['id']}/use", json={"used_at": used_at, "recipe_id": utw}).json()
    assert after["ready"] is False and after["last_duration_minutes"] == 23 * 60
    assert 21 * 3600 < after["remaining_seconds"] <= 22 * 3600
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert api.post(f"/api/cooldowns/{cd['id']}/use", json={"used_at": future}).status_code == 422
    assert api.get(f"/api/cooldowns/{cd['id']}/usages").json()["usages"]
    assert api.post(f"/api/cooldowns/{cd['id']}/reset").json()["ready"] is True
    # cooldown caps the daily potential of linked recipes
    p = api.get(f"/api/recipes/{arc}").json()["profit"]
    assert p["max_daily_units"] == pytest.approx(round(1440 / (47 * 60), 2))


def test_settings_validation_and_recompute(api):
    s = api.get("/api/settings").json()
    assert s["settings"]["pricing.buy_strategy"] == "ask"
    r = api.put("/api/settings", json={"changes": {"pricing.sell_strategy": "median"}})
    assert r.status_code == 200 and r.json()["recomputed"] is not None
    assert api.put("/api/settings", json={"changes": {"pricing.sell_strategy": "random"}}).status_code == 422
    assert api.put("/api/settings", json={"changes": {"unknown.key": 1}}).status_code == 422


def test_security_guards(api):
    r = api.post("/api/favorites", json={"item_id": 3371}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = api.post("/api/favorites", json={"item_id": 3371}, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 201
    r = api.post("/api/restore", files={"file": ("x.json", b"{}", "application/json")})
    assert r.status_code == 428  # confirmation header required
    r = api.get("/api/health", headers={"Host": "attacker.example"})
    assert r.status_code == 400  # DNS-rebinding protection


def test_error_format(api):
    r = api.get("/api/recipes/999999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = api.get("/api/market/items", params={"page_size": 5000})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
