"""Cas d'usage « événements annotés » — point d'entrée partagé API ↔ MCP.

La normalisation de la cible d'un graphe vivait dans `_event_ref` de
`api/app.py` ; elle est déplacée ici pour que la route et les outils MCP
produisent **exactement la même clé stockée** : un événement créé par l'IA
apparaît sur le graphe du front, ratio compris.

- `stock` / `index` : `ref` obligatoire (`"RI.PA"`, `"3"`) ;
- `ratio` : `ref` au format `"A/B"` (ex. `"CW8.PA/RI.PA"`), même forme que la
  route qui compose `a`/`b` en `"A/B"`.

La validation fine (bornes de date et de libellé, longueur de description)
reste celle de `data/events.py`, appliquée avant toute écriture. Les erreurs
sont des `ValueError` : l'API les traduit en 422, le MCP en `ToolError`.
"""

from __future__ import annotations

import datetime as _dt

from obole.data import events as events_data

KINDS = frozenset({"stock", "ratio", "index"})


def normalize_ref(kind: str, ref: str | None) -> str:
    """Normalise la référence d'un graphe selon son type.

    Lève `ValueError` si le type est inconnu, si `ref` manque, ou si une
    référence de ratio n'est pas de la forme `"A/B"` (deux segments non vides).
    """
    kind_norm = (kind or "").strip().lower()
    if kind_norm not in KINDS:
        raise ValueError(f"Type d'événement inconnu : {kind}")
    ref_norm = (ref or "").strip()
    if not ref_norm:
        raise ValueError(f"Paramètre ref requis pour {kind}")
    if kind_norm == "ratio":
        parts = [part.strip() for part in ref_norm.split("/")]
        if len(parts) != 2 or not all(parts):
            raise ValueError(f"Référence de ratio invalide : {ref!r} (format attendu A/B)")
        ref_norm = f"{parts[0]}/{parts[1]}"
    return ref_norm


def list_events(kind: str, ref: str | None) -> list[dict]:
    """Événements d'un graphe, triés par date croissante."""
    return events_data.list_events(kind, normalize_ref(kind, ref))


def add_event(
    kind: str,
    ref: str | None,
    date: str,
    label: str,
    description: str | None = None,
) -> int:
    """Crée un événement et renvoie son identifiant.

    La date doit être ISO `AAAA-MM-JJ` et le libellé non vide après strip ;
    sinon `ValueError`.
    """
    return events_data.add_event(
        kind,
        normalize_ref(kind, ref),
        _valid_date(date),
        _valid_label(label),
        description,
    )


def delete_event(event_id: int) -> None:
    """Supprime un événement. Lève `ValueError` s'il est inconnu."""
    events_data.delete_event(event_id)


def _valid_date(date: str) -> str:
    """Valide la date ISO (`AAAA-MM-JJ`) et renvoie sa forme normalisée."""
    value = (date or "").strip()
    try:
        return _dt.date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError(f"Date invalide : {value!r} (format attendu AAAA-MM-JJ)") from exc


def _valid_label(label: str) -> str:
    """Valide le libellé (non vide après strip) et le renvoie nettoyé."""
    value = (label or "").strip()
    if not value:
        raise ValueError("Le libellé ne peut pas être vide")
    return value
