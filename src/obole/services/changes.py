"""Journal des changements (#36) : franchissements de seuils depuis une date.

Couche `services/` : lit les photos persistées par `watchlist.run` (table
`indicator_snapshots`) et les confronte **sans recalculer** aucun indicateur.
Les libellés viennent de `engine/labels.label_distance_sigma` ; aucun seuil
littéral n'est introduit ici.

Deux lectures partagent la même logique :

- `changes_since(since)` compare chaque titre à sa photo de base ;
- `changes_for_ticker(ticker, since)` fait de même pour un seul titre (#37).

La photo de base est la **dernière au plus tard à `since`**. À défaut (le titre
n'a pas encore d'historique avant cette date), c'est la **première après
`since`**, marquée `baseline="first_seen"` : l'IA voit alors un point de départ,
pas un faux « aucun changement ».
"""

from __future__ import annotations

from datetime import date

from obole.data import cache
from obole.engine.labels import label_distance_sigma
from obole.services import watchlist as watchlist_service

# --- Validation --------------------------------------------------------------


def validate_since(raw: object) -> str:
    """Date ISO `AAAA-MM-JJ`, pas dans le futur. Lève `ValueError` sinon."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Date de début requise (AAAA-MM-JJ)")
    value = raw.strip()
    if len(value) != 10 or value[4] != "-" or value[7] != "-":
        raise ValueError("Date de début invalide (attendu AAAA-MM-JJ)")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Date de début invalide (attendu AAAA-MM-JJ)") from None
    if parsed > date.today():
        raise ValueError("La date de début ne peut pas être dans le futur")
    return parsed.isoformat()


# --- Photos ------------------------------------------------------------------


def _values(snapshot: dict) -> dict:
    """Champs comparables d'une photo, libellé de z inclus."""
    z = snapshot["z"]
    return {
        "tier": snapshot["tier"],
        "price": snapshot["price"],
        "z": z,
        "z_label": label_distance_sigma(z).label,
        "safety_margin_pct": snapshot["safety_margin_pct"],
        "pot_5y_pct": snapshot["pot_5y_pct"],
        "trend_gap_pct": snapshot["trend_gap_pct"],
        "trend_bullish": snapshot["trend_bullish"],
    }


def _delta(before: dict, after: dict, key: str) -> float | None:
    """Écart numérique `après - avant`, None si l'une des deux valeurs manque."""
    old = before.get(key)
    new = after.get(key)
    if old is None or new is None:
        return None
    return new - old


def _deltas(before: dict, after: dict) -> dict:
    return {
        "price": _delta(before, after, "price"),
        "z": _delta(before, after, "z"),
        "safety_margin_pct": _delta(before, after, "safety_margin_pct"),
        "pot_5y_pct": _delta(before, after, "pot_5y_pct"),
        "trend_gap_pct": _delta(before, after, "trend_gap_pct"),
    }


def _sign(value: float) -> int:
    """Signe d'une marge : -1, 0 ou 1 (aucun seuil métier)."""
    return (value > 0) - (value < 0)


def _events(before: dict, after: dict) -> list[dict]:
    """Franchissements observés entre deux photos (quatre types fermés)."""
    events: list[dict] = []

    old_label = before["z_label"]
    new_label = after["z_label"]
    if old_label is not None and new_label is not None and old_label != new_label:
        events.append({"type": "z_label", "from": old_label, "to": new_label})

    old_margin = before["safety_margin_pct"]
    new_margin = after["safety_margin_pct"]
    if old_margin is not None and new_margin is not None:
        old_sign, new_sign = _sign(old_margin), _sign(new_margin)
        if old_sign != new_sign:
            events.append({"type": "margin_sign", "from": old_sign, "to": new_sign})

    old_trend = before["trend_bullish"]
    new_trend = after["trend_bullish"]
    if old_trend is not None and new_trend is not None and old_trend != new_trend:
        events.append({"type": "trend_flip", "from": old_trend, "to": new_trend})

    old_tier = before["tier"]
    new_tier = after["tier"]
    if old_tier is not None and new_tier is not None and old_tier != new_tier:
        events.append({"type": "tier_change", "from": old_tier, "to": new_tier})

    return events


def _change_for_rows(rows: list[dict], since: str) -> dict | None:
    """Construit la comparaison d'un titre à partir de ses photos triées."""
    if not rows:
        return None

    before = [row for row in rows if row["day"] <= since]
    if before:
        baseline, baseline_kind = before[-1], "snapshot"
    else:
        # Aucune photo avant `since` : la première observée sert de point de
        # départ explicite, pour ne pas masquer l'historique naissant.
        baseline, baseline_kind = rows[0], "first_seen"

    latest = rows[-1]
    baseline_values = _values(baseline)
    current_values = _values(latest)
    return {
        "ticker": latest["ticker"],
        "baseline_day": baseline["day"],
        "latest_day": latest["day"],
        "baseline": baseline_kind,
        "baseline_values": baseline_values,
        "current_values": current_values,
        "deltas": _deltas(baseline_values, current_values),
        "events": _events(baseline_values, current_values),
    }


def _group_by_ticker(snapshots: list[dict]) -> dict[str, list[dict]]:
    """Photos groupées par titre, chacune triée par jour croissant."""
    grouped: dict[str, list[dict]] = {}
    for snapshot in snapshots:
        grouped.setdefault(snapshot["ticker"], []).append(snapshot)
    for rows in grouped.values():
        rows.sort(key=lambda row: row["day"])
    return grouped


# --- Lecture publique --------------------------------------------------------


def changes_since(since: object) -> dict:
    """Changements de chaque titre suivi depuis `since`.

    Un titre apparaît dès qu'il a au moins une photo. Les titres qui portent des
    événements viennent d'abord, puis l'ordre alphabétique. `deltas` ne contient
    que des écarts numériques (prix, z, marge, Pot. 5A, écart à la droite) ;
    `events` porte les quatre franchissements : `z_label`, `margin_sign`,
    `trend_flip`, `tier_change`.

    Raises:
        ValueError: date absente, mal formée ou dans le futur.
    """
    day = validate_since(since)
    entries = [
        _change_for_rows(rows, day) for rows in _group_by_ticker(cache.list_snapshots()).values()
    ]
    changes = [entry for entry in entries if entry is not None]
    changes.sort(key=lambda entry: (not entry["events"], entry["ticker"]))
    return {
        "since": day,
        "count": len(changes),
        "changed_count": sum(1 for entry in changes if entry["events"]),
        "tickers": changes,
    }


def changes_for_ticker(ticker: object, since: object) -> dict | None:
    """Changements d'un seul titre, ou None s'il n'a aucune photo.

    Même contrat qu'une entrée de `changes_since` (photo de base, deltas,
    événements). Réutilisé par la revue de thèse (#37).

    Raises:
        ValueError: ticker ou date invalide, date dans le futur.
    """
    key = watchlist_service.normalize_ticker(ticker)
    day = validate_since(since)
    return _change_for_rows(cache.list_snapshots_for_ticker(key), day)
