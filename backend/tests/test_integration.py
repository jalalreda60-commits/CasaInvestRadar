"""R01, R03, R06, R08, S05, E01–E04 et isolation des comptes — API + worker sur PostgreSQL isolé, horloge fixe.
Toutes les données sont SYNTHÉTIQUES ; les sources externes sont simulées."""
import logging
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet

from app import service as sv
from app.db import get_engine
from app.domain import news as nw
from app.worker import run as wk
from app.worker.sources import FetchError
from tests.conftest import NOW, OFFICIAL_URL, auth, complete_profile, insert_bars, official_evidence, seed_market

T = sa.text


def admin(client):
    return auth(client, "admin@test.local")


def seeded(client):
    with get_engine().begin() as c:
        seed_market(c)
    return admin(client)


def confirm_profile(client, h, **over):
    r = client.put("/v1/me/profile", json={"data": complete_profile(**over), "confirm": True}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def q(sql, **kw):
    with get_engine().begin() as c:
        return c.execute(T(sql), kw).all()


def official_claim(client, ah, ticker="ACME", **kw):
    body = {"ticker": ticker, "claim_type": "resultats", "event_date": "2026-06-05",
            "fields": {"chiffre_affaires": {"period": "S1-2026", "scope": "consolide"}}, "evidence": [official_evidence()]}
    body.update(kw)
    r = client.post("/v1/admin/claims", json=body, headers=ah)
    assert r.status_code == 200, r.text
    return r.json()


def signal(user_id, ticker="ACME", horizon="court"):
    rows = q("SELECT * FROM signals WHERE user_id=:u AND ticker=:t AND horizon=:h", u=user_id, t=ticker, h=horizon)
    return rows[0]._mapping if rows else None


def test_R03_missing_profile_gate_api_ui_worker(client):
    ah = seeded(client)
    uh = auth(client, "user@test.local")
    official_claim(client, ah)
    r = client.get("/v1/me/ideas", headers=uh).json()
    assert r["gate"] is False and r["message"] == "Complétez votre profil avant de voir des propositions" and r["ideas"] is None
    assert client.get("/v1/news").status_code == 200  # actualités factuelles accessibles sans compte
    assert client.get("/v1/instruments/ACME").json()["quote"]["price"] == 99.0
    wk.run_cycle(get_engine(), NOW, fetcher=lambda u: "<rss/>")
    with get_engine().begin() as c:
        sv.recompute_all(c, NOW)
    assert q("SELECT count(*) FROM signals WHERE user_id=2")[0][0] == 0
    # Non renseigné -> refus de confirmation ; « Aucune » valide
    bad = client.put("/v1/me/profile", json={"data": complete_profile(holdings_status="non_renseigne"), "confirm": True}, headers=uh)
    assert bad.status_code == 422
    p = confirm_profile(client, uh)
    assert p["complete"] is True
    s = signal(2)
    assert s["actionable"] is True, s["payload"]["gates"]
    # Réduction du budget -> l'entrée devenue inabordable est retirée
    confirm_profile(client, uh, budget_mad=1000, alloc_short_mad=50, alloc_long_mad=950, position_loss_value=500, max_modeled_loss_value=900)
    s = signal(2)
    assert s["actionable"] is False
    assert q("SELECT count(*) FROM alerts WHERE user_id=2 AND kind='entree' AND status='en_attente'")[0][0] == 0


def test_R01_unrelated_rumor_unsupported_idea_and_contradiction(client):
    ah = seeded(client)
    uh = auth(client, "user@test.local")
    cl = official_claim(client, ah)
    confirm_profile(client, uh)
    before = {(r.ticker, r.horizon): (r.payload_hash, r.revision, r.label) for r in q("SELECT * FROM signals WHERE user_id=2")}
    alerts_before = q("SELECT id,status FROM alerts ORDER BY id")
    # 1) rumeur sans rapport (BETA) : rien ne change pour ACME, ni pour BETA
    client.post("/v1/admin/articles", headers=ah, json={"url": "https://x.com/anon/status/1", "headline": "Rumeur : Beta Distribution rachetée",
                                                        "tickers": ["BETA"], "event_type": "operation_capital", "declared_kind": "social", "accessible": True, "body": "Rumeur."})
    after = {(r.ticker, r.horizon): (r.payload_hash, r.revision, r.label) for r in q("SELECT * FROM signals WHERE user_id=2")}
    assert after == before
    assert [a for a in q("SELECT id,status FROM alerts ORDER BY id") if a[0] <= (alerts_before[-1][0] if alerts_before else 0)] == alerts_before
    # 2) idée nouvelle dépendant d'une rumeur : BETA n'a aucune proposition actionnable
    assert signal(2, "BETA")["actionable"] is False
    # 3) preuve contradictoire recevable : seul ACME est réévalué
    beta_rev = signal(2, "BETA")["revision"]
    r = client.post(f"/v1/admin/claims/{cl['claim_id']}/evidence", headers=ah, json={
        "url": "https://www.ammc.ma/communiques/acme-rectificatif", "declared_kind": "officiel", "passage": "L’AMMC indique que le chiffre publié est erroné.",
        "accessible": True, "stance": "contredit"})
    assert r.json()["status"] == "Sources contradictoires"
    assert signal(2)["actionable"] is False and signal(2)["revision"] > before[("ACME", "court")][1]
    assert signal(2, "BETA")["revision"] == beta_rev


def test_R06_profile_change_does_not_change_verification(client):
    ah = seeded(client)
    uh = auth(client, "user@test.local")
    cl = official_claim(client, ah)
    confirm_profile(client, uh)
    s1 = client.get(f"/v1/claims/{cl['claim_id']}").json()["status"]
    confirm_profile(client, uh, sector_max_pct=5, max_modeled_loss_value=2500)
    s2 = client.get(f"/v1/claims/{cl['claim_id']}").json()["status"]
    assert s1 == s2 == "Confirmée"
    assert signal(2)["actionable"] is False  # limite sectorielle 5 % franchie -> entrée bloquée


@pytest.mark.parametrize("case", ["quote_expiry", "profile_change", "evidence_withdrawal"])
def test_S05_recheck_before_dispatch(client, clock, case):
    ah = seeded(client)
    uh = auth(client, "user@test.local")
    cl = official_claim(client, ah)
    confirm_profile(client, uh)
    assert q("SELECT count(*) FROM alerts WHERE kind='entree' AND status='en_attente'")[0][0] == 1
    with get_engine().begin() as c:
        if case == "quote_expiry":
            clock.set(NOW + timedelta(days=1, hours=1))  # 10 juin 18:00 : clôture du 10 absente
        elif case == "profile_change":
            c.execute(T("UPDATE profiles SET data = data || '{\"budget_mad\": 500, \"alloc_short_mad\": 100, \"alloc_long_mad\": 400, \"position_loss_value\": 50, \"max_modeled_loss_value\": 100}'::jsonb, version=version+1"))
        else:
            c.execute(T("UPDATE claims SET retracted=true WHERE id=:i"), {"i": cl["claim_id"]})
            sv.verify_claim(c, cl["claim_id"], NOW)
    with get_engine().begin() as c:
        d = sv.dispatch_alerts(c, clock.now())
    assert d["sent"] == 0 and d["cancelled"] == 1
    assert q("SELECT count(*) FROM alerts WHERE kind='entree' AND status='envoyee'")[0][0] == 0
    s = signal(2)
    assert s["label"] == "À revalider" and s["actionable"] is False and s["status"] == "a_revalider"


@pytest.mark.parametrize("delivered", [True, False])
def test_E01_rumor_confirmation_correction(client, delivered):
    ah = seeded(client)
    uh = auth(client, "user@test.local")
    confirm_profile(client, uh)
    r = client.post("/v1/admin/articles", headers=ah, json={
        "url": "https://presse.example.ma/acme-rumeur", "headline": "Acme Industries : résultats semestriels en forte hausse ?", "tickers": ["ACME"],
        "event_type": "resultats", "event_date": "2026-06-05", "accessible": True, "body": "Selon nos informations, les résultats seraient en hausse.",
        "published_at": "2026-06-05T08:00:00+00:00"}).json()
    cid = r["claim_id"]
    assert client.get(f"/v1/claims/{cid}").json()["status"] == "À confirmer"
    assert q("SELECT count(*) FROM alerts WHERE kind='entree'")[0][0] == 0
    r = client.post(f"/v1/admin/claims/{cid}/evidence", headers=ah, json=official_evidence())
    assert r.json()["status"] == "Confirmée"
    s = signal(2)
    assert s["actionable"] is True and s["label"] == "Étudier l’entrée", [g for g in s["payload"]["gates"] if not g["ok"]]
    if delivered:
        with get_engine().begin() as c:
            assert sv.dispatch_alerts(c, NOW)["sent"] >= 1
        assert signal(2)["delivered"] is True
    r = client.post(f"/v1/admin/claims/{cid}/correct", headers=ah, json={
        "claim_type": "resultats", "event_date": "2026-06-05",
        "evidence": [official_evidence(url="https://www.casablanca-bourse.com/fr/communiques/acme-rectificatif", stance="corrige",
                                       published=datetime(2026, 6, 9, 10, 0, tzinfo=timezone.utc))]}).json()
    assert client.get(f"/v1/claims/{cid}").json()["status"] == "Corrigée / retirée"
    s = signal(2)
    assert s["actionable"] is False
    assert q("SELECT count(*) FROM alerts WHERE kind='entree' AND status='en_attente'")[0][0] == 0
    n_rev = q("SELECT count(*) FROM alerts WHERE kind='revision' AND signal_id=:s", s=s["id"])[0][0]
    assert n_rev == (1 if delivered else 0)
    hist = q("SELECT count(*) FROM signal_versions WHERE signal_id=:s", s=s["id"])[0][0]
    assert hist >= 2  # les deux versions sont conservées


def test_E02_delayed_original_duplicates_restart(c):
    seed_market(c)
    c.execute(T("INSERT INTO users(email,password_hash,created_at) VALUES ('u@x.ma','x',:n)"), {"n": NOW})
    mk = lambda url, pub, head: nw.Article(url=url, source_name="S", headline=head, published_at=pub, detected_at=NOW, accessible=True,  # noqa: E731
                                           body=head + ".", tickers=["ACME"], event_type="resultats", event_date=date(2026, 6, 8), declared_kind="presse")
    v2 = mk("https://presse.example.ma/acme-v2", NOW - timedelta(hours=1), "Acme : résultats (mise à jour)")
    r1 = sv.ingest_article(c, v2, NOW)
    assert sv.ingest_article(c, mk("https://presse.example.ma/acme-v2", NOW - timedelta(hours=1), "dup"), NOW)["duplicate"] is True  # travail dupliqué
    sv.ingest_article(c, mk("https://presse.example.ma/acme-v1", NOW - timedelta(hours=5), "Acme : résultats (original retardé)"), NOW)  # original retardé
    sv.ingest_article(c, mk("https://presse.example.ma/acme-v1", NOW - timedelta(hours=5), "Acme : résultats (original retardé)"), NOW)  # redémarrage
    ev = c.execute(T("SELECT * FROM news_events")).mappings().all()
    assert len(ev) == 1 and ev[0]["headline"] == "Acme : résultats (mise à jour)" and ev[0]["current_published_at"] == NOW - timedelta(hours=1)
    assert ev[0]["first_published_at"] == NOW - timedelta(hours=5)
    assert c.execute(T("SELECT count(*) FROM alerts")).scalar() == 1
    assert c.execute(T("SELECT count(*) FROM news_articles")).scalar() == 2


def test_E03_source_outage_and_recovery(client):
    seeded(client)
    uh = auth(client, "user@test.local")
    client.post("/v1/me/sources/rss", headers=uh, json={"url": "https://flux.example.ma/rss", "tier": "prioritaire"})
    feed1 = """<rss><channel><item><title>Beta Distribution : chiffre d'affaires trimestriel</title><link>https://flux.example.ma/a1</link>
      <pubDate>Tue, 09 Jun 2026 08:00:00 GMT</pubDate><description>Beta Distribution publie son chiffre d'affaires.</description></item></channel></rss>"""
    eng = get_engine()
    r = wk.run_cycle(eng, NOW, fetcher=lambda u: feed1)
    assert r["errors"] == []
    t0 = q("SELECT last_success_at FROM sources WHERE url='https://flux.example.ma/rss'")[0][0]
    info_alerts = q("SELECT count(DISTINCT event_id) FROM alerts WHERE kind='information'")[0][0]
    per_user = q("SELECT count(*) FROM alerts WHERE kind='information' GROUP BY user_id")
    assert info_alerts == 1 and all(r[0] == 1 for r in per_user)
    for i, kind in enumerate(["timeout", "limite_debit", "acces_expire"]):
        def boom(u, k=kind):
            raise FetchError(k)
        t = NOW + timedelta(minutes=16 * (i + 1) + 60)
        r = wk.run_cycle(eng, t, fetcher=boom)
        row = q("SELECT last_success_at,status FROM sources WHERE url='https://flux.example.ma/rss'")[0]
        assert row[0] == t0 and row[1].startswith("dégradée") and kind in row[1]
        mine = client.get("/v1/me/sources", headers=uh).json()["mine"][0]
        assert mine["status"].startswith("dégradée") and mine["last_success_at"] is not None
    assert q("SELECT count(*) FROM alerts WHERE kind='entree'")[0][0] == 0
    feed2 = feed1.replace("</channel>", """<item><title>Beta Distribution : avertissement sur résultats</title><link>https://flux.example.ma/a2</link>
      <pubDate>Tue, 09 Jun 2026 15:00:00 GMT</pubDate><description>Beta Distribution publie un avertissement sur résultats.</description></item></channel>""")
    r = wk.run_cycle(eng, NOW + timedelta(hours=6), fetcher=lambda u: feed2)
    assert r["errors"] == []
    assert q("SELECT count(DISTINCT event_id) FROM alerts WHERE kind='information'")[0][0] == info_alerts + 1  # pas de rejeu
    assert all(r[0] == 2 for r in q("SELECT count(*) FROM alerts WHERE kind='information' GROUP BY user_id"))
    assert q("SELECT status FROM sources WHERE url='https://flux.example.ma/rss'")[0][0] == "ok"


def test_E04_manual_no_subscription_workflow(client):
    ah = admin(client)
    assert client.post("/v1/admin/instruments", headers=ah, json=[
        {"ticker": "MASI", "name": "MASI", "sector": "Indice"},
        {"ticker": "GAMA", "name": "Gama Ciments (synthétique)", "sector": "Matériaux", "ir_domains": ["gama-ciments.ma"]}]).status_code == 200
    from tests.conftest import acme_closes, trading_days
    days = trading_days(date(2026, 6, 9), 61)
    rows = ["ticker,date,close,volume,traded_value,observed_at"]
    for d, v in zip(days, acme_closes()):
        rows.append(f"GAMA,{d},{v},40000,4000000,{d}T15:00:00+00:00")
        rows.append(f"MASI,{d},12000,0,0,{d}T15:00:00+00:00")
    r = client.post("/v1/admin/prices/import?source_type=manuel", headers={**ah, "Content-Type": "text/csv"}, content="\n".join(rows))
    assert r.json()["imported"] == 122 and r.json()["errors"] == []
    # URL seule : jamais confirmée
    r = client.post("/v1/admin/claims", headers=ah, json={"ticker": "GAMA", "claim_type": "resultats", "event_date": "2026-06-05",
                                                         "evidence": [{"url": "https://www.gama-ciments.ma/cp/s1", "accessible": True}]}).json()
    assert r["status"] == "À confirmer"
    r = client.post(f"/v1/admin/claims/{r['claim_id']}/evidence", headers=ah, json={
        "url": "https://www.gama-ciments.ma/cp/s1.pdf", "passage": "Chiffre d’affaires S1 : 850 MMAD", "document_page": "p. 1", "accessible": True,
        "published_at": "2026-06-05T09:00:00+00:00"}).json()
    assert r["status"] == "Confirmée"
    uh = auth(client, "user@test.local")
    confirm_profile(client, uh)
    out = client.post("/v1/admin/analysis/run", headers=ah).json()
    assert out["recompute"]
    ideas = client.get("/v1/me/ideas", headers=uh).json()
    assert ideas["gate"] is True
    g = [i for i in ideas["court"]["ideas"] if i["ticker"] == "GAMA"]
    assert g and g[0]["score"] is not None and g[0]["quote_source_type"] == "manuel"


def test_account_isolation_and_auth(client):
    seeded(client)
    a = auth(client, "a@test.local"); b = auth(client, "b@test.local")
    confirm_profile(client, a)
    assert client.post("/v1/me/holdings", headers=a, json={"ticker": "ACME", "amount_mad": 5000}).status_code == 200
    hid = client.get("/v1/me/holdings", headers=a).json()[0]["id"]
    assert client.get("/v1/me/holdings", headers=b).json() == []
    assert client.delete(f"/v1/me/holdings/{hid}", headers=b).status_code == 404
    assert client.get("/v1/me/profile", headers=b).json()["budget_mad"] is None
    assert client.get("/v1/me/profile").status_code == 401
    assert client.get("/v1/me/ideas", headers={"Authorization": "Bearer faux"}).status_code == 401
    assert client.post("/v1/admin/analysis/run", headers=b).status_code == 403
    # profil incomplet : actualités visibles, zéro proposition
    assert client.get("/v1/me/ideas", headers=b).json()["gate"] is False
    assert client.get("/v1/news?scope=tout", headers=b).status_code == 200


def test_R08_recompute_uses_only_information_available_then(client, clock):
    ah = seeded(client)
    uh = auth(client, "user@test.local")
    official_claim(client, ah)
    confirm_profile(client, uh)
    h1 = signal(2)["payload_hash"]
    with get_engine().begin() as c:
        insert_bars(c, "ACME", [150.0], end=date(2026, 6, 9), avail_shift=timedelta(days=5))  # info connue plus tard (conflit ignoré)
        c.execute(T("INSERT INTO bars(ticker,session_date,kind,close,volume,traded_value,source_type,observed_at,available_at) VALUES ('ACME','2026-06-10','cloture_officielle',150,1,150,'test_synthetique',:o,:o)"),
                  {"o": NOW + timedelta(days=1)})
        sv.recompute_all(c, NOW)
    assert signal(2)["payload_hash"] == h1


def test_token_encryption_logs_and_deletion(client, monkeypatch, caplog):
    from app.main import store_source_token
    from app.security import TokenCipher, install_log_redaction
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", key)
    uh = auth(client, "user@test.local")
    with get_engine().begin() as c:
        store_source_token(c, 1, "x", '{"access_token":"tok-SECRET-123"}', "tweet.read users.read")
        enc = c.execute(T("SELECT enc_token FROM source_tokens")).scalar()
    assert "tok-SECRET-123" not in enc and "tok-SECRET-123" in TokenCipher(key).decrypt(enc)
    install_log_redaction()
    with caplog.at_level(logging.INFO):
        logging.getLogger("x").info('réponse {"access_token": "tok-SECRET-123"} Bearer abc.def')
    assert "tok-SECRET-123" not in caplog.text and "abc.def" not in caplog.text
    r = client.get("/v1/me/sources", headers=uh).json()
    assert r["connected_accounts"][0]["provider"] == "x" and "enc_token" not in str(r)
    assert client.delete("/v1/me/sources/tokens/x", headers=uh).json()["deleted"] is True
    assert q("SELECT count(*) FROM source_tokens")[0][0] == 0
    # OAuth non configuré : indisponible, jamais de mot de passe demandé
    r = client.post("/v1/me/sources/oauth/x/start", headers=uh)
    assert r.status_code == 409 and "indisponible" in r.json()["detail"].lower()
    assert client.post("/v1/me/sources/rss", headers=uh, json={"url": "http://flux.example.ma"}).status_code == 422


def test_status_reports_monitoring_off_without_worker(client):
    st = client.get("/v1/status").json()
    assert st["monitoring"]["active"] is False and "désactivée" in st["monitoring"]["message"]
    assert st["data_mode"] == "test"
    wk.run_cycle(get_engine(), NOW, fetcher=lambda u: "<rss/>")
    assert client.get("/v1/status").json()["monitoring"]["active"] is True


def test_eod_schedule_casablanca():
    from app.domain.market import next_eod_run
    from tests.conftest import CFG
    # vendredi 12 juin 2026 18:00 locale -> lundi 15 juin 16:30 locale (15:30 UTC)
    assert next_eod_run(datetime(2026, 6, 12, 17, 0, tzinfo=timezone.utc), CFG) == datetime(2026, 6, 15, 15, 30, tzinfo=timezone.utc)
    assert wk.backoff_minutes(1, "prioritaire") == 1 and wk.backoff_minutes(10, "prioritaire") == 15 and wk.backoff_minutes(10, "large") == 60
