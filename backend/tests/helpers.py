"""Fabriques de fixtures SYNTHÉTIQUES pour le moteur (aucune donnée réelle)."""
from datetime import date, datetime, timezone

from app.domain import engine as en
from app.domain.market import Quote
from app.domain.profile import from_dict
from tests.conftest import NOW, complete_profile


def profile(**over):
    return from_dict(complete_profile(**over), version=1, confirmed=True)


def quote(price=100.0, d=date(2026, 6, 9), observed=datetime(2026, 6, 9, 15, 0, tzinfo=timezone.utc), kind="cloture_officielle"):
    return Quote(price, d, observed, kind, "test_synthetique")


def candidate(**over):
    """Contrôle éligible R02. Valeurs attendues précalculées (frais 0,6 %, glissement 0,3 %) :
    coût net/action = 100 × 1,003 × 1,006 = 100,9018 ; base nette = 116 × 0,997 × 0,994 − 100,9018 = 14,056288
    stop net = 95 × 0,991018 − 100,9018 = −6,75509 ; ratio = 2,0809 → 75
    quantité = min(floor(2000 / 6,75509) = 296, floor(50000 / 100,9018) = 495) = 296 ; ordre = 29 600 MAD
    liquidité = 1 924 000 / 29 600 = 65× → 75 ; momentum +3 → 75 ; catalyseur chiffré → 100
    score = 30 + 18,75 + 15 + 18,75 = 82,50"""
    d = dict(ticker="ACME", company="Acme (synthétique)", sector="Industrie", horizon="court", quote=quote(),
             scenario=en.Scenario(bear=95, base=116, bull=126, stop=95, max_entry=100, assumptions=["synthétique"]),
             median_value_20=1_924_000.0, zero_sessions_20=0, catalyst_level="quantifie", catalyst_date=date(2026, 6, 5),
             rel_momentum_pp=3.0, required_claim_ids=[1], claim_status={1: "Confirmée"},
             latest_material_news_at=datetime(2026, 6, 5, 9, 0, tzinfo=timezone.utc))
    d.update(over)
    return en.Candidate(**d)


def evaluate(cand=None, prof=None, port=None, now=NOW):
    from tests.conftest import CFG
    return en.evaluate(cand or candidate(), prof or profile(), port or en.PortfolioState(peak_value=100000, current_value=100000), CFG, now)
