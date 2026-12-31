"""Paper trading : exécution simulée au prochain prix réellement négociable, frais et glissement inclus.
Les résultats simulés ne sont jamais présentés comme une performance réelle."""
from dataclasses import dataclass
from datetime import date, datetime

from .market import Bar


@dataclass
class Fill:
    session_date: date
    raw_price: float
    exec_price: float
    fees: float
    slippage: float


def next_tradable_fill(bars: list[Bar], decided_at: datetime, side: str, qty: int, fee_pct: float, slip_pct: float,
                       known_at: datetime | None = None) -> Fill | None:
    """Premier cours après la décision, sur une séance avec échanges (volume > 0).
    Prix brut = ouverture si disponible, sinon clôture. Un écart (gap) au-delà d'un seuil de sortie
    s'exécute au prix négociable suivant, pas au seuil (ex. seuil 95, ouverture 90 → 90)."""
    known_at = known_at or datetime.max.replace(tzinfo=decided_at.tzinfo)
    cands = sorted([b for b in bars if b.session_date > decided_at.date() and (b.volume or 0) > 0
                    and (b.available_at is None or b.available_at <= known_at)], key=lambda b: b.session_date)
    if not cands:
        return None
    b = cands[0]
    raw = float(b.open) if b.open is not None else float(b.close)
    sign = 1 if side == "achat" else -1
    px = raw * (1 + sign * slip_pct / 100)
    fees = px * qty * fee_pct / 100
    return Fill(b.session_date, raw, px, fees, abs(px - raw) * qty)


def max_drawdown(values: list[float]) -> float:
    peak, mdd = None, 0.0
    for v in values:
        peak = v if peak is None or v > peak else peak
        if peak:
            mdd = max(mdd, (peak - v) / peak)
    return mdd * 100


def report(trades: list[dict], equity: list[tuple[date, float]], masi: list[tuple[date, float]], coverage: dict) -> dict:
    common = sorted(set(d for d, _ in equity) & set(d for d, _ in masi))
    e = dict(equity); m = dict(masi)
    if len(common) >= 2:
        pr = e[common[-1]] / e[common[0]] - 1
        mr = m[common[-1]] / m[common[0]] - 1
        mdd_p = max_drawdown([e[d] for d in common]); mdd_m = max_drawdown([m[d] for d in common])
    else:
        pr = mr = mdd_p = mdd_m = None
    return {
        "label": "Simulation (paper trading) — pas une performance réelle",
        "sample_size": len(trades), "period": [common[0].isoformat(), common[-1].isoformat()] if common else None,
        "return_net_pct": None if pr is None else pr * 100, "masi_return_pct": None if mr is None else mr * 100,
        "max_drawdown_pct": mdd_p, "masi_max_drawdown_pct": mdd_m, "basis": "Rendement prix net de frais et glissement ; MASI indice prix sur les mêmes dates",
        "coverage": coverage,
        "survivorship_warning": "Les sociétés radiées peuvent manquer dans les données : biais de survivant possible.",
    }
