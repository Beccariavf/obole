"""Outils MCP de la valorisation (#43) — prix juste enregistré et refresh.

Deux gestes que l'IA ne pouvait pas faire :

- **lire** le prix juste enregistré (`get_saved_valuation`) : les hypothèses
  sont un jugement humain, l'outil ne les écrit **jamais** ;
- **rafraîchir** un titre (`refresh_ticker`) : purge le cache puis relit les
  données, comme `POST /api/refresh/{ticker}` suivi d'une analyse.

`refresh_ticker` n'est **pas** dans `WRITE_TOOLS` : il ne touche qu'au cache,
une donnée **dérivée** (reconstructible depuis yfinance), jamais aux données
utilisateur. Aucun snapshot n'est donc nécessaire et l'outil reste disponible
en mode lecture seule.
"""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

from obole.data import yahoo
from obole.services import analysis as analysis_service


def get_saved_valuation(ticker: str) -> dict:
    """Lit le prix juste et les hypothèses enregistrés pour un titre.

    L'IA ne peut **pas** écrire ces valeurs : le prix juste est un jugement
    humain, réglé par l'utilisateur dans la section **Valorisation** de la
    fiche. L'outil sert à confronter le cours actuel au prix juste enregistré,
    sans le recalculer ni le modifier.

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"`).

    Returns:
        `{"saved": {...}}` avec les paramètres enregistrés (prix juste inclus),
        ou `{"saved": None}` si aucun réglage n'existe. Identique à
        `GET /api/valuation/{ticker}`.

    Raises:
        ToolError: ticker vide.
    """
    try:
        return {"saved": analysis_service.saved_valuation(ticker)}
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def refresh_ticker(ticker: str) -> dict:
    """Force la relecture des données d'un titre (purge du cache puis analyse).

    À utiliser quand les données peuvent être périmées (cours du jour, comptes
    publiés) : sans lui, l'IA lit un cache pouvant dater d'un jour. Ne touche
    qu'au cache — donnée dérivée — jamais aux données de l'utilisateur, d'où son
    absence de `WRITE_TOOLS` et sa disponibilité en lecture seule.

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"`).

    Returns:
        `{"ticker": str, "last_price": float, "last_date": "AAAA-MM-JJ"}` après
        relecture complète de la fiche.

    Raises:
        ToolError: ticker vide, introuvable, ou historique trop court.
    """
    key = (ticker or "").strip()
    if not key:
        raise ToolError("Ticker requis")
    try:
        yahoo.refresh(key)
        analysis, prices = analysis_service.analyze_ticker(key)
    except yahoo.TickerNotFound:
        raise ToolError(f"Ticker introuvable : {key}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    last_date = prices.raw.index[-1]
    return {
        "ticker": analysis.identity.ticker,
        "last_price": float(prices.raw.iloc[-1]),
        "last_date": last_date.date().isoformat(),
    }


def register(server) -> None:
    """Enregistre les outils de valorisation sur le serveur MCP."""
    for fn in (get_saved_valuation, refresh_ticker):
        server.tool()(fn)
