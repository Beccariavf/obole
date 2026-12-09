"""Tests de l'outil MCP `get_regression_windows` (#40) — transport in-memory."""

from __future__ import annotations

import inspect
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from mcp import Client

from obole import config
from obole.data.yahoo import TickerNotFound
from obole.mcp import server as mcp_server
from obole.models import CompanyKind, PriceSeries
from obole.services import analysis as analysis_service


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")


def _prices(seed: int = 11, n: int = 25 * 252) -> PriceSeries:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("1999-01-04", periods=n, freq="B")
    t = np.array([(d - idx[0]).days / 365.25 for d in idx])
    raw = pd.Series(30.0 * np.exp(0.05 * t + np.cumsum(rng.normal(0, 0.01, n))), index=idx)
    return PriceSeries(raw=raw, adjusted=raw * 1.02, fetched_at=idx[-1].date())


def _patch_analyze(monkeypatch, prices: PriceSeries) -> None:
    def fake(ticker: str):
        return SimpleNamespace(
            identity=SimpleNamespace(ticker=ticker.upper(), kind=CompanyKind.INDUSTRIAL)
        ), prices

    monkeypatch.setattr(analysis_service, "analyze_ticker", fake)


async def _call(name: str, args: dict) -> dict:
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(name, args)
    assert result.is_error is False, result.content
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


async def _call_error(name: str, args: dict) -> str:
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(name, args)
    assert result.is_error is True
    return result.content[0].text


class TestOutilRegressionWindows:
    @pytest.mark.anyio
    async def test_outil_liste(self):
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
        assert "get_regression_windows" in {t.name for t in tools.tools}

    @pytest.mark.anyio
    async def test_payload_complet_et_compact(self, monkeypatch, isolated_db):
        _patch_analyze(monkeypatch, _prices())

        payload = await _call("get_regression_windows", {"ticker": "fake"})

        assert payload["ticker"] == "FAKE"
        assert payload["series"] == "raw"
        assert [row["label"] for row in payload["windows"]] == [
            "Réf.",
            "1A",
            "5A",
            "10A",
            "20A",
            "MAX",
        ]
        taille = len(json.dumps(payload, default=str, ensure_ascii=False))
        assert taille < 5000

    @pytest.mark.anyio
    async def test_serie_ajustee(self, monkeypatch, isolated_db):
        _patch_analyze(monkeypatch, _prices())

        payload = await _call("get_regression_windows", {"ticker": "fake", "series": "adjusted"})

        assert payload["series"] == "adjusted"

    @pytest.mark.anyio
    async def test_ticker_vide_erreur(self, isolated_db):
        msg = await _call_error("get_regression_windows", {"ticker": "   "})
        assert "Ticker requis" in msg

    @pytest.mark.anyio
    async def test_ticker_inconnu_erreur(self, monkeypatch, isolated_db):
        def fake(ticker: str):
            raise TickerNotFound(ticker)

        monkeypatch.setattr(analysis_service, "analyze_ticker", fake)
        msg = await _call_error("get_regression_windows", {"ticker": "NOPE"})
        assert "introuvable" in msg

    def test_serie_directe_inconnue_erreur(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")
        _patch_analyze(monkeypatch, _prices())

        from mcp.server.mcpserver.exceptions import ToolError

        from obole.mcp.tools import regression as regression_tool

        with pytest.raises(ToolError, match="series invalide"):
            regression_tool.get_regression_windows("FAKE", "adj")  # type: ignore[arg-type]

    def test_l_outil_delegue_aux_services(self):
        from obole.mcp.tools import regression as regression_tool

        src = inspect.getsource(regression_tool)
        assert "obole.services" in src
        assert "obole.engine" not in src
        assert "obole.api" not in src
