from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.models import SyncLog


def write_log(
    kind: str,
    status: str,
    message: str | None = None,
    market_key: str | None = None,
    items_count: int | None = None,
    snapshot_t: int | None = None,
    details: dict | None = None,
    started_at: datetime | None = None,
) -> None:
    """Write a log row in its own transaction so failures are recorded even when the work rolled back."""
    with session_scope() as s:
        s.add(
            SyncLog(
                kind=kind,
                status=status,
                message=(message or "")[:2000] or None,
                market_key=market_key,
                items_count=items_count,
                snapshot_t=snapshot_t,
                details=details,
                started_at=started_at or datetime.now(timezone.utc),
                finished_at=datetime.now(timezone.utc),
            )
        )


def add_log(session: Session, **kwargs) -> SyncLog:
    now = datetime.now(timezone.utc)
    kwargs.setdefault("started_at", now)
    kwargs.setdefault("finished_at", now)
    row = SyncLog(**kwargs)
    session.add(row)
    return row


@contextmanager
def timed() -> Iterator[datetime]:
    yield datetime.now(timezone.utc)
