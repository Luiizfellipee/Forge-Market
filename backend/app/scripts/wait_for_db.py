"""Block until the database accepts connections (used by the container entrypoint)."""

import sys
import time

from sqlalchemy import create_engine, text

from app.core.config import get_settings


def main(timeout: int = 90) -> int:
    engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return 0
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            time.sleep(1.5)
    print(f"database not reachable after {timeout}s: {last_error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
