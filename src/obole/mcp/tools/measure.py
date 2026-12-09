"""Outil MCP `measure_between` — mesure d'un titre entre deux dates (#42).

Délègue à `services/measure.measure_between`. Outil de **lecture seule** : il ne
modifie aucune donnée et reste disponible avec `--read-only`.
"""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from obole.data import yahoo
from obole.services import measure as measure_service


def measure_between(
    ticker: str,
    start: str,
    end: str | None = None,
    series: Literal["raw", "adjusted"] = "adjusted",
) -> dict:
    """Mesure ce qu'a fait un titre entre deux dates (règle de mesure Obole).

    Répond à « combien a fait ce titre entre A et B ? » : variation, durée,
    CAGR, pire repli pic→creux de l'intervalle (avec ses dates), hausse
    nécessaire pour revenir au point de départ sur une chute, plus le haut et le
    bas de l'intervalle et les positions σ des deux bornes sur la droite de la
    fenêtre de référence.

    Les bornes sont ancrées sur les séances : `start` retient la première séance
    ≥ la date, `end` la dernière séance ≤ la date (un week-end se cale sur la
    séance voisine). Le **CAGR est masqué sous un an** (il n'a pas de sens sur
    quelques jours). La performance se lit en **total-return** (`adjusted`,
    défaut, dividendes réinvestis) ; `raw` mesure le cours brut. Les positions σ
    (`z_start`, `z_end`) se lisent **toujours** sur les cours bruts de la
    fenêtre de référence ; `z_note` signale une extrapolation (borne antérieure
    à la fenêtre) ou une droite inexploitable (positions absentes).

    Args:
        ticker: symbole boursier Yahoo (ex. `"RI.PA"` pour Pernod Ricard).
        start: date de début, format `AAAA-MM-JJ`.
        end: date de fin, format `AAAA-MM-JJ` ; omise, la dernière séance.
        series: `"adjusted"` (défaut, dividendes réinvestis) ou `"raw"` (cours
            brut).

    Returns:
        La mesure : `start`/`end` effectifs, prix et variation, `years`,
        `cagr_pct` (ou `null` sous un an), `max_drawdown_pct` avec `peak_date`
        et `trough_date`, `recovery_needed_pct` (ou `null` hors chute),
        `high`/`low` et leurs dates, `z_start`/`z_end`/`z_note`, `ticker`,
        `series` et les bornes demandées (`requested`).

    Raises:
        ToolError: ticker vide ou introuvable, date mal formée, `start` ≥ `end`,
            ou intervalle sans deux séances.
    """
    ticker = (ticker or "").strip()
    if not ticker:
        raise ToolError("Ticker requis")
    try:
        return measure_service.measure_between(ticker, start, end, series)
    except yahoo.TickerNotFound:
        raise ToolError(f"Ticker introuvable : {ticker}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def register(server) -> None:
    """Enregistre l'outil sur le serveur MCP."""
    server.tool()(measure_between)
