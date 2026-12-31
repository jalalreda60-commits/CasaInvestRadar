"""Fixtures de test : horloge fixe, base PostgreSQL isolée, données SYNTHÉTIQUES clairement étiquetées.

Base : TEST_DATABASE_URL (CI : service PostgreSQL) ; sinon un serveur PostgreSQL local temporaire (pgserver) s'il est installé.
Les tests de fixtures ne valident PAS les connecteurs réels.
"""
import os
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from app import clock as clk
from app import db
from app.config import scoring_config
from app.domain.market import is_trading_day

# Mardi 9 juin 2026, 17:00 à Casablanca (UTC+1) : clôture officielle du jour publiée.
NOW = datetime(2026, 6, 9, 16, 0, tzinfo=timezone.utc)
CFG = scoring_config()
T = sa.text
SYNTH = "test_synthetique"


def trading_days(end: date, n: int) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if is_trading_day(d, CFG):
            out.append(d)
        d -= timedelta(days=1)
    return list(reversed(out))


def session_ts(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 15, 0, tzinfo=timezone.utc)  # 16:00 heure de Casablanca


def acme_closes() -> list[float]:
    """61 séances synthétiques : plus haut 130 au début, repli vers 100, puis reprise de 96 à 99 sur 21 séances."""
    early = [125.0, 127.0, 128.0, 130.0] + [125 - (125 - 100) * i / 35 for i in range(36)]
    late = [96 + 3 * i / 20 for i in range(21)]
    return early + late


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    srv = None
    if not url:
        try:
            import tempfile

            import pgserver
        except ImportError:
            pytest.exit("TEST_DATABASE_URL non définie et pgserver indisponible : tests BLOQUÉS (jamais considérés comme réussis)", 2)
        srv = pgserver.get_server(tempfile.mkdtemp(prefix="cir-pg-"))
        url = srv.get_uri()
    admin = sa.create_engine(db.normalize_url(url), isolation_level="AUTOCOMMIT")
    name = "cir_test_" + uuid.uuid4().hex[:10]
    with admin.connect() as c:
        c.execute(T(f"CREATE DATABASE {name}"))
    test_url = sa.engine.make_url(db.normalize_url(url)).set(database=name)
    eng = sa.create_engine(test_url, future=True)
    db.set_engine(eng)
    db.migrate(eng)
    yield eng
    eng.dispose()
    with admin.connect() as c:
        c.execute(T(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))


@pytest.fixture
def clock():
    fc = clk.FixedClock(NOW)
    clk.set_clock(fc)
    yield fc
    clk.set_clock(clk.Clock())


@pytest.fixture
def c(engine, clock):
    with engine.begin() as cx:
        tables = cx.execute(T("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'schema_migrations'")).scalars().all()
        cx.execute(T("TRUNCATE " + ",".join(tables) + " RESTART IDENTITY CASCADE"))
    with engine.begin() as cx:
        yield cx


@pytest.fixture
def client(engine, clock, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "admin@test.local")
    monkeypatch.setenv("DATA_MODE", "test")
    with engine.begin() as cx:
        tables = cx.execute(T("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'schema_migrations'")).scalars().all()
        cx.execute(T("TRUNCATE " + ",".join(tables) + " RESTART IDENTITY CASCADE"))
    from fastapi.testclient import TestClient

    from app.main import app
    return TestClient(app)


def insert_bars(cx, ticker, closes, end=date(2026, 6, 9), traded_value=5_000_000.0, volume=50_000, source_type=SYNTH, avail_shift=None):
    days = trading_days(end, len(closes))
    for d, v in zip(days, closes):
        ts = session_ts(d)
        cx.execute(T("""INSERT INTO bars(ticker,session_date,kind,open,close,volume,traded_value,source_type,observed_at,available_at)
            VALUES (:t,:d,'cloture_officielle',NULL,:c,:v,:tv,:s,:o,:a) ON CONFLICT DO NOTHING"""),
                   {"t": ticker, "d": d, "c": v, "v": volume, "tv": traded_value, "s": source_type, "o": ts, "a": ts if avail_shift is None else ts + avail_shift})
    return days


def seed_market(cx):
    from app import service as sv
    sv.upsert_instrument(cx, {"ticker": "MASI", "name": "MASI (indice)", "sector": "Indice"})
    sv.upsert_instrument(cx, {"ticker": "ACME", "name": "Acme Industries SA (synthétique)", "sector": "Industrie",
                              "aliases": ["Acme Industries"], "ir_domains": ["acme-groupe.ma"]})
    sv.upsert_instrument(cx, {"ticker": "BETA", "name": "Beta Distribution SA (synthétique)", "sector": "Distribution",
                              "aliases": ["Beta Distribution"], "ir_domains": ["beta-distribution.ma"]})
    insert_bars(cx, "MASI", [12000.0] * 61)
    insert_bars(cx, "ACME", acme_closes())
    insert_bars(cx, "BETA", acme_closes())


OFFICIAL_URL = "https://www.casablanca-bourse.com/fr/communiques/acme-resultats-s1"


def official_evidence(published=datetime(2026, 6, 5, 9, 0, tzinfo=timezone.utc), stance="supporte", url=OFFICIAL_URL, **fv):
    return {"url": url, "declared_kind": "officiel", "passage": "Acme Industries annonce un chiffre d’affaires semestriel de 1 200 MMAD.",
            "document_page": "p. 2", "accessible": True, "stance": stance, "published_at": published.isoformat(),
            "field_values": fv or {"chiffre_affaires": {"value": 1200, "unit": "MMAD", "period": "S1-2026", "scope": "consolide"}}}


def complete_profile(**over):
    d = {"budget_mad": 100000, "horizon": "les_deux", "alloc_short_mad": 50000, "alloc_long_mad": 50000,
         "funds_needed_date": "2028-12-31", "position_loss_value": 2000, "position_loss_unit": "MAD",
         "drawdown_pause_pct": 15, "max_modeled_loss_value": 6000, "max_modeled_loss_unit": "MAD",
         "holdings_status": "aucune", "sector_max_pct": 40, "broker_fee_kind": "connu", "broker_fee_pct": 0.6}
    d.update(over)
    return d


def auth(client, email):
    r = client.post("/v1/auth/register", json={"email": email, "password": "motdepasse-solide"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}
