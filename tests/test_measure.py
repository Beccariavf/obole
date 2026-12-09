"""Tests de la mesure entre deux dates (#42) — moteur pur et cas d'usage.

Sans réseau ni base réelle : les prix sont fabriqués en mémoire et le cache de
référence est neutralisé. Deux familles :

- **moteur** : variation, CAGR masqué sous un an, pire repli pic→creux, hausse
  de retour, ancrage des bornes sur les séances, erreurs ;
- **service** : choix de série, `end` par défaut, positions σ sur les cours
  bruts de la fenêtre de référence (y compris extrapolation), erreurs lisibles.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from obole.data import yahoo
from obole.engine import measure as measure_engine
from obole.engine import regression as reg
from obole.models import PriceSeries
from obole.services import analysis as analysis_service
from obole.services import measure as measure_service


def _series(values: list[float], start: str = "2020-01-01") -> pd.Series:
    """Série de cours sur des séances ouvrées, à partir de `values`."""
    index = pd.bdate_range(start, periods=len(values))
    return pd.Series(values, index=index, dtype=float)


class TestMeasureEngine:
    def test_serie_croissante_sans_repli(self):
        result = measure_engine.measure(_series([100.0, 110.0, 120.0]), "2020-01-01", "2020-01-03")
        assert result["change_pct"] == pytest.approx(20.0)
        assert result["max_drawdown_pct"] == 0.0
        assert result["recovery_needed_pct"] is None
        assert result["peak_date"] == result["start"]
        assert result["trough_date"] == result["start"]

    def test_en_v_repli_puis_retour(self):
        result = measure_engine.measure(
            _series([100.0, 75.0, 50.0, 75.0, 100.0]), "2020-01-01", "2020-01-07"
        )
        assert result["change_pct"] == 0.0
        assert result["max_drawdown_pct"] == pytest.approx(-50.0)
        assert result["recovery_needed_pct"] is None
        assert result["peak_date"] == "2020-01-01"
        assert result["trough_date"] == "2020-01-03"

    def test_chute_hausse_de_retour(self):
        result = measure_engine.measure(_series([100.0, 90.0, 80.0]), "2020-01-01", "2020-01-03")
        assert result["change_pct"] == pytest.approx(-20.0)
        assert result["recovery_needed_pct"] == pytest.approx(25.0)
        assert result["max_drawdown_pct"] == pytest.approx(-20.0)

    def test_cagr_masque_sous_un_an(self):
        six_months = pd.Series(
            [100.0, 105.0],
            index=pd.DatetimeIndex(["2020-01-01", "2020-07-01"]),
        )
        result = measure_engine.measure(six_months, "2020-01-01", "2020-07-01")
        assert result["cagr_pct"] is None
        assert result["years"] == pytest.approx(0.5, abs=0.01)

    def test_cagr_seuil_un_an(self):
        one_year = pd.Series([100.0, 105.0], index=pd.DatetimeIndex(["2020-01-01", "2021-01-01"]))
        assert measure_engine.measure(one_year, "2020-01-01", "2021-01-01")["cagr_pct"] is not None
        just_under = pd.Series([100.0, 105.0], index=pd.DatetimeIndex(["2020-01-01", "2020-12-31"]))
        assert measure_engine.measure(just_under, "2020-01-01", "2020-12-31")["cagr_pct"] is None

    def test_years_non_arrondi_a_zero(self):
        result = measure_engine.measure(_series([100.0, 101.0]), "2020-01-01", "2020-01-02")
        assert result["years"] == pytest.approx(1 / 365.25, abs=1e-4)
        assert result["years"] > 0

    def test_cagr_affiche_apres_un_an(self):
        two_years = pd.Series(
            [100.0, 121.0],
            index=pd.DatetimeIndex(["2020-01-01", "2022-01-03"]),
        )
        result = measure_engine.measure(two_years, "2020-01-01", "2022-01-03")
        assert result["cagr_pct"] == pytest.approx(10.0, rel=1e-2)

    def test_bornes_ancrees_sur_les_seances(self):
        result = measure_engine.measure(
            _series([100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0]),
            "2020-01-04",  # samedi -> séance du lundi 6
            "2020-01-12",  # dimanche -> séance du vendredi 10
        )
        assert result["start"] == "2020-01-06"
        assert result["end"] == "2020-01-10"

    def test_extremes_et_dates(self):
        result = measure_engine.measure(
            _series([100.0, 50.0, 120.0, 80.0]), "2020-01-01", "2020-01-06"
        )
        assert result["high"] == 120.0
        assert result["high_date"] == "2020-01-03"
        assert result["low"] == 50.0
        assert result["low_date"] == "2020-01-02"
        assert result["max_drawdown_pct"] == pytest.approx(-50.0)
        assert result["peak_date"] == "2020-01-01"
        assert result["trough_date"] == "2020-01-02"

    def test_start_apres_end_refuse(self):
        with pytest.raises(ValueError, match="précéder"):
            measure_engine.measure(_series([100.0, 101.0]), "2020-01-03", "2020-01-02")

    def test_intervalle_vide_refuse(self):
        with pytest.raises(ValueError, match="Moins de deux séances"):
            measure_engine.measure(_series([100.0, 101.0]), "2020-01-04", "2020-01-05")

    def test_serie_vide_refuse(self):
        empty = pd.Series(dtype=float)
        with pytest.raises(ValueError, match="Moins de deux séances"):
            measure_engine.measure(empty, "2020-01-01", "2020-01-10")


def _raw_series() -> pd.Series:
    """Cours bruts déterministes sur ~24 ans, avec une oscillation réelle."""
    index = pd.bdate_range("2002-01-01", "2026-01-01")
    years = np.array([(d - index[0]).days / 365.25 for d in index])
    values = 100.0 * np.exp(0.05 * years) * (1.0 + 0.15 * np.sin(2 * np.pi * years))
    return pd.Series(values, index=index)


def _expected_z(raw: pd.Series, regression, iso: str) -> float:
    """z attendu d'une borne sur la droite de référence (base brute)."""
    stamp = pd.Timestamp(iso)
    t = (stamp - pd.Timestamp(regression.start)).days / 365.25
    price = float(raw.loc[stamp])
    return (math.log(price) - (regression.a + regression.b * t)) / regression.sigma


def _prices() -> PriceSeries:
    raw = _raw_series()
    adjusted = raw**1.1  # croissance différente : distingue bien les deux séries
    return PriceSeries(raw=raw, adjusted=adjusted, fetched_at=date(2026, 1, 1))


@pytest.fixture
def prices(monkeypatch):
    """Prix en mémoire et aucune référence persistée (fenêtre par défaut 20 ans)."""
    data = _prices()
    monkeypatch.setattr(measure_service.yahoo, "fetch_prices", lambda ticker: data)
    monkeypatch.setattr(analysis_service.cache, "get_ticker_ref", lambda ticker: None)
    return data


class TestMeasureService:
    def test_end_par_defaut_derniere_seance(self, prices):
        result = measure_service.measure_between("RI.PA", "2020-01-02")
        assert result["requested"]["end"] is None
        assert result["end"] == prices.adjusted.index[-1].date().isoformat()
        assert result["ticker"] == "RI.PA"
        assert result["series"] == "adjusted"

    def test_series_brute_mesure_le_cours_brut(self, prices):
        result = measure_service.measure_between("RI.PA", "2020-01-02", "2021-01-04", series="raw")
        assert result["series"] == "raw"
        assert result["start_price"] == pytest.approx(round(float(prices.raw.loc["2020-01-02"]), 4))
        adjusted = measure_service.measure_between(
            "RI.PA", "2020-01-02", "2021-01-04", series="adjusted"
        )
        assert result["change_pct"] != adjusted["change_pct"]

    def test_positions_sigma_dans_la_fenetre(self, prices):
        window, _ref = analysis_service.reference_window("RI.PA", prices.raw)
        regression = reg.fit_log_regression(window)
        result = measure_service.measure_between("RI.PA", "2010-01-04", "2020-01-02")

        assert result["z_start"] == pytest.approx(
            _expected_z(prices.raw, regression, result["start"]), abs=0.01
        )
        assert result["z_end"] == pytest.approx(
            _expected_z(prices.raw, regression, result["end"]), abs=0.01
        )
        assert result["z_note"] is None

        # La base est bien le cours BRUT : un z calculé sur l'ajustée diffère.
        adjusted_z = _expected_z(prices.adjusted, regression, result["start"])
        assert abs(result["z_start"] - adjusted_z) > 0.01

    def test_series_a_fuseau_horaire(self, monkeypatch):
        # Les prix réels portent un fuseau (Europe/Paris) : l'ancrage au jour
        # près ne doit pas lever de comparaison naïf / tz-aware.
        data = _prices()
        raw = data.raw.copy()
        raw.index = raw.index.tz_localize("Europe/Paris")
        adjusted = data.adjusted.copy()
        adjusted.index = adjusted.index.tz_localize("Europe/Paris")
        tz_prices = PriceSeries(raw=raw, adjusted=adjusted, fetched_at=date(2026, 1, 1))
        monkeypatch.setattr(measure_service.yahoo, "fetch_prices", lambda ticker: tz_prices)
        monkeypatch.setattr(analysis_service.cache, "get_ticker_ref", lambda ticker: None)

        result = measure_service.measure_between("RI.PA", "2010-01-04", "2020-01-02")
        assert isinstance(result["z_start"], float)
        assert result["start"] == "2010-01-04"
        assert result["end"] == "2020-01-02"

    def test_position_sigma_extrapolee_avant_la_fenetre(self, prices):
        # Fenêtre par défaut : 20 ans avant 2026 -> début 2006, borne en 2002.
        window, _ref = analysis_service.reference_window("RI.PA", prices.raw)
        regression = reg.fit_log_regression(window)
        result = measure_service.measure_between("RI.PA", "2002-06-03", "2005-01-03")

        assert result["z_start"] == pytest.approx(
            _expected_z(prices.raw, regression, result["start"]), abs=0.01
        )
        assert result["z_note"] is not None
        assert "extrapol" in result["z_note"]

    def test_sigma_nul_laisse_les_positions_vides(self, monkeypatch):
        data = _prices()
        flat = pd.Series(100.0, index=data.raw.index)
        flat_prices = PriceSeries(raw=flat, adjusted=flat, fetched_at=date(2026, 1, 1))
        monkeypatch.setattr(measure_service.yahoo, "fetch_prices", lambda ticker: flat_prices)
        monkeypatch.setattr(analysis_service.cache, "get_ticker_ref", lambda ticker: None)

        result = measure_service.measure_between("RI.PA", "2010-01-04", "2020-01-02")
        assert result["z_start"] is None
        assert result["z_end"] is None
        assert "Écart-type" in result["z_note"]

    def test_date_mal_formee(self, prices):
        with pytest.raises(ValueError, match="invalide"):
            measure_service.measure_between("RI.PA", "2020-13-01")

    def test_date_de_fin_mal_formee(self, prices):
        with pytest.raises(ValueError, match="invalide"):
            measure_service.measure_between("RI.PA", "2020-01-02", "pas une date")

    def test_série_inconnue(self, prices):
        with pytest.raises(ValueError, match="Série inconnue"):
            measure_service.measure_between("RI.PA", "2020-01-02", series="total")

    def test_start_apres_end(self, prices):
        with pytest.raises(ValueError, match="précéder"):
            measure_service.measure_between("RI.PA", "2020-01-03", "2020-01-02")

    def test_intervalle_vide(self, prices):
        with pytest.raises(ValueError, match="Moins de deux séances"):
            measure_service.measure_between("RI.PA", "2020-01-04", "2020-01-05")

    def test_start_apres_le_dernier_cours(self, prices):
        with pytest.raises(ValueError, match="postérieure au dernier cours"):
            measure_service.measure_between("RI.PA", "2030-01-01")

    def test_ticker_introuvable(self, monkeypatch):
        def _raise(ticker: str):
            raise yahoo.TickerNotFound(ticker)

        monkeypatch.setattr(measure_service.yahoo, "fetch_prices", _raise)
        with pytest.raises(yahoo.TickerNotFound):
            measure_service.measure_between("NOPE", "2020-01-02")


class TestEnginePurity:
    def test_no_io_imports(self):
        import inspect

        src = inspect.getsource(measure_engine)
        assert "from obole.data" not in src
        assert "from obole.services" not in src
        assert "import obole.data" not in src
