"""Outil MCP du journal des changements (#36) — lecture seule.

Délègue à `services/changes.py`, qui lit les photos persistées par chaque
classement de watchlist. Aucun calcul d'indicateur ici : l'IA reçoit les
franchissements déjà calculés par le service.
"""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

from obole.services import changes as changes_service


def get_changes_since(since: str) -> dict:
    """Franchissements de seuils de la watchlist depuis une date.

    L'historique est **alimenté par chaque classement de watchlist**
    (`rank_watchlist`, ou l'écran Watchlist de l'interface) : il commence au
    premier classement effectué, rien n'existe avant. Une photo est prise par
    titre et par jour ; relancer le classement le même jour remplace la photo
    du jour (la dernière exécution gagne). Une ligne en erreur ne produit pas de
    photo.

    Chaque titre est comparé à sa **photo de base** : la dernière au plus tard à
    `since`. Si le titre n'a aucune photo avant `since`, la première après sert
    de point de départ et `baseline="first_seen"` le signale explicitement.

    Args:
        since: date de début ISO `AAAA-MM-JJ`, pas dans le futur.

    Returns:
        `{"since": str, "count": int, "changed_count": int, "tickers": [...]}`.
        Chaque entrée porte `ticker`, `baseline_day`, `latest_day`, `baseline`
        (`"snapshot"` ou `"first_seen"`), `baseline_values`, `current_values`,
        `deltas` (prix, z, marge, Pot. 5A, écart à la droite) et `events`.
        Un événement est `{"type", "from", "to"}` avec `type` parmi `z_label`
        (libellé de distance σ), `margin_sign` (entrée/sortie de marge),
        `trend_flip` (tendance haussière/baissière) et `tier_change`. Les titres
        qui portent des événements viennent en premier, puis l'ordre
        alphabétique.

    Raises:
        ToolError: date absente, mal formée ou dans le futur.
    """
    try:
        return changes_service.changes_since(since)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def register(server) -> None:
    """Enregistre l'outil de lecture du journal sur le serveur MCP."""
    server.tool()(get_changes_since)
