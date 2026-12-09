"""Tests des fenêtres de régression (#40) — engine pur + service, sans réseau."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from obole import config
from obole.data import cache
from obole.engine import regression as reg
from obole.engine.summary import regression_window
from obole.models import CompanyKind, PriceSeries
from obole.services import analysis as analysis_service
from obole.services import regression_windows as service
from obole.services import watchlist as watchlist_service


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")


# --- Engine : r_squared ------------------------------------------------------


def _log_series(b_annual: float, sigma_log: float, years: int = 20, seed: int = 0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2000-01-03", periods=years * 252, freq="B")
    t = np.array([(d - idx[0]).days / 365.25 for d in idx])
    noise = rng.normal(0, sigma_log, len(idx))
    return pd.Series(np.exp(math.log(20.0) + math.log(1 + b_annual) * t + noise), index=idx)


class TestRSquared:
    def test_exponentielle_pure_vaut_un(self):
        s = _log_series(b_annual=0.05, sigma_log=0.0, years=10)
        assert reg.r_squared(s, reg.fit_log_regression(s)) == pytest.approx(1.0, abs=1e-9)

    def test_bruit_blanc_autour_d_une_constante_proche_de_zero(self):
        rng = np.random.default_rng(1)
        idx = pd.date_range("2000-01-03", periods=1500, freq="B")
        s = pd.Series(100.0 * np.exp(rng.normal(0, 0.02, len(idx))), index=idx)
        assert abs(reg.r_squared(s, reg.fit_log_regression(s))) < 0.02

    def test_coincide_avec_le_carre_de_la_correlation(self):
        s = _log_series(b_annual=0.08, sigma_log=0.25, years=15, seed=3)
        r = reg.fit_log_regression(s)
        t = np.array([(d - s.index[0]).days / 365.25 for d in s.index])
        attendu = float(np.corrcoef(t, np.log(s.to_numpy()))[0, 1] ** 2)
        assert reg.r_squared(s, r) == pytest.approx(attendu, abs=1e-10)

    def test_serie_constante_vaut_zero(self):
        idx = pd.date_range("2000-01-03", periods=31, freq="B")
        s = pd.Series(np.full(len(idx), 42.0), index=idx)
        assert reg.r_squared(s, reg.fit_log_regression(s)) == 0.0

    def test_serie_vide_ou_un_point_vaut_zero(self):
        r = reg.fit_log_regression(_log_series(0.05, 0.1, years=2))
        assert reg.r_squared(pd.Series(dtype=float), r) == 0.0
        one = pd.Series([10.0], index=pd.date_range("2020-01-01", periods=1))
        assert reg.r_squared(one, r) == 0.0


# --- Service : table des fenêtres --------------------------------------------


def _prices(years: float = 25.0, seed: int = 7, n: int | None = None) -> PriceSeries:
    """Série synthétique de `years` années ouvrées (ou `n` points), dérive + bruit."""
    rng = np.random.default_rng(seed)
    n = n if n is not None else int(years * 252)
    idx = pd.date_range("1999-01-04", periods=n, freq="B")
    t = np.array([(d - idx[0]).days / 365.25 for d in idx])
    raw = pd.Series(25.0 * np.exp(0.06 * t + np.cumsum(rng.normal(0, 0.01, n))), index=idx)
    return PriceSeries(raw=raw, adjusted=raw * 1.02, fetched_at=idx[-1].date())


def _patch_analyze(
    monkeypatch, prices: PriceSeries, kind: CompanyKind = CompanyKind.INDUSTRIAL
) -> None:
    """`analyze_ticker` monkeypatché : le service ne fait aucun réseau."""

    def fake(ticker: str):
        ident = SimpleNamespace(ticker=ticker.upper(), kind=kind)
        return SimpleNamespace(identity=ident), prices

    monkeypatch.setattr(analysis_service, "analyze_ticker", fake)


def _clean(series: pd.Series) -> pd.Series:
    s = series.dropna()
    return s[s > 0]


class TestRegressionWindows:
    def test_six_lignes_dans_l_ordre(self, monkeypatch, isolated_db):
        prices = _prices()
        _patch_analyze(monkeypatch, prices)

        out = service.regression_windows("fake")

        assert out["ticker"] == "FAKE"
        assert out["series"] == "raw"
        assert [row["label"] for row in out["windows"]] == [
            "Réf.",
            "1A",
            "5A",
            "10A",
            "20A",
            "MAX",
        ]
        assert [row["years"] for row in out["windows"]] == [None, 1, 5, 10, 20, 0]

    def test_max_start_est_le_premier_point(self, monkeypatch, isolated_db):
        prices = _prices()
        _patch_analyze(monkeypatch, prices)

        out = service.regression_windows("fake")
        max_row = out["windows"][-1]

        assert max_row["start"] == prices.raw.index[0].date().isoformat()
        assert max_row["n_points"] == len(prices.raw)

    def test_fenetre_un_an_commence_apres_le_cutoff(self, monkeypatch, isolated_db):
        prices = _prices()
        _patch_analyze(monkeypatch, prices)

        out = service.regression_windows("fake")
        one_year = out["windows"][1]
        cutoff = prices.raw.index[-1] - pd.DateOffset(years=1)

        assert pd.Timestamp(one_year["start"]) >= cutoff

    def test_z_coincide_avec_la_regression_de_chaque_fenetre(self, monkeypatch, isolated_db):
        prices = _prices()
        _patch_analyze(monkeypatch, prices)

        out = service.regression_windows("fake")

        for row in out["windows"]:
            if row.get("error"):
                continue
            if row["years"] is None:
                window, _ = analysis_service.reference_window("FAKE", prices.raw)
            elif row["years"] == 0:
                window = prices.raw
            else:
                window = regression_window(prices.raw, row["years"])
            window = _clean(window)
            attendu = reg.distance_sigma(reg.fit_log_regression(window), float(window.iloc[-1]))
            assert row["z"] == pytest.approx(attendu, abs=1e-4)
            assert row["sigma_pct"] == pytest.approx(
                (math.exp(reg.fit_log_regression(window).sigma) - 1) * 100, abs=1e-4
            )

    def test_reference_par_defaut_puis_watchlist(self, monkeypatch, isolated_db):
        prices = _prices()
        _patch_analyze(monkeypatch, prices)

        par_defaut = service.regression_windows("fake")["windows"][0]
        assert par_defaut["ref_source"] == "default"
        assert par_defaut["years"] is None

        cache.set_ticker_ref("FAKE", "2010-01-04")
        suivi = service.regression_windows("fake")["windows"][0]

        assert suivi["ref_source"] == "watchlist"
        assert suivi["start"] >= "2010-01-04"
        # Parité avec la fenêtre de confiance de la watchlist (même droit).
        stats = watchlist_service.ref_stats(prices.raw, "2010-01-04")
        assert suivi["z"] == pytest.approx(stats["z"], abs=1e-4)

    def test_reference_par_defaut_financiere_sur_trente_ans(self, monkeypatch, isolated_db):
        # Même règle que la table du front (`_mkwReferenceStart`) et que
        # `price_view` (#39) : sans référence persistée, 30 ans pour une financière.
        prices = _prices(years=35)
        _patch_analyze(monkeypatch, prices, kind=CompanyKind.FINANCIAL)

        ref = service.regression_windows("fake")["windows"][0]
        attendu = regression_window(_clean(prices.raw), config.REGRESSION_YEARS_FINANCIAL)

        assert ref["ref_source"] == "default"
        assert ref["start"] == attendu.index[0].date().isoformat()
        assert ref["n_points"] == len(attendu)

    def test_serie_de_trois_ans_les_fenetres_longues_prennent_tout(self, monkeypatch, isolated_db):
        prices = _prices(years=3)
        _patch_analyze(monkeypatch, prices)

        rows = {row["label"]: row for row in service.regression_windows("fake")["windows"]}

        assert rows["10A"]["start"] == rows["MAX"]["start"]
        assert rows["20A"]["start"] == rows["MAX"]["start"]
        assert rows["10A"]["n_points"] == rows["MAX"]["n_points"]

    def test_serie_sous_le_minimum_lignes_en_erreur(self, monkeypatch, isolated_db):
        prices = _prices(n=config.REGRESSION_MIN_POINTS - 1)
        _patch_analyze(monkeypatch, prices)

        rows = service.regression_windows("fake")["windows"]

        assert len(rows) == 6
        for row in rows:
            assert row["error"] == "historique insuffisant"
            assert row["z"] is None
            assert row["sigma_pct"] is None
            assert row["r2"] is None

    def test_serie_au_minimum_exact_reste_calculee(self, monkeypatch, isolated_db):
        prices = _prices(n=config.REGRESSION_MIN_POINTS)
        _patch_analyze(monkeypatch, prices)

        rows = service.regression_windows("fake")["windows"]

        assert all(row.get("error") is None for row in rows)

    def test_moyennes_mobiles_et_dernier_cours(self, monkeypatch, isolated_db):
        prices = _prices()
        _patch_analyze(monkeypatch, prices)

        out = service.regression_windows("fake")
        settings = cache.get_settings()

        assert out["ma_windows"] == {
            "short": settings["trend_ma_short"],
            "long": settings["trend_ma_long"],
        }
        assert out["ma_short"] == pytest.approx(
            float(prices.raw.rolling(settings["trend_ma_short"]).mean().iloc[-1])
        )
        assert out["ma_long"] == pytest.approx(
            float(prices.raw.rolling(settings["trend_ma_long"]).mean().iloc[-1])
        )
        assert out["last"]["date"] == prices.raw.index[-1].date().isoformat()
        assert out["last"]["close"] == pytest.approx(float(prices.raw.iloc[-1]))

    def test_serie_ajustee(self, monkeypatch, isolated_db):
        prices = _prices()
        _patch_analyze(monkeypatch, prices)

        out = service.regression_windows("fake", "adjusted")

        assert out["series"] == "adjusted"
        assert out["last"]["close"] == pytest.approx(float(prices.adjusted.iloc[-1]))

    def test_serie_plate_laisse_z_indefini(self, monkeypatch, isolated_db):
        """Série parfaitement plate : σ = 0, z vaut None au lieu de diviser par zéro."""
        base = _prices(n=60)
        flat = pd.Series(42.0, index=base.raw.index)
        prices = PriceSeries(raw=flat, adjusted=flat, fetched_at=base.fetched_at)
        _patch_analyze(monkeypatch, prices)

        rows = service.regression_windows("fake")["windows"]

        assert all(row.get("error") is None for row in rows)
        assert all(row["z"] is None for row in rows)

    def test_serie_inconnue_rejetee(self, monkeypatch, isolated_db):
        _patch_analyze(monkeypatch, _prices())
        with pytest.raises(ValueError, match="series invalide"):
            service.regression_windows("fake", "adj")
