"""API FastAPI de Casa Invest Radar. Recherche et aide à la décision uniquement :
aucune exécution d'ordre, aucun identifiant de courtier, aucun effet de levier, aucune garantie de rendement."""
import base64
import csv
import hashlib
import io
import os
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlencode

import sqlalchemy as sa
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from . import service as sv
from .clock import get_clock
from .config import scoring_config, settings
from .db import get_engine
from .domain import engine as en
from .domain import news as nw
from .domain import paper as pp
from .domain.market import adjusted_closes, quote_freshness
from .domain.profile import GATE_MESSAGE, from_dict, personalization_gate, sector_exposure, to_public, validate
from .push import push_configured
from .security import TokenCipher, hash_password, install_log_redaction, new_token, token_hash, verify_password
from .worker.sources import PROVIDERS

T = sa.text
app = FastAPI(title="Casa Invest Radar API", version="1.0.0",
              description="Recherche et aide à la décision sur la Bourse de Casablanca. Aucune exécution d'ordre.")
install_log_redaction()


def conn():
    with get_engine().begin() as c:
        yield c


def now():
    return get_clock().now()


def current_user(authorization: str | None = Header(default=None), c=Depends(conn)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Authentification requise")
    r = c.execute(T("""SELECT u.* FROM auth_tokens t JOIN users u ON u.id=t.user_id WHERE t.token_hash=:h AND t.expires_at>:n"""),
                  {"h": token_hash(authorization[7:].strip()), "n": now()}).mappings().first()
    if not r:
        raise HTTPException(401, "Session invalide ou expirée")
    return dict(r)


def optional_user(authorization: str | None = Header(default=None), c=Depends(conn)) -> dict | None:
    if not authorization:
        return None
    return current_user(authorization, c)


def admin_user(u=Depends(current_user)) -> dict:
    if not u["is_admin"]:
        raise HTTPException(403, "Réservé à l’administrateur des données")
    return u


# ------------------------------------------------------------------ public
@app.get("/health")
def health():
    return {"ok": True, "service": "casa-invest-radar", "data_mode": settings().data_mode}


@app.get("/v1/status")
def status(c=Depends(conn)):
    s = sv.status(c, now(), settings().data_mode)
    s["push_server_configured"] = push_configured()
    return s


@app.get("/v1/config/scoring")
def scoring():
    return scoring_config()


@app.get("/v1/instruments")
def list_instruments(c=Depends(conn)):
    cfg = scoring_config(); n = now()
    out = []
    for i in sv.instruments(c):
        if i["ticker"] == "MASI":
            continue
        q = sv.latest_quote(c, i["ticker"], n)
        out.append({"ticker": i["ticker"], "name": i["name"], "sector": i["sector"],
                    "quote": None if not q else {"price": q.price, "session_date": q.session_date, "kind": q.kind, "source_type": q.source_type,
                                                 "observed_at": q.observed_at, "freshness": quote_freshness(q, n, cfg)}})
    return out


@app.get("/v1/instruments/{ticker}")
def instrument_detail(ticker: str, c=Depends(conn)):
    i = sv.instrument(c, ticker)
    if not i:
        raise HTTPException(404, "Valeur inconnue")
    n = now(); cfg = scoring_config()
    q = sv.latest_quote(c, i["ticker"], n)
    bars = sv.load_bars(c, i["ticker"], n)
    adj = adjusted_closes(bars, sv.load_actions(c, i["ticker"]), "prix")[-120:]
    claims = [{"id": x["id"], "claim_type": x["claim_type"], "stage": x["stage"], "event_date": x["event_date"], "status": x["status"],
               "reason": x["status_reason"], "confirmed_fields": x["confirmed_fields"], "superseded_by": x["superseded_by"]}
              for x in sv.claim_statuses(c, i["ticker"])]
    news = [e for e in sv.news_feed(c, "tout", None, 200) if i["ticker"] in (e["tickers"] or [])][:20]
    return {"instrument": {k: i[k] for k in ("ticker", "name", "sector", "is_bank")},
            "quote": None if not q else {"price": q.price, "session_date": q.session_date, "kind": q.kind, "source_type": q.source_type,
                                         "observed_at": q.observed_at, "freshness": quote_freshness(q, n, cfg)},
            "chart": [{"date": d, "close": round(v, 4)} for d, v in adj], "chart_basis": "Clôtures officielles ajustées des divisions",
            "claims": claims, "news": news}


@app.get("/v1/news")
def news(scope: str = Query("tout", pattern="^(tout|portefeuille|watchlist)$"), u=Depends(optional_user), c=Depends(conn)):
    tick = None
    if scope != "tout":
        if not u:
            raise HTTPException(401, "Authentification requise pour ce filtre")
        tick = sv.holding_tickers(c, u["id"]) if scope == "portefeuille" else sv.watch_tickers(c, u["id"])
    return {"scope": scope, "events": sv.news_feed(c, scope, tick)}


@app.get("/v1/news/{event_id}")
def news_event(event_id: int, c=Depends(conn)):
    for e in sv.news_feed(c, "tout", None, 1000):
        if e["id"] == event_id:
            return e
    raise HTTPException(404, "Événement introuvable")


@app.get("/v1/claims/{claim_id}")
def claim(claim_id: int, c=Depends(conn)):
    d = sv.claim_detail(c, claim_id)
    if not d:
        raise HTTPException(404, "Affirmation introuvable")
    return d


@app.get("/v1/sources/providers")
def providers():
    return PROVIDERS


# ------------------------------------------------------------------ authentification
@app.post("/v1/auth/register")
def register(body: dict = Body(...), c=Depends(conn)):
    email = str(body.get("email", "")).strip().lower(); pw = str(body.get("password", ""))
    if "@" not in email or len(pw) < 8:
        raise HTTPException(422, "E-mail valide et mot de passe d’au moins 8 caractères requis")
    if c.execute(T("SELECT 1 FROM users WHERE email=:e"), {"e": email}).first():
        raise HTTPException(409, "Compte existant")
    uid = c.execute(T("INSERT INTO users(email,password_hash,is_admin,created_at) VALUES (:e,:p,:a,:n) RETURNING id"),
                    {"e": email, "p": hash_password(pw), "a": email in settings().admin_emails, "n": now()}).scalar()
    return _issue(c, uid)


@app.post("/v1/auth/login")
def login(body: dict = Body(...), c=Depends(conn)):
    r = c.execute(T("SELECT * FROM users WHERE email=:e"), {"e": str(body.get("email", "")).strip().lower()}).mappings().first()
    if not r or not verify_password(str(body.get("password", "")), r["password_hash"]):
        raise HTTPException(401, "Identifiants invalides")
    return _issue(c, r["id"])


def _issue(c, uid):
    tok = new_token()
    c.execute(T("INSERT INTO auth_tokens(token_hash,user_id,created_at,expires_at) VALUES (:h,:u,:n,:x)"),
              {"h": token_hash(tok), "u": uid, "n": now(), "x": now() + timedelta(days=settings().token_ttl_days)})
    adm = c.execute(T("SELECT is_admin FROM users WHERE id=:u"), {"u": uid}).scalar()
    return {"token": tok, "user_id": uid, "is_admin": adm}


@app.post("/v1/auth/logout")
def logout(authorization: str = Header(...), c=Depends(conn)):
    c.execute(T("DELETE FROM auth_tokens WHERE token_hash=:h"), {"h": token_hash(authorization[7:].strip())})
    return {"ok": True}


# ------------------------------------------------------------------ profil
@app.get("/v1/me/profile")
def get_profile(u=Depends(current_user), c=Depends(conn)):
    p = sv.load_profile(c, u["id"]) or from_dict({})
    d = to_public(p, now().date())
    d["sector_exposure"] = sector_exposure(p)
    return d


@app.put("/v1/me/profile")
def put_profile(body: dict = Body(...), u=Depends(current_user), c=Depends(conn)):
    data = dict(body.get("data") or {})
    confirm = bool(body.get("confirm"))
    hs = sv.holding_tickers(c, u["id"])
    prof = from_dict({**data, "holdings": [{"ticker": t, "amount_mad": 1} for t in hs]}, confirmed=confirm)
    if data.get("holdings_status") == "aucune" and hs:
        raise HTTPException(422, {"errors": ["Des positions sont enregistrées : supprimez-les ou choisissez « Positions détenues »"]})
    errs = validate(prof, now().date())
    if confirm and errs:
        raise HTTPException(422, {"errors": errs})
    old = c.execute(T("SELECT data FROM profiles WHERE user_id=:u"), {"u": u["id"]}).scalar() or {}
    if "peak_value" in old:
        data["peak_value"] = old["peak_value"]
    sv.save_profile(c, u["id"], data, now(), confirm)
    stats = sv.recompute_user(c, u["id"], now(), None, "Profil modifié : réévaluation des signaux")
    out = get_profile(u, c)
    out["reassessment"] = stats
    return out


@app.get("/v1/me/sector-exposure")
def get_sector_exposure(u=Depends(current_user), c=Depends(conn)):
    return sector_exposure(sv.load_profile(c, u["id"]) or from_dict({}))


# ------------------------------------------------------------------ idées personnalisées
def _signals(c, uid):
    return [dict(r) for r in c.execute(T("SELECT * FROM signals WHERE user_id=:u ORDER BY ticker,horizon"), {"u": uid}).mappings()]


@app.get("/v1/me/ideas")
def ideas(u=Depends(current_user), c=Depends(conn)):
    n = now()
    p = sv.load_profile(c, u["id"])
    ok, msg = personalization_gate(p, n.date())
    st = sv.status(c, n, settings().data_mode)
    if not ok:
        return {"gate": False, "message": GATE_MESSAGE, "conclusion": GATE_MESSAGE, "status": st, "ideas": None}
    sigs = [s for s in _signals(c, u["id"]) if s["status"] == "actif"]
    payloads = [s["payload"] for s in sigs]
    research_sufficient = st["coverage"]["quotes_fresh"]
    sl = en.shortlist(payloads, research_sufficient)
    port = sv.portfolio_state(c, u["id"], p, n)
    plan = en.combined_plan(payloads, p, port)
    act = [i for i in payloads if i["actionable"]]
    revalider = [{"ticker": s["ticker"], "horizon": s["horizon"], "reason": s["payload"].get("withdraw_reason")} for s in _signals(c, u["id"]) if s["status"] == "a_revalider"]
    if act:
        conclusion = f"{len(act)} idée(s) à étudier — à confirmer par vous avant toute décision"
    elif any(sl[h]["message"] == en.DONNEES_INSUFFISANTES for h in sl):
        conclusion = "Données insuffisantes pour conclure : attendez des données vérifiées"
    else:
        conclusion = "Attendre : " + en.AUCUNE
    holdings = []
    for h in c.execute(T("SELECT * FROM holdings WHERE user_id=:u"), {"u": u["id"]}).mappings():
        q = sv.latest_quote(c, h["ticker"], n)
        broken = any(x["status"] in ("Corrigée / retirée", "Sources contradictoires") and x["claim_type"] != "autre"
                     for x in sv.claim_statuses(c, h["ticker"]) if x["created_at"] >= datetime.combine(h["opened_at"], datetime.min.time(), tzinfo=n.tzinfo)) if h["opened_at"] else False
        holdings.append(en.holding_advice(h["ticker"], broken, q.price if q and q.kind == "cloture_officielle" else None,
                                          None if h["invalidation_price"] is None else float(h["invalidation_price"]), False))
    return {"gate": True, "conclusion": conclusion, "status": st, "court": sl["court"], "long": sl["long"], "plan": plan,
            "a_revalider": revalider, "holdings_advice": holdings, "profile_version": p.version, "config_version": scoring_config()["version"],
            "disclaimer": "Outil de recherche : aucune exécution d’ordre, aucune garantie de rendement."}


@app.get("/v1/me/stock/{ticker}")
def my_stock(ticker: str, u=Depends(current_user), c=Depends(conn)):
    base = instrument_detail(ticker, c)
    p = sv.load_profile(c, u["id"])
    ok, msg = personalization_gate(p, now().date())
    if not ok:
        base["personal"] = {"gate": False, "message": GATE_MESSAGE}
        return base
    sigs = [s for s in _signals(c, u["id"]) if s["ticker"] == ticker.upper()]
    hist = {}
    for s in sigs:
        hist[s["horizon"]] = [dict(v) for v in c.execute(T("SELECT revision,label,reason,at FROM signal_versions WHERE signal_id=:i ORDER BY revision"), {"i": s["id"]}).mappings()]
    base["personal"] = {"gate": True, "signals": [{**s["payload"], "status": s["status"], "revision": s["revision"]} for s in sigs], "history": hist,
                        "thesis_notes": [dict(r) for r in c.execute(T("SELECT note,at FROM thesis_notes WHERE user_id=:u AND ticker=:t ORDER BY at DESC"), {"u": u["id"], "t": ticker.upper()}).mappings()]}
    return base


# ------------------------------------------------------------------ portefeuille
@app.get("/v1/me/holdings")
def get_holdings(u=Depends(current_user), c=Depends(conn)):
    n = now(); out = []
    for h in c.execute(T("SELECT * FROM holdings WHERE user_id=:u ORDER BY ticker"), {"u": u["id"]}).mappings():
        q = sv.latest_quote(c, h["ticker"], n)
        cost = float(h["quantity"]) * float(h["avg_price"]) + float(h["fees"]) if h["quantity"] and h["avg_price"] else float(h["amount_mad"])
        val = float(h["quantity"]) * q.price if (h["quantity"] and q) else None
        out.append({**dict(h), "last_price": q.price if q else None, "last_price_date": q.session_date if q else None,
                    "market_value": val, "unrealized_pnl": None if val is None else val - cost, "cost_basis": cost,
                    "pnl_note": "Valorisation au dernier cours de référence — pas un prix de vente garanti"})
    return out


def _after_holdings_change(c, uid):
    hs = sv.holding_tickers(c, uid)
    c.execute(T("UPDATE profiles SET data = data || CAST(:d AS jsonb) WHERE user_id=:u"),
              {"d": sv.J({"holdings_status": "renseigne" if hs else "non_renseigne"}), "u": uid})
    sv.bump_profile_version(c, uid, now())
    sv.recompute_user(c, uid, now(), None, "Positions modifiées : réévaluation")


@app.post("/v1/me/holdings")
def add_holding(body: dict = Body(...), u=Depends(current_user), c=Depends(conn)):
    t = str(body.get("ticker", "")).upper().strip()
    qty = body.get("quantity"); avg = body.get("avg_price"); amt = body.get("amount_mad")
    if not t:
        raise HTTPException(422, "Ticker requis")
    if amt in (None, "") and qty and avg:
        amt = float(qty) * float(avg)
    if amt in (None, "") or float(amt) <= 0:
        raise HTTPException(422, "Montant approximatif (MAD) requis et positif")
    c.execute(T("""INSERT INTO holdings(user_id,ticker,quantity,avg_price,fees,amount_mad,realized_pnl,invalidation_price,opened_at)
        VALUES (:u,:t,:q,:a,:f,:m,:r,:inv,:o)"""),
              {"u": u["id"], "t": t, "q": qty, "a": avg, "f": body.get("fees") or 0, "m": amt, "r": body.get("realized_pnl") or 0,
               "inv": body.get("invalidation_price"), "o": body.get("opened_at") or now().date()})
    _after_holdings_change(c, u["id"])
    return {"ok": True}


@app.delete("/v1/me/holdings/{hid}")
def del_holding(hid: int, u=Depends(current_user), c=Depends(conn)):
    n = c.execute(T("DELETE FROM holdings WHERE id=:i AND user_id=:u"), {"i": hid, "u": u["id"]}).rowcount
    if not n:
        raise HTTPException(404, "Position introuvable")
    _after_holdings_change(c, u["id"])
    return {"ok": True}


@app.post("/v1/me/holdings/import")
def import_holdings(csv_text: str = Body(..., media_type="text/csv"), u=Depends(current_user), c=Depends(conn)):
    ok, errs = 0, []
    for i, row in enumerate(csv.DictReader(io.StringIO(csv_text)), start=2):
        try:
            add_body = {k: (row.get(k) or None) for k in ("ticker", "quantity", "avg_price", "fees", "amount_mad", "invalidation_price", "opened_at")}
            add_holding(add_body, u, c); ok += 1
        except HTTPException as e:
            errs.append(f"ligne {i} : {e.detail}")
        except Exception as e:  # noqa: BLE001
            errs.append(f"ligne {i} : {e}")
    return {"imported": ok, "errors": errs}


@app.get("/v1/me/watchlist")
def get_watch(u=Depends(current_user), c=Depends(conn)):
    return sorted(sv.watch_tickers(c, u["id"]))


@app.post("/v1/me/watchlist/{ticker}")
def add_watch(ticker: str, u=Depends(current_user), c=Depends(conn)):
    c.execute(T("INSERT INTO watchlist VALUES (:u,:t) ON CONFLICT DO NOTHING"), {"u": u["id"], "t": ticker.upper()})
    return {"ok": True}


@app.delete("/v1/me/watchlist/{ticker}")
def del_watch(ticker: str, u=Depends(current_user), c=Depends(conn)):
    c.execute(T("DELETE FROM watchlist WHERE user_id=:u AND ticker=:t"), {"u": u["id"], "t": ticker.upper()})
    return {"ok": True}


@app.post("/v1/me/thesis")
def add_thesis(body: dict = Body(...), u=Depends(current_user), c=Depends(conn)):
    c.execute(T("INSERT INTO thesis_notes(user_id,ticker,note,at) VALUES (:u,:t,:n,:a)"),
              {"u": u["id"], "t": str(body["ticker"]).upper(), "n": str(body["note"])[:2000], "a": now()})
    return {"ok": True}


# ------------------------------------------------------------------ alertes
@app.get("/v1/me/alerts")
def get_alerts(u=Depends(current_user), c=Depends(conn)):
    return [dict(r) for r in c.execute(T("SELECT id,kind,status,ticker,title,body,open_target,created_at,sent_at,read_at,cancel_reason FROM alerts WHERE user_id=:u AND status IN ('envoyee','annulee') ORDER BY id DESC LIMIT 200"), {"u": u["id"]}).mappings()]


@app.post("/v1/me/alerts/{aid}/read")
def read_alert(aid: int, u=Depends(current_user), c=Depends(conn)):
    c.execute(T("UPDATE alerts SET read_at=:n WHERE id=:i AND user_id=:u"), {"n": now(), "i": aid, "u": u["id"]})
    return {"ok": True}


@app.get("/v1/me/alert-settings")
def get_alert_settings(u=Depends(current_user), c=Depends(conn)):
    return {**sv.alert_settings(c, u["id"]), "push_server_configured": push_configured(),
            "note": "Les alertes d’information ne sont jamais des alertes de transaction. La réception push n’est pas garantie si l’appareil est hors ligne ou l’application arrêtée de force."}


@app.put("/v1/me/alert-settings")
def put_alert_settings(body: dict = Body(...), u=Depends(current_user), c=Depends(conn)):
    data = {k: bool(body[k]) for k in ("factual_news", "trade_alerts", "price_levels") if k in body}
    c.execute(T("INSERT INTO alert_settings(user_id,data) VALUES (:u,CAST(:d AS jsonb)) ON CONFLICT (user_id) DO UPDATE SET data=alert_settings.data || CAST(:d AS jsonb)"),
              {"u": u["id"], "d": sv.J(data)})
    return sv.alert_settings(c, u["id"])


@app.post("/v1/me/push-token")
def push_token(body: dict = Body(...), u=Depends(current_user), c=Depends(conn)):
    c.execute(T("INSERT INTO push_tokens(user_id,token,created_at) VALUES (:u,:t,:n) ON CONFLICT DO NOTHING"),
              {"u": u["id"], "t": str(body["token"])[:4096], "n": now()})
    return {"ok": True, "push_server_configured": push_configured()}


# ------------------------------------------------------------------ sources connectées
@app.get("/v1/me/sources")
def my_sources(u=Depends(current_user), c=Depends(conn)):
    own = [dict(r) for r in c.execute(T("SELECT id,name,kind,url,tier,enabled,verified_live,status,last_success_at,last_error,next_check_at FROM sources WHERE owner_user_id=:u ORDER BY id"), {"u": u["id"]}).mappings()]
    toks = [dict(r) for r in c.execute(T("SELECT provider,scopes,created_at FROM source_tokens WHERE user_id=:u"), {"u": u["id"]}).mappings()]
    return {"global": sv.status(c, now(), settings().data_mode)["sources"], "mine": own, "connected_accounts": toks, "providers": PROVIDERS,
            "encryption_configured": TokenCipher().enabled}


@app.post("/v1/me/sources/rss")
def add_rss(body: dict = Body(...), u=Depends(current_user), c=Depends(conn)):
    url = str(body.get("url", "")).strip()
    if not url.startswith("https://"):
        raise HTTPException(422, "Seuls les flux HTTPS sont acceptés")
    tier = "prioritaire" if body.get("tier") == "prioritaire" else "large"
    sid = c.execute(T("""INSERT INTO sources(owner_user_id,name,kind,url,tier,enabled,availability,can_read,refresh_limit,status)
        VALUES (:u,:n,'rss',:url,:t,true,'disponible','Titres, liens, dates et résumés du flux',:rl,'Non vérifié') RETURNING id"""),
                    {"u": u["id"], "n": str(body.get("name") or url)[:200], "url": url, "t": tier, "rl": "15 min" if tier == "prioritaire" else "60 min"}).scalar()
    return {"id": sid, "status": "Non vérifié", "note": "Le flux sera vérifié lors de la première récupération réussie par le worker. Une source connectée ne rend pas ses publications vérifiées."}


@app.delete("/v1/me/sources/{sid}")
def del_source(sid: int, u=Depends(current_user), c=Depends(conn)):
    c.execute(T("DELETE FROM sources WHERE id=:i AND owner_user_id=:u"), {"i": sid, "u": u["id"]})
    return {"ok": True}


def _oauth_cfg(provider):
    p = provider.upper()
    cid = os.environ.get(f"OAUTH_{p}_CLIENT_ID")
    if not cid:
        return None
    return {"client_id": cid, "client_secret": os.environ.get(f"OAUTH_{p}_CLIENT_SECRET", ""),
            "authorize": os.environ.get(f"OAUTH_{p}_AUTHORIZE_URL", "https://x.com/i/oauth2/authorize" if p == "X" else ""),
            "token": os.environ.get(f"OAUTH_{p}_TOKEN_URL", "https://api.x.com/2/oauth2/token" if p == "X" else ""),
            "scopes": next((x.get("scopes", "") for x in PROVIDERS if x["provider"] == provider), "")}


@app.post("/v1/me/sources/oauth/{provider}/start")
def oauth_start(provider: str, u=Depends(current_user), c=Depends(conn)):
    cfg = _oauth_cfg(provider)
    if not cfg:
        raise HTTPException(409, "Fournisseur non configuré sur le serveur : indisponible. Utilisez un flux RSS approuvé ou un lien manuel.")
    if not TokenCipher().enabled:
        raise HTTPException(409, "Chiffrement des jetons non configuré (TOKEN_ENCRYPTION_KEY) : connexion refusée")
    state = secrets.token_urlsafe(24); verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    c.execute(T("INSERT INTO oauth_states VALUES (:s,:u,:p,:v,:n)"), {"s": state, "u": u["id"], "p": provider, "v": verifier, "n": now()})
    q = {"response_type": "code", "client_id": cfg["client_id"], "redirect_uri": settings().public_base_url.rstrip("/") + "/v1/oauth/callback",
         "scope": cfg["scopes"], "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    return {"authorize_url": cfg["authorize"] + "?" + urlencode(q), "scopes": cfg["scopes"],
            "note": "Lecture seule. Ne saisissez jamais votre mot de passe dans l’application ; l’autorisation se fait sur le site du fournisseur."}


@app.get("/v1/oauth/callback", response_class=PlainTextResponse)
def oauth_callback(state: str, code: str, c=Depends(conn)):
    st = c.execute(T("DELETE FROM oauth_states WHERE state=:s RETURNING *"), {"s": state}).mappings().first()
    if not st or (now() - st["created_at"]).total_seconds() > 900:
        raise HTTPException(400, "État OAuth invalide ou expiré")
    cfg = _oauth_cfg(st["provider"])
    import httpx
    r = httpx.post(cfg["token"], data={"grant_type": "authorization_code", "code": code, "client_id": cfg["client_id"],
                                       "redirect_uri": settings().public_base_url.rstrip("/") + "/v1/oauth/callback", "code_verifier": st["verifier"]},
                   auth=(cfg["client_id"], cfg["client_secret"]) if cfg["client_secret"] else None, timeout=15)
    if r.status_code != 200:
        raise HTTPException(502, "Échange du code refusé par le fournisseur")
    store_source_token(c, st["user_id"], st["provider"], r.text, cfg["scopes"])
    return "Compte connecté en lecture seule. Vous pouvez revenir dans l’application."


def store_source_token(c, user_id, provider, token_json: str, scopes: str):
    enc = TokenCipher().encrypt(token_json)
    c.execute(T("""INSERT INTO source_tokens(user_id,provider,enc_token,scopes,created_at) VALUES (:u,:p,:e,:s,:n)
        ON CONFLICT (user_id,provider) DO UPDATE SET enc_token=EXCLUDED.enc_token, scopes=EXCLUDED.scopes, created_at=EXCLUDED.created_at"""),
              {"u": user_id, "p": provider, "e": enc, "s": scopes, "n": now()})


@app.delete("/v1/me/sources/tokens/{provider}")
def delete_token(provider: str, u=Depends(current_user), c=Depends(conn)):
    c.execute(T("DELETE FROM source_tokens WHERE user_id=:u AND provider=:p"), {"u": u["id"], "p": provider})
    return {"ok": True, "deleted": True}


@app.post("/v1/me/refresh")
def manual_refresh(u=Depends(current_user), c=Depends(conn)):
    c.execute(T("INSERT INTO jobs(kind,payload,created_at) VALUES ('rafraichir',CAST(:p AS jsonb),:n)"), {"p": sv.J({"user": u["id"]}), "n": now()})
    st = sv.status(c, now(), settings().data_mode)
    return {"queued": True, "monitoring": st["monitoring"],
            "note": None if st["monitoring"]["active"] else "Aucun worker actif : la demande sera traitée au démarrage du worker."}


# ------------------------------------------------------------------ paper trading
@app.post("/v1/me/paper/decisions")
def paper_decision(body: dict = Body(...), u=Depends(current_user), c=Depends(conn)):
    t = str(body["ticker"]).upper(); side = body.get("side", "achat"); qty = int(body.get("quantity", 0))
    if side not in ("achat", "vente") or qty < 1:
        raise HTTPException(422, "Sens (achat/vente) et quantité entière ≥ 1 requis")
    sig = [s["payload"] for s in _signals(c, u["id"]) if s["ticker"] == t]
    snap = {"config_version": scoring_config()["version"], "signals": sig,
            "claims": [{"id": x["id"], "status": x["status"], "version": x["version"]} for x in sv.claim_statuses(c, t)],
            "quote": (lambda q: None if not q else {"price": q.price, "date": q.session_date, "kind": q.kind})(sv.latest_quote(c, t, now()))}
    did = c.execute(T("INSERT INTO paper_decisions(user_id,ticker,side,quantity,decided_at,trigger_price,snapshot) VALUES (:u,:t,:s,:q,:d,:tp,CAST(:sn AS jsonb)) RETURNING id"),
                    {"u": u["id"], "t": t, "s": side, "q": qty, "d": now(), "tp": body.get("trigger_price"), "sn": sv.J(snap)}).scalar()
    return {"id": did, "note": "Décision simulée enregistrée — exécution au prochain prix négociable"}


@app.get("/v1/me/paper/report")
def paper_report(u=Depends(current_user), c=Depends(conn)):
    n = now(); cfg = scoring_config()
    p = sv.load_profile(c, u["id"])
    fee = (p.broker_fee_pct if p and p.broker_fee_pct is not None else 0.0)
    trades = []
    for d in c.execute(T("SELECT * FROM paper_decisions WHERE user_id=:u ORDER BY decided_at"), {"u": u["id"]}).mappings():
        d = dict(d)
        if d["fill_date"] is None:
            f = pp.next_tradable_fill(sv.load_bars(c, d["ticker"], n), d["decided_at"], d["side"], d["quantity"], fee, cfg["slippage_pct"])
            if f:
                c.execute(T("UPDATE paper_decisions SET fill_date=:fd, fill_price=:fp, fees=:fe, slippage=:sl WHERE id=:i"),
                          {"fd": f.session_date, "fp": f.exec_price, "fe": f.fees, "sl": f.slippage, "i": d["id"]})
                d.update(fill_date=f.session_date, fill_price=f.exec_price, fees=f.fees, slippage=f.slippage)
        trades.append(d)
    filled = [t for t in trades if t["fill_date"]]
    cash0 = float(p.budget_mad or 0) if p else 0.0
    dates = sorted({b.session_date for t in filled for b in sv.load_bars(c, t["ticker"], n) if b.session_date >= t["fill_date"]})
    equity = []
    for dte in dates:
        cash, val = cash0, 0.0
        for t in filled:
            if t["fill_date"] > dte:
                continue
            sign = 1 if t["side"] == "achat" else -1
            cash -= sign * float(t["fill_price"]) * t["quantity"] + float(t["fees"])
            closes = [b.close for b in sv.load_bars(c, t["ticker"], n) if b.session_date <= dte]
            val += sign * t["quantity"] * (closes[-1] if closes else 0)
        equity.append((dte, cash + val))
    masi = [(b.session_date, b.close) for b in sv.load_bars(c, "MASI", n)]
    rep = pp.report(trades, equity, masi, {"tickers": sorted({t["ticker"] for t in trades}), "filled": len(filled), "pending": len(trades) - len(filled)})
    rep["trades"] = [{k: t[k] for k in ("id", "ticker", "side", "quantity", "decided_at", "fill_date", "fill_price", "fees", "slippage")} for t in trades]
    return rep


# ------------------------------------------------------------------ flux manuel (administrateur des données)
@app.post("/v1/admin/instruments")
def admin_instruments(body: list = Body(...), u=Depends(admin_user), c=Depends(conn)):
    for d in body:
        sv.upsert_instrument(c, d)
    return {"count": len(body)}


@app.post("/v1/admin/prices/import")
def admin_prices(csv_text: str = Body(..., media_type="text/csv"), source_type: str = Query("manuel"), u=Depends(admin_user), c=Depends(conn)):
    try:
        return sv.import_prices_csv(c, csv_text, source_type, now())
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/v1/admin/corporate-actions")
def admin_actions(body: dict = Body(...), u=Depends(admin_user), c=Depends(conn)):
    c.execute(T("INSERT INTO corporate_actions(ticker,ex_date,kind,ratio,amount,claim_id) VALUES (:t,:d,:k,:r,:a,:c) ON CONFLICT DO NOTHING"),
              {"t": body["ticker"].upper(), "d": body["ex_date"], "k": body["kind"], "r": body.get("ratio"), "a": body.get("amount"), "c": body.get("claim_id")})
    return {"ok": True}


@app.post("/v1/admin/fundamentals")
def admin_fund(body: dict = Body(...), u=Depends(admin_user), c=Depends(conn)):
    if not str(body.get("source_url", "")).startswith("https://"):
        raise HTTPException(422, "Lien HTTPS vers le document source requis")
    c.execute(T("""INSERT INTO fundamentals(ticker,period,basis,data,published_at,source_url) VALUES (:t,:p,:b,CAST(:d AS jsonb),:pub,:s)
        ON CONFLICT (ticker,period,basis) DO UPDATE SET data=EXCLUDED.data, published_at=EXCLUDED.published_at, source_url=EXCLUDED.source_url"""),
              {"t": body["ticker"].upper(), "p": body["period"], "b": body.get("basis", "consolide"), "d": sv.J(body["data"]), "pub": body["published_at"], "s": body["source_url"]})
    return {"ok": True}


@app.post("/v1/admin/peer-groups")
def admin_peers(body: dict = Body(...), u=Depends(admin_user), c=Depends(conn)):
    c.execute(T("INSERT INTO peer_groups VALUES (:n,CAST(:t AS jsonb),:b,:d) ON CONFLICT (name) DO UPDATE SET tickers=EXCLUDED.tickers, basis=EXCLUDED.basis, description=EXCLUDED.description"),
              {"n": body["name"], "t": sv.J(body["tickers"]), "b": body.get("basis", "consolide"), "d": body["description"]})
    return {"ok": True}


@app.post("/v1/admin/claims")
def admin_claim(body: dict = Body(...), u=Depends(admin_user), c=Depends(conn)):
    cid = sv.create_claim(c, body, now())
    for e in body.get("evidence", []):
        sv.add_evidence(c, cid, e, now())
    r = sv.verify_claim(c, cid, now())
    if r["changed"]:
        sv.recompute_all(c, now(), {r["ticker"]}, "Affirmation vérifiée")
    return r


@app.post("/v1/admin/claims/{cid}/evidence")
def admin_evidence(cid: int, body: dict = Body(...), u=Depends(admin_user), c=Depends(conn)):
    sv.add_evidence(c, cid, body, now())
    r = sv.verify_claim(c, cid, now())
    if r["changed"]:
        sv.recompute_all(c, now(), {r["ticker"]}, "Nouvelle preuve")
    return r


@app.post("/v1/admin/claims/{cid}/verify")
def admin_verify(cid: int, u=Depends(admin_user), c=Depends(conn)):
    return sv.verify_claim(c, cid, now())


@app.post("/v1/admin/claims/{cid}/correct")
def admin_correct(cid: int, body: dict = Body(...), u=Depends(admin_user), c=Depends(conn)):
    r = sv.correct_claim(c, cid, body, now())
    for e in body.get("evidence", []):
        sv.add_evidence(c, r["new"], e, now())
    v = sv.verify_claim(c, r["new"], now())
    sv.recompute_all(c, now(), {r["ticker"]}, "Correction : preuve remplacée")
    return {**r, "new_status": v["status"]}


@app.post("/v1/admin/articles")
def admin_article(body: dict = Body(...), u=Depends(admin_user), c=Depends(conn)):
    a = nw.Article(url=body["url"], source_name=body.get("source_name", "Lien manuel"), headline=body["headline"],
                   published_at=datetime.fromisoformat(body["published_at"]) if body.get("published_at") else None, detected_at=now(),
                   lang=body.get("lang", "fr"), accessible=bool(body.get("accessible")), body=body.get("body"),
                   tickers=[t.upper() for t in body.get("tickers", [])], event_type=body.get("event_type"),
                   event_date=body.get("event_date") and datetime.fromisoformat(body["event_date"]).date(), origin_ref=body.get("origin_ref"),
                   declared_kind=body.get("declared_kind", "presse"))
    r = sv.ingest_article(c, a, now())
    if r.get("tickers"):
        sv.recompute_all(c, now(), set(r["tickers"]), "Nouvelle information")
    return r


@app.post("/v1/admin/analysis/run")
def admin_run(u=Depends(admin_user), c=Depends(conn)):
    res = sv.recompute_all(c, now(), None, "Analyse manuelle")
    d = sv.dispatch_alerts(c, now())
    return {"recompute": {str(k): v for k, v in res.items()}, "dispatch": d}
