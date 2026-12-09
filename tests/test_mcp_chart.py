"""Tests in-memory de l'outil MCP `get_price_chart` (#39) — sans réseau.

Le transport stdio n'est pas testable en unité : on exerce le protocole via le
transport **in-memory** du SDK (`Client(server)`), exactement comme une IA
cliente. Les prix sont synthétiques et `analyze_ticker` monkeypatché.
"""

from __future__ import annotations

import json

import pytest
from mcp import Client
from mcp.server import MCPServer
from tests.test_price_view import _fake_analyze, _synthetic_prices

from obole import config
from obole.data.yahoo import TickerNotFound
from obole.mcp import server as mcp_server
from obole.mcp import tools as tools_pkg
from obole.services import price_view


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def fake_data(monkeypatch):
    """Prix synthétiques + réglages/ référence sans base réelle."""
    prices = _synthetic_prices(years=35)
    monkeypatch.setattr(
        price_view.analysis_service,
        "analyze_ticker",
        lambda ticker: _fake_analyze(prices, ticker.upper()),
    )
    monkeypatch.setattr(
        price_view.cache,
        "get_settings",
        lambda: {
            "trend_ma_short": config.TREND_MA_SHORT,
            "trend_ma_long": config.TREND_MA_LONG,
        },
    )
    monkeypatch.setattr(price_view.cache, "get_ticker_ref", lambda _ticker: None)
    return prices


async def _call(server, name: str, args: dict) -> dict:
    async with Client(server) as client:
        result = await client.call_tool(name, args)
    assert result.is_error is False, result.content
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


async def _call_error(server, name: str, args: dict) -> str:
    async with Client(server) as client:
        result = await client.call_tool(name, args)
    assert result.is_error is True
    return result.content[0].text


def _fresh_server() -> MCPServer:
    server = MCPServer("obole-test", version="0.0.0")
    tools_pkg.register(server)
    return server


@pytest.mark.anyio
async def test_outil_liste_et_appelable(fake_data):
    async with Client(mcp_server.mcp) as client:
        names = [t.name for t in (await client.list_tools()).tools]
    assert "get_price_chart" in names

    payload = await _call(mcp_server.mcp, "get_price_chart", {"ticker": "FAKE"})
    assert set(payload) == {
        "ticker",
        "name",
        "currency",
        "series",
        "regression_mode",
        "window",
        "points",
        "regression",
        "last",
        "ma_windows",
    }
    assert payload["ticker"] == "FAKE"
    assert payload["series"] == "raw"
    assert payload["regression_mode"] == "window"
    assert len(payload["points"]) == 60
    assert payload["last"]["close"] == payload["points"][-1]["close"]


@pytest.mark.anyio
async def test_payload_sous_20_ko(fake_data):
    payload = await _call(mcp_server.mcp, "get_price_chart", {"ticker": "FAKE", "points": 60})
    assert len(json.dumps(payload)) < 20_000


@pytest.mark.anyio
async def test_lecture_seule_reste_visible(monkeypatch):
    monkeypatch.setenv("OBOLE_MCP_READ_ONLY", "1")
    names = {t.name for t in (await _list_tools(_fresh_server()))}
    assert "get_price_chart" in names
    assert "get_price_chart" not in tools_pkg.WRITE_TOOLS


async def _list_tools(server):
    async with Client(server) as client:
        return (await client.list_tools()).tools


@pytest.mark.anyio
async def test_points_hors_bornes_erreur(fake_data):
    msg = await _call_error(mcp_server.mcp, "get_price_chart", {"ticker": "FAKE", "points": 5})
    assert "points" in msg


@pytest.mark.anyio
async def test_ticker_vide_erreur(fake_data):
    msg = await _call_error(mcp_server.mcp, "get_price_chart", {"ticker": "   "})
    assert "Ticker requis" in msg


@pytest.mark.anyio
async def test_ticker_introuvable_erreur(monkeypatch):
    def _raise(_ticker: str):
        raise TickerNotFound("NOPE")

    monkeypatch.setattr(price_view.analysis_service, "analyze_ticker", _raise)
    msg = await _call_error(mcp_server.mcp, "get_price_chart", {"ticker": "NOPE"})
    assert "introuvable" in msg


@pytest.mark.anyio
async def test_series_inconnue_rejetee(fake_data):
    msg = await _call_error(
        mcp_server.mcp, "get_price_chart", {"ticker": "FAKE", "series": "close"}
    )
    assert "series" in msg or "valid" in msg.lower()


@pytest.mark.anyio
async def test_regression_inconnue_rejetee(fake_data):
    msg = await _call_error(
        mcp_server.mcp, "get_price_chart", {"ticker": "FAKE", "regression": "sync"}
    )
    assert "regression" in msg or "valid" in msg.lower()


def test_l_outil_delegue_au_service():
    """Aucune formule ni seuil dans l'outil : il importe `services`."""
    import inspect

    from obole.mcp.tools import chart as chart_tool

    src = inspect.getsource(chart_tool)
    assert "obole.services" in src
    assert "obole.engine" not in src
    assert "obole.api" not in src


def test_docstring_expose_les_bornes_numeriques():
    """La doc de l'IA (docstring) donne les bornes concrètes, pas des symboles."""
    from obole.mcp.tools import chart as chart_tool

    doc = chart_tool.get_price_chart.__doc__ or ""
    assert str(config.MCP_CHART_MIN_POINTS) in doc
    assert str(config.MCP_CHART_MAX_POINTS) in doc
    assert "<<" not in doc
