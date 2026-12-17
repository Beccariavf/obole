"""Calculs purs autour du dividende et du retour à l'actionnaire.

Fonctions **pures** (zéro I/O, numpy/pandas only) : elles reçoivent des séries
déjà extraites par `data/` (dates de versement, montants, cours, rachats) et
produisent les indicateurs de la section « Dividende ». Aucun seuil ni nombre
magique : les fenêtres viennent de `config.py`.

Invariants :
- une valeur non calculable vaut `None` (jamais 0, jamais d'infini) ;
- un dénominateur nul/négatif rend le ratio absent ;
- le yield continu est une série dérivée du cours (comme les moyennes mobiles) :
  calculée en pleine résolution ici, décimée ailleurs avec le même pas que le
  cours, donc alignée 1:1 sur la série de prix.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from datetime import date

import pandas as pd

from obole import config

# Un acompte marqué implique un rythme au moins semestriel (acompte + solde).
_ACOMPTE_MIN_CADENCE = 2


def frequency(events: dict[str, float]) -> str | None:
    """Fréquence déduite du nombre de versements des ~12 derniers mois.

    yfinance n'expose aucune fréquence : on la lit sur le rythme réel des
    versements (annualisation assumée). None si aucun versement.
    """
    if not events:
        return None
    stamps = []
    for iso in events:
        try:
            stamps.append(pd.Timestamp(iso))
        except (ValueError, TypeError):
            continue
    if not stamps:
        return None
    latest = max(stamps)
    cutoff = latest - pd.Timedelta(days=config.DIVIDEND_FREQUENCY_WINDOW_DAYS)
    count = sum(1 for s in stamps if s >= cutoff)
    for min_count, label in config.DIVIDEND_FREQUENCY_LABELS:
        if count >= min_count:
            return label
    return None


def increase_years(by_year: dict[int, float]) -> float | None:
    """Années consécutives d'AUGMENTATION STRICTE du dividende (les plus récentes).

    « Augmentation » = hausse stricte (`>`). Une année de stabilité interrompt la
    série — c'est ce qui la distingue de `no_cut_years` (qui compte la stabilité).
    """
    if not by_year:
        return None
    years = sorted(by_year, reverse=True)
    count = 0
    for newer, older in zip(years, years[1:], strict=False):
        if by_year[newer] > by_year[older]:
            count += 1
        else:
            break
    return float(count)


def no_cut_years(by_year: dict[int, float]) -> float | None:
    """Années consécutives SANS BAISSE du dividende (les plus récentes).

    « Sans baisse » = hausse OU stabilité (`>=`) : une année plate compte, une
    baisse interrompt la série. Distinct de `increase_years` (hausse stricte).
    """
    if not by_year:
        return None
    years = sorted(by_year, reverse=True)
    count = 0
    for newer, older in zip(years, years[1:], strict=False):
        if by_year[newer] >= by_year[older]:
            count += 1
        else:
            break
    return float(count)


def cagr(by_year: dict[int, float], years: int) -> float | None:
    """Taux de croissance annuel moyen du dividende sur `years` ans, en %.

    None si l'historique est trop court ou si un point terminal est nul/négatif
    (un CAGR n'a pas de sens sur une base ≤ 0).
    """
    ordered = sorted(by_year, reverse=True)
    if len(ordered) <= years:
        return None
    recent = by_year[ordered[0]]
    past = by_year[ordered[years]]
    if past <= 0 or recent <= 0:
        return None
    return ((recent / past) ** (1 / years) - 1) * 100


def growth_series(by_year: dict[int, float]) -> dict[int, float | None]:
    """Croissance annuelle (YoY) du dividende par action, en %, par exercice.

    None quand l'année précédente manque ou est nulle (base non interprétable).
    """
    out: dict[int, float | None] = {}
    for year in sorted(by_year):
        prev = by_year.get(year - 1)
        cur = by_year[year]
        if prev is None or prev == 0 or cur is None:
            out[year] = None
        else:
            out[year] = (cur / prev - 1) * 100
    return out


def _to_naive_timestamp(value: object) -> pd.Timestamp | None:
    """Convertit une date en Timestamp naïf (fuseaux retirés) ; None si illisible."""
    try:
        stamp = pd.Timestamp(value)
    except (ValueError, TypeError):
        return None
    if pd.isna(stamp):
        return None
    if getattr(stamp, "tz", None) is not None:
        stamp = stamp.tz_localize(None)
    return stamp


def _parse_events(
    events: dict[str, float] | None,
    marks: dict[str, str] | None,
) -> tuple[list[tuple[pd.Timestamp, str, float, str]], dict[str, str]]:
    """Versements valides triés : (timestamp naïf, date ISO, montant, marque).

    Les marques sont rattachées à la date normalisée `AAAA-MM-JJ` ; une marque
    inconnue ou sur une date illisible est ignorée.
    """
    marks_by_date: dict[str, str] = {}
    for raw_date, kind in (marks or {}).items():
        if kind not in config.DIVIDEND_MARK_KINDS:
            continue
        stamp = _to_naive_timestamp(raw_date)
        if stamp is not None:
            marks_by_date[stamp.date().isoformat()] = kind
    parsed: list[tuple[pd.Timestamp, str, float, str]] = []
    for iso, amount in (events or {}).items():
        stamp = _to_naive_timestamp(iso)
        if stamp is None:
            continue
        try:
            value = float(amount)
        except (TypeError, ValueError):
            continue
        if value != value:  # NaN
            continue
        key = stamp.date().isoformat()
        parsed.append((stamp, key, value, marks_by_date.get(key, "")))
    parsed.sort(key=lambda item: item[0])
    return parsed, marks_by_date


def _active_payments(
    parsed: list[tuple[pd.Timestamp, str, float, str]],
) -> list[tuple[pd.Timestamp, str, float, str]]:
    """Versements récurrents : les versements marqués exceptionnels sont exclus."""
    return [item for item in parsed if item[3] != "exceptionnel"]


def _cadence_from_active(active: list[tuple[pd.Timestamp, str, float, str]], year: int) -> int:
    """Mode du nombre de versements par an sur les années civiles passées.

    On ne regarde que les années strictement antérieures à `year`, au plus
    `DIVIDEND_CADENCE_LOOKBACK_YEARS` ans avant, celles qui portent au moins un
    versement, et on retient les `DIVIDEND_CADENCE_YEARS` plus récentes. Égalité
    de mode -> la plus petite valeur ; borné à [1, DIVIDEND_CADENCE_MAX].
    """
    counts = Counter(item[0].year for item in active)
    candidates = sorted(
        (y for y in counts if year - config.DIVIDEND_CADENCE_LOOKBACK_YEARS <= y < year),
        reverse=True,
    )[: config.DIVIDEND_CADENCE_YEARS]
    if not candidates:
        return 1
    values = [counts[y] for y in candidates]
    frequencies = Counter(values)
    best = max(frequencies.values())
    mode = min(value for value, n in frequencies.items() if n == best)
    return max(1, min(int(config.DIVIDEND_CADENCE_MAX), int(mode)))


def _cadence_cached(
    active: list[tuple[pd.Timestamp, str, float, str]],
    year: int,
    cache: dict[int, int],
) -> int:
    if year not in cache:
        cache[year] = _cadence_from_active(active, year)
    return cache[year]


def _has_acompte_by(active: list[tuple[pd.Timestamp, str, float, str]], at: pd.Timestamp) -> bool:
    return any(item[3] == "acompte" and item[0] <= at for item in active)


def _effective_cadence_for(
    active: list[tuple[pd.Timestamp, str, float, str]],
    at: pd.Timestamp,
    has_acompte: bool,
    cache: dict[int, int],
) -> int:
    cadence = _cadence_cached(active, at.year, cache)
    if has_acompte:
        cadence = max(cadence, _ACOMPTE_MIN_CADENCE)
    return cadence


def payment_cadence(
    events: dict[str, float], year: int, marks: dict[str, str] | None = None
) -> int:
    """Cadence annuelle déduite des versements passés (mode des années passées)."""
    parsed, _ = _parse_events(events, marks)
    active = _active_payments(parsed)
    return _cadence_from_active(active, int(year))


def effective_cadence(
    events: dict[str, float], at: str | pd.Timestamp | date, marks: dict[str, str] | None = None
) -> int:
    """Cadence en vigueur à `at` (règle des acomptes : au moins 2 si acompte ≤ at)."""
    stamp = _to_naive_timestamp(at)
    if stamp is None:
        return 1
    parsed, _ = _parse_events(events, marks)
    active = _active_payments(parsed)
    has_acompte = _has_acompte_by(active, stamp)
    return _effective_cadence_for(active, stamp, has_acompte, {})


def _in_force_value(
    active: list[tuple[pd.Timestamp, str, float, str]],
    prefix: list[float],
    count: int,
    at: pd.Timestamp,
    has_acompte: bool,
    cadence_cache: dict[int, int],
) -> float | None:
    """Valeur du dividende en vigueur à `at` pour les `count` premiers versements."""
    if count <= 0:
        return None
    last_ts, _last_key, _last_amount, last_kind = active[count - 1]
    cadence = _effective_cadence_for(active, at, has_acompte, cadence_cache)
    gap_days = (at.date() - last_ts.date()).days
    # Seuil de suspension : 1,5 cycle + marge de 60 jours pour les cadences
    # pluri-annuelles. Pour une cadence annuelle, le seuil validé par le cas
    # ACA (557 jours au 2020-12-01 -> suspendu) est 1,5 cycle sans marge.
    margin = config.DIVIDEND_SUSPENSION_MARGIN_DAYS if cadence > 1 else 0
    if gap_days > config.DIVIDEND_SUSPENSION_CYCLES * 365 / cadence + margin:
        return 0.0
    if last_kind == "acompte":
        # On garde le rendement d'avant l'acompte jusqu'au solde : somme des k
        # versements précédents (hors l'acompte lui-même). La cadence d'avant
        # tient compte des acomptes déjà marqués STRICTEMENT avant celui-ci
        # (un second acompte annuel garde donc k = 2, pas la cadence brute).
        prior_acompte = any(item[3] == "acompte" for item in active[: count - 1])
        cadence_before = _effective_cadence_for(active, last_ts, prior_acompte, cadence_cache)
        start = max(0, count - 1 - cadence_before)
        return prefix[count - 1] - prefix[start]
    start = max(0, count - cadence)
    return prefix[count] - prefix[start]


def in_force_per_share(
    events: dict[str, float],
    at: str | pd.Timestamp | date,
    marks: dict[str, str] | None = None,
) -> float | None:
    """Dividende annuel en vigueur par action à la date `at`.

    None si aucun versement (non exceptionnel) n'a eu lieu à cette date. Les
    versements marqués `exceptionnel` sont exclus ; un versement marqué `acompte`
    qui est le dernier connu conserve la somme d'avant l'acompte.
    """
    stamp = _to_naive_timestamp(at)
    if stamp is None:
        return None
    parsed, _ = _parse_events(events, marks)
    active = _active_payments(parsed)
    if not active:
        return None
    stamps = [item[0] for item in active]
    count = bisect_right(stamps, stamp)
    if count <= 0:
        return None
    prefix = [0.0]
    for item in active:
        prefix.append(prefix[-1] + item[2])
    has_acompte = _has_acompte_by(active, stamp)
    return _in_force_value(active, prefix, count, stamp, has_acompte, {})


def rhythm_alerts(
    events: dict[str, float],
    marks: dict[str, str] | None = None,
    today: str | pd.Timestamp | date | None = None,
) -> list[str]:
    """Dates ISO des versements récents dont le rythme paraît suspect.

    Un versement non marqué des 365 derniers jours est signalé quand il tombe à
    moins de `DIVIDEND_RHYTHM_ALERT_CYCLE × 365 / cadence` jours du précédent.
    """
    ref = pd.Timestamp.today().normalize() if today is None else _to_naive_timestamp(today)
    if ref is None:
        return []
    parsed, _ = _parse_events(events, marks)
    active = _active_payments(parsed)
    if not active:
        return []
    cutoff = ref - pd.Timedelta(days=365)
    cadence_cache: dict[int, int] = {}
    acompte_dates = [item[0] for item in active if item[3] == "acompte"]
    alerts: list[str] = []
    for index, (stamp, key, _amount, kind) in enumerate(active):
        if stamp > ref or stamp < cutoff:
            continue
        if kind or index == 0:
            continue
        previous = active[index - 1][0]
        gap_days = (stamp.date() - previous.date()).days
        has_acompte = any(acompte <= stamp for acompte in acompte_dates)
        cadence = _effective_cadence_for(active, stamp, has_acompte, cadence_cache)
        threshold_days = config.DIVIDEND_RHYTHM_ALERT_CYCLE * 365 / cadence
        if gap_days < threshold_days:
            alerts.append(key)
    return alerts


def buybacks_per_share(
    buyback_history: dict[int, float] | None,
    shares_by_year: dict[int, float] | None,
) -> dict[int, float]:
    """Rachats d'actions ramenés PAR ACTION, par exercice.

    `buyback_history` = montants TOTAUX (cash-flow, ex. 230 800 000 €) ; on les
    divise par le nombre d'actions en circulation de l'exercice pour obtenir un
    montant par action, seul comparable au dividende par action (les deux entrent
    dans le rendement actionnaire, exprimé en % du cours).

    Le nombre d'actions est un instantané de fin d'exercice : si l'exercice exact
    manque, on retombe sur l'exercice connu le plus PROCHE (puis, à défaut, le
    dernier connu). Actions absentes ou nulles -> exercice ignoré (jamais de
    division par zéro ni de valeur aberrante).

    Renvoie {année: rachat_par_action}. Dict vide si rien n'est exploitable.
    """
    if not buyback_history:
        return {}
    shares = {int(y): float(v) for y, v in (shares_by_year or {}).items() if v}
    if not shares:
        return {}
    known = sorted(shares)
    out: dict[int, float] = {}
    for year, amount in buyback_history.items():
        year = int(year)
        if amount is None:
            continue
        # Exercice le plus proche dont le nombre d'actions est connu.
        closest = min(known, key=lambda y: (abs(y - year), -y))
        n_shares = shares[closest]
        if n_shares <= 0:
            continue
        out[year] = float(amount) / n_shares
    return out


def summary(events: dict[str, float], per_share: dict[int, float]) -> dict:
    """Statistiques de la section Dividende, calculées UNE fois côté serveur.

    SOURCE UNIQUE des indicateurs non dépendants de la fenêtre affichée
    (régularité, CAGR, fréquence, croissance annuelle, performance cumulée).
    Le front les affiche telles quelles ; seules les stats de FENÊTRE (High /
    Médiane / Low du rendement continu) restent recalculées côté client, comme
    `computeLive` pour les indicateurs de prix.

    L'année civile en cours est écartée des stats de régularité ET de croissance :
    son total est incomplet (versements restants non encore payés) et se lirait à
    tort comme une baisse (barre de croissance YoY négative en plein milieu d'année).
    """
    current_year = pd.Timestamp.today().year
    complete = {y: v for y, v in per_share.items() if y < current_year}
    ordered = sorted(complete)
    perf_pct = None
    if len(ordered) >= 2 and complete[ordered[0]] > 0 and complete[ordered[-1]] > 0:
        perf_pct = (complete[ordered[-1]] / complete[ordered[0]] - 1) * 100
    return {
        "increase_years": increase_years(complete),
        "no_cut_years": no_cut_years(complete),
        "cagr": {h: cagr(complete, h) for h in config.DIVIDEND_CAGR_HORIZONS},
        "frequency": frequency(events),
        "perf_pct": perf_pct,
        # Croissance sur les exercices COMPLETS uniquement (même exclusion que la
        # régularité) : une année partielle produirait une fausse chute.
        "growth": growth_series(complete),
    }


def in_force_yield_series(
    prices: pd.Series,
    events: dict[str, float],
    marks: dict[str, str] | None = None,
    extra_by_year: dict[int, float] | None = None,
) -> pd.Series:
    """Série de rendement en vigueur (%) alignée 1:1 sur `prices`.

    Rendement(t) = dividende en vigueur à t / cours(t) × 100. `extra_by_year`
    ajoute une composante annuelle (rachats d'actions) en escalier : la valeur
    de l'exercice s'applique jusqu'à la suivante.

    Même contrat d'index/fuseau que l'ancienne fenêtre glissante : renvoie une
    série indexée comme `prices`, en % ; None (NaN) là où le cours est
    nul/négatif ou avant le premier versement. Aucun versement ni rachat -> série
    vide de même index. Le parcours est linéaire en nombre de séances (curseur
    sur les versements, sommes préfixes).
    """
    if prices is None or len(prices) == 0:
        return pd.Series(dtype=float)
    parsed, _ = _parse_events(events, marks)
    active = _active_payments(parsed)
    extra_items = sorted(
        (int(year), float(amount))
        for year, amount in (extra_by_year or {}).items()
        if amount is not None and float(amount) == float(amount)
    )
    if not active and not extra_items:
        return pd.Series(index=prices.index, dtype=float)

    prefix = [0.0]
    for item in active:
        prefix.append(prefix[-1] + item[2])
    extra_years = [item[0] for item in extra_items]

    def extra_asof(year: int) -> float:
        pos = bisect_right(extra_years, year) - 1
        return extra_items[pos][1] if pos >= 0 else 0.0

    index = prices.index
    raw_values = prices.to_numpy()
    # Prix et dates d'événements peuvent porter des fuseaux différents : on
    # compare tout en Timestamp naïfs. Index normalement croissant : on avance
    # un curseur ; un index non trié retombe sur une recherche binaire.
    naive_stamps = [_to_naive_timestamp(ts) for ts in index]
    monotonic = all(
        a is not None and b is not None and a <= b
        for a, b in zip(naive_stamps, naive_stamps[1:], strict=False)
    )
    count = 0
    has_acompte = False
    cadence_cache: dict[int, int] = {}
    out: list[float | None] = []
    for raw_ts, price in zip(naive_stamps, raw_values, strict=False):
        if raw_ts is None:
            out.append(None)
            continue
        if monotonic:
            while count < len(active) and active[count][0] <= raw_ts:
                if active[count][3] == "acompte":
                    has_acompte = True
                count += 1
        else:
            count = bisect_right([item[0] for item in active], raw_ts)
            has_acompte = _has_acompte_by(active, raw_ts)
        if price is None or pd.isna(price) or float(price) <= 0:
            out.append(None)
            continue
        value = _in_force_value(active, prefix, count, raw_ts, has_acompte, cadence_cache)
        extra = extra_asof(raw_ts.year)
        if value is None and extra == 0:
            out.append(None)
            continue
        total = (value or 0.0) + extra
        out.append(total / float(price) * 100)
    return pd.Series(out, index=prices.index, dtype=float)
