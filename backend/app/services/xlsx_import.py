"""Idempotent importer for farm-planning spreadsheets (.xlsx with sheets Checklist, Rentabilidade, Materiais).

Principles
* Columns are located by header text, not position, so moved columns still import.
* Re-running never duplicates: routes/tasks/goals/cooldowns carry an ``import_key``; material
  profiles are keyed by item id; route materials are unique per (route, item).
* Spreadsheet formulas are NOT imported as rules – the app has its own engine.
* Prices from the sheet are stored only as *historical reference* (with their date), never as
  current or manual prices. Vendor prices always come from the API.
* User edits win: on re-import, text fields already filled in the app are not overwritten.
* Market-wide settings (AH fee) are applied only on the first successful import.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.money import gold_to_copper
from app.models import (
    Cooldown,
    FarmRoute,
    FarmRouteMaterial,
    FarmTask,
    Goal,
    Item,
    MaterialProfile,
    Recipe,
    SyncLog,
)
from app.services import settings_service

MAX_ROWS = 2000
NON_PLACE_LOCATIONS = {"api blizzard", "onde estiver", "alchemy", "ah / vendor", "forge", "ah horde", "ah alliance", "ah", "vendor"}
ROUTE_NAME_PATTERN = re.compile(r"mining|herbalism|herb|skinning|farm|rota|route|pyrite", re.I)
NON_ROUTE_ORIGINS = {"ah", "vendor", "produto", "dedicated study", "mining", "ah / vendor"}


class ImportError_(ValueError):
    pass


def norm(text: Any) -> str:
    if text is None:
        return ""
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    s = s.replace("’", "'")
    return re.sub(r"\s+", " ", s).strip().lower()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(text)).strip("-")[:100]


def to_decimal(v: Any) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        return Decimal(str(v))
    if isinstance(v, str) and not v.startswith("="):
        try:
            return Decimal(v.replace(",", ".").strip())
        except InvalidOperation:
            return None
    return None


@dataclass
class Report:
    created: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    unchanged: dict[str, int] = field(default_factory=dict)
    unmatched: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sheets: list[str] = field(default_factory=list)

    def bump(self, kind: str, entity: str) -> None:
        d = getattr(self, kind)
        d[entity] = d.get(entity, 0) + 1

    def as_dict(self) -> dict:
        return {
            "created": self.created,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "unmatched": self.unmatched,
            "warnings": self.warnings,
            "sheets": self.sheets,
        }


def _sheet(wb, name: str):
    for ws in wb.worksheets:
        if norm(ws.title) == norm(name):
            return ws
    return None


def _table(ws, required_header: str) -> tuple[dict[str, int], list[tuple]]:
    """Locate the header row containing ``required_header`` and return (column map, data rows until a blank row)."""
    header_row = None
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 50), values_only=True):
        if any(norm(c) == norm(required_header) for c in row):
            header_row = row
            break
    if header_row is None:
        raise ImportError_(f"cabeçalho '{required_header}' não encontrado na aba {ws.title}")
    cols = {norm(c): i for i, c in enumerate(header_row) if c is not None}
    rows = []
    started = False
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, MAX_ROWS), values_only=True):
        if not started:
            if row == header_row:
                started = True
            continue
        if all(c is None or (isinstance(c, str) and not c.strip()) for c in row):
            if rows:
                break
            continue
        rows.append(row)
    return cols, rows


def _get(row: tuple, cols: dict[str, int], *names: str) -> Any:
    for n in names:
        i = cols.get(norm(n))
        if i is not None and i < len(row):
            v = row[i]
            if isinstance(v, str) and v.startswith("="):
                return None  # formula – the app recomputes everything itself
            return v
    return None


def _set_if_empty(obj: Any, attr: str, value: Any) -> bool:
    if value in (None, "") or getattr(obj, attr) not in (None, "", []):
        return False
    setattr(obj, attr, value)
    return True


class SpreadsheetImporter:
    def __init__(self, session: Session) -> None:
        self.s = session
        self.r = Report()
        self.items_by_name: dict[str, Item] = {}
        self.price_date: str | None = None

    # ------------------------------------------------------------------ entry
    def run(self, content: bytes) -> dict:
        if not content.startswith(b"PK"):
            raise ImportError_("arquivo não é um .xlsx válido")
        try:
            wb = load_workbook(io.BytesIO(content), data_only=False, read_only=False)
        except Exception as exc:  # noqa: BLE001
            raise ImportError_(f"não foi possível ler a planilha: {exc}") from exc
        catalog_size = self.s.scalar(select(func.count()).select_from(Item).where(Item.is_custom.is_(False))) or 0
        if catalog_size == 0:
            raise ImportError_("catálogo de itens vazio – sincronize as receitas/mercado antes de importar a planilha")
        for it in self.s.scalars(select(Item).where(Item.is_custom.is_(False))):
            self.items_by_name.setdefault(norm(it.name), it)
        first_import = self.s.scalar(select(SyncLog.id).where(SyncLog.kind == "import", SyncLog.status == "success").limit(1)) is None

        ws_mat = _sheet(wb, "Materiais")
        ws_chk = _sheet(wb, "Checklist")
        ws_rent = _sheet(wb, "Rentabilidade")
        if not any((ws_mat, ws_chk, ws_rent)):
            raise ImportError_("nenhuma das abas esperadas (Checklist, Rentabilidade, Materiais) foi encontrada")

        mat_rows: list[dict] = []
        if ws_mat is not None:
            self.r.sheets.append(ws_mat.title)
            mat_rows = self._read_materials(ws_mat)
        cooldowns: dict[str, Cooldown] = {}
        routes: list[FarmRoute] = []
        if ws_chk is not None:
            self.r.sheets.append(ws_chk.title)
            routes, cooldowns = self._import_checklist(ws_chk)
        if ws_rent is not None:
            self.r.sheets.append(ws_rent.title)
            self._import_rentabilidade(ws_rent, cooldowns, first_import)
        if mat_rows:
            self._import_materials(mat_rows, routes)
        self.s.flush()
        self.r.warnings.append(
            "Preços da planilha foram guardados apenas como referência histórica"
            + (f" ({self.price_date})" if self.price_date else "")
            + "; os cálculos usam o mercado atual."
        )
        return self.r.as_dict()

    # ------------------------------------------------------------------ helpers
    def item(self, name: str) -> Item | None:
        return self.items_by_name.get(norm(name))

    def _cooldown(self, key: str, name: str, minutes: int, profession: str | None, notes: str | None) -> Cooldown:
        cd = self.s.scalar(select(Cooldown).where(Cooldown.import_key == key))
        if cd is None:
            cd = self.s.scalar(select(Cooldown).where(func.lower(Cooldown.name) == name.lower()))
            if cd is not None and cd.import_key is None:
                cd.import_key = key
        if cd is None:
            cd = Cooldown(name=name, duration_minutes=minutes, profession=profession, notes=notes, import_key=key)
            self.s.add(cd)
            self.s.flush()
            self.r.bump("created", "cooldowns")
        else:
            changed = _set_if_empty(cd, "profession", profession) | _set_if_empty(cd, "notes", notes)
            self.r.bump("updated" if changed else "unchanged", "cooldowns")
        return cd

    # ------------------------------------------------------------------ Checklist
    def _import_checklist(self, ws) -> tuple[list[FarmRoute], dict[str, Cooldown]]:
        cols, rows = _table(ws, "Atividade")
        routes: list[FarmRoute] = []
        cooldowns: dict[str, Cooldown] = {}
        for order, row in enumerate(rows):
            name = _get(row, cols, "Atividade")
            if not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            location = (_get(row, cols, "Local / rota") or "").strip() if isinstance(_get(row, cols, "Local / rota"), str) else None
            minutes_raw = to_decimal(_get(row, cols, "Minutos"))
            minutes = int(minutes_raw) if minutes_raw is not None else None
            status = norm(_get(row, cols, "Status"))
            instr = _get(row, cols, "Instrução", "Instrucao")
            instr = instr.strip() if isinstance(instr, str) else None
            kind = "optional" if status == "opcional" else "daily"

            # cooldown described in the instructions ("a cada 23h")
            cd = None
            m = re.search(r"a cada\s*(\d+)\s*h", instr or "", re.I)
            if m:
                cd = self._cooldown(f"xlsx:cooldown:{slug(name)}", name, int(m.group(1)) * 60, None, instr)
                cooldowns[norm(name)] = cd

            route = None
            if location and norm(location) not in NON_PLACE_LOCATIONS and ROUTE_NAME_PATTERN.search(name):
                created = self._routes_from_row(name, location, minutes, instr)
                routes.extend(created)
                route = created[0] if created else None

            key = f"xlsx:task:{slug(name)}"
            task = self.s.scalar(select(FarmTask).where(FarmTask.import_key == key))
            if task is None:
                task = FarmTask(
                    name=name,
                    location=location,
                    minutes=minutes,
                    instructions=instr,
                    kind=kind,
                    sort_order=order,
                    route_id=route.id if route else None,
                    cooldown_id=cd.id if cd else None,
                    import_key=key,
                )
                self.s.add(task)
                self.r.bump("created", "tasks")
            else:
                changed = _set_if_empty(task, "location", location) | _set_if_empty(task, "instructions", instr)
                if route and task.route_id is None:
                    task.route_id = route.id
                    changed = True
                if cd and task.cooldown_id is None:
                    task.cooldown_id = cd.id
                    changed = True
                self.r.bump("updated" if changed else "unchanged", "tasks")
            self.s.flush()
            if name.lower() == "transmute":
                cooldowns["__transmute_task__"] = task  # type: ignore[assignment]
        return routes, cooldowns

    def _routes_from_row(self, name: str, location: str, minutes: int | None, instr: str | None) -> list[FarmRoute]:
        zones = [z.strip() for z in location.split("/") if z.strip()]
        segments: dict[str, str] = {}
        for part in (instr or "").split(";"):
            if ":" in part:
                z, desc = part.split(":", 1)
                segments[norm(z)] = desc.strip().rstrip(".")
        per_zone = len(zones) > 1 and all(norm(z) in segments for z in zones)
        specs: list[tuple[str, str | None, list[str]]] = []
        if per_zone:
            for z in zones:
                specs.append((z, segments[norm(z)], []))
        else:
            waypoints: list[str] = []
            description = instr
            if instr and "→" in instr:
                first, _, rest = instr.partition(";")
                waypoints = [w.strip() for w in first.split("→") if w.strip()]
                description = rest.strip() or None
            specs.append((location, description, waypoints))
        out = []
        for route_name, desc, waypoints in specs:
            key = f"xlsx:route:{slug(route_name)}"
            route = self.s.scalar(select(FarmRoute).where(FarmRoute.import_key == key))
            if route is None:
                route = self.s.scalar(select(FarmRoute).where(func.lower(FarmRoute.name) == route_name.lower()))
                if route is not None and route.import_key is None:
                    route.import_key = key
            profession = "Mining" if "mining" in name.lower() else None
            notes = f"Importado da planilha (atividade: {name})"
            if route is None:
                route = FarmRoute(
                    name=route_name,
                    zone=route_name,
                    waypoints=waypoints,
                    duration_minutes=minutes if minutes else None,
                    profession=profession,
                    description=desc,
                    notes=notes,
                    is_active=True,
                    import_key=key,
                )
                self.s.add(route)
                self.s.flush()
                self.r.bump("created", "routes")
            else:
                changed = _set_if_empty(route, "description", desc) | _set_if_empty(route, "waypoints", waypoints or None)
                changed |= _set_if_empty(route, "duration_minutes", minutes if minutes else None) | _set_if_empty(route, "profession", profession)
                self.r.bump("updated" if changed else "unchanged", "routes")
            out.append(route)
        return out

    # ------------------------------------------------------------------ Rentabilidade
    def _match_recipe(self, name: str) -> Recipe | None:
        n = norm(name)
        candidates = {n, f"transmute: {n}", n.replace(" > ", " to "), f"transmute: {n.replace(' > ', ' to ')}"}
        for r in self.s.scalars(select(Recipe).where(func.lower(Recipe.name).in_(candidates), Recipe.is_active.is_(True))):
            return r
        it = self.item(name)
        if it is not None:
            recs = self.s.scalars(select(Recipe).where(Recipe.product_item_id == it.id, Recipe.is_active.is_(True))).all()
            if recs:
                # prefer the recipe whose name is closest (e.g. "Transmute: Arcanite" for Arcanite Bar)
                return sorted(recs, key=lambda r: (0 if "transmute" in r.name.lower() else 1, len(r.name)))[0]
        return None

    def _import_rentabilidade(self, ws, cooldowns: dict[str, Any], first_import: bool) -> None:
        # fee and transmute choice live above the table
        fee: Decimal | None = None
        transmute_choice: str | None = None
        intro: str | None = None
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 10), values_only=True):
            for i, cell in enumerate(row):
                if norm(cell) == "taxa ah" and i + 1 < len(row):
                    fee = to_decimal(row[i + 1])
                if norm(cell) == "transmute" and i + 1 < len(row) and isinstance(row[i + 1], str):
                    transmute_choice = row[i + 1]
                if isinstance(cell, str) and "cooldown" in cell.lower() and intro is None:
                    intro = cell
        if fee is not None:
            pct = fee * 100 if fee <= 1 else fee
            if first_import:
                cfg = settings_service.ensure_market_configuration(self.s)
                cfg.ah_fee_pct = pct
                self.r.bump("updated", "settings")
            else:
                self.r.warnings.append(f"Taxa AH da planilha ({pct}%) não reaplicada (somente na primeira importação).")

        cols, rows = _table(ws, "Receita / atividade")
        transmute_rows: list[tuple[Recipe, int]] = []
        for row in rows:
            name = _get(row, cols, "Receita / atividade")
            if not isinstance(name, str) or not name.strip() or norm(name).startswith("total"):
                continue
            name = name.strip()
            target = to_decimal(_get(row, cols, "Meta / dia"))
            cd_hours = to_decimal(_get(row, cols, "Cooldown (h)"))
            sold = to_decimal(_get(row, cols, "Sold 24h inicial"))
            notes = _get(row, cols, "Reagentes / notas")
            notes = notes.strip() if isinstance(notes, str) else None
            # Crafted rows compute their cost from reagents (a formula); sell-only rows (essences,
            # surplus ores) have a literal 0 cost and must match an item, never a recipe.
            cost_idx = cols.get(norm("Custo unit. (g)"))
            cost_raw = row[cost_idx] if cost_idx is not None and cost_idx < len(row) else None
            is_craft = cost_idx is None or (isinstance(cost_raw, str) and cost_raw.startswith("="))
            recipe = self._match_recipe(name) if is_craft else None
            item = self.item(name) if recipe is None else None
            if recipe is None and item is None:
                self.r.unmatched.append(f"Rentabilidade: {name}")

            if recipe is not None and cd_hours and cd_hours > 0 and "transmute" in recipe.name.lower():
                transmute_rows.append((recipe, int(cd_hours * 60)))
            if recipe is None and cd_hours and cd_hours > 0 and notes and norm(notes).startswith("dedicated study"):
                ds = cooldowns.get("dedicated study")
                if ds is None:
                    cooldowns["dedicated study"] = self._cooldown("xlsx:cooldown:dedicated-study", "Dedicated Study", int(cd_hours * 60), None, notes)

            if target is not None and target > 0:
                extra = []
                if notes:
                    extra.append(notes)
                if sold is not None:
                    extra.append(f"Sold 24h registrado na planilha{f' ({self.price_date})' if self.price_date else ''}: {int(sold)} (histórico, não atual)")
                key = f"xlsx:goal:{slug(name)}"
                goal = self.s.scalar(select(Goal).where(Goal.import_key == key))
                if goal is None:
                    self.s.add(
                        Goal(
                            name=name,
                            recipe_id=recipe.id if recipe else None,
                            item_id=item.id if item else None,
                            target_qty=target,
                            period="daily",
                            notes=" | ".join(extra) or None,
                            import_key=key,
                        )
                    )
                    self.r.bump("created", "goals")
                else:
                    changed = _set_if_empty(goal, "notes", " | ".join(extra) or None)
                    if recipe and goal.recipe_id is None:
                        goal.recipe_id = recipe.id
                        changed = True
                    self.r.bump("updated" if changed else "unchanged", "goals")

        if transmute_rows:
            longest = max(m for _, m in transmute_rows)
            note_parts = ["Transmutes compartilham cooldown por precaução (planilha)."]
            if transmute_choice:
                note_parts.append(f"Transmute escolhido na planilha: {transmute_choice}.")
            note_parts.append("Duração por receita: " + ", ".join(f"{r.name} {m // 60}h" for r, m in transmute_rows) + ".")
            cd = self._cooldown("xlsx:cooldown:transmute", "Transmute (Alchemy)", longest, "Alchemy", " ".join(note_parts))
            for recipe, minutes in transmute_rows:
                if recipe.cooldown_id is None:
                    recipe.cooldown_id = cd.id
                if recipe.cooldown_minutes is None:
                    recipe.cooldown_minutes = minutes
            task = cooldowns.get("__transmute_task__")
            if isinstance(task, FarmTask) and task.cooldown_id is None:
                task.cooldown_id = cd.id
        self.s.flush()

    # ------------------------------------------------------------------ Materiais
    def _read_materials(self, ws) -> list[dict]:
        cols, rows = _table(ws, "Item")
        out = []
        for row in rows:
            name = _get(row, cols, "Item")
            if not isinstance(name, str) or not name.strip():
                continue
            updated = _get(row, cols, "Atualizado")
            date_txt = updated.strftime("%d/%m/%Y") if hasattr(updated, "strftime") else (str(updated).strip() if updated else None)
            if date_txt and not self.price_date:
                self.price_date = date_txt
            out.append(
                {
                    "name": name.strip(),
                    "origin": (_get(row, cols, "Origem") or None),
                    "ah_gold": to_decimal(_get(row, cols, "AH / un. (g)")),
                    "vendor_gold": to_decimal(_get(row, cols, "Vendor / un. (g)")),
                    "item_id": to_decimal(_get(row, cols, "Blizzard item ID")),
                    "date": date_txt,
                    "status": _get(row, cols, "Status"),
                }
            )
        return out

    def _import_materials(self, rows: list[dict], routes: list[FarmRoute]) -> None:
        all_routes = routes or self.s.scalars(select(FarmRoute)).all()
        for m in rows:
            it = None
            if m["item_id"] is not None:
                it = self.s.get(Item, int(m["item_id"]))
            it = it or self.item(m["name"])
            if it is None:
                self.r.unmatched.append(f"Materiais: {m['name']}")
                continue
            mp = self.s.get(MaterialProfile, it.id)
            created = mp is None
            if mp is None:
                mp = MaterialProfile(item_id=it.id, tracked=True)
                self.s.add(mp)
            changed = _set_if_empty(mp, "origin", m["origin"] if isinstance(m["origin"], str) else None)
            if m["ah_gold"] is not None:
                ref = gold_to_copper(m["ah_gold"])
                label = f"AH na planilha ({m['date']})" if m["date"] else "AH na planilha"
                if mp.reference_price_copper != ref or mp.reference_price_label != label:
                    mp.reference_price_copper, mp.reference_price_label = ref, label
                    changed = True
            notes = []
            if m["vendor_gold"] is not None:
                api_vendor = it.vendor_price
                sheet_c = gold_to_copper(m["vendor_gold"])
                if api_vendor is not None and api_vendor != sheet_c:
                    notes.append(f"Vendor na planilha: {sheet_c}c; a API informa {api_vendor}c (a API prevalece).")
                    self.r.warnings.append(f"{it.name}: preço de vendor da planilha ({sheet_c}c) difere da API ({api_vendor}c).")
                elif api_vendor is None:
                    notes.append(f"Vendor na planilha: {sheet_c}c (não confirmado pela API).")
            changed |= _set_if_empty(mp, "notes", " ".join(notes) or None)
            self.r.bump("created" if created else ("updated" if changed else "unchanged"), "materials")

            # link raw materials to routes named in their origin column
            origin = norm(m["origin"]) if isinstance(m["origin"], str) else ""
            if origin and origin not in NON_ROUTE_ORIGINS:
                for token in [t.strip() for t in origin.split("/") if t.strip()]:
                    if token in NON_ROUTE_ORIGINS:
                        continue
                    for route in all_routes:
                        if token in norm(route.name):
                            exists = self.s.scalar(
                                select(FarmRouteMaterial.id).where(FarmRouteMaterial.route_id == route.id, FarmRouteMaterial.item_id == it.id)
                            )
                            if exists is None:
                                self.s.add(FarmRouteMaterial(route_id=route.id, item_id=it.id, notes="Origem indicada na planilha"))
                                self.s.flush()
                                self.r.bump("created", "route_materials")
        self.s.flush()


def import_spreadsheet(session: Session, content: bytes) -> dict:
    return SpreadsheetImporter(session).run(content)
