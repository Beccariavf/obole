"""Cas d'usage « mesure entre deux dates » (#42).

Orchestre `data/` (prix mis en cache) et `engine/` (mesure pure). La performance
se lit en **total-return** (`adjusted`, dividendes réinvestis, défaut), tandis
que la valorisation se lit toujours sur les cours **bruts** : les positions σ
des deux bornes viennent de la droite de la fenêtre de référence ajustée sur la
série `raw` (`analysis.reference_window`), aux mêmes dates. Une borne antérieure
au début de cette fenêtre est extrapolée, et une droite inexploitable laisse les
positions vides ; les deux cas sont signalés par `z_note`.
"""

from __future__ import annotations

import math
from datetime import date

import pandas as pd

from obole.data import yahoo
from obole.engine import measure as measure_engine
from obole.engine import regression as reg
from obole.services import analysis as analysis_service

_SERIES_CHOICES = ("raw", "adjusted")

# Bruit numérique d'une série parfaitement plate : sous ce seuil, l'écart-type
# des résidus n'a pas de sens et un z serait trompeur (garde de `measure.js`).
_MIN_SIGMA = 1e-12


def _parse_date(value: str, label: str) -> date:
    """Parse une date ISO (`AAAA-MM-JJ`), sinon `ValueError` au message français."""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"Date « {label} » invalide : {value!r} (format attendu AAAA-MM-JJ)"
        ) from None


def _sigma_positions(
    ticker: str, raw: pd.Series, start_iso: str, end_iso: str
) -> tuple[float | None, float | None, str | None]:
    """Positions σ des deux bornes sur la droite de la fenêtre de référence.

    La droite est ajustée sur les **cours bruts** de `analysis.reference_window`
    (référence persistée, sinon 20 ans). Chaque borne est lue sur `raw` à la
    séance effective ou, à défaut, sur la dernière séance antérieure ; une borne
    avant le début de la fenêtre est extrapolée (t négatif) et signalée. Une
    droite inexploitable (trop courte, écart-type nul) laisse les deux positions
    à `None` avec une note.
    """
    window, _ref = analysis_service.reference_window(ticker, raw)
    try:
        regression = reg.fit_log_regression(window)
    except ValueError:
        return None, None, "Droite de référence indisponible : positions σ non calculées"
    if not (regression.sigma > _MIN_SIGMA):
        return None, None, "Écart-type de la droite nul : positions σ non calculées"

    values = raw.dropna()
    values = values[values > 0].sort_index()
    # Les séries réelles portent un fuseau (Europe/Paris) : on compare en dates
    # naïves, l'ancrage est déjà fait au jour près par le moteur.
    if getattr(values.index, "tz", None) is not None:
        values.index = values.index.tz_localize(None)
    window_start = window.index[0]
    if getattr(window.index, "tz", None) is not None:
        window_start = window_start.tz_localize(None)
    t0 = pd.Timestamp(regression.start)
    extrapolated = False
    positions: list[float | None] = []
    for iso in (start_iso, end_iso):
        stamp = pd.Timestamp(iso)
        if stamp < window_start:
            extrapolated = True
        before = values[values.index <= stamp]
        if before.empty:
            positions.append(None)
            continue
        price = float(before.iloc[-1])
        t = (stamp - t0).days / 365.25
        z = (math.log(price) - (regression.a + regression.b * t)) / regression.sigma
        positions.append(round(z, 2))

    note = (
        "Positions σ extrapolées : une borne précède la fenêtre de référence"
        if extrapolated
        else None
    )
    return positions[0], positions[1], note


def measure_between(
    ticker: str,
    start: str,
    end: str | None = None,
    series: str = "adjusted",
) -> dict:
    """Mesure d'un titre entre deux dates, avec positions σ des bornes.

    `start` et `end` sont au format `AAAA-MM-JJ` ; `end` absent vaut la dernière
    séance disponible. `series` choisit la série mesurée : `"adjusted"` (défaut,
    dividendes réinvestis — la performance se lit en total-return) ou `"raw"`
    (cours brut). Les positions σ (`z_start`, `z_end`) restent calculées sur les
    cours bruts de la fenêtre de référence, même quand la mesure porte sur
    l'ajustée.

    Lève `yahoo.TickerNotFound` si le ticker est inconnu, `ValueError` (message
    français) si une date est mal formée, si `start` ≥ `end`, si `start` est
    postérieure au dernier cours disponible (quand `end` est omise) ou si
    l'intervalle ne contient pas deux séances.
    """
    ticker = (ticker or "").strip()
    if not ticker:
        raise ValueError("Ticker requis")
    if series not in _SERIES_CHOICES:
        raise ValueError(f"Série inconnue : {series!r} (attendu : raw ou adjusted)")

    start_date = _parse_date(start, "début")
    end_date = _parse_date(end, "fin") if end is not None else None

    prices = yahoo.fetch_prices(ticker)
    chosen = prices.raw if series == "raw" else prices.adjusted
    usable = chosen.dropna()
    if usable.empty:
        raise ValueError(f"Aucun cours disponible pour {ticker}")
    last_available = usable.index[-1].date()
    if end_date is None:
        if start_date > last_available:
            raise ValueError(
                f"Date de début postérieure au dernier cours disponible ({last_available.isoformat()})"
            )
        end_date = last_available

    result = measure_engine.measure(chosen, start_date, end_date)

    z_start, z_end, z_note = _sigma_positions(ticker, prices.raw, result["start"], result["end"])
    return {
        **result,
        "ticker": ticker.upper(),
        "series": series,
        "requested": {"start": start, "end": end},
        "z_start": z_start,
        "z_end": z_end,
        "z_note": z_note,
    }
