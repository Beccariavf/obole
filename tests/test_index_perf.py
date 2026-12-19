"""Tests hors réseau de la performance comparée des indices (#53)."""

from __future__ import annotations

import time
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from obole import config
from obole.api.app import app
from obole.data import yahoo
from obole.engine import index_perf as ip
from obole.models import PriceSeries
from obole.services import indices as indices_service


def _series(start: str, periods: int, seed: int = 1, drift: float = 0.0002) -> pd.Series:
    idx = pd.date_range(start, periods=periods, freq="B")
    rng = np.random.default_rng(seed)
    vals = 100.0 * np.exp(np.cumsum(np.full(periods, drift) + rng.normal(0, 0.002, periods)))
    return pd.Series(vals, index=idx)


def _prices(start: str, periods: int, seed: int = 1) -> PriceSeries:
    s = _series(start, periods, seed=seed)
    return PriceSeries(raw=s, adjusted=s, fetched_at=pd.Timestamp("today").date())


class TestEngine:
    def test_common_start_is_max_of_first_dates(self):
        s1 = pd.Series([1.0, 2.0], index=pd.to_datetime(["2020-01-01", "2020-01-02"]))
        s2 = pd.Series([1.0, 2.0], index=pd.to_datetime(["2020-06-01", "2020-06-02"]))
        assert ip.common_start({1: s1, 2: s2}) == pd.Timestamp("2020-06-01")
        assert ip.common_start({}) is None

    def test_cagr_couvert(self):
        idx = pd.date_range("2021-01-01", "2024-01-01", freq="B")
        vals = 100.0 * (1.0 + (idx - idx[0]).days / 1095.0)
        s = pd.Series(vals, index=idx)
        result = ip.cagr(s, 3, pd.Timestamp("2024-01-01"))
        assert result is not None
        days = (pd.Timestamp("2024-01-01") - pd.Timestamp("2021-01-01")).days
        expected = ((vals[-1] / vals[0]) ** (365.25 / days) - 1.0) * 100.0
        assert result == pytest.approx(expected, rel=1e-9)

    def test_cagr_borne_seance_la_plus_proche_avant(self):
        idx = pd.to_datetime(["2020-01-01", "2020-01-06", "2020-12-31", "2021-01-05"])
        s = pd.Series([100.0, 105.0, 120.0, 130.0], index=idx)
        # end - 1 an = 2020-01-05 : aucune séance exactement ce jour, on prend le 01-01.
        result = ip.cagr(s, 1, pd.Timestamp("2021-01-05"))
        assert result is not None
        days = (pd.Timestamp("2021-01-05") - pd.Timestamp("2020-01-01")).days
        assert result == pytest.approx(((130.0 / 100.0) ** (365.25 / days) - 1.0) * 100.0)

    def test_cagr_non_couvert_si_serie_trop_courte(self):
        idx = pd.date_range("2022-01-01", "2024-01-01", freq="B")
        s = pd.Series(np.linspace(100.0, 150.0, len(idx)), index=idx)
        assert ip.cagr(s, 5, pd.Timestamp("2024-01-01")) is None

    def test_median_gaps_impair_pair_et_none(self):
        med, gaps = ip.median_gaps({1: 10.0, 2: 20.0, 3: 30.0})
        assert med == 20.0
        assert gaps == {1: -10.0, 2: 0.0, 3: 10.0}

        med, gaps = ip.median_gaps({1: 10.0, 2: 20.0, 3: 30.0, 4: 40.0})
        assert med == 25.0
        assert gaps == {1: -15.0, 2: -5.0, 3: 5.0, 4: 15.0}

        med, gaps = ip.median_gaps({1: 10.0, 2: None, 3: 30.0})
        assert med == 20.0
        assert gaps == {1: -10.0, 2: None, 3: 10.0}

    def test_median_gaps_un_seul_indice_ou_aucune_valeur(self):
        med, gaps = ip.median_gaps({1: 10.0})
        assert med is None
        assert gaps == {1: None}
        med, gaps = ip.median_gaps({1: 10.0, 2: None})
        assert med is None
        assert gaps == {1: None, 2: None}

    def test_intensity(self):
        assert ip.intensity(0.0) == 1
        assert ip.intensity(0.99) == 1
        assert ip.intensity(1.0) == 2
        assert ip.intensity(-2.99) == 2
        assert ip.intensity(3.0) == 3
        assert ip.intensity(-5.0) == 3


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def category(client):
    name = f"Perf Cat {time.time_ns()}"
    resp = client.post("/api/indices/categories", json={"name": name})
    assert resp.status_code == 200
    cat_id = resp.json()["id"]
    yield cat_id
    client.delete(f"/api/indices/categories/{cat_id}")


def _create_index(client, category_id, name="Groupe", tickers=("A.PA", "B.PA")):
    resp = client.post(
        "/api/indices",
        json={"category_id": category_id, "name": name, "tickers": list(tickers)},
    )
    assert resp.status_code == 200
    return resp.json()["id"]


@pytest.fixture
def hermetic_cache(monkeypatch):
    monkeypatch.setattr("obole.services.analysis.cache.put", lambda *a, **k: None)
    monkeypatch.setattr("obole.services.analysis.cache.get", lambda *a, **k: None)


class TestService:
    def test_categorie_inconnue_leve_index_not_found(self):
        with pytest.raises(indices_service.IndexNotFound):
            indices_service.category_performance(999999)

    def test_route_performance_404(self, client):
        resp = client.get("/api/indices/categories/999999/performance")
        assert resp.status_code == 404

    def test_payload_complet_3_indices_et_benchmark(self, client, category, hermetic_cache):
        idx_ids = [
            _create_index(client, category, name="Tech", tickers=("A.PA", "B.PA")),
            _create_index(client, category, name="Banques", tickers=("C.PA", "D.PA")),
            _create_index(client, category, name="Énergie", tickers=("E.PA", "F.PA")),
        ]

        def fake_prices(ticker):
            if ticker == config.INDEX_PERF_BENCHMARK:
                return _prices("2017-01-02", 2200, seed=99)
            mapping = {
                "A.PA": ("2018-01-02", 1800, 1),
                "B.PA": ("2018-02-01", 1750, 2),
                "C.PA": ("2019-01-02", 1600, 3),
                "D.PA": ("2019-03-01", 1550, 4),
                "E.PA": ("2020-01-02", 1350, 5),
                "F.PA": ("2020-02-03", 1300, 6),
            }
            start, periods, seed = mapping[ticker]
            return _prices(start, periods, seed=seed)

        with patch("obole.data.yahoo.fetch_prices", side_effect=fake_prices):
            resp = client.get(f"/api/indices/categories/{category}/performance")

        assert resp.status_code == 200
        data = resp.json()
        assert data["category_id"] == category
        assert data["start"] and data["end"]
        assert len(data["series"]) == 3
        assert sorted(s["index_id"] for s in data["series"]) == sorted(idx_ids)
        assert data["benchmark"]["ticker"] == "CACC.PA"
        assert data["benchmark"]["label"] == "CAC 40"
        assert len(data["benchmark"]["values"]) == len(data["dates"])
        assert data["errors"] == []
        assert data["horizons"] == [
            {"key": "1a", "years": 1},
            {"key": "3a", "years": 3},
            {"key": "5a", "years": 5},
        ]
        assert len(data["perf"]) == 3
        assert data["benchmark_perf"] is not None
        assert set(data["benchmark_perf"]) == {"1a", "3a", "5a"}
        assert set(data["median"]) == {"1a", "3a", "5a"}
        for s in data["series"]:
            assert len(s["values"]) == len(data["dates"])
            assert s["values"][0] == pytest.approx(100.0)
        assert data["benchmark"]["values"][0] == pytest.approx(100.0)
        # Les écarts sont cohérents avec la médiane publiée sur l'horizon 3A
        # (l'historique commun ≈ 4,9 ans ne couvre pas 5A : « — »).
        med_3 = data["median"]["3a"]
        assert med_3 is not None
        assert data["median"]["5a"] is None
        for row in data["perf"]:
            v = row["cagr"]["3a"]
            assert v is not None
            assert row["gap_pts"]["3a"] == pytest.approx(v - med_3, abs=2e-4)
            assert row["level"]["3a"] in (1, 2, 3)
            assert row["cagr"]["5a"] is None
        assert data["warnings"] == []

    def test_indice_en_erreur_isole(self, client, category, hermetic_cache):
        idx_ok = _create_index(client, category, name="Ok", tickers=("A.PA", "B.PA"))
        idx_bad = _create_index(client, category, name="Bad", tickers=("X.PA", "Y.PA"))

        def fake_prices(ticker):
            if ticker == "X.PA":
                raise yahoo.TickerNotFound("X.PA")
            if ticker == config.INDEX_PERF_BENCHMARK:
                return _prices("2015-01-02", 2500, seed=50)
            return _prices("2018-01-02", 1800, seed=7 if ticker in ("A.PA", "B.PA") else 8)

        with patch("obole.data.yahoo.fetch_prices", side_effect=fake_prices):
            resp = client.get(f"/api/indices/categories/{category}/performance")

        assert resp.status_code == 200
        data = resp.json()
        assert [s["index_id"] for s in data["series"]] == [idx_ok]
        assert len(data["errors"]) == 1
        assert data["errors"][0]["index_id"] == idx_bad
        assert data["errors"][0]["name"] == "Bad"
        assert "X.PA" in data["errors"][0]["error"]
        # Un seul indice valide : aucun écart mais le reste du bloc est servi.
        assert data["median"] == {"1a": None, "3a": None, "5a": None}
        assert data["perf"][0]["gap_pts"] == {"1a": None, "3a": None, "5a": None}
        assert data["perf"][0]["level"] == {"1a": None, "3a": None, "5a": None}

    def test_benchmark_indisponible_null_et_warning(self, client, category, hermetic_cache):
        _create_index(client, category, name="Tech", tickers=("A.PA", "B.PA"))

        def fake_prices(ticker):
            if ticker == config.INDEX_PERF_BENCHMARK:
                raise yahoo.TickerNotFound(ticker)
            return _prices("2018-01-02", 1800, seed=11)

        with patch("obole.data.yahoo.fetch_prices", side_effect=fake_prices):
            resp = client.get(f"/api/indices/categories/{category}/performance")

        assert resp.status_code == 200
        data = resp.json()
        assert data["benchmark"] is None
        assert data["benchmark_perf"] is None
        assert any("Benchmark" in w and "indisponible" in w for w in data["warnings"])
        assert len(data["series"]) == 1

    def test_benchmark_plus_court_warning(self, client, category, hermetic_cache):
        _create_index(client, category, name="Tech", tickers=("A.PA", "B.PA"))

        def fake_prices(ticker):
            if ticker == config.INDEX_PERF_BENCHMARK:
                return _prices("2021-01-04", 700, seed=12)
            return _prices("2018-01-02", 1800, seed=13)

        with patch("obole.data.yahoo.fetch_prices", side_effect=fake_prices):
            resp = client.get(f"/api/indices/categories/{category}/performance")

        assert resp.status_code == 200
        data = resp.json()
        assert data["benchmark"] is not None
        assert any("plus court" in w for w in data["warnings"])
        # Avant l'arrivée du benchmark, ses valeurs sont nulles (pas d'invention).
        assert data["benchmark"]["values"][0] is None
        assert data["series"][0]["values"][0] == pytest.approx(100.0)

    def test_cagr_horizons_bornes_a_l_historique_commun(self, client, category, hermetic_cache):
        _create_index(client, category, name="Ancien", tickers=("A.PA", "B.PA"))
        _create_index(client, category, name="Recent", tickers=("C.PA", "D.PA"))

        def fake_prices(ticker):
            if ticker == config.INDEX_PERF_BENCHMARK:
                return _prices("2017-01-02", 2200, seed=90)
            if ticker in ("A.PA", "B.PA"):
                return _prices("2018-01-02", 1800, seed=31 if ticker == "A.PA" else 32)
            return _prices("2022-01-03", 520, seed=33 if ticker == "C.PA" else 34)

        with patch("obole.data.yahoo.fetch_prices", side_effect=fake_prices):
            resp = client.get(f"/api/indices/categories/{category}/performance")

        assert resp.status_code == 200
        data = resp.json()
        # Fenêtre commune ≈ 2 ans : 3A et 5A ne sont pas couverts, même pour
        # l'indice ancien ; seul 1A est chiffré pour tous et le benchmark.
        assert data["median"]["3a"] is None
        assert data["median"]["5a"] is None
        assert data["median"]["1a"] is not None
        assert data["benchmark_perf"]["1a"] is not None
        assert data["benchmark_perf"]["3a"] is None
        assert data["benchmark_perf"]["5a"] is None
        for row in data["perf"]:
            assert row["cagr"]["1a"] is not None
            assert row["cagr"]["3a"] is None
            assert row["cagr"]["5a"] is None
            assert row["gap_pts"]["3a"] is None
            assert row["level"]["5a"] is None

    def test_keep_positions_respecte_le_plafond(self):
        assert indices_service._keep_positions(10, 0) == []
        assert indices_service._keep_positions(10, 1) == [9]
        assert indices_service._keep_positions(10, 2) == [0, 9]
        assert indices_service._keep_positions(10, 20) == list(range(10))
        pos = indices_service._keep_positions(100, 20)
        assert len(pos) <= 20
        assert pos[0] == 0 and pos[-1] == 99

    def test_ffill_limited_borne_les_trous(self):
        grid = pd.DatetimeIndex(
            [pd.Timestamp(d) for d in ("2024-01-01", "2024-01-04", "2024-01-06", "2024-01-08")]
        )
        series = pd.Series([10.0], index=pd.DatetimeIndex([pd.Timestamp("2024-01-01")]))
        out = indices_service._ffill_limited(series, grid, 5)
        assert out.iloc[0] == 10.0
        assert out.iloc[1] == 10.0  # trou de 3 jours
        assert out.iloc[2] == 10.0  # trou de 5 jours
        assert pd.isna(out.iloc[3])  # trou de 7 jours : pas de report

    def test_decimation_aligned_et_dernier_point_garde(
        self, client, category, hermetic_cache, monkeypatch
    ):
        monkeypatch.setattr(config, "INDEX_PERF_MAX_POINTS", 20)
        _create_index(client, category, name="Tech", tickers=("A.PA", "B.PA"))
        _create_index(client, category, name="Banques", tickers=("C.PA", "D.PA"))

        def fake_prices(ticker):
            if ticker == config.INDEX_PERF_BENCHMARK:
                return _prices("2017-01-02", 2200, seed=21)
            return _prices("2018-01-02", 1800, seed=22 if ticker in ("A.PA", "B.PA") else 23)

        with patch("obole.data.yahoo.fetch_prices", side_effect=fake_prices):
            resp = client.get(f"/api/indices/categories/{category}/performance")

        assert resp.status_code == 200
        data = resp.json()
        dates = data["dates"]
        assert 2 <= len(dates) <= 20
        assert dates == sorted(dates)
        assert dates[0] == data["start"]
        assert dates[-1] == data["end"]
        for s in data["series"]:
            assert len(s["values"]) == len(dates)
        assert len(data["benchmark"]["values"]) == len(dates)


class TestMetaIndexPerf:
    def test_meta_expose_index_perf(self, client):
        data = client.get("/api/meta").json()
        block = data["index_perf"]
        assert block["presets"] == list(config.INDEX_PERF_PRESETS)
        assert block["default_period"] == config.INDEX_PERF_DEFAULT_PERIOD
        assert block["horizons"] == [[key, years] for key, years in config.INDEX_PERF_HORIZONS]
        assert block["levels_pts"] == list(config.INDEX_PERF_LEVELS_PTS)
        assert block["max_points"] == config.INDEX_PERF_MAX_POINTS
        assert block["benchmark"] == {
            "ticker": config.INDEX_PERF_BENCHMARK,
            "label": config.INDEX_PERF_BENCHMARK_LABEL,
        }
        assert block["benchmark"]["ticker"] == "CACC.PA"
        assert block["benchmark"]["label"] == "CAC 40"
