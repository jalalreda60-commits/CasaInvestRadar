"""Données de marché : calendrier, fraîcheur, ajustements d'opérations sur titres, liquidité."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo


@dataclass
class Bar:
    session_date: date
    close: float
    volume: int = 0
    traded_value: float = 0.0
    open: float | None = None
    kind: str = "cloture_officielle"
    observed_at: datetime | None = None
    available_at: datetime | None = None


@dataclass
class Action:
    ex_date: date
    kind: str  # division | dividende
    ratio: float | None = None  # 2 pour une division 2 pour 1
    amount: float | None = None  # dividende en MAD


@dataclass
class Quote:
    price: float
    session_date: date
    observed_at: datetime
    kind: str  # cloture_officielle | intraday
    source_type: str  # officiel | manuel | test_synthetique


def tz(cfg) -> ZoneInfo:
    return ZoneInfo(cfg["session"]["tz"])


def _hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def is_trading_day(d: date, cfg) -> bool:
    if d.weekday() >= 5:
        return False
    if d.strftime("%m-%d") in cfg["holidays_fixed_mm_dd"]:
        return False
    return d.isoformat() not in cfg.get("holidays_extra_dates", [])


def prev_trading_day(d: date, cfg) -> date:
    d -= timedelta(days=1)
    while not is_trading_day(d, cfg):
        d -= timedelta(days=1)
    return d


def latest_published_session(now: datetime, cfg) -> date:
    """Dernière séance dont la clôture officielle doit être publiée à `now`."""
    local = now.astimezone(tz(cfg))
    d = local.date()
    pub = _hm(cfg["freshness"]["official_close_publication_local"])
    if is_trading_day(d, cfg) and local.time() >= pub:
        return d
    return prev_trading_day(d, cfg)


def next_eod_run(now: datetime, cfg) -> datetime:
    z = tz(cfg)
    local = now.astimezone(z)
    pub = _hm(cfg["freshness"]["official_close_publication_local"])
    d = local.date()
    if not (is_trading_day(d, cfg) and local.time() < pub):
        d += timedelta(days=1)
        while not is_trading_day(d, cfg):
            d += timedelta(days=1)
    return datetime.combine(d, pub, tzinfo=z).astimezone(ZoneInfo("UTC"))


def in_session(now: datetime, cfg) -> bool:
    local = now.astimezone(tz(cfg))
    return is_trading_day(local.date(), cfg) and _hm(cfg["session"]["open"]) <= local.time() <= _hm(cfg["session"]["close"])


def quote_freshness(q: Quote | None, now: datetime, cfg, latest_material_news_at: datetime | None = None) -> dict:
    """Règles documentées :
    - clôture officielle : valable si sa séance = dernière séance publiée (publication 16:30 heure de Casablanca) ;
    - intraday : valable seulement pendant la séance et si observée depuis ≤ 20 minutes ;
    - si une information importante est publiée après l'observation du cours : « Réaction du marché non encore vérifiable »."""
    if q is None:
        return {"ok": False, "code": "absent", "message": "Aucun cours vérifié disponible"}
    if latest_material_news_at is not None and q.observed_at < latest_material_news_at:
        return {"ok": False, "code": "pre_annonce", "message": "Réaction du marché non encore vérifiable"}
    if q.kind == "intraday":
        age = (now - q.observed_at).total_seconds() / 60
        if in_session(now, cfg) and age <= cfg["freshness"]["intraday_max_minutes"]:
            return {"ok": True, "code": "frais", "message": "Observation intraday récente (référence, pas un prix d’exécution)"}
        return {"ok": False, "code": "perime", "message": "Cours intraday périmé"}
    if q.session_date >= latest_published_session(now, cfg):
        return {"ok": True, "code": "frais", "message": "Clôture officielle de la dernière séance"}
    return {"ok": False, "code": "perime", "message": f"Clôture du {q.session_date.isoformat()} périmée"}


def adjusted_closes(bars: list[Bar], actions: list[Action], basis: str = "prix") -> list[tuple[date, float]]:
    """Ajustement multiplicatif rétroactif.
    - division r pour 1 : cours antérieurs × 1/r (bases 'prix' et 'rendement_total') ;
    - dividende D (base 'rendement_total' seulement) : cours antérieurs × (P_veille − D) / P_veille."""
    bars = sorted(bars, key=lambda b: b.session_date)
    out = [[b.session_date, float(b.close)] for b in bars]
    for a in sorted(actions, key=lambda a: a.ex_date):
        idx = [i for i, b in enumerate(out) if b[0] < a.ex_date]
        if not idx:
            continue
        if a.kind == "division" and a.ratio:
            f = 1.0 / float(a.ratio)
        elif a.kind == "dividende" and basis == "rendement_total" and a.amount:
            prev = [b for b in bars if b.session_date < a.ex_date][-1].close
            f = (float(prev) - float(a.amount)) / float(prev)
        else:
            continue
        for i in idx:
            out[i][1] *= f
    return [(d, c) for d, c in out]


def period_return(series: list[tuple[date, float]]) -> float | None:
    if len(series) < 2 or series[0][1] == 0:
        return None
    return series[-1][1] / series[0][1] - 1.0


def relative_momentum_pp(stock: list[tuple[date, float]], bench: list[tuple[date, float]], n: int = 20) -> float | None:
    """Rendement action − rendement MASI (points de %) sur les mêmes n séances communes."""
    common = sorted(set(d for d, _ in stock) & set(d for d, _ in bench))
    if len(common) < n + 1:
        return None
    window = common[-(n + 1):]
    s = dict(stock); b = dict(bench)
    rs = s[window[-1]] / s[window[0]] - 1
    rb = b[window[-1]] / b[window[0]] - 1
    return (rs - rb) * 100.0


def median_traded_value(bars: list[Bar], n: int = 20) -> float | None:
    last = sorted(bars, key=lambda b: b.session_date)[-n:]
    if len(last) < n:
        return None
    return float(median([float(b.traded_value) for b in last]))


def zero_trade_sessions(bars: list[Bar], n: int = 20) -> int | None:
    last = sorted(bars, key=lambda b: b.session_date)[-n:]
    if len(last) < n:
        return None
    return sum(1 for b in last if (b.volume or 0) == 0)
