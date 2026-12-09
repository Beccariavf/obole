"""Test in-memory de l'outil MCP `measure_between` (#42) — sans réseau.

Le transport MCP est exercé comme le ferait une IA cliente : l'outil doit être
listé, appelable, et traduire les erreurs de `services/` en `ToolError` lisible.
"""

from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest
from mcp import Client

from obole.data import yahoo
from obole.mcp import server as mcp_server
from obole.models import PriceSeries


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _prices() -> PriceSeries:
    index = pd.bdate_range("2002-01-01", "2026-01-01")
    years = np.array([(d - index[0]).days / 365.25 for d in index])
    raw = pd.Series(
        100.0 * np.exp(0.05 * years) * (1.0 + 0.15 * np.sin(2 * np.pi * years)),
        index=index,
    )
    return PriceSeries(raw=raw, adjusted=raw**1.1, fetched_at=date(2026, 1, 1))


@pytest.fixture
def prices(monkeypatch):
    data = _prices()
    monkeypatch.setattr("obole.services.measure.yahoo.fetch_prices", lambda ticker: data)
    monkeypatch.setattr("obole.services.analysis.cache.get_ticker_ref", lambda ticker: None)
    return data


async def _call(name: str, args: dict) -> dict:
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(name, args)
    assert result.is_error is False, result.content
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


@pytest.mark.anyio
async def test_outil_liste():
    async with Client(mcp_server.mcp) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
    assert "measure_between" in names


@pytest.mark.anyio
async def test_appel_nominal(prices):
    payload = await _call(
        "measure_between",
        {"ticker": "RI.PA", "start": "2010-01-04", "end": "2020-01-02"},
    )
    assert payload["ticker"] == "RI.PA"
    assert payload["series"] == "adjusted"
    assert payload["requested"] == {"start": "2010-01-04", "end": "2020-01-02"}
    assert {"change_pct", "cagr_pct", "max_drawdown_pct", "z_start", "z_end"} <= set(payload)


@pytest.mark.anyio
async def test_erreur_ticker_introuvable(monkeypatch):
    def _raise(ticker: str):
        raise yahoo.TickerNotFound(ticker)

    monkeypatch.setattr("obole.services.measure.yahoo.fetch_prices", _raise)
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(
            "measure_between", {"ticker": "NOPE", "start": "2020-01-02"}
        )
    assert result.is_error is True
    assert "introuvable" in result.content[0].text


@pytest.mark.anyio
async def test_erreur_date_apres_l_historique(prices):
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(
            "measure_between", {"ticker": "RI.PA", "start": "2030-01-01"}
        )
    assert result.is_error is True
    assert "postérieure au dernier cours" in result.content[0].text


@pytest.mark.anyio
async def test_erreur_date_invalide(prices):
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool(
            "measure_between", {"ticker": "RI.PA", "start": "2020-13-01"}
        )
    assert result.is_error is True
    assert "invalide" in result.content[0].text
