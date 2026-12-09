"""Cas d'usage « cours et droite compacts » (#39) — payload léger pour l'IA.

Un investisseur qui passe par l'IA veut « voir le cours » et « voir la droite ».
`get_stock_analysis(view="full")` renvoie ~200 Ko et **sans** la droite (elle est
recalculée côté client), `view="summary"` n'en renvoie aucune. Ce module produit
l'intersection utile : la série décimée, la droite d'Obole et ses bandes ±1σ/±2σ,
les moyennes mobiles et les statistiques de la régression sur la fenêtre choisie.

Aucune formule nouvelle : `engine/regression.py` reste la seule source de la
droite et des bandes ; les prix viennent de `analysis_service.analyze_ticker`
(cache), jamais d'un appel yfinance direct. Le R² est calculé ici à partir de
`fit_log_regression` (le ticket #40 l'ajoutera au moteur en parallèle) pour ne
pas toucher `engine/regression.py`.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from obole import config
from obole.data import cache
from obole.engine import regression as reg
from obole.engine import summary as summary_mod
from obole.services import analysis as analysis_service
from obole.services.serialize import _downsample, _moving_average

_VALID_SERIES = ("raw", "adjusted")
_VALID_REGRESSION = ("window", "reference", "full")


def _round(value: object, ndigits: int) -> float | None:
    """Arrondit une valeur JSON ; `None` si absente ou non finie (NaN/inf)."""
    if value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, ndigits)


def _display_window(series: pd.Series, years: float | None) -> pd.Series:
    """Fenêtre affichée : les N dernières années, ou tout l'historique.

    Réutilise `engine.summary.regression_window` (même règle que le slider du
    front) pour les années entières ; une valeur fractionnaire est convertie en
    décalage calendaire, `pd.DateOffset` n'acceptant pas de fraction.
    """
    clean = series.dropna()
    clean = clean[clean > 0]
    if years is None:
        return clean
    value = float(years)
    if value.is_integer():
        return summary_mod.regression_window(clean, int(value))
    cutoff = clean.index[-1] - pd.DateOffset(days=round(value * 365.25))
    return clean[clean.index >= cutoff]


def _fit_window(
    ticker: str,
    base: pd.Series,
    display: pd.Series,
    mode: str,
) -> pd.Series:
    """Série d'ajustement de la droite selon le mode demandé.

    - `window` : la fenêtre affichée (mode synchro du front) ;
    - `reference` : `services.analysis.reference_window` (référence persistée,
      sinon 20 ans) — règle « non synchronisée » ;
    - `full` : tout l'historique.
    """
    if mode == "window":
        return display
    if mode == "full":
        return base
    window, _ref = analysis_service.reference_window(ticker, base)
    return window


def _r_squared(prices: pd.Series, regression) -> float | None:
    """R² = 1 − SS_res/SS_tot sur les log-prix de la fenêtre d'ajustement.

    Calcul LOCAL (le moteur n'expose pas encore `r_squared`, #40) : on reprend
    exactement l'axe temporel de `fit_log_regression` (années depuis le premier
    point de la fenêtre) et ses coefficients `a`/`b`.
    """
    s = prices.dropna()
    s = s[s > 0]
    if len(s) < 2:
        return None
    t0 = regression.start
    t = np.array([(d.date() - t0).days / 365.25 for d in s.index], dtype=float)
    y = np.log(s.to_numpy())
    fitted = regression.a + regression.b * t
    ss_res = float(np.sum((y - fitted) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    if ss_tot == 0:
        return None
    return 1.0 - ss_res / ss_tot


def _decimate(series: pd.Series, points: int) -> pd.Series:
    """Décime la série affichée en gardant le dernier point (`_downsample`).

    `_downsample` ne garantit qu'approximativement la borne (son pas est
    `len // max_points`) : on resserre ensuite le pas pour que `len ≤ points`,
    sans jamais perdre le dernier cours.
    """
    out = _downsample(series, max_points=points)
    if len(out) > points:
        step = math.ceil(len(out) / points)
        out = out.iloc[::step]
        if out.index[-1] != series.index[-1]:
            out = pd.concat([out, series.iloc[[-1]]])
    return out


def price_chart(
    ticker: str,
    *,
    years: float | None = 10,
    points: int = 60,
    series: str = "raw",
    regression: str = "window",
) -> dict:
    """Cours décimé, droite d'Obole, bandes ±σ, MM et stats de la droite.

    Args:
        ticker: symbole Yahoo (ex. `"RI.PA"`).
        years: fenêtre affichée en années (`None` = tout l'historique).
        points: nombre de points renvoyés, borné par `config.MCP_CHART_*`.
        series: `raw` (cours brut, valorisation) ou `adjusted` (dividendes
            réinvestis, performance).
        regression: `window` (droite de la fenêtre affichée), `reference`
            (fenêtre de confiance) ou `full` (tout l'historique).

    Returns:
        Un dict sérialisable : identité, fenêtre, points, régression, dernier
        cours et fenêtres de moyennes mobiles.

    Raises:
        ValueError: paramètre invalide ou historique trop court.
        yahoo.TickerNotFound: ticker inconnu.
    """
    key = (ticker or "").strip()
    if not key:
        raise ValueError("Ticker requis")
    if isinstance(points, bool) or not isinstance(points, int):
        raise ValueError("points doit être un entier")
    if not config.MCP_CHART_MIN_POINTS <= points <= config.MCP_CHART_MAX_POINTS:
        raise ValueError(
            f"points hors bornes : {points} "
            f"(attendu {config.MCP_CHART_MIN_POINTS}–{config.MCP_CHART_MAX_POINTS})"
        )
    if series not in _VALID_SERIES:
        raise ValueError(f"series invalide : {series!r} (attendu : raw ou adjusted)")
    if regression not in _VALID_REGRESSION:
        raise ValueError(
            f"regression invalide : {regression!r} (attendu : window, reference ou full)"
        )
    if years is not None:
        try:
            years_value = float(years)
        except (TypeError, ValueError):
            raise ValueError(f"years invalide : {years!r}") from None
        if not math.isfinite(years_value) or years_value <= 0:
            raise ValueError("years doit être un nombre d'années > 0, ou None")

    analysis, prices = analysis_service.analyze_ticker(key)
    base = prices.raw if series == "raw" else prices.adjusted
    base = base.dropna()
    base = base[base > 0]
    if len(base) < config.REGRESSION_MIN_POINTS:
        raise ValueError(f"Série trop courte pour une régression fiable ({len(base)} points)")

    display = _display_window(base, years)
    if display.empty:
        raise ValueError("Fenêtre vide : aucun cours sur l'intervalle demandé")

    fit = _fit_window(analysis.identity.ticker, base, display, regression)
    regression_result = reg.fit_log_regression(fit)
    grid = _decimate(display, points)

    bands = reg.regression_bands(regression_result, grid.index)
    settings = cache.get_settings()
    ma_short = _moving_average(base, settings["trend_ma_short"]).reindex(grid.index)
    ma_long = _moving_average(base, settings["trend_ma_long"]).reindex(grid.index)

    line = bands["line"].to_numpy()
    plus1 = bands["+1"].to_numpy()
    minus1 = bands["-1"].to_numpy()
    plus2 = bands["+2"].to_numpy()
    minus2 = bands["-2"].to_numpy()
    close = grid.to_numpy()
    dates = grid.index
    rows = [
        {
            "date": d.strftime("%Y-%m-%d"),
            "close": _round(close[i], 4),
            "line": _round(line[i], 4),
            "plus1": _round(plus1[i], 4),
            "minus1": _round(minus1[i], 4),
            "plus2": _round(plus2[i], 4),
            "minus2": _round(minus2[i], 4),
            "ma_short": _round(ma_short.iloc[i], 4),
            "ma_long": _round(ma_long.iloc[i], 4),
        }
        for i, d in enumerate(dates)
    ]

    last_close = float(base.iloc[-1])
    return {
        "ticker": analysis.identity.ticker,
        "name": analysis.identity.name,
        "currency": analysis.identity.currency,
        "series": series,
        "regression_mode": regression,
        "window": {
            "start": display.index[0].strftime("%Y-%m-%d"),
            "end": display.index[-1].strftime("%Y-%m-%d"),
        },
        "points": rows,
        "regression": {
            "start": regression_result.start.isoformat(),
            "end": regression_result.end.isoformat(),
            "n_points": regression_result.n_points,
            "a": regression_result.a,
            "b": regression_result.b,
            "sigma": regression_result.sigma,
            "slope_pct": _round(regression_result.perf_annual * 100, 2),
            "line_now": _round(regression_result.fitted_now, 4),
            "z": _round(reg.distance_sigma(regression_result, last_close), 3),
            "potential_5y_pct": _round(
                reg.annualized_potential(
                    regression_result, last_close, config.POTENTIAL_HORIZONS[0]
                )
                * 100,
                2,
            ),
            "potential_10y_pct": _round(
                reg.annualized_potential(
                    regression_result, last_close, config.POTENTIAL_HORIZONS[1]
                )
                * 100,
                2,
            ),
            "r2": _round(_r_squared(fit, regression_result), 4),
        },
        "last": {
            "date": base.index[-1].strftime("%Y-%m-%d"),
            "close": _round(last_close, 4),
        },
        "ma_windows": {
            "short": settings["trend_ma_short"],
            "long": settings["trend_ma_long"],
        },
    }
