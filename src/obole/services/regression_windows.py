"""Cas d'usage « fenêtres de régression » (#40) : la table Markovitz côté serveur.

Miroir **serveur** de la table « monde de Markovitz » de la section Valorisation
(`web/valorisation.js::mkwStats`) : pour une même série, calcule σ de bande, z,
pente, MM et confiance sur la fenêtre de référence puis sur chaque fenêtre de
`config.MARKOWITZ_TABLE_WINDOWS`, avec exactement les mêmes bornes que le front
(cutoff = dernière date − N années calendaires, premier point ≥ cutoff ; 0 = Max).

Différence assumée avec le front : le calcul porte sur la **pleine résolution**,
la table JS travaillant sur la série décimée (`chart`). Les valeurs peuvent donc
différer légèrement, sans changer la lecture : z stable d'une fenêtre à l'autre =
décote robuste, confiance `1 − R²` élevée = droite peu explicative.

La sélection de la fenêtre « Réf. » vient de `services.analysis.reference_window`
(référence persistée de la watchlist, sinon 20 ans) : c'est la SOURCE UNIQUE de
la fenêtre de confiance, déjà partagée par la fiche et le classement. Sans
référence persistée, une financière prend 30 ans, comme la table du front.
"""

from __future__ import annotations

import math

import pandas as pd

from obole import config
from obole.data import cache
from obole.engine import regression as reg
from obole.engine import summary as summary_mod
from obole.models import CompanyKind
from obole.services import analysis as analysis_service
from obole.services.serialize import _moving_average

# Séries acceptées : brut (valorisation) et ajusté (dividendes réinvestis).
SERIES = ("raw", "adjusted")
# En deçà, σ n'est que du bruit de flottant (série parfaitement plate) : z n'est
# pas défini, on renvoie None plutôt qu'un rapport démesuré.
_MIN_SIGMA = 1e-12


def _clean(window: pd.Series) -> pd.Series:
    """Même filtre que `fit_log_regression` : points valides et strictement positifs."""
    s = window.dropna()
    return s[s > 0]


def _label(years: int) -> str:
    """Libellé d'une fenêtre : `MAX` pour l'historique complet, `<N>A` sinon."""
    return "MAX" if years == 0 else f"{years}A"


def _round(value: float | None, digits: int = 4) -> float | None:
    """Arrondi de présentation (None traverse)."""
    return None if value is None else round(float(value), digits)


def _last_ma(series: pd.Series, window: int) -> float | None:
    """Dernière valeur non nulle d'une moyenne mobile sur la série pleine."""
    ma = _moving_average(series, window)
    for value in reversed(ma.to_numpy()):
        if not pd.isna(value):
            return _round(float(value))
    return None


def _measure(window: pd.Series, label: str, years: int | None, ref_source: str | None) -> dict:
    """Une ligne de la table : mesures de la régression ou `error` explicite.

    Une fenêtre trop courte n'est JAMAIS retirée en silence : elle est présente
    avec `error: "historique insuffisant"` et toutes ses mesures à `None`.
    """
    row: dict = {
        "label": label,
        "years": years,
        "start": window.index[0].date().isoformat() if len(window) else None,
        "end": window.index[-1].date().isoformat() if len(window) else None,
        "n_points": len(window),
        "ref_source": ref_source,
    }
    if len(window) < config.REGRESSION_MIN_POINTS:
        row.update(
            {
                "error": "historique insuffisant",
                "sigma_pct": None,
                "z": None,
                "slope_pct": None,
                "line_now": None,
                "potential_5y_pct": None,
                "potential_10y_pct": None,
                "r2": None,
                "confidence": None,
            }
        )
        return row

    regression = reg.fit_log_regression(window)
    price = float(window.iloc[-1])
    r2 = reg.r_squared(window, regression)
    # `sigma = 0` (série parfaitement plate) rendrait z indéfini : le front renvoie
    # déjà `null`, on suit la même règle au lieu de diviser par zéro.
    z = reg.distance_sigma(regression, price) if regression.sigma > _MIN_SIGMA else None
    row.update(
        {
            "sigma_pct": _round((math.exp(regression.sigma) - 1) * 100),
            "z": _round(z),
            "slope_pct": _round(regression.perf_annual * 100),
            "line_now": _round(regression.fitted_now),
            "potential_5y_pct": _round(
                reg.annualized_potential(regression, price, config.POTENTIAL_HORIZONS[0]) * 100
            ),
            "potential_10y_pct": _round(
                reg.annualized_potential(regression, price, config.POTENTIAL_HORIZONS[1]) * 100
            ),
            "r2": _round(r2),
            "confidence": _round(1.0 - r2),
        }
    )
    return row


def regression_windows(ticker: str, series: str = "raw") -> dict:
    """Table Markovitz d'un titre sur toutes les fenêtres de la méthode.

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"`).
        series: `"raw"` (cours brut, valorisation — défaut) ou `"adjusted"`
            (dividendes réinvestis, performance).

    Returns:
        `{ticker, series, ma_short, ma_long, ma_windows, last, windows}`.
        `windows` place la fenêtre `Réf.` en tête, puis les fenêtres de
        `config.MARKOWITZ_TABLE_WINDOWS` dans l'ordre (libellé `MAX` pour 0).
        Chaque ligne porte `label`, `years` (`None` pour Réf.), `start`, `end`,
        `n_points`, `ref_source` (`"watchlist"` si une référence persistée a servi,
        `"default"` pour la fenêtre 20 ans sinon), puis `sigma_pct`, `z`,
        `slope_pct`, `line_now`, `potential_5y_pct`, `potential_10y_pct`, `r2`
        et `confidence` (`1 − r2`) — ou `error` et des mesures `None` quand la
        fenêtre est trop courte. Les moyennes mobiles (`ma_short`/`ma_long`) sont
        identiques pour toutes les fenêtres : elles portent sur la série pleine.

    Raises:
        yahoo.TickerNotFound: ticker inconnu.
        ValueError: série inconnue ou historique global trop court.
    """
    if series not in SERIES:
        raise ValueError(f"series invalide : {series!r} (attendu : raw ou adjusted)")

    analysis, prices = analysis_service.analyze_ticker(ticker)
    chosen = prices.raw if series == "raw" else prices.adjusted
    full = _clean(chosen)

    settings = cache.get_settings()
    ma_windows = {"short": settings["trend_ma_short"], "long": settings["trend_ma_long"]}

    ref_window, ref = analysis_service.reference_window(ticker, chosen)
    if ref is None and analysis.identity.kind is CompanyKind.FINANCIAL:
        # Sans référence persistée, la table du front (`_mkwReferenceStart`) prend
        # 30 ans pour une financière (règle non synchronisée) : même règle ici,
        # et même règle que `price_view` (#39) en mode `reference`.
        ref_window = summary_mod.regression_window(full, config.REGRESSION_YEARS_FINANCIAL)
    windows = [_measure(_clean(ref_window), "Réf.", None, "watchlist" if ref else "default")]
    for years in config.MARKOWITZ_TABLE_WINDOWS:
        window = full if years == 0 else summary_mod.regression_window(full, years)
        windows.append(_measure(_clean(window), _label(years), years, None))

    last_date = full.index[-1] if len(full) else None
    last_close = float(full.iloc[-1]) if len(full) else None
    return {
        "ticker": analysis.identity.ticker,
        "series": series,
        "ma_short": _last_ma(full, ma_windows["short"]),
        "ma_long": _last_ma(full, ma_windows["long"]),
        "ma_windows": ma_windows,
        "last": {
            "date": last_date.date().isoformat() if last_date is not None else None,
            "close": _round(last_close) if last_close is not None else None,
        },
        "windows": windows,
    }
