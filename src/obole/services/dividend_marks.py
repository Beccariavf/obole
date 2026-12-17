"""Cas d'usage des marques de versement de dividendes (#52).

Donnée **utilisateur** : un versement précis (ticker + date de détachement ISO)
peut être marqué comme `acompte` (provisoire, en attendant son solde) ou
`exceptionnel` (exclu du rendement récurrent). Jamais écrite par le MCP : les
routes REST fines de l'API sont le seul point d'entrée en écriture.
"""

from __future__ import annotations

from datetime import date

from obole import config
from obole.data import cache


def _normalize_ticker(ticker: str | None) -> str:
    key = (ticker or "").strip().upper()
    if not key:
        raise ValueError("Ticker requis")
    return key


def _validate_pay_date(pay_date: str | None) -> str:
    """Date ISO stricte `AAAA-MM-JJ` (aucune date décalée ni horodatage)."""
    if not isinstance(pay_date, str) or not pay_date:
        raise ValueError("Date de versement requise (AAAA-MM-JJ)")
    try:
        parsed = date.fromisoformat(pay_date)
    except ValueError:
        raise ValueError(f"Date non ISO : {pay_date!r} (attendu AAAA-MM-JJ)") from None
    if parsed.isoformat() != pay_date:
        raise ValueError(f"Date non ISO : {pay_date!r} (attendu AAAA-MM-JJ)")
    return pay_date


def get_marks(ticker: str) -> dict[str, str]:
    """Marques du ticker, `{date ISO: kind}` (vide si aucune)."""
    return cache.get_dividend_marks(_normalize_ticker(ticker))


def set_mark(ticker: str, pay_date: str, kind: object) -> dict[str, str]:
    """Marque un versement (`acompte` ou `exceptionnel`) et renvoie les marques."""
    key = _normalize_ticker(ticker)
    day = _validate_pay_date(pay_date)
    if not isinstance(kind, str) or kind not in config.DIVIDEND_MARK_KINDS:
        expected = ", ".join(config.DIVIDEND_MARK_KINDS)
        raise ValueError(f"Marque invalide : {kind!r} (attendu : {expected})")
    cache.set_dividend_mark(key, day, kind)
    return cache.get_dividend_marks(key)


def delete_mark(ticker: str, pay_date: str) -> dict[str, str]:
    """Retire la marque d'un versement et renvoie les marques restantes."""
    key = _normalize_ticker(ticker)
    day = _validate_pay_date(pay_date)
    cache.delete_dividend_mark(key, day)
    return cache.get_dividend_marks(key)
