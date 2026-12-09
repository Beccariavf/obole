"""Ajout/retrait d'un membre d'indice via MCP (#44) — base jetable, sans réseau.

Les deux outils doivent conserver la composition existante, normaliser la casse
comme `update_index`, refuser un retrait absent et ne jamais vider un indice.
"""

from __future__ import annotations

import tempfile

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from obole import config
from obole.mcp.tools import indices as indices_tools
from obole.services import indices as indices_service


@pytest.fixture
def isolated_db(monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tempfile.mktemp(suffix=".sqlite"))


def _seed(tickers: list[str]) -> tuple[int, int]:
    category_id = indices_service.create_category(f"Cat {tickers}")
    index_id = indices_service.create_index(category_id, "Panier", tickers)
    return category_id, index_id


def _members(index_id: int) -> list[str]:
    return indices_service.get_index(index_id)["tickers"]


@pytest.mark.usefixtures("isolated_db")
class TestAddTickersToIndex:
    def test_conserve_les_membres_et_normalise(self):
        _, index_id = _seed(["a.pa", "b.pa"])

        out = indices_tools.add_tickers_to_index(index_id, ["c.pa", "C.PA", " b.pa "])

        assert out["status"] == "ok"
        assert out["id"] == index_id
        assert out["tickers"] == ["A.PA", "B.PA", "C.PA"]
        assert _members(index_id) == ["A.PA", "B.PA", "C.PA"]

    def test_ajout_idempotent(self):
        _, index_id = _seed(["A.PA", "B.PA"])

        out = indices_tools.add_tickers_to_index(index_id, ["a.pa"])

        assert out["tickers"] == ["A.PA", "B.PA"]

    def test_liste_vide_erreur(self):
        _, index_id = _seed(["A.PA", "B.PA"])

        with pytest.raises(ToolError, match="Aucun ticker"):
            indices_tools.add_tickers_to_index(index_id, ["  ", ""])

    def test_indice_inconnu_erreur(self):
        with pytest.raises(ToolError, match="inconnu"):
            indices_tools.add_tickers_to_index(999999, ["C.PA"])


@pytest.mark.usefixtures("isolated_db")
class TestRemoveTickersFromIndex:
    def test_retrait_conserve_les_autres(self):
        _, index_id = _seed(["A.PA", "B.PA", "C.PA"])

        out = indices_tools.remove_tickers_from_index(index_id, ["b.pa"])

        assert out["status"] == "ok"
        assert out["tickers"] == ["A.PA", "C.PA"]
        assert _members(index_id) == ["A.PA", "C.PA"]

    def test_ticker_absent_erreur(self):
        _, index_id = _seed(["A.PA", "B.PA"])

        with pytest.raises(ToolError, match="absent"):
            indices_tools.remove_tickers_from_index(index_id, ["ZZ.PA"])

    def test_refuse_de_vider_l_indice(self):
        _, index_id = _seed(["A.PA", "B.PA"])

        with pytest.raises(ToolError, match="delete_index"):
            indices_tools.remove_tickers_from_index(index_id, ["A.PA", "B.PA"])
        assert _members(index_id) == ["A.PA", "B.PA"]

    def test_liste_vide_erreur(self):
        _, index_id = _seed(["A.PA", "B.PA"])

        with pytest.raises(ToolError, match="Aucun ticker"):
            indices_tools.remove_tickers_from_index(index_id, [])
