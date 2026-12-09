"""Tests du cas d'usage « événements » (`services/events.py`) — sans réseau.

La base est jetable : `config.CACHE_DB` pointe sous `tmp_path`, jamais vers le
`cache.sqlite` du dépôt. On vérifie surtout que le service produit **la même
clé stockée** que la route, ratio compris — sinon un événement posé par l'IA
n'apparaîtrait pas sur le graphe du front.
"""

from __future__ import annotations

import pytest

from obole import config
from obole.data import cache
from obole.services import events as events_service


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")


class TestNormalizeRef:
    def test_stock_ref_kept_as_is(self):
        assert events_service.normalize_ref("stock", " RI.PA ") == "RI.PA"

    def test_index_ref_kept_as_is(self):
        assert events_service.normalize_ref("index", "3") == "3"

    def test_ratio_ref_normalized(self):
        assert events_service.normalize_ref("ratio", " CW8.PA / RI.PA ") == "CW8.PA/RI.PA"

    def test_missing_ref_raises(self):
        with pytest.raises(ValueError, match="ref requis"):
            events_service.normalize_ref("stock", None)

    @pytest.mark.parametrize("ref", ["CW8.PA", "CW8.PA/", "/RI.PA", "A/B/C"])
    def test_invalid_ratio_ref_raises(self, ref):
        with pytest.raises(ValueError, match="Ratio|ratio"):
            events_service.normalize_ref("ratio", ref)

    def test_unknown_kind_raises(self):
        with pytest.raises(ValueError, match="inconnu"):
            events_service.normalize_ref("nope", "X")


class TestEventsService:
    def test_stock_roundtrip(self):
        event_id = events_service.add_event("stock", "ri.pa", "2025-02-12", " Test MCP ")
        listed = events_service.list_events("stock", "RI.PA")
        assert [e["label"] for e in listed] == ["Test MCP"]
        events_service.delete_event(event_id)
        assert events_service.list_events("stock", "RI.PA") == []

    def test_ratio_roundtrip_uses_front_key(self):
        """La clé stockée est celle du graphe ratio du front : `RATIO:A/B`."""
        event_id = events_service.add_event("ratio", "CW8.PA/RI.PA", "2025-02-12", "Test MCP ratio")
        assert cache.list_events("RATIO:CW8.PA/RI.PA")[0]["id"] == event_id
        assert events_service.list_events("ratio", "CW8.PA/RI.PA")[0]["label"] == "Test MCP ratio"
        events_service.delete_event(event_id)
        assert events_service.list_events("ratio", "CW8.PA/RI.PA") == []

    def test_index_roundtrip(self):
        events_service.add_event("index", "3", "2024-01-01", "Création")
        assert events_service.list_events("index", "3")[0]["label"] == "Création"
        assert cache.list_events("INDEX:3")

    def test_invalid_date_raises(self):
        with pytest.raises(ValueError, match="Date invalide"):
            events_service.add_event("stock", "RI.PA", "12/02/2025", "X")

    def test_empty_label_raises(self):
        with pytest.raises(ValueError, match="vide"):
            events_service.add_event("stock", "RI.PA", "2025-02-12", "   ")

    def test_delete_unknown_raises(self):
        with pytest.raises(ValueError, match="inconnu"):
            events_service.delete_event(424242)


class TestRouteUsesSharedService:
    """La route garde ses réponses (422) et sa clé stockée."""

    @pytest.fixture(autouse=True)
    def _client(self):
        from fastapi.testclient import TestClient

        from obole.api.app import app

        self.client = TestClient(app)

    def test_ratio_event_stored_for_front_graph(self):
        r = self.client.post(
            "/api/events/ratio?a=CW8.PA&b=RI.PA",
            json={"date": "2025-02-12", "label": "Test route"},
        )
        assert r.status_code == 200
        assert cache.list_events("RATIO:CW8.PA/RI.PA")[0]["label"] == "Test route"

    def test_missing_ratio_params_still_422(self):
        r = self.client.get("/api/events/ratio?a=CW8.PA")
        assert r.status_code == 422
        assert "a et b requis" in r.json()["detail"]

    def test_missing_ref_still_422(self):
        r = self.client.get("/api/events/stock")
        assert r.status_code == 422
        assert "ref requis" in r.json()["detail"]
