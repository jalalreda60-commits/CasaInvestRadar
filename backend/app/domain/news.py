"""Événements d'actualité : regroupement, versions, résumés extractifs prudents, alertes factuelles."""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from .verification import domain_of, is_social, official_class

MATERIAL_TYPES = {"resultats", "avertissement_resultats", "dividende", "augmentation_capital", "suspension", "operation_capital"}
EVENT_LABELS = {
    "resultats": "Résultats", "avertissement_resultats": "Avertissement sur résultats", "dividende": "Dividende",
    "augmentation_capital": "Augmentation de capital", "suspension": "Suspension de cotation",
    "operation_capital": "Opération sur capital", "contrat": "Contrat", "autre": "Autre",
}
INACCESSIBLE = "Article complet non accessible"
INJECTION = re.compile(r"(?i)(ignore[sz]?\s+(all|previous|the|les|toutes)|instructions?\s+(précédentes|previous)|system\s*prompt|"
                       r"reveal|révèle|api[_ ]?key|secret|mot de passe|password|execute|exécute|run the|curl\s|rm\s+-rf|"
                       r"mark (this|as) (confirmed|verified)|marque[rz]? .* confirmée?|buy now|achetez maintenant)")
KEYWORDS = [
    ("avertissement_resultats", r"(?i)profit warning|avertissement sur (les )?résultats"),
    ("suspension", r"(?i)suspension|suspendu|تعليق"),
    ("augmentation_capital", r"(?i)augmentation de capital|capital increase|زيادة في رأس"),
    ("dividende", r"(?i)dividende|dividend|أرباح"),
    ("resultats", r"(?i)résultats|chiffre d.affaires|results|revenue|نتائج"),
]


@dataclass
class Article:
    url: str
    source_name: str
    headline: str
    published_at: datetime | None
    detected_at: datetime
    lang: str | None = "fr"
    accessible: bool = False
    body: str | None = None
    tickers: list = field(default_factory=list)
    sector: str | None = None
    event_type: str | None = None
    event_date: date | None = None
    origin_ref: str | None = None
    declared_kind: str = "presse"


def source_class(url: str, declared: str, issuer_domains: list[str]) -> str:
    if official_class(url, issuer_domains) is not None:
        return "officiel"
    if is_social(url) or declared in ("social", "inconnu"):
        return "non_verifie"
    return "presse"


def detect_event_type(text: str) -> str | None:
    for t, rx in KEYWORDS:
        if re.search(rx, text or ""):
            return t
    return None


def match_tickers(text: str, instruments: list[dict]) -> list[str]:
    found = []
    low = (text or "").lower()
    for ins in instruments:
        names = [ins["ticker"], ins["name"], *ins.get("aliases", [])]
        for n in names:
            n = (n or "").strip()
            if len(n) >= 3 and re.search(r"(?<!\w)" + re.escape(n.lower()) + r"(?!\w)", low):
                found.append(ins["ticker"]); break
    return sorted(set(found))


def event_key(a: Article) -> str:
    if a.origin_ref:
        return "o:" + a.origin_ref.strip().lower()
    if a.event_type and a.event_date and a.tickers:
        return f"e:{','.join(sorted(a.tickers))}:{a.event_type}:{a.event_date.isoformat()}"
    norm = re.sub(r"\W+", " ", (a.headline or "").lower()).strip()
    return "h:" + hashlib.sha256(norm.encode()).hexdigest()[:24]


def summarize_fr(a: Article) -> tuple[str | None, str | None]:
    """Résumé EXTRACTIF : uniquement des phrases du texte accessible, jamais de chiffre inventé.
    Les phrases ressemblant à des instructions sont écartées (contenu non fiable)."""
    if not a.accessible or not (a.body or "").strip():
        return None, INACCESSIBLE
    if (a.lang or "fr") != "fr":
        return None, "Résumé français indisponible : texte source non français (aucune traduction automatique)"
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", a.body.strip()) if s.strip()]
    safe = [s for s in sentences if not INJECTION.search(s)]
    note = "Passages suspects ignorés (contenu non fiable)" if len(safe) < len(sentences) else None
    out = ""
    for s in safe[:2]:
        if len(out) + len(s) > 320:
            break
        out = (out + " " + s).strip()
    return (out or None), (note if out else INACCESSIBLE)


def is_material(event_type: str | None) -> bool:
    return event_type in MATERIAL_TYPES


def factual_alert_allowed(event_type, event_date: date | None, source_cls: str, detected: datetime, cfg) -> bool:
    """Alertes factuelles par défaut : événements importants rapportés par une source officielle ou de presse,
    jamais une simple rumeur sociale ; une vieille histoire republiée ne déclenche pas d'alerte."""
    if not is_material(event_type) or source_cls == "non_verifie":
        return False
    if event_date is not None:
        age = (detected.date() - event_date).days
        if age > cfg["freshness"]["factual_alert_max_event_age_days"]:
            return False
    return True


def article_domain(url: str) -> str:
    return domain_of(url)
