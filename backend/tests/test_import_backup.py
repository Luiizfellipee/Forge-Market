"""Spreadsheet import (idempotent), backups (JSON round-trip, tamper detection) and migrations."""

import io
import json

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select, text

from app.models import Cooldown, FarmRoute, FarmRouteMaterial, FarmTask, Goal, MarketConfiguration, MaterialProfile, Recipe
from app.services import backup_service
from app.services.xlsx_import import import_spreadsheet
from tests.conftest import alembic_config


def _xlsx() -> bytes:
    """Build a synthetic farm workbook (invented data) in the format the importer understands."""
    wb = Workbook()
    chk = wb.active
    chk.title = "Checklist"
    chk.append(["01 / Rotina"])
    chk.append(["Rotina de teste"])
    chk.append([])
    chk.append(["Atividade", "Local / rota", "Minutos", "Status", "Instrução"])
    chk.append(["Estudo diário", "Qualquer lugar", 1, "Pendente", "Resgatar a cada 20h."])
    chk.append(["Transmute", "Alchemy", 1, "Pendente", "Um transmute por cooldown."])
    chk.append(["Mining rota A", "Un'Goro Crater", 45, "Pendente", "Ponto 1 → Ponto 2 → Ponto 3; Thorium."])
    chk.append(["Mining rota B", "Silithus / Felwood", 0, "Opcional", "Silithus: Thorium; Felwood: Arcane Crystal."])
    chk.append(["Vender excedentes", "AH", 5, "Pendente", "Anunciar o que sobrou."])

    rent = wb.create_sheet("Rentabilidade")
    rent.append(["02 / Rentabilidade"])
    rent.append(["Teste"])
    rent.append(["Taxa AH", 0.05, None, "Transmute", "Arcanite"])
    rent.append(["Receita / atividade", "Meta / dia", "Qtd. sugerida", "Custo unit. (g)", "Venda unit. (g)", "Lucro unit. (g)", "Custo total (g)", "Lucro diário (g)", "Sold 24h inicial", "Cooldown (h)", "Decisão", "Reagentes / notas"])
    rent.append(["Sulfuric Acid", 10, "=B5", "=1+1", "=1", "=1", "=1", "=1", 100, 0, "=1", "2x Pyrite, 1x Empty Vial"])
    rent.append(["Arcanite Bar", 1, "=B6", "=1+1", "=1", "=1", "=1", "=1", 50, 48, "=1", "1x Thorium Bar, 1x Arcane Crystal"])
    rent.append(["Undeath > Water", 1, "=B7", "=1+1", "=1", "=1", "=1", "=1", 80, 24, "=1", "1x Essence of Undeath"])
    rent.append(["Essence of Water", 0.5, "=B8", 0, "=1", "=1", 0, "=1", None, 24, "=1", "Estudo diário"])
    rent.append([])
    rent.append(["TOTAL / DIA", None, None, None, None, None, "=1", "=1"])

    mat = wb.create_sheet("Materiais")
    mat.append(["03 / Materiais"])
    mat.append(["Teste"])
    mat.append([])
    mat.append(["Item", "Origem", "AH / un. (g)", "Vendor / un. (g)", "Preço efetivo (g)", "Blizzard item ID", "Atualizado", "Status"])
    mat.append(["Pyrite", "Mining / AH", 0.1234, None, "=C5", None, "01/01/2026", "Teste"])
    mat.append(["Empty Vial", "Vendor", 0.001, 0.0004, "=C6", None, "01/01/2026", "Teste"])
    mat.append(["Thorium Ore", "Un'Goro Crater", None, None, "=C7", None, None, "Aguardando"])
    mat.append(["Arcane Crystal", "Silithus / Felwood", None, None, "=C8", None, None, "Aguardando"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


ENTITIES = (FarmRoute, FarmTask, Goal, Cooldown, MaterialProfile, FarmRouteMaterial)


def test_spreadsheet_import_is_idempotent_and_faithful(seeded, db):
    rep1 = import_spreadsheet(db, _xlsx())
    db.commit()
    assert rep1["unmatched"] == []
    counts = {m.__name__: db.scalar(select(func.count()).select_from(m)) for m in ENTITIES}
    rep2 = import_spreadsheet(db, _xlsx())
    db.commit()
    assert rep2["created"] == {}
    assert {m.__name__: db.scalar(select(func.count()).select_from(m)) for m in ENTITIES} == counts

    assert set(db.scalars(select(FarmRoute.name))) == {"Un'Goro Crater", "Silithus", "Felwood"}
    ungoro = db.scalar(select(FarmRoute).where(FarmRoute.name == "Un'Goro Crater"))
    assert ungoro.waypoints == ["Ponto 1", "Ponto 2", "Ponto 3"]
    assert ungoro.duration_minutes == 45 and ungoro.description == "Thorium."
    assert db.scalar(select(func.count()).select_from(FarmTask)) == 5
    assert db.scalar(select(FarmTask.kind).where(FarmTask.name == "Mining rota B")) == "optional"
    # materials are linked to the routes named in their origin column
    links = {(r, i) for r, i in db.execute(select(FarmRoute.name, FarmRouteMaterial.item_id).join(FarmRouteMaterial))}
    assert links == {("Un'Goro Crater", 10620), ("Silithus", 12363), ("Felwood", 12363)}

    transmute = db.scalar(select(Cooldown).where(Cooldown.name == "Transmute (Alchemy)"))
    assert transmute.duration_minutes == 48 * 60
    linked = {r.name: r.cooldown_minutes for r in db.scalars(select(Recipe).where(Recipe.cooldown_id == transmute.id))}
    assert linked == {"Transmute: Arcanite": 48 * 60, "Transmute: Undeath to Water": 24 * 60}
    assert db.scalar(select(Cooldown.duration_minutes).where(Cooldown.name == "Estudo diário")) == 20 * 60

    # old prices are reference only – never manual/current; vendor prices come from the API
    pyrite = db.get(MaterialProfile, 249391)
    assert pyrite.reference_price_copper == 1234 and pyrite.manual_price_copper is None
    assert "01/01/2026" in pyrite.reference_price_label
    assert any("Empty Vial" in w for w in rep1["warnings"])
    # sell-only rows are goals on items, not on the transmute recipe that also produces the item
    water = db.scalar(select(Goal).where(Goal.name == "Essence of Water"))
    assert water.recipe_id is None and water.item_id == 7080
    sulfuric = db.scalar(select(Goal).where(Goal.name == "Sulfuric Acid"))
    assert sulfuric.recipe_id is not None and float(sulfuric.target_qty) == 10
    assert float(db.scalar(select(MarketConfiguration.ah_fee_pct))) == 5.0


def test_import_respects_user_edits(seeded, db):
    import_spreadsheet(db, _xlsx())
    db.commit()
    task = db.scalar(select(FarmTask).where(FarmTask.name == "Mining rota A"))
    task.instructions = "minha instrução"
    db.commit()
    import_spreadsheet(db, _xlsx())
    db.commit()
    db.refresh(task)
    assert task.instructions == "minha instrução"


def test_import_rejects_invalid_files(seeded, db):
    from app.services.xlsx_import import ImportError_

    with pytest.raises(ImportError_):
        import_spreadsheet(db, b"not a zip")


def test_import_requires_catalog(db):
    from app.services.xlsx_import import ImportError_

    with pytest.raises(ImportError_, match="catálogo"):
        import_spreadsheet(db, _xlsx())


def test_json_backup_roundtrip_and_recipe_mapping(seeded, client, db):
    client.post("/api/farm/routes", json={"name": "Rota de teste", "waypoints": ["A", "B"], "material_ids": [10620]})
    rid = db.scalar(select(Recipe.id).where(Recipe.name == "Sulfuric Acid"))
    client.post("/api/favorites", json={"recipe_id": rid})
    client.post("/api/inventory", json={"item_id": 3371, "quantity": 7, "acquisition_cost_copper": 15})
    client.post("/api/materials", json={"name": "Meu Item", "manual_price_copper": 50})
    doc = client.get("/api/backup", params={"format": "json"}).json()
    assert doc["format"] == "forge-market-backup" and doc["checksum"]

    # wipe some user data, then restore
    client.delete("/api/favorites", params={"recipe_id": rid})
    db.execute(text("DELETE FROM inventory_item"))
    db.commit()
    r = client.post("/api/restore", files={"file": ("b.json", json.dumps(doc).encode(), "application/json")}, headers={"X-Forge-Confirm": "yes"})
    assert r.status_code == 200, r.text
    assert r.json()["safety_backup"].startswith("forge-safety")
    inv = client.get("/api/inventory").json()["items"]
    assert inv[0]["quantity"] == 7 and inv[0]["acquisition_cost_copper"] == 15
    favs = client.get("/api/favorites").json()["recipes"]
    assert favs[0]["recipe_id"] == rid
    assert db.scalar(select(func.count()).select_from(FarmRoute)) == 1
    # sequences were moved past restored ids: new rows still insert
    assert client.post("/api/farm/routes", json={"name": "Nova rota pós-restore"}).status_code == 201


def test_tampered_backup_is_rejected(seeded, client):
    doc = client.get("/api/backup/export").json()
    doc["data"]["user_setting"].append({"key": "display.theme", "value": "light", "updated_at": None})
    r = client.post("/api/restore", files={"file": ("b.json", json.dumps(doc).encode(), "application/json")}, headers={"X-Forge-Confirm": "yes"})
    assert r.status_code == 422 and "checksum" in r.json()["error"]["message"]
    r = client.post("/api/restore", files={"file": ("b.txt", b"hello", "text/plain")}, headers={"X-Forge-Confirm": "yes"})
    assert r.status_code == 422


def test_full_dump_validation(seeded):
    import pytest

    p = backup_service.backup_dir() / "fake.dump"
    p.write_bytes(b"NOTADUMP")
    with pytest.raises(backup_service.BackupError):
        backup_service.full_restore(p)


def test_migrations_downgrade_and_upgrade(engine):
    """Alembic round trip on a scratch schema (the main test schema is left untouched)."""
    from alembic import command
    from sqlalchemy import create_engine

    url = engine.url.render_as_string(hide_password=False)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS migtest CASCADE; CREATE SCHEMA migtest"))
    scratch = create_engine(url, connect_args={"options": "-csearch_path=migtest"})
    cfg = alembic_config(url)
    with scratch.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        tables = set(conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='migtest'")).scalars())
        assert {"item", "recipe", "recipe_ingredient", "market_snapshot", "market_item_stat", "cooldown", "sync_log"} <= tables
        command.downgrade(cfg, "base")
        left = set(conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='migtest'")).scalars())
        assert left <= {"alembic_version"}
        command.upgrade(cfg, "head")
    scratch.dispose()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA migtest CASCADE"))
