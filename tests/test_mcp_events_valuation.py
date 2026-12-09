"""Tests des outils MCP d'événements (#43) — sans réseau.

La base est jetable (`config.CACHE_DB` sous `tmp_path`).
"""

from __future__ import annotations

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from obole import config
from obole.data import cache
from obole.mcp.tools import events as events_tools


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
