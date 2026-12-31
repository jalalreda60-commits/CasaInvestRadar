"""Adaptateurs de sources. Seuls les flux RSS/Atom approuvés et les accès documentés sont interrogés.
Une page web publique n'est pas une API : les sources officielles sans accès documenté restent « Non vérifié »."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from defusedxml import ElementTree as ET

from ..domain.news import Article


class FetchError(Exception):
    def __init__(self, kind: str, message: str = "") -> None:
        super().__init__(message or kind)
        self.kind = kind  # timeout | limite_debit | acces_expire | erreur


DEFAULT_SOURCES = [
    {"name": "Bourse de Casablanca (cotations, bulletins, communiqués)", "kind": "officiel", "url": "https://www.casablanca-bourse.com",
     "tier": "prioritaire", "availability": "non_verifie",
     "can_read": "Cours, bulletins de la cote, avis et communiqués — accès automatisé documenté non confirmé : utilisez l’import manuel ou un flux approuvé",
     "refresh_limit": "15 min si un accès documenté est configuré"},
    {"name": "AMMC (informations réglementées)", "kind": "officiel", "url": "https://www.ammc.ma", "tier": "prioritaire",
     "availability": "non_verifie", "can_read": "Communiqués, prospectus, états financiers — accès automatisé non confirmé",
     "refresh_limit": "15 min si un accès documenté est configuré"},
    {"name": "Bank Al-Maghrib (décisions de politique monétaire)", "kind": "officiel", "url": "https://www.bkam.ma", "tier": "large",
     "availability": "non_verifie", "can_read": "Communiqués de politique monétaire — accès automatisé non confirmé", "refresh_limit": "60 min"},
    {"name": "Import manuel (CSV cours / affirmations sourcées)", "kind": "manuel", "url": None, "tier": "large",
     "availability": "disponible", "can_read": "Cours et volumes importés, affirmations avec passage ou page de document", "refresh_limit": "à la demande"},
]

PROVIDERS = [
    {"provider": "rss", "name": "Flux RSS / Atom approuvé", "availability": "disponible", "oauth": False, "requires_paid": False,
     "can_read": "Titres, liens, dates et résumés publiés dans le flux", "refresh_limit": "15 min (prioritaire) ou 60 min (large)",
     "verified": "Non vérifié tant qu’aucune récupération réussie n’est enregistrée"},
    {"provider": "x", "name": "X (comptes publics d’émetteurs sélectionnés)", "availability": "configurable_serveur", "oauth": True,
     "requires_paid": True, "scopes": "tweet.read users.read offline.access",
     "can_read": "Publications publiques des comptes sélectionnés (lecture seule, jamais de publication ni de messages privés)",
     "refresh_limit": "selon l’offre API du fournisseur", "verified": "Non vérifié — nécessite une application développeur et un accès API éventuellement payant"},
    {"provider": "meta", "name": "Facebook / Instagram", "availability": "indisponible", "oauth": False, "requires_paid": False,
     "can_read": "Non disponible dans cette version : utilisez un flux RSS approuvé ou un lien manuel", "refresh_limit": "—",
     "verified": "Indisponible"},
    {"provider": "linkedin", "name": "LinkedIn", "availability": "indisponible", "oauth": False, "requires_paid": False,
     "can_read": "Non disponible dans cette version : utilisez un flux RSS approuvé ou un lien manuel", "refresh_limit": "—",
     "verified": "Indisponible"},
]


def _date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:  # noqa: BLE001
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:  # noqa: BLE001
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def parse_feed(xml_text: str, source_name: str, now: datetime, lang: str = "fr") -> list[Article]:
    """Le contenu du flux est une donnée non fiable : seuls titre, lien, date et description sont lus."""
    root = ET.fromstring(xml_text)
    out = []
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for it in root.iter("item"):
        link = (it.findtext("link") or "").strip()
        if not link.startswith(("https://", "http://")):
            continue
        desc = (it.findtext("description") or "").strip()
        out.append(Article(url=link, source_name=source_name, headline=(it.findtext("title") or "").strip()[:500],
                           published_at=_date(it.findtext("pubDate")), detected_at=now, lang=lang,
                           accessible=bool(desc), body=desc or None, declared_kind="presse"))
    for it in root.findall("a:entry", ns):
        le = it.find("a:link", ns)
        link = le.get("href") if le is not None else ""
        if not link.startswith(("https://", "http://")):
            continue
        summ = (it.findtext("a:summary", default="", namespaces=ns) or "").strip()
        out.append(Article(url=link, source_name=source_name, headline=(it.findtext("a:title", default="", namespaces=ns) or "").strip()[:500],
                           published_at=_date(it.findtext("a:updated", default="", namespaces=ns)), detected_at=now, lang=lang,
                           accessible=bool(summ), body=summ or None, declared_kind="presse"))
    return out


def http_fetch(url: str, timeout: float = 15.0) -> str:
    import httpx
    try:
        r = httpx.get(url, timeout=timeout, follow_redirects=True, headers={"User-Agent": "CasaInvestRadar/1.0 (+lecture flux RSS)"})
    except httpx.TimeoutException as e:
        raise FetchError("timeout") from e
    except httpx.HTTPError as e:
        raise FetchError("erreur", type(e).__name__) from e
    if r.status_code == 429:
        raise FetchError("limite_debit")
    if r.status_code in (401, 403):
        raise FetchError("acces_expire")
    if r.status_code >= 400:
        raise FetchError("erreur", f"HTTP {r.status_code}")
    return r.text
