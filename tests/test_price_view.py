"""Tests du cas d'usage « cours et droite compacts » (#39) — sans réseau.

Les séries sont synthétiques (`exp(a + b·t)` bruitée) et `analyze_ticker` est
monkeypatché : aucun appel yfinance, aucune lecture de la base réelle.
"""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from obole import config
from obole.engine import regression as reg
from obole.engine import summary as summary_mod
from obole.models import CompanyKind, PriceSeries
from obole.services import price_view
from obole.services.price_view import price_chart


def _synthetic_prices(years: int = 35, seed: int = 7, b: float = 0.05) -> PriceSeries:
    """Série de `years` années de bourse : exp(a + b·t) + bruit multiplicatif."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("1990-01-02", periods=years * 252)
    t = np.array([(d - idx[0]).days / 365.25 for d in idx])
    raw = pd.Series(np.exp(math.log(20.0) + b * t + rng.normal(0, 0.02, len(idx))), index=idx)
    return PriceSeries(raw=raw, adjusted=raw * 1.03, fetched_at=idx[-1].date())


def _fake_analyze(
    prices: PriceSeries, ticker: str = "FAKE", kind: CompanyKind = CompanyKind.INDUSTRIAL
):
    identity = SimpleNamespace(ticker=ticker, name="Fake Corp", currency="EUR", kind=kind)
    return SimpleNamespace(identity=identity), prices


@pytest.fixture
def no_db(monkeypatch):
    """Isole les réglages et la référence sans ouvrir la base réelle."""
    monkeypatch.setattr(
        price_view.cache,
        "get_settings",
        lambda: {
            "trend_ma_short": config.TREND_MA_SHORT,
            "trend_ma_long": config.TREND_MA_LONG,
        },
    )
    monkeypatch.setattr(price_view.cache, "get_ticker_ref", lambda _ticker: None)


@pytest.fixture
def prices():
    return _synthetic_prices()


@pytest.fixture
def analyzed(monkeypatch, prices, no_db):
    monkeypatch.setattr(
        price_view.analysis_service,
        "analyze_ticker",
        lambda ticker: _fake_analyze(prices, ticker.upper()),
    )
    return prices


class TestRegression:
    def test_valeurs_identiques_au_moteur(self, analyzed):
        out = price_chart("FAKE", years=10, points=60)

        expected = reg.fit_log_regression(summary_mod.regression_window(analyzed.raw, 10))
        got = out["regression"]
        assert got["a"] == pytest.approx(expected.a)
        assert got["b"] == pytest.approx(expected.b)
        assert got["sigma"] == pytest.approx(expected.sigma)
        assert got["start"] == expected.start.isoformat()
        assert got["end"] == expected.end.isoformat()
        assert got["n_points"] == expected.n_points
        assert got["line_now"] == pytest.approx(round(expected.fitted_now, 4))
        assert got["slope_pct"] == pytest.approx(round(expected.perf_annual * 100, 2))

    def test_z_et_potentiels_viennent_du_moteur(self, analyzed):
        out = price_chart("FAKE", years=10)
        expected = reg.fit_log_regression(summary_mod.regression_window(analyzed.raw, 10))
        last = float(analyzed.raw.iloc[-1])

        assert out["regression"]["z"] == pytest.approx(reg.distance_sigma(expected, last), abs=1e-3)
        assert out["regression"]["potential_5y_pct"] == pytest.approx(
            round(reg.annualized_potential(expected, last, config.POTENTIAL_HORIZONS[0]) * 100, 2)
        )
        assert out["regression"]["potential_10y_pct"] == pytest.approx(
            round(reg.annualized_potential(expected, last, config.POTENTIAL_HORIZONS[1]) * 100, 2)
        )
        assert 0.0 <= out["regression"]["r2"] <= 1.0

    def test_bandes_centrees_sur_la_droite(self, analyzed):
        out = price_chart("FAKE", points=40)
        for point in out["points"]:
            assert point["minus1"] < point["line"] < point["plus1"]
            assert point["minus2"] < point["minus1"]
            assert point["plus1"] < point["plus2"]

    def test_r2_independant(self, analyzed):
        """R² recalculé hors du service (même axe temps, moindres carrés)."""
        out = price_chart("FAKE", years=10)
        fit = summary_mod.regression_window(analyzed.raw, 10)
        t0 = fit.index[0]
        t = np.array([(d - t0).days / 365.25 for d in fit.index])
        y = np.log(fit.to_numpy())
        fitted = np.polyval(np.polyfit(t, y, 1), t)
        expected = 1 - np.sum((y - fitted) ** 2) / np.sum((y - y.mean()) ** 2)
        assert out["regression"]["r2"] == pytest.approx(round(float(expected), 4))


class TestPoints:
    def test_borne_et_dernier_cours(self, analyzed):
        out = price_chart("FAKE", years=10, points=60)

        assert len(out["points"]) == 60
        assert out["points"][-1]["date"] == analyzed.raw.index[-1].strftime("%Y-%m-%d")
        assert out["points"][-1]["close"] == pytest.approx(round(float(analyzed.raw.iloc[-1]), 4))
        assert out["last"]["date"] == out["points"][-1]["date"]
        assert out["last"]["close"] == pytest.approx(round(float(analyzed.raw.iloc[-1]), 4))

    def test_borne_respectee_meme_sur_fenetre_courte(self, analyzed):
        """`points` est le nombre RENDU (pas seulement une borne supérieure)."""
        out = price_chart("FAKE", years=1, points=250)
        assert len(out["points"]) == 250
        assert out["points"][-1]["date"] == analyzed.raw.index[-1].strftime("%Y-%m-%d")

    def test_nombre_minimal_de_points(self, analyzed):
        assert len(price_chart("FAKE", points=config.MCP_CHART_MIN_POINTS)["points"]) == (
            config.MCP_CHART_MIN_POINTS
        )

    def test_journal_dates_croissantes(self, analyzed):
        dates = [p["date"] for p in price_chart("FAKE", points=60)["points"]]
        assert dates == sorted(dates)
        assert len(set(dates)) == len(dates)

    def test_moyennes_mobiles_calculees_sur_serie_pleine(self, analyzed):
        """Invariant CLAUDE.md : MM sur la pleine résolution, puis rééchantillonnées.

        Au premier point affiché (10 ans en arrière), la MM longue existe déjà
        parce qu'elle est calculée sur l'historique complet. Un calcul sur la
        série décimée laisserait des `None` sur les premières valeurs.
        """
        out = price_chart("FAKE", years=10, points=60)
        first = out["points"][0]
        assert first["ma_long"] is not None
        assert first["ma_short"] is not None

        mid = out["points"][len(out["points"]) // 2]
        date = pd.Timestamp(mid["date"])
        expected = analyzed.raw.rolling(config.TREND_MA_LONG).mean().loc[date]
        assert mid["ma_long"] == pytest.approx(round(float(expected), 4))


class TestFenetres:
    def test_trois_modes_donnent_des_debuts_differents(self, analyzed):
        window = price_chart("FAKE", years=10, regression="window")["regression"]
        reference = price_chart("FAKE", years=10, regression="reference")["regression"]
        full = price_chart("FAKE", years=10, regression="full")["regression"]

        assert window["start"] > reference["start"] > full["start"]
        assert full["start"] == analyzed.raw.index[0].strftime("%Y-%m-%d")

    def test_reference_persistee_est_utilisee(self, analyzed, monkeypatch):
        start = analyzed.raw.index[-1] - pd.DateOffset(years=15)
        monkeypatch.setattr(
            price_view.cache,
            "get_ticker_ref",
            lambda _ticker: start.strftime("%Y-%m-%d"),
        )

        out = price_chart("FAKE", regression="reference")
        expected_start = analyzed.raw.index[analyzed.raw.index >= start][0]
        assert out["regression"]["start"] == expected_start.strftime("%Y-%m-%d")

    def test_years_none_prend_tout_l_historique(self, analyzed):
        out = price_chart("FAKE", years=None, regression="full")
        assert out["window"]["start"] == analyzed.raw.index[0].strftime("%Y-%m-%d")

    def test_serie_ajustee(self, analyzed, monkeypatch):
        """L'ajustée ne doit pas être le brut sous un facteur constant.

        Dividendes réinvestis = facteur qui CROÎT avec le temps : une droite
        ajustée sur le brut par erreur donnerait le même `b`, donc ce test le
        distingue.
        """
        factor = 1.0 + 0.004 * np.arange(len(analyzed.raw))
        adjusted = analyzed.raw * factor
        custom = PriceSeries(raw=analyzed.raw, adjusted=adjusted, fetched_at=analyzed.fetched_at)
        monkeypatch.setattr(
            price_view.analysis_service,
            "analyze_ticker",
            lambda ticker: _fake_analyze(custom, ticker.upper()),
        )

        out = price_chart("FAKE", series="adjusted")
        raw = price_chart("FAKE", series="raw")
        assert out["series"] == "adjusted"
        assert out["last"]["close"] == pytest.approx(round(float(adjusted.iloc[-1]), 4))
        assert out["regression"]["b"] != pytest.approx(raw["regression"]["b"])

    def test_reference_financiere_utilise_30_ans(self, analyzed, prices, monkeypatch):
        """Sans référence persistée, une financière suit la fenêtre 30 ans."""
        identity = SimpleNamespace(
            ticker="FAKE",
            name="Fake Bank",
            currency="EUR",
            kind=CompanyKind.FINANCIAL,
        )
        monkeypatch.setattr(
            price_view.analysis_service,
            "analyze_ticker",
            lambda ticker: (SimpleNamespace(identity=identity), prices),
        )

        out = price_chart("FAKE", regression="reference")
        expected = summary_mod.regression_window(prices.raw, config.REGRESSION_YEARS_FINANCIAL)
        assert out["regression"]["start"] == expected.index[0].strftime("%Y-%m-%d")


class TestParametres:
    @pytest.mark.parametrize("points", [0, 9, 251, "60", 60.0, True])
    def test_points_hors_bornes(self, points):
        with pytest.raises(ValueError, match="points"):
            price_chart("FAKE", points=points)

    @pytest.mark.parametrize("series", ["close", "RAW", ""])
    def test_series_inconnue(self, series):
        with pytest.raises(ValueError, match="series"):
            price_chart("FAKE", series=series)

    @pytest.mark.parametrize("regression", ["sync", "WINDOW", ""])
    def test_regression_inconnue(self, regression):
        with pytest.raises(ValueError, match="regression"):
            price_chart("FAKE", regression=regression)

    @pytest.mark.parametrize("years", [0, -1, float("nan")])
    def test_years_invalide(self, years):
        with pytest.raises(ValueError, match="years"):
            price_chart("FAKE", years=years)

    def test_ticker_vide(self):
        with pytest.raises(ValueError, match="Ticker requis"):
            price_chart("   ")


class TestCasLimites:
    def test_serie_plate_z_et_r2_none(self, monkeypatch, no_db):
        """Une série constante ne produit ni z « spectaculaire » ni R² négatif."""
        idx = pd.bdate_range("1990-01-02", periods=35 * 252)
        raw = pd.Series(100.0, index=idx)
        prices = PriceSeries(raw=raw, adjusted=raw, fetched_at=idx[-1].date())
        monkeypatch.setattr(
            price_view.analysis_service,
            "analyze_ticker",
            lambda ticker: _fake_analyze(prices, ticker.upper()),
        )

        out = price_chart("FAKE", years=10)
        assert out["regression"]["z"] is None
        assert out["regression"]["r2"] is None


class TestSerialisation:
    def test_payload_json_serialisable(self, analyzed):
        out = price_chart("FAKE", points=60)
        encoded = json.dumps(out)
        assert len(encoded) < 20_000
        assert out["ma_windows"] == {
            "short": config.TREND_MA_SHORT,
            "long": config.TREND_MA_LONG,
        }
