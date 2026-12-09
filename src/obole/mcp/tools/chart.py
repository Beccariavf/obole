"""Outil MCP `get_price_chart` — cours et droite compacts (#39).

Délègue à `services/price_view.price_chart`, qui réutilise les prix du cache et
la droite d'Obole du moteur. Aucune formule ici : l'outil ne fait que valider
l'entrée et traduire les erreurs métier en `ToolError` lisibles.
"""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from obole.data import yahoo
from obole.services import price_view as price_view_service


def get_price_chart(
    ticker: str,
    years: float | None = 10,
    points: int = 60,
    series: Literal["raw", "adjusted"] = "raw",
    regression: Literal["window", "reference", "full"] = "window",
) -> dict:
    """Cours et droite d'Obole compacts, pour décrire un graphe sans le voir.

    Renvoie, en quelques kilo-octets, le cours décimé, la droite de régression
    et ses bandes ±1σ/±2σ, les moyennes mobiles (précalculées sur la série
    pleine), et les statistiques de la droite sur la fenêtre demandée. C'est
    l'outil à utiliser pour « voir le cours » et « voir la droite » : `get_stock_analysis`
    en `summary` n'a aucune série, et en `full` envoie ~200 Ko sans la droite.

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"` pour Pernod Ricard).
        years: fenêtre affichée, en années (`10` par défaut ; `None` = tout
            l'historique).
        points: nombre de points renvoyés (défaut `60`, borné à **10–250** —
            `config.MCP_CHART_MIN_POINTS` / `MCP_CHART_MAX_POINTS`).
        series: `"raw"` (cours brut, pour la valorisation et la distance σ) ou
            `"adjusted"` (dividendes réinvestis, pour la performance passée).
        regression: fenêtre d'ajustement de la droite. `"window"` suit la
            fenêtre affichée (mode synchronisé du graphe) ; `"reference"` prend
            la fenêtre de confiance du titre (référence persistée, sinon
            20 ans, ou 30 ans pour une financière) — c'est la règle « droite
            non synchronisée » ; `"full"` ajuste sur tout l'historique. La
            droite et les bandes sont tracées sur toute la fenêtre affichée, y
            compris hors de la fenêtre d'ajustement (extrapolation assumée,
            comme le graphe héro).

    Returns:
        `ticker`, `name`, `currency`, `series`, `regression_mode`,
        `window {start, end}`, `points` (chacun avec `date`, `close`, `line`,
        `plus1`, `minus1`, `plus2`, `minus2`, `ma_short`, `ma_long`),
        `regression {start, end, n_points, a, b, sigma, slope_pct, line_now,
        z, potential_5y_pct, potential_10y_pct, r2}`, `last {date, close}` et
        `ma_windows {short, long}`.

    Raises:
        ToolError: ticker vide ou introuvable, historique trop court, ou
            paramètre invalide (`points` hors bornes, `series`/`regression`
            inconnus).
    """
    key = (ticker or "").strip()
    if not key:
        raise ToolError("Ticker requis")
    try:
        return price_view_service.price_chart(
            key,
            years=years,
            points=points,
            series=series,
            regression=regression,
        )
    except yahoo.TickerNotFound:
        raise ToolError(f"Ticker introuvable : {key}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def register(server) -> None:
    """Enregistre l'outil de lecture du graphe compact sur le serveur MCP."""
    server.tool()(get_price_chart)
