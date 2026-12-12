"""Tests des prompts MCP (#38) — sans réseau, transport in-memory.

Trois familles :

- **Découverte** : le serveur liste les trois routines avec une description
  française et les bons arguments.
- **Rendu** : chaque prompt produit un texte non vide qui rappelle la méthode.
- **Cohérence** : tout nom cité entre backticks est un outil réellement
  enregistré en mode nominal — le garde-fou qui empêche un prompt de citer un
  outil fantôme (protège #37).

Un ticker vide, invalide ou répété est refusé par une `MCPError` au message
lisible (et non l'« Internal server error » générique du SDK).

Le test de cohérence tourne sur un serveur **nominal reconstruit** : un
`OBOLE_MCP_READ_ONLY=1` hérité du shell ne doit pas masquer artificiellement les
outils d'écriture cités par `nouveau_titre`.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from mcp import Client
from mcp.server import MCPServer
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS

from obole.mcp import prompts as prompts_pkg
from obole.mcp import server as mcp_server
from obole.mcp import tools as tools_pkg

PROMPTS = {"revue_hebdo", "nouveau_titre", "arbitrage", "resume_resultats"}

# Analyse simulée pour `resume_resultats` : la consigne lit l'identité et le
# profil, jamais le réseau (aucun test ne touche yfinance hors marqueur réseau).
_EARNINGS_PAYLOAD = {
    "identity": {"ticker": "RI.PA", "name": "Pernod Ricard", "isin": "FR0000120693"},
    "profile": {"next_earnings": "2027-02-15"},
}

CONVENTIONS = ("bleu = bien", "z négatif", "lecture seule", "n'invente jamais")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@contextmanager
def _patch_earnings():
    """Analyse simulée pour `resume_resultats` (aucun appel réseau)."""
    with (
        patch(
            "obole.services.earnings.analysis_service.analyze_ticker",
            return_value=(object(), None),
        ),
        patch(
            "obole.services.earnings.serialize.analysis_to_dict",
            return_value=_EARNINGS_PAYLOAD,
        ),
    ):
        yield


@pytest.fixture
def nominal(monkeypatch) -> MCPServer:
    """Serveur MCP frais, outils d'écriture compris (mode nominal)."""
    monkeypatch.delenv("OBOLE_MCP_READ_ONLY", raising=False)
    server = MCPServer("obole-test", version="0.0.0")
    tools_pkg.register(server)
    prompts_pkg.register(server)
    return server


async def _list_prompts(server: MCPServer | None = None):
    async with Client(server or mcp_server.mcp) as client:
        return (await client.list_prompts()).prompts


async def _render(
    name: str,
    arguments: dict[str, str] | None = None,
    server: MCPServer | None = None,
) -> str:
    async with Client(server or mcp_server.mcp) as client:
        result = await client.get_prompt(name, arguments or {})
    return "\n".join(message.content.text for message in result.messages)


async def _tool_names(server: MCPServer | None = None) -> set[str]:
    async with Client(server or mcp_server.mcp) as client:
        return {tool.name for tool in (await client.list_tools()).tools}


async def _prompt_error(name: str, arguments: dict[str, str]) -> MCPError:
    """Rend un prompt en s'attendant à une `MCPError`, et la renvoie.

    L'erreur est interceptée DANS le contexte du client : la laisser remonter
    ferait envelopper la `MCPError` dans l'`ExceptionGroup` de sortie du client.
    """
    async with Client(mcp_server.mcp) as client:
        try:
            await client.get_prompt(name, arguments)
        except MCPError as exc:
            return exc
    raise AssertionError("aucune MCPError levée par le prompt")


# --- Découverte --------------------------------------------------------------


@pytest.mark.anyio
async def test_liste_les_prompts_avec_description_francaise():
    prompts = await _list_prompts()
    names = {p.name for p in prompts}
    assert names == PROMPTS
    for prompt in prompts:
        assert prompt.description, f"{prompt.name} n'a pas de description"
        # Une description française porte au moins un accent.
        assert re.search(r"[éèêàç]", prompt.description), prompt.description


@pytest.mark.anyio
async def test_arguments_des_prompts():
    by_name = {p.name: p for p in await _list_prompts()}
    assert [a.name for a in (by_name["revue_hebdo"].arguments or [])] == []
    assert [a.name for a in (by_name["nouveau_titre"].arguments or [])] == ["ticker"]
    assert [a.name for a in (by_name["arbitrage"].arguments or [])] == ["ticker_a", "ticker_b"]
    assert [a.name for a in (by_name["resume_resultats"].arguments or [])] == ["ticker"]


# --- Rendu -------------------------------------------------------------------


@pytest.mark.anyio
async def test_rendu_revue_hebdo():
    text = await _render("revue_hebdo")
    assert text.strip()
    for tool in (
        "get_changes_since",
        "review_thesis",
        "get_watchlist",
        "rank_watchlist",
        "list_theses",
        "get_thesis",
        "list_checkpoints",
        "refresh_ticker",
        "list_events",
        "get_method_reference",
    ):
        assert f"`{tool}`" in text
    # #45 : le rafraîchissement ouvre la routine, avant les changements.
    assert text.index("`refresh_ticker`") < text.index("`get_changes_since`")
    # La fraîcheur se lit dans la fiche (date de fin de régression) et les
    # annotations se lisent graphe par graphe, avec les arguments de `list_events`.
    assert "regression.raw.end" in text
    assert 'kind="stock"' in text
    assert "ref=<ticker>" in text
    # #37 : les changements des 7 derniers jours ouvrent la routine, puis la
    # revue de thèse des titres qui ont un événement.
    assert "7 jours" in text
    assert text.index("`get_changes_since`") < text.index("`review_thesis`")
    # Les rappels de méthode et la frontière du mode lecture seule.
    assert "bleu = bien" in text
    assert "z négatif" in text
    assert "lecture seule" in text
    # La marge de sécurité ne se confond pas avec l'écart à la droite.
    assert "ne coïncide pas" in text
    assert "séparément" in text


@pytest.mark.anyio
async def test_rendu_nouveau_titre_et_normalisation(nominal):
    text = await _render("nouveau_titre", {"ticker": "ri.pa"}, server=nominal)
    assert text.strip()
    # Le ticker est normalisé en majuscules dans le rendu.
    assert "RI.PA" in text
    assert "ri.pa" not in text
    for tool in (
        "get_stock_analysis",
        "write_thesis",
        "save_thesis",
        "add_to_watchlist",
        "get_price_chart",
        "get_regression_windows",
        "get_method_reference",
    ):
        assert f"`{tool}`" in text
    # #45 : la fiche résumée se lit avec ses trois blocs (#41).
    for block in ("market", "risk_now", "regression"):
        assert block in text
    # La décote se vérifie sur plusieurs fenêtres (#40).
    assert "robuste" in text
    # Lecture méthode : z, écart-type, potentiels, tendance, qualité, type.
    for term in ("z", "écart-type", "potentiels", "tendance", "qualité", "industrielle"):
        assert term in text
    # Un tier est proposé, jamais imposé.
    assert "tier" in text
    assert "ne l'impose jamais" in text
    for convention in CONVENTIONS:
        assert convention in text


@pytest.mark.anyio
async def test_rendu_arbitrage():
    text = await _render("arbitrage", {"ticker_a": "RI.PA", "ticker_b": "AI.PA"})
    assert text.strip()
    assert "RI.PA" in text and "AI.PA" in text
    assert "`get_stock_analysis`" in text
    assert "`get_ratio_analysis`" in text
    assert "`measure_between`" in text
    assert "`get_method_reference`" in text
    # #45 : la mesure porte sur une période commune aux deux titres.
    assert "même période" in text
    for term in ("marge", "potentiel", "qualité", "tendance"):
        assert term in text
    # La marge n'existe que pour les titres suivis : source citée, aucun calcul.
    assert "`get_watchlist`" in text
    assert "`rank_watchlist`" in text
    assert "ne la calcule pas" in text
    # Pas de conseil personnalisé.
    assert "sans recommandation" in text
    for convention in CONVENTIONS:
        assert convention in text


@pytest.mark.anyio
async def test_rendu_resume_resultats(nominal):
    from obole.data import earnings as earnings_data

    earnings_data.save_company_sources("RI.PA", "https://x.fr/ir", None, None)
    with _patch_earnings():
        text = await _render("resume_resultats", {"ticker": "ri.pa"}, server=nominal)
    assert "Pernod Ricard" in text
    assert "RI.PA" in text and "ri.pa" not in text
    assert "https://x.fr/ir" in text
    assert "`save_earnings_report`" in text
    assert "n'appelle pas `save_earnings_report`" in text
    for rubrique in (
        "Synthèse exécutive",
        "Chiffres clés",
        "Analyse par pôle",
        "Guidance et stratégie",
        "Q&A",
        "Points de vigilance",
    ):
        assert rubrique in text
    # La transcription passe avant le dépôt réglementé, qui sert à vérifier.
    assert text.index("transcription") < text.index("info-financiere.fr")


# --- Cohérence des backticks -------------------------------------------------


@pytest.mark.anyio
async def test_tout_backtick_est_un_outil_enregistre(nominal):
    """Chaque jeton entre backticks est un outil réellement enregistré.

    Ce test protège #37 : ajouter un prompt qui cite `get_changes_since` ou
    `review_thesis` avant que l'outil existe le fait échouer.
    """
    with _patch_earnings():
        rendered = [
            await _render("revue_hebdo", server=nominal),
            await _render("nouveau_titre", {"ticker": "RI.PA"}, server=nominal),
            await _render("arbitrage", {"ticker_a": "RI.PA", "ticker_b": "AI.PA"}, server=nominal),
            await _render("resume_resultats", {"ticker": "RI.PA"}, server=nominal),
        ]
    cited: set[str] = set()
    for text in rendered:
        cited.update(re.findall(r"`([^`]+)`", text))

    assert cited, "aucun nom d'outil cité : le test de cohérence serait vide"
    tools = await _tool_names(nominal)
    inconnus = sorted(cited - tools)
    assert not inconnus, f"prompts citant des outils non enregistrés : {inconnus}"


# --- Validation des arguments ------------------------------------------------


@pytest.mark.anyio
async def test_ticker_vide_refuse_message_lisible():
    exc = await _prompt_error("nouveau_titre", {"ticker": "   "})
    assert exc.code == INVALID_PARAMS
    assert "Ticker requis" in str(exc)


@pytest.mark.anyio
async def test_ticker_invalide_refuse_message_lisible():
    exc = await _prompt_error("nouveau_titre", {"ticker": "pas un ticker"})
    assert exc.code == INVALID_PARAMS
    assert "Ticker invalide" in str(exc)


@pytest.mark.anyio
async def test_arbitrage_tickers_identiques_refuse():
    exc = await _prompt_error("arbitrage", {"ticker_a": "RI.PA", "ticker_b": "ri.pa"})
    assert exc.code == INVALID_PARAMS
    assert "différents" in str(exc)


@pytest.mark.anyio
async def test_arbitrage_ticker_vide_refuse():
    exc = await _prompt_error("arbitrage", {"ticker_a": "RI.PA", "ticker_b": ""})
    assert exc.code == INVALID_PARAMS
    assert "Ticker requis" in str(exc)


@pytest.mark.anyio
async def test_arbitrage_ticker_invalide_refuse():
    exc = await _prompt_error("arbitrage", {"ticker_a": "RI.PA", "ticker_b": "pas un ticker"})
    assert exc.code == INVALID_PARAMS
    assert "Ticker invalide" in str(exc)
