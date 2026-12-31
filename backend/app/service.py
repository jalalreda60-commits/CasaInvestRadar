"""Couche d'orchestration base de données : partagée par l'API et le worker (même porte, mêmes règles)."""
import csv
import io
import json
import math
from datetime import date, datetime, timedelta

import sqlalchemy as sa

from .config import scoring_config
from .domain import engine as en
from .domain import news as nw
from .domain import verification as vf
from .domain.market import Action, Bar, Quote, adjusted_closes, median_traded_value, relative_momentum_pp, zero_trade_sessions
from .domain.profile import Profile, from_dict, personalization_gate
from .domain.scoring import peer_percentile
from .push import send_push

T = sa.text


def J(x):
    return json.dumps(x, default=str, ensure_ascii=False)


# ---------------------------------------------------------------- instruments & marché
def upsert_instrument(c, d: dict):
    c.execute(T("""INSERT INTO instruments(ticker,name,sector,is_bank,aliases,ir_domains,peer_group,listed)
        VALUES (:t,:n,:s,:b,CAST(:a AS jsonb),CAST(:i AS jsonb),:p,:l)
        ON CONFLICT (ticker) DO UPDATE SET name=EXCLUDED.name, sector=EXCLUDED.sector, is_bank=EXCLUDED.is_bank,
        aliases=EXCLUDED.aliases, ir_domains=EXCLUDED.ir_domains, peer_group=EXCLUDED.peer_group, listed=EXCLUDED.listed"""),
              {"t": d["ticker"].upper(), "n": d["name"], "s": d["sector"], "b": bool(d.get("is_bank")), "a": J(d.get("aliases", [])),
               "i": J(d.get("ir_domains", [])), "p": d.get("peer_group"), "l": d.get("listed", True)})


def instruments(c) -> list[dict]:
    return [dict(r) for r in c.execute(T("SELECT * FROM instruments ORDER BY ticker")).mappings()]


def instrument(c, t):
    r = c.execute(T("SELECT * FROM instruments WHERE ticker=:t"), {"t": t.upper()}).mappings().first()
    return dict(r) if r else None


def import_prices_csv(c, text: str, source_type: str, now: datetime) -> dict:
    """CSV : ticker,date,close,volume,traded_value[,open][,kind]. Les lignes invalides sont rejetées, jamais devinées."""
    if source_type not in ("officiel", "manuel", "test_synthetique"):
        raise ValueError("source_type invalide")
    ok, errors = 0, []
    for n, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        try:
            t = row["ticker"].strip().upper()
            d = date.fromisoformat(row["date"].strip())
            close = float(row["close"])
            vol = int(float(row.get("volume") or 0))
            tv = float(row.get("traded_value") or 0)
            op = float(row["open"]) if row.get("open") not in (None, "") else None
            kind = (row.get("kind") or "cloture_officielle").strip()
            if close <= 0 or vol < 0 or tv < 0 or kind not in ("cloture_officielle", "intraday"):
                raise ValueError("valeurs hors limites")
            obs = datetime.fromisoformat(row["observed_at"]) if row.get("observed_at") else now
            c.execute(T("""INSERT INTO bars(ticker,session_date,kind,open,close,volume,traded_value,source_type,observed_at,available_at)
                VALUES (:t,:d,:k,:o,:c,:v,:tv,:s,:obs,:av) ON CONFLICT (ticker,session_date,kind) DO UPDATE SET
                open=EXCLUDED.open, close=EXCLUDED.close, volume=EXCLUDED.volume, traded_value=EXCLUDED.traded_value,
                source_type=EXCLUDED.source_type, observed_at=EXCLUDED.observed_at, available_at=EXCLUDED.available_at"""),
                      {"t": t, "d": d, "k": kind, "o": op, "c": close, "v": vol, "tv": tv, "s": source_type, "obs": obs, "av": now})
            ok += 1
        except Exception as ex:  # noqa: BLE001
            errors.append(f"ligne {n} : {ex}")
    return {"imported": ok, "errors": errors}


def load_bars(c, t, now, kind="cloture_officielle") -> list[Bar]:
    rows = c.execute(T("SELECT * FROM bars WHERE ticker=:t AND kind=:k AND available_at<=:n ORDER BY session_date"),
                     {"t": t, "k": kind, "n": now}).mappings()
    return [Bar(r["session_date"], float(r["close"]), int(r["volume"]), float(r["traded_value"]),
                None if r["open"] is None else float(r["open"]), r["kind"], r["observed_at"], r["available_at"]) for r in rows]


def latest_quote(c, t, now) -> Quote | None:
    r = c.execute(T("SELECT * FROM bars WHERE ticker=:t AND available_at<=:n ORDER BY observed_at DESC LIMIT 1"),
                  {"t": t, "n": now}).mappings().first()
    if not r:
        return None
    return Quote(float(r["close"]), r["session_date"], r["observed_at"], r["kind"], r["source_type"])


def load_actions(c, t) -> list[Action]:
    rows = c.execute(T("SELECT * FROM corporate_actions WHERE ticker=:t ORDER BY ex_date"), {"t": t}).mappings()
    return [Action(r["ex_date"], r["kind"], None if r["ratio"] is None else float(r["ratio"]),
                   None if r["amount"] is None else float(r["amount"])) for r in rows]


# ---------------------------------------------------------------- affirmations & vérification
def create_claim(c, d: dict, now) -> int:
    cid = c.execute(T("""INSERT INTO claims(ticker,claim_type,stage,fields,event_date,material,supersedes,created_at,updated_at)
        VALUES (:t,:ty,:st,CAST(:f AS jsonb),:ed,:m,:sup,:n,:n) RETURNING id"""),
                    {"t": d["ticker"].upper(), "ty": d["claim_type"], "st": d.get("stage"), "f": J(d.get("fields", {})),
                     "ed": d.get("event_date"), "m": d.get("material", True), "sup": d.get("supersedes"), "n": now}).scalar()
    return cid


def add_evidence(c, claim_id: int, e: dict, now) -> int:
    return c.execute(T("""INSERT INTO evidence(claim_id,url,declared_kind,reputable,origin_ref,passage,document_page,accessible,
        is_screenshot,stance,field_values,lang,published_at,retrieved_at,raw_text) VALUES (:c,:u,:k,:r,:o,:p,:dp,:a,:s,:st,
        CAST(:fv AS jsonb),:l,:pub,:n,:raw) RETURNING id"""),
                     {"c": claim_id, "u": e["url"], "k": e.get("declared_kind", "inconnu"), "r": bool(e.get("reputable")),
                      "o": e.get("origin_ref"), "p": e.get("passage"), "dp": e.get("document_page"), "a": bool(e.get("accessible")),
                      "s": bool(e.get("is_screenshot")), "st": e.get("stance", "supporte"), "fv": J(e.get("field_values", {})),
                      "l": e.get("lang"), "pub": e.get("published_at"), "n": now, "raw": e.get("raw_text")}).scalar()


def _claim_obj(r) -> vf.Claim:
    return vf.Claim(ticker=r["ticker"], claim_type=r["claim_type"], fields=r["fields"] or {}, stage=r["stage"],
                    event_date=r["event_date"], retracted=r["retracted"], superseded_by=r["superseded_by"], id=r["id"])


def _evidence_objs(c, claim_id) -> list[vf.Evidence]:
    rows = c.execute(T("SELECT * FROM evidence WHERE claim_id=:c ORDER BY id"), {"c": claim_id}).mappings()
    return [vf.Evidence(url=r["url"], declared_kind=r["declared_kind"], reputable=r["reputable"], origin_ref=r["origin_ref"],
                        passage=r["passage"], document_page=r["document_page"], accessible=r["accessible"],
                        is_screenshot=r["is_screenshot"], stance=r["stance"], field_values=r["field_values"] or {},
                        published_at=r["published_at"], raw_text=r["raw_text"], id=r["id"]) for r in rows]


def verify_claim(c, claim_id: int, now) -> dict:
    r = c.execute(T("SELECT * FROM claims WHERE id=:i"), {"i": claim_id}).mappings().first()
    if not r:
        raise KeyError("claim")
    ins = instrument(c, r["ticker"]) or {"ir_domains": []}
    a = vf.assess(_claim_obj(r), _evidence_objs(c, claim_id), ins.get("ir_domains") or [])
    changed = a.status != r["status"] or J(a.confirmed_fields) != J(r["confirmed_fields"] or {})
    c.execute(T("UPDATE claims SET status=:s, status_reason=:re, confirmed_fields=CAST(:cf AS jsonb), updated_at=:n, version=version+:dv WHERE id=:i"),
              {"s": a.status, "re": a.reason, "cf": J(a.confirmed_fields), "n": now, "i": claim_id, "dv": 1 if changed else 0})
    if changed:
        c.execute(T("INSERT INTO claim_history(claim_id,status,reason,snapshot,at) VALUES (:i,:s,:r,CAST(:sn AS jsonb),:n)"),
                  {"i": claim_id, "s": a.status, "r": a.reason, "n": now,
                   "sn": J({"confirmed_fields": a.confirmed_fields, "independent": a.independent_confirmations, "other_facts": a.other_facts})})
    return {"claim_id": claim_id, "status": a.status, "reason": a.reason, "changed": changed, "ticker": r["ticker"],
            "independent_confirmations": a.independent_confirmations, "origins": a.origins_supporting,
            "confirmed_fields": a.confirmed_fields, "other_facts": a.other_facts, "confidence": vf.evidence_confidence(a)}


def correct_claim(c, old_id: int, new: dict, now) -> dict:
    """La correction remplace l'ancienne affirmation (historique conservé) puis les signaux concernés sont recalculés."""
    new["supersedes"] = old_id
    old = c.execute(T("SELECT ticker FROM claims WHERE id=:i"), {"i": old_id}).scalar()
    new.setdefault("ticker", old)
    nid = create_claim(c, new, now)
    c.execute(T("UPDATE claims SET superseded_by=:n, updated_at=:t WHERE id=:o"), {"n": nid, "t": now, "o": old_id})
    verify_claim(c, old_id, now)
    return {"old": old_id, "new": nid, "ticker": old}


def claim_detail(c, claim_id) -> dict | None:
    r = c.execute(T("SELECT * FROM claims WHERE id=:i"), {"i": claim_id}).mappings().first()
    if not r:
        return None
    ev = [dict(x) for x in c.execute(T("SELECT id,url,declared_kind,reputable,origin_ref,passage,document_page,accessible,is_screenshot,stance,field_values,lang,published_at,retrieved_at FROM evidence WHERE claim_id=:i ORDER BY id"), {"i": claim_id}).mappings()]
    hist = [dict(x) for x in c.execute(T("SELECT status,reason,snapshot,at FROM claim_history WHERE claim_id=:i ORDER BY id"), {"i": claim_id}).mappings()]
    d = dict(r); d["evidence"] = ev; d["history"] = hist
    return d


def claim_statuses(c, ticker) -> list[dict]:
    return [dict(r) for r in c.execute(T("SELECT * FROM claims WHERE ticker=:t ORDER BY id"), {"t": ticker}).mappings()]


# ---------------------------------------------------------------- actualités
def ingest_article(c, a: nw.Article, now, cfg=None) -> dict:
    """Idempotent (URL unique). Une carte par événement ; une version plus ancienne ne redevient jamais courante."""
    cfg = cfg or scoring_config()
    ins_all = instruments(c)
    if not a.tickers:
        a.tickers = nw.match_tickers(a.headline + " " + (a.body or "" if a.accessible else ""), ins_all)
    if not a.event_type:
        a.event_type = nw.detect_event_type(a.headline + " " + (a.body or "" if a.accessible else ""))
    issuer_domains = [d for i in ins_all if i["ticker"] in a.tickers for d in (i["ir_domains"] or [])]
    scls = nw.source_class(a.url, a.declared_kind, issuer_domains)
    dom = nw.article_domain(a.url)
    aid = c.execute(T("""INSERT INTO news_articles(url,domain,source_name,source_class,headline,published_at,detected_at,lang,accessible,body,
        tickers,event_type,event_date,origin_ref) VALUES (:u,:d,:sn,:sc,:h,:p,:dt,:l,:a,:b,CAST(:t AS jsonb),:et,:ed,:o)
        ON CONFLICT (url) DO NOTHING RETURNING id"""),
                    {"u": a.url, "d": dom, "sn": a.source_name, "sc": scls, "h": a.headline, "p": a.published_at, "dt": a.detected_at,
                     "l": a.lang, "a": a.accessible, "b": a.body if a.accessible else None, "t": J(a.tickers), "et": a.event_type,
                     "ed": a.event_date, "o": a.origin_ref}).scalar()
    if aid is None:
        return {"duplicate": True}
    key = nw.event_key(a)
    summary, note = nw.summarize_fr(a)
    sector = None
    if a.tickers:
        i0 = next((i for i in ins_all if i["ticker"] == a.tickers[0]), None)
        sector = i0["sector"] if i0 else None
    material = nw.is_material(a.event_type)
    eid = c.execute(T("""INSERT INTO news_events(event_key,tickers,sector,event_type,event_date,headline,summary_fr,access_note,source_class,
        material,first_published_at,current_published_at,detected_at) VALUES (:k,CAST(:t AS jsonb),:s,:et,:ed,:h,:sum,:note,:sc,:m,:p,:p,:dt)
        ON CONFLICT (event_key) DO NOTHING RETURNING id"""),
                    {"k": key, "t": J(a.tickers), "s": sector, "et": a.event_type, "ed": a.event_date, "h": a.headline, "sum": summary,
                     "note": note, "sc": scls, "m": material, "p": a.published_at, "dt": a.detected_at}).scalar()
    new_event = eid is not None
    if not new_event:
        ev = c.execute(T("SELECT * FROM news_events WHERE event_key=:k FOR UPDATE"), {"k": key}).mappings().first()
        eid = ev["id"]
        rank_cls = {"non_verifie": 0, "presse": 1, "officiel": 2}
        upd = {}
        if rank_cls[scls] > rank_cls[ev["source_class"]]:
            upd["source_class"] = scls
        if ev["event_date"] is None and a.event_date is not None:
            upd["event_date"] = a.event_date
        if ev["summary_fr"] is None and summary:
            upd["summary_fr"] = summary; upd["access_note"] = note
        if a.published_at and ev["first_published_at"] and a.published_at < ev["first_published_at"]:
            upd["first_published_at"] = a.published_at  # l'original retardé ne remplace pas la version courante
        if a.published_at and ev["current_published_at"] is not None and a.published_at > ev["current_published_at"]:
            upd["current_published_at"] = a.published_at; upd["version"] = ev["version"] + 1; upd["headline"] = a.headline
        for k, v in upd.items():
            c.execute(T(f"UPDATE news_events SET {k}=:v WHERE id=:i"), {"v": v, "i": eid})
        if "version" in upd:
            c.execute(T("INSERT INTO event_versions(event_id,version,article_id,published_at,at) VALUES (:e,:v,:a,:p,:n)"),
                      {"e": eid, "v": upd["version"], "a": aid, "p": a.published_at, "n": now})
    else:
        c.execute(T("INSERT INTO event_versions(event_id,version,article_id,published_at,at) VALUES (:e,1,:a,:p,:n)"),
                  {"e": eid, "a": aid, "p": a.published_at, "n": now})
    c.execute(T("UPDATE news_articles SET event_id=:e WHERE id=:a"), {"e": eid, "a": aid})
    # Piste d'affirmation (jamais confirmée par la seule publication)
    claim_id = None
    if material and a.tickers and len(a.tickers) == 1:
        ev = c.execute(T("SELECT * FROM news_events WHERE id=:i"), {"i": eid}).mappings().first()
        claim_id = ev["claim_id"]
        if claim_id is None:
            claim_id = create_claim(c, {"ticker": a.tickers[0], "claim_type": a.event_type, "event_date": ev["event_date"]}, now)
            c.execute(T("UPDATE news_events SET claim_id=:c WHERE id=:e"), {"c": claim_id, "e": eid})
        passage = a.headline if not a.accessible else (a.headline + " — " + (summary or ""))
        add_evidence(c, claim_id, {"url": a.url, "declared_kind": a.declared_kind, "reputable": scls == "presse" and a.declared_kind == "presse",
                                   "origin_ref": a.origin_ref, "passage": passage if a.accessible else None, "accessible": a.accessible,
                                   "lang": a.lang, "published_at": a.published_at, "raw_text": a.body}, now)
        verify_claim(c, claim_id, now)
    # Alertes factuelles : au plus une par événement et par utilisateur (clé de déduplication)
    ev = c.execute(T("SELECT * FROM news_events WHERE id=:i"), {"i": eid}).mappings().first()
    if nw.factual_alert_allowed(ev["event_type"], ev["event_date"], ev["source_class"], a.detected_at, cfg):
        for u in c.execute(T("SELECT id FROM users")).scalars().all():
            st = alert_settings(c, u)
            if not st["factual_news"]:
                continue
            c.execute(T("""INSERT INTO alerts(user_id,kind,dedupe_key,status,event_id,ticker,title,body,open_target,created_at)
                VALUES (:u,'information',:k,'en_attente',:e,:t,:ti,:b,:o,:n) ON CONFLICT (user_id,dedupe_key) DO NOTHING"""),
                      {"u": u, "k": f"info:{eid}", "e": eid, "t": (a.tickers or [None])[0],
                       "ti": f"Information — {nw.EVENT_LABELS.get(ev['event_type'], 'Actualité')} ({', '.join(a.tickers) or 'marché'})",
                       "b": ev["headline"] + (" · Source officielle" if ev["source_class"] == "officiel" else " · Information de presse, non vérifiée"),
                       "o": f"news:{eid}", "n": now})
    return {"duplicate": False, "event_id": eid, "new_event": new_event, "claim_id": claim_id, "source_class": scls, "tickers": a.tickers}


def news_feed(c, scope: str, tickers: set | None, limit=100) -> list[dict]:
    rows = [dict(r) for r in c.execute(T("SELECT * FROM news_events ORDER BY COALESCE(current_published_at, detected_at) DESC LIMIT :l"), {"l": limit * 3}).mappings()]
    if scope in ("portefeuille", "watchlist"):
        rows = [r for r in rows if set(r["tickers"] or []) & (tickers or set())]
    out = []
    for r in rows[:limit]:
        links = [dict(x) for x in c.execute(T("SELECT url,source_name,source_class,lang,published_at,detected_at,accessible FROM news_articles WHERE event_id=:e ORDER BY published_at"), {"e": r["id"]}).mappings()]
        claim = None
        if r["claim_id"]:
            cl = c.execute(T("SELECT id,status,status_reason FROM claims WHERE id=:i"), {"i": r["claim_id"]}).mappings().first()
            claim = dict(cl) if cl else None
        r["links"] = links
        r["claim"] = claim
        r["verification"] = claim["status"] if claim else ("Information non matérielle" if not r["material"] else vf.A_CONFIRMER)
        out.append(r)
    return out


# ---------------------------------------------------------------- utilisateurs & profil
def alert_settings(c, user_id) -> dict:
    r = c.execute(T("SELECT data FROM alert_settings WHERE user_id=:u"), {"u": user_id}).scalar()
    base = {"factual_news": True, "trade_alerts": True, "price_levels": True}
    base.update(r or {})
    return base


def load_profile(c, user_id) -> Profile | None:
    r = c.execute(T("SELECT * FROM profiles WHERE user_id=:u"), {"u": user_id}).mappings().first()
    if not r:
        return None
    sector_of = lambda t: (instrument(c, t) or {}).get("sector")  # noqa: E731
    d = dict(r["data"])
    hs = [dict(h) for h in c.execute(T("SELECT ticker, amount_mad FROM holdings WHERE user_id=:u"), {"u": user_id}).mappings()]
    d["holdings"] = [{"ticker": h["ticker"], "amount_mad": float(h["amount_mad"])} for h in hs]
    return from_dict(d, version=r["version"], confirmed=r["confirmed"], sector_of=sector_of)


def save_profile(c, user_id, data: dict, now, confirm: bool) -> int:
    data = {k: v for k, v in data.items() if k != "holdings"}
    r = c.execute(T("SELECT version FROM profiles WHERE user_id=:u"), {"u": user_id}).scalar()
    if r is None:
        c.execute(T("INSERT INTO profiles(user_id,data,confirmed,version,confirmed_at,updated_at) VALUES (:u,CAST(:d AS jsonb),:c,1,:ca,:n)"),
                  {"u": user_id, "d": J(data), "c": confirm, "ca": now if confirm else None, "n": now})
        return 1
    c.execute(T("UPDATE profiles SET data=CAST(:d AS jsonb), confirmed=:c, version=version+1, confirmed_at=:ca, updated_at=:n WHERE user_id=:u"),
              {"u": user_id, "d": J(data), "c": confirm, "ca": now if confirm else None, "n": now})
    return r + 1


def bump_profile_version(c, user_id, now):
    c.execute(T("UPDATE profiles SET version=version+1, updated_at=:n WHERE user_id=:u"), {"u": user_id, "n": now})


def watch_tickers(c, user_id) -> set:
    return set(c.execute(T("SELECT ticker FROM watchlist WHERE user_id=:u"), {"u": user_id}).scalars().all())


def holding_tickers(c, user_id) -> set:
    return set(c.execute(T("SELECT ticker FROM holdings WHERE user_id=:u"), {"u": user_id}).scalars().all())


# ---------------------------------------------------------------- construction des candidats
def _quantile(vals, q):
    v = sorted(vals)
    if not v:
        return None
    pos = (len(v) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def _fund(c, t, now):
    r = c.execute(T("SELECT * FROM fundamentals WHERE ticker=:t AND published_at<=:n ORDER BY published_at DESC LIMIT 1"), {"t": t, "n": now}).mappings().first()
    return dict(r) if r else None


def _metrics(f: dict, is_bank: bool) -> dict:
    d = f["data"]
    def div(a, b):
        try:
            a, b = float(d[a]), float(d[b])
            return None if b <= 0 else a / b
        except (KeyError, TypeError, ValueError):
            return None
    if is_bank:
        g = div("nbi", "nbi_prev"); g = None if g is None else g - 1
        buf = None
        if d.get("capital_ratio") is not None and d.get("capital_min") is not None:
            buf = float(d["capital_ratio"]) - float(d["capital_min"])
        return {"growth": g, "profit": d.get("roe"), "res1": buf, "res2": d.get("npl_ratio"), "metric": d.get("bvps"), "mult": "P/B"}
    g = div("revenue", "revenue_prev"); g = None if g is None else g - 1
    ocf = div("ocf", "revenue")
    nde = None
    if d.get("ebitda") is not None and float(d["ebitda"]) > 0 and d.get("net_debt") is not None:
        nde = float(d["net_debt"]) / float(d["ebitda"])
    eps = d.get("eps")
    return {"growth": g, "profit": d.get("roic"), "res1": ocf, "res2": nde, "metric": eps if (eps is not None and float(eps) > 0) else None, "mult": "P/E"}


def build_candidates(c, now, tickers: set | None = None, cfg=None) -> list[en.Candidate]:
    cfg = cfg or scoring_config()
    today = now.date()
    masi = adjusted_closes(load_bars(c, "MASI", now), [], "prix")
    out = []
    groups = {r["name"]: dict(r) for r in c.execute(T("SELECT * FROM peer_groups")).mappings()}
    for ins in instruments(c):
        t = ins["ticker"]
        if t == "MASI" or not ins["listed"] or (tickers is not None and t not in tickers):
            continue
        bars = load_bars(c, t, now)
        q = latest_quote(c, t, now)
        acts = load_actions(c, t)
        adj = adjusted_closes(bars, acts, "prix")
        med = median_traded_value(bars); zero = zero_trade_sessions(bars)
        claims = claim_statuses(c, t)
        conf = [x for x in claims if x["status"] == vf.CONFIRMEE and x["material"] and x["superseded_by"] is None]
        status_map = {x["id"]: x["status"] for x in claims}
        latest_news = None
        for x in conf:
            pub = c.execute(T("SELECT max(published_at) FROM evidence WHERE claim_id=:i AND stance='supporte'"), {"i": x["id"]}).scalar()
            if pub and (latest_news is None or pub > latest_news):
                latest_news = pub
        # --- court terme
        win = cfg["freshness"]["short_catalyst_window_days"]
        cats = [x for x in conf if x["event_date"] and today - timedelta(days=win) <= x["event_date"] <= today + timedelta(days=56)]
        cats.sort(key=lambda x: (x["event_date"], x["id"]))
        cat = cats[-1] if cats else None
        level = "aucun"
        if cat:
            has_fig = any((v or {}).get("value_mad") is not None or (v or {}).get("value") is not None for v in (cat["confirmed_fields"] or {}).values())
            level = "quantifie" if has_fig else "non_quantifie"
        scen = en.Scenario(None, None, None, None, None, [])
        if len(adj) >= cfg["short_model"]["min_sessions"]:
            closes = [x[1] for x in adj]
            stop = min(closes[-20:]) * 0.98; base = max(closes[-60:])
            bull = base + 0.5 * (base - stop); max_entry = stop + (base - stop) / 3
            scen = en.Scenario(stop, base, bull, stop, max_entry, [cfg["short_model"][k] for k in ("stop", "base", "bull", "max_entry")])
        mom = relative_momentum_pp(adj, masi)
        ev_url = ""
        if cat:
            ev_url = c.execute(T("SELECT url FROM evidence WHERE claim_id=:i AND stance='supporte' AND accessible ORDER BY id LIMIT 1"), {"i": cat["id"]}).scalar() or ""
        counter = "Momentum relatif négatif face au MASI" if (mom is not None and mom < 0) else \
            ("Liquidité limitée (séances sans échange)" if (zero or 0) > 0 else "Le catalyseur peut être déjà intégré dans le cours")
        out.append(en.Candidate(
            ticker=t, company=ins["name"], sector=ins["sector"], horizon="court", quote=q, scenario=scen,
            median_value_20=med, zero_sessions_20=zero, catalyst_level=level,
            catalyst_date=cat["event_date"] if cat else None, catalyst_pending=bool(cat and cat["event_date"] > today),
            rel_momentum_pp=mom, momentum_date=adj[-1][0].isoformat() if adj else None,
            required_claim_ids=[cat["id"]] if cat else [], claim_status=status_map, latest_material_news_at=latest_news,
            thesis=(f"Catalyseur confirmé : {nw.EVENT_LABELS.get(cat['claim_type'], cat['claim_type'])} du {cat['event_date']}" if cat else "Pas de catalyseur vérifié"),
            strongest_evidence=ev_url, counterargument=counter,
            evidence_confidence="élevée (source officielle)" if cat and "officielle" in (cat["status_reason"] or "").lower() or (cat and "primaire" in (cat["status_reason"] or "")) else ("moyenne" if cat else "insuffisante"),
            next_review=(cat["event_date"] if cat and cat["event_date"] > today else today + timedelta(days=14))))
        # --- long terme
        f = _fund(c, t, now)
        growth = resil = fair = None
        lscen = en.Scenario(None, None, None, None, None, [])
        fdate = None; method = None
        grp = groups.get(ins["peer_group"] or "")
        if f and grp:
            fdate = f["published_at"].date().isoformat()
            stale = (now - f["published_at"]).days > cfg["freshness"]["annual_accounts_max_months"] * 31
            m = _metrics(f, ins["is_bank"])
            peers = []
            for pt in grp["tickers"]:
                if pt == t:
                    continue
                pf = _fund(c, pt, now)
                pi = instrument(c, pt)
                if not pf or not pi or pf["basis"] != f["basis"] or pi["is_bank"] != ins["is_bank"]:
                    continue
                pm = _metrics(pf, pi["is_bank"])
                pq = latest_quote(c, pt, now)
                pm["multiple"] = (pq.price / float(pm["metric"])) if (pq and pm["metric"]) else None
                peers.append(pm)
            mp = cfg["hard_gates"]["min_peers"]
            if not stale:
                p1 = peer_percentile(m["growth"], [p["growth"] for p in peers], True, mp)
                p2 = peer_percentile(m["profit"], [p["profit"] for p in peers], True, mp)
                r1 = peer_percentile(m["res1"], [p["res1"] for p in peers], True, mp)
                r2 = peer_percentile(m["res2"], [p["res2"] for p in peers], False, mp)
                growth = None if None in (p1, p2) else (p1 + p2) / 2
                resil = None if None in (r1, r2) else (r1 + r2) / 2
                mults = [p["multiple"] for p in peers if p["multiple"]]
                if m["metric"] and len(mults) >= mp:
                    met = float(m["metric"])
                    bear, base, bull = (_quantile(mults, 0.25) * met, _quantile(mults, 0.5) * met, _quantile(mults, 0.75) * met)
                    fair = base
                    div = 0.0
                    dv = [x for x in conf if x["claim_type"] == "dividende" and x["stage"] == "decision_finale"]
                    if dv:
                        amt = ((dv[-1]["confirmed_fields"] or {}).get("montant_par_action") or {}).get("value_mad")
                        div = float(amt) if amt else 0.0
                    method = f"{m['mult']} médian des pairs ({grp['name']})"
                    lscen = en.Scenario(bear, base, bull, bear, base / 1.15,
                                        [f"Bear : {m['mult']} P25 des pairs × {met}", f"Base : {m['mult']} médian × {met}",
                                         f"Bull : {m['mult']} P75 × {met}", cfg["long_model"]["max_entry"], cfg["long_model"]["dividend"]], div)
        out.append(en.Candidate(
            ticker=t, company=ins["name"], sector=ins["sector"], horizon="long", quote=q, scenario=lscen,
            median_value_20=med, zero_sessions_20=zero, growth_pct=growth, resilience_pct=resil, fair_value=fair,
            valuation_method=method, peer_group=ins["peer_group"], fundamentals_date=fdate, claim_status=status_map,
            latest_material_news_at=latest_news, thesis=f"Valorisation par {method}" if method else "Données fondamentales insuffisantes",
            strongest_evidence=(f["source_url"] if f else "") or "", counterargument="Une bonne entreprise n’est pas forcément un bon achat au cours actuel",
            evidence_confidence="moyenne (données importées avec source)" if f else "insuffisante", next_review=today + timedelta(days=30)))
    return out


def portfolio_state(c, user_id, p: Profile, now) -> en.PortfolioState:
    st = en.PortfolioState()
    rows = [dict(r) for r in c.execute(T("SELECT * FROM holdings WHERE user_id=:u"), {"u": user_id}).mappings()]
    value = 0.0
    for h in rows:
        q = latest_quote(c, h["ticker"], now)
        v = float(h["quantity"]) * q.price if (h["quantity"] and q) else float(h["amount_mad"])
        value += v
        sec = (instrument(c, h["ticker"]) or {}).get("sector") or "Secteur inconnu"
        st.sector_exposure[sec] = st.sector_exposure.get(sec, 0.0) + v
        if h["invalidation_price"] is not None and h["quantity"] and q:
            st.modeled_loss_open += max(0.0, (q.price - float(h["invalidation_price"])) * float(h["quantity"]))
    st.current_value = float(p.budget_mad or 0) + value
    prof = c.execute(T("SELECT data FROM profiles WHERE user_id=:u"), {"u": user_id}).scalar() or {}
    peak = max(float(prof.get("peak_value") or 0), st.current_value)
    if peak != float(prof.get("peak_value") or 0):
        c.execute(T("UPDATE profiles SET data = data || CAST(:d AS jsonb) WHERE user_id=:u"), {"d": J({"peak_value": peak}), "u": user_id})
    st.peak_value = peak
    return st


# ---------------------------------------------------------------- signaux & alertes
def _withdraw(c, s, now, reason, label=en.A_REVALIDER, status="a_revalider"):
    rev = s["revision"] + 1
    payload = dict(s["payload"]); payload["label"] = label; payload["actionable"] = False; payload["withdraw_reason"] = reason
    c.execute(T("UPDATE signals SET label=:l, actionable=false, status=:st, revision=:r, payload=CAST(:p AS jsonb), payload_hash=:h, updated_at=:n WHERE id=:i"),
              {"l": label, "st": status, "r": rev, "p": J(payload), "h": "retire:" + str(rev), "n": now, "i": s["id"]})
    c.execute(T("INSERT INTO signal_versions(signal_id,revision,label,payload,reason,at) VALUES (:i,:r,:l,CAST(:p AS jsonb),:re,:n)"),
              {"i": s["id"], "r": rev, "l": label, "p": J(payload), "re": reason, "n": now})
    c.execute(T("UPDATE alerts SET status='annulee', cancel_reason=:r WHERE signal_id=:i AND status='en_attente' AND kind='entree'"), {"i": s["id"], "r": reason})
    if s["delivered"]:
        _revision_notice(c, s, rev, reason, now)
    return rev


def _revision_notice(c, s, rev, reason, now):
    c.execute(T("""INSERT INTO alerts(user_id,kind,dedupe_key,status,signal_id,signal_revision,ticker,title,body,open_target,created_at)
        VALUES (:u,'revision',:k,'en_attente',:s,:r,:t,:ti,:b,:o,:n) ON CONFLICT (user_id,dedupe_key) DO NOTHING"""),
              {"u": s["user_id"], "k": f"revision:{s['id']}:{rev}", "s": s["id"], "r": rev, "t": s["ticker"],
               "ti": f"Révision du signal {s['ticker']} ({s['horizon']})", "b": reason, "o": f"stock:{s['ticker']}", "n": now})


def recompute_user(c, user_id, now, tickers: set | None = None, reason="Recalcul", cfg=None) -> dict:
    cfg = cfg or scoring_config()
    p = load_profile(c, user_id)
    ok, msg = personalization_gate(p, now.date())
    existing = {(r["ticker"], r["horizon"]): dict(r) for r in c.execute(T("SELECT * FROM signals WHERE user_id=:u"), {"u": user_id}).mappings()}
    stats = {"created": 0, "revised": 0, "unchanged": 0, "withdrawn": 0, "gate": ok}
    if not ok:
        for s in existing.values():
            if s["status"] == "actif":
                _withdraw(c, s, now, "Profil incomplet ou non confirmé : " + msg, label=en.A_REVALIDER, status="retire")
                stats["withdrawn"] += 1
        return stats
    port = portfolio_state(c, user_id, p, now)
    for cand in build_candidates(c, now, tickers, cfg):
        idea = en.evaluate(cand, p, port, cfg, now)
        if idea is None:
            continue
        h = en.decision_hash(idea)
        key = (cand.ticker, cand.horizon)
        s = existing.get(key)
        if s is None:
            sid = c.execute(T("""INSERT INTO signals(user_id,ticker,horizon,label,actionable,score,payload,payload_hash,claim_ids,profile_version,
                config_version,revision,created_at,updated_at) VALUES (:u,:t,:h,:l,:a,:sc,CAST(:p AS jsonb),:ph,CAST(:ci AS jsonb),:pv,:cv,1,:n,:n) RETURNING id"""),
                            {"u": user_id, "t": cand.ticker, "h": cand.horizon, "l": idea["label"], "a": idea["actionable"], "sc": idea["score"],
                             "p": J(idea), "ph": h, "ci": J(idea["claim_ids"]), "pv": p.version, "cv": cfg["version"], "n": now}).scalar()
            c.execute(T("INSERT INTO signal_versions(signal_id,revision,label,payload,reason,at) VALUES (:i,1,:l,CAST(:p AS jsonb),:r,:n)"),
                      {"i": sid, "l": idea["label"], "p": J(idea), "r": reason, "n": now})
            stats["created"] += 1
            if idea["actionable"]:
                _queue_entry(c, user_id, sid, 1, idea, now)
            continue
        if s["payload_hash"] == h and s["status"] == "actif" and s["profile_version"] == p.version:
            stats["unchanged"] += 1
            continue
        if s["payload_hash"] == h and s["status"] == "actif":
            c.execute(T("UPDATE signals SET profile_version=:pv WHERE id=:i"), {"pv": p.version, "i": s["id"]})
            stats["unchanged"] += 1
            continue
        rev = s["revision"] + 1
        c.execute(T("""UPDATE signals SET label=:l, actionable=:a, score=:sc, payload=CAST(:p AS jsonb), payload_hash=:ph, claim_ids=CAST(:ci AS jsonb),
            profile_version=:pv, config_version=:cv, revision=:r, status='actif', updated_at=:n WHERE id=:i"""),
                  {"l": idea["label"], "a": idea["actionable"], "sc": idea["score"], "p": J(idea), "ph": h, "ci": J(idea["claim_ids"]),
                   "pv": p.version, "cv": cfg["version"], "r": rev, "n": now, "i": s["id"]})
        c.execute(T("INSERT INTO signal_versions(signal_id,revision,label,payload,reason,at) VALUES (:i,:r,:l,CAST(:p AS jsonb),:re,:n)"),
                  {"i": s["id"], "r": rev, "l": idea["label"], "p": J(idea), "re": reason, "n": now})
        c.execute(T("UPDATE alerts SET status='annulee', cancel_reason='Signal révisé' WHERE signal_id=:i AND status='en_attente' AND kind='entree'"), {"i": s["id"]})
        if s["delivered"]:
            _revision_notice(c, s, rev, f"{reason} — nouveau statut : {idea['label']}", now)
        if idea["actionable"]:
            _queue_entry(c, user_id, s["id"], rev, idea, now)
        stats["revised"] += 1
    return stats


def _queue_entry(c, user_id, sid, rev, idea, now):
    if not alert_settings(c, user_id)["trade_alerts"]:
        return
    c.execute(T("""INSERT INTO alerts(user_id,kind,dedupe_key,status,signal_id,signal_revision,ticker,title,body,open_target,created_at)
        VALUES (:u,'entree',:k,'en_attente',:s,:r,:t,:ti,:b,:o,:n) ON CONFLICT (user_id,dedupe_key) DO NOTHING"""),
              {"u": user_id, "k": f"entree:{sid}:{rev}", "s": sid, "r": rev, "t": idea["ticker"],
               "ti": f"Étudier l’entrée — {idea['ticker']} ({idea['horizon']})",
               "b": f"Entrée maximale {idea['max_entry']} MAD · score {idea['score_display']}/100 (pas une probabilité de gain)",
               "o": f"stock:{idea['ticker']}", "n": now})


def recompute_all(c, now, tickers: set | None = None, reason="Recalcul") -> dict:
    res = {}
    for u in c.execute(T("SELECT id FROM users ORDER BY id")).scalars().all():
        res[u] = recompute_user(c, u, now, tickers, reason)
    return res


def recheck_alert(c, a: dict, now, cfg=None) -> tuple[bool, str]:
    """Revérification juste avant l'envoi : profil, fraîcheur, preuves, conditions d'entrée."""
    cfg = cfg or scoring_config()
    s = c.execute(T("SELECT * FROM signals WHERE id=:i"), {"i": a["signal_id"]}).mappings().first()
    if not s or s["status"] != "actif" or s["revision"] != a["signal_revision"]:
        return False, "Signal modifié depuis la mise en file"
    p = load_profile(c, a["user_id"])
    ok, msg = personalization_gate(p, now.date())
    if not ok:
        return False, msg
    if p.version != s["profile_version"]:
        return False, "Profil modifié depuis la mise en file"
    cands = [x for x in build_candidates(c, now, {s["ticker"]}, cfg) if x.horizon == s["horizon"]]
    if not cands:
        return False, "Données indisponibles"
    idea = en.evaluate(cands[0], p, portfolio_state(c, a["user_id"], p, now), cfg, now)
    if not idea or not idea["actionable"]:
        failed = [g["name"] + " : " + g["detail"] for g in (idea or {}).get("gates", []) if not g["ok"]]
        return False, "; ".join(failed) or "Conditions d’entrée non remplies"
    return True, ""


def dispatch_alerts(c, now, cfg=None) -> dict:
    sent, cancelled = 0, 0
    rows = [dict(r) for r in c.execute(T("SELECT * FROM alerts WHERE status='en_attente' ORDER BY id FOR UPDATE SKIP LOCKED")).mappings()]
    for a in rows:
        if a["kind"] == "entree":
            ok, why = recheck_alert(c, a, now, cfg)
            if not ok:
                c.execute(T("UPDATE alerts SET status='annulee', cancel_reason=:r WHERE id=:i"), {"r": why, "i": a["id"]})
                s = c.execute(T("SELECT * FROM signals WHERE id=:i"), {"i": a["signal_id"]}).mappings().first()
                if s and s["status"] == "actif":
                    _withdraw(c, dict(s), now, "Revérification avant envoi : " + why)
                cancelled += 1
                continue
            c.execute(T("UPDATE signals SET delivered=true WHERE id=:i"), {"i": a["signal_id"]})
        c.execute(T("UPDATE alerts SET status='envoyee', sent_at=:n WHERE id=:i"), {"n": now, "i": a["id"]})
        send_push(c, a)
        sent += 1
    return {"sent": sent, "cancelled": cancelled}


# ---------------------------------------------------------------- statut & sources
def status(c, now, data_mode) -> dict:
    cfg = scoring_config()
    w = c.execute(T("SELECT * FROM worker_status WHERE id=1")).mappings().first()
    hb = w["last_heartbeat"] if w else None
    active = bool(hb and (now - hb).total_seconds() < 300)
    srcs = [dict(r) for r in c.execute(T("SELECT id,name,kind,provider,url,tier,enabled,verified_live,requires_paid,can_read,refresh_limit,availability,status,last_success_at,last_attempt_at,last_error,next_check_at,failures FROM sources WHERE owner_user_id IS NULL ORDER BY id")).mappings()]
    last_close = c.execute(T("SELECT max(session_date) FROM bars WHERE kind='cloture_officielle' AND ticker<>'MASI'")).scalar()
    from .domain.market import latest_published_session
    exp = latest_published_session(now, cfg)
    return {
        "server_time": now, "data_mode": data_mode, "config_version": cfg["version"],
        "monitoring": {"active": active, "last_heartbeat": hb, "message": None if active else "Surveillance automatique désactivée : aucun worker actif",
                       "last_eod_at": w["last_eod_at"] if w else None, "next_eod_at": w["next_eod_at"] if w else None},
        "sources": srcs,
        "coverage": {"last_official_close": last_close, "expected_session": exp,
                     "quotes_fresh": bool(last_close and last_close >= exp),
                     "gaps": [s["name"] for s in srcs if s["enabled"] and s["status"] != "ok"] +
                             ([] if last_close and last_close >= exp else ["Clôtures officielles de la dernière séance absentes"])},
    }
