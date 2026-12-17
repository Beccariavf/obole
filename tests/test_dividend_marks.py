"""Marques de versement de dividendes (#52) — service, API et intégration fiche.

Base jetable (`config.CACHE_DB` sous `tmp_path`) : aucune écriture dans la base
réelle. Les appels yfinance sont mockés.
"""

from __future__ import annotations

from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from obole import config
from obole.data import cache
from obole.models import CompanyKind, Fundamentals, Identity, PriceSeries
from obole.services import dividend_marks as marks_service


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")


@pytest.fixture
def client():
    from obole.api.app import app

    return TestClient(app)


class TestMarksService:
    def test_get_empty(self):
        assert marks_service.get_marks("aca.pa") == {}

    def test_set_get_delete(self):
        assert marks_service.set_mark("aca.pa", "2026-10-13", "acompte") == {
            "2026-10-13": "acompte"
        }
        assert marks_service.get_marks("ACA.PA") == {"2026-10-13": "acompte"}
        assert marks_service.set_mark("ACA.PA", "2026-10-13", "exceptionnel") == {
            "2026-10-13": "exceptionnel"
        }
        assert marks_service.delete_mark("ACA.PA", "2026-10-13") == {}

    def test_invalid_kind_rejected(self):
        with pytest.raises(ValueError, match="Marque invalide"):
            marks_service.set_mark("ACA.PA", "2026-10-13", "ordinaire")

    def test_invalid_date_rejected(self):
        with pytest.raises(ValueError, match="Date non ISO"):
            marks_service.set_mark("ACA.PA", "13/10/2026", "acompte")
        with pytest.raises(ValueError, match="Date non ISO"):
            marks_service.set_mark("ACA.PA", "2026-1-1", "acompte")
        with pytest.raises(ValueError, match="Date non ISO"):
            marks_service.set_mark("ACA.PA", "2026-13-01", "acompte")

    def test_empty_ticker_rejected(self):
        with pytest.raises(ValueError, match="Ticker requis"):
            marks_service.get_marks("   ")


class TestMarksRoutes:
    def test_get_put_delete(self, client):
        assert client.get("/api/dividends/ACA.PA/marks").json() == {}
        put = client.put("/api/dividends/ACA.PA/marks/2026-10-13", json={"kind": "acompte"})
        assert put.status_code == 200
        assert put.json() == {"2026-10-13": "acompte"}
        assert client.get("/api/dividends/ACA.PA/marks").json() == {"2026-10-13": "acompte"}
        delete = client.delete("/api/dividends/ACA.PA/marks/2026-10-13")
        assert delete.status_code == 200
        assert delete.json() == {}
        assert client.get("/api/dividends/ACA.PA/marks").json() == {}

    def test_invalid_kind_422(self, client):
        r = client.put("/api/dividends/ACA.PA/marks/2026-10-13", json={"kind": "ordinaire"})
        assert r.status_code == 422
        r = client.put("/api/dividends/ACA.PA/marks/2026-10-13", json={})
        assert r.status_code == 422

    def test_invalid_date_422(self, client):
        r = client.put("/api/dividends/ACA.PA/marks/pas-une-date", json={"kind": "acompte"})
        assert r.status_code == 422
        r = client.put("/api/dividends/ACA.PA/marks/2026-13-01", json={"kind": "acompte"})
        assert r.status_code == 422
        r = client.delete("/api/dividends/ACA.PA/marks/2026-13-01")
        assert r.status_code == 422


class TestMarkVisibleInStock:
    """Une marque modifiée est visible au rechargement de /api/stock sans TTL."""

    def _fixtures(self):
        idx = pd.bdate_range(end="2026-12-17", periods=300)
        # Série croissante non constante (sinon sigma = 0 dans la régression).
        raw = pd.Series([100.0 + i * 0.05 for i in range(len(idx))], index=idx)
        prices = PriceSeries(raw=raw, adjusted=raw.copy(), fetched_at=idx[-1].date())
        identity = Identity(
            ticker="ACA.PA",
            name="Crédit Agricole",
            kind=CompanyKind.INDUSTRIAL,
            last_price=float(raw.iloc[-1]),
            dividend_yield=11.22,
            payout_ratio=0.5,
            last_dividend_value=1.13,
        )
        events = {
            "2024-05-29": 1.05,
            "2025-05-26": 1.10,
            "2026-05-26": 1.13,
            "2026-10-13": 0.57,
        }
        fund = Fundamentals(
            table=pd.DataFrame({2025: [10.0]}, index=["Chiffre d'affaires"]),
            kind=CompanyKind.INDUSTRIAL,
            available_years=1,
            fetched_at=idx[-1].date(),
            dividend={"events": events},
        )
        return prices, identity, fund

    def test_mark_changes_payload_on_reload(self, client):
        prices, identity, fund = self._fixtures()
        with (
            patch("obole.services.analysis.yahoo.fetch_prices", return_value=prices),
            patch("obole.services.analysis.yahoo.fetch_identity", return_value=identity),
            patch("obole.services.analysis.yahoo.fetch_fundamentals", return_value=fund),
            patch("obole.api.app.benchmark_prices", return_value=None),
        ):
            before = client.get("/api/stock/ACA.PA")
        assert before.status_code == 200
        div = before.json()["fundamentals"]["dividend"]
        last_price = float(prices.raw.iloc[-1])
        assert div["yield_pct"] == pytest.approx(round(0.57 / last_price * 100, 2))
        assert div["rhythm_alerts"] == ["2026-10-13"]
        assert div["marks"] == {}
        assert div["cadence"] == 1

        put = client.put("/api/dividends/ACA.PA/marks/2026-10-13", json={"kind": "acompte"})
        assert put.status_code == 200
        with (
            patch("obole.services.analysis.yahoo.fetch_prices", return_value=prices),
            patch("obole.services.analysis.yahoo.fetch_identity", return_value=identity),
            patch("obole.services.analysis.yahoo.fetch_fundamentals", return_value=fund),
            patch("obole.api.app.benchmark_prices", return_value=None),
        ):
            after = client.get("/api/stock/ACA.PA")
        div2 = after.json()["fundamentals"]["dividend"]
        assert div2["yield_pct"] == pytest.approx(round(1.13 / last_price * 100, 2))
        assert div2["rhythm_alerts"] == []
        assert div2["marks"] == {"2026-10-13": "acompte"}
        assert div2["cadence"] == 2

        client.delete("/api/dividends/ACA.PA/marks/2026-10-13")
        with (
            patch("obole.services.analysis.yahoo.fetch_prices", return_value=prices),
            patch("obole.services.analysis.yahoo.fetch_identity", return_value=identity),
            patch("obole.services.analysis.yahoo.fetch_fundamentals", return_value=fund),
            patch("obole.api.app.benchmark_prices", return_value=None),
        ):
            restored = client.get("/api/stock/ACA.PA")
        assert restored.json()["fundamentals"]["dividend"]["yield_pct"] == pytest.approx(
            round(0.57 / last_price * 100, 2)
        )
        assert cache.get_dividend_marks("ACA.PA") == {}
