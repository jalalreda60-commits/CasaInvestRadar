"""Moteur de décision : portes bloquantes, dimensionnement, score, libellé. Entièrement déterministe."""
import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import scoring as sc
from .market import Quote, quote_freshness
from .profile import Profile, personalization_gate
from .verification import CONFIRMEE

AUCUNE = "Aucune action ne correspond à votre budget et à vos limites de risque pour le moment"
DONNEES_INSUFFISANTES = "Données insuffisantes"
A_REVALIDER = "À revalider"


@dataclass
class Scenario:
    bear: float | None
    base: float | None
    bull: float | None
    stop: float | None
    max_entry: float | None
    assumptions: list = field(default_factory=list)
    dividend_mad: float = 0.0


@dataclass
class Candidate:
    ticker: str
    company: str
    sector: str
    horizon: str  # court | long
    quote: Quote | None
    scenario: Scenario
    median_value_20: float | None = None
    zero_sessions_20: int | None = None
    spread_pct: float | None = None
    # court terme
    catalyst_level: str | None = None
    catalyst_date: date | None = None
    catalyst_pending: bool = False
    rel_momentum_pp: float | None = None
    momentum_date: str | None = None
    # long terme
    growth_pct: float | None = None
    resilience_pct: float | None = None
    fair_value: float | None = None
    valuation_method: str | None = None
    peer_group: str | None = None
    fundamentals_date: str | None = None
    # preuves
    required_claim_ids: list = field(default_factory=list)
    claim_status: dict = field(default_factory=dict)
    latest_material_news_at: datetime | None = None
    thesis: str = ""
    strongest_evidence: str = ""
    counterargument: str = ""
    evidence_confidence: str = "insuffisante"
    next_review: date | None = None


@dataclass
class PortfolioState:
    peak_value: float = 0.0
    current_value: float = 0.0
    modeled_loss_open: float = 0.0
    cash_committed: dict = field(default_factory=lambda: {"court": 0.0, "long": 0.0})
    sector_exposure: dict = field(default_factory=dict)


def _r(x, n=2):
    return None if x is None else round(x, n)


def per_share(entry, fee_pct, slip_pct, exit_price):
    cost_in = entry * (1 + slip_pct / 100) * (1 + fee_pct / 100)
    out = None if exit_price is None else exit_price * (1 - slip_pct / 100) * (1 - fee_pct / 100)
    return cost_in, out


def evaluate(c: Candidate, p: Profile, port: PortfolioState, cfg: dict, now: datetime) -> dict | None:
    """Retourne une idée personnalisée, ou None si la porte de profil est fermée (aucune personnalisation)."""
    ok, _ = personalization_gate(p, now.date())
    if not ok:
        return None
    g = cfg["hard_gates"]
    gates: list[dict] = []
    warnings: list[str] = []

    def gate(name, passed, detail):
        gates.append({"name": name, "ok": bool(passed), "detail": detail})
        return passed

    fee_kind = p.broker_fee_kind if p.broker_fee_kind in ("connu", "estime") else None
    fee_pct = p.broker_fee_pct if fee_kind else None
    slip = float(cfg["slippage_pct"])
    s = c.scenario
    entry = s.max_entry
    # --- scénarios nets (frais + glissement, au prix d'entrée maximal) ---
    net = {}
    if entry and fee_pct is not None:
        cost_in, _ = per_share(entry, fee_pct, slip, None)
        for k in ("bear", "base", "bull", "stop"):
            v = getattr(s, k)
            if v is None:
                net[k] = None
                continue
            _, out = per_share(entry, fee_pct, slip, v)
            extra = s.dividend_mad if k in ("base", "bull") else 0.0
            net[k] = out + extra - cost_in
    adverse = net.get("stop") if c.horizon == "court" else net.get("bear")
    net_up, ratio = net.get("base"), sc.ratio_value(net.get("base"), adverse)

    # --- dimensionnement fixe (politique documentée) ---
    qty = None; order_value = None; risk_ps = None; cost_in = None
    alloc = p.allocation(c.horizon)
    cash_avail = max(0.0, alloc - port.cash_committed.get(c.horizon, 0.0))
    if entry and fee_pct is not None and adverse is not None and adverse < 0:
        cost_in, _ = per_share(entry, fee_pct, slip, None)
        risk_ps = -adverse
        q_risk = math.floor((p.position_loss_mad or 0) / risk_ps + 1e-9)
        q_cash = math.floor(cash_avail / cost_in + 1e-9)
        qty = max(0, min(q_risk, q_cash))
        order_value = qty * entry
        gate("Budget disponible", q_cash >= 1, f"Liquidités {c.horizon} disponibles : {cash_avail:,.2f} MAD ; coût net par action : {cost_in:,.2f} MAD")
        gate("Perte maximale par position", q_risk >= 1, f"Perte nette au scénario défavorable : {risk_ps:,.2f} MAD/action ; limite : {(p.position_loss_mad or 0):,.2f} MAD")

    # --- facteurs ---
    if c.horizon == "court":
        w = cfg["short_weights"]
        mult = (c.median_value_20 / order_value) if (c.median_value_20 is not None and order_value) else None
        factors = [
            sc.Factor("catalyst", "Catalyseur vérifié", c.catalyst_level or "manquant", c.catalyst_date.isoformat() if c.catalyst_date else None, sc.catalyst_raw(c.catalyst_level), w["catalyst"]),
            sc.Factor("momentum", "Momentum relatif vs MASI (20 séances)", "manquant" if c.rel_momentum_pp is None else f"{c.rel_momentum_pp:+.2f} pts", c.momentum_date, sc.momentum_raw(c.rel_momentum_pp, cfg), w["momentum"]),
            sc.Factor("liquidity", "Liquidité pour l’ordre modélisé", "manquant" if mult is None else f"{mult:.1f}×", c.momentum_date, sc.liquidity_raw(mult, cfg), w["liquidity"]),
            sc.Factor("ratio", "Potentiel net / risque net", "manquant" if ratio is None else f"{ratio:.2f}×", c.quote.session_date.isoformat() if c.quote else None, sc.ratio_raw(net_up, adverse, cfg) if fee_pct is not None else None, w["ratio"]),
        ]
    else:
        w = cfg["long_weights"]
        mult = (c.median_value_20 / order_value) if (c.median_value_20 is not None and order_value) else None
        ref = c.quote.price if c.quote else None
        factors = [
            sc.Factor("growth", "Croissance et rentabilité (percentile pairs)", "manquant" if c.growth_pct is None else f"{c.growth_pct:.1f}", c.fundamentals_date, c.growth_pct, w["growth"]),
            sc.Factor("resilience", "Solidité financière (percentile pairs)", "manquant" if c.resilience_pct is None else f"{c.resilience_pct:.1f}", c.fundamentals_date, c.resilience_pct, w["resilience"]),
            sc.Factor("valuation", "Potentiel de valorisation (scénario de base)", "manquant" if c.fair_value is None or ref is None else f"{(c.fair_value / ref - 1) * 100:+.1f} %", c.fundamentals_date, sc.valuation_raw(c.fair_value, ref, cfg), w["valuation"]),
            sc.Factor("ratio", "Potentiel net / risque net", "manquant" if ratio is None else f"{ratio:.2f}×", c.fundamentals_date, sc.ratio_raw(net_up, adverse, cfg) if fee_pct is not None else None, w["ratio"]),
        ]
    score = sc.total(factors)

    # --- portes bloquantes (le score ne les contourne jamais) ---
    today = now.date()
    horizon_ok = p.horizon == "les_deux" or p.horizon == c.horizon
    gate("Horizon", horizon_ok, f"Profil : {p.horizon} ; idée : {c.horizon}")
    days_needed = g["short_horizon_days"] if c.horizon == "court" else g["long_horizon_min_days"]
    gate("Date de besoin des fonds", p.funds_needed_date and p.funds_needed_date >= today + timedelta(days=days_needed),
         f"Fonds requis le {p.funds_needed_date} ; horizon minimal jusqu’au {(today + timedelta(days=days_needed)).isoformat()}")
    dd = ((port.peak_value - port.current_value) / port.peak_value * 100) if port.peak_value > 0 else 0.0
    gate("Baisse réelle du portefeuille", dd < (p.drawdown_pause_pct or 0), f"Baisse réelle : {dd:.2f} % ; seuil de pause : {p.drawdown_pause_pct} %")
    ev_ok = all(c.claim_status.get(i) == CONFIRMEE for i in c.required_claim_ids)
    gate("Preuves vérifiées", ev_ok, "Toutes les affirmations requises sont « Confirmée »" if ev_ok else "Au moins une affirmation requise n’est pas confirmée")
    if c.horizon == "court":
        gate("Catalyseur vérifié", c.catalyst_level in ("quantifie", "non_quantifie"), "Aucun catalyseur vérifié : pas d’entrée court terme" if c.catalyst_level == "aucun" else f"Niveau : {c.catalyst_level}")
    fr = quote_freshness(c.quote, now, cfg, c.latest_material_news_at)
    gate("Fraîcheur du cours", fr["ok"], fr["message"])
    if fr["code"] == "pre_annonce":
        warnings.append("Réaction du marché non encore vérifiable")
    gate("Frais de courtage", fee_kind is not None, {"connu": "Frais connus", "estime": "Estimation prudente documentée : idée provisoire uniquement"}.get(fee_kind, "Frais non renseignés : aucune proposition d’entrée personnalisée"))
    if net_up is not None:
        gate("Avantage net après frais", net_up > 0, f"Potentiel net de base : {net_up:,.2f} MAD/action")
    if qty:
        new_loss = qty * risk_ps
        gate("Perte modélisée du portefeuille", port.modeled_loss_open + new_loss <= (p.max_modeled_loss_mad or 0) + 1e-9,
             f"Existant {port.modeled_loss_open:,.2f} + nouvelle {new_loss:,.2f} MAD ≤ {(p.max_modeled_loss_mad or 0):,.2f} MAD")
        ref_total = (p.budget_mad or 0) + p.holdings_value
        sec_after = port.sector_exposure.get(c.sector, 0.0) + qty * cost_in
        pct = sec_after / ref_total * 100 if ref_total else 100
        gate("Concentration sectorielle", pct <= (p.sector_max_pct or 0) + 1e-9, f"{c.sector} : {pct:.2f} % après achat ; limite {p.sector_max_pct} %")
        if c.median_value_20 is not None:
            m = c.median_value_20 / order_value
            gate("Liquidité (seuil dur)", m >= g["min_liquidity_multiple"], f"Médiane 20 séances / ordre = {m:.1f}× (minimum {g['min_liquidity_multiple']}×)")
    if c.zero_sessions_20 is not None:
        gate("Séances sans échange", c.zero_sessions_20 <= g["max_zero_trade_sessions_20"], f"{c.zero_sessions_20} séance(s) sans échange sur 20")
    if c.spread_pct is not None:
        gate("Écart achat-vente", c.spread_pct <= g["max_spread_pct"], f"{c.spread_pct:.2f} %")
    price_ok = bool(c.quote and entry and c.quote.price <= entry)
    gate("Prix ≤ entrée maximale", price_ok, f"Cours de référence {c.quote.price if c.quote else '—'} MAD ; entrée maximale {_r(entry)} MAD")

    gates_ok = all(x["ok"] for x in gates)
    pending = c.catalyst_pending
    label = sc.label_for(score, cfg, gates_ok, pending, fee_kind == "estime")
    if score is not None and not ev_ok:
        label = DONNEES_INSUFFISANTES
    if score is not None and fee_kind is None:
        label = DONNEES_INSUFFISANTES
    actionable = label == "Étudier l’entrée" and gates_ok and fee_kind == "connu" and fr["ok"]
    show_qty = actionable
    idea = {
        "ticker": c.ticker, "company": c.company, "sector": c.sector, "horizon": c.horizon,
        "reference_price": c.quote.price if c.quote else None,
        "reference_date": c.quote.session_date.isoformat() if c.quote else None,
        "quote_type": c.quote.kind if c.quote else None, "quote_source_type": c.quote.source_type if c.quote else None,
        "freshness": fr, "thesis": c.thesis, "strongest_evidence": c.strongest_evidence, "counterargument": c.counterargument,
        "evidence_confidence": c.evidence_confidence,
        "max_entry": _r(entry), "entry_conditions": [x["name"] + " : " + x["detail"] for x in gates],
        "scenarios": {k: {"price": _r(getattr(s, k)), "net_per_share_mad": _r(net.get(k))} for k in ("bear", "base", "bull", "stop")},
        "assumptions": s.assumptions, "invalidation": _r(s.stop if c.horizon == "court" else s.bear),
        "score": score, "score_display": None if score is None else f"{score:.2f}",
        "factors": [f.as_dict() for f in factors], "ratio": ratio, "median_value_20": c.median_value_20,
        "label": label, "actionable": actionable, "provisional": label == "Idée provisoire",
        "quantity": qty if show_qty else None, "order_value_mad": _r(qty * entry) if (show_qty and qty) else None,
        "gates": gates, "warnings": warnings, "next_review": c.next_review.isoformat() if c.next_review else None,
        "catalyst_date": c.catalyst_date.isoformat() if c.catalyst_date else None,
        "claim_ids": list(c.required_claim_ids), "config_version": cfg["version"], "profile_version": p.version,
        "disclaimer": "Un score n’est pas une probabilité de gain. Le dernier cours est une référence, pas un prix d’exécution garanti. Un seuil de sortie ne garantit pas une perte maximale.",
    }
    return idea


def decision_hash(idea: dict) -> str:
    keys = ("label", "actionable", "max_entry", "scenarios", "quantity", "score", "invalidation", "claim_ids", "gates")
    blob = json.dumps({k: idea.get(k) for k in keys}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def shortlist(ideas: list[dict], research_sufficient: bool) -> dict:
    """Jusqu'à 3 idées qualifiées par horizon (zéro possible) + raisons d'attendre."""
    out = {}
    for h in ("court", "long"):
        hs = [i for i in ideas if i["horizon"] == h]
        qual = [i for i in sc.rank(hs) if i["label"] in ("Étudier l’entrée", "Idée provisoire", "Surveiller")][:3]
        if qual:
            msg = None
        elif not hs or all(i["label"] in (sc.NON_CLASSE, DONNEES_INSUFFISANTES) for i in hs) or not research_sufficient:
            msg = DONNEES_INSUFFISANTES
        else:
            msg = AUCUNE
        others = [i for i in hs if i not in qual]
        out[h] = {"ideas": qual, "message": msg, "waiting": [{"ticker": i["ticker"], "label": i["label"],
                  "reasons": [g["name"] + " : " + g["detail"] for g in i["gates"] if not g["ok"]]} for i in others]}
    return out


def combined_plan(ideas: list[dict], p: Profile, port: PortfolioState) -> dict:
    """Les idées sont des ALTERNATIVES sauf si un plan combiné passe les contrôles cumulés de liquidités et de risque."""
    act = sc.rank([i for i in ideas if i["actionable"]])
    plan, cash, loss = [], dict(port.cash_committed), port.modeled_loss_open
    sectors = dict(port.sector_exposure)
    for i in act:
        cost = i["order_value_mad"] or 0
        risk = abs(i["scenarios"]["stop" if i["horizon"] == "court" else "bear"]["net_per_share_mad"] or 0) * (i["quantity"] or 0)
        alloc = p.allocation(i["horizon"])
        ref = (p.budget_mad or 0) + p.holdings_value
        sec = sectors.get(i["sector"], 0.0) + cost
        if cash.get(i["horizon"], 0) + cost <= alloc + 1e-9 and loss + risk <= (p.max_modeled_loss_mad or 0) + 1e-9 \
                and (sec / ref * 100 if ref else 100) <= (p.sector_max_pct or 0) + 1e-9:
            plan.append(i["ticker"] + ":" + i["horizon"])
            cash[i["horizon"]] = cash.get(i["horizon"], 0) + cost
            loss += risk
            sectors[i["sector"]] = sec
    if len(plan) >= 2:
        return {"mode": "plan_combine", "items": plan, "note": "Plan combiné : contrôles cumulés de liquidités, de risque et de secteur réussis"}
    return {"mode": "alternatives", "items": [i["ticker"] + ":" + i["horizon"] for i in act],
            "note": "Ces idées sont des alternatives : elles ne sont pas finançables ensemble dans vos limites"}


def holding_advice(ticker: str, thesis_broken: bool, close: float | None, invalidation: float | None,
                   over_limit: bool) -> dict:
    """Une baisse de score seule n'est pas un signal de vente."""
    if thesis_broken:
        return {"ticker": ticker, "label": "Sortie à examiner", "reason": "La thèse vérifiée ne tient plus (preuve corrigée, retirée ou contredite)"}
    if close is not None and invalidation is not None and close < invalidation:
        return {"ticker": ticker, "label": "Sortie à examiner", "reason": f"Clôture officielle {close} MAD sous le niveau d’invalidation {invalidation} MAD (ne garantit pas la perte maximale)"}
    if over_limit:
        return {"ticker": ticker, "label": "Réduire", "reason": "Exposition au-delà de vos limites confirmées"}
    return {"ticker": ticker, "label": "Conserver", "reason": "Thèse intacte ; les variations courantes ne suffisent pas à justifier une vente"}
