"""Tests des outils MCP d'événements et de valorisation (#43) — sans réseau.

La base est jetable (`config.CACHE_DB` sous `tmp_path`). `yahoo.refresh` et
`services.analysis.analyze_ticker` sont monkeypatchés : le rafraîchissement est
testé sans appel réseau.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from obole import config
from obole.data import cache
from obole.mcp.tools import events as events_tools
from obole.mcp.tools import valuation as valuation_tools


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")


class TestEventsTools:
    def test_stock_event_roundtrip(self):
        created = events_tools.add_event("stock", "RI.PA", "2025-02-12", "Annonce de cession")
        assert created["status"] == "ok"
        listed = events_tools.list_events("stock", "RI.PA")
        assert [e["label"] for e in listed] == ["Annonce de cession"]
        deleted = events_tools.delete_event(created["id"])
        assert deleted == {"status": "deleted", "id": created["id"]}
        assert events_tools.list_events("stock", "RI.PA") == []

    def test_ratio_event_roundtrip_is_visible_on_front_key(self):
        created = events_tools.add_event(
            "ratio", "CW8.PA/RI.PA", "2025-02-12", "Écart ETF / Pernod"
        )
        assert cache.list_events("RATIO:CW8.PA/RI.PA")[0]["id"] == created["id"]
        assert events_tools.list_events("ratio", "CW8.PA/RI.PA")[0]["label"] == (
            "Écart ETF / Pernod"
        )

    def test_index_event_roundtrip(self):
        events_tools.add_event("index", "3", "2024-01-01", "Création")
        assert events_tools.list_events("index", "3")[0]["label"] == "Création"

    def test_invalid_date_raises_tool_error(self):
        with pytest.raises(ToolError, match="Date invalide"):
            events_tools.add_event("stock", "RI.PA", "12/02/2025", "X")

    def test_empty_label_raises_tool_error(self):
        with pytest.raises(ToolError, match="vide"):
            events_tools.add_event("stock", "RI.PA", "2025-02-12", "   ")

    def test_unknown_event_delete_raises_tool_error(self):
        with pytest.raises(ToolError, match="inconnu"):
            events_tools.delete_event(424242)

    def test_invalid_ratio_ref_raises_tool_error(self):
        with pytest.raises(ToolError, match="ratio"):
            events_tools.list_events("ratio", "CW8.PA")


class TestSavedValuationTool:
    def test_without_setting_returns_null(self):
        assert valuation_tools.get_saved_valuation("RI.PA") == {"saved": None}

    def test_with_setting_returns_payload(self):
        payload = {"target_yield": 8.0, "fair_price": 210.5, "growth": 4.0}
        cache.set_valuation_settings("RI.PA", payload)
        assert valuation_tools.get_saved_valuation(" ri.pa ") == {"saved": payload}

    def test_empty_ticker_raises_tool_error(self):
        with pytest.raises(ToolError, match="Ticker requis"):
            valuation_tools.get_saved_valuation("  ")


class TestRefreshTickerTool:
    def test_purges_cache_then_returns_last_price(self, monkeypatch):
        calls: list[str] = []

        def fake_refresh(ticker: str) -> None:
            calls.append(ticker)

        def fake_analyze(ticker: str):
            identity = SimpleNamespace(ticker=ticker.upper())
            raw = pd.Series(
                [123.4],
                index=pd.DatetimeIndex([pd.Timestamp("2025-02-12")]),
            )
            return SimpleNamespace(identity=identity), SimpleNamespace(raw=raw)

        monkeypatch.setattr(valuation_tools.yahoo, "refresh", fake_refresh)
        monkeypatch.setattr(valuation_tools.analysis_service, "analyze_ticker", fake_analyze)

        result = valuation_tools.refresh_ticker(" ri.pa ")

        assert calls == ["ri.pa"]
        assert result == {
            "ticker": "RI.PA",
            "last_price": 123.4,
            "last_date": "2025-02-12",
        }

    def test_empty_ticker_raises_tool_error(self):
        with pytest.raises(ToolError, match="Ticker requis"):
            valuation_tools.refresh_ticker("")

    def test_unknown_ticker_raises_tool_error(self, monkeypatch):
        def fake_refresh(ticker: str) -> None:
            raise valuation_tools.yahoo.TickerNotFound(ticker)

        monkeypatch.setattr(valuation_tools.yahoo, "refresh", fake_refresh)
        with pytest.raises(ToolError, match="introuvable"):
            valuation_tools.refresh_ticker("XXXX")


class TestNoValuationOrReferenceWritesInMcp:
    """Invariant #25 : le MCP ne définit ni le prix juste ni la référence."""

    def test_no_write_helper_called_from_mcp(self):
        mcp_dir = Path(__file__).resolve().parents[1] / "src" / "obole" / "mcp"
        sources = "\n".join(p.read_text(encoding="utf-8") for p in mcp_dir.rglob("*.py"))
        assert "set_valuation_settings" not in sources
        assert "set_ticker_ref" not in sources
