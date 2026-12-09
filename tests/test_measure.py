"""Tests du moteur de mesure entre deux dates (#42) — purs, sans I/O.

Sans réseau ni base réelle : les prix sont fabriqués en mémoire. On couvre
variation, CAGR masqué sous un an, pire repli pic→creux, hausse de retour,
ancrage des bornes sur les séances et erreurs.
"""

from __future__ import annotations

import pandas as pd
import pytest

from obole.engine import measure as measure_engine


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
