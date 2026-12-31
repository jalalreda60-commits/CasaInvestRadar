"""Profil investisseur : validation, complétude et porte de personnalisation partagée.

La même fonction `personalization_gate` est utilisée par l'API, le moteur et le worker.
"""
from dataclasses import dataclass, field
from datetime import date

GATE_MESSAGE = "Complétez votre profil avant de voir des propositions"

QUESTIONS = {
    "budget": "Quel montant pouvez-vous investir en MAD sans utiliser votre épargne de précaution ni l’argent nécessaire à vos dépenses prévues ?",
    "horizon": "Souhaitez-vous investir sur 2 à 8 semaines, sur 1 à 3 ans, ou les deux ? Quand pourriez-vous avoir besoin de récupérer cet argent ?",
    "allocation": "Quelle part du budget (MAD) attribuez-vous à chaque horizon ?",
    "position_loss": "Quelle perte maximale acceptez-vous sur une seule position ?",
    "drawdown_pause": "À partir de quelle baisse réelle du portefeuille (en %) faut-il suspendre les nouveaux achats ?",
    "max_modeled_loss": "Quelle perte maximale modélisée du portefeuille êtes-vous prêt à accepter ?",
    "holdings": "Quelles actions détenez-vous déjà et pour quel montant approximatif ? (« Aucune » est une réponse valide)",
    "sector_max": "Quelle exposition maximale par secteur acceptez-vous (en % du total de référence) ?",
}

DEFINITIONS = {
    "drawdown_pause": "Référence : valeur la plus haute atteinte par (budget investissable + valeur des positions) depuis la confirmation du profil. Unité : %. Calcul : (plus haut − valeur actuelle) ÷ plus haut × 100. Atteint → pause des nouvelles entrées.",
    "max_modeled_loss": "Référence : budget investissable confirmé (MAD). Unité : MAD ou % de ce budget. Calcul : somme, pour chaque position ouverte ou proposée, de (prix d’entrée − niveau d’invalidation) × quantité + frais et glissement modélisés.",
    "position_loss": "Référence : budget investissable confirmé. Unité : MAD ou %. Calcul : (entrée − invalidation) × quantité + frais et glissement modélisés.",
    "sector_max": "Référence : budget investissable + valeur actuelle des positions existantes. Calcul : exposition du secteur ÷ référence × 100.",
}


@dataclass
class Holding:
    ticker: str
    amount_mad: float
    sector: str | None = None
    modeled_loss_mad: float = 0.0


@dataclass
class Profile:
    budget_mad: float | None = None
    horizon: str | None = None  # court | long | les_deux
    alloc_short_mad: float | None = None
    alloc_long_mad: float | None = None
    funds_needed_date: date | None = None
    position_loss_value: float | None = None
    position_loss_unit: str | None = None  # MAD | PCT
    drawdown_pause_pct: float | None = None
    max_modeled_loss_value: float | None = None
    max_modeled_loss_unit: str | None = None  # MAD | PCT
    holdings_status: str = "non_renseigne"  # aucune | renseigne | non_renseigne
    holdings: list[Holding] = field(default_factory=list)
    sector_max_pct: float | None = None
    broker_fee_kind: str | None = None  # connu | estime | None
    broker_fee_pct: float | None = None
    confirmed: bool = False
    version: int = 0

    # --- valeurs calculées -------------------------------------------------
    def _to_mad(self, value, unit):
        if value is None or unit is None or self.budget_mad is None:
            return None
        return float(value) if unit == "MAD" else float(self.budget_mad) * float(value) / 100.0

    @property
    def position_loss_mad(self):
        return self._to_mad(self.position_loss_value, self.position_loss_unit)

    @property
    def max_modeled_loss_mad(self):
        return self._to_mad(self.max_modeled_loss_value, self.max_modeled_loss_unit)

    def allocation(self, horizon: str) -> float:
        if self.horizon == "les_deux":
            return float((self.alloc_short_mad if horizon == "court" else self.alloc_long_mad) or 0)
        if self.horizon == horizon:
            return float(self.budget_mad or 0)
        return 0.0

    @property
    def holdings_value(self) -> float:
        return sum(h.amount_mad for h in self.holdings)


def validate(p: Profile, today: date) -> list[str]:
    """Retourne la liste des erreurs/manques. Liste vide = profil complet (hors confirmation)."""
    e: list[str] = []
    if p.budget_mad is None:
        e.append("Budget disponible non renseigné")
    elif p.budget_mad <= 0:
        e.append("Le budget doit être strictement positif")
    if p.horizon not in ("court", "long", "les_deux"):
        e.append("Horizon non renseigné")
    if p.funds_needed_date is None:
        e.append("Date de besoin des fonds non renseignée")
    elif p.funds_needed_date <= today:
        e.append("La date de besoin des fonds doit être future")
    if p.horizon == "les_deux":
        if p.alloc_short_mad is None or p.alloc_long_mad is None:
            e.append("Répartition entre horizons non renseignée")
        else:
            if p.alloc_short_mad <= 0 or p.alloc_long_mad <= 0:
                e.append("Chaque allocation doit être positive")
            if p.budget_mad and p.alloc_short_mad + p.alloc_long_mad > p.budget_mad + 1e-9:
                e.append("Les allocations dépassent le budget disponible")
    if p.position_loss_value is None or p.position_loss_unit not in ("MAD", "PCT"):
        e.append("Perte maximale par position non renseignée")
    elif p.position_loss_value <= 0 or (p.position_loss_unit == "PCT" and p.position_loss_value > 100):
        e.append("Perte maximale par position invalide")
    if p.drawdown_pause_pct is None:
        e.append("Seuil de baisse réelle (pause des achats) non renseigné")
    elif not 0 < p.drawdown_pause_pct <= 100:
        e.append("Seuil de baisse réelle invalide (0–100 %)")
    if p.max_modeled_loss_value is None or p.max_modeled_loss_unit not in ("MAD", "PCT"):
        e.append("Perte maximale modélisée du portefeuille non renseignée")
    elif p.max_modeled_loss_value <= 0 or (p.max_modeled_loss_unit == "PCT" and p.max_modeled_loss_value > 100):
        e.append("Perte maximale modélisée invalide")
    pl, ml = p.position_loss_mad, p.max_modeled_loss_mad
    if pl is not None and ml is not None and pl > ml + 1e-9:
        e.append("La perte par position ne peut pas dépasser la perte maximale modélisée du portefeuille")
    if ml is not None and p.budget_mad and ml > p.budget_mad + 1e-9:
        e.append("La perte modélisée ne peut pas dépasser le budget")
    if p.holdings_status == "non_renseigne":
        e.append("Positions existantes : « Non renseigné » — répondez « Aucune » ou listez vos positions")
    elif p.holdings_status == "renseigne":
        if not p.holdings:
            e.append("Aucune position listée alors que « Positions détenues » est choisi")
        for h in p.holdings:
            if h.amount_mad is None or h.amount_mad <= 0:
                e.append(f"Montant invalide pour {h.ticker}")
    if p.sector_max_pct is None:
        e.append("Exposition sectorielle maximale non confirmée")
    elif not 0 < p.sector_max_pct <= 100:
        e.append("Exposition sectorielle maximale invalide")
    return e


def is_complete(p: Profile | None, today: date) -> bool:
    return p is not None and p.confirmed and not validate(p, today)


def personalization_gate(p: Profile | None, today: date) -> tuple[bool, str]:
    """Porte unique : vraie seulement pour un profil complet ET confirmé."""
    if p is None:
        return False, GATE_MESSAGE
    if not p.confirmed or validate(p, today):
        return False, GATE_MESSAGE
    return True, ""


def sector_exposure(p: Profile) -> dict:
    ref = float(p.budget_mad or 0) + p.holdings_value
    by: dict[str, float] = {}
    for h in p.holdings:
        key = h.sector or "Secteur inconnu"
        by[key] = by.get(key, 0.0) + h.amount_mad
    return {
        "reference_mad": ref,
        "reference_definition": DEFINITIONS["sector_max"],
        "sectors": [{"sector": s, "amount_mad": v, "pct": (v / ref * 100 if ref else None)} for s, v in sorted(by.items())],
        "warning": "Secteur inconnu pour certaines positions : la diversification n’est pas supposée." if "Secteur inconnu" in by else None,
    }


def from_dict(d: dict, version: int = 0, confirmed: bool = False, sector_of=None) -> Profile:
    def f(k):
        v = d.get(k)
        return None if v in (None, "") else float(v)
    fd = d.get("funds_needed_date")
    holdings = []
    for h in d.get("holdings") or []:
        t = str(h.get("ticker", "")).upper().strip()
        holdings.append(Holding(ticker=t, amount_mad=float(h.get("amount_mad") or 0), sector=(sector_of(t) if sector_of else h.get("sector"))))
    return Profile(
        budget_mad=f("budget_mad"), horizon=d.get("horizon"), alloc_short_mad=f("alloc_short_mad"), alloc_long_mad=f("alloc_long_mad"),
        funds_needed_date=date.fromisoformat(fd) if fd else None,
        position_loss_value=f("position_loss_value"), position_loss_unit=d.get("position_loss_unit"),
        drawdown_pause_pct=f("drawdown_pause_pct"), max_modeled_loss_value=f("max_modeled_loss_value"),
        max_modeled_loss_unit=d.get("max_modeled_loss_unit"), holdings_status=d.get("holdings_status") or "non_renseigne",
        holdings=holdings, sector_max_pct=f("sector_max_pct"), broker_fee_kind=d.get("broker_fee_kind"),
        broker_fee_pct=f("broker_fee_pct"), confirmed=confirmed, version=version,
    )


def to_public(p: Profile, today: date) -> dict:
    return {
        "budget_mad": p.budget_mad, "horizon": p.horizon, "alloc_short_mad": p.alloc_short_mad, "alloc_long_mad": p.alloc_long_mad,
        "funds_needed_date": p.funds_needed_date.isoformat() if p.funds_needed_date else None,
        "position_loss_value": p.position_loss_value, "position_loss_unit": p.position_loss_unit, "position_loss_mad": p.position_loss_mad,
        "drawdown_pause_pct": p.drawdown_pause_pct, "max_modeled_loss_value": p.max_modeled_loss_value,
        "max_modeled_loss_unit": p.max_modeled_loss_unit, "max_modeled_loss_mad": p.max_modeled_loss_mad,
        "holdings_status": p.holdings_status, "holdings": [{"ticker": h.ticker, "amount_mad": h.amount_mad, "sector": h.sector} for h in p.holdings],
        "sector_max_pct": p.sector_max_pct, "broker_fee_kind": p.broker_fee_kind, "broker_fee_pct": p.broker_fee_pct,
        "confirmed": p.confirmed, "version": p.version, "missing": validate(p, today), "complete": is_complete(p, today),
        "questions": QUESTIONS, "definitions": DEFINITIONS,
    }
