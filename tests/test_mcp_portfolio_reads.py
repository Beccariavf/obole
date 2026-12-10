"""Outils MCP de lecture du portefeuille (#44) — base jetable, aucun réseau.

Trois lectures ajoutées : performance, dividendes et détail d'un titre détenu.
La parité outil ↔ route est vérifiée en `view="full"` ; `view="summary"` doit en
plus ne contenir **aucune** liste de plus de `config.MCP_SUMMARY_MAX_LIST`
éléments (les séries jour par jour sont remplacées par leur marqueur).
"""

from __future__ import annotations

import datetime as dt
import json
import tempfile
from contextlib import contextmanager
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from mcp import Client
from tests.test_analysis import _fake_identity

from obole import config
from obole.api.app import app
from obole.data.yahoo import TickerNotFound
from obole.mcp import server as mcp_server
from obole.models import PriceSeries
from obole.services import portfolio as portfolio_service


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def isolated_db(monkeypatch):
    """Cache sur une base temporaire : jamais `cache.sqlite` du dépôt."""
    monkeypatch.setattr(config, "CACHE_DB", tempfile.mktemp(suffix=".sqlite"))


def _series(
    base: float,
    drift: float,
    seed: int,
    start: str = "2021-01-04",
    periods: int = 800,
) -> PriceSeries:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=periods)
    raw = pd.Series(
        base * np.exp(np.arange(len(idx)) * drift + np.cumsum(rng.normal(0, 0.004, len(idx)))),
        index=idx,
    )
    return PriceSeries(raw=raw, adjusted=raw, fetched_at=idx[-1].date())


UNIVERSE = {
    "RI.PA": _series(100.0, 0.0004, 1),
    "AI.PA": _series(150.0, 0.0003, 2),
    "CW8.PA": _series(400.0, 0.0002, 3),
    # Benchmark plus court et plus récent : force l'ancrage commun des courbes.
    "SHORT.PA": _series(400.0, 0.0002, 4, start="2021-09-01", periods=400),
}


def _fetch(ticker: str) -> PriceSeries:
    if ticker not in UNIVERSE:
        raise TickerNotFound(ticker)
    return UNIVERSE[ticker]


@contextmanager
def _offline():
    """Prix, identités et comptes monkeypatchés : aucun appel yfinance."""
    with (
        patch("obole.services.portfolio.yahoo.fetch_prices", side_effect=_fetch),
        patch("obole.services.analysis.yahoo.fetch_identity", side_effect=_fake_identity),
        patch("obole.services.analysis.yahoo.fetch_fundamentals", return_value=None),
    ):
        yield


def _seed_portfolio() -> int:
    """Un compte et deux transactions (le strict nécessaire aux lectures)."""
    acc = portfolio_service.create_account("PEA")
    for ticker, quantity, price in (("RI.PA", 10, 100.0), ("AI.PA", 5, 150.0)):
        portfolio_service.add_transaction(
            account_id=acc,
            ticker=ticker,
            side="buy",
            trade_date="2021-01-04",
            quantity=quantity,
            price=price,
        )
    return acc


async def _call(name: str, args: dict) -> dict | list:
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(name, args)
    assert result.is_error is False, result.content
    payload = (
        result.structured_content
        if result.structured_content is not None
        else json.loads(result.content[0].text)
    )
    if isinstance(payload, dict) and set(payload) == {"result"}:
        return payload["result"]
    return payload


async def _call_error(name: str, args: dict) -> str:
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(name, args)
    assert result.is_error is True
    return result.content[0].text


def _assert_no_long_list(value, limit: int = config.MCP_SUMMARY_MAX_LIST) -> None:
    """Aucune liste du payload ne dépasse la borne du résumé (récursif)."""
    if isinstance(value, list):
        assert len(value) <= limit
        for item in value:
            _assert_no_long_list(item, limit)
    elif isinstance(value, dict):
        for item in value.values():
            _assert_no_long_list(item, limit)


@pytest.mark.usefixtures("isolated_db")
class TestPortfolioPerformanceTool:
    @pytest.mark.anyio
    async def test_parite_full_avec_la_route(self):
        from fastapi.testclient import TestClient

        _seed_portfolio()
        client = TestClient(app)
        with _offline():
            api_payload = client.get("/api/portfolio/performance?period=max").json()
            tool_payload = await _call(
                "get_portfolio_performance", {"period": "max", "view": "full"}
            )

        assert tool_payload == api_payload
        assert {"stats", "monthly", "contributions", "risk_adjusted", "table"} <= set(tool_payload)

    @pytest.mark.anyio
    async def test_summary_sans_liste_longue(self):
        _seed_portfolio()
        with _offline():
            payload = await _call("get_portfolio_performance", {"period": "max"})

        _assert_no_long_list(payload)
        assert {"stats", "monthly", "contributions", "risk_adjusted", "table"} <= set(payload)

    @pytest.mark.anyio
    async def test_periode_inconnue_erreur(self):
        msg = await _call_error("get_portfolio_performance", {"period": "10a"})
        assert "Période inconnue" in msg


@pytest.mark.usefixtures("isolated_db")
class TestPortfolioDividendsTool:
    @pytest.mark.anyio
    async def test_parite_full_avec_la_route(self):
        from fastapi.testclient import TestClient

        acc = _seed_portfolio()
        portfolio_service.add_dividend(
            account_id=acc, ticker="RI.PA", pay_date="2021-07-05", amount=42.5
        )
        client = TestClient(app)
        with _offline():
            api_payload = client.get("/api/portfolio/dividend-metrics").json()
            tool_payload = await _call("get_portfolio_dividends", {"view": "full"})

        assert tool_payload == api_payload
        assert {"income", "stats", "concentration", "lines"} <= set(tool_payload)

    @pytest.mark.anyio
    async def test_summary_sans_liste_longue(self):
        _seed_portfolio()
        with _offline():
            payload = await _call("get_portfolio_dividends", {})

        _assert_no_long_list(payload)
        assert {"income", "stats", "concentration", "lines"} <= set(payload)


@pytest.mark.usefixtures("isolated_db")
class TestHoldingPerformanceTool:
    @pytest.mark.anyio
    async def test_full_parite_avec_la_route(self):
        from fastapi.testclient import TestClient

        client = TestClient(app)
        with _offline():
            api_payload = client.get("/api/portfolio/security?ticker=RI.PA").json()
            tool_payload = await _call(
                "get_holding_performance", {"ticker": "RI.PA", "view": "full"}
            )

        assert tool_payload == api_payload
        assert {"chart", "benchmark_curve"} <= set(tool_payload)

    @pytest.mark.anyio
    async def test_summary_resume_et_omet_la_courbe(self):
        from fastapi.testclient import TestClient

        client = TestClient(app)
        with _offline():
            api_payload = client.get("/api/portfolio/security?ticker=RI.PA").json()
            payload = await _call("get_holding_performance", {"ticker": "RI.PA"})

        _assert_no_long_list(payload)
        summary = payload["summary"]
        assert summary["start_date"] == api_payload["chart"]["dates"][0]
        assert summary["end_date"] == api_payload["chart"]["dates"][-1]
        prices = [v for v in api_payload["chart"]["price_adj"] if v is not None]
        assert summary["perf_pct"] == pytest.approx(
            round((prices[-1] / prices[0] - 1.0) * 100.0, 2)
        )
        assert summary["benchmark_perf_pct"] is not None
        assert summary["cagr_pct"] is not None  # 800 séances > 1 an
        assert payload["chart"] == {
            "omitted": True,
            "length": len(api_payload["chart"]["dates"]),
        }
        assert payload["benchmark_curve"] == {
            "omitted": True,
            "length": len(api_payload["benchmark_curve"]),
        }

    @pytest.mark.anyio
    async def test_summary_ancre_les_deux_series_au_premier_point_commun(self):
        """Benchmark plus récent : les deux perfs partent du premier point commun."""
        from fastapi.testclient import TestClient

        client = TestClient(app)
        with _offline():
            api_payload = client.get(
                "/api/portfolio/security?ticker=RI.PA&benchmark=SHORT.PA"
            ).json()
            payload = await _call(
                "get_holding_performance", {"ticker": "RI.PA", "benchmark": "SHORT.PA"}
            )

        prices = api_payload["chart"]["price_adj"]
        bench = api_payload["benchmark_curve"]
        anchor = next(
            i
            for i, (price, bench_value) in enumerate(zip(prices, bench, strict=False))
            if price is not None and bench_value is not None
        )
        assert anchor > 0  # le benchmark démarre après le titre
        summary = payload["summary"]
        assert summary["start_date"] == api_payload["chart"]["dates"][anchor]
        assert summary["perf_pct"] == pytest.approx(
            round((prices[-1] / prices[anchor] - 1.0) * 100.0, 2)
        )
        assert summary["benchmark_perf_pct"] == pytest.approx(
            round((bench[-1] / bench[anchor] - 1.0) * 100.0, 2)
        )
        days = (
            dt.date.fromisoformat(api_payload["chart"]["dates"][-1])
            - dt.date.fromisoformat(summary["start_date"])
        ).days
        if days >= 365:
            expected_cagr = round(
                ((prices[-1] / prices[anchor]) ** (1.0 / (days / 365.25)) - 1.0) * 100.0, 2
            )
            assert summary["cagr_pct"] == pytest.approx(expected_cagr)

    def test_summary_omet_la_courbe_meme_courte(self, monkeypatch):
        """Même sous 400 points, la courbe n'est servie qu'en `full` (4.3)."""
        from obole.mcp.tools import portfolio as portfolio_tool

        detail = {
            "ticker": "RI.PA",
            "benchmark": {"ticker": "CW8.PA", "label": "Monde"},
            "chart": {
                "dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
                "price_adj": [1.0, 1.1, 1.2],
            },
            "benchmark_curve": [1.0, 1.0, 1.0],
        }
        monkeypatch.setattr(
            portfolio_tool.portfolio_service, "security_detail", lambda *a, **k: detail
        )
        out = portfolio_tool.get_holding_performance("RI.PA")

        assert out["chart"] == {"omitted": True, "length": 3}
        assert out["benchmark_curve"] == {"omitted": True, "length": 3}
        assert out["summary"]["perf_pct"] == 20.0
        assert out["summary"]["cagr_pct"] is None  # moins d'un an

    @pytest.mark.anyio
    async def test_ticker_vide_erreur(self):
        msg = await _call_error("get_holding_performance", {"ticker": "  "})
        assert "Ticker vide" in msg

    @pytest.mark.anyio
    async def test_ticker_introuvable_erreur(self):
        with patch("obole.services.portfolio.yahoo.fetch_prices", side_effect=TickerNotFound("X")):
            msg = await _call_error("get_holding_performance", {"ticker": "NOPE.PA"})
        assert "introuvable" in msg
