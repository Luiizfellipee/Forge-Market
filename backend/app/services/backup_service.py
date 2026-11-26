"""Backups.

* JSON export/import of every user-owned table (settings, favorites, inventory, shopping lists,
  materials, alerts, farm, goals, cooldowns, manual recipes, custom items, and the user-editable
  fields of API recipes). Market data is excluded: it is re-downloadable.
  The file carries a format tag, schema revision and a SHA-256 checksum that is verified on import.
* Full database dump (pg_dump custom format) and restore (pg_restore).
* Every restore first writes a safety backup to the backups volume.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Integer, inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Cooldown,
    CooldownUsage,
    FarmActivity,
    FarmActivityItem,
    FarmRoute,
    FarmRouteMaterial,
    FarmTask,
    FarmTaskLog,
    Favorite,
    Goal,
    GoalProgress,
    InventoryItem,
    Item,
    MarketConfiguration,
    MaterialProfile,
    PriceAlert,
    Profession,
    Recipe,
    RecipeIngredient,
    ShoppingList,
    ShoppingListItem,
    UserSetting,
)

FORMAT = "forge-market-backup"
VERSION = 1

# Insert order respects foreign keys; deletion uses the reverse order.
USER_TABLES = [
    UserSetting,
    MarketConfiguration,
    Cooldown,
    CooldownUsage,
    FarmRoute,
    FarmRouteMaterial,
    FarmTask,
    FarmTaskLog,
    FarmActivity,
    FarmActivityItem,
    Goal,
    GoalProgress,
    MaterialProfile,
    InventoryItem,
    ShoppingList,
    ShoppingListItem,
    PriceAlert,
    Favorite,
]


class BackupError(ValueError):
    pass


def _jsonable(v: Any) -> Any:
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def _row(obj: Any) -> dict:
    return {c.key: _jsonable(getattr(obj, c.key)) for c in inspect(obj).mapper.column_attrs}


def checksum(data: dict) -> str:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def schema_revision(session: Session) -> str | None:
    try:
        return session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001
        return None


def export_user_data(session: Session) -> dict:
    data: dict[str, list] = {}
    for model in USER_TABLES:
        data[model.__tablename__] = [_row(o) for o in session.scalars(select(model))]
    # Manual recipes and custom items are user data too
    manual = session.scalars(select(Recipe).where(Recipe.source == "manual")).all()
    data["custom_items"] = [_row(i) for i in session.scalars(select(Item).where(Item.is_custom.is_(True)))]
    data["manual_recipes"] = [
        {**_row(r), "profession_name": r.profession.name, "ingredients": [_row(i) for i in r.ingredients]} for r in manual
    ]
    # User-editable fields of API recipes, keyed by Blizzard recipe id
    data["recipe_overrides"] = [
        {"external_id": r.external_id, "cooldown_id": r.cooldown_id, "cooldown_minutes": r.cooldown_minutes, "notes": r.notes, "is_active": r.is_active}
        for r in session.scalars(
            select(Recipe).where(
                Recipe.source == "api",
                (Recipe.cooldown_id.is_not(None)) | (Recipe.cooldown_minutes.is_not(None)) | (Recipe.notes.is_not(None)) | (Recipe.is_active.is_(False)),
            )
        )
    ]
    # Internal recipe ids differ between databases: export the Blizzard id for every referenced recipe
    rec_refs = {r["recipe_id"] for t in ("favorite", "goal", "cooldown_usage") for r in data.get(t, []) if r.get("recipe_id") is not None}
    data["recipe_external_ids"] = {
        str(i): e for i, e in session.execute(select(Recipe.id, Recipe.external_id).where(Recipe.id.in_(rec_refs)))
    }
    # Names of every referenced Blizzard item so a restore into an empty catalog keeps working
    referenced: set[int] = set()
    for table in ("material_profile", "inventory_item", "shopping_list_item", "price_alert", "favorite", "farm_route_material", "farm_activity_item", "goal"):
        for r in data.get(table, []):
            if r.get("item_id") is not None:
                referenced.add(r["item_id"])
    for r in data["manual_recipes"]:
        referenced.update(i["item_id"] for i in r["ingredients"])
        if r.get("product_item_id"):
            referenced.add(r["product_item_id"])
    data["item_refs"] = [
        {"id": i.id, "name": i.name, "quality": i.quality, "icon_url": i.icon_url, "item_class": i.item_class}
        for i in session.scalars(select(Item).where(Item.id.in_(referenced), Item.is_custom.is_(False)))
    ]
    return {
        "format": FORMAT,
        "version": VERSION,
        "schema_revision": schema_revision(session),
        "app_version": get_settings().app_version,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "checksum": checksum(data),
        "data": data,
    }


def validate_backup(doc: Any) -> dict:
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise BackupError("arquivo não é um backup do Forge Market")
    if doc.get("version") != VERSION:
        raise BackupError(f"versão de backup não suportada: {doc.get('version')}")
    data = doc.get("data")
    if not isinstance(data, dict):
        raise BackupError("backup sem seção 'data'")
    if doc.get("checksum") != checksum(data):
        raise BackupError("checksum inválido – o arquivo foi alterado ou está corrompido")
    for model in USER_TABLES:
        rows = data.get(model.__tablename__, [])
        if not isinstance(rows, list):
            raise BackupError(f"tabela {model.__tablename__} inválida")
        allowed = {c.key for c in inspect(model).column_attrs}
        for r in rows:
            if not isinstance(r, dict) or set(r) - allowed:
                raise BackupError(f"colunas desconhecidas em {model.__tablename__}: {sorted(set(r) - allowed) if isinstance(r, dict) else r}")
    return data


def _coerce(model: Any, row: dict) -> dict:
    out = {}
    cols = {c.key: c for c in inspect(model).column_attrs}
    for k, v in row.items():
        col = cols[k].columns[0]
        pytype = None
        try:
            pytype = col.type.python_type
        except NotImplementedError:
            pass
        if v is not None and pytype is datetime and isinstance(v, str):
            v = datetime.fromisoformat(v)
        elif v is not None and pytype is date and isinstance(v, str):
            v = date.fromisoformat(v)
        elif v is not None and pytype is Decimal:
            v = Decimal(str(v))
        out[k] = v
    return out


RECIPE_REF_TABLES = {"favorite", "goal", "cooldown_usage"}


def import_user_data(session: Session, doc: dict) -> dict:
    """Replace all user data with the backup content in the caller's transaction."""
    data = validate_backup(doc)
    counts: dict[str, int] = {}
    recipe_ext: dict[str, int | None] = {str(k): v for k, v in (data.get("recipe_external_ids") or {}).items()}

    # 1. make sure referenced items exist
    for ref in data.get("item_refs", []):
        if session.get(Item, ref["id"]) is None:
            session.add(Item(id=ref["id"], name=ref.get("name") or f"Item {ref['id']}", quality=ref.get("quality"), icon_url=ref.get("icon_url"), item_class=ref.get("item_class")))
    session.flush()

    # 2. wipe user tables (reverse FK order), manual recipes and unused custom items
    session.execute(text("UPDATE recipe SET cooldown_id = NULL, cooldown_minutes = NULL, notes = NULL, is_active = TRUE WHERE source = 'api'"))
    for model in reversed(USER_TABLES):
        session.execute(model.__table__.delete())
    session.execute(text("DELETE FROM recipe WHERE source = 'manual'"))
    session.flush()
    session.execute(text("DELETE FROM item WHERE is_custom AND id NOT IN (SELECT item_id FROM recipe_ingredient) AND id NOT IN (SELECT product_item_id FROM recipe WHERE product_item_id IS NOT NULL)"))
    for ci in data.get("custom_items", []):
        if session.get(Item, ci["id"]) is None:
            session.add(Item(**_coerce(Item, {k: v for k, v in ci.items() if k not in ("created_at", "updated_at")})))
    session.flush()

    # 3. cooldowns first (manual recipes and recipe overrides point at them)
    cd_rows = [_coerce(Cooldown, r) for r in data.get("cooldown", [])]
    if cd_rows:
        session.execute(Cooldown.__table__.insert(), cd_rows)
    counts["cooldown"] = len(cd_rows)
    session.flush()

    # 4. manual recipes -> map old ids to new ids
    recipe_map: dict[int, int] = {}
    for r in data.get("manual_recipes", []):
        prof = session.scalar(select(Profession).where(Profession.name == r["profession_name"]))
        if prof is None:
            from app.services.catalog_service import slugify

            prof = Profession(name=r["profession_name"], slug=f"{slugify(r['profession_name'])}-custom")
            session.add(prof)
            session.flush()
        rec = Recipe(
            name=r["name"],
            profession_id=prof.id,
            category=r.get("category"),
            product_item_id=r.get("product_item_id"),
            yield_qty=Decimal(str(r.get("yield_qty") or 1)),
            source="manual",
            is_active=r.get("is_active", True),
            cooldown_id=r.get("cooldown_id"),
            cooldown_minutes=r.get("cooldown_minutes"),
            notes=r.get("notes"),
        )
        rec.ingredients = [RecipeIngredient(item_id=i["item_id"], quantity=Decimal(str(i["quantity"]))) for i in r.get("ingredients", [])]
        session.add(rec)
        session.flush()
        recipe_map[int(r["id"])] = rec.id
    counts["manual_recipes"] = len(recipe_map)
    # API recipes are matched by Blizzard recipe id
    ext_ids = [v for v in recipe_ext.values() if v is not None]
    by_ext = {e: i for i, e in session.execute(select(Recipe.id, Recipe.external_id).where(Recipe.external_id.in_(ext_ids)))} if ext_ids else {}
    for old, ext in recipe_ext.items():
        if ext is not None and ext in by_ext:
            recipe_map[int(old)] = by_ext[ext]

    # 5. remaining user tables, translating recipe references
    dropped = 0
    for model in USER_TABLES:
        if model is Cooldown:
            continue
        rows = []
        for raw in data.get(model.__tablename__, []):
            r = _coerce(model, raw)
            if model.__tablename__ in RECIPE_REF_TABLES and r.get("recipe_id") is not None:
                new_id = recipe_map.get(int(r["recipe_id"]))
                if new_id is None:
                    if model is Favorite:
                        dropped += 1
                        continue
                r["recipe_id"] = new_id
            rows.append(r)
        if rows:
            session.execute(model.__table__.insert(), rows)
        counts[model.__tablename__] = len(rows)
        session.flush()
    counts["dropped_unresolved_favorites"] = dropped

    # 6. API recipe overrides
    applied = 0
    for o in data.get("recipe_overrides", []):
        rec = session.scalar(select(Recipe).where(Recipe.external_id == o["external_id"]))
        if rec is not None:
            rec.cooldown_id, rec.cooldown_minutes, rec.notes, rec.is_active = o.get("cooldown_id"), o.get("cooldown_minutes"), o.get("notes"), o.get("is_active", True)
            applied += 1
    counts["recipe_overrides"] = applied
    session.flush()

    # 7. move sequences past restored ids
    for model in USER_TABLES + [Recipe, RecipeIngredient]:
        table = model.__tablename__
        pk = list(model.__table__.primary_key.columns)
        if len(pk) == 1 and isinstance(pk[0].type, Integer) and pk[0].autoincrement is not False and table != "item":
            seq = session.execute(text(f"SELECT pg_get_serial_sequence('{table}', '{pk[0].name}')")).scalar()
            if seq:
                session.execute(text(f"SELECT setval('{seq}', COALESCE((SELECT MAX({pk[0].name}) FROM {table}), 0) + 1, false)"))
    if session.scalar(select(MarketConfiguration.id).where(MarketConfiguration.is_active.is_(True))) is None:
        from app.services.settings_service import ensure_market_configuration

        ensure_market_configuration(session)
    session.flush()
    return counts


# ---------------------------------------------------------------- files / full dumps


def backup_dir() -> Path:
    p = Path(get_settings().backup_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def write_json_backup(session: Session, prefix: str = "forge-userdata") -> Path:
    path = backup_dir() / f"{prefix}-{stamp()}.json"
    path.write_text(json.dumps(export_user_data(session), ensure_ascii=False), encoding="utf-8")
    return path


def _pg_env_and_url() -> tuple[dict, str]:
    url = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://")
    return dict(os.environ), url


def full_dump(prefix: str = "forge-full") -> Path:
    env, url = _pg_env_and_url()
    path = backup_dir() / f"{prefix}-{stamp()}.dump"
    proc = subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--file", str(path), url], env=env, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise BackupError(f"pg_dump falhou: {proc.stderr.strip()[:500]}")
    return path


def full_restore(path: Path) -> str:
    with path.open("rb") as fh:
        if fh.read(5) != b"PGDMP":
            raise BackupError("arquivo não é um dump do PostgreSQL (formato custom)")
    env, url = _pg_env_and_url()
    listing = subprocess.run(["pg_restore", "--list", str(path)], env=env, capture_output=True, text=True, timeout=120)
    if listing.returncode != 0 or "TABLE DATA public item" not in listing.stdout:
        raise BackupError("dump inválido ou não pertence ao Forge Market")
    proc = subprocess.run(
        ["pg_restore", "--clean", "--if-exists", "--no-owner", "--single-transaction", "--dbname", url, str(path)],
        env=env,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if proc.returncode != 0:
        raise BackupError(f"pg_restore falhou: {proc.stderr.strip()[:800]}")
    return proc.stderr.strip()


def list_backups() -> list[dict]:
    out = []
    for p in sorted(backup_dir().glob("forge-*"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(), "kind": "json" if p.suffix == ".json" else "dump"})
    return out
