"""Tests de l'outil MCP `get_method_reference` (#45) — sans réseau.

Trois familles :

- **Seuils lus de `config.py`** : le payload ne recopie aucune valeur ; chaque
  entrée égale la constante correspondante, y compris les fenêtres MM réglées
  (persistées, donc lues via le cache).
- **Glossaire** : les termes attendus sont présents, chaque définition est
  courte (deux phrases au plus).
- **Surface** : l'outil est un outil de **lecture**, enregistré dans tous les
  modes.
"""

from __future__ import annotations

import re

import pytest
from mcp import Client
from mcp.server import MCPServer

from obole import config
from obole.data import cache
from obole.mcp import server as mcp_server
from obole.mcp import tools as tools_pkg
from obole.mcp.tools.reference import get_method_reference

#: Label -> liste de `config.py` qui le pilote. On itère sur cette table : le
#: test n'écrit aucun seuil en dur.
LABEL_SOURCES = {
    "distance": config.DISTANCE_SIGMA_LABELS,
    "ecart": config.ECART_TYPE_LABELS,
    "perf": config.PERF_LABELS,
    "potential": config.POTENTIAL_LABELS,
    "beta": config.BETA_LABELS,
    "corr": config.CORR_LABELS,
    "quality": config.QUALITY_LABELS,
}

#: Clé du payload -> clé du réglage persisté (fenêtres MM).
MM_SOURCES = {"short": "trend_ma_short", "long": "trend_ma_long"}

TERMES = {
    "droite d'Obole",
    "distance σ",
    "raw / adjusted",
    "potentiel 5 / 10 ans",
    "écart-type",
    "tendance",
    "qualité",
    "marge de sécurité",
    "prix juste",
    "fenêtre de référence",
    "tier",
    "confiance (1 − R²)",
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DB", tmp_path / "cache.sqlite")


def test_labels_et_seuils_viennent_de_config(isolated_db):
    """Chaque seuil renvoyé égale la constante `config.py` correspondante."""
    payload = get_method_reference()

    for key, source in LABEL_SOURCES.items():
        assert payload["labels"][key] == [list(entry) for entry in source]

    assert payload["label_polarity"] == {
        key: list(value) for key, value in config.LABEL_POLARITY.items()
    }
    assert payload["ratio_thresholds"] == {
        key: list(value) for key, value in config.RATIO_THRESHOLDS.items()
    }
    assert payload["summary_colors"] == {
        key: list(value) for key, value in config.SUMMARY_COLORS.items()
    }
    assert payload["reg_years_default"] == config.REGRESSION_YEARS_DEFAULT
    assert payload["reg_years_financial"] == config.REGRESSION_YEARS_FINANCIAL
    assert payload["potential_horizons"] == list(config.POTENTIAL_HORIZONS)
    assert payload["markowitz"] == {
        "table_windows": list(config.MARKOWITZ_TABLE_WINDOWS),
    }


def test_fenetres_mm_reglees(isolated_db):
    """Les fenêtres MM sont les réglages persistés, pas les défauts en dur."""
    cache.set_settings({"trend_ma_short": 20, "trend_ma_long": 210})
    settings = cache.get_settings()
    payload = get_method_reference()

    for key, setting in MM_SOURCES.items():
        assert payload["ma_windows"][key] == settings[setting]
    assert payload["ma_windows"]["short"] == 20
    assert payload["ma_windows"]["long"] == 210


def test_glossaire_complet_et_court(isolated_db):
    """Les termes de la méthode sont définis en une ou deux phrases."""
    glossary = get_method_reference()["glossary"]

    assert set(glossary) == TERMES
    for term, definition in glossary.items():
        assert definition.strip(), term
        phrases = [p for p in re.split(r"[.!?]+", definition) if p.strip()]
        assert len(phrases) <= 2, f"{term} : définition trop longue"


@pytest.mark.anyio
async def test_outil_de_lecture_enregistre(isolated_db, monkeypatch):
    """Outil de lecture : jamais dans `WRITE_TOOLS`, présent en mode lecture seule."""
    assert "get_method_reference" not in tools_pkg.WRITE_TOOLS

    monkeypatch.setenv("OBOLE_MCP_READ_ONLY", "1")
    server = MCPServer("obole-test", version="0.0.0")
    tools_pkg.register(server)
    async with Client(server) as client:
        names = {t.name for t in (await client.list_tools()).tools}

    assert "get_method_reference" in names


@pytest.mark.anyio
async def test_appel_transport_in_memory(isolated_db):
    """Le payload transite par le protocole (structured content) sans erreur."""
    async with Client(mcp_server.mcp) as client:
        result = await client.call_tool("get_method_reference", {})

    assert result.is_error is False
    payload = result.structured_content
    if payload is None:
        import json

        payload = json.loads(result.content[0].text)
    assert set(payload["glossary"]) == TERMES
