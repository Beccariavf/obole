"""Tests du bloc « fiche résumée » (#41) — sans réseau, analyses synthétiques.

Ce que la fiche résumée gagne sans le graphe : la position historique des
multiples (`market`), l'instantané de risque (`risk_now`) et les droites
complètes (`regression.raw` / `regression.adjusted`). S'y ajoutent les
garde-fous : `chart` reste strictement identique en `full`, aucune clé
historique ne disparaît, et les saisies manuelles brutes ne sortent plus en
`summary`.

Aucune donnée ne vient du réseau : les attendus sont calculés sur des séries
construites pour le test, ou obtenus en confrontant les deux vues d'une même
analyse (`summary` ↔ `full`).
"""

from __future__ import annotations

import datetime as dt
import math
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from tests.test_analysis import _fake_identity, _make_prices

from obole import config
from obole.models import CompanyKind, Fundamentals, PriceSeries
from obole.services import serialize


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Cache isolé : `_has_thesis` / `manual_entries` ne lisent jamais la vraie base."""
    monkeypatch.setattr(config, "CACHE_DB", str(tmp_path / "cache.sqlite"))


def _monthly(values: list[float], start: str) -> pd.Series:
    """Série mensuelle dont les points sont posés dans l'ordre de `values`."""
    idx = pd.date_range(start, periods=len(values), freq="ME")
    return pd.Series(values, index=idx, dtype=float)


def _market_series(prices: PriceSeries) -> pd.Series:
    """Série pleine résolution alignée sur les cours, croissante et sans trou."""
    n = len(prices.raw)
    return pd.Series(np.linspace(5.0, 15.0, n), index=prices.raw.index)


def _fundamentals(prices: PriceSeries) -> Fundamentals:
    """Comptes synthétiques : trois multiples + les deux rendements continus."""
    cols = [pd.Timestamp(y, 12, 31) for y in (2020, 2021, 2022)]
    table = pd.DataFrame([[1.0, 2.0, 3.0]], index=["Chiffre d'affaires"], columns=cols)
    return Fundamentals(
        table=table,
        kind=CompanyKind.INDUSTRIAL,
        available_years=3,
        fetched_at=dt.date(2024, 1, 1),
        valuation_series={
            "p_fcf": _market_series(prices),
            "p_s": _market_series(prices) / 10.0,
            "p_b": _market_series(prices) / 5.0,
            # Hors bloc `market` (seuls p_fcf/p_s/p_b y entrent) mais présents au
            # graphe : ce sont les clés témoins de la non-régression de `chart`.
            "per": _market_series(prices) * 2.0,
            "fcf_ps": _market_series(prices) / 4.0,
            "sales_ps": _market_series(prices) / 3.0,
            "book_ps": _market_series(prices) / 6.0,
        },
        dividend_yield=_market_series(prices) / 20.0,
        shareholder_yield=_market_series(prices) / 15.0,
        manual_years=[2020],
        esef_years=[2020, 2024],
        dividend={"yield_pct": 2.0, "payout_pct": 50.0},
    )


@pytest.fixture
def analysis_courante():
    """Analyse synthétique complète (prix + comptes), montée hors réseau."""
    from obole.services.analysis import analyze

    prices = _make_prices()
    with (
        patch("obole.services.analysis.yahoo.fetch_identity", side_effect=_fake_identity),
        patch("obole.services.analysis.yahoo.fetch_fundamentals", return_value=None),
    ):
        analysis = analyze("FAKE", prices)
    analysis.fundamentals = _fundamentals(prices)
    return analysis, prices


def _benchmark(seed: int = 7) -> PriceSeries:
    return _make_prices(seed=seed)


# --- `market` : statistiques factuelles sur la série pleine résolution ---------


class TestMarketStats:
    def test_percentile_et_statistiques_sur_fenetre_de_dix_ans(self):
        """Fenêtre = 10 ans de DATES ; les points plus anciens sont écartés."""
        old = _monthly([1000.0, 2000.0], start="2010-01-31")
        recent = _monthly([5.0, 4.0, 3.0, 6.0, 2.0, 3.0], start="2023-01-31")
        series = pd.concat([old, recent])

        stats = serialize._market_stats(series, 10)

        # now = 3 -> 3 valeurs ≤ 3 sur 6 (3, 2 et 3) -> 50 %.
        assert stats == {
            "now": 3.0,
            "median_10y": 3.5,
            "min_10y": 2.0,
            "max_10y": 6.0,
            "percentile_10y": 50.0,
            "as_of": "2023-06-30",
        }

    def test_nan_et_inf_ignores(self):
        """Les valeurs non finies ne comptent ni dans `now` ni dans le centile."""
        series = _monthly([1.0, 2.0, np.nan, 3.0, np.inf], start="2023-01-31")

        stats = serialize._market_stats(series, 10)

        assert stats is not None
        assert stats["now"] == 3.0  # dernière valeur EXPLOITABLE
        assert stats["max_10y"] == 3.0  # l'infini est écarté
        assert stats["as_of"] == "2023-04-30"
        assert stats["percentile_10y"] == 100.0

    def test_serie_vide_ou_non_finie_rend_none(self):
        assert serialize._market_stats(pd.Series([], dtype=float), 10) is None
        assert serialize._market_stats(pd.Series([np.nan, np.inf]), 10) is None


class TestMarketPayload:
    def test_multiples_et_rendements_present(self, analysis_courante):
        analysis, prices = analysis_courante

        market = serialize.analysis_to_dict(analysis, prices)["market"]

        assert set(market) == {"p_fcf", "p_s", "p_b", "div_yield", "sh_yield"}
        assert market["p_fcf"]["percentile_10y"] is not None
        assert market["div_yield"]["now"] == pytest.approx(
            _market_series(prices).iloc[-1] / 20.0, abs=1e-4
        )

    def test_serie_absente_pas_de_cle(self, analysis_courante):
        """Un multiple absent laisse sa clé absente, jamais une valeur inventée."""
        analysis, prices = analysis_courante
        assert analysis.fundamentals is not None
        analysis.fundamentals.valuation_series = {"p_fcf": _market_series(prices)}
        analysis.fundamentals.dividend_yield = None
        analysis.fundamentals.shareholder_yield = None

        market = serialize.analysis_to_dict(analysis, prices)["market"]

        assert set(market) == {"p_fcf"}

    def test_calcule_sur_la_pleine_resolution_pas_sur_le_graphe(self, analysis_courante):
        """Un pic présent sur un point que la décimation écarte reste mesuré."""
        analysis, prices = analysis_courante
        assert analysis.fundamentals is not None
        serie = _market_series(prices)
        # `_downsample` garde les positions paires : on pose le pic juste à côté.
        assert len(serie) > 1200
        serie.iloc[-3] = 999.0
        assert len(serialize._downsample(serie)) < len(serie)
        analysis.fundamentals.valuation_series = {"p_fcf": serie}

        market = serialize.analysis_to_dict(analysis, prices)["market"]

        assert market["p_fcf"]["max_10y"] == 999.0

    def test_market_present_dans_les_deux_vues(self, analysis_courante):
        analysis, prices = analysis_courante

        full = serialize.analysis_to_dict(analysis, prices, include_chart=True)
        summary = serialize.analysis_to_dict(analysis, prices, include_chart=False)

        assert full["market"] == summary["market"]
        assert full["market"]  # non vide : les séries synthétiques existent

    def test_sans_comptes_market_vide(self, analysis_courante):
        analysis, prices = analysis_courante
        analysis.fundamentals = None

        assert serialize.analysis_to_dict(analysis, prices)["market"] == {}


# --- `risk_now` : même instantané que `chart.risk.now` ------------------------


class TestRiskNow:
    def test_summary_egal_full(self, analysis_courante):
        analysis, prices = analysis_courante
        benchmark = _benchmark()

        full = serialize.analysis_to_dict(analysis, prices, benchmark=benchmark)
        summary = serialize.analysis_to_dict(
            analysis, prices, include_chart=False, benchmark=benchmark
        )

        assert summary["risk_now"] == full["chart"]["risk"]["now"]
        assert set(summary["risk_now"]) == {
            "drawdown_pct",
            "peak_date",
            "vol_pct",
            "vol_percentile",
            "bench_vol_pct",
            "mom_12_1_pct",
            "bench_mom_12_1_pct",
        }

    def test_benchmark_indisponible_champs_none(self, analysis_courante):
        analysis, prices = analysis_courante

        payload = serialize.analysis_to_dict(analysis, prices, include_chart=False)

        assert payload["risk_now"]["bench_vol_pct"] is None
        assert payload["risk_now"]["bench_mom_12_1_pct"] is None
        assert payload["risk_now"]["drawdown_pct"] is not None

    def test_benchmark_fourni_alimente_les_champs(self, analysis_courante):
        analysis, prices = analysis_courante

        payload = serialize.analysis_to_dict(analysis, prices, benchmark=_benchmark())

        assert payload["risk_now"]["bench_vol_pct"] is not None
        assert payload["risk_now"]["bench_mom_12_1_pct"] is not None


# --- `regression` enrichi -----------------------------------------------------


class TestRegressionEnrichie:
    def test_raw_et_adjusted_portent_la_droite(self, analysis_courante):
        analysis, prices = analysis_courante

        reg = serialize.analysis_to_dict(analysis, prices)["regression"]

        assert set(reg) >= {"perf_annual_raw", "start", "end", "n_points", "raw", "adjusted"}
        assert set(reg["raw"]) == {
            "a",
            "b",
            "sigma",
            "start",
            "end",
            "n_points",
            "line_now",
            "plus1",
            "minus1",
            "plus2",
            "minus2",
            "slope_pct",
        }
        raw = reg["raw"]
        assert raw["line_now"] == analysis.regression_raw.fitted_now
        assert raw["plus1"] == pytest.approx(raw["line_now"] * math.exp(raw["sigma"]))
        assert raw["minus1"] == pytest.approx(raw["line_now"] * math.exp(-raw["sigma"]))
        assert raw["plus2"] == pytest.approx(raw["line_now"] * math.exp(2 * raw["sigma"]))
        assert raw["minus2"] == pytest.approx(raw["line_now"] * math.exp(-2 * raw["sigma"]))
        assert raw["slope_pct"] == reg["perf_annual_raw"]

    def test_adjusted_porte_la_performance(self, analysis_courante):
        """`adjusted` vient bien de la droite des dividendes réinvestis."""
        analysis, prices = analysis_courante

        reg = serialize.analysis_to_dict(analysis, prices)["regression"]

        assert reg["adjusted"]["line_now"] == analysis.regression_adj.fitted_now
        assert reg["adjusted"]["b"] == analysis.regression_adj.b


# --- Non-régression des clés et allègement du résumé -------------------------


# Clés observées AVANT l'ajout de #41 (`analysis_to_dict(..., include_chart=True)`
# sur une analyse synthétique avec comptes). Toute disparition est une régression
# de contrat : elle casserait la route `/api/stock` et le front, qui les lit.
_CLES_AVANT = {
    "top": {
        "chart",
        "events",
        "fundamentals",
        "has_thesis",
        "identity",
        "indicators",
        "kind_payload",
        "profile",
        "regression",
        "summary",
        "warnings",
    },
    "chart": {
        "book_ps",
        "dates",
        "div_yield",
        "fcf_ps",
        "ma_long_adj",
        "ma_long_raw",
        "ma_short_adj",
        "ma_short_raw",
        "p_b",
        "p_fcf",
        "p_s",
        "per",
        "price_adj",
        "price_raw",
        "risk",
        "sales_ps",
        "sh_yield",
    },
    "risk": {"drawdown_pct", "now", "vol_pct", "vol_threshold_pct"},
    "risk_now": {
        "bench_mom_12_1_pct",
        "bench_vol_pct",
        "drawdown_pct",
        "mom_12_1_pct",
        "peak_date",
        "vol_pct",
        "vol_percentile",
    },
    "regression": {"end", "n_points", "perf_annual_raw", "start"},
    "fundamentals": {
        "available_years",
        "dividend",
        "dividend_series",
        "esef_years",
        "growth",
        "kind",
        "manual_entries",
        "manual_years",
        "metrics",
        "valuation",
        "valuation_calc",
        "years",
    },
    "indicators": {
        "distance_sigma",
        "ecart_type",
        "perf_passee",
        "potential_10y",
        "potential_5y",
        "quality",
        "trend",
    },
    "identity": {
        "avg_volume",
        "beta",
        "country",
        "currency",
        "industry",
        "isin",
        "kind",
        "last_price",
        "market_cap",
        "name",
        "sector",
        "ticker",
        "volume",
        "website",
        "week52_high",
        "week52_low",
    },
}


class TestNonRegressionDesCles:
    def test_full_conserve_toutes_les_cles_d_avant(self, analysis_courante):
        analysis, prices = analysis_courante

        payload = serialize.analysis_to_dict(analysis, prices, include_chart=True)

        assert _CLES_AVANT["top"] <= set(payload)
        assert _CLES_AVANT["chart"] <= set(payload["chart"])
        assert _CLES_AVANT["risk"] <= set(payload["chart"]["risk"])
        assert _CLES_AVANT["risk_now"] <= set(payload["risk_now"])
        assert _CLES_AVANT["regression"] <= set(payload["regression"])
        assert _CLES_AVANT["indicators"] <= set(payload["indicators"])
        assert _CLES_AVANT["identity"] <= set(payload["identity"])
        assert payload["fundamentals"] is not None
        assert _CLES_AVANT["fundamentals"] <= set(payload["fundamentals"])

    def test_chart_inchange_en_full(self, analysis_courante):
        """Le front ne voit rien changer : `chart` garde exactement ses clés."""
        analysis, prices = analysis_courante

        payload = serialize.analysis_to_dict(analysis, prices, include_chart=True)

        assert set(payload["chart"]) == _CLES_AVANT["chart"]
        assert set(payload["chart"]["risk"]) == _CLES_AVANT["risk"]

    def test_summary_ajoute_market_et_risk_now(self, analysis_courante):
        analysis, prices = analysis_courante

        payload = serialize.analysis_to_dict(analysis, prices, include_chart=False)

        assert "chart" not in payload
        assert "market" in payload
        assert "risk_now" in payload


class TestManualEntries:
    def test_omis_en_summary_garde_en_full(self, analysis_courante):
        analysis, prices = analysis_courante

        full = serialize.analysis_to_dict(analysis, prices, include_chart=True)
        summary = serialize.analysis_to_dict(analysis, prices, include_chart=False)

        assert full["fundamentals"] is not None
        assert summary["fundamentals"] is not None
        assert "manual_entries" in full["fundamentals"]
        assert "manual_entries" not in summary["fundamentals"]
        # `manual_years` et `esef_years` restent dans les deux vues.
        assert summary["fundamentals"]["manual_years"] == [2020]
        assert summary["fundamentals"]["esef_years"] == [2020, 2024]
        assert full["fundamentals"]["esef_years"] == [2020, 2024]
