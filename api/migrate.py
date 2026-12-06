"""Apply additive SQL migrations in order. Safe to re-run."""
from pathlib import Path

from api.db import connection, dict_cursor

ROOT = Path(__file__).resolve().parents[1]


def migrate() -> None:
    with connection() as conn:
        with dict_cursor(conn) as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    for path in sorted((ROOT / "migrations").glob("*.sql")):
        if path.name.endswith(".rollback.sql"):
            continue
        version = path.stem
        with connection() as conn:
            with dict_cursor(conn) as cur:
                cur.execute("SELECT 1 FROM schema_migrations WHERE version=%s", (version,))
                if cur.fetchone():
                    print(f"already applied: {version}")
                    continue
                cur.execute(path.read_text(encoding="utf-8"))
        print(f"applied: {version}")


if __name__ == "__main__":
    migrate()
