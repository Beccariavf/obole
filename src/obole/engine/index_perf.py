"""Performance comparée des indices d'une catégorie (#53).

Fonctions PURES (pas d'I/O, pas de réseau) : début commun, CAGR annualisé,
médiane/écart à la médiane et intensité couleur. Le service assemble les séries
et sérialise ; l'API reste fine.
"""

from __future__ import annotations

import math
from statistics import median as _median

import pandas as pd

from obole import config


def common_start(series: dict[int, pd.Series]) -> pd.Timestamp | None:
    """Première date commune à toutes les séries (max des premières dates).

    Ignore les séries vides ; renvoie None s'il n'en reste aucune.
    """
    starts: list[pd.Timestamp] = []
    for s in series.values():
        if s is None or s.empty:
            continue
        starts.append(pd.Timestamp(s.index[0]))
    if not starts:
        return None
    return max(starts)


def cagr(series: pd.Series, years: int, end: pd.Timestamp) -> float | None:
    """CAGR annualisé en % entre `end - years` et `end`, sur la série fournie.

    La borne de départ est la séance la plus proche **au plus tard** à
    `end - years` (dernière date <= borne). Renvoie None si la série ne couvre
    pas tout l'horizon (aucune séance à ou avant la borne, ou aucune à ou avant
    `end`). L'annualisation utilise 365,25 jours, comme le front.
    """
    if series is None or series.empty or years <= 0:
        return None
    end_ts = pd.Timestamp(end)
    cutoff = end_ts - pd.DateOffset(years=years)
    before_start = series[series.index <= cutoff]
    if before_start.empty:
        return None
    before_end = series[series.index <= end_ts]
    if before_end.empty:
        return None
    start_date = pd.Timestamp(before_start.index[-1])
    end_date = pd.Timestamp(before_end.index[-1])
    v0 = before_start.iloc[-1]
    v1 = before_end.iloc[-1]
    try:
        v0f = float(v0)
        v1f = float(v1)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(v0f) and math.isfinite(v1f)) or v0f <= 0 or v1f <= 0:
        return None
    days = (end_date - start_date).days
    if days <= 0:
        return None
    return ((v1f / v0f) ** (365.25 / days) - 1.0) * 100.0


def median_gaps(
    values: dict[int, float | None],
) -> tuple[float | None, dict[int, float | None]]:
    """Médiane des valeurs non nulles et écart de chaque valeur à cette médiane.

    Une catégorie d'un seul indice valide (< 2 valeurs non nulles) n'a ni
    médiane ni écart : `(None, {id: None, ...})`. Un écart est `valeur - médiane`.
    """
    valid = [float(v) for v in values.values() if v is not None and math.isfinite(float(v))]
    gaps: dict[int, float | None] = {key: None for key in values}
    if len(valid) < 2:
        return None, gaps
    med = float(_median(valid))
    for key, value in values.items():
        if value is not None and math.isfinite(float(value)):
            gaps[key] = float(value) - med
    return med, gaps


def intensity(gap: float, levels: tuple[float, ...] = config.INDEX_PERF_LEVELS_PTS) -> int:
    """Intensité 1..3 selon |écart| : < levels[0] -> 1, < levels[1] -> 2, sinon 3."""
    magnitude = abs(float(gap))
    if magnitude < float(levels[0]):
        return 1
    if magnitude < float(levels[1]):
        return 2
    return 3
