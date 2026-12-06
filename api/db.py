"""Small PostgreSQL access layer shared by API and migration commands."""
from contextlib import contextmanager
from urllib.parse import quote
import os

import psycopg2
import psycopg2.extras


def database_dsn() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    user = quote(os.getenv("PG_USER", "pipeline"), safe="")
    password = quote(os.getenv("PG_PASSWORD", ""), safe="")
    host = os.getenv("PG_HOST", "localhost")
    port = os.getenv("PG_PORT", "5432")
    name = quote(os.getenv("PG_DB", "egypt_laws"), safe="")
    return f"postgresql://{user}:{password}@{host}:{port}/{name}"


@contextmanager
def connection():
    conn = psycopg2.connect(database_dsn())
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rows(cursor):
    return [dict(row) for row in cursor.fetchall()]


def one(cursor):
    row = cursor.fetchone()
    return dict(row) if row else None


def dict_cursor(conn):
    return conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
