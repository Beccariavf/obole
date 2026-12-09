"""Outil MCP `get_regression_windows` (#40) — la table Markovitz côté serveur.

Délègue à `services/regression_windows.regression_windows` : aucune formule ici.
Lecture seule, disponible dans tous les modes du serveur.
"""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from obole.data import yahoo
from obole.services import regression_windows as regression_windows_service


def get_regression_windows(ticker: str, series: Literal["raw", "adjusted"] = "raw") -> dict:
    """Droite d'Obole sur plusieurs fenêtres : la table « monde de Markovitz ».

    Pour un même titre, mesure le cours autour de la droite sur la fenêtre de
    **référence** (date de confiance persistée, sinon 20 ans) puis sur 1, 5, 10,
    20 ans et l'historique complet (`MAX`). Chaque fenêtre donne σ de bande,
    z, pente, la valeur de la droite au dernier cours, les potentiels à 5 et
    10 ans, R² et la confiance `1 − R²`. Les moyennes mobiles (MM court/long
    réglables) sont celles de la série pleine, communes à toutes les fenêtres.

    Comment lire la table : un **z stable** d'une fenêtre à l'autre signale une
    décote (ou une surcote) robuste au choix de l'horizon ; un z qui change de
    signe avec la fenêtre est un artefact de période. Une **confiance élevée**
    (proche de 1, R² proche de 0) signifie que la droite explique peu le cours :
    le z est alors fragile. Une fenêtre trop courte reste présente avec
    `error: "historique insuffisant"` et des mesures `null` — elle n'est jamais
    retirée en silence.

    Les mesures sont calculées sur la **pleine résolution** (la table du front
    travaille sur la série décimée) : de légers écarts sont possibles, la
    lecture d'ensemble reste la même.

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"` pour Pernod Ricard).
        series: `"raw"` (cours brut, valorisation — défaut) ou `"adjusted"`
            (dividendes réinvestis, performance).

    Returns:
        `{ticker, series, ma_short, ma_long, ma_windows, last, windows}` :
        `last` porte la date et le cours de fin de série ; `windows` place
        `Réf.` en tête puis les fenêtres de `config.MARKOWITZ_TABLE_WINDOWS`
        (libellé `MAX` pour l'historique complet). Chaque ligne porte `label`,
        `years`, `start`, `end`, `n_points`, `ref_source` (`"watchlist"`
        ou `"default"`), `sigma_pct`, `z`, `slope_pct`, `line_now`,
        `potential_5y_pct`, `potential_10y_pct`, `r2`, `confidence`.

    Raises:
        ToolError: ticker vide ou introuvable, série inconnue, historique
            global trop court.
    """
    ticker = (ticker or "").strip()
    if not ticker:
        raise ToolError("Ticker requis")
    try:
        return regression_windows_service.regression_windows(ticker, series)
    except yahoo.TickerNotFound:
        raise ToolError(f"Ticker introuvable : {ticker}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def register(server) -> None:
    """Enregistre l'outil de lecture sur le serveur MCP."""
    server.tool()(get_regression_windows)
