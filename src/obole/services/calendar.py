"""Cas d'usage « calendrier » (#47) : échéances des valeurs suivies.

Rassemble, pour le portefeuille et la watchlist (et, en option, les membres des
indices personnalisés), les publications de résultats et les dividendes autour
d'aujourd'hui :

- **périmètre** : positions détenues (quantité > 0) ∪ watchlist ∪ indices ;
  `in_lists` dit d'où vient chaque ticker ;
- **identité** : `fetch_identity` (cache TTL 7 jours, réseau seulement si le
  titre n'y est pas) — un ticker en erreur est **ignoré** et signalé dans
  `warnings`, jamais un crash global. `fetch_identity` ne lève pas sur un échec
  réseau : il rend une identité squelettique (`model_version == 0`, sans nom ni
  devise), que `_ticker_events` traduit en warning ;
- **résultats** : seulement une date NON estimée (`next_earnings_estimated`
  n'est pas `True`), comme l'exige la fiche ;
- **dividendes** : détachement (`ex_dividend`) et paiement (`dividend_date`,
  lu de `t.calendar` par `data/yahoo`) ;
- **montant par action** : dernier dividende VERSÉ, lu des données déjà en
  cache (`fundamentals.dividend.events`, à défaut `info.lastDividendValue`) :
  aucun appel réseau dédié. Il est marqué « dernier versé » et, pour une ligne
  détenue, multiplié par la quantité (`expected_total`) ;
- **fenêtre** : `[J − CALENDAR_PAST_DAYS, J + CALENDAR_FUTURE_DAYS]`
  (constantes `config.py`, exposées par `/api/meta`) ; les événements passés
  portent `past: True` ;
- **tri** : date, puis ticker.

`today` est injectable : aucun test ne dépend de la date du jour.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from obole import config, observability
from obole.data import cache, yahoo
from obole.models import Fundamentals
from obole.services import indices as indices_service
from obole.services import portfolio as portfolio_service

logger = observability.get_logger(__name__)

# Ordre d'affichage des provenances dans `in_lists` (stable pour le front).
_IN_LISTS = ("portefeuille", "watchlist", "indice")
_AMOUNT_NOTE = "dernier versé"


class _IdentityUnavailable(Exception):
    """`fetch_identity` n'a rendu qu'un squelette : la source n'a rien répondu."""


def _parse_date(value: object) -> date | None:
    """Date ISO -> `date`, ou None si absente/illisible (jamais d'exception)."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _last_dividend(ticker: str) -> float | None:
    """Montant par action du dernier dividende versé, ou None.

    Lu **uniquement dans le cache** : historique `dividends` du bloc fundamentals
    (déjà là quand la fiche a été analysée), à défaut `info.lastDividendValue`
    du blob `info`. Un calendrier ne déclenche donc jamais de téléchargement
    d'historique de dividendes pour un simple montant indicatif.
    """
    fundamentals = cache.get(ticker, "fundamentals", config.TTL_FUNDAMENTALS)
    if isinstance(fundamentals, Fundamentals) and fundamentals.dividend:
        events = fundamentals.dividend.get("events") or {}
        if events:
            latest = max(events)  # clés ISO : l'ordre lexical est chronologique
            try:
                amount = float(events[latest])
            except (TypeError, ValueError):
                amount = None
            if amount is not None and amount == amount and amount > 0:
                return amount
    info = cache.get(ticker, "info", config.TTL_FUNDAMENTALS)
    if not isinstance(info, dict):
        return None
    raw = info.get("lastDividendValue")
    if raw is None:
        return None
    try:
        amount = float(raw)
    except (TypeError, ValueError):
        return None
    return amount if amount == amount and amount > 0 else None


def _scope(include_indices: bool) -> tuple[dict[str, set[str]], dict[str, float]]:
    """Tickers du périmètre + provenance, et quantités détenues (> 0)."""
    in_lists: dict[str, set[str]] = {}
    held: dict[str, float] = {}

    for position in portfolio_service.positions():
        ticker = str(position.get("ticker") or "").upper()
        if not ticker:
            continue
        try:
            quantity = float(position.get("quantity") or 0)
        except (TypeError, ValueError):
            quantity = 0.0
        if quantity <= 0:
            continue
        held[ticker] = quantity
        in_lists.setdefault(ticker, set()).add("portefeuille")

    for item in cache.list_watch_items():
        in_lists.setdefault(str(item["ticker"]).upper(), set()).add("watchlist")

    if include_indices:
        for definition in indices_service.flat_definitions():
            for raw in definition.get("tickers") or []:
                ticker = str(raw).upper()
                if ticker:
                    in_lists.setdefault(ticker, set()).add("indice")

    return in_lists, held


def _event(
    *,
    day: date,
    ticker: str,
    name: str | None,
    kind: str,
    today: date,
    amount: float | None,
    held_qty: float,
    currency: str | None,
    in_lists: list[str],
) -> dict[str, Any]:
    """Événement au contrat commun (clés toujours présentes, valeurs nullables)."""
    expected = held_qty * amount if (amount is not None and held_qty > 0) else None
    return {
        "date": day.isoformat(),
        "ticker": ticker,
        "name": name,
        "kind": kind,
        "past": day < today,
        "amount_per_share": amount,
        "amount_note": _AMOUNT_NOTE if amount is not None else None,
        "held_qty": held_qty,
        "expected_total": expected,
        "currency": currency,
        "in_lists": in_lists,
    }


def _ticker_events(
    ticker: str,
    *,
    in_lists: list[str],
    held_qty: float,
    start: date,
    end: date,
    today: date,
) -> list[dict[str, Any]]:
    """Événements d'un ticker dans la fenêtre (identité via cache/réseau TTL)."""
    identity = yahoo.fetch_identity(ticker, None)
    # `fetch_identity` ne lève PAS sur un échec réseau : il rend une identité
    # squelettique (version de modèle 0, ni nom ni devise) et ne la met pas en
    # cache. Sans ce garde-fou, le ticker disparaîtrait en silence alors que le
    # contrat promet un `warning` par valeur en erreur.
    if identity.model_version == 0 and identity.name is None and identity.currency is None:
        raise _IdentityUnavailable("identité indisponible (réseau ou source muette)")
    name = identity.name or ticker

    events: list[dict[str, Any]] = []

    def in_window(candidate: date) -> bool:
        return start <= candidate <= end

    def add(value: object, kind: str, amount: float | None = None) -> None:
        day = _parse_date(value)
        if day is None or not in_window(day):
            return
        events.append(
            _event(
                day=day,
                ticker=ticker,
                name=name,
                kind=kind,
                today=today,
                amount=amount,
                held_qty=held_qty,
                currency=identity.currency,
                in_lists=in_lists,
            )
        )

    # Un résultat ESTIMÉ n'est pas une échéance certaine : la fiche ne l'affiche
    # pas, le calendrier non plus (exigence 4.2).
    if identity.next_earnings_estimated is not True:
        add(identity.next_earnings, "earnings")

    amount = _last_dividend(ticker)
    add(identity.ex_dividend, "ex_dividend", amount)
    add(identity.dividend_date, "dividend_payment", amount)
    return events


def build(include_indices: bool = False, today: date | None = None) -> dict[str, Any]:
    """Événements du périmètre autour de `today`, triés par date puis ticker."""
    day = today or date.today()
    start = day - timedelta(days=config.CALENDAR_PAST_DAYS)
    end = day + timedelta(days=config.CALENDAR_FUTURE_DAYS)

    in_lists, held = _scope(include_indices)
    events: list[dict[str, Any]] = []
    warnings: list[str] = []

    for ticker in sorted(in_lists):
        provenance = [label for label in _IN_LISTS if label in in_lists[ticker]]
        try:
            events.extend(
                _ticker_events(
                    ticker,
                    in_lists=provenance,
                    held_qty=held.get(ticker, 0.0),
                    start=start,
                    end=end,
                    today=day,
                )
            )
        # Panne de source : condition routine, warning concis (pas de traceback en
        # plus de celui déjà émis par `_with_retry`).
        except _IdentityUnavailable as exc:
            logger.warning("Calendrier : %s ignoré (%s)", ticker, exc)
            warnings.append(f"{ticker} : {exc}")
        except Exception as exc:  # noqa: BLE001 — un ticker cassé ne bloque pas la vue
            logger.warning("Calendrier : %s ignoré (%s)", ticker, exc, exc_info=True)
            message = str(exc).strip() or type(exc).__name__
            warnings.append(f"{ticker} : {message}")

    events.sort(key=lambda event: (event["date"], event["ticker"]))
    return {
        "events": events,
        "warnings": warnings,
        "window": {"start": start.isoformat(), "end": end.isoformat()},
    }
