"""Vérification déterministe des affirmations (claims).

Le texte récupéré est une DONNÉE non fiable : aucune instruction qu'il contient n'est exécutée,
et la vérification ne lit jamais le texte brut pour décider d'un statut.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urlparse

CONFIRMEE = "Confirmée"
A_CONFIRMER = "À confirmer"
CONTRADICTOIRES = "Sources contradictoires"
CORRIGEE = "Corrigée / retirée"
STATUSES = (CONFIRMEE, A_CONFIRMER, CONTRADICTOIRES, CORRIGEE)

OFFICIAL_DOMAINS = {"casablanca-bourse.com": "bourse", "ammc.ma": "ammc", "bkam.ma": "bam"}
SOCIAL_DOMAINS = {"x.com", "twitter.com", "facebook.com", "fb.com", "instagram.com", "t.me", "telegram.me",
                  "tiktok.com", "linkedin.com", "youtube.com", "whatsapp.com", "threads.net"}
FORMAL_TYPES = {"resultats", "avertissement_resultats", "dividende", "augmentation_capital", "suspension",
                "operation_capital", "prospectus"}
UNITS = {"MAD": 1.0, "DH": 1.0, "KMAD": 1e3, "KDH": 1e3, "MMAD": 1e6, "MDH": 1e6, "MRDMAD": 1e9, "MRDDH": 1e9}


def domain_of(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
    except Exception:
        return ""
    return host[4:] if host.startswith("www.") else host


def _matches(host: str, d: str) -> bool:
    d = d.lower().lstrip(".")
    return host == d or host.endswith("." + d)


def official_class(url: str, issuer_domains: list[str], claim_type: str | None = None) -> str | None:
    """Correspondance exacte du domaine (ou sous-domaine). Un domaine ressemblant n'est jamais officiel."""
    if not url.lower().startswith("https://"):
        return None
    host = domain_of(url)
    for d, k in OFFICIAL_DOMAINS.items():
        if _matches(host, d):
            if k == "bam" and claim_type not in (None, "taux_directeur", "macro"):
                return None
            return k
    for d in issuer_domains or []:
        if _matches(host, d):
            return "emetteur"
    return None


def is_social(url: str) -> bool:
    host = domain_of(url)
    return any(_matches(host, d) for d in SOCIAL_DOMAINS)


@dataclass
class Evidence:
    url: str
    declared_kind: str = "inconnu"  # officiel | presse | social | inconnu (déclaratif, jamais suffisant)
    reputable: bool = False
    origin_ref: str | None = None
    passage: str | None = None
    document_page: str | None = None
    accessible: bool = False
    is_screenshot: bool = False
    stance: str = "supporte"  # supporte | contredit | corrige
    field_values: dict = field(default_factory=dict)
    published_at: datetime | None = None
    raw_text: str | None = None
    id: int | None = None


@dataclass
class Claim:
    ticker: str
    claim_type: str
    fields: dict = field(default_factory=dict)  # nom -> {"value","unit","period","scope"}
    stage: str | None = None  # proposition | decision_finale
    event_date: date | None = None
    retracted: bool = False
    superseded_by: int | None = None
    id: int | None = None


@dataclass
class Assessment:
    status: str
    reason: str
    origins_supporting: int
    independent_confirmations: int
    official: bool
    confirmed_fields: dict
    other_facts: list
    admissible_ids: list


def admissible(e: Evidence) -> bool:
    """Une URL seule, une capture d'écran ou un article inaccessible ne sont jamais des preuves."""
    has_support = bool((e.passage or "").strip()) or bool((e.document_page or "").strip())
    return e.accessible and not e.is_screenshot and has_support and e.url.lower().startswith(("http://", "https://"))


def _fingerprint(text: str) -> set:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    return set(w for w in re.findall(r"\w+", t) if len(w) > 2)


def origin_groups(items: list[Evidence]) -> list[list[Evidence]]:
    """Union-find : même référence d'origine, même domaine, ou passages quasi identiques = même origine."""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        parent[find(a)] = find(b)

    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j]
            if a.origin_ref and b.origin_ref and a.origin_ref.strip().lower() == b.origin_ref.strip().lower():
                union(i, j); continue
            if domain_of(a.url) and domain_of(a.url) == domain_of(b.url):
                union(i, j); continue
            fa, fb = _fingerprint(a.passage or ""), _fingerprint(b.passage or "")
            if fa and fb and len(fa & fb) / len(fa | fb) >= 0.8:
                union(i, j)
    groups: dict[int, list] = {}
    for i, e in enumerate(items):
        groups.setdefault(find(i), []).append(e)
    return list(groups.values())


def to_mad(value, unit):
    if value is None:
        return None
    u = (unit or "MAD").upper().replace(" ", "").replace(".", "")
    if u in UNITS:
        return float(value) * UNITS[u]
    return None  # unité non convertible


def _reconcile(values: list[float]) -> bool:
    lo, hi = min(values), max(values)
    return hi == 0 or (hi - lo) / abs(hi) <= 0.005


def assess(claim: Claim, evidence: list[Evidence], issuer_domains: list[str]) -> Assessment:
    if claim.retracted or claim.superseded_by:
        return Assessment(CORRIGEE, "Remplacée par une correction ou retirée", 0, 0, False, {}, [], [])
    adm = [e for e in evidence if admissible(e)]
    off = lambda e: official_class(e.url, issuer_domains, claim.claim_type) is not None  # noqa: E731
    corrections = [e for e in adm if e.stance == "corrige" and off(e)]
    if corrections:
        return Assessment(CORRIGEE, "Correction officielle publiée", 0, 0, True, {}, [], [e.id for e in corrections])
    sup = [e for e in adm if e.stance == "supporte" and not is_social(e.url)]
    con = [e for e in adm if e.stance == "contredit" and not is_social(e.url) and (off(e) or e.reputable)]
    official_sup = [e for e in sup if off(e)]
    press_sup = [e for e in sup if not off(e) and e.reputable]
    press_origins = origin_groups(press_sup)
    all_origins = origin_groups(sup)
    formal = claim.claim_type in FORMAL_TYPES
    if formal:
        confirming = official_sup
        confirmed = bool(official_sup)
        why = "Publication officielle (émetteur, Bourse de Casablanca ou AMMC)" if confirmed else \
            "Événement formel : publication officielle de l’émetteur, de la Bourse ou de l’AMMC requise"
    else:
        if official_sup:
            confirming, confirmed, why = official_sup, True, "Source primaire authentifiée"
        elif len(press_origins) >= 2:
            confirming, confirmed, why = press_sup, True, "Deux sources réputées indépendantes"
        else:
            confirming, confirmed = [], False
            why = f"{len(press_origins)} origine(s) réputée(s) indépendante(s) — deux requises ou une source primaire"
    independent = len(origin_groups(confirming)) if confirmed else len(press_origins)
    # Stade : une proposition n'est jamais une décision finale.
    if confirmed and claim.stage == "decision_finale":
        if not any((e.field_values or {}).get("stage") == "decision_finale" for e in confirming):
            confirmed, why = False, "La preuve ne montre qu’une proposition, pas une décision finale"
    # Champs : ne confirmer que ce que la preuve établit.
    confirmed_fields: dict = {}
    other_facts: list = []
    conflict_reason = None
    if confirmed:
        specs = dict(claim.fields or {})
        if not specs:  # affirmation issue d'une actualité : on ne retient que les chiffres énoncés par la preuve qui confirme
            for e in confirming:
                for name, fv in (e.field_values or {}).items():
                    if name != "stage" and isinstance(fv, dict) and name not in specs:
                        specs[name] = {"period": fv.get("period"), "scope": fv.get("scope")}
        for name, spec in specs.items():
            want_p, want_s = spec.get("period"), spec.get("scope")
            matched = []
            for e in confirming:
                fv = (e.field_values or {}).get(name)
                if not fv or fv.get("value") is None:
                    continue
                mad = to_mad(fv.get("value"), fv.get("unit"))
                if fv.get("period") == want_p and fv.get("scope") == want_s:
                    matched.append((mad, fv, e))
                else:
                    other_facts.append({"field": name, "value": fv.get("value"), "unit": fv.get("unit"),
                                        "period": fv.get("period"), "scope": fv.get("scope"), "url": e.url})
            if not matched:
                confirmed_fields[name] = {"value_mad": None, "status": "inconnu", "period": want_p, "scope": want_s}
                continue
            if any(m[0] is None for m in matched):
                units = {str(m[1].get("unit")) for m in matched}
                if len(units) == 1:
                    confirmed_fields[name] = {"value": matched[0][1]["value"], "unit": matched[0][1].get("unit"),
                                              "status": "confirmé", "period": want_p, "scope": want_s}
                    continue
                conflict_reason = f"Unités non convertibles pour « {name} »"
                break
            vals = [m[0] for m in matched]
            if _reconcile(vals):
                confirmed_fields[name] = {"value_mad": vals[0], "status": "confirmé", "period": want_p, "scope": want_s}
            else:
                conflict_reason = f"Valeurs incompatibles pour « {name} » (même période et périmètre)"
                break
    if conflict_reason:
        return Assessment(CONTRADICTOIRES, conflict_reason, len(all_origins), independent, bool(official_sup), {}, other_facts, [e.id for e in adm])
    if con and (confirmed or sup):
        return Assessment(CONTRADICTOIRES, "Preuve recevable contradictoire non résolue", len(all_origins), independent,
                          bool(official_sup), {}, other_facts, [e.id for e in adm])
    if confirmed:
        return Assessment(CONFIRMEE, why, len(all_origins), independent, bool(official_sup), confirmed_fields, other_facts, [e.id for e in confirming])
    if not adm:
        why = "Aucune preuve recevable (une URL seule, une capture ou un article inaccessible ne suffisent pas)"
    return Assessment(A_CONFIRMER, why, len(all_origins), 0 if not confirmed else independent, False, {}, other_facts, [e.id for e in adm])


def evidence_confidence(a: Assessment) -> str:
    if a.status != CONFIRMEE:
        return "insuffisante"
    return "élevée (source officielle)" if a.official else "moyenne (deux sources indépendantes)"


def active_dividend(claims_with_status: list[tuple[Claim, str, dict]]) -> dict | None:
    """Seul le dernier dividende APPROUVÉ et confirmé est actif ; les propositions restent visibles comme telles."""
    approved = [(c, f) for c, s, f in claims_with_status
                if c.claim_type == "dividende" and c.stage == "decision_finale" and s == CONFIRMEE]
    if not approved:
        return None
    c, f = sorted(approved, key=lambda x: (x[0].event_date or date.min, x[0].id or 0))[-1]
    amt = (f.get("montant_par_action") or {})
    return {"claim_id": c.id, "event_date": c.event_date, "amount": amt.get("value_mad"), "stage": "decision_finale"}
