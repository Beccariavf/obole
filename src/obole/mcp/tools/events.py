"""Outils MCP des événements annotés (annotations datées des graphiques).

Délègue à `services/events.py` — le point d'entrée **partagé API ↔ MCP** du
domaine : la route et l'outil produisent la même clé stockée, donc un événement
posé par l'IA apparaît sur le graphe du front.

- `list_events` est une lecture ;
- `add_event` et `delete_event` **écrivent** dans les données utilisateur : ils
  figurent dans `WRITE_TOOLS` (snapshot de la base, masqués en lecture seule).

L'édition d'un événement reste au front : l'IA crée et supprime, elle ne
réécrit pas une annotation existante.
"""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError

from obole.services import events as events_service

EventKind = Literal["stock", "ratio", "index"]


def list_events(kind: EventKind, ref: str) -> list[dict]:
    """Liste les événements annotés d'un graphe, triés par date croissante.

    Args:
        kind: `"stock"` (action/ETF), `"ratio"` (A/B) ou `"index"` (indice
            personnalisé).
        ref: cible du graphe. Action : `"RI.PA"` ; indice : l'identifiant
            (`"3"`) ; ratio : `"A/B"` (ex. `"CW8.PA/RI.PA"`), exactement la
            même forme que le graphe du front.

    Returns:
        Liste de `{"id", "date", "label", "description"}` (vide si aucun).
        Identique à `GET /api/events/{kind}`.

    Raises:
        ToolError: type inconnu, référence absente ou mal formée.
    """
    try:
        return events_service.list_events(kind, ref)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def add_event(
    kind: EventKind,
    ref: str,
    date: str,
    label: str,
    description: str | None = None,
) -> dict:
    """Pose une annotation datée sur le graphe d'un titre, d'un ratio ou d'un indice.

    Exemple : `add_event("stock", "RI.PA", "2025-02-12", "Annonce de cession")`.
    L'événement devient une ligne verticale sur le graphe du front.

    Args:
        kind: `"stock"`, `"ratio"` ou `"index"`.
        ref: cible du graphe (action : `"RI.PA"` ; indice : `"3"` ; ratio :
            `"A/B"`, ex. `"CW8.PA/RI.PA"`).
        date: date de l'événement, ISO `AAAA-MM-JJ`.
        label: libellé court, non vide.
        description: note complémentaire facultative.

    Returns:
        `{"status": "ok", "id": int}`. Identique à `POST /api/events/{kind}`.

    Raises:
        ToolError: type inconnu, référence absente/mal formée, date invalide,
            libellé vide ou trop long.
    """
    try:
        event_id = events_service.add_event(kind, ref, date, label, description)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "ok", "id": event_id}


def delete_event(event_id: int) -> dict:
    """Supprime une annotation par son identifiant.

    L'identifiant se lit dans `list_events` (ou sur le graphe du front).

    Args:
        event_id: identifiant de l'événement à supprimer.

    Returns:
        `{"status": "deleted", "id": int}`. Identique à
        `DELETE /api/events/{event_id}`.

    Raises:
        ToolError: événement inconnu.
    """
    try:
        events_service.delete_event(event_id)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return {"status": "deleted", "id": event_id}


def register(server) -> None:
    """Enregistre les outils d'événements sur le serveur MCP."""
    for fn in (list_events, add_event, delete_event):
        server.tool()(fn)
