"""Outils et prompt MCP « résultats d'entreprise » (#46) — sans réseau.

Transport in-memory, cache isolé. Vérifie :

- le CRUD outillé (validation, upsert, lecture sans contenu, suppression) ;
- l'égalité stricte entre la consigne REST et le prompt MCP `resume_resultats`
  (critère §5 : « la route de consigne et le prompt MCP renvoient le même texte »).
"""

from __future__ import annotations

import tempfile
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS

from obole import config
from obole.data import earnings as earnings_data
from obole.data import yahoo
from obole.mcp import server as mcp_server
from obole.mcp.tools import earnings as tools
from obole.services import earnings as earnings_service

PAYLOAD = {
    "identity": {"ticker": "RI.PA", "name": "Pernod Ricard", "isin": "FR0000120693"},
    "profile": {"next_earnings": "2027-02-15"},
}

SOURCES = [
    {
        "type": "communique",
        "title": "Communiqué annuel",
        "url": "https://x.fr/communique",
        "date": "2025-08-28",
    }
]


@pytest.fixture(autouse=True)
def _isolated_db():
    _orig = config.CACHE_DB
    config.CACHE_DB = tempfile.mktemp(suffix=".sqlite")
    yield
    config.CACHE_DB = _orig


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _patch_analysis():
    return (
        patch(
            "obole.services.earnings.analysis_service.analyze_ticker", return_value=(object(), None)
        ),
        patch("obole.services.earnings.serialize.analysis_to_dict", return_value=PAYLOAD),
    )


def _save():
    return tools.save_earnings_report(
        "ri.pa", "fy 2025", "2025-08-28", "## Ce qui a changé\n\nMarge en hausse.", SOURCES
    )


class TestTools:
    def test_save_puis_liste_puis_get(self):
        saved = _save()
        assert saved == {"status": "ok", "ticker": "RI.PA", "period": "FY 2025", "id": saved["id"]}

        rows = tools.list_earnings_reports("RI.PA")
        assert len(rows) == 1
        assert "content" not in rows[0]
        assert rows[0]["sources"] == SOURCES

        full = tools.get_earnings_report("RI.PA", "fy 2025")
        assert "Marge en hausse" in full["content"]

    def test_upsert_par_periode(self):
        first = _save()
        second = _save()
        assert first["id"] == second["id"]
        assert len(tools.list_earnings_reports("RI.PA")) == 1

    def test_periode_invalide_leve_tool_error(self):
        with pytest.raises(ToolError, match="Période invalide"):
            tools.save_earnings_report("RI.PA", "2025", "2025-08-28", "## x\n\nok", SOURCES)

    def test_contenu_vide_leve_tool_error(self):
        with pytest.raises(ToolError, match="vide"):
            tools.save_earnings_report("RI.PA", "FY 2025", "2025-08-28", "  ", SOURCES)

    def test_sources_vides_levent_tool_error(self):
        with pytest.raises(ToolError, match="au moins une source"):
            tools.save_earnings_report("RI.PA", "FY 2025", "2025-08-28", "## x\n\nok", [])

    def test_url_non_http_leve_tool_error(self):
        bad = [{**SOURCES[0], "url": "javascript:alert(1)"}]
        with pytest.raises(ToolError, match="URL"):
            tools.save_earnings_report("RI.PA", "FY 2025", "2025-08-28", "## x\n\nok", bad)

    def test_get_absent_leve_tool_error(self):
        with pytest.raises(ToolError, match="Aucune fiche"):
            tools.get_earnings_report("RI.PA", "FY 2025")

    def test_delete_absent_leve_tool_error(self):
        with pytest.raises(ToolError, match="Aucune fiche"):
            tools.delete_earnings_report("RI.PA", "FY 2025")

    def test_sources_societe_en_lecture_seule(self):
        assert tools.get_company_sources("RI.PA")["ir_url"] is None
        earnings_data.save_company_sources("RI.PA", "https://x.fr/ir", None, None)
        assert tools.get_company_sources("RI.PA")["ir_url"] == "https://x.fr/ir"


class TestPromptParity:
    """Critère §5 : route REST et prompt MCP servent EXACTEMENT le même texte."""

    @pytest.mark.anyio
    async def test_route_et_prompt_mcp_identiques(self):
        from obole.api.app import app

        earnings_data.save_company_sources("RI.PA", "https://x.fr/ir", None, None)
        earnings_data.save_earnings_report(
            "RI.PA", "FY 2025", "2025-08-28", "## Ce qui a changé\n\nMarge.", SOURCES
        )
        p1, p2 = _patch_analysis()
        with p1, p2:
            expected = earnings_service.build_prompt("RI.PA")
            route = TestClient(app).get("/api/earnings/RI.PA/prompt")
            async with Client(mcp_server.mcp) as client:
                result = await client.get_prompt("resume_resultats", {"ticker": "ri.pa"})
        rendered = "\n".join(message.content.text for message in result.messages)

        assert route.status_code == 200
        assert route.json()["prompt"] == expected
        assert rendered == expected
        assert "RI.PA" in rendered and "FY 2025" in rendered

    @pytest.mark.anyio
    async def test_ticker_invalide_refuse_message_lisible(self):
        async with Client(mcp_server.mcp) as client:
            try:
                await client.get_prompt("resume_resultats", {"ticker": "pas un ticker"})
            except MCPError as exc:
                assert exc.code == INVALID_PARAMS
                assert "Ticker invalide" in str(exc)
            else:
                raise AssertionError("aucune MCPError levée")

    @pytest.mark.anyio
    async def test_ticker_inconnu_refuse_message_lisible(self):
        with patch(
            "obole.services.earnings.analysis_service.analyze_ticker",
            side_effect=yahoo.TickerNotFound(),
        ):
            async with Client(mcp_server.mcp) as client:
                try:
                    await client.get_prompt("resume_resultats", {"ticker": "NOPE"})
                except MCPError as exc:
                    assert exc.code == INVALID_PARAMS
                    assert "introuvable" in str(exc)
                else:
                    raise AssertionError("aucune MCPError levée")
