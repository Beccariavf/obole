"""Moteur pur de la mesure entre deux dates (#42).

Fonctions **100 % pures** (`pandas`/`numpy`, aucune I/O) : la mesure se lit sur
une série de prix déjà extraite par `data/`. Elle reproduit la sémantique de la
règle client (#35, `web/measure.js`) — variation A→B, CAGR masqué sous un an,
hausse de retour sur une chute — et ajoute le pire repli et les extrêmes de
l'intervalle.

L'ancrage est celui des séances : première séance ≥ `start`, dernière séance
≤ `end`. Un week-end ou un jour férié n'a pas de cours ; la mesure se cale sur
la séance suivante / précédente, jamais sur une date inventée.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from obole.engine.risk import clean_prices

# Seuil d'AFFICHAGE du CAGR : sous un an de détention, un taux annualisé n'a pas
# de sens. C'est la règle d'UI de #35 (`MEASURE_CAGR_MIN_YEARS`), reprise ici
# pour que le MCP et le graphe répondent la même chose.
_MEASURE_CAGR_MIN_YEARS = 1


def _bound(value: date | str, index: pd.DatetimeIndex) -> pd.Timestamp:
    """Convertit une borne en Timestamp aligné sur le fuseau de l'index."""
    stamp = pd.Timestamp(value)
    tz = getattr(index, "tz", None)
    if tz is not None:
        stamp = stamp.tz_localize(tz) if stamp.tzinfo is None else stamp.tz_convert(tz)
    return stamp


def _round(value: float, digits: int = 2) -> float:
    """Arrondit une mesure (les dates restent des chaînes ISO)."""
    return round(value, digits)


def measure(prices: pd.Series, start: date | str, end: date | str) -> dict:
    """Mesure strictement `start` → `end` sur les séances de la série.

    Renvoie variation, durée, CAGR (masqué sous un an), pire repli pic→creux de
    l'intervalle, hausse de retour sur une chute, plus les extrêmes (haut/bas)
    et leurs dates. Les dates effectives (`start`, `end`) sont les séances
    retenues : première séance ≥ la borne, dernière séance ≤ la borne.

    Lève `ValueError` si `start` ≥ `end`, si la série ne porte pas deux séances
    dans l'intervalle, ou si une date est illisible.
    """
    s = clean_prices(prices)
    if s.empty:
        raise ValueError("Moins de deux séances dans l'intervalle")
    start_ts = _bound(start, s.index)
    end_ts = _bound(end, s.index)
    if start_ts >= end_ts:
        raise ValueError("La date de début doit précéder la date de fin")

    window = s[(s.index >= start_ts) & (s.index <= end_ts)]
    if len(window) < 2:
        raise ValueError(
            f"Moins de deux séances entre {start_ts.date().isoformat()} "
            f"et {end_ts.date().isoformat()}"
        )

    first_ts = window.index[0]
    last_ts = window.index[-1]
    first_price = float(window.iloc[0])
    last_price = float(window.iloc[-1])

    years = (last_ts - first_ts).days / 365.25
    change_pct = (last_price / first_price - 1.0) * 100.0
    # CAGR masqué sous le seuil strict d'un an : un an pile l'affiche.
    cagr_pct = None
    if years >= _MEASURE_CAGR_MIN_YEARS:
        cagr_pct = ((last_price / first_price) ** (1.0 / years) - 1.0) * 100.0

    # Pire repli pic→creux DANS l'intervalle : creux du drawdown cumulé, puis
    # dernier sommet atteint avant ce creux (convention de `risk.peak_date`).
    drawdown = (window / window.cummax() - 1.0) * 100.0
    trough_ts = drawdown.idxmin()
    max_drawdown_pct = float(drawdown.loc[trough_ts])
    up_to_trough = window.loc[:trough_ts]
    peak_value = up_to_trough.max()
    peak_ts = up_to_trough[up_to_trough == peak_value].index[-1]

    high_ts = window.idxmax()
    low_ts = window.idxmin()

    # Hausse nécessaire pour revenir de B à A, seulement sur une chute.
    recovery_needed_pct = None
    if last_price < first_price:
        recovery_needed_pct = (first_price / last_price - 1.0) * 100.0

    return {
        "start": first_ts.date().isoformat(),
        "end": last_ts.date().isoformat(),
        "start_price": _round(first_price, 4),
        "end_price": _round(last_price, 4),
        "change_pct": _round(change_pct),
        "years": _round(years, 4),
        "cagr_pct": None if cagr_pct is None else _round(cagr_pct),
        "max_drawdown_pct": _round(max_drawdown_pct),
        "peak_date": peak_ts.date().isoformat(),
        "trough_date": trough_ts.date().isoformat(),
        "recovery_needed_pct": (
            None if recovery_needed_pct is None else _round(recovery_needed_pct)
        ),
        "high": _round(float(window.loc[high_ts]), 4),
        "high_date": high_ts.date().isoformat(),
        "low": _round(float(window.loc[low_ts]), 4),
        "low_date": low_ts.date().isoformat(),
    }
