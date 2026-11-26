"""Settings, backups/restore and spreadsheet import."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import dispose_engine, get_db, session_scope
from app.core.errors import AppError
from app.core.security import require_confirmation
from app.models import SyncLog
from app.services import backup_service, profitability_service, settings_service
from app.services.sync_log import write_log
from app.services.sync_service import get_sync_service
from app.services.startup import project_spreadsheet as PROJECT_SPREADSHEET
from app.services.xlsx_import import ImportError_, import_spreadsheet

router = APIRouter(tags=["settings-backup"])



# =================================================================== settings


class SettingsIn(BaseModel):
    changes: dict[str, Any]


@router.get("/settings", summary="All user settings with defaults")
def get_settings_route(db: Session = Depends(get_db)) -> dict:
    from app.api.routes.markets import config_dict

    out = {"settings": settings_service.get_all(db), "defaults": settings_service.DEFAULT_SETTINGS, "market": config_dict(db)}
    db.commit()
    return out


@router.put("/settings", summary="Update settings (validated). Pricing changes trigger a profitability recompute")
async def put_settings(body: SettingsIn, db: Session = Depends(get_db)) -> dict:
    try:
        changed = settings_service.update(db, body.changes)
    except settings_service.SettingsError as exc:
        raise AppError(str(exc), 422, "invalid_setting") from exc
    db.commit()
    recomputed = None
    if changed & settings_service.PRICING_KEYS:
        recomputed = await get_sync_service().recompute()
    return {"settings": settings_service.get_all(db), "changed": sorted(changed), "recomputed": recomputed}


# =================================================================== backup / restore

MAX_UPLOAD = lambda: get_settings().max_upload_mb * 1024 * 1024  # noqa: E731


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD() + 1)
    if len(data) > MAX_UPLOAD():
        raise AppError(f"arquivo maior que {get_settings().max_upload_mb} MB", 413, "too_large")
    if not data:
        raise AppError("arquivo vazio", 422, "validation_error")
    return data


@router.get("/backup", summary="Download a backup: format=json (personal data) or format=dump (full database)")
def download_backup(format: str = Query("json", pattern="^(json|dump)$"), db: Session = Depends(get_db)):
    if format == "json":
        doc = backup_service.export_user_data(db)
        name = f"forge-market-userdata-{backup_service.stamp()}.json"
        return JSONResponse(doc, headers={"Content-Disposition": f'attachment; filename="{name}"'})
    try:
        path = backup_service.full_dump()
    except backup_service.BackupError as exc:
        write_log("backup", "error", str(exc))
        raise AppError(str(exc), 500, "backup_failed") from exc
    write_log("backup", "success", f"dump completo {path.name}", details={"size": path.stat().st_size})
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@router.get("/backup/export", summary="Export personal data as JSON (alias of /backup?format=json)")
def export_json(db: Session = Depends(get_db)):
    return download_backup("json", db)


@router.get("/backup/files", summary="Backups stored in the backups volume")
def backup_files() -> dict:
    return {"files": backup_service.list_backups(), "directory": get_settings().backup_dir}


@router.post("/backup/snapshot", summary="Write a JSON + full backup into the backups volume")
def backup_snapshot(db: Session = Depends(get_db)) -> dict:
    out = {"json": backup_service.write_json_backup(db).name}
    try:
        out["dump"] = backup_service.full_dump().name
    except backup_service.BackupError as exc:
        out["dump_error"] = str(exc)
    write_log("backup", "success", "backup salvo no volume", details=out)
    return out


@router.post("/restore", summary="Restore from a JSON personal-data backup or a full .dump (requires X-Forge-Confirm: yes)", dependencies=[Depends(require_confirmation)])
async def restore(file: UploadFile = File(...)) -> dict:
    content = await _read_upload(file)
    svc = get_sync_service()
    if content[:5] == b"PGDMP":
        upload = backup_service.backup_dir() / f"forge-upload-{backup_service.stamp()}.dump"
        upload.write_bytes(content)
        async with svc.lock:
            try:
                safety = backup_service.full_dump(prefix="forge-safety")
            except backup_service.BackupError as exc:
                raise AppError(f"backup de segurança falhou, restauração cancelada: {exc}", 500, "backup_failed") from exc
            dispose_engine()
            try:
                backup_service.full_restore(upload)
            except backup_service.BackupError as exc:
                write_log("restore", "error", str(exc))
                raise AppError(str(exc), 422, "restore_failed") from exc
            finally:
                dispose_engine()
            import subprocess

            subprocess.run(["alembic", "upgrade", "head"], capture_output=True, text=True, timeout=300)
        write_log("restore", "success", f"dump restaurado; backup de segurança: {safety.name}")
        await svc.recompute()
        return {"status": "success", "kind": "dump", "safety_backup": safety.name}

    try:
        doc = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise AppError("arquivo não é JSON nem dump do PostgreSQL", 422, "invalid_backup") from exc
    try:
        backup_service.validate_backup(doc)
    except backup_service.BackupError as exc:
        raise AppError(str(exc), 422, "invalid_backup") from exc
    async with svc.lock:
        with session_scope() as s:
            safety = backup_service.write_json_backup(s, prefix="forge-safety")
        try:
            with session_scope() as s:
                counts = backup_service.import_user_data(s, doc)
                profitability_service.recompute(s)
        except backup_service.BackupError as exc:
            raise AppError(str(exc), 422, "invalid_backup") from exc
    write_log("restore", "success", f"dados pessoais restaurados; backup de segurança: {safety.name}", details=counts)
    return {"status": "success", "kind": "json", "counts": counts, "safety_backup": safety.name}


# =================================================================== spreadsheet import


def _do_import(content: bytes, source: str) -> dict:
    try:
        with session_scope() as s:
            report = import_spreadsheet(s, content)
            profitability_service.recompute(s)
    except ImportError_ as exc:
        write_log("import", "error", str(exc), details={"source": source})
        raise AppError(str(exc), 422, "import_failed") from exc
    write_log("import", "success", f"planilha importada ({source})", details=report)
    return {"status": "success", "source": source, "report": report}


@router.get("/import/status", summary="Spreadsheet import status")
def import_status(db: Session = Depends(get_db)) -> dict:
    last = db.scalar(select(SyncLog).where(SyncLog.kind == "import").order_by(SyncLog.started_at.desc()).limit(1))
    return {
        "project_file_available": PROJECT_SPREADSHEET().is_file(),
        "project_file": PROJECT_SPREADSHEET().name,
        "last_import": {"status": last.status, "message": last.message, "at": last.started_at.isoformat(), "details": last.details} if last else None,
    }


@router.post("/import/spreadsheet", summary="Import a farm spreadsheet (.xlsx upload). Idempotent")
async def import_upload(file: UploadFile = File(...)) -> dict:
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise AppError("envie um arquivo .xlsx", 422, "validation_error")
    content = await _read_upload(file)
    return _do_import(content, file.filename or "upload")


@router.post("/import/spreadsheet/project", summary="Import the spreadsheet found in the project root. Idempotent")
def import_project_file() -> dict:
    if not PROJECT_SPREADSHEET().is_file():
        raise AppError(f"{PROJECT_SPREADSHEET().name} não encontrado na raiz do projeto", 404, "not_found")
    return _do_import(PROJECT_SPREADSHEET().read_bytes(), PROJECT_SPREADSHEET().name)
