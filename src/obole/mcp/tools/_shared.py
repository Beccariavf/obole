"""Helpers partagés des outils MCP (validation d'entrée commune).

`view` est un axe transversal aux outils de lecture (stock, ratio, indice) :
on centralise ici sa validation pour éviter qu'une valeur inconnue ne retombe
**silencieusement** sur `summary`. Le transport MCP valide déjà le `Literal`
via le schéma, mais un appel direct (test, code programmatique) le contourne :
la garde explicite garantit un échec clair dans tous les cas.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from obole import config

VALID_VIEWS = ("summary", "full")


def validate_view(view: str) -> str:
    """Valide `view` et le renvoie, en rejetant toute valeur inconnue.

    Lève `ToolError` si `view` n'est ni `"summary"` ni `"full"` : pas de repli
    silencieux (une IA qui demanderait `"Full"` doit être corrigée, pas servie
    sans le graphe).
    """
    if view not in VALID_VIEWS:
        raise ToolError(f"view invalide : {view!r} (attendu : summary ou full)")
    return view


def chart_enabled(view: str) -> bool:
    """Traduit `view` en `include_chart` (validation partagée via `validate_view`)."""
    return validate_view(view) == "full"


def compact_long_lists(value: Any, max_length: int | None = None) -> Any:
    """Remplace récursivement toute liste trop longue par un marqueur auditable.

    En `view="summary"`, les séries jour par jour (courbes, dates) n'ont pas leur
    place dans le contexte d'une IA : une liste de plus de `max_length` éléments
    devient `{"omitted": True, "length": n}`. La longueur est conservée pour que
    l'IA sache qu'une série existe et quelle taille elle a, sans en porter le
    poids. Les listes courtes et les scalaires sont rendus inchangés.
    """
    limit = config.MCP_SUMMARY_MAX_LIST if max_length is None else max_length
    if isinstance(value, list):
        if len(value) > limit:
            return {"omitted": True, "length": len(value)}
        return [compact_long_lists(item, limit) for item in value]
    if isinstance(value, dict):
        return {key: compact_long_lists(item, limit) for key, item in value.items()}
    return value
