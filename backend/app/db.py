"""Connexion PostgreSQL et exécution des migrations SQL versionnées."""
from pathlib import Path

import sqlalchemy as sa

from .config import settings

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
_engine = None


def normalize_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_engine():
    global _engine
    if _engine is None:
        url = settings().database_url
        if not url:
            raise RuntimeError("DATABASE_URL non configurée")
        _engine = sa.create_engine(normalize_url(url), pool_pre_ping=True, future=True)
    return _engine


def set_engine(engine) -> None:
    global _engine
    _engine = engine


def migrate(engine=None) -> list[str]:
    engine = engine or get_engine()
    applied = []
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"))
        done = {r[0] for r in c.execute(sa.text("SELECT version FROM schema_migrations"))}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name in done:
                continue
            c.exec_driver_sql(f.read_text(encoding="utf-8"))
            c.execute(sa.text("INSERT INTO schema_migrations(version) VALUES (:v)"), {"v": f.name})
            applied.append(f.name)
    return applied


if __name__ == "__main__":
    print("Migrations appliquées :", migrate())
