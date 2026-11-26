"""One-off startup tasks."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.models import SyncLog
from app.services import profitability_service
from app.services.sync_log import write_log
from app.services.xlsx_import import ImportError_, import_spreadsheet

log = logging.getLogger(__name__)


def project_spreadsheet() -> Path:
    return Path("/project") / Path(get_settings().spreadsheet_file).name


def auto_import_spreadsheet(path: Path | None = None) -> dict | None:
    """Import the project spreadsheet once (first run). Later imports are manual from the UI."""
    path = path or project_spreadsheet()
    if not path.is_file():
        return None
    with session_scope() as s:
        done = s.scalar(select(SyncLog.id).where(SyncLog.kind == "import", SyncLog.status == "success").limit(1))
    if done is not None:
        return None
    try:
        with session_scope() as s:
            report = import_spreadsheet(s, path.read_bytes())
            profitability_service.recompute(s)
    except ImportError_ as exc:
        log.info("automatic spreadsheet import postponed: %s", exc)
        write_log("import", "skipped", f"importação automática adiada: {exc}", details={"source": path.name})
        return None
    write_log("import", "success", f"planilha importada automaticamente ({path.name})", details=report)
    return report
