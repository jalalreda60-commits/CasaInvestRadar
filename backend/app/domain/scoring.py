"""Scores déterministes 0–100 (court terme et long terme). Règles MVP versionnées, pas des prédicteurs."""
from dataclasses import dataclass

NON_CLASSE = "Non classé : données insuffisantes"


def band(x: float, bands: list, floor: float) -> float:
    x = round(x, 9)  # neutralise les erreurs d'arrondi binaire aux bornes (ex. 1,15 − 1)
    for threshold, score in bands:
        if x >= threshold:
            return float(score)
    return float(floor)


def catalyst_raw(level: str | None):
    return {"quantifie": 100.0, "non_quantifie": 50.0, "aucun": 0.0}.get(level) if level is not None else None


def momentum_raw(pp, cfg):
    return None if pp is None else band(pp, cfg["momentum_bands"], cfg["momentum_floor"])


def liquidity_raw(multiple, cfg):
    return None if multiple is None else band(multiple, cfg["liquidity_bands"], cfg["liquidity_floor"])


def ratio_value(net_up, net_down):
    """net_down est la perte nette (négative) au scénario défavorable. Dénominateur nul / absent -> indisponible."""
    if net_up is None or net_down is None or net_down >= 0:
        return None
    return net_up / abs(net_down)


def ratio_raw(net_up, net_down, cfg):
    if net_up is None or net_down is None or net_down >= 0:
        return None
    if net_up <= 0:
        return 0.0
    return band(net_up / abs(net_down), cfg["ratio_bands"], cfg["ratio_floor"])


def valuation_raw(fair, price, cfg):
    if fair is None or price is None or price <= 0:
        return None
    return band((fair - price) / price * 100, cfg["valuation_bands"], cfg["valuation_floor"])


def peer_percentile(value, peers: list, higher_is_better=True, min_peers=5):
    """Percentile = 100 × (pairs battus + ½ pairs à égalité) ÷ nombre de pairs comparables (candidat exclu)."""
    vals = [p for p in peers if p is not None]
    if value is None or len(vals) < min_peers:
        return None
    beaten = sum(1 for p in vals if (value > p if higher_is_better else value < p))
    tied = sum(1 for p in vals if p == value)
    return 100.0 * (beaten + 0.5 * tied) / len(vals)


@dataclass
class Factor:
    key: str
    name: str
    input: str
    source_date: str | None
    raw: float | None
    weight: float

    @property
    def points(self):
        return None if self.raw is None else self.raw * self.weight / 100.0

    def as_dict(self):
        return {"key": self.key, "name": self.name, "input": self.input, "source_date": self.source_date,
                "raw": self.raw, "weight": self.weight, "points": self.points,
                "points_display": None if self.points is None else f"{self.points:.2f}"}


def total(factors: list[Factor]):
    """Aucune redistribution de poids : une donnée manquante rend le score indisponible."""
    if any(f.raw is None for f in factors):
        return None
    return sum(f.points for f in factors)


def label_for(score, cfg, gates_ok: bool, pending: bool, fees_estimated: bool) -> str:
    if score is None:
        return NON_CLASSE
    if not gates_ok:
        return "Attendre"
    if score >= cfg["thresholds"]["etudier"]:
        if fees_estimated:
            return "Idée provisoire"
        return "Surveiller" if pending else "Étudier l’entrée"
    if score >= cfg["thresholds"]["surveiller"]:
        return "Surveiller"
    return "Attendre"


def rank_key(idea: dict):
    """Tri : score (précision complète) desc, ratio net desc, valeur médiane échangée desc, ticker asc."""
    return (-(idea["score"] if idea["score"] is not None else -1e9), -(idea.get("ratio") or 0.0),
            -(idea.get("median_value_20") or 0.0), idea["ticker"])


def rank(ideas: list[dict]) -> list[dict]:
    scored = [i for i in ideas if i["score"] is not None]
    return sorted(scored, key=rank_key)
