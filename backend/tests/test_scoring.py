"""S01, S02, S03 — calcul, bornes, classement reproductible, manquant vs zéro mesuré (fixtures synthétiques)."""
import random

from app.domain import scoring as sc
from tests.conftest import CFG


def short_factors(cat, mom, liq, ratio_up, ratio_down):
    w = CFG["short_weights"]
    return [sc.Factor("catalyst", "", "", None, sc.catalyst_raw(cat), w["catalyst"]),
            sc.Factor("momentum", "", "", None, sc.momentum_raw(mom, CFG), w["momentum"]),
            sc.Factor("liquidity", "", "", None, sc.liquidity_raw(liq, CFG), w["liquidity"]),
            sc.Factor("ratio", "", "", None, sc.ratio_raw(ratio_up, ratio_down, CFG), w["ratio"])]


def test_S01_worked_example_and_bands():
    # Attendu (spécifié avant exécution) : 30 + 18.75 + 15 + 18.75 = 82.50
    f = short_factors("quantifie", 3.0, 65.0, 2.4, -1.0)
    assert [x.points for x in f] == [30.0, 18.75, 15.0, 18.75]
    assert sc.total(f) == 82.5
    # bornes des barèmes
    assert [sc.momentum_raw(x, CFG) for x in (5, 4.999, 2, 1.999, 0, -0.001, -2, -2.001)] == [100, 75, 75, 50, 50, 25, 25, 0]
    assert [sc.liquidity_raw(x, CFG) for x in (100, 99.99, 50, 49.99, 20, 19.99)] == [100, 75, 75, 50, 50, 25]
    assert [sc.ratio_raw(u, -1.0, CFG) for u in (3, 2.99, 2, 1.99, 1.5, 1.49, 1, 0.99)] == [100, 75, 75, 50, 50, 25, 25, 0]
    assert sc.ratio_raw(-1, -1, CFG) == 0 and sc.ratio_raw(1, 0, CFG) is None and sc.ratio_raw(1, None, CFG) is None
    assert [sc.valuation_raw(f, 100, CFG) for f in (125, 124.99, 115, 105, 104.99, 100, 99.99)] == [100, 75, 75, 50, 25, 25, 0]
    assert sc.catalyst_raw("non_quantifie") == 50 and sc.catalyst_raw("aucun") == 0 and sc.catalyst_raw(None) is None
    # seuils 60 et 75
    assert sc.label_for(75.0, CFG, True, False, False) == "Étudier l’entrée"
    assert sc.label_for(74.999, CFG, True, False, False) == "Surveiller"
    assert sc.label_for(60.0, CFG, True, False, False) == "Surveiller"
    assert sc.label_for(59.999, CFG, True, False, False) == "Attendre"
    assert sc.label_for(80, CFG, True, True, False) == "Surveiller"
    assert sc.label_for(80, CFG, True, False, True) == "Idée provisoire"
    assert sc.label_for(99, CFG, False, False, False) == "Attendre"


def test_S02_reproducible_ranking_and_ties():
    ideas = [
        {"ticker": "CCC", "score": 80.0, "ratio": 2.0, "median_value_20": 1e6},
        {"ticker": "AAA", "score": 80.0, "ratio": 2.0, "median_value_20": 1e6},
        {"ticker": "BBB", "score": 80.0, "ratio": 2.0, "median_value_20": 2e6},
        {"ticker": "DDD", "score": 80.0, "ratio": 2.5, "median_value_20": 1e5},
        {"ticker": "EEE", "score": 80.004, "ratio": 1.0, "median_value_20": 1e5},  # même affichage 80.00, rang supérieur
        {"ticker": "FFF", "score": None, "ratio": 9.0, "median_value_20": 9e9},
    ]
    expected = ["EEE", "DDD", "BBB", "AAA", "CCC"]
    for seed in range(20):
        x = ideas[:]
        random.Random(seed).shuffle(x)
        assert [i["ticker"] for i in sc.rank(x)] == expected


def test_S03_missing_vs_measured_zero():
    assert sc.peer_percentile(5.0, [1, 2, 3, 4], True, 5) is None  # 4 pairs < 5 -> non classé
    assert sc.peer_percentile(3.0, [1, 2, 3, 4, 5], True, 5) == 100 * (2 + 0.5) / 5
    assert sc.peer_percentile(3.0, [1, 2, 3, 4, 5], False, 5) == 100 * (2 + 0.5) / 5
    missing = short_factors("quantifie", None, 65.0, 2.4, -1.0)
    assert sc.total(missing) is None
    assert sc.label_for(sc.total(missing), CFG, True, False, False) == "Non classé : données insuffisantes"
    zero = short_factors("quantifie", -5.0, 65.0, 2.4, -1.0)
    assert zero[1].raw == 0 and zero[1].points == 0
    assert sc.total(zero) == 30 + 0 + 15 + 18.75  # aucune redistribution du poids
