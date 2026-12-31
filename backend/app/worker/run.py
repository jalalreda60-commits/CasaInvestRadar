"""Worker indépendant de l'application Android : sondage des sources, analyse, envoi des alertes.

Intervalles par défaut : 15 min (sources officielles, portefeuille/watchlist), 60 min (sources larges),
y compris hors séance et le week-end. Ce sont des intervalles de sondage, pas des délais de détection garantis.
Scan de fin de journée après publication de la clôture officielle (heure de Casablanca), avec reprises.
"""
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa

from .. import service as sv
from ..clock import get_clock
from ..config import scoring_config, settings
from ..db import get_engine, migrate
from ..domain.market import next_eod_run
from ..security import install_log_redaction
from .sources import DEFAULT_SOURCES, FetchError, http_fetch, parse_feed

T = sa.text
log = logging.getLogger("worker")
INTERVALS = {"prioritaire": 15, "large": 60}


def seed_sources(c):
    n = c.execute(T("SELECT count(*) FROM sources WHERE owner_user_id IS NULL")).scalar()
    if n:
        return
    for s in DEFAULT_SOURCES:
        c.execute(T("""INSERT INTO sources(name,kind,url,tier,enabled,availability,can_read,refresh_limit,status)
            VALUES (:n,:k,:u,:t,false,:a,:cr,:rl,:st)"""),
                  {"n": s["name"], "k": s["kind"], "u": s["url"], "t": s["tier"], "a": s["availability"], "cr": s["can_read"],
                   "rl": s["refresh_limit"], "st": "Non vérifié" if s["availability"] == "non_verifie" else "disponible"})


def backoff_minutes(failures: int, tier: str) -> int:
    return min(INTERVALS[tier], 2 ** max(0, failures - 1))


def heartbeat(c, now, info=None):
    c.execute(T("""INSERT INTO worker_status(id,last_heartbeat,info) VALUES (1,:n,CAST(:i AS jsonb))
        ON CONFLICT (id) DO UPDATE SET last_heartbeat=:n, info=CAST(:i AS jsonb)"""), {"n": now, "i": sv.J(info or {})})


def run_source(c, src: dict, now, fetcher) -> dict:
    tier = src["tier"]
    c.execute(T("UPDATE sources SET last_attempt_at=:n WHERE id=:i"), {"n": now, "i": src["id"]})
    try:
        xml = fetcher(src["url"])
        arts = parse_feed(xml, src["name"], now)
    except FetchError as e:
        f = src["failures"] + 1
        c.execute(T("UPDATE sources SET failures=:f, status=:s, last_error=:e, next_check_at=:nx WHERE id=:i"),
                  {"f": f, "s": f"dégradée ({e.kind})", "e": e.kind, "nx": now + timedelta(minutes=backoff_minutes(f, tier)), "i": src["id"]})
        return {"ok": False, "error": e.kind, "tickers": set()}
    except Exception as e:  # noqa: BLE001 — flux invalide : jamais de données inventées
        f = src["failures"] + 1
        c.execute(T("UPDATE sources SET failures=:f, status='dégradée (flux invalide)', last_error=:e, next_check_at=:nx WHERE id=:i"),
                  {"f": f, "e": type(e).__name__, "nx": now + timedelta(minutes=backoff_minutes(f, tier)), "i": src["id"]})
        return {"ok": False, "error": "flux_invalide", "tickers": set()}
    tickers = set()
    new = 0
    for a in arts:
        r = sv.ingest_article(c, a, now)
        if not r.get("duplicate"):
            new += 1
            tickers |= set(r.get("tickers") or [])
    c.execute(T("UPDATE sources SET failures=0, status='ok', last_error=NULL, last_success_at=:n, verified_live=true, next_check_at=:nx WHERE id=:i"),
              {"n": now, "nx": now + timedelta(minutes=INTERVALS[tier]), "i": src["id"]})
    return {"ok": True, "new": new, "tickers": tickers}


def run_cycle(engine, now, fetcher=http_fetch) -> dict:
    """Un cycle : sources dues → ingestion → réévaluation des seules sociétés touchées → envoi après revérification."""
    out = {"sources": 0, "errors": [], "affected": set()}
    with engine.begin() as c:
        due = [dict(r) for r in c.execute(T("""SELECT * FROM sources WHERE enabled AND url IS NOT NULL AND kind IN ('rss','officiel_flux')
            AND (next_check_at IS NULL OR next_check_at<=:n) ORDER BY id"""), {"n": now}).mappings()]
    for src in due:
        with engine.begin() as c:
            r = run_source(c, src, now, fetcher)
        out["sources"] += 1
        if not r["ok"]:
            out["errors"].append((src["name"], r["error"]))
        out["affected"] |= r["tickers"]
    with engine.begin() as c:
        jobs = c.execute(T("SELECT id FROM jobs WHERE status='en_attente' FOR UPDATE SKIP LOCKED")).scalars().all()
        full = bool(jobs)
        for j in jobs:
            c.execute(T("UPDATE jobs SET status='termine', done_at=:n WHERE id=:i"), {"n": now, "i": j})
    with engine.begin() as c:
        if out["affected"] or full:
            sv.recompute_all(c, now, None if full else out["affected"], "Nouvelle information ou rafraîchissement manuel")
        out["dispatch"] = sv.dispatch_alerts(c, now)
        heartbeat(c, now, {"last_cycle": now.isoformat(), "errors": out["errors"]})
    return out


def run_eod_if_due(engine, now, cfg=None) -> bool:
    cfg = cfg or scoring_config()
    with engine.begin() as c:
        w = c.execute(T("SELECT * FROM worker_status WHERE id=1")).mappings().first()
        nxt = (w and w["next_eod_at"]) or next_eod_run(now - timedelta(minutes=1), cfg)
        if now < nxt:
            c.execute(T("UPDATE worker_status SET next_eod_at=:x WHERE id=1"), {"x": nxt})
            return False
        try:
            sv.recompute_all(c, now, None, "Scan de fin de journée")
            sv.dispatch_alerts(c, now)
            c.execute(T("UPDATE worker_status SET last_eod_at=:n, next_eod_at=:x WHERE id=1"), {"n": now, "x": next_eod_run(now, cfg)})
            return True
        except Exception:  # noqa: BLE001
            log.exception("Scan de fin de journée en échec, nouvelle tentative dans 10 min")
            c.execute(T("UPDATE worker_status SET next_eod_at=:x WHERE id=1"), {"x": now + timedelta(minutes=10)})
            return False


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    install_log_redaction()
    engine = get_engine()
    migrate(engine)
    with engine.begin() as c:
        seed_sources(c)
    tick = int(os.environ.get("WORKER_TICK_SECONDS", "60"))
    log.info("Worker démarré (mode données : %s)", settings().data_mode)
    while True:
        now = get_clock().now()
        try:
            r = run_cycle(engine, now)
            run_eod_if_due(engine, now)
            log.info("Cycle : %s sources, erreurs %s", r["sources"], r["errors"])
        except Exception:  # noqa: BLE001
            log.exception("Cycle en échec")
        time.sleep(tick)


if __name__ == "__main__":
    main()
