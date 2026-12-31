"""R02, R04, R05, R06, R07, S04 — portes, dimensionnement, frais (fixtures synthétiques, horloge fixe)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.domain import engine as en
from app.domain.market import Action, Bar, adjusted_closes, period_return
from app.domain.paper import next_tradable_fill
from tests.conftest import NOW
from tests.helpers import candidate, evaluate, profile, quote


def test_R02_eligible_control_matches_precalculated():
    i = evaluate()
    assert i["score"] == pytest.approx(82.5, abs=1e-9)
    assert i["score_display"] == "82.50"
    assert i["label"] == "Étudier l’entrée" and i["actionable"] is True
    assert i["quantity"] == 296 and i["order_value_mad"] == 29600.0
    assert i["max_entry"] == 100
    assert i["scenarios"]["base"]["net_per_share_mad"] == pytest.approx(14.06, abs=0.005)
    assert i["scenarios"]["stop"]["net_per_share_mad"] == pytest.approx(-6.76, abs=0.005)
    assert i["ratio"] == pytest.approx(14.056288 / 6.75509, rel=1e-5)
    assert all(g["ok"] for g in i["gates"])


def test_R02_above_max_entry_waits_without_target_increase():
    i = evaluate(candidate(quote=quote(price=100.5)))
    assert i["label"] == "Attendre" and not i["actionable"] and i["quantity"] is None
    assert i["max_entry"] == 100 and i["scenarios"]["base"]["price"] == 116  # aucune hausse automatique de l'objectif


@pytest.mark.parametrize("case,cand_over,prof_over,failed_gate", [
    ("budget", {}, {"alloc_short_mad": 50, "alloc_long_mad": 99950}, "Budget disponible"),
    ("perte_position", {}, {"position_loss_value": 5}, "Perte maximale par position"),
    ("liquidite", {"median_value_20": 100_000.0}, {}, "Liquidité (seuil dur)"),
    ("frais_effacent", {"scenario": en.Scenario(95, 100.8, 101, 95, 100, [])}, {}, "Avantage net après frais"),
])
def test_R04_each_gate_fails_independently(case, cand_over, prof_over, failed_gate):
    i = evaluate(candidate(**cand_over), profile(**prof_over))
    failed = [g["name"] for g in i["gates"] if not g["ok"]]
    assert failed_gate in failed, (case, failed)
    assert not i["actionable"] and i["quantity"] is None


def test_R04_fee_regimes():
    known = evaluate()
    assert known["actionable"] and known["quantity"] == 296
    est = evaluate(prof=profile(broker_fee_kind="estime", broker_fee_pct=0.8))
    assert est["label"] == "Idée provisoire" and not est["actionable"] and est["quantity"] is None
    none = evaluate(prof=profile(broker_fee_kind=None, broker_fee_pct=None))
    assert not none["actionable"] and none["quantity"] is None
    assert none["label"] in ("Non classé : données insuffisantes", "Données insuffisantes")


def test_R05_pre_announcement_and_stale_quotes_and_gap():
    pre = evaluate(candidate(latest_material_news_at=datetime(2026, 6, 9, 15, 30, tzinfo=timezone.utc)))
    assert "Réaction du marché non encore vérifiable" in pre["warnings"] and not pre["actionable"]
    stale = evaluate(candidate(quote=quote(d=date(2026, 6, 5), observed=datetime(2026, 6, 5, 15, 0, tzinfo=timezone.utc))))
    assert stale["freshness"]["code"] == "perime" and not stale["actionable"]
    bars = [Bar(date(2026, 6, 10), close=91.0, open=90.0, volume=1000)]
    f = next_tradable_fill(bars, NOW, "vente", 10, fee_pct=0.0, slip_pct=0.0)
    assert f.raw_price == 90.0 and f.exec_price == 90.0  # seuil de sortie 95, exécution simulée à 90


def test_R06_portfolio_and_sector_limits_and_combined_cash():
    port = en.PortfolioState(peak_value=100000, current_value=100000, modeled_loss_open=5000)
    i = evaluate(port=port)
    assert "Perte modélisée du portefeuille" in [g["name"] for g in i["gates"] if not g["ok"]] and not i["actionable"]
    port = en.PortfolioState(peak_value=100000, current_value=100000, sector_exposure={"Industrie": 20000})
    i = evaluate(port=port)
    assert "Concentration sectorielle" in [g["name"] for g in i["gates"] if not g["ok"]] and not i["actionable"]
    port = en.PortfolioState(peak_value=100000, current_value=84000)
    i = evaluate(port=port)
    assert "Baisse réelle du portefeuille" in [g["name"] for g in i["gates"] if not g["ok"]] and not i["actionable"]
    p = profile(budget_mad=10000, horizon="court", alloc_short_mad=None, alloc_long_mad=None, position_loss_value=500, max_modeled_loss_value=1000)
    idea = lambda t, s: {"ticker": t, "horizon": "court", "sector": s, "actionable": True, "order_value_mad": 7000.0, "quantity": 70,  # noqa: E731
                         "score": 80.0, "ratio": 2.0, "median_value_20": 1e6, "scenarios": {"stop": {"net_per_share_mad": -1.0}}}
    plan = en.combined_plan([idea("AAA", "Banques"), idea("BBB", "Mines")], p, en.PortfolioState())
    assert plan["mode"] == "alternatives"


def test_R07_split_dividend_empty_shortlist_missing():
    split = [Bar(date(2026, 6, 4), 200.0), Bar(date(2026, 6, 5), 100.0)]
    adj = adjusted_closes(split, [Action(date(2026, 6, 5), "division", ratio=2)], "prix")
    assert period_return(adj) == 0.0 and max(v for _, v in adj) == 100.0  # ni perte, ni cassure fictive
    div = [Bar(date(2026, 6, 4), 100.0), Bar(date(2026, 6, 5), 95.0)]
    tr = adjusted_closes(div, [Action(date(2026, 6, 5), "dividende", amount=5)], "rendement_total")
    assert period_return(tr) == pytest.approx(0.0, abs=1e-12)
    rejected = [evaluate(candidate(quote=quote(price=120))), evaluate(candidate(ticker="ZZZ", quote=quote(price=130)))]
    sl = en.shortlist(rejected, research_sufficient=True)
    assert sl["court"]["ideas"] == [] and sl["court"]["message"] == en.AUCUNE
    missing = [evaluate(candidate(rel_momentum_pp=None))]
    sl = en.shortlist(missing, research_sufficient=True)
    assert sl["court"]["ideas"] == [] and sl["court"]["message"] == "Données insuffisantes"


@pytest.mark.parametrize("over,prof_over", [
    ({"quote": quote(d=date(2026, 6, 4), observed=datetime(2026, 6, 4, 15, 0, tzinfo=timezone.utc))}, {}),
    ({}, {"alloc_short_mad": 90, "alloc_long_mad": 99910}),
    ({"median_value_20": 200_000.0}, {}),
])
def test_S04_gates_override_high_score(over, prof_over):
    i = evaluate(candidate(**over), profile(**prof_over))
    assert not i["actionable"] and i["quantity"] is None and i["label"] != "Étudier l’entrée"


def test_S04_reference_score_is_high():
    assert evaluate()["score"] == 82.5


def test_R03_gate_closed_returns_nothing():
    p = profile(); p.confirmed = False
    assert evaluate(prof=p) is None
    p = profile(holdings_status="non_renseigne")
    assert evaluate(prof=p) is None


def test_profile_validation_rules():
    from app.domain.profile import validate
    today = NOW.date()
    assert validate(profile(), today) == []
    assert "Le budget doit être strictement positif" in validate(profile(budget_mad=-1), today)
    assert any("dépassent" in e for e in validate(profile(alloc_short_mad=80000, alloc_long_mad=30000), today))
    assert any("ne peut pas dépasser la perte maximale modélisée" in e for e in validate(profile(position_loss_value=7000), today))
    p = profile(position_loss_value=5, position_loss_unit="PCT")
    assert p.position_loss_mad == 5000
    assert validate(profile(holdings_status="aucune"), today) == []
    assert any("Non renseigné" in e for e in validate(profile(holdings_status="non_renseigne"), today))


def test_holding_advice_score_alone_is_not_sell():
    assert en.holding_advice("ACME", False, 100, 90, False)["label"] == "Conserver"
    assert en.holding_advice("ACME", True, 100, 90, False)["label"] == "Sortie à examiner"
    assert en.holding_advice("ACME", False, 85, 90, False)["label"] == "Sortie à examiner"


def test_R08_replay_later_information_does_not_change_fill():
    decided = NOW
    bars = [Bar(date(2026, 6, 10), 101.0, open=100.0, volume=10, available_at=NOW + timedelta(days=1))]
    f1 = next_tradable_fill(bars, decided, "achat", 10, 0.6, 0.3)
    later = bars + [Bar(date(2026, 6, 11), 150.0, open=150.0, volume=10, available_at=NOW + timedelta(days=2)),
                    Bar(date(2026, 6, 9), 1.0, open=1.0, volume=10, available_at=NOW + timedelta(days=3))]
    f2 = next_tradable_fill(later, decided, "achat", 10, 0.6, 0.3)
    assert (f1.session_date, f1.exec_price, f1.fees) == (f2.session_date, f2.exec_price, f2.fees)
    assert f1.exec_price == pytest.approx(100.0 * 1.003) and f1.fees == pytest.approx(100.3 * 10 * 0.006)
    zero_vol = [Bar(date(2026, 6, 10), 99.0, open=99.0, volume=0), Bar(date(2026, 6, 11), 98.0, open=97.0, volume=5)]
    assert next_tradable_fill(zero_vol, decided, "achat", 1, 0, 0).raw_price == 97.0  # séance sans échange ignorée
